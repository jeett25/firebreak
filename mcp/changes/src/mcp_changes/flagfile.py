"""Reading the lab's flagd file.

Read-only is structural here too, in the simplest possible way: this module opens exactly one
path, the one named in `FLAGD_FILE`, and only ever reads it. The container mounts the directory
`:ro`, so even a bug cannot inject a fault -- only the remediation service (Session 8) is allowed
to turn a flag on, and it has the writable mount.

`read_flags` returns the whole parsed file; `current_variants` reduces it to the one thing the
watcher compares, so the diff can stay a pure function over two plain dicts.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import FLAGD_FILE


class FlagFileUnavailable(RuntimeError):
    """The flag file is missing or unreadable (usually: the `lab` profile is not running)."""


class FlagFileInvalid(RuntimeError):
    """The file is there but is not flagd JSON. Mid-write reads land here, and are retried."""


@dataclass(frozen=True)
class FlagFileSnapshot:
    """One read of the file, with enough metadata to tell whether it moved since the last read."""

    flags: dict[str, dict[str, Any]]
    modified_at: float
    size: int
    digest: str

    @property
    def variants(self) -> dict[str, str]:
        """flag name -> defaultVariant: the only field a change is defined by."""
        return {key: str(flag.get("defaultVariant", "")) for key, flag in self.flags.items()}


class FlagFileReader:
    """Injected into the server and the watcher, so a test can point it at a temp file."""

    def __init__(self, path: str = FLAGD_FILE):
        self.path = Path(path)

    def stat(self) -> tuple[float, int]:
        """(mtime, size). Cheap enough to call every two seconds forever."""
        try:
            info = self.path.stat()
        except OSError as exc:
            raise FlagFileUnavailable(f"cannot stat {self.path}: {type(exc).__name__}") from exc
        return info.st_mtime, info.st_size

    def read(self) -> FlagFileSnapshot:
        """Parse the file. Raises rather than guessing, so a half-written file is retried."""
        try:
            raw = self.path.read_bytes()
            info = self.path.stat()
        except OSError as exc:
            raise FlagFileUnavailable(
                f"cannot read the flag file at {self.path}: {type(exc).__name__}. "
                "The observability lab may not be running."
            ) from exc

        try:
            document = json.loads(raw)
        except ValueError as exc:
            # `make flag` writes in place, so a poll can land between truncate and write.
            raise FlagFileInvalid(f"{self.path} is not valid JSON right now: {exc}") from exc

        flags = document.get("flags")
        if not isinstance(flags, dict):
            raise FlagFileInvalid(f"{self.path} has no 'flags' object")

        return FlagFileSnapshot(
            flags={key: value for key, value in flags.items() if isinstance(value, dict)},
            modified_at=info.st_mtime,
            size=info.st_size,
            digest=hashlib.sha256(raw).hexdigest()[:16],
        )

    def readable(self) -> bool:
        """For /health: report the file as information, not as liveness."""
        try:
            self.read()
        except (FlagFileUnavailable, FlagFileInvalid):
            return False
        return True
