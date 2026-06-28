#!/usr/bin/env bash
# Stops SOURCE writers so no new writes happen during the cutover window.
# Use --dry-run to print intended actions without stopping anything (used by tests).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker
if [[ "${1:-}" == "--dry-run" ]]; then
  log "[dry-run] would: (cd $SRC_COMPOSE_DIR && docker compose stop api frontend)"
  exit 0
fi
log "quiescing source writers (api, frontend)"
( cd "$SRC_COMPOSE_DIR" && docker compose stop api frontend )
log "source writers stopped. postgres + qdrant remain up for export."
