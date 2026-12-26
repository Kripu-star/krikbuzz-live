#!/bin/bash
# Runs the tests against a real, throwaway Postgres that is deleted afterwards.
# Usage: ./run-tests.sh [pytest arguments]     Needs: uv, and Postgres installed.
set -euo pipefail
cd "$(dirname "$0")"

PG_BIN=$(ls -d /usr/lib/postgresql/*/bin | tail -1)
DIR=$(mktemp -d)
trap '"$PG_BIN/pg_ctl" -D "$DIR/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$DIR"' EXIT

"$PG_BIN/initdb" -D "$DIR/data" -U test --auth=trust >/dev/null
# Socket only, no network port, so it can't clash with a Postgres you already run
"$PG_BIN/pg_ctl" -D "$DIR/data" -o "-c listen_addresses='' -k $DIR -c fsync=off" -l "$DIR/log" -w start >/dev/null

export DATABASE_URL="postgresql+asyncpg://test@/postgres?host=$DIR"
export REDIS_URL="redis://not-used-in-tests" # tests hand messages straight to the hub
export JWT_SECRET=only-for-tests-0123456789-0123456789
export GROQ_API_KEY= GEMINI_API_KEY= # tests never call a real AI
uv run ${RUN:-pytest} "$@"
