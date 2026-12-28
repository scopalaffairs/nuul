-- Database Cleanup Script
-- Drops empty/unused tables to reduce clutter
--
-- Tables to drop (verified empty):
-- - media_access_log (0 rows)
-- - media_embeddings (0 rows)
-- - media_processing_queue (0 rows)
-- - insights (0 rows)
--
-- NOTE: media, media_aliases, and media_renditions have data and will NOT be dropped

-- Drop empty media-related tables
DROP TABLE IF EXISTS media_access_log CASCADE;
DROP TABLE IF EXISTS media_embeddings CASCADE;
DROP TABLE IF EXISTS media_processing_queue CASCADE;

-- Drop empty insights table (replaced by insights_cache)
DROP TABLE IF EXISTS insights CASCADE;

-- Summary
SELECT 'Cleanup complete - dropped 4 empty tables' AS status;
