"""The graph's state, and the runtime context that is deliberately not part of it.

`IncidentState` is everything the checkpointer persists, so everything in it is plain data:
a resumed run has to be rebuildable from Postgres alone. `findings` uses an `add` reducer
because the specialists fan out in parallel and each returns its own list -- without the
reducer the last one to finish would overwrite the others.

`RunContext` is the opposite: the model clients, the cost meter and the MCP registry, which
are per-process objects with open sockets. LangGraph's `context_schema` keeps them out of
the checkpoint, which is what we want -- a checkpoint containing a live HTTP client is a
checkpoint that cannot be resumed in another process.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from firebreak.agents.models import Meter


class IncidentState(TypedDict, total=False):
    """PROJECT.md section 8.3, as the graph actually uses it."""

    run_id: str
    sevline_incident_id: str
    sevline_key: str
    # Enough about the incident for an agent prompt, assembled once by the opening node.
    context: dict[str, Any]
    plan: dict[str, Any] | None
    dispatched: list[str]
    # Parallel writers, so a reducer rather than a plain list.
    findings: Annotated[list[dict[str, Any]], operator.add]
    specialist_summaries: Annotated[list[dict[str, Any]], operator.add]
    hypotheses: list[dict[str, Any]]
    headline: str
    proposed_action: dict[str, Any] | None
    # What remediation said about the proposal before a human was asked. On the approval card.
    dry_run: dict[str, Any] | None
    # The Sevline ActionRequest the run is paused on, and what came back when it was answered.
    action_request_id: str
    decision: dict[str, Any] | None
    execution: dict[str, Any] | None
    verification: dict[str, Any] | None
    # Actions a responder has already rejected, with their reasons. Fed back to the Commander
    # so a re-plan cannot propose the same fix again, which is the one thing a responder who
    # has just typed a reason would find insulting.
    rejected_actions: list[dict[str, Any]]
    replans: int
    escalation: dict[str, Any] | None
    status: str
    error: str


class SpecialistTask(TypedDict):
    """What one `Send` carries. The fan-out node builds one of these per specialist."""

    run_id: str
    agent: str
    step_id: str
    context: dict[str, Any]
    plan: dict[str, Any] | None


@dataclass
class RunContext:
    """Live objects for one run. Never checkpointed."""

    meter: Meter
    commander_model: Any
    specialist_model: Any
    commander_model_name: str
    specialist_model_name: str
    registry: Any
    # Only for attaching a missing incident in `open_run` and for creating the ActionRequest
    # a human is asked to approve. The agents never see it: they have no Sevline write path at
    # all (see firebreak/sevline.py), and the one synchronous write the graph makes is
    # explained in the route table there.
    sevline: Any = None
    # The A2A client for the remediation service. None means Firebreak can investigate and
    # propose but never execute, and the nodes say so rather than failing.
    remediation: Any = None
    # Which specialists this run may use at all. The Commander chooses from this list;
    # anything it names outside it is ignored rather than attempted.
    available: list[str] = field(default_factory=list)
