-- api/migrations/005_kb_edge_origin.sql
-- kb_edge.origin: discriminates who created an edge —
--   'auto'      kb_edge_builder.py (Layer 1 semantic/tag/conversation similarity)
--   'suggested' kb_suggestion_service.py, unconfirmed LLM suggestion
--   'manual'    a wikilink the user typed, or a confirmed suggestion
-- Existing rows backfill from suggestion_metadata; everything else is 'auto'.

ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS origin VARCHAR(20) NOT NULL DEFAULT 'auto';

-- Backfill confirmed suggestions as 'manual' (already reviewed by user)
-- Note: This update does NOT guard on origin='auto' so it catches both new rows and rows
-- already backfilled to 'suggested' from prior migration runs.
UPDATE kb_edge
SET origin = 'manual'
WHERE suggestion_metadata->>'llm' = 'suggested'
  AND (suggestion_metadata->>'confirmed')::boolean IS TRUE;

-- Backfill unconfirmed suggestions as 'suggested' (awaiting user review)
UPDATE kb_edge
SET origin = 'suggested'
WHERE suggestion_metadata->>'llm' = 'suggested'
  AND (suggestion_metadata->>'confirmed')::boolean IS NOT TRUE
  AND origin = 'auto';

-- Backlinks are queried as (target_id, origin='manual') — index that access path.
CREATE INDEX IF NOT EXISTS idx_kb_edge_target_origin ON kb_edge(target_id, origin);
