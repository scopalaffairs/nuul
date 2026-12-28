-- 009_own_text_trgm.sql
-- Search inside words ("Zahl" in "Quersummenzahl") over notes and chats.
--
-- Seven of eight messages are synced coding sessions, mostly tool output. A trigram index over
-- everything has to read their large texts to rule them out: "suche" ran into a 15 s timeout on
-- the live database. This partial index leaves them out; search finds them by word start only.
--
-- The condition is on message_type on purpose, not on meta.nuul_sync.kind: a column named in a
-- partial index blocks HOT updates, and the sync rewrites meta all the time.
--
-- The WHERE clause MUST match OWN_TEXT in apps/hybrid_search.py, otherwise the planner cannot use
-- the index (tests/test_note_search.py checks that). Search works without it, only slower.
--
-- Apply OUTSIDE a transaction (CONCURRENTLY does not block writes):
--   docker exec -i agentic-postgres psql -U agent -d agentic < api/migrations/009_own_text_trgm.sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_messages_own_text_trgm
    ON messages
    USING gin (content gin_trgm_ops)
    WHERE left(COALESCE(message_type, ''), 9) <> 'nuul_sync';

ANALYZE messages;
