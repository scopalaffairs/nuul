-- 003_search_indexes.sql
-- Search performance: the two indexes both search legs silently assumed.
--
-- Problem before this migration:
--   * Semantic leg (hybrid_search._semantic_search) ordered by
--     `embedding <=> query` with NO vector index -> exact sequential scan over
--     every embedded message. 1536-dim vectors are >2KB, so Postgres stores
--     them TOASTed (out-of-line, compressed): every single search detoasted
--     and decompressed ~48k vectors. That is the observed ~1 minute per query.
--   * Lexical leg relied on `idx_messages_tsv`, which only ever existed as a
--     code comment — a freshly provisioned DB (e.g. pi-migration) runs the
--     tsvector recomputation as a seq scan (~4s @ 48k rows).
--
-- After: HNSW approximate search (~ms, recall ~99% at this scale) + GIN
-- full-text index. Result quality is effectively unchanged.
--
-- Apply (inside the running postgres container):
--   docker exec -i agentic-postgres psql -U agent -d agentic < api/migrations/003_search_indexes.sql
--
-- Notes:
--   * HNSW build over ~48k x 1536 vectors takes a few minutes and briefly
--     locks writes. Single-user system: acceptable. For zero write-lock use
--     CREATE INDEX CONCURRENTLY instead (must run OUTSIDE a transaction, i.e.
--     via psql directly, not through a migration runner that wraps in BEGIN).
--   * Requires pgvector >= 0.5 (image pgvector/pgvector:pg15 ships far newer).
--     If your pull is ancient and HNSW errors, fallback:
--       CREATE INDEX ... USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Session-scoped build settings (reset automatically when psql exits).
-- Default maintenance_work_mem (64MB) fits only ~9k of the 1536-dim tuples,
-- then the build spills to disk and slows down massively. 512MB keeps the
-- whole graph in memory at this scale; on a low-RAM box use '256MB'.
SET maintenance_work_mem = '512MB';
-- Parallel build workers (pgvector >= 0.6.1); harmless if fewer cores.
SET max_parallel_maintenance_workers = 2;

-- 1) Vector index for the semantic leg (cosine distance operator <=>)
CREATE INDEX IF NOT EXISTS idx_messages_embedding_hnsw
    ON messages
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 2) Full-text GIN index for the lexical leg.
--    Expression MUST match hybrid_search._lexical_search exactly, otherwise
--    the planner cannot use it.
CREATE INDEX IF NOT EXISTS idx_messages_tsv
    ON messages
    USING gin (to_tsvector('simple', COALESCE(content, '')));

-- 3) Fresh statistics so the planner actually picks the new indexes
ANALYZE messages;

-- Verification (run manually):
--   \di+ idx_messages_embedding_hnsw
--   \di+ idx_messages_tsv
--   EXPLAIN ANALYZE SELECT id FROM messages
--     WHERE embedding IS NOT NULL
--     ORDER BY embedding <=> (SELECT embedding FROM messages WHERE embedding IS NOT NULL LIMIT 1)
--     LIMIT 50;
--   -> should show "Index Scan using idx_messages_embedding_hnsw"
