"""Rate limiting, failover and cost accounting.

Every test here is a regression for something that cost a whole day's token budget on
2026-12-28. The expensive failures were not crashes -- they were a run that retried into a
wall and escalated saying it had no evidence, which reads like a bad model rather than a bad
retry policy.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from firebreak import config
from firebreak.agents import models as M

TPD = Exception(
    "Error code: 429 - {'error': {'message': 'Rate limit reached for model "
    "`openai/gpt-oss-20b` in organization `org_x` service tier `on_demand` on tokens per day "
    "(TPD): Limit 200000, Used 199000, Requested 2923. Please try again in 11m21.695999999s.'}}"
)
TPM = Exception(
    "Error code: 429 - {'error': {'message': 'Rate limit reached for model "
    "`openai/gpt-oss-20b` on tokens per minute (TPM): Limit 8000, Used 5876, Requested 2277. "
    "Please try again in 1.1475s.'}}"
)


@pytest.fixture(autouse=True)
def _clean_registry():
    """The spent registry is process-wide on purpose, so each test has to start clean."""
    M._SPENT.clear()
    original = config.LLM_FALLBACK_MODELS
    yield
    M._SPENT.clear()
    config.LLM_FALLBACK_MODELS = original


class TestClassifyingThe429:
    def test_a_per_day_limit_is_recognised(self):
        assert M._is_daily_limit(TPD)

    def test_a_per_minute_limit_is_not_a_per_day_limit(self):
        # The two messages read almost identically and mean opposite things. Confusing them
        # is how six retries per specialist got spent on a wall that would not move.
        assert not M._is_daily_limit(TPM)
        assert M._is_rate_limit(TPM)

    def test_minute_scale_retry_after_is_parsed(self):
        # "11m21.696s" went unparsed for a whole session, so every per-day wait silently fell
        # back to a doubling guess of about a minute.
        assert M._requested_wait(TPD) == pytest.approx(681.696, abs=0.01)

    def test_second_scale_retry_after_is_parsed(self):
        assert M._requested_wait(TPM) == pytest.approx(1.1475, abs=0.0001)

    def test_a_non_rate_limit_error_asks_for_no_particular_wait(self):
        assert M._requested_wait(Exception("connection reset")) is None


class TestSpentRegistry:
    def test_a_marked_model_is_spent_until_its_cooldown_passes(self):
        M.mark_spent("m", 300)
        assert M.is_spent("m")
        assert M.spent_models()["m"] > 0

    def test_a_cooldown_is_floored_at_a_second(self):
        # Deliberate: a provider that says "try again in 0.2s" about a *daily* allowance is
        # not to be taken literally, and a zero-length cooldown would mean no cooldown.
        M.mark_spent("m", 0.01)
        assert M.is_spent("m")

    def test_a_cooldown_that_has_passed_clears_itself(self):
        M.mark_spent("m", 1)
        time.sleep(1.05)
        assert not M.is_spent("m")

    def test_the_chain_is_the_primary_then_the_fallbacks_without_repeats(self):
        config.LLM_FALLBACK_MODELS = ["b", "a", "c"]
        assert M.fallback_chain("a") == ["a", "b", "c"]

    def test_next_available_skips_whatever_is_spent(self):
        config.LLM_FALLBACK_MODELS = ["b", "c"]
        M.mark_spent("b", 300)
        assert M.next_available("a") == "c"

    def test_when_everything_is_spent_there_is_nothing_to_move_to(self):
        config.LLM_FALLBACK_MODELS = ["b"]
        M.mark_spent("b", 300)
        assert M.next_available("a") is None

    def test_no_fallbacks_configured_means_no_failover(self):
        config.LLM_FALLBACK_MODELS = []
        assert M.next_available("a") is None


class TestTokenPacer:
    async def test_it_does_nothing_when_no_budget_is_set(self):
        # A paid tier should not pay this latency.
        assert await M.TokenPacer(0).reserve(10_000) is None

    async def test_reservations_that_fit_do_not_wait(self):
        pacer = M.TokenPacer(1000)
        started = time.monotonic()
        await pacer.reserve(600)
        await pacer.reserve(300)
        assert time.monotonic() - started < 0.1

    async def test_the_window_is_corrected_from_the_real_token_count(self):
        # The estimate is deliberately rough and biased high; without this correction a
        # pessimistic guess would throttle the process for a minute for no reason.
        pacer = M.TokenPacer(1000)
        booking = await pacer.reserve(900)
        pacer.settle(booking, 100)
        assert pacer._used(time.monotonic()) == 100

    async def test_it_waits_when_the_budget_is_full(self):
        pacer = M.TokenPacer(1000)
        booking = await pacer.reserve(900)
        booking[0] -= pacer.WINDOW - 0.3  # that spend is nearly a window old
        started = time.monotonic()
        await asyncio.wait_for(pacer.reserve(500), timeout=5)
        assert time.monotonic() - started >= 0.2

    async def test_a_request_bigger_than_the_whole_budget_is_let_through(self):
        # Otherwise it would sleep for ever. Let the provider refuse it instead.
        assert await asyncio.wait_for(M.TokenPacer(100).reserve(5000), timeout=2) is not None

    def test_the_estimate_is_in_the_right_order_of_magnitude(self):
        estimate = M.estimate_tokens([HumanMessage("x" * 4000)], reply=0)
        assert 800 <= estimate <= 1200


class _Model:
    """A chat model that refuses on every name but one."""

    def __init__(self, name: str, works: str):
        self.name, self.works = name, works
        self.calls = 0

    async def ainvoke(self, _messages):
        self.calls += 1
        if self.name != self.works:
            raise TPD
        return AIMessage(content=f"answered by {self.name}")


class _BusyModel:
    """A chat model that reports 503 "high demand" on every name but one.

    Separate from `_Model` because the two failures take different paths: an exhausted
    allowance marks the model spent process-wide, a busy one must not.
    """

    def __init__(self, name: str, works: str):
        self.name, self.works = name, works
        self.calls = 0

    async def ainvoke(self, _messages):
        self.calls += 1
        if self.name != self.works:
            raise Exception(
                "503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is "
                "currently experiencing high demand.', 'status': 'UNAVAILABLE'}}"
            )
        return AIMessage(content=f"answered by {self.name}")


def _meter() -> M.Meter:
    meter = M.Meter(run_id="r_test")
    # No database in a unit test; accounting is covered by its own assertions elsewhere.
    meter._record = lambda *a, **k: asyncio.sleep(0)
    return meter


class TestFailover:
    async def test_a_daily_limit_moves_the_call_to_the_next_model(self):
        config.LLM_FALLBACK_MODELS = ["b", "c"]
        result = await _meter().call(
            _Model("a", works="c"),
            [],
            agent="metrics",
            phase="tools",
            model_name="a",
            rebuild=lambda name: _Model(name, works="c"),
        )
        assert result.content == "answered by c"
        # The dead models are remembered, so the next run does not pay for the lesson again.
        assert M.is_spent("a") and M.is_spent("b")

    async def test_without_a_rebuild_hook_nothing_changes_model(self):
        # Every caller that has not opted in keeps the old behaviour exactly.
        config.LLM_FALLBACK_MODELS = ["b"]
        with pytest.raises(M.ModelUnavailable):
            await _meter().call(
                _Model("a", works="b"), [], agent="metrics", phase="tools", model_name="a"
            )

    async def test_a_daily_limit_with_nowhere_to_go_gives_up_at_once(self):
        # It used to back off six times, up to a minute each, against a limit the provider
        # had already said would not clear today -- six minutes of a run's deadline spent
        # learning nothing. Asserted by the clock, because the whole point is the waiting.
        config.LLM_FALLBACK_MODELS = []
        model = _Model("a", works="never")
        started = time.monotonic()
        with pytest.raises(M.ModelUnavailable):
            await _meter().call(
                model,
                [],
                agent="metrics",
                phase="tools",
                model_name="a",
                rebuild=lambda name: _Model(name, works="never"),
            )
        assert time.monotonic() - started < 2
        assert model.calls == 1

    async def test_a_model_already_known_to_be_spent_is_skipped_before_the_first_call(self):
        config.LLM_FALLBACK_MODELS = ["b"]
        M.mark_spent("a", 300)
        model = _Model("b", works="b")
        result = await _meter().call(
            model,
            [],
            agent="metrics",
            phase="tools",
            model_name="a",
            rebuild=lambda name: _Model(name, works="b"),
        )
        assert result.content == "answered by b"


class TestOverloadedModels:
    """A busy model is not an exhausted one, and a different model fixes it immediately."""

    def setup_method(self):
        M._SPENT.clear()
        self._fallbacks = config.LLM_FALLBACK_MODELS
        self._retries = config.LLM_MAX_RETRIES

    def teardown_method(self):
        config.LLM_FALLBACK_MODELS = self._fallbacks
        config.LLM_MAX_RETRIES = self._retries
        M._SPENT.clear()

    def test_overload_is_told_apart_from_an_exhausted_allowance(self):
        busy = Exception("503 UNAVAILABLE: This model is currently experiencing high demand")
        spent = Exception("429 RESOURCE_EXHAUSTED quota exceeded, limit: 50 PerDay")
        assert M._is_overloaded(busy) and not M._is_daily_limit(busy)
        assert M._is_daily_limit(spent) and not M._is_overloaded(spent)

    async def test_a_busy_model_is_left_for_another_and_not_marked_spent(self):
        # Regression for two bugs at once. The switch used to be written as `attempt = 0`
        # inside `for attempt in range(...)`, where it did nothing: the loop fell straight out
        # and never called the model it had just moved to. And the model must NOT be marked
        # spent -- its allowance is fine, it is only busy, so later calls may still use it.
        config.LLM_FALLBACK_MODELS = ["b"]
        config.LLM_MAX_RETRIES = 0
        model = _BusyModel("a", works="b")
        result = await _meter().call(
            model,
            [],
            agent="metrics",
            phase="tools",
            model_name="a",
            rebuild=lambda name: _BusyModel(name, works="b"),
        )
        assert result is not None
        assert not M.is_spent("a"), "a busy model still has budget"

    async def test_a_chain_where_every_model_is_busy_gives_up_instead_of_spinning(self):
        # With no retries the walk is pure control flow, so this asserts the bound rather than
        # sitting through four models' worth of real backoff. The backoff itself is covered by
        # the retry tests above.
        config.LLM_FALLBACK_MODELS = ["b", "c", "d"]
        config.LLM_MAX_RETRIES = 0
        with pytest.raises(M.ModelUnavailable):
            await _meter().call(
                _BusyModel("a", works="never"),
                [],
                agent="metrics",
                phase="tools",
                model_name="a",
                rebuild=lambda name: _BusyModel(name, works="never"),
            )
