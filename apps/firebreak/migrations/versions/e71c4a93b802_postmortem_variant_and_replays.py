"""postmortem, variant and replays

Three things Session 9 needs from the schema.

`runs.postmortem` keeps the draft the Postmortem agent wrote. It is also in Sevline, which is
the system of record -- this copy exists so an eval can score the draft and a replay can show
it without Sevline being up.

`runs.variant` says which graph produced the run: `multi` for the Commander and its
specialists, `single` for the baseline. It is a column rather than a deployment setting
because the eval runner interleaves both architectures and every row has to say which one it
came from.

`replays` freezes a finished run into one document. The public demo has no lab, no model key
and no Sevline behind it, so a replay cannot be a query across four live tables; and freezing
keeps a recording from changing between viewings as sweepers and outbox deliveries move the
original run's rows.

Revision ID: e71c4a93b802
Revises: c3a9f1b27e40
Create Date: 2026-12-27 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e71c4a93b802"
down_revision: str | None = "c3a9f1b27e40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("runs", sa.Column("postmortem", JSONB, nullable=True))
    op.add_column(
        "runs",
        sa.Column("variant", sa.String(length=16), nullable=False, server_default="multi"),
    )

    op.create_table(
        "replays",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("incident_key", sa.String(length=32), server_default="", nullable=False),
        sa.Column("severity", sa.String(length=8), server_default="SEV3", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="", nullable=False),
        sa.Column("variant", sa.String(length=16), server_default="multi", nullable=False),
        sa.Column("headline", sa.Text(), server_default="", nullable=False),
        sa.Column("scenario_id", sa.String(length=80), nullable=True),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("event_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("finding_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("usd", sa.Float(), server_default="0", nullable=False),
        sa.Column("bundle", JSONB, nullable=False),
        sa.Column("published", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name="fk_replays_run_id", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_replays"),
    )
    op.create_index("ix_replays_recorded_at", "replays", ["recorded_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_replays_recorded_at", table_name="replays")
    op.drop_table("replays")
    op.drop_column("runs", "variant")
    op.drop_column("runs", "postmortem")
