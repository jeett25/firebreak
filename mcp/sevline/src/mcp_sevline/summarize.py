"""Turn Sevline's API payloads into something small enough to put in a prompt.

Pure functions over plain data: no HTTP and no clock, so they can be exercised against a recorded
payload. GET /api/incidents/:id returns the incident plus its entire timeline, with every agent
finding nested inside its event and every actor populated. That grows for the life of the incident
and the agent re-reads it on every step of its run, so the cost is paid again and again.

What an agent asking "what is the state of this incident" actually needs is: can I still write to
it, who has command, which services, what has already been found (by id, so it can cite it), and
what is already proposed. The rest of the timeline is reduced to its last few lines. Every cap is
reported, because a silent truncation is how an agent posts the same finding twice.
"""

from typing import Any

from .models import (
    ActionDetail,
    ActionListResult,
    ActionSummary,
    CreatedIncident,
    FindingRef,
    IncidentListItem,
    IncidentListResult,
    IncidentSummary,
    Person,
    TimelineEntry,
)

# Verbatim from OPEN_ACTION_STATUSES in packages/shared/src/action.js: the statuses that still
# need something to happen. An earlier version of this file inferred the open proposals from the
# timeline's `action_proposed` events instead, which was wrong: a tier 0 or 1 action starts
# `auto_approved`, so the timeline said "proposed" for an action nobody has to approve.
OPEN_ACTION_STATUSES = frozenset(
    {"proposed", "auto_approved", "approved", "executing", "verification_failed"}
)


def trim(text: Any, limit: int) -> str | None:
    """Cut long free text at a word boundary and say so, rather than ending mid-sentence."""
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return f"{cut} ... (+{len(text) - len(cut)} chars)"


def _person(raw: Any) -> Person | None:
    if not isinstance(raw, dict) or not raw.get("name"):
        return None
    return Person(name=str(raw["name"]), role=str(raw.get("role", "")))


def _actor_name(raw: Any) -> str:
    return str(raw.get("name", "unknown")) if isinstance(raw, dict) else "unknown"


def _finding_from_event(event: dict[str, Any], *, body_chars: int) -> FindingRef:
    """A finding is stored as the event's `data`, exactly as the agent posted it."""
    data = event.get("data") or {}
    return FindingRef(
        finding_id=str(data.get("findingId", "")),
        kind=str(data.get("kind", "evidence")),
        title=str(data.get("title") or event.get("body") or ""),
        agent=str(data.get("agent", "unknown")),
        confidence=data.get("confidence"),
        at=str(event.get("createdAt", "")),
        body=trim(data.get("body"), body_chars),
    )


def _detail_of(event: dict[str, Any], *, body_chars: int) -> str | None:
    """A status move reads as "investigating -> identified"; everything else as its body."""
    move = " -> ".join(str(event[f]) for f in ("from", "to") if event.get(f))
    body = trim(event.get("body"), body_chars)
    if move and body:
        return f"{move}: {body}"
    return move or body


def summarize_incident(
    payload: dict[str, Any],
    *,
    actions: list[dict[str, Any]] | None = None,
    max_findings: int,
    max_events: int,
    text_chars: int,
    event_body_chars: int,
) -> IncidentSummary:
    incident = payload.get("incident", {})
    timeline = payload.get("timeline", []) or []

    findings_raw = [e for e in timeline if e.get("type") == "agent_finding"]
    others = [e for e in timeline if e.get("type") != "agent_finding"]

    # Keep the newest findings -- on a long run those are the ones still in play -- but hand
    # them back in the order they were written, which is how the reasoning reads.
    kept_findings = findings_raw[-max_findings:]

    open_actions = [
        _action_summary(a) for a in (actions or []) if str(a.get("status")) in OPEN_ACTION_STATUSES
    ]

    kept_events = others[-max_events:]

    draft = incident.get("postmortemDraft") or {}
    postmortem = incident.get("postmortem") or {}
    status = str(incident.get("status", ""))

    notes: list[str] = []
    if len(findings_raw) > len(kept_findings):
        notes.append(
            f"{len(findings_raw) - len(kept_findings)} older findings are not shown; "
            "raise max_findings or open the incident page for the full record"
        )
    if len(others) > len(kept_events):
        notes.append(f"{len(others) - len(kept_events)} earlier timeline events are not shown")
    if status == "closed":
        notes.append("this incident is closed and Sevline refuses every write to it")
    if draft.get("acceptedAt"):
        notes.append(
            "a responder has accepted the postmortem draft; writing it again would discard "
            "their acceptance, so write_postmortem_draft will refuse"
        )

    return IncidentSummary(
        key=str(incident.get("key", "")),
        incident_id=str(incident.get("id", "")),
        version=int(incident.get("version", 0)),
        title=str(incident.get("title", "")),
        description=trim(incident.get("description"), text_chars),
        severity=str(incident.get("severity", "")),
        peak_severity=str(incident.get("peakSeverity") or incident.get("severity", "")),
        status=status,
        ai_status=str(incident.get("aiStatus", "")),
        services=[str(s) for s in incident.get("services", []) or []],
        source=str(incident.get("source", "")),
        alert_fingerprint=incident.get("alertFingerprint"),
        commander=_person(incident.get("commander")),
        reported_by=_person(incident.get("reportedBy")),
        created_at=str(incident.get("createdAt", "")),
        resolved_at=incident.get("resolvedAt"),
        writable=status != "closed",
        has_postmortem=bool(postmortem.get("summary") or postmortem.get("rootCause")),
        has_postmortem_draft=bool(draft),
        draft_accepted=bool(draft.get("acceptedAt")),
        findings=[_finding_from_event(e, body_chars=text_chars) for e in kept_findings],
        findings_returned=len(kept_findings),
        findings_total=len(findings_raw),
        open_actions=open_actions,
        recent_events=[
            TimelineEntry(
                at=str(e.get("createdAt", "")),
                type=str(e.get("type", "")),
                actor=_actor_name(e.get("actor")),
                detail=_detail_of(e, body_chars=event_body_chars),
            )
            for e in kept_events
        ],
        events_returned=len(kept_events),
        events_total=len(others),
        truncated=len(findings_raw) > len(kept_findings) or len(others) > len(kept_events),
        note="; ".join(notes) or None,
    )


def summarize_incident_list(
    payload: dict[str, Any], *, limit: int, filter_text: str
) -> IncidentListResult:
    items = payload.get("items", []) or []
    kept = items[:limit]
    total = int(payload.get("total", len(items)))
    notes = []
    if total > len(kept):
        notes.append(f"{total - len(kept)} more incidents match; narrow with status, severity or q")
    if not kept:
        notes.append("nothing matched this filter")
    return IncidentListResult(
        filter=filter_text,
        incidents=[
            IncidentListItem(
                key=str(i.get("key", "")),
                incident_id=str(i.get("id", "")),
                title=str(i.get("title", "")),
                severity=str(i.get("severity", "")),
                status=str(i.get("status", "")),
                ai_status=str(i.get("aiStatus", "")),
                services=[str(s) for s in i.get("services", []) or []],
                created_at=str(i.get("createdAt", "")),
            )
            for i in kept
        ],
        incidents_returned=len(kept),
        incidents_total=total,
        truncated=total > len(kept),
        note="; ".join(notes) or None,
    )


def _action_summary(raw: dict[str, Any]) -> ActionSummary:
    return ActionSummary(
        action_id=str(raw.get("id", "")),
        action_type=str(raw.get("actionType", "")),
        tier=int(raw.get("tier", 0)),
        status=str(raw.get("status", "")),
        params=raw.get("params") or {},
        created_at=str(raw.get("createdAt", "")),
        decided_by=(_person(raw.get("decidedBy")).name if _person(raw.get("decidedBy")) else None),
        decision_reason=raw.get("decisionReason") or None,
    )


def summarize_action_list(
    payload: dict[str, Any], *, key: str, incident_id: str, limit: int
) -> ActionListResult:
    items = payload.get("items", []) or []
    kept = items[:limit]  # already newest first from the API
    return ActionListResult(
        key=key,
        incident_id=incident_id,
        actions=[_action_summary(a) for a in kept],
        actions_returned=len(kept),
        actions_total=len(items),
        truncated=len(items) > len(kept),
        note=(
            f"{len(items) - len(kept)} older actions are not shown"
            if len(items) > len(kept)
            else ("no action has been proposed on this incident yet" if not kept else None)
        ),
    )


def summarize_action(payload: dict[str, Any], *, text_chars: int) -> ActionDetail:
    raw = payload.get("action", {})
    base = _action_summary(raw)
    status = base.status
    if status == "proposed":
        note = "waiting on a responder. Nothing has run. Do not act as if this were approved."
    elif status in {"approved", "auto_approved"}:
        note = "cleared to run. Remediation executes it and reports the result, not this server."
    elif status == "rejected":
        note = "a responder rejected this. Read decision_reason before proposing anything similar."
    else:
        note = None
    return ActionDetail(
        **base.model_dump(),
        incident_id=str(raw.get("incident", "")),
        version=int(raw.get("version", 0)),
        rationale=trim(raw.get("rationale"), text_chars) or "",
        evidence_refs=[str(r) for r in raw.get("evidenceRefs", []) or []],
        blast_radius=trim(raw.get("blastRadius"), text_chars),
        undo_plan=trim(raw.get("undoPlan"), text_chars),
        dry_run=raw.get("dryRun") or {},
        result=raw.get("result"),
        note=note,
    )


def summarize_created_incident(payload: dict[str, Any]) -> CreatedIncident:
    incident = payload.get("incident", {})
    created = bool(payload.get("created"))
    return CreatedIncident(
        key=str(incident.get("key", "")),
        incident_id=str(incident.get("id", "")),
        version=int(incident.get("version", 0)),
        status=str(incident.get("status", "")),
        severity=str(incident.get("severity", "")),
        created=created,
        note=(
            f"Opened {incident.get('key')}. Post findings to it as you go."
            if created
            else f"{incident.get('key')} was already open for this alert fingerprint, so nothing "
            "was created. Add your findings to it instead of opening another incident."
        ),
    )
