"""
Note visibility: tool steps and harness noise are hidden from Timeline, Recent and
Search by default; ?include_steps=true brings them back.

A synced message carries meta['nuul_sync']['kind']. Kinds thinking, tool_call,
tool_result, system, internal and subagent are steps. Messages without a kind (web
imports, hand-written notes) and kinds human / assistant are dialogue and always visible.

Every message-reading branch of the three note views is exercised:
  /api/messages/by-date, /date-histogram (and its min/max bounds), /recent,
  /api/analytics/search: hybrid lexical sub-query, hybrid pgvector sub-query,
  hybrid -> enhanced SQL fallback (word prefix), quick, lexical, broad "newest" fallback.
The Qdrant branch is not covered on purpose: synced rows have no embeddings.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh. Rows are seeded with SQL, never through POST /api/messages
(it runs the ML pipeline in-process and OOM-kills pytest).
"""
import json
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

STEP_KINDS = ["tool_call", "tool_result", "thinking", "system", "internal", "subagent"]

# role is user/assistant for every kind on purpose: the search branches already filter
# role IN ('user','assistant'), so only the kind predicate can hide these rows.
STEP_ROLE = {
    "tool_call": "assistant",
    "thinking": "assistant",
    "tool_result": "user",
    "system": "user",
    "internal": "user",
    "subagent": "user",
}

# name -> (role, meta). All of them are dialogue and must stay visible.
VISIBLE_CASES = {
    "human": ("user", {"nuul_sync": {"kind": "human", "provider": "claude_code"}}),
    "assistant": ("assistant", {"nuul_sync": {"kind": "assistant", "provider": "claude_code"}}),
    "plain_note": ("user", {}),
    "null_meta": ("user", None),
    "nuul_sync_without_kind": ("user", {"nuul_sync": {"provider": "claude_code", "order": 3}}),
    "kind_is_json_null": ("user", {"nuul_sync": {"kind": None}}),
    "nuul_sync_is_scalar": ("user", {"nuul_sync": "legacy"}),
}

OLD = datetime(2020, 1, 2, 9, 0, 0)  # step rows: older than every visible row
NEW = datetime(2026, 3, 10, 9, 0, 0)  # visible rows


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def scratch_db():
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    # DELETE, not TRUNCATE: on a scratch database this small it is several times faster
    # (TRUNCATE rebuilds every index of every table it cascades to, two of them HNSW).
    with engine.begin() as c:
        c.execute(text("DELETE FROM messages"))
        c.execute(text("DELETE FROM conversations"))


def _run(sql, **params):
    from models import engine

    with engine.begin() as c:
        c.execute(text(sql), params)


def conversation(title="Reader fixture"):
    cid = str(uuid.uuid4())
    _run(
        "INSERT INTO conversations(id, session_id, title) VALUES (:id, :sid, :t)",
        id=cid, sid=f"test_{cid}", t=title,
    )
    return cid


INSERT_MESSAGE = (
    "INSERT INTO messages(id, conversation_id, role, content, message_type, meta, created_at) "
    "VALUES (:id, :c, :r, :content, 'text', CAST(:m AS jsonb), :at)"
)


def _row(conv_id, content, role, meta, created_at):
    return {
        "id": str(uuid.uuid4()), "c": conv_id, "r": role, "content": content,
        "m": None if meta is None else json.dumps(meta), "at": created_at,
    }


def messages(rows):
    """Insert (conv_id, content, role, meta, created_at) tuples in one transaction; return ids."""
    from models import engine

    params = [_row(*r) for r in rows]
    with engine.begin() as c:
        c.execute(text(INSERT_MESSAGE), params)
    return [p["id"] for p in params]


def token_for(name):
    """One unique, whole-word token per message: alphanumeric only, so the 'simple'
    full-text config keeps it as a single lexeme."""
    return "zq" + name.replace("_", "") + uuid.uuid4().hex[:6]


@pytest.fixture
def seeded():
    """One message per step kind and one per visible case, each with its own token.

    Returns {"steps": {kind: (id, token)}, "visible": {name: (id, token)}}.
    """
    conv = conversation()
    rows, labels = [], []
    for i, kind in enumerate(STEP_KINDS):
        token = token_for(kind)
        content = f"{kind} step content with the marker {token} somewhere inside"
        meta = {"nuul_sync": {"kind": kind, "provider": "claude_code", "order": i}}
        rows.append((conv, content, STEP_ROLE[kind], meta, OLD + timedelta(minutes=i)))
        labels.append(("steps", kind, token))
    for i, (name, (role, meta)) in enumerate(VISIBLE_CASES.items()):
        token = token_for(name)
        content = f"{name} dialogue content with the marker {token} somewhere inside"
        rows.append((conv, content, role, meta, NEW + timedelta(minutes=i)))
        labels.append(("visible", name, token))
    out = {"steps": {}, "visible": {}}
    for mid, (group, name, token) in zip(messages(rows), labels):
        out[group][name] = (mid, token)
    return out


# --- the surfaces under test -------------------------------------------------------------
# Each surface returns (rows, search_type) for a token. A row is whatever the endpoint
# returned for one message; "token present" means the token appears anywhere in the row.


def _extra(include_steps):
    return {"include_steps": "true"} if include_steps else {}


def surface_by_date(client, token, include_steps):
    r = client.get("/api/messages/by-date", params={"q": token, "limit": 500, **_extra(include_steps)})
    assert r.status_code == 200, r.text
    return r.json()["results"], None


def surface_recent(client, token, include_steps):
    # limit 50 is the maximum and the fixture holds at most 13 rows, so nothing is cut off
    r = client.get("/api/messages/recent", params={"limit": 50, **_extra(include_steps)})
    assert r.status_code == 200, r.text
    return r.json()["results"], None


def _search(client, token, include_steps, **params):
    r = client.get(
        "/api/analytics/search",
        params={"query": token, "limit": 50, **params, **_extra(include_steps)},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    return body["results"], body["search_type"]


def surface_search_hybrid_token(client, token, include_steps):
    """Whole token: the hybrid lexical sub-query (GIN index) answers."""
    return _search(client, token, include_steps, search_type="hybrid", semantic="false")


def surface_search_hybrid_prefix(client, token, include_steps):
    """Word prefix: hybrid finds nothing, the enhanced SQL fallback answers (the 'kabbal' case)."""
    return _search(client, token[:-3], include_steps, search_type="hybrid", semantic="false")


def surface_search_quick(client, token, include_steps):
    return _search(client, token, include_steps, search_type="quick")


def surface_search_lexical(client, token, include_steps):
    return _search(client, token, include_steps, search_type="lexical")


SURFACES = {
    "by-date": surface_by_date,
    "recent": surface_recent,
    "search-hybrid-token": surface_search_hybrid_token,
    "search-hybrid-prefix": surface_search_hybrid_prefix,
    "search-quick": surface_search_quick,
    "search-lexical": surface_search_lexical,
}
surfaces = pytest.mark.parametrize("surface", SURFACES.values(), ids=SURFACES.keys())

# What a positive hit on each search surface reports as search_type: pins which branch ran.
SEARCH_BRANCH = {
    "search-hybrid-token": "hybrid_rrf_search",
    "search-hybrid-prefix": "enhanced_global_search",
    "search-quick": "enhanced_global_search",
    "search-lexical": "enhanced_global_search",
}


def hits(rows, token):
    return [row for row in rows if token in json.dumps(row)]


# --- behaviour ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", STEP_KINDS)
@surfaces
def test_step_kinds_are_hidden_by_default_everywhere(client, seeded, kind, surface):
    token = seeded["steps"][kind][1]
    rows, _ = surface(client, token, include_steps=False)
    assert len(hits(rows, token)) == 0


@pytest.mark.parametrize("kind", STEP_KINDS)
@surfaces
def test_include_steps_true_returns_them(client, seeded, kind, surface):
    mid, token = seeded["steps"][kind]
    rows, _ = surface(client, token, include_steps=True)
    found = hits(rows, token)
    assert len(found) == 1
    assert mid in json.dumps(found[0])


@pytest.mark.parametrize("name", list(VISIBLE_CASES))
@surfaces
def test_notes_without_kind_and_human_assistant_stay_visible(client, seeded, name, surface):
    mid, token = seeded["visible"][name]
    for include_steps in (False, True):
        rows, _ = surface(client, token, include_steps=include_steps)
        found = hits(rows, token)
        assert len(found) == 1, f"include_steps={include_steps}"
        assert mid in json.dumps(found[0])


@pytest.mark.parametrize("name", SEARCH_BRANCH)
def test_search_surfaces_take_the_branch_they_claim(client, seeded, name):
    """Positive control: a visible message is found through exactly the intended branch,
    so the 0-hit assertions above are not passing on a path that never ran."""
    token = seeded["visible"]["assistant"][1]
    rows, search_type = SURFACES[name](client, token, include_steps=False)
    assert search_type == SEARCH_BRANCH[name]
    assert len(hits(rows, token)) == 1


def test_date_histogram_counts_exclude_steps_by_default(client, seeded):
    for kind, (mid, token) in seeded["steps"].items():
        hidden = client.get("/api/messages/date-histogram", params={"q": token}).json()
        assert hidden["total"] == 0, kind
        assert hidden["buckets"] == [], kind
        shown = client.get(
            "/api/messages/date-histogram", params={"q": token, "include_steps": "true"}
        ).json()
        assert shown["total"] == 1, kind
    for name, (mid, token) in seeded["visible"].items():
        for extra in ({}, {"include_steps": "true"}):
            body = client.get("/api/messages/date-histogram", params={"q": token, **extra}).json()
            assert body["total"] == 1, name


def test_date_histogram_total_without_q_counts_only_dialogue(client, seeded):
    default = client.get("/api/messages/date-histogram").json()
    everything = client.get("/api/messages/date-histogram", params={"include_steps": "true"}).json()
    assert default["total"] == len(VISIBLE_CASES)
    assert everything["total"] == len(VISIBLE_CASES) + len(STEP_KINDS)


def test_date_histogram_domain_bounds_ignore_steps(client, seeded):
    """Steps are the oldest rows (2020); the zoomable domain must start at the oldest note."""
    default = client.get("/api/messages/date-histogram").json()
    everything = client.get("/api/messages/date-histogram", params={"include_steps": "true"}).json()
    assert default["min_date"].startswith("2026-03-10")
    assert everything["min_date"].startswith("2020-01-02")


def test_by_date_total_matches_visible_rows(client, seeded):
    default = client.get("/api/messages/by-date", params={"limit": 500}).json()
    everything = client.get("/api/messages/by-date", params={"limit": 500, "include_steps": "true"}).json()
    assert default["total"] == len(VISIBLE_CASES) == len(default["results"])
    assert everything["total"] == len(VISIBLE_CASES) + len(STEP_KINDS)


def test_broad_fallback_does_not_surface_steps(client):
    """Nothing matches the query, so search answers with the newest messages. Here the newest
    rows are all steps; the visible notes are older."""
    conv = conversation()
    visible, *steps = messages(
        [(conv, "an older plain note that stays visible", "user", {}, OLD)]
        + [
            (conv, f"newer {kind} step content", STEP_ROLE[kind],
             {"nuul_sync": {"kind": kind}}, NEW + timedelta(minutes=i))
            for i, kind in enumerate(STEP_KINDS)
        ]
    )
    params = {"query": "zqnothingmatchesthis", "search_type": "quick", "limit": 5}
    body = client.get("/api/analytics/search", params=params).json()
    assert body["search_type"] == "broad_fallback"
    ids = {r["message_id"] for r in body["results"]}
    assert ids == {visible}

    shown = client.get("/api/analytics/search", params={**params, "include_steps": "true"}).json()
    assert shown["search_type"] == "broad_fallback"
    shown_ids = {r["message_id"] for r in shown["results"]}
    assert len(shown_ids) == 5 and shown_ids <= set(steps)  # the five newest of six steps


def test_title_match_returns_dialogue_but_not_the_steps_of_that_conversation(client):
    """The enhanced fallback matches every message of a conversation whose title matches."""
    conv = conversation("Zqvisibilitytitle Gespraech")
    dialogue, step = messages([
        (conv, "plain dialogue text without the word", "user", {}, NEW),
        (conv, "tool step text without the word", "user",
         {"nuul_sync": {"kind": "tool_result"}}, NEW + timedelta(minutes=1)),
    ])
    body = client.get(
        "/api/analytics/search", params={"query": "zqvisibilitytitle", "search_type": "quick"}
    ).json()
    ids = {r["message_id"] for r in body["results"]}
    assert dialogue in ids and step not in ids
    body = client.get(
        "/api/analytics/search",
        params={"query": "zqvisibilitytitle", "search_type": "quick", "include_steps": "true"},
    ).json()
    assert {dialogue, step} <= {r["message_id"] for r in body["results"]}


def test_hybrid_semantic_subquery_filters_steps_too(seeded):
    """The pgvector sub-query shares _build_filter_fragment with the lexical one."""
    from apps.hybrid_search import HybridSearchEngine
    from models import SessionLocal

    vector = "[" + ",".join(["1.0"] + ["0.0"] * 1535) + "]"
    ids = [v[0] for v in seeded["steps"].values()] + [v[0] for v in seeded["visible"].values()]
    _run(
        "UPDATE messages SET embedding = CAST(:e AS vector) WHERE id = ANY(CAST(:ids AS uuid[]))",
        e=vector, ids=ids,
    )

    engine = HybridSearchEngine(min_sim=0.5)
    query_embedding = [1.0] + [0.0] * 1535
    db = SessionLocal()
    try:
        default = {r["id"] for r in engine.search(db, "zzzznomatch", query_embedding, limit=50)}
        shown = {
            r["id"]
            for r in engine.search(
                db, "zzzznomatch", query_embedding, limit=50, filters={"include_steps": True}
            )
        }
    finally:
        db.close()
    step_ids = {uuid.UUID(v[0]) for v in seeded["steps"].values()}
    visible_ids = {uuid.UUID(v[0]) for v in seeded["visible"].values()}
    assert default == visible_ids
    assert shown == visible_ids | step_ids


def test_filter_fragment_adds_the_predicate_by_default_and_keeps_other_filters():
    from apps.hybrid_search import HybridSearchEngine

    engine = HybridSearchEngine()
    for filters in (None, {}):
        sql, params = engine._build_filter_fragment(filters)
        assert "nuul_sync" in sql and "m.meta" in sql
    sql, params = engine._build_filter_fragment({"role": "user", "session_id": "s1"})
    assert "nuul_sync" in sql and "m.role = :f_role" in sql
    assert params == {"f_role": "user", "f_session_id": "s1"}
    sql, params = engine._build_filter_fragment({"include_steps": True})
    assert sql == "" and params == {}
    sql, params = engine._build_filter_fragment({"include_steps": True, "role": "user"})
    assert "nuul_sync" not in sql and "m.role = :f_role" in sql


# --- the predicate itself ----------------------------------------------------------------


def test_step_kind_values_match_enrich_step_kinds():
    """R3: apps must not import from scripts, so the list is duplicated. This keeps it honest."""
    from apps.note_visibility import STEP_KIND_VALUES
    from scripts.nuul_sync.enrich import STEP_KINDS as ENRICH_STEP_KINDS

    assert set(STEP_KIND_VALUES) == set(ENRICH_STEP_KINDS)
    assert len(STEP_KIND_VALUES) == len(set(STEP_KIND_VALUES))
    assert "human" not in STEP_KIND_VALUES and "assistant" not in STEP_KIND_VALUES


def test_visible_as_note_sql_shape():
    from apps.note_visibility import STEP_KIND_VALUES, visible_as_note_sql

    sql = visible_as_note_sql()
    assert "m.meta" in sql
    assert "COALESCE" in sql.upper()
    for kind in STEP_KIND_VALUES:
        assert f"'{kind}'" in sql
    assert "x.meta" in visible_as_note_sql("x") and "m.meta" not in visible_as_note_sql("x")


@pytest.mark.parametrize("alias", ["m; DROP TABLE messages", "m.meta", "", "1m", "m m"])
def test_visible_as_note_sql_rejects_a_non_identifier_alias(alias):
    from apps.note_visibility import visible_as_note_sql

    with pytest.raises(ValueError):
        visible_as_note_sql(alias)


def test_visible_as_note_sql_and_clause_select_the_same_rows(seeded):
    """Run both forms against the seeded table: NULL meta, missing keys and a JSON-null kind
    must count as visible; every step kind must not."""
    from apps.note_visibility import visible_as_note, visible_as_note_sql
    from models import Message, SessionLocal, engine

    expected = {uuid.UUID(v[0]) for v in seeded["visible"].values()}
    with engine.connect() as c:
        raw = {r[0] for r in c.execute(text(f"SELECT x.id FROM messages x WHERE {visible_as_note_sql('x')}"))}
    db = SessionLocal()
    try:
        clause = {r[0] for r in db.query(Message.id).filter(visible_as_note())}
        negated = {r[0] for r in db.query(Message.id).filter(~visible_as_note())}
    finally:
        db.close()
    assert raw == expected
    assert clause == expected
    assert negated == {uuid.UUID(v[0]) for v in seeded["steps"].values()}
