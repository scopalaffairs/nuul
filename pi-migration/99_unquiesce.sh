#!/usr/bin/env bash
# Rollback/abort helper: bring SOURCE writers back up. Always safe (source untouched).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker
log "restarting source writers (api, frontend)"
( cd "$SRC_COMPOSE_DIR" && docker compose start api frontend )
log "source fully back up."
