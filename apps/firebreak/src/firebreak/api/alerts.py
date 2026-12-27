"""The Alertmanager webhook.

Its whole job is to get the payload onto the Redis Stream and answer. Nothing slow happens
here: no database write, no model, no Sevline call. Alertmanager retries a webhook that does
not answer quickly, and an endpoint that does the real work inline turns one outage into a
pile of duplicate notifications.

The parsing is done twice on purpose -- once here to reject a malformed body with a 422, and
once in the consumer, which cannot trust that the message it reads was written by this
version of this code.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from firebreak import config
from firebreak.intake.alerts import AlertmanagerWebhook, summarise
from firebreak.intake.consumer import publish_alert

from .deps import Services, services

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/alerts")

Svc = Annotated[Services, Depends(services)]


@router.post("/alertmanager", status_code=status.HTTP_202_ACCEPTED)
async def receive_alerts(payload: AlertmanagerWebhook, svc: Svc) -> dict[str, Any]:
    if config.REPLAY_MODE:
        # The public demo serves recorded runs. An alert arriving here would start a real
        # investigation, spend real model quota and try to act on a system that is not there.
        # 503 rather than 404 because the route exists and is simply closed: Alertmanager's
        # retry is the right behaviour if this deployment is ever switched back to live.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "This Firebreak is in replay mode (DEMO_MODE=replay) and does not accept alerts",
        )

    if svc.redis is None:
        # Fails loudly rather than dropping the alert: Alertmanager will retry a 503, and a
        # retried alert is recoverable where a swallowed one is not.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Firebreak cannot reach Redis, so it cannot accept alerts",
        )

    facts = summarise(payload)
    message_id = await publish_alert(svc.redis, payload.model_dump(mode="json", by_alias=True))
    logger.info(
        "alert queued",
        extra={
            "fields": {
                "stream_id": message_id,
                "stream": config.ALERT_STREAM,
                "group_key": facts["group_key"],
                "firing": facts["firing"],
                "resolved": facts["resolved"],
            }
        },
    )
    return {
        "received": len(payload.alerts),
        "streamId": message_id,
        "groupKey": facts["group_key"],
    }
