#!/usr/bin/env bash
set -euo pipefail

: "${POSTGRES_DB:=agentic}"
: "${POSTGRES_USER:=agent}"
: "${POSTGRES_PASSWORD:=secret}"
: "${POSTGRES_HOST:=127.0.0.1}"
: "${POSTGRES_PORT:=5432}"

TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUTDIR="./backups/manual/postgres"
mkdir -p "$OUTDIR"

export PGPASSWORD="$POSTGRES_PASSWORD"
pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -Fc \
  -f "${OUTDIR}/${POSTGRES_DB}_${TS}.dump"

echo "Wrote ${OUTDIR}/${POSTGRES_DB}_${TS}.dump"
