-- Interpretations that pin the note revisions they stand on, deep-analysis
-- revision stamps on kb_edge, and an INSERT-only kb_edge revision trigger.
--
-- Applied by an operator, like 006 and 007. Idempotent: a second run changes
-- nothing. Dry-run it on a throwaway database first.
--
-- What this does to existing rows: nothing is converted or backfilled.
--   * interpretations and interpretation_evidence start empty.
--   * kb_edge.deep_source_revision_id / deep_target_revision_id start NULL,
--     which readers report as needs_review = null (unknown).
--   * kb_edge.source_revision_id / target_revision_id keep their values. 006's
--     trigger restamped them on every UPDATE, so an old row may name a newer
--     revision than the text it was computed from. That is not corrected here;
--     a row becomes exact the next time the edge builder rewrites it.
--   * 006 is not edited. This file replaces bind_kb_edge_revisions() and its
--     trigger only.
--
-- An evidence row is never re-pointed. A trigger refuses any UPDATE that
-- changes which note, revision or stance a row names. The one exception is the
-- revision reference being cleared when its note is deleted.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS interpretations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kind VARCHAR(16) NOT NULL
        CONSTRAINT ck_interpretations_kind
        CHECK (kind IN ('claim', 'interpretation', 'decision', 'proposal')),
    statement TEXT NOT NULL
        CONSTRAINT ck_interpretations_statement CHECK (length(btrim(statement)) > 0),
    author VARCHAR(16) NOT NULL
        CONSTRAINT ck_interpretations_author CHECK (author IN ('user', 'assistant')),
    replaces_id UUID NULL REFERENCES interpretations(id) ON DELETE SET NULL,
    promoted_from_canvas_id UUID NULL,
    promoted_from_connection_id VARCHAR(64) NULL,
    promoted_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL,
    CONSTRAINT ck_interpretations_decision_is_users
        CHECK (kind <> 'decision' OR author = 'user')
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_interpretations_replaces
    ON interpretations(replaces_id) WHERE replaces_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_interpretations_promoted_from
    ON interpretations(promoted_from_canvas_id, promoted_from_connection_id)
    WHERE promoted_from_canvas_id IS NOT NULL AND promoted_from_connection_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS interpretation_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    interpretation_id UUID NOT NULL REFERENCES interpretations(id) ON DELETE CASCADE,
    message_id UUID NOT NULL,
    revision_id UUID NULL REFERENCES message_revisions(id) ON DELETE SET NULL,
    stance VARCHAR(12) NOT NULL
        CONSTRAINT ck_interpretation_evidence_stance
        CHECK (stance IN ('supports', 'contradicts')),
    added_at TIMESTAMP NOT NULL,
    retired_at TIMESTAMP NULL,
    retire_reason VARCHAR(24) NULL
        CONSTRAINT ck_interpretation_evidence_reason
        CHECK (retire_reason IN ('no_longer_supports', 'repinned')),
    CONSTRAINT ck_interpretation_evidence_retired_pair
        CHECK ((retired_at IS NULL) = (retire_reason IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_interpretation_evidence_interpretation
    ON interpretation_evidence(interpretation_id);
CREATE INDEX IF NOT EXISTS idx_interpretation_evidence_message
    ON interpretation_evidence(message_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_interpretation_evidence_live
    ON interpretation_evidence(interpretation_id, message_id)
    WHERE retired_at IS NULL;

CREATE OR REPLACE FUNCTION refuse_interpretation_evidence_repoint()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.interpretation_id IS DISTINCT FROM OLD.interpretation_id
       OR NEW.message_id IS DISTINCT FROM OLD.message_id
       OR NEW.stance IS DISTINCT FROM OLD.stance
       OR NEW.added_at IS DISTINCT FROM OLD.added_at
       OR (NEW.revision_id IS DISTINCT FROM OLD.revision_id AND NEW.revision_id IS NOT NULL) THEN
        RAISE EXCEPTION 'interpretation_evidence % is never re-pointed: retire it and append a row', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_refuse_interpretation_evidence_repoint ON interpretation_evidence;
CREATE TRIGGER trg_refuse_interpretation_evidence_repoint
    BEFORE UPDATE ON interpretation_evidence
    FOR EACH ROW EXECUTE FUNCTION refuse_interpretation_evidence_repoint();

ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS deep_source_revision_id UUID;
ALTER TABLE kb_edge ADD COLUMN IF NOT EXISTS deep_target_revision_id UUID;

CREATE OR REPLACE FUNCTION bind_kb_edge_revisions()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.source_revision_id IS NULL THEN
        SELECT current_revision_id INTO NEW.source_revision_id
        FROM messages WHERE id = NEW.source_id;
    END IF;
    IF NEW.target_revision_id IS NULL THEN
        SELECT current_revision_id INTO NEW.target_revision_id
        FROM messages WHERE id = NEW.target_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bind_kb_edge_revisions ON kb_edge;
CREATE TRIGGER trg_bind_kb_edge_revisions
    BEFORE INSERT ON kb_edge
    FOR EACH ROW EXECUTE FUNCTION bind_kb_edge_revisions();

COMMIT;
