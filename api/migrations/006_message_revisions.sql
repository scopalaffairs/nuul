-- Stable note IDs with immutable full-content revisions.
-- `messages.content` remains a compatibility projection during the staged
-- migration; `message_revisions` is the authoritative content history.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS message_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    parent_revision_id UUID REFERENCES message_revisions(id) ON DELETE RESTRICT,
    content TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    edit_session_id VARCHAR(255),
    save_kind VARCHAR(20) NOT NULL DEFAULT 'autosave'
        CHECK (save_kind IN ('initial', 'autosave', 'checkpoint', 'restore')),
    restored_from_revision_id UUID REFERENCES message_revisions(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_message_revisions_message_created
    ON message_revisions(message_id, created_at DESC);

ALTER TABLE messages ADD COLUMN IF NOT EXISTS current_revision_id UUID;

INSERT INTO message_revisions (
    message_id,
    content,
    content_hash,
    created_at,
    save_kind
)
SELECT
    m.id,
    replace(replace(m.content, E'\r\n', E'\n'), E'\r', E'\n'),
    encode(
        digest(
            convert_to(replace(replace(m.content, E'\r\n', E'\n'), E'\r', E'\n'), 'UTF8'),
            'sha256'
        ),
        'hex'
    ),
    COALESCE(m.created_at, NOW()),
    'initial'
FROM messages m
WHERE m.current_revision_id IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM message_revisions r WHERE r.message_id = m.id
  );

UPDATE messages m
SET current_revision_id = r.id
FROM message_revisions r
WHERE m.current_revision_id IS NULL
  AND r.message_id = m.id
  AND r.parent_revision_id IS NULL;

-- The two rows are inserted in stable-note-then-revision order. Deferring this
-- check until commit keeps current_revision_id non-null without weakening the
-- revision's own message_id foreign key.
ALTER TABLE messages
    DROP CONSTRAINT IF EXISTS fk_messages_current_revision;
ALTER TABLE messages
    ADD CONSTRAINT fk_messages_current_revision
    FOREIGN KEY (current_revision_id)
    REFERENCES message_revisions(id)
    DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE messages ALTER COLUMN current_revision_id SET NOT NULL;

-- All historical producers must obey the invariant, not only the HTTP route:
-- bulk imports, chat and direct SQL ingestion also insert messages. A BEFORE
-- trigger reserves the revision id and an AFTER trigger writes its snapshot;
-- the deferrable FK validates the cycle at commit.
CREATE OR REPLACE FUNCTION prepare_initial_message_revision()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.current_revision_id IS NULL THEN
        NEW.current_revision_id := gen_random_uuid();
    END IF;
    NEW.content := replace(replace(NEW.content, E'\r\n', E'\n'), E'\r', E'\n');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION insert_initial_message_revision()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO message_revisions (
        id, message_id, content, content_hash, created_at, save_kind
    ) VALUES (
        NEW.current_revision_id,
        NEW.id,
        NEW.content,
        encode(digest(convert_to(NEW.content, 'UTF8'), 'sha256'), 'hex'),
        COALESCE(NEW.created_at, NOW()),
        'initial'
    ) ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prepare_initial_message_revision ON messages;
CREATE TRIGGER trg_prepare_initial_message_revision
    BEFORE INSERT ON messages
    FOR EACH ROW EXECUTE FUNCTION prepare_initial_message_revision();

DROP TRIGGER IF EXISTS trg_insert_initial_message_revision ON messages;
CREATE TRIGGER trg_insert_initial_message_revision
    AFTER INSERT ON messages
    FOR EACH ROW EXECUTE FUNCTION insert_initial_message_revision();

-- Snapshot-bound derived data. The columns on messages/kb_edge remain the
-- current materialized projection used by existing graph queries; these IDs
-- say exactly which immutable content those values were computed from.
ALTER TABLE message_revisions ADD COLUMN IF NOT EXISTS embedding vector(1536);
ALTER TABLE message_revisions ADD COLUMN IF NOT EXISTS embedded_at TIMESTAMPTZ;
ALTER TABLE message_revisions ADD COLUMN IF NOT EXISTS deep_analyzed_at TIMESTAMPTZ;

UPDATE message_revisions r
SET embedding = m.embedding,
    embedded_at = m.embedded_at,
    deep_analyzed_at = m.deep_analyzed_at
FROM messages m
WHERE m.current_revision_id = r.id
  AND r.embedding IS NULL;

ALTER TABLE classifications ADD COLUMN IF NOT EXISTS revision_id UUID;
UPDATE classifications c
SET revision_id = m.current_revision_id
FROM messages m
WHERE c.message_id = m.id AND c.revision_id IS NULL;

ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS source_revision_id UUID;
ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS target_revision_id UUID;
UPDATE kb_edge e
SET source_revision_id = source.current_revision_id,
    target_revision_id = target.current_revision_id
FROM messages source, messages target
WHERE e.source_id = source.id
  AND e.target_id = target.id
  AND (e.source_revision_id IS NULL OR e.target_revision_id IS NULL);

ALTER TABLE kb_edge_update_log ADD COLUMN IF NOT EXISTS revision_id UUID;
UPDATE kb_edge_update_log log
SET revision_id = m.current_revision_id
FROM messages m
WHERE log.message_id = m.id AND log.revision_id IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_classifications_revision') THEN
        ALTER TABLE classifications ADD CONSTRAINT fk_classifications_revision
            FOREIGN KEY (revision_id) REFERENCES message_revisions(id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_kb_edge_source_revision') THEN
        ALTER TABLE kb_edge ADD CONSTRAINT fk_kb_edge_source_revision
            FOREIGN KEY (source_revision_id) REFERENCES message_revisions(id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_kb_edge_target_revision') THEN
        ALTER TABLE kb_edge ADD CONSTRAINT fk_kb_edge_target_revision
            FOREIGN KEY (target_revision_id) REFERENCES message_revisions(id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_kb_edge_log_revision') THEN
        ALTER TABLE kb_edge_update_log ADD CONSTRAINT fk_kb_edge_log_revision
            FOREIGN KEY (revision_id) REFERENCES message_revisions(id) ON DELETE CASCADE;
    END IF;
END $$;

ALTER TABLE classifications ALTER COLUMN revision_id SET NOT NULL;
ALTER TABLE kb_edge ALTER COLUMN source_revision_id SET NOT NULL;
ALTER TABLE kb_edge ALTER COLUMN target_revision_id SET NOT NULL;
ALTER TABLE kb_edge_update_log ALTER COLUMN revision_id SET NOT NULL;

CREATE OR REPLACE FUNCTION bind_classification_revision()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.revision_id IS NULL THEN
        SELECT current_revision_id INTO NEW.revision_id
        FROM messages WHERE id = NEW.message_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bind_classification_revision ON classifications;
CREATE TRIGGER trg_bind_classification_revision
    BEFORE INSERT ON classifications
    FOR EACH ROW EXECUTE FUNCTION bind_classification_revision();

CREATE OR REPLACE FUNCTION bind_kb_edge_revisions()
RETURNS TRIGGER AS $$
BEGIN
    SELECT current_revision_id INTO NEW.source_revision_id
    FROM messages WHERE id = NEW.source_id;
    SELECT current_revision_id INTO NEW.target_revision_id
    FROM messages WHERE id = NEW.target_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bind_kb_edge_revisions ON kb_edge;
CREATE TRIGGER trg_bind_kb_edge_revisions
    BEFORE INSERT OR UPDATE ON kb_edge
    FOR EACH ROW EXECUTE FUNCTION bind_kb_edge_revisions();

CREATE OR REPLACE FUNCTION bind_kb_edge_log_revision()
RETURNS TRIGGER AS $$
BEGIN
    SELECT current_revision_id INTO NEW.revision_id
    FROM messages WHERE id = NEW.message_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bind_kb_edge_log_revision ON kb_edge_update_log;
CREATE TRIGGER trg_bind_kb_edge_log_revision
    BEFORE INSERT OR UPDATE ON kb_edge_update_log
    FOR EACH ROW EXECUTE FUNCTION bind_kb_edge_log_revision();

COMMIT;
