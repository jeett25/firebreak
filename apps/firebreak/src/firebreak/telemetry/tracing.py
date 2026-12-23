"""OpenTelemetry and LangSmith.

Two exporters, because they answer different questions. OTLP spans go wherever
`OTEL_EXPORTER_OTLP_ENDPOINT` points -- in the lab that is the demo's own collector, so a
Firebreak run appears in Jaeger beside the shop traces it was investigating, which is the
view that makes the whole system legible. LangSmith is turned on by setting its environment
variables, which is all LangChain needs: every model call and every graph node is then traced
with its prompts, and that is the view for debugging an agent.

Both are optional. With neither configured this module installs a no-op tracer and the
service runs exactly as before -- tracing that can take a service down is worse than no
tracing.

Attribute names follow the OpenTelemetry GenAI semantic conventions where they exist
(`gen_ai.*`). `run_id` and `sevline_incident_id` are ours, and they are on every span so a
trace can be found from an incident.
"""

from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import Iterator

from firebreak import config

logger = logging.getLogger(__name__)

_tracer = None


def configure() -> None:
    """Install the exporters that are configured. Safe to call once at startup."""
    global _tracer

    if config.LANGSMITH_API_KEY:
        # LangChain reads these from the environment at call time; there is no API to pass
        # them in, so they are set here rather than asked of whoever runs the container.
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_API_KEY", config.LANGSMITH_API_KEY)
        os.environ.setdefault("LANGSMITH_PROJECT", config.LANGSMITH_PROJECT)
        logger.info("langsmith tracing on", extra={"fields": {"project": config.LANGSMITH_PROJECT}})

    if not config.OTEL_EXPORTER_OTLP_ENDPOINT:
        logger.info("no OTLP endpoint set; spans are not exported")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(
            resource=Resource.create(
                {"service.name": config.SERVICE_NAME, "service.version": "0.1.0"}
            )
        )
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer("firebreak")
        logger.info(
            "otlp tracing on",
            extra={"fields": {"endpoint": config.OTEL_EXPORTER_OTLP_ENDPOINT}},
        )
    except Exception:
        # A broken exporter must not stop the service from investigating.
        logger.exception("could not configure OTLP tracing; continuing without it")


@contextlib.contextmanager
def run_span(run_id: str, **attributes: str) -> Iterator[None]:
    """Wrap a whole run in one span, so every model call hangs under it."""
    if _tracer is None:
        yield
        return
    with _tracer.start_as_current_span("firebreak.run") as span:
        span.set_attribute("firebreak.run_id", run_id)
        span.set_attribute("gen_ai.system", config.LLM_PROVIDER)
        span.set_attribute("gen_ai.request.model", config.COMMANDER_MODEL)
        for key, value in attributes.items():
            if value:
                span.set_attribute(key, value)
        yield


@contextlib.contextmanager
def agent_span(agent: str, run_id: str, model: str) -> Iterator[None]:
    if _tracer is None:
        yield
        return
    with _tracer.start_as_current_span(f"firebreak.agent.{agent}") as span:
        span.set_attribute("firebreak.run_id", run_id)
        span.set_attribute("gen_ai.agent.name", agent)
        span.set_attribute("gen_ai.request.model", model)
        yield


def enabled() -> dict[str, bool]:
    return {
        "otlp": _tracer is not None,
        "langsmith": bool(config.LANGSMITH_API_KEY),
    }
