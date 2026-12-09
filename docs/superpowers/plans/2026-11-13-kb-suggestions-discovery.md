# Verwandtes vorschlagen: Discovery Implementation Plan

> **STATUS: IMPLEMENTED (PR pending merge).** Tasks 1 to 4 landed, plus two follow-up fixes in `49892ed`: confirmed suggestions survive a save, and suggestions stay out of deep analysis.
>
> The checkboxes below were never ticked. Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Kontext button "Verwandtes vorschlagen" finds notes by meaning across the whole corpus, skips everything already linked, and tells the user why when it finds nothing.

**Architecture:** A new `apps/kb_discovery.py` retrieves candidates with the pgvector helpers of `apps/recall.py`. `KBSuggestionService.suggest_connections` hands up to 12 candidates to one bounded LLM call that picks and explains by candidate number. Picks are stored as pending `kb_edge` rows with `origin = 'suggested'`, which graph readers skip until confirm promotes them to `manual`.

**Tech Stack:** FastAPI, sync SQLAlchemy, Postgres 15 with pgvector (1536 dimensions, HNSW), `text-embedding-3-small`, OpenAI chat via the gateway, pytest on the Pi, vanilla ES modules with vite and vitest. Read from `api/CLAUDE.md`, `frontend/CLAUDE.md`, `docs/CLAUDE.md`.

**Spec:** `docs/superpowers/specs/2026-11-13-kb-suggestions-discovery-design.md`. Executors read both.

## Global Constraints

- No new dependency. Reuse `recall.embed`, `recall.similar` (renamed from `_similar` in Task 1), `recall.SCOPE`, `recall.MIN_SIMILARITY`, `recall.DEPTH`.
- No migration. `kb_suggestion_cache`, its model and `can_suggest_for_message()` stay in the database, unused.
- API paths stay: `POST /api/kb/{id}/suggest-links`, `GET /api/kb/{id}/pending-suggestions`, `POST /api/kb/suggestions/confirm` and `/dismiss`. The characterization surface test stays green.
- An LLM deadline is HTTP 504 and any other upstream failure is HTTP 502, with the messages `suggestion generation timed out` and `suggestion generation failed`. Never an empty list on failure.
- Backend tests run only through `scripts/pi-pytest.sh <pytest args>` from the repo root, one run at a time (it owns `/tmp/agentic-ci` on the Pi). Tests never call OpenAI, they pass a fake client.
- Frontend: `cd frontend && npm run build && npm test`. User-facing copy is German. Reuse existing CSS classes, add no tokens.
- A comment only for a non-obvious why. No new abstraction a second caller does not need.

## Review Focus

1. A note under 20 characters or without text: no embedding call, no LLM call, `empty_reason = "too_short"`.
2. A note without a stored embedding (a synced session): its text is embedded on the fly. An embedding failure is a 502, not an empty list.
3. The model answers with a number out of range, a duplicate number, a string, malformed JSON or a confidence of 1.7: bad entries are dropped or clamped to 0..1, never a 500, never a link to a note that was not a candidate.
4. A second click: candidates exclude the pending suggestions of the first click. A dismissed suggestion never returns.
5. A pending or dismissed suggestion does not appear in `/related`, `/ego-graph` or `/galaxy`, a confirmed one does, and an edge rebuild does not make a dismissed one visible.

---

### Task 1: Candidate discovery

**Files:**
- Create: `api/apps/kb_discovery.py`
- Modify: `api/apps/recall.py` (rename `_similar` to `similar`, update its callers, no behaviour change), `api/apps/CLAUDE.md` (module list and count, one paragraph)
- Test: `api/tests/test_kb_discovery.py`

**Interfaces:**
- Consumes: `recall.embed(text) -> List[float]`, `recall.similar(db, vector: str, role: str) -> Dict[str, float]`, `recall.SCOPE`.
- Produces: `MIN_SOURCE_CHARS = 20`, `CANDIDATES = 12`, `@dataclass(frozen=True) class Candidate(id: str, similarity: float, content: str)`, `discover_candidates(db: Session, message_id: UUID, limit: int = CANDIDATES) -> List[Candidate]`. It raises `RuntimeError("embedding failed")` when the source has no stored embedding and embedding its text fails.

- [ ] **Step 1: Write the failing tests** in `test_kb_discovery.py`, seeding messages with 1536-dimension vectors built from a few basis directions so similarities are known. Names and assertions:
  - `test_returns_nearest_unlinked_notes_by_similarity_descending`
  - `test_never_returns_the_note_itself_or_notes_of_its_conversation`
  - `test_never_returns_a_note_with_an_edge_in_either_direction` (origins auto, manual, and suggested with `dismissed` metadata)
  - `test_drops_candidates_below_recall_min_similarity`
  - `test_includes_assistant_answers_and_excludes_synced_sessions`
  - `test_embeds_the_text_when_the_note_has_no_stored_embedding` (monkeypatch `apps.kb_discovery.embed`, assert it is called once with the note text)
  - `test_embedding_failure_raises_runtime_error`
  - `test_returns_at_most_limit_candidates`
- [ ] **Step 2: Run** `scripts/pi-pytest.sh tests/test_kb_discovery.py -q`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement** `discover_candidates`. Source vector is `SELECT embedding::text FROM messages WHERE id = :id` or `embed(content)` when null. Call `recall.similar` for roles `user` and `assistant`, merge, remove the note itself, ids with a `kb_edge` row to or from the note (one UNION query) and notes of the same `conversation_id`, sort by similarity descending, fetch contents of the first `limit` in one query. Rename `_similar` to `similar` and run `scripts/pi-pytest.sh tests/ -k recall -q` to prove recall is unchanged.
- [ ] **Step 4: Run** the new tests and the recall tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): find unlinked notes by embedding for suggestions`.

### Task 2: Suggestion service and route

**Files:**
- Modify: `api/apps/kb_suggestion_service.py`, `api/routes/kb_suggestions.py`, `api/tests/test_kb_suggestion_failures.py`, `api/tests/test_source_correction.py` (adapt to the new signatures), `api/routes/CLAUDE.md`, `api/apps/CLAUDE.md` (the `kb_suggestion_service.py` paragraph says "ranked by edge weight", which is false), `docs/KB_SUGGESTIONS_IMPLEMENTATION.md` (replace the stale body with the current design in about one page)
- Test: `api/tests/test_kb_suggestion_discovery.py`

**Interfaces:**
- Consumes: `Candidate`, `discover_candidates`, `MIN_SOURCE_CHARS` from Task 1.
- Produces: `KBSuggestionService.suggest_connections(db, message_id: UUID, max_suggestions: int = 5) -> Dict` returning `{"suggestions": List[Dict], "candidates_considered": int, "empty_reason": Optional[str], "source_revision_id": str, "tokens_used": int}` where `empty_reason` is `None` when suggestions exist and otherwise one of `too_short`, `no_candidates`, `declined`. A suggestion is `{"target_id": str, "reason": str, "confidence": float, "similarity": float}`. `_generate_suggestions_llm(message, candidates, tags, max_suggestions) -> Tuple[List[Dict], int]` keeps its two error messages. `SuggestLinksRequest` keeps `max_suggestions` and `create_edges`, loses `force` and `k_neighbors`. `SuggestLinksResponse` gains `candidates_considered` and `empty_reason`, loses `cached`, `cache_key` and `rate_limited`.

- [ ] **Step 1: Write the failing tests** in `test_kb_suggestion_discovery.py` with a fake OpenAI client and `discover_candidates` seeded or monkeypatched:
  - `test_a_pick_is_stored_as_a_pending_suggested_edge` (`origin == "suggested"`, `suggestion_metadata["llm"] == "suggested"`, `semantic_weight == similarity`, `weight == confidence * 0.85`)
  - `test_the_prompt_numbers_the_candidates_and_never_calls_them_already_connected` (assert the sent prompt lacks `already connected` and `Different from`)
  - `test_bad_numbers_and_confidences_are_dropped_or_clamped` (out of range, duplicate, string, confidence 1.7 becomes 1.0)
  - `test_malformed_model_output_is_a_502_not_an_empty_list`
  - `test_empty_reason_too_short_makes_no_embedding_or_llm_call`
  - `test_empty_reason_no_candidates_makes_no_llm_call`
  - `test_empty_reason_declined_when_the_model_returns_an_empty_array`
  - `test_second_click_excludes_the_first_clicks_suggestions`
  - `test_a_dismissed_suggestion_never_returns`
  - `test_route_maps_embedding_failure_to_502`
- [ ] **Step 2: Run** `scripts/pi-pytest.sh tests/test_kb_suggestion_discovery.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the service. Delete the 24 hour check, the cache lookup and store, `_generate_cache_key`, `force` and `k_neighbors`. The prompt gives the source note (first 500 characters), its tags and the numbered candidates (first 300 characters each), asks for at most `max_suggestions` of them that add something to the source (a shared idea, a counter position, an earlier or later version of the thought, an example), rejects repetition, answers in German with a reason of at most 12 words and a confidence, as a JSON array of `{"n", "reason", "confidence"}`, and allows `[]`. Parse as today, map `n` to the candidate, drop invalid entries. In `create_suggested_edges` set `origin="suggested"` on new rows, set `semantic_weight` from the suggestion's `similarity`, clamp confidence to 0..1 and keep the manual and dismissed guards. The route keeps the 504 and 502 mapping and adds the new response fields.
- [ ] **Step 4: Adapt** the two existing test files to the new signatures. Run `scripts/pi-pytest.sh tests/test_kb_suggestion_failures.py tests/test_source_correction.py tests/test_kb_suggestion_discovery.py tests/characterization -q`. Expected: PASS, surface unchanged.
- [ ] **Step 5: Commit** `feat(api): suggest unlinked notes found by meaning`.

### Task 3: Graph readers skip unconfirmed suggestions

**Files:**
- Modify: `api/apps/kb_edge_builder.py` (`get_related_items`, `get_ego_graph`, and the upsert in edge computation), `api/routes/knowledge_graph.py` (galaxy degree count and edge selection). Audit `api/routes/deep_analysis.py`, `api/apps/deep_connection_analyzer.py`, `api/apps/galaxy_graph.py` and `api/routes/kb_suggestions.py` (the stats query) and decide per reader.
- Test: `api/tests/test_kb_suggested_edges_hidden.py`

**Interfaces:**
- Consumes: edges with `origin = 'suggested'` as written by Task 2. Confirm already sets `origin = 'manual'`.
- Produces: every reader that shows relationships to the user excludes `origin = 'suggested'`.

- [ ] **Step 1: Write the failing tests:**
  - `test_pending_suggestion_is_not_in_related_ego_graph_or_galaxy`
  - `test_dismissed_suggestion_is_not_in_related_ego_graph_or_galaxy`
  - `test_confirmed_suggestion_is_in_related_ego_graph_and_backlinks`
  - `test_edge_rebuild_does_not_make_a_dismissed_suggestion_visible` (read the upsert first, then pin the smallest correct behaviour: a rebuild never changes `origin` or `suggestion_metadata` of a suggested row)
- [ ] **Step 2: Run** `scripts/pi-pytest.sh tests/test_kb_suggested_edges_hidden.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the filters and the upsert guard. Record in the task report one line per audited reader saying whether it was filtered and why.
- [ ] **Step 4: Run** the new file plus `tests/characterization` and the full suite once with `scripts/pi-pytest.sh tests/ -q`. Expected: all PASS, check the skip count.
- [ ] **Step 5: Commit** `fix(api): keep unconfirmed suggestions out of the graph`.

### Task 4: Panel states and project docs

**Files:**
- Modify: `frontend/src/components/context-panel.js` (the suggestion request handler, `_renderSuggestionItems`, the reset on note change), `frontend/src/components/context-panel.test.js`, `frontend/CLAUDE.md` (context-panel row), `docs/superpowers/OPEN-FINDINGS.md` (one entry: `kb_suggestion_cache` and `can_suggest_for_message()` are unused and can be dropped in a later migration), `docs/CLAUDE.md` (line 63, the suggestions sentence)
- Test: `frontend/src/components/context-panel.test.js`

**Interfaces:**
- Consumes: `POST /api/kb/{id}/suggest-links` response `{suggestions, candidates_considered, empty_reason, ...}` from Task 2.
- Produces: `this.contextData.suggestionsEmptyReason: string | null`.

- [ ] **Step 1: Write the failing tests:**
  - `shows the sentence for each empty_reason` (`too_short`: "Die Notiz ist zu kurz, um Verwandtes zu finden.", `no_candidates`: "Nichts Ähnliches gefunden, das nicht schon verknüpft ist.", `declined`: "Keine Verbindung gefunden, die sich lohnt.")
  - `shows "Keine offenen Vorschläge." for an empty list without a reason`
  - `clears the empty reason when the note changes`
  - `keeps a failed request retryable and toasts the server error` (existing behaviour, keep it green)
- [ ] **Step 2: Run** `cd frontend && npm run build && npx vitest run src/components/context-panel.test.js`. Expected: FAIL.
- [ ] **Step 3: Implement** the handler change (read the POST body, store `empty_reason`, still fetch `pending-suggestions`) and the three sentences. Reuse the existing `context-hint` class.
- [ ] **Step 4: Run** `cd frontend && npm run build && npm test`. Expected: all PASS.
- [ ] **Step 5: Update** the docs listed above. In the spec change line 4 to `**Status:** Implemented (PR pending merge)` and add a status banner under the plan title saying what landed and that its unticked boxes are not remaining work. Commit `feat(frontend): say why a suggestion search found nothing`.

---

## Controller verification (not a task)

After Task 4 and before the final review: run the real endpoint on a throwaway database that holds copies of real notes and edges, with a real model, and check that the earlier three notes, a note without edges and a synced session each return candidates that are not in `kb_edge`. Then drive the panel in the browser harness against that API. Nothing writes to the live database and nothing is deployed.
