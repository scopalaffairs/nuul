#!/usr/bin/env bash
# READ-ONLY against source. Logical custom-format dump of the agentic DB.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker
out="$ARTIFACT_ROOT/agentic_pg.dump"
log "dumping $PGDATABASE from $SRC_PG_CONTAINER (custom format)"
docker exec "$SRC_PG_CONTAINER" pg_dump -U "$PGUSER" -d "$PGDATABASE" -Fc > "$out"
record_checksum "agentic_pg.dump"
log "wrote $out ($(du -h "$out" | cut -f1))"
