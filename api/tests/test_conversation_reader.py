"""
Pure unit tests for apps.conversation_reader (no database, no HTTP).

Rows are the content-free projection the reader routes load: {id, role, created_at, meta}.
A synced message carries meta['nuul_sync'] = {kind, order, agent_id?}; web imports and notes
have no kind and are plain dialogue by role.
"""
import time
from datetime import datetime, timedelta, timezone

from apps.conversation_reader import PAGE_BYTES, build_items, item_index, order_key, page_window, row_kind, step_summary, steps_summary, tool_name

T0 = datetime(2026, 10, 12, 9, 14, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)


def row(id, kind=None, *, role=None, order=None, at=T0, agent_id=None):
    """One content-free row. kind=None builds an unsynced row (no meta['nuul_sync'])."""
    if role is None:
        role = "assistant" if kind in ("assistant", "thinking", "tool_call") else "user"
    meta = {}
    if kind is not None:
        meta["nuul_sync"] = {"kind": kind}
        if order is not None:
            meta["nuul_sync"]["order"] = order
        if agent_id is not None:
            meta["nuul_sync"]["agent_id"] = agent_id
    return {"id": id, "role": role, "created_at": at, "meta": meta}


def sequence(*kinds):
    """Rows k0, k1, ... in strict chronological order, one second apart."""
    return [row(f"r{i}", kind, at=T0 + i * SECOND) for i, kind in enumerate(kinds)]


def shape(items):
    """Compact view: 't:<id>' for a turn, 's<n>' / 's<n>@<agent>' for a steps item."""
    out = []
    for item in items:
        if item["type"] == "turn":
            out.append(f"t:{item['row']['id']}")
        else:
            agent = f"@{item['agent_id']}" if item["agent_id"] is not None else ""
            out.append(f"s{len(item['rows'])}{agent}")
    return out


# --- build_items -----------------------------------------------------------------------


def test_alternating_turns_and_tool_runs_collapse():
    # h, a, tc, tr, tc, tr, a -> turn, turn, steps(4), turn
    rows = sequence("human", "assistant", "tool_call", "tool_result", "tool_call", "tool_result", "assistant")
    items = build_items(rows)
    assert shape(items) == ["t:r0", "t:r1", "s4", "t:r6"]
    steps = items[2]
    assert steps["type"] == "steps"
    assert steps["agent_id"] is None
    assert [r["id"] for r in steps["rows"]] == ["r2", "r3", "r4", "r5"]
    assert items[0]["row"] is rows[0]  # the turn carries the row itself, not a copy


def test_all_main_thread_step_kinds_join_one_run():
    rows = sequence("human", "thinking", "tool_call", "tool_result", "system", "internal", "assistant")
    assert shape(build_items(rows)) == ["t:r0", "s5", "t:r6"]


def test_dialogue_between_runs_starts_a_new_steps_item():
    rows = sequence("tool_call", "tool_result", "human", "tool_call", "assistant", "thinking", "thinking")
    assert shape(build_items(rows)) == ["s2", "t:r2", "s1", "t:r4", "s2"]


def test_unknown_kind_is_a_step():
    rows = sequence("human", "future_kind", "tool_call", "assistant")
    assert shape(build_items(rows)) == ["t:r0", "s2", "t:r3"]


def test_subagents_group_per_agent_id_and_do_not_break_main_runs():
    # 3 agents interleaved with main tool calls. Main thread alone is
    # h, tc, tr, tc, a, tc, tr: the run tc,tr,tc must stay one item although agent rows
    # sit between its rows, and an agent is placed right after the main item that holds the
    # last main row before the agent's first row.
    rows = [
        row("m0", "human", at=T0 + 0 * SECOND),
        row("m1", "tool_call", at=T0 + 1 * SECOND),
        row("a1x", "subagent", agent_id="A1", at=T0 + 2 * SECOND),  # after m1 (run item)
        row("m2", "tool_result", at=T0 + 3 * SECOND),
        row("a2x", "subagent", agent_id="A2", at=T0 + 4 * SECOND),  # after m2 (same run item)
        row("a1y", "subagent", agent_id="A1", at=T0 + 5 * SECOND),
        row("m3", "tool_call", at=T0 + 6 * SECOND),
        row("m4", "assistant", at=T0 + 7 * SECOND),
        row("a3x", "subagent", agent_id="A3", at=T0 + 8 * SECOND),  # after the turn m4
        row("m5", "tool_call", at=T0 + 9 * SECOND),
        row("a2y", "subagent", agent_id="A2", at=T0 + 10 * SECOND),
        row("m6", "tool_result", at=T0 + 11 * SECOND),
    ]
    items = build_items(rows)
    assert shape(items) == ["t:m0", "s3", "s2@A1", "s2@A2", "t:m4", "s1@A3", "s2"]
    run = items[1]
    assert run["agent_id"] is None
    assert [r["id"] for r in run["rows"]] == ["m1", "m2", "m3"]
    a1, a2 = items[2], items[3]
    assert (a1["agent_id"], [r["id"] for r in a1["rows"]]) == ("A1", ["a1x", "a1y"])
    assert (a2["agent_id"], [r["id"] for r in a2["rows"]]) == ("A2", ["a2x", "a2y"])
    assert items[5]["agent_id"] == "A3"
    assert [r["id"] for r in items[6]["rows"]] == ["m5", "m6"]
    # every row appears exactly once
    flat = [i["row"]["id"] for i in items if i["type"] == "turn"]
    flat += [r["id"] for i in items if i["type"] == "steps" for r in i["rows"]]
    assert sorted(flat) == sorted(r["id"] for r in rows)


def test_subagent_before_any_main_row_comes_first():
    rows = [
        row("a0", "subagent", agent_id="A1", at=T0),
        row("a1", "subagent", agent_id="A2", at=T0 + 1 * SECOND),
        row("m0", "human", at=T0 + 2 * SECOND),
        row("a2", "subagent", agent_id="A1", at=T0 + 3 * SECOND),
    ]
    # A1 and A2 start before the first main row: both first, in first-row order;
    # A1's later row stays in its group, not after the turn.
    assert shape(build_items(rows)) == ["s2@A1", "s1@A2", "t:m0"]


def test_agents_at_the_same_place_keep_first_row_order():
    rows = [
        row("m0", "assistant", at=T0),
        row("b", "subagent", agent_id="B", at=T0 + 1 * SECOND),
        row("a", "subagent", agent_id="A", at=T0 + 2 * SECOND),
        row("c", "subagent", agent_id="C", at=T0 + 3 * SECOND),
        row("m1", "human", at=T0 + 4 * SECOND),
    ]
    assert shape(build_items(rows)) == ["t:m0", "s1@B", "s1@A", "s1@C", "t:m1"]


def test_subagent_rows_without_agent_id_form_one_group():
    rows = [
        row("m0", "human", at=T0),
        row("sa0", "subagent", at=T0 + 1 * SECOND),
        row("m1", "tool_call", at=T0 + 2 * SECOND),
        row("sa1", "subagent", at=T0 + 3 * SECOND),
        row("m2", "assistant", at=T0 + 4 * SECOND),
    ]
    items = build_items(rows)
    # the group follows m0 (the last main row before its first row); the main run m1 follows it
    assert shape(items) == ["t:m0", "s2", "s1", "t:m2"]
    assert [r["id"] for r in items[1]["rows"]] == ["sa0", "sa1"]
    assert [r["id"] for r in items[2]["rows"]] == ["m1"]


def test_unsynced_rows_are_plain_turns():
    rows = [
        row("n0", role="user", at=T0),
        row("n1", role="assistant", at=T0 + 1 * SECOND),
        row("n2", role="user", at=T0 + 2 * SECOND),
    ]
    assert all("nuul_sync" not in r["meta"] for r in rows)
    assert shape(build_items(rows)) == ["t:n0", "t:n1", "t:n2"]


def test_unsynced_row_with_null_meta_is_a_plain_turn():
    rows = [{"id": 1, "role": "user", "created_at": T0, "meta": None},
            {"id": 2, "role": "assistant", "created_at": T0 + SECOND}]  # no meta key at all
    assert shape(build_items(rows)) == ["t:1", "t:2"]


def test_equal_created_at_orders_by_source_order_then_id():
    # Batch import: every row shares one created_at. Source order decides; rows without an
    # order come after rows with one; ties fall back to str(id).
    rows = [
        row("z", "tool_call", order=3),
        row("b", "human", order=1),
        row("e", "assistant"),  # no order: after all ordered rows
        row("a", "assistant", order=2),
        row("d", "assistant"),  # no order, id before 'e'
    ]
    items = build_items(rows)
    assert shape(items) == ["t:b", "t:a", "s1", "t:d", "t:e"]
    assert items[2]["rows"][0]["id"] == "z"


def test_equal_created_at_and_order_fall_back_to_id():
    rows = [row("c", "human", order=7), row("a", "human", order=7), row("b", "human", order=7)]
    assert [i["row"]["id"] for i in build_items(rows)] == ["a", "b", "c"]


def test_order_restarts_per_file_but_time_decides_first():
    # `order` restarts at 0 per source file: it only breaks ties inside one created_at.
    rows = [
        row("later_file", "human", order=0, at=T0 + 5 * SECOND),
        row("early_file", "human", order=99, at=T0),
    ]
    assert [i["row"]["id"] for i in build_items(rows)] == ["early_file", "later_file"]


def test_empty_and_steps_only_inputs():
    assert build_items([]) == []
    only_steps = sequence("tool_call", "tool_result", "thinking")
    items = build_items(only_steps)
    assert shape(items) == ["s3"]
    assert items[0]["agent_id"] is None
    only_subagents = [row("a", "subagent", agent_id="A", at=T0), row("b", "subagent", agent_id="B", at=T0 + SECOND)]
    assert shape(build_items(only_subagents)) == ["s1@A", "s1@B"]


def test_build_items_does_not_mutate_its_input():
    rows = list(reversed(sequence("human", "tool_call", "tool_result", "assistant")))
    snapshot = [dict(r) for r in rows]
    originals = list(rows)
    items = build_items(rows)
    assert rows == snapshot
    assert all(a is b for a, b in zip(rows, originals))  # same order, same objects
    assert shape(items) == ["t:r0", "s2", "t:r3"]  # input was reversed, output is chronological
    assert [r["id"] for r in items[1]["rows"]] == ["r1", "r2"]


def test_build_items_accepts_any_sequence():
    assert shape(build_items(tuple(sequence("human", "assistant")))) == ["t:r0", "t:r1"]


def test_large_input_is_linear_and_fast():
    kinds = ["human", "assistant"] + ["tool_call", "tool_result"] * 3 + ["subagent"]
    rows = []
    for i in range(7000):
        kind = kinds[i % len(kinds)]
        rows.append(row(f"id{i:05d}", kind, order=i, at=T0 + (i // 50) * SECOND,
                        agent_id=f"A{(i // len(kinds)) % 54}" if kind == "subagent" else None))
    rows.reverse()
    started = time.perf_counter()
    items = build_items(rows)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0
    counted = sum(1 if i["type"] == "turn" else len(i["rows"]) for i in items)
    assert counted == 7000
    assert len({i["agent_id"] for i in items if i["type"] == "steps"} - {None}) == 54


# --- row_kind --------------------------------------------------------------------------


def test_row_kind_prefers_the_stored_kind():
    assert row_kind(row("x", "tool_result", role="user")) == "tool_result"
    assert row_kind(row("x", "subagent", role="assistant")) == "subagent"


def test_row_kind_falls_back_to_role_without_kind():
    assert row_kind({"role": "user", "meta": {}}) == "human"
    assert row_kind({"role": "assistant", "meta": {}}) == "assistant"
    assert row_kind({"role": "system", "meta": {}}) == "system"
    assert row_kind({"role": "tool", "meta": {}}) == "system"
    assert row_kind({"role": None, "meta": {}}) == "system"


def test_row_kind_on_missing_or_odd_meta_does_not_raise():
    assert row_kind({"role": "user"}) == "human"  # no meta key
    assert row_kind({"role": "user", "meta": None}) == "human"
    assert row_kind({"role": "assistant", "meta": {"nuul_sync": None}}) == "assistant"
    assert row_kind({"role": "assistant", "meta": {"nuul_sync": "oops"}}) == "assistant"
    assert row_kind({"role": "user", "meta": {"nuul_sync": {"kind": None}}}) == "human"
    assert row_kind({"role": "user", "meta": {"nuul_sync": {"kind": ""}}}) == "human"
    assert row_kind({"role": "user", "meta": {"nuul_sync": {"kind": 3}}}) == "human"
    assert row_kind({}) == "system"


# --- order_key -------------------------------------------------------------------------


def test_order_key_is_total_on_odd_rows():
    odd = [
        {"id": "n1", "created_at": None, "meta": None},
        {"id": "n2"},
        {"id": "n3", "created_at": datetime(2026, 1, 1), "meta": {}},  # naive
        {"id": "n4", "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc), "meta": {"nuul_sync": None}},
        {"id": "n5", "created_at": "2026-01-01T00:00:00Z", "meta": {"nuul_sync": {"order": "7"}}},
        {"id": "n6", "created_at": "2026-01-01T00:00:00+02:00", "meta": {"nuul_sync": {"order": True}}},
        {"id": "n7", "created_at": "not a date", "meta": {"nuul_sync": {"order": 1.5}}},
        {"id": "n8", "created_at": 12345, "meta": "weird"},
        {"id": None, "created_at": None, "meta": {}},
    ]
    keys = [order_key(r) for r in odd]  # must not raise
    assert len(sorted(keys)) == len(odd)  # all pairwise comparable


def test_order_key_none_created_at_sorts_first():
    early = {"id": "a", "created_at": datetime(1970, 1, 1, tzinfo=timezone.utc)}
    assert order_key({"id": "z", "created_at": None}) < order_key(early)
    assert order_key({"id": "z"}) < order_key(early)


def test_order_key_compares_aware_datetimes_by_instant():
    plus2 = timezone(timedelta(hours=2))
    a = {"id": "a", "created_at": datetime(2026, 1, 1, 12, 0, tzinfo=plus2)}  # 10:00 UTC
    b = {"id": "b", "created_at": datetime(2026, 1, 1, 11, 0, tzinfo=timezone.utc)}  # 11:00 UTC
    assert order_key(a) < order_key(b)
    same_instant = {"id": "c", "created_at": datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)}
    assert order_key(a)[:-1] == order_key(same_instant)[:-1]  # equal up to the id tiebreak


def test_order_key_treats_naive_as_utc_and_never_mixes():
    naive = {"id": "n", "created_at": datetime(2026, 1, 1, 10, 0)}
    aware = {"id": "n", "created_at": datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)}
    later = {"id": "n", "created_at": datetime(2026, 1, 1, 10, 0, 1, tzinfo=timezone.utc)}
    assert order_key(naive) == order_key(aware)
    assert order_key(naive) < order_key(later)
    assert order_key(later) > order_key(naive)


def test_order_key_parses_iso_strings():
    as_str = {"id": "s", "created_at": "2026-01-01T10:00:00Z"}
    as_dt = {"id": "s", "created_at": datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)}
    assert order_key(as_str) == order_key(as_dt)
    offset = {"id": "s", "created_at": "2026-01-01T12:00:00+02:00"}
    assert order_key(offset) == order_key(as_dt)
    microseconds = {"id": "s", "created_at": "2026-01-01T10:00:00.250000+00:00"}
    assert order_key(microseconds) > order_key(as_dt)
    naive_str = {"id": "s", "created_at": "2026-01-01T10:00:00"}
    assert order_key(naive_str) == order_key(as_dt)


def test_order_key_unparseable_created_at_sorts_like_none():
    assert order_key({"id": "x", "created_at": "garbage"}) == order_key({"id": "x", "created_at": None})


def test_order_key_order_int_else_sentinel_then_id():
    with_order = order_key(row("b", "human", order=5))
    without = order_key(row("b", "human"))
    assert with_order < without
    assert order_key(row("b", "human", order=0)) < with_order
    for bad in ("7", 1.5, True, None, [1]):
        r = {"id": "b", "created_at": T0, "meta": {"nuul_sync": {"order": bad}}}
        assert order_key(r) == without, bad
    assert order_key(row("a", "human", order=5)) < order_key(row("b", "human", order=5))
    # id is compared as text
    assert order_key({"id": 10, "created_at": T0}) < order_key({"id": 9, "created_at": T0})  # "10" < "9"


# --- steps_summary ---------------------------------------------------------------------


def calls(*names):
    """Tool-call rows t0.. (one second apart) and the tool_names mapping for them."""
    rows, names_by_id = [], {}
    for i, name in enumerate(names):
        r = row(f"t{i}", "tool_call", at=T0 + i * SECOND)
        rows.append(r)
        names_by_id[f"t{i}"] = name
    return rows, names_by_id


def test_steps_summary_counts_and_top_tools():
    tc, names = calls("Bash", "Read", "Bash", "Edit", "Bash", "Read", "Grep", "Glob", "Write", "Bash")
    results = [row(f"r{i}", "tool_result", at=T0 + (20 + i) * SECOND) for i in range(3)]
    thinking = [row("th", "thinking", at=T0 + 30 * SECOND)]
    rows = tc + results + thinking
    summary = steps_summary(rows, names)
    assert summary["count"] == 14
    assert summary["kinds"] == {"tool_call": 10, "tool_result": 3, "thinking": 1}
    assert list(summary["tools"].items()) == [("Bash", 4), ("Read", 2), ("Edit", 1), ("Glob", 1), ("Grep", 1)]
    assert summary["first_message_id"] == "t0"
    assert summary["last_message_id"] == "th"
    assert summary["agent_id"] is None
    assert set(summary) == {"count", "kinds", "tools", "first_message_id", "last_message_id", "agent_id"}


def test_steps_summary_tools_are_deterministic_on_ties_and_capped_at_five():
    tc, names = calls("e", "d", "c", "b", "a", "f", "g")  # seven tools, one call each
    summary = steps_summary(tc, names)
    assert list(summary["tools"].items()) == [("a", 1), ("b", 1), ("c", 1), ("d", 1), ("e", 1)]
    # same input in another order gives the same output
    shuffled = steps_summary(list(reversed(tc)), names)
    assert shuffled["tools"] == summary["tools"]
    assert list(shuffled["tools"]) == list(summary["tools"])


def test_steps_summary_counts_tool_names_only_for_tool_calls_with_a_known_name():
    rows = [
        row("c1", "tool_call", at=T0),
        row("c2", "tool_call", at=T0 + SECOND),  # no entry: not a named tool
        row("r1", "tool_result", at=T0 + 2 * SECOND),  # has an entry but is not a call
        row("c3", "tool_call", at=T0 + 3 * SECOND),
    ]
    summary = steps_summary(rows, {"c1": "Bash", "r1": "Bash", "c3": "Read"})
    assert summary["tools"] == {"Bash": 1, "Read": 1}
    assert summary["kinds"] == {"tool_call": 3, "tool_result": 1}
    assert summary["count"] == 4


def test_steps_summary_looks_names_up_by_string_id():
    rows = [{"id": 42, "role": "assistant", "created_at": T0, "meta": {"nuul_sync": {"kind": "tool_call"}}}]
    assert steps_summary(rows, {"42": "Bash"})["tools"] == {"Bash": 1}


def test_steps_summary_first_and_last_follow_chronological_order():
    rows = list(reversed(sequence("tool_call", "tool_result", "thinking")))
    summary = steps_summary(rows, {})
    assert summary["first_message_id"] == "r0"
    assert summary["last_message_id"] == "r2"
    assert summary["tools"] == {}


def test_steps_summary_reports_the_agent_of_a_subagent_group():
    rows = [row("a", "subagent", agent_id="A7", at=T0), row("b", "subagent", agent_id="A7", at=T0 + SECOND)]
    summary = steps_summary(rows, {})
    assert summary["agent_id"] == "A7"
    assert summary["kinds"] == {"subagent": 2}
    assert steps_summary([row("c", "subagent", at=T0)], {})["agent_id"] is None


def test_steps_summary_of_build_items_group_matches():
    rows = sequence("human", "tool_call", "tool_result", "assistant")
    group = build_items(rows)[1]
    summary = steps_summary(group["rows"], {"r1": "Bash"})
    assert summary["count"] == 2
    assert summary["first_message_id"] == "r1" and summary["last_message_id"] == "r2"
    assert summary["tools"] == {"Bash": 1}


def test_steps_summary_of_empty_rows_does_not_raise():
    assert steps_summary([], {}) == {
        "count": 0,
        "kinds": {},
        "tools": {},
        "first_message_id": None,
        "last_message_id": None,
        "agent_id": None,
    }


def test_steps_summary_does_not_mutate_its_input():
    rows = list(reversed(sequence("tool_call", "tool_result")))
    ids = [r["id"] for r in rows]
    steps_summary(rows, {})
    assert [r["id"] for r in rows] == ids


# --- tool_name and step_summary: the stored text shapes ----------------------------------------------
# nuul_sync stores a tool call as fenced, pretty-printed JSON; the reader sees only the first 300 chars.


def stored(block):
    import json

    return "```json\n" + json.dumps(block, ensure_ascii=False, indent=2) + "\n```"


CLAUDE_CALL = stored({"type": "tool_use", "id": "toolu_01", "name": "Bash", "input": {"command": "ls -la\npwd"}})
CODEX_CALL = stored({"type": "function_call", "name": "exec_command", "arguments": '{"cmd":"ls"}', "call_id": "c1"})


def test_tool_name_reads_the_top_level_name_of_a_claude_and_a_codex_call():
    assert tool_name(CLAUDE_CALL[:300]) == "Bash"
    assert tool_name(CODEX_CALL[:300]) == "exec_command"


def test_tool_name_ignores_nested_name_keys_and_survives_the_cut():
    nested = stored({"type": "tool_use", "id": "t", "input": {"name": "nested"}, "name": "Late"})
    assert tool_name(nested) == "Late"  # only the top-level key counts, wherever it stands
    assert tool_name(stored({"type": "tool_use", "input": {"name": "nested"}})) is None
    assert tool_name(CLAUDE_CALL[:60]) is None  # cut before the name: not counted, no guess
    assert tool_name(stored({"name": 'sa"y'})) == 'sa"y'


def test_tool_name_of_anything_else_is_none_and_never_raises():
    for head in ("", None, "plain text", "```json\n{", '"name": "x"', "```json\n{\n  \"name\": \"cut"):
        assert tool_name(head) is None


def test_step_summary_by_kind():
    result = stored({"tool_use_id": "t", "type": "tool_result", "content": "\n\nerste echte Zeile\nzweite", "is_error": False})
    attachment = stored({"type": "tool_result", "attachment": {"type": "hook_success", "hookName": "SessionStart:startup"}})
    assert step_summary("tool_call", CLAUDE_CALL[:300]) == "Bash: ls -la"
    assert step_summary("tool_call", CODEX_CALL[:300]) == 'exec_command: {"cmd":"ls"}'
    assert step_summary("tool_result", result[:300]) == "erste echte Zeile"
    assert step_summary("system", attachment[:300]) == "SessionStart:startup"
    assert step_summary("thinking", "\n  Ich   denke\nweiter") == "Ich denke"
    assert step_summary("subagent", "Pruefe Modul a.\nZweite Zeile") == "Pruefe Modul a."


def test_step_summary_is_one_line_of_at_most_160_chars_and_never_raises():
    assert step_summary("thinking", "w" * 500) == "w" * 159 + "\u2026"
    assert step_summary("tool_call", "no json at all") == "no json at all"
    assert step_summary("tool_call", stored({"type": "tool_use", "name": "Bash", "input": {}})) == "Bash"
    for head in (None, "", "   \n\n", "```json\n{\n  ", '```json\n{\n  "content": "cut off \\'):
        summary = step_summary("tool_result", head)
        assert isinstance(summary, str) and len(summary) <= 160 and "\n" not in summary


# --- item_index and page_window --------------------------------------------------------------------


def _turn(id, size=10):
    return {"type": "turn", "row": {"id": id, "size": size}}


def _steps(*ids):
    return {"type": "steps", "agent_id": None, "rows": [{"id": i} for i in ids]}


def test_item_index_finds_a_turn_and_a_row_inside_a_steps_item():
    items = [_turn("a"), _steps("s1", "s2"), _turn("b")]

    assert [item_index(items, m) for m in ("a", "s2", "b")] == [0, 1, 2]
    assert item_index(items, "nope") is None


def test_page_window_applies_the_limit_and_the_byte_cut_in_both_directions():
    items = [_turn(str(i), 300_000) for i in range(5)]

    assert page_window(items, start=1, limit=10) == (1, 3)  # a third 300 kB turn would pass 800 kB
    assert page_window(items, before=5, limit=10) == (3, 5)
    assert page_window(items, before=0, limit=10) == (0, 0)
    assert page_window([_turn("x", PAGE_BYTES * 2), _turn("y")], before=1, limit=5) == (0, 1)
    assert page_window([_turn("x"), _turn("y", PAGE_BYTES * 2)], start=1, limit=5) == (1, 2)


def test_page_windows_tile_the_list_forward_and_backward():
    sizes = [10, 500_000, 400_000, 0, 700_000, 10, 10, 900_000, 5, 5, 5]
    items = [_steps(f"s{i}") if n == 0 else _turn(str(i), n) for i, n in enumerate(sizes)]
    for limit in (1, 3, 4, 40):
        cursor, forward = 0, []
        while cursor < len(items):
            lo, hi = page_window(items, start=cursor, limit=limit)
            assert lo == cursor and hi > lo
            forward.append((lo, hi))
            cursor = hi
        cursor, backward = len(items), []
        while cursor > 0:
            lo, hi = page_window(items, before=cursor, limit=limit)
            assert hi == cursor and lo < hi
            backward.append((lo, hi))
            cursor = lo
        for pages in (forward, backward):
            flat = [i for lo, hi in sorted(pages) for i in range(lo, hi)]
            assert flat == list(range(len(items)))
