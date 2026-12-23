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

# Owned by langgraph-checkpoint-postgres, created by AsyncPostgresSaver.setup().
CHECKPOINTER_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}


def include_object(obj, name, type_, reflected, compare_to):  # noqa: ANN001, ARG001
    if type_ == "table" and name in CHECKPOINTER_TABLES:
        return False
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
