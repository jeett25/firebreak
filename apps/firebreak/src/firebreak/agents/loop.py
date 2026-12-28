"""The tool-calling loop.

LangGraph ships a prebuilt agent that would do most of this in one line. It is not used,
because four things have to happen around every tool call and none of them is available
from the outside:

1. **The fence.** A tool result is attacker-controllable -- a log line is whatever a request
   put in it. Each result goes back to the model wrapped in `<untrusted-tool-output>`, and
   the system prompt says what that element means. The wrapping is done here so that no
   agent can forget it.
2. **The cap.** Groq's documented per-minute token limit is small, and one uncapped trace
   dump would spend it. Results are truncated with the truncation stated, so the model knows
   it is looking at a prefix.
3. **The budget.** A specialist gets a fixed number of tool calls. When it runs out the loop
   says so in the transcript and asks for the report, rather than silently stopping -- an
   agent that does not know it was cut off writes a confident conclusion from half the data.
4. **The event.** Each call becomes a `tool_call` event with its duration, arguments and a
   drawable preview, which is what the investigation panel renders.

Nothing here parses the model's prose. The loop produces a transcript; turning it into
findings is a separate, schema-constrained call (see `specialist.py`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool

from firebreak.agents.models import build_chat_model
from firebreak.events import bus
from firebreak.tools.shape import describe_args, shape_result

from .models import Meter

logger = logging.getLogger(__name__)

# About 900 tokens. The MCP servers already condense -- a 1.9 MB trace search comes back as
# 3.7 KB -- so this only bites on the largest single trace, and it says when it bites.
#
# Sized against Groq's free tier, which is 8,000 *tokens* per minute rather than a request
# count. The transcript is most of a specialist's spend, and four capped results plus the
# prompts is roughly one minute's allowance -- so this number is the difference between a
# specialist finishing and a specialist living in 429 backoff.
RESULT_CHAR_CAP = 3_500


@dataclass
class ToolRecord:
    """One call, as the report phase will be shown it."""

    call_id: str
    tool: str
    server: str
    args: dict[str, Any]
    content: str
    duration_ms: int
    ok: bool


@dataclass
class ToolPhase:
    records: list[ToolRecord] = field(default_factory=list)
    final_text: str = ""
    stopped_on_budget: bool = False
    tool_errors: int = 0

    @property
    def call_ids(self) -> list[str]:
        return [record.call_id for record in self.records]

    def transcript(self) -> str:
        """What the model is shown when asked for its report.

        The fence is reapplied here. The report call is a fresh conversation, so the content
        would otherwise arrive as plain text in a prompt -- which is exactly the injection
        this project exists to not fall for.
        """
        if not self.records:
            return "(no tool calls were made)"
        blocks = []
        for record in self.records:
            status = "ok" if record.ok else "ERROR"
            blocks.append(
                f'<untrusted-tool-output call_id="{record.call_id}" tool="{record.tool}" '
                f'server="{record.server}" status="{status}" duration_ms="{record.duration_ms}">\n'
                f"called with: {json.dumps(record.args, default=str)}\n"
                f"{record.content}\n"
                f"</untrusted-tool-output>"
            )
        return "\n\n".join(blocks)


def _truncate(text: str) -> tuple[str, bool]:
    if len(text) <= RESULT_CHAR_CAP:
        return text, False
    return text[:RESULT_CHAR_CAP], True


def _as_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(str(block.get("text", json.dumps(block, default=str))))
            else:
                parts.append(str(block))
        return "\n".join(parts)
    return json.dumps(content, default=str)


def _structured(message: ToolMessage) -> Any:
    """The tool's machine-readable answer, when the MCP server provided one.

    `langchain-mcp-adapters` puts `structuredContent` in the ToolMessage's artifact. Having
    it is what lets the event carry a drawable preview instead of a wall of text, so when it
    is missing the raw text is parsed as a fallback rather than given up on.
    """
    artifact = getattr(message, "artifact", None)
    if isinstance(artifact, dict):
        structured = artifact.get("structured_content", artifact.get("structuredContent"))
        if structured is not None:
            return structured
    try:
        return json.loads(_as_text(message.content))
    except (ValueError, TypeError):
        return None


async def run_tools(
    *,
    meter: Meter,
    model: Any,
    model_name: str,
    agent: str,
    step_id: str,
    run_id: str,
    tools: list[BaseTool],
    messages: list[BaseMessage],
    max_calls: int,
    server_of: Any,
) -> ToolPhase:
    """Let the model work with its tools until it stops or runs out of calls."""
    phase = ToolPhase()
    if not tools:
        return phase

    bound = model.bind_tools(tools)

    def rebind(name: str) -> Any:
        """The same tools bound to another model, for failover."""
        return build_chat_model(name).bind_tools(tools)

    by_name = {tool.name: tool for tool in tools}
    history = list(messages)

    while len(phase.records) < max_calls:
        reply = await meter.call(
            bound,
            history,
            agent=agent,
            phase="tools",
            model_name=model_name,
            rebuild=rebind,
        )
        if not isinstance(reply, AIMessage):
            break
        history.append(reply)

        calls = reply.tool_calls or []
        if not calls:
            phase.final_text = _as_text(reply.content).strip()
            break

        for call in calls:
            if len(phase.records) >= max_calls:
                phase.stopped_on_budget = True
                break
            record = await _invoke(
                meter=meter,
                agent=agent,
                step_id=step_id,
                run_id=run_id,
                call=call,
                tool=by_name.get(call["name"]),
                server_of=server_of,
            )
            phase.records.append(record)
            if not record.ok:
                phase.tool_errors += 1
            history.append(
                ToolMessage(
                    tool_call_id=call["id"],
                    name=call["name"],
                    content=(
                        f'<untrusted-tool-output call_id="{record.call_id}" '
                        f'tool="{record.tool}" server="{record.server}">\n'
                        f"{record.content}\n"
                        f"</untrusted-tool-output>"
                    ),
                    status="success" if record.ok else "error",
                )
            )
    else:
        phase.stopped_on_budget = True

    if phase.stopped_on_budget:
        logger.info(
            "tool budget spent",
            extra={"fields": {"run_id": run_id, "agent": agent, "calls": len(phase.records)}},
        )
    return phase


async def _invoke(
    *,
    meter: Meter,
    agent: str,
    step_id: str,
    run_id: str,
    call: dict[str, Any],
    tool: BaseTool | None,
    server_of: Any,
) -> ToolRecord:
    name = call["name"]
    args = call.get("args") or {}
    call_id = call.get("id") or f"t-{len(step_id)}-{int(time.time() * 1000)}"
    server = server_of(name) if callable(server_of) else "unknown"
    started = time.monotonic()

    if tool is None:
        # The model named a tool it was not given. Said plainly, so it can pick another.
        content = f"No tool named {name!r} is available to you."
        record = ToolRecord(call_id, name, server, args, content, 0, ok=False)
        await _emit(run_id, agent, step_id, record, {"kind": "json", "value": {"error": content}})
        return record

    structured: Any = None
    try:
        message = await tool.ainvoke(
            {"args": args, "id": call_id, "name": name, "type": "tool_call"}
        )
        if isinstance(message, ToolMessage):
            ok = message.status != "error"
            structured = _structured(message)
            text = _as_text(message.content)
        else:
            ok = True
            text = _as_text(message)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - a broken tool must not end the investigation
        ok = False
        text = f"The tool call failed: {type(exc).__name__}: {exc}"
        logger.warning(
            "tool call raised",
            extra={
                "fields": {"run_id": run_id, "agent": agent, "tool": name, "err": str(exc)[:300]}
            },
        )

    duration_ms = int((time.monotonic() - started) * 1000)
    body, truncated = _truncate(text)
    if truncated:
        body += (
            f"\n\n[truncated after {RESULT_CHAR_CAP} characters. Narrow the query -- a shorter "
            "window or fewer series -- if you need the rest.]"
        )

    record = ToolRecord(call_id, name, server, args, body, duration_ms, ok=ok)
    preview = (
        shape_result(structured)
        if structured is not None and ok
        else {"kind": "json", "value": {"output": body[:600]}, "note": "" if ok else "tool error"}
    )
    await _emit(run_id, agent, step_id, record, preview)
    return record


async def _emit(
    run_id: str, agent: str, step_id: str, record: ToolRecord, preview: dict[str, Any]
) -> None:
    await bus.publish(
        run_id,
        "tool_call",
        {
            "id": record.call_id,
            "stepId": step_id,
            "agent": agent,
            "server": record.server,
            "tool": record.tool,
            "durationMs": record.duration_ms,
            "query": describe_args(record.args),
            "ok": record.ok,
            "result": preview,
        },
    )
