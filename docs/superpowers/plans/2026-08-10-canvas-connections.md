# Canvas Connections Implementation Plan

> **STATUS: **COMPLETE (2026-08-11, merged `d72ed69`).** All 11 tasks landed, commits `acb04dd`…`9fd8959`. "Neues Board" (`de44757`) was added afterwards and is not described here.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let any two note cards on the Canvas be connected by dragging a subtle handle, with an optional relation type and free-text label, persisted with the saved board as a Canvas-local interpretation that is never a global KB edge.

**Architecture:** Connections live inside the existing `conversations.meta.canvas` document alongside `cards` — no new table, no migration, `CANVAS_DOC_VERSION` stays at 1. The model is a **multigraph**: a connection's identity is its `id`, and there is no uniqueness constraint on `{source, target}` anywhere in storage or the API. Rendering is hand-built SVG inside `.cv-world`, so edges inherit the camera transform for free. Two new pure modules (`api/apps/canvas_connections.py`, `frontend/src/components/canvas-connections.js`) hold the vocabulary, parsing and geometry so neither `canvas-view.js` nor `routes/canvas.py` grows a second responsibility.

**Tech Stack:** FastAPI + SQLAlchemy (sync engine, `meta` mapped as plain `JSON`), pytest against a throwaway Postgres; vanilla JS + `d3` (zoom only) + vitest/jsdom on the frontend. No new dependencies in either direction.

**Spec:** `docs/superpowers/specs/2026-08-10-canvas-connections-design.md`

## Global Constraints

- **`CANVAS_DOC_VERSION` stays at `1`.** Never bump it. `read_doc` rejects an unknown `v`, so a bump discards every board that exists today.
- **The model is a multigraph.** Never dedupe by `{source, target}` in storage, validation, or the API. `id` is the only identity. Duplicate-drag collapsing is frontend interaction policy only.
- **Self-edges are rejected**: `source_message_id != target_message_id`.
- **Labels** are trimmed and capped at **280** characters.
- **Validation is asymmetric.** Unknown `relation` on **write** → `400`. Unknown `relation` on **read** → coerce to `relates`.
- **Relation vocabulary is exactly five values**: `relates` (default), `leads_to` (the only `directed` one), `contrasts`, `supports`, `questions`.
- **Nothing in this plan writes `kb_edges`.** No promotion to knowledge is implemented.
- **Endpoints are `message_id`s** (frontend calls them `source`/`target`; the wire calls them `source_message_id`/`target_message_id`).
- **No new `stopPropagation()` calls** in `canvas-view.js`. Gesture ownership is decided at the one entry point that already exists.
- **No raw `z-index`, no literal `blur()`, no `max-width` media query, no layout-property transition** in any CSS this plan adds — four separate guard suites fail on these.
- **UI copy is German**, matching every existing string in `canvas-view.js`.
- **Backend tests do NOT run locally.** There is no local Python environment and no local Docker daemon; the stack runs on the Pi (`scopallab`), whose live checkout at `/opt/knowledge/agentic` is a *different* working tree from this one. Run backend tests by syncing `api/` to a scratch directory and using a one-off container, which touches neither the live checkout nor the running stack:

  ```bash
  ssh scopallab 'mkdir -p /tmp/agentic-ci/api'
  rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' api/ scopallab:/tmp/agentic-ci/api/
  ssh scopallab 'docker run --rm --network agentic_agentic-network \
    -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
    -v /tmp/agentic-ci/api:/app -w /app agentic-api \
    python -m pytest tests/<FILE> -q'
  ```

  Wherever a task says `docker compose exec api python -m pytest …`, use the three commands above instead. The rsync must be re-run after every edit to `api/` — the container sees the scratch copy, not your working tree. The route tests create and drop their own throwaway database on the Pi's Postgres, which is what their fixture was built to do.
- Frontend tests run locally: `npm test` (or `npx vitest run <file>`) from `frontend/`.
- Baseline at the start of this work: frontend 401 tests / 46 files green; backend `test_canvas_membership.py` 19 and `test_canvas_routes.py` 14 green.

---

## File Structure

| File | Responsibility |
|---|---|
| `api/apps/canvas_connections.py` *(new)* | Relation vocabulary, `CanvasConnection`, parsing (strict/lenient), pruning, the KB boundary and promotion-seam docs. **No duplicate check** — that is frontend policy. |
| `api/apps/canvas_membership.py` | `build_doc` / `read_doc` carry and prune connections. Membership semantics unchanged. |
| `api/routes/canvas.py` | `ConnectionIn`, request/response fields, `_parse_connections`. |
| `frontend/src/components/canvas-connections.js` *(new)* | Relation vocabulary, `effectivelyIdentical`, and all pure geometry (boundary clipping, parallel bowing, path building). Zero DOM dependency. |
| `frontend/src/components/canvas-store.js` | `connections` in the localStorage working board, shape-validated. |
| `frontend/src/components/canvas-conversation.js` | `toWireConnections` / `fromWireConnections`. |
| `frontend/src/components/canvas-view.js` | SVG edge layer, connect gesture, edge selection + sheet, ghost card. |
| `frontend/CLAUDE.md` | Module table row (**`doc-truth.test.js` fails without it**) + Canvas boards section. |

Tasks 1–3 are backend and land independently of 4–11. Tasks 4–6 are pure/leaf frontend modules. Tasks 7–10 build the view in four separately reviewable layers: render, create, edit, generate.

---

### Task 1: The connection domain module

**Files:**
- Create: `api/apps/canvas_connections.py`
- Test: `api/tests/test_canvas_connections.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `RELATION_TYPES: Dict[str, bool]` — relation name → `directed`
  - `DEFAULT_RELATION = "relates"`, `MAX_LABEL_LEN = 280`
  - `relation_names() -> List[str]`
  - `@dataclass CanvasConnection` with fields `id, source_message_id, target_message_id, relation, label, created_at, updated_at`; methods `to_dict()`, `from_dict(raw, strict=False)`
  - `parse_connections(raws, strict=False) -> List[CanvasConnection]`
  - `prune_connections(cards, connections) -> List[CanvasConnection]`

- [ ] **Step 1: Write the failing test**

Create `api/tests/test_canvas_connections.py`:

```python
"""
The connection domain, in isolation — no database, no HTTP.

These guard the three decisions that are expensive to reverse:

  * the model is a MULTIGRAPH. Two connections between the same pair are two
    connections, not one. Nothing here may collapse them; the frontend's
    duplicate-drag policy is a separate concern that this module never sees.
  * validation is ASYMMETRIC. An unknown relation on the way in is a caller
    error (raise, and the route turns it into a 400); on the way out it is a
    document from a future version, and coercing beats losing the edge.
  * a connection to a card that is not on the board is not a connection.
    Pruning is what keeps a removed card from leaving a dangling edge behind.
"""
import uuid

import pytest

from apps.canvas_connections import (
    DEFAULT_RELATION,
    MAX_LABEL_LEN,
    RELATION_TYPES,
    CanvasConnection,
    parse_connections,
    prune_connections,
)
from apps.canvas_membership import CanvasCard


def _id():
    return str(uuid.uuid4())


def _raw(source, target, **over):
    raw = {
        "id": _id(),
        "source_message_id": source,
        "target_message_id": target,
        "relation": DEFAULT_RELATION,
        "label": "",
    }
    raw.update(over)
    return raw


class TestVocabulary:
    def test_exactly_five_relations_and_only_leads_to_is_directed(self):
        assert set(RELATION_TYPES) == {
            "relates", "leads_to", "contrasts", "supports", "questions"
        }
        assert [r for r, directed in RELATION_TYPES.items() if directed] == ["leads_to"]

    def test_default_relation_is_relates(self):
        assert DEFAULT_RELATION == "relates"


class TestParsing:
    def test_round_trips_a_connection(self):
        a, b = _id(), _id()
        raw = _raw(a, b, relation="leads_to", label="  weil das folgt  ")
        [conn] = parse_connections([raw])
        assert conn.source_message_id == a
        assert conn.target_message_id == b
        assert conn.relation == "leads_to"
        assert conn.label == "weil das folgt"       # trimmed
        assert conn.to_dict()["id"] == raw["id"]

    def test_label_is_capped(self):
        [conn] = parse_connections([_raw(_id(), _id(), label="x" * 400)])
        assert len(conn.label) == MAX_LABEL_LEN

    def test_missing_id_is_minted_rather_than_dropped(self):
        raw = _raw(_id(), _id())
        del raw["id"]
        [conn] = parse_connections([raw])
        uuid.UUID(conn.id)          # a real uuid, not a placeholder

    def test_created_at_is_stamped_when_absent(self):
        [conn] = parse_connections([_raw(_id(), _id())])
        assert conn.created_at
        assert conn.updated_at

    def test_client_timestamps_are_preserved(self):
        raw = _raw(_id(), _id(), created_at="2026-01-01T00:00:00", updated_at="2026-02-02T00:00:00")
        [conn] = parse_connections([raw])
        assert conn.created_at == "2026-01-01T00:00:00"
        assert conn.updated_at == "2026-02-02T00:00:00"

    def test_self_edges_are_rejected(self):
        same = _id()
        with pytest.raises(ValueError):
            CanvasConnection.from_dict(_raw(same, same), strict=True)
        assert parse_connections([_raw(same, same)]) == []

    def test_non_uuid_endpoints_are_rejected(self):
        with pytest.raises(ValueError):
            CanvasConnection.from_dict(_raw("not-a-uuid", _id()), strict=True)

    def test_duplicate_ids_collapse_because_identity_would_be_ambiguous(self):
        a, b, c = _id(), _id(), _id()
        shared = _id()
        conns = parse_connections([
            _raw(a, b, id=shared),
            _raw(a, c, id=shared),
        ])
        assert len(conns) == 1


class TestMultigraph:
    """The property the whole model hangs on."""

    def test_two_connections_between_the_same_pair_both_survive(self):
        a, b = _id(), _id()
        conns = parse_connections([
            _raw(a, b, relation="supports"),
            _raw(a, b, relation="contrasts"),
        ])
        assert len(conns) == 2
        assert {c.relation for c in conns} == {"supports", "contrasts"}

    def test_two_identical_relations_with_different_labels_both_survive(self):
        a, b = _id(), _id()
        conns = parse_connections([
            _raw(a, b, label="eine Lesart"),
            _raw(a, b, label="eine andere"),
        ])
        assert len(conns) == 2

    def test_even_byte_identical_pairs_survive_distinct_ids(self):
        # Storage does not collapse these. The UI declines to CREATE the
        # second one (effectivelyIdentical), but that is interaction policy
        # and must never leak down here.
        a, b = _id(), _id()
        assert len(parse_connections([_raw(a, b), _raw(a, b)])) == 2


class TestAsymmetricValidation:
    def test_unknown_relation_raises_on_write(self):
        with pytest.raises(ValueError):
            CanvasConnection.from_dict(_raw(_id(), _id(), relation="causes"), strict=True)

    def test_unknown_relation_coerces_on_read(self):
        [conn] = parse_connections([_raw(_id(), _id(), relation="causes")], strict=False)
        assert conn.relation == DEFAULT_RELATION

    def test_strict_parse_propagates_the_error(self):
        with pytest.raises(ValueError):
            parse_connections([_raw(_id(), _id(), relation="causes")], strict=True)

    def test_lenient_parse_drops_only_the_unreadable_entry(self):
        good = _raw(_id(), _id())
        assert len(parse_connections(["nonsense", None, good], strict=False)) == 1


class TestPruning:
    def test_drops_connections_whose_endpoint_left_the_board(self):
        a, b, gone = _id(), _id(), _id()
        cards = [CanvasCard(message_id=a, x=0, y=0), CanvasCard(message_id=b, x=1, y=1)]
        conns = parse_connections([_raw(a, b), _raw(a, gone)])
        kept = prune_connections(cards, conns)
        assert [c.target_message_id for c in kept] == [b]

    def test_keeps_every_connection_when_both_ends_are_present(self):
        a, b = _id(), _id()
        cards = [CanvasCard(message_id=a, x=0, y=0), CanvasCard(message_id=b, x=1, y=1)]
        conns = parse_connections([_raw(a, b), _raw(b, a, relation="contrasts")])
        assert len(prune_connections(cards, conns)) == 2
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `docker compose exec api python -m pytest tests/test_canvas_connections.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'apps.canvas_connections'`

- [ ] **Step 3: Write the implementation**

Create `api/apps/canvas_connections.py`:

```python
"""
Canvas connections — a relation the user drew between two cards on ONE board.

WHAT A CONNECTION IS, AND WHAT IT IS NOT
----------------------------------------------------------------------------
A connection means: "within this brainstorming canvas, I am currently relating
A and B." It is an interpretation local to one conversation. It is NOT an
assertion about the global knowledge graph, and nothing in this module writes
kb_edges.

The boundary is enforced by WHERE the data lives, not by a flag: connections
are stored inside conversations.meta.canvas, so they share the board's blast
radius exactly. Deleting a canvas deletes its interpretations and touches
neither the notes nor kb_edges — the same contract ReferenceMembership.detach
already keeps. There is deliberately no `scope: "canvas"` field; the storage
location is the scope, and a redundant field is one more thing that can
disagree with reality.

THE PROMOTION SEAM (not implemented, deliberately)
----------------------------------------------------------------------------
A later "Promote connection to knowledge" feature would take:

    def promote_to_knowledge(db: Session, connection: CanvasConnection) -> None

and write a kb_edges row (or a manual link) from source_message_id to
target_message_id, carrying `relation` as the edge type and `label` as its
explanation — after which the connection would grow a `promoted_at` field.
The fields here are deliberately kb_edge-shaped so that this is a new function
plus an optional field rather than a rewrite. Building more of it now would be
speculation, so it is a docstring.

THE MODEL IS A MULTIGRAPH
----------------------------------------------------------------------------
A connection's identity is its `id`. There is NO uniqueness constraint on
{source, target} here or anywhere else on the server. The same two notes may
carry `supports` AND `contrasts`, or two differently labelled readings of the
same pairing — that is ordinary brainstorming, not a data error.

The frontend declines to CREATE a second connection that would be
indistinguishable from an existing one (canvas-connections.js
`effectivelyIdentical`). That is interaction policy about what a drag does. It
must never leak into this module: a client that sends two identical
connections gets two connections back.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

# relation name -> is it directional? `directed` is the single source of truth
# for two things at once: whether the edge draws an arrowhead, and therefore
# whether A->B and B->A are distinguishable at all. One flag, two consumers,
# no chance of the two disagreeing.
RELATION_TYPES: Dict[str, bool] = {
    "relates": False,
    "leads_to": True,
    "contrasts": False,
    "supports": False,
    "questions": False,
}

DEFAULT_RELATION = "relates"
MAX_LABEL_LEN = 280


def relation_names() -> List[str]:
    return sorted(RELATION_TYPES)


def _now_iso() -> str:
    return datetime.utcnow().isoformat()


def _as_message_uuid(value: Any, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"connection.{field} must be a message UUID")


def _as_iso(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


@dataclass
class CanvasConnection:
    """One relation drawn between two cards. `source_message_id` and
    `target_message_id` name the notes those cards stand for — the board
    already enforces one card per note, so a message id IS the stable
    canvas-local card identity.

    If duplicate cards of one note or copy membership ever land, these
    endpoints need a migration to a synthetic card id. That is the known cost
    of the current choice, recorded here rather than discovered later."""

    id: str
    source_message_id: str
    target_message_id: str
    relation: str = DEFAULT_RELATION
    label: str = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any, strict: bool = False) -> "CanvasConnection":
        """`strict` selects the write-side policy: an unknown relation is a
        caller error the route turns into a 400. Lenient (the read side)
        coerces it to the default instead, so a document written by a future
        version still shows its edges rather than losing them."""
        if not isinstance(raw, dict):
            raise ValueError("connection must be an object")

        source = _as_message_uuid(raw.get("source_message_id"), "source_message_id")
        target = _as_message_uuid(raw.get("target_message_id"), "target_message_id")
        if source == target:
            raise ValueError("a connection needs two different notes")

        relation = raw.get("relation") or DEFAULT_RELATION
        if relation not in RELATION_TYPES:
            if strict:
                raise ValueError(
                    f"unknown relation '{relation}'; expected one of {relation_names()}"
                )
            relation = DEFAULT_RELATION

        # A connection whose id is missing or unreadable is still a meaningful
        # relation; minting a name for it is strictly better than dropping it.
        try:
            connection_id = str(uuid.UUID(str(raw["id"])))
        except (KeyError, ValueError, AttributeError, TypeError):
            connection_id = str(uuid.uuid4())

        label = str(raw.get("label") or "").strip()[:MAX_LABEL_LEN]

        created_at = _as_iso(raw.get("created_at")) or _now_iso()
        updated_at = _as_iso(raw.get("updated_at")) or created_at

        return cls(
            id=connection_id,
            source_message_id=source,
            target_message_id=target,
            relation=relation,
            label=label,
            created_at=created_at,
            updated_at=updated_at,
        )


def parse_connections(raws: Any, strict: bool = False) -> List[CanvasConnection]:
    """Parse a list of raw connections.

    Lenient mode drops an unreadable entry and keeps the board — the same
    policy CanvasCard.from_dict and canvas-store.js already follow. Strict
    mode propagates the error so the route can answer 400.

    The only thing collapsed here is a REPEATED `id`, because two connections
    sharing an id would make editing and deleting ambiguous. That is identity,
    not pair deduplication: see the module docstring.
    """
    parsed: List[CanvasConnection] = []
    seen_ids = set()
    for raw in raws or []:
        try:
            connection = CanvasConnection.from_dict(raw, strict=strict)
        except ValueError:
            if strict:
                raise
            continue
        if connection.id in seen_ids:
            continue
        seen_ids.add(connection.id)
        parsed.append(connection)
    return parsed


def prune_connections(cards: Iterable[Any], connections: Iterable[CanvasConnection]
                      ) -> List[CanvasConnection]:
    """Drop connections whose endpoints are not on the board.

    The card list is authoritative on every write (update_canvas derives its
    `removed` set from it), so connections obey the same authority or a
    removed card leaves a dangling edge in the stored document.
    """
    on_board = {c.message_id for c in cards}
    return [
        c for c in connections
        if c.source_message_id in on_board and c.target_message_id in on_board
    ]
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `docker compose exec api python -m pytest tests/test_canvas_connections.py -v`
Expected: PASS, all tests.

- [ ] **Step 5: Commit**

```bash
git add api/apps/canvas_connections.py api/tests/test_canvas_connections.py
git commit -m "feat(canvas): add the connection domain module

A connection is a Canvas-local interpretation, never a KB edge — the boundary
is the storage location, documented here along with the promotion seam that is
deliberately not built. The model is a multigraph keyed on id: nothing here
dedupes by {source, target}. Validation is asymmetric, unknown relations being
a 400 on write and a coercion on read."
```

---

### Task 2: Carry connections through the canvas document

**Files:**
- Modify: `api/apps/canvas_membership.py` (`build_doc`, `read_doc`)
- Test: `api/tests/test_canvas_membership.py` (append)

**Interfaces:**
- Consumes: `parse_connections`, `prune_connections`, `CanvasConnection` from Task 1.
- Produces:
  - `build_doc(membership, camera, cards, connections=())` — the new fourth parameter defaults to empty so every existing caller keeps working
  - `read_doc(conversation)` return dict gains a `"connections": List[CanvasConnection]` key

- [ ] **Step 1: Write the failing test**

Append to `api/tests/test_canvas_membership.py`:

```python
class TestConnectionsInTheDocument:
    """Connections ride in the same document as the arrangement, under the
    SAME version. Bumping CANVAS_DOC_VERSION would make read_doc reject every
    board that exists today — the field is optional in both directions
    instead, exactly as canvas-store.js's `canvas` field already is."""

    def _cards(self, *ids):
        from apps.canvas_membership import CanvasCard
        return [CanvasCard(message_id=i, x=0, y=0, z=n) for n, i in enumerate(ids)]

    def _conn(self, source, target, **over):
        import uuid as _uuid
        from apps.canvas_connections import parse_connections
        raw = {"id": str(_uuid.uuid4()), "source_message_id": source,
               "target_message_id": target, "relation": "relates", "label": ""}
        raw.update(over)
        return parse_connections([raw])[0]

    def test_build_doc_still_accepts_three_arguments(self):
        # Every existing caller predates connections and must keep working.
        from apps.canvas_membership import ReferenceMembership, build_doc
        a = str(uuid.uuid4())
        doc = build_doc(ReferenceMembership(), None, self._cards(a))
        assert doc["canvas"]["connections"] == []

    def test_version_is_unchanged(self):
        from apps.canvas_membership import CANVAS_DOC_VERSION
        assert CANVAS_DOC_VERSION == 1

    def test_connections_round_trip_through_the_document(self):
        from apps.canvas_membership import ReferenceMembership, build_doc, read_doc
        a, b = str(uuid.uuid4()), str(uuid.uuid4())
        doc = build_doc(
            ReferenceMembership(), None, self._cards(a, b),
            [self._conn(a, b, relation="leads_to", label="deshalb")],
        )

        class _Conv:
            meta = doc

        restored = read_doc(_Conv())
        assert len(restored["connections"]) == 1
        assert restored["connections"][0].relation == "leads_to"
        assert restored["connections"][0].label == "deshalb"

    def test_build_doc_prunes_a_connection_to_a_card_that_left(self):
        from apps.canvas_membership import ReferenceMembership, build_doc
        a, b, gone = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        doc = build_doc(
            ReferenceMembership(), None, self._cards(a, b),
            [self._conn(a, b), self._conn(a, gone)],
        )
        assert len(doc["canvas"]["connections"]) == 1

    def test_read_doc_prunes_defensively_too(self):
        # A document written by an older build could carry a dangling edge.
        # The view must never see one.
        from apps.canvas_membership import read_doc
        a, b, gone = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

        class _Conv:
            meta = {
                "kind": "canvas",
                "canvas": {
                    "v": 1, "membership": "reference", "camera": None,
                    "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                              {"message_id": b, "x": 1, "y": 1, "z": 1}],
                    "connections": [
                        {"id": str(uuid.uuid4()), "source_message_id": a,
                         "target_message_id": gone, "relation": "relates", "label": ""},
                    ],
                },
            }

        assert read_doc(_Conv())["connections"] == []

    def test_a_document_without_connections_reads_as_a_board_with_none(self):
        from apps.canvas_membership import read_doc
        a = str(uuid.uuid4())

        class _Conv:
            meta = {
                "kind": "canvas",
                "canvas": {"v": 1, "membership": "reference", "camera": None,
                           "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0}]},
            }

        assert read_doc(_Conv())["connections"] == []
```

Add `import uuid` at the top of the file if it is not already imported.

- [ ] **Step 2: Run the test to verify it fails**

Run: `docker compose exec api python -m pytest tests/test_canvas_membership.py -v -k Connections`
Expected: FAIL — `TypeError: build_doc() takes 3 positional arguments but 4 were given`, and `KeyError: 'connections'`.

- [ ] **Step 3: Write the implementation**

In `api/apps/canvas_membership.py`, add the import near the top (after the `models` import):

```python
from apps.canvas_connections import (
    CanvasConnection,
    parse_connections,
    prune_connections,
)
```

Replace `build_doc` with:

```python
def build_doc(membership: CanvasMembership, camera: Dict[str, Any] | None,
              cards: List[CanvasCard],
              connections: Iterable[CanvasConnection] = ()) -> Dict[str, Any]:
    """The canvas document as it is stored under conversations.meta.

    Cards are stored as a list, and the list order IS the paint order — index
    0 is furthest back. `z` is carried alongside so an explicit re-stack can
    land later without changing the shape.

    `connections` was added after v1 shipped and CANVAS_DOC_VERSION deliberately
    stayed at 1, for the reason canvas-store.js already records for its own
    `canvas` field: the key is optional in both directions, so a document
    without it reads as a board with no connections and a document carrying it
    stays readable by code that ignores it. Bumping the version would instead
    have made read_doc discard every board that exists today.

    Connections are pruned to the card list here because the card list is
    authoritative on every write — see prune_connections.
    """
    return {
        "kind": CANVAS_KIND,
        "canvas": {
            "v": CANVAS_DOC_VERSION,
            "membership": membership.name,
            "camera": _clean_camera(camera),
            "cards": [c.to_dict() for c in cards],
            "connections": [
                c.to_dict() for c in prune_connections(cards, list(connections))
            ],
        },
    }
```

In `read_doc`, replace the final `return` with:

```python
    # Lenient: an unreadable connection is dropped, an unknown relation is
    # coerced. Pruned again on the way out because a document written by an
    # older build could carry an edge to a card that is no longer on the
    # board, and the view must never be handed one.
    connections = prune_connections(
        cards, parse_connections(doc.get("connections"), strict=False)
    )
    return {
        "membership": doc["membership"],
        "camera": _clean_camera(doc.get("camera")),
        "cards": cards,
        "connections": connections,
    }
```

Confirm `Iterable` is in the `typing` import line at the top of the file (it already is).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_canvas_membership.py tests/test_canvas_connections.py -v`
Expected: PASS, including every pre-existing test in the file.

- [ ] **Step 5: Commit**

```bash
git add api/apps/canvas_membership.py api/tests/test_canvas_membership.py
git commit -m "feat(canvas): carry connections in the canvas document

build_doc gains an optional fourth parameter and read_doc a connections key,
both under an unchanged CANVAS_DOC_VERSION — the field is optional in both
directions, so no existing board is discarded. Pruning runs on write and
defensively on read, so a removed card can never leave a dangling edge."
```

---

### Task 3: Expose connections over `/api/canvas`

**Files:**
- Modify: `api/routes/canvas.py`
- Test: `api/tests/test_canvas_routes.py` (append)

**Interfaces:**
- Consumes: everything from Tasks 1–2.
- Produces: `POST`/`PUT /api/canvas` accept `connections: []`; `GET`/`POST`/`PUT` responses carry `connections: []`. Each wire connection is `{id, source_message_id, target_message_id, relation, label, created_at, updated_at}`.

- [ ] **Step 1: Write the failing test**

Append to `api/tests/test_canvas_routes.py`. Read the top of the file first to reuse its existing fixture names (`canvas_app`, and whatever helper creates a note — match it exactly rather than inventing one):

```python
class TestConnections:
    """Connections over the wire, against a real Postgres.

    The reason these are integration tests and not unit tests: meta is mapped
    as JSON rather than JSONB, so SQLAlchemy does not track in-place mutation.
    A connection added to an existing board is exactly the write that a
    mutation-tracking bug would silently drop, and only a real database can
    show it.
    """

    def test_connections_survive_a_save_and_reopen(self, canvas_app):
        client, note = canvas_app.client, canvas_app.make_note
        a, b = note("A"), note("B")
        created = client.post("/api/canvas", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                      {"message_id": b, "x": 300, "y": 0, "z": 1}],
            "connections": [{
                "id": str(uuid.uuid4()),
                "source_message_id": a, "target_message_id": b,
                "relation": "leads_to", "label": "vielleicht dieselbe Vermeidung?",
            }],
        }).json()

        reopened = client.get(f"/api/canvas/{created['canvas_id']}").json()
        assert len(reopened["connections"]) == 1
        assert reopened["connections"][0]["relation"] == "leads_to"
        assert reopened["connections"][0]["label"] == "vielleicht dieselbe Vermeidung?"
        assert reopened["connections"][0]["source_message_id"] == a

    def test_a_board_saved_without_connections_reports_an_empty_list(self, canvas_app):
        client, note = canvas_app.client, canvas_app.make_note
        a = note("A")
        created = client.post("/api/canvas", json={
            "title": "Board", "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0}],
        }).json()
        assert created["connections"] == []

    def test_the_same_pair_may_carry_several_relations(self, canvas_app):
        # The multigraph property, asserted end to end. A server that deduped
        # by {source, target} would return one.
        client, note = canvas_app.client, canvas_app.make_note
        a, b = note("A"), note("B")
        created = client.post("/api/canvas", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                      {"message_id": b, "x": 300, "y": 0, "z": 1}],
            "connections": [
                {"id": str(uuid.uuid4()), "source_message_id": a,
                 "target_message_id": b, "relation": "supports", "label": ""},
                {"id": str(uuid.uuid4()), "source_message_id": a,
                 "target_message_id": b, "relation": "contrasts", "label": ""},
            ],
        }).json()
        assert len(created["connections"]) == 2

    def test_removing_a_card_prunes_its_connections(self, canvas_app):
        client, note = canvas_app.client, canvas_app.make_note
        a, b = note("A"), note("B")
        created = client.post("/api/canvas", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                      {"message_id": b, "x": 300, "y": 0, "z": 1}],
            "connections": [{"id": str(uuid.uuid4()), "source_message_id": a,
                             "target_message_id": b, "relation": "relates", "label": ""}],
        }).json()

        # B leaves the board; the client forgot to drop the edge.
        updated = client.put(f"/api/canvas/{created['canvas_id']}", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0}],
            "connections": created["connections"],
        }).json()
        assert updated["connections"] == []

    def test_an_unknown_relation_is_refused(self, canvas_app):
        client, note = canvas_app.client, canvas_app.make_note
        a, b = note("A"), note("B")
        res = client.post("/api/canvas", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                      {"message_id": b, "x": 300, "y": 0, "z": 1}],
            "connections": [{"id": str(uuid.uuid4()), "source_message_id": a,
                             "target_message_id": b, "relation": "causes", "label": ""}],
        })
        assert res.status_code == 400
        assert "causes" in res.json()["detail"]

    def test_a_self_edge_is_refused(self, canvas_app):
        client, note = canvas_app.client, canvas_app.make_note
        a = note("A")
        res = client.post("/api/canvas", json={
            "title": "Board", "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0}],
            "connections": [{"id": str(uuid.uuid4()), "source_message_id": a,
                             "target_message_id": a, "relation": "relates", "label": ""}],
        })
        assert res.status_code == 400

    def test_a_connection_is_never_a_kb_edge(self, canvas_app):
        """The domain boundary, enforced rather than described: saving and
        then deleting a board with connections writes nothing to kb_edges."""
        client, note, engine = canvas_app.client, canvas_app.make_note, canvas_app.engine
        a, b = note("A"), note("B")
        created = client.post("/api/canvas", json={
            "title": "Board",
            "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0},
                      {"message_id": b, "x": 300, "y": 0, "z": 1}],
            "connections": [{"id": str(uuid.uuid4()), "source_message_id": a,
                             "target_message_id": b, "relation": "supports",
                             "label": "gehört zusammen"}],
        }).json()

        with engine.connect() as conn:
            after_save = conn.execute(text("SELECT COUNT(*) FROM kb_edges")).scalar()
        assert after_save == 0

        client.delete(f"/api/canvas/{created['canvas_id']}")

        with engine.connect() as conn:
            after_delete = conn.execute(text("SELECT COUNT(*) FROM kb_edges")).scalar()
            notes_left = conn.execute(
                text("SELECT COUNT(*) FROM messages WHERE id::text IN (:a, :b)"),
                {"a": a, "b": b},
            ).scalar()
        assert after_delete == 0
        assert notes_left == 2, "deleting a board must not delete the notes on it"
```

**Before writing these, read `api/tests/test_canvas_routes.py`'s fixture** and adapt `canvas_app.client` / `canvas_app.make_note` / `canvas_app.engine` to whatever the existing fixture actually exposes. If the fixture has no note-creating helper, add one alongside the existing tests rather than duplicating insert SQL in each test. If `kb_edges` does not exist in the throwaway database, assert on the table only when `models.Base.metadata` created it — skip that one assertion rather than inventing the table.

- [ ] **Step 2: Run the test to verify it fails**

Run: `docker compose exec api python -m pytest tests/test_canvas_routes.py -v -k Connections`
Expected: FAIL — the response has no `connections` key.

- [ ] **Step 3: Write the implementation**

In `api/routes/canvas.py`, extend the import block:

```python
from apps.canvas_connections import (
    DEFAULT_RELATION,
    CanvasConnection,
    parse_connections,
)
```

Add the schema after `CameraIn`:

```python
class ConnectionIn(BaseModel):
    """A relation the user drew between two cards. `id` is optional so a
    client may let the server mint one; it is the connection's identity, and
    the server never deduplicates by {source, target} — see
    apps/canvas_connections.py."""

    id: Optional[str] = None
    source_message_id: str
    target_message_id: str
    relation: str = DEFAULT_RELATION
    label: str = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
```

Add to `CanvasWrite`:

```python
    connections: List[ConnectionIn] = Field(default_factory=list)
```

Add to `CanvasResponse`:

```python
    connections: List[Dict[str, Any]] = Field(default_factory=list)
```

Add the parser next to `_parse_cards`:

```python
def _parse_connections(connections: List[ConnectionIn]) -> List[CanvasConnection]:
    """Strict: an unknown relation or a self-edge is a client error, answered
    400 the same way an unknown membership is. The lenient policy belongs to
    the read path, in read_doc."""
    try:
        return parse_connections([c.model_dump() for c in connections], strict=True)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
```

In `_respond`, add to the `CanvasResponse(...)` call:

```python
        connections=[c.to_dict() for c in doc.get("connections", [])],
```

In `create_canvas`, after `cards = _parse_cards(payload.cards)`:

```python
    connections = _parse_connections(payload.connections)
```

and change the `_write_doc` call to:

```python
    _write_doc(conversation, build_doc(membership, camera, stored, connections))
```

In `update_canvas`, after `cards = _parse_cards(payload.cards)`:

```python
    connections = _parse_connections(payload.connections)
```

and change its `_write_doc` call to:

```python
    _write_doc(conversation, build_doc(membership, camera, stored, connections))
```

Note that `build_doc` prunes against `stored` (the cards the strategy actually stored), which is what makes the removed-card case in the test pass without the route knowing anything about pruning.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose exec api python -m pytest tests/test_canvas_routes.py tests/test_canvas_membership.py tests/test_canvas_connections.py -v`
Expected: PASS, including every pre-existing canvas test.

- [ ] **Step 5: Commit**

```bash
git add api/routes/canvas.py api/tests/test_canvas_routes.py
git commit -m "feat(canvas): accept and return connections on /api/canvas

Strict parsing at the boundary: an unknown relation or a self-edge is a 400,
matching how unknown memberships are already refused. Pruning falls out of
build_doc, so the route never learns what a dangling edge is. A test asserts
end to end that a board with connections writes nothing to kb_edges and that
deleting it leaves the notes alone."
```

---

### Task 4: The pure connection module (vocabulary, identity, geometry)

**Files:**
- Create: `frontend/src/components/canvas-connections.js`
- Test: `frontend/src/components/canvas-connections.test.js`

**Interfaces:**
- Consumes: nothing. No DOM, no fetch, no d3 — importable in a bare vitest environment.
- Produces:
  - `RELATIONS` — `{ [name]: { directed, label, mark, glyph, dash } }`
  - `DEFAULT_RELATION`, `MAX_LABEL_LEN`, `BOW_PX`
  - `relationOf(name) -> string` (coerces unknown to default)
  - `normalizeLabel(s) -> string`
  - `sameEndpoints(a, b) -> boolean`
  - `effectivelyIdentical(a, b) -> boolean`
  - `pairKey(a, b) -> string`
  - `parallelIndex(connections) -> Map<id, { i, n }>`
  - `bowOffset(i, n) -> number`
  - `centerOf(rect) -> {x, y}`
  - `boundaryPoint(rect, tx, ty) -> {x, y}`
  - `edgePath(sourceRect, targetRect, offset) -> { d, mid: {x, y} }`

  A `rect` is `{ x, y, w, h }` in world coordinates with `x, y` at the **top-left**, matching how `canvas-view.js` already stores card positions. A connection is `{ id, source, target, relation, label }` — the frontend's own vocabulary; the `source_message_id` mapping lives in `canvas-conversation.js`, exactly as `noteId` ↔ `message_id` already does for cards.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/canvas-connections.test.js`:

```js
import { describe, it, expect } from "vitest";
import {
  BOW_PX,
  DEFAULT_RELATION,
  RELATIONS,
  boundaryPoint,
  bowOffset,
  centerOf,
  edgePath,
  effectivelyIdentical,
  normalizeLabel,
  pairKey,
  parallelIndex,
  relationOf,
  sameEndpoints,
} from "./canvas-connections.js";

/**
 * The connection module is pure on purpose: vocabulary, identity and geometry
 * with no DOM anywhere, so the properties that actually decide how edges look
 * and behave can be asserted on numbers instead of on a rendered plane.
 *
 * Two of these guard decisions that were explicitly argued and could
 * plausibly be "simplified" back by a later reader:
 *
 *   * effectivelyIdentical is INTERACTION POLICY. The data model is a
 *     multigraph and nothing may dedupe by {source, target}. This function
 *     exists only so a plain re-drag does not stack an invisible duplicate.
 *   * bowOffset must return exactly 0 for a lone edge. If it ever returns a
 *     small non-zero offset, every single-edge board silently gains a curve.
 */

const rect = (x, y, w = 240, h = 80) => ({ x, y, w, h });
const conn = (over = {}) => ({
  id: "c1", source: "a", target: "b", relation: DEFAULT_RELATION, label: "", ...over,
});

describe("relation vocabulary", () => {
  it("is exactly five relations, and only leads_to is directed", () => {
    expect(Object.keys(RELATIONS).sort()).toEqual(
      ["contrasts", "leads_to", "questions", "relates", "supports"]
    );
    expect(Object.entries(RELATIONS).filter(([, r]) => r.directed).map(([n]) => n))
      .toEqual(["leads_to"]);
  });

  it("gives every relation the label and mark the sheet renders", () => {
    for (const [name, r] of Object.entries(RELATIONS)) {
      expect(r.label, `${name} has no German label`).toBeTruthy();
      expect(r.mark, `${name} has no mark for the sheet row`).toBeTruthy();
    }
  });

  it("coerces an unknown relation to the default rather than throwing", () => {
    expect(relationOf("causes")).toBe(DEFAULT_RELATION);
    expect(relationOf(undefined)).toBe(DEFAULT_RELATION);
    expect(relationOf("leads_to")).toBe("leads_to");
  });

  it("only contrasts is dashed, only supports and questions carry a glyph", () => {
    expect(RELATIONS.contrasts.dash).toBeTruthy();
    expect(RELATIONS.relates.dash).toBeFalsy();
    expect(RELATIONS.supports.glyph).toBe("+");
    expect(RELATIONS.questions.glyph).toBe("?");
    expect(RELATIONS.relates.glyph).toBe("");
  });
});

describe("normalizeLabel", () => {
  it("ignores case, surrounding space and repeated whitespace", () => {
    expect(normalizeLabel("  Same   Avoidance ")).toBe(normalizeLabel("same avoidance"));
  });

  it("treats null and empty as the same empty label", () => {
    expect(normalizeLabel(null)).toBe("");
    expect(normalizeLabel(undefined)).toBe("");
    expect(normalizeLabel("   ")).toBe("");
  });
});

describe("sameEndpoints", () => {
  it("is undirected for an undirected relation", () => {
    expect(sameEndpoints(conn(), conn({ source: "b", target: "a" }))).toBe(true);
  });

  it("is directed for leads_to, because an arrow makes the two distinguishable", () => {
    const forward = conn({ relation: "leads_to" });
    const backward = conn({ relation: "leads_to", source: "b", target: "a" });
    expect(sameEndpoints(forward, backward)).toBe(false);
    expect(sameEndpoints(forward, conn({ relation: "leads_to" }))).toBe(true);
  });

  it("is false for a different pair entirely", () => {
    expect(sameEndpoints(conn(), conn({ target: "z" }))).toBe(false);
  });
});

describe("effectivelyIdentical — interaction policy, not data truth", () => {
  it("collapses a plain re-drag in either direction", () => {
    expect(effectivelyIdentical(conn(), conn({ id: "c2", source: "b", target: "a" })))
      .toBe(true);
  });

  it("does NOT collapse when the relation differs", () => {
    expect(effectivelyIdentical(conn(), conn({ id: "c2", relation: "contrasts" })))
      .toBe(false);
  });

  it("does NOT collapse when the label differs — that is a second reading", () => {
    expect(effectivelyIdentical(
      conn({ label: "eine Lesart" }),
      conn({ id: "c2", label: "eine andere" }),
    )).toBe(false);
  });

  it("treats labels differing only in case and spacing as the same", () => {
    expect(effectivelyIdentical(
      conn({ label: "Dieselbe Vermeidung" }),
      conn({ id: "c2", label: "  dieselbe   vermeidung " }),
    )).toBe(true);
  });

  it("a labelled edge never blocks a fresh plain drag between the same pair", () => {
    const labelled = conn({ label: "vielleicht dieselbe Vermeidung?" });
    const freshDrag = conn({ id: "new", relation: DEFAULT_RELATION, label: "" });
    expect(effectivelyIdentical(labelled, freshDrag)).toBe(false);
  });
});

describe("parallel edges", () => {
  it("pairKey is order-independent", () => {
    expect(pairKey("a", "b")).toBe(pairKey("b", "a"));
    expect(pairKey("a", "b")).not.toBe(pairKey("a", "c"));
  });

  it("a lone edge gets index 0 of 1 and therefore no bow at all", () => {
    const index = parallelIndex([conn()]);
    expect(index.get("c1")).toEqual({ i: 0, n: 1 });
    expect(bowOffset(0, 1)).toBe(0);
  });

  it("two edges between the same pair bow symmetrically apart", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", relation: "contrasts" })]);
    const offsets = ["c1", "c2"].map((id) => {
      const { i, n } = index.get(id);
      return bowOffset(i, n);
    });
    expect(offsets).toEqual([-BOW_PX / 2, BOW_PX / 2]);
    expect(offsets[0] + offsets[1]).toBe(0);
  });

  it("groups by unordered pair, so a reversed edge is still parallel", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", source: "b", target: "a" })]);
    expect(index.get("c1").n).toBe(2);
    expect(index.get("c2").n).toBe(2);
  });

  it("edges between different pairs are each alone", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", target: "z" })]);
    expect(index.get("c1")).toEqual({ i: 0, n: 1 });
    expect(index.get("c2")).toEqual({ i: 0, n: 1 });
  });

  it("orders parallel edges by id, so a repaint does not reshuffle them", () => {
    const forward = parallelIndex([conn({ id: "b1" }), conn({ id: "a1" })]);
    const reversed = parallelIndex([conn({ id: "a1" }), conn({ id: "b1" })]);
    expect(forward.get("a1").i).toBe(reversed.get("a1").i);
    expect(forward.get("a1").i).toBe(0);
  });

  it("three parallel edges put the middle one straight", () => {
    const ids = ["c1", "c2", "c3"];
    const index = parallelIndex(ids.map((id) => conn({ id })));
    expect(bowOffset(index.get("c2").i, 3)).toBe(0);
  });
});

describe("boundaryPoint", () => {
  it("leaves through the right edge for a target due east", () => {
    const p = boundaryPoint(rect(0, 0), 1000, 40);
    expect(p.x).toBeCloseTo(240, 5);
    expect(p.y).toBeCloseTo(40, 5);
  });

  it("leaves through the top edge for a target due north", () => {
    const p = boundaryPoint(rect(0, 0), 120, -1000);
    expect(p.x).toBeCloseTo(120, 5);
    expect(p.y).toBeCloseTo(0, 5);
  });

  it("always lands ON the rect boundary, never inside or beyond it", () => {
    const r = rect(10, 20, 240, 96);
    for (const [tx, ty] of [[500, 500], [-500, 300], [130, -400], [11, 700]]) {
      const p = boundaryPoint(r, tx, ty);
      const onVertical = Math.abs(p.x - r.x) < 1e-6 || Math.abs(p.x - (r.x + r.w)) < 1e-6;
      const onHorizontal = Math.abs(p.y - r.y) < 1e-6 || Math.abs(p.y - (r.y + r.h)) < 1e-6;
      expect(onVertical || onHorizontal, `(${tx},${ty}) did not land on the boundary`).toBe(true);
      expect(p.x).toBeGreaterThanOrEqual(r.x - 1e-6);
      expect(p.x).toBeLessThanOrEqual(r.x + r.w + 1e-6);
      expect(p.y).toBeGreaterThanOrEqual(r.y - 1e-6);
      expect(p.y).toBeLessThanOrEqual(r.y + r.h + 1e-6);
    }
  });

  it("returns a finite point for a target at the centre rather than dividing by zero", () => {
    const p = boundaryPoint(rect(0, 0), 120, 40);
    expect(Number.isFinite(p.x)).toBe(true);
    expect(Number.isFinite(p.y)).toBe(true);
  });
});

describe("edgePath", () => {
  const a = rect(0, 0);
  const b = rect(600, 0);

  it("draws a straight line at zero offset", () => {
    const { d } = edgePath(a, b, 0);
    expect(d).toMatch(/^M[\d.-]+,[\d.-]+L[\d.-]+,[\d.-]+$/);
    expect(d).not.toContain("Q");
  });

  it("attaches to the facing boundaries, not the centres", () => {
    const { d } = edgePath(a, b, 0);
    const [sx, , tx] = d.match(/^M([\d.-]+),([\d.-]+)L([\d.-]+),([\d.-]+)$/).slice(1);
    expect(Number(sx)).toBeCloseTo(240, 1);   // right edge of A
    expect(Number(tx)).toBeCloseTo(600, 1);   // left edge of B
  });

  it("curves at a non-zero offset", () => {
    const { d } = edgePath(a, b, BOW_PX);
    expect(d).toContain("Q");
  });

  it("puts the midpoint between the two cards on a straight edge", () => {
    const { mid } = edgePath(a, b, 0);
    expect(mid.x).toBeCloseTo(420, 1);
    expect(mid.y).toBeCloseTo(40, 1);
  });

  it("pushes the midpoint off the centre line when bowed, and to opposite sides", () => {
    const up = edgePath(a, b, BOW_PX).mid;
    const down = edgePath(a, b, -BOW_PX).mid;
    expect(up.y).not.toBeCloseTo(40, 1);
    expect(up.y - 40).toBeCloseTo(-(down.y - 40), 5);
  });

  it("produces finite coordinates for overlapping cards", () => {
    const { d, mid } = edgePath(rect(0, 0), rect(0, 0), 0);
    expect(d).not.toContain("NaN");
    expect(Number.isFinite(mid.x)).toBe(true);
  });

  it("rounds coordinates so a drag does not churn long decimal paths", () => {
    const { d } = edgePath(rect(0.123456, 0.987654), rect(600.5555, 3.3333), 0);
    for (const n of d.match(/[\d.-]+/g)) {
      expect(n.split(".")[1]?.length ?? 0).toBeLessThanOrEqual(1);
    }
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-connections.test.js`
Expected: FAIL — `Failed to resolve import "./canvas-connections.js"`.

- [ ] **Step 3: Write the implementation**

Create `frontend/src/components/canvas-connections.js`:

```js
/**
 * canvas-connections — the vocabulary, the identity rule and all the geometry
 * behind an edge on the Canvas plane.
 *
 * Pure by construction: no DOM, no fetch, no d3. Everything here is a function
 * of its arguments, which is what lets the geometry be asserted on numbers
 * rather than on a rendered board, and what keeps canvas-view.js from becoming
 * the file that does everything.
 *
 * A connection in this module's vocabulary is:
 *
 *     { id, source, target, relation, label }
 *
 * `source` and `target` are note ids. The wire's source_message_id /
 * target_message_id naming is translated in canvas-conversation.js, the same
 * place noteId <-> message_id is already translated for cards.
 *
 * THE MODEL IS A MULTIGRAPH. Two connections between the same pair are two
 * connections. `effectivelyIdentical` below is the ONE exception and it is
 * interaction policy, not storage truth — see its comment.
 */

/** The five relations, and the four facts the rest of the app needs about
 *  each. `directed` is the single source of truth for two things at once:
 *  whether the line draws an arrowhead, and therefore whether A->B and B->A
 *  are distinguishable at all (sameEndpoints). One flag, two consumers. */
export const RELATIONS = {
  relates:   { directed: false, label: "Bezug",       mark: "—", glyph: "",  dash: "" },
  leads_to:  { directed: true,  label: "führt zu",    mark: "→", glyph: "",  dash: "" },
  contrasts: { directed: false, label: "Gegensatz",   mark: "⋯", glyph: "",  dash: "6 5" },
  supports:  { directed: false, label: "stützt",      mark: "+", glyph: "+", dash: "" },
  questions: { directed: false, label: "hinterfragt", mark: "?", glyph: "?", dash: "" },
};

export const DEFAULT_RELATION = "relates";

/** Mirrors MAX_LABEL_LEN in api/apps/canvas_connections.py. The server also
 *  caps, so this is the courtesy of not sending what will be truncated. */
export const MAX_LABEL_LEN = 280;

/** How far apart parallel edges bow, in world px. */
export const BOW_PX = 22;

/** Unknown relations are coerced, never thrown on: a board written by a
 *  future version must still render. The server refuses unknown relations on
 *  the way IN, which is where a hard error belongs. */
export const relationOf = (name) => (RELATIONS[name] ? name : DEFAULT_RELATION);

export const normalizeLabel = (s) =>
  String(s ?? "").trim().replace(/\s+/g, " ").toLowerCase();

/** Same two notes? Directional relations compare source and target in order,
 *  because an arrow makes A->B and B->A genuinely different pictures.
 *  Undirected ones compare as a set, because they do not. */
export function sameEndpoints(a, b) {
  if (a.source === b.source && a.target === b.target) return true;
  if (RELATIONS[relationOf(a.relation)].directed) return false;
  return a.source === b.target && a.target === b.source;
}

/**
 * Would these two edges be indistinguishable on screen?
 *
 * INTERACTION POLICY ONLY. Storage, the wire format and the server never call
 * this. It exists so that dragging a connector twice between the same two
 * cards selects the plain line already there instead of stacking a second one
 * exactly on top of it. An edge that has been given a type or a label is a
 * distinct interpretation and never blocks a new drag.
 */
export function effectivelyIdentical(a, b) {
  if (relationOf(a.relation) !== relationOf(b.relation)) return false;
  if (normalizeLabel(a.label) !== normalizeLabel(b.label)) return false;
  return sameEndpoints(a, b);
}

/** Order-independent key for the unordered pair {source, target}. A pipe
 *  cannot occur in a uuid, so it cannot be mistaken for part of an id. */
export const pairKey = (a, b) => (a < b ? `${a}|${b}` : `${b}|${a}`);

/**
 * id -> { i, n }: this edge's position among the edges sharing its pair.
 *
 * Sorted by id so a repaint never reshuffles which parallel edge is on which
 * side. Grouping is by UNORDERED pair, so a reversed edge is still parallel to
 * its twin and the two do not land on top of each other.
 *
 * Nothing here is persisted: curvature is derived at render time from the
 * stored list alone, so richer routing later needs no migration.
 */
export function parallelIndex(connections) {
  const groups = new Map();
  for (const c of connections) {
    const key = pairKey(c.source, c.target);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(c);
  }
  const index = new Map();
  for (const group of groups.values()) {
    const ordered = [...group].sort((a, b) => String(a.id).localeCompare(String(b.id)));
    ordered.forEach((c, i) => index.set(c.id, { i, n: ordered.length }));
  }
  return index;
}

/** Perpendicular offset of edge i of n. EXACTLY 0 when n is 1 — the common
 *  case must draw the same straight line a board with no parallel edges has
 *  always drawn. */
export const bowOffset = (i, n) => (i - (n - 1) / 2) * BOW_PX;

export const centerOf = (rect) => ({ x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 });

/** Where the ray from a rect's centre toward (tx, ty) crosses its boundary.
 *  This is what makes an edge attach to the card's edge automatically, at any
 *  angle, as the card moves. */
export function boundaryPoint(rect, tx, ty) {
  const c = centerOf(rect);
  const dx = tx - c.x;
  const dy = ty - c.y;
  if (dx === 0 && dy === 0) return { x: c.x, y: c.y };
  const scaleX = dx === 0 ? Infinity : (rect.w / 2) / Math.abs(dx);
  const scaleY = dy === 0 ? Infinity : (rect.h / 2) / Math.abs(dy);
  const scale = Math.min(scaleX, scaleY);
  return { x: c.x + dx * scale, y: c.y + dy * scale };
}

/** One decimal is well below a device pixel at any zoom this plane allows,
 *  and it keeps a drag from rewriting 17-digit path strings 60 times a second. */
const r1 = (n) => Math.round(n * 10) / 10;

/**
 * The path for one edge, plus the point its label sits at.
 *
 * At offset 0 this is a straight line between the two card boundaries. At a
 * non-zero offset it is a quadratic through a control point pushed
 * perpendicular to the centre line, and the boundary clipping runs along the
 * ray toward that control point so the curve still leaves each card cleanly.
 */
export function edgePath(sourceRect, targetRect, offset = 0) {
  const sc = centerOf(sourceRect);
  const tc = centerOf(targetRect);
  const mx = (sc.x + tc.x) / 2;
  const my = (sc.y + tc.y) / 2;

  const dx = tc.x - sc.x;
  const dy = tc.y - sc.y;
  const len = Math.hypot(dx, dy) || 1;
  const cx = mx + (-dy / len) * offset;
  const cy = my + (dx / len) * offset;

  const a = boundaryPoint(sourceRect, cx, cy);
  const b = boundaryPoint(targetRect, cx, cy);

  if (offset === 0) {
    return {
      d: `M${r1(a.x)},${r1(a.y)}L${r1(b.x)},${r1(b.y)}`,
      mid: { x: r1((a.x + b.x) / 2), y: r1((a.y + b.y) / 2) },
    };
  }
  return {
    d: `M${r1(a.x)},${r1(a.y)}Q${r1(cx)},${r1(cy)} ${r1(b.x)},${r1(b.y)}`,
    // The quadratic's own midpoint (t = 0.5), not the chord's — a label on the
    // chord would sit off the line it belongs to.
    mid: { x: r1((a.x + 2 * cx + b.x) / 4), y: r1((a.y + 2 * cy + b.y) / 4) },
  };
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd frontend && npx vitest run src/components/canvas-connections.test.js`
Expected: PASS, all tests.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-connections.js frontend/src/components/canvas-connections.test.js
git commit -m "feat(canvas): add the pure connection module

Vocabulary, identity and geometry with no DOM, so curvature and boundary
clipping are asserted on numbers. bowOffset returns exactly 0 for a lone edge,
which is what keeps every single-edge board drawing the same straight line it
always has. effectivelyIdentical is interaction policy and says so — the model
underneath is a multigraph."
```

---

### Task 5: Connections in the local working board

**Files:**
- Modify: `frontend/src/components/canvas-store.js`
- Test: `frontend/src/components/canvas-store.test.js` (append)

**Interfaces:**
- Consumes: nothing (the store stays dependency-free — it must not import the vocabulary, or a corrupt-value read would start depending on the relation list).
- Produces: `loadLayout()` returns `{ camera, cards, canvas, connections }` where `connections` is an **array** of `{ id, source, target, relation, label }`; `saveLayout({ camera, cards, canvas, connections })` accepts the same. `VERSION` stays `1`.

An array rather than an object keyed by id, because the view holds a `Map` whose insertion order is meaningful and `Object.fromEntries` would be a lossy detour for no gain.

- [ ] **Step 1: Write the failing test**

Append to `frontend/src/components/canvas-store.test.js`. Note the existing `EMPTY` constant at the top of the file must gain `connections: []` — update it in place rather than adding a second constant:

```js
describe("canvas layout store — connections", () => {
  /**
   * Connections ride in the same payload as the arrangement, under an
   * UNCHANGED version. Bumping it would discard every working board on every
   * device on the next load, and the field is optional in both directions
   * instead — exactly the argument the `canvas` field already records above.
   */
  const conn = (over = {}) => ({
    id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "", ...over,
  });

  it("round-trips connections with their relation and label", () => {
    const layout = {
      camera: null,
      cards: { "note-a": { x: 0, y: 0 }, "note-b": { x: 300, y: 0 } },
      canvas: null,
      connections: [conn({ relation: "leads_to", label: "deshalb" })],
    };
    saveLayout(layout);
    const back = loadLayout();
    expect(back.connections).toHaveLength(1);
    expect(back.connections[0].relation).toBe("leads_to");
    expect(back.connections[0].label).toBe("deshalb");
    expect(back.connections[0].source).toBe("note-a");
  });

  it("keeps several connections between the same pair — the model is a multigraph", () => {
    saveLayout({
      camera: null, cards: {}, canvas: null,
      connections: [conn({ id: "c1", relation: "supports" }),
                    conn({ id: "c2", relation: "contrasts" })],
    });
    expect(loadLayout().connections).toHaveLength(2);
  });

  it("reads a payload written before connections existed as a board with none", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: { "note-a": { x: 1, y: 2 } }, canvas: null,
    }));
    const back = loadLayout();
    expect(back.connections).toEqual([]);
    expect(back.cards["note-a"], "the rest of the board was lost").toEqual({ x: 1, y: 2 });
  });

  it("returns an empty layout when connections are the wrong shape entirely", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null, connections: "nope",
    }));
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("returns an empty layout when a connection is missing an endpoint", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null,
      connections: [{ id: "c1", source: "note-a", relation: "relates", label: "" }],
    }));
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("never throws on a hostile connections value", () => {
    localStorage.setItem(CANVAS_LAYOUT_KEY, JSON.stringify({
      v: 1, camera: null, cards: {}, canvas: null, connections: [null, 7, []],
    }));
    expect(() => loadLayout()).not.toThrow();
    expect(loadLayout()).toEqual(EMPTY);
  });

  it("saving without a connections key stores an empty list rather than undefined", () => {
    saveLayout({ camera: null, cards: {}, canvas: null });
    expect(loadLayout().connections).toEqual([]);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-store.test.js`
Expected: FAIL — `back.connections` is `undefined`, and the updated `EMPTY` no longer matches.

- [ ] **Step 3: Write the implementation**

In `frontend/src/components/canvas-store.js`, add the validator next to `isValidCanvasRef`:

```js
/** Connections are a LIST, not a map keyed by id: the view holds them in a
 *  Map whose insertion order is meaningful, and an object round-trip would
 *  lose that for nothing.
 *
 *  Only the shape is checked, never the relation name. The store must not
 *  learn the vocabulary — a value it does not recognise is the view's problem
 *  to coerce (canvas-connections.js `relationOf`), and a store that rejected
 *  an unknown relation would throw away a whole board written by a newer
 *  build. */
function isValidConnections(connections) {
  if (connections === undefined) return true;           // written before connections existed
  if (!Array.isArray(connections)) return false;
  return connections.every((c) =>
    c && typeof c === "object" && !Array.isArray(c)
    && typeof c.id === "string"
    && typeof c.source === "string"
    && typeof c.target === "string");
}
```

Update `EMPTY`:

```js
const EMPTY = () => ({ camera: null, cards: {}, canvas: null, connections: [] });
```

In `loadLayout`, extend the validation gate and the return:

```js
    if (!isValidCamera(parsed.camera) || !isValidCards(parsed.cards)
        || !isValidCanvasRef(parsed.canvas) || !isValidConnections(parsed.connections)) {
      return EMPTY();
    }
    return {
      camera: parsed.camera,
      cards: parsed.cards,
      canvas: parsed.canvas ?? null,
      connections: parsed.connections ?? [],
    };
```

In `saveLayout`, add to the serialized object:

```js
        connections: layout.connections ?? [],
```

Extend the `loadLayout` docstring's `canvas`-was-added-after-v1 paragraph with one sentence:

```js
 *  `connections` was added the same way and for the same reason: the key is
 *  optional in both directions, so a payload written before connections
 *  existed reads as a board with none.
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd frontend && npx vitest run src/components/canvas-store.test.js`
Expected: PASS, including every pre-existing test in the file.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-store.js frontend/src/components/canvas-store.test.js
git commit -m "feat(canvas): persist connections in the working board

Same key, same VERSION, optional in both directions — a payload written before
connections existed reads as a board with none. The store validates shape only
and never learns the relation vocabulary, so a board written by a newer build
is not thrown away for using a relation this one has not heard of."
```

---

### Task 6: Connections over the `/api/canvas` wire

**Files:**
- Modify: `frontend/src/components/canvas-conversation.js`
- Test: `frontend/src/components/canvas-conversation.test.js` (append)

**Interfaces:**
- Consumes: Task 3's API shape.
- Produces:
  - `toWireConnections(connections) -> [{ id, source_message_id, target_message_id, relation, label, created_at, updated_at }]` — accepts a `Map` or an array
  - `fromWireConnections(rows) -> [{ id, source, target, relation, label, createdAt, updatedAt }]`
  - `saveCanvas(apiBase, { canvasId, title, camera, cards, connections, membership })` sends them
  - `loadCanvas` / `toCanvas` return a `connections` array

- [ ] **Step 1: Write the failing test**

Append to `frontend/src/components/canvas-conversation.test.js`, matching the fetch-stubbing style already used in that file:

```js
describe("connections on the wire", () => {
  /**
   * This module is the ONLY place that knows the wire calls an endpoint
   * `source_message_id` while the view calls it `source` — the same
   * translation it already performs for noteId <-> message_id. Keeping the
   * two vocabularies apart is what lets the view stay readable and the API
   * stay explicit.
   */
  const wireRow = (over = {}) => ({
    id: "c1",
    source_message_id: "note-a",
    target_message_id: "note-b",
    relation: "relates",
    label: "",
    created_at: "2026-08-10T00:00:00",
    updated_at: "2026-08-10T00:00:00",
    ...over,
  });

  it("toWireConnections renames the endpoints and keeps type and label", () => {
    const [row] = toWireConnections([
      { id: "c1", source: "note-a", target: "note-b", relation: "leads_to", label: "deshalb" },
    ]);
    expect(row.source_message_id).toBe("note-a");
    expect(row.target_message_id).toBe("note-b");
    expect(row.relation).toBe("leads_to");
    expect(row.label).toBe("deshalb");
    expect(row.source, "the view's vocabulary leaked onto the wire").toBeUndefined();
  });

  it("toWireConnections accepts the Map the view actually holds", () => {
    const map = new Map([["c1", {
      id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "",
    }]]);
    expect(toWireConnections(map)).toHaveLength(1);
  });

  it("fromWireConnections renames back", () => {
    const [conn] = fromWireConnections([wireRow({ relation: "contrasts", label: "aber" })]);
    expect(conn.source).toBe("note-a");
    expect(conn.target).toBe("note-b");
    expect(conn.relation).toBe("contrasts");
    expect(conn.label).toBe("aber");
    expect(conn.createdAt).toBe("2026-08-10T00:00:00");
  });

  it("keeps two connections between the same pair", () => {
    const rows = fromWireConnections([
      wireRow({ id: "c1", relation: "supports" }),
      wireRow({ id: "c2", relation: "contrasts" }),
    ]);
    expect(rows).toHaveLength(2);
  });

  it("drops an unreadable row rather than the whole board", () => {
    expect(fromWireConnections([null, wireRow(), { id: "x" }, "nope"])).toHaveLength(1);
  });

  it("returns an empty list for a response with no connections key", () => {
    expect(fromWireConnections(undefined)).toEqual([]);
  });

  it("defaults a missing relation to relates rather than dropping the edge", () => {
    const [conn] = fromWireConnections([wireRow({ relation: undefined })]);
    expect(conn.relation).toBe("relates");
  });

  it("saveCanvas sends connections in the body", async () => {
    const fetchMock = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({ canvas_id: "cv1", title: "B", membership: "reference",
                                    camera: null, cards: [], connections: [] }),
    }));
    globalThis.fetch = fetchMock;

    await saveCanvas("", {
      canvasId: null, title: "B", camera: null,
      cards: new Map([["note-a", { x: 0, y: 0 }]]),
      connections: new Map([["c1", {
        id: "c1", source: "note-a", target: "note-b", relation: "relates", label: "",
      }]]),
    });

    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.connections).toHaveLength(1);
    expect(body.connections[0].source_message_id).toBe("note-a");
  });

  it("saveCanvas sends an empty list when the caller passes no connections", async () => {
    const fetchMock = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({ canvas_id: "cv1", title: "B", membership: "reference",
                                    camera: null, cards: [], connections: [] }),
    }));
    globalThis.fetch = fetchMock;
    await saveCanvas("", { canvasId: null, title: "B", camera: null, cards: new Map() });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).connections).toEqual([]);
  });

  it("loadCanvas surfaces connections in the view's vocabulary", async () => {
    globalThis.fetch = vi.fn(() => Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve({
        canvas_id: "cv1", title: "B", membership: "reference", camera: null,
        cards: [{ message_id: "note-a", x: 0, y: 0, z: 0 }],
        connections: [wireRow()],
      }),
    }));
    const board = await loadCanvas("", "cv1");
    expect(board.connections).toHaveLength(1);
    expect(board.connections[0].target).toBe("note-b");
  });
});
```

Add `toWireConnections`, `fromWireConnections` to the file's existing import statement.

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-conversation.test.js`
Expected: FAIL — `toWireConnections is not a function`.

- [ ] **Step 3: Write the implementation**

In `frontend/src/components/canvas-conversation.js`, add after `fromWireCards`:

```js
/** view connections -> wire connections. Accepts the Map the view holds or a
 *  plain array, so a caller never has to spread one into the other.
 *
 *  The endpoint rename is the point of this function: the view says
 *  `source`/`target`, the API says `source_message_id`/`target_message_id`,
 *  and this module is the only place both vocabularies are in scope — exactly
 *  as it already is for noteId <-> message_id. */
export function toWireConnections(connections) {
  const list = connections instanceof Map ? [...connections.values()] : (connections || []);
  return list.map((c) => ({
    id: c.id,
    source_message_id: c.source,
    target_message_id: c.target,
    relation: c.relation || "relates",
    label: c.label || "",
    created_at: c.createdAt ?? null,
    updated_at: c.updatedAt ?? null,
  }));
}

/** wire -> the shape CanvasView holds. Unreadable rows are dropped rather
 *  than allowed to throw: one bad connection must not cost the board, the
 *  same policy fromWireCards already applies.
 *
 *  Order is NOT normalised and duplicates are NOT collapsed. Two connections
 *  between the same pair are two connections — the model is a multigraph, and
 *  the only place a duplicate is declined is at drag time in the view. */
export function fromWireConnections(rows) {
  return (Array.isArray(rows) ? rows : [])
    .filter((c) => c && typeof c === "object"
      && typeof c.source_message_id === "string"
      && typeof c.target_message_id === "string")
    .map((c) => ({
      id: typeof c.id === "string" && c.id ? c.id : `${c.source_message_id}-${c.target_message_id}`,
      source: c.source_message_id,
      target: c.target_message_id,
      relation: c.relation || "relates",
      label: typeof c.label === "string" ? c.label : "",
      createdAt: c.created_at || null,
      updatedAt: c.updated_at || null,
    }));
}
```

In `toCanvas`, add to the returned object:

```js
    connections: fromWireConnections(body.connections),
```

In `saveCanvas`, change the signature and body:

```js
export async function saveCanvas(apiBase, { canvasId = null, title, camera, cards, connections, membership }) {
  const body = {
    title: title ?? null,
    camera: camera ?? null,
    cards: toWireCards(cards),
    connections: toWireConnections(connections),
  };
```

Extend the module docstring with:

```js
 * Connections travel the same way and for the same reason: ids, a relation
 * name and a label, never note content. They are Canvas-LOCAL interpretations
 * — the server stores them inside the board's own document and no code on
 * either side turns them into knowledge-graph edges.
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd frontend && npx vitest run src/components/canvas-conversation.test.js`
Expected: PASS, including every pre-existing test.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-conversation.js frontend/src/components/canvas-conversation.test.js
git commit -m "feat(canvas): carry connections over the /api/canvas wire

The endpoint rename lives here, the one module where both the view's
source/target and the API's source_message_id/target_message_id are in scope.
Rows are never reordered or deduped on the way through: two connections
between the same pair are two connections."
```

---

### Task 7: Render edges on the plane

**Files:**
- Modify: `frontend/src/components/canvas-view.js`
- Test: `frontend/src/components/canvas-edges.test.js` *(new)*

**Interfaces:**
- Consumes: Task 4's `RELATIONS`, `edgePath`, `parallelIndex`, `bowOffset`, `relationOf`; Task 5's `connections` in the layout; Task 6's `connections` on the wire.
- Produces, on `CanvasView`:
  - `this.state.connections: Map<id, { id, source, target, relation, label, createdAt, updatedAt }>`
  - `_cardRect(noteId) -> { x, y, w, h } | null`
  - `_renderEdges()` — reconcile `<g>` elements to state, then lay them all out
  - `_layoutEdges(onlyNoteId = null)` — recompute geometry, optionally only for edges touching one card
  - `_addConnection(conn) -> id`, `_deleteEdge(id)`, `_updateEdge(id, patch)`
  - `CARD_H_FALLBACK` module constant

This task renders and persists edges. **It does not create them by gesture** — Task 8 does. Tests here call `_addConnection` directly, which is also how a reviewer can judge rendering without judging gestures.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/canvas-edges.test.js`:

```js
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";
import { CANVAS_LAYOUT_KEY } from "./canvas-store.js";

/**
 * Edges as the plane actually paints them.
 *
 * The SVG layer lives INSIDE .cv-world, which is the decision these guard: it
 * inherits the camera transform, so a pan or a zoom moves cards and edges
 * together with no recomputation at all. An edge layer mounted as a sibling
 * would need every camera change mirrored into it by hand, and would drift
 * apart from the cards on the first gesture nobody remembered to mirror.
 */
describe("canvas edges", () => {
  let originalFetch;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn((url) =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ id: String(url).split("/").pop(), content: "# T\n\nbody" }),
      })
    );
  });
  afterEach(() => { globalThis.fetch = originalFetch; });

  async function boardWithTwoCards() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    return view;
  }

  const connect = (view, over = {}) => view._addConnection({
    source: "n1", target: "n2", relation: "relates", label: "", ...over,
  });

  describe("the layer", () => {
    it("mounts the svg inside the world, so the camera transform is inherited", async () => {
      const view = await boardWithTwoCards();
      const svg = view.worldEl.querySelector("svg.cv-edges");
      expect(svg, "no edge layer inside .cv-world").not.toBeNull();
      expect(svg.parentElement).toBe(view.worldEl);
    });

    it("paints edges behind cards by being the world's first child", async () => {
      const view = await boardWithTwoCards();
      expect(view.worldEl.firstElementChild.tagName.toLowerCase()).toBe("svg");
    });

    it("does not intercept pointer events at the layer level", async () => {
      const view = await boardWithTwoCards();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      expect(css).toMatch(/\.cv-edges\{[^}]*pointer-events:\s*none/);
      expect(css).toMatch(/\.cv-edge-hit\{[^}]*pointer-events:\s*stroke/);
    });
  });

  describe("drawing", () => {
    it("draws one group with a hit path and a visible line per connection", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g).not.toBeNull();
      expect(g.querySelector(".cv-edge-hit").getAttribute("d")).toBeTruthy();
      expect(g.querySelector(".cv-edge-line").getAttribute("d")).toBeTruthy();
    });

    it("gives the hit path and the line the same geometry", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-hit").getAttribute("d"))
        .toBe(g.querySelector(".cv-edge-line").getAttribute("d"));
    });

    it("emits NO text node when there is no label and no glyph", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const g = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-text")).toBeNull();
    });

    it("emits the label when there is one", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view, { label: "vielleicht dieselbe Vermeidung?" });
      const text = view.worldEl.querySelector(`.cv-edge[data-edge-id="${id}"] .cv-edge-text`);
      expect(text.textContent).toBe("vielleicht dieselbe Vermeidung?");
    });

    it("emits the glyph for supports and questions", async () => {
      const view = await boardWithTwoCards();
      const plus = connect(view, { relation: "supports" });
      expect(view.worldEl.querySelector(`[data-edge-id="${plus}"] .cv-edge-text`).textContent)
        .toBe("+");
    });

    it("prefixes the glyph to the label when both are present", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view, { relation: "questions", label: "wirklich?" });
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-text`).textContent)
        .toBe("? wirklich?");
    });

    it("only leads_to carries the arrow marker", async () => {
      const view = await boardWithTwoCards();
      const arrow = connect(view, { relation: "leads_to" });
      const plain = connect(view, { relation: "contrasts" });
      expect(view.worldEl.querySelector(`[data-edge-id="${arrow}"] .cv-edge-line`)
        .getAttribute("marker-end")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${plain}"] .cv-edge-line`)
        .getAttribute("marker-end")).toBeFalsy();
    });

    it("only contrasts is dashed", async () => {
      const view = await boardWithTwoCards();
      const dashed = connect(view, { relation: "contrasts" });
      const plain = connect(view, { relation: "relates" });
      expect(view.worldEl.querySelector(`[data-edge-id="${dashed}"] .cv-edge-line`)
        .getAttribute("stroke-dasharray")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${plain}"] .cv-edge-line`)
        .getAttribute("stroke-dasharray")).toBeFalsy();
    });

    it("skips an edge whose endpoint has no card, without throwing", async () => {
      const view = await boardWithTwoCards();
      connect(view, { target: "ghost-note" });
      expect(() => view._renderEdges()).not.toThrow();
      expect(view.worldEl.querySelectorAll(".cv-edge-line[d]")).toHaveLength(0);
    });
  });

  describe("edges follow their cards", () => {
    it("recomputes geometry when a card is dragged", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      const before = view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d");

      view._onCardPointerDown("n2", { clientX: 0, clientY: 0, target: view._cardEl("n2") });
      view._onCardPointerMove("n2", { clientX: 200, clientY: 120 });

      const after = view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d");
      expect(after, "the edge did not follow the card").not.toBe(before);
    });

    it("leaves an unrelated edge untouched while one card moves", async () => {
      const view = await boardWithTwoCards();
      await view._addNote("n3", { x: 0, y: 400 });
      const moving = connect(view);
      const other = connect(view, { source: "n3", target: "n2" });
      const otherBefore = view.worldEl.querySelector(`[data-edge-id="${other}"] .cv-edge-line`)
        .getAttribute("d");

      view._onCardPointerDown("n1", { clientX: 0, clientY: 0, target: view._cardEl("n1") });
      view._onCardPointerMove("n1", { clientX: 90, clientY: 0 });

      expect(view.worldEl.querySelector(`[data-edge-id="${moving}"] .cv-edge-line`)
        .getAttribute("d")).toBeTruthy();
      expect(view.worldEl.querySelector(`[data-edge-id="${other}"] .cv-edge-line`)
        .getAttribute("d"), "an edge that touches neither end of the drag was recomputed")
        .toBe(otherBefore);
    });
  });

  describe("parallel edges", () => {
    it("draws two edges between the same pair on different paths", async () => {
      const view = await boardWithTwoCards();
      const a = connect(view, { relation: "supports" });
      const b = connect(view, { relation: "contrasts" });
      const da = view.worldEl.querySelector(`[data-edge-id="${a}"] .cv-edge-line`).getAttribute("d");
      const db = view.worldEl.querySelector(`[data-edge-id="${b}"] .cv-edge-line`).getAttribute("d");
      expect(da, "two parallel edges landed on exactly the same path").not.toBe(db);
      expect(da).toContain("Q");
      expect(db).toContain("Q");
    });

    it("keeps a lone edge perfectly straight", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`).getAttribute("d"))
        .not.toContain("Q");
    });

    it("straightens the survivor when its twin is deleted", async () => {
      const view = await boardWithTwoCards();
      const a = connect(view, { relation: "supports" });
      const b = connect(view, { relation: "contrasts" });
      view._deleteEdge(b);
      expect(view.worldEl.querySelector(`[data-edge-id="${a}"] .cv-edge-line`).getAttribute("d"))
        .not.toContain("Q");
    });
  });

  describe("lifecycle", () => {
    it("removing a card removes the edges that touched it", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._removeCard("n2");
      expect(view.state.connections.has(id)).toBe(false);
      expect(view.worldEl.querySelector(`[data-edge-id="${id}"]`)).toBeNull();
    });

    it("removing a card leaves edges between other cards alone", async () => {
      const view = await boardWithTwoCards();
      await view._addNote("n3", { x: 0, y: 400 });
      const keep = connect(view, { source: "n1", target: "n3" });
      connect(view, { source: "n1", target: "n2" });
      view._removeCard("n2");
      expect(view.state.connections.has(keep)).toBe(true);
    });

    it("_deleteEdge removes both the state entry and the group", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._deleteEdge(id);
      expect(view.state.connections.size).toBe(0);
      expect(view.worldEl.querySelector(".cv-edge")).toBeNull();
    });

    it("_updateEdge repaints with the new relation and label", async () => {
      const view = await boardWithTwoCards();
      const id = connect(view);
      view._updateEdge(id, { relation: "leads_to", label: "deshalb" });
      const g = view.worldEl.querySelector(`[data-edge-id="${id}"]`);
      expect(g.querySelector(".cv-edge-line").getAttribute("marker-end")).toBeTruthy();
      expect(g.querySelector(".cv-edge-text").textContent).toBe("deshalb");
    });

    it("clearing the board clears the edges", async () => {
      const view = await boardWithTwoCards();
      connect(view);
      view._clearBoard();
      expect(view.state.connections.size).toBe(0);
      expect(view.worldEl.querySelector(".cv-edge")).toBeNull();
    });

    it("the edge layer survives a board clear", async () => {
      const view = await boardWithTwoCards();
      view._clearBoard();
      expect(view.worldEl.querySelector("svg.cv-edges"),
        "replaceChildren took the layer with it").not.toBeNull();
    });
  });

  describe("persistence", () => {
    it("writes connections to the working board", async () => {
      const view = await boardWithTwoCards();
      connect(view, { relation: "leads_to", label: "deshalb" });
      view._flushSave();
      const stored = JSON.parse(localStorage.getItem(CANVAS_LAYOUT_KEY));
      expect(stored.connections).toHaveLength(1);
      expect(stored.connections[0].relation).toBe("leads_to");
    });

    it("restores connections on a fresh mount", async () => {
      const first = await boardWithTwoCards();
      const id = connect(first, { label: "bleibt" });
      first._flushSave();

      document.body.innerHTML = `<div id="host2"></div>`;
      const second = new CanvasView({ onOpenNote: vi.fn() });
      second.mount(document.getElementById("host2"));
      await second._hydration;

      expect(second.state.connections.get(id)?.label).toBe("bleibt");
      expect(second.worldEl.querySelector(`[data-edge-id="${id}"] .cv-edge-line`)
        .getAttribute("d"), "restored but never drawn").toBeTruthy();
    });

    it("sends connections when the board is saved as a conversation", async () => {
      const view = await boardWithTwoCards();
      connect(view, { relation: "supports", label: "gehört zusammen" });

      const posts = [];
      globalThis.fetch = vi.fn((url, opts) => {
        if (String(url).endsWith("/api/canvas") && opts?.method === "POST") {
          posts.push(JSON.parse(opts.body));
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv1", title: "B", membership: "reference",
              camera: null, cards: [], connections: [],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await view._persist({ canvasId: null, title: "B" });
      expect(posts[0].connections).toHaveLength(1);
      expect(posts[0].connections[0].source_message_id).toBe("n1");
    });

    it("restores connections when a saved board is reopened", async () => {
      const view = await boardWithTwoCards();
      globalThis.fetch = vi.fn((url) => {
        if (String(url).includes("/api/canvas/")) {
          return Promise.resolve({
            ok: true, status: 200,
            json: () => Promise.resolve({
              canvas_id: "cv1", title: "B", membership: "reference", camera: null,
              cards: [{ message_id: "n1", x: 0, y: 0, z: 0 },
                      { message_id: "n2", x: 400, y: 0, z: 1 }],
              connections: [{
                id: "c1", source_message_id: "n1", target_message_id: "n2",
                relation: "contrasts", label: "aber",
              }],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      await view._openCanvas("cv1");
      expect(view.state.connections.get("c1")?.relation).toBe("contrasts");
      expect(view.worldEl.querySelector('[data-edge-id="c1"] .cv-edge-line')
        .getAttribute("d")).toBeTruthy();
    });
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-edges.test.js`
Expected: FAIL — `view._addConnection is not a function`.

- [ ] **Step 3: Write the implementation**

All edits are in `frontend/src/components/canvas-view.js`.

**3a.** Extend the import block:

```js
import {
  BOW_PX,
  DEFAULT_RELATION,
  RELATIONS,
  bowOffset,
  edgePath,
  parallelIndex,
  relationOf,
} from "./canvas-connections.js";
```

`BOW_PX` is imported for the preview path in Task 8; if your linter objects now, add it in Task 8 instead.

**3b.** Add the module constant next to `CARD_W`:

```js
/** Cards are auto-height, so a rect is measured from the DOM. jsdom reports 0
 *  for every offsetHeight, and an edge to a zero-height card would collapse
 *  onto the card's top edge — this is the height used when measurement is
 *  unavailable, not a layout constant. */
const CARD_H_FALLBACK = 84;
```

**3c.** In the constructor, extend the state comment and object:

```js
    /** … cards: noteId → { x, y, title, snippet }; camera: { x, y, k } | null;
     *  connections: id → { id, source, target, relation, label, createdAt,
     *  updatedAt } — the relations the user drew between cards on THIS board.
     *  They are canvas-local interpretations, never knowledge-graph edges; see
     *  canvas-connections.js and api/apps/canvas_connections.py. */
    this.state = { camera: null, cards: new Map(), canvas: null, connections: new Map() };
```

Also add, next to `this._drag`:

```js
    this._selectedEdgeId = null;
```

**3d.** In `_injectStyles`, append to the `css` template literal:

```css
    /* The edge layer lives INSIDE .cv-world, so it inherits the camera
       transform: a pan or a zoom moves cards and edges together with no
       recomputation. 1x1 with overflow visible because the world is unbounded
       — there is no viewport to size, only a coordinate origin. */
    .cv-edges{position:absolute;left:0;top:0;width:1px;height:1px;overflow:visible;
      pointer-events:none}
    /* Hit first, so the visible line paints over its own hitbox. */
    .cv-edge-hit{fill:none;stroke:transparent;stroke-width:18px;pointer-events:stroke;
      vector-effect:non-scaling-stroke;cursor:pointer}
    /* non-scaling-stroke does double duty: the line stays 1.5px at k=0.25
       instead of vanishing, and the hitbox stays a constant DEVICE width
       instead of shrinking exactly when it is hardest to hit. */
    .cv-edge-line{fill:none;stroke:var(--text-muted);stroke-width:1.5px;opacity:.6;
      vector-effect:non-scaling-stroke}
    .cv-edge.is-selected .cv-edge-line{stroke:var(--accent-blue-light);opacity:1}
    .cv-edge-text{font-size:11px;fill:var(--text-secondary);text-anchor:middle;
      paint-order:stroke;stroke:var(--primary-dark);stroke-width:4px;
      stroke-linejoin:round;pointer-events:none;user-select:none}
    .cv-edge-arrow{fill:var(--text-muted)}
```

**3e.** In `_build`, after `this.worldEl = …`, create the layer **before** anything else is appended to the world:

```js
    this.edgesEl = this._buildEdgeLayer();
```

and add the method:

```js
  /** The SVG layer, inserted as the world's FIRST child so every card paints
   *  over it — edges are subordinate to notes, and that is expressed by
   *  document order rather than by a z-index nobody can find later. */
  _buildEdgeLayer() {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "cv-edges");
    svg.innerHTML = `
      <defs>
        <marker id="cv-arrow" viewBox="0 0 8 8" refX="7" refY="4"
                markerWidth="7" markerHeight="7" orient="auto-start-reverse"
                markerUnits="userSpaceOnUse">
          <path class="cv-edge-arrow" d="M0,0 L8,4 L0,8 z"/>
        </marker>
      </defs>`;
    this.worldEl.prepend(svg);
    return svg;
  }
```

**3f.** Add the rendering section after `_updateHint()`:

```js
  // ----------------------------------------------------------------- edges

  /** A card's box in world coordinates. Height is measured because cards are
   *  auto-height; null when the note has no card, which is what lets
   *  _layoutEdges skip a connection whose endpoint is not on the board. */
  _cardRect(noteId) {
    const card = this.state.cards.get(noteId);
    if (!card) return null;
    const el = this._cardEl(noteId);
    return { x: card.x, y: card.y, w: CARD_W, h: el?.offsetHeight || CARD_H_FALLBACK };
  }

  /** Add a connection to the board. Returns its id.
   *
   *  This is the ONLY place a connection enters state, and it deliberately
   *  performs no duplicate check: the model is a multigraph. Declining a
   *  redundant DRAG is interaction policy and lives in _connectTo (see
   *  canvas-connections.js `effectivelyIdentical`). */
  _addConnection({ id, source, target, relation = DEFAULT_RELATION, label = "",
                   createdAt = null, updatedAt = null } = {}) {
    if (!source || !target || source === target) return null;
    const now = new Date().toISOString();
    const connectionId = id || newConnectionId();
    this.state.connections.set(connectionId, {
      id: connectionId,
      source,
      target,
      relation: relationOf(relation),
      label: String(label || ""),
      createdAt: createdAt || now,
      updatedAt: updatedAt || now,
    });
    this._renderEdges();
    this._scheduleSave();
    return connectionId;
  }

  _updateEdge(id, patch) {
    const conn = this.state.connections.get(id);
    if (!conn) return;
    if (patch.relation !== undefined) conn.relation = relationOf(patch.relation);
    if (patch.label !== undefined) conn.label = String(patch.label || "");
    conn.updatedAt = new Date().toISOString();
    this._renderEdges();
    this._scheduleSave();
  }

  _deleteEdge(id) {
    if (!this.state.connections.delete(id)) return;
    if (this._selectedEdgeId === id) this._selectedEdgeId = null;
    this._renderEdges();
    this._scheduleSave();
  }

  /** Reconcile the DOM to state, then lay everything out. Called on any change
   *  to the SET of edges; a mere move calls _layoutEdges instead. */
  _renderEdges() {
    const NS = "http://www.w3.org/2000/svg";
    const wanted = new Set(this.state.connections.keys());

    for (const g of [...this.edgesEl.querySelectorAll(".cv-edge")]) {
      if (!wanted.has(g.dataset.edgeId)) g.remove();
    }
    for (const conn of this.state.connections.values()) {
      if (this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(conn.id)}"]`)) continue;
      const g = document.createElementNS(NS, "g");
      g.setAttribute("class", "cv-edge");
      g.dataset.edgeId = conn.id;
      const hit = document.createElementNS(NS, "path");
      hit.setAttribute("class", "cv-edge-hit");
      const line = document.createElementNS(NS, "path");
      line.setAttribute("class", "cv-edge-line");
      g.append(hit, line);
      this.edgesEl.appendChild(g);
    }
    this._layoutEdges();
  }

  /** Recompute geometry. With `onlyNoteId`, only the edges touching that card
   *  are recomputed — a drag rewrites two or three path strings rather than
   *  every one on the board.
   *
   *  Parallel-edge bowing is derived here, from the full connection list, and
   *  is never persisted: `n` and `i` come from the stored set alone, so a
   *  later routing change needs no migration. */
  _layoutEdges(onlyNoteId = null) {
    const NS = "http://www.w3.org/2000/svg";
    const all = [...this.state.connections.values()];
    const index = parallelIndex(all);

    for (const conn of all) {
      if (onlyNoteId && conn.source !== onlyNoteId && conn.target !== onlyNoteId) continue;
      const g = this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(conn.id)}"]`);
      if (!g) continue;

      const from = this._cardRect(conn.source);
      const to = this._cardRect(conn.target);
      if (!from || !to) {
        // An endpoint is not on the board. Leave the group empty rather than
        // drawing to nowhere; the server prunes these on the next save.
        g.querySelector(".cv-edge-hit").removeAttribute("d");
        g.querySelector(".cv-edge-line").removeAttribute("d");
        g.querySelector(".cv-edge-text")?.remove();
        continue;
      }

      const { i, n } = index.get(conn.id) ?? { i: 0, n: 1 };
      const { d, mid } = edgePath(from, to, bowOffset(i, n));
      const spec = RELATIONS[relationOf(conn.relation)];

      g.querySelector(".cv-edge-hit").setAttribute("d", d);
      const line = g.querySelector(".cv-edge-line");
      line.setAttribute("d", d);
      if (spec.dash) line.setAttribute("stroke-dasharray", spec.dash);
      else line.removeAttribute("stroke-dasharray");
      if (spec.directed) line.setAttribute("marker-end", "url(#cv-arrow)");
      else line.removeAttribute("marker-end");

      const caption = [spec.glyph, conn.label].filter(Boolean).join(" ");
      let text = g.querySelector(".cv-edge-text");
      if (!caption) {
        text?.remove();
      } else {
        if (!text) {
          text = document.createElementNS(NS, "text");
          text.setAttribute("class", "cv-edge-text");
          g.appendChild(text);
        }
        text.setAttribute("x", mid.x);
        text.setAttribute("y", mid.y - 6);
        text.textContent = caption;
      }
    }
  }
```

**3g.** Add the id helper next to `escSel` at module scope:

```js
/** crypto.randomUUID everywhere it exists (every browser this app targets and
 *  Node's jsdom runner). The fallback keeps the uuid SHAPE because the server
 *  re-mints an id it cannot parse as a uuid, which would silently rename the
 *  connection between the save and the next load. */
function newConnectionId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}
```

**3h.** Wire the existing methods:

In `_onCardPointerMove`, after the card element's transform is written:

```js
    this._layoutEdges(noteId);
```

In `_removeCard`, after `this.state.cards.delete(noteId)`:

```js
    // A connection to a card that left the board is not a connection. The
    // server prunes on write too; this is what makes the screen agree
    // immediately instead of at the next save.
    for (const [id, conn] of this.state.connections) {
      if (conn.source === noteId || conn.target === noteId) this.state.connections.delete(id);
    }
    this._renderEdges();
```

In `_clearBoard`, replace the body with:

```js
  _clearBoard() {
    this.state.cards.clear();
    this.state.connections.clear();
    this._selectedEdgeId = null;
    // replaceChildren would take the edge layer with it; the layer is built
    // once in _build and must outlive every board.
    for (const el of [...this.worldEl.querySelectorAll(".cv-card")]) el.remove();
    this._renderEdges();
    this._updateHint();
  }
```

In `_flushSave`, add to the `saveLayout` argument:

```js
      connections: [...this.state.connections.values()],
```

In `_persist`, add to the `saveCanvas` argument:

```js
        connections: this.state.connections,
```

In `mount`, after `this.state.canvas = …`:

```js
    for (const conn of layout.connections || []) {
      this.state.connections.set(conn.id, { ...conn });
    }
```

and after `this._hydration = this._hydrate(layout.cards);` change that line to:

```js
    // Edges are drawn after the cards exist: _layoutEdges needs a rect for
    // both endpoints, and a card only has one once it is in the DOM.
    this._hydration = this._hydrate(layout.cards).then(() => this._renderEdges());
```

In `_openCanvas`, after the card-restoring loop:

```js
    for (const conn of saved.connections || []) {
      this.state.connections.set(conn.id, { ...conn });
    }
    this._renderEdges();
```

(`_clearBoard` at the top of `_openCanvas` already emptied the map.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/components/canvas-edges.test.js src/components/canvas-view.test.js src/components/canvas-drag.test.js`
Expected: PASS. The two pre-existing canvas suites must stay green — if `canvas-view.test.js` fails on `_clearBoard` no longer calling `replaceChildren`, update that assertion to check that cards are gone rather than that the world is empty.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-view.js frontend/src/components/canvas-edges.test.js
git commit -m "feat(canvas): render connections on the plane

The SVG layer is the world's first child, so it inherits the camera transform
(no pan/zoom recomputation) and cards paint over it. A drag recomputes only
the edges touching the moved card. Parallel edges bow apart, derived at render
time from the stored set alone, so a lone edge still draws the same straight
line it always did."
```

---

### Task 8: The connect gesture

**Files:**
- Modify: `frontend/src/components/canvas-view.js`
- Test: `frontend/src/components/canvas-connect-gesture.test.js` *(new)*

**Interfaces:**
- Consumes: Task 7's `_addConnection`, `_cardRect`, `this.edgesEl`; Task 4's `effectivelyIdentical`.
- Produces:
  - `this._connect: { source, sx, sy, target } | null`
  - `_beginConnect(noteId, ev)`, `_onConnectPointerMove(ev)`, `_onConnectPointerUp(ev)`, `_cancelConnect()`
  - `_cardAtPoint(clientX, clientY) -> noteId | null`
  - `_worldPoint(clientX, clientY) -> { x, y }`
  - `_connectTo(source, target) -> id | null` — applies the duplicate-drag policy
  - Every card gains `<button class="cv-conn-handle">`

Releasing on empty space is a no-op in this task; Task 10 turns it into a ghost card.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/canvas-connect-gesture.test.js`:

```js
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * The connect gesture, driven through real dispatched events — the same
 * approach canvas-drag.test.js takes, and for the same reason: the bug this
 * subsystem can have is not "the handler computes the wrong number", it is
 * "two gestures both claimed the same press".
 *
 * The ownership rule under test, in one sentence:
 *
 *   the plane owns every press that is not on a card; a card owns its own
 *   presses and decides drag-or-connect at ONE entry point; an edge only ever
 *   interprets a press that turned out to be a tap.
 *
 * That rule is why there is no new stopPropagation() anywhere in the view: the
 * handle sits inside .cv-card, which zoom.filter() already declines.
 */
describe("the connect gesture", () => {
  let originalFetch;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn((url) =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ id: String(url).split("/").pop(), content: "# T\n\nbody" }),
      })
    );
  });
  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const pointer = (type, x, y) => {
    const ev = new Event(type, { bubbles: true, cancelable: true });
    ev.clientX = x; ev.clientY = y; ev.pointerId = 1; ev.button = 0;
    return ev;
  };
  const mouse = (type, x, y, init = {}) => {
    const ev = new MouseEvent(type, {
      bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, ...init,
    });
    Object.defineProperty(ev, "view", { value: window, configurable: true });
    return ev;
  };
  const press = (el, x, y) => {
    el.dispatchEvent(pointer("pointerdown", x, y));
    el.dispatchEvent(mouse("mousedown", x, y));
  };
  const move = (x, y) => {
    window.dispatchEvent(pointer("pointermove", x, y));
    window.dispatchEvent(mouse("mousemove", x, y));
  };
  const release = (x, y) => {
    window.dispatchEvent(pointer("pointerup", x, y));
    window.dispatchEvent(mouse("mouseup", x, y));
  };

  async function board() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    return view;
  }

  const handleOf = (view, id) => view._cardEl(id).querySelector(".cv-conn-handle");

  /** jsdom has no layout, so elementFromPoint answers nothing useful. The
   *  gesture asks the view which card is under the pointer through one
   *  method, and stubbing that method is honest: the geometry it wraps is
   *  browser behaviour, not our logic. */
  const dropOn = (view, noteId) =>
    vi.spyOn(view, "_cardAtPoint").mockReturnValue(noteId);

  describe("the handle", () => {
    it("every card carries exactly one connection handle", async () => {
      const view = await board();
      expect(view.worldEl.querySelectorAll(".cv-card .cv-conn-handle")).toHaveLength(2);
      expect(view._cardEl("n1").querySelectorAll(".cv-conn-handle")).toHaveLength(1);
    });

    it("is a real 44px target with an accessible name", async () => {
      const view = await board();
      const handle = handleOf(view, "n1");
      expect(handle.getAttribute("aria-label")).toBeTruthy();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      expect(css).toMatch(/\.cv-conn-handle\{[^}]*min-width:var\(--touch-min\)/);
      expect(css).toMatch(/\.cv-conn-handle\{[^}]*min-height:var\(--touch-min\)/);
    });

    it("hides itself only where hover exists, so touch can still reach it", async () => {
      await board();
      const css = [...document.head.querySelectorAll("style")].map((s) => s.textContent).join("");
      const guarded = css.match(/@media\s*\(hover:\s*hover\)\s*\{[\s\S]*?opacity:0[\s\S]*?\}/);
      expect(guarded, "the handle is hidden unconditionally — unreachable on touch")
        .not.toBeNull();
    });
  });

  describe("ownership", () => {
    it("a press on the handle opens a connect gesture, not a card drag", async () => {
      const view = await board();
      press(handleOf(view, "n1"), 10, 10);
      expect(view._connect, "the handle did not start a connect").not.toBeNull();
      expect(view._connect.source).toBe("n1");
      expect(view._drag, "the handle started a card drag as well").toBeNull();
      release(10, 10);
    });

    it("a press on the card body still drags the card", async () => {
      const view = await board();
      press(view._cardEl("n1"), 10, 10);
      expect(view._drag).not.toBeNull();
      expect(view._connect).toBeNull();
      release(10, 10);
    });

    it("dragging the handle does not move the card", async () => {
      const view = await board();
      const before = { ...view.state.cards.get("n1") };
      dropOn(view, null);
      press(handleOf(view, "n1"), 10, 10);
      move(120, 90);
      release(120, 90);
      const after = view.state.cards.get("n1");
      expect(after.x).toBe(before.x);
      expect(after.y).toBe(before.y);
    });

    it("dragging the handle does not pan the plane", async () => {
      const view = await board();
      dropOn(view, null);
      press(handleOf(view, "n1"), 10, 10);
      move(120, 90);
      release(120, 90);
      expect(view.state.camera, "the connect drag panned the plane").toBeNull();
    });

    it("the plane still pans from empty space", async () => {
      const view = await board();
      press(view.viewportEl, 100, 100);
      move(140, 130);
      release(140, 130);
      expect(view.state.camera).not.toBeNull();
    });
  });

  describe("creating a connection", () => {
    it("releasing on another card connects the two", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      release(300, 10);

      const conns = [...view.state.connections.values()];
      expect(conns).toHaveLength(1);
      expect(conns[0].source).toBe("n1");
      expect(conns[0].target).toBe("n2");
      expect(conns[0].relation, "a fresh drag must not pick a type").toBe("relates");
      expect(conns[0].label).toBe("");
    });

    it("draws a preview while dragging and removes it on release", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(200, 10);
      expect(view.edgesEl.querySelector(".cv-edge-preview")).not.toBeNull();
      release(200, 10);
      expect(view.edgesEl.querySelector(".cv-edge-preview")).toBeNull();
    });

    it("marks the card under the pointer as a drop target, and unmarks it", async () => {
      const view = await board();
      const spy = dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      expect(view._cardEl("n2").classList.contains("is-drop-target")).toBe(true);
      spy.mockReturnValue(null);
      move(320, 200);
      expect(view._cardEl("n2").classList.contains("is-drop-target")).toBe(false);
      release(320, 200);
    });

    it("releasing on the source card cancels", async () => {
      const view = await board();
      dropOn(view, "n1");
      press(handleOf(view, "n1"), 10, 10);
      move(30, 10);
      release(30, 10);
      expect(view.state.connections.size).toBe(0);
    });

    it("Escape mid-drag cancels and clears the preview", async () => {
      const view = await board();
      dropOn(view, "n2");
      press(handleOf(view, "n1"), 10, 10);
      move(200, 10);
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      expect(view._connect).toBeNull();
      expect(view.edgesEl.querySelector(".cv-edge-preview")).toBeNull();
      release(200, 10);
      expect(view.state.connections.size).toBe(0);
    });

    it("a connect gesture never opens the note", async () => {
      const onOpenNote = vi.fn();
      const view = new CanvasView({ onOpenNote });
      view.mount(document.getElementById("host"));
      await view._addNote("n1", { x: 0, y: 0 });
      await view._addNote("n2", { x: 400, y: 0 });
      dropOn(view, "n2");

      press(handleOf(view, "n1"), 10, 10);
      move(300, 10);
      release(300, 10);

      expect(onOpenNote, "the connect gesture opened the note in the editor")
        .not.toHaveBeenCalled();
    });
  });

  describe("the duplicate-drag policy", () => {
    it("a second plain drag between the same pair does not stack a duplicate", async () => {
      const view = await board();
      dropOn(view, "n2");
      view._connectTo("n1", "n2");
      view._connectTo("n1", "n2");
      expect(view.state.connections.size).toBe(1);
    });

    it("collapses in the reverse direction too, because a plain line is symmetric", async () => {
      const view = await board();
      view._connectTo("n1", "n2");
      view._connectTo("n2", "n1");
      expect(view.state.connections.size).toBe(1);
    });

    it("a LABELLED edge never blocks a new plain drag — that is a second reading", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      view._updateEdge(first, { label: "vielleicht dieselbe Vermeidung?" });
      view._connectTo("n1", "n2");
      expect(view.state.connections.size, "the multigraph was collapsed by policy").toBe(2);
    });

    it("a TYPED edge never blocks a new plain drag", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      view._updateEdge(first, { relation: "contrasts" });
      view._connectTo("n1", "n2");
      expect(view.state.connections.size).toBe(2);
    });

    it("selects the existing edge instead, so the gesture still does something", async () => {
      const view = await board();
      const first = view._connectTo("n1", "n2");
      const again = view._connectTo("n1", "n2");
      expect(again).toBe(first);
      expect(view._selectedEdgeId).toBe(first);
    });
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-connect-gesture.test.js`
Expected: FAIL — no `.cv-conn-handle` in the card markup.

- [ ] **Step 3: Write the implementation**

**3a.** Add `effectivelyIdentical` to the `canvas-connections.js` import in `canvas-view.js`.

**3b.** In `_injectStyles`, append:

```css
    /* One handle per card, at the bottom-right corner: the remove button owns
       the top-right, and the corner is the one place on a card where an 18px
       overlap covers no text (the snippet is line-clamped above it). */
    .cv-conn-handle{position:absolute;right:-26px;bottom:-26px;
      min-width:var(--touch-min);min-height:var(--touch-min);
      display:flex;align-items:center;justify-content:center;
      border:0;background:transparent;padding:0;cursor:crosshair;
      touch-action:none;opacity:.5}
    .cv-conn-dot{width:10px;height:10px;border-radius:50%;
      background:var(--accent-blue-light);box-shadow:0 0 0 3px rgba(var(--panel-rgb),.92)}
    .cv-card.is-drop-target{border-color:var(--accent-blue-light)}
    .cv-edge-preview{fill:none;stroke:var(--accent-blue-light);stroke-width:1.5px;
      stroke-dasharray:4 4;vector-effect:non-scaling-stroke;opacity:.8}
    /* Hidden only where a pointer can reveal it. On touch there is no hover,
       so the handle stays visible rather than becoming unreachable — and the
       touch contract requires every :hover to sit inside this guard. */
    @media (hover:hover){
      .cv-conn-handle{opacity:0;transition:opacity var(--transition-fast,.15s) ease}
      .cv-card:hover .cv-conn-handle,
      .cv-card:focus-within .cv-conn-handle,
      .cv-card.is-connecting .cv-conn-handle{opacity:1}
    }
```

**3c.** In `_renderCard`, add the handle to the card's `innerHTML`, after the remove button:

```js
      <button class="cv-conn-handle" aria-label="Verbindung ziehen"
        ><span class="cv-conn-dot" aria-hidden="true"></span></button>`;
```

**3d.** Replace the top of `_onCardPointerDown`:

```js
  _onCardPointerDown(noteId, ev) {
    // The ONE place a press on a card is assigned an owner. The handle is a
    // child of the card, so this is also the only place that can tell the two
    // gestures apart — and doing it here is why nothing below needs a
    // stopPropagation to defend itself.
    //
    // No stopPropagation for d3 either: zoom.filter() already declines any
    // press inside a .cv-card, handle included.
    if (ev.target?.closest?.(".cv-conn-handle")) {
      this._beginConnect(noteId, ev);
      return;
    }
    const card = this.state.cards.get(noteId);
    if (!card) return;
    this._drag = { id: noteId, sx: ev.clientX, sy: ev.clientY, ox: card.x, oy: card.y, moved: false };
  }
```

**3e.** In `_build`, extend the two window listeners and add the Escape listener:

```js
    window.addEventListener("pointermove", (ev) => {
      if (this._drag) this._onCardPointerMove(this._drag.id, ev);
      else if (this._connect) this._onConnectPointerMove(ev);
    });
    window.addEventListener("pointerup", (ev) => {
      if (this._drag) this._onCardPointerUp(this._drag.id, ev);
      else if (this._connect) this._onConnectPointerUp(ev);
    });
    // A gesture in flight is the only thing Escape means here; edge selection
    // handles its own keys (see _onKeydown).
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && this._connect) this._cancelConnect();
    });
```

`_drag` and `_connect` are mutually exclusive by construction — `_onCardPointerDown` sets exactly one — so `else if` states that rather than relying on it.

**3f.** Add the gesture section after the card-drag section:

```js
  // -------------------------------------------------------- connect gesture

  /** Screen point → world coordinates, inverting the camera. The world is the
   *  coordinate system every card position and every edge path is written in. */
  _worldPoint(clientX, clientY) {
    const rect = this.viewportEl.getBoundingClientRect();
    const c = this.state.camera ?? { x: 0, y: 0, k: 1 };
    return {
      x: (clientX - rect.left - c.x) / c.k,
      y: (clientY - rect.top - c.y) / c.k,
    };
  }

  /** Which card is under the pointer, if any. A method rather than an inline
   *  elementFromPoint call so a test can answer it without a layout engine —
   *  what it wraps is browser geometry, not this view's logic. The ghost card
   *  (Task 10) has no data-id and is therefore never a drop target. */
  _cardAtPoint(clientX, clientY) {
    const el = document.elementFromPoint?.(clientX, clientY)?.closest?.(".cv-card");
    const id = el?.dataset?.id;
    return id && this.state.cards.has(id) ? id : null;
  }

  _beginConnect(noteId, ev) {
    if (!this.state.cards.has(noteId)) return;
    this._connect = { source: noteId, sx: ev.clientX, sy: ev.clientY, target: null };
    this._cardEl(noteId)?.classList.add("is-connecting");
  }

  _onConnectPointerMove(ev) {
    const c = this._connect;
    if (!c) return;

    const target = this._cardAtPoint(ev.clientX, ev.clientY);
    if (target !== c.target) {
      if (c.target) this._cardEl(c.target)?.classList.remove("is-drop-target");
      if (target && target !== c.source) this._cardEl(target)?.classList.add("is-drop-target");
      c.target = target;
    }
    this._drawPreview(this._worldPoint(ev.clientX, ev.clientY));
  }

  _onConnectPointerUp(ev) {
    const c = this._connect;
    if (!c) return;
    const moved = Math.hypot(ev.clientX - c.sx, ev.clientY - c.sy) >= DRAG_THRESHOLD_PX;
    const world = this._worldPoint(ev.clientX, ev.clientY);
    const target = c.target;
    this._cancelConnect();

    if (target && target !== c.source) {
      this._connectTo(c.source, target);
      return;
    }
    // A tap on the handle is not a gesture; only a real drag into open space
    // is an intent to put something there. Task 10 gives this a ghost card.
    if (!moved) return;
    this._onDroppedOnEmptySpace?.(c.source, world);
  }

  _cancelConnect() {
    const c = this._connect;
    this._connect = null;
    if (!c) return;
    this._cardEl(c.source)?.classList.remove("is-connecting");
    if (c.target) this._cardEl(c.target)?.classList.remove("is-drop-target");
    this.edgesEl.querySelector(".cv-edge-preview")?.remove();
  }

  /** The provisional line from the source card to the pointer. Straight and
   *  dashed: it is not an edge yet, and it should not look like one. */
  _drawPreview(world) {
    const from = this._cardRect(this._connect.source);
    if (!from) return;
    let path = this.edgesEl.querySelector(".cv-edge-preview");
    if (!path) {
      path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("class", "cv-edge-preview");
      this.edgesEl.appendChild(path);
    }
    const start = edgePath(from, { x: world.x, y: world.y, w: 0, h: 0 }, 0);
    path.setAttribute("d", start.d);
  }

  /**
   * Create the connection a completed drag asks for — or, when that would be
   * indistinguishable from one already on the board, select that one instead.
   *
   * THIS IS THE ONLY DUPLICATE CHECK IN THE SYSTEM, and it is about what a
   * DRAG does, not about what may be stored. The model is a multigraph:
   * storage, the wire format and the server all accept several connections
   * between the same pair, and a typed or labelled edge never blocks a new
   * one. See canvas-connections.js `effectivelyIdentical`.
   */
  _connectTo(source, target) {
    if (!source || !target || source === target) return null;
    const candidate = { source, target, relation: DEFAULT_RELATION, label: "" };
    const existing = [...this.state.connections.values()]
      .find((conn) => effectivelyIdentical(conn, candidate));
    if (existing) {
      this._selectEdge(existing.id);
      return existing.id;
    }
    return this._addConnection(candidate);
  }
```

**3g.** `_connectTo` calls `_selectEdge`, which Task 9 owns. Add the minimal version now so this task's tests pass; Task 9 extends it:

```js
  /** The selected edge, or null. Selection is pure class shuffling — no
   *  network, no state beyond the id. */
  _selectEdge(id) {
    this._selectedEdgeId = id ?? null;
    for (const g of this.edgesEl.querySelectorAll(".cv-edge.is-selected")) {
      g.classList.remove("is-selected");
    }
    if (id) {
      this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(id)}"]`)
        ?.classList.add("is-selected");
    }
  }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/components/canvas-connect-gesture.test.js src/components/canvas-drag.test.js src/components/canvas-edges.test.js`
Expected: PASS. `canvas-drag.test.js` must stay green untouched — it is the proof that adding the handle did not disturb card dragging or panning.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-view.js frontend/src/components/canvas-connect-gesture.test.js
git commit -m "feat(canvas): drag a connector between two notes

One handle per card, and one branch at the top of _onCardPointerDown decides
drag-or-connect — no new stopPropagation anywhere, because the handle lives
inside .cv-card and zoom.filter() already declines those presses. The
duplicate-drag check is interaction policy in _connectTo and nowhere else: a
typed or labelled edge never blocks a second reading of the same pair."
```

---

### Task 9: Select an edge, retype it, label it, delete it

**Files:**
- Modify: `frontend/src/components/canvas-view.js`
- Test: `frontend/src/components/canvas-edge-controls.test.js` *(new)*

**Interfaces:**
- Consumes: Task 7's `_updateEdge`/`_deleteEdge`, Task 8's `_selectEdge`; the existing `openSheet` from `./sheet.js`.
- Produces: `_onKeydown(ev)`, `_openEdgeSheet(id)`, and edge press/click handling bound on `this.worldEl`.

`openSheet({ title, content })` resolves with the `data-sheet-item` value of whatever was pressed, or `null` if dismissed — the same contract `_openBoards` already relies on. Every control goes in `content` (not `items`) so the label input can come first.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/canvas-edge-controls.test.js`:

```js
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * Edge controls: select, retype, label, delete.
 *
 * Two properties here are easy to lose and invisible when lost:
 *
 *   * an edge press must NOT be excluded from d3.zoom. Pressing a line and
 *     dragging still pans the plane; the edge only claims a press that turned
 *     out to be a tap. Excluding edges from the filter would kill panning
 *     wherever lines cross empty space, which on a full board is most of it.
 *   * the label is committed however the sheet is left. Dismissing a sheet is
 *     not "cancel" in this app — the boards sheet and the save sheet both read
 *     their input after the sheet is gone.
 */
describe("edge controls", () => {
  let originalFetch;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    document.body.innerHTML = `<div id="host"></div>`;
    globalThis.fetch = vi.fn((url) =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ id: String(url).split("/").pop(), content: "# T\n\nbody" }),
      })
    );
  });
  afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

  async function boardWithEdge() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    await view._addNote("n2", { x: 400, y: 0 });
    const id = view._addConnection({ source: "n1", target: "n2" });
    return { view, id, hit: view.edgesEl.querySelector(`[data-edge-id="${id}"] .cv-edge-hit`) };
  }

  const pointer = (type, x, y) => {
    const ev = new Event(type, { bubbles: true, cancelable: true });
    ev.clientX = x; ev.clientY = y; ev.pointerId = 1; ev.button = 0;
    return ev;
  };
  const clickAt = (el, downAt, upAt) => {
    el.dispatchEvent(pointer("pointerdown", downAt[0], downAt[1]));
    const click = new MouseEvent("click", {
      bubbles: true, cancelable: true, clientX: upAt[0], clientY: upAt[1],
    });
    el.dispatchEvent(click);
  };

  describe("selection", () => {
    it("a tap on an edge selects it", async () => {
      const { view, id, hit } = await boardWithEdge();
      const sheet = vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [101, 100]);
      expect(view._selectedEdgeId).toBe(id);
      expect(view.edgesEl.querySelector(".cv-edge").classList.contains("is-selected")).toBe(true);
      expect(sheet).toHaveBeenCalledWith(id);
    });

    it("a DRAG that started on an edge does not select it — that was a pan", async () => {
      const { view, hit } = await boardWithEdge();
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [180, 160]);
      expect(view._selectedEdgeId).toBeNull();
    });

    it("edges are not excluded from the zoom filter, so the plane still pans", async () => {
      const { view, hit } = await boardWithEdge();
      expect(view.zoom.filter()({ type: "mousedown", target: hit, button: 0 }),
        "excluding edges from the filter kills panning wherever lines cross").toBe(true);
    });

    it("tapping empty plane deselects", async () => {
      const { view, hit } = await boardWithEdge();
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(hit, [100, 100], [100, 100]);
      clickAt(view.worldEl, [300, 300], [300, 300]);
      expect(view._selectedEdgeId).toBeNull();
    });

    it("selecting an edge does not open a note", async () => {
      const onOpenNote = vi.fn();
      const view = new CanvasView({ onOpenNote });
      view.mount(document.getElementById("host"));
      await view._addNote("n1", { x: 0, y: 0 });
      await view._addNote("n2", { x: 400, y: 0 });
      const id = view._addConnection({ source: "n1", target: "n2" });
      vi.spyOn(view, "_openEdgeSheet").mockResolvedValue(undefined);
      clickAt(view.edgesEl.querySelector(`[data-edge-id="${id}"] .cv-edge-hit`), [10, 10], [10, 10]);
      expect(onOpenNote).not.toHaveBeenCalled();
    });
  });

  describe("keyboard", () => {
    const keydown = (key, target = document.body) => {
      const ev = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      target.dispatchEvent(ev);
      return ev;
    };

    it("Delete removes the selected edge", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      keydown("Delete");
      expect(view.state.connections.size).toBe(0);
    });

    it("Backspace removes it too", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      keydown("Backspace");
      expect(view.state.connections.size).toBe(0);
    });

    it("does nothing while typing in an input", async () => {
      const { view, id } = await boardWithEdge();
      view.show(null);
      view._selectEdge(id);
      const input = document.createElement("input");
      document.body.appendChild(input);
      keydown("Backspace", input);
      expect(view.state.connections.size, "Backspace in a text field deleted an edge").toBe(1);
    });

    it("does nothing while the canvas is not the active workspace", async () => {
      const { view, id } = await boardWithEdge();
      view.hide();
      view._selectEdge(id);
      keydown("Delete");
      expect(view.state.connections.size).toBe(1);
    });

    it("does nothing when no edge is selected", async () => {
      const { view } = await boardWithEdge();
      view.show(null);
      view._selectEdge(null);
      keydown("Delete");
      expect(view.state.connections.size).toBe(1);
    });
  });

  describe("the sheet", () => {
    /** openSheet is mocked at module level: what matters is the CONTENT the
     *  view hands it and what the view does with the answer, not the sheet's
     *  own animation, which shell.css and sheet.js already own. */
    async function openWith(view, id, { answer = null, type } = {}) {
      const sheetModule = await import("./sheet.js");
      let captured = null;
      vi.spyOn(sheetModule, "openSheet").mockImplementation(({ content }) => {
        captured = content;
        if (type !== undefined) content.querySelector(".cv-edge-label").value = type;
        return Promise.resolve(answer);
      });
      await view._openEdgeSheet(id);
      return captured;
    }

    it("offers all five relations and a free-text field", async () => {
      const { view, id } = await boardWithEdge();
      const content = await openWith(view, id);
      expect(content.querySelector(".cv-edge-label")).not.toBeNull();
      for (const relation of ["relates", "leads_to", "contrasts", "supports", "questions"]) {
        expect(content.querySelector(`[data-sheet-item="rel:${relation}"]`),
          `no row for ${relation}`).not.toBeNull();
      }
      expect(content.querySelector('[data-sheet-item="del"]')).not.toBeNull();
    });

    it("puts the free text FIRST — it matters more than the vocabulary", async () => {
      const { view, id } = await boardWithEdge();
      const content = await openWith(view, id);
      const first = content.querySelector(".cv-edge-label, [data-sheet-item]");
      expect(first.classList.contains("cv-edge-label")).toBe(true);
    });

    it("changes the relation type", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: "rel:contrasts" });
      expect(view.state.connections.get(id).relation).toBe("contrasts");
    });

    it("commits the label even when the sheet is dismissed", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: null, type: "vielleicht dieselbe Vermeidung?" });
      expect(view.state.connections.get(id).label).toBe("vielleicht dieselbe Vermeidung?");
    });

    it("keeps the current relation when only the label changed", async () => {
      const { view, id } = await boardWithEdge();
      view._updateEdge(id, { relation: "supports" });
      await openWith(view, id, { answer: null, type: "trotzdem" });
      expect(view.state.connections.get(id).relation).toBe("supports");
    });

    it("deletes the edge", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: "del" });
      expect(view.state.connections.has(id)).toBe(false);
    });

    it("caps an overlong label", async () => {
      const { view, id } = await boardWithEdge();
      await openWith(view, id, { answer: null, type: "x".repeat(400) });
      expect(view.state.connections.get(id).label).toHaveLength(280);
    });

    it("does nothing for an edge deleted while the sheet was open", async () => {
      const { view, id } = await boardWithEdge();
      const sheetModule = await import("./sheet.js");
      vi.spyOn(sheetModule, "openSheet").mockImplementation(() => {
        view._deleteEdge(id);
        return Promise.resolve("rel:contrasts");
      });
      await expect(view._openEdgeSheet(id)).resolves.toBeUndefined();
      expect(view.state.connections.size).toBe(0);
    });
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-edge-controls.test.js`
Expected: FAIL — `view._openEdgeSheet is not a function`.

- [ ] **Step 3: Write the implementation**

**3a.** Add `MAX_LABEL_LEN` to the `canvas-connections.js` import.

**3b.** In `_build`, after the `.cv-actions` listener, bind edge selection:

```js
    // Edge selection deliberately does NOT go through zoom.filter(): a press
    // on a line still pans the plane, and the edge claims only a press that
    // turned out to be a tap — the same threshold cards use for tap-vs-drag.
    // Excluding edges from the filter would disable panning wherever a line
    // crosses empty space.
    this.worldEl.addEventListener("pointerdown", (ev) => {
      const g = ev.target?.closest?.(".cv-edge");
      this._edgePress = g ? { id: g.dataset.edgeId, x: ev.clientX, y: ev.clientY } : null;
    });
    this.worldEl.addEventListener("click", (ev) => {
      const press = this._edgePress;
      this._edgePress = null;
      const g = ev.target?.closest?.(".cv-edge");
      if (!g || !press || g.dataset.edgeId !== press.id) {
        if (!g) this._selectEdge(null);
        return;
      }
      if (Math.hypot(ev.clientX - press.x, ev.clientY - press.y) >= DRAG_THRESHOLD_PX) return;
      this._selectEdge(press.id);
      this._openEdgeSheet(press.id);
    });
```

**3c.** In `_build`, extend the existing Escape listener into the full key handler:

```js
    window.addEventListener("keydown", (ev) => this._onKeydown(ev));
```

and add the method:

```js
  /** Escape cancels a gesture in flight; Delete/Backspace removes the
   *  selected edge. Both are guarded twice: the canvas must be the visible
   *  workspace, and the key must not have been meant for a text field — a
   *  Backspace inside the edge sheet's own label input would otherwise delete
   *  the edge being labelled. */
  _onKeydown(ev) {
    if (ev.key === "Escape" && this._connect) {
      this._cancelConnect();
      return;
    }
    if (ev.key !== "Delete" && ev.key !== "Backspace") return;
    if (!this._selectedEdgeId) return;
    if (!this.root?.classList.contains("is-active")) return;
    if (ev.target?.closest?.("input, textarea, [contenteditable=true]")) return;
    ev.preventDefault();
    this._deleteEdge(this._selectedEdgeId);
  }
```

Remove the standalone Escape listener added in Task 8 — this one replaces it.

**3d.** Add the sheet, after `_openPicker`:

```js
  /** The edge's controls. A bottom sheet rather than a floating toolbar or an
   *  inspector: it is the primitive every other menu in this app already uses,
   *  it costs no permanent chrome on the plane, and it works the same on a
   *  phone as on a desktop.
   *
   *  Everything is passed as `content` rather than `items` so the free-text
   *  field can come first — the label matters more than the vocabulary. */
  async _openEdgeSheet(edgeId) {
    const conn = this.state.connections.get(edgeId);
    if (!conn) return;

    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = `
      <input class="cv-pick-input cv-edge-label" type="text"
        placeholder="Beziehung beschreiben…" aria-label="Freitext zur Verbindung"
        maxlength="${MAX_LABEL_LEN}" value="${esc(conn.label)}">
      <div class="cv-pick-results">
        ${Object.entries(RELATIONS).map(([name, spec]) => `
          <button class="cv-pick-row" data-sheet-item="rel:${esc(name)}">
            <span aria-hidden="true">${esc(spec.mark)}</span> ${esc(spec.label)}
            ${name === relationOf(conn.relation) ? "<small>aktuell</small>" : ""}
          </button>`).join("")}
      </div>
      <button class="cv-pick-row cv-edge-delete" data-sheet-item="del">Verbindung löschen</button>`;

    const input = content.querySelector(".cv-edge-label");
    const picked = await openSheet({ title: "Verbindung", content });

    // The element has left the DOM by now; the reference still holds what the
    // user typed. Dismissing the sheet is not a cancel — it is how you leave
    // after typing a label, which is the single most common thing to do here.
    const label = input.value.trim().slice(0, MAX_LABEL_LEN);

    // The edge can be gone: the board revalidates, and a card can be removed,
    // while a sheet is open.
    if (!this.state.connections.has(edgeId)) return;
    if (picked === "del") {
      this._deleteEdge(edgeId);
      return;
    }
    this._updateEdge(edgeId, {
      relation: picked?.startsWith("rel:") ? picked.slice(4) : conn.relation,
      label,
    });
  }
```

**3e.** Add the delete row's style to `_injectStyles`:

```css
    .cv-edge-delete{color:var(--accent-red,var(--text-secondary))}
```

If `--accent-red` is not a token in `tokens.css`, drop the fallback and use `var(--text-secondary)` — do not invent a token.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/components/canvas-edge-controls.test.js src/components/canvas-connect-gesture.test.js src/components/canvas-edges.test.js src/components/canvas-drag.test.js src/components/canvas-view.test.js`
Expected: PASS, all five suites.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-view.js frontend/src/components/canvas-edge-controls.test.js
git commit -m "feat(canvas): select, retype, label and delete an edge

A tap opens the app's own bottom sheet with the free text first and the five
relations after it. Edges stay out of zoom.filter() on purpose: a press on a
line still pans, and the edge claims only a press that turned out to be a tap.
Delete/Backspace is guarded on both the active workspace and the focused
element, so labelling an edge cannot delete it."
```

---

### Task 10: Drag into empty space → a new note

**Files:**
- Modify: `frontend/src/components/canvas-view.js`
- Test: `frontend/src/components/canvas-ghost-card.test.js` *(new)*

**Interfaces:**
- Consumes: Task 8's `_onConnectPointerUp` empty-space branch, Task 7's `_addConnection`, the existing `_addNote`.
- Produces: `_openGhost(sourceId, world)`, `_commitGhost()`, `_closeGhost()`, `_sessionId()`, and `this._ghost`.

**The ordering is load-bearing.** The note is created from what the user typed, *after* they type it. Creating it first with placeholder content walks into `create_message`'s idempotency guard (`api/routes/messages.py`), which returns the **existing** `message_id` for identical content within one conversation — two "Neue Notiz" ghosts would collapse into one card and a self-edge.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/canvas-ghost-card.test.js`:

```js
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";

/**
 * "One thought produces the next": drag a connector into empty space and the
 * next note is already waiting for a title, connected to the one it came from.
 *
 * The property most worth guarding is the ORDER. POST /api/messages collapses
 * byte-identical content within a conversation and returns the EXISTING id
 * (routes/messages.py, the importer idempotency guard). A flow that created
 * the note first, with placeholder content, would hand the second ghost the
 * first ghost's id — one card where there should be two, and a self-edge.
 * So: nothing is created until there is text, and the text is the content.
 */
describe("ghost card", () => {
  let originalFetch;
  let posted;

  beforeEach(() => {
    originalFetch = globalThis.fetch;
    localStorage.clear();
    localStorage.setItem("agentic_session_id", "focus_test");
    document.body.innerHTML = `<div id="host"></div>`;
    posted = [];
    globalThis.fetch = vi.fn((url, opts) => {
      if (String(url).endsWith("/api/messages") && opts?.method === "POST") {
        posted.push(JSON.parse(opts.body));
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({ success: true, message_id: `new-${posted.length}` }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({
          id: String(url).split("/").pop(), content: "# T\n\nbody",
        }),
      });
    });
  });
  afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

  async function board() {
    const view = new CanvasView({ onOpenNote: vi.fn() });
    view.mount(document.getElementById("host"));
    await view._addNote("n1", { x: 0, y: 0 });
    return view;
  }

  const ghostInput = (view) => view.worldEl.querySelector(".cv-card.is-ghost .cv-ghost-input");
  const type = (view, text) => { ghostInput(view).value = text; };
  const key = (view, k) => ghostInput(view).dispatchEvent(
    new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })
  );

  describe("appearing", () => {
    it("a drag into empty space paints a ghost at the drop point", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const ghost = view.worldEl.querySelector(".cv-card.is-ghost");
      expect(ghost).not.toBeNull();
      expect(ghost.style.transform).toContain("300");
      expect(ghost.style.transform).toContain("120");
    });

    it("focuses the input immediately", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      expect(document.activeElement).toBe(ghostInput(view));
    });

    it("creates NOTHING until there is text", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      expect(posted).toHaveLength(0);
      expect(view.state.cards.size).toBe(1);
      expect(view.state.connections.size).toBe(0);
    });

    it("is not a drop target for the gesture that spawned it", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const ghost = view.worldEl.querySelector(".cv-card.is-ghost");
      expect(ghost.dataset.id, "the ghost pretends to be a real card").toBeFalsy();
    });

    it("only one ghost exists at a time", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      view._openGhost("n1", { x: 500, y: 200 });
      expect(view.worldEl.querySelectorAll(".cv-card.is-ghost")).toHaveLength(1);
    });
  });

  describe("committing", () => {
    it("Enter creates the note from the typed text and connects it", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "der nächste Gedanke");
      key(view, "Enter");
      await view._ghostWork;

      expect(posted).toHaveLength(1);
      expect(posted[0].content).toBe("der nächste Gedanke");
      expect(posted[0].session_id).toBe("focus_test");
      expect(view.state.cards.has("new-1")).toBe(true);

      const [conn] = [...view.state.connections.values()];
      expect(conn.source).toBe("n1");
      expect(conn.target).toBe("new-1");
      expect(conn.relation).toBe("relates");
    });

    it("places the new card where the ghost was", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "hier");
      key(view, "Enter");
      await view._ghostWork;
      expect(view.state.cards.get("new-1")).toMatchObject({ x: 300, y: 120 });
    });

    it("removes the ghost once the real card exists", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "hier");
      key(view, "Enter");
      await view._ghostWork;
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
    });

    it("blur with text commits too", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "beim Wegklicken");
      ghostInput(view).dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted).toHaveLength(1);
    });

    it("Enter followed by blur creates exactly ONE note", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      const input = ghostInput(view);
      input.value = "einmal";
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      input.dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted, "the commit ran twice").toHaveLength(1);
    });
  });

  describe("discarding", () => {
    it("Escape discards the ghost and creates nothing", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "doch nicht");
      key(view, "Escape");
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
      expect(posted).toHaveLength(0);
      expect(view.state.connections.size).toBe(0);
    });

    it("blur with an empty input discards", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      ghostInput(view).dispatchEvent(new FocusEvent("blur", { bubbles: true }));
      await view._ghostWork;
      expect(posted).toHaveLength(0);
      expect(view.worldEl.querySelector(".cv-card.is-ghost")).toBeNull();
    });

    it("whitespace alone is not text", async () => {
      const view = await board();
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "    ");
      key(view, "Enter");
      await view._ghostWork;
      expect(posted).toHaveLength(0);
    });
  });

  describe("the idempotency guard", () => {
    it("draws only the edge when the server returns a note already on the board", async () => {
      const view = await board();
      // The guard's real behaviour: identical content in one conversation
      // returns the EXISTING message_id.
      globalThis.fetch = vi.fn((url, opts) => {
        if (String(url).endsWith("/api/messages") && opts?.method === "POST") {
          return Promise.resolve({
            ok: true,
            json: () => Promise.resolve({ success: true, message_id: "n1", duplicate: true }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ content: "# T" }) });
      });

      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "genau derselbe Text");
      key(view, "Enter");
      await view._ghostWork;

      expect(view.state.cards.size, "a duplicate id was added as a second card").toBe(1);
      expect(view.state.connections.size,
        "a note that collapsed onto its own source produced a self-edge").toBe(0);
    });
  });

  describe("failure", () => {
    it("keeps the typed text on the plane when the POST fails", async () => {
      const view = await board();
      globalThis.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500 }));
      view._openGhost("n1", { x: 300, y: 120 });
      type(view, "geht nicht verloren");
      key(view, "Enter");
      await view._ghostWork;

      expect(view.worldEl.querySelector(".cv-card.is-ghost"),
        "the ghost vanished and took the user's text with it").not.toBeNull();
      expect(ghostInput(view).value).toBe("geht nicht verloren");
      expect(view.state.cards.size).toBe(1);
    });
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx vitest run src/components/canvas-ghost-card.test.js`
Expected: FAIL — `view._openGhost is not a function`.

- [ ] **Step 3: Write the implementation**

**3a.** In `_injectStyles`, append:

```css
    /* A ghost is a card that does not exist yet: same box, no data-id, no
       drag handler, and no note behind it until the user types one. */
    .cv-card.is-ghost{cursor:text;display:flex;align-items:center;
      border-style:dashed;border-color:var(--accent-blue-light)}
    .cv-ghost-input{width:100%;min-height:var(--touch-min);border:0;padding:0;
      background:transparent;color:var(--text-primary);
      font-size:var(--text-input-min,16px);outline:none}
```

**3b.** In `_onConnectPointerUp`, replace the empty-space line from Task 8:

```js
    if (!moved) return;
    this._openGhost(c.source, world);
```

**3c.** Add the section after the connect gesture:

```js
  // ------------------------------------------------------------ ghost card

  /** The editor's session, read the same way focus-writer reads it: a note
   *  made here belongs to the user's current session exactly as one typed in
   *  the editor does. */
  _sessionId() {
    let sessionId = localStorage.getItem("agentic_session_id");
    if (!sessionId) {
      sessionId = `focus_${Date.now()}`;
      localStorage.setItem("agentic_session_id", sessionId);
    }
    return sessionId;
  }

  /**
   * A card that does not exist yet, at the point the connector was released.
   *
   * NOTHING is created here. The note is written from what the user types,
   * after they type it — see _commitGhost for why that ordering is not a
   * stylistic choice.
   */
  _openGhost(sourceId, world) {
    this._closeGhost();

    const el = document.createElement("div");
    el.className = "cv-card is-ghost";
    el.style.transform = `translate(${Math.round(world.x)}px, ${Math.round(world.y)}px)`;
    el.innerHTML = `<input class="cv-ghost-input" type="text" placeholder="Neue Notiz…"
      aria-label="Titel der neuen Notiz">`;

    // No data-id: _cardAtPoint checks state.cards, so a ghost is never a drop
    // target and never a card the picker or the save path can see.
    this.worldEl.appendChild(el);
    this._ghost = { el, source: sourceId, x: Math.round(world.x), y: Math.round(world.y), busy: false };
    this._ghostWork = Promise.resolve();

    const input = el.querySelector(".cv-ghost-input");
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        this._ghostWork = this._commitGhost();
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        this._closeGhost();
      }
      // Backspace must reach the input, not _onKeydown's edge delete. It does:
      // that handler ignores any key whose target is a text field.
    });
    input.addEventListener("blur", () => { this._ghostWork = this._commitGhost(); });
    input.focus();
  }

  /**
   * Turn the ghost into a real note, then connect it.
   *
   * THE ORDER IS THE POINT. POST /api/messages collapses byte-identical
   * content within one conversation and returns the EXISTING message_id
   * (routes/messages.py's importer idempotency guard). Creating the note first
   * with placeholder content would therefore hand the second ghost the first
   * ghost's id: one card where the user made two, joined by a self-edge.
   * Deriving the content from what was typed avoids that by construction.
   *
   * The guard can still fire on two genuinely identical titles, so the
   * duplicate answer is handled rather than assumed away: the ghost is
   * dropped and only the connection is drawn.
   */
  async _commitGhost() {
    const ghost = this._ghost;
    if (!ghost || ghost.busy) return;                 // Enter then blur is one commit
    const input = ghost.el.querySelector(".cv-ghost-input");
    const content = input.value.trim();
    if (!content) {
      this._closeGhost();
      return;
    }
    ghost.busy = true;

    let noteId = null;
    try {
      const res = await fetch(`${this.apiBase}/api/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: this._sessionId(), content, role: "user" }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      noteId = data.message_id || data.id;
    } catch {
      // The ghost stays, holding the text. Losing a sentence the user just
      // typed because the network blinked is the one outcome worth avoiding.
      toast.error("Notiz konnte nicht erstellt werden.");
      ghost.busy = false;
      return;
    }

    const { source, x, y } = ghost;
    this._closeGhost();
    if (!noteId) return;

    const added = await this._addNote(noteId, { x, y });
    if (!added && noteId === source) return;          // collapsed onto its own source
    if (!added) toast.info("Diese Notiz liegt bereits auf dem Board.");
    this._connectTo(source, noteId);
  }

  _closeGhost() {
    this._ghost?.el.remove();
    this._ghost = null;
  }
```

**3d.** In the constructor, next to `this._drag`:

```js
    this._connect = null;
    this._ghost = null;
    /** The in-flight ghost commit, so a test (and a later caller) can await
     *  the note creation a keystroke started. */
    this._ghostWork = Promise.resolve();
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/components/canvas-ghost-card.test.js src/components/canvas-connect-gesture.test.js`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/canvas-view.js frontend/src/components/canvas-ghost-card.test.js
git commit -m "feat(canvas): drag into empty space to make the next note

The ghost card holds the typed title and nothing is created until there is
text — POST /api/messages collapses identical content within a conversation
and returns the existing id, so a placeholder-first flow would give two ghosts
one card and a self-edge. A failed POST keeps the ghost and the text."
```

---

### Task 11: Documentation truth and the full verification gate

**Files:**
- Modify: `frontend/CLAUDE.md`
- Modify: `docs/superpowers/specs/2026-08-10-canvas-connections-design.md` (status line only)

**Interfaces:**
- Consumes: everything.
- Produces: a green suite and a documentation table that matches reachability.

`doc-truth.test.js` verifies `frontend/CLAUDE.md`'s module table against the reachability walk **in both directions** — a live module missing from the table fails, and so does a dead one listed. This task is not optional cleanup.

- [ ] **Step 1: Run the full frontend suite and see what the guards say**

```bash
cd frontend && npm run build && npm test
```

Expected failures at this point, and only these:
- `doc-truth.test.js` — `canvas-connections.js` is live but not in the table.
- possibly `bundle-budget.test.js` if the new module reached the boot path (it must not — it is imported only by `canvas-view.js` and `canvas-conversation.js`, both lazy).

Record any *other* failure and fix the code, not the guard. In particular:
- `touch-contract.test.js` sweeps JS-injected CSS. `stroke-width:18px` is below its 20–44px flag range and passes; a stroke width **between 20 and 44** would be flagged, so do not raise it.
- `viewport-contract.test.js` permits only `min-width: 640` and `min-width: 1024` **width** queries; `@media (hover: hover)` carries no width and is fine.
- `phone-compositing.test.js` rejects layout-property transitions — the handle transitions `opacity` only.
- `z-order-guard.test.js` rejects raw `z-index` — this feature adds none; edges sit behind cards by document order.

- [ ] **Step 2: Add the module table row**

In `frontend/CLAUDE.md`, under **Lazy surfaces**, after the `canvas-conversation.js` row:

```markdown
| `src/components/canvas-connections.js` | The relation vocabulary and all edge geometry — boundary clipping, parallel bowing, path building. Pure: no DOM, no fetch, no d3. Also owns `effectivelyIdentical`, the duplicate-drag policy that is *not* a storage rule. |
```

- [ ] **Step 3: Extend the Canvas boards section**

In `frontend/CLAUDE.md`, append to the "Canvas boards, and the decision that is deliberately still open" section:

```markdown
#### Connections

A connection means "these two notes are related **in this thinking context**".
It is a Canvas-local interpretation and **never** a knowledge-graph edge:
connections are stored inside the board's own `meta.canvas` document, so
deleting a board deletes its interpretations and touches neither the notes nor
`kb_edges`. `api/apps/canvas_connections.py` owns that boundary and documents
the promotion seam a future "Promote connection to knowledge" would use. No
promotion exists today.

**The model is a multigraph.** A connection's identity is its `id`; nothing on
either side dedupes by `{source, target}`, because the same two notes may
legitimately carry `supports` *and* `contrasts`, or two differently labelled
readings. The one duplicate check in the system is
`effectivelyIdentical` in `canvas-connections.js`, and it is *interaction*
policy: a plain re-drag between an already-plainly-connected pair selects the
existing edge instead of stacking an invisible copy, while a typed or labelled
edge never blocks a new one.

Endpoints are `message_id`s, which works because the board already enforces one
card per note (`state.cards` is keyed by note id, `_available()` filters, and
`_addNote` no-ops on a repeat). Duplicate cards or copy membership would need a
migration to a synthetic card id — recorded in
`api/apps/canvas_connections.py`, not left to be discovered.

Rendering is an SVG layer that is the **first child of `.cv-world`**: it
inherits the camera transform, so a pan or a zoom moves cards and edges
together with no recomputation, and cards paint over it by document order
rather than by a z-index. Parallel edges bow apart by an offset derived at
render time from the stored set alone — a lone edge is exactly straight, and
richer routing later needs no migration.

Gesture ownership, stated once: **the plane owns every press that is not on a
card; a card owns its own presses and decides drag-or-connect at the single
entry point in `_onCardPointerDown`; an edge only ever interprets a press that
turned out to be a tap.** Edges are deliberately *not* excluded from
`zoom.filter()` — pressing a line and dragging still pans, which is what keeps
panning alive on a board where lines cross most of the empty space. There is no
`stopPropagation()` anywhere in the connection code.

Dragging a connector into empty space paints a **ghost card**: no note exists
until the user types a title, because `POST /api/messages` collapses
byte-identical content within a conversation and returns the existing
`message_id` — a placeholder-first flow would give two ghosts one card and a
self-edge.
```

- [ ] **Step 4: Run everything**

```bash
cd frontend && npm run build && npm test
docker compose exec api python -m pytest tests/test_canvas_connections.py tests/test_canvas_membership.py tests/test_canvas_routes.py -v
```

Expected: green on both. Do not proceed while anything is red, and do not weaken a guard to get there.

- [ ] **Step 5: Manual validation against the spec's list**

Start the app (`docker-compose up -d`, then `cd frontend && npm run dev`) and walk §9 of the spec:

1. connect two notes
2. move either note — the edge follows and stays attached to the boundaries
3. save the Canvas
4. reopen it — the edge is restored with its type and label
5. change the relation type
6. add and edit a free label
7. delete an edge (sheet, and Delete key)
8. two edges between the same pair render bowed, not overlapping
9. a plain re-drag between an already-plainly-connected pair selects rather than duplicates
10. drag into empty space → new note, focused, connected
11. Escape on a ghost creates nothing
12. the existing single-search → add-note workflow still works
13. card dragging still works; the plane still pans and zooms
14. reload the page — the working board comes back with its edges

- [ ] **Step 6: Commit**

```bash
git add frontend/CLAUDE.md docs/superpowers/specs/2026-08-10-canvas-connections-design.md
git commit -m "docs(canvas): document the connection system

The module table row is required by doc-truth.test.js, which checks it against
reachability in both directions. The Canvas boards section now records the
three decisions a later reader would otherwise have to re-derive: the
multigraph model, the Canvas-local/KB boundary, and the one-sentence gesture
ownership rule."
```

---

## Self-Review

**Spec coverage.** §1 core interaction → Task 8. §2 edge semantics → Tasks 1, 4, 7. §3 free relation text → Task 9. §4 domain distinction → Tasks 1, 2, 3 (with the no-KB-write test) and Task 11's docs. §5 persistence → Tasks 2, 3, 5, 6, 7. §6 create from connection → Task 10. §7 visual design → Task 7. §8 interaction conflicts → Tasks 8, 9. §9 scope boundaries → nothing in this plan builds any of the excluded items. §10 architecture → the doc shape in Task 1, adapted to the existing `meta.canvas` rather than inventing new names. §11 validation → Task 11 steps 4–5.

**Known ordering constraint.** Task 8 introduces a window `keydown` listener for Escape that Task 9 replaces with `_onKeydown`. If the tasks are executed out of order, Task 9's step 3c must still remove the Task 8 listener — two listeners would each try to cancel the same gesture, which is harmless but is duplicated logic.

**Interface consistency.** `_addConnection` (Task 7) is the only writer of `state.connections`; `_connectTo` (Task 8) is the only caller that applies the duplicate policy; `_selectEdge` is introduced in Task 8 and extended in Task 9. Frontend connections use `source`/`target` everywhere; the `source_message_id` rename exists only inside `canvas-conversation.js` (Task 6) and on the Python side. `relationOf` is used at every read boundary so an unknown relation can never reach `RELATIONS[...]` undefined.
