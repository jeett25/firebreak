"""Recording what the tool servers said, and playing it back.

An eval run needs the whole lab: Prometheus with real series, Jaeger with real spans,
OpenSearch with real logs, and a fault actually injected into a running demo. That is twenty
minutes of startup, several gigabytes of memory and a different answer every time, which makes
it useless for CI and painful on a laptop. A cassette is the recording: every tool call this
process makes, keyed by the tool and its arguments, written to one JSON file. Replayed, the
same graph sees the same evidence and reaches the same conclusion, for free.

**Where it sits.** Every tool call in Firebreak goes through one `StructuredTool.coroutine`
created by `langchain-mcp-adapters`. Swapping that coroutine and leaving the name, schema,
error handler and content/artifact contract untouched means nothing above this file -- not the
loop, not the agents, not the prompts -- can tell the difference. That is the point: a replayed
run must exercise the real graph, or it is measuring the cassette.

**A miss is an error, never a live call.** If replay cannot find an entry it says so in the
tool's own answer and records the miss. The alternative -- quietly falling through to the
network -- would make a "deterministic" run depend on whether a server happened to be up, which
is the one thing a cassette exists to prevent.
"""

from __future__ import annotations

import hashlib
import json
import logging
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

OFF, RECORD, REPLAY = "off", "record", "replay"

# Arguments that name an instant rather than a thing. Two runs of the same scenario ask the
# same question about different wall-clock times, so the absolute forms are folded to a
# placeholder; the relative forms (`now-15m`) are already stable and are left alone, which is
# also why the tool descriptions prefer them.
_TIME_KEYS = {"start", "end", "time", "at", "since", "until", "start_time", "end_time"}
_ABSOLUTE = re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]|\d{9,13}(\.\d+)?$)")


def normalise(args: dict[str, Any]) -> dict[str, Any]:
    """The arguments as a cassette keys them: sorted, without nulls, with instants folded."""
    out: dict[str, Any] = {}
    for key in sorted(args):
        value = args[key]
        if value is None:
            continue
        looks_absolute = isinstance(value, str | int | float) and _ABSOLUTE.match(str(value))
        if key in _TIME_KEYS and looks_absolute:
            value = "<instant>"
        out[key] = value
    return out


def key_for(tool: str, args: dict[str, Any]) -> str:
    payload = json.dumps({"tool": tool, "args": normalise(args)}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


@dataclass
class Cassette:
    """One recording. `path` is where it lives; `mode` decides what happens on a call."""

    path: pathlib.Path
    mode: str = OFF
    scenario: str = ""
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    # What each server offered, so replay does not need the servers either. Recording only the
    # answers left replay dependent on five live containers to *list* the tools -- which meant
    # a "deterministic, offline" run was neither on a machine that had never run the lab.
    manifest: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    hits: int = 0
    misses: list[str] = field(default_factory=list)
    recorded: int = 0

    @classmethod
    def open(cls, path: str | pathlib.Path, mode: str, scenario: str = "") -> Cassette:
        tape = cls(path=pathlib.Path(path), mode=mode, scenario=scenario)
        if mode == REPLAY:
            tape.load()
        return tape

    def load(self) -> None:
        if not self.path.exists():
            raise FileNotFoundError(f"no cassette at {self.path}")
        document = json.loads(self.path.read_text())
        self.entries = document.get("entries", {})
        self.manifest = document.get("manifest", {})
        self.scenario = self.scenario or document.get("scenario", "")

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "scenario": self.scenario,
                    "manifest": self.manifest,
                    "entries": self.entries,
                    # Each entry keeps the tool and arguments it was recorded for, so the file
                    # can be read and reviewed by a person. The hash is only the index.
                    "count": len(self.entries),
                },
                indent=2,
                sort_keys=True,
                default=str,
            )
            + "\n"
        )

    def get(self, tool: str, args: dict[str, Any]) -> tuple[Any, Any] | None:
        entry = self.entries.get(key_for(tool, args))
        if entry is None:
            return None
        return entry.get("content"), entry.get("artifact")

    def put(self, tool: str, args: dict[str, Any], content: Any, artifact: Any) -> None:
        self.entries[key_for(tool, args)] = {
            "tool": tool,
            "args": normalise(args),
            "content": content,
            "artifact": artifact,
        }
        self.recorded += 1
        # Written on every entry, not only at shutdown. A recording used to exist solely in
        # memory until the process stopped cleanly, so a container that was killed -- or
        # recreated by compose before the grace period elapsed -- wrote a tape holding the
        # tool manifest and not one answer. That is indistinguishable from a tape that
        # recorded nothing, and the run it took to make is not cheap to repeat. A few dozen
        # writes of a small JSON file is a trade worth making for a recording that survives.
        self.save()

    def remember_tools(self, server: str, tools: list[Any]) -> None:
        self.manifest[server] = [
            {
                "name": tool.name,
                "description": tool.description,
                "args_schema": tool.args_schema,
                "metadata": tool.metadata,
            }
            for tool in tools
        ]

    def tools_for(self, server: str) -> list[Any]:
        """The server's tools, rebuilt from the recording, answering only from the tape.

        A `StructuredTool` with the recorded name, description and JSON-Schema arguments is
        indistinguishable to the model from the real one: those three things are the entire
        contract between an agent and a tool server.
        """
        from langchain_core.tools import StructuredTool

        rebuilt = []
        for entry in self.manifest.get(server, []):
            tool = StructuredTool(
                name=entry["name"],
                description=entry["description"] or "",
                args_schema=entry["args_schema"],
                coroutine=_missing,
                response_format="content_and_artifact",
                metadata=entry.get("metadata"),
            )
            rebuilt.append(wrap(tool, self))
        return rebuilt

    def summary(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "path": str(self.path),
            "entries": len(self.entries),
            "hits": self.hits,
            "misses": len(self.misses),
            "recorded": self.recorded,
        }


async def _missing(**_: Any) -> tuple[Any, Any]:
    """The coroutine of a rebuilt tool. It is never reached: `wrap` answers from the tape in
    replay mode and only falls through to the inner coroutine when recording, which a rebuilt
    tool never does. It raises rather than returning, so a mistake here is loud."""
    raise RuntimeError("a replayed tool has no live call to make")


def _jsonable(value: Any) -> Any:
    """Content blocks and structured artifacts, flattened enough to survive a JSON round trip."""
    return json.loads(json.dumps(value, default=str))


def wrap(tool: Any, tape: Cassette) -> Any:
    """The same tool, with its coroutine routed through the cassette.

    `model_copy` rather than a subclass: the adapter's `StructuredTool` already carries the
    name, the JSON-Schema arguments, `response_format="content_and_artifact"` and an error
    handler whose behaviour the loop depends on. Replacing one field is the only change that
    cannot accidentally alter what the model is offered or what the loop receives.
    """
    if tape.mode == OFF:
        return tool
    inner = tool.coroutine
    name = tool.name

    async def through_cassette(**arguments: Any) -> tuple[Any, Any]:
        if tape.mode == REPLAY:
            found = tape.get(name, arguments)
            if found is not None:
                tape.hits += 1
                return found[0], found[1]
            tape.misses.append(f"{name}({json.dumps(normalise(arguments), default=str)[:120]})")
            logger.warning(
                "cassette miss", extra={"fields": {"tool": name, "cassette": str(tape.path)}}
            )
            return (
                f"This tool call was not recorded in the cassette {tape.path.name!r}, so there "
                f"is no answer for it. Treat it as evidence you do not have.",
                None,
            )
        result = await inner(**arguments)
        content, artifact = result if isinstance(result, tuple) else (result, None)
        tape.put(name, arguments, _jsonable(content), _jsonable(artifact))
        return content, artifact

    return tool.model_copy(update={"coroutine": through_cassette})
