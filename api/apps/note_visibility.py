"""
One shared rule for "is this message a note?": tool steps and harness noise are not.

nuul_sync stamps every synced chat message with meta['nuul_sync']['kind']:
human | assistant | thinking | tool_call | tool_result | system | internal | subagent.
The last six are *steps*. A message without a kind (web import, hand-written note, a row
that predates the sync enrichment) is always visible: it counts as dialogue.

    visible  <=>  no kind, or kind in ('human', 'assistant')
             <=>  COALESCE(meta -> 'nuul_sync' ->> 'kind', '') NOT IN (<step kinds>)

The NOT IN form is NULL-safe on purpose: `meta` may be NULL, `meta -> 'nuul_sync'` may be
missing or not an object, `kind` may be a JSON null; every one of those yields '' and is
visible. Callers apply it in Timeline (`_timeline_filters`), Recent and every branch of
/api/analytics/search, unless the request passes include_steps=true.

A kind that is none of the eight known values (a future one) is not a listed step and is
therefore visible; the step list is the one place to extend.

No index on the kind. Measured 2026-11-03 on the live database (204k messages, no kind
stored yet; EXPLAIN ANALYZE, predicate vs none): the full scans behind /date-histogram,
/by-date's total and /recent cost one jsonb lookup per row (+0.07 to +0.2 s on 0.1 to
0.9 s), the paged /by-date list, the min/max bounds, the tsvector query and the enhanced
search fallback did not change. None of them could use an index on the kind anyway, because
they read most of the table. Re-measure after the backfill if a timeline query slows down.

STEP_KIND_VALUES is deliberately a copy of STEP_KINDS in scripts/nuul_sync/enrich.py:
apps/ must not import from scripts/. tests/test_note_visibility.py keeps the two equal.
"""
import re

from models import Message
from sqlalchemy import func

STEP_KIND_VALUES = ("thinking", "tool_call", "tool_result", "system", "internal", "subagent")

# Text of the `include_steps` query parameter on every route that applies the rule.
INCLUDE_STEPS_DESCRIPTION = (
    "Also include tool steps and harness noise (messages whose meta.nuul_sync.kind is "
    "thinking, tool_call, tool_result, system, internal or subagent). Default false: notes and "
    "dialogue only. Messages without a kind are always included."
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def visible_as_note_sql(alias: str = "m") -> str:
    """SQL boolean expression, true for messages that are notes. `alias` names the messages table.

    The alias is spliced into the SQL text, so only a plain identifier is accepted. The kind
    list is a constant of this module, never user input.
    """
    if not _IDENTIFIER.match(alias or ""):
        raise ValueError(f"alias must be a plain SQL identifier, got {alias!r}")
    kinds = ", ".join(f"'{kind}'" for kind in STEP_KIND_VALUES)
    return f"COALESCE({alias}.meta -> 'nuul_sync' ->> 'kind', '') NOT IN ({kinds})"


def visible_as_note(meta_column=Message.meta):
    """The same predicate as a SQLAlchemy clause, for ORM queries: `.filter(visible_as_note())`."""
    kind = meta_column["nuul_sync"]["kind"].as_string()
    return func.coalesce(kind, "").notin_(STEP_KIND_VALUES)
