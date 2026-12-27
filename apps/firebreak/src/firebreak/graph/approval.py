"""The nodes between "we know what to do" and "it has been done and checked".

Kept apart from `nodes.py` because they are a different kind of node. Everything in `nodes.py`
reads: it asks models questions about telemetry and writes down the answers, and the worst a
bug there can do is produce a wrong sentence. These five nodes propose a change to production,
ask a person, and act. They are the whole of the human-in-the-loop path, and they are worth
being able to read on one screen.

The sequence, with the reason for each boundary:

    decide -> dry_run -> request_approval -> [await_decision] -> execute -> verify -> finish

**dry_run** asks remediation what would happen, before any human is asked anything. Its answer
-- the real preconditions read from the real target, the tier remediation will actually use,
the blast radius and the verification query -- goes onto the approval card. A card that says
"this flag is currently 100%" because somebody read the file beats one that says "this will
probably work". A refused dry run never reaches a person at all: there is no point asking
someone to approve something the executor has already said it will not do.

**request_approval** creates the Sevline ActionRequest. This is the one Sevline write the
graph makes synchronously rather than through the outbox, because the run has to pause on an
id, and a queued write has no id. If Sevline is unreachable the run escalates: there is no
human path either, so pretending there is would be the lie.

**await_decision** is one `interrupt()` and a branch. Deliberately almost empty -- a node that
interrupts re-runs from its first line when the run resumes, so anything expensive in it would
be paid for twice.

**execute** and **verify** each make one A2A call and record what came back. Notably neither
reports anything to Sevline: remediation does that itself, with its own credential, which is
what makes the record of what happened independent of the agent that asked for it.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from firebreak import config
from firebreak.db import repo
from firebreak.events import bus
from firebreak.outbox import writes
from firebreak.remediation import RemediationUnavailable
from firebreak.sevline import SevlineError, SevlineUnavailable

from .state import IncidentState, RunContext

logger = logging.getLogger(__name__)

# Tier at or below which no human is asked. Mirrors Sevline's `initialActionStatus` and
# remediation's `auto_approve_up_to_tier`; all three have to agree, and all three say so.
AUTO_TIER = 1


def idempotency_key(run_id: str, proposal: dict[str, Any]) -> str:
    """Stable across a resume, distinct across a re-plan.

    The key is what makes `POST /incidents/:id/actions` idempotent, so it has to be the same
    string when a node re-runs after an interrupt and a *different* string when the Commander
    proposes a second, different fix after a rejection. Hashing the action and its parameters
    gives both: the same proposal twice is one ActionRequest, a changed proposal is a new one.
    """
    body = f"{proposal.get('actionType', '')}|" + "|".join(
        f"{k}={v}" for k, v in sorted((proposal.get("params") or {}).items())
    )
    return f"{run_id}:{hashlib.sha256(body.encode()).hexdigest()[:16]}"


def _payload(state: IncidentState, *, action_id: str = "", previous: dict | None = None) -> dict:
    from firebreak.remediation import RemediationClient

    proposal = state.get("proposed_action") or {}
    return RemediationClient.action_payload(
        proposal=proposal,
        run_id=state["run_id"],
        action_id=action_id or state.get("action_request_id", ""),
        incident_id=state.get("sevline_incident_id", ""),
        incident_key=state.get("sevline_key", ""),
        idempotency_key=idempotency_key(state["run_id"], proposal),
        previous=previous,
    )


def _escalate(reason: str, trigger: str, known: str, checks: list[str]) -> dict[str, Any]:
    return {
        "reason": reason,
        "trigger": trigger,
        "whatIsKnown": known,
        "whatToCheck": checks,
    }


async def _progress(run_id: str, step_id: str, agent: str):
    """An `on_progress` callback that turns remediation's streamed updates into run events.

    Without this a verification is four minutes of nothing on the incident page. With it the
    page shows each sample as it lands, which is also the only way a responder can tell a slow
    verification from a stuck one.
    """

    async def publish(message: str, data: dict[str, Any]) -> None:
        await bus.publish(
            run_id,
            "step",
            {
                "id": step_id,
                "agent": agent,
                "status": "running",
                "label": message or "Working",
                "detail": {k: v for k, v in data.items() if k != "progress"},
            },
        )

    return publish


# --- the nodes -----------------------------------------------------------------------


async def dry_run(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Ask remediation what this action would do, before anyone is asked to approve it."""
    run_id = state["run_id"]
    proposal = state.get("proposed_action") or {}
    step_id = "s-dryrun"
    client = runtime.context.remediation

    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "label": f"Dry running {proposal.get('actionType', 'the action')}",
            "status": "running",
        },
    )

    if client is None or not client.configured:
        await bus.publish(
            run_id, "step", {"id": step_id, "agent": "remediation", "status": "failed"}
        )
        return {
            "escalation": _escalate(
                "Firebreak reached a conclusion but has no way to act on it.",
                "the remediation service is not configured (REMEDIATION_A2A_URL is unset)",
                state.get("headline", ""),
                [
                    f"The proposed fix is "
                    f"{proposal.get('actionType', '?')}({_params_text(proposal)}), which a "
                    "human can apply by hand.",
                    "Set REMEDIATION_A2A_URL and restart Firebreak to enable the approval flow.",
                ],
            )
        }

    try:
        answer = await client.dry_run(
            _payload(state),
            budget=config.REMEDIATION_DRY_RUN_TIMEOUT_SECONDS,
            on_progress=await _progress(run_id, step_id, "remediation"),
        )
    except RemediationUnavailable as exc:
        await bus.publish(
            run_id, "step", {"id": step_id, "agent": "remediation", "status": "failed"}
        )
        return {
            "escalation": _escalate(
                "Firebreak knows what to change but could not reach the service that changes it.",
                str(exc),
                state.get("headline", ""),
                [
                    f"The proposed fix is "
                    f"{proposal.get('actionType', '?')}({_params_text(proposal)}).",
                    "Whether the remediation service is up: `curl localhost:8100/health`.",
                ],
            )
        }

    record = answer.as_json()
    await repo.update_run(run_id, proposal={**proposal, "dryRun": record})
    await bus.publish(run_id, "proposal", {**proposal, "dryRun": record})
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "status": "done" if answer.ok else "failed",
            "label": answer.line()[:160] or "Dry run finished",
        },
    )

    if not answer.ok:
        # Refused by the executor's own policy or preconditions. Nobody is asked to approve
        # something that has already been declined: the refusal *is* the answer, and the
        # reason it gives is more useful to a responder than an approval card would be.
        failed = answer.failed_check() or {}
        return {
            "dry_run": record,
            "escalation": _escalate(
                "The remediation service refused this fix, so Firebreak did not ask for approval.",
                f"{failed.get('name', 'dry run')}: {failed.get('detail', answer.line())}",
                state.get("headline", ""),
                [
                    answer.line() or "The dry run's reason, above.",
                    "Whether the fix is right but this service is not allowed to make it.",
                ],
            ),
        }

    return {"dry_run": record, "proposed_action": {**proposal, "dryRun": record}}


async def request_approval(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Put the proposal in front of a human, as a Sevline ActionRequest."""
    run_id = state["run_id"]
    proposal = state.get("proposed_action") or {}
    dry = state.get("dry_run") or {}
    incident_id = state.get("sevline_incident_id", "")
    step_id = "s-approval"

    # Remediation's tier wins over the catalog's. It read its own policy and the real target;
    # the catalog is a prompt. Disagreement is logged, because it means the two have drifted.
    detail = dry.get("detail") or {}
    tier = int(detail.get("tier", proposal.get("tier", 2)) or 2)
    if tier != proposal.get("tier"):
        logger.info(
            "remediation's tier differs from the catalog's",
            extra={
                "fields": {
                    "run_id": run_id,
                    "action": proposal.get("actionType"),
                    "catalog": proposal.get("tier"),
                    "policy": tier,
                }
            },
        )

    if not incident_id:
        return {
            "escalation": _escalate(
                "Firebreak has a fix to propose but no incident in Sevline to propose it on.",
                "the run has no Sevline incident id; Sevline was unreachable at intake",
                state.get("headline", ""),
                ["Whether Sevline is up, then re-run the investigation."],
            )
        }

    await bus.publish(
        run_id,
        "step",
        {"id": step_id, "agent": "commander", "label": "Requesting approval", "status": "running"},
    )

    body = {
        "idempotencyKey": idempotency_key(run_id, proposal),
        "actionType": str(proposal.get("actionType", "")),
        "params": {k: str(v) for k, v in (proposal.get("params") or {}).items()},
        "tier": tier,
        "rationale": str(proposal.get("rationale", ""))[:4000] or "No rationale was recorded.",
        "evidenceRefs": list(proposal.get("evidenceRefs") or [])[:50],
        # The blast radius and undo plan on the card are remediation's, read from the real
        # target, with the Commander's text as the fallback. A responder deciding whether to
        # approve should be reading what the executor says it will do, not what the proposer
        # hoped it would.
        "blastRadius": str(detail.get("blastRadius") or proposal.get("blastRadius", ""))[:2000],
        "undoPlan": str(detail.get("undoPlan") or proposal.get("undoPlan", ""))[:2000],
        "dryRun": repo.json_safe(dry),
    }

    try:
        created = await runtime.context.sevline.create_action(incident_id, body)
    except (SevlineError, SevlineUnavailable) as exc:
        await bus.publish(
            run_id, "step", {"id": step_id, "agent": "commander", "status": "failed"}
        )
        return {
            "escalation": _escalate(
                "Firebreak has a fix to propose but could not record it for approval.",
                f"Sevline refused the ActionRequest: {exc}",
                state.get("headline", ""),
                [
                    f"The proposed fix is "
                    f"{proposal.get('actionType', '?')}({_params_text(proposal)}).",
                    "Whether Sevline is reachable from Firebreak.",
                ],
            )
        }

    action = created.get("action", created)
    action_id = str(action.get("id") or action.get("_id") or "")
    status = str(action.get("status", ""))
    await repo.update_run(run_id, action_request_id=action_id, status="awaiting_approval")
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "commander",
            "status": "done",
            "label": (
                f"Tier {tier}: waiting for a responder to approve"
                if status == "proposed"
                else f"Tier {tier}: approved by policy, a responder is being notified"
            ),
        },
    )
    await bus.publish(
        run_id,
        "action",
        {"actionId": action_id, "status": status, "tier": tier, "actionType": body["actionType"]},
    )
    logger.info(
        "action requested",
        extra={"fields": {"run_id": run_id, "action": action_id, "status": status, "tier": tier}},
    )
    return {
        "action_request_id": action_id,
        "status": "awaiting_approval" if status == "proposed" else "executing",
        # Tier 1 and below are approved by policy, so the decision is already made and the
        # graph does not pause. The notification is the Sevline timeline event the create
        # wrote, plus the card that says "approved by policy, not by a person".
        "decision": None
        if status == "proposed"
        else {"decision": "approve", "by": "policy", "reason": f"tier {tier}: no human needed"},
    }


async def await_decision(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Pause until a responder answers. One `interrupt()`, and the branch on what came back.

    `interrupt()` raises on the way in, so LangGraph checkpoints the state and `ainvoke`
    returns; the approval webhook later calls `ainvoke(Command(resume=decision))`, this node
    re-runs from its first line, and `interrupt()` returns that value instead of raising.
    Everything above it therefore happens twice -- which is why there is nothing above it.
    """
    action_id = state.get("action_request_id", "")
    proposal = state.get("proposed_action") or {}

    decision = interrupt(
        {
            "awaiting": "approval",
            "actionRequestId": action_id,
            "incident": state.get("sevline_key", ""),
            "actionType": proposal.get("actionType", ""),
            "params": proposal.get("params", {}),
            "tier": (state.get("dry_run") or {})
            .get("detail", {})
            .get("tier", proposal.get("tier")),
        }
    )

    if not isinstance(decision, dict):
        decision = {"decision": "reject", "reason": f"unreadable decision: {decision!r}"}
    logger.info(
        "run resumed on a decision",
        extra={
            "fields": {
                "run_id": state["run_id"],
                "action": action_id,
                "decision": decision.get("decision"),
            }
        },
    )
    # On the run row as well as in the graph's state. The event carries it to anybody
    # watching live, but a page opened after the run finished reads the row -- and until
    # Session 9 that row said nothing, so a replay and a reload both showed an action that
    # had plainly been executed with no record of who said yes.
    await repo.update_run(state["run_id"], decision=repo.json_safe(decision))
    await bus.publish(
        state["run_id"],
        "action",
        {
            "actionId": action_id,
            "status": decision.get("decision", ""),
            "reason": decision.get("reason", ""),
            "by": decision.get("by", ""),
        },
    )
    return {"decision": decision}


async def execute(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Hand the approved action to remediation."""
    run_id = state["run_id"]
    proposal = state.get("proposed_action") or {}
    step_id = "s-execute"
    client = runtime.context.remediation

    await repo.update_run(run_id, status="executing")
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "label": f"Running {proposal.get('actionType', 'the action')}",
            "status": "running",
        },
    )

    try:
        answer = await client.execute(
            _payload(state), on_progress=await _progress(run_id, step_id, "remediation")
        )
    except RemediationUnavailable as exc:
        await bus.publish(
            run_id, "step", {"id": step_id, "agent": "remediation", "status": "failed"}
        )
        return {
            "escalation": _escalate(
                "The fix was approved but Firebreak could not reach the service that runs it.",
                str(exc),
                f"{state.get('headline', '')} The action was approved and has NOT been run.",
                [
                    "The action's status in Sevline, which is the record of what happened.",
                    "Whether the remediation service is up: `curl localhost:8100/health`.",
                ],
            )
        }

    record = answer.as_json()
    await repo.update_run(run_id, execution=repo.json_safe(record))
    await bus.publish(run_id, "execution", record)
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "status": "done" if answer.ok else "failed",
            "label": answer.line()[:160] or "Execution finished",
        },
    )
    # Written to the incident timeline as a note, through the outbox, so a responder reading
    # Sevline alone sees the sentence. Remediation has already written the action's *status*
    # with its own credential; this is the prose, which is Firebreak's to add.
    await writes.queue_note(
        run_id, f"executed:{state.get('action_request_id', '')}", answer.line()[:2000]
    )

    if not answer.ok:
        failed = answer.failed_check() or {}
        return {
            "execution": record,
            "escalation": _escalate(
                "The approved fix did not run.",
                f"{failed.get('name', 'execution')}: {failed.get('detail', answer.line())}",
                state.get("headline", ""),
                [
                    answer.line() or "The refusal's reason, above.",
                    "The target has not been changed; the incident is still live.",
                ],
            ),
        }
    return {"execution": record}


async def verify(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Watch the recovery signal. Remediation undoes the change itself if it never arrives."""
    run_id = state["run_id"]
    step_id = "s-verify"
    client = runtime.context.remediation
    execution = state.get("execution") or {}
    previous = execution.get("undo") or {}

    await repo.update_run(run_id, status="verifying")
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "label": "Verifying the fix",
            "status": "running",
        },
    )

    try:
        answer = await client.verify(
            _payload(state, previous=previous),
            undo_on_failure=config.UNDO_ON_FAILED_VERIFICATION,
            on_progress=await _progress(run_id, step_id, "remediation"),
        )
    except RemediationUnavailable as exc:
        await bus.publish(
            run_id, "step", {"id": step_id, "agent": "remediation", "status": "failed"}
        )
        return {
            "escalation": _escalate(
                "The fix ran but Firebreak could not confirm whether it worked.",
                str(exc),
                f"{execution.get('summary', '')} Whether it helped is not known.",
                [
                    "The service's error rate, by hand: the change is still in place.",
                    "Whether the remediation service is up.",
                ],
            )
        }

    record = answer.as_json()
    await repo.update_run(run_id, verification=repo.json_safe(record))
    await bus.publish(run_id, "verification", record)
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "remediation",
            "status": "done" if answer.action_status == "verified" else "failed",
            "label": answer.line()[:160] or "Verification finished",
        },
    )
    await writes.queue_note(
        run_id, f"verified:{state.get('action_request_id', '')}", answer.line()[:2000]
    )

    if answer.action_status == "verified":
        return {"verification": record}

    # Not verified. Whether the change was reverted is remediation's decision and is on the
    # record; either way a human is told, because an unverified fix is an open incident.
    undone = answer.action_status == "undone"
    return {
        "verification": record,
        "escalation": _escalate(
            "The fix was applied but the service did not recover."
            if not undone
            else "The fix did not work and has been reverted.",
            answer.detail.get("verification", {}).get("reason", answer.line()),
            f"{execution.get('summary', '')} {answer.line()}".strip(),
            [
                "The leading hypothesis was wrong, or the fix was incomplete.",
                "The change has been put back." if undone else "The change is still in place.",
            ],
        ),
    }


async def replan(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """A responder rejected the fix. Record why, and let the Commander try once more.

    The reason is the valuable part. A rejection without one teaches nothing, which is why
    Sevline refuses one -- and this is where that reason is spent: it goes into the next
    proposal's prompt, alongside the action that was turned down, so the Commander is
    answering an objection rather than guessing again.
    """
    run_id = state["run_id"]
    decision = state.get("decision") or {}
    proposal = state.get("proposed_action") or {}
    rejected = list(state.get("rejected_actions") or [])
    rejected.append(
        {
            "actionType": proposal.get("actionType", ""),
            "params": proposal.get("params", {}),
            "reason": str(decision.get("reason", ""))[:1000],
            "by": decision.get("by", "a responder"),
        }
    )
    await bus.publish(
        run_id,
        "step",
        {
            "id": f"s-replan-{len(rejected)}",
            "agent": "commander",
            "label": "Re-planning after a rejection",
            "status": "done",
            "detail": {"reason": decision.get("reason", "")},
        },
    )
    await repo.update_run(run_id, status="investigating", decision=repo.json_safe(decision))
    return {
        "rejected_actions": rejected,
        "replans": int(state.get("replans", 0)) + 1,
        # Cleared, or the next pass through `decide` would carry the rejected proposal and
        # its dry run forward and the second approval card would look like the first.
        "proposed_action": None,
        "dry_run": None,
        "action_request_id": "",
        "decision": None,
    }


# --- routing -------------------------------------------------------------------------


def after_decide(state: IncidentState) -> str:
    if state.get("escalation") or not state.get("proposed_action"):
        return "finish"
    return "dry_run"


def after_dry_run(state: IncidentState) -> str:
    return "finish" if state.get("escalation") else "request_approval"


def after_request_approval(state: IncidentState) -> str:
    if state.get("escalation"):
        return "finish"
    # A decision already in state means policy made it: tier 1 and below do not pause.
    return "execute" if state.get("decision") else "await_decision"


def after_await_decision(state: IncidentState) -> str:
    decision = state.get("decision") or {}
    verdict = str(decision.get("decision", ""))
    if verdict == "approve":
        return "execute"
    if verdict == "reject" and int(state.get("replans", 0)) < config.MAX_REPLANS_AFTER_REJECTION:
        return "replan"
    return "rejected"


def after_execute(state: IncidentState) -> str:
    return "finish" if state.get("escalation") else "verify"


def _params_text(proposal: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in (proposal.get("params") or {}).items())


async def rejected(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """The end of the road for a rejected proposal: escalate with the responder's own words."""
    decision = state.get("decision") or {}
    verdict = str(decision.get("decision", ""))
    reason = str(decision.get("reason", "")).strip()
    rejections = list(state.get("rejected_actions") or [])
    proposal = state.get("proposed_action") or {}

    if verdict == "expired":
        return {
            "decision": decision,
            "escalation": _escalate(
                "Nobody answered the approval request, so Firebreak stopped.",
                reason or "the approval request expired",
                state.get("headline", ""),
                [
                    f"The proposed fix was "
                    f"{proposal.get('actionType', '?')}({_params_text(proposal)}); it was "
                    "never run.",
                    "The evidence below, which has not changed.",
                ],
            ),
        }

    previous = "; ".join(
        f"{item['actionType']}({_params_text(item)}): {item.get('reason', '')}"
        for item in rejections
    )
    return {
        "decision": decision,
        "escalation": _escalate(
            "A responder rejected Firebreak's proposed fix, and it has nothing better to offer.",
            reason or "the action was rejected",
            state.get("headline", ""),
            [
                f"What was rejected, and why: {previous}" if previous else reason,
                "The findings below still hold; only the proposed fix was refused.",
            ],
        ),
    }
