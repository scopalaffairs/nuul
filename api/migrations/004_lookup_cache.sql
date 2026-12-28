-- 004_lookup_cache.sql
-- Cache for the inline word-lookup feature (editor "Nachschlagen").
-- Every term hits external sources + LLM exactly once, afterwards the card
-- renders instantly from here (also powers hover-on-highlight).
--
-- Apply:
--   docker exec -i agentic-postgres psql -U agent -d agentic < api/migrations/004_lookup_cache.sql

CREATE TABLE IF NOT EXISTS lookup_cache (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    term TEXT NOT NULL,                       -- original selection
    term_norm TEXT NOT NULL UNIQUE,           -- lowercased/trimmed dedupe key
    summary_md TEXT NOT NULL,                 -- LLM condensate (markdown)
    sources JSONB NOT NULL DEFAULT '[]',      -- [{title, url, kind}]
    source_kind TEXT NOT NULL DEFAULT 'dictionary',  -- dictionary | web | llm_only
    model_used TEXT,
    kb_message_id UUID,                       -- set once saved to the KB
    hit_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_accessed_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
