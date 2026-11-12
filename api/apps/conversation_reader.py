"""
Conversation reader: pure grouping of one conversation into dialogue turns and collapsed steps.

Input is a content-free projection of every message of a conversation, dicts shaped
{id, role, created_at, meta}. A synced message carries meta['nuul_sync'] = {kind, order,
agent_id?}; a message without a kind (web import, note) is dialogue by role. No database, no
HTTP: the reader routes load the rows, call build_items, slice a page and call steps_summary.

Output of build_items, chronological: {'type': 'turn', 'row': row} for human / assistant rows,
{'type': 'steps', 'agent_id': str | None, 'rows': [row, ...]} for everything else. Consecutive
main-thread non-dialogue rows form one steps item; an unknown kind counts as a step.

Subagent placement: main-thread grouping runs on the main-thread rows alone (subagent rows are
set aside), so a subagent never splits or joins a main run. All rows of one agent_id form one steps
item, placed right after the main item that holds the last main row before the agent's first row
(first of all if none precedes it); agents at the same place keep first-row order.

Order is (created_at, meta.nuul_sync.order, str(id)). Many rows share one created_at (batch
import) and `order` restarts at 0 per source file, so it only breaks ties within one instant.

tool_name and step_summary read the first HEAD_CHARS characters of a stored message (the routes
fetch no more for a steps item). nuul_sync stores a tool call or result as fenced, pretty-printed
JSON (indent=2: type, id, name, input, ... as top-level keys), every other kind as the plain text of
the source message.
"""
import json
import re
from collections import Counter
from datetime import datetime, timezone

_NO_ORDER = 2**63 - 1
_UTC = timezone.utc
_NEVER = datetime.min.replace(tzinfo=_UTC)  # stands in for a missing time inside the key tuple
TOP_TOOLS = 5
HEAD_CHARS = 300  # how much of a message the reader looks at to name a tool or write a sample
SUMMARY_CHARS = 160
SAMPLES = 4  # samples per steps item
PAGE_BYTES = 800_000  # turn content one dialog page may carry (the first item is always kept)


def _nuul_sync(row: dict) -> dict:
    meta = row.get("meta")
    nuul = meta.get("nuul_sync") if isinstance(meta, dict) else None
    return nuul if isinstance(nuul, dict) else {}


def row_kind(row: dict) -> str:
    """meta.nuul_sync.kind, else human for role user, assistant for role assistant, else system."""
    kind = _nuul_sync(row).get("kind")
    if isinstance(kind, str) and kind:
        return kind
    return {"user": "human", "assistant": "assistant"}.get(row.get("role"), "system")


def _agent_id(row: dict) -> str | None:
    agent_id = _nuul_sync(row).get("agent_id")
    return None if agent_id in (None, "") else str(agent_id)


def _instant(value) -> datetime | None:
    """created_at as an aware UTC datetime, or None for a missing, unparseable or odd value."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    try:
        # naive counts as UTC; aware and naive are never compared with each other
        return value.replace(tzinfo=_UTC) if value.tzinfo is None else value.astimezone(_UTC)
    except OverflowError:
        return None


def order_key(row: dict) -> tuple:
    """Total sort key (instant, source order, str(id)); a missing time sorts first. Never raises."""
    instant = _instant(row.get("created_at"))
    order = _nuul_sync(row).get("order")
    if not isinstance(order, int) or isinstance(order, bool):
        order = _NO_ORDER
    return (instant is not None, instant or _NEVER, order, str(row.get("id")))


def build_items(rows) -> list[dict]:
    """Chronological turn / steps items for one conversation. Does not modify `rows`."""
    main_items: list[dict] = []
    agents: dict[str | None, dict] = {}  # insertion order = order of each agent's first row
    open_run = None  # the steps item still collecting consecutive main-thread step rows
    for row in sorted(rows, key=order_key):
        kind = row_kind(row)
        if kind == "subagent":
            agent_id = _agent_id(row)
            if agent_id not in agents:
                # the last main item holds the last main row so far (-1: none yet)
                agents[agent_id] = {"after": len(main_items) - 1, "rows": []}
            agents[agent_id]["rows"].append(row)
        elif kind in ("human", "assistant"):
            main_items.append({"type": "turn", "row": row})
            open_run = None
        else:
            if open_run is None:
                open_run = {"type": "steps", "agent_id": None, "rows": []}
                main_items.append(open_run)
            open_run["rows"].append(row)

    placed: dict[int, list[dict]] = {}
    for agent_id, group in agents.items():
        item = {"type": "steps", "agent_id": agent_id, "rows": group["rows"]}
        placed.setdefault(group["after"], []).append(item)
    items = list(placed.get(-1, []))
    for index, item in enumerate(main_items):
        items.append(item)
        items.extend(placed.get(index, []))
    return items


def item_index(items: list[dict], message_id: str) -> int | None:
    """Index of the item holding `message_id` (a turn row or a row of a steps item), else None."""
    for index, item in enumerate(items):
        rows = [item["row"]] if item["type"] == "turn" else item["rows"]
        if any(str(row.get("id")) == message_id for row in rows):
            return index
    return None


def page_window(items: list[dict], *, start: int | None = None, before: int | None = None, limit: int) -> tuple[int, int]:
    """Half-open [lo, hi): at most `limit` items under the PAGE_BYTES turn budget.

    `start` walks forward from that index; `before` walks backward so hi == before. The first item
    taken is always kept, so one oversized turn is a page of its own. Steps items cost 0 bytes.
    """
    n = len(items)
    forward = before is None
    order = range(min(start or 0, n), min((start or 0) + limit, n)) if forward else range(min(before, n) - 1, max(min(before, n) - limit, 0) - 1, -1)
    taken, spent = [], 0
    for i in order:
        size = items[i]["row"]["size"] if items[i]["type"] == "turn" else 0
        if taken and spent + size > PAGE_BYTES:
            break
        spent += size
        taken.append(i)
    if not taken:
        edge = min(start or 0, n) if forward else min(before, n)
        return edge, edge
    return (taken[0], taken[-1] + 1) if forward else (taken[-1], taken[0] + 1)


def steps_summary(rows, tool_names: dict[str, str]) -> dict:
    """Counts for one steps item. tool_names maps str(message id) to a tool name.

    `tools` is {name: count} for the top 5 names of tool_call rows, highest count first, ties by
    name. `agent_id` is set for a subagent group and None for a main-thread run.
    """
    ordered = sorted(rows, key=order_key)
    kinds = Counter(row_kind(row) for row in ordered)
    named = Counter(
        name
        for row in ordered
        if row_kind(row) == "tool_call" and (name := tool_names.get(str(row.get("id"))))
    )
    top = sorted(named.items(), key=lambda pair: (-pair[1], pair[0]))[:TOP_TOOLS]
    first_id = last_id = agent_id = None
    if ordered:
        first_id, last_id = str(ordered[0].get("id")), str(ordered[-1].get("id"))
        if row_kind(ordered[0]) == "subagent":
            agent_id = _agent_id(ordered[0])
    return {
        "count": len(ordered),
        "kinds": dict(kinds),
        "tools": dict(top),
        "first_message_id": first_id,
        "last_message_id": last_id,
        "agent_id": agent_id,
    }


# A key of the top-level object of a pretty-printed (indent=2) dump sits at exactly two spaces, and a
# string value never holds a raw newline, so this cannot match a nested "name" or text inside a value.
_TOP_LEVEL_NAME = re.compile(r'(?m)^  "name": "((?:[^"\\\n]|\\.)+)"')
# One string field; the value may run into the end of the head (an unterminated string still matches).
_STRING_FIELD = re.compile(r'"([A-Za-z_]+)":\s*"((?:[^"\\]|\\.)*)')
_ID_FIELDS = {"type", "id", "tool_use_id", "call_id", "name"}


def _unescape(raw: str) -> str:
    """Decode the inside of a JSON string; a value cut off by the head is decoded as far as it goes."""
    try:
        return json.loads('"' + raw + '"')
    except ValueError:
        return raw.replace("\\n", "\n").replace('\\"', '"')


def _first_line(value: str) -> str:
    return next((line for line in value.splitlines() if line.strip()), "")


def _one_line(value: str) -> str:
    value = " ".join(value.split())
    return value if len(value) <= SUMMARY_CHARS else value[: SUMMARY_CHARS - 1] + "\u2026"


def _first_value(head: str) -> str:
    """First non-empty line of the first string field that is not an identifier, else ''."""
    for field in _STRING_FIELD.finditer(head):
        if field.group(1) not in _ID_FIELDS:
            line = _first_line(_unescape(field.group(2)))
            if line:
                return line
    return ""


def tool_name(head: str | None) -> str | None:
    """Name of the tool of a stored tool_call, read from its head; None when it is not there."""
    match = _TOP_LEVEL_NAME.search(head or "")
    return _unescape(match.group(1)) if match else None


def step_summary(kind: str, head: str | None) -> str:
    """One line, at most SUMMARY_CHARS chars, for a step row. Never raises.

    tool_call: "<tool>: <first argument>" (or just the tool); a fenced JSON message (tool_result,
    attachments): its first descriptive string field; anything else: its first non-empty line.
    """
    head = head or ""
    if kind == "tool_call" and (name := tool_name(head)):
        hint = _first_value(head)
        return _one_line(f"{name}: {hint}" if hint else name)
    if head.lstrip().startswith("```") and (value := _first_value(head)):
        return _one_line(value)
    return _one_line(next((line for line in head.splitlines() if line.strip() and not line.startswith("```")), ""))
