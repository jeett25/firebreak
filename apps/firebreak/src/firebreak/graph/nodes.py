"""The graph's nodes.

Each one does a small, nameable thing and publishes what it did. The node boundaries are
also the checkpoint boundaries, so they are drawn where a run could sensibly be resumed:
after the plan, after the fan-out joins, after the proposal.

Every node that can fail catches its own failure and returns an escalation rather than
raising. A run that dies with a stack trace tells a responder nothing; a run that escalates
with partial findings tells them what is known and what to check.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import Send

from firebreak import config
from firebreak.agents import baseline, commander
from firebreak.agents.knowledge import AGENT as AGENT_KNOWLEDGE
from firebreak.agents.knowledge import run_knowledge
from firebreak.agents.models import BudgetExceeded, ModelUnavailable
from firebreak.agents.specialist import run_specialist
from firebreak.db import repo
from firebreak.events import bus
from firebreak.outbox import writes

from .state import IncidentState, RunContext, SpecialistTask

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _why_nothing(summaries: list[dict[str, Any]]) -> str:
    """One readable sentence from however many specialists came back empty.

    Identical reasons are collapsed with a count, and each is trimmed: a provider's 429 body
    is several hundred characters of billing advice, and three specialists hitting it produce
    three copies on the incident timeline.
    """
    reasons: dict[str, int] = {}
    for summary in summaries:
        reason = (summary.get("noEvidenceReason") or summary.get("error") or "").strip()
        if not reason:
            continue
        reasons[reason[:240]] = reasons.get(reason[:240], 0) + 1
    if not reasons:
        return "nothing"
    return "; ".join(
        reason if count == 1 else f"{reason} (x{count})" for reason, count in reasons.items()
    )


async def open_run(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Assemble what the agents are told, from the run's own rows.

    Read from Postgres rather than taken from the caller so that a resumed run reconstructs
    the same context, and so the eval runner can seed a run by writing rows.
    """
    run_id = state["run_id"]
    run = await repo.get_run(run_id)
    if run is None:
        raise RuntimeError(f"run {run_id} is not in the database")
    alerts = await repo.run_alerts(run_id)

    # A run can exist without its Sevline incident two ways: Sevline was down at intake, or
    # the process died between the two writes. Both were seen for real. Retried here because
    # this is the last moment before findings start being produced, and a finding with nowhere
    # to go sits in the outbox until somebody notices.
    if not run["sevline_incident_id"]:
        if await writes.attach_incident(runtime.context.sevline, run_id, run, alerts):
            run = await repo.get_run(run_id) or run
            logger.info(
                "attached a Sevline incident to a run that had none",
                extra={"fields": {"run_id": run_id, "key": run["sevline_key"]}},
            )
        else:
            logger.warning(
                "run has no Sevline incident; findings will queue in the outbox",
                extra={"fields": {"run_id": run_id}},
            )

    context = {
        "title": run["title"],
        "severity": run["severity"],
        "services": list(run["services"] or []),
        "now": _now(),
        "alerts": [
            {
                "status": alert["status"],
                "name": (alert["labels"] or {}).get("alertname", "alert"),
                "service": (alert["labels"] or {}).get("service_name")
                or (alert["labels"] or {}).get("service", ""),
                "startsAt": alert["starts_at"].isoformat() if alert["starts_at"] else "unknown",
                "summary": (alert["annotations"] or {}).get("summary", ""),
            }
            for alert in alerts
        ],
    }

    await repo.update_run(run_id, status="investigating")
    await bus.publish(
        run_id,
        "run",
        {
            "runId": run_id,
            "status": "investigating",
            "startedAt": run["started_at"].isoformat(),
            "model": {
                "commander": runtime.context.commander_model_name,
                "specialist": runtime.context.specialist_model_name,
            },
            "incident": run["sevline_key"] or "",
        },
    )
    return {
        "context": context,
        "sevline_incident_id": run["sevline_incident_id"] or "",
        "sevline_key": run["sevline_key"] or "",
        "status": "investigating",
    }


async def plan(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Ask the Commander what this investigation has to settle, and who to send."""
    run_id = state["run_id"]
    ctx = runtime.context
    step_id = "s-plan"
    await bus.publish(
        run_id,
        "step",
        {"id": step_id, "agent": "commander", "label": "Planning", "status": "running"},
    )
    try:
        written = await commander.plan(
            meter=ctx.meter,
            model=ctx.commander_model,
            model_name=ctx.commander_model_name,
            context=state["context"],
            specialists=ctx.available,
        )
    except (BudgetExceeded, ModelUnavailable) as exc:
        await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "failed"})
        return {
            "plan": None,
            "dispatched": [],
            "escalation": {
                "reason": "Firebreak could not plan this investigation.",
                "trigger": str(exc),
                "whatIsKnown": "nothing: the run stopped before any specialist ran",
                "whatToCheck": ["Whether Firebreak's model provider is reachable and funded."],
            },
            "status": "escalated",
        }

    # The Commander may only dispatch specialists this run actually has. A name outside the
    # list is dropped rather than attempted, and if it dispatches none, all of them run --
    # an incident with no investigation is the worse failure.
    dispatched = [agent for agent in written.dispatched if agent in ctx.available]
    if not dispatched:
        dispatched = list(ctx.available)

    payload = {
        "summary": written.summary,
        "steps": list(written.steps),
        "dispatched": dispatched,
    }
    await repo.update_run(run_id, plan=payload)
    await bus.publish(run_id, "plan", payload)
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "commander",
            "status": "done",
            "durationMs": int(ctx.meter.elapsed_seconds * 1000),
        },
    )
    await bus.publish(run_id, "cost", ctx.meter.snapshot())
    return {"plan": payload, "dispatched": dispatched}


def fan_out(state: IncidentState) -> list[Send] | str:
    """One `Send` per dispatched specialist: this is the parallel fan-out.

    Returning a list of `Send` is what makes LangGraph run the specialist node several times
    at once, each with its own payload, and join them through the `findings` reducer.
    """
    if state.get("escalation"):
        return "finish"
    dispatched = state.get("dispatched") or []
    if not dispatched:
        return "synthesise"
    return [
        Send(
            "specialist",
            SpecialistTask(
                run_id=state["run_id"],
                agent=agent,
                step_id=f"s-{agent}",
                context=state["context"],
                plan=state.get("plan"),
            ),
        )
        for agent in dispatched
    ]


async def specialist(task: SpecialistTask, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """One specialist. Runs in parallel with the others; returns its findings for the reducer."""
    ctx = runtime.context
    agent = task["agent"]
    context = dict(task["context"])
    context["plan"] = task.get("plan")

    # The knowledge specialist searches the local corpus rather than calling an MCP server, so it
    # takes a different path through the same contract: same SpecialistResult, same reducer, same
    # citation guard, no tools.
    if agent == AGENT_KNOWLEDGE:
        result = await run_knowledge(
            meter=ctx.meter,
            model=ctx.specialist_model,
            model_name=ctx.specialist_model_name,
            run_id=task["run_id"],
            context=context,
            step_id=task["step_id"],
            corpus_root=config.KNOWLEDGE_ROOT,
        )
    else:
        tools = await ctx.registry.for_agent(agent)
        result = await run_specialist(
            agent=agent,
            meter=ctx.meter,
            model=ctx.specialist_model,
            model_name=ctx.specialist_model_name,
            tools=tools,
            server_of=ctx.registry.server_of,
            run_id=task["run_id"],
            context=context,
            step_id=task["step_id"],
        )

    # Persisted and queued as they are produced, not at the end: a run that dies during
    # synthesis has still put its evidence in front of a human.
    for finding in result.findings:
        await repo.save_finding(finding, task["run_id"])
        await bus.publish(task["run_id"], "finding", finding)
        await writes.queue_finding(task["run_id"], finding)

    return {
        "findings": result.findings,
        "specialist_summaries": [
            {
                "agent": agent,
                "summary": result.summary,
                "noEvidenceReason": result.no_evidence_reason,
                "error": result.error,
                "toolCalls": len(result.tool_call_ids),
            }
        ],
    }


async def investigate(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """The single-agent baseline's one investigating node (PROJECT.md section 8.4).

    It stands where `plan` plus the fan-out plus four specialists stand in the multi-agent
    graph, and it is the only place the two graphs differ. Everything downstream -- the
    ranking, the proposal, the approval tail -- is shared, which is what makes the comparison
    a comparison of architectures rather than of pipelines.

    Its findings are persisted and queued exactly as a specialist's are, so a baseline run
    looks the same on the incident page and in the eval report.
    """
    run_id = state["run_id"]
    ctx = runtime.context
    step_id = "s-baseline"
    tools = await ctx.registry.for_agent(baseline.AGENT)
    result = await baseline.run_baseline(
        meter=ctx.meter,
        model=ctx.specialist_model,
        model_name=ctx.specialist_model_name,
        tools=tools,
        server_of=ctx.registry.server_of,
        run_id=run_id,
        context=state["context"],
        step_id=step_id,
        corpus_root=config.KNOWLEDGE_ROOT,
    )
    for finding in result.findings:
        await repo.save_finding(finding, run_id)
        await bus.publish(run_id, "finding", finding)
        await writes.queue_finding(run_id, finding)

    # A plan is published even though the baseline makes none, because the UI's panel leads
    # with it and a blank where the plan goes reads as a run that failed before it started.
    # It says what actually happened rather than inventing a plan after the fact.
    plan_payload = {
        "summary": "Single-agent baseline: one agent with every tool, no plan and no fan-out.",
        "steps": [f"{len(tools) + 1} tools available", result.summary or "investigating"],
        "dispatched": [baseline.AGENT],
    }
    await repo.update_run(run_id, plan=plan_payload)
    await bus.publish(run_id, "plan", plan_payload)

    return {
        "plan": plan_payload,
        "dispatched": [baseline.AGENT],
        "findings": result.findings,
        "specialist_summaries": [
            {
                "agent": baseline.AGENT,
                "summary": result.summary,
                "noEvidenceReason": result.no_evidence_reason,
                "error": result.error,
                "toolCalls": len(result.tool_call_ids),
            }
        ],
    }


async def synthesise(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Rank the causes the findings actually support."""
    run_id = state["run_id"]
    ctx = runtime.context
    # Deduplicated by id: two specialists running in parallel can pick the same finding id,
    # and the Commander must not be shown the same observation twice and read it as two.
    # Postgres already rejects the duplicate, so only the in-memory list needs this.
    findings = list({f["id"]: f for f in (state.get("findings") or [])}.values())
    step_id = "s-rank"
    await bus.publish(
        run_id,
        "step",
        {"id": step_id, "agent": "commander", "label": "Ranking hypotheses", "status": "running"},
    )

    if not findings:
        await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "done"})
        return {
            "hypotheses": [],
            "headline": "No specialist produced a finding.",
            "escalation": {
                "reason": "No evidence was gathered, so there is nothing to conclude from.",
                "trigger": "every specialist returned empty",
                # Deduplicated and trimmed. Three specialists failing on one provider error
                # produce three copies of the same paragraph, and this text is shown to a
                # human on the incident timeline.
                "whatIsKnown": _why_nothing(state.get("specialist_summaries", [])),
                "whatToCheck": ["Whether the telemetry stack and the MCP servers are reachable."],
            },
        }

    try:
        ranking = await commander.rank(
            meter=ctx.meter,
            model=ctx.commander_model,
            model_name=ctx.commander_model_name,
            context=state["context"],
            findings=findings,
        )
    except (BudgetExceeded, ModelUnavailable) as exc:
        await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "failed"})
        return {
            "hypotheses": [],
            "headline": "",
            "escalation": {
                "reason": "Firebreak gathered evidence but could not synthesise it.",
                "trigger": str(exc),
                "whatIsKnown": "; ".join(f["title"] for f in findings[:6]),
                "whatToCheck": ["The findings below; they are complete, the conclusion is not."],
            },
        }

    hypotheses = [
        {
            "id": h.hypothesis_id,
            "cause": h.cause,
            "service": h.service,
            "category": h.category,
            "confidence": h.confidence,
            "evidenceIds": h.evidence_ids,
            "reasoning": h.reasoning,
        }
        for h in ranking.hypotheses
    ]
    await repo.update_run(run_id, hypotheses=hypotheses)
    await bus.publish(run_id, "hypotheses", hypotheses)
    await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "done"})
    await bus.publish(run_id, "cost", ctx.meter.snapshot())

    if hypotheses:
        # The leading hypothesis goes on the incident timeline as a finding of its own, so a
        # responder reading Sevline alone still sees the conclusion.
        await writes.queue_hypothesis(run_id, hypotheses[0], ranking.headline)
    return {"hypotheses": hypotheses, "headline": ranking.headline}


async def decide(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Propose one catalog action, or escalate."""
    run_id = state["run_id"]
    ctx = runtime.context
    if state.get("escalation"):
        return {}

    # Numbered, so a re-plan's step does not overwrite the first proposal's in the UI.
    attempt = int(state.get("replans", 0))
    step_id = "s-propose" if not attempt else f"s-propose-{attempt + 1}"
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": "commander",
            "label": "Choosing an action" if not attempt else "Choosing a different action",
            "status": "running",
        },
    )
    try:
        from firebreak.agents.schemas import RankedHypothesis, Ranking

        ranking = Ranking(
            headline=state.get("headline", ""),
            hypotheses=[
                RankedHypothesis(
                    hypothesis_id=h["id"],
                    cause=h["cause"],
                    service=h["service"],
                    category=h["category"],
                    confidence=h["confidence"],
                    evidence_ids=h["evidenceIds"],
                    reasoning=h["reasoning"],
                )
                for h in state.get("hypotheses", [])
            ],
        )
        outcome = await commander.propose(
            meter=ctx.meter,
            model=ctx.commander_model,
            model_name=ctx.commander_model_name,
            context=state["context"],
            findings=list({f["id"]: f for f in (state.get("findings") or [])}.values()),
            ranking=ranking,
            # Empty on the first pass. After a rejection, the action a responder refused and
            # the reason they gave, so the Commander answers the objection instead of
            # proposing the same fix again (see approval.replan).
            rejected=list(state.get("rejected_actions") or []),
        )
    except (BudgetExceeded, ModelUnavailable) as exc:
        await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "failed"})
        return {
            "escalation": {
                "reason": "Firebreak reached a conclusion but could not propose a fix.",
                "trigger": str(exc),
                "whatIsKnown": state.get("headline", ""),
                "whatToCheck": ["The ranked hypotheses above."],
            }
        }

    await bus.publish(run_id, "step", {"id": step_id, "agent": "commander", "status": "done"})
    await bus.publish(run_id, "cost", ctx.meter.snapshot())

    if outcome.proposal is not None:
        await repo.update_run(run_id, proposal=outcome.proposal)
        await bus.publish(run_id, "proposal", outcome.proposal)
        return {"proposed_action": outcome.proposal}
    return {"escalation": outcome.escalation}


async def finish(state: IncidentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Record how the run ended.

    Since Session 8 a run can reach here five ways, and the status has to tell them apart,
    because the next thing a responder does depends on which one it was:

    * **resolved** -- the fix ran and the recovery signal came back. The only clean ending.
    * **escalated** -- anything that needs a human: no evidence, a refused dry run, a
      rejection, an expiry, a failed verification, or a provider that ran out of quota. The
      escalation's own text says which.
    * **failed** -- set by the runner, not here: the run died.

    The run does *not* end at `awaiting_approval` any more. That state is set by
    `request_approval` and the graph then stops inside `await_decision`'s `interrupt()`,
    which means this node is never reached while a human is still being waited on.
    """
    run_id = state["run_id"]
    escalation = state.get("escalation")
    verification = state.get("verification") or {}
    verified = verification.get("actionStatus") == "verified"
    # No escalation means the whole path ran: proposed, approved, executed, verified. Every
    # other ending sets one, including a verification that failed.
    status = "escalated" if escalation else "resolved"

    if escalation:
        await repo.update_run(run_id, escalation=escalation)
        await writes.queue_escalation(run_id, escalation)
    await repo.finish_run(run_id, status)
    await bus.publish(
        run_id,
        "run",
        {
            "runId": run_id,
            "status": status,
            "headline": state.get("headline", ""),
            "findings": len(state.get("findings") or []),
            "actionRequestId": state.get("action_request_id", ""),
            "verified": verified,
        },
    )
    await bus.publish(run_id, "cost", runtime.context.meter.snapshot())
    logger.info(
        "run finished",
        extra={
            "fields": {
                "run_id": run_id,
                "status": status,
                "findings": len(state.get("findings") or []),
                "usd": round(runtime.context.meter.spend.usd, 4),
                "seconds": round(runtime.context.meter.elapsed_seconds, 1),
            }
        },
    )
    return {"status": status}
