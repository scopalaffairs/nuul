#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
bash "$HERE/02_quiesce.sh" --dry-run            # must NOT stop anything in dry-run
bash "$HERE/03_export_postgres.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || { echo "FAIL: dump missing/empty"; exit 1; }
# custom-format dump is restorable & lists TABLE DATA entries
docker run --rm -i "$PG_IMAGE" pg_restore --list < "$ARTIFACT_ROOT/agentic_pg.dump" \
  | grep -c 'TABLE DATA' | (read n; [[ "$n" -ge 8 ]] || { echo "FAIL: too few TABLE DATA ($n)"; exit 1; }; )
( cd "$ARTIFACT_ROOT" && grep agentic_pg.dump checksums.sha256 | sha256_check /dev/stdin )
echo "test_export_pg OK"
