"""The Knowledge specialist: agentic retrieval over the runbooks and the service catalog.

Unlike the other specialists it calls no MCP server. Its "tools" are local: a query against the
chunks table, and its own judgement about whether the answer came back. The shape is

    decide what to ask  ->  retrieve  ->  judge  ->  (retrieve once more)  ->  report

and the single reformulation is a budget decision rather than a belief about how many it would
take. An agent allowed to reformulate freely will spend a whole day's rate limit discovering that
the corpus does not contain something, and the discovery is worth one call, not ten.

Retrieved passages are untrusted in exactly the way tool output is: a runbook is a document, and
`as_context` fences and cites it so a finding can be traced back. The corpus is ours, so the risk
is lower than with logs -- but the discipline is the same one, and making an exception here would
mean two rules for the same thing.
"""

from __future__ import annotations

import logging
import pathlib
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from firebreak.agents.models import BudgetExceeded, Meter, ModelUnavailable, call_structured
from firebreak.agents.prompts import (
    KNOWLEDGE_BRIEF,
    knowledge_judge_system,
    knowledge_query_system,
    knowledge_report_system,
)
from firebreak.agents.schemas import KnowledgeQuery, KnowledgeReport, RetrievalJudgement
from firebreak.agents.specialist import SpecialistResult, _brief
from firebreak.events import bus
from firebreak.rag import retrieve

logger = logging.getLogger(__name__)

AGENT = "knowledge"
# One reformulation. See the module docstring.
MAX_SEARCHES = 2


async def run_knowledge(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    run_id: str,
    context: dict[str, Any],
    step_id: str,
    corpus_root: pathlib.Path | str = "/app/knowledge",
) -> SpecialistResult:
    """Retrieve, judge, report. Never raises, for the same reason the other specialists do not:
    one specialist failing must not take the run with it."""
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": AGENT,
            "label": "Reading the runbooks",
            "status": "running",
        },
    )

    brief = _brief(context)
    searches: list[dict[str, Any]] = []
    hits: list[retrieve.Hit] = []

    try:
        plan = await call_structured(
            meter,
            model,
            KnowledgeQuery,
            [
                SystemMessage(content=knowledge_query_system(KNOWLEDGE_BRIEF)),
                HumanMessage(content=f"{brief}\n\nWhat should we search for?"),
            ],
            agent=AGENT,
            phase="query",
            model_name=model_name,
        )
        if not plan.should_search or not plan.query.strip():
            return await _finish(
                run_id,
                step_id,
                SpecialistResult(
                    agent=AGENT,
                    findings=[],
                    summary="",
                    no_evidence_reason="the incident was too unspecific to search for",
                    tool_call_ids=[],
                ),
            )

        query = plan.query.strip()
        focus = (plan.service or "").strip() or _first_service(context)

        for attempt in range(1, MAX_SEARCHES + 1):
            hits = await retrieve.search(
                query, focus_service=focus or None, corpus_root=corpus_root
            )
            call_id = f"t-{AGENT}-search-{attempt}"
            searches.append({"id": call_id, "query": query, "hits": len(hits)})
            await bus.publish(
                run_id,
                "tool_call",
                {
                    "id": call_id,
                    "agent": AGENT,
                    "server": "knowledge",
                    "tool": "search_runbooks",
                    "query": f"{query}" + (f"  (service={focus})" if focus else ""),
                    "ok": bool(hits),
                    "resultKind": "table",
                    "result": {
                        "columns": ["citation", "title", "section"],
                        "rows": [[h.citation, h.title, h.section] for h in hits],
                    },
                    "durationMs": 0,
                },
            )

            if attempt >= MAX_SEARCHES:
                break
            judgement = await call_structured(
                meter,
                model,
                RetrievalJudgement,
                [
                    SystemMessage(content=knowledge_judge_system()),
                    HumanMessage(
                        content=(
                            f"{brief}\n\nYOUR QUERY: {query}\n\n"
                            f"WHAT IT RETURNED:\n{retrieve.as_digest(hits)}"
                        )
                    ),
                ],
                agent=AGENT,
                phase="judge",
                model_name=model_name,
            )
            if judgement.is_sufficient or not judgement.better_query.strip():
                break
            query = judgement.better_query.strip()
            logger.info("knowledge reformulated", extra={"run_id": run_id, "query": query[:120]})

        if not hits:
            return await _finish(
                run_id,
                step_id,
                SpecialistResult(
                    agent=AGENT,
                    findings=[],
                    summary="",
                    no_evidence_reason="nothing in the runbooks or the catalog matched",
                    tool_call_ids=[s["id"] for s in searches],
                ),
            )

        report = await call_structured(
            meter,
            model,
            KnowledgeReport,
            [
                SystemMessage(content=knowledge_report_system()),
                HumanMessage(
                    content=(
                        f"{brief}\n\nPASSAGES RETRIEVED FROM THE CORPUS:\n\n"
                        f"{retrieve.as_context(hits)}\n\nWrite up what the corpus says."
                    )
                ),
            ],
            agent=AGENT,
            phase="report",
            model_name=model_name,
        )
    except (BudgetExceeded, ModelUnavailable) as exc:
        return await _finish(
            run_id,
            step_id,
            SpecialistResult(
                agent=AGENT,
                findings=[],
                summary="",
                no_evidence_reason=str(exc),
                tool_call_ids=[s["id"] for s in searches],
                error=str(exc),
            ),
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("knowledge specialist failed", extra={"run_id": run_id})
        return await _finish(
            run_id,
            step_id,
            SpecialistResult(
                agent=AGENT,
                findings=[],
                summary="",
                no_evidence_reason=f"the knowledge specialist failed: {exc}",
                tool_call_ids=[s["id"] for s in searches],
                error=str(exc),
            ),
        )

    # Citations are checked against what was actually retrieved, the same guard the other
    # specialists apply to tool call ids. A runbook citation that no search returned is an
    # invention, and an invented citation to a document that does exist is the most convincing
    # kind of wrong.
    allowed = {h.citation for h in hits}
    findings: list[dict[str, Any]] = []
    uncited: list[str] = []
    for item in report.findings:
        cited = [c for c in (item.citations or []) if c in allowed]
        uncited += [c for c in (item.citations or []) if c not in allowed]
        findings.append(
            {
                "id": item.finding_id,
                "agent": AGENT,
                "kind": "evidence",
                "title": item.title,
                "body": item.body,
                "confidence": item.confidence,
                "evidence": cited,
                "data": {"citations": cited, **({"uncited": uncited} if uncited else {})},
            }
        )
    if uncited:
        logger.warning(
            "knowledge cited passages it did not retrieve",
            extra={"run_id": run_id, "uncited": uncited[:5]},
        )

    return await _finish(
        run_id,
        step_id,
        SpecialistResult(
            agent=AGENT,
            findings=findings,
            summary=report.summary,
            no_evidence_reason=report.no_evidence_reason,
            tool_call_ids=[s["id"] for s in searches],
        ),
    )


def _first_service(context: dict[str, Any]) -> str:
    services = context.get("services") or []
    return str(services[0]) if services else ""


async def _finish(run_id: str, step_id: str, result: SpecialistResult) -> SpecialistResult:
    await bus.publish(
        run_id,
        "step",
        {
            "id": step_id,
            "agent": AGENT,
            "label": "Reading the runbooks",
            "status": "failed" if result.error else "done",
            "detail": result.summary or result.no_evidence_reason,
        },
    )
    for finding in result.findings:
        await bus.publish(run_id, "finding", finding)
    return result
