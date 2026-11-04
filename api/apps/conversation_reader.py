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
"""
from collections import Counter
from datetime import datetime, timezone

_NO_ORDER = 2**63 - 1
_UTC = timezone.utc
_NEVER = datetime.min.replace(tzinfo=_UTC)  # stands in for a missing time inside the key tuple
TOP_TOOLS = 5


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
