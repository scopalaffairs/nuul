# Pi Migration Toolkit

Migrates the live pgvector + Qdrant data from the Mac to the Pi with zero loss.
See `docs/superpowers/specs/2026-06-28-pi-data-migration-design.md` for the design.

## Setup
1. `cp config.env.example config.env` and edit for your environment.
2. Ensure required commands exist: `docker jq rsync curl` (+ `shasum` or `sha256sum`).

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
