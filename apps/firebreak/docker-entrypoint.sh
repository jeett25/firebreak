#!/bin/sh
# Bring the schema up to date before serving.
#
# Done here rather than in the application's startup so that a migration failure stops the
# container instead of leaving it serving against a schema it does not match. Alembic takes a
# lock, so several replicas starting together is safe: one migrates and the rest wait.
set -e

if [ -n "$DATABASE_URL" ]; then
  echo '{"level":"info","msg":"running database migrations"}'
  # Retried: on a cold `make up` Postgres reports healthy a moment before it accepts
  # connections from this container's network.
  n=0
  until alembic upgrade head; do
    n=$((n + 1))
    if [ "$n" -ge 10 ]; then
      echo '{"level":"error","msg":"migrations failed after 10 attempts"}' >&2
      exit 1
    fi
    echo '{"level":"warn","msg":"migration failed, retrying"}' >&2
    sleep 3
  done
else
  echo '{"level":"warn","msg":"DATABASE_URL unset: skipping migrations"}' >&2
fi

exec "$@"
