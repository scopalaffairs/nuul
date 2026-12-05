"""Title derivation from source events: candidates, ranking and the replace rules. Pure, no database."""
import copy
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts.nuul_sync.enrich import (TITLE_RANK, best_candidate, clean_title,
                                      resolve_title, title_candidates)

API_DIR = Path(__file__).resolve().parents[2]


def ai(text):
    return {"type": "ai-title", "aiTitle": text, "sessionId": "sess-1"}


def agent(text):
    return {"type": "agent-name", "agentName": text}


def custom(text):
    return {"type": "custom-title", "customTitle": text}


def user_text(text, **extra):
    return {"type": "user", "message": {"role": "user", "content": text}, **extra}


def assistant_text(text, **extra):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}, **extra}


def sources(candidates):
    return [c["source"] for c in candidates]


def by_source(candidates, source):
    return [c for c in candidates if c["source"] == source]


def cand(source, text, recency=0.0):
    return {"source": source, "text": text, "rank": TITLE_RANK[source], "recency": recency}


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc).timestamp()


def test_title_rank_constant():
    assert TITLE_RANK == {"custom-title": 5, "agent-name": 4, "ai-title": 3, "first-human": 2, "fallback": 1}


def test_lazy_ingest_import_keeps_enrich_importable_first():
    # ingest imports enrich at module level (Task 3), so enrich must not import ingest at module level.
    code = ("import sys\n"
            "from scripts.nuul_sync.enrich import title_candidates\n"
            "assert 'scripts.nuul_sync.ingest' not in sys.modules\n"
            "env = {'provider': 'claude_code', 'source_id': 's', 'title': '/x/house',\n"
            "       'created_at': '2026-10-12T09:00:00Z', 'messages': [], 'raw': []}\n"
            "assert title_candidates(env)[-1]['text'] == 'house · 2026-10-12'\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=API_DIR, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# --- clean_title -----------------------------------------------------------------------------

def test_first_human_turn_cleaned():
    assert clean_title('<pasted_content id="1">x</pasted_content> Bitte prüfe die Startseite. Und mehr.') == "Bitte prüfe die Startseite."
    assert clean_title("[Image: x.png] Was ist das?") == "Was ist das?"
    assert len(clean_title("a" * 200)) <= 80 and clean_title("a" * 200).endswith("…")


def test_clean_title_strips_markup_and_collapses_whitespace():
    assert clean_title("<b>Hallo</b>   Welt\n\nund\tmehr") == "Hallo Welt und mehr"
    assert clean_title("# Plan fürs Frontend") == "Plan fürs Frontend"
    assert clean_title("[Image #1] [Image: a.png] Was?") == "Was?"
    assert clean_title("[Attachment: image] Was?") == "Was?"
    assert clean_title("**Fix** `foo()` Bug") == "Fix foo() Bug"
    # an unterminated paste wrapper swallows the rest: nothing usable remains
    assert clean_title("<pasted_content>unfinished paste, no end") == ""


def test_clean_title_sentence_split_keeps_abbreviations_and_decimals():
    assert clean_title("Version 2.5 testen. Danach deployen") == "Version 2.5 testen."
    assert clean_title("Das ist z.B. ein Test und mehr") == "Das ist z.B. ein Test und mehr"
    assert clean_title("Warum geht das nicht? Bitte prüfen") == "Warum geht das nicht?"


@pytest.mark.parametrize("text, expected", [
    # enumerators are not sentence ends; with no real break left, the whole cleaned text is the title
    ("1. Fix the login bug\n2. Add tests", "1. Fix the login bug 2. Add tests"),
    ("1. Erst das\n2. Dann das\n3. Zum Schluss dies", "1. Erst das 2. Dann das 3. Zum Schluss dies"),
    ("Schritt 1. Fix it. Dann testen", "Schritt 1. Fix it."),
    # initials, dotted abbreviations and titles followed by a capitalised word
    ("Das ist z. B. ein Test", "Das ist z. B. ein Test"),
    ("Das ist z.B. ein Test", "Das ist z.B. ein Test"),
    ("Das ist z.B. Wasser und mehr", "Das ist z.B. Wasser und mehr"),
    ("Dr. Müller hat gefragt wegen der Rechnung", "Dr. Müller hat gefragt wegen der Rechnung"),
    ("Bitte prüfe Nr. 5 der Liste", "Bitte prüfe Nr. 5 der Liste"),
    ("Siehe bzw. Anhang 3 und ca. 5 Seiten", "Siehe bzw. Anhang 3 und ca. 5 Seiten"),
    ("Mr. Smith asked. Then more", "Mr. Smith asked."),
    ("Dr. Müller hat gefragt. Danach mehr", "Dr. Müller hat gefragt."),
    ("e.g. Foo and bar", "e.g. Foo and bar"),
    # real short sentences still cut, and the brief's example
    ("Hi. Wie geht es?", "Hi."),
    ("Ok. Mach das bitte", "Ok."),
    ("Bitte prüfe die Startseite. Und mehr.", "Bitte prüfe die Startseite."),
])
def test_clean_title_cuts_at_a_real_sentence_end_only(text, expected):
    assert clean_title(text) == expected


def test_clean_title_without_an_acceptable_break_still_truncates_to_the_limit():
    out = clean_title("1. " + "a" * 100 + "\n2. Add tests")
    assert len(out) == 80 and out.startswith("1. aaa") and out.endswith("…")


def test_clean_title_limit_is_total_length_including_ellipsis():
    out = clean_title("wort " * 100, limit=20)
    assert len(out) <= 20 and out.endswith("…")
    assert clean_title("kurz", limit=20) == "kurz"
    assert clean_title("x" * 80) == "x" * 80          # exactly the limit is not truncated
    assert len(clean_title("x" * 81)) == 80


@pytest.mark.parametrize("junk", [None, 7, ["a"], {"a": 1}, "", "   ", "\n\t", "\x00\x01"])
def test_clean_title_degenerate_input_is_empty_string(junk):
    assert clean_title(junk) == ""


def test_clean_title_removes_nul_and_lone_surrogates():
    # Postgres text cannot hold NUL; a lone surrogate cannot be encoded to UTF-8.
    out = clean_title("a\x00b\ud800c")
    assert out == "a bc"
    out.encode("utf-8")


# --- title_candidates ------------------------------------------------------------------------

def test_precedence_custom_over_agent_over_ai(make_envelope):
    env = make_envelope("claude_code", [ai("A"), agent("B"), custom("C"), user_text("hi")])
    assert best_candidate(title_candidates(env))["text"] == "C"


def test_precedence_agent_over_ai_and_ai_over_first_human(make_envelope):
    env = make_envelope("claude_code", [ai("A"), agent("B"), user_text("hi")])
    assert best_candidate(title_candidates(env))["text"] == "B"
    env = make_envelope("claude_code", [ai("A"), user_text("hi")])
    assert best_candidate(title_candidates(env))["text"] == "A"
    env = make_envelope("claude_code", [user_text("hi")])
    best = best_candidate(title_candidates(env))
    assert (best["source"], best["text"]) == ("first-human", "hi")


def test_candidates_shape_one_per_source_always_with_fallback(make_envelope):
    env = make_envelope("claude_code", [custom("C1"), custom("C2"), agent("B"), ai("A"), user_text("hi")])
    cands = title_candidates(env)
    assert sorted(sources(cands)) == sorted(TITLE_RANK)         # exactly one per source
    for c in cands:
        assert set(c) == {"source", "text", "rank", "recency"}
        assert c["rank"] == TITLE_RANK[c["source"]]
        assert isinstance(c["recency"], float)
    assert "fallback" in sources(title_candidates(make_envelope("claude_code", [])))


def test_latest_ai_title_in_file_wins(make_envelope):
    env = make_envelope("claude_code", [ai("A"), user_text("hi"), ai("B")])
    cands = title_candidates(env)
    assert [c["text"] for c in by_source(cands, "ai-title")] == ["B"]
    assert best_candidate(cands)["text"] == "B"


def test_latest_custom_title_in_file_wins(make_envelope):
    env = make_envelope("claude_code", [custom("old"), user_text("hi"), custom("new")])
    assert [c["text"] for c in by_source(title_candidates(env), "custom-title")] == ["new"]


def test_first_human_turn_is_the_first_real_human_turn(make_envelope):
    env = make_envelope("claude_code", [
        user_text("<system-reminder>harness</system-reminder>"),              # system, not human
        user_text([{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]),
        assistant_text("Ich bin zuerst."),
        user_text('[Image: a.png]'),                                           # human but nothing usable left
        user_text("Bitte prüfe die Startseite. Und mehr."),
        user_text("Zweite Frage"),
    ])
    assert [c["text"] for c in by_source(title_candidates(env), "first-human")] == ["Bitte prüfe die Startseite."]


def test_first_human_title_survives_numbered_lists_and_abbreviations(make_envelope):
    for prompt, expected in [("1. Fix the login bug\n2. Add tests", "1. Fix the login bug 2. Add tests"),
                             ("Dr. Müller hat gefragt wegen der Rechnung", "Dr. Müller hat gefragt wegen der Rechnung")]:
        env = make_envelope("claude_code", [user_text(prompt)])
        assert by_source(title_candidates(env), "first-human")[0]["text"] == expected


def test_first_human_absent_when_no_human_text(make_envelope):
    env = make_envelope("claude_code", [assistant_text("hallo"), user_text("[Image: a.png]")])
    assert by_source(title_candidates(env), "first-human") == []


COMPACTION = "This session is being continued from a previous conversation that ran out of context. Summary: ..."


def test_first_human_skips_compaction_summary_and_meta_turns(make_envelope):
    # R11: harness text relayed as a user turn is not what the person asked
    env = make_envelope("claude_code", [
        user_text(COMPACTION, isCompactSummary=True),
        user_text("Caveat: the messages below were generated by the user while running local commands.", isMeta=True),
        user_text("Echte Frage zur Startseite"),
    ])
    assert [c["text"] for c in by_source(title_candidates(env), "first-human")] == ["Echte Frage zur Startseite"]


def test_first_human_skips_the_compaction_text_even_without_flags(make_envelope):
    env = make_envelope("claude_code", [user_text(COMPACTION), user_text("  " + COMPACTION),
                                        user_text([{"type": "text", "text": COMPACTION}]),
                                        user_text("Echte Frage")])
    assert [c["text"] for c in by_source(title_candidates(env), "first-human")] == ["Echte Frage"]


def test_first_human_ignores_falsy_meta_flags(make_envelope):
    env = make_envelope("claude_code", [user_text("Normale Frage", isMeta=False, isCompactSummary=False)])
    assert by_source(title_candidates(env), "first-human")[0]["text"] == "Normale Frage"


def test_session_with_only_compaction_and_meta_turns_falls_through_to_the_fallback(make_envelope):
    env = make_envelope("claude_code", [
        user_text(COMPACTION, isCompactSummary=True, cwd="/Users/m/projects/house", timestamp="2026-10-12T09:00:00Z"),
        user_text("Meta note", isMeta=True),
        assistant_text("Verstanden."),
    ])
    cands = title_candidates(env)
    assert sources(cands) == ["fallback"]
    assert best_candidate(cands)["text"] == "house · 2026-10-12"


def test_degenerate_title_events(make_envelope):
    # Review Focus 2: empty, blank, multi-line, 5000 chars, NUL, wrong type: ignored or one line <= 80.
    ignored = ["", "   ", "\n\t \n", "\x00", None, 123, ["x"], {"a": 1}]
    for junk in ignored:
        env = make_envelope("claude_code", [ai(junk), custom(junk), agent(junk), user_text("hello there")])
        cands = title_candidates(env)
        assert sources(cands) == ["first-human", "fallback"], junk
        assert all(isinstance(c["text"], str) and c["text"] for c in cands)

    cases = {"line1\nline2": "line1 line2", "x" * 5000: "x" * 79 + "…",
             "  Padded\ttitle  ": "Padded title", "a\x00b": "a b", "<i>Tag</i> title": "Tag title"}
    for raw, expected in cases.items():
        env = make_envelope("claude_code", [custom(raw), user_text("hello there")])
        best = best_candidate(title_candidates(env))
        assert (best["source"], best["text"]) == ("custom-title", expected)
        assert "\n" not in best["text"] and 0 < len(best["text"]) <= 80


def test_unusable_latest_title_event_keeps_the_earlier_usable_one(make_envelope):
    env = make_envelope("claude_code", [ai("Good"), ai(""), ai("   ")])
    assert [c["text"] for c in by_source(title_candidates(env), "ai-title")] == ["Good"]


def test_stored_title_is_never_empty_even_for_a_bare_envelope(make_envelope):
    # no messages, no cwd, nothing usable: the fallback still has text (the session id)
    env = make_envelope("claude_code", [ai(""), custom("  ")])
    cands = title_candidates(env)
    assert sources(cands) == ["fallback"]
    assert cands[0]["text"] == "sess-1"                # no date known, so no date is invented
    assert best_candidate(cands)["text"] == "sess-1"


def test_custom_title_is_not_cut_at_a_sentence_boundary(make_envelope):
    env = make_envelope("claude_code", [custom("Q3 Plan. Phase Eins"), user_text("Hi. Wie geht es?")])
    cands = title_candidates(env)
    assert by_source(cands, "custom-title")[0]["text"] == "Q3 Plan. Phase Eins"
    assert by_source(cands, "first-human")[0]["text"] == "Hi."      # a human turn is cut at the first sentence


def test_subagent_events_never_supply_a_title(make_envelope):
    # a pure subagent file: even title events without an isSidechain flag are ignored
    env = make_envelope("claude_code", [
        user_text("Task prompt relayed by the parent.", isSidechain=True, agentId="a1", cwd="/Users/m/projects/house",
                  timestamp="2026-10-12T09:00:00Z"),
        assistant_text("working", isSidechain=True, agentId="a1", timestamp="2026-10-12T09:01:00Z"),
        ai("Sub title"), custom("Sub custom"), agent("Sub agent"),
    ])
    cands = title_candidates(env)
    assert sources(cands) == ["fallback"]
    assert cands[0]["text"] == "house · 2026-10-12"


def test_sidechain_flagged_title_events_are_skipped_in_a_mixed_file(make_envelope):
    env = make_envelope("claude_code", [
        user_text("Echte Frage", cwd="/Users/m/projects/house"),
        {**ai("Sidechain title"), "isSidechain": True},
        {**custom("Sidechain custom"), "isSidechain": True},
        ai("Main title"),
    ])
    cands = title_candidates(env)
    assert by_source(cands, "ai-title")[0]["text"] == "Main title"
    assert by_source(cands, "custom-title") == []


def test_subagent_turns_never_become_first_human(make_envelope):
    env = make_envelope("claude_code", [
        user_text("Task prompt relayed by the parent.", isSidechain=True, agentId="a1"),
        user_text("Echte Frage"),
    ])
    assert by_source(title_candidates(env), "first-human")[0]["text"] == "Echte Frage"


def test_fallback_is_project_and_iso_date(make_envelope):
    env = make_envelope("claude_code", [user_text("hi", cwd="/Users/m/projects/house", timestamp="2026-10-12T09:00:00Z")])
    assert env["title"] == "/Users/m/projects/house" and env["created_at"] == "2026-10-12T09:00:00Z"
    assert by_source(title_candidates(env), "fallback")[0]["text"] == "house · 2026-10-12"


def test_fallback_path_and_date_edge_cases(make_envelope):
    env = make_envelope("claude_code", [user_text("hi", cwd="/Users/m/projects/house/", timestamp="2026-10-12T23:30:00-02:00")])
    # trailing slash is ignored; the date is the UTC date, like the conversation's created_at
    assert by_source(title_candidates(env), "fallback")[0]["text"] == "house · 2026-10-13"
    env["title"], env["created_at"] = "C:\\Users\\m\\house", 1760259000          # backslashes, epoch seconds
    assert by_source(title_candidates(env), "fallback")[0]["text"] == "house · 2025-10-12"
    env["created_at"] = "not a date"
    assert by_source(title_candidates(env), "fallback")[0]["text"] == "house"
    env["title"] = "/" + "p" * 500
    text = by_source(title_candidates(env), "fallback")[0]["text"]
    assert len(text) <= 80 and text.startswith("ppp") and text.endswith("…")
    env["title"], env["created_at"] = "/Users/m/" + "p" * 500, "2026-10-12T09:00:00Z"
    text = by_source(title_candidates(env), "fallback")[0]["text"]
    assert len(text) <= 80 and text.endswith("· 2026-10-12")                    # the date survives truncation


def test_recency_is_epoch_of_the_newest_message_and_shared_by_all_candidates(make_envelope):
    env = make_envelope("claude_code", [
        user_text("a", timestamp="2026-10-12T09:00:00Z"),
        assistant_text("b", timestamp="2026-10-12T10:00:00Z"),
        user_text("c", timestamp="2026-10-12T09:30:00Z"),
        ai("A"),
    ])
    cands = title_candidates(env)
    assert {c["recency"] for c in cands} == {utc(2026, 10, 12, 10, 0)}


def test_recency_without_usable_timestamps_is_zero_not_now(make_envelope):
    env = make_envelope("claude_code", [user_text("a"), user_text("b", timestamp="garbage"), user_text("c", timestamp="")])
    assert {c["recency"] for c in title_candidates(env)} == {0.0}


def test_codex_has_no_title_events_but_gets_first_human_and_fallback(make_envelope):
    events = [
        {"type": "session_meta", "timestamp": "2026-10-12T09:00:00Z", "payload": {"id": "cdx-1", "cwd": "/Users/m/projects/house"}},
        {"type": "response_item", "timestamp": "2026-10-12T09:00:01Z",
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "# AGENTS.md instructions for house"}]}},
        {"type": "response_item", "timestamp": "2026-10-12T09:00:02Z",
         "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Räume die Tests auf."}]}},
        {"type": "ai-title", "aiTitle": "Not a codex event"},
    ]
    cands = title_candidates(make_envelope("codex", events))
    assert sources(cands) == ["first-human", "fallback"]
    assert by_source(cands, "first-human")[0]["text"] == "Räume die Tests auf."
    assert by_source(cands, "fallback")[0]["text"] == "house · 2026-10-12"


def test_web_provider_keeps_its_own_title(make_envelope):
    raw = {"id": "c1", "title": "Schlafrhythmus. Und Systemanalyse", "create_time": 1760259000.0,
           "mapping": {"n1": {"parent": None, "message": {
               "id": "m1", "author": {"role": "user"}, "create_time": 1760259000.0,
               "content": {"content_type": "text", "parts": ["Hallo"]}}}}}
    cands = title_candidates(make_envelope("chatgpt", raw))
    assert sources(cands) == ["fallback"]
    assert cands[0]["text"] == "Schlafrhythmus. Und Systemanalyse"       # verbatim, not cut or re-dated


def test_title_candidates_does_not_mutate_the_envelope(make_envelope):
    env = make_envelope("claude_code", [ai("A"), custom("C"), user_text("hi", cwd="/Users/m/projects/house",
                                                                      timestamp="2026-10-12T09:00:00Z")])
    before = copy.deepcopy(env)
    title_candidates(env)
    assert env == before


# --- best_candidate --------------------------------------------------------------------------

def test_best_candidate_rank_first_then_recency():
    low_new = cand("first-human", "L", recency=999.0)
    high_old = cand("ai-title", "H", recency=1.0)
    assert best_candidate([low_new, high_old]) is high_old
    older, newer = cand("ai-title", "old", recency=1.0), cand("ai-title", "new", recency=2.0)
    assert best_candidate([older, newer]) is newer
    assert best_candidate([newer, older]) is newer


def test_best_candidate_empty_is_none():
    assert best_candidate([]) is None


# --- resolve_title ---------------------------------------------------------------------------

LEGACY = "/Users/m/projects/house"


def test_resolve_title_cases():
    # no candidate: nothing to do
    assert resolve_title(LEGACY, None, LEGACY, None) is None

    # a manual title (not the legacy one, no provenance) is kept, whatever the candidate
    assert resolve_title("Mein Titel", None, LEGACY, cand("custom-title", "Auto", 10.0)) is None

    # legacy title (current == legacy, also None or empty) is replaced; the first replacement stores it as previous
    for current in (LEGACY, None, ""):
        got = resolve_title(current, None, LEGACY, cand("ai-title", "Refactor auth", 100.0))
        assert got == {"title": "Refactor auth",
                       "nuul_title": {"source": "ai-title", "previous": LEGACY, "recency": 100.0,
                                      "title": "Refactor auth"}}

    stored = {"source": "ai-title", "previous": LEGACY, "recency": 100.0}

    # a lower rank never downgrades, however new it is
    assert resolve_title("Refactor auth", stored, LEGACY, cand("first-human", "Hi", 999.0)) is None
    assert resolve_title("Refactor auth", stored, LEGACY, cand("fallback", "house", 999.0)) is None

    # equal rank + older recency is ignored; same text is a no-op either way
    assert resolve_title("Refactor auth", stored, LEGACY, cand("ai-title", "Other", 50.0)) is None
    assert resolve_title("Refactor auth", stored, LEGACY, cand("ai-title", "Refactor auth", 500.0)) is None

    # equal rank + newer (or same) recency replaces; previous is carried forward, not overwritten with the last title
    got = resolve_title("Refactor auth", stored, LEGACY, cand("ai-title", "Fix login", 200.0))
    assert got == {"title": "Fix login", "nuul_title": {"source": "ai-title", "previous": LEGACY, "recency": 200.0,
                                       "title": "Fix login"}}
    got = resolve_title("Refactor auth", stored, LEGACY, cand("ai-title", "Fix login", 100.0))
    assert got["title"] == "Fix login"

    # a higher rank replaces even with older recency, and updates the source
    got = resolve_title("Refactor auth", stored, LEGACY, cand("custom-title", "Mein Plan", 10.0))
    assert got == {"title": "Mein Plan", "nuul_title": {"source": "custom-title", "previous": LEGACY, "recency": 10.0,
                                       "title": "Mein Plan"}}

    # the stored custom-title is the top: nothing beats it except a newer custom-title
    top = {"source": "custom-title", "previous": LEGACY, "recency": 100.0}
    assert resolve_title("Mein Plan", top, LEGACY, cand("agent-name", "Bot", 999.0)) is None


def test_resolve_title_chain_carries_previous_forward():
    first = resolve_title(LEGACY, None, LEGACY, cand("fallback", "house · 2026-10-12", 10.0))
    assert first["nuul_title"]["previous"] == LEGACY
    second = resolve_title(first["title"], first["nuul_title"], LEGACY, cand("first-human", "Hi", 10.0))
    assert second["nuul_title"] == {"source": "first-human", "previous": LEGACY, "recency": 10.0, "title": "Hi"}
    third = resolve_title(second["title"], second["nuul_title"], LEGACY, cand("ai-title", "Real title", 5.0))
    assert third["nuul_title"] == {"source": "ai-title", "previous": LEGACY, "recency": 5.0, "title": "Real title"}
    assert resolve_title(third["title"], third["nuul_title"], LEGACY, cand("first-human", "Hi", 99.0)) is None


def test_resolve_title_treats_unknown_provenance_as_manual():
    # a nuul_title whose source is not an automatic one (or is malformed) is never replaced
    top = cand("custom-title", "Auto", 10.0)
    assert resolve_title("Edited", {"source": "manual", "previous": LEGACY, "recency": 1.0}, LEGACY, top) is None
    assert resolve_title("Edited", {}, LEGACY, top) is None
    assert resolve_title("Edited", "junk", LEGACY, top) is None


def test_resolve_title_tolerates_missing_recency_and_previous():
    got = resolve_title("T", {"source": "ai-title"}, LEGACY, cand("ai-title", "New", 0.0))
    assert got == {"title": "New", "nuul_title": {"source": "ai-title", "previous": LEGACY, "recency": 0.0,
                                    "title": "New"}}


def test_resolve_title_keeps_a_manual_rename_after_an_automatic_title():
    # R10: the stored nuul_title records the exact title the sync wrote; a different current title was set by hand
    stored = {"source": "ai-title", "previous": LEGACY, "recency": 100.0, "title": "Refactor auth"}
    for better in (cand("custom-title", "Auto custom", 999.0), cand("ai-title", "Fix login", 999.0),
                   cand("first-human", "Hi", 999.0)):
        assert resolve_title("Meine Umbenennung", stored, LEGACY, better) is None, better["source"]
    # a title cleared to NULL or '' after the sync is also not the sync's text
    assert resolve_title(None, stored, LEGACY, cand("custom-title", "Auto custom", 999.0)) is None
    assert resolve_title("", stored, LEGACY, cand("custom-title", "Auto custom", 999.0)) is None


def test_resolve_title_unchanged_automatic_title_is_still_replaced_and_records_the_new_text():
    stored = {"source": "first-human", "previous": LEGACY, "recency": 100.0, "title": "Hi"}
    got = resolve_title("Hi", stored, LEGACY, cand("ai-title", "Refactor auth", 50.0))
    assert got == {"title": "Refactor auth",
                   "nuul_title": {"source": "ai-title", "previous": LEGACY, "recency": 50.0, "title": "Refactor auth"}}
    # the same holds for an equal-rank, newer-recency replacement
    stored = {"source": "ai-title", "previous": LEGACY, "recency": 100.0, "title": "Refactor auth"}
    got = resolve_title("Refactor auth", stored, LEGACY, cand("ai-title", "Fix login", 150.0))
    assert got["nuul_title"]["title"] == got["title"] == "Fix login"
    # and a lower rank still does not downgrade an unchanged automatic title
    assert resolve_title("Refactor auth", stored, LEGACY, cand("first-human", "Hi", 999.0)) is None


def test_resolve_title_stored_title_follows_the_chain_and_blocks_after_a_rename():
    first = resolve_title(LEGACY, None, LEGACY, cand("first-human", "Hi", 10.0))
    second = resolve_title(first["title"], first["nuul_title"], LEGACY, cand("ai-title", "Real title", 5.0))
    assert second["nuul_title"]["title"] == "Real title" and second["nuul_title"]["previous"] == LEGACY
    # the person renames it; every later candidate, however good, is refused
    assert resolve_title("Von Hand", second["nuul_title"], LEGACY, cand("custom-title", "Besser", 99.0)) is None


def test_resolve_title_legacy_nuul_title_without_title_key_keeps_the_old_behaviour():
    # written by code before R10: no 'title' to compare, so the current title is not treated as renamed
    stored = {"source": "ai-title", "previous": LEGACY, "recency": 100.0}
    got = resolve_title("Whatever is in the column", stored, LEGACY, cand("custom-title", "Mein Plan", 1.0))
    assert got == {"title": "Mein Plan",
                   "nuul_title": {"source": "custom-title", "previous": LEGACY, "recency": 1.0, "title": "Mein Plan"}}
    assert resolve_title("Whatever", stored, LEGACY, cand("first-human", "Hi", 999.0)) is None


def test_resolve_title_never_returns_an_empty_title_and_does_not_mutate_input():
    assert resolve_title(LEGACY, None, LEGACY, {"source": "ai-title", "text": "  ", "rank": 3, "recency": 1.0}) is None
    stored = {"source": "ai-title", "previous": LEGACY, "recency": 1.0}
    before = copy.deepcopy(stored)
    resolve_title("T", stored, LEGACY, cand("custom-title", "New", 2.0))
    assert stored == before
