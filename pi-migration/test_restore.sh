#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
trap 'docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" down -v >/dev/null 2>&1 || true' EXIT

# Need artifacts present (from Tasks 2-4). Regenerate if absent.
[[ -f "$MANIFEST" ]]                     || bash "$HERE/01_freeze_baseline.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || bash "$HERE/03_export_postgres.sh"
[[ -s "$QDRANT_DIR/knowledge_graph.snapshot" ]] || bash "$HERE/04_export_qdrant.sh"

docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" up -d
# wait for target postgres + qdrant to accept connections
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done

bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"

exp_msgs=$(jq -r '.postgres.tables.messages' "$MANIFEST")
act_msgs=$(tgt_psql "SELECT COUNT(*) FROM messages;")
[[ "$act_msgs" == "$exp_msgs" ]] || { echo "FAIL: messages $act_msgs != $exp_msgs"; exit 1; }
act_colls=$(curl -fsS "$TGT_QDRANT_URL/collections" | jq '.result.collections | length')
exp_colls=$(echo $QDRANT_COLLECTIONS | wc -w | tr -d ' ')
[[ "$act_colls" == "$exp_colls" ]] || { echo "FAIL: target has $act_colls collections, expected $exp_colls"; exit 1; }
echo "test_restore OK"
