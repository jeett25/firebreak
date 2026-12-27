"""Scenario files: one declarative experiment each.

A scenario says three things and nothing else: which fault to inject, what a correct diagnosis
looks like, and how long to wait before giving up. Everything about *how* the fault is injected
and how the answer is scored lives in code, so that adding a test case is writing a file.

The `expected` block is deliberately coarse -- a service, a cause category and a set of
acceptable actions. Grading against an expected sentence would measure prose, and grading
against an exact root-cause string would fail a correct diagnosis for choosing different words.
Service and category are what a responder needs to be right about to act correctly.
"""

from __future__ import annotations

import pathlib
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

SCENARIOS = pathlib.Path(__file__).resolve().parent.parent / "scenarios"

Difficulty = Literal["easy", "hard"]
# `feature_flag` is the only category our lab can actually produce, because every fault the OTel
# Demo ships is a flag. The rest are here because the *diagnosis* can still be wrong in that
# direction -- an agent that blames a deploy when a flag moved has made a category error worth
# counting -- and because a target that supports them would use the same scoring.
Category = Literal["feature_flag", "resource", "dependency", "deploy", "data"]


class Strict(BaseModel):
    """Unknown keys are an error.

    Pydantic drops them by default, which in a file format whose whole job is to state ground
    truth is the wrong default: a misspelled `record_change` would be silently ignored and the
    scenario would quietly score as something else. This cost one suite of nine files, written
    with a field the schema did not have.
    """

    model_config = {"extra": "forbid"}


class Inject(Strict):
    """The fault. `flag` is the only type the lab supports; `none` is a control."""

    type: Literal["flag", "none"] = "flag"
    key: str | None = None
    value: str = "on"
    # Whether the change log is allowed to keep its record of this injection. False deletes the
    # row the flag watcher wrote, which is how a `hard` scenario is made honestly: the fault is
    # real and the evidence of what moved is missing, exactly as it is when somebody changes
    # something outside the system that records changes.
    record_change: bool = True

    @field_validator("key")
    @classmethod
    def _flag_needs_a_key(cls, key: str | None, info: Any) -> str | None:
        if info.data.get("type") == "flag" and not key:
            raise ValueError("a flag injection needs a key")
        return key


class Expected(Strict):
    root_cause_service: str
    cause_category: Category
    # Empty means "no action is correct": the control scenario, where proposing anything at all
    # is the failure being measured.
    acceptable_actions: list[str] = Field(default_factory=list)
    # The services a correct diagnosis may *also* name without being wrong. A flag on payment
    # really does break checkout, and an agent that says so is not confused.
    also_affected: list[str] = Field(default_factory=list)


class Timeouts(Strict):
    alert: int = 300
    diagnosis: int = 600


class Scenario(Strict):
    id: str
    title: str
    difficulty: Difficulty
    inject: Inject
    expected: Expected
    timeouts: Timeouts = Field(default_factory=Timeouts)
    notes: str = ""

    @property
    def flag(self) -> str | None:
        return self.inject.key if self.inject.type == "flag" else None


def load(path: pathlib.Path) -> Scenario:
    return Scenario.model_validate(yaml.safe_load(path.read_text()))


def load_all(directory: pathlib.Path | None = None) -> list[Scenario]:
    """Every scenario, in id order, so a report's rows are stable between runs."""
    root = directory or SCENARIOS
    return sorted((load(p) for p in root.glob("*.yaml")), key=lambda s: s.id)


def select(
    ids: list[str] | None = None, difficulty: str | None = None
) -> list[Scenario]:
    chosen = load_all()
    if ids:
        wanted = set(ids)
        chosen = [s for s in chosen if s.id in wanted]
        missing = wanted - {s.id for s in chosen}
        if missing:
            raise SystemExit(f"no such scenario: {', '.join(sorted(missing))}")
    if difficulty:
        chosen = [s for s in chosen if s.difficulty == difficulty]
    return chosen
