"""The A2A `AgentExecutor`: the bridge between a protocol message and the deterministic core.

Its whole job is to parse, dispatch, stream and answer. There is no policy here, no effect
and no decision -- all of those are in `runner.py`, so that the safety argument can be read
without understanding A2A, and the protocol handling can be read without understanding the
safety argument.

Three things in it are worth knowing.

**Parsing is a gate.** The incoming data part is validated into a `SkillRequest` before
anything else happens. A malformed or unknown skill is `reject`ed -- an A2A terminal state --
rather than being guessed at. The protocol's own task states carry the refusal: a policy
refusal still *completes* the task (the service did its job, which was to say no), while an
unparseable request is a rejection (the service could not tell what was asked).

**Progress is streamed as working status.** Verification takes minutes, and the `progress`
callback publishes each sample as a `TASK_STATE_WORKING` update with metadata. The caller
turns those into the run's event stream, so the UI shows "2 of 3 healthy samples" rather
than four minutes of nothing.

**One artifact, carrying the full result.** The structured result goes back as a data
artifact named after the skill, and the human sentence as the completion message. A caller
that wants the record reads the artifact; one that wants to show a line to a person reads the
message. Numbers in a data part round-trip through `google.protobuf.Value`, which stores
every number as a double -- so `tier: 2` arrives as `2.0`. Both ends validate through
Pydantic, which puts it back.
"""

from __future__ import annotations

import logging
from typing import Any

from a2a.helpers.proto_helpers import (
    get_data_parts,
    get_message_text,
    new_data_part,
    new_task,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events.event_queue_v2 import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import TaskState
from pydantic import ValidationError

from .models import SkillRequest, SkillResult
from .narrator import Narrator
from .runner import Remediator

logger = logging.getLogger(__name__)


def _payload(context: RequestContext) -> dict[str, Any] | None:
    """The request object, from a data part if there is one, else from JSON in a text part.

    Both are accepted because a hand-written probe (`curl`, a quick script) sends text while
    a client built on the SDK sends a data part, and refusing the former would make this
    service impossible to test by hand on a machine with no A2A client installed.
    """
    message = context.message
    if message is None:
        return None
    for data in get_data_parts(message.parts):
        if isinstance(data, dict):
            return data
    text = get_message_text(message).strip()
    if text.startswith("{"):
        import json

        try:
            parsed = json.loads(text)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


class RemediationExecutor(AgentExecutor):
    def __init__(self, remediator: Remediator, narrator: Narrator) -> None:
        self._remediator = remediator
        self._narrator = narrator

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        # The Task has to be on the queue before any status update, or the framework rejects
        # the stream with "Agent should enqueue Task before TaskStatusUpdateEvent". The SDK
        # does not create it for us: an executor may answer with a bare Message instead, and
        # only the executor knows which of the two this call is. Every skill here is
        # long-running and streams progress, so it is always a Task.
        task = context.current_task
        if task is None:
            task = new_task(
                task_id=context.task_id or "",
                context_id=context.context_id or "",
                state=TaskState.TASK_STATE_SUBMITTED,
                history=[context.message] if context.message is not None else [],
            )
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        raw = _payload(context)
        if raw is None:
            await updater.reject(
                updater.new_agent_message(
                    [
                        new_data_part(
                            {
                                "status": "refused",
                                "summary": (
                                    "No request was found in this message. Send a data part, or "
                                    'a text part containing JSON, shaped like {"skill": '
                                    '"dry_run_action", "action": {...}}.'
                                ),
                            }
                        )
                    ]
                )
            )
            return

        try:
            request = SkillRequest.model_validate(raw)
        except ValidationError as exc:
            # Named field by field. A caller that got the shape wrong needs to know which key,
            # and the alternative -- a generic 'invalid request' -- costs an hour.
            problems = [
                f"{'.'.join(str(p) for p in error['loc']) or 'body'}: {error['msg']}"
                for error in exc.errors()[:8]
            ]
            await updater.reject(
                updater.new_agent_message(
                    [
                        new_data_part(
                            {
                                "status": "refused",
                                "summary": "The request does not match this service's schema.",
                                "problems": problems,
                            }
                        )
                    ]
                )
            )
            return

        await updater.start_work(
            updater.new_agent_message(
                [new_data_part({"skill": request.skill, "state": "started"})]
            )
        )

        async def progress(message: str, data: dict[str, Any]) -> None:
            await updater.update_status(
                TaskState.TASK_STATE_WORKING,
                message=updater.new_agent_message(
                    [new_data_part({"progress": message, **data})]
                ),
            )

        result = await self._remediator.handle(request, progress)

        # The narrator runs last, on a finished result, and cannot change it.
        result.explanation = await self._narrator.explain(
            result, action=request.action.model_dump()
        )

        await updater.add_artifact(
            [new_data_part(result.model_dump())],
            name=f"{request.skill}.result",
        )
        # The closing message carries the one line a person is shown. The full record is in
        # the artifact above, so this stays short on purpose.
        message = updater.new_agent_message(
            [
                new_data_part(
                    {
                        "status": result.status,
                        "actionStatus": result.action_status,
                        "summary": result.explanation or result.summary,
                    }
                )
            ]
        )
        if result.status == "failed":
            await updater.failed(message)
        else:
            # A refusal is a completed task: the service was asked a question and answered it.
            # Failing the task would make "I will not do that" indistinguishable from "I broke".
            await updater.complete(message)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Cancellation is accepted but changes nothing already written.

        Said plainly because it is a real limitation: a flag write is one `write_text` and is
        not interruptible, and a cancel arriving during verification stops the watching, not
        the change. Undoing is `undo_action`, which is a request of its own.
        """
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel(
            updater.new_agent_message(
                [
                    new_data_part(
                        {
                            "summary": (
                                "Cancelled. Anything already written to the target is still "
                                "written: call undo_action to reverse it."
                            )
                        }
                    )
                ]
            )
        )


def summary_of(result: SkillResult) -> str:
    """Shared with the tests and the smoke script: the one line a human is shown."""
    return result.explanation or result.summary
