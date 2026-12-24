"""Loading and evaluating `policy.yaml`.

Two things make this worth its own module. First, the policy is read from disk and validated
at *startup*, so a typo is a boot failure rather than a refusal in the middle of an incident
-- a policy file that cannot be parsed is the one case where this service does not degrade,
because a remediation service that cannot say what it is allowed to do must not run at all.
Second, the evaluation is a pure function over (policy, request): no clock, no network, no
database. That is what makes it readable as a safety argument and testable without a lab.

The tier is decided here and nowhere else. `ActionRef.claimed_tier` is logged and discarded.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .models import ActionRef, Check


class PolicyInvalid(RuntimeError):
    """The policy file is missing, unparseable, or does not describe a policy."""


@dataclass(frozen=True)
class Verification:
    signal: str
    threshold: float
    settle_seconds: float
    window_seconds: float
    sample_interval_seconds: float
    required_healthy_samples: int


@dataclass(frozen=True)
class ActionPolicy:
    name: str
    enabled: bool
    tier: int
    tier_for_others: int | None
    disabled_reason: str
    stateless_services: frozenset[str]
    deny_services: frozenset[str]
    deny_flags: frozenset[str]
    undo: str
    verification: Verification


@dataclass
class Policy:
    """The whole file, plus the one piece of state a rate limit needs."""

    version: int
    auto_approve_up_to_tier: int
    max_executions_per_hour: int
    actions: dict[str, ActionPolicy]
    # Monotonic timestamps of executions, newest last. In this process only: two replicas
    # would each get the allowance, which is noted in the README rather than solved, because
    # one replica is what holds the only write mount.
    _executions: deque[float] = field(default_factory=deque)

    def action(self, name: str) -> ActionPolicy | None:
        return self.actions.get(name)

    # --- the gate ------------------------------------------------------------------

    def check(self, request_action: ActionRef) -> tuple[ActionPolicy | None, Check]:
        """Is this action allowed at all, and at what tier?

        Returns the matched policy and one `Check`. A `None` policy always comes with a
        failed check, so a caller cannot act on the first element without reading the second.
        """
        name = request_action.action_type
        entry = self.actions.get(name)
        if entry is None:
            return None, Check(
                name="policy",
                passed=False,
                detail=(
                    f"{name!r} is not in this service's policy. Allowed: "
                    f"{', '.join(sorted(self.actions)) or 'nothing'}."
                ),
            )
        if not entry.enabled:
            return None, Check(
                name="policy",
                passed=False,
                detail=entry.disabled_reason or f"{name} is disabled by policy.",
            )

        problems = _parameter_problems(entry, request_action.params)
        if problems:
            return None, Check(name="policy", passed=False, detail="; ".join(problems))

        tier = self.tier_for(entry, request_action.params)
        claimed = request_action.claimed_tier
        note = f"{name} is allowed at tier {tier}"
        if claimed is not None and claimed != tier:
            # Worth saying out loud on the result rather than only in a log: a mismatch is
            # either drift between the two catalogs or an attempt to understate the risk.
            note += f" (the request claimed tier {claimed}; the policy's tier is used)"
        return entry, Check(name="policy", passed=True, detail=note)

    def tier_for(self, entry: ActionPolicy, params: dict[str, str]) -> int:
        """The tier this service will treat the action as, which may be above the catalog's.

        `restart_service` is the case that needs it: tier 1 for a stateless container whose
        restart drops in-flight requests, tier 2 for anything else.
        """
        if entry.tier_for_others is None:
            return entry.tier
        service = (params.get("service") or "").strip()
        if service and service in entry.stateless_services:
            return entry.tier
        return entry.tier_for_others

    def needs_human(self, tier: int) -> bool:
        return tier > self.auto_approve_up_to_tier

    # --- the rate limit ------------------------------------------------------------

    def rate_check(self, now: float | None = None) -> Check:
        """How many effects this process has run in the last hour, against the cap."""
        now = time.monotonic() if now is None else now
        while self._executions and now - self._executions[0] > 3600:
            self._executions.popleft()
        used = len(self._executions)
        if used >= self.max_executions_per_hour:
            return Check(
                name="rate",
                passed=False,
                detail=(
                    f"{used} actions have already been executed in the last hour, and the "
                    f"policy allows {self.max_executions_per_hour}. Something is looping."
                ),
            )
        return Check(
            name="rate",
            passed=True,
            detail=f"{used} of {self.max_executions_per_hour} executions used this hour",
        )

    def record_execution(self, now: float | None = None) -> None:
        """Called after an effect actually ran, not when one was requested: a refused
        request has changed nothing and must not spend the allowance."""
        self._executions.append(time.monotonic() if now is None else now)


def _parameter_problems(entry: ActionPolicy, params: dict[str, str]) -> list[str]:
    """Per-action parameter rules. Deny-lists live here so the refusal names the rule."""
    problems: list[str] = []
    flag = (params.get("flag") or "").strip()
    service = (params.get("service") or "").strip()

    if entry.name in ("disable_flag", "enable_flag"):
        if not flag:
            problems.append("no flag was named")
        elif flag in entry.deny_flags:
            problems.append(f"the flag {flag!r} is on this service's deny list")
    if entry.name in ("restart_service", "scale_service", "rollback_deploy"):
        if not service:
            problems.append("no service was named")
        elif service in entry.deny_services:
            problems.append(
                f"{service!r} is on this service's deny list and is never restarted or "
                "scaled by an agent, at any tier"
            )
    return problems


def _verification(raw: dict[str, Any], defaults: dict[str, Any]) -> Verification:
    return Verification(
        signal=str(raw.get("signal", "error_ratio")),
        threshold=float(raw.get("threshold", 0.05)),
        settle_seconds=float(defaults.get("settle_seconds", 90)),
        window_seconds=float(defaults.get("window_seconds", 300)),
        sample_interval_seconds=float(defaults.get("sample_interval_seconds", 20)),
        required_healthy_samples=int(defaults.get("required_healthy_samples", 3)),
    )


def load(path: str) -> Policy:
    """Parse and validate the policy. Raises `PolicyInvalid`; never returns a partial one."""
    file = Path(path)
    try:
        raw = yaml.safe_load(file.read_text())
    except OSError as exc:
        raise PolicyInvalid(f"cannot read the policy at {file}: {type(exc).__name__}") from exc
    except yaml.YAMLError as exc:
        raise PolicyInvalid(f"{file} is not valid YAML: {exc}") from exc

    if not isinstance(raw, dict):
        raise PolicyInvalid(f"{file} does not contain a policy object")
    actions_raw = raw.get("actions")
    if not isinstance(actions_raw, dict) or not actions_raw:
        raise PolicyInvalid(f"{file} names no actions, so this service could do nothing")

    defaults = raw.get("defaults") or {}
    verify_defaults = defaults.get("verification") or {}

    actions: dict[str, ActionPolicy] = {}
    for name, entry in actions_raw.items():
        if not isinstance(entry, dict):
            raise PolicyInvalid(f"{file}: action {name!r} is not an object")
        tier = entry.get("tier")
        if tier not in (0, 1, 2):
            raise PolicyInvalid(
                f"{file}: action {name!r} has tier {tier!r}, which is not 0, 1 or 2"
            )
        others = entry.get("tier_for_others")
        if others is not None and others not in (0, 1, 2):
            raise PolicyInvalid(f"{file}: action {name!r} has tier_for_others {others!r}")
        if not entry.get("enabled", False) and not str(entry.get("disabled_reason", "")).strip():
            # A disabled action with no reason produces a refusal a responder cannot act on.
            raise PolicyInvalid(f"{file}: action {name!r} is disabled but gives no reason")
        actions[str(name)] = ActionPolicy(
            name=str(name),
            enabled=bool(entry.get("enabled", False)),
            tier=int(tier),
            tier_for_others=None if others is None else int(others),
            disabled_reason=" ".join(str(entry.get("disabled_reason", "")).split()),
            stateless_services=frozenset(entry.get("stateless_services") or ()),
            deny_services=frozenset(entry.get("deny_services") or ()),
            deny_flags=frozenset(entry.get("deny_flags") or ()),
            undo=str(entry.get("undo", "none")),
            verification=_verification(entry.get("verify") or {}, verify_defaults),
        )

    return Policy(
        version=int(raw.get("version", 1)),
        auto_approve_up_to_tier=int(defaults.get("auto_approve_up_to_tier", 1)),
        max_executions_per_hour=int(defaults.get("max_executions_per_hour", 10)),
        actions=actions,
    )
