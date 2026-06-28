#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
bash "$HERE/04_export_qdrant.sh"
for c in $QDRANT_COLLECTIONS; do
  [[ -s "$QDRANT_DIR/$c.snapshot" ]] || { echo "FAIL: missing snapshot $c"; exit 1; }
done
( cd "$ARTIFACT_ROOT" && grep 'qdrant/' checksums.sha256 | sha256_check /dev/stdin )
echo "test_export_qdrant OK"
