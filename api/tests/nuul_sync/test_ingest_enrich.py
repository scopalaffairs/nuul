"""ingest() writes message kind and automatic titles, and they survive every later sync.

Needs the scratch DB, see scripts/pi-pytest.sh. Rows are seeded through ingest() and SQL only.
"""
import copy
import hashlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.nuul_sync.archive import encoded
from scripts.nuul_sync.enrich import enrich_envelope
from scripts.nuul_sync.ingest import advisory_key, ingest
from scripts.nuul_sync.ingest import main as ingest_cli

CWD = "/work/site"
SID = "sess-1"
FALLBACK = "site · 2026-11-01"


# --- event builders (Claude Code transcript records) -----------------------------------------

def user(uid, text, ts, **extra):
    return {"type": "user", "uuid": uid, "timestamp": ts, "cwd": CWD, "sessionId": SID,
            "message": {"role": "user", "content": text}, **extra}


def assistant(uid, blocks, ts, **extra):
    return {"type": "assistant", "uuid": uid, "timestamp": ts, "cwd": CWD, "sessionId": SID,
            "message": {"role": "assistant", "content": blocks}, **extra}


def tool_use(uid, ts):
    return assistant(uid, [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "index.html"}}], ts)


def text_reply(uid, text, ts):
    return assistant(uid, [{"type": "text", "text": text}], ts)


def ai_title(text):
    return {"type": "ai-title", "aiTitle": text, "sessionId": SID}


def custom_title(text):
    return {"type": "custom-title", "customTitle": text, "sessionId": SID}


def session_events(*extra):
    """A short main-thread session: a human turn, a tool call, an assistant reply, then `extra` records."""
    return [user("u1", "Bitte prüfe die Startseite.", "2026-11-01T10:00:00Z"),
            tool_use("a1", "2026-11-01T10:00:05Z"),
            text_reply("a2", "Die Startseite ist in Ordnung.", "2026-11-01T10:00:10Z"),
            *extra]


# --- database helpers ------------------------------------------------------------------------

def conversation(db):
    """(title, meta) of the single conversation."""
    with db.cursor() as c:
        c.execute("SELECT title, meta FROM conversations")
        (row,) = c.fetchall()
    db.commit()
    return row


def kinds(db):
    """{source message id: kind} of every stored message (None where no kind was written)."""
    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync'->>'source_id', meta->'nuul_sync'->>'kind' FROM messages")
        rows = dict(c.fetchall())
    db.commit()
    return rows


def snapshot(db):
    """Everything this task is allowed to touch, to compare two states."""
    title, meta = conversation(db)
    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync'->>'source_id', content, meta->'nuul_sync' FROM messages ORDER BY 1")
        messages = c.fetchall()
    db.commit()
    return {"title": title, "nuul_title": meta.get("nuul_title"), "messages": messages}


def counts(receipt):
    return {k: receipt[k] for k in ("inserted", "updated", "unchanged", "conflicts")}


# --- insert ----------------------------------------------------------------------------------

def test_insert_writes_kind_title_and_provenance(db, archive_root, make_envelope):
    envelope = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)

    receipt = ingest(db, envelope, archive_root)

    assert counts(receipt) == {"inserted": 3, "updated": 0, "unchanged": 0, "conflicts": 0}
    assert kinds(db) == {"u1": "human", "a1": "tool_call", "a2": "assistant"}
    title, meta = conversation(db)
    assert title == "Audit der Startseite"
    assert meta["nuul_title"]["source"] == "ai-title"
    assert meta["nuul_title"]["previous"] == CWD  # the legacy path title the sync would have written
    assert meta["nuul_title"]["title"] == "Audit der Startseite"
    assert meta["nuul_title"]["recency"] > 0
    assert meta["nuul_sync"]["source_key"] == receipt["source_key"]  # nuul_sync stays beside it, untouched


def test_insert_without_title_events_uses_the_first_human_turn(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)

    title, meta = conversation(db)
    assert title == "Bitte prüfe die Startseite."
    assert meta["nuul_title"]["source"] == "first-human"


def test_insert_writes_subagent_kind_and_agent_id(db, archive_root, make_envelope):
    events = [user("s1", "Suche die Datei.", "2026-11-01T10:00:00Z", isSidechain=True, agentId="agent-7"),
              text_reply("s2", "Gefunden.", "2026-11-01T10:00:05Z") | {"isSidechain": True, "agentId": "agent-7"}]
    ingest(db, make_envelope("claude_code", events, source_id=SID), archive_root)

    with db.cursor() as c:
        c.execute("SELECT meta->'nuul_sync'->>'source_id', meta->'nuul_sync'->>'kind', meta->'nuul_sync'->>'agent_id' FROM messages")
        rows = {r[0]: r[1:] for r in c.fetchall()}
    db.commit()
    assert rows == {"s1": ("subagent", "agent-7"), "s2": ("subagent", "agent-7")}


def test_agent_id_is_absent_for_other_kinds(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)

    with db.cursor() as c:
        c.execute("SELECT count(*) FROM messages WHERE meta->'nuul_sync' ? 'agent_id'")
        assert c.fetchone()[0] == 0
    db.commit()


def test_internal_messages_get_kind_internal(db, archive_root, make_envelope):
    blob = {"type": "api-request-blob", "uuid": "b1", "timestamp": "2026-11-01T09:59:00Z", "sessionId": SID,
            "hash": "h1", "message": {"role": "user", "content": "cached system prompt"}}
    envelope = make_envelope("claude_code", [blob, *session_events()], source_id=SID)

    ingest(db, envelope, archive_root)

    assert kinds(db)["api-request-blob:h1"] == "internal"


# --- re-ingest -------------------------------------------------------------------------------

def test_reingest_same_envelope_changes_nothing(db, archive_root, make_envelope):
    envelope = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)
    ingest(db, envelope, archive_root)
    before = snapshot(db)

    receipt = ingest(db, copy.deepcopy(envelope), archive_root)

    assert counts(receipt) == {"inserted": 0, "updated": 0, "unchanged": 3, "conflicts": 0}
    assert snapshot(db) == before


def test_subagent_envelope_does_not_downgrade_title(db, archive_root, make_envelope):
    main = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)
    ingest(db, main, archive_root)
    # Same sessionId, only sidechain events, newer than the main file, and no title event of its own.
    sidechain = {"isSidechain": True, "agentId": "agent-7"}
    sub = make_envelope("claude_code", [
        user("s1", "Suche die Datei styles.css.", "2026-11-02T08:00:00Z", **sidechain),
        text_reply("s2", "Gefunden.", "2026-11-02T08:00:05Z") | sidechain,
    ], source_id=SID)

    receipt = ingest(db, sub, archive_root)

    assert counts(receipt) == {"inserted": 2, "updated": 0, "unchanged": 0, "conflicts": 0}
    title, meta = conversation(db)
    assert title == "Audit der Startseite"
    assert meta["nuul_title"]["source"] == "ai-title"
    assert kinds(db) == {"u1": "human", "a1": "tool_call", "a2": "assistant", "s1": "subagent", "s2": "subagent"}
    # Acceptance 3: a later sync of either stored file changes neither titles nor kinds.
    before = snapshot(db)
    for stored in (main, sub):
        assert ingest(db, copy.deepcopy(stored), archive_root)["inserted"] == 0
    assert snapshot(db) == before


def test_later_ai_title_improves_a_first_human_title(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)
    assert conversation(db)[0] == "Bitte prüfe die Startseite."

    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID), archive_root)

    title, meta = conversation(db)
    assert title == "Audit der Startseite"
    assert meta["nuul_title"]["source"] == "ai-title"
    assert meta["nuul_title"]["previous"] == CWD  # still the legacy title, not the first-human one


def test_a_lower_ranked_candidate_does_not_replace_a_better_title(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID), archive_root)

    # A later file of the same session without title events (a first-human candidate only).
    later = make_envelope("claude_code", [*session_events(), user("u2", "Danke.", "2026-11-02T10:00:00Z")], source_id=SID)
    ingest(db, later, archive_root)

    assert conversation(db)[0] == "Audit der Startseite"


def test_automatic_replacement_is_not_read_as_a_manual_rename(db, archive_root, make_envelope):
    # R10: title and meta['nuul_title']['title'] go out together, so the sync never sees its own write as a rename.
    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID), archive_root)

    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite"), custom_title("Relaunch Q4")),
                             source_id=SID), archive_root)
    title, meta = conversation(db)
    assert (title, meta["nuul_title"]["source"], meta["nuul_title"]["title"]) == ("Relaunch Q4", "custom-title", "Relaunch Q4")
    assert meta["nuul_title"]["previous"] == CWD  # survives every replacement

    # Same rank, new text, newer messages: still replaced, because the stored title is what the sync wrote.
    newer = [*session_events(ai_title("Audit der Startseite"), custom_title("Relaunch Q4 final")),
             user("u2", "Weiter.", "2026-11-02T10:00:00Z")]
    ingest(db, make_envelope("claude_code", newer, source_id=SID), archive_root)
    title, meta = conversation(db)
    assert (title, meta["nuul_title"]["title"]) == ("Relaunch Q4 final", "Relaunch Q4 final")


# --- manual titles ---------------------------------------------------------------------------

def test_manual_title_survives_sync(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID), archive_root)
    _, meta_before = conversation(db)
    with db.cursor() as c:
        c.execute("UPDATE conversations SET title=%s", ("Mein Titel",))  # a person renames it
    db.commit()

    # A later file carries a custom-title, which would replace an automatic ai-title.
    later = make_envelope("claude_code", [*session_events(ai_title("Audit der Startseite"), custom_title("Relaunch Q4")),
                                          user("u2", "Weiter.", "2026-11-02T10:00:00Z")], source_id=SID)
    receipt = ingest(db, later, archive_root)

    assert receipt["inserted"] == 1  # the sync itself went on
    title, meta = conversation(db)
    assert title == "Mein Titel"
    assert meta["nuul_title"] == meta_before["nuul_title"]  # provenance untouched too


def test_manual_title_survives_when_no_provenance_exists_and_differs_from_legacy(db, archive_root, make_envelope):
    # A conversation synced before this feature (no nuul_title) that a person already renamed.
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)
    with db.cursor() as c:
        c.execute("UPDATE conversations SET title=%s, meta=meta - 'nuul_title'", ("Eigener Name",))
    db.commit()

    ingest(db, make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID), archive_root)

    title, meta = conversation(db)
    assert title == "Eigener Name"
    assert "nuul_title" not in meta


def test_resync_upgrades_rows_synced_before_this_feature(db, archive_root, make_envelope):
    envelope = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)
    ingest(db, envelope, archive_root)
    with db.cursor() as c:  # rewind to the state the previous ingest() left: path title, no kind, no provenance
        c.execute("UPDATE conversations SET title=%s, meta=meta - 'nuul_title'", (CWD,))
        c.execute("UPDATE messages SET meta = meta #- '{nuul_sync,kind}'")
    db.commit()
    assert set(kinds(db).values()) == {None}

    receipt = ingest(db, copy.deepcopy(envelope), archive_root)

    assert counts(receipt) == {"inserted": 0, "updated": 0, "unchanged": 3, "conflicts": 0}
    assert kinds(db) == {"u1": "human", "a1": "tool_call", "a2": "assistant"}
    title, meta = conversation(db)
    assert title == "Audit der Startseite"
    assert meta["nuul_title"]["previous"] == CWD


# --- kind on every message path --------------------------------------------------------------

def test_kind_survives_the_update_path(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)
    edited = session_events()
    edited[0] = user("u1", "Bitte prüfe die Startseite und die Unterseiten.", "2026-11-01T10:00:00Z")

    receipt = ingest(db, make_envelope("claude_code", edited, source_id=SID), archive_root)

    assert counts(receipt) == {"inserted": 0, "updated": 1, "unchanged": 2, "conflicts": 0}
    assert kinds(db) == {"u1": "human", "a1": "tool_call", "a2": "assistant"}


def test_kind_survives_the_conflict_path(db, archive_root, make_envelope):
    ingest(db, make_envelope("claude_code", session_events(), source_id=SID), archive_root)
    with db.cursor() as c:  # a local edit the sync must preserve
        c.execute("UPDATE messages SET content=%s WHERE meta->'nuul_sync'->>'source_id'='u1'", ("Lokal bearbeitet.",))
    db.commit()
    edited = session_events()
    edited[0] = user("u1", "Bitte prüfe die Startseite und die Unterseiten.", "2026-11-01T10:00:00Z")

    receipt = ingest(db, make_envelope("claude_code", edited, source_id=SID), archive_root)

    assert counts(receipt) == {"inserted": 0, "updated": 0, "unchanged": 2, "conflicts": 1}
    assert kinds(db) == {"u1": "human", "a1": "tool_call", "a2": "assistant"}
    with db.cursor() as c:
        c.execute("SELECT content, meta->'nuul_sync'->'conflict' IS NOT NULL FROM messages WHERE meta->'nuul_sync'->>'source_id'='u1'")
        assert c.fetchone() == ("Lokal bearbeitet.", True)
    db.commit()


# --- archive ---------------------------------------------------------------------------------

def test_archive_bytes_are_not_enriched(db, archive_root, make_envelope):
    envelope = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)
    received = copy.deepcopy(envelope)

    receipt = ingest(db, envelope, archive_root)

    assert envelope == received  # ingest() did not mutate what it was handed
    raw_bytes = (Path(archive_root) / receipt["archive"]).read_bytes()
    assert raw_bytes == encoded(received)
    assert hashlib.sha256(raw_bytes).hexdigest() == Path(receipt["archive"]).stem  # still content-addressed
    archived = json.loads(raw_bytes)
    assert all("kind" not in m and "agent_id" not in m for m in archived["messages"])
    assert "nuul_title" not in archived and "kinds" not in archived and "candidates" not in archived


def test_nul_bytes_are_dropped_from_the_row_and_kept_in_the_archive(db, archive_root, make_envelope):
    envelope = make_envelope("claude_code", [user("u1", "vor\x00nach", "2026-12-15T13:00:00Z")], source_id=SID)

    receipt = ingest(db, envelope, archive_root)

    assert receipt["durable"] and receipt["inserted"] == 1
    with db.cursor() as c:
        c.execute("SELECT content FROM messages")
        assert c.fetchall() == [("vornach",)]
    archived = json.loads((Path(archive_root) / receipt["archive"]).read_bytes())
    assert archived["messages"][0]["content"] == "vor\x00nach"
    assert counts(ingest(db, envelope, archive_root)) == counts({"inserted": 0, "updated": 0, "unchanged": 1, "conflicts": 0})


# --- web providers ---------------------------------------------------------------------------

def chatgpt_raw(title, *messages):
    mapping = {}
    for i, (role, text) in enumerate(messages):
        mapping[f"n{i}"] = {"parent": f"n{i - 1}" if i else None, "message": {
            "id": f"m{i}", "author": {"role": role}, "create_time": 1_700_000_000.0 + i,
            "content": {"content_type": "text", "parts": [text]}}}
    return {"id": "conv-1", "title": title, "create_time": 1_700_000_000.0, "mapping": mapping}


def test_web_provider_keeps_its_own_title_and_gets_no_provenance(db, archive_root, make_envelope):
    own = "Kabbalistische Quersummen Erklärung"
    raw = chatgpt_raw(own, ("user", "Was ist eine Quersumme?"), ("assistant", "Die Summe der Ziffern."), ("system", "Kontext"))
    ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)

    title, meta = conversation(db)
    assert title == own
    assert "nuul_title" not in meta

    # A later sync with a new turn, and then a person's rename: the web title is never touched.
    longer = chatgpt_raw(own, ("user", "Was ist eine Quersumme?"), ("assistant", "Die Summe der Ziffern."),
                         ("system", "Kontext"), ("user", "Danke."))
    assert ingest(db, make_envelope("chatgpt", longer, source_id="conv-1"), archive_root)["inserted"] == 1
    with db.cursor() as c:
        c.execute("UPDATE conversations SET title=%s", ("Umbenannt",))
    db.commit()
    ingest(db, make_envelope("chatgpt", longer, source_id="conv-1"), archive_root)

    title, meta = conversation(db)
    assert title == "Umbenannt"
    assert "nuul_title" not in meta
    # Kind follows the role for web providers, as classify_kind does for them everywhere.
    assert kinds(db) == {"m0": "human", "m1": "assistant", "m2": "system", "m3": "human"}


def chatgpt_page(*messages):
    return {"conversation_id": "conv-1", "title": "Titel", "create_time": 1_700_000_000.0, "messages": list(messages),
            "page_info": {"has_previous_page": True}}


def chatgpt_message(n, role, content, **extra):
    return {"id": f"m{n}", "author": {"role": role}, "create_time": 1_700_000_000.0 + n, "content": content,
            "recipient": "all", "metadata": {"parent_id": f"m{n - 1}"}, **extra}


def test_chatgpt_pages_land_in_one_conversation_and_steps_are_no_prose(db, archive_root, make_envelope):
    def text(t):
        return {"content_type": "text", "parts": [t]}
    latest = chatgpt_page(
        chatgpt_message(3, "user", text("Und dann?")),
        chatgpt_message(4, "assistant", {"content_type": "thoughts", "thoughts": [{"summary": "S", "content": "Ich denke"}]}),
        chatgpt_message(5, "assistant", text("suche"), recipient="web.run"),
        chatgpt_message(6, "assistant", text("So.")))
    older = chatgpt_page(chatgpt_message(1, "user", text("Hallo")), chatgpt_message(2, "assistant", text("Hi")))

    ingest(db, make_envelope("chatgpt", latest), archive_root)
    assert ingest(db, make_envelope("chatgpt", older), archive_root)["inserted"] == 2

    with db.cursor() as c:
        c.execute("SELECT count(*) FROM conversations")
        assert c.fetchone()[0] == 1
        c.execute("SELECT content FROM messages ORDER BY created_at")
        assert [r[0] for r in c.fetchall()] == ["Hallo", "Hi", "Und dann?", "Ich denke", "suche", "So."]
    assert kinds(db) == {"m1": "human", "m2": "assistant", "m3": "human", "m4": "thinking", "m5": "tool_call", "m6": "assistant"}


def test_cli_exits_65_when_the_batch_itself_is_bad(db, archive_root, make_envelope, monkeypatch):
    envelope = make_envelope("chatgpt", chatgpt_page(chatgpt_message(1, "user", "Hallo")))
    envelope["messages"] *= 2
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(envelope).encode())))
    monkeypatch.setattr(sys, "argv", ["ingest", "--archive-root", str(archive_root)])
    with pytest.raises(SystemExit) as stopped:
        ingest_cli()
    assert stopped.value.code == 65


def test_web_provider_adoption_keeps_the_legacy_title(db, archive_root, make_envelope):
    with db.cursor() as c:  # an imported conversation that has not been synced yet
        c.execute("INSERT INTO conversations(id, session_id, title, meta) VALUES (%s, %s, %s, %s)",
                  ("00000000-0000-0000-0000-0000000000c1", "import_conv-1", "Mein importierter Titel",
                   json.dumps({"original_chatgpt_id": "conv-1"})))
    db.commit()
    raw = chatgpt_raw("Titel laut Quelle", ("user", "Hallo"), ("assistant", "Hi"))

    ingest(db, make_envelope("chatgpt", raw, source_id="conv-1"), archive_root)

    title, meta = conversation(db)
    assert title == "Mein importierter Titel"
    assert "nuul_title" not in meta
    assert "nuul_sync" in meta


# --- helpers ---------------------------------------------------------------------------------

def test_enrich_envelope_returns_kinds_and_candidates_without_mutating(make_envelope):
    envelope = make_envelope("claude_code", session_events(ai_title("Audit der Startseite")), source_id=SID)
    received = copy.deepcopy(envelope)

    result = enrich_envelope(envelope)

    assert envelope == received
    assert set(result) == {"kinds", "candidates"}
    assert result["kinds"] == {"u1": ("human", None), "a1": ("tool_call", None), "a2": ("assistant", None)}
    assert [c["source"] for c in result["candidates"]] == ["ai-title", "first-human", "fallback"]
    assert result["candidates"][-1]["text"] == FALLBACK


def test_advisory_key_is_the_signed_64_bit_prefix():
    assert advisory_key("0" * 64) == 0
    assert advisory_key("7fffffffffffffff" + "0" * 48) == 2**63 - 1
    assert advisory_key("8000000000000000" + "0" * 48) == -2**63
    assert advisory_key("f" * 64) == -1
    assert advisory_key("0000000000000010" + "f" * 48) == 16  # only the first 16 hex digits count
