#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
bash "$HERE/01_freeze_baseline.sh"
source "$HERE/lib.sh"
jq -e '.qdrant.collections | length == 5' "$MANIFEST"            >/dev/null || { echo "FAIL: expected 5 collections"; exit 1; }
jq -e '.qdrant.collections.agentic_dynamic_knowledge.dim == 1536' "$MANIFEST" >/dev/null || { echo "FAIL: dyn dim"; exit 1; }
jq -e '.postgres.tables.messages | type == "number"' "$MANIFEST" >/dev/null || { echo "FAIL: messages count"; exit 1; }
jq -e '.postgres.pgvector | startswith("0.")' "$MANIFEST"        >/dev/null || { echo "FAIL: pgvector version"; exit 1; }
echo "test_freeze OK"
