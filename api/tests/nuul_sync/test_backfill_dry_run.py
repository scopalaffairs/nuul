"""enrich_backfill(apply=False): what the enrichment backfill would change, computed read-only from the archive.

Needs the scratch DB, see scripts/pi-pytest.sh. Rows and archive files are seeded through ingest(); the legacy state
(no kind, path title, no nuul_title) is then simulated with SQL, the way the ~145k stored rows look today.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.nuul_sync import maintenance
from scripts.nuul_sync.enrich import KINDS
from scripts.nuul_sync.ingest import ingest
from scripts.nuul_sync.maintenance import build_parser, enrich_backfill

CWD = "/work/site"
REPORT_KEYS = {"conversations", "messages_seen", "by_kind", "null_kind", "kind_changes", "title_changes",
               "skipped_unverified", "unchanged", "human_samples", "codex_human_samples",
               "skipped_reasons", "skipped_examples", "titles_skipped_unverified"}


# --- event builders (Claude Code transcript records, Codex records, ChatGPT export) -----------

def user(uid, text, ts, sid, **extra):
    return {"type": "user", "uuid": uid, "timestamp": ts, "cwd": CWD, "sessionId": sid,
            "message": {"role": "user", "content": text}, **extra}


def assistant(uid, blocks, ts, sid, **extra):
    return {"type": "assistant", "uuid": uid, "timestamp": ts, "cwd": CWD, "sessionId": sid,
            "message": {"role": "assistant", "content": blocks}, **extra}


def tool_use(uid, ts, sid):
    return assistant(uid, [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "index.html"}}], ts, sid)


def reply(uid, text, ts, sid, **extra):
    return assistant(uid, [{"type": "text", "text": text}], ts, sid, **extra)


def ai_title(text, sid):
    return {"type": "ai-title", "aiTitle": text, "sessionId": sid}


def codex_events(sid, *texts, cwd="/work/codexproj"):
    events = [{"type": "session_meta", "timestamp": "2026-11-01T09:00:00Z", "payload": {"id": sid, "cwd": cwd}}]
    for i, text in enumerate(texts):
        events.append({"type": "response_item", "timestamp": f"2026-11-01T09:{i:02d}:30Z",
                       "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}})
    return events


def chatgpt_raw(title, *messages):
    mapping = {}
    for i, (role, text) in enumerate(messages):
        mapping[f"n{i}"] = {"parent": f"n{i - 1}" if i else None, "message": {
            "id": f"m{i}", "author": {"role": role}, "create_time": 1_700_000_000.0 + i,
            "content": {"content_type": "text", "parts": [text]}}}
    return {"id": "conv-1", "title": title, "create_time": 1_700_000_000.0, "mapping": mapping}


# --- seeding ----------------------------------------------------------------------------------

def to_legacy(db):
    """Rewind to what the pre-enrichment ingest() left: path title, no nuul_title, no kind and no agent_id."""
    with db.cursor() as c:
        c.execute("UPDATE conversations SET title=meta->'nuul_title'->>'previous', meta=meta - 'nuul_title' "
                  "WHERE meta ? 'nuul_title'")
        c.execute("UPDATE messages SET meta = meta #- '{nuul_sync,kind}' #- '{nuul_sync,agent_id}'")
    db.commit()


def seed(db, archive_root, make_envelope, legacy=True):
    """Session A: a main file (ai-title) and later a subagent file, so the conversation's own archive pointer is the
    subagent file. Session B: one file without title events. 7 rows, 3 archive files."""
    main_a = make_envelope("claude_code", [
        user("a-u1", "Bitte prüfe die Startseite.", "2026-11-01T10:00:00Z", "sess-a"),
        tool_use("a-a1", "2026-11-01T10:00:05Z", "sess-a"),
        reply("a-a2", "Die Startseite ist in Ordnung.", "2026-11-01T10:00:10Z", "sess-a"),
        ai_title("Audit der Startseite", "sess-a")], source_id="sess-a")
    sidechain = {"isSidechain": True, "agentId": "agent-7"}
    sub_a = make_envelope("claude_code", [
        user("a-s1", "Suche die Datei styles.css.", "2026-11-01T10:30:00Z", "sess-a", **sidechain),
        reply("a-s2", "Gefunden.", "2026-11-01T10:30:05Z", "sess-a", **sidechain)], source_id="sess-a")
    env_b = make_envelope("claude_code", [
        user("b-u1", "Wie läuft der Build?", "2026-11-01T11:00:00Z", "sess-b"),
        reply("b-a1", "Grün.", "2026-11-01T11:00:05Z", "sess-b")], source_id="sess-b")
    receipts = [ingest(db, envelope, archive_root) for envelope in (main_a, sub_a, env_b)]
    if legacy:
        to_legacy(db)
    return SimpleNamespace(main_a=receipts[0]["archive"], sub_a=receipts[1]["archive"], b=receipts[2]["archive"],
                           key_a=receipts[0]["source_key"], key_b=receipts[2]["source_key"])


def state(db):
    """Full rows of conversations and messages (meta, title, updated_at included)."""
    with db.cursor() as c:
        c.execute("SELECT to_jsonb(c) FROM conversations c ORDER BY id")
        conversations = [r[0] for r in c.fetchall()]
        c.execute("SELECT to_jsonb(m) FROM messages m ORDER BY id")
        messages = [r[0] for r in c.fetchall()]
    db.commit()
    return conversations, messages


def files_under(root):
    return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns, p.stat().st_size) for p in Path(root).rglob("*"))


def conversation_id(db, source_key):
    with db.cursor() as c:
        c.execute("SELECT id::text FROM conversations WHERE meta->'nuul_sync'->>'source_key'=%s", (source_key,))
        found = c.fetchone()[0]
    db.commit()
    return found


def flip_a_byte(path):
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0x01
    path.write_bytes(bytes(data))


# --- the report -------------------------------------------------------------------------------

def test_dry_run_reports_counts_and_changes_nothing(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    rows_before, files_before = state(db), files_under(archive_root)

    report = enrich_backfill(db, archive_root)

    assert set(report) == REPORT_KEYS
    assert report["conversations"] == 2
    assert report["messages_seen"] == 7
    assert set(report["by_kind"]) == set(KINDS)
    assert report["by_kind"] == {"human": 2, "assistant": 2, "thinking": 0, "tool_call": 1, "tool_result": 0,
                                 "system": 0, "internal": 0, "subagent": 2}
    assert sum(report["by_kind"].values()) == report["messages_seen"]
    assert report["kind_changes"] == 7 and report["unchanged"] == 0  # no row has a kind yet
    assert report["null_kind"] == 0 and report["skipped_unverified"] == 0
    assert report["skipped_reasons"] == {} and report["skipped_examples"] == {}
    assert report["titles_skipped_unverified"] == {"count": 0, "conversation_ids": []}
    assert report["title_changes"] == {"ai-title": 1, "first-human": 1}
    assert report["codex_human_samples"] == []
    assert sorted(report["human_samples"]["claude_code"]) == ["Bitte prüfe die Startseite.", "Wie läuft der Build?"]
    json.dumps(report)  # the CLI prints it
    # Nothing was written: not one column of any conversation or message row, and nothing under the archive root.
    assert state(db) == rows_before
    assert files_under(archive_root) == files_before
    assert not (archive_root / "PAUSE").exists()


def test_a_second_look_after_the_data_is_current_finds_nothing_to_do(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope, legacy=False)  # what ingest() writes today

    report = enrich_backfill(db, archive_root)

    assert report["messages_seen"] == 7
    assert report["kind_changes"] == 0 and report["unchanged"] == 7
    assert report["title_changes"] == {}
    assert report["skipped_unverified"] == 0 and report["null_kind"] == 0


def test_dry_run_opens_a_read_only_transaction_and_only_reads(db, archive_root, make_envelope):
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
        enrich_backfill(conn, archive_root)
    finally:
        conn.close()

    assert sink.statements[0] == "SET TRANSACTION READ ONLY"
    assert all(re.match(r"(SET TRANSACTION READ ONLY|DECLARE|SELECT|WITH)\b", s) for s in sink.statements), sink.statements
    assert not any(re.search(r"\b(INSERT|UPDATE|DELETE|TRUNCATE|LOCK)\b", s) for s in sink.statements)
    assert not any("advisory" in s for s in sink.statements)


def test_apply_is_not_built_yet(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    rows_before = state(db)

    with pytest.raises(NotImplementedError, match="apply is implemented in the next task"):
        enrich_backfill(db, archive_root, apply=True)

    assert state(db) == rows_before


# --- titles ------------------------------------------------------------------------------------

def test_title_candidates_span_all_archive_files(db, archive_root, make_envelope):
    # Two main-thread files of one session with disjoint messages; only the older one carries the ai-title.
    older = make_envelope("claude_code", [
        user("s-u1", "Bitte prüfe die Startseite.", "2026-10-30T10:00:00Z", "sess-s"),
        reply("s-a1", "Erledigt.", "2026-10-30T10:00:05Z", "sess-s"),
        ai_title("Audit der Startseite", "sess-s")], source_id="sess-s")
    newer = make_envelope("claude_code", [
        user("s-u2", "Und jetzt die Unterseiten.", "2026-11-02T10:00:00Z", "sess-s"),
        reply("s-a2", "Auch erledigt.", "2026-11-02T10:00:05Z", "sess-s")], source_id="sess-s")
    first, second = ingest(db, older, archive_root), ingest(db, newer, archive_root)
    to_legacy(db)
    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync'->>'archive' FROM conversations")
        assert c.fetchone()[0] == second["archive"]  # the conversation points at the file WITHOUT the ai-title
        c.execute("SELECT DISTINCT meta->'nuul_sync'->>'archive' FROM messages")
        assert {r[0] for r in c.fetchall()} == {first["archive"], second["archive"]}
    db.commit()

    report = enrich_backfill(db, archive_root)

    assert report["conversations"] == 1 and report["messages_seen"] == 4
    assert report["title_changes"] == {"ai-title": 1}  # from the first file; the second alone would give first-human


def test_subagent_file_does_not_hide_the_title_event_of_the_main_file(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync'->>'archive' FROM conversations WHERE meta->'nuul_sync'->>'source_key'=%s", (paths.key_a,))
        assert c.fetchone()[0] == paths.sub_a  # the subagent file synced last, it has no title event
    db.commit()

    report = enrich_backfill(db, archive_root, source_keys=[paths.key_a])

    assert report["conversations"] == 1 and report["messages_seen"] == 5
    assert report["by_kind"]["subagent"] == 2
    assert report["title_changes"] == {"ai-title": 1}


def test_manual_titles_are_never_planned_for_change(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    with db.cursor() as c:  # a person renamed A before provenance existed
        c.execute("UPDATE conversations SET title='Mein Titel' WHERE meta->'nuul_sync'->>'source_key'=%s", (paths.key_a,))
    db.commit()

    assert enrich_backfill(db, archive_root)["title_changes"] == {"first-human": 1}  # only B

    # B got its automatic title (with nuul_title.title) from the sync and was renamed afterwards.
    seed_b = make_envelope("claude_code", [user("c-u1", "Wie läuft der Build?", "2026-11-01T11:00:00Z", "sess-c")], source_id="sess-c")
    ingest(db, seed_b, archive_root)
    with db.cursor() as c:
        c.execute("UPDATE conversations SET title='Umbenannt' WHERE meta->'nuul_title'->>'title'='Wie läuft der Build?'")
        assert c.rowcount == 1
        c.execute("UPDATE messages SET meta = meta #- '{nuul_sync,kind}' WHERE meta->'nuul_sync'->>'source_id'='c-u1'")
    db.commit()

    assert enrich_backfill(db, archive_root)["title_changes"] == {"first-human": 1}  # still only B of the first two


def test_web_provider_conversations_get_kinds_but_never_a_title(db, archive_root, make_envelope):
    own = "Kabbalistische Quersummen Erklärung"
    raw = chatgpt_raw(own, ("user", "Was ist eine Quersumme?"), ("assistant", "Die Summe der Ziffern."), ("system", "Kontext"))
    ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)
    to_legacy(db)
    rows_before = state(db)

    report = enrich_backfill(db, archive_root)

    assert report["conversations"] == 1 and report["messages_seen"] == 3
    assert report["by_kind"]["human"] == 1 and report["by_kind"]["assistant"] == 1 and report["by_kind"]["system"] == 1
    assert report["kind_changes"] == 3
    assert report["title_changes"] == {}  # counted as no title change: the source's own title stays
    assert report["human_samples"] == {"chatgpt": ["Was ist eine Quersumme?"]}
    assert state(db) == rows_before


# --- verification ------------------------------------------------------------------------------

def test_tampered_archive_is_skipped_not_changed(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    flip_a_byte(archive_root / paths.main_a)
    tampered = (archive_root / paths.main_a).read_bytes()
    rows_before = state(db)

    report = enrich_backfill(db, archive_root)  # does not raise: the damage is reported

    assert report["skipped_unverified"] == 3  # a-u1, a-a1, a-a2 point at the tampered file
    assert report["null_kind"] == 3  # legacy rows without a kind that stay without one
    assert report["messages_seen"] == 4 and sum(report["by_kind"].values()) == 4
    assert report["kind_changes"] == 4 and report["unchanged"] == 0  # only verified rows are ever counted as changes
    assert report["by_kind"]["human"] == 1 and report["by_kind"]["tool_call"] == 0  # none of the tampered rows
    # R15: A has an unverified file, so it gets NO title change at all (before: a fallback title from the subagent file
    # alone, which would have replaced the path with a worse title than the ai-title in the tampered file). Only B.
    assert report["title_changes"] == {"first-human": 1}
    assert report["skipped_reasons"] == {"archive checksum mismatch": 3}
    assert report["skipped_examples"] == {"archive checksum mismatch": [paths.main_a]}
    assert report["titles_skipped_unverified"] == {"count": 1, "conversation_ids": [conversation_id(db, paths.key_a)]}
    assert state(db) == rows_before
    assert (archive_root / paths.main_a).read_bytes() == tampered  # nothing "repaired" under the archive root


@pytest.mark.parametrize("damage,reason", [("deleted", "archive file unreadable"), ("truncated", "archive checksum mismatch")])
def test_unreadable_archive_is_skipped(db, archive_root, make_envelope, damage, reason):
    paths = seed(db, archive_root, make_envelope)
    target = archive_root / paths.sub_a
    if damage == "deleted":
        target.unlink()
    else:
        target.write_bytes(target.read_bytes()[:100])

    report = enrich_backfill(db, archive_root)

    assert report["skipped_unverified"] == 2 and report["null_kind"] == 2
    assert report["messages_seen"] == 5 and report["by_kind"]["subagent"] == 0
    # R15: the main file is intact, but A has an unverified file, so A keeps its title; only B changes.
    assert report["title_changes"] == {"first-human": 1}
    assert report["skipped_reasons"] == {reason: 2} and report["skipped_examples"] == {reason: [paths.sub_a]}
    assert report["titles_skipped_unverified"]["count"] == 1


def test_checksum_valid_but_unusable_file_and_unsafe_reference_are_skipped(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    junk = b"not json at all"
    sha = hashlib.sha256(junk).hexdigest()
    (archive_root / sha[:2]).mkdir(exist_ok=True)
    (archive_root / sha[:2] / f"{sha}.json").write_bytes(junk)
    with db.cursor() as c:
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,archive}',to_jsonb(%s::text)) "
                  "WHERE meta->'nuul_sync'->>'source_id'='b-u1'", (f"{sha[:2]}/{sha}.json",))
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,archive}',to_jsonb(%s::text)) "
                  "WHERE meta->'nuul_sync'->>'source_id'='b-a1'", ("../../etc/passwd",))
        c.execute("UPDATE messages SET meta=meta #- '{nuul_sync,archive}' WHERE meta->'nuul_sync'->>'source_id'='a-s1'")
    db.commit()

    report = enrich_backfill(db, archive_root)

    assert report["skipped_unverified"] == 3
    assert report["messages_seen"] == 4 and report["null_kind"] == 3  # a-u1, a-a1, a-a2 and a-s2 still verify
    # R15: B has no verified file at all and A has a row without a file reference: no title change for either.
    assert report["title_changes"] == {}
    assert report["skipped_reasons"] == {"archive file unreadable": 1, "bad archive reference": 2}
    assert report["skipped_examples"]["archive file unreadable"] == [f"{sha[:2]}/{sha}.json"]
    assert sorted(report["skipped_examples"]["bad archive reference"]) == ["(none)", "../../etc/passwd"]
    assert report["titles_skipped_unverified"]["count"] == 2


def test_locally_edited_message_is_skipped(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    with db.cursor() as c:  # content no longer matches meta.nuul_sync.content_hash
        c.execute("UPDATE messages SET content='Lokal bearbeitet.' WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
    db.commit()
    rows_before = state(db)

    report = enrich_backfill(db, archive_root)

    assert report["skipped_unverified"] == 1 and report["null_kind"] == 1
    assert report["messages_seen"] == 6 and sum(report["by_kind"].values()) == 6
    assert report["by_kind"]["human"] == 1  # b-u1 only
    # R15: the file itself verifies, but one of A's rows does not, so A is left alone.
    assert report["title_changes"] == {"first-human": 1}
    assert report["skipped_reasons"] == {"content edited locally": 1}
    assert report["titles_skipped_unverified"]["count"] == 1
    assert state(db) == rows_before


def test_source_key_mismatch_is_skipped(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    with db.cursor() as c:  # the row claims another source than the archive file it points at
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,source_key}','\"deadbeef\"') "
                  "WHERE meta->'nuul_sync'->>'source_id'='b-u1'")
    db.commit()

    report = enrich_backfill(db, archive_root)

    assert report["skipped_unverified"] == 1 and report["messages_seen"] == 6
    assert report["skipped_reasons"] == {"source_key mismatch": 1}
    assert report["title_changes"] == {"ai-title": 1}  # B has an unverified row: no title change for B (R15)
    assert report["titles_skipped_unverified"]["count"] == 1


def test_null_kind_is_zero_for_clean_data(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)

    report = enrich_backfill(db, archive_root)

    assert report["null_kind"] == 0
    assert report["skipped_unverified"] == 0
    assert report["kind_changes"] + report["unchanged"] == report["messages_seen"] == 7


def test_source_key_filter_limits_the_scan(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)

    only_b = enrich_backfill(db, archive_root, source_keys=[paths.key_b])
    nothing = enrich_backfill(db, archive_root, source_keys=[])

    assert (only_b["conversations"], only_b["messages_seen"], only_b["title_changes"]) == (1, 2, {"first-human": 1})
    assert (nothing["conversations"], nothing["messages_seen"], nothing["by_kind"]["human"]) == (0, 0, 0)


def test_row_not_in_archive_and_row_hash_mismatch_have_their_own_reasons(db, archive_root, make_envelope):
    seed(db, archive_root, make_envelope)
    with db.cursor() as c:
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,source_id}','\"ghost\"') "
                  "WHERE meta->'nuul_sync'->>'source_id'='a-u1'")
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,content_hash}','\"0000\"') "
                  "WHERE meta->'nuul_sync'->>'source_id'='a-a1'")
    db.commit()

    report = enrich_backfill(db, archive_root)

    assert report["skipped_reasons"] == {"content hash differs": 1, "message not in archive": 1}
    assert report["skipped_unverified"] == 2 and report["messages_seen"] == 5


def test_skip_examples_are_distinct_archive_refs_capped_at_five_per_reason(db, archive_root, make_envelope):
    refs = []
    for i in range(12):
        receipt = ingest(db, make_envelope("claude_code", [user(f"x{i}-u1", f"Frage {i}", "2026-11-01T10:00:00Z", f"sx-{i}")],
                                           source_id=f"sx-{i}"), archive_root)
        refs.append(receipt["archive"])
        flip_a_byte(archive_root / receipt["archive"])
    to_legacy(db)

    report = enrich_backfill(db, archive_root)

    assert report["skipped_reasons"] == {"archive checksum mismatch": 12}
    examples = report["skipped_examples"]["archive checksum mismatch"]
    assert len(examples) == 5 and len(set(examples)) == 5 and set(examples) <= set(refs)
    assert report["titles_skipped_unverified"]["count"] == 12
    ids = report["titles_skipped_unverified"]["conversation_ids"]
    assert len(ids) == 10 and len(set(ids)) == 10  # the list is capped, the count is not


def test_conversation_with_unverified_evidence_still_gets_its_kinds(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    flip_a_byte(archive_root / paths.sub_a)  # A's subagent file; its main file and B are fine

    report = enrich_backfill(db, archive_root, source_keys=[paths.key_a])

    assert report["messages_seen"] == 3 and report["by_kind"]["human"] == 1 and report["by_kind"]["tool_call"] == 1
    assert report["title_changes"] == {}  # no title change, but the 3 verified rows count as kind changes
    assert report["kind_changes"] == 3
    assert report["titles_skipped_unverified"] == {"count": 1, "conversation_ids": [conversation_id(db, paths.key_a)]}


def test_web_provider_with_unverified_row_is_not_counted_as_a_withheld_title(db, archive_root, make_envelope):
    raw = chatgpt_raw("Eigener Titel", ("user", "Frage?"), ("assistant", "Antwort."))
    receipt = ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)
    to_legacy(db)
    flip_a_byte(archive_root / receipt["archive"])

    report = enrich_backfill(db, archive_root)

    assert report["skipped_unverified"] == 2
    assert report["titles_skipped_unverified"] == {"count": 0, "conversation_ids": []}  # it never gets a title anyway


def test_non_string_archive_title_does_not_abort_the_run(db, archive_root, make_envelope):
    paths = seed(db, archive_root, make_envelope)
    from scripts.nuul_sync.archive import archive as store

    payload = json.loads((archive_root / paths.b).read_bytes())
    payload["title"] = ["not", "a", "string"]  # checksum-valid file, unhashable title
    odd = store(archive_root, payload)
    with db.cursor() as c:
        c.execute("UPDATE messages SET meta=jsonb_set(meta,'{nuul_sync,archive}',to_jsonb(%s::text)) "
                  "WHERE meta->'nuul_sync'->>'source_key'=%s", (odd, paths.key_b))
    db.commit()

    report = enrich_backfill(db, archive_root)  # must not raise

    assert report["messages_seen"] == 7 and report["skipped_unverified"] == 0
    # The title is coerced to None, so B's stored path title no longer looks legacy: B is treated as manual and kept.
    assert report["title_changes"] == {"ai-title": 1}


# --- human samples (R9) --------------------------------------------------------------------------

def test_human_samples_are_per_provider_distinct_and_capped_at_20(db, archive_root, make_envelope):
    texts = [f"Codex Frage {i:02d}\nZweite Zeile {i}" for i in range(25)]
    texts += ["Codex Frage 00\nAnderer Rest", "x" * 150, "<task-notification>Job fertig</task-notification>",
              "# AGENTS.md instructions for /work/codexproj\n\nLies das."]  # the last one is injected: kind system
    ingest(db, make_envelope("codex", codex_events("cx-1", *texts), source_id="cx-1"), archive_root)
    ingest(db, make_envelope("claude_code", [
        user("c-u1", "<bash-input>ls -la</bash-input>", "2026-11-01T11:00:00Z", "sess-c"),
        user("c-u2", "Wie läuft der Build?\nUnd die Tests?", "2026-11-01T11:00:05Z", "sess-c")], source_id="sess-c"), archive_root)
    to_legacy(db)

    report = enrich_backfill(db, archive_root)

    samples = report["human_samples"]
    assert set(samples) == {"codex", "claude_code"}
    assert report["codex_human_samples"] == samples["codex"]
    assert len(samples["codex"]) == 20 and len(set(samples["codex"])) == 20  # capped, distinct
    assert all("\n" not in line and 0 < len(line) <= 100 for line in samples["codex"])
    # Likely harness leaks are shown first, so the reviewer sees them even among thousands of ordinary turns.
    assert "<task-notification>Job fertig</task-notification>" in samples["codex"]
    assert not any(line.startswith("# AGENTS.md") for line in samples["codex"])  # classified system, not human
    assert sorted(samples["claude_code"]) == ["<bash-input>ls -la</bash-input>", "Wie läuft der Build?"]


def test_human_samples_are_deterministic(db, archive_root, make_envelope):
    texts = [f"Frage {i:02d}" for i in range(40)]
    ingest(db, make_envelope("codex", codex_events("cx-1", *texts), source_id="cx-1"), archive_root)

    first = enrich_backfill(db, archive_root)["human_samples"]["codex"]
    second = enrich_backfill(db, archive_root)["human_samples"]["codex"]

    assert first == second and len(first) == 20


# --- the CLI -------------------------------------------------------------------------------------

def test_cli_keeps_reclassify_internal_as_the_default():
    args = build_parser().parse_args([])
    assert (args.task, args.apply, args.source_key) == ("reclassify-internal", False, None)
    assert build_parser().parse_args(["--apply"]).task == "reclassify-internal"  # the existing invocation
    assert build_parser().parse_args(["--archive-root", "/x"]).archive_root == Path("/x")
    assert build_parser().parse_args(["reclassify-internal"]).task == "reclassify-internal"


def test_cli_selects_enrich_with_apply_and_source_keys():
    args = build_parser().parse_args(["enrich", "--apply", "--source-key", "k1", "--source-key", "k2"])
    assert (args.task, args.apply, args.source_key) == ("enrich", True, ["k1", "k2"])
    assert build_parser().parse_args(["--apply", "enrich"]).task == "enrich"  # option order is free
    assert build_parser().parse_args(["enrich"]).apply is False
    with pytest.raises(SystemExit):
        build_parser().parse_args(["no-such-task"])


class _Conn:
    closed = False

    def close(self):
        self.closed = True


def test_main_dispatches_without_touching_a_database(monkeypatch, capsys):
    import psycopg2

    calls = []
    conn = _Conn()
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@nowhere/agentic_test_none")
    monkeypatch.setattr(psycopg2, "connect", lambda url: conn)
    monkeypatch.setattr(maintenance, "reclassify_internal", lambda *a, **k: calls.append(("reclassify", a, k)) or {"candidates": 0})
    monkeypatch.setattr(maintenance, "enrich_backfill", lambda *a, **k: calls.append(("enrich", a, k)) or {"conversations": 0})

    maintenance.main([])  # no subcommand: exactly the old invocation
    assert calls[-1] == ("reclassify", (conn, Path("/media_storage/source_archive"), False, None), {})
    assert json.loads(capsys.readouterr().out) == {"candidates": 0}

    maintenance.main(["enrich", "--archive-root", "/a", "--source-key", "k1"])
    assert calls[-1] == ("enrich", (conn, Path("/a"), False, ["k1"]), {})
    assert json.loads(capsys.readouterr().out) == {"conversations": 0}
    assert conn.closed
