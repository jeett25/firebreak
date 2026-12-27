"""When a postmortem gets drafted, and what stops it being drafted twice.

The agent itself is `agents/postmortem.py`; this is the part that decides *whether* to run it
and where the result goes.

**The trigger is Sevline, not the graph.** A postmortem is about the incident, and the
incident outlives the run: a run that escalated with a diagnosis is often followed by a human
fixing the thing, and a postmortem written at the end of that run would state that the cause
was never acted on. So the draft is written when Sevline says the incident is `resolved`,
which arrives as the `incident.status_changed` webhook that was until now only logged. By
then the record contains both halves -- what Firebreak found and what a person did.

**Three guards, because this costs money and can overwrite a person's work.** A draft is not
written when: the incident already has one a responder has accepted (that draft is now theirs,
and the API refuses to overwrite its acceptance anyway); the incident already has a postmortem
a human has saved; or there is no Firebreak run for the incident at all, in which case the
agent would be writing fiction from an empty record.

The write goes through the outbox like every other write to Sevline. Nothing is holding a
client open on the run's behalf hours after it finished, and a draft is not worth losing
because Sevline happened to be restarting.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from firebreak import config
from firebreak.agents import postmortem as agent
from firebreak.agents.models import BudgetExceeded, Meter, ModelUnavailable, build_chat_model
from firebreak.db import repo
from firebreak.outbox import writes
from firebreak.sevline import SevlineError, SevlineUnavailable

logger = logging.getLogger(__name__)

# A postmortem is one call against a long prompt, written after the run's own budget has been
# spent and recorded. It gets its own allowance rather than borrowing the run's, which is by
# then exhausted by definition -- but a small one, because one call is all it may make.
POSTMORTEM_COST_CAP_USD = 0.25
POSTMORTEM_DEADLINE_SECONDS = 180.0


def _best_run(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Which of an incident's runs the postmortem is written from.

    The newest, unless an older one actually resolved it. Seen for real on INC-16, which has
    three runs: the newest escalated on a later alert, while the middle one is the one that
    proposed the fix, had it approved by a named responder, executed it and verified the
    recovery. A postmortem written from the newest alone would omit the entire fix.

    Only one run is used, not all three. The alternative -- handing the model every run -- is
    three times the prompt for an incident whose extra runs are usually re-notifications of the
    same thing, and the cost of a long prompt here is paid in the one place a postmortem can
    least afford it: the model stops quoting specifics and starts summarising.
    """
    if not runs:
        return None
    resolved = [run for run in runs if run["status"] == "resolved"]
    return resolved[0] if resolved else runs[0]


class PostmortemWriter:
    """Drafts postmortems. One per process; holds no state between drafts."""

    def __init__(self, sevline: Any) -> None:
        self.sevline = sevline
        self._drafting: set[str] = set()

    def schedule(self, incident_id: str) -> None:
        """Draft in the background. Called from the webhook handler, which must answer fast.

        A webhook that waited for a model call would be retried by Sevline while the first
        delivery was still thinking, and the second delivery would start a second draft.
        """
        if incident_id in self._drafting:
            logger.info(
                "a postmortem for this incident is already being written",
                extra={"fields": {"incident": incident_id}},
            )
            return
        self._drafting.add(incident_id)
        task = asyncio.create_task(self._run(incident_id), name=f"postmortem:{incident_id}")
        task.add_done_callback(lambda _t: self._drafting.discard(incident_id))

    async def _run(self, incident_id: str) -> None:
        try:
            await self.draft(incident_id)
        except Exception:  # noqa: BLE001 - a failed draft must not take the process with it
            logger.exception(
                "postmortem drafting failed", extra={"fields": {"incident": incident_id}}
            )

    async def draft(self, incident_id: str) -> dict[str, Any]:
        """Write one draft. Returns what happened, so a CLI or a test can read it.

        Never raises for an expected condition -- a missing run, an accepted draft, no model
        key -- because every one of those is an answer rather than a fault.
        """
        run = _best_run(await repo.runs_for_incident(incident_id))
        if run is None:
            return {"skipped": "no Firebreak run exists for this incident"}

        # Addressed by the run's stored ObjectId, not by whatever the caller passed:
        # `GET /api/incidents/:id` takes an ObjectId and 404s on an incident key, and the
        # webhook and the CLI legitimately arrive with either.
        incident_ref = run["sevline_incident_id"] or incident_id
        try:
            payload = await self.sevline.get_incident(incident_ref)
        except (SevlineError, SevlineUnavailable) as exc:
            return {"skipped": f"could not read the incident from Sevline: {exc}"}

        incident = payload.get("incident", payload) or {}
        timeline = payload.get("timeline") or []

        existing = incident.get("postmortemDraft") or {}
        if existing.get("acceptedAt"):
            return {"skipped": "a responder has already accepted this incident's draft"}
        if (incident.get("postmortem") or {}).get("summary"):
            return {"skipped": "a human has already written this incident's postmortem"}

        try:
            model = build_chat_model(config.POSTMORTEM_MODEL)
        except ModelUnavailable as exc:
            return {"skipped": f"no model is configured: {exc}"}

        meter = Meter(
            run_id=run["id"],
            budget=config.Budget(
                cost_cap_usd=POSTMORTEM_COST_CAP_USD,
                deadline_seconds=POSTMORTEM_DEADLINE_SECONDS,
            ),
        )
        findings = await repo.run_findings(run["id"])

        try:
            draft = await agent.write_draft(
                meter=meter,
                model=model,
                model_name=config.POSTMORTEM_MODEL,
                incident=incident,
                run=repo.json_safe(run),
                findings=repo.json_safe(findings),
                timeline=timeline,
            )
        except (BudgetExceeded, ModelUnavailable) as exc:
            # No note on the incident: a responder reading a resolved incident does not need
            # to be told that an optional draft did not get written. It is in the log and in
            # the absence of a draft, which is itself unambiguous.
            logger.warning(
                "could not draft a postmortem",
                extra={"fields": {"incident": incident_id, "err": str(exc)[:300]}},
            )
            return {"skipped": f"the model could not write a draft: {exc}"}

        await repo.update_run(run["id"], postmortem=draft)
        queued = await writes.queue_postmortem_draft(run["id"], draft)
        logger.info(
            "postmortem draft queued for Sevline",
            extra={
                "fields": {
                    "incident": incident.get("key", incident_id),
                    "run_id": run["id"],
                    "queued": queued,
                    "usd": round(meter.spend.usd, 4),
                }
            },
        )
        return {
            "incident": incident.get("key", incident_id),
            "runId": run["id"],
            "queued": queued,
            "draft": draft,
            "usd": round(meter.spend.usd, 4),
        }


async def _main() -> int:
    """`python -m firebreak.postmortem INC-16` -- draft one by hand.

    Useful because the real trigger needs a responder to resolve an incident, and because a
    draft is the one agent output worth reading before it reaches a human.
    """
    import json
    import sys

    from firebreak.db.pool import close_pool, open_pool
    from firebreak.log import configure_logging
    from firebreak.sevline import SevlineClient

    configure_logging()
    if len(sys.argv) < 2:
        print("usage: python -m firebreak.postmortem <incident key or id>", file=sys.stderr)
        return 2

    sevline = SevlineClient()
    await open_pool()
    try:
        writer = PostmortemWriter(sevline)
        result = await writer.draft(sys.argv[1])
        print(json.dumps(result, indent=2, default=str))
        return 0 if "skipped" not in result else 1
    finally:
        await sevline.aclose()
        await close_pool()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
