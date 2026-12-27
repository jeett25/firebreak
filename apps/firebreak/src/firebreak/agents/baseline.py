"""The single-agent baseline (PROJECT.md section 8.4).

One agent, every tool, one brief, no fan-out and no division of labour. It exists so that the
evals can answer the question a multi-agent system has to answer honestly: *does the
architecture earn its complexity?* A project that ships five agents and never measures them
against one is making a claim it has not tested.

**What is held constant.** It runs the same two-phase machine as a specialist -- tools in
prose, then one schema-constrained report -- through the same `run_specialist` function, with
the same untrusted-output fence, the same truncation and the same citation guard. Its findings
are then ranked and turned into an action by the same `commander.rank` and `commander.propose`
calls, and it reaches a human through the same approval tail. The output contract is therefore
identical: same findings, same hypotheses with evidence ids, same catalog-validated proposal.

**What differs, and it is only this:** there is no plan, there is no fan-out, and there is no
specialist brief telling one agent to measure and another to read logs. One agent sees every
tool at once and decides for itself what to do with its budget.

**Two concessions, both stated because they weaken the comparison if hidden.** The baseline
gets the four specialists' combined tool budget rather than one specialist's, so it cannot lose
merely for being starved. And retrieval is exposed to it as a tool (`search_knowledge`),
because the Knowledge agent reaches the corpus through code rather than through MCP -- without
this the comparison would be measuring "has runbooks" rather than "has specialists".
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from firebreak import config
from firebreak.rag import retrieve

from .models import Meter
from .specialist import SpecialistResult, run_specialist

logger = logging.getLogger(__name__)

AGENT = "baseline"

BASELINE_BRIEF = """\
You are the only agent on this incident. There is no commander above you and no specialist
beside you: everything that gets found, you find, and nothing you do not look at gets looked
at.

You have every tool this system has. Between them they cover:
- metrics (PromQL: current values, ranges, what else is alerting),
- traces and logs (failing spans, the service dependency graph, log search),
- the change log and feature flags (what changed, when, and what it was before),
- and the runbook corpus (what has been written down about this symptom before).

How to spend a limited budget well:
1. Confirm the symptom is real and measure it, starting from the service the alert names.
2. Find out when it started, as precisely as the data allows.
3. Look for what changed just before that. In this environment the cause is usually a feature
   flag.
4. Check whether the failure is in the service itself or in something it calls.

Do not spread your calls evenly over the four areas out of fairness. Follow the evidence: if a
flag went on two minutes before onset, confirming that is worth more than three more metrics.
One tool call at a time, and read each result before choosing the next."""


class _SearchArgs(BaseModel):
    query: str = Field(description="What to look for, phrased as the documents would say it.")
    service: str = Field(
        default="",
        description="The service it is about, exactly as the alert names it. Empty if general.",
    )


def knowledge_tool(corpus_root: Any = None) -> StructuredTool:
    """Retrieval, as a tool the baseline can call.

    The Knowledge agent does not need this -- it calls `retrieve.search` directly, decides
    whether to search at all and may reformulate once. A single agent with no such scaffolding
    needs retrieval to look like every other tool it has, so this wraps the same pipeline and
    returns the same citations, which keeps a baseline finding traceable to the same passage a
    Knowledge finding would cite.
    """
    root = corpus_root or config.KNOWLEDGE_ROOT

    async def _search(query: str, service: str = "") -> str:
        hits = await retrieve.search(query, focus_service=service or None, corpus_root=root)
        if not hits:
            return "No passage in the corpus matched that query."
        blocks = []
        for hit in hits:
            blocks.append(f"[{hit.citation}] {hit.title}\n{hit.body}")
        return "\n\n".join(blocks)

    return StructuredTool.from_function(
        coroutine=_search,
        name="search_knowledge",
        description=(
            "Search the runbooks and the service catalog for what has been written about a "
            "symptom, a service or a dependency. Returns passages with citations."
        ),
        args_schema=_SearchArgs,
    )


async def run_baseline(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    tools: list[Any],
    server_of: Any,
    run_id: str,
    context: dict[str, Any],
    step_id: str,
    corpus_root: Any = None,
) -> SpecialistResult:
    """One agent, one pass. Returns the same result shape a specialist returns."""
    everything = [*tools, knowledge_tool(corpus_root)]

    # The retrieval tool comes from this process, not from an MCP server, so the registry
    # would label it "unknown" in the trace. Named here instead, because the UI shows the
    # server beside every tool call and "unknown" reads as a bug.
    def _server_of(tool_name: str) -> str:
        if tool_name == "search_knowledge":
            return "firebreak-rag"
        return server_of(tool_name) if callable(server_of) else "unknown"

    logger.info(
        "single-agent baseline investigating",
        extra={
            "fields": {
                "run_id": run_id,
                "tools": len(everything),
                "budget": config.BASELINE_MAX_TOOL_CALLS,
            }
        },
    )
    return await run_specialist(
        agent=AGENT,
        meter=meter,
        model=model,
        model_name=model_name,
        tools=everything,
        server_of=_server_of,
        run_id=run_id,
        context=context,
        step_id=step_id,
        brief=BASELINE_BRIEF,
        max_calls=config.BASELINE_MAX_TOOL_CALLS,
        label="Investigating (single agent)",
    )
