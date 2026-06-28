#!/usr/bin/env bash
# Restores the custom-format dump into the (empty) target DB.
# Runs on whichever host owns $TGT_PG_CONTAINER (dry-run: Mac; real: the Pi).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker
dump="$ARTIFACT_ROOT/agentic_pg.dump"
[[ -s "$dump" ]] || die "dump not found at $dump (run 03 / transfer first)"
log "restoring into $TGT_PG_CONTAINER:$PGDATABASE"
# --no-owner/--no-acl: target role identity is recreated locally; counts are the gate (08_verify).
# Errors are LOGGED and surfaced (not swallowed); pg_restore's exit code is not the gate
# because benign NOTICEs are possible on a fresh DB. 08_verify.sh counts are the real gate.
restore_log="$ARTIFACT_ROOT/restore_pg.log"
docker exec -i "$TGT_PG_CONTAINER" \
  pg_restore -U "$PGUSER" -d "$PGDATABASE" --no-owner --no-acl < "$dump" \
  > "$restore_log" 2>&1 || true
errs=0
if [[ -f "$restore_log" ]]; then
  errs=$(grep -c 'error:' "$restore_log" 2>/dev/null) || true
fi
log "restore finished with ${errs} 'error:' line(s); full log at $restore_log"
[[ "$errs" -gt 0 ]] && log "WARN: inspect $restore_log before cutover (08_verify.sh counts remain the gate)."
true
