# agentic (nuul)

Personal knowledge base: FastAPI + sync SQLAlchemy backend, Vite vanilla-JS frontend, Postgres/pgvector. Read the code; this file holds only what the code cannot tell you.

## Where it runs
- The stack runs on the Pi (`scopallab`), not on this Mac. There is no local Docker daemon. Diagnose containers over ssh.
- The Pi's `api` container mounts the Pi's own checkout, not this one. Deploy = fast-forward on the Pi + frontend image rebuild.
- Before each deploy, tag the Pi `rollback/pre-prNN-YYYYMMDD` and keep the old image as `agentic-frontend:pre-prNN`.
- Check `origin/main` actually contains the commit before deploying (stacked PRs).

## Tests
- Backend tests do not run locally. Use `scripts/pi-pytest.sh <pytest args>` (throwaway DB, one run at a time). A branch with a migration that is not live yet needs it applied to that DB first.
- Frontend: `npm --prefix frontend test`.

## Architecture traps
- Real shape: `api/routes/*.py` (fat controllers) call `api/apps/*.py` (procedural modules) on a sync engine in `api/models.py`. Clean Architecture was tried and removed; only the media vertical still uses `domain/`.
- Migrations are `api/migrations/*.sql`, applied by hand. `api/alembic/` is vestigial.
- The ORM declares no FKs, but the live DB has `ON DELETE CASCADE` ones. Check `pg_constraint` before writing cascade-delete code.
- Component CSS must be `<link>`ed in `frontend/index.html`. An `@import` chain not ending in a `<link>` never loads.
- Message full-text search uses `to_tsvector('simple', COALESCE(content,''))`. Set `statement_timeout` on any live psql.
- Direction and open decisions: `docs/superpowers/OPEN-FINDINGS.md`, `docs/superpowers/specs/2026-07-28-supermemory-architecture-design.md`.
