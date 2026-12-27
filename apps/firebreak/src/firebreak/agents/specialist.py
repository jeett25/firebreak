"""One specialist, in two phases.

Groq states that structured outputs and tool use cannot be combined in a single call. That
constraint turns out to produce a better agent than the single-call version would have been,
so it is worth saying what the two phases are:

1. **Work.** The model is bound to its MCP tools and left to investigate, in prose, for up to
   its tool budget. Prose is the right medium here: this phase is thinking, and a model made
   to emit a rigid schema while it is still deciding what to query spends its attention on
   the schema.
2. **Report.** A fresh, schema-constrained call is given the transcript of phase 1 and asked
   for findings with evidence ids. Nothing but the transcript carries over, so the report is
   written from what the tools actually returned rather than from what the model said about
   them while it was working.

The split also puts the citation burden in the right place: the report call can see the
call_ids, so a finding that cites one is citing something real.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from firebreak import config
from firebreak.events import bus

from .loop import ToolPhase, run_tools
from .models import BudgetExceeded, Meter, call_structured
from .prompts import SPECIALIST_BRIEFS, report_request, specialist_system
from .schemas import SpecialistReport

logger = logging.getLogger(__name__)


@dataclass
class SpecialistResult:
    agent: str
    findings: list[dict[str, Any]]
    summary: str
    no_evidence_reason: str
    tool_call_ids: list[str]
    error: str = ""


def _brief(context: dict[str, Any]) -> str:
    """What the specialist is told about the incident. Facts only -- no interpretation, or
    three specialists all investigate the Commander's guess instead of the alert."""
    lines = [
        f"INCIDENT: {context.get('title', '')}",
        f"SEVERITY: {context.get('severity', '')}",
        f"SERVICES NAMED BY THE ALERTS: {', '.join(context.get('services', [])) or 'none'}",
        f"NOW: {context.get('now', '')}",
        "",
        "ALERTS:",
    ]
    for alert in context.get("alerts", [])[:8]:
        lines.append(
            f"- [{alert.get('status', '')}] {alert.get('name', '')} "
            f"started {alert.get('startsAt', 'unknown')} "
            f"({alert.get('summary', '') or 'no summary'})"
        )
    plan = context.get("plan") or {}
    if plan.get("summary"):
        lines += ["", f"THE COMMANDER'S PLAN: {plan['summary']}"]
        for step in plan.get("steps", [])[:6]:
            lines.append(f"  - {step}")
    return "\n".join(lines)


async def run_specialist(
    *,
    agent: str,
    meter: Meter,
    model: Any,
    model_name: str,
    tools: list[Any],
    server_of: Any,
    run_id: str,
    context: dict[str, Any],
    step_id: str,
    brief: str | None = None,
    max_calls: int | None = None,
    label: str | None = None,
) -> SpecialistResult:
    """Investigate, then report. Never raises for a model or tool failure: a specialist that
    fails returns an empty report with the reason, because one broken specialist must not
    take the run down with it.

    `brief`, `max_calls` and `label` are overridable because the single-agent baseline is the
    same two-phase machine with a different brief and a larger budget (see `baseline.py`).
    Sharing the function rather than copying it is what makes the comparison mean something:
    if the baseline loses, it is not because its loop was a worse loop.
    """
    label = label or {
        "metrics": "Measuring the symptom",
        "tracelog": "Reading traces and logs",
        "change": "Checking what changed",
    }.get(agent, f"Running {agent}")
    budget = config.AGENT_MAX_TOOL_CALLS if max_calls is None else max_calls

    await bus.publish(
        run_id, "step", {"id": step_id, "agent": agent, "label": label, "status": "running"}
    )
    started_ms = meter.elapsed_seconds * 1000

    phase = ToolPhase()
    try:
        system = specialist_system(
            agent, brief if brief is not None else SPECIALIST_BRIEFS.get(agent, ""), budget
        )
        phase = await run_tools(
            meter=meter,
            model=model,
            model_name=model_name,
            agent=agent,
            step_id=step_id,
            run_id=run_id,
            tools=tools,
            messages=[SystemMessage(content=system), HumanMessage(content=_brief(context))],
            max_calls=budget,
            server_of=server_of,
        )
        report = await call_structured(
            meter,
            model,
            SpecialistReport,
            [
                SystemMessage(content=system),
                HumanMessage(
                    content=(
                        f"{report_request(agent, phase.stopped_on_budget, phase.tool_errors)}\n\n"
                        f"CONTEXT:\n{_brief(context)}\n\nTRANSCRIPT:\n{phase.transcript()}"
                    )
                ),
            ],
            agent=agent,
            phase="report",
            model_name=model_name,
        )
    except BudgetExceeded as exc:
        return await _finish(
            run_id,
            step_id,
            started_ms,
            meter,
            SpecialistResult(
                agent,
                [],
                "",
                f"the run's budget stopped this specialist: {exc}",
                phase.call_ids,
                error=str(exc),
            ),
        )
    except Exception as exc:  # noqa: BLE001 - one specialist's failure is not the run's
        logger.exception("specialist failed", extra={"fields": {"run_id": run_id, "agent": agent}})
        return await _finish(
            run_id,
            step_id,
            started_ms,
            meter,
            SpecialistResult(
                agent, [], "", f"this specialist failed: {exc}", phase.call_ids, error=str(exc)
            ),
        )

    known_calls = set(phase.call_ids)
    findings: list[dict[str, Any]] = []
    for reported in report.findings:
        # Drop invented citations rather than passing them on. A dangling evidence id looks
        # to a responder exactly like a real one until they click it.
        cited = [cid for cid in reported.tool_call_ids if cid in known_calls]
        findings.append(
            {
                "id": reported.finding_id[:120],
                "agent": agent,
                "kind": reported.kind
                if reported.kind in ("evidence", "hypothesis", "status")
                else "evidence",
                "title": reported.title[:200],
                "body": reported.body,
                "confidence": reported.confidence,
                "toolCallIds": cited,
                "data": {
                    "tools": sorted({r.tool for r in phase.records if r.call_id in cited}),
                    "uncitedToolCalls": [
                        cid for cid in reported.tool_call_ids if cid not in known_calls
                    ],
                },
            }
        )

    return await _finish(
        run_id,
        step_id,
        started_ms,
        meter,
        SpecialistResult(
            agent=agent,
            findings=findings,
            summary=report.summary,
            no_evidence_reason=report.no_evidence_reason,
            tool_call_ids=phase.call_ids,
        ),
    )


async def _finish(
    run_id: str, step_id: str, started_ms: float, meter: Meter, result: SpecialistResult
) -> SpecialistResult:
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": result.agent,
            "status": "failed" if result.error else "done",
            "durationMs": int(meter.elapsed_seconds * 1000 - started_ms),
            "findings": len(result.findings),
        },
    )
    await bus.publish(run_id, "cost", meter.snapshot())
    return result
