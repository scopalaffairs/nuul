#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
trap 'docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" down -v >/dev/null 2>&1 || true' EXIT

# Bring up + populate target (reuse restore path)
[[ -f "$MANIFEST" ]]                      || bash "$HERE/01_freeze_baseline.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || bash "$HERE/03_export_postgres.sh"
[[ -s "$QDRANT_DIR/knowledge_graph.snapshot" ]] || bash "$HERE/04_export_qdrant.sh"
docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" up -d
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done
bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"

# Positive: real manifest -> must exit 0
bash "$HERE/08_verify.sh" || { echo "FAIL: verify should pass on a faithful restore"; exit 1; }

# Negative: tamper a count -> must exit nonzero
tampered="$ARTIFACT_ROOT/manifest.tampered.json"
jq '.postgres.tables.messages += 1' "$MANIFEST" > "$tampered"
if MANIFEST="$tampered" bash "$HERE/08_verify.sh"; then echo "FAIL: verify should fail on tampered manifest"; exit 1; fi
echo "test_verify OK"
