"""approval and remediation on runs

Adds the four columns the human-in-the-loop path needs: the Sevline ActionRequest a run is
waiting on, the decision that came back, and what remediation reported for the execution and
the verification that followed it.

`action_request_id` is indexed because the approval webhook knows the action id and nothing
else: finding the paused run is a lookup on this column.

Revision ID: c3a9f1b27e40
Revises: 810f484e4d45
Create Date: 2026-12-24 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3a9f1b27e40"
down_revision: str | None = "810f484e4d45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("runs", sa.Column("action_request_id", sa.String(length=64), nullable=True))
    op.add_column("runs", sa.Column("decision", JSONB, nullable=True))
    op.add_column("runs", sa.Column("execution", JSONB, nullable=True))
    op.add_column("runs", sa.Column("verification", JSONB, nullable=True))
    op.create_index("ix_runs_action_request_id", "runs", ["action_request_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_runs_action_request_id", table_name="runs")
    op.drop_column("runs", "verification")
    op.drop_column("runs", "execution")
    op.drop_column("runs", "decision")
    op.drop_column("runs", "action_request_id")
