# Wikilinks & Backlinks — Design

**Date:** 2026-07-29
**Status:** Proposed
**Scope owner files:** `api/models.py`, `api/apps/kb_edge_builder.py`,
`api/apps/kb_suggestion_service.py`, `api/routes/knowledge_graph.py`,
`frontend/src/components/context-panel.js`, `frontend/src/components/focus-writer.js`,
`frontend/src/components/graph-view.js`, new
`frontend/src/components/tiptap-note-link-extension.js`

## Problem

Today there are exactly three ways into the knowledge base: Timeline
(chronological), the Correlation graph (explicit exploration), and Search
(query-driven) — all three require the user to already know roughly what
they're looking for. There is no way to *deliberately* say "these two notes
belong together"; every connection in the system (`kb_edge` rows from
`kb_edge_builder.py`, LLM suggestions from `kb_suggestion_service.py`, deep
connections from `deep_connection_analyzer.py`) is algorithmically inferred.

Separately, `kb_suggestion_service.py` — an already-complete LLM-light
"suggest up to 5 connections, human confirms" pipeline with SHA256 caching and
24h rate limiting — has zero live frontend consumers. `kb-suggestions.js` and
`ai-connection-service.js` exist in `frontend/src` but are imported by
nothing in `main-focus.js` or any component.

This is sub-project 1 of a two-part initiative (see conversation context: a
second sub-project, a "landing view" / digest-like entry point, is intended
to follow and will consume the data model built here — it is **not** designed
in this document).

## Goals

- Let the user create an intentional, permanent link between two notes while
  writing, distinct from anything the algorithm infers.
- Surface "who links here" (backlinks) on every note.
- Resurrect the dead suggestion engine as a "want to link this?" prompt
  instead of building a parallel system.
- Links must survive edits and rewrites of either note — no
  rename/edit-breaks-link failure mode.

## Non-goals / constraints

- No note-title concept is introduced. Notes have no `title` column today
  (`deriveTitle(content)` is a display-only, non-persisted derivation) and
  this design does not change that — see "Approach" below for why.
- No new parallel schema for links; everything reuses `kb_edge` so the
  ego-graph, 2D Correlation graph, and Kontext panel show manual links for
  free without any changes to their read paths.
- No auto-firing LLM calls when opening a note. Suggestions stay
  on-demand (button-triggered), consistent with `deep_analysis`'s existing
  manual-trigger pattern and the Supermemory-direction principle of bounded,
  deliberate LLM usage.
- The landing-view sub-project is out of scope here.

## Approach

Considered three approaches (see prior conversation for full trade-off
discussion): (A) ID-bound reference chips reusing `kb_edge` with a new
`origin` discriminator; (B) Obsidian-faithful free-text `[[Title]]` linking,
requiring a new `title` field and substring-scanning for unlinked mentions;
(C) ship A now, keep B's `title` field as a later option.

**Chosen: A.** Notes here have no stable title (they're derived from
content), so text-based linking would need to invent and maintain a title
concept as a prerequisite, and would break on rename — the exact failure mode
Obsidian users hit. Binding links to message IDs instead of title strings
sidesteps this entirely: a chip keeps pointing at the right note no matter
how much the source or target note's content changes later.

## Design

### 1. Data model — `kb_edge.origin`

```sql
ALTER TABLE kb_edge ADD COLUMN origin VARCHAR(20) NOT NULL DEFAULT 'auto';
UPDATE kb_edge SET origin = 'suggested' WHERE suggestion_metadata->>'llm' = 'suggested';
```

Values: `'auto'` (kb_edge_builder), `'suggested'` (kb_suggestion_service,
unconfirmed), `'manual'` (this feature, or a confirmed suggestion).

**Upsert/promote semantics:** creating a manual link for a (source, target)
pair that already has a `kb_edge` row promotes it in place — sets
`origin='manual'`, `weight=1.0`, leaves `semantic_weight` /
`shared_tag_weight` / `conversation_weight` untouched. If no row exists, a
new one is created with those three components at `0`.

**Guarding existing writers (small, additive changes; otherwise untouched):**
- `kb_edge_builder._compute_edges_for_message`: when an existing edge for a
  recomputed pair has `origin == 'manual'`, skip overwriting its `weight` and
  `origin`.
- `kb_suggestion_service.create_suggested_edges`: same guard before applying
  `max(existing_edge.weight, damped_weight)` and before overwriting
  `suggestion_metadata`.
- `kb_suggestion_service.confirm_suggestion`: currently only sets
  `metadata['confirmed'] = True` and restores `weight` to
  `metadata['confidence']` — it does **not** touch `origin` today. This
  design adds `edge.origin = 'manual'` and changes the weight restore from
  `metadata['confidence']` to `1.0`, so a confirmed suggestion becomes
  indistinguishable from a wikilink-created manual edge (both represent the
  same thing: the user said "yes, this is intentional"). This is the one
  behavior change to existing code in this design — confirmed suggestions
  today keep their damped-then-restored confidence weight; after this change
  they jump to full weight like any other manual link.

Default `'auto'` rows, and `'suggested'` rows prior to confirmation, are
unaffected — behavior-preserving for all other existing traffic.

**Unlinking** (removing a chip) deletes the row outright. If the pair is
still semantically similar, the next `kb_edge_builder` pass recreates it as a
plain `'auto'` edge — mirrors today's `dismiss_suggestion` behavior.

### 2. Editor: TipTap note-link extension

New file `frontend/src/components/tiptap-note-link-extension.js`, registered
alongside the existing `tiptap-pdf-extension.js` /
`tiptap-codeblock-nodeview.js` in `focus-writer.js`.

New dependency: `@tiptap/suggestion` (official first-party Tiptap util, same
version family as the installed `@tiptap/*` v2.1.13 packages — the standard
building block for `[[`-triggered autocomplete).

- Typing `[[` opens a floating dropdown (styled like the existing command
  palette) that fuzzy-searches existing notes via `hybrid_search.py`,
  showing `deriveTitle(content)` + a snippet per result.
- Selecting a result (click or Enter) inserts an atomic inline node — a
  chip — with attrs `{ targetId, cachedLabel }`. Rendered as a small pill
  using the `--accent-blue` theme token, so it matches current styling
  automatically in both light and dark mode.
- Clicking a chip navigates via the existing `loadNote()` /
  `_navigateTo()` history stack (from the 2026-07-01 note-history design),
  so wikilink navigation is back/forward-capable like every other note jump.
- Deleting a chip just removes the node from the doc. No network call
  happens per keystroke — reconciliation is save-time only (below).

### 3. Backend API

Two additions to `api/routes/knowledge_graph.py`, next to the existing
`/related` and `/ego-graph` handlers, same file and patterns:

- `PUT /api/kb/{message_id}/manual-links` — body `{ target_ids: [...] }`
  (deduplicated set, self-references rejected). Diffs against current
  `origin='manual'` edges for that source: upserts additions, deletes
  removals. Called once per save with the full current chip list — no
  incremental client-side add/remove tracking needed.
- `GET /api/kb/{message_id}/backlinks` — edges where
  `target_id = message_id AND origin = 'manual'`. Kept separate from
  `/related` (which is weight-ranked and blends all origins) because
  backlinks are an unweighted "these notes chose to reference this one"
  list, not a similarity ranking.

No backend changes needed to expose suggestions — `kb_suggestion_service`'s
`/suggest-links`, confirm, and dismiss endpoints already exist; this design
only adds a frontend consumer (below).

### 4. UI surfacing (Kontext panel)

Both new sections live in `context-panel.js`, alongside the existing
"Nachbarschaft dieser Notiz":

- **Backlinks** — "N Notizen verlinken hierher," from `GET /backlinks`.
  Entries click-navigate like the existing related-notes list.
- **Vorschläge** — an on-demand button ("Verwandtes vorschlagen"), *not*
  auto-fetch-on-open, calling the existing `/suggest-links` endpoint.
  Results render as candidate chips with confirm (→ promotes to
  `origin='manual'`, full weight, via the existing `confirm_suggestion`)
  and dismiss (existing `dismiss_suggestion`) actions.

In `graph-view.js`, manual edges get a distinct stroke style (solid vs. the
existing thin/dashed auto edges) reusing the stroke-style hook already in
`_refresh` / `_setTypeFilter` from this session's 2D graph rewrite — so
deliberate connections are visually distinguishable from inferred ones.

## Data flow

```
Typing "[[" in editor
  └─ @tiptap/suggestion trigger → query hybrid_search → dropdown
       └─ select result → insert chip node {targetId, cachedLabel}

Save note
  └─ focus-writer.js scans doc for chip nodes → PUT /api/kb/{id}/manual-links
       {target_ids: [...]}
       └─ diff vs. existing origin='manual' edges for source_id
            ├─ new pairs: upsert (promote existing row, or create fresh)
            └─ removed pairs: delete row

Open Kontext panel for a note
  └─ GET /api/kb/{id}/backlinks → "Backlinks" section
  └─ (on button click) POST /api/kb/{id}/suggest-links → "Vorschläge" section
       └─ confirm → promotes suggested edge to origin='manual', full weight
       └─ dismiss → existing dismiss_suggestion flow

Click chip / backlink / suggestion entry
  └─ loadNote(id) → existing _navigateTo() history stack
```

## Error handling & edge cases

- **Target note deleted**: `kb_edge` already has `ON DELETE CASCADE` on both
  `source_id` and `target_id` (verified via `pg_constraint` on the live DB),
  so backlink rows clean up automatically. The chip in the *source* note's
  content still references the dead ID — it renders using its cached label,
  grayed out and non-clickable ("Notiz gelöscht"), rather than erroring.
- **Self-link**: rejected at `PUT /manual-links`.
- **Duplicate chip to same target within one note**: deduplicated client-side
  into a set before the PUT.
- **Note heavily edited/rewritten after linking**: non-issue by design — the
  link is ID-bound, not text-bound.
- **Autocomplete search fails or returns nothing**: dropdown shows "keine
  Treffer"; typing is otherwise unaffected.

## Testing / verification

- **Backend (pytest, matching existing suite style):**
  - Manual-edge upsert/promote logic (new row vs. promoted existing row).
  - Both "don't downgrade a manual edge" guards, exercised by re-running
    `kb_edge_builder` / `create_suggested_edges` over a pair that already has
    a manual edge.
  - `GET /backlinks` query correctness (only `origin='manual'`, correct
    direction).
  - Migration backfill: existing rows with `suggestion_metadata->>'llm' =
    'suggested'` end up with `origin='suggested'`, everything else `'auto'`.
- **Frontend (manual, via claude-in-chrome — no existing component-test
  harness for the editor, same approach used for this session's graph
  rewrite):**
  - Chip insertion via `[[` autocomplete, click-to-navigate, backspace
    removal.
  - Save-time diff produces the correct `PUT` payload (add + remove cases).
  - Backlinks panel renders and navigates correctly.
  - Dead-target chip renders as grayed-out/non-clickable rather than
    erroring.
  - Suggestions button → confirm promotes to a visibly "manual"-styled edge
    in the graph view; dismiss removes it from the candidate list.

## Risks

- **`@tiptap/suggestion` is a new dependency.** Same version family as
  existing `@tiptap/*` packages and the standard tool for this exact job;
  low risk, but flagged explicitly since prior frontend work in this app was
  scoped "no new dependencies." Alternative if undesired: hand-roll `[[`
  trigger detection directly in the extension (more code, zero new
  packages).
- **Two existing files get touched**, three call sites total
  (`kb_edge_builder._compute_edges_for_message`,
  `kb_suggestion_service.create_suggested_edges`,
  `kb_suggestion_service.confirm_suggestion`). Two are additive guards gated
  on `origin == 'manual'`; the third (`confirm_suggestion`) is a small
  intentional behavior change (weight restore target changes from
  `metadata['confidence']` to `1.0` — see "Guarding existing writers" above).
  These are shared, actively-used files, so review the guard/change
  placement carefully against the current upsert logic before
  implementation.
