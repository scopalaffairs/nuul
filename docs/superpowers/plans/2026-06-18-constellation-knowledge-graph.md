# Constellation Knowledge Graph Implementation Plan

> **STATUS: **COMPLETED IN PART, THEN SUPERSEDED (2026-06).** The pure module survived and is live (`frontend/src/components/graph-semantics.js`, imported by `graph-view.js`), as did the legend and isolate concepts. The canvas rendering this plan was written for was replaced twice — first by the 3D connectome, then by the current 2D SVG graph.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Graph tab's connections legible by surfacing the per-edge semantics the ego-graph API already returns (`connection_type`, `relationship_axis`, `deep_explanation`, `reasons`), restyled into a constellation aesthetic.

**Architecture:** Extract the pure data logic (edge classification, dynamic color assignment, label humanization, summary counts) into a new, unit-tested module `graph-semantics.js`. Rewrite the existing `GraphView` component to consume it: color/label/explain edges, add legend + stats glass panels with a click-to-isolate filter, then layer on glowing-star node rendering and a space background. Frontend-only; the backend, the endpoint, and the `GraphView` public API are unchanged.

**Tech Stack:** Vanilla ES modules, `force-graph@^1.43.5` (2D canvas, already a dependency), Vite, `vitest` (new **dev-only** dependency for unit tests).

## Global Constraints

- **Only these files may be created/modified:** `frontend/src/components/graph-semantics.js` (new), `frontend/src/components/graph-semantics.test.js` (new), `frontend/src/components/graph-view.js` (rewrite), `frontend/package.json` (add devDep + test script). No other file changes.
- **No backend change.** Same endpoint `GET /api/kb/:id/ego-graph`, same response shape.
- **No new runtime dependency.** Keep `force-graph`. `vitest` is `devDependencies` only.
- **Do not touch** the Editor or Clusters views, `index.html`, or `main-focus.js`.
- **Preserve `GraphView`'s public API and behavior exactly:** constructor `({ apiBase = "", onOpenNote = null })`, methods `show(noteId)`, `hide()`, settable `onClose`, window-resize handling, and click-to-recenter (clicking a node calls `onOpenNote(id)` then reloads the ego-graph centered on that node).
- **Preserve empty/edge states** with their existing German copy: no note open → "Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz."; note with <2 nodes or 0 edges → "Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen)."
- **`connection_type` is open-vocabulary** (creative snake_case, nullable). Colors are assigned dynamically per render, never hardcoded per type.
- All Layer-2 fields (`connection_type`, `relationship_axis`, `deep_explanation`, `deep_analysis_weight`) and `reasons`/`content`/`created_at` are **nullable** — handle missing values with safe fallbacks.

---

## File Structure

- `frontend/src/components/graph-semantics.js` — **pure** helpers, no DOM / no force-graph import. Exports: `TYPE_PALETTE`, `SIMILARITY_COLOR`, `OVERFLOW_COLOR`, `humanizeType`, `formatAxis`, `classifyEdges`, `buildColorMap`, `summarize`. Unit-tested.
- `frontend/src/components/graph-semantics.test.js` — vitest unit tests for the above.
- `frontend/src/components/graph-view.js` — the component. Imports from `graph-semantics.js`. Owns fetch, force-graph config, DOM panels, canvas rendering, interactions. Verified manually.
- `frontend/package.json` — `devDependencies.vitest` + `scripts.test`.

---

## Task 1: Pure semantics module (`graph-semantics.js`)

**Files:**
- Create: `frontend/src/components/graph-semantics.js`
- Test: `frontend/src/components/graph-semantics.test.js`
- Modify: `frontend/package.json` (add `vitest` devDep + `test` script)

**Interfaces:**
- Consumes: nothing (leaf module).
- Produces (relied on by Task 2):
  - `TYPE_PALETTE: string[]` (8 hex colors)
  - `SIMILARITY_COLOR: string`, `OVERFLOW_COLOR: string` (hex)
  - `humanizeType(type: string|null): string`
  - `formatAxis(axis: string[]|null): string`
  - `classifyEdges(edges: object[]|null): { semantic: object[], similarity: object[] }`
  - `buildColorMap(semanticEdges: object[]): { colorOf: Map<string,string>, legend: Array<{type:string,label:string,count:number,color:string}> }`
  - `summarize(nodes: object[], semantic: object[], similarity: object[]): { nodes:number, edges:number, semanticCount:number, typeCount:number }`

- [ ] **Step 1: Add vitest dev dependency and test script**

Edit `frontend/package.json` — add a `test` script and a `vitest` devDependency:

```json
  "scripts": {
        "dev": "vite",
        "build": "vite build",
        "preview": "vite preview",
        "serve": "vite preview --port 4173",
        "test": "vitest run"
    },
    "devDependencies": {
        "vite": "^5.0.0",
        "vitest": "^2.1.0"
    },
```

Then install it (host shell, in `frontend/`):

Run: `npm install`
Expected: `vitest` appears under `node_modules/.bin/`. (If the environment is offline, install when network is available — vitest is required for this task's tests.)

- [ ] **Step 2: Write the failing tests**

Create `frontend/src/components/graph-semantics.test.js`:

```js
import { describe, it, expect } from "vitest";
import {
  humanizeType,
  formatAxis,
  classifyEdges,
  buildColorMap,
  summarize,
  TYPE_PALETTE,
  OVERFLOW_COLOR,
} from "./graph-semantics.js";

describe("humanizeType", () => {
  it("title-cases snake_case words", () => {
    expect(humanizeType("aspiration_to_action")).toBe("Aspiration To Action");
    expect(humanizeType("wound-to-recovery")).toBe("Wound To Recovery");
  });
  it("returns empty string for falsy input", () => {
    expect(humanizeType(null)).toBe("");
    expect(humanizeType("")).toBe("");
  });
});

describe("formatAxis", () => {
  it("joins parts with an arrow", () => {
    expect(formatAxis(["trauma", "healing"])).toBe("trauma → healing");
  });
  it("handles empty arrays and non-arrays", () => {
    expect(formatAxis([])).toBe("");
    expect(formatAxis(null)).toBe("");
    expect(formatAxis(["only"])).toBe("only");
  });
});

describe("classifyEdges", () => {
  it("splits edges by presence of connection_type", () => {
    const edges = [
      { source: "a", target: "b", connection_type: "x" },
      { source: "a", target: "c", weight: 0.3 },
    ];
    const { semantic, similarity } = classifyEdges(edges);
    expect(semantic).toHaveLength(1);
    expect(similarity).toHaveLength(1);
    expect(semantic[0].connection_type).toBe("x");
  });
  it("handles empty / undefined input", () => {
    expect(classifyEdges([])).toEqual({ semantic: [], similarity: [] });
    expect(classifyEdges(undefined)).toEqual({ semantic: [], similarity: [] });
  });
});

describe("buildColorMap", () => {
  it("orders by count desc then alpha and assigns palette slots", () => {
    const edges = [
      { connection_type: "beta" },
      { connection_type: "alpha" },
      { connection_type: "alpha" },
    ];
    const { colorOf, legend } = buildColorMap(edges);
    expect(legend.map((l) => l.type)).toEqual(["alpha", "beta"]);
    expect(legend[0].count).toBe(2);
    expect(legend[0].label).toBe("Alpha");
    expect(colorOf.get("alpha")).toBe(TYPE_PALETTE[0]);
    expect(colorOf.get("beta")).toBe(TYPE_PALETTE[1]);
  });
  it("uses the overflow color beyond the palette size", () => {
    const edges = TYPE_PALETTE.map((_, i) => ({ connection_type: `t${i}` }));
    edges.push({ connection_type: "zzz_overflow" });
    const { colorOf } = buildColorMap(edges);
    expect(colorOf.get("zzz_overflow")).toBe(OVERFLOW_COLOR);
  });
});

describe("summarize", () => {
  it("counts nodes, total edges, semantic edges, and distinct types", () => {
    const nodes = [{ id: "a" }, { id: "b" }, { id: "c" }];
    const semantic = [
      { connection_type: "x" },
      { connection_type: "x" },
      { connection_type: "y" },
    ];
    const similarity = [{ weight: 0.2 }];
    expect(summarize(nodes, semantic, similarity)).toEqual({
      nodes: 3,
      edges: 4,
      semanticCount: 3,
      typeCount: 2,
    });
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run (in `frontend/`): `npx vitest run src/components/graph-semantics.test.js`
Expected: FAIL — `Failed to resolve import "./graph-semantics.js"` (module does not exist yet).

- [ ] **Step 4: Implement the module**

Create `frontend/src/components/graph-semantics.js`:

```js
/**
 * Pure helpers for the constellation knowledge graph.
 * No DOM and no force-graph import — safe to unit test in plain node.
 */

// Legible palette drawn from the app's existing color tokens.
export const TYPE_PALETTE = [
  "#a78bfa", // violet
  "#06b6d4", // cyan
  "#22c55e", // green
  "#f59e0b", // amber
  "#f472b6", // rose
  "#2dd4bf", // teal
  "#818cf8", // indigo
  "#a3e635", // lime
];

// Dim grey-blue for Layer-1-only ("similarity") edges.
export const SIMILARITY_COLOR = "#5b6573";

// Neutral hue for connection types beyond the palette size.
export const OVERFLOW_COLOR = "#94a3b8";

/** snake_case / kebab-case → Title Case words. "aspiration_to_action" → "Aspiration To Action". */
export function humanizeType(type) {
  if (!type) return "";
  return String(type)
    .replace(/[_-]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/** ["trauma","healing"] → "trauma → healing". Empty / non-array → "". */
export function formatAxis(axis) {
  if (!Array.isArray(axis)) return "";
  return axis
    .filter((p) => p != null && String(p).trim() !== "")
    .join(" → ");
}

/** Partition edges by presence of a truthy connection_type. */
export function classifyEdges(edges) {
  const semantic = [];
  const similarity = [];
  for (const e of edges || []) {
    if (e && e.connection_type) semantic.push(e);
    else similarity.push(e);
  }
  return { semantic, similarity };
}

/**
 * Assign a stable color to each distinct connection_type.
 * Order: descending count, ties broken alphabetically.
 * Returns { colorOf: Map<type,hex>, legend: [{type,label,count,color}] }.
 */
export function buildColorMap(semanticEdges) {
  const counts = new Map();
  for (const e of semanticEdges || []) {
    counts.set(e.connection_type, (counts.get(e.connection_type) || 0) + 1);
  }
  const ordered = [...counts.entries()].sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0])
  );
  const colorOf = new Map();
  const legend = ordered.map(([type, count], i) => {
    const color = i < TYPE_PALETTE.length ? TYPE_PALETTE[i] : OVERFLOW_COLOR;
    colorOf.set(type, color);
    return { type, label: humanizeType(type), count, color };
  });
  return { colorOf, legend };
}

/** Top-line counts for the stats panel. */
export function summarize(nodes, semantic, similarity) {
  const typeCount = new Set((semantic || []).map((e) => e.connection_type)).size;
  return {
    nodes: (nodes || []).length,
    edges: (semantic || []).length + (similarity || []).length,
    semanticCount: (semantic || []).length,
    typeCount,
  };
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run (in `frontend/`): `npx vitest run src/components/graph-semantics.test.js`
Expected: PASS — all 5 describe blocks green (10 assertions).

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/components/graph-semantics.js frontend/src/components/graph-semantics.test.js
git commit -m "feat(graph): pure semantics module for constellation graph

Edge classification, dynamic color assignment, label humanization and
summary counts as a unit-tested pure module. Adds vitest (dev-only).

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 2: Wire semantics into `GraphView` — colored edges, legend, stats, tooltip, filter

**Files:**
- Modify: `frontend/src/components/graph-view.js` (full rewrite; preserves public API)

**Interfaces:**
- Consumes (from Task 1): `classifyEdges`, `buildColorMap`, `summarize`, `humanizeType`, `formatAxis`, `SIMILARITY_COLOR`.
- Produces: unchanged public API — `new GraphView({ apiBase, onOpenNote })`, `show(noteId)`, `hide()`, `onClose`. Internal methods Task 3 edits: `_renderNode` is NOT yet present (Task 2 uses force-graph's built-in `nodeColor`/`nodeVal`); the `_load` method configures the graph via a chained force-graph call that Task 3 will extend.

This task delivers a **functionally complete** improvement: edges colored and labeled by connection type, a working legend with counts and click-to-isolate, a stats panel, and hover tooltips. Node glow + space background come in Task 3. There are no unit tests for canvas/DOM; verification is the manual checklist in Step 4.

- [ ] **Step 1: Replace the file contents**

Overwrite `frontend/src/components/graph-view.js` with:

```js
/**
 * GraphView - full-screen interactive knowledge graph (force-graph)
 *
 * Fed by the per-note ego-graph endpoint (/api/kb/:id/ego-graph). Clicking a
 * node recenters the graph on it and loads that note in the editor.
 *
 * Edges are colored by their semantic connection_type (Layer-2 deep analysis);
 * Layer-1 similarity-only edges are dimmed. A legend + stats panel surface the
 * connection types present in the current neighborhood.
 */

import ForceGraph from "force-graph";
import {
  classifyEdges,
  buildColorMap,
  summarize,
  humanizeType,
  formatAxis,
  SIMILARITY_COLOR,
} from "./graph-semantics.js";

let stylesInjected = false;

const esc = (s) =>
  String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

const hexToRgba = (hex, a) => {
  const h = String(hex).replace("#", "");
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
};

export class GraphView {
  constructor({ apiBase = "", onOpenNote = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onClose = null;
    this.graph = null;
    this.centerId = null;
    this._typeFilter = null;
    this._maxW = 1;
    this._injectStyles();
    this._build();
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    .gv-overlay{position:fixed;inset:0;z-index:9000;display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(139,92,246,.10),transparent 60%),#0a0b0d}
    .gv-overlay.gv-on{display:flex}
    .gv-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;
      border-bottom:1px solid rgba(255,255,255,.08);flex-shrink:0}
    .gv-title{font-size:1.05rem;font-weight:700;color:#f8fafc}
    .gv-sub{font-size:12px;color:#8b95a5;margin-left:10px;font-weight:400}
    .gv-close{width:34px;height:34px;border-radius:8px;background:rgba(255,255,255,.06);
      border:1px solid rgba(255,255,255,.1);color:#cbd5e1;font-size:15px;cursor:pointer}
    .gv-close:hover{background:rgba(255,255,255,.12);color:#fff}
    .gv-canvas{flex:1;position:relative;min-height:0}
    .gv-hint{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      color:#8b95a5;font-size:14px;text-align:center;padding:24px}
    .gv-panel{position:absolute;background:rgba(20,22,28,.82);border:1px solid rgba(255,255,255,.1);
      border-radius:10px;backdrop-filter:blur(8px);box-shadow:0 8px 32px rgba(0,0,0,.45)}
    .gv-stats{left:16px;bottom:16px;display:flex;gap:18px;padding:12px 16px}
    .gv-stat .n{font-size:20px;font-weight:800;color:#f8fafc;line-height:1}
    .gv-stat .k{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:#8b95a5;margin-top:4px}
    .gv-legend{right:16px;bottom:16px;max-width:280px;padding:10px 12px;max-height:46vh;overflow:auto}
    .gv-legend h4{font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:#8b95a5;
      margin:0 0 8px;font-weight:700}
    .gv-legend-row{display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:6px;
      cursor:pointer;font-size:12.5px;color:#cbd5e1;transition:background .12s}
    .gv-legend-row:hover{background:rgba(255,255,255,.06)}
    .gv-legend-row.on{background:rgba(255,255,255,.10)}
    .gv-legend-row i{width:9px;height:9px;border-radius:99px;flex-shrink:0}
    .gv-legend-row .lbl{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .gv-legend-row .cnt{color:#8b95a5;font-variant-numeric:tabular-nums}
    .gv-legend-row.sim i{background:${SIMILARITY_COLOR};opacity:.7}
    .gv-legend-note{font-size:11px;color:#5b6573;margin-top:8px;line-height:1.4}`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.overlay = document.createElement("div");
    this.overlay.className = "gv-overlay";
    this.overlay.innerHTML = `
      <div class="gv-head">
        <div class="gv-title">⟢ Knowledge Graph <span class="gv-sub" id="gvSub"></span></div>
        <button class="gv-close" id="gvClose" aria-label="Schließen">✕</button>
      </div>
      <div class="gv-canvas" id="gvCanvas">
        <div class="gv-hint" id="gvHint">Öffne oder speichere eine Notiz (und baue KB-Edges), um den Graphen zu sehen.</div>
        <div class="gv-panel gv-stats" id="gvStats" style="display:none"></div>
        <div class="gv-panel gv-legend" id="gvLegend" style="display:none"></div>
      </div>`;
    document.body.appendChild(this.overlay);
    this.canvasEl = this.overlay.querySelector("#gvCanvas");
    this.hintEl = this.overlay.querySelector("#gvHint");
    this.subEl = this.overlay.querySelector("#gvSub");
    this.statsEl = this.overlay.querySelector("#gvStats");
    this.legendEl = this.overlay.querySelector("#gvLegend");
    this.overlay.querySelector("#gvClose").addEventListener("click", () => {
      this.hide();
      if (this.onClose) this.onClose();
    });
    window.addEventListener("resize", () => this._resize());
  }

  _resize() {
    if (this.graph && this.overlay.classList.contains("gv-on")) {
      this.graph.width(this.canvasEl.clientWidth).height(this.canvasEl.clientHeight);
    }
  }

  async show(noteId) {
    this.overlay.classList.add("gv-on");
    if (!noteId) {
      this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz.");
      this._hidePanels();
      return;
    }
    await this._load(noteId);
  }

  hide() {
    this.overlay.classList.remove("gv-on");
  }

  _showHint(msg) {
    if (this.hintEl) {
      this.hintEl.textContent = msg;
      this.hintEl.style.display = "flex";
    }
  }

  _hideHint() {
    if (this.hintEl) this.hintEl.style.display = "none";
  }

  _hidePanels() {
    if (this.statsEl) this.statsEl.style.display = "none";
    if (this.legendEl) this.legendEl.style.display = "none";
  }

  async _load(noteId) {
    this.centerId = noteId;
    this._typeFilter = null;
    let data = { nodes: [], edges: [] };
    try {
      const res = await fetch(`${this.apiBase}/api/kb/${noteId}/ego-graph`);
      if (res.ok) data = await res.json();
    } catch (_) {
      /* offline / no edges */
    }

    const nodes = data.nodes || [];
    const edges = data.edges || [];
    if (nodes.length < 2 || edges.length === 0) {
      this._showHint(
        "Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen)."
      );
      this._hidePanels();
      return;
    }
    this._hideHint();

    const { semantic, similarity } = classifyEdges(edges);
    const { colorOf, legend } = buildColorMap(semantic);
    const summary = summarize(nodes, semantic, similarity);

    const degree = new Map();
    for (const e of edges) {
      degree.set(e.source, (degree.get(e.source) || 0) + 1);
      degree.set(e.target, (degree.get(e.target) || 0) + 1);
    }

    this._maxW = Math.max(...edges.map((e) => e.weight || 0), 0.0001);

    const gnodes = nodes.map((n) => ({
      id: n.id,
      label:
        (n.content || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 60) ||
        "Notiz",
      isCenter: n.id === noteId,
      degree: degree.get(n.id) || 0,
    }));
    const links = edges.map((e) => {
      const isSemantic = !!e.connection_type;
      return {
        source: e.source,
        target: e.target,
        w: e.weight || 0,
        type: e.connection_type || null,
        color: isSemantic ? colorOf.get(e.connection_type) || SIMILARITY_COLOR : SIMILARITY_COLOR,
        isSemantic,
        axis: formatAxis(e.relationship_axis),
        explanation: e.deep_explanation || "",
        reasons: Array.isArray(e.reasons) ? e.reasons : [],
      };
    });

    if (this.subEl) this.subEl.textContent = `${gnodes.length} Knoten · ${links.length} Kanten`;
    this._renderStats(summary);
    this._renderLegend(legend, similarity.length);

    try {
      this._ensureGraph();
      this.graph
        .backgroundColor("rgba(0,0,0,0)")
        .nodeLabel((n) => esc(n.label))
        .nodeColor((n) => (n.isCenter ? "#ede9fe" : "#3b82f6"))
        .nodeVal((n) => (n.isCenter ? 10 : 3 + Math.min(n.degree, 8)))
        .linkColor((l) => this._linkColor(l))
        .linkWidth((l) => this._linkWidth(l))
        .linkLineDash((l) => (l.isSemantic ? null : [2, 3]))
        .linkLabel((l) => this._linkTooltip(l))
        .onNodeClick((n) => this._onNode(n))
        .width(this.canvasEl.clientWidth)
        .height(this.canvasEl.clientHeight)
        .graphData({ nodes: gnodes, links });

      setTimeout(() => {
        try {
          this.graph.zoomToFit(450, 60);
        } catch (_) {}
      }, 350);
    } catch (err) {
      console.error("GraphView render failed:", err);
      this._showHint("Graph konnte nicht gerendert werden.");
    }
  }

  _linkColor(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(120,130,145,0.05)";
    if (l.isSemantic) return hexToRgba(l.color, 0.85);
    return "rgba(91,101,115,0.28)";
  }

  _linkWidth(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return 0.4;
    const base = l.isSemantic ? 1.4 : 0.5;
    return base + (l.w / this._maxW) * (l.isSemantic ? 2.2 : 1.2);
  }

  _linkTooltip(l) {
    if (l.isSemantic) {
      const out = [`<b>${esc(humanizeType(l.type))}</b>`];
      if (l.axis) out.push(`<span style="color:#a78bfa">${esc(l.axis)}</span>`);
      if (l.explanation)
        out.push(`<div style="max-width:280px;margin-top:4px">${esc(l.explanation)}</div>`);
      return out.join("<br>");
    }
    const reasons = l.reasons.length ? l.reasons.map(esc).join("<br>") : "Ähnlichkeit";
    return `<b>Ähnlichkeit</b><div style="max-width:280px;margin-top:4px">${reasons}</div>`;
  }

  _renderStats(summary) {
    if (!this.statsEl) return;
    const cell = (n, k) => `<div class="gv-stat"><div class="n">${n}</div><div class="k">${k}</div></div>`;
    this.statsEl.innerHTML =
      cell(summary.nodes, "Knoten") +
      cell(summary.edges, "Kanten") +
      cell(summary.semanticCount, "Semantisch") +
      cell(summary.typeCount, "Typen");
    this.statsEl.style.display = "flex";
  }

  _renderLegend(legend, similarityCount) {
    if (!this.legendEl) return;
    let html = `<h4>Verbindungstypen</h4>`;
    for (const row of legend) {
      const on = this._typeFilter === row.type ? " on" : "";
      html += `<div class="gv-legend-row${on}" data-type="${esc(row.type)}">
        <i style="background:${row.color}"></i>
        <span class="lbl">${esc(row.label)}</span>
        <span class="cnt">${row.count}</span></div>`;
    }
    if (similarityCount > 0) {
      html += `<div class="gv-legend-row sim" data-type="__similarity__">
        <i></i><span class="lbl">Ähnlichkeit</span><span class="cnt">${similarityCount}</span></div>`;
    }
    if (legend.length === 0) {
      html += `<div class="gv-legend-note">Noch keine semantischen Verbindungen. Baue Layer-2
        (Deep Analysis), um die Kanten nach Bedeutung einzufärben.</div>`;
    }
    this.legendEl.innerHTML = html;
    this.legendEl.style.display = "block";
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) => {
      el.addEventListener("click", () => {
        const t = el.dataset.type;
        if (t === "__similarity__") return; // similarity row is not a filter target
        this._setTypeFilter(this._typeFilter === t ? null : t);
      });
    });
  }

  _setTypeFilter(type) {
    this._typeFilter = type;
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) =>
      el.classList.toggle("on", el.dataset.type === type)
    );
    this._refresh();
  }

  // Re-setting a styling accessor triggers force-graph's notifyRedraw without
  // reheating the simulation (verified against force-graph@1.43.5 source).
  _refresh() {
    if (this.graph) this.graph.linkColor(this.graph.linkColor());
  }

  _ensureGraph() {
    if (this.graph) return;
    this.graph = ForceGraph()(this.canvasEl);
  }

  _onNode(n) {
    if (!n) return;
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (n.id !== this.centerId) this._load(n.id);
  }
}

export default GraphView;
```

- [ ] **Step 2: Build to confirm no import/syntax errors**

Run (in `frontend/`): `npx vite build`
Expected: build completes with no errors referencing `graph-view.js` or `graph-semantics.js`.

- [ ] **Step 3: Run the app**

Per project memory the app runs via the Docker stack (`docker compose up`); the frontend is served by Vite with hot reload. Start it however the stack is normally brought up, then open the app in a browser.

- [ ] **Step 4: Manual verification checklist**

Open a note that already has KB edges (build Layer-1, and ideally Layer-2 deep analysis, via ⌘K first if needed). Switch to the **Graph** tab. Confirm:

- [ ] Semantic edges (those with a `connection_type`) are drawn in distinct colors; similarity-only edges are thin, dim, and dashed.
- [ ] Bottom-right legend lists each connection type with its color swatch, humanized label, and count, plus a dim "Ähnlichkeit" row with the Layer-1 count.
- [ ] Bottom-left stats panel shows Knoten / Kanten / Semantisch / Typen counts.
- [ ] Hovering an edge shows a tooltip: semantic → humanized type + axis (`a → b`) + explanation; similarity → its `reasons`.
- [ ] Clicking a legend type row dims all other edges (isolate); clicking it again restores. The "Ähnlichkeit" row does not act as a filter.
- [ ] Clicking a node loads that note in the editor and recenters the graph (existing behavior intact).
- [ ] Closing (✕) returns to the editor view (existing `onClose` intact).
- [ ] **Degradation:** open a note whose edges have no `connection_type` → legend shows only the "Ähnlichkeit" row + the "Baue Layer-2" note; the graph still renders.
- [ ] **Empty states:** with no note open, and with a note that has no edges, the existing German hints appear and panels are hidden.
- [ ] Editor and Clusters tabs are unchanged.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/graph-view.js
git commit -m "feat(graph): color & explain edges by connection type + legend/stats

Surface connection_type / relationship_axis / deep_explanation / reasons
from the ego-graph response. Adds legend with click-to-isolate, stats
panel, and hover tooltips. Public GraphView API and empty states preserved.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 3: Constellation aesthetic — glowing-star nodes + space background

**Files:**
- Modify: `frontend/src/components/graph-view.js` (node rendering + background only)

**Interfaces:**
- Consumes (from Task 2): the `gnodes` shape `{ id, label, isCenter, degree }` and the chained force-graph configuration inside `_load`.
- Produces: a private `_renderNode(node, ctx, globalScale)` method and replaces the `.nodeColor(...).nodeVal(...)` calls with `.nodeCanvasObject(...)`. No public API change.

This task is a **purely visual** upgrade layered on Task 2's working graph: glowing star nodes via custom canvas rendering, a richer space background, and labels that appear only for the center node / on high zoom. Verified visually.

- [ ] **Step 1: Enrich the overlay background**

In `_injectStyles()`, replace the `.gv-overlay{...}` rule's `background:` value (add a second radial wash) so it reads:

```css
    .gv-overlay{position:fixed;inset:0;z-index:9000;display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(139,92,246,.12),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(59,130,246,.10),transparent 55%),#08090c}
```

- [ ] **Step 2: Add the `_renderNode` method**

Add this method to the `GraphView` class (e.g. directly after `_linkWidth`):

```js
  // Glowing-star node renderer. Center note is brightest/largest; neighbors
  // scale with degree. Labels show only for the center or at high zoom.
  _renderNode(node, ctx, globalScale) {
    const r = node.isCenter ? 7 : 2.5 + Math.min(node.degree, 8) * 0.7;
    const core = node.isCenter ? "#f5f3ff" : "#bcd2ff";
    const glow = node.isCenter ? "rgba(167,139,250,0.95)" : "rgba(96,165,250,0.75)";

    const halo = ctx.createRadialGradient(node.x, node.y, 0, node.x, node.y, r * 3.2);
    halo.addColorStop(0, glow);
    halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(node.x, node.y, r * 3.2, 0, 2 * Math.PI);
    ctx.fill();

    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
    ctx.fill();

    if (node.isCenter) {
      ctx.strokeStyle = "rgba(167,139,250,0.55)";
      ctx.lineWidth = 1.2 / globalScale;
      ctx.beginPath();
      ctx.arc(node.x, node.y, r + 4, 0, 2 * Math.PI);
      ctx.stroke();
    }

    if (node.isCenter || globalScale > 2.2) {
      const fontSize = Math.max(10, 11 / globalScale);
      ctx.font = `${fontSize}px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillStyle = node.isCenter ? "#e9e6ff" : "#9fb0c8";
      const label = node.label.length > 28 ? node.label.slice(0, 27) + "…" : node.label;
      ctx.fillText(label, node.x, node.y + r * 3.4);
    }
  }
```

- [ ] **Step 3: Use the custom renderer in `_load`**

In `_load`, in the chained force-graph configuration, **remove** these two lines:

```js
        .nodeColor((n) => (n.isCenter ? "#ede9fe" : "#3b82f6"))
        .nodeVal((n) => (n.isCenter ? 10 : 3 + Math.min(n.degree, 8)))
```

and **replace** them with:

```js
        .nodeCanvasObject((n, ctx, scale) => this._renderNode(n, ctx, scale))
        .nodePointerAreaPaint((n, color, ctx) => {
          const r = n.isCenter ? 9 : 4 + Math.min(n.degree, 8) * 0.7;
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(n.x, n.y, r, 0, 2 * Math.PI);
          ctx.fill();
        })
```

(`nodePointerAreaPaint` keeps node click/hover hit-testing accurate now that nodes are custom-drawn. Keep `.nodeLabel(...)` — it provides the node hover tooltip.)

- [ ] **Step 4: Build to confirm no syntax errors**

Run (in `frontend/`): `npx vite build`
Expected: build completes with no errors.

- [ ] **Step 5: Manual visual verification**

Reload the app, open a note with edges, switch to the Graph tab. Confirm:

- [ ] Nodes render as soft glowing "stars"; the center note is the brightest/largest with a halo ring.
- [ ] Neighbor nodes vary in size with their connection count.
- [ ] The background is a dark space gradient (violet top-right, blue bottom-left).
- [ ] Node labels are hidden by default, appear for the center node, and fade in when zoomed in close.
- [ ] Clicking a node still recenters/loads it; hovering a node still shows its content tooltip; edge colors, legend, stats, tooltips, and the isolate filter from Task 2 all still work.
- [ ] Editor and Clusters tabs remain unchanged.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/graph-view.js
git commit -m "feat(graph): constellation styling — glowing-star nodes + space bg

Custom canvas node rendering (glow + halo for the center note, degree-scaled
neighbors), enriched space-gradient background, and zoom-aware labels.

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Self-Review Notes

- **Spec coverage:** edge classification (Task 1 `classifyEdges`, Task 2 link mapping); dynamic color map (Task 1 `buildColorMap`); humanization (Task 1 `humanizeType`/`formatAxis`); semantic vs similarity rendering + tooltip (Task 2); legend with counts + isolate filter (Task 2); stats panel (Task 2); constellation nodes + background (Task 3); graceful degradation (Task 2 legend note + Step-4 check); empty states preserved (Task 2 `show`/`_load`); public API + recenter preserved (Task 2, asserted in checklist). All spec sections map to a task.
- **No placeholders:** every code step contains full code; every run step has an exact command + expected result.
- **Type consistency:** `gnodes` fields (`id`, `label`, `isCenter`, `degree`) defined in Task 2 are exactly those consumed by `_renderNode` in Task 3; link fields (`type`, `isSemantic`, `w`, `color`, `axis`, `explanation`, `reasons`) defined in Task 2 `_load` are used consistently by `_linkColor`/`_linkWidth`/`_linkTooltip`; semantics exports match imports in Task 2.
