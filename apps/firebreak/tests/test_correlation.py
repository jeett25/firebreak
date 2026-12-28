"""One fault, one investigation.

A broken dependency trips alerts all the way up its callers: a flag that breaks `payment`
breaks `checkout` too. Alertmanager groups by alert name and service, so those arrive as two
groups, and each used to open its own full investigation -- two sets of agents reaching the
same conclusion about one outage, at twice the cost, and a human looking at two incidents for
one problem. Measured: two runs for one injection cost 91,559 and 99,085 tokens, and the eval
scored only one of them.
"""

from __future__ import annotations

from typing import Any

import pytest

from firebreak import config
from firebreak.intake import consumer as C

OPEN_PAYMENT_RUN = {
    "id": "run_open",
    "group_key": '{}:{alertname="ServiceHighErrorRate", service_name="payment"}',
    "services": ["payment"],
}


def facts(services: list[str], group_key: str = "gk-new") -> dict[str, Any]:
    return {"services": services, "group_key": group_key}


@pytest.fixture
def intake(monkeypatch):
    """An Intake whose catalog and database are stubs. Returns (intake, calls)."""
    calls: dict[str, Any] = {}

    def make(*, neighbours: list[str], open_run: dict | None):
        monkeypatch.setattr(C.graph, "neighbours", lambda service, root: neighbours)

        async def fake_lookup(services, window):
            calls["services"] = services
            calls["window"] = window
            return open_run

        monkeypatch.setattr(C.repo, "open_run_for_related_services", fake_lookup)
        return C.Intake.__new__(C.Intake), calls

    return make


class TestJoiningAnOpenInvestigation:
    async def test_a_neighbours_alert_joins_the_run_already_under_way(self, intake):
        it, _ = intake(neighbours=["payment"], open_run=OPEN_PAYMENT_RUN)
        joined = await it._correlated_group_key(facts(["checkout"]))
        assert joined == OPEN_PAYMENT_RUN["group_key"]

    async def test_the_neighbours_are_looked_up_in_the_dependency_graph(self, intake):
        it, calls = intake(neighbours=["payment"], open_run=None)
        await it._correlated_group_key(facts(["checkout"]))
        # The alert's own service as well as its neighbours: two alert names for one service
        # (error rate and latency) are also one outage, and were also two runs.
        assert "checkout" in calls["services"] and "payment" in calls["services"]

    async def test_the_window_is_the_configured_one(self, intake):
        it, calls = intake(neighbours=[], open_run=None)
        await it._correlated_group_key(facts(["checkout"]))
        assert calls["window"] == config.ALERT_CORRELATION_WINDOW_SECONDS


class TestWhenItMustNotJoin:
    async def test_no_open_run_means_open_your_own(self, intake):
        it, _ = intake(neighbours=["payment"], open_run=None)
        assert await it._correlated_group_key(facts(["checkout"])) is None

    async def test_an_alert_for_the_runs_own_group_is_not_a_correlation(self, intake):
        # It is the ordinary attach path, and returning the key here would be a no-op that
        # reads in the log as though something clever happened.
        it, _ = intake(neighbours=["payment"], open_run=OPEN_PAYMENT_RUN)
        same = facts(["payment"], group_key=OPEN_PAYMENT_RUN["group_key"])
        assert await it._correlated_group_key(same) is None

    async def test_an_alert_with_no_service_opens_its_own_run(self, intake):
        # Nothing to correlate on. Guessing would merge unrelated outages.
        it, _ = intake(neighbours=[], open_run=OPEN_PAYMENT_RUN)
        assert await it._correlated_group_key(facts([])) is None

    async def test_an_unreadable_catalog_does_not_stop_intake(self, intake, monkeypatch):
        # Correlation is an optimisation. Losing the alert because a YAML file moved is not an
        # acceptable price for it.
        it, calls = intake(neighbours=[], open_run=None)

        def boom(service, root):
            raise FileNotFoundError("service-catalog.yaml")

        monkeypatch.setattr(C.graph, "neighbours", boom)
        assert await it._correlated_group_key(facts(["checkout"])) is None
        # It still asked, using the alert's own services.
        assert calls["services"] == ["checkout"]
