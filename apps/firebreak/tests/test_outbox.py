"""The outbox worker: every agent write to Sevline goes through it.

The worker exists so that a write survives Sevline being down. What matters is therefore not
the happy path but the four ways a row can end: delivered, retried later, given up on, or
dropped because it can never succeed. Getting the last one wrong is how four rows from
2026-12-23 sat `pending` after 107 attempts, looking on /health exactly like a write still in
flight.
"""

from __future__ import annotations

from typing import Any

import pytest

from firebreak.outbox import worker as W
from firebreak.sevline import SevlineError, SevlineUnavailable


class FakeRepo:
    """Records what the worker decided, instead of a database."""

    def __init__(self, run: dict[str, Any] | None):
        self.run = run
        self.delivered: list[int] = []
        self.failed: list[tuple[int, str, float | None]] = []

    async def get_run(self, _run_id):
        return self.run

    async def mark_delivered(self, row_id):
        self.delivered.append(row_id)

    async def mark_failed(self, row_id, reason, retry_in):
        self.failed.append((row_id, reason, retry_in))


class FakeSevline:
    def __init__(self, raises: Exception | None = None):
        self.raises = raises
        self.calls: list[tuple[str, Any]] = []

    async def _record(self, name, *args):
        self.calls.append((name, args))
        if self.raises:
            raise self.raises

    async def add_finding(self, incident_id, payload):
        await self._record("add_finding", incident_id, payload)

    async def add_note(self, incident_id, body):
        await self._record("add_note", incident_id, body)

    async def write_postmortem_draft(self, incident_id, payload):
        await self._record("write_postmortem_draft", incident_id, payload)


def row(kind="finding", *, attempts=1, payload=None, row_id=1):
    return {
        "id": row_id,
        "run_id": "run_x",
        "kind": kind,
        "attempts": attempts,
        "payload": payload if payload is not None else {"body": "something happened"},
    }


OPEN_RUN = {"status": "investigating", "sevline_incident_id": "abc123"}


@pytest.fixture
def patched(monkeypatch):
    """Swap the worker's module-level repo for a fake. Returns a factory."""

    def make(run=OPEN_RUN, raises=None):
        fake_repo = FakeRepo(run)
        monkeypatch.setattr(W, "repo", fake_repo)
        sevline = FakeSevline(raises)
        return W.OutboxWorker(sevline), fake_repo, sevline

    return make


class TestBackoff:
    def test_it_grows_with_the_attempt(self):
        assert W.backoff_seconds(1) < W.backoff_seconds(5)

    def test_it_is_capped(self):
        # Otherwise an outage long enough pushes the next try past the heat death.
        assert W.backoff_seconds(40) <= W.MAX_BACKOFF * 1.3

    def test_it_is_jittered(self):
        # A Sevline restart must not meet every queued row at the same instant.
        seen = {W.backoff_seconds(3) for _ in range(20)}
        assert len(seen) > 1


class TestDelivery:
    async def test_a_finding_is_delivered_and_marked(self, patched):
        w, repo, sevline = patched()
        assert await w.deliver(row("finding")) is True
        assert repo.delivered == [1] and not repo.failed
        assert sevline.calls[0][0] == "add_finding"

    @pytest.mark.parametrize(
        ("kind", "method"),
        [
            ("finding", "add_finding"),
            ("note", "add_note"),
            ("postmortem_draft", "write_postmortem_draft"),
        ],
    )
    async def test_each_kind_reaches_its_own_endpoint(self, patched, kind, method):
        w, _, sevline = patched()
        await w.deliver(row(kind))
        assert sevline.calls[0][0] == method

    async def test_an_unknown_kind_is_dropped_and_not_retried_for_ever(self, patched):
        w, repo, sevline = patched()
        assert await w.deliver(row("telepathy")) is True
        assert not sevline.calls
        assert repo.failed and repo.failed[0][2] is None  # no retry scheduled


class TestFailures:
    async def test_sevline_being_down_is_retried_later(self, patched):
        # The whole reason the outbox exists: this must not lose the write.
        w, repo, _ = patched(raises=SevlineUnavailable("connection refused"))
        assert await w.deliver(row()) is False
        assert not repo.delivered
        assert repo.failed[0][2] is not None  # a retry was scheduled

    async def test_a_permanent_refusal_is_dropped_loudly(self, patched):
        # 422 because `retryable` is derived from the status: a validation error is refused
        # identically for ever, so retrying it is a loop.
        w, repo, _ = patched(
            raises=SevlineError(422, "validation_failed", "evidence_refs must be a list")
        )
        assert await w.deliver(row()) is True
        assert repo.failed[0][2] is None

    async def test_a_retryable_error_is_retried_until_the_ceiling(self, patched):
        # 503 is retryable by the same rule: >= 500 or 429.
        w, repo, _ = patched(raises=SevlineError(503, "server_error", "Sevline is restarting"))
        assert await w.deliver(row(attempts=1)) is False
        assert repo.failed[-1][2] is not None

    async def test_past_the_ceiling_it_gives_up(self, patched):
        w, repo, _ = patched(raises=SevlineError(503, "server_error", "Sevline is restarting"))
        assert await w.deliver(row(attempts=W.MAX_ATTEMPTS)) is True
        assert repo.failed[-1][2] is None
        assert "gave up" in repo.failed[-1][1]


class TestRowsThatCanNeverSucceed:
    async def test_a_row_waits_while_its_run_is_still_open(self, patched):
        # Sevline was down at intake; `open_run` attaches an incident when it returns.
        w, repo, sevline = patched(run={"status": "investigating", "sevline_incident_id": ""})
        assert await w.deliver(row()) is False
        assert not sevline.calls
        assert repo.failed[0][2] is not None

    async def test_a_row_is_dropped_once_its_run_has_closed_without_an_incident(self, patched):
        # `open_run` is the only node that attaches an incident, and it has been and gone.
        # Retrying for ever makes /health report writes in flight that can never land.
        w, repo, sevline = patched(run={"status": "escalated", "sevline_incident_id": ""})
        assert await w.deliver(row()) is True
        assert not sevline.calls
        assert repo.failed[0][2] is None
        assert "never" in repo.failed[0][1] or "can never succeed" in repo.failed[0][1]

    async def test_a_row_whose_run_vanished_is_dropped(self, patched):
        w, repo, _ = patched(run=None)
        assert await w.deliver(row()) is True
        assert repo.failed[0][2] is None
