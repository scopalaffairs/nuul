# Pi Data Migration Implementation Plan

> **STATUS: **COMPLETE (2026-06-28).** Cutover verified GREEN; the stack runs on the Pi (`scopallab`). Note: this plan pins Qdrant `1.14.1`; the Pi actually runs `qdrant/qdrant:latest` (1.18.x).**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a tested, reusable migration toolkit that copies the live pgvector + Qdrant data from the Mac to the Pi with zero loss, proven green against a throwaway dry-run target before any real cutover.

**Architecture:** A set of small, single-purpose bash step-scripts under `pi-migration/`, sharing one `lib.sh` (config + helpers). Export steps run on the Mac (source, strictly read-only); artifacts transfer over Tailscale; restore + verify run on the target. A `dryrun/` Docker stack (same pinned images as the Pi, throwaway tmpfs volumes) lets the whole pipeline be validated on the Mac today. The `08_verify.sh` script compares the restored target against a frozen `manifest.json` and is the cutover gate.

**Tech Stack:** bash, Docker / Docker Compose, PostgreSQL 15 + pgvector (`pg_dump`/`pg_restore` custom format), Qdrant 1.14.1 (snapshot API), `jq`, `rsync`/`ssh` over Tailscale.

## Global Constraints

Every task implicitly includes these. Exact values, verbatim:

- **Source is strictly read-only.** Steps on the Mac may only dump/snapshot/read. Never `DROP`, `DELETE`, `UPDATE`, or mutate source Postgres/Qdrant. The Mac stack stays intact as fallback.
- **Target starts empty.** Restore goes into fresh volumes, never a merge.
- **Postgres image pinned:** `pgvector/pgvector@sha256:7c3bd411071aec600f60ecdae6a1ecbfb54e8e3f1e75ff200c3dcd0c1be70af7` (guarantees pgvector ≥ 0.8.0).
- **Qdrant image pinned:** `qdrant/qdrant:v1.14.1` (digest `sha256:419d72603f5346ee22ffc4606bdb7beb52fcb63077766fab678e6622ba247366`). Never `:latest`.
- **Credentials / DB name match source:** user `agent`, password `secret`, database `agentic`.
- **pgvector version floor:** `0.8.0`.
- **Qdrant collections (5):** `agentic_dynamic_knowledge` `conversation_memory` `production_knowledge_clusters` `agentic_tfidf_knowledge` `knowledge_graph`.
- **Verify-gated cutover:** clients/agent point at the Pi only after `08_verify.sh` exits 0 (all green) against the frozen `manifest.json`.
- **Checksums everywhere:** every artifact gets a sha256 recorded at export and re-checked after transfer.
- Source containers/URLs: `agentic-postgres`, `http://localhost:6333`. Source repo dir: `/Users/mother/projects/apps/agentic`.

---

## File Structure

```
pi-migration/
├── README.md                     # runbook: dry-run (Mac) + real cutover (Mac→Pi), safety notes
├── .gitignore                    # ignore artifacts/ and config.env (secrets/paths)
├── config.env.example            # all tunables; copied → config.env (gitignored)
├── lib.sh                        # config loader + shared helpers (logging, sha256, psql/curl, checksums)
├── 01_freeze_baseline.sh         # read-only → artifacts/manifest.json + reset checksums.sha256
├── 02_quiesce.sh                 # stop source writers (api, frontend); supports DRY=1 no-op
├── 99_unquiesce.sh               # restart source writers (rollback/abort helper)
├── 03_export_postgres.sh         # pg_dump -Fc → artifacts/agentic_pg.dump + checksum
├── 04_export_qdrant.sh           # per-collection snapshots → artifacts/qdrant/*.snapshot + checksums
├── 05_transfer.sh                # rsync artifacts → target (local path or tailscale host) + verify checksums
├── 06_restore_postgres.sh        # pg_restore into target → agentic
├── 07_restore_qdrant.sh          # upload snapshots into target Qdrant (priority=snapshot)
├── 08_verify.sh                  # compare target vs manifest.json → PASS/FAIL report, nonzero on mismatch
├── run_dryrun.sh                 # orchestrator: full pipeline against dryrun stack, asserts green
└── dryrun/
    └── docker-compose.dryrun.yml # throwaway target: pinned pg (5442) + qdrant (7333), tmpfs volumes
```

`artifacts/` (created at runtime) holds `manifest.json`, `agentic_pg.dump`, `qdrant/*.snapshot`, `checksums.sha256`.

---

### Task 1: Toolkit scaffolding (config + shared lib)

**Files:**
- Create: `pi-migration/lib.sh`
- Create: `pi-migration/config.env.example`
- Create: `pi-migration/.gitignore`
- Create: `pi-migration/README.md` (skeleton; runbook filled in Task 8)

**Interfaces:**
- Produces (sourced by every step script): `log msg`, `die msg`, `require_cmds ...`, `sha256_file path`, `sha256_check file`, `record_checksum relpath`, `reset_checksums`, `src_psql sql`, `tgt_psql sql`. Globals after sourcing: `ARTIFACT_ROOT`, `QDRANT_DIR`, `MANIFEST`, plus all `config.env` vars.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_lib.sh`:

```bash
#!/usr/bin/env bash
# Smoke test for lib.sh helpers. Run from anywhere.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cp "$HERE/config.env.example" "$HERE/config.env"   # use defaults for the test
source "$HERE/lib.sh"

# sha256_file emits "<64-hex>  <path>"
tmp="$(mktemp)"; echo "hello" > "$tmp"
out="$(sha256_file "$tmp")"
echo "$out" | grep -Eq '^[0-9a-f]{64}[[:space:]]' || { echo "FAIL sha256_file format: $out"; exit 1; }
rm -f "$tmp"

# require_cmds passes for a present command, fails for an absent one
require_cmds bash
# subshell: require_cmds -> die -> `exit 1` would otherwise terminate this test process
if ( require_cmds definitely_not_a_real_cmd_xyz ) 2>/dev/null; then
  echo "FAIL require_cmds should have errored on missing cmd"; exit 1
fi
echo "test_lib OK"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_lib.sh`
Expected: FAIL — `pi-migration/lib.sh` and `config.env.example` do not exist yet (`No such file or directory`).

- [ ] **Step 3: Write `pi-migration/.gitignore`**

```gitignore
artifacts/
config.env
```

- [ ] **Step 4: Write `pi-migration/config.env.example`**

```bash
# Copy to config.env and edit. config.env is gitignored.

# --- Source (Mac, read-only) ---
SRC_PG_CONTAINER=agentic-postgres
SRC_QDRANT_URL=http://localhost:6333
SRC_COMPOSE_DIR=/Users/mother/projects/apps/agentic

# --- DB identity (must match source compose) ---
PGUSER=agent
PGDATABASE=agentic

# --- Target (set per environment) ---
# Dry-run defaults (dryrun/docker-compose.dryrun.yml). For the real Pi, set these
# to the Pi's container name + local URL and run 06/07/08 ON the Pi.
TGT_PG_CONTAINER=agentic-pg-dryrun
TGT_QDRANT_URL=http://localhost:7333

# --- Transfer ---
# PI_HOST empty => 05_transfer.sh copies to a LOCAL path (used by dry-run/testing).
# For the real Pi, set PI_HOST to its Tailscale hostname (rsync/ssh target).
PI_HOST=
PI_ARTIFACT_DIR=/tmp/agentic_migration_dest

# --- Collections (space-separated, order irrelevant) ---
QDRANT_COLLECTIONS="agentic_dynamic_knowledge conversation_memory production_knowledge_clusters agentic_tfidf_knowledge knowledge_graph"

# --- Pinned images (do not change without re-deciding in the spec) ---
PG_IMAGE=pgvector/pgvector@sha256:7c3bd411071aec600f60ecdae6a1ecbfb54e8e3f1e75ff200c3dcd0c1be70af7
QDRANT_IMAGE=qdrant/qdrant:v1.14.1

# --- Local artifact location ---
ARTIFACT_ROOT=
```

- [ ] **Step 5: Write `pi-migration/lib.sh`**

```bash
#!/usr/bin/env bash
# Shared config + helpers for the Pi migration toolkit.
# Source at the top of every step script: source "$(dirname "$0")/lib.sh"
set -euo pipefail

LIB_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -f "$LIB_HERE/config.env" ]]; then
  # shellcheck disable=SC1091
  source "$LIB_HERE/config.env"
else
  echo "[FATAL] $LIB_HERE/config.env not found. Copy config.env.example -> config.env and edit." >&2
  exit 1
fi

ARTIFACT_ROOT="${ARTIFACT_ROOT:-$LIB_HERE/artifacts}"
QDRANT_DIR="$ARTIFACT_ROOT/qdrant"
MANIFEST="$ARTIFACT_ROOT/manifest.json"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S 2>/dev/null || echo --:--:--)" "$*" >&2; }
die() { printf '[FATAL] %s\n' "$*" >&2; exit 1; }

require_cmds() {
  local c missing=()
  for c in "$@"; do command -v "$c" >/dev/null 2>&1 || missing+=("$c"); done
  [[ ${#missing[@]} -eq 0 ]] || die "missing required commands: ${missing[*]}"
}

# Portable sha256 (Linux: sha256sum, macOS: shasum -a 256)
sha256_file()  { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi; }
sha256_check() { if command -v sha256sum >/dev/null 2>&1; then sha256sum -c "$1"; else shasum -a 256 -c "$1"; fi; }

reset_checksums() { mkdir -p "$ARTIFACT_ROOT"; : > "$ARTIFACT_ROOT/checksums.sha256"; }
record_checksum() { # $1 = path relative to ARTIFACT_ROOT
  ( cd "$ARTIFACT_ROOT" && sha256_file "$1" ) >> "$ARTIFACT_ROOT/checksums.sha256"
}

src_psql() { docker exec "$SRC_PG_CONTAINER" psql -U "$PGUSER" -d "$PGDATABASE" -tAc "$1"; }
tgt_psql() { docker exec "$TGT_PG_CONTAINER" psql -U "$PGUSER" -d "$PGDATABASE" -tAc "$1"; }

mkdir -p "$ARTIFACT_ROOT" "$QDRANT_DIR"
```

- [ ] **Step 6: Write `pi-migration/README.md` skeleton**

```markdown
# Pi Migration Toolkit

Migrates the live pgvector + Qdrant data from the Mac to the Pi with zero loss.
See `docs/superpowers/specs/2026-06-28-pi-data-migration-design.md` for the design.

## Setup
1. `cp config.env.example config.env` and edit for your environment.
2. Ensure required commands exist: `docker jq rsync curl` (+ `shasum` or `sha256sum`).

## Runbook
(Filled in Task 8 — dry-run on the Mac, then the real Mac→Pi cutover.)
```

- [ ] **Step 7: Run test to verify it passes**

Run: `bash pi-migration/test_lib.sh`
Expected: PASS — prints `test_lib OK`. (Cleanup: `rm pi-migration/config.env` after, since the test created it from the example.)

- [ ] **Step 8: Commit**

```bash
rm -f pi-migration/config.env
git add pi-migration/lib.sh pi-migration/config.env.example pi-migration/.gitignore pi-migration/README.md pi-migration/test_lib.sh
git commit -m "feat(pi-migration): toolkit scaffolding — config loader + shared lib

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: Freeze baseline (`01_freeze_baseline.sh`)

**Files:**
- Create: `pi-migration/01_freeze_baseline.sh`
- Test: `pi-migration/test_freeze.sh`

**Interfaces:**
- Consumes: `lib.sh` helpers; live source Postgres + Qdrant.
- Produces: `artifacts/manifest.json` with shape
  `{"postgres":{"version","pgvector","db_size_bytes","tables":{<name>:<int>,...}},"qdrant":{"version","collections":{<name>:{"points":<int>,"dim":<int>,"distance":<str>},...}}}`
  and a freshly reset `artifacts/checksums.sha256`.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_freeze.sh`:

```bash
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_freeze.sh`
Expected: FAIL — `01_freeze_baseline.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/01_freeze_baseline.sh`**

```bash
#!/usr/bin/env bash
# READ-ONLY. Captures exact counts/versions of the SOURCE into artifacts/manifest.json.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker curl jq

log "freezing baseline from source ($SRC_PG_CONTAINER / $SRC_QDRANT_URL)"
reset_checksums

# --- Postgres: meta + exact COUNT(*) for every public base table ---
pgver=$(src_psql "SHOW server_version;")
vecver=$(src_psql "SELECT extversion FROM pg_extension WHERE extname='vector';")
dbsize=$(src_psql "SELECT pg_database_size('$PGDATABASE');")

tables_json="{}"
for t in $(src_psql "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;"); do
  cnt=$(src_psql "SELECT COUNT(*) FROM \"$t\";")
  tables_json=$(jq --arg t "$t" --argjson c "$cnt" '. + {($t): $c}' <<<"$tables_json")
  log "  pg table $t = $cnt"
done

# --- Qdrant: meta + per-collection points/dim/distance ---
qver=$(curl -fsS "$SRC_QDRANT_URL/" | jq -r '.version')
colls_json="{}"
for c in $QDRANT_COLLECTIONS; do
  info=$(curl -fsS "$SRC_QDRANT_URL/collections/$c")
  pts=$(jq '.result.points_count'                    <<<"$info")
  dim=$(jq '.result.config.params.vectors.size'      <<<"$info")
  dist=$(jq -r '.result.config.params.vectors.distance' <<<"$info")
  colls_json=$(jq --arg c "$c" --argjson p "$pts" --argjson d "$dim" --arg dist "$dist" \
    '. + {($c): {points: $p, dim: $d, distance: $dist}}' <<<"$colls_json")
  log "  qdrant $c = $pts pts, dim $dim, $dist"
done

jq -n --arg pgver "$pgver" --arg vecver "$vecver" --argjson dbsize "$dbsize" \
      --argjson tables "$tables_json" --arg qver "$qver" --argjson colls "$colls_json" \
  '{postgres:{version:$pgver,pgvector:$vecver,db_size_bytes:$dbsize,tables:$tables},
    qdrant:{version:$qver,collections:$colls}}' > "$MANIFEST"

record_checksum "manifest.json"
log "wrote $MANIFEST"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `bash pi-migration/test_freeze.sh`
Expected: PASS — prints per-table/collection lines then `test_freeze OK`. Inspect: `jq . pi-migration/artifacts/manifest.json` shows `postgres.tables.kb_edge` ≈ 431634, all 5 collections.

- [ ] **Step 5: Commit**

```bash
git add pi-migration/01_freeze_baseline.sh pi-migration/test_freeze.sh
git commit -m "feat(pi-migration): freeze-baseline -> manifest.json (read-only)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: Quiesce helpers + Postgres export (`02`, `99`, `03`)

**Files:**
- Create: `pi-migration/02_quiesce.sh`
- Create: `pi-migration/99_unquiesce.sh`
- Create: `pi-migration/03_export_postgres.sh`
- Test: `pi-migration/test_export_pg.sh`

**Interfaces:**
- Consumes: `lib.sh`; live source Postgres.
- Produces: `artifacts/agentic_pg.dump` (PostgreSQL custom format) + its line in `artifacts/checksums.sha256`.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_export_pg.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
bash "$HERE/02_quiesce.sh" --dry-run            # must NOT stop anything in dry-run
bash "$HERE/03_export_postgres.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || { echo "FAIL: dump missing/empty"; exit 1; }
# custom-format dump is restorable & lists TABLE DATA entries
# (pg_restore reads from stdin when given no file arg; `--list -` fails in pg15 — `-` is read as a filename)
docker run --rm -i "$PG_IMAGE" pg_restore --list < "$ARTIFACT_ROOT/agentic_pg.dump" \
  | grep -c 'TABLE DATA' | (read n; [[ "$n" -ge 8 ]] || { echo "FAIL: too few TABLE DATA ($n)"; exit 1; }; )
( cd "$ARTIFACT_ROOT" && grep agentic_pg.dump checksums.sha256 | sha256_check /dev/stdin )
echo "test_export_pg OK"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_export_pg.sh`
Expected: FAIL — `02_quiesce.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/02_quiesce.sh`**

```bash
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
```

- [ ] **Step 4: Write `pi-migration/99_unquiesce.sh`**

```bash
#!/usr/bin/env bash
# Rollback/abort helper: bring SOURCE writers back up. Always safe (source untouched).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker
log "restarting source writers (api, frontend)"
( cd "$SRC_COMPOSE_DIR" && docker compose start api frontend )
log "source fully back up."
```

- [ ] **Step 5: Write `pi-migration/03_export_postgres.sh`**

```bash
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
```

- [ ] **Step 6: Run test to verify it passes**

Run: `bash pi-migration/test_export_pg.sh`
Expected: PASS — dump created, `pg_restore --list` shows ≥ 8 `TABLE DATA` entries, checksum verifies, prints `test_export_pg OK`.

- [ ] **Step 7: Commit**

```bash
git add pi-migration/02_quiesce.sh pi-migration/99_unquiesce.sh pi-migration/03_export_postgres.sh pi-migration/test_export_pg.sh
git commit -m "feat(pi-migration): quiesce helpers + postgres custom-format export

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: Qdrant export (`04_export_qdrant.sh`)

**Files:**
- Create: `pi-migration/04_export_qdrant.sh`
- Test: `pi-migration/test_export_qdrant.sh`

**Interfaces:**
- Consumes: `lib.sh`; live source Qdrant.
- Produces: `artifacts/qdrant/<collection>.snapshot` for all 5 collections + their checksum lines.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_export_qdrant.sh`:

```bash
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_export_qdrant.sh`
Expected: FAIL — `04_export_qdrant.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/04_export_qdrant.sh`**

```bash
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `bash pi-migration/test_export_qdrant.sh`
Expected: PASS — 5 `.snapshot` files present, checksums verify, prints `test_export_qdrant OK`.

- [ ] **Step 5: Commit**

```bash
git add pi-migration/04_export_qdrant.sh pi-migration/test_export_qdrant.sh
git commit -m "feat(pi-migration): per-collection Qdrant snapshot export

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: Dry-run target stack + restore scripts (`dryrun`, `06`, `07`)

**Files:**
- Create: `pi-migration/dryrun/docker-compose.dryrun.yml`
- Create: `pi-migration/06_restore_postgres.sh`
- Create: `pi-migration/07_restore_qdrant.sh`
- Test: `pi-migration/test_restore.sh`

**Interfaces:**
- Consumes: `lib.sh`; artifacts from Tasks 3–4; an empty target Postgres (`$TGT_PG_CONTAINER`) + Qdrant (`$TGT_QDRANT_URL`).
- Produces: a populated target. No new files.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_restore.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
trap 'docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" down -v >/dev/null 2>&1 || true' EXIT

# Need artifacts present (from Tasks 2-4). Regenerate if absent.
[[ -f "$MANIFEST" ]]                     || bash "$HERE/01_freeze_baseline.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || bash "$HERE/03_export_postgres.sh"
[[ -s "$QDRANT_DIR/knowledge_graph.snapshot" ]] || bash "$HERE/04_export_qdrant.sh"

docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" up -d
# wait for target postgres + qdrant to accept connections
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done

bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"

exp_msgs=$(jq -r '.postgres.tables.messages' "$MANIFEST")
act_msgs=$(tgt_psql "SELECT COUNT(*) FROM messages;")
[[ "$act_msgs" == "$exp_msgs" ]] || { echo "FAIL: messages $act_msgs != $exp_msgs"; exit 1; }
act_colls=$(curl -fsS "$TGT_QDRANT_URL/collections" | jq '.result.collections | length')
[[ "$act_colls" == "5" ]] || { echo "FAIL: target has $act_colls collections, expected 5"; exit 1; }
echo "test_restore OK"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_restore.sh`
Expected: FAIL — `dryrun/docker-compose.dryrun.yml` and the restore scripts do not exist yet.

- [ ] **Step 3: Write `pi-migration/dryrun/docker-compose.dryrun.yml`**

```yaml
name: agentic-dryrun
services:
  pg-dryrun:
    image: pgvector/pgvector@sha256:7c3bd411071aec600f60ecdae6a1ecbfb54e8e3f1e75ff200c3dcd0c1be70af7
    container_name: agentic-pg-dryrun
    environment:
      POSTGRES_DB: agentic
      POSTGRES_USER: agent
      POSTGRES_PASSWORD: secret
    ports:
      - "5442:5432"
    tmpfs:
      - /var/lib/postgresql/data   # throwaway: wiped on `down`
  qdrant-dryrun:
    image: qdrant/qdrant:v1.14.1
    container_name: agentic-qdrant-dryrun
    ports:
      - "7333:6333"
    tmpfs:
      - /qdrant/storage            # throwaway: wiped on `down`
```

- [ ] **Step 4: Write `pi-migration/06_restore_postgres.sh`**

```bash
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
  # grep -c prints "0" AND exits 1 on zero matches (BSD/macOS) — capture count, ignore exit
  errs=$(grep -c 'error:' "$restore_log" 2>/dev/null) || true
fi
log "restore finished with ${errs} 'error:' line(s); full log at $restore_log"
[[ "$errs" -gt 0 ]] && log "WARN: inspect $restore_log before cutover (08_verify.sh counts remain the gate)."
true
```

- [ ] **Step 5: Write `pi-migration/07_restore_qdrant.sh`**

```bash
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
```

- [ ] **Step 6: Run test to verify it passes**

Run: `bash pi-migration/test_restore.sh`
Expected: PASS — target `messages` count matches manifest, target has 5 collections, prints `test_restore OK`. The `trap` tears the dry-run stack down (`down -v`) on exit.

- [ ] **Step 7: Commit**

```bash
git add pi-migration/dryrun/docker-compose.dryrun.yml pi-migration/06_restore_postgres.sh pi-migration/07_restore_qdrant.sh pi-migration/test_restore.sh
git commit -m "feat(pi-migration): dry-run target stack + postgres/qdrant restore

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 6: Verify — the cutover gate (`08_verify.sh`)

**Files:**
- Create: `pi-migration/08_verify.sh`
- Test: `pi-migration/test_verify.sh`

**Interfaces:**
- Consumes: `lib.sh`; `artifacts/manifest.json`; populated target (`$TGT_PG_CONTAINER`, `$TGT_QDRANT_URL`).
- Produces: a PASS/FAIL table on stdout; **exit 0 only if every check passes**, nonzero otherwise.

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_verify.sh` (tests BOTH directions: green target passes, tampered manifest fails):

```bash
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
trap 'docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" down -v >/dev/null 2>&1 || true' EXIT

# Bring up + populate target (reuse restore path)
[[ -f "$MANIFEST" ]]                      || bash "$HERE/01_freeze_baseline.sh"
[[ -s "$ARTIFACT_ROOT/agentic_pg.dump" ]] || bash "$HERE/03_export_postgres.sh"
[[ -s "$QDRANT_DIR/knowledge_graph.snapshot" ]] || bash "$HERE/04_export_qdrant.sh"
docker compose -f "$HERE/dryrun/docker-compose.dryrun.yml" up -d
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done
bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"

# Positive: real manifest -> must exit 0
bash "$HERE/08_verify.sh" || { echo "FAIL: verify should pass on a faithful restore"; exit 1; }

# Negative: tamper a count -> must exit nonzero
tampered="$ARTIFACT_ROOT/manifest.tampered.json"
jq '.postgres.tables.messages += 1' "$MANIFEST" > "$tampered"
if MANIFEST="$tampered" bash "$HERE/08_verify.sh"; then echo "FAIL: verify should fail on tampered manifest"; exit 1; fi
echo "test_verify OK"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_verify.sh`
Expected: FAIL — `08_verify.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/08_verify.sh`**

```bash
#!/usr/bin/env bash
# Compares the TARGET against artifacts/manifest.json. Exit 0 iff everything matches.
# Override the manifest path via env: MANIFEST=/path/to/x.json bash 08_verify.sh
set -uo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds docker curl jq
[[ -f "$MANIFEST" ]] || die "manifest not found: $MANIFEST"
fail=0
printf '%-6s %-40s %-10s %-10s %s\n' "STORE" "ITEM" "EXPECTED" "ACTUAL" "RESULT"

# --- Postgres: every table count ---
for t in $(jq -r '.postgres.tables | keys[]' "$MANIFEST"); do
  exp=$(jq -r --arg t "$t" '.postgres.tables[$t]' "$MANIFEST")
  act=$(tgt_psql "SELECT COUNT(*) FROM \"$t\";" 2>/dev/null || echo MISSING)
  if [[ "$act" == "$exp" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "PG" "$t" "$exp" "$act" "$res"
done

# --- pgvector version floor (>= 0.8.0) ---
floor="0.8.0"
vec=$(tgt_psql "SELECT extversion FROM pg_extension WHERE extname='vector';" 2>/dev/null || echo none)
if [[ "$vec" != "none" && "$(printf '%s\n%s\n' "$floor" "$vec" | sort -V | head -1)" == "$floor" ]]; then res=OK; else res=FAIL; fail=1; fi
printf '%-6s %-40s %-10s %-10s %s\n' "PG" "pgvector>=${floor}" "$floor" "$vec" "$res"

# --- Qdrant: per-collection points + dim ---
for c in $(jq -r '.qdrant.collections | keys[]' "$MANIFEST"); do
  exp_pts=$(jq -r --arg c "$c" '.qdrant.collections[$c].points' "$MANIFEST")
  exp_dim=$(jq -r --arg c "$c" '.qdrant.collections[$c].dim'    "$MANIFEST")
  info=$(curl -fsS "$TGT_QDRANT_URL/collections/$c" 2>/dev/null || echo '{}')
  act_pts=$(jq -r '.result.points_count // "MISSING"'           <<<"$info")
  act_dim=$(jq -r '.result.config.params.vectors.size // "MISSING"' <<<"$info")
  if [[ "$act_pts" == "$exp_pts" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "QDR" "$c points" "$exp_pts" "$act_pts" "$res"
  if [[ "$act_dim" == "$exp_dim" ]]; then res=OK; else res=FAIL; fail=1; fi
  printf '%-6s %-40s %-10s %-10s %s\n' "QDR" "$c dim" "$exp_dim" "$act_dim" "$res"
done

if [[ "$fail" -eq 0 ]]; then log "VERIFY: ALL GREEN"; else log "VERIFY: MISMATCHES FOUND — DO NOT CUT OVER"; fi
exit "$fail"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `bash pi-migration/test_verify.sh`
Expected: PASS — verify prints an all-`OK` table and exits 0 on the faithful restore; exits nonzero on the tampered manifest; prints `test_verify OK`.

- [ ] **Step 5: Commit**

```bash
git add pi-migration/08_verify.sh pi-migration/test_verify.sh
git commit -m "feat(pi-migration): verify gate — compare target vs manifest, fail on mismatch

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 7: Transfer (`05_transfer.sh`)

**Files:**
- Create: `pi-migration/05_transfer.sh`
- Test: `pi-migration/test_transfer.sh`

**Interfaces:**
- Consumes: `lib.sh`; `artifacts/` (dump, snapshots, manifest, checksums).
- Produces: a faithful copy of `artifacts/` at the destination, checksum-verified. Destination is local (`PI_HOST` empty) or `PI_HOST:PI_ARTIFACT_DIR` (Tailscale).

- [ ] **Step 1: Write the failing test**

Create `pi-migration/test_transfer.sh` (local-destination mode, no Pi needed):

```bash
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_transfer.sh`
Expected: FAIL — `05_transfer.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/05_transfer.sh`**

```bash
#!/usr/bin/env bash
# Copies artifacts/ to the destination and re-verifies checksums there.
# Local mode (PI_HOST empty): rsync to PI_ARTIFACT_DIR on this machine.
# Remote mode: rsync over ssh to PI_HOST:PI_ARTIFACT_DIR (Tailscale hostname).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_cmds rsync
[[ -f "$ARTIFACT_ROOT/checksums.sha256" ]] || die "no checksums.sha256 — run exports first"

if [[ -n "${PI_HOST:-}" ]]; then
  require_cmds ssh
  dest="$PI_HOST:$PI_ARTIFACT_DIR/"
  ssh "$PI_HOST" "mkdir -p '$PI_ARTIFACT_DIR'"
else
  dest="$PI_ARTIFACT_DIR/"
  mkdir -p "$PI_ARTIFACT_DIR"
fi

log "transferring artifacts -> $dest"
rsync -avP "$ARTIFACT_ROOT/" "$dest"

log "verifying checksums at destination"
if [[ -n "${PI_HOST:-}" ]]; then
  ssh "$PI_HOST" "cd '$PI_ARTIFACT_DIR' && (command -v sha256sum >/dev/null 2>&1 && sha256sum -c checksums.sha256 || shasum -a 256 -c checksums.sha256)"
else
  ( cd "$PI_ARTIFACT_DIR" && sha256_check checksums.sha256 )
fi
log "transfer verified."
```

- [ ] **Step 4: Run test to verify it passes**

Run: `bash pi-migration/test_transfer.sh`
Expected: PASS — `rsync` copies artifacts to the temp dir, checksum verification succeeds, prints `test_transfer OK`.

- [ ] **Step 5: Commit**

```bash
git add pi-migration/05_transfer.sh pi-migration/test_transfer.sh
git commit -m "feat(pi-migration): checksum-verified transfer (local or tailscale)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 8: Dry-run orchestrator + runbook (`run_dryrun.sh`, README)

**Files:**
- Create: `pi-migration/run_dryrun.sh`
- Modify: `pi-migration/README.md` (replace the runbook placeholder with the full procedure)

**Interfaces:**
- Consumes: every prior script.
- Produces: one command that proves the whole pipeline green on the Mac; ends with `DRY-RUN GREEN` and exit 0.

- [ ] **Step 1: Write the failing test**

The orchestrator is itself the test. Create the assertion wrapper `pi-migration/test_dryrun.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="$(bash "$HERE/run_dryrun.sh")"
echo "$out"
echo "$out" | grep -q "DRY-RUN GREEN" || { echo "FAIL: pipeline not green"; exit 1; }
echo "test_dryrun OK"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bash pi-migration/test_dryrun.sh`
Expected: FAIL — `run_dryrun.sh: No such file or directory`.

- [ ] **Step 3: Write `pi-migration/run_dryrun.sh`**

```bash
#!/usr/bin/env bash
# End-to-end DRY RUN on the Mac: export from source -> restore into throwaway
# pinned stack -> verify against manifest. Proves the toolkit before any real cutover.
# Does NOT quiesce the live system (read-only export is consistent regardless).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "$HERE/config.env" ]] || cp "$HERE/config.env.example" "$HERE/config.env"
source "$HERE/lib.sh"
require_cmds docker curl jq rsync
compose="$HERE/dryrun/docker-compose.dryrun.yml"
trap 'docker compose -f "$compose" down -v >/dev/null 2>&1 || true' EXIT

log "== 1/6 freeze baseline (read-only) =="; bash "$HERE/01_freeze_baseline.sh"
log "== 2/6 export postgres ==";             bash "$HERE/03_export_postgres.sh"
log "== 3/6 export qdrant ==";               bash "$HERE/04_export_qdrant.sh"
log "== 4/6 bring up throwaway target =="
docker compose -f "$compose" up -d
for i in $(seq 1 30); do docker exec "$TGT_PG_CONTAINER" pg_isready -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target postgres never became ready"; exit 1; }; sleep 2; done
for i in $(seq 1 30); do curl -fsS "$TGT_QDRANT_URL/" >/dev/null 2>&1 && break; [[ $i -eq 30 ]] && { echo "[FATAL] target qdrant never became ready"; exit 1; }; sleep 2; done
log "== 5/6 restore =="
bash "$HERE/06_restore_postgres.sh"
bash "$HERE/07_restore_qdrant.sh"
log "== 6/6 verify =="
if bash "$HERE/08_verify.sh"; then
  echo "DRY-RUN GREEN"
else
  echo "DRY-RUN RED — see mismatches above"; exit 1
fi
```

- [ ] **Step 4: Replace the runbook section in `pi-migration/README.md`**

Replace the `## Runbook` placeholder with:

````markdown
## Runbook

### A. Dry run (all on the Mac) — do this first, repeatedly
```bash
cd pi-migration
cp config.env.example config.env   # defaults already target the dry-run stack
bash run_dryrun.sh                  # must end with: DRY-RUN GREEN
```
This exports from the live source (read-only), restores into a throwaway pinned
stack (ports 5442/7333, tmpfs — wiped on exit), and verifies. The live system is
never modified and never stopped.

### B. Real cutover (Mac → Pi) — only after sub-project #2 (Pi base + storage) is ready

**Preconditions (delivered by #2):** Pi on the tailnet with Docker; WD Red mounted;
empty DB-volume dirs on it; a Pi `docker-compose.yml` using the pinned images with
volumes on the WD Red; same creds/db name (`agent`/`secret`/`agentic`).

**On the Mac:**
```bash
cd pi-migration
# edit config.env: set PI_HOST=<pi-tailscale-host>, PI_ARTIFACT_DIR=/mnt/wdred/agentic/migration_artifacts
bash 01_freeze_baseline.sh
bash 02_quiesce.sh          # stops api + frontend (writers). Postgres/Qdrant stay up.
bash 03_export_postgres.sh
bash 04_export_qdrant.sh
bash 05_transfer.sh         # rsync to the Pi + checksum verify
# NOTE: leave the Mac quiesced until verify passes; the Mac stays as fallback either way.
```

**On the Pi** (in the migrated repo's `pi-migration/`, with `config.env` pointing
`TGT_PG_CONTAINER`/`TGT_QDRANT_URL` at the Pi's containers and
`ARTIFACT_ROOT=/mnt/wdred/agentic/migration_artifacts`):
```bash
bash 06_restore_postgres.sh
bash 07_restore_qdrant.sh
bash 08_verify.sh           # MUST exit 0 / "ALL GREEN" before cutover
```

**Cutover gate:** only when `08_verify.sh` is all-green, point clients/agent at the
Pi. Archive `artifacts/` as the point-in-time cold copy under
`/mnt/wdred/agentic/migration_artifacts/2026-06-28/`.

**Abort at any point:** on the Mac run `bash 99_unquiesce.sh` to bring the live
system fully back up. The source was never modified, so nothing is lost and the
whole procedure can be re-run.
````

- [ ] **Step 5: Run test to verify it passes**

Run: `bash pi-migration/test_dryrun.sh`
Expected: PASS — full pipeline runs, `08_verify.sh` prints an all-`OK` table, output contains `DRY-RUN GREEN`, prints `test_dryrun OK`. (Dry-run stack is torn down by the trap.)

- [ ] **Step 6: Commit**

```bash
git add pi-migration/run_dryrun.sh pi-migration/test_dryrun.sh pi-migration/README.md
git commit -m "feat(pi-migration): dry-run orchestrator + full runbook

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Self-Review

**Spec coverage:**
- Verification baseline → Task 2 (`manifest.json`) + Task 6 (`08_verify.sh`). ✓
- Same-arch note / pinned images → Global Constraints + Task 5 dryrun compose + `config.env`. ✓
- Method: pg_dump -Fc / pg_restore → Tasks 3, 5. ✓
- Method: per-collection Qdrant snapshots / upload-recover → Tasks 4, 5. ✓
- Version pinning (qdrant v1.14.1, pgvector digest) → Global Constraints, Task 5. ✓
- 9-step procedure (freeze/quiesce/export×2/transfer/restore×2/verify/cutover) → Tasks 2,3,4,7,5,6 + runbook Task 8. ✓
- Safety: source read-only, target empty, checksums, repeatable, cold-copy → Global Constraints + scripts + runbook. ✓
- Error handling / rollback → `99_unquiesce.sh` (Task 3) + verify-gate (Task 6) + runbook abort note (Task 8). ✓
- Dry-run / test → Task 5 stack + Task 8 orchestrator. ✓
- Full DB incl. 0-row tables → freeze iterates all `pg_tables`; pg_dump is whole-DB; verify checks every manifest table. ✓
- Preconditions owned by #2 → runbook section B states them. ✓

**Placeholder scan:** No `TBD`/`TODO`/"add error handling". `<pi-tailscale-host>` in the runbook is a user-supplied runtime value, documented as such. ✓

**Type consistency:** helper names (`record_checksum`, `reset_checksums`, `sha256_check`, `src_psql`, `tgt_psql`), globals (`ARTIFACT_ROOT`, `QDRANT_DIR`, `MANIFEST`), and config vars (`SRC_*`, `TGT_*`, `PI_*`, `QDRANT_COLLECTIONS`, `PG_IMAGE`, `QDRANT_IMAGE`) are defined in Task 1 and used identically throughout. Snapshot filenames `<collection>.snapshot` consistent across Tasks 4/5/6. ✓

## Known assumptions / watch-items for execution

- **`jq` required on the Mac** (and the Pi). If absent: `brew install jq`. The scripts fail fast via `require_cmds`.
- **Dry-run uses tmpfs** for the throwaway Postgres (~1.1 GB) and Qdrant (~250 MB) — needs that much free RAM transiently. If RAM-constrained, swap `tmpfs:` for a named volume and `down -v` instead.
- **`pg_restore` exit code is intentionally not the gate** (benign NOTICEs possible); `08_verify.sh` counts are the source of truth.
- **Qdrant `points_count` immediately post-recover** is expected to be exact for snapshot restores; if a future Qdrant version reports it lazily, add a short settle/poll before verify.
