-- kb_edge: Knowledge Base Edge Table for Incremental Relationship Storage
-- Purpose: Store pre-computed top-K relationships between items (messages) for fast graph queries
-- Design: Incremental updates, deterministic weights, cached for performance

CREATE TABLE IF NOT EXISTS kb_edge (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Source and target messages
    source_id UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    target_id UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,

    -- Blended weight: w = 0.7*semantic + 0.2*shared_tag + 0.1*same_conversation
    weight FLOAT NOT NULL CHECK (weight >= 0 AND weight <= 1),

    -- Individual weight components for analysis/debugging
    semantic_weight FLOAT NOT NULL DEFAULT 0,
    shared_tag_weight FLOAT NOT NULL DEFAULT 0,
    conversation_weight FLOAT NOT NULL DEFAULT 0,

    -- Reasons for connection (array of strings)
    reasons TEXT[] DEFAULT '{}',

    -- Metadata
    computed_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    -- Unique constraint: one edge per direction (directional graph)
    UNIQUE(source_id, target_id)
);

-- Indexes for fast queries
CREATE INDEX IF NOT EXISTS idx_kb_edge_source ON kb_edge(source_id);
CREATE INDEX IF NOT EXISTS idx_kb_edge_target ON kb_edge(target_id);
CREATE INDEX IF NOT EXISTS idx_kb_edge_weight ON kb_edge(weight DESC);
CREATE INDEX IF NOT EXISTS idx_kb_edge_source_weight ON kb_edge(source_id, weight DESC);

-- Composite index for top-K queries
CREATE INDEX IF NOT EXISTS idx_kb_edge_source_weight_target ON kb_edge(source_id, weight DESC, target_id);

-- Track last update per message for incremental processing
CREATE TABLE IF NOT EXISTS kb_edge_update_log (
    message_id UUID PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    last_computed TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    edge_count INTEGER DEFAULT 0,
    computation_time_ms INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_kb_edge_update_log_last_computed ON kb_edge_update_log(last_computed);

-- View for bi-directional edge queries (union of both directions)
CREATE OR REPLACE VIEW kb_edge_bidirectional AS
SELECT
    id,
    source_id,
    target_id,
    weight,
    semantic_weight,
    shared_tag_weight,
    conversation_weight,
    reasons,
    computed_at,
    updated_at
FROM kb_edge
UNION ALL
SELECT
    id,
    target_id as source_id,
    source_id as target_id,
    weight,
    semantic_weight,
    shared_tag_weight,
    conversation_weight,
    reasons,
    computed_at,
    updated_at
FROM kb_edge;

-- Function to update updated_at on edge updates
CREATE OR REPLACE FUNCTION update_kb_edge_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER kb_edge_update_timestamp
    BEFORE UPDATE ON kb_edge
    FOR EACH ROW
    EXECUTE FUNCTION update_kb_edge_timestamp();

-- Utility function to get top-K neighbors for a message
CREATE OR REPLACE FUNCTION get_top_k_neighbors(
    p_message_id UUID,
    p_k INTEGER DEFAULT 12,
    p_min_weight FLOAT DEFAULT 0.1
)
RETURNS TABLE (
    target_id UUID,
    weight FLOAT,
    reasons TEXT[]
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        e.target_id,
        e.weight,
        e.reasons
    FROM kb_edge e
    WHERE e.source_id = p_message_id
        AND e.weight >= p_min_weight
    ORDER BY e.weight DESC
    LIMIT p_k;
END;
$$ LANGUAGE plpgsql;

COMMENT ON TABLE kb_edge IS 'Pre-computed knowledge graph edges for fast relationship queries';
COMMENT ON TABLE kb_edge_update_log IS 'Tracks when each message last had its edges computed';
COMMENT ON COLUMN kb_edge.weight IS 'Blended weight: 0.7*semantic + 0.2*shared_tag + 0.1*same_conversation';
COMMENT ON COLUMN kb_edge.reasons IS 'Array of human-readable connection reasons';
COMMENT ON FUNCTION get_top_k_neighbors IS 'Fast retrieval of top-K related messages for a given message';
