"""Shared fixtures. Deliberately thin: these tests exercise pure functions and fakes.

Nothing here starts a container. The parts of Firebreak that need Postgres, Redis, five MCP
servers and a model are exercised by `make mcp-smoke` and the eval suite; what is worth
unit-testing is the logic that decides things -- grouping, signatures, policy, scoring -- and
that logic was written to be callable without any of them.
"""

from __future__ import annotations

import os

# Set before `firebreak.config` is imported anywhere: it reads the environment once, at import.
os.environ.setdefault("DATABASE_URL", "postgresql://firebreak:test@localhost:5432/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("SEVLINE_URL", "http://sevline.test")
os.environ.setdefault("WEBHOOK_SECRET", "test-webhook-secret-at-least-32-characters")
