"""Recording a finished run, and getting one back.

A replay is a finished run frozen into a single document: the run as the agent endpoint would
have answered it, plus its event log with a millisecond offset per event. Playing it back is
feeding those events to the same reducer the live page uses, on a clock the viewer controls.

Three things about the design are worth stating.

**It is a copy, not a view.** Everything in a bundle is already in `runs`, `run_events`,
`findings` and `cost_events`, so a query would do -- on the machine that produced the run. The
public demo is not that machine: it has no OTel Demo, no model key and no Sevline incidents, so
three of those four tables are empty there. A bundle travels; a query does not.

**Freezing is also honesty.** A live run's rows keep moving -- a sweeper expires its action, a
later outbox delivery changes what Sevline says about it -- and a demo that quietly differed
between two viewings would be worse than no demo.

**Recording is manual.** Runs are recorded by a person who has looked at one and decided it is
worth showing, with a slug they chose. Auto-recording every run would produce a demo page full
of warm-up false alarms, which is exactly what the first week of this project produced.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from firebreak import runview
from firebreak.db import repo

logger = logging.getLogger(__name__)

_SLUG = re.compile(r"[^a-z0-9-]+")

# Bundles are JSONB in one row and are served whole. A run with hundreds of events is fine; a
# pathological one is refused rather than silently making the demo page slow to load.
MAX_EVENTS = 4_000


def slugify(text: str) -> str:
    return _SLUG.sub("-", text.strip().lower()).strip("-")[:80] or "replay"


async def record(
    run_id: str,
    *,
    replay_id: str | None = None,
    title: str | None = None,
    published: bool = True,
) -> dict[str, Any]:
    """Freeze one run. Returns what was stored, without the bundle.

    Only a finished run: recording one that is still going would capture half an
    investigation and claim it was all of it.
    """
    run = await repo.get_run(run_id)
    if run is None:
        return {"error": f"no run {run_id}"}
    if run["status"] in ("intake", "investigating", "awaiting_approval", "executing", "verifying"):
        return {"error": f"run {run_id} is still {run['status']}; record it when it has finished"}

    document = await runview.bundle(run)
    if len(document["events"]) > MAX_EVENTS:
        return {"error": f"run {run_id} has {len(document['events'])} events, over the cap"}

    headline = ""
    hypotheses = run["hypotheses"] or []
    if hypotheses:
        headline = str(hypotheses[0].get("cause", ""))
    elif run["escalation"]:
        headline = str((run["escalation"] or {}).get("reason", ""))

    identifier = slugify(replay_id or f"{run['sevline_key'] or run_id}-{run['variant']}")
    await repo.save_replay(
        identifier,
        run_id=run_id,
        title=title or run["title"],
        incident_key=run["sevline_key"] or "",
        severity=run["severity"],
        status=run["status"],
        variant=run["variant"],
        headline=headline[:500],
        scenario_id=run["scenario_id"],
        duration_ms=document["run"]["cost"]["wallMs"],
        event_count=len(document["events"]),
        finding_count=len(document["run"]["findings"]),
        usd=document["run"]["cost"]["usd"],
        bundle=document,
        published=published,
    )
    logger.info(
        "run recorded",
        extra={
            "fields": {
                "replay": identifier,
                "run_id": run_id,
                "events": len(document["events"]),
                "published": published,
            }
        },
    )
    return {
        "id": identifier,
        "runId": run_id,
        "title": title or run["title"],
        "eventCount": len(document["events"]),
        "published": published,
    }


def as_listed(row: dict[str, Any]) -> dict[str, Any]:
    """One catalogue entry, in the keys the UI reads."""
    return repo.json_safe(
        {
            "id": row["id"],
            "title": row["title"],
            "incident": row["incident_key"],
            "severity": row["severity"],
            "status": row["status"],
            "variant": row["variant"],
            "headline": row["headline"],
            "scenarioId": row["scenario_id"],
            "durationMs": row["duration_ms"],
            # `eventCount`, never `events`: the bundle's `events` is the event *array*, and a
            # field whose type depends on which endpoint served it is how the replay page came
            # to render a list of event objects as a React child.
            "eventCount": row["event_count"],
            "findings": row["finding_count"],
            "usd": round(float(row["usd"]), 4),
            "published": row["published"],
            "recordedAt": row["recorded_at"],
        }
    )


async def listed(*, published_only: bool = True, limit: int = 50) -> list[dict[str, Any]]:
    return [as_listed(row) for row in await repo.list_replays(limit, published_only=published_only)]


async def get(replay_id: str, *, published_only: bool = True) -> dict[str, Any] | None:
    row = await repo.get_replay(replay_id)
    if row is None or (published_only and not row["published"]):
        return None
    return {**as_listed(row), **row["bundle"]}


async def export(replay_id: str) -> dict[str, Any] | None:
    """A recording as a portable document, for moving it to the demo host."""
    row = await repo.get_replay(replay_id)
    if row is None:
        return None
    return repo.json_safe({**as_listed(row), "bundle": row["bundle"]})


async def import_document(document: dict[str, Any]) -> dict[str, Any]:
    """Store a recording exported from another machine.

    `run_id` is deliberately dropped: the run it names does not exist here, and the foreign
    key would refuse the insert. A replay stands on its own, which is the whole point of it
    being a document.
    """
    bundle = document.get("bundle") or {}
    if not bundle.get("run"):
        return {"error": "this document has no run in it"}
    identifier = slugify(str(document.get("id") or "imported"))
    await repo.save_replay(
        identifier,
        run_id=None,
        title=str(document.get("title") or identifier),
        incident_key=str(document.get("incident") or ""),
        severity=str(document.get("severity") or "SEV3"),
        status=str(document.get("status") or ""),
        variant=str(document.get("variant") or "multi"),
        headline=str(document.get("headline") or "")[:500],
        scenario_id=document.get("scenarioId"),
        duration_ms=int(document.get("durationMs") or 0),
        event_count=len(bundle.get("events") or []),
        finding_count=len((bundle.get("run") or {}).get("findings") or []),
        usd=float(document.get("usd") or 0),
        bundle=bundle,
        published=bool(document.get("published", True)),
    )
    return {"id": identifier, "eventCount": len(bundle.get("events") or [])}


def _read_document(path: str) -> dict[str, Any]:
    """Read an exported replay from disk. Synchronous on purpose, and called from a one-shot
    CLI: reaching for an async file library to read one document in a script is ceremony."""
    import json
    import pathlib

    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


async def _main() -> int:
    """`python -m firebreak.replays <command>`.

        list                                 the catalogue, unpublished ones included
        record <run_id> [slug] [title...]    freeze a finished run
        hide <slug> / show <slug>            take one out of the demo list, or put it back
        export <slug> > file.json            a portable document
        import <file.json>                   store one from another machine
        delete <slug>
    """
    import json
    import sys

    from firebreak.db.pool import close_pool, open_pool
    from firebreak.log import configure_logging

    configure_logging()
    args = sys.argv[1:]
    command = args[0] if args else "list"
    await open_pool()
    try:
        if command == "list":
            for row in await listed(published_only=False):
                flag = " " if row["published"] else "-"
                print(
                    f"{flag} {row['id']:<28} {row['incident']:<8} {row['variant']:<6} "
                    f"{row['eventCount']:>4} events  {row['title'][:48]}"
                )
            return 0
        if command == "record" and len(args) >= 2:
            result = await record(
                args[1],
                replay_id=args[2] if len(args) > 2 else None,
                title=" ".join(args[3:]) or None,
            )
            print(json.dumps(result, indent=2, default=str))
            return 1 if "error" in result else 0
        if command in ("hide", "show") and len(args) == 2:
            if not await repo.set_replay_published(args[1], command == "show"):
                print(f"no replay {args[1]!r}", file=sys.stderr)
                return 1
            print(f"{args[1]} is now {'listed' if command == 'show' else 'hidden'}")
            return 0
        if command == "export" and len(args) == 2:
            document = await export(args[1])
            if document is None:
                print(f"no replay {args[1]!r}", file=sys.stderr)
                return 1
            print(json.dumps(document, indent=2, default=str))
            return 0
        if command == "import" and len(args) == 2:
            # Read before the await: this is a one-shot CLI, the file is local, and reaching
            # for aiofiles to read one document in a script would be ceremony.
            result = await import_document(_read_document(args[1]))
            print(json.dumps(result, indent=2, default=str))
            return 1 if "error" in result else 0
        if command == "delete" and len(args) == 2:
            print("deleted" if await repo.delete_replay(args[1]) else "nothing to delete")
            return 0
        print(_main.__doc__, file=sys.stderr)
        return 2
    finally:
        await close_pool()


if __name__ == "__main__":
    import asyncio

    raise SystemExit(asyncio.run(_main()))
