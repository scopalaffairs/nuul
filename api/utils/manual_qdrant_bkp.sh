#!/usr/bin/env bash
set -euo pipefail

QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing dependency: $1" >&2; exit 1; }; }
need curl
need jq

echo "[manual_qdrant_bkp] QDRANT_URL=$QDRANT_URL"

# Wenn Collections als Argumente übergeben werden, nutze sie.
# Sonst: per API holen.
if [ "$#" -gt 0 ]; then
  COLLECTIONS="$@"
else
  COLLECTIONS="$(curl -fsS "$QDRANT_URL/collections" | jq -r '.result.collections[].name')"
fi

if [ -z "$COLLECTIONS" ]; then
  echo "[manual_qdrant_bkp] No collections found. Nothing to do."
  exit 0
fi

TS="$(date -u +"%Y%m%dT%H%M%SZ")"
echo "[manual_qdrant_bkp] Snapshot timestamp: $TS"

for c in $COLLECTIONS; do
  echo "[manual_qdrant_bkp] creating snapshot for collection: $c"
  curl -fsS -X POST "$QDRANT_URL/collections/$c/snapshots" \
    | jq -r '"[manual_qdrant_bkp] -> " + (.result.name // "OK")'
done

echo "[manual_qdrant_bkp] done"
