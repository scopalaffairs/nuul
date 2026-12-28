"""
GET /api/conversations/overview: the lean conversation list behind the "Gespraeche" workspace.

One aggregate SQL over conversations and messages, no per-row queries. Per conversation:
  counts.human     kind 'human', or no kind and role 'user'
  counts.assistant kind 'assistant', or no kind and role 'assistant'
  counts.steps     kind in thinking / tool_call / tool_result / system / internal / subagent
  message_count    every message (a message with no kind and another role counts in none of the three)
The default list holds only real dialogues (at least one human and one assistant turn);
all=true lists everything. Sorted by the newest human/assistant message (fallback: the
conversation's own created_at), never by updated_at, ties by id.

Seeded conversations: synced dialogue, synced subagent-only, ChatGPT-style (no kinds),
single-document note, empty shell.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh. Rows are seeded with SQL, never through POST /api/messages
(it runs the ML pipeline in-process and OOM-kills pytest).
"""
import inspect
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

URL = "/api/conversations/overview"
T0 = datetime(2026, 1, 10, 9, 0, 0, tzinfo=timezone.utc)
STEP_KINDS = ["thinking", "tool_call", "tool_result", "system", "internal", "subagent"]


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def scratch_db():
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    # DELETE, not TRUNCATE: several times faster on a scratch database this small.
    with engine.begin() as c:
        c.execute(text("DELETE FROM messages"))
        c.execute(text("DELETE FROM conversations"))


def at(days=0, minutes=0):
    return T0 + timedelta(days=days, minutes=minutes)


def conversation(title, session_id=None, meta=None, created_at=None, updated_at=None, null_meta=False):
    """Insert one conversation; returns its id."""
    from models import engine

    cid = str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO conversations(id, session_id, title, meta, created_at, updated_at) "
                "VALUES (:id, :sid, :t, CAST(:m AS jsonb), :c, :u)"
            ),
            {
                "id": cid, "sid": session_id or f"test_{cid}", "t": title,
                "m": None if null_meta else json.dumps(meta or {}),
                "c": created_at or at(), "u": updated_at or created_at or at(),
            },
        )
    return cid


def messages(conv_id, rows):
    """Insert (role, kind_or_None, created_at) rows; kind None writes no meta['nuul_sync'] at all."""
    from models import engine

    params = []
    for role, kind, created in rows:
        meta = {} if kind is None else {"nuul_sync": {"kind": kind, "provider": "claude_code"}}
        params.append({"id": str(uuid.uuid4()), "c": conv_id, "r": role, "m": json.dumps(meta), "at": created})
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO messages(id, conversation_id, role, content, message_type, meta, created_at) "
                "VALUES (:id, :c, :r, 'x', 'text', CAST(:m AS jsonb), :at)"
            ),
            params,
        )


def dialogue(title, last=None, **kwargs):
    """A real dialogue: one user and one assistant message, the assistant one at `last`."""
    last = last or at(1)
    cid = conversation(title, **kwargs)
    messages(cid, [("user", None, last - timedelta(minutes=1)), ("assistant", None, last)])
    return cid


def get(client, **params):
    response = client.get(URL, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.fixture
def five():
    """The five conversation kinds the default list must tell apart. Returns {name: id}."""
    ids = {}
    ids["synced"] = conversation(
        "Audit der Startseite",
        session_id="nuul_sync_aaaa",
        meta={
            "nuul_sync": {"provider": "claude_code"},
            "nuul_title": {
                "source": "ai-title", "previous": "/Users/dev/projects/apps/house",
                "recency": 3, "title": "Audit der Startseite",
            },
        },
        created_at=at(0),
        updated_at=at(30),  # bumped by every sync
    )
    messages(ids["synced"], [
        ("user", "human", at(1, 0)),
        ("assistant", "thinking", at(1, 1)),
        ("assistant", "tool_call", at(1, 2)),
        ("user", "tool_result", at(1, 3)),
        ("assistant", "assistant", at(1, 4)),
        ("user", "human", at(1, 5)),
        ("assistant", "assistant", at(1, 6)),
    ])
    ids["subagent_only"] = conversation(
        "Subagent Session",
        session_id="nuul_sync_bbbb",
        meta={"nuul_sync": {"provider": "codex"}},
        created_at=at(2),
    )
    messages(ids["subagent_only"], [
        ("user", "subagent", at(5, 0)), ("assistant", "subagent", at(5, 1)), ("assistant", "subagent", at(5, 2)),
    ])
    ids["chatgpt"] = conversation("Vulkanische Gesteine Erklaerung", session_id="chatgpt_cccc", created_at=at(3))
    messages(ids["chatgpt"], [
        ("user", None, at(3, 0)), ("assistant", None, at(3, 1)), ("user", None, at(3, 2)), ("assistant", None, at(3, 3)),
    ])
    ids["note"] = conversation("Eine Notiz", session_id="bulk_import_individual_dddd", created_at=at(4))
    messages(ids["note"], [("user", None, at(4, 0))])
    ids["shell"] = conversation("New Conversation", session_id="session_eeee", created_at=at(6))
    return ids


# --- the default list --------------------------------------------------------------


def test_default_list_has_only_real_dialogues(client, five):
    # acceptance 9: no single-document notes, canvas boards, empty shells or test rows by default
    board = conversation("A board", session_id="canvas_ffff")
    default = get(client)
    assert {item["id"] for item in default["items"]} == {five["synced"], five["chatgpt"]}
    assert default["total"] == 2

    # all=true adds the other three of the five (subagent-only, note, empty shell) and the board
    everything = get(client, all="true")
    assert {item["id"] for item in everything["items"]} == set(five.values()) | {board}
    assert everything["total"] == 6


def test_a_conversation_needs_both_a_human_and_an_assistant_turn(client):
    only_human = conversation("Only human")
    messages(only_human, [("user", "human", at(1)), ("user", "human", at(2)), ("assistant", "thinking", at(3))])
    only_assistant = conversation("Only assistant")
    messages(only_assistant, [("assistant", None, at(1)), ("assistant", None, at(2))])
    both = conversation("Both")
    messages(both, [("user", "human", at(1)), ("assistant", "assistant", at(2))])
    assert [i["id"] for i in get(client)["items"]] == [both]
    assert get(client, all="true")["total"] == 3


# --- order -------------------------------------------------------------------------


def test_sorted_by_last_real_turn_not_updated_at(client):
    # X: later updated_at and a later tool step, but an older last real turn than Y.
    x = conversation("X", created_at=at(0), updated_at=at(40))
    messages(x, [
        ("user", "human", at(10, 0)), ("assistant", "assistant", at(10, 1)),
        ("assistant", "tool_call", at(20)), ("user", "tool_result", at(21)),
    ])
    y = conversation("Y", created_at=at(0), updated_at=at(1))
    messages(y, [("user", "human", at(15, 0)), ("assistant", "assistant", at(15, 1))])
    items = get(client)["items"]
    assert [i["id"] for i in items] == [y, x]
    assert instant(items[0]["last_message_at"]) == at(15, 1)
    assert instant(items[1]["last_message_at"]) == at(10, 1)  # not the tool step at day 21


def test_without_a_real_turn_the_conversation_created_at_is_the_fallback(client):
    real = conversation("Real", created_at=at(0))
    messages(real, [("user", None, at(10, 0)), ("assistant", None, at(10, 1))])
    shell = conversation("Shell", created_at=at(12))
    sub = conversation("Sub", created_at=at(5))  # only subagent steps, at day 30
    messages(sub, [("user", "subagent", at(30)), ("assistant", "subagent", at(30, 1))])
    items = get(client, all="true")["items"]
    assert [i["id"] for i in items] == [shell, real, sub]
    by_id = {i["id"]: i for i in items}
    assert instant(by_id[shell]["last_message_at"]) == at(12)
    assert instant(by_id[sub]["last_message_at"]) == at(5)
    assert instant(by_id[shell]["started_at"]) == at(12)
    assert instant(by_id[real]["started_at"]) == at(0)


# --- counts, provider, project -----------------------------------------------------


def test_counts_provider_and_project(client, five):
    items = {i["id"]: i for i in get(client, all="true")["items"]}

    synced = items[five["synced"]]
    assert synced["counts"] == {"human": 2, "assistant": 2, "steps": 3}
    assert synced["message_count"] == 7
    assert synced["provider"] == "claude_code"
    assert synced["project"] == "house"
    assert synced["title"] == "Audit der Startseite"

    sub = items[five["subagent_only"]]
    assert sub["counts"] == {"human": 0, "assistant": 0, "steps": 3}
    assert sub["message_count"] == 3
    assert sub["provider"] == "codex"
    assert sub["project"] is None

    chatgpt = items[five["chatgpt"]]
    assert chatgpt["counts"] == {"human": 2, "assistant": 2, "steps": 0}
    assert chatgpt["message_count"] == 4
    assert chatgpt["provider"] == "chatgpt"
    assert chatgpt["project"] is None

    note = items[five["note"]]
    assert note["counts"] == {"human": 1, "assistant": 0, "steps": 0}
    assert note["provider"] == "other"


def test_every_step_kind_is_a_step_and_other_roles_without_kind_are_not(client):
    cid = conversation("Steps")
    messages(cid, [
        ("user", "human", at(1)), ("assistant", "assistant", at(2)),
        *[("assistant", kind, at(3 + i)) for i, kind in enumerate(STEP_KINDS)],
        ("tool", None, at(20)), ("event", None, at(21)), ("developer", None, at(22)),  # no kind, not user/assistant
    ])
    (item,) = get(client)["items"]
    assert item["counts"] == {"human": 1, "assistant": 1, "steps": 6}
    assert item["message_count"] == 11


def test_provider_comes_from_the_session_family_without_nuul_sync(client):
    claude = dialogue("Claude web", session_id="llm_import_claude_1234")
    chatgpt = dialogue("ChatGPT web", session_id="chatgpt_1234")
    other = dialogue("Other", session_id="focus_1234")
    lookalike = dialogue("Lookalike", session_id="chatgptX1234")  # `_` in the family prefix is literal
    synced = dialogue("Synced wins", session_id="chatgpt_5678", meta={"nuul_sync": {"provider": "codex"}})
    items = {i["id"]: i["provider"] for i in get(client)["items"]}
    assert items == {
        claude: "claude", chatgpt: "chatgpt", other: "other", lookalike: "other", synced: "codex",
    }


@pytest.mark.parametrize(
    "previous, project",
    [
        ("/Users/dev/projects/apps/house", "house"),
        ("/Users/dev/projects/apps/house/", "house"),
        ("/", None),
        ("relative/house", None),
        ("nuul_sync_abc", None),
        (None, None),
        (42, None),
    ],
)
def test_project_is_the_basename_of_a_path_previous_title(client, previous, project):
    dialogue("P", meta={"nuul_title": {"source": "ai-title", "previous": previous}})
    (item,) = get(client)["items"]
    assert item["project"] == project


def test_a_conversation_whose_messages_have_null_meta_still_counts(client):
    from models import engine

    cid = conversation("Null meta", null_meta=True)
    rows = [
        {"id": str(uuid.uuid4()), "c": cid, "r": r, "m": m, "at": at(1, i)}
        for i, (r, m) in enumerate([
            ("user", None),
            ("assistant", None),
            ("user", json.dumps({"nuul_sync": "legacy"})),         # nuul_sync is a scalar
            ("assistant", json.dumps({"nuul_sync": {"kind": None}})),  # kind is a JSON null
            ("user", json.dumps({"nuul_sync": {}})),
        ])
    ]
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO messages(id, conversation_id, role, content, message_type, meta, created_at) "
                "VALUES (:id, :c, :r, 'x', 'text', CAST(:m AS jsonb), :at)"
            ),
            rows,
        )
    (item,) = get(client)["items"]
    assert item["id"] == cid
    assert item["counts"] == {"human": 3, "assistant": 2, "steps": 0}
    assert item["message_count"] == 5
    assert item["provider"] == "other"
    assert item["project"] is None


def test_empty_conversation_listed_with_zero_counts_under_all(client, five):
    # Review Focus 1: a conversation without any message must not vanish from all=true
    assert five["shell"] not in {i["id"] for i in get(client)["items"]}
    items = {i["id"]: i for i in get(client, all="true")["items"]}
    shell = items[five["shell"]]
    assert shell["counts"] == {"human": 0, "assistant": 0, "steps": 0}
    assert shell["message_count"] == 0
    assert shell["title"] == "New Conversation"
    assert shell["provider"] == "other"
    assert instant(shell["last_message_at"]) == at(6)
    assert instant(shell["started_at"]) == at(6)


# --- q -----------------------------------------------------------------------------


def test_q_matches_title_and_treats_wildcards_literally(client):
    # Review Focus 5: % _ and \ in q match literally
    percent = dialogue("Zu 100% sicher")
    dialogue("1000 Gruende")  # would match an unescaped 100%
    underscore = dialogue("Das a_b Problem")
    dialogue("Das aXb Problem")  # would match an unescaped a_b
    backslash = dialogue("Pfad C:\\temp")
    dialogue("Ganz ohne Sonderzeichen")

    def ids(q):
        return {i["id"] for i in get(client, q=q)["items"]}

    assert ids("100%") == {percent}
    assert ids("a_b") == {underscore}
    assert ids("\\") == {backslash}
    assert ids("%") == {percent}
    assert ids("_") == {underscore}
    assert ids("\\t") == {backslash}


def test_q_is_case_insensitive_and_ignores_the_previous_title(client):
    hit = dialogue("Audit der Startseite")
    dialogue("Etwas anderes", meta={"nuul_title": {"previous": "/x/audit"}})
    assert {i["id"] for i in get(client, q="aUdIt")["items"]} == {hit}
    assert {i["id"] for i in get(client, q="start")["items"]} == {hit}
    assert get(client, q="nothing like it") == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_q_a_quote_or_sql_text_is_data_not_sql(client):
    safe = dialogue("O'Brien; DROP TABLE conversations; --")
    assert {i["id"] for i in get(client, q="O'Brien; DROP")["items"]} == {safe}
    assert get(client)["total"] == 1


def test_q_filters_the_total_and_combines_with_all(client, five):
    assert get(client, q="Audit")["total"] == 1
    # a search lists notes too, with or without all=true; an empty shell holds nothing to find
    for extra in ({}, {"all": "true"}):
        assert [i["id"] for i in get(client, q="Notiz", **extra)["items"]] == [five["note"]]
        assert get(client, q="New Conv", **extra)["total"] == 0


def test_q_counts_the_whole_conversation_not_just_the_matches(client, five):
    listed = next(i for i in get(client)["items"] if i["id"] == five["synced"])
    [found] = get(client, q="Audit")["items"]
    for field in ("counts", "message_count", "last_message_at"):
        assert found[field] == listed[field]
    assert found["message_count"] == 7


# --- provider filter and paging ----------------------------------------------------


def test_provider_filter_and_paging(client):
    tie = at(7)
    chatgpt = [dialogue(f"GPT {i}", session_id=f"chatgpt_{i}", last=tie) for i in range(5)]  # all tie
    chatgpt += [dialogue("GPT early", session_id="chatgpt_early", last=at(2))]
    claude_code = [
        dialogue(f"CC {i}", session_id=f"nuul_sync_{i}", meta={"nuul_sync": {"provider": "claude_code"}}, last=at(8, i))
        for i in range(2)
    ]
    dialogue("Web claude", session_id="llm_import_claude_1", last=at(9))

    only_gpt = get(client, provider="chatgpt")
    assert only_gpt["total"] == 6
    assert {i["id"] for i in only_gpt["items"]} == set(chatgpt)
    assert {i["provider"] for i in only_gpt["items"]} == {"chatgpt"}
    assert {i["id"] for i in get(client, provider="claude_code")["items"]} == set(claude_code)
    assert [i["provider"] for i in get(client, provider="claude")["items"]] == ["claude"]
    assert get(client, provider="chat")["items"] == []  # exact match, not a prefix
    assert get(client, provider="CHATGPT")["items"] == []

    # Expected order: newest last turn first, ties by id descending.
    everything = get(client, limit=100)
    assert everything["total"] == 9
    stamp = {i["id"]: instant(i["last_message_at"]) for i in everything["items"]}
    expected = sorted(stamp, key=lambda cid: (stamp[cid], cid), reverse=True)
    assert [i["id"] for i in everything["items"]] == expected

    # Paging never repeats or skips a row, also across the tied block.
    seen = []
    for offset in range(0, 9, 2):
        page = get(client, limit=2, offset=offset)
        assert page["total"] == 9 and page["limit"] == 2 and page["offset"] == offset
        seen += [i["id"] for i in page["items"]]
    assert seen == expected

    # Provider and paging together.
    seen_gpt = []
    for offset in range(0, 6, 4):
        seen_gpt += [i["id"] for i in get(client, provider="chatgpt", limit=4, offset=offset)["items"]]
    assert seen_gpt == [i["id"] for i in only_gpt["items"]]


def test_offset_past_the_end_returns_no_items_and_the_true_total(client):
    for i in range(3):
        dialogue(f"D{i}", last=at(1, i))
    page = get(client, offset=10)
    assert page == {"items": [], "total": 3, "limit": 50, "offset": 10}


def test_response_shape(client, five):
    body = get(client)
    assert set(body) == {"items", "total", "limit", "offset"}
    assert (body["limit"], body["offset"]) == (50, 0)
    for item in body["items"]:
        assert set(item) == {
            "id", "title", "provider", "project", "started_at", "last_message_at", "counts", "message_count",
            "message_id", "excerpt",
        }
        assert set(item["counts"]) == {"human", "assistant", "steps"}
        uuid.UUID(item["id"])


def test_an_empty_database_gives_an_empty_page(client):
    assert get(client) == {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert get(client, all="true")["total"] == 0


# --- parameter validation, route wiring --------------------------------------------


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"limit": "abc"}, {"limit": -1}, {"offset": -1}, {"offset": "x"}, {"all": "maybe"}],
)
def test_invalid_paging_parameters_are_a_422(client, params):
    # The repo's other list routes validate with Query(ge=, le=): 422, not clamping.
    assert client.get(URL, params=params).status_code == 422


def test_limit_100_is_accepted(client):
    assert get(client, limit=100)["limit"] == 100


def test_overview_is_not_captured_by_the_id_route(client):
    response = client.get(URL)
    assert response.status_code == 200, response.text  # as a conversation id it would be a 404
    assert "items" in response.json()
    # The id route still resolves a real id and still answers 404 for an unknown one.
    cid = dialogue("Still reachable")
    assert client.get(f"/api/conversations/{cid}").json()["title"] == "Still reachable"
    assert client.get("/api/conversations/not-there").status_code == 404


def test_the_route_function_is_not_a_coroutine_function():
    # R18: a plain def runs in FastAPI's threadpool, so a slow query cannot freeze the event loop
    from fastapi.routing import APIRoute
    from main import app

    (route,) = [r for r in app.routes if isinstance(r, APIRoute) and r.path == URL]
    assert route.methods == {"GET"}
    assert not inspect.iscoroutinefunction(route.endpoint)
    assert not inspect.isasyncgenfunction(route.endpoint)


def test_the_overview_route_is_declared_above_the_id_route():
    from fastapi.routing import APIRoute
    from main import app

    paths = [r.path for r in app.routes if isinstance(r, APIRoute)]
    assert paths.index(URL) < paths.index("/api/conversations/{conversation_id}")
