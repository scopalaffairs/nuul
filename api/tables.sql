-- Database initialization script
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Haupttabellen
CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id VARCHAR(255) UNIQUE NOT NULL,
    title TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    meta JSONB DEFAULT '{}' :: jsonb
);

-- Messages als separate Tabelle (nicht als JSON Array!)
CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL,
    -- 'user', 'assistant', 'system'
    content TEXT NOT NULL,
    message_type VARCHAR(100),
    -- 'text', 'classification', 'file_upload'
    created_at TIMESTAMPTZ DEFAULT NOW(),
    meta JSONB DEFAULT '{}' :: jsonb
);

-- Classifications als separate Tabelle
CREATE TABLE IF NOT EXISTS classifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID REFERENCES messages(id) ON DELETE CASCADE,
    intent VARCHAR(255),
    confidence INTEGER,
    summary TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Tags als separate Tabelle (viel einfacher als JSON Arrays!)
CREATE TABLE IF NOT EXISTS classification_tags (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    classification_id UUID REFERENCES classifications(id) ON DELETE CASCADE,
    tag VARCHAR(255) NOT NULL
);

-- Indizes für Performance
CREATE INDEX IF NOT EXISTS idx_conversations_session_id ON conversations(session_id);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);

CREATE INDEX IF NOT EXISTS idx_messages_created_at ON messages(created_at);

CREATE INDEX IF NOT EXISTS idx_classifications_message_id ON classifications(message_id);

CREATE INDEX IF NOT EXISTS idx_classification_tags_classification_id ON classification_tags(classification_id);

-- Stable Work identities and immutable composition snapshots.
CREATE TABLE IF NOT EXISTS works (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    current_revision_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE TABLE IF NOT EXISTS work_revisions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    work_id UUID NOT NULL REFERENCES works(id),
    parent_revision_id UUID NULL REFERENCES work_revisions(id),
    title TEXT NOT NULL,
    work_type VARCHAR(32) NOT NULL CHECK (work_type IN ('research', 'essay', 'book', 'film')),
    status VARCHAR(32) NOT NULL CHECK (status IN ('active', 'paused', 'complete')),
    content_hash VARCHAR(64) NOT NULL,
    change_kind VARCHAR(32) NOT NULL CHECK (change_kind IN ('initial', 'structure', 'metadata', 'restore')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_work_revisions_work_content_hash UNIQUE (work_id, content_hash)
);

CREATE TABLE IF NOT EXISTS work_revision_nodes (
    revision_id UUID NOT NULL REFERENCES work_revisions(id),
    node_id UUID NOT NULL,
    parent_node_id UUID NULL,
    note_id UUID NULL,
    position INTEGER NOT NULL,
    kind VARCHAR(32) NOT NULL CHECK (kind IN ('section', 'chapter', 'scene', 'sequence', 'material', 'frontmatter')),
    title_override TEXT NULL,
    synopsis TEXT NULL,
    node_status VARCHAR(32) NOT NULL DEFAULT 'idea' CHECK (node_status IN ('idea', 'draft', 'revision', 'done')),
    target_words INTEGER NULL,
    include_in_compile BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSON NOT NULL DEFAULT '{}'::json,
    PRIMARY KEY (revision_id, node_id)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_work_revisions_work_content_hash') THEN
        ALTER TABLE work_revisions
            ADD CONSTRAINT uq_work_revisions_work_content_hash UNIQUE (work_id, content_hash);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_works_current_revision') THEN
        ALTER TABLE works
            ADD CONSTRAINT fk_works_current_revision
            FOREIGN KEY (current_revision_id) REFERENCES work_revisions(id)
            DEFERRABLE INITIALLY DEFERRED;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_work_revisions_work_id ON work_revisions(work_id);
CREATE INDEX IF NOT EXISTS idx_work_revision_nodes_note_id ON work_revision_nodes(note_id);
