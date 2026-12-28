"""Every SQL statement this service issues.

Functions take a connection or use the pool, return plain dicts, and never hold a
transaction open across an `await` on anything but the database. Keeping the SQL in one
module is what lets Session 11 test the graph against a fake repository without a server.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from .models import OPEN_STATUSES
from .pool import pool

_OPEN = tuple(OPEN_STATUSES)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# --- runs ------------------------------------------------------------------------------


async def claim_run_for_group(
    conn: AsyncConnection,
    *,
    group_key: str,
    run_id: str,
    title: str,
    severity: str,
    services: list[str],
    models: dict[str, str],
    scenario_id: str | None = None,
    variant: str = "multi",
) -> dict[str, Any]:
    """Return the open run for this group key, opening one if there is none.

    `ON CONFLICT DO NOTHING` against the partial unique index is what makes this safe with
    two consumers racing: the loser's insert vanishes and the follow-up SELECT returns the
    winner's row. Returns the row plus `created`.
    """
    inserted = await (
        await conn.execute(
            """
            INSERT INTO runs (id, group_key, status, title, severity, services, models,
                              scenario_id, variant)
            VALUES (%s, %s, 'intake', %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING *
            """,
            (
                run_id,
                group_key,
                title,
                severity,
                Jsonb(services),
                Jsonb(models),
                scenario_id,
                variant,
            ),
        )
    ).fetchone()
    if inserted is not None:
        return {**inserted, "created": True}

    existing = await (
        await conn.execute(
            "SELECT * FROM runs WHERE group_key = %s AND status = ANY(%s) LIMIT 1",
            (group_key, list(_OPEN)),
        )
    ).fetchone()
    if existing is None:
        # The open run closed between the insert and this select. Caller retries.
        raise RunRaceLost(group_key)
    return {**existing, "created": False}


async def open_run_for_related_services(
    services: list[str], window_seconds: int
) -> dict[str, Any] | None:
    """The oldest open run already investigating any of these services.

    Used to correlate one fault that trips alerts in several services into one investigation.
    Oldest, not newest: the first alert is the one nearest the cause, and later alerts join it
    rather than the other way round.
    """
    if not services:
        return None
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                """
                SELECT * FROM runs
                WHERE status = ANY(%s)
                  AND started_at > now() - make_interval(secs => %s)
                  AND EXISTS (
                      SELECT 1 FROM jsonb_array_elements_text(services) AS s
                      WHERE s = ANY(%s)
                  )
                ORDER BY started_at ASC
                LIMIT 1
                """,
                (list(_OPEN), window_seconds, services),
            )
        ).fetchone()


class RunRaceLost(RuntimeError):
    """The open run for a group key disappeared mid-claim. The caller should retry."""


async def open_run_for_group(group_key: str) -> dict[str, Any] | None:
    """The open run for this outage, if there is one. Read-only: opening is a separate call."""
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                "SELECT * FROM runs WHERE group_key = %s AND status = ANY(%s) LIMIT 1",
                (group_key, list(_OPEN)),
            )
        ).fetchone()


async def get_run(run_id: str) -> dict[str, Any] | None:
    async with pool().connection() as conn:
        return await (await conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,))).fetchone()


async def get_run_by_incident(incident_id: str) -> dict[str, Any] | None:
    """Newest run for a Sevline incident. The incident page addresses runs this way, and an
    incident can in principle have more than one run after a re-investigation."""
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                """
                SELECT * FROM runs
                WHERE sevline_incident_id = %s OR sevline_key = %s
                ORDER BY started_at DESC LIMIT 1
                """,
                (incident_id, incident_id.upper()),
            )
        ).fetchone()


async def runs_for_incident(incident_id: str) -> list[dict[str, Any]]:
    """Every run for one Sevline incident, newest first.

    An incident can own several: a re-investigation after a rejection, or a second alert on
    the same outage that arrived after the first run closed. The postmortem writer reads them
    all, because the newest is not always the one that found the answer.
    """
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                """
                SELECT * FROM runs
                WHERE sevline_incident_id = %s OR sevline_key = %s
                ORDER BY started_at DESC
                """,
                (incident_id, incident_id.upper()),
            )
        ).fetchall()


async def update_run(run_id: str, **fields: Any) -> None:
    """Patch named columns. Column names come from this module only, never from a request."""
    if not fields:
        return
    allowed = {
        "status",
        "sevline_incident_id",
        "sevline_key",
        "title",
        "severity",
        "services",
        "plan",
        "hypotheses",
        "proposal",
        "escalation",
        "action_request_id",
        "decision",
        "execution",
        "verification",
        "postmortem",
        "error",
        "models",
        "finished_at",
    }
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"not run columns: {sorted(unknown)}")
    sets = ", ".join(f"{name} = %s" for name in fields)
    values = [
        Jsonb(value) if isinstance(value, dict | list) else value for value in fields.values()
    ]
    async with pool().connection() as conn:
        await conn.execute(f"UPDATE runs SET {sets} WHERE id = %s", (*values, run_id))


async def finish_run(run_id: str, status: str, error: str | None = None) -> None:
    async with pool().connection() as conn:
        await conn.execute(
            "UPDATE runs SET status = %s, error = %s, finished_at = now() WHERE id = %s",
            (status, error, run_id),
        )


async def run_for_action(action_request_id: str) -> dict[str, Any] | None:
    """The run waiting on this Sevline ActionRequest.

    The approval webhook carries an action id and nothing else, so this is the only way back
    from a decision to the paused graph. Newest first, because an incident re-investigated
    after a rejection can own more than one action over its life.
    """
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                "SELECT * FROM runs WHERE action_request_id = %s ORDER BY started_at DESC LIMIT 1",
                (action_request_id,),
            )
        ).fetchone()


async def runs_awaiting_approval(older_than_seconds: int) -> list[dict[str, Any]]:
    """Runs that have been waiting on a human for longer than the expiry window.

    Driven off `runs`, not off Sevline: Firebreak is the side that knows when it asked, and
    the sweeper has to work even when Sevline's own clock and ours disagree.
    """
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                """
                SELECT * FROM runs
                 WHERE status = 'awaiting_approval'
                   AND action_request_id IS NOT NULL
                   AND started_at < now() - make_interval(secs => %s)
                 ORDER BY started_at
                """,
                (older_than_seconds,),
            )
        ).fetchall()


async def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                "SELECT * FROM runs ORDER BY started_at DESC LIMIT %s", (min(limit, 200),)
            )
        ).fetchall()


# --- alerts ----------------------------------------------------------------------------


async def record_alert(
    conn: AsyncConnection,
    *,
    run_id: str,
    fingerprint: str,
    status: str,
    labels: dict[str, str],
    annotations: dict[str, str],
    starts_at: datetime | None,
    ends_at: datetime | None,
) -> bool:
    """True if this alert is new to the run. The unique constraint, not a Redis key, is what
    makes a redelivered notification harmless."""
    row = await (
        await conn.execute(
            """
            INSERT INTO run_alerts (run_id, fingerprint, status, labels, annotations,
                                    starts_at, ends_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id, fingerprint, status, starts_at) DO NOTHING
            RETURNING id
            """,
            (
                run_id,
                fingerprint,
                status,
                Jsonb(labels),
                Jsonb(annotations),
                _utc(starts_at),
                _utc(ends_at),
            ),
        )
    ).fetchone()
    return row is not None


async def run_alerts(run_id: str) -> list[dict[str, Any]]:
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                "SELECT * FROM run_alerts WHERE run_id = %s ORDER BY received_at", (run_id,)
            )
        ).fetchall()


# --- findings --------------------------------------------------------------------------


async def save_finding(finding: dict[str, Any], run_id: str) -> bool:
    """True if the finding is new. Re-posting the same `finding_id` changes nothing, so a
    node that runs twice after a resume cannot duplicate its evidence."""
    async with pool().connection() as conn:
        row = await (
            await conn.execute(
                """
                INSERT INTO findings (run_id, finding_id, agent, kind, title, body, data,
                                      confidence, tool_call_ids)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id, finding_id) DO NOTHING
                RETURNING id
                """,
                (
                    run_id,
                    finding["id"],
                    finding["agent"],
                    finding["kind"],
                    finding["title"],
                    finding.get("body", ""),
                    Jsonb(finding.get("data", {})),
                    finding.get("confidence"),
                    Jsonb(finding.get("toolCallIds", [])),
                ),
            )
        ).fetchone()
        return row is not None


async def run_findings(run_id: str) -> list[dict[str, Any]]:
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                "SELECT * FROM findings WHERE run_id = %s ORDER BY created_at, id", (run_id,)
            )
        ).fetchall()


# --- events ----------------------------------------------------------------------------


async def append_event(run_id: str, event_type: str, data: Any) -> dict[str, Any]:
    """Append to the run's log and return the row, whose `seq` is the SSE event id."""
    async with pool().connection() as conn:
        row = await (
            await conn.execute(
                """
                INSERT INTO run_events (run_id, type, data) VALUES (%s, %s, %s)
                RETURNING seq, run_id, type, data, at
                """,
                (run_id, event_type, Jsonb(data)),
            )
        ).fetchone()
    return row  # type: ignore[return-value]


async def events_since(run_id: str, after_seq: int = 0, limit: int = 2000) -> list[dict[str, Any]]:
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                """
                SELECT seq, type, data, at FROM run_events
                WHERE run_id = %s AND seq > %s ORDER BY seq LIMIT %s
                """,
                (run_id, after_seq, limit),
            )
        ).fetchall()


# --- cost ------------------------------------------------------------------------------


async def record_cost(
    *,
    run_id: str,
    agent: str,
    model: str,
    phase: str,
    tokens_in: int,
    tokens_out: int,
    usd: float,
    latency_ms: int,
) -> None:
    async with pool().connection() as conn:
        await conn.execute(
            """
            INSERT INTO cost_events (run_id, agent, model, phase, tokens_in, tokens_out, usd,
                                     latency_ms)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (run_id, agent, model, phase, tokens_in, tokens_out, usd, latency_ms),
        )


async def cost_total(run_id: str) -> dict[str, Any]:
    async with pool().connection() as conn:
        row = await (
            await conn.execute(
                """
                SELECT coalesce(sum(tokens_in), 0)  AS tokens_in,
                       coalesce(sum(tokens_out), 0) AS tokens_out,
                       coalesce(sum(usd), 0)        AS usd,
                       count(*)                     AS calls
                FROM cost_events WHERE run_id = %s
                """,
                (run_id,),
            )
        ).fetchone()
    return dict(row or {"tokens_in": 0, "tokens_out": 0, "usd": 0.0, "calls": 0})


# --- outbox ----------------------------------------------------------------------------


async def enqueue(
    run_id: str,
    kind: str,
    dedupe_key: str,
    payload: dict[str, Any],
    conn: AsyncConnection | None = None,
) -> bool:
    """Owe Sevline a write. False means this exact write was already queued or delivered."""
    sql = """
        INSERT INTO outbox (run_id, kind, dedupe_key, payload)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (run_id, dedupe_key) DO NOTHING
        RETURNING id
    """
    args = (run_id, kind, dedupe_key, Jsonb(payload))
    if conn is not None:
        return (await (await conn.execute(sql, args)).fetchone()) is not None
    async with pool().connection() as own:
        return (await (await own.execute(sql, args)).fetchone()) is not None


async def claim_due(limit: int = 20) -> list[dict[str, Any]]:
    """Take the due rows, oldest first. `FOR UPDATE SKIP LOCKED` plus the status flip in one
    statement means two workers never deliver the same row."""
    async with pool().connection() as conn:
        async with conn.transaction():
            return await (
                await conn.execute(
                    """
                    UPDATE outbox SET status = 'sending', attempts = attempts + 1
                    WHERE id IN (
                        SELECT id FROM outbox
                        WHERE status = 'pending' AND next_attempt_at <= now()
                        ORDER BY id
                        FOR UPDATE SKIP LOCKED
                        LIMIT %s
                    )
                    RETURNING *
                    """,
                    (limit,),
                )
            ).fetchall()


async def mark_delivered(outbox_id: int) -> None:
    async with pool().connection() as conn:
        await conn.execute(
            "UPDATE outbox SET status = 'delivered', delivered_at = now(), last_error = NULL "
            "WHERE id = %s",
            (outbox_id,),
        )


async def mark_failed(outbox_id: int, error: str, retry_in_seconds: float | None) -> None:
    """`retry_in_seconds=None` means give up: the write is dropped rather than retried for
    ever, and `last_error` says why."""
    async with pool().connection() as conn:
        if retry_in_seconds is None:
            await conn.execute(
                "UPDATE outbox SET status = 'dead', last_error = %s WHERE id = %s",
                (error[:2000], outbox_id),
            )
            return
        await conn.execute(
            """
            UPDATE outbox SET status = 'pending', last_error = %s,
                   next_attempt_at = now() + make_interval(secs => %s)
            WHERE id = %s
            """,
            (error[:2000], retry_in_seconds, outbox_id),
        )


async def requeue_stuck(older_than_seconds: int = 300) -> int:
    """A row left 'sending' by a crash goes back to pending. Called once at startup."""
    async with pool().connection() as conn:
        result = await conn.execute(
            """
            UPDATE outbox SET status = 'pending'
            WHERE status = 'sending' AND next_attempt_at < now() - make_interval(secs => %s)
            """,
            (older_than_seconds,),
        )
        return result.rowcount or 0


async def outbox_depth() -> dict[str, int]:
    async with pool().connection() as conn:
        rows = await (
            await conn.execute("SELECT status, count(*) AS n FROM outbox GROUP BY status")
        ).fetchall()
    return {row["status"]: row["n"] for row in rows}


# --- replays ---------------------------------------------------------------------------

# Everything a replay row holds except the id, which is the conflict target.
_REPLAY_FIELDS = (
    "run_id",
    "title",
    "incident_key",
    "severity",
    "status",
    "variant",
    "headline",
    "scenario_id",
    "duration_ms",
    "event_count",
    "finding_count",
    "usd",
    "bundle",
    "published",
)


async def save_replay(replay_id: str, **fields: Any) -> None:
    """Write a recording, replacing one with the same id.

    Replacing rather than refusing: re-recording a run after fixing its title is the normal
    thing to want, and a slug is chosen by a person who can be trusted to mean it.
    """
    unknown = set(fields) - set(_REPLAY_FIELDS)
    if unknown:
        raise ValueError(f"not replay columns: {sorted(unknown)}")
    names = [name for name in _REPLAY_FIELDS if name in fields]
    values = [
        Jsonb(fields[name]) if isinstance(fields[name], dict | list) else fields[name]
        for name in names
    ]
    columns = ", ".join(["id", *names])
    placeholders = ", ".join(["%s"] * (len(names) + 1))
    updates = ", ".join(f"{name} = EXCLUDED.{name}" for name in names)
    async with pool().connection() as conn:
        await conn.execute(
            f"INSERT INTO replays ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT (id) DO UPDATE SET {updates}, recorded_at = now()",
            (replay_id, *values),
        )


async def set_replay_published(replay_id: str, published: bool) -> bool:
    """Show or hide one recording.

    A plain UPDATE rather than a one-field `save_replay`: that function is an upsert, so a
    partial call inserts a row of nulls and fails on the not-null columns. (It did, on the
    first `hide` ever run.)
    """
    async with pool().connection() as conn:
        cur = await conn.execute(
            "UPDATE replays SET published = %s WHERE id = %s RETURNING id", (published, replay_id)
        )
        return (await cur.fetchone()) is not None


async def list_replays(limit: int = 50, *, published_only: bool = True) -> list[dict[str, Any]]:
    """The catalogue, without the bundles. One document is tens of kilobytes and the list
    needs none of it."""
    where = "WHERE published" if published_only else ""
    async with pool().connection() as conn:
        return await (
            await conn.execute(
                f"""
                SELECT id, run_id, title, incident_key, severity, status, variant, headline,
                       scenario_id, duration_ms, event_count, finding_count, usd, published,
                       recorded_at
                  FROM replays {where}
                 ORDER BY recorded_at DESC
                 LIMIT %s
                """,
                (min(limit, 200),),
            )
        ).fetchall()


async def get_replay(replay_id: str) -> dict[str, Any] | None:
    async with pool().connection() as conn:
        return await (
            await conn.execute("SELECT * FROM replays WHERE id = %s", (replay_id,))
        ).fetchone()


async def delete_replay(replay_id: str) -> bool:
    async with pool().connection() as conn:
        cur = await conn.execute("DELETE FROM replays WHERE id = %s RETURNING id", (replay_id,))
        return (await cur.fetchone()) is not None


async def replay_count() -> int:
    async with pool().connection() as conn:
        row = await (await conn.execute("SELECT count(*) AS n FROM replays")).fetchone()
    return int((row or {}).get("n", 0))


def _encode(value: Any) -> str:
    """ISO-8601 for datetimes, `str` for everything else.

    `str(datetime)` separates the date and the time with a space, which is not ISO-8601 and
    which strict JavaScript date parsers reject -- the replay header rendered "Invalid Date"
    on anything but Chrome.
    """
    return value.isoformat() if isinstance(value, datetime) else str(value)


def json_safe(value: Any) -> Any:
    """Round-trip through JSON so a datetime or a Decimal from Postgres can be streamed."""
    return json.loads(json.dumps(value, default=_encode))
