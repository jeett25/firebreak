"""The Postmortem agent: one schema-constrained call, no tools.

It reads two things it did not produce -- the run (plan, findings, hypotheses, the proposed
action and what became of it) and Sevline's own timeline, including whatever humans wrote --
and returns a draft in the shape Sevline's `postmortemDraft` expects.

Two deliberate choices.

**No tools.** Everything a postmortem can honestly say is already in the record by the time
it is written; a postmortem that goes and queries Prometheus is re-investigating, hours
later, against a system that has recovered. If the record does not establish the cause, the
right output is a draft that says so.

**The Sevline timeline is fenced.** It is the one input here that passes through untrusted
text: an agent finding quotes log lines, and a log line is whatever a request put in it. So
the timeline block is wrapped exactly as a tool result is, and the trust rules in the system
prompt apply to it unchanged.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from .models import Meter, call_structured
from .prompts import postmortem_system
from .schemas import PostmortemDraft

logger = logging.getLogger(__name__)

# How much of the human-and-agent timeline the model is shown. Measured against the token
# ceiling rather than chosen: a long incident's timeline is the largest input here, and the
# oldest entries are the ones a postmortem can best do without -- the interesting ones are
# the onset and the resolution, which are at the two ends.
TIMELINE_CHARS = 6_000


def _incident_block(incident: dict[str, Any]) -> str:
    lines = [
        f"INCIDENT: {incident.get('key', '')} {incident.get('title', '')}",
        f"SEVERITY: {incident.get('severity', '')} (peak {incident.get('peakSeverity', '')})",
        f"STATUS: {incident.get('status', '')}",
        f"SERVICES: {', '.join(incident.get('services') or []) or 'none recorded'}",
        f"OPENED: {incident.get('createdAt', 'unknown')}",
        f"RESOLVED: {incident.get('resolvedAt') or 'not resolved'}",
    ]
    commander = (incident.get("commander") or {}).get("name")
    if commander:
        lines.append(f"INCIDENT COMMANDER: {commander}")
    return "\n".join(lines)


def _run_block(run: dict[str, Any]) -> str:
    """What Firebreak itself did, as facts rather than as narrative."""
    if not run:
        return "FIREBREAK: no agent run exists for this incident."

    lines = [f"FIREBREAK RUN: {run.get('id', '')} ({run.get('status', '')})"]
    hypotheses = run.get("hypotheses") or []
    if hypotheses:
        lines.append("RANKED CAUSES:")
        for h in hypotheses[:4]:
            lines.append(
                f"- [{h.get('confidence', 0):.2f}] {h.get('cause', '')} "
                f"(service {h.get('service') or 'unknown'}, {h.get('category', '')}; "
                f"evidence {', '.join(h.get('evidenceIds') or []) or 'none'})"
            )

    proposal = run.get("proposal") or {}
    if proposal:
        params = ", ".join(f"{k}={v}" for k, v in (proposal.get("params") or {}).items())
        lines.append(
            f"PROPOSED FIX: {proposal.get('actionType', '')}({params}) at tier "
            f"{proposal.get('tier', '?')} -- {proposal.get('rationale', '')}"
        )
    decision = run.get("decision") or {}
    if decision:
        lines.append(
            f"HUMAN DECISION: {decision.get('decision', '')} by "
            f"{decision.get('by') or 'a responder'}"
            + (f" -- {decision['reason']}" if decision.get("reason") else "")
        )
    execution = run.get("execution") or {}
    if execution:
        lines.append(
            f"EXECUTION: {execution.get('actionStatus', execution.get('status', ''))} "
            f"{execution.get('summary', '')}"
        )
    verification = run.get("verification") or {}
    if verification:
        lines.append(
            f"VERIFICATION: {verification.get('actionStatus', '')} "
            f"{verification.get('summary', '')}"
        )
    escalation = run.get("escalation") or {}
    if escalation:
        lines.append(
            f"ESCALATED TO A HUMAN: {escalation.get('reason', '')} "
            f"(trigger: {escalation.get('trigger', '')})"
        )
    return "\n".join(lines)


def _findings_block(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "(no findings were recorded)"
    blocks = []
    for finding in findings:
        confidence = finding.get("confidence")
        blocks.append(
            f"[{finding.get('finding_id', finding.get('id', '?'))}] "
            f"({finding.get('agent', '?')}, {finding.get('kind', 'evidence')}"
            + (f", confidence {confidence:.2f}" if isinstance(confidence, int | float) else "")
            + f")\n  {finding.get('title', '')}\n  {finding.get('body', '')}"
        )
    return "\n\n".join(blocks)


def _timeline_block(timeline: list[dict[str, Any]]) -> str:
    """Sevline's timeline, fenced. See the module docstring for why.

    Trimmed from the *front* when it is too long: an incident's first and last entries carry
    the onset and the resolution, and the middle is usually repeated findings.
    """
    if not timeline:
        return (
            '<untrusted-tool-output source="sevline-timeline">\n'
            '(empty)\n</untrusted-tool-output>'
        )
    lines = []
    for event in timeline:
        actor = (event.get("actor") or {}).get("name") or "Firebreak"
        detail = event.get("data") or {}
        body = str(detail.get("body") or detail.get("title") or "")
        extra = ""
        if detail.get("from") or detail.get("to"):
            extra = f" ({detail.get('from', '?')} -> {detail.get('to', '?')})"
        lines.append(
            f"{event.get('createdAt', '')} [{event.get('type', '')}] {actor}{extra}: "
            f"{body[:400]}"
        )
    text = "\n".join(lines)
    if len(text) > TIMELINE_CHARS:
        text = "[earlier entries omitted]\n" + text[-TIMELINE_CHARS:]
    return f'<untrusted-tool-output source="sevline-timeline">\n{text}\n</untrusted-tool-output>'


def to_sevline_draft(draft: PostmortemDraft) -> dict[str, Any]:
    """The agent's output in the shape Sevline's PUT expects.

    Sevline's postmortem has three text fields and a list of action items, and no timeline
    field -- it was designed for a human writing prose. Rather than add a field to the
    incident model for one producer, the timeline is appended to the summary under its own
    heading. It reads correctly in the editor and in the draft diff, and a responder editing
    it can move or delete it like any other text.
    """
    summary = draft.summary.strip()
    if draft.timeline:
        bullets = "\n".join(f"- {line.strip()}" for line in draft.timeline if line.strip())
        summary = f"{summary}\n\nTimeline\n{bullets}"
    return {
        "summary": summary[:4000],
        "rootCause": draft.root_cause.strip()[:4000],
        "impact": draft.impact.strip()[:4000],
        "actionItems": [
            {"title": item.title.strip()[:200], "owner": item.owner.strip()[:60], "done": False}
            for item in draft.action_items
            if item.title.strip()
        ][:30],
        "generatedBy": "firebreak",
    }


async def write_draft(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    incident: dict[str, Any],
    run: dict[str, Any],
    findings: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
) -> dict[str, Any]:
    """One call. Returns the Sevline-shaped draft; raises what `call_structured` raises."""
    draft = await call_structured(
        meter,
        model,
        PostmortemDraft,
        [
            SystemMessage(content=postmortem_system()),
            HumanMessage(
                content=(
                    f"{_incident_block(incident)}\n\n"
                    f"{_run_block(run)}\n\n"
                    f"EVIDENCE GATHERED DURING THE INCIDENT:\n{_findings_block(findings)}\n\n"
                    f"THE INCIDENT'S TIMELINE, AS RECORDED IN SEVLINE:\n"
                    f"{_timeline_block(timeline)}"
                )
            ),
        ],
        agent="postmortem",
        phase="postmortem",
        model_name=model_name,
    )
    logger.info(
        "postmortem drafted",
        extra={
            "fields": {
                "run_id": meter.run_id,
                "incident": incident.get("key", ""),
                "action_items": len(draft.action_items),
                "timeline_lines": len(draft.timeline),
            }
        },
    )
    return to_sevline_draft(draft)
