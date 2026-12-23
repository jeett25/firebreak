"""Assembling the graph, and the checkpointer it saves itself into.

The shape:

    open_run -> plan -> (fan out: one specialist per dispatched agent) -> synthesise
             -> decide -> finish

`fan_out` is a conditional edge rather than a node, because an edge can return a list of
`Send` objects and a node cannot. That is where the parallelism is: one `Send` per
specialist, all running at once, joined by the `findings` reducer in `state.py`.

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

from . import nodes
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


def build_graph(checkpointer: AsyncPostgresSaver | None = None):
    builder = StateGraph(IncidentState, context_schema=RunContext)

    builder.add_node("open_run", nodes.open_run)
    builder.add_node("plan", nodes.plan)
    # `specialist` is reached only through `Send`, so it has no incoming edge. Its outgoing
    # edge to `synthesise` is what joins the fan-out back together.
    builder.add_node("specialist", nodes.specialist)
    builder.add_node("synthesise", nodes.synthesise)
    builder.add_node("decide", nodes.decide)
    builder.add_node("finish", nodes.finish)

    builder.add_edge(START, "open_run")
    builder.add_edge("open_run", "plan")
    builder.add_conditional_edges("plan", nodes.fan_out, ["specialist", "synthesise", "finish"])
    builder.add_edge("specialist", "synthesise")
    builder.add_edge("synthesise", "decide")
    builder.add_edge("decide", "finish")
    builder.add_edge("finish", END)

    return builder.compile(checkpointer=checkpointer, name="firebreak")
