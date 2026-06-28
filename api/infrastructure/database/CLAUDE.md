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

- `engine.py`, `session.py` — plain synchronous helpers
  (`create_engine`/`sessionmaker`) used for engine/session construction.
  Despite older docstrings implying otherwise, neither file uses an async
  engine.
