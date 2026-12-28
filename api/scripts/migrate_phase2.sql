-- Phase 2 Database Migration: Deep Analysis Column
-- Run this script to add deep_analyzed_at column to messages table

-- ============================================================================
-- 1. ADD DEEP_ANALYZED_AT COLUMN TO MESSAGES
-- ============================================================================

DO $$
BEGIN
    -- Add deep_analyzed_at column if it doesn't exist
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'messages' AND column_name = 'deep_analyzed_at'
    ) THEN
        ALTER TABLE messages ADD COLUMN deep_analyzed_at TIMESTAMP;
        COMMENT ON COLUMN messages.deep_analyzed_at IS 'Timestamp when Layer 2 deep analysis was performed';
    END IF;
END $$;

-- Create index for efficient queries
CREATE INDEX IF NOT EXISTS idx_messages_deep_analyzed_at ON messages(deep_analyzed_at);

-- ============================================================================
-- 2. VERIFICATION
-- ============================================================================

-- Verify column exists
SELECT
    'messages.deep_analyzed_at column' as check_name,
    CASE
        WHEN EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'messages' AND column_name = 'deep_analyzed_at'
        )
        THEN '✅ EXISTS'
        ELSE '❌ MISSING'
    END as status;

-- ============================================================================
-- MIGRATION COMPLETE
-- ============================================================================

SELECT
    '✅ Phase 2 Migration Complete!' as status,
    NOW() as migrated_at;
