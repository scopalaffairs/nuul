-- Stable Work identities and immutable composition snapshots.
-- The current-revision FK is deferred so a Work and its first revision can be
-- inserted atomically despite their intentional reference cycle.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS works (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    current_revision_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE TABLE IF NOT EXISTS work_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    work_id UUID NOT NULL,
    parent_revision_id UUID NULL,
    title TEXT NOT NULL,
    work_type VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    change_kind VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_work_revisions_work_content_hash UNIQUE (work_id, content_hash),
    CONSTRAINT ck_work_revisions_work_type
        CHECK (work_type IN ('research', 'essay', 'book', 'film')),
    CONSTRAINT ck_work_revisions_status
        CHECK (status IN ('active', 'paused', 'complete')),
    CONSTRAINT ck_work_revisions_change_kind
        CHECK (change_kind IN ('initial', 'structure', 'metadata', 'restore'))
);

CREATE TABLE IF NOT EXISTS work_revision_nodes (
    revision_id UUID NOT NULL,
    node_id UUID NOT NULL,
    parent_node_id UUID NULL,
    note_id UUID NULL,
    position INTEGER NOT NULL,
    kind VARCHAR(32) NOT NULL,
    title_override TEXT NULL,
    synopsis TEXT NULL,
    node_status VARCHAR(32) NOT NULL DEFAULT 'idea',
    target_words INTEGER NULL,
    include_in_compile BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSON NOT NULL DEFAULT '{}'::json,
    PRIMARY KEY (revision_id, node_id),
    CONSTRAINT ck_work_revision_nodes_kind
        CHECK (kind IN ('section', 'chapter', 'scene', 'sequence', 'material', 'frontmatter')),
    CONSTRAINT ck_work_revision_nodes_status
        CHECK (node_status IN ('idea', 'draft', 'revision', 'done'))
);

CREATE INDEX IF NOT EXISTS idx_work_revisions_work_id
    ON work_revisions(work_id);
CREATE INDEX IF NOT EXISTS idx_work_revision_nodes_note_id
    ON work_revision_nodes(note_id);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_work_revisions_work_content_hash') THEN
        ALTER TABLE work_revisions
            ADD CONSTRAINT uq_work_revisions_work_content_hash UNIQUE (work_id, content_hash);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_work_revisions_work') THEN
        ALTER TABLE work_revisions
            ADD CONSTRAINT fk_work_revisions_work
            FOREIGN KEY (work_id) REFERENCES works(id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_work_revisions_parent') THEN
        ALTER TABLE work_revisions
            ADD CONSTRAINT fk_work_revisions_parent
            FOREIGN KEY (parent_revision_id) REFERENCES work_revisions(id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_work_revision_nodes_revision') THEN
        ALTER TABLE work_revision_nodes
            ADD CONSTRAINT fk_work_revision_nodes_revision
            FOREIGN KEY (revision_id) REFERENCES work_revisions(id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_works_current_revision') THEN
        ALTER TABLE works
            ADD CONSTRAINT fk_works_current_revision
            FOREIGN KEY (current_revision_id) REFERENCES work_revisions(id)
            DEFERRABLE INITIALLY DEFERRED;
    END IF;
END $$;
