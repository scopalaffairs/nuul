# Supermemory Architecture — Design

- **Date:** 2026-07-28
- **Status:** **Approved 2026-07-28 — this is the current north star for the memory
  engine.** Delivered in passes: QW1+QW2 (cluster-view removal) and M1 (frontend
  dead-code removal) have landed. QW3′, M2, M3, M4 and L1–L3 are **not started**.
  Everything M2 would remove is still live — `api/routes/memory.py`,
  `api/apps/memory_prelude.py`, `api/apps/conversational_agent.py`, and
  `POST /api/messages/chat`. No `memory_object` table or module exists yet.
- **Track:** Modernization / Memory (roadmap steps QW3′, M2–M4, L1–L3; §9)
- **Branch:** `main` (current)
- **Behavior change:** Staged across multiple implementation passes, each with
  its own plan and gate. This document is the architectural contract they all
  implement against.

---

## 1. Philosophy (canon — decisions are tested against this)

> Every imported or newly written note is embedded exactly once.
> Embeddings are observations.
> Memory is interpretation.
> Memory grows through consolidation rather than recomputation.

- The most valuable object in the knowledge base is not a note; it is a
  **change**. The engine detects transformations — evolving beliefs, recurring
  themes, unresolved loops, completed journeys, identity changes — and treats
  them as first-class objects.
- Memories are **evolving objects**, not vectors: they are created, gain
  importance, merge, split, become contradicted, become resolved, decay in
  relevance, become semantic knowledge, become part of long-term identity.
- Consolidation is **event-driven**, never calendar-driven. The engine gets
  smarter because something meaningful happened, not because midnight arrived.
- Retrieval is only one capability. **The memory engine is the product.**
- Constraints inherited from the codebase: Postgres + pgvector only;
  deterministic paths first; LLM work bounded, cached, and human-reviewed;
  procedural `apps/` modules; no new infrastructure (no external queue/broker);
  no Clean Architecture.

## 2. Two strata

| Stratum | Contents | Physics |
| --- | --- | --- |
| **Observations** | `messages`, their embeddings, `kb_edge` associations, classifications/tags, `conversations` | Written once at note-save time by the existing pipeline (debounced embed → edge build). Immutable. Never swept, never recomputed. Finished machinery. |
| **Interpretations** | Memory objects (§3), their evidence links, their relations, session summaries | Created and revised **only** by consolidation events (§6). Revisions are immutable; change happens by appending. This stratum is what this spec builds. |

Steady-state compute is proportional to what happened, not to corpus size.

## 3. The memory object model

Three new tables (the old, empty `memory_persona/preferences/projects/lexicon`
tables are dropped in the M2 teardown first, freeing the namespace).

### 3.1 `memory_object`

| Field | Meaning |
| --- | --- |
| `id` UUID | |
| `kind` | `concept` · `belief` · `theme` · `loop` · `journey` · `identity` — deliberately **coarse**; boundaries overlap by design (a theme may act as a concept, identity emerges from beliefs). Stored as text, not a DB enum |
| `subtype` | nullable free-form refinement below `kind` (e.g. `belief/value`, `loop/open-question`); new subtypes require no migration |
| `taxonomy_version` | int; which revision of the kind/subtype taxonomy this row was written under — lets the taxonomy evolve without reinterpreting old rows |
| `title`, `statement` | short name + current interpretation (markdown). For `review_state = pending`, the interpretation prompt MUST phrase `statement` as a hypothesis (see §5) |
| `status` | `emerging` → `active` → (`contradicted` \| `resolved` \| `dormant`) → (`merged` \| `superseded`) |
| `revision` int, `supersedes_id` UUID | revisions are immutable rows; a changed interpretation is a NEW row; the old row flips to `superseded` |
| `confidence` float, `importance` float | confidence from interpretation; importance derived (evidence count, edge degree, access count, pins) |
| `embedding` vector(1536) | embedded **once** at revision creation (a revision never changes) |
| `first_evidence_at`, `last_evidence_at` | temporal span of the story |
| `review_state` | `pending` · `confirmed` · `dismissed` |
| `origin_trigger` | enum: `post_edge_hook` · `session_end` · `import_complete` · `threshold` · `contradiction` · `recall_touch` · `user_action` |
| `origin_context` JSON | machine context of birth: triggering `message_id`/`session_id`/queue-item id, the deterministic signal that fired (§4 row + its measured values), `prompt_version`, evidence-set hash |
| `origin_summary` text | one human-readable sentence, e.g. "Emerged 2026-07-28 while note X was saved, when concept 'Y' reached its third temporal burst." |
| `created_at`, `meta` JSON | |

**Origin metadata is per-revision and immutable**: every revision records why
*it* emerged (the birth origin lives on revision 1 and is reachable via the
`supersedes_id` chain). The engine must be able to answer not only *what
supports this interpretation* (evidence) but *why it exists at all* (origin).

### 3.2 `memory_evidence`

`(memory_id, message_id, relation, excerpt, weight, added_at)`,
`relation ∈ supports · contradicts · updates · opens · resolves`,
unique `(memory_id, message_id)`. Every interpretation must cite the
observations it stands on. No free-floating memories.

### 3.3 `memory_relation`

`(source_id, target_id, type, created_at, meta)`,
`type ∈ evolves_into · merged_into · split_from · contradicts · resolves · part_of`
(a `journey` *contains* beliefs and loops via `part_of`).

### 3.4 Lifecycle = row operations (no special mechanisms)

merge → `merged_into` relation + status flip · split → two `split_from`
relations · contradiction → `contradicts` evidence + status · resolution →
`resolves` evidence + status · decay → **read-time** function of
`last_evidence_at` + status (nothing modified at rest) · promotion → a
stabilized `theme` feeds/becomes a `concept`; `identity` memories feed the
user-model document (§8). A **transformation is a queryable object**: the
revision chain plus the evidence rows that forced each revision — renderable
as a timeline with zero LLM calls at read time.

### 3.5 Supporting tables

- `consolidation_queue` — `(id, trigger, subject, dedupe_key unique, enqueued_at, processed_at)`.
- `memory_interpretation_cache` — `SHA256(evidence_ids + prior_revision + prompt_version)` → LLM output; the `kb_suggestion_cache` pattern generalized (idempotent, auditable, token-counted).
- `memory_access_log` — `(memory_id | message_id, source, accessed_at)`; feeds importance.

## 4. Transformation detection: deterministic candidates, bounded interpretation

**Phase 1 — cheap SQL signals** over data the save pipeline already produces
(edges, intents, tags, timestamps). Run at consolidation seams (§6), never as
corpus scans:

| Transformation | Signal (no LLM) |
| --- | --- |
| Recurring theme | concept with evidence in ≥3 temporal bursts separated by >30-day gaps |
| Evolving belief | new note has a strong `kb_edge` into an existing memory's evidence set whose `last_evidence_at` is >60 days old ("same story, new chapter") |
| Unresolved loop | question/problem/plan-intent note accumulating no later resolving-intent note in its edge neighborhood |
| Completed journey | journey whose open loops receive `resolves`-candidate evidence, or whose project concept goes quiet after an outcome-intent note |
| Identity change | new evidence attaching to an `identity` memory while cosine to the current revision's embedding is below threshold (linked but divergent) |

Thresholds are config constants, tuned once real data flows; initial values
above are starting points, not commitments.

**Phase 2 — bounded LLM interpretation** for enqueued candidates only: input =
current statement + new evidence excerpts; output = revised statement (as
hypothesis, §5), per-evidence relation labels, confidence. Idempotent via the
interpretation cache. Model access exclusively through
`infrastructure/external_apis/openai_gateway.py`.

**Phase 3 — human review**: machine-created/revised memories enter
`review_state = pending` with damped rank (the ×0.85 convention from suggested
edges). Confirm / edit / dismiss in the UI; confirmation lifts the damping.

## 5. Hypothesis language contract (user decision 2026-07-28)

Unconfirmed memories may appear in recall, but:

1. **Prompt contract:** interpretations for `pending` memories are generated in
   hypothesis form ("Es deutet sich an, dass …" / "Diese Notizen könnten zu
   einer Entwicklung gehören: …"), never as factual claims about the user.
2. **API contract:** `memory_recall` responses always carry `review_state`;
   clients may not render a `pending` memory without its hypothesis marking.
3. **UI contract:** pending memories get an explicit badge ("Hypothese") and
   subdued styling; confirmed memories may use plain statement language.
4. Second-person factual phrasing ("You believe …", "Du bist …") is banned for
   `pending` objects at all three layers.

## 6. Event-driven consolidation

A small queue + an in-process drainer (started at app startup, sleeping while
empty, FIFO, per-item LLM budget caps, dedupe keys for idempotency). It
**replaces** the hourly `batch_deep_analyze_messages` startup loop — deep edge
analysis becomes a queue item type triggered by new edges, not by the clock.

Triggers, wired into existing seams:

| Trigger | Seam | Enqueues |
| --- | --- | --- |
| `post_edge_hook` | end of `process_edge_building` (already the last step of every note save) | Phase-1 signal checks for the note's neighborhood; whatever crossed a threshold |
| `session_end` | frontend fires on "Neue Session" / day-rollover; backend fallback: first note of a successor session enqueues the predecessor | session summary → existing `conversations.summary` + `summary_embedding` (written once) |
| `import_complete` | bulk-import job completion | staged, budget-capped consolidation of the imported range |
| `threshold` / `contradiction` | counters checked at enqueue time | concept maturity, theme bursts, belief re-interpretation |
| `recall_touch` | `memory_recall` serves a neighborhood rich in observations but with no interpretations | **lazy bootstrap** (§7) |
| `user_action` | palette ("Konsolidieren"), pin, confirm/dismiss, manual merge/split | the named operation |

Classification joins the same philosophy: it moves onto the existing debounced
post-embedding hook (content verified stable there; `should_reclassify` guards
edits) instead of a nightly batch — this is roadmap step QW3′ and repairs the
tag starvation introduced when `auto_classify` defaulted to off.

## 7. Bootstrap of the historical corpus (user decision 2026-07-28: lazy)

The ~8k deduplicated historical messages are **sediment, not a backlog**. No
upfront interpretation pass. Interpretation emerges where attention returns:

- `recall_touch` (§6) consolidates a neighborhood the first time recall or
  writing meaningfully lands in it;
- an explicit palette command ("Diesen Bereich konsolidieren") lets the user
  force interpretation of the current note's neighborhood;
- import of *new* material goes through `import_complete` as usual.

An upfront staged pass is deliberately **not** built. If ever wanted, it is a
config-gated script feeding the same queue — a later, separate decision.

## 8. Retrieval and surfaces

`apps/memory_recall.py` + `GET /api/memory/recall` (roadmap M3) returns
interleaved **observations** (notes, via edge neighbors + hybrid search) and
**interpretations** (memory objects), each with provenance ("why"): edge
reasons for notes; evidence + origin_summary for memories. Ranking:
`semantic × importance × relevance-recency`, `pending` damped, `resolved`/
`dormant` surfaced only on direct relevance.

Surfaces, in order of arrival: context panel story chips ("Gehört zu: …") with
click-through to the revision timeline → palette search over memory statements
→ timeline-lens overlay of journey/loop spans → the generated user-model
document (persona / preferences / projects / lexicon), regenerated when
`identity`-kind memories change (an event, not a schedule) and always
human-reviewed before use.

## 9. Roadmap mapping (approved 2026-07-28)

| Step | Content | Depends on |
| --- | --- | --- |
| QW1+QW2 | Cluster View removal — separate spec (`2026-07-28-cluster-view-removal-design.md`) | — |
| QW3′ | Event-driven classification on the post-embedding hook | — |
| M1 | Dead frontend forest removal (own spec + per-file evidence table) | — |
| M2 | Memory scaffolding teardown: `routes/memory.py`, `apps/memory_prelude.py`, the 4 empty `memory_*` tables, `apps/conversational_agent.py`, `POST /api/messages/chat`, `GET /api/messages/insights/*`; with them `dynamic_clustering`/`ai_clustering` become removable | — |
| M3 | `memory_recall` + `memory_access_log`; context panel switches its 3 parallel calls to it | M2 |
| M4 | Consolidation engine v1: queue + drainer + `session_end` summaries + absorption of the deep-analysis loop | M3 |
| L1 | Memory object model + `concept` kind: §3 tables, tag-seeded concepts, maturity triggers, review UI (reusing confirm/dismiss patterns) | M4 |
| L2 | Transformation detectors + `belief`/`theme`/`loop`/`journey` kinds; story chips + revision timeline | L1 |
| L3 | `identity` kind + generated user-model document | L2 |

Each step: Speckit → user review → `writing-plans` → implementation with the
house verification gate (OpenAPI path diff, container pytest, dangling-ref
grep). All specs and plans in English; UI strings German.

## 10. Non-goals

- ❌ No re-embedding sweeps, no edge rebuild maintenance, no blanket corpus
  scans — ever. (Weight-formula or embedding-model changes would be explicit,
  reviewed migrations, outside this architecture's steady state.)
- ❌ No new infrastructure: no Celery/Redis/broker; the queue is a Postgres
  table + in-process drainer.
- ❌ No chat in this track. A future conversational interface builds on
  `memory_recall`; nothing else is kept for it.
- ❌ No Clean Architecture; new code is procedural `apps/` modules + thin routes.
- ❌ No autonomous memory assertions: nothing the LLM writes becomes a
  confirmed fact about the user without human review (§5).

## 11. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| LLM cost creep via consolidation | every LLM call is queue-driven, budget-capped per item, cached by evidence-set hash; quiet weeks cost nothing |
| Hypotheses read as facts | three-layer contract (§5): prompt, API field, UI badge; banned phrasing checked in the interpretation prompt tests |
| Queue drainer dies silently | drainer heartbeat in `/health`; unprocessed-item age surfaced there; dedupe keys make re-enqueue safe |
| Interpretation quality on thin evidence | minimum-evidence thresholds before Phase 2 fires; `emerging` status + damping until confirmed |
| Schema lock-in before experience | L1 ships `concept` only; `belief/theme/loop/journey` (L2) and `identity` (L3) land after the model is exercised. `kind` is coarse text + `subtype` + `taxonomy_version` (§3.1), so the taxonomy evolves without migrations or reinterpretation of old rows |
| Revision-chain bloat | revisions are text rows + one embedding each, created only on meaningful change; no per-read writes except the access log |

## 12. Acceptance criteria (for this spec)

- [ ] User has reviewed and approved this document.
- [ ] The three user decisions (hypothesis marking, lazy bootstrap, origin
      metadata) are reflected in §5, §7, §3.1 respectively.
- [ ] Each roadmap step in §9 references this spec as its architectural
      contract; no step implements outside it without a spec amendment.
