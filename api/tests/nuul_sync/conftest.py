"""
Fixtures for the nuul_sync write-path tests.

Run through scripts/pi-pytest.sh: DATABASE_URL then points at a throwaway
database agentic_test_<hex> that the script creates and drops. The `db` fixture
refuses any other database, so a stray run can never write to the live one.
Seed data with SQL, never through POST /api/messages.
"""
import os
from urllib.parse import urlparse

import pytest

SCRATCH_PREFIX = "agentic_test_"


@pytest.fixture
def db():
    """psycopg2 connection to the scratch database, with conversations and messages emptied.

    Not autouse: test files that do not request it run against any database.
    The connection is not in autocommit mode, like the one the sync CLI opens,
    so `with conn:` inside ingest() commits as it does in production.
    """
    import psycopg2

    url = os.environ.get("DATABASE_URL", "")
    name = urlparse(url).path.lstrip("/")
    if not name.startswith(SCRATCH_PREFIX):
        # Checked before connecting: nothing touches a non-scratch database.
        pytest.fail(f"refusing to write outside a scratch database ({SCRATCH_PREFIX}*), got {name!r}")

    conn = psycopg2.connect(url)
    try:
        with conn.cursor() as c:
            c.execute("SELECT current_database()")
            actual = c.fetchone()[0]
        if not actual.startswith(SCRATCH_PREFIX):
            conn.rollback()
            pytest.fail(f"refusing to write outside a scratch database ({SCRATCH_PREFIX}*), connected to {actual!r}")
        with conn.cursor() as c:
            c.execute("TRUNCATE conversations, messages CASCADE")
        conn.commit()
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def archive_root(tmp_path):
    """An existing, empty directory standing in for the nuul archive root."""
    root = tmp_path / "archive"
    root.mkdir()
    return root


@pytest.fixture
def make_envelope():
    """Build an envelope through the real normalizer, so tests see the real shape.

    `events` is the raw payload handed to normalize(): a list of records for
    codex, claude_code and claude_cowork. For chatgpt and claude the raw
    payload is a dict and is passed through unchanged.
    """
    from scripts.nuul_sync.normalize import normalize

    def _make(provider, events, source_id="sess-1", workspace="ws"):
        return normalize(provider, workspace, events, source_id=source_id)

    return _make
