#!/usr/bin/env bash
# Run the backend pytest suite on the Pi, in a throwaway container.
#
#   scripts/pi-pytest.sh [--live] <pytest args>
#
# Default: against a throwaway database agentic_test_<hex> whose schema is copied
# from the live `agentic` database. It is dropped on exit, also on failure.
# --live:  against the live `agentic` database. Read-only suites only.
#
# See docs/CLAUDE.md ("Backend — pytest, in a container, on the Pi").
set -euo pipefail

HOST="${PI_HOST:-scopallab}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIVE=0
if [[ "${1:-}" == "--live" ]]; then LIVE=1; shift; fi

ssh "$HOST" 'mkdir -p /tmp/agentic-ci/api'
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$ROOT/api/" "$HOST:/tmp/agentic-ci/api/"

DB=agentic
PSQL='docker exec -i agentic-postgres psql -U agent -q -v ON_ERROR_STOP=1'
if [[ $LIVE -eq 0 ]]; then
  DB="agentic_test_$(openssl rand -hex 4)"
  trap 'ssh "$HOST" "docker exec agentic-postgres psql -U agent -d postgres -qc \"DROP DATABASE IF EXISTS $DB WITH (FORCE)\"" >/dev/null 2>&1 || true' EXIT
  ssh "$HOST" "$PSQL -d postgres -c 'CREATE DATABASE $DB'"
  ssh "$HOST" "docker exec agentic-postgres pg_dump -U agent -s agentic | $PSQL -d $DB" >/dev/null
fi

# The container runs as root on a bind mount. No bytecode and no pytest cache, or the
# next run's `rsync --delete` fails on root-owned .pytest_cache / __pycache__ (exit 23).
ARGS="$(printf '%q ' "$@")"
ssh "$HOST" "docker run --rm --network agentic_agentic-network --memory 2g \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/$DB \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api python -m pytest -p no:cacheprovider $ARGS"
