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
