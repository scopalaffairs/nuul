-- Haupttabellen
CREATE TABLE conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id VARCHAR(255) UNIQUE NOT NULL,
    title TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    metadata JSONB DEFAULT '{}' :: jsonb
);

-- Messages als separate Tabelle (nicht als JSON Array!)
CREATE TABLE messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL,
    -- 'user', 'assistant', 'system'
    content TEXT NOT NULL,
    message_type VARCHAR(100),
    -- 'text', 'classification', 'file_upload'
    created_at TIMESTAMPTZ DEFAULT NOW(),
    metadata JSONB DEFAULT '{}' :: jsonb
);

-- Classifications als separate Tabelle
CREATE TABLE classifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID REFERENCES messages(id) ON DELETE CASCADE,
    intent VARCHAR(255),
    confidence INTEGER,
    summary TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Tags als separate Tabelle (viel einfacher als JSON Arrays!)
CREATE TABLE classification_tags (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    classification_id UUID REFERENCES classifications(id) ON DELETE CASCADE,
    tag VARCHAR(255) NOT NULL
);

-- Indizes für Performance
CREATE INDEX idx_conversations_session_id ON conversations(session_id);

CREATE INDEX idx_messages_conversation_id ON messages(conversation_id);

CREATE INDEX idx_messages_created_at ON messages(created_at);

CREATE INDEX idx_classifications_message_id ON classifications(message_id);