"""Turning Alertmanager's payload into something a run can be opened from.

Pure functions: no I/O, no clock, no database. Everything that decides *what* an incident
is called, how bad it is and which services it touches lives here so it can be read and
tested on its own, and so the consumer below stays a loop that moves messages.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

# Alertmanager severity labels mapped to Sevline severities. A label we have never seen
# becomes SEV3: noticeable, not an emergency, and a human can change it.
SEVERITY_FROM_LABEL = {
    "critical": "SEV1",
    "page": "SEV1",
    "high": "SEV2",
    "warning": "SEV2",
    "medium": "SEV3",
    "low": "SEV4",
    "info": "SEV4",
    "none": "SEV4",
}
DEFAULT_SEVERITY = "SEV3"

# Labels Alertmanager and the OTel Demo attach that name a service.
SERVICE_LABELS = ("service", "service_name", "job", "exported_job")


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Alert(_Camel):
    status: str
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    fingerprint: str = ""

    @property
    def name(self) -> str:
        return self.labels.get("alertname", "alert")

    @property
    def service(self) -> str:
        for label in SERVICE_LABELS:
            value = self.labels.get(label, "").strip()
            if value:
                return value
        return ""

    @property
    def severity(self) -> str:
        label = self.labels.get("severity", "").strip().lower()
        return SEVERITY_FROM_LABEL.get(label, DEFAULT_SEVERITY)


class AlertmanagerWebhook(_Camel):
    """Alertmanager webhook payload, format version 4."""

    version: str = "4"
    group_key: str = ""
    status: str = "firing"
    alerts: list[Alert] = Field(default_factory=list)
    common_labels: dict[str, str] = Field(default_factory=dict)
    external_url: str = ""


def grouping_key(payload: AlertmanagerWebhook) -> str:
    """One outage, one key.

    Alertmanager's own `groupKey` is used when it is there -- it already encodes the route's
    grouping rules, which is a better answer than anything invented here. Without it the key
    is built from the alert name and service, so an alert posted by hand or by the eval
    runner still groups the way the real thing would.
    """
    if payload.group_key.strip():
        return payload.group_key.strip()
    first = payload.alerts[0] if payload.alerts else None
    if first is None:
        return "ungrouped"
    return json.dumps(
        {"alertname": first.name, "service": first.service}, sort_keys=True, separators=(",", ":")
    )


def worst_severity(alerts: list[Alert]) -> str:
    # "SEV1" sorts before "SEV4", and SEV1 is the worst, so min() is the worst severity.
    # That is a coincidence of the naming, so it is stated here rather than relied on quietly.
    firing = [a for a in alerts if a.status == "firing"] or alerts
    return min((a.severity for a in firing), default=DEFAULT_SEVERITY)


def affected_services(alerts: list[Alert]) -> list[str]:
    """Worst first, deduplicated, capped at the 8 Sevline accepts."""
    ordered: list[str] = []
    for alert in sorted(alerts, key=lambda a: (a.severity, a.status != "firing")):
        service = alert.service
        if service and service not in ordered:
            ordered.append(service)
    return ordered[:8] or ["unknown"]


def incident_title(alerts: list[Alert]) -> str:
    """Sevline requires 5 to 120 characters, so this pads and truncates rather than trusting
    the alert to be a sensible length."""
    firing = [a for a in alerts if a.status == "firing"] or alerts
    if not firing:
        return "Alert with no detail"
    first = firing[0]
    service = first.service
    title = f"{first.name} on {service}" if service else first.name
    if len(firing) > 1:
        title = f"{title} (+{len(firing) - 1} more)"
    title = title.strip() or "Alert"
    if len(title) < 5:
        title = f"{title} alert"
    return title[:120]


def incident_description(payload: AlertmanagerWebhook) -> str:
    """What a human reads first. The annotations carry the rule's own summary, which is
    better prose than anything generated from the labels."""
    lines: list[str] = []
    for alert in payload.alerts[:10]:
        marker = "FIRING" if alert.status == "firing" else "RESOLVED"
        summary = alert.annotations.get("summary") or alert.annotations.get("description") or ""
        when = alert.starts_at.isoformat() if alert.starts_at else "unknown start"
        labels = " ".join(f"{k}={v}" for k, v in sorted(alert.labels.items()) if k != "alertname")
        lines.append(f"[{marker}] {alert.name} at {when}\n  {summary}\n  {labels}".rstrip())
    if len(payload.alerts) > 10:
        lines.append(f"... and {len(payload.alerts) - 10} more alerts in this group.")
    body = "\n\n".join(lines)
    return f"Opened by Firebreak from Alertmanager.\n\n{body}"[:4000]


def fingerprint_for_incident(payload: AlertmanagerWebhook) -> str:
    """What Sevline deduplicates the incident on.

    The group key, not an individual alert's fingerprint: an outage that fires three
    alert rules must become one incident, and Sevline's unique index is on this value.
    """
    return grouping_key(payload)[:200]


def summarise(payload: AlertmanagerWebhook) -> dict[str, Any]:
    """Everything a run needs from a webhook, as plain data."""
    return {
        "group_key": grouping_key(payload),
        "title": incident_title(payload.alerts),
        "severity": worst_severity(payload.alerts),
        "services": affected_services(payload.alerts),
        "description": incident_description(payload),
        "alert_fingerprint": fingerprint_for_incident(payload),
        "firing": sum(1 for a in payload.alerts if a.status == "firing"),
        "resolved": sum(1 for a in payload.alerts if a.status == "resolved"),
    }
