"""
Unit tests for apps/llm_export_parser.py

Pure-function tests: format detection and normalization of ChatGPT and
Claude conversations.json exports. No database required.
"""

import pytest
from datetime import datetime

from apps.llm_export_parser import (
    detect_llm_export_format,
    parse_chatgpt_export,
    parse_claude_export,
    parse_llm_export,
)


# --- Fixtures: minimal but structurally faithful export samples ---


def make_chatgpt_export():
    """Two conversations in the real ChatGPT export shape (mapping node graph)."""
    return [
        {
            "title": "Erste Unterhaltung",
            "create_time": 1700000000.0,
            "update_time": 1700003600.0,
            "mapping": {
                "root": {
                    "id": "root",
                    "message": None,
                    "parent": None,
                    "children": ["n1"],
                },
                "n1": {
                    "id": "n1",
                    "message": {
                        "id": "n1",
                        "author": {"role": "user"},
                        "create_time": 1700000100.0,
                        "content": {
                            "content_type": "text",
                            "parts": ["Wie funktioniert Photosynthese im Detail?"],
                        },
                    },
                    "parent": "root",
                    "children": ["n2"],
                },
                "n2": {
                    "id": "n2",
                    "message": {
                        "id": "n2",
                        "author": {"role": "assistant"},
                        "create_time": 1700000200.0,
                        "content": {
                            "content_type": "text",
                            "parts": ["Photosynthese wandelt Lichtenergie in chemische Energie um."],
                        },
                    },
                    "parent": "n1",
                    "children": ["n3"],
                },
                # system message must be dropped
                "n3": {
                    "id": "n3",
                    "message": {
                        "id": "n3",
                        "author": {"role": "system"},
                        "create_time": 1700000300.0,
                        "content": {"content_type": "text", "parts": ["system prompt"]},
                    },
                    "parent": "n2",
                    "children": [],
                },
            },
        },
        {
            "title": "Zweite Unterhaltung",
            "create_time": 1700100000.0,
            "mapping": {
                "m1": {
                    "id": "m1",
                    "message": {
                        "id": "m1",
                        "author": {"role": "user"},
                        "create_time": 1700100100.0,
                        "content": {
                            "content_type": "text",
                            "parts": ["Schreib mir ein Haiku über den Herbst bitte."],
                        },
                    },
                    "parent": None,
                    "children": [],
                },
            },
        },
    ]


def make_claude_export():
    """Two conversations in the real Claude export shape (chat_messages list)."""
    return [
        {
            "uuid": "aaaa-1111",
            "name": "Claude Gespräch Eins",
            "created_at": "2024-05-01T12:00:00.000000Z",
            "updated_at": "2024-05-01T13:00:00.000000Z",
            "account": {"uuid": "acc-1"},
            "chat_messages": [
                {
                    "uuid": "msg-1",
                    "text": "Erkläre mir bitte den Unterschied zwischen TCP und UDP.",
                    "content": [
                        {"type": "text", "text": "Erkläre mir bitte den Unterschied zwischen TCP und UDP."}
                    ],
                    "sender": "human",
                    "created_at": "2024-05-01T12:00:10.000000Z",
                },
                {
                    "uuid": "msg-2",
                    "text": "TCP ist verbindungsorientiert, UDP verbindungslos.",
                    "content": [
                        {"type": "text", "text": "TCP ist verbindungsorientiert, UDP verbindungslos."}
                    ],
                    "sender": "assistant",
                    "created_at": "2024-05-01T12:00:20.000000Z",
                },
            ],
        },
        {
            "uuid": "bbbb-2222",
            "name": "",
            "created_at": "2024-06-01T09:00:00.000000Z",
            "chat_messages": [
                {
                    "uuid": "msg-3",
                    # newer exports may leave "text" empty and use the content array
                    "text": "",
                    "content": [
                        {"type": "text", "text": "Was ist ein Monad in Haskell, ganz praktisch erklärt?"}
                    ],
                    "sender": "human",
                    "created_at": "2024-06-01T09:00:05.000000Z",
                },
            ],
        },
    ]


# --- Detection ---


@pytest.mark.unit
class TestDetection:
    def test_detects_chatgpt_list(self):
        assert detect_llm_export_format(make_chatgpt_export()) == "chatgpt"

    def test_detects_chatgpt_single_conversation_dict(self):
        assert detect_llm_export_format(make_chatgpt_export()[0]) == "chatgpt"

    def test_detects_claude_list(self):
        assert detect_llm_export_format(make_claude_export()) == "claude"

    def test_detects_claude_single_conversation_dict(self):
        assert detect_llm_export_format(make_claude_export()[0]) == "claude"

    def test_generic_json_is_not_detected(self):
        assert detect_llm_export_format({"foo": "bar"}) is None
        assert detect_llm_export_format([{"foo": "bar"}]) is None
        assert detect_llm_export_format([]) is None
        assert detect_llm_export_format("just a string") is None
        assert detect_llm_export_format([1, 2, 3]) is None


# --- ChatGPT parsing ---


@pytest.mark.unit
class TestChatGPTParsing:
    def test_preserves_conversation_split(self):
        convs = parse_chatgpt_export(make_chatgpt_export())
        assert len(convs) == 2
        assert convs[0]["title"] == "Erste Unterhaltung"
        assert convs[1]["title"] == "Zweite Unterhaltung"

    def test_preserves_messages_with_roles_and_order(self):
        convs = parse_chatgpt_export(make_chatgpt_export())
        msgs = convs[0]["messages"]
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert "Photosynthese" in msgs[0]["content"]
        assert "Lichtenergie" in msgs[1]["content"]

    def test_drops_system_messages(self):
        convs = parse_chatgpt_export(make_chatgpt_export())
        roles = [m["role"] for c in convs for m in c["messages"]]
        assert "system" not in roles

    def test_converts_unix_timestamps(self):
        convs = parse_chatgpt_export(make_chatgpt_export())
        assert convs[0]["created_at"] == datetime.fromtimestamp(1700000000.0)
        assert convs[0]["messages"][0]["created_at"] == datetime.fromtimestamp(1700000100.0)

    def test_skips_conversations_without_messages(self):
        data = make_chatgpt_export()
        data.append({"title": "Leer", "mapping": {}})
        convs = parse_chatgpt_export(data)
        assert len(convs) == 2


# --- Claude parsing ---


@pytest.mark.unit
class TestClaudeParsing:
    def test_preserves_conversation_split(self):
        convs = parse_claude_export(make_claude_export())
        assert len(convs) == 2
        assert convs[0]["title"] == "Claude Gespräch Eins"

    def test_maps_human_sender_to_user_role(self):
        convs = parse_claude_export(make_claude_export())
        msgs = convs[0]["messages"]
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert "TCP" in msgs[0]["content"]

    def test_falls_back_to_content_array_when_text_empty(self):
        convs = parse_claude_export(make_claude_export())
        assert "Monad" in convs[1]["messages"][0]["content"]

    def test_parses_iso_timestamps(self):
        convs = parse_claude_export(make_claude_export())
        created = convs[0]["created_at"]
        assert created is not None
        assert created.year == 2024 and created.month == 5

    def test_untitled_conversation_gets_fallback_title(self):
        convs = parse_claude_export(make_claude_export())
        assert convs[1]["title"]  # non-empty fallback


# --- Unified entry point ---


@pytest.mark.unit
class TestUnifiedParse:
    def test_dispatches_chatgpt(self):
        fmt, convs = parse_llm_export(make_chatgpt_export())
        assert fmt == "chatgpt"
        assert len(convs) == 2

    def test_dispatches_claude(self):
        fmt, convs = parse_llm_export(make_claude_export())
        assert fmt == "claude"
        assert len(convs) == 2

    def test_generic_returns_none(self):
        fmt, convs = parse_llm_export({"random": "json"})
        assert fmt is None
        assert convs == []
