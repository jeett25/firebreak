"""Alertmanager webhook. Session 1 only logs alerts; Session 6 puts them on the Redis Stream."""

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/alerts")


class _AlertmanagerModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Alert(_AlertmanagerModel):
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: datetime
    ends_at: datetime | None = None
    fingerprint: str


class AlertmanagerWebhook(_AlertmanagerModel):
    """Alertmanager webhook payload, format version 4."""

    version: str
    group_key: str
    status: Literal["firing", "resolved"]
    alerts: list[Alert]


@router.post("/alertmanager", status_code=status.HTTP_202_ACCEPTED)
async def receive_alerts(payload: AlertmanagerWebhook) -> dict[str, int]:
    for alert in payload.alerts:
        logger.info(
            "alert received",
            extra={"fields": {"group_key": payload.group_key, "alert": alert.model_dump()}},
        )
    return {"received": len(payload.alerts)}
