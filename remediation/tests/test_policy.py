"""The policy file, which is the last thing between a proposal and a change to production.

The whole safety argument is that this service does not trust the one that proposes. So the
tests that matter are the refusals: an action nobody listed, a tier the caller claimed, a
parameter that was not allowed, and an agent that has started looping.
"""

from __future__ import annotations

import pathlib

import pytest

from remediation import policy as P
from remediation.models import ActionRef

POLICY_FILE = str(pathlib.Path(__file__).resolve().parent.parent / "policy.yaml")


@pytest.fixture
def loaded() -> P.Policy:
    """The real policy.yaml, not a fixture of one: it is the artefact under test."""
    return P.load(POLICY_FILE)


def ref(action_type: str, params: dict | None = None, claimed: int | None = None) -> ActionRef:
    return ActionRef(action_type=action_type, params=params or {}, claimed_tier=claimed)


class TestTheAllowList:
    def test_the_real_policy_file_loads(self, loaded):
        assert loaded.version == 1
        assert loaded.actions

    def test_an_action_nobody_listed_is_refused(self, loaded):
        # There is no default-allow. The refusal also names what *is* allowed, so a caller
        # with a typo is told what to say instead.
        entry, check = loaded.check(ref("rm_rf", {"path": "/"}))
        assert entry is None and not check.passed
        assert "not in this service's policy" in check.detail

    def test_a_refusal_never_comes_with_a_usable_policy(self, loaded):
        # A caller must not be able to act on the first element without reading the second.
        for name in ("rm_rf", "", "disable_flag "):
            entry, check = loaded.check(ref(name))
            if not check.passed:
                assert entry is None

    def test_a_known_action_with_good_parameters_is_allowed(self, loaded):
        entry, check = loaded.check(ref("disable_flag", {"flag": "paymentFailure"}))
        assert check.passed and entry is not None and entry.name == "disable_flag"

    def test_a_missing_parameter_is_refused_before_anything_runs(self, loaded):
        entry, check = loaded.check(ref("disable_flag", {}))
        assert entry is None and not check.passed


class TestTierIsNotTheCallersToDecide:
    def test_a_claimed_tier_does_not_change_the_tier_applied(self, loaded):
        # The attack this prevents: understate the risk and have it run without a human.
        _, honest = loaded.check(ref("disable_flag", {"flag": "paymentFailure"}, claimed=2))
        _, lying = loaded.check(ref("disable_flag", {"flag": "paymentFailure"}, claimed=0))
        assert honest.passed and lying.passed
        assert loaded.action("disable_flag").tier == 2

    def test_a_mismatch_is_said_out_loud_on_the_result(self, loaded):
        # Either drift between the two catalogs or an attempt to understate the risk. Both
        # are worth surfacing rather than silently correcting.
        _, check = loaded.check(ref("disable_flag", {"flag": "paymentFailure"}, claimed=0))
        assert "0" in check.detail or "claimed" in check.detail.lower()

    def test_restart_service_is_riskier_for_a_service_that_holds_state(self, loaded):
        entry = loaded.action("restart_service")
        if entry is None or entry.tier_for_others is None:
            pytest.skip("this policy does not vary restart_service by service")
        stateless = next(iter(entry.stateless_services), None)
        if stateless:
            assert loaded.tier_for(entry, {"service": stateless}) == entry.tier
        # Anything not known to be stateless gets the higher tier, including the unnamed case.
        assert loaded.tier_for(entry, {"service": "postgres"}) == entry.tier_for_others
        assert loaded.tier_for(entry, {}) == entry.tier_for_others


class TestRateLimit:
    def test_an_agent_that_loops_is_stopped_by_arithmetic(self, loaded):
        for _ in range(loaded.max_executions_per_hour):
            loaded.note_execution() if hasattr(loaded, "note_execution") else (
                loaded._executions.append(0.0)
            )
        check = loaded.rate_check(now=1.0)
        assert not check.passed
        assert "looping" in check.detail.lower()

    def test_executions_older_than_an_hour_stop_counting(self, loaded):
        for _ in range(loaded.max_executions_per_hour):
            loaded._executions.append(0.0)
        # An hour and a second later the window has rolled and the allowance is back.
        assert loaded.rate_check(now=3601.0).passed

    def test_a_quiet_process_passes(self, loaded):
        assert loaded.rate_check(now=1.0).passed


class TestVerification:
    def test_the_settle_wait_is_longer_than_the_alert_window_it_measures(self, loaded):
        # A healthy instant sampled immediately after the fix is still mostly made of the
        # broken minutes before it, because the alerting rules are two-minute rates.
        for entry in loaded.actions.values():
            assert entry.verification.settle_seconds >= 60, entry.name

    def test_recovery_needs_consecutive_healthy_samples(self, loaded):
        # Consecutive, not cumulative: a service that dips under threshold once has not
        # recovered.
        for entry in loaded.actions.values():
            assert entry.verification.required_healthy_samples >= 2, entry.name

    def test_every_enabled_action_says_how_to_undo_it(self, loaded):
        for entry in loaded.actions.values():
            if entry.enabled:
                assert entry.undo, entry.name


class TestBadPolicyFiles:
    def test_a_missing_file_is_an_error_and_not_an_empty_allow_list(self, tmp_path):
        # The dangerous failure would be loading nothing and refusing everything silently --
        # or worse, allowing everything.
        with pytest.raises((P.PolicyInvalid, FileNotFoundError, OSError)):
            P.load(str(tmp_path / "nope.yaml"))

    def test_a_file_with_no_actions_refuses_everything(self, tmp_path):
        path = tmp_path / "empty.yaml"
        path.write_text("version: 1\ndefaults: {}\nactions: {}\n")
        try:
            loaded = P.load(str(path))
        except P.PolicyInvalid:
            return  # refusing to load it at all is also a correct answer
        entry, check = loaded.check(ref("disable_flag", {"flag": "x"}))
        assert entry is None and not check.passed
