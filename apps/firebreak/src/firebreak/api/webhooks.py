"""Sevline webhooks.

Session 2 stub: it verifies the signature and the timestamp window, dedupes on the
delivery id and logs. Session 8 replaces the body with `Command(resume=...)` so an
approval continues the paused LangGraph run.
"""

import hashlib
import hmac
import logging
import os
import time
from collections import OrderedDict

from fastapi import APIRouter, Header, HTTPException, Request, status

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks")

# A delivery signed more than this long ago is refused, so a captured request cannot
# be replayed later. The signature covers the timestamp, so it cannot be refreshed.
MAX_AGE_SECONDS = 300

# Sevline retries until it gets a 2xx, so the same delivery can arrive twice. Acting
# on it twice would approve an action twice; the id makes the handler idempotent.
# Bounded, because an unbounded set is a memory leak; Session 6 moves this to Redis.
_seen: OrderedDict[str, float] = OrderedDict()
_SEEN_LIMIT = 1000


def _remember(delivery_id: str) -> bool:
    """True if this delivery is new."""
    if delivery_id in _seen:
        return False
    _seen[delivery_id] = time.time()
    while len(_seen) > _SEEN_LIMIT:
        _seen.popitem(last=False)
    return True


def verify_signature(*, secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    expected = hmac.new(
        secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256
    ).hexdigest()
    # Constant time: a plain `==` leaks how much of the signature was right through
    # how long the comparison took, which is enough to forge one byte at a time.
    return hmac.compare_digest(f"sha256={expected}", signature)


@router.post("/sevline", status_code=status.HTTP_204_NO_CONTENT)
async def receive_sevline_webhook(
    request: Request,
    x_sevline_event: str = Header(...),
    x_sevline_delivery: str = Header(...),
    x_sevline_timestamp: str = Header(...),
    x_sevline_signature: str = Header(...),
) -> None:
    secret = os.environ.get("WEBHOOK_SECRET", "")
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

    if not _remember(x_sevline_delivery):
        logger.info("duplicate webhook ignored", extra={"fields": {"id": x_sevline_delivery}})
        return

    logger.info(
        "sevline webhook",
        extra={
            "fields": {
                "event": x_sevline_event,
                "delivery": x_sevline_delivery,
                "body": body.decode("utf-8", "replace")[:2000],
            }
        },
    )
