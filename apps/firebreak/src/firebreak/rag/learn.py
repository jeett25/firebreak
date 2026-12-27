"""The learning loop: an accepted postmortem becomes a retrievable document.

This is the only part of the corpus that Firebreak writes itself, and it closes the circle
the Knowledge agent's recency boost has been waiting for since Session 7 -- that boost only
applies to `doc_type: postmortem`, and until now there were none.

**What counts as learnable.** A draft the agent wrote is not: feeding an agent's own output
back to it as knowledge is how a system convinces itself of something it guessed. A draft a
responder has *accepted* is, because accepting is a person putting their name next to it, and
a postmortem they have since edited and saved is better still -- so when both exist, the
human-saved `postmortem` wins and the draft is ignored.

**Why it is rendered as markdown first.** The chunker is the one that already works: headings
become sections, each chunk gets its contextual header, embeddings are reused when nothing
changed. Rendering the postmortem into the same markdown shape as a runbook means postmortems
go through exactly that path rather than a second, parallel one that would drift from it.

The source path (`postmortems/INC-16.md`) is a fiction -- no such file exists -- and it is a
deliberate one: `source` is the citation a Knowledge finding quotes, and `postmortems/INC-16`
is what a responder can act on. `ingest.py` knows to leave these rows alone when it prunes the
file corpus, which is the one place where the fiction has to be told the truth.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from . import embed, store
from .chunk import chunk_markdown

log = logging.getLogger(__name__)

# Every postmortem's source path starts with this. `ingest.py` uses the same prefix to decide
# what it must not prune, so it is defined here, beside what produces it.
SOURCE_PREFIX = "postmortems/"


def source_for(key: str) -> str:
    return f"{SOURCE_PREFIX}{key or 'unknown'}.md"


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat(timespec="seconds")
    return str(value or "")


def render(incident: dict[str, Any]) -> str:
    """One incident's postmortem as a markdown document, with front matter.

    The front matter is what the chunker reads for `doc_type`, `service` and the date, and
    the date is what the recency boost acts on. `service` is the first service on the
    incident: a postmortem about checkout should be found by a query about checkout, and the
    chunker takes one service per document.
    """
    written = incident.get("postmortem") or {}
    draft = incident.get("postmortemDraft") or {}
    body = written if str(written.get("summary", "")).strip() else draft
    services = incident.get("services") or []
    key = incident.get("key", "")
    when = _iso(incident.get("resolvedAt") or incident.get("closedAt") or incident.get("createdAt"))

    lines = [
        "---",
        "doc_type: postmortem",
        f"service: {services[0] if services else 'general'}",
        f"title: {key} {incident.get('title', '')}".rstrip(),
        f"date: {when}",
        "---",
        "",
        f"# {key} {incident.get('title', '')}".rstrip(),
        "",
        f"{incident.get('peakSeverity') or incident.get('severity', '')} incident"
        f"{', services ' + ', '.join(services) if services else ''}."
        f" Opened {_iso(incident.get('createdAt'))}."
        f" Resolved {_iso(incident.get('resolvedAt')) or 'not recorded'}.",
        "",
        "## What happened",
        "",
        str(body.get("summary", "")).strip() or "Not recorded.",
        "",
        "## Root cause",
        "",
        str(body.get("rootCause", "")).strip() or "Not recorded.",
        "",
        "## Impact",
        "",
        str(body.get("impact", "")).strip() or "Not recorded.",
        "",
        "## Follow-up",
        "",
    ]
    items = body.get("actionItems") or []
    if items:
        for item in items:
            owner = str(item.get("owner", "")).strip()
            lines.append(
                f"- {str(item.get('title', '')).strip()}" + (f" (owner: {owner})" if owner else "")
            )
    else:
        lines.append("None recorded.")
    lines.append("")
    return "\n".join(lines)


def accepted_body(incident: dict[str, Any]) -> dict[str, Any] | None:
    """The postmortem text worth learning from, or None if there is none yet.

    A draft nobody has accepted is excluded here rather than in the caller, so that every
    path into the corpus answers the "who stood behind this?" question the same way.
    """
    written = incident.get("postmortem") or {}
    if str(written.get("summary", "")).strip():
        return written
    draft = incident.get("postmortemDraft") or {}
    if draft.get("acceptedAt") and str(draft.get("summary", "")).strip():
        return draft
    return None


async def index_incident(incident: dict[str, Any]) -> dict[str, Any]:
    """Chunk, embed and upsert one incident's postmortem. Idempotent by content hash."""
    key = incident.get("key") or str(incident.get("id") or "")
    if accepted_body(incident) is None:
        return {"indexed": 0, "skipped": "no accepted postmortem on this incident"}

    source = source_for(key)
    chunks = chunk_markdown(render(incident), source)
    if not chunks:
        return {"indexed": 0, "skipped": "the postmortem rendered to nothing"}

    vectors: list[list[float] | None] = [None] * len(chunks)
    try:
        vectors = list(await embed.embed_documents([c.embed_text for c in chunks]))
    except Exception as exc:  # noqa: BLE001
        # Same trade as the file ingest: a postmortem that lexical search can find beats one
        # that is not in the corpus at all.
        log.warning(
            "could not embed a postmortem; writing it without vectors",
            extra={"fields": {"incident": key, "err": str(exc)[:200]}},
        )

    result = await store.upsert(chunks, vectors)
    # A re-accepted, re-edited postmortem has fewer or differently named sections than the
    # first version; without this the old ones stay retrievable for ever.
    pruned = await store.prune_sections(source, sorted({c.section for c in chunks}))
    out = {
        "incident": key,
        "source": source,
        "indexed": len(chunks),
        "pruned": pruned,
        **result,
    }
    log.info("postmortem indexed", extra={"fields": out})
    return out


class Learner:
    """Indexes an incident's postmortem when Sevline says a responder accepted it."""

    def __init__(self, sevline: Any) -> None:
        self.sevline = sevline

    def schedule(self, incident_id: str) -> None:
        import asyncio

        task = asyncio.create_task(self._run(incident_id), name=f"learn:{incident_id}")
        # Held by the event loop only; the result is logged by `_run`.
        task.add_done_callback(lambda _t: None)

    async def _run(self, incident_id: str) -> None:
        from firebreak.sevline import SevlineError, SevlineUnavailable

        try:
            payload = await self.sevline.get_incident(incident_id)
        except (SevlineError, SevlineUnavailable) as exc:
            log.warning(
                "could not read an incident to index its postmortem",
                extra={"fields": {"incident": incident_id, "err": str(exc)[:200]}},
            )
            return
        try:
            await index_incident(payload.get("incident", payload) or {})
        except Exception:  # noqa: BLE001 - indexing must never take the process down
            log.exception(
                "postmortem indexing failed", extra={"fields": {"incident": incident_id}}
            )
