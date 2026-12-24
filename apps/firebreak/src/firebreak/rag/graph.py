"""Dependency expansion: given a service, which other services' documents also matter.

An incident on checkout is very often about payment, so a query about checkout should surface
payment's runbook too -- at lower weight, because it is a guess about relevance rather than a
match on the text.

Two sources, in order of preference:

1. **Jaeger's observed graph**, which reflects what is actually calling what right now. Preferred
   when the lab is up, because it notices a dependency nobody wrote down.
2. **`service-catalog.yaml`**, read from disk. Used when Jaeger is unreachable, which during an
   incident is not a remote possibility.

Edges are followed in both directions. Upstream matters because a caller's symptoms are evidence
about a callee; downstream matters because a callee is where the cause usually is.
"""

from __future__ import annotations

import logging
import pathlib
from functools import lru_cache
from typing import Any

import yaml

log = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _catalog(path: str) -> dict[str, Any]:
    p = pathlib.Path(path)
    if not p.is_file():
        return {}
    try:
        return yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as exc:
        log.warning("service catalog is not valid YAML", extra={"error": str(exc)})
        return {}


def neighbours(service: str, corpus_root: pathlib.Path | str) -> list[str]:
    """One hop from `service`, both directions, from the catalog on disk."""
    if not service or service == "general":
        return []
    doc = _catalog(str(pathlib.Path(corpus_root) / "service-catalog.yaml"))
    services = doc.get("services") or {}
    out: set[str] = set()

    # Downstream: what this service calls.
    own = services.get(service) or {}
    out.update(own.get("depends_on") or [])

    # Upstream: who calls it.
    for name, svc in services.items():
        if service in ((svc or {}).get("depends_on") or []):
            out.add(name)

    out.discard(service)
    return sorted(out)


def neighbours_from_jaeger(service: str, edges: list[dict[str, Any]]) -> list[str]:
    """One hop from `service` in Jaeger's observed graph.

    `edges` is what `mcp-jaeger`'s `service_dependencies` returns: records with a parent and a
    child. Taking both directions for the same reason as above.
    """
    out: set[str] = set()
    for edge in edges or []:
        parent = str(edge.get("parent") or edge.get("caller") or "")
        child = str(edge.get("child") or edge.get("callee") or "")
        if parent == service and child:
            out.add(child)
        elif child == service and parent:
            out.add(parent)
    out.discard(service)
    return sorted(out)
