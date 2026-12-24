"""Turning the corpus into retrievable passages.

Pure functions: they take text and return chunks, touch no database and load no model, so the
chunking can be reasoned about and (in Session 11) tested without any of the rest.

Two decisions are worth stating because they are the ones that decide whether retrieval works.

**Split at headings, not at a token count.** A runbook's sections are already the unit a person
would quote -- "how do I confirm this" is one idea and "how do I fix it" is another. A fixed-size
window would cut through the middle of both and leave chunks that answer nothing completely.

**Embed a contextual header, store the body.** "Turn the flag off. Tier 2, reversible." is almost
meaningless on its own: it is true of a dozen runbooks, and its embedding sits in the middle of all
of them. Prefixed with `runbook / payment / payment runbook > Fix` it becomes a specific claim about
a specific service. The header is embedded and indexed but not kept in `body`, so the agent reads
clean prose and the vector carries the context.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import yaml

# Chunks smaller than this are merged into the next one: a heading with a single sentence under it
# ("## Fix\nTurn the flag off.") retrieves badly alone and costs a row and an embedding.
MIN_CHUNK_CHARS = 220
# Above this a section is split at paragraph boundaries. Chosen against the reranker's 512-token
# input window rather than the embedder's: the reranker is the narrower of the two, and a chunk it
# has to truncate is a chunk it scores on partial evidence.
MAX_CHUNK_CHARS = 1_800

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass(frozen=True)
class Chunk:
    """One row-to-be of `knowledge_chunks`."""

    source: str
    doc_type: str
    service: str
    title: str
    section: str
    body: str
    doc_date: datetime | None

    @property
    def header(self) -> str:
        """The context line that is embedded with the body but not stored in it."""
        parts = [self.doc_type, self.service, self.title]
        if self.section:
            parts.append(self.section)
        return " / ".join(p for p in parts if p)

    @property
    def embed_text(self) -> str:
        return f"{self.header}\n\n{self.body}"

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.embed_text.encode()).hexdigest()

    @property
    def id(self) -> str:
        """Stable across re-ingest: derived from where the chunk is, not from its content.

        Deriving it from content instead would make every edit look like a delete plus an insert,
        which breaks the `(source, section)` uniqueness the upsert relies on.
        """
        return "k_" + hashlib.sha256(f"{self.source}#{self.section}".encode()).hexdigest()[:20]

    @property
    def token_estimate(self) -> int:
        # Deliberately crude. It exists to budget a prompt, not to bill anyone.
        return max(1, len(self.embed_text) // 4)


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Split leading `---` YAML from the body. No front matter is not an error."""
    m = _FRONT_MATTER.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        # A malformed header should cost its metadata, not the whole document.
        return {}, text[m.end() :]
    return (meta if isinstance(meta, dict) else {}), text[m.end() :]


def _as_date(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if hasattr(value, "year"):  # datetime.date from YAML
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _split_long(body: str) -> list[str]:
    """Split an oversized section at blank lines, keeping paragraphs whole."""
    if len(body) <= MAX_CHUNK_CHARS:
        return [body]
    out: list[str] = []
    current = ""
    for para in body.split("\n\n"):
        if current and len(current) + len(para) + 2 > MAX_CHUNK_CHARS:
            out.append(current.strip())
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current.strip():
        out.append(current.strip())
    return out


def chunk_markdown(text: str, source: str) -> list[Chunk]:
    """Split one markdown document into chunks, one per heading section."""
    meta, body = parse_front_matter(text)
    doc_type = str(meta.get("doc_type") or "runbook")
    service = str(meta.get("service") or "general")
    doc_date = _as_date(meta.get("updated") or meta.get("date"))

    # Sections, in order, as (heading path, lines).
    sections: list[tuple[str, list[str]]] = []
    stack: list[str] = []
    title = str(meta.get("title") or "")
    current: list[str] = []
    path = ""

    for line in body.split("\n"):
        m = _HEADING.match(line)
        if not m:
            current.append(line)
            continue
        if current:
            sections.append((path, current))
        level, heading = len(m.group(1)), m.group(2).strip()
        stack = stack[: level - 1] + [heading]
        # The H1 is the document title, not a section of it.
        path = " > ".join(stack[1:]) if len(stack) > 1 else ""
        if level == 1 and not title:
            title = heading
        current = []
    if current:
        sections.append((path, current))

    def make(section: str, body: str) -> Chunk:
        return Chunk(
            source=source,
            doc_type=doc_type,
            service=service,
            title=title or source,
            section=section,
            body=body,
            doc_date=doc_date,
        )

    # Merge sections too small to stand alone. A short section merges *forwards* into the next one,
    # and the last section -- which in these runbooks is almost always a two-line "Escalate" --
    # merges *backwards* into the one before it, because there is no next one to take it.
    #
    # A merged chunk is labelled with both headings ("Confirm + Fix"), not just the first. The label
    # goes into the embedded contextual header, so a chunk labelled "Confirm" that actually contains
    # the fix is a header that misdescribes its own body.
    chunks: list[Chunk] = []
    pending_body = ""
    pending_paths: list[str] = []
    for sec_path, lines in sections:
        content = "\n".join(lines).strip()
        if not content:
            continue
        paths = [*pending_paths, sec_path] if pending_paths else [sec_path]
        if pending_body:
            content = f"{pending_body}\n\n{content}"
        pending_body, pending_paths = "", []
        if len(content) < MIN_CHUNK_CHARS:
            pending_body, pending_paths = content, paths
            continue
        label = " + ".join(dict.fromkeys(p for p in paths if p))
        pieces = _split_long(content)
        for piece in pieces:
            chunks.append(make(label, piece))

    if pending_body:
        label = " + ".join(dict.fromkeys(p for p in pending_paths if p))
        if chunks:
            # Backwards into the previous chunk, unless that would push it over the cap.
            last = chunks[-1]
            if len(last.body) + len(pending_body) + 2 <= MAX_CHUNK_CHARS:
                merged_label = " + ".join(dict.fromkeys(filter(None, [last.section, label])))
                chunks[-1] = make(merged_label, f"{last.body}\n\n{pending_body}")
            else:
                chunks.append(make(label, pending_body))
        else:
            chunks.append(make(label, pending_body))
    return _disambiguate(chunks)


def chunk_catalog(text: str, source: str) -> list[Chunk]:
    """One chunk per service in the catalog, plus one for the shared `meta` block.

    The catalog is rendered to prose rather than embedded as YAML. An embedding of
    `depends_on: [cart, currency]` carries the words but not the relationship, and a reranker
    scoring a query about dependencies against raw YAML does badly. One readable paragraph per
    service retrieves far better, and `graph.py` reads the YAML directly anyway, so nothing needs
    the structure preserved here.
    """
    doc = yaml.safe_load(text) or {}
    chunks: list[Chunk] = []

    meta = doc.get("meta") or {}
    if meta:
        lines = ["Alert thresholds and which services are watched."]
        for key, value in (meta.get("alert_thresholds") or {}).items():
            lines.append(f"- {key.replace('_', ' ')}: {value}")
        if meta.get("alerting_services"):
            lines.append(f"- services with alert rules: {', '.join(meta['alerting_services'])}")
        if meta.get("note"):
            lines.append(f"\n{meta['note']}")
        chunks.append(
            Chunk(
                source=source,
                doc_type="service-catalog",
                service="general",
                title="Service catalog",
                section="Alerting",
                body="\n".join(lines),
                doc_date=None,
            )
        )

    for name, svc in (doc.get("services") or {}).items():
        svc = svc or {}
        lines = [f"{name} is owned by {svc.get('owner', 'an unknown team')}."]
        if svc.get("role"):
            lines.append(str(svc["role"]))
        if svc.get("language"):
            lines.append(f"Written in {svc['language']}.")
        deps = svc.get("depends_on") or []
        lines.append(
            f"{name} depends on {', '.join(deps)}." if deps else f"{name} depends on nothing."
        )
        slo = svc.get("slo") or {}
        if slo:
            bits = [f"{k.replace('_', ' ')} {v}" for k, v in slo.items()]
            lines.append(f"SLO: {', '.join(bits)}.")
        faults = svc.get("faults") or []
        lines.append(
            f"Injectable faults: {', '.join(faults)}."
            if faults
            else "It has no injectable fault flags."
        )
        for metric in svc.get("key_metrics") or []:
            lines.append(f"Key metric: {metric}")
        if svc.get("notes"):
            lines.append(f"\n{svc['notes']}")
        chunks.append(
            Chunk(
                source=source,
                doc_type="service-catalog",
                service=str(name),
                title="Service catalog",
                section=str(name),
                body="\n".join(lines),
                doc_date=None,
            )
        )
    return _disambiguate(chunks)


def _disambiguate(chunks: list[Chunk]) -> list[Chunk]:
    """Make `section` unique within a document, since the table is keyed on it.

    A long section split into pieces, or two headings with the same name under different parents,
    would otherwise produce two rows claiming the same `(source, section)` and the second would
    overwrite the first on upsert.
    """
    seen: dict[str, int] = {}
    out: list[Chunk] = []
    for c in chunks:
        key = c.section
        n = seen.get(key, 0)
        seen[key] = n + 1
        if n:
            c = Chunk(**{**c.__dict__, "section": f"{key} ({n + 1})" if key else f"part {n + 1}"})
        out.append(c)
    return out
