"""The Commander: plan, rank, propose.

Three schema-constrained calls, no tools. The Commander never queries anything -- it reads
what its specialists found and decides. That separation is the point of the architecture: the
agent that reads attacker-controllable telemetry is not the agent that chooses an action, and
the agent that chooses an action can only choose from a catalog.

`propose()` does one thing worth noticing. It validates the model's action against the
catalog itself, and if the parameters are wrong it does not repair them -- it escalates. A
proposal whose parameters had to be guessed at is a proposal nobody should approve.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from .catalog import NO_ACTION, tier_for, validate_params
from .models import Meter, call_structured
from .prompts import (
    commander_action_system,
    commander_plan_system,
    commander_ranking_system,
    escalation_system,
    rejected_block,
)
from .schemas import Escalation, InvestigationPlan, ProposedAction, Ranking

logger = logging.getLogger(__name__)


@dataclass
class ProposalOutcome:
    """Either a proposal worth a human's attention, or a reason there isn't one."""

    proposal: dict[str, Any] | None
    escalation: dict[str, Any] | None


def _alerts_block(context: dict[str, Any]) -> str:
    lines = [
        f"INCIDENT: {context.get('title', '')} ({context.get('severity', '')})",
        f"SERVICES: {', '.join(context.get('services', [])) or 'none named'}",
        f"NOW: {context.get('now', '')}",
        "",
        "ALERTS:",
    ]
    for alert in context.get("alerts", [])[:10]:
        lines.append(
            f"- [{alert.get('status', '')}] {alert.get('name', '')} on "
            f"{alert.get('service', '') or 'unknown'}, started {alert.get('startsAt', 'unknown')}"
            f"\n    {alert.get('summary', '') or 'no summary'}"
        )
    return "\n".join(lines)


def _findings_block(findings: list[dict[str, Any]]) -> str:
    """The findings, as the Commander is shown them.

    Not fenced as untrusted: these are its own specialists' structured reports, not raw tool
    output. The raw output never reaches the Commander at all -- which is the main reason the
    Commander is a separate agent rather than a final turn of one long conversation.
    """
    if not findings:
        return "(no findings were reported)"
    blocks = []
    for finding in findings:
        confidence = finding.get("confidence")
        blocks.append(
            f"[{finding['id']}] ({finding.get('agent', '?')}, {finding.get('kind', 'evidence')}"
            + (f", confidence {confidence:.2f}" if isinstance(confidence, int | float) else "")
            + f")\n  {finding.get('title', '')}\n  {finding.get('body', '')}"
        )
    return "\n\n".join(blocks)


async def plan(
    *, meter: Meter, model: Any, model_name: str, context: dict[str, Any], specialists: list[str]
) -> InvestigationPlan:
    return await call_structured(
        meter,
        model,
        InvestigationPlan,
        [
            SystemMessage(content=commander_plan_system(context.get("services", []), specialists)),
            HumanMessage(content=_alerts_block(context)),
        ],
        agent="commander",
        phase="plan",
        model_name=model_name,
    )


async def rank(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    context: dict[str, Any],
    findings: list[dict[str, Any]],
) -> Ranking:
    ranking = await call_structured(
        meter,
        model,
        Ranking,
        [
            SystemMessage(content=commander_ranking_system()),
            HumanMessage(
                content=(
                    f"{_alerts_block(context)}\n\nFINDINGS FROM YOUR SPECIALISTS:\n"
                    f"{_findings_block(findings)}"
                )
            ),
        ],
        agent="commander",
        phase="rank",
        model_name=model_name,
    )
    # A hypothesis citing an id no specialist produced is dropped. The prompt forbids it; this
    # is what makes the prohibition true.
    known = {finding["id"] for finding in findings}
    kept = []
    for hypothesis in ranking.hypotheses:
        cited = [eid for eid in hypothesis.evidence_ids if eid in known]
        if not cited:
            logger.info(
                "hypothesis dropped: no real evidence",
                extra={"fields": {"cause": hypothesis.cause[:120]}},
            )
            continue
        hypothesis.evidence_ids = cited
        kept.append(hypothesis)
    ranking.hypotheses = kept
    return ranking


async def propose(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    context: dict[str, Any],
    findings: list[dict[str, Any]],
    ranking: Ranking,
    rejected: list[dict[str, Any]] | None = None,
) -> ProposalOutcome:
    """Choose one catalog action, or escalate.

    `rejected` is empty on the first attempt and carries the actions a responder has already
    turned down, with their reasons, on a re-plan. A proposal that repeats a rejected action
    is refused here rather than being sent to a human twice (see `approval.replan`).
    """
    if not ranking.hypotheses:
        return ProposalOutcome(
            None,
            await _escalate(
                meter=meter,
                model=model,
                model_name=model_name,
                context=context,
                findings=findings,
                reason="no hypothesis survived with evidence behind it",
            ),
        )

    top = ranking.hypotheses[0]
    action = await call_structured(
        meter,
        model,
        ProposedAction,
        [
            SystemMessage(content=commander_action_system()),
            HumanMessage(
                content=(
                    f"{_alerts_block(context)}\n\n"
                    f"YOUR LEADING HYPOTHESIS: {top.cause} "
                    f"(service {top.service or 'unknown'}, confidence {top.confidence:.2f})\n"
                    f"  {top.reasoning}\n\n"
                    f"FINDINGS:\n{_findings_block(findings)}"
                    + (f"\n\n{rejected_block(rejected or [])}" if rejected else "")
                )
            ),
        ],
        agent="commander",
        phase="propose",
        model_name=model_name,
    )

    params = action.params.as_dict()
    if action.action_type == NO_ACTION:
        return ProposalOutcome(
            None,
            await _escalate(
                meter=meter,
                model=model,
                model_name=model_name,
                context=context,
                findings=findings,
                reason=f"the Commander proposed no action: {action.rationale}",
            ),
        )

    repeated = next(
        (
            item
            for item in (rejected or [])
            if item.get("actionType") == action.action_type
            and {k: str(v) for k, v in (item.get("params") or {}).items()} == params
        ),
        None,
    )
    if repeated is not None:
        # Belt and braces over the prompt rule. A model that proposes a rejected action again
        # is not going to be stopped by having been told not to, and a responder must not be
        # shown the same card twice.
        logger.warning(
            "the Commander re-proposed a rejected action",
            extra={"fields": {"action": action.action_type, "params": params}},
        )
        return ProposalOutcome(
            None,
            await _escalate(
                meter=meter,
                model=model,
                model_name=model_name,
                context=context,
                findings=findings,
                reason=(
                    f"the Commander proposed {action.action_type} again after it was rejected "
                    f"({repeated.get('reason', 'no reason recorded')}), so there is no second "
                    "fix to offer"
                ),
            ),
        )

    problems = validate_params(action.action_type, params)
    if problems:
        # Not repaired. A proposal whose parameters had to be guessed is one no responder
        # should be asked to approve.
        logger.warning(
            "proposal rejected by the catalog",
            extra={"fields": {"action": action.action_type, "problems": problems}},
        )
        return ProposalOutcome(
            None,
            await _escalate(
                meter=meter,
                model=model,
                model_name=model_name,
                context=context,
                findings=findings,
                reason=(
                    f"the proposed action {action.action_type!r} did not fit the catalog: "
                    + "; ".join(problems)
                ),
            ),
        )

    known = {finding["id"] for finding in findings}
    return ProposalOutcome(
        {
            "actionType": action.action_type,
            "params": params,
            # The tier comes from the catalog, never from the model. A model that could name
            # its own tier could name tier 1 and skip the human.
            "tier": tier_for(action.action_type),
            "rationale": action.rationale,
            "evidenceRefs": [ref for ref in action.evidence_refs if ref in known],
            "blastRadius": action.blast_radius,
            "undoPlan": action.undo_plan,
            "confidence": action.confidence,
            "hypothesisId": top.hypothesis_id,
            # Filled by the remediation service over A2A in Session 8. Stated as not-yet-run
            # rather than left absent, so the UI cannot mistake silence for success.
            "dryRun": {"status": "not_run", "note": "Dry run arrives with the A2A client."},
        },
        None,
    )


async def _escalate(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    context: dict[str, Any],
    findings: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    try:
        escalation = await call_structured(
            meter,
            model,
            Escalation,
            [
                SystemMessage(content=escalation_system()),
                HumanMessage(
                    content=(
                        f"{_alerts_block(context)}\n\nWHY THIS IS BEING ESCALATED: {reason}\n\n"
                        f"FINDINGS:\n{_findings_block(findings)}"
                    )
                ),
            ],
            agent="commander",
            phase="escalate",
            model_name=model_name,
        )
        return {
            "reason": escalation.reason,
            "trigger": reason,
            "whatIsKnown": escalation.what_is_known,
            "whatToCheck": escalation.what_to_check,
        }
    except Exception as exc:  # noqa: BLE001 - an escalation must always be produced
        logger.warning("could not write the escalation", extra={"fields": {"err": str(exc)[:300]}})
        return {
            "reason": reason,
            "trigger": reason,
            "whatIsKnown": "; ".join(f["title"] for f in findings[:5]) or "nothing conclusive",
            "whatToCheck": [],
        }
