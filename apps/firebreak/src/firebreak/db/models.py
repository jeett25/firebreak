"""The Postgres schema, as SQLAlchemy models.

SQLAlchemy is used for the *schema* (so Alembic can diff it) and for nothing else: every
query in this service is written as SQL against the psycopg pool in `pool.py`. The reason
is the checkpointer. `langgraph-checkpoint-postgres` talks raw psycopg, and running a
second async engine beside it to save a few lines of SQL would mean two pools, two sets of
connection limits and two ideas of what a transaction is.
"""

from __future__ import annotations

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Named constraints, so an Alembic autogenerate diff produces stable migration code instead
# of Postgres's invented names.
NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


# A run is "open" in these states: work is either happening or waiting on a human. The
# partial unique index below uses this list to allow exactly one open run per group key.
OPEN_STATUSES = ("intake", "investigating", "awaiting_approval", "executing", "verifying")
CLOSED_STATUSES = ("resolved", "escalated", "failed")
RUN_STATUSES = OPEN_STATUSES + CLOSED_STATUSES


class Run(Base):
    """One investigation. `id` is also the LangGraph `thread_id`, so a run and its
    checkpoints are the same thing addressed two ways."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Alertmanager's groupKey. Alerts sharing it belong to one outage, so they share a run.
    group_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("'intake'"))
    # Filled once the incident exists in Sevline. Nullable because a run that cannot reach
    # Sevline still investigates -- that is the whole point of the outbox.
    sevline_incident_id: Mapped[str | None] = mapped_column(String(64))
    sevline_key: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    severity: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'SEV3'"))
    services: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # The graph's own outputs, kept here as well as in the checkpoint so the run endpoint can
    # answer without deserialising a checkpoint.
    plan: Mapped[dict | None] = mapped_column(JSONB)
    hypotheses: Mapped[list | None] = mapped_column(JSONB)
    proposal: Mapped[dict | None] = mapped_column(JSONB)
    escalation: Mapped[dict | None] = mapped_column(JSONB)
    # The Sevline ActionRequest this run is waiting on, or acted on. Indexed because the
    # approval webhook arrives knowing only the action id and has to find the run to resume.
    action_request_id: Mapped[str | None] = mapped_column(String(64))
    # Filled on resume: who decided, which way, and why. Kept on the run as well as in
    # Sevline so the agent endpoint can answer without a second service being up.
    decision: Mapped[dict | None] = mapped_column(JSONB)
    # What remediation reported back, over A2A. `execution` is the effect; `verification` is
    # the recovery signal that followed it, including an undo if the signal never arrived.
    execution: Mapped[dict | None] = mapped_column(JSONB)
    verification: Mapped[dict | None] = mapped_column(JSONB)
    # The postmortem draft this run produced, kept here as well as in Sevline so an eval can
    # score it and a replay can show it without a second service being up.
    postmortem: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    models: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    # Which graph ran this: 'multi' (the Commander and its specialists) or 'single' (the
    # baseline). A column rather than a setting, because the eval runner interleaves the two
    # and every row has to say which architecture produced it.
    variant: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'multi'")
    )
    # Set by the eval runner (Session 10) so a run can be attributed to a scenario.
    scenario_id: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # The grouping rule, enforced by the database rather than by a timer in one worker:
        # two consumers handling two alerts of the same outage cannot both open a run.
        Index(
            "uq_runs_open_group_key",
            "group_key",
            unique=True,
            postgresql_where=text(f"status IN ({', '.join(repr(s) for s in OPEN_STATUSES)})"),
        ),
        Index("ix_runs_sevline_incident_id", "sevline_incident_id"),
        Index("ix_runs_action_request_id", "action_request_id"),
        Index("ix_runs_started_at", "started_at"),
    )


class RunAlert(Base):
    """Every alert that joined this run, firing or resolved. A resolved alert is recorded
    and never closes anything (PROJECT.md 8.2)."""

    __tablename__ = "run_alerts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    labels: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    annotations: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = _now()

    __table_args__ = (
        # The same notification redelivered is the same row. Alertmanager repeats a firing
        # alert every `repeat_interval`, and each repeat carries the same starts_at.
        UniqueConstraint("run_id", "fingerprint", "status", "starts_at"),
    )


class Finding(Base):
    """One thing an agent learned. `finding_id` is the agent's own id and is what a
    hypothesis or an action proposal cites as evidence."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    finding_id: Mapped[str] = mapped_column(String(120), nullable=False)
    agent: Mapped[str] = mapped_column(String(60), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    confidence: Mapped[float | None] = mapped_column(Float)
    tool_call_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("run_id", "finding_id"),)


class RunEvent(Base):
    """The ordered log the UI replays.

    `seq` is a sequence rather than a timestamp because two events in the same millisecond
    are common and a reconnect must not skip one. The sequence is global, not per run, so
    the numbers a given run emits have gaps when runs overlap -- which is fine, and worth
    stating: all the SSE `Last-Event-ID` contract needs is that they increase within a run.
    """

    __tablename__ = "run_events"

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    at: Mapped[datetime] = _now()

    __table_args__ = (Index("ix_run_events_run_id_seq", "run_id", "seq"),)


class CostEvent(Base):
    """One model call. Rolled up per run for the cost meter and the eval reports."""

    __tablename__ = "cost_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    agent: Mapped[str] = mapped_column(String(60), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    phase: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("''"))
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    usd: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    at: Mapped[datetime] = _now()

    __table_args__ = (Index("ix_cost_events_run_id", "run_id"),)


class Outbox(Base):
    """A write that is owed to Sevline. Rows are claimed in order by the delivery worker;
    nothing in the graph ever calls Sevline directly, so Sevline being down costs the run
    nothing but a delay."""

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    # Makes an enqueue idempotent: a node that runs twice after a resume enqueues the same
    # key and the second insert is dropped.
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = _now()
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("run_id", "dedupe_key"),
        Index(
            "ix_outbox_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )


# 384 dimensions because the embedding model is BAAI/bge-small-en-v1.5. Changing the model means
# changing this number, which means a migration -- the dimension is part of the column type.
EMBEDDING_DIM = 384


class KnowledgeChunk(Base):
    """One retrievable passage: a runbook section, or one service's entry in the catalog.

    The same text is stored three ways on purpose. `body` is what an agent is shown. `fts` is a
    generated tsvector for lexical search, which is what finds an exact identifier like
    `paymentUnreachable` that a dense vector blurs away. `embedding` is for meaning, which is what
    finds "checkout is throwing 500s" in a document that only ever says "error ratio". Hybrid
    retrieval exists because each of the two fails at what the other is good at.
    """

    __tablename__ = "knowledge_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Where it came from, relative to knowledge/ -- e.g. "runbooks/payment.md".
    source: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # "general" for documents that are not about one service. Not a foreign key: the catalog is
    # the authority on which services exist, and it is itself part of the corpus.
    service: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=text("'general'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    # "payment runbook > Fix" -- the heading path, which is also what the contextual header says.
    section: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    # What the agent reads. The embedded text is this prefixed by the contextual header, which is
    # not stored: it is reproducible from the columns above and would only be shown as noise.
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # Of header + body. Re-ingesting an unchanged file is then a no-op rather than a re-embed.
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Postmortems get a recency boost; runbooks are not boosted, so for them this is the file's
    # `updated` date and nothing reads it.
    doc_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Nullable so ingest can write a chunk and embed it afterwards: a failed embedding then
    # leaves a row that lexical search can still find, rather than no row at all.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

    __table_args__ = (
        UniqueConstraint("source", "section"),
        # English stemming, so "failing" in a query matches "failed" in a runbook. The column is
        # generated rather than maintained by the ingest: Postgres cannot then disagree with the
        # body it was built from.
        Index(
            "ix_knowledge_chunks_fts",
            text("to_tsvector('english', title || ' ' || section || ' ' || body)"),
            postgresql_using="gin",
        ),
        Index("ix_knowledge_chunks_service", "service"),
        # HNSW rather than IVFFlat: IVFFlat needs to be built against existing rows to pick its
        # lists, which a migration on an empty table cannot do. `vector_cosine_ops` matches the
        # model, whose output is L2-normalised.
        Index(
            "ix_knowledge_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Replay(Base):
    """A finished run, frozen so it can be played back without the lab.

    Everything in `bundle` is already in `runs`, `run_events`, `findings` and `cost_events`,
    so this table looks redundant until you ask what a replay is *for*: the public demo runs
    with no OTel Demo, no model key and no Sevline incident behind it. A replay therefore has
    to be a self-contained document rather than a query across four live tables, because on
    the demo host three of those four tables are empty.

    Freezing also makes a recording honest. A run's rows keep moving -- a sweeper expires its
    action, a later outbox delivery changes what Sevline says -- and a demo that silently
    changed between viewings would be worse than no demo. The bundle is written once.

    `run_id` is nullable and `ON DELETE SET NULL`: a bundle imported from another machine has
    no run here at all, and a recording must outlive the run it came from.
    """

    __tablename__ = "replays"

    # A human-chosen slug, so the demo's URLs read as something ("payment-flag-02").
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    # What the list needs, lifted out of the bundle so listing does not read every document.
    incident_key: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("''"))
    severity: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'SEV3'"))
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("''"))
    variant: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'multi'")
    )
    headline: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    scenario_id: Mapped[str | None] = mapped_column(String(80))
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    finding_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    usd: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    # The run as `/agent/incidents/{id}/run` would have answered it, plus the ordered event
    # log with a millisecond offset per event. That offset is the whole playback mechanism.
    bundle: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Whether the public demo lists it. Recording is cheap and some runs are only interesting
    # as a failure; this is how a curated list stays curated.
    published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    recorded_at: Mapped[datetime] = _now()

    __table_args__ = (Index("ix_replays_recorded_at", "recorded_at"),)
