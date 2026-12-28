# api/apps/llm_export_parser.py
"""
Detection and normalization of LLM conversation exports (conversations.json).

Supported formats:
- ChatGPT data export: list of conversations, each with a "mapping" node graph
- Claude data export:  list of conversations, each with a "chat_messages" list

Both are normalized into the same shape so bulk import can store them
structure-preserving (one conversation row per exported conversation, one
message row per message, roles and original timestamps intact):

    {
        "title": str,
        "created_at": datetime | None,
        "source_id": str | None,      # export-side conversation id, if any
        "messages": [
            {"role": "user"|"assistant", "content": str, "created_at": datetime | None}
        ],
    }
"""

from datetime import datetime
from typing import Dict, List, Optional, Tuple

MIN_CONTENT_LENGTH = 1  # keep even short messages; structure matters here


# --- Detection ---


def detect_llm_export_format(data) -> Optional[str]:
    """Detect whether parsed JSON is a ChatGPT or Claude conversation export.

    Returns "chatgpt", "claude", or None for anything else.
    """

    if isinstance(data, dict):
        candidates = [data]
    elif isinstance(data, list) and data:
        candidates = [item for item in data[:5] if isinstance(item, dict)]
        if not candidates:
            return None
    else:
        return None

    chatgpt_hits = sum(1 for c in candidates if isinstance(c.get("mapping"), dict))
    claude_hits = sum(1 for c in candidates if isinstance(c.get("chat_messages"), list))

    if chatgpt_hits and chatgpt_hits >= claude_hits:
        return "chatgpt"
    if claude_hits:
        return "claude"

    # ChatGPT wrapper variant: {"conversations": [...]}
    if (
        isinstance(data, dict)
        and isinstance(data.get("conversations"), list)
        and data["conversations"]
    ):
        return detect_llm_export_format(data["conversations"])

    return None


def parse_llm_export(data) -> Tuple[Optional[str], List[Dict]]:
    """Detect format and parse in one step.

    Returns (format, normalized_conversations); (None, []) if not an LLM export.
    """

    fmt = detect_llm_export_format(data)
    if fmt == "chatgpt":
        return fmt, parse_chatgpt_export(data)
    if fmt == "claude":
        return fmt, parse_claude_export(data)
    return None, []


# --- ChatGPT ---


def parse_chatgpt_export(data) -> List[Dict]:
    """Normalize a ChatGPT export (mapping node graph) into conversations."""

    if isinstance(data, dict):
        raw_conversations = data.get("conversations", [data])
    elif isinstance(data, list):
        raw_conversations = data
    else:
        return []

    conversations = []
    for idx, conv in enumerate(raw_conversations):
        if not isinstance(conv, dict):
            continue

        messages = _extract_chatgpt_messages(conv.get("mapping") or {})
        if not messages:
            continue

        title = (conv.get("title") or "").strip() or f"ChatGPT Conversation {idx + 1}"
        conversations.append(
            {
                "title": title[:200],
                "created_at": _from_unix(conv.get("create_time")),
                "source_id": conv.get("id") or conv.get("conversation_id"),
                "messages": messages,
            }
        )

    return conversations


def _extract_chatgpt_messages(mapping: Dict) -> List[Dict]:
    messages = []
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue

        author = msg.get("author") or {}
        role = author.get("role", "") if isinstance(author, dict) else str(author)
        role = role.lower()
        if role not in ("user", "assistant"):
            continue

        content = _extract_chatgpt_content(msg)
        if len(content) < MIN_CONTENT_LENGTH:
            continue

        messages.append(
            {
                "role": role,
                "content": content,
                "created_at": _from_unix(msg.get("create_time")),
            }
        )

    # mapping is a graph with no guaranteed key order; sort by timestamp
    messages.sort(key=lambda m: m["created_at"] or datetime.min)
    return messages


def _extract_chatgpt_content(msg: Dict) -> str:
    content = msg.get("content")
    if isinstance(content, dict):
        parts = content.get("parts")
        if isinstance(parts, list):
            # multimodal parts can be dicts (images etc.) — keep text only
            text_parts = [p.strip() for p in parts if isinstance(p, str) and p.strip()]
            if text_parts:
                return "\n".join(text_parts)
        text = content.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()

    for field in ("text", "message"):
        value = msg.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


# --- Claude ---


def parse_claude_export(data) -> List[Dict]:
    """Normalize a Claude export (chat_messages lists) into conversations."""

    raw_conversations = [data] if isinstance(data, dict) else data
    if not isinstance(raw_conversations, list):
        return []

    conversations = []
    for idx, conv in enumerate(raw_conversations):
        if not isinstance(conv, dict):
            continue

        messages = []
        for msg in conv.get("chat_messages") or []:
            if not isinstance(msg, dict):
                continue

            sender = (msg.get("sender") or "").lower()
            role = {"human": "user", "assistant": "assistant"}.get(sender)
            if role is None:
                continue

            content = _extract_claude_content(msg)
            if len(content) < MIN_CONTENT_LENGTH:
                continue

            messages.append(
                {
                    "role": role,
                    "content": content,
                    "created_at": _from_iso(msg.get("created_at")),
                }
            )

        if not messages:
            continue

        title = (conv.get("name") or "").strip() or f"Claude Conversation {idx + 1}"
        conversations.append(
            {
                "title": title[:200],
                "created_at": _from_iso(conv.get("created_at")),
                "source_id": conv.get("uuid"),
                "messages": messages,
            }
        )

    return conversations


def _extract_claude_content(msg: Dict) -> str:
    text = msg.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()

    # newer exports: content is a list of {"type": "text", "text": ...} blocks
    blocks = msg.get("content")
    if isinstance(blocks, list):
        text_parts = [
            b["text"].strip()
            for b in blocks
            if isinstance(b, dict)
            and b.get("type") == "text"
            and isinstance(b.get("text"), str)
            and b["text"].strip()
        ]
        if text_parts:
            return "\n".join(text_parts)

    return ""


# --- Timestamp helpers ---


def _from_unix(value) -> Optional[datetime]:
    if isinstance(value, (int, float)) and value > 0:
        try:
            return datetime.fromtimestamp(value)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _from_iso(value) -> Optional[datetime]:
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(
                tzinfo=None
            )
        except ValueError:
            return None
    return None
