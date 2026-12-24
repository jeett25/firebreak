"""JSON logging, the same shape Firebreak and the MCP servers emit.

One format across the stack means `make logs` can be read without switching parsers, and the
`fields` convention -- structured context under one key rather than interpolated into the
message -- means a grep for an action id finds every line about it.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)[-2000:]
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # The SDKs are chatty at INFO about every request; the lines that matter are ours.
    for noisy in ("httpx", "httpcore", "openai", "a2a", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
