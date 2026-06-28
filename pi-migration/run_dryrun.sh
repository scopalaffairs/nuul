#!/usr/bin/env bash
# End-to-end DRY RUN on the Mac: export from source -> restore into throwaway
# pinned stack -> verify against manifest. Proves the toolkit before any real cutover.
# Does NOT quiesce the live system (read-only export is consistent regardless).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
require_cmds docker curl jq rsync
compose="$HERE/dryrun/docker-compose.dryrun.yml"
trap 'docker compose -f "$compose" down -v >/dev/null 2>&1 || true' EXIT

log "== 1/6 freeze baseline (read-only) =="; bash "$HERE/01_freeze_baseline.sh"
log "== 2/6 export postgres ==";             bash "$HERE/03_export_postgres.sh"
log "== 3/6 export qdrant ==";               bash "$HERE/04_export_qdrant.sh"
log "== 4/6 bring up throwaway target =="
docker compose -f "$compose" up -d
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done
log "== 5/6 restore =="
bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"
log "== 6/6 verify =="
if bash "$HERE/08_verify.sh"; then
  echo "DRY-RUN GREEN"
else
  echo "DRY-RUN RED — see mismatches above"; exit 1
fi
