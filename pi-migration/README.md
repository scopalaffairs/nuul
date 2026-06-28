# Pi Migration Toolkit

Migrates the live pgvector + Qdrant data from the Mac to the Pi with zero loss.
See `docs/superpowers/specs/2026-06-28-pi-data-migration-design.md` for the design.

## Setup
1. `cp config.env.example config.env` and edit for your environment.
2. Ensure required commands exist: `docker jq rsync curl` (+ `shasum` or `sha256sum`).

## Runbook
(Filled in Task 8 — dry-run on the Mac, then the real Mac→Pi cutover.)
