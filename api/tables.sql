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