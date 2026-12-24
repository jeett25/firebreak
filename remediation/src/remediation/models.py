"""The contracts on the wire, as Pydantic models.

Everything that crosses the A2A boundary is validated into one of these before any code looks
at it. That is the structural half of "tool outputs are untrusted data": a caller cannot ask
this service to do something the schema cannot express, and the executor never sees a raw
dict. `extra="forbid"` makes an unexpected key a 400 rather than a silently ignored field,
which matters when the ignored field could be the one a reader assumed was being honoured.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SKILLS = ("dry_run_action", "execute_action", "verify_action", "undo_action")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActionRef(Strict):
    """The action to act on, as the caller states it.

    Note what is *not* trusted here. `tier` is accepted because a request that omitted it
    would be unreadable, and then ignored: `policy.py` supplies the tier. `approved` is not a
    field at all -- there is no way for a caller to assert that a human said yes, because the
    only acceptable evidence of that is Sevline's own record.
    """

    action_id: str = Field(default="", max_length=64, description="Sevline ActionRequest id.")
    incident_id: str = Field(default="", max_length=64)
    incident_key: str = Field(default="", max_length=32)
    run_id: str = Field(default="", max_length=64)
    action_type: str = Field(max_length=80)
    params: dict[str, str] = Field(default_factory=dict)
    # Recorded for the log and then overruled by policy.yaml. See ActionRef's docstring.
    claimed_tier: int | None = Field(default=None, ge=0, le=2)
    idempotency_key: str = Field(default="", max_length=200)
    # For undo_action: what the execution recorded, so the undo knows what to restore.
    previous: dict[str, Any] = Field(default_factory=dict)


class SkillRequest(Strict):
    """One A2A message, parsed. `skill` is a closed set, so an unknown name is refused by the
    schema rather than by a branch that someone might forget to write."""

    skill: Literal["dry_run_action", "execute_action", "verify_action", "undo_action"]
    action: ActionRef
    # Only read by verify_action. Default true, because the spec's position is that an action
    # whose recovery signal never arrives is reverted by the service that ran it.
    undo_on_failure: bool = True


class Check(Strict):
    """One gate's verdict, in the order the gates ran. The list of these is the audit trail,
    and it is returned whether the request passed or was refused -- a refusal that does not
    say which gate stopped it is a refusal nobody can act on."""

    name: str
    passed: bool
    detail: str = ""


class SkillResult(Strict):
    """What comes back. `status` is about this call; `action_status` is the word Sevline's
    state machine understands, and is absent when nothing happened to the action."""

    skill: str
    status: Literal["ok", "refused", "failed"]
    action_status: str = ""
    summary: str = ""
    # The narrator's prose. Separate from `summary` so a reader can tell the deterministic
    # sentence from the generated one, and so an absent model degrades to the former.
    explanation: str = ""
    checks: list[Check] = Field(default_factory=list)
    detail: dict[str, Any] = Field(default_factory=dict)
    # Everything needed to reverse this, filled by execute_action. The undo plan is produced
    # by the thing that did the deed, not re-derived later from the current state.
    undo: dict[str, Any] = Field(default_factory=dict)

    def refused(self) -> bool:
        return self.status == "refused"
