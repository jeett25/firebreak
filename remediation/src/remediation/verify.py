"""Did the fix work? Asked of Prometheus, not of a model.

Verification is the part of this service that is easiest to fake and most damaging to fake.
A fluent "the service has recovered" is worth nothing; a recording rule read three times
twenty seconds apart is worth something. So the signal is a PromQL query against the same
recording rules the alert fires on, and the result is arithmetic.

Three design points:

**The settle wait.** The rules are two-minute rate windows. Querying immediately after a fix
measures a window that is still mostly made of the broken minutes before it, so the first
sample would almost always be unhealthy and verification would fail for every action that
worked. `settle_seconds` is that window plus a scrape.

**Consecutive, not cumulative.** A service recovering from a flag flip crosses the threshold
and then wobbles. Requiring N *consecutive* healthy samples rather than N healthy samples
anywhere in the window is what distinguishes recovered from flickering.

**Absent is not healthy.** A query that returns no series is reported as `unknown`, never as
below threshold. A service that has stopped emitting spans entirely looks identical to a
service with a zero error ratio, and treating the two the same is how a verification loop
declares a dead service fixed.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import config
from .policy import Verification

logger = logging.getLogger(__name__)

# The recording rules from infra/prometheus/rules/. Named here rather than built from strings
# at the call site, so the one place to look for "what counts as recovered" is this table.
SIGNALS: dict[str, str] = {
    "error_ratio": 'service:request_errors:ratio_rate2m{service_name="%s"}',
    "latency_p95": 'service:request_duration_ms:p95_2m{service_name="%s"}',
}

SIGNAL_LABEL = {
    "error_ratio": "error ratio",
    "latency_p95": "p95 latency (ms)",
}


class PrometheusUnavailable(RuntimeError):
    """Could not query. Verification reports `unknown`, which is not success."""


@dataclass
class Sample:
    at: float
    value: float | None
    healthy: bool


@dataclass
class VerificationOutcome:
    """`verified` is the only success. `unknown` exists so that "we could not tell" is a
    distinct answer from "it did not recover" -- the first needs a human to look, the second
    needs the undo."""

    status: str  # verified | verification_failed | unknown
    signal: str
    query: str
    threshold: float
    samples: list[Sample] = field(default_factory=list)
    consecutive_healthy: int = 0
    required: int = 0
    reason: str = ""
    elapsed_seconds: float = 0.0

    def as_detail(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "signal": self.signal,
            "signalLabel": SIGNAL_LABEL.get(self.signal, self.signal),
            "query": self.query,
            "threshold": self.threshold,
            "required": self.required,
            "consecutiveHealthy": self.consecutive_healthy,
            "elapsedSeconds": round(self.elapsed_seconds, 1),
            "reason": self.reason,
            "samples": [
                {"value": s.value, "healthy": s.healthy, "atOffsetSeconds": round(s.at, 1)}
                for s in self.samples
            ],
        }


class Verifier:
    def __init__(
        self,
        base_url: str = config.PROMETHEUS_URL,
        timeout: float = config.PROMETHEUS_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def reachable(self, budget: float = 2.0) -> bool:
        try:
            response = await self._http.get("/-/ready", timeout=budget)
            return response.status_code < 500
        except httpx.HTTPError:
            return False

    def query_for(self, signal: str, service: str) -> str:
        template = SIGNALS.get(signal)
        if template is None:
            raise PrometheusUnavailable(f"no verification signal named {signal!r}")
        if not service:
            raise PrometheusUnavailable(
                f"the {signal!r} signal is per service and the action named none, so there is "
                "nothing to measure"
            )
        return template % service

    async def instant(self, query: str) -> float | None:
        """One scalar, or None when the query matched no series. See the module docstring on
        why those two are not the same thing."""
        try:
            response = await self._http.get("/api/v1/query", params={"query": query})
        except httpx.HTTPError as exc:
            raise PrometheusUnavailable(
                f"could not reach Prometheus at {self.base_url}: {type(exc).__name__}"
            ) from exc
        if response.is_error:
            raise PrometheusUnavailable(
                f"Prometheus answered {response.status_code}: {response.text.strip()[:200]}"
            )
        payload = response.json()
        if payload.get("status") != "success":
            raise PrometheusUnavailable(f"Prometheus refused the query: {payload.get('error', '')}")
        result = (payload.get("data") or {}).get("result") or []
        if not result:
            return None
        try:
            return float(result[0]["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    async def watch(
        self,
        *,
        signal: str,
        service: str,
        settings: Verification,
        on_sample: Any = None,
    ) -> VerificationOutcome:
        """Wait out the settle, then sample until the signal has been healthy long enough or
        the window runs out.

        `on_sample` is an optional async callback, used to stream progress over A2A: a
        four-minute silence and a four-minute wait look identical from the other end.
        """
        query = self.query_for(signal, service)
        outcome = VerificationOutcome(
            status="unknown",
            signal=signal,
            query=query,
            threshold=settings.threshold,
            required=settings.required_healthy_samples,
        )
        started = time.monotonic()

        await asyncio.sleep(settings.settle_seconds)

        consecutive = 0
        unknown_samples = 0
        while time.monotonic() - started < settings.window_seconds:
            try:
                value = await self.instant(query)
            except PrometheusUnavailable as exc:
                outcome.status = "unknown"
                outcome.reason = str(exc)
                outcome.elapsed_seconds = time.monotonic() - started
                return outcome

            healthy = value is not None and value < settings.threshold
            sample = Sample(at=time.monotonic() - started, value=value, healthy=healthy)
            outcome.samples.append(sample)
            if value is None:
                unknown_samples += 1
            consecutive = consecutive + 1 if healthy else 0
            outcome.consecutive_healthy = max(outcome.consecutive_healthy, consecutive)

            if on_sample is not None:
                await on_sample(sample, consecutive, settings.required_healthy_samples)

            if consecutive >= settings.required_healthy_samples:
                outcome.status = "verified"
                outcome.reason = (
                    f"{SIGNAL_LABEL.get(signal, signal)} stayed below {settings.threshold} for "
                    f"{consecutive} consecutive samples"
                )
                outcome.elapsed_seconds = time.monotonic() - started
                return outcome

            await asyncio.sleep(settings.sample_interval_seconds)

        outcome.elapsed_seconds = time.monotonic() - started
        # Every sample empty means the service is not reporting, which is a different problem
        # from the service reporting bad numbers, and it is not an argument for an undo.
        if outcome.samples and unknown_samples == len(outcome.samples):
            outcome.status = "unknown"
            outcome.reason = (
                f"{query} returned no series for the whole window, so the signal could not be "
                "read. This is not the same as a healthy signal: the service may not be "
                "reporting at all."
            )
            return outcome
        last = outcome.samples[-1].value if outcome.samples else None
        outcome.status = "verification_failed"
        outcome.reason = (
            f"{SIGNAL_LABEL.get(signal, signal)} did not stay below {settings.threshold} for "
            f"{settings.required_healthy_samples} consecutive samples within "
            f"{int(settings.window_seconds)}s"
            + (f" (last reading {last})" if last is not None else "")
        )
        return outcome
