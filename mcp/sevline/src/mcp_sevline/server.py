"""The MCP surface: the agent's own voice in the system of record.

Four of Firebreak's five tool servers are read-only wrappers over telemetry. This one writes --
it opens incidents, posts findings, proposes fixes and drafts postmortems. That is not a hole in
the "agents never get write access" rule: the rule is about the *target system*, which only the
remediation service may touch. Writing down what it found is exactly what the agent is for.

The boundary is enforced in `sevline.py`'s route table, not here. What this file adds is the
second half of the argument for the server existing at all: the argument types below mirror
Sevline's Zod schemas (`packages/shared/src/schemas.js`) field for field, so a confused call --
a confidence of 1.5, a one-word rationale, nine affected services -- is refused at the MCP
boundary with a message naming the field, instead of coming back as an opaque 400 from Express
three seconds later. The docstrings, the type hints and the output models are all written for
the model, because they are what it reads before it chooses.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StringConstraints
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import (
    MAX_ACTIONS,
    MAX_EVENT_BODY_CHARS,
    MAX_FINDINGS,
    MAX_INCIDENTS,
    MAX_TEXT_CHARS,
    MAX_TIMELINE_EVENTS,
    SEVLINE_URL,
)
from .models import (
    ActionDetail,
    ActionListResult,
    ActionProposed,
    CreatedIncident,
    DraftWritten,
    FindingWritten,
    IncidentListResult,
    IncidentSummary,
)
from .sevline import SevlineClient, SevlineError, SevlineUnavailable
from .summarize import (
    summarize_action,
    summarize_action_list,
    summarize_created_incident,
    summarize_incident,
    summarize_incident_list,
)

# Written into the MCP handshake. The agent sees it once, before any tool call, which is a
# cheaper place to put the permission model than repeating it in eight tool descriptions.
INSTRUCTIONS = """\
Sevline is the incident tracker humans use. It is the system of record: anything you want a
responder to see -- a finding, a proposed fix, a postmortem draft -- has to be written here, and
anything written here is permanent and attributed to Firebreak.

What you may do: open an incident, read incidents, post findings, propose an action, read an
action, draft a postmortem. That is the whole surface and it is all there is; there is no tool
here for changing an incident's status, taking command, approving or rejecting an action, or
writing the final postmortem. Those belong to the human responder on purpose. If a fix needs to
run, propose it and wait for the decision -- do not look for another way round.

Incidents are addressed by their key, e.g. 'INC-3'. Writes to a closed incident are refused.

Every write here is idempotent if you give it a key, and a retried tool call is the normal case:
  create_incident   idempotent on alert_fingerprint, while the matching incident is still open
  add_finding       idempotent on finding_id
  propose_action    idempotent on idempotency_key
  write_postmortem_draft  skipped when the stored draft is already identical
Use a key derived from the run and the content, not a random one, and re-send the same arguments
after a timeout rather than inventing a new key -- a new key asks a human to approve the same fix
twice.

Results are capped and summarised. Always read `truncated` and `note`.
"""


# Mirrors of the Zod constraints in packages/shared/src/schemas.js. `strip_whitespace` matches
# Zod's `z.string().trim()`, so " ok " is measured the way Sevline will measure it.
def _text(min_length: int, max_length: int) -> Any:
    return StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)


_INCIDENT_REF = Annotated[
    str,
    Field(description="The incident, as its key ('INC-3') or its id.", min_length=1, max_length=64),
]
_TITLE = Annotated[str, _text(5, 120)]
_FINDING_TITLE = Annotated[str, _text(3, 200)]
_SERVICE = Annotated[str, _text(1, 40)]
_KEY_TEXT = Annotated[str, _text(1, 200)]

_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)
# idempotent_hint tells the host a retry is safe, which is true of all four writes and is the
# property the instructions above lean on.
_WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)


class ActionItem(BaseModel):
    """One follow-up in a postmortem draft."""

    title: Annotated[str, _text(1, 200)]
    owner: Annotated[str, _text(0, 60)] = ""
    done: bool = False


def _fail(exc: Exception) -> ToolError:
    """Every failure reaches the agent as tool text it can act on, not a dead graph node."""
    return ToolError(str(exc))


def build_server(client: SevlineClient) -> MCPServer:
    """Build the server around an injected client, so a test can pass a fake one."""

    @contextlib.asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await client.aclose()

    mcp = MCPServer(
        name="mcp-sevline",
        title="Sevline (incident record)",
        version="0.1.0",
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )

    async def _resolve(ref: str) -> str:
        try:
            return await client.resolve_incident_id(ref)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc

    # --- reads -------------------------------------------------------------------------------

    @mcp.tool(title="List incidents", annotations=_READ_ONLY)
    async def list_incidents(
        status: Annotated[
            Literal["open", "investigating", "identified", "monitoring", "resolved", "closed"]
            | None,
            Field(None, description="'open' means investigating, identified or monitoring."),
        ] = None,
        severity: Annotated[Literal["SEV1", "SEV2", "SEV3", "SEV4"] | None, Field(None)] = None,
        q: Annotated[
            str | None,
            Field(
                None,
                description="Substring of the title, or an incident number.",
                max_length=100,
            ),
        ] = None,
        limit: Annotated[int, Field(10, ge=1, le=MAX_INCIDENTS)] = 10,
    ) -> IncidentListResult:
        """List incidents, newest first.

        Use this before opening an incident to check whether the same outage is already being
        worked on, and to find the key of an incident you were told about by name.
        """
        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        if severity:
            params["severity"] = severity
        if q:
            params["q"] = q
        try:
            payload = await client.list_incidents(**params)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        text = ", ".join(f"{k}={v}" for k, v in params.items() if k != "limit") or "none"
        return summarize_incident_list(payload, limit=limit, filter_text=text)

    @mcp.tool(title="Read one incident", annotations=_READ_ONLY)
    async def get_incident(
        incident: _INCIDENT_REF,
        max_findings: Annotated[
            int, Field(MAX_FINDINGS, ge=1, le=50, description="Raise only if truncated.")
        ] = MAX_FINDINGS,
        max_events: Annotated[int, Field(MAX_TIMELINE_EVENTS, ge=0, le=50)] = MAX_TIMELINE_EVENTS,
    ) -> IncidentSummary:
        """Read an incident's current state: severity, status, services, commander, the findings
        already posted and any action awaiting a decision.

        Read this before writing anything. It tells you which findings you have already posted
        (so you do not repeat them), whether a human has taken command, whether the incident is
        still writable, and `version`, which a human-facing write would need. The timeline is
        summarised to its last few events -- the full record is on the incident page.
        """
        incident_id = await _resolve(incident)
        try:
            # Two requests, issued together. The action list is the only authoritative source
            # of an action's current status: the timeline's `action_proposed` event says
            # "proposed" even for a tier 0 or 1 action, which starts `auto_approved`.
            payload, actions = await asyncio.gather(
                client.get_incident(incident_id), client.list_actions(incident_id)
            )
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_incident(
            payload,
            actions=actions.get("items", []),
            max_findings=max_findings,
            max_events=max_events,
            text_chars=MAX_TEXT_CHARS,
            event_body_chars=MAX_EVENT_BODY_CHARS,
        )

    @mcp.tool(title="List an incident's proposed actions", annotations=_READ_ONLY)
    async def list_actions(
        incident: _INCIDENT_REF,
        limit: Annotated[int, Field(MAX_ACTIONS, ge=1, le=50)] = MAX_ACTIONS,
    ) -> ActionListResult:
        """List every action proposed on an incident, newest first, with its current status.

        Call this before proposing a fix: if an equivalent action is already `proposed` the
        responder is being asked twice, and if one was `rejected` the reason tells you why.
        """
        incident_id = await _resolve(incident)
        try:
            payload = await client.list_actions(incident_id)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_action_list(
            payload, key=incident.strip().upper(), incident_id=incident_id, limit=limit
        )

    @mcp.tool(title="Read one action request", annotations=_READ_ONLY)
    async def get_action(
        action_id: Annotated[
            str, Field(description="The action id, from propose_action or list_actions.")
        ],
    ) -> ActionDetail:
        """Read one action request in full, including whether a responder has decided on it.

        `status` is the only thing that says whether a fix may run. 'proposed' means a human has
        not answered yet and nothing has happened; only 'approved' or 'auto_approved' clears it.
        Never infer approval from having proposed it.
        """
        try:
            payload = await client.get_action(action_id.strip())
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_action(payload, text_chars=MAX_TEXT_CHARS)

    # --- writes ------------------------------------------------------------------------------

    @mcp.tool(title="Open an incident", annotations=_WRITE)
    async def create_incident(
        title: _TITLE,
        severity: Literal["SEV1", "SEV2", "SEV3", "SEV4"],
        services: Annotated[
            list[_SERVICE],
            Field(description="Affected services, worst first.", min_length=1, max_length=8),
        ],
        description: Annotated[str, _text(0, 4000)] = "",
        alert_fingerprint: Annotated[
            _KEY_TEXT | None,
            Field(
                None,
                description="Alertmanager's fingerprint for the alert. With it this call is "
                "idempotent: the same alert arriving again returns the open incident instead "
                "of opening a second one. Always pass it when you have one.",
            ),
        ] = None,
    ) -> CreatedIncident:
        """Open a new incident in Sevline, attributed to Firebreak.

        Only open one if no incident covers this outage -- check list_incidents first. The
        incident starts `investigating` with no commander; moving it on is a responder's job,
        not yours. Check `created` in the result: false means a matching incident was already
        open and was returned instead.
        """
        body: dict[str, Any] = {
            "title": title,
            "severity": severity,
            "services": services,
            "description": description,
            # Fixed, not an argument: everything this server writes comes from Firebreak, and
            # letting the model claim `source: "human"` would forge the provenance.
            "source": "firebreak",
        }
        if alert_fingerprint:
            body["alertFingerprint"] = alert_fingerprint
        try:
            payload = await client.create_incident(body)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        return summarize_created_incident(payload)

    @mcp.tool(title="Post a finding", annotations=_WRITE)
    async def add_finding(
        incident: _INCIDENT_REF,
        finding_id: Annotated[
            Annotated[str, _text(1, 120)],
            Field(
                description="Your own id for this finding, e.g. 'f-metrics-cart-onset'. Re-posting "
                "the same id changes nothing, so a retried call cannot duplicate it. Actions cite "
                "these ids as evidence."
            ),
        ],
        kind: Literal["hypothesis", "evidence", "status"],
        title: _FINDING_TITLE,
        agent: Annotated[
            Annotated[str, _text(1, 60)],
            Field(description="Which agent you are: metrics, tracelog, change, knowledge, ..."),
        ],
        body: Annotated[
            str,
            _text(0, 8000),
            Field(description="The reasoning, with the numbers and timestamps it rests on."),
        ] = "",
        data: Annotated[
            dict[str, Any],
            Field(
                description="Structured evidence: the PromQL, the trace id, the flag name. The UI "
                "renders this, so keep it to facts a human would want to click.",
            ),
        ] = {},  # noqa: B006 - Pydantic validates per call; this default is never mutated
        confidence: Annotated[
            float | None, Field(None, ge=0, le=1, description="0 to 1. Omit if you cannot judge.")
        ] = None,
    ) -> FindingWritten:
        """Write one thing you learned onto the incident timeline, where a human can read it.

        A finding is the unit of evidence in this system: `evidence` for an observation, a
        `hypothesis` for a cause you think it points to, `status` for progress. Post the
        observation before the hypothesis and cite the observation's finding_id, because an
        action proposal is only as good as the evidence ids it names.
        """
        incident_id = await _resolve(incident)
        payload_body: dict[str, Any] = {
            "findingId": finding_id,
            "kind": kind,
            "title": title,
            "body": body,
            "data": data or {},
            "agent": agent,
        }
        if confidence is not None:
            payload_body["confidence"] = confidence
        try:
            payload = await client.add_finding(incident_id, payload_body)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        created = bool(payload.get("created"))
        return FindingWritten(
            key=incident.strip().upper(),
            incident_id=incident_id,
            finding_id=finding_id,
            created=created,
            note=(
                "Posted. Cite this finding_id in evidence_refs when you propose a fix."
                if created
                else f"{finding_id} was already on this incident, so nothing changed. "
                "This is what a safe retry looks like."
            ),
        )

    @mcp.tool(title="Propose a fix for a human to approve", annotations=_WRITE)
    async def propose_action(
        incident: _INCIDENT_REF,
        idempotency_key: Annotated[
            _KEY_TEXT,
            Field(
                description="Derive it from the run and the proposal, e.g. "
                "'run-7f2a:disable_flag:cartFailure'. Re-sending the same key returns the first "
                "proposal instead of asking a human to approve the same fix twice."
            ),
        ],
        action_type: Annotated[
            Annotated[str, _text(1, 80)],
            Field(description="A name from the remediation action catalog, e.g. 'disable_flag'."),
        ],
        tier: Annotated[
            Literal[0, 1, 2],
            Field(
                description="0 read-only, 1 reversible and narrow (runs automatically), "
                "2 risky (a responder must approve). Remediation re-derives this from its own "
                "catalog and will not trust yours, so claiming a lower tier gains nothing."
            ),
        ],
        rationale: Annotated[
            str,
            _text(10, 4000),
            Field(description="Why this fix, in terms a responder can check in under a minute."),
        ],
        params: Annotated[
            dict[str, Any],
            Field(description="Arguments for the catalog action."),
        ] = {},  # noqa: B006 - Pydantic validates per call; this default is never mutated
        evidence_refs: Annotated[
            list[Annotated[str, _text(1, 120)]],
            Field(
                description="finding_ids that make the case. A proposal with none is a guess.",
                max_length=50,
            ),
        ] = [],  # noqa: B006 - Pydantic validates per call; this default is never mutated
        blast_radius: Annotated[
            str, _text(0, 2000), Field(description="What else this touches if it goes wrong.")
        ] = "",
        undo_plan: Annotated[
            str, _text(0, 2000), Field(description="How to put it back, and how long that takes.")
        ] = "",
        dry_run: Annotated[
            dict[str, Any],
            Field(
                description="What a dry run showed: current value, what would change, "
                "the signal that would confirm it worked.",
            ),
        ] = {},  # noqa: B006 - Pydantic validates per call; this default is never mutated
    ) -> ActionProposed:
        """Propose one fix. This does NOT run anything.

        A tier 2 proposal appears on the incident page as a decision a responder has to make, and
        nothing happens until they make it -- poll get_action for the answer, and do not treat
        having proposed a fix as having it approved. Write the rationale, blast_radius and
        undo_plan for the person deciding at 3am: they are the whole basis of their decision.
        """
        incident_id = await _resolve(incident)
        body: dict[str, Any] = {
            "idempotencyKey": idempotency_key,
            "actionType": action_type,
            "params": params or {},
            "tier": tier,
            "rationale": rationale,
            "evidenceRefs": evidence_refs or [],
            "blastRadius": blast_radius,
            "undoPlan": undo_plan,
            "dryRun": dry_run or {},
        }
        try:
            payload = await client.create_action(incident_id, body)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        action = payload.get("action", {})
        created = bool(payload.get("created"))
        status = str(action.get("status", ""))
        if not created:
            note = (
                f"This idempotency_key already existed, so nothing was written. The existing "
                f"proposal is {status}."
            )
        elif status == "proposed":
            note = "Waiting on a responder. Nothing has run. Poll get_action for the decision."
        else:
            note = f"Auto-approved by policy at tier {action.get('tier')}; remediation runs it."
        return ActionProposed(
            key=incident.strip().upper(),
            incident_id=incident_id,
            action_id=str(action.get("id", "")),
            action_type=str(action.get("actionType", "")),
            tier=int(action.get("tier", tier)),
            status=status,
            created=created,
            note=note,
        )

    @mcp.tool(title="Write the postmortem draft", annotations=_WRITE)
    async def write_postmortem_draft(
        incident: _INCIDENT_REF,
        summary: Annotated[
            str, _text(0, 4000), Field(description="What happened, for someone who was asleep.")
        ],
        root_cause: Annotated[
            str, _text(0, 4000), Field(description="The cause, with the evidence that shows it.")
        ],
        impact: Annotated[
            str, _text(0, 4000), Field(description="Who was affected, for how long, how badly.")
        ] = "",
        action_items: Annotated[
            list[ActionItem],
            Field(
                description="Follow-ups. Each needs a title.",
                max_length=30,
            ),
        ] = [],  # noqa: B006 - Pydantic validates per call; this default is never mutated
    ) -> DraftWritten:
        """Write Firebreak's draft postmortem onto the incident.

        This is a draft, never the postmortem: a responder has to accept and save it, and only
        a human-written postmortem lets a SEV1 or SEV2 be closed. There is one draft per
        incident and writing replaces it, so send the whole thing, not an addition.
        """
        incident_id = await _resolve(incident)
        body: dict[str, Any] = {
            "summary": summary,
            "rootCause": root_cause,
            "impact": impact,
            "actionItems": [item.model_dump() for item in action_items],
            "generatedBy": "firebreak",
        }

        # Sevline's draft route is the one agent write with no idempotency key: it replaces the
        # whole `postmortemDraft` subdocument and appends a timeline event every time. Two
        # consequences are handled here rather than left to the agent.
        try:
            current = await client.get_incident(incident_id)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        stored = (current.get("incident") or {}).get("postmortemDraft") or {}

        # (1) Replacing an accepted draft wipes acceptedBy/acceptedAt, silently undoing a
        #     responder's decision. Refuse rather than clobber a human's work.
        if stored.get("acceptedAt"):
            raise ToolError(
                "a responder has already accepted the postmortem draft for this incident. "
                "Rewriting it would discard their acceptance, so this is refused. If the draft "
                "is wrong, post a finding saying so and let a human edit the postmortem."
            )

        # (2) A retried call with identical content would append a second "drafted" event to the
        #     timeline for no change. Compare first, so a retry is a no-op.
        unchanged = (
            all(
                stored.get(field) == body[field]
                for field in ("summary", "rootCause", "impact", "generatedBy")
            )
            and [
                {"title": i.get("title"), "owner": i.get("owner", ""), "done": bool(i.get("done"))}
                for i in stored.get("actionItems", []) or []
            ]
            == body["actionItems"]
        )

        if stored and unchanged:
            return DraftWritten(
                key=incident.strip().upper(),
                incident_id=incident_id,
                written=False,
                summary_chars=len(summary),
                action_items=len(action_items),
                note="The stored draft is already identical, so nothing was written. "
                "This is what a safe retry looks like.",
            )

        try:
            await client.write_postmortem_draft(incident_id, body)
        except (SevlineError, SevlineUnavailable) as exc:
            raise _fail(exc) from exc
        return DraftWritten(
            key=incident.strip().upper(),
            incident_id=incident_id,
            written=True,
            summary_chars=len(summary),
            action_items=len(action_items),
            note="Draft saved and shown on the incident page for a responder to accept. "
            "It is not the postmortem and cannot close the incident.",
        )

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        """Liveness, plus upstream state. Unlike the telemetry servers, Sevline is a hard
        dependency of this container, so `sevline_reachable: false` here is a real problem --
        it still does not fail liveness, because the useful signal is the difference between
        "this process is wedged" and "Sevline is down or my token was revoked"."""
        return JSONResponse(
            {
                "status": "ok",
                "sevline_url": SEVLINE_URL,
                "token_configured": client.has_token,
                "sevline_reachable": await client.reachable(),
            }
        )

    return mcp


def create_server() -> MCPServer:
    return build_server(SevlineClient())


def transport_security(host: str, port: int) -> TransportSecuritySettings:
    """Host-header allowlist.

    The SDK only turns DNS-rebinding protection on by itself when bound to localhost. We bind
    0.0.0.0 so other containers can reach us, which would silently leave it off, so the allowlist
    is set explicitly: the compose service name, and localhost for the debugging port mapping.
    """
    return TransportSecuritySettings(
        allowed_hosts=[f"{name}:*" for name in ("mcp-sevline", "localhost", "127.0.0.1")]
        + [host, f"{host}:{port}"],
        allowed_origins=[],  # No browser reaches this server; Caddy has no route to it.
    )
