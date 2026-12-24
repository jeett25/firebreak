"""Starting and supervising a run.

The runner is what the intake consumer calls. It owns the parts of a run that are not the
graph: building the per-run context, launching the graph as a background task so the alert
stream is never blocked on a model, keeping a handle on in-flight runs so shutdown is
orderly, and -- the part that matters most -- making sure a run that dies still ends in a
state a human can read.

`_supervise` is the net under all of it. Whatever goes wrong, the run is marked, an event is
published and a note is queued for the incident. A run that vanishes without a word is the
one outcome this system must never produce, because the responder's next move depends on
knowing whether anybody is looking.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from firebreak import config
from firebreak.agents.models import Meter, ModelUnavailable, build_chat_model
from firebreak.db import repo
from firebreak.events import bus
from firebreak.outbox import writes
from firebreak.telemetry import tracing
from firebreak.tools.mcp import AGENT_SERVERS, ToolRegistry

from .graph import build_graph, open_checkpointer
from .state import IncidentState, RunContext

logger = logging.getLogger(__name__)

# Session 6 ships three of the six agents in PROJECT.md section 8.4. TraceLog needs no new
# code -- its servers and brief are already here -- but it is listed in Session 7 together
# with Knowledge, so it is enabled by env rather than silently shipped early.
# Knowledge runs alongside the three telemetry specialists rather than before them. It costs no
# tool calls and its answer does not depend on theirs, so serialising it would add latency for
# nothing -- and the Commander ranks better with the runbooks' prior in front of it.
DEFAULT_SPECIALISTS = ("metrics", "change", "tracelog", "knowledge")


class Runner:
    """Holds the compiled graph and the tool registry for the process."""

    def __init__(self, registry: ToolRegistry, sevline: Any = None) -> None:
        self.registry = registry
        self.sevline = sevline
        self._graph: Any = None
        self._running: dict[str, asyncio.Task] = {}
        self._queued: dict[str, asyncio.Task] = {}
        self._slots: asyncio.Semaphore | None = None

    async def prepare(self) -> None:
        checkpointer = await open_checkpointer()
        self._graph = build_graph(checkpointer)

    def _slot_gate(self) -> asyncio.Semaphore:
        # Lazily, because a semaphore binds to the running loop.
        if self._slots is None:
            self._slots = asyncio.Semaphore(config.MAX_CONCURRENT_RUNS)
        return self._slots

    @property
    def in_flight(self) -> list[str]:
        return sorted(self._running)

    @property
    def waiting(self) -> list[str]:
        """Runs accepted but not yet started, because the concurrency cap is full."""
        return sorted(set(self._queued) - set(self._running))

    def specialists(self) -> list[str]:
        """Which specialists this process can actually run: dispatched only if the agent has
        at least one tool server configured, so a missing MCP URL means an agent that is
        absent rather than one that reports nothing."""
        available = []
        for agent in DEFAULT_SPECIALISTS:
            servers = AGENT_SERVERS.get(agent, ())
            if all(server in config.MCP_URLS for server in servers):
                available.append(agent)
        return available

    async def start(self, run_id: str) -> None:
        """Launch a run in the background. Returns as soon as it is scheduled."""
        if run_id in self._queued:
            logger.info("run already accepted", extra={"fields": {"run_id": run_id}})
            return
        task = asyncio.create_task(self._wait_then_run(run_id), name=f"run:{run_id}")
        self._queued[run_id] = task
        task.add_done_callback(lambda _t, rid=run_id: self._queued.pop(rid, None))

    async def _wait_then_run(self, run_id: str) -> None:
        """Hold a concurrency slot for the length of one run."""
        async with self._slot_gate():
            self._running[run_id] = asyncio.current_task()  # type: ignore[assignment]
            try:
                await self._supervise(run_id)
            finally:
                self._running.pop(run_id, None)

    async def stop(self) -> None:
        tasks = list(self._queued.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._queued.clear()
        self._running.clear()

    async def sweep(self) -> int:
        """Restart runs left mid-flight by a crash.

        A run whose row says `intake` or `investigating` while no task owns it was
        interrupted. The checkpointer means restarting it resumes rather than repeats: the
        nodes that finished are not run again.
        """
        resumed = 0
        for run in await repo.list_runs(limit=50):
            if run["status"] in ("intake", "investigating") and run["id"] not in self._queued:
                logger.info("resuming interrupted run", extra={"fields": {"run_id": run["id"]}})
                await self.start(run["id"])
                resumed += 1
        return resumed

    # --- the run itself ----------------------------------------------------------------

    async def _supervise(self, run_id: str) -> None:
        meter = Meter(run_id=run_id)
        try:
            context = await self._context(meter)
        except ModelUnavailable as exc:
            # No key, no provider: say so on the incident rather than failing quietly. This
            # is the first thing an owner hits on a fresh checkout, so it is worth a
            # sentence a human can act on.
            logger.error("no model available", extra={"fields": {"run_id": run_id}})
            await repo.update_run(
                run_id,
                escalation={
                    "reason": "Firebreak has no model configured, so it cannot investigate.",
                    "trigger": str(exc),
                    "whatIsKnown": "nothing: no agent ran",
                    "whatToCheck": ["GROQ_API_KEY in infra/.env, then restart firebreak."],
                },
            )
            await repo.finish_run(run_id, "escalated", str(exc))
            await bus.publish(run_id, "run", {"runId": run_id, "status": "escalated"})
            await writes.queue_note(
                run_id,
                "no-model",
                "Firebreak could not investigate: no model provider is configured.",
            )
            return

        try:
            with tracing.run_span(run_id):
                await self._graph.ainvoke(
                    IncidentState(run_id=run_id, findings=[], specialist_summaries=[]),
                    config={"configurable": {"thread_id": run_id}, "recursion_limit": 40},
                    context=context,
                )
        except asyncio.CancelledError:
            # Shutdown, not failure. The checkpoint stands and the startup sweep resumes it.
            logger.info("run cancelled mid-flight", extra={"fields": {"run_id": run_id}})
            raise
        except Exception as exc:  # noqa: BLE001 - the net under everything
            logger.exception("run failed", extra={"fields": {"run_id": run_id}})
            await repo.finish_run(run_id, "failed", f"{type(exc).__name__}: {exc}")
            await bus.publish(
                run_id,
                "error",
                {"runId": run_id, "message": f"The run failed: {type(exc).__name__}"},
            )
            await bus.publish(run_id, "run", {"runId": run_id, "status": "failed"})
            await writes.queue_note(
                run_id,
                "run-failed",
                f"Firebreak's investigation failed and stopped: {type(exc).__name__}: {exc}"[:2000],
            )

    async def _context(self, meter: Meter) -> RunContext:
        commander = build_chat_model(config.COMMANDER_MODEL)
        specialist = (
            commander
            if config.SPECIALIST_MODEL == config.COMMANDER_MODEL
            else build_chat_model(config.SPECIALIST_MODEL)
        )
        return RunContext(
            meter=meter,
            commander_model=commander,
            specialist_model=specialist,
            commander_model_name=config.COMMANDER_MODEL,
            specialist_model_name=config.SPECIALIST_MODEL,
            registry=self.registry,
            sevline=self.sevline,
            available=self.specialists(),
        )
