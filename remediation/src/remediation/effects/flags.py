"""The flag write path: the only place in Firebreak that edits the flagd file.

Three properties are worth reading closely, because the rest of the system's safety rests on
them:

1. **One path, opened for writing in one function.** `mcp-changes` reads the same file through
   a read-only mount; this module holds the writable one. Grepping for `write_text` in the
   repository finds exactly this file.
2. **Written in place, never replaced.** flagd holds a watch on the file. Writing a temp file
   and renaming it would break the watch, which is why `infra/otel-demo/set_flag.py` does the
   same thing -- the fix would silently stop reaching the lab.
3. **Only `defaultVariant` is touched.** The variants, the description and the schema are
   copied through untouched, so a bug here cannot invent a flag or change what a variant
   means -- only which of the flag's own existing variants is current.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# The variant every fault flag in the OpenTelemetry Demo uses for "not faulting".
OFF = "off"


class FlagFileUnavailable(RuntimeError):
    """Missing or unreadable -- usually the lab is not running."""


class FlagFileInvalid(RuntimeError):
    """Present but not flagd JSON. A read landing mid-write ends up here and is retried."""


class FlagUnknown(RuntimeError):
    """The flag, or the variant, is not in the file. Never created: this service switches
    between variants a flag already declares, and nothing else."""


@dataclass(frozen=True)
class FlagChange:
    key: str
    previous: str
    current: str
    variants: list[str]

    @property
    def changed(self) -> bool:
        return self.previous != self.current


class FlagWriter:
    """Injected, so a test or a dry run can point at a copy instead of the lab's file."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    # --- reading -------------------------------------------------------------------

    def _document(self) -> dict[str, Any]:
        try:
            raw = self.path.read_text()
        except OSError as exc:
            raise FlagFileUnavailable(
                f"cannot read the flag file at {self.path}: {type(exc).__name__}. "
                "The observability lab may not be running."
            ) from exc
        try:
            document = json.loads(raw)
        except ValueError as exc:
            raise FlagFileInvalid(f"{self.path} is not valid JSON right now: {exc}") from exc
        if not isinstance(document.get("flags"), dict):
            raise FlagFileInvalid(f"{self.path} has no 'flags' object")
        return document

    def flag(self, key: str) -> dict[str, Any]:
        flags = self._document()["flags"]
        entry = flags.get(key)
        if not isinstance(entry, dict):
            raise FlagUnknown(
                f"{key!r} is not a flag in {self.path.name}. Known flags: "
                f"{', '.join(sorted(flags)) or 'none'}."
            )
        return entry

    def current_variant(self, key: str) -> str:
        return str(self.flag(key).get("defaultVariant", ""))

    def variants(self, key: str) -> list[str]:
        return sorted(str(name) for name in (self.flag(key).get("variants") or {}))

    def writable(self) -> bool:
        """For /health. Checked by opening for append, which is the cheapest honest test: a
        read-only mount answers `False` here and a missing file raises, and both are reported
        rather than discovered when an action is approved."""
        try:
            with self.path.open("r+"):
                return True
        except OSError:
            return False

    # --- writing -------------------------------------------------------------------

    def set_variant(self, key: str, variant: str) -> FlagChange:
        """Point a flag at one of its own variants. The whole effect."""
        document = self._document()
        entry = document["flags"].get(key)
        if not isinstance(entry, dict):
            raise FlagUnknown(f"{key!r} is not a flag in {self.path.name}")
        declared = {str(name) for name in (entry.get("variants") or {})}
        if variant not in declared:
            raise FlagUnknown(
                f"{key!r} has no variant {variant!r}. Its variants are: "
                f"{', '.join(sorted(declared)) or 'none'}."
            )

        previous = str(entry.get("defaultVariant", ""))
        entry["defaultVariant"] = variant
        try:
            # In place. See this module's docstring: flagd watches the inode.
            self.path.write_text(json.dumps(document, indent=2) + "\n")
        except OSError as exc:
            raise FlagFileUnavailable(
                f"could not write {self.path}: {type(exc).__name__}. The flag file may be "
                "mounted read-only, in which case this service has no write path at all."
            ) from exc
        return FlagChange(
            key=key, previous=previous, current=variant, variants=sorted(declared)
        )

    def off_variant(self, key: str) -> str:
        """The variant that means "not faulting". Every flag in the demo declares `off`;
        a flag that does not is refused rather than guessed at."""
        variants = self.variants(key)
        if OFF not in variants:
            raise FlagUnknown(
                f"{key!r} has no {OFF!r} variant, so there is no unambiguous way to disable "
                f"it. Its variants are: {', '.join(variants)}."
            )
        return OFF

    def on_variant(self, key: str) -> str:
        """The variant that means "on", for `enable_flag`.

        Only unambiguous when the flag is a two-state `off`/`on`. A flag with `10%`, `50%`
        and `100%` has no single "on", and this refuses rather than picking one -- choosing
        the blast radius of somebody else's action is not this service's call.
        """
        variants = [name for name in self.variants(key) if name != OFF]
        if variants == ["on"]:
            return "on"
        raise FlagUnknown(
            f"{key!r} has no single 'on' variant: {', '.join(self.variants(key))}. Enabling "
            "it would mean choosing a degree, which the action does not specify."
        )
