"""enrich_backfill(apply=True) and restore_enrichment: the write path, reversible and guarded.

Needs the scratch DB, see scripts/pi-pytest.sh. Seeding and the legacy-state rewind are the dry-run tests' helpers
(imported, so the two files describe the same world). Nothing here touches a database other than agentic_test_*: the
`db` fixture refuses it.
"""
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from scripts.nuul_sync import maintenance
from scripts.nuul_sync.ingest import advisory_key, ingest
from scripts.nuul_sync.maintenance import (PauseActive, build_parser, enrich_backfill, restore_enrichment)
from test_backfill_dry_run import (chatgpt_raw, conversation_id, files_under, flip_a_byte, reply, seed, state,
                                   tool_use, to_legacy, user)

DRY_RUN_KEYS = {"conversations", "messages_seen", "by_kind", "null_kind", "kind_changes", "title_changes",
                "skipped_unverified", "unchanged", "human_samples", "codex_human_samples", "skipped_reasons",
                "skipped_examples", "titles_skipped_unverified"}
APPLY_KEYS = DRY_RUN_KEYS | {"rollback_archive", "applied_messages", "applied_titles", "skipped_locked",
                             "skipped_changed", "errors", "stopped_early"}
EXPECTED_KINDS = {"a-u1": ("human", None), "a-a1": ("tool_call", None), "a-a2": ("assistant", None),
                  "a-s1": ("subagent", "agent-7"), "a-s2": ("subagent", "agent-7"),
                  "b-u1": ("human", None), "b-a1": ("assistant", None)}
EXPECTED_TITLES = {"A": "Audit der Startseite", "B": "Wie läuft der Build?"}


# --- observation helpers -----------------------------------------------------------------------

def kinds(db):
    """{source_id: (kind, agent_id)} as stored."""
    with db.cursor() as c:
        c.execute("SELECT meta#>>'{nuul_sync,source_id}', meta#>>'{nuul_sync,kind}', meta#>>'{nuul_sync,agent_id}' FROM messages")
        found = {r[0]: (r[1], r[2]) for r in c.fetchall()}
    db.commit()
    return found


def titles(db):
    """{source_key: (title, nuul_title)} as stored."""
    with db.cursor() as c:
        c.execute("SELECT meta#>>'{nuul_sync,source_key}', title, meta->'nuul_title' FROM conversations")
        found = {r[0]: (r[1], r[2]) for r in c.fetchall()}
    db.commit()
    return found


def untouched_columns(db):
    """Everything the backfill must never write: all columns but meta (messages) / title and meta (conversations),
    the revision history, and the parts of meta outside kind, agent_id and nuul_title."""
    with db.cursor() as c:
        c.execute("SELECT to_jsonb(m) - 'meta', m.meta #- '{nuul_sync,kind}' #- '{nuul_sync,agent_id}' FROM messages m ORDER BY id")
        messages = c.fetchall()
        c.execute("SELECT to_jsonb(c) - 'meta' - 'title', c.meta - 'nuul_title' FROM conversations c ORDER BY id")
        conversations = c.fetchall()
        c.execute("SELECT count(*), md5(string_agg(id::text || content || message_id::text, ',' ORDER BY id)) FROM message_revisions")
        revisions = c.fetchone()
    db.commit()
    return messages, conversations, revisions


def conversation_key(db, source_id):
    with db.cursor() as c:
        c.execute("SELECT meta#>>'{nuul_sync,source_key}' FROM messages WHERE meta->'nuul_sync'->>'source_id'=%s", (source_id,))
        found = c.fetchone()[0]
    db.commit()
    return found


def a_message_has(db, source_id, **columns):
    with db.cursor() as c:
        for column, value in columns.items():
            c.execute(f"SELECT {column} FROM messages WHERE meta->'nuul_sync'->>'source_id'=%s", (source_id,))
            assert c.fetchone()[0] == value, column
    db.commit()


def rollback_payload(root, report):
    path = root / report["rollback_archive"]
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == path.stem
    return json.loads(data)


def edit(db, sql, *params):
    with db.cursor() as c:
        c.execute(sql, params)
        assert c.rowcount >= 1
    db.commit()


def set_stale_kinds(db):
    """Rows that already carry a kind, but a wrong one: apply replaces it, restore must bring it back."""
    edit(db, "UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,kind}','\"system\"') WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
    edit(db, "UPDATE messages SET meta=jsonb_set(jsonb_set(meta,'{nuul_sync,kind}','\"subagent\"'),'{nuul_sync,agent_id}','\"old-agent\"') "
             "WHERE meta->'nuul_sync'->>'source_id'='a-s1'")


# --- the happy path ---------------------------------------------------------------------------

def test_apply_writes_what_ingest_would_have_written(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope, legacy=False)  # what ingest() writes today, the reference
    reference = (kinds(db), {k: v for k, v in titles(db).items()})
    with db.cursor() as c:
        c.execute("TRUNCATE conversations, messages CASCADE")
    db.commit()
    paths = seed(db, archive_root, make_envelope)  # legacy state: no kind, path title, no nuul_title
    assert all(kind == (None, None) for kind in kinds(db).values())
    dry = enrich_backfill(db, archive_root)

    report = enrich_backfill(db, archive_root, apply=True)

    assert set(report) == APPLY_KEYS
    assert {key: report[key] for key in DRY_RUN_KEYS} == dry  # one set of decisions for both
    assert report["applied_messages"] == 7 and report["applied_titles"] == 2
    assert report["skipped_locked"] == 0 and report["skipped_changed"] == 0
    assert report["errors"] == [] and report["stopped_early"] is False
    assert kinds(db) == EXPECTED_KINDS
    current = titles(db)
    assert current[paths.key_a][0] == EXPECTED_TITLES["A"] and current[paths.key_b][0] == EXPECTED_TITLES["B"]
    assert current[paths.key_a][1] == {"source": "ai-title", "previous": "/work/site", "title": EXPECTED_TITLES["A"],
                                       "recency": current[paths.key_a][1]["recency"]}
    assert (kinds(db), current) == reference  # byte for byte what a fresh ingest wrote
    assert not (archive_root / "PAUSE").exists()
    json.dumps(report)  # the CLI prints it


def test_apply_twice_second_run_changes_nothing(db, archive_root, make_envelope):  # acceptance 1
    seed(db, archive_root, make_envelope)
    first = enrich_backfill(db, archive_root, apply=True)
    rows_after_first, files_after_first = state(db), files_under(archive_root)

    second = enrich_backfill(db, archive_root, apply=True)

    assert first["applied_messages"] == 7 and first["applied_titles"] == 2
    assert second["applied_messages"] == 0 and second["applied_titles"] == 0
    assert second["rollback_archive"] is None  # nothing to change, so no archive
    assert second["kind_changes"] == 0 and second["title_changes"] == {}
    assert second["unchanged"] == second["messages_seen"] == first["messages_seen"] == 7
    for key in ("conversations", "by_kind", "null_kind", "skipped_unverified", "human_samples", "skipped_reasons"):
        assert second[key] == first[key], key  # the other counts are the same
    assert second["skipped_locked"] == 0 and second["skipped_changed"] == 0 and second["errors"] == []
    assert state(db) == rows_after_first  # not a column of any row, updated_at included
    assert files_under(archive_root) == files_after_first  # no second rollback archive, no PAUSE left behind


def test_reingesting_the_stored_envelopes_after_apply_changes_neither_kinds_nor_titles(db, archive_root, make_envelope):  # acceptance 3
    paths = seed(db, archive_root, make_envelope)
    enrich_backfill(db, archive_root, apply=True)
    kinds_after, titles_after = kinds(db), titles(db)

    for relative in (paths.main_a, paths.sub_a, paths.b):  # the subagent file included, and last, as in production
        receipt = ingest(db, json.loads((archive_root / relative).read_bytes()), archive_root)
        assert receipt["inserted"] == 0 and receipt["conflicts"] == 0

    assert kinds(db) == kinds_after == EXPECTED_KINDS
    assert titles(db) == titles_after


def test_apply_touches_only_meta_and_title(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    # Give the rows something to lose: an embedding, timestamps, an analysis mark.
    edit(db, "UPDATE messages SET embedding=array_fill(0.5::real, ARRAY[1536])::vector, embedded_at=now(), "
             "deep_analyzed_at=now(), updated_at='2020-01-01T00:00:00Z'")
    edit(db, "UPDATE conversations SET summary='S', themes=ARRAY['t'], analyzed_at=now(), updated_at='2020-02-02T00:00:00Z'")
    before = untouched_columns(db)
    assert before[2][0] == 7  # the revision trail exists

    report = enrich_backfill(db, archive_root, apply=True)

    assert report["applied_messages"] == 7 and report["applied_titles"] == 2
    assert untouched_columns(db) == before  # content, role, message_type, embedding, revisions and every updated_at
    with db.cursor() as c:
        c.execute("SELECT count(*) FROM messages WHERE embedding IS NOT NULL AND updated_at='2020-01-01T00:00:00Z'")
        assert c.fetchone()[0] == 7
        c.execute("SELECT count(*) FROM conversations WHERE updated_at='2020-02-02T00:00:00Z'")
        assert c.fetchone()[0] == 2
    db.commit()


def test_apply_only_ever_issues_the_expected_updates(db, archive_root, make_envelope):
    import psycopg2
    import psycopg2.extras

    seed(db, archive_root, make_envelope)

    class Sink:
        def __init__(self):
            self.statements = []

        def write(self, text):
            self.statements.append(text.strip())

    sink = Sink()
    conn = psycopg2.connect(os.environ["DATABASE_URL"], connection_factory=psycopg2.extras.LoggingConnection)
    conn.initialize(sink)
    try:
        report = enrich_backfill(conn, archive_root, apply=True)
        restored = restore_enrichment(conn, archive_root, report["rollback_archive"], apply=True)
    finally:
        conn.close()

    assert report["applied_messages"] == 7 and restored["restored_messages"] == 7
    updates = [s for s in sink.statements if s.startswith("UPDATE")]
    assert len(updates) >= 4 and all(re.match(r"UPDATE (messages m SET meta=|conversations SET title=)", s) for s in updates)
    for s in updates:
        assert not re.search(r"\b(updated_at|embedding|embedded_at|role|message_type|current_revision_id)\b", s), s[:200]
    assert not any(re.search(r"\b(INSERT|DELETE|TRUNCATE|DROP|ALTER|CREATE)\b", s) for s in sink.statements)
    assert sink.statements[0] == "SET TRANSACTION READ ONLY"  # the scan is read-only, the writes come later


def test_apply_replaces_stale_kinds_and_agent_ids(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    set_stale_kinds(db)

    report = enrich_backfill(db, archive_root, apply=True)

    assert report["applied_messages"] == 7  # the two stale rows count as changes too
    assert kinds(db) == EXPECTED_KINDS
    payload = rollback_payload(archive_root, report)
    previous = {m["id"]: (m["previous_kind"], m["previous_agent_id"]) for m in payload["messages"]}
    assert sorted(previous.values(), key=str) == sorted([("system", None), ("subagent", "old-agent")] + [(None, None)] * 5, key=str)


def test_apply_removes_an_agent_id_the_row_should_not_have_and_restore_puts_it_back(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    edit(db, "UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,agent_id}','\"ghost\"') WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
    legacy = state(db)

    report = enrich_backfill(db, archive_root, apply=True)

    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync' ? 'agent_id' FROM messages WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
        assert c.fetchone()[0] is False  # the key is gone, not set to null
    db.commit()
    assert kinds(db)["a-u1"] == ("human", None)
    restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
    assert state(db) == legacy and kinds(db)["a-u1"] == (None, "ghost")


def test_apply_scoped_to_source_keys(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)

    nothing = enrich_backfill(db, archive_root, apply=True, source_keys=[])
    only_b = enrich_backfill(db, archive_root, apply=True, source_keys=[paths.key_b])

    assert nothing["applied_messages"] == 0 and nothing["rollback_archive"] is None and not (archive_root / "PAUSE").exists()
    assert (only_b["applied_messages"], only_b["applied_titles"]) == (2, 1)
    assert kinds(db)["b-u1"] == ("human", None) and kinds(db)["a-u1"] == (None, None)
    assert titles(db)[paths.key_a][0] == "/work/site"  # A untouched


def test_unverified_rows_and_their_conversation_title_are_never_written(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    flip_a_byte(archive_root / paths.main_a)  # a-u1, a-a1, a-a2 no longer verify; the subagent file does

    report = enrich_backfill(db, archive_root, apply=True)

    assert report["skipped_unverified"] == 3 and report["applied_messages"] == 4  # a-s1, a-s2, b-u1, b-a1
    assert report["applied_titles"] == 1  # B only: A has unverified evidence, so it keeps its title (R15)
    assert report["skipped_reasons"] == {"archive checksum mismatch": 3}
    assert report["skipped_examples"] == {"archive checksum mismatch": [paths.main_a]}
    assert report["titles_skipped_unverified"] == {"count": 1, "conversation_ids": [conversation_id(db, paths.key_a)]}
    found = kinds(db)
    assert found["a-u1"] == found["a-a1"] == found["a-a2"] == (None, None)
    assert found["a-s1"] == ("subagent", "agent-7") and found["b-u1"] == ("human", None)
    assert titles(db)[paths.key_a] == ("/work/site", None)


def test_non_string_archive_title_does_not_abort_apply_and_restores_cleanly(db, archive_root, make_envelope):
    from scripts.nuul_sync.archive import archive as store

    paths = seed(db, archive_root, make_envelope)
    payload = json.loads((archive_root / paths.b).read_bytes())
    payload["title"] = ["not", "a", "string"]  # checksum-valid file with an unhashable title
    odd = store(archive_root, payload)
    edit(db, "UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,archive}',to_jsonb(%s::text)) "
             "WHERE meta->'nuul_sync'->>'source_key'=%s", odd, paths.key_b)
    legacy = state(db)

    report = enrich_backfill(db, archive_root, apply=True)  # must not raise

    assert report["errors"] == [] and report["applied_messages"] == 7
    assert report["applied_titles"] == 1  # A only: B's stored title no longer looks like the legacy one, so it is kept
    assert titles(db)[paths.key_b] == ("/work/site", None)
    restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
    assert state(db) == legacy


def test_web_provider_rows_get_kinds_but_keep_their_title(db, archive_root, make_envelope):
    raw = chatgpt_raw("Kabbalistische Quersummen Erklärung", ("user", "Was ist eine Quersumme?"), ("assistant", "Die Summe."))
    receipt = ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)
    to_legacy(db)
    before = titles(db)

    report = enrich_backfill(db, archive_root, apply=True)

    assert (report["applied_messages"], report["applied_titles"]) == (2, 0)
    assert titles(db) == before and before[receipt["source_key"]][1] is None
    assert sorted(kinds(db).values()) == [("assistant", None), ("human", None)]


def test_apply_pages_a_large_conversation_in_batches_of_at_most_1000(db, archive_root, make_envelope):
    import psycopg2
    import psycopg2.extras

    events = [user(f"p-u{i}", f"Frage {i}", f"2026-11-01T10:{i // 60:02d}:{i % 60:02d}Z", "sess-p") for i in range(1050)]
    ingest(db, make_envelope("claude_code", events, source_id="sess-p"), archive_root)
    to_legacy(db)

    class Sink:
        def __init__(self):
            self.statements = []

        def write(self, text):
            self.statements.append(text.strip())

    sink = Sink()
    conn = psycopg2.connect(os.environ["DATABASE_URL"], connection_factory=psycopg2.extras.LoggingConnection)
    conn.initialize(sink)
    try:
        report = enrich_backfill(conn, archive_root, apply=True)
    finally:
        conn.close()

    assert report["applied_messages"] == 1050
    updates = [s for s in sink.statements if s.startswith("UPDATE messages")]
    assert [s.count("::uuid,") for s in updates] == [2000, 100]  # two statements: 1000 rows, then 50 (two uuid casts per row)
    assert sum(1 for k in kinds(db).values() if k == ("human", None)) == 1050


# --- the rollback archive, PAUSE ---------------------------------------------------------------

def test_rollback_archive_and_pause_exist_before_the_first_update(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    seen = []
    real = maintenance._update_messages

    def observe(cursor, conversation, rows):
        relatives = [p for p in (archive_root / "maintenance").rglob("*.json")]
        seen.append(((archive_root / "PAUSE").exists(), len(relatives)))
        return real(cursor, conversation, rows)

    monkeypatch.setattr(maintenance, "_update_messages", observe)

    report = enrich_backfill(db, archive_root, apply=True)

    assert seen == [(True, 1)] * 2  # PAUSE held and the rollback archive written before either conversation's UPDATE
    assert report["rollback_archive"].startswith("maintenance/")
    payload = rollback_payload(archive_root, report)
    assert payload["version"] == 1 and len(payload["messages"]) == 7 and len(payload["conversations"]) == 2
    assert {m["previous_kind"] for m in payload["messages"]} == {None}
    assert {c["previous_title"] for c in payload["conversations"]} == {"/work/site"}
    assert {c["previous_nuul_title"] for c in payload["conversations"]} == {None}
    assert not (archive_root / "PAUSE").exists()


def test_apply_writes_nothing_when_the_rollback_archive_does_not_verify_after_writing(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    real = maintenance.archive

    def corrupting(root, payload):
        relative = real(root, payload)
        flip_a_byte(Path(root) / relative)  # the disk returns something else than was written
        return relative

    monkeypatch.setattr(maintenance, "archive", corrupting)
    rows_before = state(db)

    with pytest.raises(ValueError, match="does not verify"):
        enrich_backfill(db, archive_root, apply=True)

    assert state(db) == rows_before  # no UPDATE without a rollback archive that reads back
    assert not (archive_root / "PAUSE").exists()


def test_pause_file_exists_during_apply_and_is_removed_after_success_and_failure(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    during = []
    real = maintenance._apply_conversation
    monkeypatch.setattr(maintenance, "_apply_conversation",
                        lambda conn, plan: during.append((archive_root / "PAUSE").exists()) or real(conn, plan))

    enrich_backfill(db, archive_root, apply=True, source_keys=[conversation_key(db, "a-u1")])  # success

    assert during == [True] and not (archive_root / "PAUSE").exists()

    # Failure mid-run: the rollback archive cannot be written. Nothing was updated, PAUSE is gone again.
    rows_before = state(db)

    def boom(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(maintenance, "archive", boom)
    with pytest.raises(RuntimeError, match="disk full"):
        enrich_backfill(db, archive_root, apply=True)
    assert not (archive_root / "PAUSE").exists()
    assert state(db) == rows_before


def test_interrupt_mid_run_removes_pause_and_leaves_no_half_conversation(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    calls = []
    real = maintenance._update_title

    def flaky(cursor, plan):
        calls.append(plan.id)
        if len(calls) == 2:
            raise KeyboardInterrupt  # not an Exception: it must still end the run cleanly
        return real(cursor, plan)

    monkeypatch.setattr(maintenance, "_update_title", flaky)

    with pytest.raises(KeyboardInterrupt):
        enrich_backfill(db, archive_root, apply=True)

    assert not (archive_root / "PAUSE").exists()
    with db.cursor() as c:  # per conversation: either everything is applied, or nothing
        c.execute("SELECT m.conversation_id::text, count(*), count(m.meta->'nuul_sync'->'kind'), "
                  "bool_or(c.meta ? 'nuul_title') FROM messages m JOIN conversations c ON c.id=m.conversation_id GROUP BY 1")
        per_conversation = {r[0]: r[1:] for r in c.fetchall()}
    db.commit()
    done, interrupted = per_conversation[calls[0]], per_conversation[calls[1]]
    assert done[0] == done[1] and done[2] is True
    assert interrupted[1] == 0 and interrupted[2] is False  # its message UPDATE was rolled back with it


def test_sigterm_mid_run_removes_pause_and_leaves_no_half_conversation(db, archive_root, make_envelope, monkeypatch):
    import signal

    seed(db, archive_root, make_envelope)
    before = signal.getsignal(signal.SIGTERM)
    calls = []
    real = maintenance._update_messages

    def terminated(cursor, conversation, rows):
        calls.append(conversation)
        written = real(cursor, conversation, rows)  # the conversation's message UPDATE ran, its title UPDATE has not
        if len(calls) == 2:
            os.kill(os.getpid(), signal.SIGTERM)  # what `docker stop` sends
        return written

    monkeypatch.setattr(maintenance, "_update_messages", terminated)

    with pytest.raises(SystemExit) as stop:
        enrich_backfill(db, archive_root, apply=True)

    assert stop.value.code == 128 + signal.SIGTERM
    assert not (archive_root / "PAUSE").exists() and signal.getsignal(signal.SIGTERM) == before
    with db.cursor() as c:
        c.execute("SELECT m.conversation_id::text, count(m.meta->'nuul_sync'->'kind') FROM messages m GROUP BY 1")
        written = dict(c.fetchall())
    db.commit()
    assert written[calls[0]] > 0 and written[calls[1]] == 0  # the interrupted conversation was rolled back as a whole


def test_existing_pause_file_aborts_and_is_kept(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    pause = archive_root / "PAUSE"
    pause.write_text("somebody else is running")
    stamp = pause.stat().st_mtime_ns
    rows_before, files_before = state(db), files_under(archive_root)

    with pytest.raises(PauseActive, match="PAUSE"):
        enrich_backfill(db, archive_root, apply=True)

    assert pause.read_text() == "somebody else is running" and pause.stat().st_mtime_ns == stamp  # kept as it was
    assert state(db) == rows_before and files_under(archive_root) == files_before  # nothing written, no archive either
    # A dry-run is read-only and does not care about PAUSE.
    assert enrich_backfill(db, archive_root)["messages_seen"] == 7 and pause.exists()


# --- locks, races, errors ----------------------------------------------------------------------

def test_apply_skips_conversation_when_lock_unavailable_and_a_later_run_picks_it_up(db, archive_root, make_envelope):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    other = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with other.cursor() as c:  # a running sync of A holds the lock until its transaction ends
            c.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(paths.key_a),))
        report = enrich_backfill(db, archive_root, apply=True)
        assert report["skipped_locked"] == 1 and report["errors"] == []
        assert (report["applied_messages"], report["applied_titles"]) == (2, 1)  # only B
        assert all(kind == (None, None) for sid, kind in kinds(db).items() if sid.startswith("a-"))
        assert titles(db)[paths.key_a] == ("/work/site", None)
        assert not (archive_root / "PAUSE").exists()
    finally:
        other.rollback()
        other.close()

    later = enrich_backfill(db, archive_root, apply=True)

    assert (later["applied_messages"], later["applied_titles"], later["skipped_locked"]) == (5, 1, 0)
    assert kinds(db) == EXPECTED_KINDS


def test_apply_does_not_queue_behind_a_row_another_transaction_holds(db, archive_root, make_envelope, monkeypatch):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    monkeypatch.setattr(maintenance, "LOCK_TIMEOUT", "300ms")
    other = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with other.cursor() as c:  # e.g. a long edit of one message of A
            c.execute("SELECT 1 FROM messages WHERE meta->'nuul_sync'->>'source_id'='a-a1' FOR UPDATE")
        report = enrich_backfill(db, archive_root, apply=True)
        assert report["skipped_locked"] == 1 and report["errors"] == []  # busy, not failed
        assert (report["applied_messages"], report["applied_titles"]) == (2, 1)  # B
        assert all(kind == (None, None) for sid, kind in kinds(db).items() if sid.startswith("a-"))
        assert titles(db)[paths.key_a] == ("/work/site", None)
        assert not (archive_root / "PAUSE").exists()
    finally:
        other.rollback()
        other.close()

    assert enrich_backfill(db, archive_root, apply=True)["applied_messages"] == 5


def test_apply_rolls_back_a_conversation_that_fails_and_carries_on(db, archive_root, make_envelope, monkeypatch):
    paths = seed(db, archive_root, make_envelope)
    real = maintenance._update_title

    def fail_for_a(cursor, plan):
        if plan.source_key == paths.key_a:
            raise RuntimeError("title update failed")
        return real(cursor, plan)

    monkeypatch.setattr(maintenance, "_update_title", fail_for_a)

    report = enrich_backfill(db, archive_root, apply=True)

    # Choice: the run continues with the next conversation and reports the error. A is not half done:
    assert [e["conversation"] for e in report["errors"]] == [conversation_id(db, paths.key_a)]
    assert "title update failed" in report["errors"][0]["error"]
    assert (report["applied_messages"], report["applied_titles"]) == (2, 1)  # B only
    assert all(kind == (None, None) for sid, kind in kinds(db).items() if sid.startswith("a-"))  # messages rolled back too
    assert titles(db)[paths.key_a] == ("/work/site", None)
    assert report["stopped_early"] is False and not (archive_root / "PAUSE").exists()

    monkeypatch.undo()
    again = enrich_backfill(db, archive_root, apply=True)  # a later run finishes A
    assert (again["applied_messages"], again["applied_titles"], again["errors"]) == (5, 1, [])
    assert kinds(db) == EXPECTED_KINDS


def test_apply_stops_after_too_many_errors(db, archive_root, make_envelope, monkeypatch):
    for i in range(4):
        ingest(db, make_envelope("claude_code", [user(f"e{i}-u1", f"Frage {i}", "2026-11-01T10:00:00Z", f"se-{i}")], source_id=f"se-{i}"), archive_root)
    to_legacy(db)
    monkeypatch.setattr(maintenance, "MAX_ERRORS", 2)
    monkeypatch.setattr(maintenance, "_update_messages", lambda *a: (_ for _ in ()).throw(RuntimeError("no")))

    report = enrich_backfill(db, archive_root, apply=True)

    assert len(report["errors"]) == 2 and report["stopped_early"] is True
    assert report["applied_messages"] == 0 and not (archive_root / "PAUSE").exists()


def test_apply_skips_rows_changed_after_the_scan(db, archive_root, make_envelope, monkeypatch):
    paths = seed(db, archive_root, make_envelope)
    real = maintenance._write_rollback

    def change_meanwhile(root, plans):  # the boundary between scan and write
        relative = real(root, plans)
        edit(db, "UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,kind}','\"system\"') WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
        edit(db, "UPDATE messages SET content='Lokal bearbeitet.' WHERE meta->'nuul_sync'->>'source_id'='a-a1'")
        edit(db, "UPDATE conversations SET title='Mein Titel' WHERE meta->'nuul_sync'->>'source_key'=%s", paths.key_a)
        return relative

    monkeypatch.setattr(maintenance, "_write_rollback", change_meanwhile)

    report = enrich_backfill(db, archive_root, apply=True)

    assert report["skipped_changed"] == 3  # a-u1 (kind appeared), a-a1 (content edited), A's title (renamed)
    assert (report["applied_messages"], report["applied_titles"]) == (5, 1)
    found = kinds(db)
    assert found["a-u1"] == ("system", None)  # not overwritten
    assert found["a-a1"] == (None, None)
    assert found["a-a2"] == ("assistant", None) and found["b-u1"] == ("human", None)
    a_message_has(db, "a-a1", content="Lokal bearbeitet.")
    assert titles(db)[paths.key_a] == ("Mein Titel", None)  # no nuul_title, no title
    assert titles(db)[paths.key_b][0] == EXPECTED_TITLES["B"]


# --- stderr: the rollback reference and the heartbeat (stdout stays one JSON report) ------------

def stderr_lines(capsys):
    """Every stderr line parsed as JSON (each must be one): the handles a person has when a run dies before its report."""
    return [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.strip()]


def test_rollback_reference_is_on_stderr_before_the_first_update(db, archive_root, make_envelope, monkeypatch, capsys):
    seed(db, archive_root, make_envelope)
    seen = []
    real = maintenance._update_messages

    def observe(cursor, conversation, rows):
        seen.append(stderr_lines(capsys))  # what a person could already read when the first UPDATE is about to run
        return real(cursor, conversation, rows)

    monkeypatch.setattr(maintenance, "_update_messages", observe)

    report = enrich_backfill(db, archive_root, apply=True)

    first_update = seen[0]
    assert len(first_update) == 1 and set(first_update[0]) == {"rollback_archive"}  # the reference, no progress yet
    assert first_update[0]["rollback_archive"] == report["rollback_archive"]
    assert rollback_payload(archive_root, first_update[0])["task"] == "enrich-backfill"  # an existing, valid file


def test_the_run_dies_after_one_conversation_and_stderr_still_names_the_rollback_archive(db, archive_root, make_envelope,
                                                                                         monkeypatch, capsys):
    seed(db, archive_root, make_envelope)
    real = maintenance._apply_conversation
    calls = []

    def die_on_the_second(conn, plan):
        calls.append(plan.id)
        if len(calls) == 2:
            raise KeyboardInterrupt  # no report is ever returned or printed
        return real(conn, plan)

    monkeypatch.setattr(maintenance, "_apply_conversation", die_on_the_second)

    with pytest.raises(KeyboardInterrupt):
        enrich_backfill(db, archive_root, apply=True)

    lines = stderr_lines(capsys)
    assert [next(iter(line)) for line in lines] == ["rollback_archive", "progress"]  # the one conversation that finished
    payload = rollback_payload(archive_root, lines[0])
    assert {m["conversation"] for m in payload["messages"]} >= {calls[0]}  # it covers what was already committed
    # and it is enough to undo the half-applied state
    restored = restore_enrichment(db, archive_root, lines[0]["rollback_archive"], apply=True)
    assert restored["restored_messages"] + restored["already_restored"] >= 5


def test_progress_is_one_json_line_per_processed_conversation(db, archive_root, make_envelope, monkeypatch, capsys):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    real = maintenance._update_title
    monkeypatch.setattr(maintenance, "_update_title", lambda cursor, plan: (_ for _ in ()).throw(RuntimeError("no"))
                        if plan.source_key == paths.key_a else real(cursor, plan))

    report = enrich_backfill(db, archive_root, apply=True)

    lines = stderr_lines(capsys)
    assert lines[0] == {"rollback_archive": report["rollback_archive"]}
    progress = [line["progress"] for line in lines[1:]]
    assert len(lines) == 3 and all(set(line) == {"progress"} for line in lines[1:])
    assert [p["done"] for p in progress] == [1, 2] and {p["total"] for p in progress} == {2}
    assert set(progress[0]) == {"done", "total", "applied_messages", "applied_titles", "skipped_locked", "skipped_changed", "errors"}
    last = progress[-1]  # cumulative: the last line says what the report says, an errored conversation counts as processed
    assert (last["applied_messages"], last["applied_titles"], last["errors"]) == (2, 1, 1) == (
        report["applied_messages"], report["applied_titles"], len(report["errors"]))
    assert last["skipped_locked"] == report["skipped_locked"] and last["skipped_changed"] == report["skipped_changed"]

    monkeypatch.undo()
    other = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with other.cursor() as c:  # a busy conversation is processed too: skipped, and counted on its line
            c.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(paths.key_a),))
        enrich_backfill(db, archive_root, apply=True)
    finally:
        other.rollback()
        other.close()
    locked = [line["progress"] for line in stderr_lines(capsys)[1:]]  # only A is left to do, and it is busy
    assert [(p["done"], p["total"], p["skipped_locked"], p["applied_messages"]) for p in locked] == [(1, 1, 1, 0)]


def test_a_run_with_nothing_to_change_writes_nothing_to_stderr(db, archive_root, make_envelope, capsys):
    seed(db, archive_root, make_envelope)
    enrich_backfill(db, archive_root, apply=True)
    capsys.readouterr()

    enrich_backfill(db, archive_root, apply=True)  # second run: no plans, no archive
    enrich_backfill(db, archive_root)  # a dry-run never writes anything

    assert capsys.readouterr().err == ""


def test_restore_apply_also_names_its_archive_and_reports_progress(db, archive_root, make_envelope, capsys):
    seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    capsys.readouterr()

    restore_enrichment(db, archive_root, report["rollback_archive"])  # dry-run: silent
    assert capsys.readouterr().err == ""
    restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    lines = stderr_lines(capsys)
    assert lines[0] == {"rollback_archive": report["rollback_archive"]}
    progress = [line["progress"] for line in lines[1:]]
    assert [p["done"] for p in progress] == [1, 2] and {p["total"] for p in progress} == {2}
    assert set(progress[0]) == {"done", "total", "restored_messages", "restored_titles", "skipped_locked", "skipped_changed", "errors"}
    assert (progress[-1]["restored_messages"], progress[-1]["restored_titles"]) == (7, 2) == (
        restored["restored_messages"], restored["restored_titles"])


def test_main_keeps_stdout_a_single_json_document_and_puts_the_handles_on_stderr(db, archive_root, make_envelope, capsys):
    seed(db, archive_root, make_envelope)  # main() opens its own connection to the same scratch database
    capsys.readouterr()

    maintenance.main(["enrich", "--apply", "--archive-root", str(archive_root)])
    out, err = capsys.readouterr()

    report = json.loads(out)  # exactly one document: no progress text, no second JSON value
    assert report["applied_messages"] == 7 and report["rollback_archive"].startswith("maintenance/")
    lines = [json.loads(line) for line in err.splitlines()]
    assert lines[0] == {"rollback_archive": report["rollback_archive"]} and len(lines) == 3

    maintenance.main(["restore", "--apply", "--rollback", report["rollback_archive"], "--archive-root", str(archive_root)])
    out, err = capsys.readouterr()

    assert json.loads(out)["restored_messages"] == 7
    assert [next(iter(json.loads(line))) for line in err.splitlines()] == ["rollback_archive", "progress", "progress"]


def test_a_stderr_that_cannot_be_written_does_not_stop_the_run(db, archive_root, make_envelope, monkeypatch):
    import sys

    class Closed:
        def write(self, text):
            raise BrokenPipeError

        def flush(self):
            raise BrokenPipeError

    seed(db, archive_root, make_envelope)
    monkeypatch.setattr(sys, "stderr", Closed())  # progress is a courtesy: it must never decide what happens to the data

    report = enrich_backfill(db, archive_root, apply=True)

    assert report["applied_messages"] == 7 and report["errors"] == [] and kinds(db) == EXPECTED_KINDS


# --- the rollback archive must be one restore accepts; the order PAUSE and SIGTERM handler are given up -------

def test_apply_refuses_a_rollback_archive_that_restore_would_refuse(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    real = maintenance.archive

    def malformed(root, payload):
        payload["messages"][0]["kind"] = None  # checksum-valid and the right counts, but not a payload restore accepts
        return real(root, payload)

    monkeypatch.setattr(maintenance, "archive", malformed)
    rows_before = state(db)

    with pytest.raises(ValueError, match="does not verify"):
        enrich_backfill(db, archive_root, apply=True)

    assert state(db) == rows_before and not (archive_root / "PAUSE").exists()


def test_pause_is_removed_before_the_sigterm_handler_is_given_back(db, archive_root, make_envelope, monkeypatch):
    import signal

    seed(db, archive_root, make_envelope)
    real = signal.signal
    seen = []

    def watch(signum, handler):
        seen.append((signum, (archive_root / "PAUSE").exists()))
        return real(signum, handler)

    monkeypatch.setattr(maintenance.signal, "signal", watch)

    enrich_backfill(db, archive_root, apply=True)

    # First call installs the handler while PAUSE is held; the second gives it back, and by then PAUSE must be gone,
    # so that nothing that goes wrong while restoring the handler can leave PAUSE behind.
    assert seen == [(signal.SIGTERM, True), (signal.SIGTERM, False)]


# --- restore -----------------------------------------------------------------------------------

def test_restore_returns_to_the_previous_state(db, archive_root, make_envelope):  # acceptance 7
    seed(db, archive_root, make_envelope)
    set_stale_kinds(db)
    legacy = state(db)
    report = enrich_backfill(db, archive_root, apply=True)
    assert state(db) != legacy

    dry = restore_enrichment(db, archive_root, report["rollback_archive"])  # dry-run is the default

    assert dry == {"rollback_archive": report["rollback_archive"], "messages_in_archive": 7, "titles_in_archive": 2,
                   "would_restore_messages": 7, "would_restore_titles": 2, "already_restored": 0, "skipped_changed": 0}
    assert state(db) != legacy  # looked, did not touch

    restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert (restored["restored_messages"], restored["restored_titles"]) == (7, 2)
    assert restored["skipped_changed"] == 0 and restored["errors"] == [] and restored["skipped_locked"] == 0
    assert restored["stopped_early"] is False
    assert state(db) == legacy  # kinds absent again (or back to the stale ones), titles back, nuul_title gone, updated_at as it was
    assert kinds(db)["a-u1"] == ("system", None) and kinds(db)["a-s1"] == ("subagent", "old-agent")
    assert kinds(db)["b-u1"] == (None, None)
    assert all(nuul is None for _, nuul in titles(db).values())
    assert not (archive_root / "PAUSE").exists()

    again = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)  # restoring twice is a no-op

    assert (again["restored_messages"], again["restored_titles"]) == (0, 0)
    assert again["already_restored"] == 9 and again["skipped_changed"] == 0
    assert state(db) == legacy


def test_restore_dry_run_only_reads(db, archive_root, make_envelope):
    import psycopg2
    import psycopg2.extras

    seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)

    class Sink:
        def __init__(self):
            self.statements = []

        def write(self, text):
            self.statements.append(text.strip())

    sink = Sink()
    conn = psycopg2.connect(os.environ["DATABASE_URL"], connection_factory=psycopg2.extras.LoggingConnection)
    conn.initialize(sink)
    try:
        dry = restore_enrichment(conn, archive_root, report["rollback_archive"])
    finally:
        conn.close()

    assert dry["would_restore_messages"] == 7
    assert sink.statements[0] == "SET TRANSACTION READ ONLY"
    assert all(re.match(r"(SET TRANSACTION READ ONLY|SELECT|WITH)\b", s) for s in sink.statements), sink.statements
    assert not any("advisory" in s for s in sink.statements) and not (archive_root / "PAUSE").exists()


def test_restore_keeps_what_a_person_changed_since(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    legacy_messages = kinds(db)
    report = enrich_backfill(db, archive_root, apply=True)
    edit(db, "UPDATE conversations SET title='Mein neuer Titel' WHERE meta->'nuul_sync'->>'source_key'=%s", paths.key_a)
    edit(db, "UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,kind}','\"thinking\"') WHERE meta->'nuul_sync'->>'source_id'='b-a1'")

    dry = restore_enrichment(db, archive_root, report["rollback_archive"])
    restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert (dry["would_restore_messages"], dry["would_restore_titles"], dry["skipped_changed"]) == (6, 1, 2)
    assert (restored["restored_messages"], restored["restored_titles"], restored["skipped_changed"]) == (6, 1, 2)
    current = titles(db)
    assert current[paths.key_a][0] == "Mein neuer Titel"  # the person's title survives
    assert current[paths.key_a][1]["title"] == EXPECTED_TITLES["A"]  # and so does the record next to it: it is not ours to undo
    assert current[paths.key_b] == ("/work/site", None)  # B went back
    found = kinds(db)
    assert found["b-a1"] == ("thinking", None)  # changed since: kept
    assert found["a-u1"] == legacy_messages["a-u1"] and found["b-u1"] == legacy_messages["b-u1"]


def test_restore_does_not_overwrite_a_change_made_after_it_looked(db, archive_root, make_envelope, monkeypatch):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    real = maintenance._classify
    other = psycopg2.connect(os.environ["DATABASE_URL"])

    def person_edits_meanwhile(c, conversation_id, group):
        classified = real(c, conversation_id, group)  # the rows still look restorable here
        if group["title"] and group["title"]["id"] == conversation_id_of_a and not edited:
            edited.append(True)
            with other.cursor() as oc:
                oc.execute("UPDATE conversations SET title='Gerade umbenannt' WHERE id=%s", (conversation_id_of_a,))
                oc.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,kind}','\"thinking\"') "
                           "WHERE meta->'nuul_sync'->>'source_id'='a-a1'")
            other.commit()
        return classified

    conversation_id_of_a, edited = conversation_id(db, paths.key_a), []
    monkeypatch.setattr(maintenance, "_classify", person_edits_meanwhile)
    try:
        restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
    finally:
        other.close()

    assert edited and restored["errors"] == []
    assert (restored["restored_messages"], restored["restored_titles"]) == (2 + 4, 1)  # B, and A without a-a1; B's title
    assert restored["skipped_changed"] == 2  # a-a1 and A's title: changed between looking and writing, left alone
    assert titles(db)[paths.key_a][0] == "Gerade umbenannt" and kinds(db)["a-a1"] == ("thinking", None)


def test_restore_after_a_partial_apply_counts_unapplied_rows_as_already_restored(db, archive_root, make_envelope):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    other = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with other.cursor() as c:
            c.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(paths.key_a),))
        report = enrich_backfill(db, archive_root, apply=True)  # A is locked and skipped, but planned in the archive
    finally:
        other.rollback()
        other.close()

    restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert (restored["restored_messages"], restored["restored_titles"]) == (2, 1)  # B
    assert restored["already_restored"] == 5 + 1 and restored["skipped_changed"] == 0  # A was never written


def test_restore_of_a_web_provider_conversation(db, archive_root, make_envelope):
    raw = chatgpt_raw("Eigener Titel", ("user", "Frage?"), ("assistant", "Antwort."))
    ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)
    to_legacy(db)
    legacy = state(db)
    report = enrich_backfill(db, archive_root, apply=True)

    restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert (restored["restored_messages"], restored["restored_titles"]) == (2, 0)
    assert state(db) == legacy


@pytest.mark.parametrize("bad", [
    "", "maintenance", "maintenance/", "maintenance/ab/short.json", "../etc/passwd", "/etc/passwd",
    "maintenance/../00/" + "0" * 64 + ".json", "maintenance/zz/" + "z" * 64 + ".json",
    "maintenance/ab/" + "0" * 64 + ".json",  # right shape, wrong directory for its name
    "maintenance/00/" + "0" * 64 + ".json",  # right shape, no such file
    "maintenance/00/" + "0" * 64 + ".json\n",
])
def test_restore_refuses_unusable_references(db, archive_root, make_envelope, bad):
    seed(db, archive_root, make_envelope)
    enrich_backfill(db, archive_root, apply=True)
    rows_before = state(db)

    for apply in (False, True):
        with pytest.raises(ValueError):
            restore_enrichment(db, archive_root, bad, apply=apply)

    assert state(db) == rows_before and not (archive_root / "PAUSE").exists()


def test_restore_refuses_a_non_string_reference(db, archive_root):
    with pytest.raises(ValueError):
        restore_enrichment(db, archive_root, None)


def test_restore_refuses_an_archive_file_outside_maintenance(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    enrich_backfill(db, archive_root, apply=True)

    with pytest.raises(ValueError, match="maintenance"):
        restore_enrichment(db, archive_root, paths.main_a, apply=True)  # a real, checksum-valid source archive


def test_restore_refuses_a_tampered_unreadable_or_foreign_rollback(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    path = archive_root / report["rollback_archive"]
    original = path.read_bytes()
    rows_before = state(db)

    flip_a_byte(path)
    with pytest.raises(ValueError, match="checksum"):
        restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    # A checksum-valid file that is not a rollback payload at all, and one that is malformed.
    for junk in (b"not json", json.dumps([1, 2]).encode(), json.dumps({"version": 1, "task": "enrich-backfill",
                                                                       "messages": [{"id": "x"}], "conversations": []}).encode()):
        sha = hashlib.sha256(junk).hexdigest()
        (archive_root / "maintenance" / sha[:2]).mkdir(parents=True, exist_ok=True)
        (archive_root / "maintenance" / sha[:2] / f"{sha}.json").write_bytes(junk)
        with pytest.raises(ValueError):
            restore_enrichment(db, archive_root, f"maintenance/{sha[:2]}/{sha}.json", apply=True)

    # A symlink at a valid name is refused, even though its bytes verify.
    path.write_bytes(original)
    moved = path.with_suffix(".copy")
    path.rename(moved)
    path.symlink_to(moved)
    with pytest.raises(ValueError, match="symlink"):
        restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert state(db) == rows_before and not (archive_root / "PAUSE").exists()


def test_restore_apply_refuses_while_pause_exists_but_a_dry_run_does_not(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    rows_before = state(db)
    pause = archive_root / "PAUSE"
    pause.write_text("held")

    with pytest.raises(PauseActive):
        restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
    dry = restore_enrichment(db, archive_root, report["rollback_archive"])

    assert pause.read_text() == "held" and state(db) == rows_before
    assert dry["would_restore_messages"] == 7


def test_restore_skips_a_locked_conversation(db, archive_root, make_envelope):
    import psycopg2

    paths = seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    other = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with other.cursor() as c:
            c.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(paths.key_b),))
        restored = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
        assert restored["skipped_locked"] == 1 and (restored["restored_messages"], restored["restored_titles"]) == (5, 1)
        assert kinds(db)["b-u1"] == ("human", None)  # still enriched
    finally:
        other.rollback()
        other.close()

    later = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)
    assert (later["restored_messages"], later["restored_titles"], later["skipped_locked"]) == (2, 1, 0)


def test_restore_failure_removes_pause_and_rolls_back_the_conversation(db, archive_root, make_envelope, monkeypatch):
    seed(db, archive_root, make_envelope)
    report = enrich_backfill(db, archive_root, apply=True)
    enriched = state(db)
    real = maintenance._restore_title

    def boom(cursor, entry):
        raise RuntimeError("restore failed")

    monkeypatch.setattr(maintenance, "_restore_title", boom)

    failed = restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)

    assert len(failed["errors"]) == 2 and failed["restored_messages"] == 0 and failed["restored_titles"] == 0
    assert state(db) == enriched and not (archive_root / "PAUSE").exists()  # each conversation rolled back as a whole
    monkeypatch.setattr(maintenance, "_restore_title", real)
    assert restore_enrichment(db, archive_root, report["rollback_archive"], apply=True)["restored_messages"] == 7


# --- the CLI -----------------------------------------------------------------------------------

def test_cli_selects_restore_with_rollback_and_apply():
    args = build_parser().parse_args(["restore", "--rollback", "maintenance/ab/x.json"])
    assert (args.task, args.rollback, args.apply) == ("restore", "maintenance/ab/x.json", False)  # dry-run by default
    args = build_parser().parse_args(["--apply", "--rollback", "maintenance/ab/x.json", "restore", "--archive-root", "/a"])
    assert (args.task, args.apply, args.archive_root) == ("restore", True, Path("/a"))
    assert build_parser().parse_args(["enrich"]).rollback is None
    assert build_parser().parse_args([]).task == "reclassify-internal"  # still the default


class _Conn:
    closed = False

    def close(self):
        self.closed = True


def test_main_dispatches_restore_and_validates_its_arguments(monkeypatch, capsys):
    import psycopg2

    calls = []
    conn = _Conn()
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@nowhere/agentic_test_none")
    monkeypatch.setattr(psycopg2, "connect", lambda url: conn)
    monkeypatch.setattr(maintenance, "restore_enrichment", lambda *a, **k: calls.append(("restore", a, k)) or {"restored_messages": 0})
    monkeypatch.setattr(maintenance, "enrich_backfill", lambda *a, **k: calls.append(("enrich", a, k)) or {})

    maintenance.main(["restore", "--rollback", "maintenance/ab/x.json", "--archive-root", "/a"])
    assert calls[-1] == ("restore", (conn, Path("/a"), "maintenance/ab/x.json", False), {})
    assert json.loads(capsys.readouterr().out) == {"restored_messages": 0}
    maintenance.main(["restore", "--rollback", "maintenance/ab/x.json", "--apply"])
    assert calls[-1][1][3] is True
    capsys.readouterr()

    for argv in (["restore"], ["enrich", "--rollback", "maintenance/ab/x.json"], ["restore", "--rollback", "m/x", "--source-key", "k"]):
        with pytest.raises(SystemExit) as stop:
            maintenance.main(argv)
        assert stop.value.code == 2
    assert len(calls) == 2  # the invalid ones never reached the database layer


def test_main_reports_an_existing_pause_file_and_exits_75(monkeypatch, capsys):
    import psycopg2

    conn = _Conn()
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@nowhere/agentic_test_none")
    monkeypatch.setattr(psycopg2, "connect", lambda url: conn)

    def paused(*a, **k):
        raise PauseActive("/x/PAUSE exists")

    monkeypatch.setattr(maintenance, "enrich_backfill", paused)

    with pytest.raises(SystemExit) as stop:
        maintenance.main(["enrich", "--apply"])

    assert stop.value.code == 75  # the code ingest.main() uses for "maintenance"
    assert json.loads(capsys.readouterr().out)["error"] == "maintenance"
    assert conn.closed
