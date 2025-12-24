-- Phase 1 Database Migration: Embedding Cache & Layer 2 Deep Analysis
-- Run this script to add new tables and columns for cost optimization and knowledge linking

-- ============================================================================
-- 1. EMBEDDING CACHE TABLE (Cost Optimization)
-- ============================================================================

CREATE TABLE IF NOT EXISTS embedding_cache (
    content_hash VARCHAR(64) PRIMARY KEY,
    content TEXT NOT NULL,
    embedding vector(1536) NOT NULL,

    -- Cache management
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    last_accessed_at TIMESTAMP NOT NULL DEFAULT NOW(),
    hit_count INTEGER NOT NULL DEFAULT 0,
    ttl_hours INTEGER NOT NULL DEFAULT 24,

    -- Metadata
    model_used VARCHAR(50) DEFAULT 'text-embedding-3-small',
    tokens_used INTEGER
);

-- Indexes for efficient queries
CREATE INDEX IF NOT EXISTS idx_embedding_cache_created_at ON embedding_cache(created_at);
CREATE INDEX IF NOT EXISTS idx_embedding_cache_last_accessed ON embedding_cache(last_accessed_at);

COMMENT ON TABLE embedding_cache IS 'Cache for OpenAI embeddings to reduce API costs (40-60% savings)';
COMMENT ON COLUMN embedding_cache.content_hash IS 'SHA256 hash of content for deduplication';
COMMENT ON COLUMN embedding_cache.hit_count IS 'Number of cache hits for this entry';

-- ============================================================================
-- 2. KB EDGE EXTENSIONS (Layer 2 Deep Analysis)
-- ============================================================================

-- Add new columns to kb_edge table for deep LLM analysis
DO $$
BEGIN
    -- Layer 2: Deep LLM analysis weight
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kb_edge' AND column_name = 'deep_analysis_weight'
    ) THEN
        ALTER TABLE kb_edge ADD COLUMN deep_analysis_weight FLOAT DEFAULT 0;
    END IF;

    -- Connection type (aspiration_to_action, wound_to_recovery, etc.)
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kb_edge' AND column_name = 'connection_type'
    ) THEN
        ALTER TABLE kb_edge ADD COLUMN connection_type VARCHAR(100);
    END IF;

    -- Relationship axis (e.g., ["dream", "project"], ["trauma", "healing"])
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kb_edge' AND column_name = 'relationship_axis'
    ) THEN
        ALTER TABLE kb_edge ADD COLUMN relationship_axis VARCHAR(255)[];
    END IF;

    -- Deep explanation (why this connection exists beyond vectors)
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kb_edge' AND column_name = 'deep_explanation'
    ) THEN
        ALTER TABLE kb_edge ADD COLUMN deep_explanation TEXT;
    END IF;
END $$;

-- Add index for connection type filtering
CREATE INDEX IF NOT EXISTS idx_kb_edge_connection_type ON kb_edge(connection_type);

COMMENT ON COLUMN kb_edge.deep_analysis_weight IS 'LLM-discovered connection strength boost (Layer 2)';
COMMENT ON COLUMN kb_edge.connection_type IS 'Type of deep connection (aspiration_to_action, wound_to_recovery, etc.)';
COMMENT ON COLUMN kb_edge.relationship_axis IS 'Relationship axis array (e.g., ["dream", "project"])';
COMMENT ON COLUMN kb_edge.deep_explanation IS 'LLM explanation of deep connection';

-- ============================================================================
-- 3. VERIFICATION QUERIES
-- ============================================================================

-- Verify embedding_cache table
SELECT
    'embedding_cache table' as table_name,
    COUNT(*) as column_count
FROM information_schema.columns
WHERE table_name = 'embedding_cache';

-- Verify kb_edge extensions
SELECT
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_name = 'kb_edge'
    AND column_name IN ('deep_analysis_weight', 'connection_type', 'relationship_axis', 'deep_explanation')
ORDER BY column_name;

-- ============================================================================
-- MIGRATION COMPLETE
-- ============================================================================

SELECT
    '✅ Phase 1 Migration Complete!' as status,
    NOW() as migrated_at;
