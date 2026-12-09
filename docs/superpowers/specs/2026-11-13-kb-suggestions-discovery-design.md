# Verwandtes vorschlagen: Entdeckung statt Nachbarschaftsabfrage

**Date:** 2026-11-13  
**Status:** Implemented (PR pending merge)  
**Scope:** a small project (one new module, one service rewrite, one route contract, three graph readers, one panel). No migration.

## 1. Intent

The Kontext button "Verwandtes vorschlagen" must find notes that belong to the open note and that the user has not linked yet. Today it never finds anything. Measured on the live database on 2026-11-13: 7 runs since August, all `[]`, no LLM-suggested edge ever. Three causes, all proven:

1. Its candidate pool is the note's existing `kb_edge` neighbours. 8,199 embedded notes have none, and 12,385 synced sessions have no embeddings at all.
2. Its prompt asks for connections that differ from the "already connected" list while forcing the answer to come from that list. The model answers `[]` (9 of 9 replay runs). Removing that one sentence gave 5 suggestions in 6 of 6 runs for two notes, but every suggestion was a neighbour that already had an edge.
3. The UI ignores `rate_limited`, an empty result is cached, and the 24 hour limit starts after it.

The button should therefore search the whole corpus by meaning, drop everything already linked, and use the LLM only to pick and explain.

## 2. Goals, non-goals, anti-goals

**Goals.** Candidates come from pgvector over the whole note corpus, for any note that has text. Anything with a `kb_edge` to the note (either direction, any origin, any state) never comes back. A suggestion shows a preview, a one-line reason, confirm and dismiss, as today. A click that finds nothing says why.

**Non-goals.** No new table, no migration, no change to the edge builder or its 8,198-note backlog. No automatic suggestions, the button stays on demand. No dropping of `kb_suggestion_cache` or `can_suggest_for_message()`.

**Anti-goals.** A suggestion the user has not confirmed must not show up as a relationship anywhere else. A silent empty list on a failure must never happen again.

## 3. Approaches

| Approach | Verdict |
|---|---|
| A. Nearest unlinked notes by embedding, LLM picks up to 5 and explains | **Chosen.** Reuses `recall.py` retrieval, works without edges, fixes the contradiction. |
| B. Vector only, no LLM, reason = similarity | Rejected. No reason line, and the existing UI and confirm loop expect one. |
| C. Mid-similarity band for "surprising bridges" | Deferred. `recall.py` itself records that telling related from relevant needs more judged paragraphs than exist. The band is one constant in `kb_discovery.py` if it is wanted later. |

## 4. Decisions (the author's calls, made because the user opted out of the questions)

- The user was asked whether a good suggestion should remind them of something forgotten or show a surprising bridge. They did not answer. Call: approach A, which returns forgotten near-matches, and the prompt asks the model to prefer connections that add something over repetition.
- Candidate scope is `recall.SCOPE` (notes visible as notes, roles user and assistant, no synced sessions), floor `recall.MIN_SIMILARITY` (0.45, measured 2026-11-12), depth `recall.DEPTH` per role. Notes of the source note's own conversation are excluded.
- Up to 12 candidates go to the model, up to 5 come back. The model answers with candidate numbers, never ids. Reasons are German, at most 12 words.
- A note under 20 characters gets no search. A note without a stored embedding is embedded on the fly, as `recall.py` does.
- Pending and dismissed suggestions stay `kb_edge` rows with `origin = 'suggested'`, the value the model already documents. Graph readers skip `origin = 'suggested'`. Confirm already promotes to `manual`.
- The 24 hour limit, the cache lookup and the `force` flag leave the flow. The cost of one click is one small completion.
- Failures keep the existing mapping: deadline is 504, any other upstream failure is 502.

## 5. Constraints

Stack from the repo: FastAPI, sync SQLAlchemy, Postgres with pgvector (1536 dimensions, HNSW), vanilla ES modules. Backend tests run only through `scripts/pi-pytest.sh`. API paths stay as they are. See `docs/superpowers/plans/2026-11-13-kb-suggestions-discovery.md` for the global constraints.

## 6. Left to the builder

File-internal structure, the exact prompt wording within the rules above, test fixture style.
