"""Calling the remediation service over A2A.

This is the only way Firebreak can cause a change to the target system, and it is deliberately
a *client* and nothing more: it marshals a request, consumes the stream, and hands back what
came off the wire. It makes no judgement about whether an action should run -- that judgement
is made twice, by the Commander (which may only name a catalog action) and by the remediation
service (which re-checks everything against its own policy and asks Sevline itself).

Why A2A rather than an HTTP call of our own shape: the remediation service is the one
component another team could plausibly want to drive, and A2A is the protocol for that. A card
at a well-known path, four named skills, typed data parts and a streaming task contract are
all things a client written by someone who has never read this repository can use. It also
gets us the streaming for free, which matters because verification takes minutes -- each
sample arrives as a `TASK_STATE_WORKING` update and is published to the run's event bus, so
the UI shows "2 of 3 healthy samples" instead of four minutes of silence.

Two protocol details worth knowing, both of which cost time to discover:

* **Numbers in a data part are doubles.** A2A data parts are `google.protobuf.Value`, which
  has no integer type, so `tier: 2` comes back as `2.0` and `policyVersion: 1` as `1.0`.
  Anything read as an int here is coerced on arrival.
* **The card is fetched once and reused.** `create_client` resolves
  `/.well-known/agent-card.json` on every call if you let it, which is a round trip per skill
  for a document that does not change between restarts. The resolved client is cached, and a
  failure to resolve is reported rather than retried forever.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx
from a2a.client import ClientConfig, create_client
from a2a.helpers.proto_helpers import get_data_parts, new_data_part, new_message
from a2a.types import Role, SendMessageRequest, TaskState

from firebreak import config

logger = logging.getLogger(__name__)

# Terminal states that mean the task did not finish the work.
_BAD_STATES = {
    TaskState.TASK_STATE_FAILED,
    TaskState.TASK_STATE_REJECTED,
    TaskState.TASK_STATE_CANCELED,
}


class RemediationUnavailable(RuntimeError):
    """Could not reach the remediation service, or it is not configured.

    Always a refusal to proceed, never a retry loop: a run that cannot reach the executor has
    not failed to fix the incident, it has failed to *try*, and that is a different sentence
    on the incident timeline.
    """


@dataclass
class RemediationAnswer:
    """One skill's answer, flattened from the artifact.

    Mirrors `remediation.models.SkillResult`. Kept as a dataclass here rather than importing
    the server's Pydantic model, because the two services share no code on purpose -- a
    client that imports the server's types cannot be swapped for another implementation of
    the same card, which is most of the point of using a protocol.
    """

    skill: str
    status: str  # ok | refused | failed
    action_status: str = ""
    summary: str = ""
    explanation: str = ""
    checks: list[dict[str, Any]] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)
    undo: dict[str, Any] = field(default_factory=dict)
    task_state: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def refused(self) -> bool:
        return self.status == "refused"

    def failed_check(self) -> dict[str, Any] | None:
        """The first gate that said no, which is what a refusal should be reported as."""
        return next((check for check in self.checks if not check.get("passed")), None)

    def line(self) -> str:
        """The sentence a human is shown. The narrator's prose when there is any, else the
        deterministic summary -- never both, and never neither."""
        return (self.explanation or self.summary or "").strip()

    def as_json(self) -> dict[str, Any]:
        return {
            "skill": self.skill,
            "status": self.status,
            "actionStatus": self.action_status,
            "summary": self.summary,
            "explanation": self.explanation,
            "checks": self.checks,
            "detail": self.detail,
            "undo": self.undo,
            "taskState": self.task_state,
        }

    @classmethod
    def from_parts(
        cls, skill: str, parts: list[dict[str, Any]], task_state: str
    ) -> RemediationAnswer:
        """Build from the artifact, falling back to the closing message.

        The artifact is the full record and is what we want; the closing message carries only
        the headline. A task that ended without an artifact at all still produces an answer
        rather than an exception, because "remediation answered something unexpected" is a
        thing a responder should see on the timeline, not a stack trace in a log.
        """
        record = next(
            (part for part in parts if isinstance(part, dict) and "checks" in part), None
        )
        if record is None:
            record = next((part for part in reversed(parts) if isinstance(part, dict)), {})
        checks = record.get("checks") or []
        return cls(
            skill=str(record.get("skill") or skill),
            status=str(
                record.get("status")
                or ("failed" if task_state in _BAD_STATE_NAMES else "ok")
            ),
            action_status=str(record.get("actionStatus") or record.get("action_status") or ""),
            summary=str(record.get("summary") or ""),
            explanation=str(record.get("explanation") or ""),
            checks=[c for c in checks if isinstance(c, dict)],
            detail=record.get("detail") or {},
            undo=record.get("undo") or {},
            task_state=task_state,
        )


_BAD_STATE_NAMES = {TaskState.Name(state) for state in _BAD_STATES}


class RemediationClient:
    """One client for the process. `configured` is false when no URL is set, and then every
    call raises `RemediationUnavailable` without opening a socket."""

    def __init__(
        self,
        base_url: str = config.REMEDIATION_A2A_URL,
        timeout: float = config.REMEDIATION_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._http: httpx.AsyncClient | None = None
        self._client: Any = None
        self._lock = asyncio.Lock()
        self.card_name = ""
        self.skills: list[str] = []
        self.last_error = "" if base_url else "REMEDIATION_A2A_URL is not set"

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _connect(self) -> Any:
        """Resolve the card once and keep the client. Guarded by a lock so four specialists
        finishing at the same moment cannot each start their own resolution."""
        if not self.configured:
            raise RemediationUnavailable(
                "REMEDIATION_A2A_URL is not set, so Firebreak cannot propose or run any action. "
                "Every proposal will be recorded and escalated instead."
            )
        async with self._lock:
            if self._client is not None:
                return self._client
            self._http = httpx.AsyncClient(timeout=self._timeout)
            try:
                client = await create_client(
                    self.base_url,
                    ClientConfig(streaming=True, httpx_client=self._http),
                )
            except Exception as exc:  # noqa: BLE001 - every resolution failure reads the same
                self.last_error = f"{type(exc).__name__}: {exc}"[:300]
                await self.aclose()
                raise RemediationUnavailable(
                    f"could not read the remediation agent card at {self.base_url}"
                    f"/.well-known/agent-card.json: {self.last_error}"
                ) from exc
            self._client = client
            card = getattr(client, "agent_card", None) or getattr(client, "_card", None)
            if card is not None:
                self.card_name = getattr(card, "name", "") or ""
                self.skills = [skill.id for skill in getattr(card, "skills", [])]
            self.last_error = ""
            logger.info(
                "connected to the remediation service",
                extra={"fields": {"card": self.card_name, "skills": self.skills}},
            )
            return self._client

    async def probe(self) -> dict[str, Any]:
        """For `/health`: resolve the card and say what came back. Never raises."""
        if not self.configured:
            return {"reachable": False, "reason": self.last_error}
        try:
            await self._connect()
        except RemediationUnavailable as exc:
            return {"reachable": False, "reason": str(exc)[:300]}
        return {"reachable": True, "card": self.card_name, "skills": self.skills}

    async def call(
        self,
        skill: str,
        payload: dict[str, Any],
        *,
        # Named `budget`, not `timeout`: it is handed straight to `asyncio.timeout` below,
        # which is what ruff's ASYNC109 asks for, and the name says it is a whole-call cap
        # rather than a socket timeout.
        budget: float | None = None,
        on_progress: Any = None,
    ) -> RemediationAnswer:
        """Send one skill request and consume the whole task stream.

        `on_progress` is an async callback taking (message, data); the graph passes one that
        publishes to the run's event bus.
        """
        client = await self._connect()
        request = SendMessageRequest(
            message=new_message([new_data_part(payload)], role=Role.ROLE_USER)
        )
        parts: list[dict[str, Any]] = []
        task_state = ""
        try:
            async with asyncio.timeout(budget or self._timeout):
                async for response in client.send_message(request):
                    field_name = response.WhichOneof("payload")
                    if field_name == "artifact_update":
                        parts.extend(
                            part
                            for part in get_data_parts(response.artifact_update.artifact.parts)
                            if isinstance(part, dict)
                        )
                    elif field_name == "message":
                        parts.extend(
                            part
                            for part in get_data_parts(response.message.parts)
                            if isinstance(part, dict)
                        )
                    elif field_name == "status_update":
                        status = response.status_update.status
                        task_state = TaskState.Name(status.state)
                        update = (
                            get_data_parts(status.message.parts)
                            if status.HasField("message")
                            else []
                        )
                        for item in update:
                            if not isinstance(item, dict):
                                continue
                            if status.state == TaskState.TASK_STATE_WORKING and on_progress:
                                await on_progress(str(item.get("progress", "")), item)
                            elif status.state != TaskState.TASK_STATE_WORKING:
                                parts.append(item)
        except TimeoutError as exc:
            raise RemediationUnavailable(
                f"the remediation service did not finish {skill} within "
                f"{int(budget or self._timeout)}s. Whether the action ran is not known from "
                "here: check the action's status in Sevline before retrying."
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise RemediationUnavailable(
                f"the remediation service failed {skill}: {type(exc).__name__}: {exc}"[:400]
            ) from exc

        return RemediationAnswer.from_parts(skill, parts, task_state)

    # --- the four skills -------------------------------------------------------------

    @staticmethod
    def action_payload(
        *,
        proposal: dict[str, Any],
        run_id: str,
        action_id: str = "",
        incident_id: str = "",
        incident_key: str = "",
        idempotency_key: str = "",
        previous: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One request body, built in one place so every skill sends the same shape.

        `claimed_tier` is sent and is expected to be ignored: the remediation service decides
        the tier from its own policy and says so on the result when the two disagree. It is
        sent anyway, because a disagreement is worth surfacing -- a silent mismatch between
        the two catalogs is the kind of drift that is only ever found by an incident.
        """
        return {
            "action": {
                "action_id": action_id,
                "incident_id": incident_id,
                "incident_key": incident_key,
                "run_id": run_id,
                "action_type": str(proposal.get("actionType", "")),
                "params": {k: str(v) for k, v in (proposal.get("params") or {}).items()},
                "claimed_tier": proposal.get("tier"),
                "idempotency_key": idempotency_key,
                "previous": previous or {},
            }
        }

    async def dry_run(self, payload: dict[str, Any], **kwargs: Any) -> RemediationAnswer:
        return await self.call("dry_run_action", {"skill": "dry_run_action", **payload}, **kwargs)

    async def execute(self, payload: dict[str, Any], **kwargs: Any) -> RemediationAnswer:
        # Replay mode is the public demo, where the whole point is that nothing it shows can
        # touch anything. The refusal is made here rather than only in the service because the
        # demo host may not be running a remediation service at all -- and a run that reached
        # this line and got a connection error would report "could not reach the executor",
        # which is a different and much less reassuring sentence than "this deployment does
        # not act".
        if config.REPLAY_MODE:
            return RemediationAnswer(
                skill="execute_action",
                status="refused",
                action_status="",
                summary="This deployment is in replay mode and cannot change anything.",
                checks=[
                    {
                        "name": "demo_mode",
                        "passed": False,
                        "detail": "DEMO_MODE=replay: recorded runs only, no live actions.",
                    }
                ],
            )
        return await self.call("execute_action", {"skill": "execute_action", **payload}, **kwargs)

    async def verify(
        self, payload: dict[str, Any], *, undo_on_failure: bool = True, **kwargs: Any
    ) -> RemediationAnswer:
        return await self.call(
            "verify_action",
            {"skill": "verify_action", "undo_on_failure": undo_on_failure, **payload},
            **kwargs,
        )

    async def undo(self, payload: dict[str, Any], **kwargs: Any) -> RemediationAnswer:
        return await self.call("undo_action", {"skill": "undo_action", **payload}, **kwargs)
