#!/usr/bin/env bash
# Creates a snapshot per collection on the source and downloads it.
# Snapshot creation is non-destructive (collections are not modified).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds curl jq
for c in $QDRANT_COLLECTIONS; do
  log "snapshotting collection $c"
  name=$(curl -fsS -X POST "$SRC_QDRANT_URL/collections/$c/snapshots" | jq -r '.result.name')
  [[ -n "$name" && "$name" != "null" ]] || die "snapshot creation failed for $c"
  curl -fsS "$SRC_QDRANT_URL/collections/$c/snapshots/$name" -o "$QDRANT_DIR/$c.snapshot"
  record_checksum "qdrant/$c.snapshot"
  log "  downloaded $c.snapshot ($(du -h "$QDRANT_DIR/$c.snapshot" | cut -f1))"
done
log "all snapshots downloaded to $QDRANT_DIR"
