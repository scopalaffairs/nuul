# agentic (nuul)

Personal knowledge base: FastAPI + sync SQLAlchemy backend, Vite vanilla-JS frontend, Postgres/pgvector. Read the code; this file holds only what the code cannot tell you.

## Running it yourself
- `docker-compose up -d` (see README) is the whole setup — a self-contained instance, no external dependency.

## Tests
- Backend: `docker-compose exec api scripts/run_tests.sh [unit|integration|fast|all]`.
  `unit` needs no database; `integration`/`all` run against the `api` container's
  own `DATABASE_URL` (the `docker-compose` dev Postgres) — fine locally, since
  it's your own throwaway dev data.
- Frontend: `npm --prefix frontend test`.

## Maintainer's own deployment (not needed to develop or contribute)
- The maintainer's production instance runs on their own Raspberry Pi over
  SSH, with `scripts/pi-pytest.sh` and a tag-before-deploy convention. None of
  that applies to a local checkout or a fresh `docker-compose up`.

## Architecture traps
- Real shape: `api/routes/*.py` (fat controllers) call `api/apps/*.py` (procedural modules) on a sync engine in `api/models.py`. Clean Architecture was tried and removed; only the media vertical still uses `domain/`.
- Migrations are `api/migrations/*.sql`, applied by hand. `api/alembic/` is vestigial.
- The ORM declares no FKs, but the live DB has `ON DELETE CASCADE` ones. Check `pg_constraint` before writing cascade-delete code.
- Component CSS must be `<link>`ed in `frontend/index.html`. An `@import` chain not ending in a `<link>` never loads.
- Message full-text search uses `to_tsvector('simple', COALESCE(content,''))`. Set `statement_timeout` on any live psql.
- Direction and open decisions: `docs/superpowers/OPEN-FINDINGS.md`, `docs/superpowers/specs/2026-07-28-supermemory-architecture-design.md`.
- Every scheduled job and ingestion path (cron, background tasks, sync clients, keys): `docs/PIPELINES.md`.
