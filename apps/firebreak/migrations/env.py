"""Alembic environment.

Two things here are not boilerplate. The URL is read from `DATABASE_URL` and the `+psycopg`
driver is spliced in, because the same DSN is used by psycopg directly elsewhere and
SQLAlchemy needs to be told which driver to use. And `include_object` hides the
checkpointer's tables: `langgraph-checkpoint-postgres` creates and migrates those itself,
so letting autogenerate see them would produce a migration that drops them.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from firebreak import config as fb_config
from firebreak.db.models import Base

alembic_config = context.config
if alembic_config.config_file_name is not None:
    fileConfig(alembic_config.config_file_name)

target_metadata = Base.metadata

# Tables in this database that Alembic must not touch. Autogenerate works by diffing the models
# against the live schema, so anything present in the database and absent from the models looks
# like something to drop -- and some of those tables belong to other services.
#
# Owned by langgraph-checkpoint-postgres, created by AsyncPostgresSaver.setup():
CHECKPOINTER_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}
# Owned by mcp-changes, which shares the database and migrates its own table. Autogenerate
# proposed dropping this one; it holds the change history the Change specialist reads, so the
# drop would have removed the evidence for an entire category of investigation.
FOREIGN_TABLES = {"change_log"}

NOT_OURS = CHECKPOINTER_TABLES | FOREIGN_TABLES


def include_object(obj, name, type_, reflected, compare_to):  # noqa: ANN001, ARG001
    # Indexes are filtered by their table, not their own name: dropping a foreign table's index
    # is as damaging as dropping the table, and autogenerate proposes both.
    if type_ == "table" and name in NOT_OURS:
        return False
    if type_ == "index" and getattr(obj, "table", None) is not None:
        return obj.table.name not in NOT_OURS
    return True


def _url() -> str:
    url = fb_config.DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not set, so Alembic has nothing to migrate")
    # psycopg 3, not the default psycopg2 that SQLAlchemy assumes for `postgresql://`.
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = alembic_config.get_section(alembic_config.config_ini_section, {})
    section["sqlalchemy.url"] = _url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
