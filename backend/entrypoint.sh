#!/bin/sh
set -eu

attempts=0
max_attempts=10
until alembic upgrade head; do
  attempts=$((attempts + 1))
  if [ "$attempts" -ge "$max_attempts" ]; then
    echo "alembic upgrade head failed after $attempts attempts" >&2
    exit 1
  fi
  echo "Waiting for database before running migrations ($attempts/$max_attempts)..."
  sleep 2
done

exec "$@"
