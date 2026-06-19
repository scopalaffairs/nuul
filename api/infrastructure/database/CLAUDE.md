# CLAUDE.md - Database Infrastructure

## Database layer (real)

The live database access is a **single synchronous SQLAlchemy engine** defined
in `api/models.py`:
`engine = create_engine(DATABASE_URL, …)`, `SessionLocal = sessionmaker(...)`,
`Base = declarative_base()`. ORM columns use `JSON` (not `JSONB`). There are
**no foreign keys** — relationships are by plain id columns.

There is no async repository layer and no `AsyncSession` in the live path.
An incremental async runway exists at `api/infrastructure/db_async.py`; the
first endpoint migrated to it is `routes/analytics/stats.py`. Treat async as a
migration in progress, endpoint by endpoint — not the default.

asyncpg gotcha (for migrated endpoints): asyncpg does **not** interpolate
`:params` inside SQL string literals the way psycopg2 did — use
`(:n * INTERVAL '1 day')`, never `INTERVAL ':n days'`.

## This directory (`api/infrastructure/database/`)

This directory itself is the **media-vertical exception** referenced in
`api/CLAUDE.md`: `domain/` (entities, value objects, repository interface) is
media-only, and this is its concrete implementation.

- `repositories/media_repository.py` — `SQLMediaRepository`, the real
  repository implementing `domain.repositories.media_repository.MediaRepository`.
  It runs its queries through SQLAlchemy's async session API — this is the one
  legitimate async-repository usage in the codebase, scoped to media, not a
  general pattern to replicate elsewhere.
- `models.py` — SQLAlchemy models for the media tables (`MediaModel`,
  `MediaRenditionModel`, `MediaAliasModel`), separate from the main
  `api/models.py` models.
- `engine.py`, `session.py` — sync helpers (`create_engine`/`sessionmaker`)
  used for engine/session construction in this vertical. Despite older
  docstrings implying otherwise, neither file uses an async engine.

Do not extend this repository-interface pattern to non-media features; see
`api/CLAUDE.md` for why the broader Clean-Architecture layering was removed.
