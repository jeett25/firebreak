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

from langgraph.types import Command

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

    def __init__(
        self, registry: ToolRegistry, sevline: Any = None, remediation: Any = None
    ) -> None:
        self.registry = registry
        self.sevline = sevline
        self.remediation = remediation
        # One compiled graph per variant. Both are built at startup: compiling is cheap, and
        # discovering that the baseline graph does not compile when the first eval run needs
        # it would be discovering it at the worst moment.
        self._graphs: dict[str, Any] = {}
        self._running: dict[str, asyncio.Task] = {}
        self._queued: dict[str, asyncio.Task] = {}
        self._slots: asyncio.Semaphore | None = None

    async def prepare(self) -> None:
        checkpointer = await open_checkpointer()
        self._graphs = {
            "multi": build_graph(checkpointer, "multi"),
            "single": build_graph(checkpointer, "single"),
        }

    def graph_for(self, variant: str | None) -> Any:
        """The graph a run asked for. An unknown variant gets the multi-agent one, loudly."""
        name = (variant or "multi").lower()
        if name not in self._graphs and name:
            logger.warning(
                "unknown graph variant; using the multi-agent graph",
                extra={"fields": {"variant": name}},
            )
        return self._graphs.get(name) or self._graphs.get("multi")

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

    # --- resuming a paused run -------------------------------------------------------

    async def resume(self, run_id: str, decision: dict[str, Any]) -> bool:
        """Continue a run that is paused inside `await_decision`'s `interrupt()`.

        Called by the approval webhook, and by the expiry sweeper with a synthetic `expired`
        decision. Returns False when the run is not resumable, which the caller reports --
        a webhook that cheerfully returns 204 for a run it did nothing with is a webhook that
        hides a bug for weeks.

        Resuming does **not** re-run the investigation. `Command(resume=...)` hands the value
        to the waiting `interrupt()`, so the nodes that already finished stay finished; their
        results come from the checkpoint, not from the models again. That is the whole reason
        a human can take two hours to answer and the run costs nothing while they do.
        """
        if not self._graphs:
            logger.error(
                "cannot resume: the graph is not built", extra={"fields": {"run_id": run_id}}
            )
            return False
        if run_id in self._queued:
            logger.info(
                "run is already running; not resuming", extra={"fields": {"run_id": run_id}}
            )
            return False
        run = await repo.get_run(run_id)
        if run is None:
            return False
        if run["status"] not in ("awaiting_approval", "executing", "verifying"):
            logger.info(
                "run is not waiting on a decision; ignoring",
                extra={"fields": {"run_id": run_id, "status": run["status"]}},
            )
            return False

        task = asyncio.create_task(
            self._wait_then_resume(run_id, decision), name=f"resume:{run_id}"
        )
        self._queued[run_id] = task
        task.add_done_callback(lambda _t, rid=run_id: self._queued.pop(rid, None))
        return True

    async def _wait_then_resume(self, run_id: str, decision: dict[str, Any]) -> None:
        async with self._slot_gate():
            self._running[run_id] = asyncio.current_task()  # type: ignore[assignment]
            try:
                await self._supervise(run_id, resume=decision)
            finally:
                self._running.pop(run_id, None)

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

    async def _supervise(self, run_id: str, resume: dict[str, Any] | None = None) -> None:
        meter = Meter(run_id=run_id)
        run_row = await repo.get_run(run_id)
        # A run that paused for a human resumes here in a *new* process with a new meter. Left
        # at zero it published a cost event of $0.00 as its last word, so the UI's cost strip
        # dropped to nothing at the exact moment the run finished -- and, worse, the resumed
        # half got a fresh full budget. The spend so far is summed from `cost_events`, which is
        # the cumulative record. The wall clock is deliberately *not* carried over: the hours
        # an approval spent waiting for somebody to wake up are not time the agents worked.
        if resume is not None:
            spent = await repo.cost_total(run_id)
            meter.spend.tokens_in = int(spent["tokens_in"])
            meter.spend.tokens_out = int(spent["tokens_out"])
            meter.spend.usd = float(spent["usd"])
            meter.spend.calls = int(spent["calls"])
        variant = (run_row or {}).get("variant") or "multi"
        try:
            context = await self._context(meter, variant)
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

        # A resume hands the decision to the waiting `interrupt()`; a fresh start hands the
        # initial state. Both go through the same supervision, so a run that dies after an
        # approval is reported the same way as one that dies during the investigation.
        payload: Any = (
            Command(resume=resume)
            if resume is not None
            else IncidentState(
                run_id=run_id,
                findings=[],
                specialist_summaries=[],
                rejected_actions=[],
                replans=0,
            )
        )
        try:
            with tracing.run_span(run_id):
                result = await self.graph_for(variant).ainvoke(
                    payload,
                    config={"configurable": {"thread_id": run_id}, "recursion_limit": 40},
                    context=context,
                )
            # An interrupt is not an ending. `ainvoke` returns as soon as the graph pauses,
            # with `__interrupt__` in the result, and the run stays `awaiting_approval` until
            # a webhook resumes it. Logged so that a run which stops producing events can be
            # told apart from one that stopped working.
            if isinstance(result, dict) and result.get("__interrupt__"):
                logger.info(
                    "run paused for a human decision",
                    extra={
                        "fields": {
                            "run_id": run_id,
                            "action": (await repo.get_run(run_id) or {}).get(
                                "action_request_id", ""
                            ),
                        }
                    },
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

    async def _context(self, meter: Meter, variant: str = "multi") -> RunContext:
        """The per-run clients.

        The baseline runs every phase on one model (`BASELINE_MODEL`), because it is meant to
        be one agent: letting it borrow the larger Commander model for its synthesis while the
        specialists used the smaller one would mean the comparison measured two differences at
        once, and only one of them is the architecture.
        """
        commander_name = (
            config.BASELINE_MODEL if variant == "single" else config.COMMANDER_MODEL
        )
        specialist_name = config.BASELINE_MODEL if variant == "single" else config.SPECIALIST_MODEL
        commander = build_chat_model(commander_name)
        specialist = (
            commander if specialist_name == commander_name else build_chat_model(specialist_name)
        )
        return RunContext(
            meter=meter,
            commander_model=commander,
            specialist_model=specialist,
            commander_model_name=commander_name,
            specialist_model_name=specialist_name,
            registry=self.registry,
            sevline=self.sevline,
            remediation=self.remediation,
            available=self.specialists(),
        )
