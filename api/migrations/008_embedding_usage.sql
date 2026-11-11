-- Monthly OpenAI embedding spend counter (see infrastructure/external_apis/embedding_budget.py).
-- The application also creates this table lazily (CREATE TABLE IF NOT EXISTS), so
-- applying this file is optional but keeps migrations/ the source of truth.
CREATE TABLE IF NOT EXISTS embedding_usage (
    month      TEXT PRIMARY KEY,                 -- 'YYYY-MM', Europe/Berlin
    cost_usd   DOUBLE PRECISION NOT NULL DEFAULT 0,
    tokens     BIGINT NOT NULL DEFAULT 0,
    calls      BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
