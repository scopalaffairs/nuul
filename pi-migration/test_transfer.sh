#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
# Ensure there is something to transfer
[[ -f "$MANIFEST" ]]                      || bash "$HERE/01_freeze_baseline.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || bash "$HERE/03_export_postgres.sh"
[[ -s "$QDRANT_DIR/knowledge_graph.snapshot" ]] || bash "$HERE/04_export_qdrant.sh"
dest="$(mktemp -d)"
PI_HOST="" PI_ARTIFACT_DIR="$dest" bash "$HERE/05_transfer.sh"
[[ -s "$dest/agentic_pg.dump" ]] || { echo "FAIL: dump not transferred"; exit 1; }
[[ -s "$dest/manifest.json" ]]   || { echo "FAIL: manifest not transferred"; exit 1; }
rm -rf "$dest"
echo "test_transfer OK"
