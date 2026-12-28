import threading
import time
import uuid
from datetime import datetime, timedelta

import pytest


@pytest.fixture
def interpret(client):
    created = []

    def record(statement, evidence=(), expect=201, **fields):
        response = client.post("/api/interpretations", json={
            "statement": statement,
            "kind": "interpretation",
            "evidence": [
                {"message_id": note["message_id"], "stance": stance} for note, stance in evidence
            ],
            **fields,
        })
        assert response.status_code == expect, response.text
        body = response.json()
        if response.status_code == 201:
            created.append(body["id"])
        return body

    record.created = created
    yield record

    from models import Interpretation, SessionLocal

    db = SessionLocal()
    try:
        db.query(Interpretation).filter(Interpretation.id.in_(created)).delete(
            synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


def _view(client, interpretation, **params):
    response = client.get(f"/api/interpretations/{interpretation['id']}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _pin(view, note, where="evidence"):
    return next(e for e in view[where] if e["message_id"] == note["message_id"])


def _search(client, notes, token, **params):
    response = client.get(
        "/api/analytics/search",
        params={"query": token, "semantic": "false", "session_id": notes.session_id, **params},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _review(client, view, note, verdict):
    pin = _pin(view, note)
    response = client.post(
        f"/api/interpretations/{view['id']}/evidence/{pin['id']}/review",
        json={"verdict": verdict, "revision_id": pin["current_revision_id"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


S1_R1 = "Messprotokoll: Pumpe P1 fördert 40 l/min."
S1_R2 = "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min."
S2 = "Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min."
S3 = "Der Kühlkreislauf braucht mindestens 30 l/min."


def test_a_correction_leaves_the_old_version_as_the_recorded_basis(client, notes, interpret):
    token = f"pumpe{uuid.uuid4().hex[:10]}"
    s1 = notes.create(f"{S1_R1} {token}")
    i1 = interpret("P1 reicht für den Kühlkreislauf", [(s1, "supports")])

    assert i1["status"] == "supported"
    assert _pin(i1, s1)["pinned_revision_id"] == s1["revision_id"]

    r2 = notes.correct(s1, f"{S1_R2} {token}")

    after = _view(client, i1)
    pin = _pin(after, s1)
    assert after["status"] == "needs_review"
    assert pin["state"] == "changed_since"
    assert pin["pinned_revision_id"] == s1["revision_id"]
    assert "40 l/min" in pin["pinned_excerpt"]
    assert pin["current_revision_id"] == r2
    assert "25 l/min" in pin["current_excerpt"]

    answer = _search(client, notes, token)
    hit = next(r for r in answer["results"] if r["message_id"] == s1["message_id"])
    assert hit["revision_id"] == r2
    assert hit["role"] == "user"
    cited = next(i for i in answer["interpretations"] if i["id"] == i1["id"])
    assert cited["status"] == "needs_review"
    assert _pin(cited, s1)["pinned_revision_id"] == s1["revision_id"]


def test_remaining_support_decides_once_the_changed_source_is_reviewed(client, notes, interpret):
    s1, s2, s3 = notes.create(S1_R1), notes.create(S2), notes.create(S3)
    i1 = interpret("P1 reicht für den Kühlkreislauf",
                   [(s1, "supports"), (s2, "supports"), (s3, "supports")])
    control = interpret("Der Kühlkreislauf braucht mindestens 30 l/min", [(s3, "supports")])

    notes.correct(s1, S1_R2)

    pending = _view(client, i1)
    assert pending["status"] == "needs_review"
    assert pending["support"]["documents"] == 2
    assert pending["support"]["independent"] == 2

    reviewed = _review(client, pending, s1, "no_longer_supports")

    assert reviewed["status"] == "supported"
    assert reviewed["statement"] == "P1 reicht für den Kühlkreislauf"
    assert {e["message_id"] for e in reviewed["evidence"]} == {s2["message_id"], s3["message_id"]}
    retired = _pin(reviewed, s1, where="retired")
    assert retired["retire_reason"] == "no_longer_supports"
    assert retired["pinned_revision_id"] == s1["revision_id"]

    untouched = _view(client, control)
    assert untouched["status"] == "supported"
    assert _pin(untouched, s3)["state"] == "current"


def test_a_source_confirmed_on_review_is_pinned_at_its_new_version(client, notes, interpret):
    s1 = notes.create(S1_R1)
    i1 = interpret("Für P1 liegt ein Messprotokoll vor", [(s1, "supports")])
    r2 = notes.correct(s1, S1_R2)

    reviewed = _review(client, _view(client, i1), s1, "still_supports")

    assert reviewed["status"] == "supported"
    assert _pin(reviewed, s1)["pinned_revision_id"] == r2
    earlier = _pin(reviewed, s1, where="retired")
    assert earlier["pinned_revision_id"] == s1["revision_id"]
    assert earlier["retire_reason"] == "repinned"


def test_an_assistant_proposal_does_not_replace_a_user_decision(client, notes, interpret):
    d1 = notes.create("Entscheidung: Wir bestellen bei Lieferant A.")
    p1 = notes.create("Vorschlag: Lieferant B wäre günstiger.", role="assistant")
    decision = interpret("Bestellung bei Lieferant A", [(d1, "supports")], kind="decision")
    proposal = interpret("Bestellung bei Lieferant B", [(p1, "supports")],
                         kind="proposal", author="assistant")

    interpret("Bestellung bei Lieferant B", [(p1, "supports")], expect=400,
              kind="proposal", author="assistant", replaces_id=decision["id"])
    interpret("Bestellung bei Lieferant B", [(p1, "supports")], expect=400,
              kind="decision", author="assistant")

    assert _view(client, decision)["current_decision"] is True
    seen = _view(client, proposal)
    assert seen["current_decision"] is False
    assert (seen["kind"], seen["author"]) == ("proposal", "assistant")
    assert _pin(seen, p1)["role"] == "assistant"


def test_a_later_user_decision_replaces_the_earlier_one_without_erasing_it(
    client, notes, interpret
):
    d1 = notes.create("Entscheidung: Wir bestellen bei Lieferant A.")
    d2 = notes.create("Entscheidung geändert: Wir bestellen bei Lieferant B.")
    first = interpret("Bestellung bei Lieferant A", [(d1, "supports")], kind="decision")
    second = interpret("Bestellung bei Lieferant B", [(d2, "supports")],
                       kind="decision", replaces_id=first["id"])

    assert _view(client, second)["current_decision"] is True
    replaced = _view(client, first)
    assert replaced["current_decision"] is False
    assert replaced["replaced_by_id"] == second["id"]
    assert _pin(replaced, d1)["state"] == "current"


def test_copies_of_one_origin_count_as_one_independent_support(client, notes, interpret):
    o1 = notes.create("Studie Meyer 2024: Ausfallrate der Baureihe liegt bei 12 %.")
    copies = [
        notes.create(f"Kopie {n}: Ausfallrate der Baureihe liegt bei 12 %.",
                     meta={"copy_of": o1["message_id"]})
        for n in (1, 2, 3)
    ]
    i3 = interpret("Ausfallrate 12 %", [(note, "supports") for note in [o1, *copies]])

    assert i3["support"]["documents"] == 4
    assert i3["support"]["independent"] == 1
    assert i3["support"]["groups"] == [{
        "origin_message_id": o1["message_id"],
        "message_ids": sorted(note["message_id"] for note in [o1, *copies]),
    }]


def test_similar_notes_without_a_provenance_link_count_separately(client, notes, interpret):
    a = notes.create("Bericht A: Ausfallrate der Baureihe liegt bei 12 %.")
    b = notes.create("Bericht B: Ausfallrate der Baureihe liegt bei 12 %.")

    view = interpret("Ausfallrate 12 %", [(a, "supports"), (b, "supports")])

    assert view["support"]["independent"] == 2


def test_a_copy_must_name_an_existing_note(client, notes):
    response = client.post(
        "/api/messages",
        json={"session_id": notes.session_id, "content": "Kopie ohne Ursprung",
              "meta": {"copy_of": str(uuid.uuid4())}},
        params={"auto_embed": "false"},
    )
    assert response.status_code == 400


def test_a_historical_question_uses_the_versions_of_that_time(client, notes, interpret):
    token = f"pumpe{uuid.uuid4().hex[:10]}"
    s1 = notes.create(f"{S1_R1} {token}")
    i1 = interpret("P1 reicht für den Kühlkreislauf", [(s1, "supports")])
    r2 = notes.correct(s1, f"{S1_R2} {token}")

    history = client.get(f"/api/messages/{s1['message_id']}/revisions").json()["revisions"]
    corrected_at = next(r["created_at"] for r in history if r["id"] == r2)
    before = (datetime.fromisoformat(corrected_at) - timedelta(microseconds=1)).isoformat()

    then = _view(client, i1, as_of=before)
    assert then["status"] == "supported"
    assert _pin(then, s1)["state"] == "current"
    assert _pin(then, s1)["current_revision_id"] == s1["revision_id"]

    now = _view(client, i1)
    assert now["status"] == "needs_review"
    assert _pin(now, s1)["current_revision_id"] == r2

    past_answer = _search(client, notes, token, as_of=before)
    hit = next(r for r in past_answer["results"] if r["message_id"] == s1["message_id"])
    assert hit["revision_id"] == s1["revision_id"]
    assert "40 l/min" in hit["content"]
    assert next(i for i in past_answer["interpretations"] if i["id"] == i1["id"])["status"] == "supported"


def test_an_unknown_source_time_stays_unknown(client, notes, interpret):
    written = notes.create("In der App geschriebene Notiz zur Halle.")
    imported = notes.create("Importierte Notiz ohne Datum zur Halle.", message_type="bulk_import")

    view = interpret("Zur Halle gibt es zwei Notizen",
                     [(written, "supports"), (imported, "supports")])

    assert _pin(view, written)["stated_at_basis"] == "authored"
    assert _pin(view, written)["stated_at"] is not None
    assert _pin(view, imported)["stated_at_basis"] == "unknown"
    assert _pin(view, imported)["stated_at"] is None


def test_a_canvas_connection_reaches_the_kb_only_by_explicit_promotion(client, notes, interpret):
    token = f"pumpe{uuid.uuid4().hex[:10]}"
    s1, s3 = notes.create(f"{S1_R1} {token}"), notes.create(f"{S3} {token}")
    connection_id = str(uuid.uuid4())
    board = client.post("/api/canvas", json={
        "title": "Kühlkreislauf",
        "cards": [
            {"message_id": s1["message_id"], "x": 0, "y": 0, "z": 0},
            {"message_id": s3["message_id"], "x": 300, "y": 0, "z": 1},
        ],
        "connections": [{
            "id": connection_id,
            "source_message_id": s1["message_id"],
            "target_message_id": s3["message_id"],
            "relation": "supports",
            "label": "Messwert deckt den Bedarf",
        }],
    }).json()
    promote = f"/api/canvas/{board['canvas_id']}/connections/{connection_id}/promote"

    try:
        assert _search(client, notes, token)["interpretations"] == []

        first = client.post(promote, json={})
        assert first.status_code == 201, first.text
        promoted = first.json()
        interpret.created.append(promoted["id"])
        assert promoted["statement"] == "Messwert deckt den Bedarf"
        assert promoted["promoted_from"]["canvas_id"] == board["canvas_id"]
        assert promoted["promoted_from"]["connection_id"] == connection_id
        assert {e["message_id"] for e in promoted["evidence"]} == {s1["message_id"], s3["message_id"]}

        again = client.post(promote, json={})
        assert again.status_code == 200
        assert again.json()["id"] == promoted["id"]

        listed = _search(client, notes, token)["interpretations"]
        assert [i["id"] for i in listed] == [promoted["id"]]
        assert listed[0]["promoted_from"]["canvas_id"] == board["canvas_id"]
    finally:
        client.delete(f"/api/canvas/{board['canvas_id']}")


def test_a_statement_without_evidence_says_so(client, interpret):
    i6 = interpret("Die Halle hat ein Flachdach")

    assert i6["status"] == "no_evidence"
    assert i6["evidence"] == []
    assert i6["support"]["documents"] == 0


def test_contradicting_sources_are_both_cited_and_not_resolved(client, notes, interpret):
    x1 = notes.create("Die Halle ist seit 2019 in Betrieb.")
    x2 = notes.create("Die Halle ging erst 2021 in Betrieb.")

    i5 = interpret("Die Halle ist seit 2019 in Betrieb", [(x1, "supports"), (x2, "contradicts")])

    assert i5["status"] == "contradictory"
    assert _pin(i5, x1)["stance"] == "supports"
    assert _pin(i5, x2)["stance"] == "contradicts"
    assert "2019" in _pin(i5, x1)["pinned_excerpt"]
    assert "2021" in _pin(i5, x2)["pinned_excerpt"]


def test_a_deleted_source_is_reported_as_missing(client, notes, interpret):
    x1 = notes.create("Die Halle ist seit 2019 in Betrieb.")
    i5 = interpret("Die Halle ist seit 2019 in Betrieb", [(x1, "supports")])

    notes.delete(x1)

    after = _view(client, i5)
    assert after["status"] == "needs_review"
    assert _pin(after, x1)["state"] == "source_deleted"
    assert _pin(after, x1)["pinned_excerpt"] is None
    assert after["support"]["documents"] == 0


def test_the_database_refuses_to_repoint_an_evidence_row(client, notes, interpret):
    from models import SessionLocal
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    s1 = notes.create(S1_R1)
    i1 = interpret("P1 reicht für den Kühlkreislauf", [(s1, "supports")])
    r2 = notes.correct(s1, S1_R2)

    db = SessionLocal()
    try:
        with pytest.raises(DBAPIError):
            db.execute(
                text("UPDATE interpretation_evidence SET revision_id = :r2 WHERE id = :id"),
                {"r2": r2, "id": _pin(i1, s1)["id"]},
            )
    finally:
        db.rollback()
        db.close()

    assert _pin(_view(client, i1), s1)["pinned_revision_id"] == s1["revision_id"]


def test_a_copy_link_in_another_uuid_spelling_still_counts_once(client, notes, interpret):
    o1 = notes.create("Studie Meyer 2024: Ausfallrate der Baureihe liegt bei 12 %.")
    upper = notes.create("Kopie A: Ausfallrate der Baureihe liegt bei 12 %.",
                         meta={"copy_of": o1["message_id"].upper()})
    urn = notes.create("Kopie B: Ausfallrate der Baureihe liegt bei 12 %.",
                       meta={"copy_of": f"urn:uuid:{o1['message_id']}"})

    view = interpret("Ausfallrate 12 %", [(note, "supports") for note in (o1, upper, urn)])

    assert view["support"]["independent"] == 1
    assert view["support"]["groups"][0]["origin_message_id"] == o1["message_id"]


def test_the_moment_of_recording_already_shows_the_evidence(client, notes, interpret):
    x1 = notes.create("Die Halle ist seit 2019 in Betrieb.")
    i1 = interpret("Die Halle ist seit 2019 in Betrieb", [(x1, "supports")])

    assert _view(client, i1, as_of=i1["created_at"])["status"] == "supported"


def test_a_decision_is_replaced_only_once(client, interpret):
    first = interpret("Bestellung bei Lieferant A", kind="decision")
    second = interpret("Bestellung bei Lieferant B", kind="decision", replaces_id=first["id"])

    refused = interpret("Bestellung bei Lieferant C", expect=409,
                        kind="decision", replaces_id=first["id"])

    assert refused["detail"] == {"code": "already_replaced", "replaced_by_id": second["id"]}
    third = interpret("Bestellung bei Lieferant C", kind="decision", replaces_id=second["id"])
    assert _view(client, second)["current_decision"] is False
    assert _view(client, third)["current_decision"] is True


def test_confirming_a_source_names_the_version_that_was_reviewed(client, notes, interpret):
    s1 = notes.create(S1_R1)
    i1 = interpret("Für P1 liegt ein Messprotokoll vor", [(s1, "supports")])
    r2 = notes.correct(s1, S1_R2)
    seen = _pin(_view(client, i1), s1)
    r3 = notes.correct({**s1, "revision_id": r2}, "Messprotokoll (zweite Korrektur): Pumpe P1 fördert 20 l/min.")
    review = f"/api/interpretations/{i1['id']}/evidence/{seen['id']}/review"

    unnamed = client.post(review, json={"verdict": "still_supports"})
    outdated = client.post(review, json={"verdict": "still_supports", "revision_id": r2})

    assert unnamed.status_code == 400
    assert outdated.status_code == 409
    assert outdated.json()["detail"] == {"code": "revision_moved", "current_revision_id": r3}
    assert _view(client, i1)["status"] == "needs_review"


def test_a_long_chain_of_copies_still_counts_once(client, notes, interpret):
    chain = [notes.create("Glied 0: Ausfallrate der Baureihe liegt bei 12 %.")]
    for n in range(1, 11):
        chain.append(notes.create(
            f"Glied {n}: Ausfallrate der Baureihe liegt bei 12 %.",
            meta={"copy_of": chain[-1]["message_id"]},
        ))

    view = interpret("Ausfallrate 12 %", [(chain[0], "supports"), (chain[-1], "supports")])

    assert view["support"]["independent"] == 1


def test_a_review_and_a_delete_of_the_same_note_do_not_deadlock(client, notes, interpret):
    from fastapi.testclient import TestClient
    from main import app
    from models import engine
    from sqlalchemy import event

    s1 = notes.create(S1_R1)
    i1 = interpret("Für P1 liegt ein Messprotokoll vor", [(s1, "supports")])
    pin = _pin(i1, s1)
    review_holds_the_note = threading.Event()

    def pause_once_the_review_holds_the_note(conn, cursor, statement, parameters, context, executemany):
        if "FOR NO KEY UPDATE" in statement and not review_holds_the_note.is_set():
            review_holds_the_note.set()
            time.sleep(1)

    outcome = {}

    def review():
        outcome["review"] = TestClient(app).post(
            f"/api/interpretations/{i1['id']}/evidence/{pin['id']}/review",
            json={"verdict": "still_supports", "revision_id": pin["current_revision_id"]},
        ).status_code

    def delete():
        review_holds_the_note.wait(10)
        outcome["delete"] = TestClient(app).delete(
            f"/api/messages/{s1['message_id']}", params={"force": "true"}
        ).status_code

    event.listen(engine, "after_cursor_execute", pause_once_the_review_holds_the_note)
    try:
        calls = [threading.Thread(target=review), threading.Thread(target=delete)]
        for call in calls:
            call.start()
        for call in calls:
            call.join(60)
    finally:
        event.remove(engine, "after_cursor_execute", pause_once_the_review_holds_the_note)

    assert review_holds_the_note.is_set()
    assert outcome == {"review": 200, "delete": 200}
