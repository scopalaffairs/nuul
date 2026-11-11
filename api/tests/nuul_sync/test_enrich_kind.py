"""classify_kind: message kind from the raw source event. Pure, no database."""
import pytest

from scripts.nuul_sync.enrich import KINDS, STEP_KINDS, classify_kind


def cc(role, content, **extra):
    """Claude Code / Cowork transcript event."""
    return {"type": role, "message": {"role": role, "content": content}, **extra}


def codex_message(role, text):
    return {"type": "response_item", "timestamp": "2026-11-01T10:00:00Z",
            "payload": {"type": "message", "role": role,
                        "content": [{"type": "input_text", "text": text}]}}


def codex_item(payload_type, **extra):
    return {"type": "response_item", "timestamp": "2026-11-01T10:00:00Z",
            "payload": {"type": payload_type, **extra}}


def test_constants():
    assert KINDS == ("human", "assistant", "thinking", "tool_call", "tool_result",
                     "system", "internal", "subagent")
    assert STEP_KINDS == ("thinking", "tool_call", "tool_result", "system", "internal", "subagent")
    assert set(STEP_KINDS) < set(KINDS)


def test_sidechain_beats_every_other_rule():
    raw = {"type": "user", "isSidechain": True, "agentId": "a1",
           "message": {"role": "user", "content": [{"type": "tool_result"}]}}
    assert classify_kind("claude_code", raw, "user") == ("subagent", "a1")


def test_sidechain_beats_internal_flag_attachment_and_assistant():
    assert classify_kind("claude_code", cc("assistant", [{"type": "text", "text": "hi"}],
                                           isSidechain=True, agentId="a2"),
                         "assistant") == ("subagent", "a2")
    attachment = {"type": "attachment", "isSidechain": True, "agentId": "a3", "attachment": {}}
    assert classify_kind("claude_code", attachment, "tool") == ("subagent", "a3")
    assert classify_kind("claude_code", {"isSidechain": True, "agentId": "a4"}, "event",
                         internal=True) == ("subagent", "a4")


def test_sidechain_without_agent_id_has_none():
    assert classify_kind("claude_code", cc("user", "task", isSidechain=True), "user") == ("subagent", None)
    assert classify_kind("claude_code", cc("user", "task", isSidechain=True, agentId=7), "user") == ("subagent", None)


def test_sidechain_flag_must_be_true_and_is_a_claude_code_rule():
    assert classify_kind("claude_code", cc("user", "hi", isSidechain=False, agentId="a1"), "user") == ("human", None)
    assert classify_kind("claude_code", cc("user", "hi", isSidechain="yes"), "user") == ("human", None)
    assert classify_kind("codex", codex_message("user", "hi") | {"isSidechain": True}, "user") == ("human", None)


def test_agent_id_is_only_set_for_subagent():
    raw = cc("user", "hi", agentId="a1")
    assert classify_kind("claude_code", raw, "user") == ("human", None)


def test_api_request_blob_is_internal_even_without_flag():
    assert classify_kind("claude_code", {"type": "api-request-blob"}, "user")[0] == "internal"
    assert classify_kind("claude_cowork", {"type": "api-request-blob"}, "event")[0] == "internal"


def test_api_request_blob_in_a_subagent_file_stays_internal():
    # The real blob events of a subagent file carry agentId but not isSidechain.
    blob = {"type": "api-request-blob", "agentId": "a1", "message": {"role": "user", "content": "x"}}
    assert classify_kind("claude_code", blob, "event", internal=True) == ("internal", None)


def test_internal_flag_beats_role_based_rules():
    raw = cc("user", [{"type": "tool_result"}])
    assert classify_kind("claude_code", raw, "event", internal=True) == ("internal", None)
    assert classify_kind("claude_code", cc("assistant", [{"type": "text", "text": "hi"}]),
                         "assistant", internal=True)[0] == "internal"
    assert classify_kind("codex", codex_message("user", "hi"), "user", internal=True)[0] == "internal"


@pytest.mark.parametrize("provider", ["claude_code", "claude_cowork"])
def test_claude_code_user_rules(provider):
    tool_result = cc("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}])
    assert classify_kind(provider, tool_result, "user") == ("tool_result", None)

    mixed = cc("user", [{"type": "text", "text": "note"}, {"type": "tool_result", "content": "ok"}])
    assert classify_kind(provider, mixed, "user")[0] == "tool_result"

    for marker in ("<system-reminder>", "<command-name>", "<command-message>",
                   "<local-command-stdout>", "<local-command-caveat>", "<user-prompt-submit-hook>",
                   "<task-notification>", "<bash-input>", "<bash-stdout>", "<bash-stderr>",
                   '<scheduled-task name="weekly-digest">'):
        text = marker + "\nbody"
        assert classify_kind(provider, cc("user", text), "user")[0] == "system", marker
        assert classify_kind(provider, cc("user", [{"type": "text", "text": text}]), "user")[0] == "system", marker
        assert classify_kind(provider, cc("user", "  \n" + text), "user")[0] == "system", marker

    assert classify_kind(provider, cc("user", "wir diskutieren nun DARVO"), "user") == ("human", None)
    assert classify_kind(provider, cc("user", [{"type": "text", "text": "hello"}]), "user")[0] == "human"
    assert classify_kind(provider, cc("user", "ask about <system-reminder> tags"), "user")[0] == "human"
    # image only, no text block at all
    assert classify_kind(provider, cc("user", [{"type": "image"}]), "user")[0] == "human"


@pytest.mark.parametrize("provider", ["claude_code", "claude_cowork"])
def test_claude_code_assistant_rules(provider):
    text = cc("assistant", [{"type": "text", "text": "Sure."}])
    assert classify_kind(provider, text, "assistant") == ("assistant", None)

    text_and_tool = cc("assistant", [{"type": "text", "text": "Reading."},
                                     {"type": "tool_use", "id": "t1", "name": "Read", "input": {}}])
    assert classify_kind(provider, text_and_tool, "assistant")[0] == "assistant"

    tool_only = cc("assistant", [{"type": "tool_use", "id": "t1", "name": "Read", "input": {}}])
    assert classify_kind(provider, tool_only, "assistant") == ("tool_call", None)

    blank_text_and_tool = cc("assistant", [{"type": "text", "text": "  "}, {"type": "tool_use"}])
    assert classify_kind(provider, blank_text_and_tool, "assistant")[0] == "tool_call"

    thinking = cc("assistant", [{"type": "thinking", "thinking": "hmm"}])
    assert classify_kind(provider, thinking, "assistant") == ("thinking", None)

    assert classify_kind(provider, cc("assistant", "plain string answer"), "assistant")[0] == "assistant"
    # nothing recognisable: a step, never dialogue
    assert classify_kind(provider, cc("assistant", []), "assistant")[0] == "system"


@pytest.mark.parametrize("provider", ["claude_code", "claude_cowork"])
def test_attachment_event_is_system(provider):
    raw = {"type": "attachment", "uuid": "u1", "attachment": {"type": "skill_listing"}}
    assert classify_kind(provider, raw, "tool") == ("system", None)
    # the event type decides, not a message-like body
    with_body = {"type": "attachment", "message": {"role": "user", "content": "looks like dialogue"}}
    assert classify_kind(provider, with_body, "user") == ("system", None)


@pytest.mark.parametrize("provider", ["claude_code", "claude_cowork"])
def test_claude_code_event_without_message_or_with_other_role_is_system(provider):
    assert classify_kind(provider, {"type": "artifact", "message": {"content": [{"type": "image"}]}},
                         "event")[0] == "system"
    assert classify_kind(provider, {"type": "user"}, "user")[0] == "system"
    assert classify_kind(provider, {"type": "assistant", "message": "x"}, "assistant")[0] == "system"
    assert classify_kind(provider, {}, "tool")[0] == "system"


def test_codex_message_rules():
    assert classify_kind("codex", codex_message("user", "please fix the bug"), "user") == ("human", None)
    assert classify_kind("codex", codex_message("user", "# Brain Simulation\n\nPlan ..."), "user")[0] == "human"
    assert classify_kind("codex", codex_message("assistant", "Done."), "assistant") == ("assistant", None)
    assert classify_kind("codex", codex_message("developer", "<permissions instructions>"), "developer") == ("system", None)


@pytest.mark.parametrize("text", [
    "# AGENTS.md instructions for /Users/mother/projects",
    "<environment_context>\n  <cwd>/work</cwd>",
    "<user_instructions>\nbe brief",
    "<permissions instructions>\nsandbox",
    "<external_context>\n...",
    "<send_user_message>\n...",
    "<heartbeat>",
    "<external_browser_tabs>\n...",
    '<in-app-browser-context source="ambient-ui-state">',
    "\n  <environment_context>",
])
def test_codex_injected_user_blocks_are_system(text):
    assert classify_kind("codex", codex_message("user", text), "user") == ("system", None)


def test_codex_user_message_with_string_content():
    raw = {"type": "response_item", "payload": {"type": "message", "role": "user", "content": "just text"}}
    assert classify_kind("codex", raw, "user")[0] == "human"
    raw["payload"]["content"] = "<environment_context>"
    assert classify_kind("codex", raw, "user")[0] == "system"


def test_codex_rules():
    assert classify_kind("codex", codex_item("reasoning", summary=[]), "assistant") == ("thinking", None)
    assert classify_kind("codex", codex_item("function_call", name="shell"), "assistant") == ("tool_call", None)
    assert classify_kind("codex", codex_item("custom_tool_call", name="apply_patch"), "assistant")[0] == "tool_call"
    assert classify_kind("codex", codex_item("function_call_output", output="ok"), "tool") == ("tool_result", None)
    assert classify_kind("codex", codex_item("custom_tool_call_output", output="ok"), "tool")[0] == "tool_result"


@pytest.mark.parametrize("payload_type", ["additional_tools", "compaction", "agent_message", "something_new"])
def test_codex_other_payload_types_are_system(payload_type):
    assert classify_kind("codex", codex_item(payload_type), "assistant") == ("system", None)


def test_web_providers_map_by_role():
    for provider in ("chatgpt", "claude"):
        assert classify_kind(provider, {}, "user") == ("human", None)
        assert classify_kind(provider, {}, "assistant") == ("assistant", None)
        assert classify_kind(provider, {}, "system")[0] == "system"
        assert classify_kind(provider, {}, "tool")[0] == "system"
        assert classify_kind(provider, {}, "event")[0] == "system"


def test_unknown_shapes_never_return_none():
    for p in ("claude_code", "claude_cowork", "codex", "chatgpt", "claude", "no-such-provider"):
        for role in ("event", "user", "assistant", "tool", "developer", "", None):
            kind, agent_id = classify_kind(p, None, role)
            assert kind in KINDS
            assert agent_id is None


def test_malformed_raw_never_raises_and_stays_in_kinds():
    weird = [
        [], "text", 42, {"type": ["a"]}, {"type": {"x": 1}}, {"message": 5}, {"message": None},
        {"message": {"role": "user", "content": None}},
        {"message": {"role": "user", "content": [None, 3, "s", {"type": ["t"]}, {"type": "text", "text": None}]}},
        {"message": {"role": "assistant", "content": [None, {"type": 5}, {"type": "text", "text": 7}]}},
        {"payload": 5}, {"payload": None}, {"payload": {"type": ["x"]}},
        {"payload": {"type": "message", "role": "user", "content": [None, {"text": 3}]}},
        {"payload": {"type": "message", "role": ["user"], "content": {}}},
        {"isSidechain": True, "agentId": ["x"]},
    ]
    for provider in ("claude_code", "claude_cowork", "codex", "chatgpt", "claude"):
        for raw in weird:
            for role in ("user", "assistant", "event", "tool", None):
                for internal in (False, True):
                    kind, agent_id = classify_kind(provider, raw, role, internal)
                    assert kind in KINDS
                    assert agent_id is None or isinstance(agent_id, str)
                    assert (agent_id is None) or kind == "subagent"
