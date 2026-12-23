"""The actions Firebreak is allowed to propose.

This is the whole vocabulary. The Commander does not write a command; it picks a name from
this table and fills in that entry's parameters, and anything else fails schema validation
before it reaches a queue, let alone a flag file. PROJECT.md section 9 is the source of the
table; the `remediation` service (Session 8) holds the matching executors and its own
`policy.yaml`, and re-checks every one of these independently -- it never trusts the tier
claimed here.

Keeping the catalog on this side as well is not duplication for its own sake. The model has
to be told what it may ask for, in the same words the executor will understand, or it will
invent a plausible-sounding action and the proposal will be rejected after a human has
already looked at it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogAction:
    name: str
    params: tuple[str, ...]
    tier: int
    description: str
    verify_signal: str
    undo: str


# Tier 0 is every read-only MCP query and is not in this table: those are tools, not actions.
# Tier 1 is reversible and runs automatically with a notification. Tier 2 needs a human.
CATALOG: dict[str, CatalogAction] = {
    "disable_flag": CatalogAction(
        name="disable_flag",
        params=("flag",),
        tier=2,
        description="Turn a feature flag off, restoring the service's normal behaviour.",
        verify_signal="error ratio of the affected service below its threshold for 5 minutes",
        undo="restore the flag's previous value",
    ),
    "enable_flag": CatalogAction(
        name="enable_flag",
        params=("flag",),
        tier=2,
        description="Turn a feature flag on. Rarely the fix for an incident; usually a rollback.",
        verify_signal="error ratio of the affected service below its threshold for 5 minutes",
        undo="restore the flag's previous value",
    ),
    "restart_service": CatalogAction(
        name="restart_service",
        params=("service",),
        tier=1,
        description=(
            "Restart a stateless service. Tier 1 only for services on the stateless "
            "allow-list that remediation holds; anything else is tier 2."
        ),
        verify_signal="the service is up and its error ratio has returned to baseline",
        undo="none needed: a restart is idempotent",
    ),
    "scale_service": CatalogAction(
        name="scale_service",
        params=("service", "replicas"),
        tier=1,
        description="Change a service's replica count. Scaling up is tier 1; down is tier 2.",
        verify_signal="latency or saturation back under the alert threshold",
        undo="scale back to the previous replica count",
    ),
    "rollback_deploy": CatalogAction(
        name="rollback_deploy",
        params=("service", "to_version"),
        tier=2,
        description="Roll a service back to a previous version.",
        verify_signal="error ratio of the rolled-back service below its threshold",
        undo="roll forward to the version that was running",
    ),
}

# The Commander may also decide no action is warranted. It is not in CATALOG because it is
# not something the remediation service can be asked to do.
NO_ACTION = "no_action"
ACTION_NAMES = (*sorted(CATALOG), NO_ACTION)


def tier_for(action_type: str) -> int:
    action = CATALOG.get(action_type)
    return action.tier if action else 2


def prompt_table() -> str:
    """The catalog as the Commander is shown it: one line an action, named parameters first."""
    lines = []
    for action in CATALOG.values():
        params = ", ".join(action.params) or "none"
        lines.append(
            f"- {action.name}(params: {params}) [tier {action.tier}]\n"
            f"    {action.description}\n"
            f"    verified by: {action.verify_signal}\n"
            f"    undone by: {action.undo}"
        )
    lines.append(
        f"- {NO_ACTION}(params: none) [tier 0]\n"
        "    Propose this when the evidence does not support any change, or when the fix "
        "needs a human decision this catalog cannot express."
    )
    return "\n".join(lines)


def validate_params(action_type: str, params: dict) -> list[str]:
    """Problems with a proposal's parameters, as sentences. Empty means it is well formed."""
    if action_type == NO_ACTION:
        return [] if not params else ["no_action takes no parameters"]
    action = CATALOG.get(action_type)
    if action is None:
        return [f"{action_type!r} is not an action in the catalog"]
    problems = [f"{name} is required" for name in action.params if not str(params.get(name, ""))]
    extra = sorted(set(params) - set(action.params))
    if extra:
        problems.append(f"{action.name} takes no parameter(s) named {', '.join(extra)}")
    return problems
