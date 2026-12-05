"""
GET /api/conversations/{id}/dialog and /steps: the chronological conversation reader.

dialog: the whole conversation is grouped from a content-free projection (build_items), a page of
items is cut by offset/limit and by 800,000 bytes of turn content, and content is fetched only for
the turns on the page. A steps item (consecutive tool/thinking/system rows, or all rows of one
subagent) carries counts, the top tools and <= 4 one-line samples, never content.
steps: the rows of ONE steps group with a 2,000-char preview, paged by a cursor.

Seeded conversations: synced (all kinds), five subagents, 120 rows at one instant, oversized turns,
unsynced (ChatGPT / Claude web style, no kinds), empty, steps-only.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh. Rows are seeded with SQL, never through POST /api/messages
(it runs the ML pipeline in-process and OOM-kills pytest).
"""
import inspect
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

T0 = datetime(2026, 1, 10, 9, 0, 0, tzinfo=timezone.utc)
PAGE_BYTES = 800_000


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def scratch_db():
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    with engine.begin() as c:
        c.execute(text("DELETE FROM messages"))
        c.execute(text("DELETE FROM conversations"))


def at(minutes=0, seconds=0):
    return T0 + timedelta(minutes=minutes, seconds=seconds)


def conversation(title="Gespraech", session_id=None, meta=None):
    """Insert one conversation; returns its id."""
    from models import engine

    cid = str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO conversations(id, session_id, title, meta, created_at, updated_at) "
                "VALUES (:id, :sid, :t, CAST(:m AS jsonb), :at, :at)"
            ),
            {"id": cid, "sid": session_id or f"test_{cid}", "t": title, "m": json.dumps(meta or {}), "at": T0},
        )
    return cid


def row(role, kind, created, content="x", order=None, agent_id=None, null_meta=False, id=None):
    """One message to insert. kind None writes no meta['nuul_sync'] at all (a web import or note)."""
    sync = {} if kind is None else {"kind": kind, "provider": "claude_code"}
    if order is not None:
        sync["order"] = order
    if agent_id is not None:
        sync["agent_id"] = agent_id
    meta = {"nuul_sync": sync} if sync else {}
    return {
        "id": id or str(uuid.uuid4()), "r": role, "c": content, "at": created,
        "m": None if null_meta else json.dumps(meta),
    }


def insert(cid, rows):
    """Insert prepared rows (in the given order); returns their ids."""
    from models import engine

    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO messages(id, conversation_id, role, content, message_type, meta, created_at) "
                "VALUES (:id, :cid, :r, :c, 'text', CAST(:m AS jsonb), :at)"
            ),
            [{**r, "cid": cid} for r in rows],
        )
    return [r["id"] for r in rows]


def put(cid, role, kind, created, content="x", **kwargs):
    """Insert one message; returns its id."""
    return insert(cid, [row(role, kind, created, content, **kwargs)])[0]


def tool_use(name, **arguments):
    """A Claude Code tool_call as nuul_sync stores it: fenced, pretty-printed JSON."""
    block = {"type": "tool_use", "id": "toolu_01ABC", "name": name, "input": arguments, "caller": {"type": "direct"}}
    return "```json\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```"


def tool_result(content):
    block = {"tool_use_id": "toolu_01ABC", "type": "tool_result", "content": content, "is_error": False}
    return "```json\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```"


def dialog(client, cid, **params):
    response = client.get(f"/api/conversations/{cid}/dialog", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def steps(client, cid, first, **params):
    response = client.get(f"/api/conversations/{cid}/steps", params={"first": first, **params})
    assert response.status_code == 200, response.text
    return response.json()


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def item_ids(body):
    """Message ids in page order: a turn's message_id, a steps item's first_message_id."""
    return [i["message_id"] if i["type"] == "turn" else i["first_message_id"] for i in body["items"]]


def walk(client, cid, limit):
    """Follow next_offset to the end; returns the list of pages."""
    pages, offset = [], 0
    while offset is not None:
        body = dialog(client, cid, offset=offset, limit=limit)
        pages.append(body)
        offset = body["next_offset"]
        assert len(pages) < 500, "paging does not terminate"
    return pages


# --- dialog: grouping and order --------------------------------------------------------------------


def test_dialog_is_chronological_with_collapsed_steps(client):
    cid = conversation("Audit der Startseite", session_id="nuul_sync_aaaa", meta={"nuul_sync": {"provider": "claude_code"}})
    ids = {}
    specs = [  # (name, role, kind, minute, content) listed OUT of chronological order on purpose
        ("a1", "assistant", "assistant", 5, "Fertig."),
        ("c2", "assistant", "tool_call", 4, tool_use("Read", file_path="/a/b.py")),
        ("sys", "user", "system", 7, "<system-reminder>Heute ist Montag</system-reminder>"),
        ("h1", "user", "human", 0, "Hallo"),
        ("r1", "user", "tool_result", 3, tool_result("total 8\nfoo.txt")),
        ("th", "assistant", "thinking", 1, "Ich ueberlege\nzweite Zeile"),
        ("h2", "user", "human", 6, "Danke"),
        ("c1", "assistant", "tool_call", 2, tool_use("Bash", command="ls -la")),
    ]
    for name, role, kind, minute, content in specs:
        ids[name] = put(cid, role, kind, at(minute), content)

    body = dialog(client, cid)

    assert {k: body[k] for k in body if k != "items"} == {
        "conversation_id": cid, "title": "Audit der Startseite", "provider": "claude_code",
        "total_items": 5, "offset": 0, "limit": 40, "next_offset": None,
    }
    turn1, run1, turn2, turn3, run2 = body["items"]
    assert turn1 == {
        "type": "turn", "message_id": ids["h1"], "role": "user", "kind": "human",
        "created_at": turn1["created_at"], "content": "Hallo",
    }
    assert instant(turn1["created_at"]) == at(0)
    assert run1 == {
        "type": "steps", "count": 4,
        "kinds": {"thinking": 1, "tool_call": 2, "tool_result": 1},
        "tools": {"Bash": 1, "Read": 1},
        "agent_id": None, "label": None,
        "first_message_id": ids["th"], "last_message_id": ids["c2"],
        "samples": [
            {"kind": "thinking", "summary": "Ich ueberlege"},
            {"kind": "tool_call", "summary": "Bash: ls -la"},
            {"kind": "tool_result", "summary": "total 8"},
            {"kind": "tool_call", "summary": "Read: /a/b.py"},
        ],
    }
    assert (turn2["message_id"], turn2["kind"], turn2["content"]) == (ids["a1"], "assistant", "Fertig.")
    assert (turn3["message_id"], turn3["kind"], turn3["content"]) == (ids["h2"], "human", "Danke")
    assert run2["type"] == "steps" and run2["count"] == 1 and run2["kinds"] == {"system": 1}
    assert run2["tools"] == {} and run2["first_message_id"] == run2["last_message_id"] == ids["sys"]
    assert run2["samples"] == [{"kind": "system", "summary": "<system-reminder>Heute ist Montag</system-reminder>"}]


def test_dialog_resolves_a_session_id_like_get_conversation(client):
    cid = conversation("Per Session", session_id="nuul_sync_bbbb")
    put(cid, "user", "human", at(0), "Hallo")

    body = dialog(client, "nuul_sync_bbbb")

    assert body["conversation_id"] == cid
    assert [i["content"] for i in body["items"]] == ["Hallo"]


def test_subagent_files_read_as_collapsed_items(client):
    """Acceptance 10: 5 agent_ids -> 5 steps items, no turns from them, labelled, prompt first."""
    cid = conversation("Mit Subagenten", meta={"nuul_sync": {"provider": "claude_code"}})
    human = put(cid, "user", "human", at(0), "Mach das parallel")
    assistant = put(cid, "assistant", "assistant", at(20), "Alle fertig")
    agents = {}
    for n, name in enumerate(["a", "b", "c", "d", "e"]):
        agent = f"agent-{name}"
        prompt = f"Pruefe Modul {name}.\nZweite Zeile des Auftrags."
        rows = [
            row("user", "subagent", at(1 + n), prompt, order=0, agent_id=agent),
            row("assistant", "subagent", at(1 + n, 10), tool_use("Grep", pattern=name), order=1, agent_id=agent),
            row("user", "subagent", at(1 + n, 20), tool_result(f"treffer {name}"), order=2, agent_id=agent),
        ]
        if name == "a":  # a long transcript: the samples must stay at four
            rows += [row("assistant", "subagent", at(1, 30 + k), f"Zwischenstand {k}", order=3 + k, agent_id=agent) for k in range(3)]
        agents[agent] = insert(cid, rows)

    body = dialog(client, cid)

    kinds = [(i["type"], i["agent_id"] if i["type"] == "steps" else None) for i in body["items"]]
    assert kinds == [("turn", None)] + [("steps", f"agent-{n}") for n in "abcde"] + [("turn", None)]
    turns = [i["message_id"] for i in body["items"] if i["type"] == "turn"]
    assert turns == [human, assistant]  # no subagent row became a turn
    by_agent = {i["agent_id"]: i for i in body["items"] if i["type"] == "steps"}
    for agent, ids in agents.items():
        item = by_agent[agent]
        assert item["label"] == "subagent"
        assert item["kinds"] == {"subagent": len(ids)} and item["tools"] == {}
        assert item["first_message_id"] == ids[0] and item["last_message_id"] == ids[-1]
        assert item["samples"][0] == {"kind": "subagent", "summary": f"Pruefe Modul {agent[-1]}."}
    assert len(by_agent["agent-a"]["samples"]) == 4 and by_agent["agent-a"]["count"] == 6
    assert len(by_agent["agent-b"]["samples"]) == 3


@pytest.mark.parametrize("with_order", [True, False])
def test_paging_neither_repeats_nor_skips_with_equal_timestamps(client, with_order):
    """Review Focus 3: 120 rows with ONE created_at, pages of 40 (and of 7)."""
    cid = conversation("Ein Zeitpunkt")
    rows = [
        row("user" if i % 2 == 0 else "assistant", "human" if i % 2 == 0 else "assistant", at(0),
            f"msg {i}", order=i if with_order else None)
        for i in range(120)
    ]
    rows.reverse()  # physical insert order is not the display order
    insert(cid, rows)
    if with_order:
        expected = [r["id"] for r in sorted(rows, key=lambda r: int(r["c"].split()[1]))]
    else:
        expected = sorted(r["id"] for r in rows)  # ties end in str(id)

    pages = walk(client, cid, limit=40)

    assert [len(p["items"]) for p in pages] == [40, 40, 40]
    assert [p["next_offset"] for p in pages] == [40, 80, None]
    assert [i for p in pages for i in item_ids(p)] == expected
    odd = walk(client, cid, limit=7)
    assert [i for p in odd for i in item_ids(p)] == expected
    assert all(p["total_items"] == 120 for p in pages + odd)


def test_dialog_default_limit_is_40_and_the_cap_is_100(client):
    cid = conversation("Viele")
    insert(cid, [row("user", "human", at(i), f"m{i}") for i in range(120)])

    default = dialog(client, cid)
    biggest = dialog(client, cid, limit=100)

    assert (default["limit"], len(default["items"]), default["next_offset"]) == (40, 40, 40)
    assert (biggest["limit"], len(biggest["items"]), biggest["next_offset"]) == (100, 100, 100)
    for params in ({"limit": 101}, {"limit": 0}, {"offset": -1}):
        assert client.get(f"/api/conversations/{cid}/dialog", params=params).status_code == 422
    assert client.get(f"/api/conversations/{cid}/steps", params={"first": str(uuid.uuid4()), "limit": 201}).status_code == 422
    assert client.get(f"/api/conversations/{cid}/steps", params={"first": str(uuid.uuid4()), "limit": 0}).status_code == 422


# --- dialog: the byte cut --------------------------------------------------------------------------


def test_oversized_turn_still_fits_one_mb_page(client):
    """Review Focus 4: a 500 KB turn is allowed, the next one would break the 800 KB cut."""
    cid = conversation("Gross")
    big1 = put(cid, "user", "human", at(0), "A" * 500_000)
    big2 = put(cid, "assistant", "assistant", at(1), "B" * 500_000)
    small = put(cid, "user", "human", at(2), "klein")

    first = client.get(f"/api/conversations/{cid}/dialog")
    body = first.json()

    assert first.status_code == 200
    assert item_ids(body) == [big1]
    assert body["next_offset"] == 1 and body["total_items"] == 3
    assert len(first.content) < 1_000_000
    second = dialog(client, cid, offset=body["next_offset"])
    assert item_ids(second) == [big2, small] and second["next_offset"] is None
    assert second["items"][0]["content"] == "B" * 500_000


def test_page_is_cut_before_the_turn_that_passes_800_kb_and_steps_count_nothing(client):
    cid = conversation("Mehrere grosse")
    t = [put(cid, "user" if n % 2 == 0 else "assistant", "human" if n % 2 == 0 else "assistant", at(n), f"{n}" * 300_000)
         for n in range(5)]
    # a steps run between turn 0 and 1 holds a 2 MB result: it must neither be loaded nor counted
    run = put(cid, "user", "tool_result", at(0, 30), tool_result("R" * 2_000_000))

    pages = walk(client, cid, limit=100)

    assert [item_ids(p) for p in pages] == [[t[0], run, t[1]], [t[2], t[3]], [t[4]]]
    assert [p["next_offset"] for p in pages] == [3, 5, None]
    assert all(len(p["items"]) <= 100 for p in pages)
    # 300,000 + 300,000 = 600,000 <= 800,000 but a third turn would reach 900,000
    assert sum(len(i["content"]) for i in pages[0]["items"] if i["type"] == "turn") <= PAGE_BYTES


def test_the_cut_counts_utf8_bytes_not_characters(client):
    """Two turns of 300,000 'ä' are 600,000 characters but 1,200,000 bytes."""
    cid = conversation("Umlaute")
    first = put(cid, "user", "human", at(0), "ä" * 300_000)
    second = put(cid, "assistant", "assistant", at(1), "ä" * 300_000)

    page = dialog(client, cid)

    assert item_ids(page) == [first] and page["next_offset"] == 1
    assert page["items"][0]["content"] == "ä" * 300_000
    assert item_ids(dialog(client, cid, offset=1)) == [second]


def test_a_single_turn_over_the_limit_is_returned_whole_and_alone(client):
    """The first item of a page is always included, its content is never truncated."""
    cid = conversation("Riesig")
    huge = put(cid, "user", "human", at(0), "H" * 1_100_000)
    after = put(cid, "assistant", "assistant", at(1), "danach")

    page = dialog(client, cid)

    assert item_ids(page) == [huge] and page["next_offset"] == 1
    assert page["items"][0]["content"] == "H" * 1_100_000
    assert item_ids(dialog(client, cid, offset=1)) == [after]


def test_steps_only_pages_stay_small_whatever_the_stored_content(client):
    """A steps item never carries content: three 300 KB tool results make a page of a few KB."""
    cid = conversation("Nur Werkzeuge")
    insert(cid, [
        row("assistant", "tool_call", at(0), tool_use("Bash", command="cat big")),
        row("user", "tool_result", at(1), tool_result("X" * 300_000)),
        row("user", "tool_result", at(2), tool_result("Y" * 300_000)),
    ])

    response = client.get(f"/api/conversations/{cid}/dialog")

    assert response.status_code == 200
    assert len(response.content) < 5_000
    (item,) = response.json()["items"]
    assert item["type"] == "steps" and item["count"] == 3 and item["tools"] == {"Bash": 1}
    assert max(len(s["summary"]) for s in item["samples"]) <= 160


def test_dialog_never_reads_content_of_the_whole_conversation(client):
    """The full projection is content-free; content is read only by id, for the page."""
    from models import engine

    cid = conversation("Isoliert")
    insert(cid, [row("user", "human", at(i), f"m{i}") for i in range(50)])
    insert(cid, [row("assistant", "tool_call", at(60 + i), tool_use("Bash", command=f"echo {i}")) for i in range(5)])
    seen = []

    def spy(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", spy)
    try:
        body = dialog(client, cid, limit=10)  # a window that holds only turns
        dialog(client, cid, offset=50, limit=10)  # a window that holds the steps item
    finally:
        event.remove(engine, "before_cursor_execute", spy)

    assert len(body["items"]) == 10
    touching_content = [s for s in seen if "content" in s.replace("octet_length(m.content)", "")]
    assert touching_content, "the page must read some content"
    assert all("ANY" in s for s in touching_content)  # by id, never conversation-wide
    projection = [s for s in seen if "jsonb_build_object" in s]
    assert projection and all("content" not in s.replace("octet_length(m.content)", "") for s in projection)
    assert len(seen) <= 8  # no per-message queries


# --- dialog: content, tools, samples ---------------------------------------------------------------


def test_html_in_content_is_returned_verbatim(client):
    html = '<script>alert("x")</script><img src=x onerror=alert(1)> &amp; <b>fett</b>\n```html\n<div class="a">y</div>\n```'
    cid = conversation("HTML")
    put(cid, "user", "human", at(0), html)
    note = put(cid, "user", "system", at(1), '<b onclick="x()">Hinweis</b> & mehr')

    body = dialog(client, cid)

    assert body["items"][0]["content"] == html  # escaping is the client's job
    assert body["items"][1]["samples"] == [{"kind": "system", "summary": '<b onclick="x()">Hinweis</b> & mehr'}]
    preview = steps(client, cid, note)["items"][0]
    assert preview["preview"] == '<b onclick="x()">Hinweis</b> & mehr' and preview["truncated"] is False


def test_tools_is_a_dict_of_the_top_five_in_descending_count_order(client):
    cid = conversation("Werkzeuge")
    calls = ["Bash"] * 3 + ["Read"] * 2 + ["Grep"] * 2 + ["Edit", "Glob", "Write"]
    insert(cid, [row("assistant", "tool_call", at(0, n), tool_use(name, x=n), order=n) for n, name in enumerate(calls)])

    (item,) = dialog(client, cid)["items"]

    assert isinstance(item["tools"], dict)
    assert list(item["tools"].items()) == [("Bash", 3), ("Grep", 2), ("Read", 2), ("Edit", 1), ("Glob", 1)]
    assert item["kinds"] == {"tool_call": 10}


def test_tool_names_for_other_shapes_and_unreadable_calls(client):
    cid = conversation("Formen")
    codex = "```json\n" + json.dumps(
        {"type": "function_call", "name": "exec_command", "arguments": '{"cmd":"ls -la"}', "call_id": "call_1"},
        indent=2,
    ) + "\n```"
    long_call = tool_use("Write", file_path="/x.py", content="erste Zeile\n" + "z" * 5000)
    insert(cid, [
        row("assistant", "tool_call", at(0, 0), codex, order=0),
        row("assistant", "tool_call", at(0, 1), long_call, order=1),
        row("assistant", "tool_call", at(0, 2), "no json here at all", order=2),
        row("assistant", "tool_call", at(0, 3), "", order=3),
    ])

    (item,) = dialog(client, cid)["items"]

    assert item["tools"] == {"Write": 1, "exec_command": 1}  # the unreadable ones are not counted
    assert item["kinds"] == {"tool_call": 4}  # ... but they are still tool calls
    summaries = [s["summary"] for s in item["samples"]]
    assert summaries[0] == 'exec_command: {"cmd":"ls -la"}'
    assert summaries[1] == "Write: /x.py"
    assert all("\n" not in s and len(s) <= 160 for s in summaries)


def test_a_long_multiline_sample_is_one_clipped_line(client):
    cid = conversation("Lang")
    put(cid, "user", "tool_result", at(0), tool_result("\n\n" + "w" * 400 + "\nzweite"))
    put(cid, "assistant", "thinking", at(1), "\n\n  Gedanke   mit    Luecken  \nrest")

    (item,) = dialog(client, cid)["items"]

    first, second = item["samples"]
    assert first["summary"] == "w" * 159 + "…" and len(first["summary"]) == 160
    assert second["summary"] == "Gedanke mit Luecken"


# --- dialog: conversation shapes -------------------------------------------------------------------


def test_empty_conversation_returns_empty_items(client):
    """Review Focus 1: a conversation with zero messages is a 200, not a 404 or a 500."""
    cid = conversation("Leer")

    response = client.get(f"/api/conversations/{cid}/dialog")

    assert response.status_code == 200
    assert response.json() == {
        "conversation_id": cid, "title": "Leer", "provider": "other",
        "total_items": 0, "offset": 0, "limit": 40, "next_offset": None, "items": [],
    }


def test_conversation_with_only_steps_and_an_offset_past_the_end(client):
    cid = conversation("Nur Steps")
    insert(cid, [
        row("assistant", "thinking", at(0), "denke", order=0),
        row("assistant", "tool_call", at(1), tool_use("Bash", command="ls"), order=1),
        row("user", "tool_result", at(2), tool_result("a\nb"), order=2),
    ])

    body = dialog(client, cid)
    beyond = dialog(client, cid, offset=5)

    assert [i["type"] for i in body["items"]] == ["steps"]
    assert body["total_items"] == 1 and body["next_offset"] is None
    assert body["items"][0]["count"] == 3
    assert beyond["items"] == [] and beyond["total_items"] == 1 and beyond["next_offset"] is None


def test_unsynced_conversation_reads_as_plain_turns(client):
    cid = conversation("ChatGPT Chat", session_id="chatgpt_abc123")
    h1 = put(cid, "user", None, at(0), "Frage")
    a1 = put(cid, "assistant", None, at(1), "Antwort")
    n1 = put(cid, "system", None, at(2), "Systemhinweis")
    n2 = put(cid, "tool", None, at(3), "Werkzeugausgabe")
    h2 = insert(cid, [row("user", None, at(4), "Nochmal", null_meta=True)])[0]  # meta NULL, not {}
    a2 = put(cid, "assistant", None, at(5), "Nochmal Antwort")

    body = dialog(client, cid)

    assert body["provider"] == "chatgpt"
    assert [(i["type"], i.get("kind"), i.get("role")) for i in body["items"] if i["type"] == "turn"] == [
        ("turn", "human", "user"), ("turn", "assistant", "assistant"),
        ("turn", "human", "user"), ("turn", "assistant", "assistant"),
    ]
    assert item_ids(body) == [h1, a1, n1, h2, a2]
    run = body["items"][2]
    assert run["type"] == "steps" and run["kinds"] == {"system": 2} and run["last_message_id"] == n2
    assert run["tools"] == {} and run["agent_id"] is None and run["label"] is None


@pytest.mark.parametrize(
    "session_id, meta, provider",
    [
        ("chatgpt_x1", {}, "chatgpt"),
        ("llm_import_claude_x1", {}, "claude"),
        ("something_else", {}, "other"),
        ("nuul_sync_zz", {"nuul_sync": {"provider": "codex"}}, "codex"),
        ("chatgpt_x2", {"nuul_sync": {"provider": ""}}, "chatgpt"),  # an empty provider falls back
    ],
)
def test_provider_matches_the_overview_rule(client, session_id, meta, provider):
    cid = conversation("P", session_id=session_id, meta=meta)

    assert dialog(client, cid)["provider"] == provider
    overview = client.get("/api/conversations/overview", params={"all": "true"}).json()
    assert [i["provider"] for i in overview["items"] if i["id"] == cid] == [provider]


# --- steps route -----------------------------------------------------------------------------------


@pytest.fixture
def grouped(client):
    """human, a group of 7 steps rows, assistant, a second group of 2, human. Returns ids."""
    cid = conversation("Gruppen")
    out = {"cid": cid}
    out["h1"] = put(cid, "user", "human", at(0), "los")
    contents = [
        tool_use("Bash", command="ls"),          # 0 short
        tool_result("y" * 2500),                 # 1 > 2,000 chars (JSON wrapper included)
        "ä" * 2000,                              # 2 exactly 2,000 characters
        "z" * 2001,                              # 3 one character over
        "<b>kurz</b>",                           # 4
        "5",                                     # 5
        "6",                                     # 6
    ]
    kinds = ["tool_call", "tool_result", "thinking", "thinking", "system", "system", "thinking"]
    out["group"] = insert(cid, [row("assistant", k, at(1, n), c, order=n) for n, (k, c) in enumerate(zip(kinds, contents))])
    out["contents"] = contents
    out["a1"] = put(cid, "assistant", "assistant", at(2), "Fertig")
    out["other"] = insert(cid, [row("assistant", "tool_call", at(3, n), tool_use("Read", f=n), order=n) for n in range(2)])
    out["h2"] = put(cid, "user", "human", at(4), "und weiter")
    return out


def test_steps_route_pages_one_group_with_truncation(client, grouped):
    group, cid = grouped["group"], grouped["cid"]

    whole = steps(client, cid, group[0])
    assert [i["message_id"] for i in whole["items"]] == group and whole["next_after"] is None
    assert set(whole["items"][0]) == {"message_id", "kind", "role", "created_at", "preview", "truncated"}
    assert [i["truncated"] for i in whole["items"]] == [False, True, False, True, False, False, False]
    by_index = whole["items"]
    assert by_index[1]["preview"] == grouped["contents"][1][:2000] and len(by_index[1]["preview"]) == 2000
    assert by_index[2]["preview"] == "ä" * 2000
    assert by_index[3]["preview"] == "z" * 2000
    assert by_index[0]["preview"] == grouped["contents"][0]
    assert [i["kind"] for i in whole["items"]][:3] == ["tool_call", "tool_result", "thinking"]
    assert instant(by_index[0]["created_at"]) == at(1, 0)

    # cursor walk: any row of the group names it; pages of 3 cover it exactly once
    walked, after, pages = [], None, 0
    while True:
        params = {"limit": 3} if after is None else {"limit": 3, "after": after}
        body = steps(client, cid, group[4], **params)  # `first` is a middle row, not the first
        walked += [i["message_id"] for i in body["items"]]
        pages += 1
        after = body["next_after"]
        if after is None:
            break
        assert after == body["items"][-1]["message_id"]
        assert pages < 10
    assert walked == group and pages == 3

    assert steps(client, cid, group[0], limit=7)["next_after"] is None  # exactly the rest: no cursor
    assert steps(client, cid, group[0], limit=6)["next_after"] == group[5]
    last_page = steps(client, cid, group[0], after=group[5])
    assert [i["message_id"] for i in last_page["items"]] == [group[6]] and last_page["next_after"] is None


def test_steps_route_reads_the_second_group_on_its_own(client, grouped):
    other = grouped["other"]

    body = steps(client, grouped["cid"], other[1])

    assert [i["message_id"] for i in body["items"]] == other and body["next_after"] is None


def test_steps_route_resolves_a_session_id_and_a_subagent_group(client):
    cid = conversation("Sub", session_id="nuul_sync_cccc")
    put(cid, "user", "human", at(0), "los")
    ids = insert(cid, [row("user", "subagent", at(1, n), f"zeile {n}", order=n, agent_id="agent-x") for n in range(3)])

    body = steps(client, "nuul_sync_cccc", ids[1])

    assert [i["message_id"] for i in body["items"]] == ids
    assert {i["kind"] for i in body["items"]} == {"subagent"}


def test_unknown_ids_are_404_not_500(client, grouped):
    """Review Focus 5. Every path below must answer 404, none may raise."""
    cid, group = grouped["cid"], grouped["group"]
    elsewhere = conversation("Anderswo")
    foreign = put(elsewhere, "assistant", "tool_call", at(0), tool_use("Bash", command="x"))
    missing = str(uuid.uuid4())

    def code(url, **params):
        return client.get(url, params=params).status_code

    for tail in ("dialog", "steps"):
        assert code(f"/api/conversations/{missing}/{tail}", first=group[0]) == 404  # unknown UUID
        assert code(f"/api/conversations/no-such-session/{tail}", first=group[0]) == 404  # unknown session id
        assert code(f"/api/conversations/not%20a%20uuid%20at%20all/{tail}", first=group[0]) == 404
        assert code(f"/api/conversations/a%00b/{tail}", first=group[0]) == 404  # NUL never reaches the driver
        assert code(f"/api/conversations/{cid.upper()[:-1]}/{tail}", first=group[0]) == 404  # malformed UUID

    assert code(f"/api/conversations/{cid}/steps", first=missing) == 404  # unknown first
    assert code(f"/api/conversations/{cid}/steps", first="not-a-uuid") == 404  # malformed first
    assert code(f"/api/conversations/{cid}/steps", first=grouped["h1"]) == 404  # a turn is no group
    assert code(f"/api/conversations/{cid}/steps", first=foreign) == 404  # another conversation's row
    assert code(f"/api/conversations/{cid}/steps", first=group[0], after=missing) == 404  # unknown cursor
    assert code(f"/api/conversations/{cid}/steps", first=group[0], after="nope") == 404
    assert code(f"/api/conversations/{cid}/steps", first=group[0], after=grouped["other"][0]) == 404  # other group
    assert code(f"/api/conversations/{cid}/steps", first=group[0], after=grouped["h1"]) == 404  # a turn
    assert code(f"/api/conversations/{cid}/steps") == 422  # `first` is required
    empty = conversation("Leer")
    assert code(f"/api/conversations/{empty}/steps", first=missing) == 404


def test_the_cursor_after_the_last_row_is_an_empty_page_not_an_error(client, grouped):
    cid, group = grouped["cid"], grouped["group"]

    body = steps(client, cid, group[0], after=group[-1])

    assert body == {"items": [], "next_after": None}


# --- dialog: at a message and backward paging -------------------------------------------------------


def at_dialog(client, message_id, **params):
    return client.get(f"/api/conversations/at/{message_id}/dialog", params=params)


def read_all(client, cid, start, limit):
    """Item ids of the whole conversation, built from the page at `start` going back and forward."""
    first = dialog(client, cid, offset=start, limit=limit)
    ids, cursor = item_ids(first), first["offset"]
    while cursor > 0:
        page = dialog(client, cid, before=cursor, limit=limit)
        assert page["offset"] + len(page["items"]) == cursor
        ids, cursor = item_ids(page) + ids, page["offset"]
    nxt = first["next_offset"]
    while nxt is not None:
        page = dialog(client, cid, offset=nxt, limit=limit)
        ids, nxt = ids + item_ids(page), page["next_offset"]
    return ids


def test_at_lands_on_a_deep_turn_and_pages_from_there(client):
    cid = conversation("Tief")
    ids = [put(cid, "user" if n % 2 == 0 else "assistant", "human" if n % 2 == 0 else "assistant", at(n), f"m{n}") for n in range(120)]

    response = at_dialog(client, ids[100])
    body = response.json()

    assert response.status_code == 200
    assert item_ids(body)[0] == ids[100]
    assert body["conversation_id"] == cid and body["offset"] == 100 and body["next_offset"] is None
    assert item_ids(at_dialog(client, ids[50], limit=10).json()) == ids[50:60]


def test_at_lands_on_the_steps_group_holding_the_message(client):
    cid = conversation("Gruppen", meta={"nuul_sync": {"provider": "claude_code"}})
    put(cid, "user", "human", at(0), "los")
    main = insert(cid, [row("assistant", "tool_call", at(1, n), tool_use("Read", n=n), order=n) for n in range(3)])
    put(cid, "assistant", "assistant", at(5), "fertig")
    sub = insert(cid, [row("user", "subagent", at(2, n), f"s{n}", order=n, agent_id="agent-a") for n in range(3)])

    for target, group in ((main[1], main), (sub[2], sub)):
        first = at_dialog(client, target).json()["items"][0]
        assert first["type"] == "steps" and (first["first_message_id"], first["last_message_id"]) == (group[0], group[-1])


def test_at_is_404_for_unknown_malformed_and_orphan_messages(client):
    from models import engine

    orphan = str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(text("INSERT INTO messages(id, role, content, message_type, created_at) VALUES (:id, 'user', 'x', 'text', :at)"),
                  {"id": orphan, "at": T0})

    for bad in (str(uuid.uuid4()), "not-a-uuid", orphan):
        assert at_dialog(client, bad).status_code == 404


@pytest.mark.parametrize("same_instant", [False, True])
@pytest.mark.parametrize("big_middle", [False, True])
def test_backward_and_forward_paging_rebuild_the_whole_conversation(client, same_instant, big_middle):
    cid = conversation("Rundweg")
    rows = [
        row("user" if n % 2 == 0 else "assistant", "human" if n % 2 == 0 else "assistant", at(0 if same_instant else n),
            "M" * 900_000 if big_middle and n == 30 else f"msg {n}", order=n)
        for n in range(80)
    ]
    ids = insert(cid, rows)
    expected = [r["id"] for r in rows]

    assert read_all(client, cid, start=45, limit=7) == expected
    assert item_ids(at_dialog(client, ids[45], limit=7).json())[0] == ids[45]


def test_before_ends_exactly_at_before_and_zero_is_empty(client):
    cid = conversation("Davor")
    ids = [put(cid, "user", "human", at(0), "k"), put(cid, "assistant", "assistant", at(1), "G" * 900_000), put(cid, "user", "human", at(2), "k")]

    page = dialog(client, cid, before=2)

    assert item_ids(page) == [ids[1]] and page["offset"] == 1 and page["next_offset"] == 2
    empty = dialog(client, cid, before=0)
    assert empty["items"] == [] and empty["offset"] == 0


# --- route properties ------------------------------------------------------------------------------


def test_both_reader_routes_are_plain_def():
    from main import app
    from routes.conversations import conversation_dialog, conversation_steps

    assert not inspect.iscoroutinefunction(conversation_dialog)
    assert not inspect.iscoroutinefunction(conversation_steps)
    endpoints = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}
    assert endpoints["/api/conversations/{conversation_id}/dialog"] is conversation_dialog
    assert endpoints["/api/conversations/{conversation_id}/steps"] is conversation_steps
    from routes.conversations import conversation_dialog_at

    assert not inspect.iscoroutinefunction(conversation_dialog_at)
    assert endpoints["/api/conversations/at/{message_id}/dialog"] is conversation_dialog_at


def test_existing_get_conversation_keeps_its_shape(client):
    cid = conversation("Alt", session_id="old_session")
    put(cid, "user", None, at(0), "Hallo")

    body = client.get(f"/api/conversations/{cid}").json()

    assert set(body) == {"id", "session_id", "title", "created_at", "updated_at", "messages", "message_count"}
    assert set(body["messages"][0]) >= {"id", "conversation_id", "role", "content", "message_type", "created_at", "meta"}
    assert body["message_count"] == 1


def test_the_reader_paths_do_not_shadow_the_overview_or_the_detail_route(client):
    cid = conversation("Detail")
    put(cid, "user", None, at(0), "Hallo")

    assert client.get("/api/conversations/overview", params={"all": "true"}).status_code == 200
    assert client.get(f"/api/conversations/{cid}").json()["id"] == cid
    assert re.fullmatch(r"[0-9a-f-]{36}", dialog(client, cid)["conversation_id"])
