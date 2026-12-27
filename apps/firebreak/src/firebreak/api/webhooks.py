"""Sevline webhooks: how a human decision reaches a paused run.

This endpoint is the resume half of the human-in-the-loop path. A responder clicks Approve in
Sevline; Sevline writes the decision, its timeline event and a `WebhookDelivery` row in one
transaction; its delivery worker POSTs here; and this handler hands the decision to the
`interrupt()` the run is sitting in.

Four checks stand in front of that, in this order, and each exists for a different attack or
accident:

1. **The signature.** HMAC-SHA256 over `timestamp + "." + body`, compared in constant time.
   Without it anything that can reach the container can approve an action.
2. **The timestamp window.** The signature covers the timestamp, so a captured request cannot
   be refreshed -- but it could be replayed verbatim until the end of time, and five minutes
   is long enough for the real delivery and short enough that a captured one is stale.
3. **Dedupe on the delivery id, in Redis.** Sevline retries until it gets a 2xx, so the same
   delivery arrives more than once. Redis rather than the in-process `OrderedDict` this used
   to be: a restart between the delivery and its retry would otherwise let the same approval
   be acted on twice, and `SET NX` is atomic across replicas where a dict is not. The claim is
   released again on any path that answers 503, since that asks for the same delivery back.
4. **The record, not the claim.** The body says "approved". Before anything is resumed, the
   action is read back from Sevline with Firebreak's own credential and its status checked.
   A webhook body is an assertion by whoever sent it; the ActionRequest is the fact. This is
   the same reasoning the remediation service applies before it executes, applied one layer
   earlier -- and it means a forged body that somehow passed the signature still cannot
   approve anything, because Sevline would have to agree.

A delivery that passes all four and finds no paused run is answered 204 and logged, not
retried: the run has already been decided, or never existed, and neither improves with time.

Two more Sevline events arrive here and start work rather than resuming it (Session 9): an
incident moving to `resolved` triggers the postmortem draft, and an accepted draft is indexed
into the knowledge corpus. See `_handle_lifecycle`.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from firebreak import config
from firebreak.db import repo
from firebreak.sevline import SevlineError, SevlineUnavailable

from .deps import Services, services

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks")

Svc = Annotated[Services, Depends(services)]

# A delivery signed more than this long ago is refused, so a captured request cannot
# be replayed later. The signature covers the timestamp, so it cannot be refreshed.
MAX_AGE_SECONDS = 300

# How long a delivery id is remembered. Comfortably longer than Sevline's retry schedule
# (exponential backoff with jitter, giving up within the hour) and short enough that the keys
# expire on their own rather than needing a sweeper.
DEDUPE_TTL_SECONDS = 24 * 3600
DEDUPE_PREFIX = "firebreak:webhook:"

# Which Sevline events resume a run, and what they mean to the graph. Anything else is
# recorded and ignored: this handler acts on decisions, not on every timeline event.
DECIDING_EVENTS = {"action.approved": "approve", "action.rejected": "reject"}


def verify_signature(*, secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    expected = hmac.new(
        secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256
    ).hexdigest()
    # Constant time: a plain `==` leaks how much of the signature was right through
    # how long the comparison took, which is enough to forge one byte at a time.
    return hmac.compare_digest(f"sha256={expected}", signature)


async def remember(redis: Any, delivery_id: str) -> bool:
    """True if this delivery is new. Atomic, so two replicas cannot both act on one delivery.

    With no Redis this returns True -- the delivery is treated as new. That is the honest
    failure: refusing every webhook because the dedupe store is down would mean no approval
    could ever be acted on, and acting twice on an idempotent resume is survivable (the graph
    is already past the interrupt, so the second resume finds no paused run and does nothing).
    """
    if redis is None:
        logger.warning(
            "no Redis: webhook deduplication is disabled for this delivery",
            extra={"fields": {"delivery": delivery_id}},
        )
        return True
    try:
        return bool(
            await redis.set(f"{DEDUPE_PREFIX}{delivery_id}", "1", ex=DEDUPE_TTL_SECONDS, nx=True)
        )
    except Exception as exc:  # noqa: BLE001 - reported, not fatal
        logger.warning(
            "could not deduplicate this webhook",
            extra={"fields": {"delivery": delivery_id, "error": f"{type(exc).__name__}: {exc}"}},
        )
        return True


async def forget(redis: Any, delivery_id: str) -> None:
    """Give the delivery id back, so a retry of this delivery is not dropped as a duplicate.

    The dedupe claim is taken early and on purpose -- `SET NX` is the only atomic point at
    which two replicas can be stopped from both acting on one delivery. But the claim is a
    promise to *handle* the delivery, and a 503 breaks that promise: it asks Sevline to send
    the same delivery again. Without this the retry would arrive, find its id already claimed,
    and be dropped -- and the decision would never reach the paused run. Only the paths that
    ask for a retry release the key; a delivery that was handled keeps it for the full TTL.
    """
    if redis is None:
        return
    try:
        await redis.delete(f"{DEDUPE_PREFIX}{delivery_id}")
    except Exception as exc:  # noqa: BLE001 - reported, not fatal
        # The retry will now be dropped as a duplicate, which is why this is a warning and not
        # a debug line: the decision is stuck until somebody re-decides it in the UI.
        logger.warning(
            "could not release the dedupe key; a retry of this delivery will be dropped",
            extra={"fields": {"delivery": delivery_id, "error": f"{type(exc).__name__}: {exc}"}},
        )


async def _confirm(
    sevline: Any, action_id: str, claimed: str, *, redis: Any = None, delivery_id: str = ""
) -> tuple[bool, str, dict[str, Any]]:
    """Read the ActionRequest back and check it says what the webhook claims.

    An unreachable Sevline is a *refusal to resume*, answered 503 so the delivery is retried.
    The alternative -- trusting the body -- would mean a forged webhook that passed the
    signature could approve an action, and the whole point of this check is that it cannot.
    """
    try:
        payload = await sevline.get_action(action_id)
    except SevlineUnavailable as exc:
        # Asking for a retry, so the claim on this delivery id has to go back.
        await forget(redis, delivery_id)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"cannot confirm the decision with Sevline: {exc}",
        ) from exc
    except SevlineError as exc:
        return False, f"Sevline would not return action {action_id}: {exc}", {}

    action = payload.get("action", payload)
    recorded = str(action.get("status", ""))
    wanted = {"approve": ("approved", "auto_approved"), "reject": ("rejected",)}[claimed]
    if recorded not in wanted:
        return (
            False,
            f"the webhook claims {claimed!r} but Sevline records this action as {recorded!r}",
            {},
        )
    # The action itself is handed back, not just its status: it carries who decided it, and
    # the webhook body does not. Reading the name from the record rather than the claim is the
    # same argument as reading the status from it -- and it is free, since it is already here.
    return True, recorded, action


async def _handle_lifecycle(
    svc: Services, event: str, delivery_id: str, payload: dict[str, Any]
) -> None:
    """The events that do not resume a run but do start work of their own (Session 9).

    Neither of these trusts the body any more than the decision path does. The webhook says
    "this incident was resolved" or "somebody accepted the draft"; both handlers then read the
    incident back from Sevline and decide from the record -- the postmortem writer refuses if
    a draft has already been accepted or a human has already written the postmortem, and the
    learner refuses to index anything nobody has accepted. So a forged body that somehow
    passed the signature can at worst cause a read.

    Scheduled rather than awaited: a model call takes tens of seconds and Sevline retries a
    delivery it has not had a 2xx for, so waiting here would produce a second draft of the
    same incident.
    """
    incident_id = str(payload.get("incidentId", ""))
    if event == "incident.status_changed" and str(payload.get("to", "")) == "resolved":
        if svc.postmortem is None or not incident_id:
            logger.info(
                "resolved incident, but no postmortem writer is available",
                extra={"fields": {"delivery": delivery_id, "incident": incident_id}},
            )
            return
        logger.info(
            "incident resolved: drafting a postmortem",
            extra={"fields": {"delivery": delivery_id, "incident": incident_id}},
        )
        svc.postmortem.schedule(incident_id)
        return

    if event == "postmortem_draft.accepted":
        if svc.learner is None or not incident_id:
            return
        logger.info(
            "postmortem accepted: indexing it into the corpus",
            extra={"fields": {"delivery": delivery_id, "incident": incident_id}},
        )
        svc.learner.schedule(incident_id)
        return

    logger.info(
        "sevline webhook with nothing to do",
        extra={"fields": {"event": event, "delivery": delivery_id}},
    )


@router.post("/sevline", status_code=status.HTTP_204_NO_CONTENT)
async def receive_sevline_webhook(
    request: Request,
    svc: Svc,
    x_sevline_event: str = Header(...),
    x_sevline_delivery: str = Header(...),
    x_sevline_timestamp: str = Header(...),
    x_sevline_signature: str = Header(...),
) -> None:
    secret = config.WEBHOOK_SECRET
    if not secret:
        logger.error("WEBHOOK_SECRET is not set: refusing every Sevline webhook")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhooks are not configured")

    body = await request.body()
    if not verify_signature(
        secret=secret, timestamp=x_sevline_timestamp, body=body, signature=x_sevline_signature
    ):
        logger.warning("webhook signature rejected", extra={"fields": {"id": x_sevline_delivery}})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bad signature")

    try:
        age = time.time() - int(x_sevline_timestamp)
    except ValueError as err:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad timestamp") from err
    if abs(age) > MAX_AGE_SECONDS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Timestamp outside the allowed window")

    if not await remember(svc.redis, x_sevline_delivery):
        logger.info("duplicate webhook ignored", extra={"fields": {"id": x_sevline_delivery}})
        return

    try:
        payload = await request.json()
    except ValueError as err:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body was not JSON") from err
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body was not an object")

    verdict = DECIDING_EVENTS.get(x_sevline_event)
    if verdict is None:
        await _handle_lifecycle(svc, x_sevline_event, x_sevline_delivery, payload)
        return

    action_id = str(payload.get("actionId", ""))
    if not action_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No actionId in the body")

    confirmed, detail, action = await _confirm(
        svc.sevline, action_id, verdict, redis=svc.redis, delivery_id=x_sevline_delivery
    )
    if not confirmed:
        # Not a 4xx: the delivery was well formed and correctly signed, and retrying it will
        # not change Sevline's record. Logged loudly, because this is what a forged or stale
        # webhook looks like and somebody should be able to find it.
        logger.warning(
            "refusing to resume on a decision Sevline does not record",
            extra={
                "fields": {
                    "delivery": x_sevline_delivery,
                    "action": action_id,
                    "claimed": verdict,
                    "detail": detail,
                }
            },
        )
        return

    run = await repo.run_for_action(action_id)
    if run is None:
        logger.warning(
            "no run is waiting on this action",
            extra={"fields": {"action": action_id, "event": x_sevline_event}},
        )
        return

    decision = {
        "decision": verdict,
        "reason": str(payload.get("reason", "")),
        # From Sevline's record first, the body second. A rejection that names the person who
        # made it is worth far more to the next reader than "a responder", and the escalation
        # quotes this straight back.
        "by": str(
            (action.get("decidedBy") or {}).get("name")
            or payload.get("decidedByName", "")
            or "a responder"
        ),
        "decidedAt": str(payload.get("decidedAt", "")),
        "actionId": action_id,
        "sevlineStatus": detail,
    }
    resumed = await svc.runner.resume(run["id"], decision)
    logger.info(
        "sevline decision handled",
        extra={
            "fields": {
                "event": x_sevline_event,
                "delivery": x_sevline_delivery,
                "action": action_id,
                "run_id": run["id"],
                "resumed": resumed,
            }
        },
    )
