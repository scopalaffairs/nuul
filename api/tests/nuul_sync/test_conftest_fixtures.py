"""Proves the nuul_sync fixtures work. Needs the scratch DB, see scripts/pi-pytest.sh."""
import uuid


def test_make_envelope_has_the_real_shape(make_envelope):
    events = [{
        "type": "user", "uuid": "u1", "timestamp": "2026-11-01T10:00:00Z", "cwd": "/work",
        "message": {"role": "user", "content": "hello"},
    }]
    env = make_envelope("claude_code", events)

    assert env["version"] == 1
    assert env["provider"] == "claude_code"
    assert env["workspace"] == "ws"
    assert env["source_id"] == "sess-1"
    assert env["title"] == "/work"
    assert env["raw"] == events
    assert set(env["coverage"]) >= {"history_complete", "media_complete", "unknown_types"}

    (msg,) = env["messages"]
    assert msg["source_id"] == "u1"
    assert msg["role"] == "user"
    assert msg["content"] == "hello"
    assert msg["order"] == 0
    assert msg["assets"] == []


def test_make_envelope_takes_source_id_and_workspace(make_envelope):
    env = make_envelope("codex", [], source_id="abc", workspace="other")
    assert (env["source_id"], env["workspace"]) == ("abc", "other")


def test_archive_root_is_an_empty_directory(archive_root):
    assert archive_root.is_dir()
    assert list(archive_root.iterdir()) == []


def test_db_is_a_scratch_database_and_starts_empty(db):
    with db.cursor() as c:
        c.execute("SELECT current_database()")
        assert c.fetchone()[0].startswith("agentic_test_")
        c.execute("SELECT (SELECT count(*) FROM conversations), (SELECT count(*) FROM messages)")
        assert c.fetchone() == (0, 0)
        # Leave a row behind, committed, for the next test to find truncated.
        cid = str(uuid.uuid4())
        c.execute("INSERT INTO conversations(id, session_id, title) VALUES (%s, %s, %s)", (cid, f"test_{cid}", "left behind"))
        c.execute(
            "INSERT INTO messages(id, conversation_id, role, content, message_type) VALUES (%s, %s, 'user', 'x', 'text')",
            (str(uuid.uuid4()), cid),
        )
    db.commit()


def test_db_is_truncated_before_each_test(db):
    with db.cursor() as c:
        c.execute("SELECT (SELECT count(*) FROM conversations), (SELECT count(*) FROM messages)")
        assert c.fetchone() == (0, 0)
