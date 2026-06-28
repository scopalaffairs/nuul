#!/usr/bin/env bash
# Uploads each snapshot into the target Qdrant, recreating the collection from it.
# Runs on whichever host can reach $TGT_QDRANT_URL.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds curl jq
for c in $QDRANT_COLLECTIONS; do
  snap="$QDRANT_DIR/$c.snapshot"
  [[ -s "$snap" ]] || die "snapshot not found: $snap (run 04 / transfer first)"
  log "uploading snapshot for $c (priority=snapshot)"
  curl -fsS -X POST "$TGT_QDRANT_URL/collections/$c/snapshots/upload?priority=snapshot" \
    -H 'Content-Type:multipart/form-data' -F "snapshot=@$snap" | jq -e '.status == "ok"' >/dev/null \
    || die "snapshot upload failed for $c"
  log "  recovered $c"
done
log "all collections recovered into target."
