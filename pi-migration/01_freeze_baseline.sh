#!/usr/bin/env bash
# READ-ONLY. Captures exact counts/versions of the SOURCE into artifacts/manifest.json.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker curl jq

log "freezing baseline from source ($SRC_PG_CONTAINER / $SRC_QDRANT_URL)"
reset_checksums

# --- Postgres: meta + exact COUNT(*) for every public base table ---
pgver=$(src_psql "SHOW server_version;")
vecver=$(src_psql "SELECT extversion FROM pg_extension WHERE extname='vector';")
dbsize=$(src_psql "SELECT pg_database_size('$PGDATABASE');")

tables_json="{}"
for t in $(src_psql "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;"); do
  cnt=$(src_psql "SELECT COUNT(*) FROM \"$t\";")
  tables_json=$(jq --arg t "$t" --argjson c "$cnt" '. + {($t): $c}' <<<"$tables_json")
  log "  pg table $t = $cnt"
done

# --- Qdrant: meta + per-collection points/dim/distance ---
qver=$(curl -fsS "$SRC_QDRANT_URL/" | jq -r '.version')
colls_json="{}"
for c in $QDRANT_COLLECTIONS; do
  info=$(curl -fsS "$SRC_QDRANT_URL/collections/$c")
  pts=$(jq '.result.points_count'                    <<<"$info")
  dim=$(jq '.result.config.params.vectors.size'      <<<"$info")
  dist=$(jq -r '.result.config.params.vectors.distance' <<<"$info")
  [[ "$dim" != "null" && "$pts" != "null" ]] || die "collection $c: null points/dim from Qdrant (named vectors? unexpected API shape) — refusing to write a corrupt baseline"
  colls_json=$(jq --arg c "$c" --argjson p "$pts" --argjson d "$dim" --arg dist "$dist" \
    '. + {($c): {points: $p, dim: $d, distance: $dist}}' <<<"$colls_json")
  log "  qdrant $c = $pts pts, dim $dim, $dist"
done

jq -n --arg pgver "$pgver" --arg vecver "$vecver" --argjson dbsize "$dbsize" \
      --argjson tables "$tables_json" --arg qver "$qver" --argjson colls "$colls_json" \
  '{postgres:{version:$pgver,pgvector:$vecver,db_size_bytes:$dbsize,tables:$tables},
    qdrant:{version:$qver,collections:$colls}}' > "$MANIFEST"

record_checksum "manifest.json"
log "wrote $MANIFEST"
