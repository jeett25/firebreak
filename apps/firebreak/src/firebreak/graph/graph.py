"""Assembling the graph, and the checkpointer it saves itself into.

The shape:

    open_run -> plan -> (fan out: one specialist per dispatched agent) -> synthesise
             -> decide -> dry_run -> request_approval -> [await_decision]
             -> execute -> verify -> finish

and, for the single-agent baseline (`variant="single"`), the same graph with its head
replaced by one node:

    open_run -> investigate -> synthesise -> (as above)

`fan_out` is a conditional edge rather than a node, because an edge can return a list of
`Send` objects and a node cannot. That is where the parallelism is: one `Send` per
specialist, all running at once, joined by the `findings` reducer in `state.py`.

The tail from `decide` onwards is the human-in-the-loop path and lives in `approval.py`;
its docstring explains each boundary. Two structural notes belong here rather than there.
`await_decision` is where the graph **stops**: it calls `interrupt()`, LangGraph persists the
state and `ainvoke` returns, and the approval webhook resumes it with `Command(resume=...)`
minutes or hours later -- possibly in a different process, which is the reason `RunContext`
holds the live clients and the checkpoint holds only plain data. And `replan -> decide` is a
genuine cycle: a rejected proposal goes round once with the responder's reason in hand, which
is why the graph is compiled with a recursion limit rather than being a DAG.

The checkpointer shares the process's one psycopg pool instead of opening connections of its
own -- `AsyncPostgresSaver` accepts a pool in place of a connection, and on a machine with a
3.8 GB Docker budget a second pool is a real cost. `setup()` creates its own tables; Alembic
is told to ignore them (see migrations/env.py), because the library migrates them itself.
"""

from __future__ import annotations

import logging

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from firebreak.db import pool

from . import approval, nodes
from .state import IncidentState, RunContext

logger = logging.getLogger(__name__)

_checkpointer: AsyncPostgresSaver | None = None


async def open_checkpointer() -> AsyncPostgresSaver:
    """One saver for the process, on the shared pool, with its tables created."""
    global _checkpointer
    if _checkpointer is None:
        saver = AsyncPostgresSaver(pool.pool())  # type: ignore[arg-type]
        await saver.setup()
        _checkpointer = saver
        logger.info("langgraph checkpointer ready")
    return _checkpointer


def checkpointer_if_open() -> AsyncPostgresSaver | None:
    return _checkpointer


def build_graph(checkpointer: AsyncPostgresSaver | None = None, variant: str = "multi"):
    """Assemble one of the two graphs.

    `variant="single"` builds the baseline (PROJECT.md section 8.4): `open_run -> investigate
    -> synthesise`, where the multi-agent graph has `open_run -> plan -> fan out -> synthesise`.
    Everything from `synthesise` onwards is identical and assembled by the same code below --
    deliberately, because the evals compare the two and a difference anywhere else would make
    that comparison meaningless.
    """
    # Anything unrecognised used to fall through to the multi-agent graph, because the test
    # below was written as `if variant == "single"`. A typo in GRAPH_VARIANT would then run
    # multi while the report said single -- the eval would compare multi against multi and
    # conclude the architectures are indistinguishable. A wrong answer that looks like a
    # finding is worse than a crash, so this crashes.
    if variant not in ("multi", "single"):
        raise ValueError(f"unknown graph variant {variant!r}; expected 'multi' or 'single'")

    builder = StateGraph(IncidentState, context_schema=RunContext)

    builder.add_node("open_run", nodes.open_run)
    if variant == "single":
        builder.add_node("investigate", nodes.investigate)
    else:
        builder.add_node("plan", nodes.plan)
        # `specialist` is reached only through `Send`, so it has no incoming edge. Its
        # outgoing edge to `synthesise` is what joins the fan-out back together.
        builder.add_node("specialist", nodes.specialist)
    builder.add_node("synthesise", nodes.synthesise)
    builder.add_node("decide", nodes.decide)
    # The human-in-the-loop tail. See approval.py.
    builder.add_node("dry_run", approval.dry_run)
    builder.add_node("request_approval", approval.request_approval)
    builder.add_node("await_decision", approval.await_decision)
    builder.add_node("execute", approval.execute)
    builder.add_node("verify", approval.verify)
    builder.add_node("replan", approval.replan)
    builder.add_node("rejected", approval.rejected)
    builder.add_node("finish", nodes.finish)

    builder.add_edge(START, "open_run")
    if variant == "single":
        builder.add_edge("open_run", "investigate")
        builder.add_edge("investigate", "synthesise")
    else:
        builder.add_edge("open_run", "plan")
        builder.add_conditional_edges("plan", nodes.fan_out, ["specialist", "synthesise", "finish"])
        builder.add_edge("specialist", "synthesise")
    builder.add_edge("synthesise", "decide")
    builder.add_conditional_edges("decide", approval.after_decide, ["dry_run", "finish"])
    builder.add_conditional_edges("dry_run", approval.after_dry_run, ["request_approval", "finish"])
    builder.add_conditional_edges(
        "request_approval",
        approval.after_request_approval,
        ["await_decision", "execute", "finish"],
    )
    builder.add_conditional_edges(
        "await_decision", approval.after_await_decision, ["execute", "replan", "rejected"]
    )
    # The cycle: one more attempt with the responder's reason in front of the Commander.
    builder.add_edge("replan", "decide")
    builder.add_edge("rejected", "finish")
    builder.add_conditional_edges("execute", approval.after_execute, ["verify", "finish"])
    builder.add_edge("verify", "finish")
    builder.add_edge("finish", END)

    return builder.compile(
        checkpointer=checkpointer,
        name="firebreak" if variant != "single" else "firebreak-baseline",
    )
