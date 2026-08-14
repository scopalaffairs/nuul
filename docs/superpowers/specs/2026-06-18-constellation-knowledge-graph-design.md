# Constellation Knowledge Graph — Design

**Date:** 2026-06-18
**Status:** **Partially implemented, then superseded.** `graph-semantics.js` survived and is live; the constellation rendering was replaced twice and the current graph is hand-rolled 2D d3 SVG in `frontend/src/components/graph-view.js`.
**Scope owner file:** `frontend/src/components/graph-view.js`

## Problem

The "Graph" tab (third segment after Editor and Clusters, rendered by the
`GraphView` component in `frontend/src/components/graph-view.js`) shows a
per-note ego-graph. Every edge is a white line whose only variable is
opacity-by-weight, and every node is the same blue dot. Connections look
generic and convey nothing about *why* two notes are related, so the graph
does not help understanding the subject matter.

## Root cause

The ego-graph endpoint (`GET /api/kb/:id/ego-graph`, implemented in
`api/apps/kb_edge_builder.py::get_ego_graph`) already returns rich per-edge
semantics that the frontend discards:

- `weight` — Layer-1 similarity score (cosine / shared tags / same conversation)
- `reasons` — Layer-1 array of human-readable reason strings
- `connection_type` — Layer-2 deep-analysis label, an **open** snake_case
  vocabulary (e.g. `aspiration_to_action`, `wound_to_recovery`); nullable
- `relationship_axis` — Layer-2 array, e.g. `["trauma", "healing"]`; nullable
- `deep_explanation` — Layer-2 free text, 2–3 sentences on *why*; nullable
- `deep_analysis_weight` — Layer-2 numeric boost; nullable

Nodes carry `id`, `content` (first 100 chars), `created_at`, `depth`.

`GraphView` currently reads only `weight`. The meaning the backend computes is
thrown away at render time. The fix is mostly **surfacing data we already
have**, dressed in a constellation aesthetic.

## Goals

- Make each connection legible: color + label + on-hover explanation.
- Demote generic Layer-1-only edges; let semantic connection types own color.
- Restyle the graph tab into a "constellation" look (glowing nodes, dark space
  background, glass legend + stats panels), inspired by the supplied
  "Connectome Constellation" styleguide.
- Degrade gracefully when no Layer-2 data exists yet.

## Non-goals / constraints

- **No backend change.** Same endpoint, same response shape.
- **No new dependencies.** Keep `force-graph` (2D canvas, `^1.43.5`).
- **No changes to Editor or Clusters** views, or to the view switcher in
  `index.html` / `main-focus.js`.
- **Preserve the public API and behavior** of `GraphView`: constructor options
  (`apiBase`, `onOpenNote`), `show(noteId)`, `hide()`, `onClose`, resize
  handling, click-to-recenter (`_onNode` calls `onOpenNote` and reloads the
  ego-graph centered on the clicked node).
- **Preserve empty/edge states:** no note open → prompt to open/save a note;
  note with no KB edges → prompt to build Layer-1 (⌘K → KB-Edges bauen).

All changes are confined to `graph-view.js` (logic + its injected styles). No
other file is modified.

## Design

### 1. Edge classification (core fix)

On load, partition `edges` into two tiers by presence of `connection_type`:

- **Semantic edges** (`connection_type` truthy): bright, thicker, drawn in the
  color assigned to their type. Width scales with
  `deep_analysis_weight ?? weight`.
- **Similarity-only edges** (no `connection_type`): dim grey-blue, thin, width
  scales with `weight`. These are the previously-dominant "generic" lines, now
  visually demoted.

### 2. Dynamic color assignment

`connection_type` is open-vocabulary, so colors are assigned at render time:

1. Collect the distinct `connection_type` values present in the current
   ego-graph, ordered by descending count (ties broken alphabetically for
   stable output).
2. Map each to a slot in a fixed, legible palette (≈8 hues drawn from the app's
   existing tokens: violet `#a78bfa`, cyan `#06b6d4`, green `#22c55e`, amber
   `#f59e0b`, rose `#f472b6`, teal `#2dd4bf`, indigo `#818cf8`, lime `#a3e635`).
3. If more distinct types than palette slots, extra types share the last
   "overflow" slot / a neutral hue (acceptable; ego-graphs rarely exceed ~8
   types in a local neighborhood).
4. Similarity-only edges always use the fixed dim grey-blue, never a palette
   slot.

Color map is recomputed per `_load()` so it stays consistent within a view and
re-derives correctly after recentering.

### 3. Label humanization

`humanizeType(s)`: snake_case → Title Case, and a relationship axis pair
`[a, b]` renders as `A → B`. Examples: `aspiration_to_action` →
"Aspiration to Action"; `relationship_axis ["trauma","healing"]` → "trauma →
healing". Used in legend rows and edge tooltips.

### 4. Constellation rendering (custom canvas)

- **Background:** dark space gradient reusing existing palette — radial violet
  wash at top-right + faint blue wash bottom-left over `#0a0b0d` (the overlay
  already does a version of this; extend it).
- **Nodes** via `nodeCanvasObject`: soft radial-glow "stars". Center note is
  largest with a white-violet core + halo ring; neighbors sized by degree
  (edge count). Subtle constant glow (no animation loop required; optional
  low-cost twinkle only if it doesn't regress perf).
- **Node labels:** hidden by default; shown for the center node and on
  hover/high zoom to avoid clutter.
- **Edges** via `linkCanvasObject` (or `linkColor`/`linkWidth` if canvas object
  is unnecessary): semantic edges glow in their type color; similarity-only
  edges dim grey-blue.

### 5. Chrome — glass panels over the canvas

- **Header:** unchanged text `⟢ Knowledge Graph` + subcount (`N Knoten · M
  Kanten`), keep close button + `onClose`.
- **Stats card** (bottom-left glass): nodes, edges, semantic-edge count,
  distinct connection-type count.
- **Legend card** (bottom-right glass): one row per connection type present —
  color swatch, humanized label, count — plus a final dimmed "Ähnlichkeit" row
  for similarity-only edges with its count. Clicking a legend row isolates that
  type (dims all other edges + unconnected nodes); clicking again clears.
- **Inspect tooltip** on hover: node → note content preview; edge → humanized
  type, axis (`a → b`), and `deep_explanation` (or `reasons` for Layer-1).

### 6. Graceful degradation

If zero semantic edges exist, the legend shows only the "Ähnlichkeit" row plus
a one-line note that running Layer-2 deep analysis will color the connections.
The graph still renders (constellation styling applies to nodes + dim edges),
so it never looks broken — it grows richer as deep analysis runs.

## Components / structure within `graph-view.js`

Keep it a single component, but factor internal helpers for clarity and
testability:

- `_classifyEdges(edges)` → `{ semantic: [...], similarity: [...] }`
- `_buildColorMap(semanticEdges)` → `Map<connection_type, color>` (+ ordered
  list for the legend)
- `humanizeType(str)` / `formatAxis(array)` — pure string helpers
- `_renderNode(node, ctx, scale)` — canvas node drawing
- `_renderEdge(link, ctx, scale)` — canvas edge drawing
- `_renderLegend(colorMap, counts)` / `_renderStats(summary)` — DOM panels
- `_setTypeFilter(type | null)` — legend isolate/clear
- `_tooltip(...)` — hover inspect card

Existing methods kept: constructor, `_injectStyles`, `_build`, `_resize`,
`show`, `hide`, `_showHint`, `_hideHint`, `_load`, `_ensureGraph`, `_onNode`.

## Data flow

```
show(noteId)
  └─ _load(noteId)
       ├─ fetch /api/kb/:id/ego-graph
       ├─ guard: <2 nodes or 0 edges → _showHint(existing messages)
       ├─ _classifyEdges → semantic / similarity
       ├─ _buildColorMap(semantic)
       ├─ map nodes (degree, isCenter, label) + links (tier, color, width, meta)
       ├─ configure force-graph (bg, nodeCanvasObject, link styling, handlers)
       ├─ _renderLegend(...) + _renderStats(...)
       └─ zoomToFit
  click node → _onNode → onOpenNote(id) + _load(id)  (recenter, unchanged)
  click legend row → _setTypeFilter(type)            (new, view-only)
```

## Error handling

- Fetch failure / offline → existing behavior: keep `data = {nodes:[],edges:[]}`,
  fall through to the empty-state hint. No throw to caller.
- Render exception → existing `try/catch` around graph config logs and shows
  "Graph konnte nicht gerendert werden."
- Null/missing fields (`connection_type`, `relationship_axis`,
  `deep_explanation`, `reasons`, `content`, `created_at`) handled per-field with
  safe fallbacks; never assume Layer-2 data is present.

## Testing / verification

- **Manual (primary):** run the stack, open a note that has KB edges, switch to
  the Graph tab. Verify: semantic edges colored + labeled, legend lists types
  with counts, hover shows explanation, legend-row isolate works, similarity-only
  edges are dim, click-to-recenter still loads notes, close returns to editor.
- **Degradation:** open a note with only Layer-1 edges → legend shows only
  "Ähnlichkeit" + the build-Layer-2 note; graph still renders.
- **Empty states:** no note open, and note with no edges → existing hints.
- **Pure helpers:** `humanizeType`, `formatAxis`, `_classifyEdges`,
  `_buildColorMap` are deterministic and unit-testable in isolation if a JS test
  harness is available; otherwise verify via console/manual.
- **Regression guard:** Editor and Clusters tabs unaffected (no shared files
  touched); view switching in `main-focus.js` unchanged.

## Risks

- **Mostly Layer-1 data:** if few edges have `connection_type`, the color payoff
  is small for typical notes. Mitigated by graceful degradation + the prompt to
  build Layer-2.
- **Canvas perf:** custom `nodeCanvasObject` glow on large ego-graphs. Keep glow
  cheap (precomputed radial gradients / simple shadowBlur), avoid per-frame
  animation; ego-graphs are local neighborhoods (tens of nodes), not the full KB.
