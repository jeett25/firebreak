"""The graph: its shape per variant, how it routes, and the key that makes a resume safe.

The nodes themselves each need a LangGraph `Runtime`, a checkpointer and a database, so what
is covered here is everything that decides *control flow* -- which is where the interesting
mistakes live. A routing function that sends a rejected proposal to `execute` would be a
catastrophe no model quality can rescue.
"""

from __future__ import annotations

from typing import Any

import pytest

from firebreak import config
from firebreak.graph import approval
from firebreak.graph.graph import build_graph
from firebreak.graph.nodes import _why_nothing, fan_out


def state(**over: Any) -> dict[str, Any]:
    base = {
        "run_id": "run_x",
        "context": {"services": ["payment"]},
        "plan": None,
        "dispatched": [],
        "replans": 0,
    }
    base.update(over)
    return base


class TestGraphShape:
    def test_the_multi_agent_graph_has_the_specialist_fan_out(self):
        compiled = build_graph(None, "multi")
        nodes = set(compiled.get_graph().nodes)
        assert "specialist" in nodes
        assert {"plan", "synthesise", "decide", "finish"} <= nodes

    def test_the_single_agent_baseline_has_no_fan_out(self):
        # The baseline is one agent with every tool, which is the whole point of the
        # comparison: if `specialist` survived here the two arms would not differ.
        compiled = build_graph(None, "single")
        nodes = set(compiled.get_graph().nodes)
        assert "specialist" not in nodes
        assert "investigate" in nodes

    def test_both_variants_reach_the_approval_gate(self):
        # Neither architecture may acquire a write path that skips the human.
        for variant in ("multi", "single"):
            nodes = set(build_graph(None, variant).get_graph().nodes)
            assert {"dry_run", "request_approval", "await_decision", "execute"} <= nodes, variant

    def test_an_unknown_variant_is_refused(self):
        with pytest.raises((ValueError, KeyError)):
            build_graph(None, "telepathic")


class TestFanOut:
    def test_one_send_per_dispatched_specialist(self):
        sends = fan_out(state(dispatched=["metrics", "change", "tracelog"]))
        assert len(sends) == 3
        assert {s.node for s in sends} == {"specialist"}
        assert [s.arg["agent"] for s in sends] == ["metrics", "change", "tracelog"]

    def test_each_specialist_is_handed_the_same_context(self):
        sends = fan_out(state(dispatched=["metrics", "change"]))
        assert all(s.arg["context"] == {"services": ["payment"]} for s in sends)

    def test_nothing_dispatched_goes_straight_to_synthesis(self):
        # Rather than fanning out to nobody and joining an empty reducer.
        assert fan_out(state(dispatched=[])) == "synthesise"

    def test_an_escalation_skips_the_investigation_entirely(self):
        # Already escalated: spending four specialists' budget to confirm it is pure waste.
        assert fan_out(state(dispatched=["metrics"], escalation={"reason": "no tools"})) == "finish"


class TestRouting:
    def test_a_proposal_goes_to_the_dry_run_before_anything_else(self):
        assert approval.after_decide(state(proposed_action={"actionType": "disable_flag"})) == (
            "dry_run"
        )

    def test_no_proposal_finishes(self):
        assert approval.after_decide(state()) == "finish"

    def test_a_failed_dry_run_never_reaches_a_human(self):
        assert approval.after_dry_run(state(escalation={"reason": "dry run failed"})) == "finish"

    def test_a_passing_dry_run_asks_for_approval(self):
        assert approval.after_dry_run(state()) == "request_approval"

    def test_a_low_tier_action_does_not_pause(self):
        # Policy already decided: tier 1 and below carry their decision in state.
        assert approval.after_request_approval(state(decision={"decision": "approve"})) == "execute"

    def test_anything_else_waits_for_a_human(self):
        assert approval.after_request_approval(state()) == "await_decision"

    def test_an_approval_executes_and_a_rejection_never_does(self):
        assert approval.after_await_decision(state(decision={"decision": "approve"})) == "execute"
        for verdict in ("reject", "", "maybe", "APPROVE"):
            assert (
                approval.after_await_decision(state(decision={"decision": verdict}, replans=99))
                != "execute"
            ), verdict

    def test_a_rejection_replans_until_the_cap_then_stops(self):
        rejected = {"decision": "reject"}
        assert approval.after_await_decision(state(decision=rejected, replans=0)) == "replan"
        assert (
            approval.after_await_decision(
                state(decision=rejected, replans=config.MAX_REPLANS_AFTER_REJECTION)
            )
            == "rejected"
        )

    def test_a_failed_execution_is_not_verified(self):
        assert approval.after_execute(state(escalation={"reason": "boom"})) == "finish"
        assert approval.after_execute(state()) == "verify"


class TestIdempotencyKey:
    PROPOSAL = {"actionType": "disable_flag", "params": {"flag": "paymentFailure"}}

    def test_the_same_proposal_twice_is_one_action_request(self):
        # What makes a resume after an interrupt safe: the node re-runs and must not open a
        # second ActionRequest for the same fix.
        first = approval.idempotency_key("run_x", self.PROPOSAL)
        second = approval.idempotency_key("run_x", dict(self.PROPOSAL))
        assert first == second

    def test_parameter_order_does_not_change_the_key(self):
        a = {"actionType": "x", "params": {"one": "1", "two": "2"}}
        b = {"actionType": "x", "params": {"two": "2", "one": "1"}}
        assert approval.idempotency_key("run_x", a) == approval.idempotency_key("run_x", b)

    def test_a_different_proposal_is_a_different_action_request(self):
        # After a rejection the Commander proposes something else, and that must not be
        # swallowed as a duplicate of the fix the human already turned down.
        changed = {"actionType": "disable_flag", "params": {"flag": "somethingElse"}}
        other_action = {"actionType": "restart_service", "params": {"flag": "paymentFailure"}}
        base = approval.idempotency_key("run_x", self.PROPOSAL)
        assert approval.idempotency_key("run_x", changed) != base
        assert approval.idempotency_key("run_x", other_action) != base

    def test_two_runs_never_share_a_key(self):
        assert approval.idempotency_key("run_a", self.PROPOSAL) != approval.idempotency_key(
            "run_b", self.PROPOSAL
        )


class TestEscalationWording:
    def test_it_says_which_specialists_came_back_empty(self):
        said = _why_nothing(
            [
                {"agent": "metrics", "noEvidenceReason": "Prometheus returned no series"},
                {"agent": "change", "error": "mcp-changes timed out"},
            ]
        )
        assert "no series" in said and "timed out" in said

    def test_identical_reasons_are_collapsed_with_a_count(self):
        # Three specialists hitting one 429 produced three copies of several hundred
        # characters of billing advice on the incident timeline.
        said = _why_nothing([{"error": "429 rate limit"} for _ in range(3)])
        assert "x3" in said and said.count("429") == 1

    def test_a_long_reason_is_trimmed(self):
        said = _why_nothing([{"error": "x" * 900}])
        assert len(said) <= 260

    def test_it_copes_with_no_summaries(self):
        assert isinstance(_why_nothing([]), str)
