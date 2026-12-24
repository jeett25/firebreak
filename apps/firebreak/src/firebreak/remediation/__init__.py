"""Firebreak's client for the remediation service, over A2A."""

from .client import (
    RemediationAnswer,
    RemediationClient,
    RemediationUnavailable,
)

__all__ = [
    "RemediationAnswer",
    "RemediationClient",
    "RemediationUnavailable",
]
