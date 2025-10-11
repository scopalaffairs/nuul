-- kb_suggestion_cache: LLM suggestion caching with SHA256 keys
-- Purpose: Minimize LLM costs by caching suggestion responses
-- Design: Idempotent, 24h rate limit, force override support

CREATE TABLE IF NOT EXISTS kb_suggestion_cache (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Message that suggestions are for
    message_id UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,

    -- SHA256 hash of input (neighbors + tags + prompt version)
    input_hash VARCHAR(64) NOT NULL UNIQUE,

    -- LLM response (array of suggested connections)
    suggestions JSONB NOT NULL DEFAULT '[]',

    -- Metadata
    prompt_version VARCHAR(20) DEFAULT 'v1',
    model_used VARCHAR(50),
    tokens_used INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    -- Rate limiting
    last_suggested_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for cache lookups
CREATE INDEX IF NOT EXISTS idx_kb_suggestion_cache_message ON kb_suggestion_cache(message_id);
CREATE INDEX IF NOT EXISTS idx_kb_suggestion_cache_hash ON kb_suggestion_cache(input_hash);
CREATE INDEX IF NOT EXISTS idx_kb_suggestion_cache_last_suggested ON kb_suggestion_cache(last_suggested_at);

-- Extend kb_edge with suggestion metadata
ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS suggestion_metadata JSONB DEFAULT '{}';

-- View for suggested (unconfirmed) edges
CREATE OR REPLACE VIEW kb_edge_suggested AS
SELECT
    e.*,
    (e.suggestion_metadata->>'llm') = 'suggested' as is_suggested,
    (e.suggestion_metadata->>'confirmed')::boolean as is_confirmed,
    (e.suggestion_metadata->>'dismissed')::boolean as is_dismissed
FROM kb_edge e
WHERE e.suggestion_metadata->>'llm' = 'suggested'
    AND (e.suggestion_metadata->>'confirmed' IS NULL OR (e.suggestion_metadata->>'confirmed')::boolean = false)
    AND (e.suggestion_metadata->>'dismissed' IS NULL OR (e.suggestion_metadata->>'dismissed')::boolean = false);

-- View for confirmed edges
CREATE OR REPLACE VIEW kb_edge_confirmed AS
SELECT
    e.*
FROM kb_edge e
WHERE e.suggestion_metadata->>'confirmed' = 'true';

-- Function to check if suggestion is allowed (24h rate limit)
CREATE OR REPLACE FUNCTION can_suggest_for_message(
    p_message_id UUID,
    p_force BOOLEAN DEFAULT false
)
RETURNS BOOLEAN AS $$
DECLARE
    v_last_suggested TIMESTAMP WITH TIME ZONE;
BEGIN
    IF p_force THEN
        RETURN true;
    END IF;

    SELECT last_suggested_at INTO v_last_suggested
    FROM kb_suggestion_cache
    WHERE message_id = p_message_id
    ORDER BY last_suggested_at DESC
    LIMIT 1;

    -- Allow if never suggested or >24h ago
    IF v_last_suggested IS NULL OR v_last_suggested < NOW() - INTERVAL '24 hours' THEN
        RETURN true;
    END IF;

    RETURN false;
END;
$$ LANGUAGE plpgsql;

-- Function to clean old suggestions (optional maintenance)
CREATE OR REPLACE FUNCTION cleanup_old_suggestion_cache(
    p_days_old INTEGER DEFAULT 30
)
RETURNS INTEGER AS $$
DECLARE
    v_deleted_count INTEGER;
BEGIN
    WITH deleted AS (
        DELETE FROM kb_suggestion_cache
        WHERE created_at < NOW() - (p_days_old || ' days')::INTERVAL
        RETURNING *
    )
    SELECT COUNT(*) INTO v_deleted_count FROM deleted;

    RETURN v_deleted_count;
END;
$$ LANGUAGE plpgsql;

COMMENT ON TABLE kb_suggestion_cache IS 'LLM suggestion cache with SHA256 deduplication';
COMMENT ON COLUMN kb_suggestion_cache.input_hash IS 'SHA256 hash of (neighbors + tags + prompt_version)';
COMMENT ON COLUMN kb_suggestion_cache.suggestions IS 'Array of {target_id, reason, confidence} objects';
COMMENT ON COLUMN kb_edge.suggestion_metadata IS 'Metadata for LLM-suggested edges: {llm, confirmed, dismissed, suggested_at}';
COMMENT ON FUNCTION can_suggest_for_message IS 'Check if message can get new suggestions (24h rate limit unless force=true)';
