"""
The canvas membership seam and its stored document.

These are the tests that keep the Copy-vs-Membership decision cheap. They
assert the *shape* of the boundary — that a document records which rule wrote
it, that an unknown rule is refused rather than reinterpreted, and that
reference membership touches no message — rather than asserting that reference
is the right answer. When copy semantics are enabled, the reference tests here
should keep passing unchanged; that is the point.
"""
import uuid

import pytest

from apps.canvas_membership import (
    CANVAS_DOC_VERSION,
    CANVAS_KIND,
    DEFAULT_MEMBERSHIP,
    CanvasCard,
    CopyMembership,
    ReferenceMembership,
    build_doc,
    get_membership,
    membership_names,
    read_doc,
)

pytestmark = pytest.mark.unit


class FakeConversation:
    """read_doc only ever reads .meta — no DB, no ORM."""

    def __init__(self, meta):
        self.meta = meta


def _card(x=10.0, y=20.0, z=0, message_id=None):
    return CanvasCard(message_id=str(message_id or uuid.uuid4()), x=x, y=y, z=z)


# ------------------------------------------------------------------- cards

def test_card_requires_a_uuid_message_id():
    with pytest.raises(ValueError):
        CanvasCard.from_dict({"message_id": "not-a-uuid", "x": 1, "y": 2})


def test_card_requires_numeric_coordinates():
    with pytest.raises(ValueError):
        CanvasCard.from_dict({"message_id": str(uuid.uuid4()), "x": "left", "y": 2})


def test_card_defaults_z_to_zero():
    card = CanvasCard.from_dict({"message_id": str(uuid.uuid4()), "x": 1, "y": 2})
    assert card.z == 0


# ---------------------------------------------------------------- document

def test_document_round_trips_camera_and_cards():
    cards = [_card(1, 2), _card(3, 4)]
    doc = build_doc(get_membership(None), {"x": 5, "y": 6, "k": 1.5}, cards)
    parsed = read_doc(FakeConversation(doc))

    assert parsed is not None
    assert parsed["camera"] == {"x": 5.0, "y": 6.0, "k": 1.5}
    assert [c.message_id for c in parsed["cards"]] == [c.message_id for c in cards]
    assert [(c.x, c.y) for c in parsed["cards"]] == [(1.0, 2.0), (3.0, 4.0)]


def test_document_round_trips_an_optional_work_id():
    work_id = "c0a8012e-7f04-4da4-9ad7-9cab885a7f16"
    doc = build_doc(get_membership(None), None, [], work_id=work_id)

    assert doc["canvas"]["work_id"] == work_id
    assert read_doc(FakeConversation(doc))["work_id"] == work_id


def test_version_one_document_without_work_id_reads_as_unbound():
    legacy = {
        "kind": CANVAS_KIND,
        "canvas": {
            "v": CANVAS_DOC_VERSION,
            "membership": "reference",
            "camera": None,
            "cards": [],
        },
    }

    parsed = read_doc(FakeConversation(legacy))

    assert parsed is not None
    assert parsed["work_id"] is None


@pytest.mark.parametrize("work_id", ["not-a-uuid", "", 42])
def test_document_refuses_a_non_uuid_work_id(work_id):
    with pytest.raises(ValueError):
        build_doc(get_membership(None), None, [], work_id=work_id)


def test_document_preserves_card_order_as_paint_order():
    cards = [_card(x=float(i)) for i in range(5)]
    parsed = read_doc(FakeConversation(build_doc(get_membership(None), None, cards)))
    assert [c.x for c in parsed["cards"]] == [0.0, 1.0, 2.0, 3.0, 4.0]


def test_document_records_which_rule_wrote_it():
    doc = build_doc(ReferenceMembership(), None, [])
    assert doc["kind"] == CANVAS_KIND
    assert doc["canvas"]["membership"] == "reference"
    assert doc["canvas"]["v"] == CANVAS_DOC_VERSION


@pytest.mark.parametrize("meta", [
    None,
    {},
    {"kind": "not-a-canvas"},
    {"kind": CANVAS_KIND},                                   # no document
    {"kind": CANVAS_KIND, "canvas": {"v": 999}},             # future version
    {"kind": CANVAS_KIND, "canvas": {"v": CANVAS_DOC_VERSION, "membership": "telepathy"}},
])
def test_unreadable_documents_are_no_canvas_at_all(meta):
    """Never half-read. A document we cannot vouch for must not become an
    empty board that the next save then overwrites."""
    assert read_doc(FakeConversation(meta)) is None


def test_a_single_corrupt_card_does_not_take_the_board_with_it():
    doc = build_doc(get_membership(None), None, [_card(1, 2)])
    doc["canvas"]["cards"].append({"message_id": "garbage", "x": 0, "y": 0})
    parsed = read_doc(FakeConversation(doc))
    assert len(parsed["cards"]) == 1


def test_a_corrupt_camera_degrades_to_no_camera_not_to_no_canvas():
    doc = build_doc(get_membership(None), None, [_card()])
    doc["canvas"]["camera"] = {"x": 1, "y": 2}          # no k
    parsed = read_doc(FakeConversation(doc))
    assert parsed is not None and parsed["camera"] is None
    assert len(parsed["cards"]) == 1


# -------------------------------------------------------------- strategies

def test_reference_is_the_default_and_copy_is_known_but_off():
    assert DEFAULT_MEMBERSHIP == "reference"
    assert membership_names() == ["copy", "reference"]
    assert isinstance(get_membership(None), ReferenceMembership)
    assert isinstance(get_membership("copy"), CopyMembership)


def test_an_unknown_membership_is_refused_not_defaulted():
    with pytest.raises(ValueError):
        get_membership("borrow")


def test_reference_attach_creates_nothing_and_rewrites_no_id():
    cards = [_card(), _card()]
    # db is None on purpose: if reference membership ever touches the session,
    # this raises AttributeError and the test tells you exactly that.
    out = ReferenceMembership().attach(None, None, cards)
    assert [c.message_id for c in out] == [c.message_id for c in cards]


def test_reference_detach_never_deletes_the_note():
    assert ReferenceMembership().detach(None, None, [str(uuid.uuid4())]) is None


def test_copy_membership_refuses_loudly_rather_than_silently_referencing():
    """The failure mode this prevents: a client asks for copy semantics, the
    server quietly stores references, and the user believes they have a
    snapshot they do not have."""
    with pytest.raises(NotImplementedError):
        CopyMembership().attach(None, None, [_card()])
    with pytest.raises(NotImplementedError):
        CopyMembership().detach(None, None, [str(uuid.uuid4())])


class TestConnectionsInTheDocument:
    """Connections ride in the same document as the arrangement, under the
    SAME version. Bumping CANVAS_DOC_VERSION would make read_doc reject every
    board that exists today — the field is optional in both directions
    instead, exactly as canvas-store.js's `canvas` field already is."""

    def _cards(self, *ids):
        return [CanvasCard(message_id=i, x=0, y=0, z=n) for n, i in enumerate(ids)]

    def _conn(self, source, target, **over):
        from apps.canvas_connections import parse_connections
        raw = {"id": str(uuid.uuid4()), "source_message_id": source,
               "target_message_id": target, "relation": "relates", "label": ""}
        raw.update(over)
        return parse_connections([raw])[0]

    def test_build_doc_still_accepts_three_arguments(self):
        # Every existing caller predates connections and must keep working.
        a = str(uuid.uuid4())
        doc = build_doc(ReferenceMembership(), None, self._cards(a))
        assert doc["canvas"]["connections"] == []

    def test_version_is_unchanged(self):
        assert CANVAS_DOC_VERSION == 1

    def test_connections_round_trip_through_the_document(self):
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
        a, b, gone = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        doc = build_doc(
            ReferenceMembership(), None, self._cards(a, b),
            [self._conn(a, b), self._conn(a, gone)],
        )
        assert len(doc["canvas"]["connections"]) == 1

    def test_read_doc_prunes_defensively_too(self):
        # A document written by an older build could carry a dangling edge.
        # The view must never see one.
        a, b, gone = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

        class _Conv:
            meta = {
                "kind": CANVAS_KIND,
                "canvas": {
                    "v": CANVAS_DOC_VERSION, "membership": "reference", "camera": None,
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
        a = str(uuid.uuid4())

        class _Conv:
            meta = {
                "kind": CANVAS_KIND,
                "canvas": {"v": CANVAS_DOC_VERSION, "membership": "reference",
                           "camera": None,
                           "cards": [{"message_id": a, "x": 0, "y": 0, "z": 0}]},
            }

        assert read_doc(_Conv())["connections"] == []
