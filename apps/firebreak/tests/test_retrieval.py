"""Retrieval: fusing two arms, weighting by relatedness and freshness, and budgeting a prompt.

These are the functions that decide what an agent is shown, and all of them are pure -- the
embedding model and Postgres sit either side of them. The properties below are the reasons the
hybrid design exists; nothing else in the system states them.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from firebreak.rag.graph import neighbours_from_jaeger
from firebreak.rag.retrieve import (
    NEIGHBOUR_WEIGHT,
    POSTMORTEM_HALF_LIFE_DAYS,
    Hit,
    apply_context,
    as_context,
    fuse,
)

NOW = datetime(2026, 12, 28, tzinfo=UTC)


def row(doc_id, service="payment", doc_type="runbook", title="Payment", doc_date=None):
    return {
        "id": doc_id,
        "source": f"runbooks/{doc_id}.md",
        "doc_type": doc_type,
        "service": service,
        "title": title,
        "section": "Symptoms",
        "body": "The error ratio climbs above five percent.",
        "doc_date": doc_date,
    }


def hit(doc_id, *, service="payment", doc_type="runbook", score=1.0, doc_date=None, body="x"):
    made = Hit(
        id=doc_id,
        source=f"runbooks/{doc_id}.md",
        doc_type=doc_type,
        service=service,
        title="Payment",
        section="Symptoms",
        body=body,
        doc_date=doc_date,
    )
    made.score = score
    return made


class TestFusion:
    def test_a_document_both_arms_found_beats_one_arms_favourite(self):
        # The property the whole hybrid design is buying. `b` is second in both arms; `a` is
        # first in one arm and absent from the other.
        fused = fuse({"lexical": [row("a"), row("b")], "dense": [row("c"), row("b")]})
        assert fused[0].id == "b"

    def test_rank_order_within_one_arm_is_preserved(self):
        fused = fuse({"lexical": [row("a"), row("b"), row("c")]})
        assert [h.id for h in fused] == ["a", "b", "c"]

    def test_each_arm_that_found_a_document_is_recorded(self):
        # Shown in the UI and used when explaining why something was retrieved.
        fused = fuse({"lexical": [row("a")], "dense": [row("a")]})
        assert fused[0].ranks == {"lexical": 1, "dense": 1}

    def test_no_arms_and_empty_arms_both_give_nothing(self):
        assert fuse({}) == []
        assert fuse({"lexical": [], "dense": []}) == []

    def test_a_document_is_not_duplicated_when_both_arms_return_it(self):
        fused = fuse({"lexical": [row("a")], "dense": [row("a")]})
        assert len(fused) == 1


class TestContextWeighting:
    def test_a_neighbours_document_is_weighted_down_against_the_focus_service(self):
        hits = [hit("neighbour", service="checkout", score=1.0), hit("focus", score=1.0)]
        ordered = apply_context(
            hits, focus_service="payment", neighbour_services=["checkout"], now=NOW
        )
        assert ordered[0].id == "focus"
        assert ordered[1].score == NEIGHBOUR_WEIGHT

    def test_the_focus_services_own_document_is_not_weighted_down(self):
        [only] = apply_context(
            [hit("focus", score=1.0)],
            focus_service="payment",
            neighbour_services=["payment", "checkout"],
            now=NOW,
        )
        assert only.score == 1.0

    def test_a_runbook_does_not_decay_with_age(self):
        # A runbook does not become less true. Decaying it would bury stable advice under
        # whatever was written most recently.
        old = hit("old", doc_date=NOW - timedelta(days=5 * 365), score=1.0)
        [only] = apply_context([old], focus_service=None, neighbour_services=[], now=NOW)
        assert only.score == 1.0

    def test_a_postmortem_halves_over_the_half_life(self):
        fresh = hit("fresh", doc_type="postmortem", doc_date=NOW, score=1.0)
        aged = hit(
            "aged",
            doc_type="postmortem",
            doc_date=NOW - timedelta(days=POSTMORTEM_HALF_LIFE_DAYS),
            score=1.0,
        )
        ordered = apply_context([aged, fresh], focus_service=None, neighbour_services=[], now=NOW)
        assert ordered[0].id == "fresh"
        assert abs(ordered[1].score - 0.5) < 0.01

    def test_a_postmortem_with_no_date_is_not_penalised(self):
        [only] = apply_context(
            [hit("undated", doc_type="postmortem", score=1.0)],
            focus_service=None,
            neighbour_services=[],
            now=NOW,
        )
        assert only.score == 1.0


class TestRenderingForAPrompt:
    def test_every_passage_carries_the_citation_an_agent_must_use(self):
        # A claim in a report has to be traceable to the document it came from.
        rendered = as_context([hit("a"), hit("b")])
        assert rendered.count("[") >= 2
        assert "Symptoms" in rendered

    def test_the_budget_is_hard(self):
        # The prompt has a size and the corpus does not.
        big = [hit(str(i), body="y" * 500) for i in range(20)]
        rendered = as_context(big, char_budget=1200)
        assert len(rendered) <= 1200 + 200  # the separators are added between kept blocks

    def test_nothing_matching_says_so_rather_than_returning_empty(self):
        # An empty string in a prompt reads as a missing variable; a sentence reads as a fact.
        assert "No runbook" in as_context([])


class TestServiceGraph:
    def test_neighbours_come_from_the_edges_in_both_directions(self):
        edges = [
            {"parent": "frontend", "child": "payment"},
            {"parent": "payment", "child": "postgres"},
            {"parent": "cart", "child": "redis"},
        ]
        found = set(neighbours_from_jaeger("payment", edges))
        assert "frontend" in found and "postgres" in found
        assert "redis" not in found

    def test_a_service_is_never_its_own_neighbour(self):
        edges = [{"parent": "payment", "child": "payment"}]
        assert "payment" not in neighbours_from_jaeger("payment", edges)

    def test_no_edges_is_no_neighbours(self):
        assert neighbours_from_jaeger("payment", []) == []
