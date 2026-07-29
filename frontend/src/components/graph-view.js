/**
 * GraphView — 3D knowledge graph (3d-force-graph + UnrealBloom).
 *
 * Ego mode: per-note neighbourhood from /api/kb/:id/ego-graph. Nodes coloured
 * by cluster, edges by semantic connection_type. Clicking a node recenters and
 * loads that note. Labels appear on hover only.
 */
import ForceGraph3D from "3d-force-graph";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import {
  classifyEdges, buildColorMap, summarize, humanizeType, SIMILARITY_COLOR,
} from "./graph-semantics.js";
import { clusterColor, CENTER_COLOR } from "./cluster-colors.js";
import { NodeHoverCard, deriveTitle } from "./node-hover-card.js";

let stylesInjected = false;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const hexToRgba = (hex, a) => {
  const h = String(hex).replace("#", "");
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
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
      background:radial-gradient(1100px 700px at 70% -10%,rgba(var(--accent-rgb),.12),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(var(--accent-rgb),.10),transparent 55%),var(--primary-dark)}
    .gv-overlay.gv-on{display:flex}
    .gv-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;
      border-bottom:1px solid var(--border-subtle);flex-shrink:0;gap:14px}
    .gv-title{font-size:1.05rem;font-weight:700;color:var(--text-primary);white-space:nowrap}
    .gv-sub{font-size:12px;color:var(--text-muted);margin-left:10px;font-weight:400}
    .gv-close{width:34px;height:34px;border-radius:8px;background:var(--surface-glass-hover);
      border:1px solid var(--border-subtle);color:var(--text-secondary);font-size:15px;cursor:pointer}
    .gv-close:hover{background:rgba(var(--surface-rgb),.12);color:var(--text-primary)}
    .gv-canvas{flex:1;position:relative;min-height:0}
    .gv-hint{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      color:var(--text-muted);font-size:14px;text-align:center;padding:24px;z-index:2;pointer-events:none}
    .gv-panel{position:absolute;background:rgba(var(--panel-rgb),.82);border:1px solid var(--border-subtle);
      border-radius:10px;backdrop-filter:blur(8px);box-shadow:0 8px 32px rgba(0,0,0,.45);z-index:3}
    .gv-stats{left:16px;bottom:16px;display:flex;gap:18px;padding:12px 16px}
    .gv-stat .n{font-size:20px;font-weight:800;color:var(--text-primary);line-height:1}
    .gv-stat .k{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted);margin-top:4px}
    .gv-legend{right:16px;bottom:16px;max-width:280px;padding:10px 12px;max-height:46vh;overflow:auto}
    .gv-legend h4{font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:var(--text-muted);margin:0 0 8px;font-weight:700}
    .gv-legend-row{display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:6px;cursor:pointer;
      font-size:12.5px;color:var(--text-secondary);transition:background .12s}
    .gv-legend-row:hover{background:rgba(var(--surface-rgb),.06)}
    .gv-legend-row.on{background:rgba(var(--surface-rgb),.10)}
    .gv-legend-row i{width:9px;height:9px;border-radius:99px;flex-shrink:0}
    .gv-legend-row .lbl{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .gv-legend-row .cnt{color:var(--text-muted);font-variant-numeric:tabular-nums}
    .gv-legend-row.sim i{background:${SIMILARITY_COLOR};opacity:.7}
    .gv-legend-note{font-size:11px;color:var(--text-muted);margin-top:8px;line-height:1.4}`;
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
    // Docked glass HUD (top right): fills on node/edge hover, keeps the last
    // hovered item so the panel stays calm while the camera moves.
    this.hud = new NodeHoverCard({ mode: "dock", host: this.canvasEl, hint: "Klick öffnet die Notiz" });
    this.hud.clear();
    this.overlay.querySelector("#gvClose").addEventListener("click", () => {
      this.hide();
      if (this.onClose) this.onClose();
    });
    window.addEventListener("resize", () => this._resize());
    window.addEventListener("agentic:themechange", () => this._applyCanvasTheme());
  }

  // The 3D canvas background is a one-time WebGL call (not CSS), so the theme
  // switch can't reach it via the stylesheet cascade — re-read the resolved
  // --primary-dark token and re-apply it whenever the theme changes.
  _applyCanvasTheme() {
    if (!this.graph) return;
    const bg = getComputedStyle(document.documentElement).getPropertyValue("--primary-dark").trim();
    if (bg) this.graph.backgroundColor(bg);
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
    await this._loadEgo(noteId);
  }

  hide() { this.overlay.classList.remove("gv-on"); }

  _showHint(msg) { if (this.hintEl) { this.hintEl.textContent = msg; this.hintEl.style.display = "flex"; } }
  _hideHint() { if (this.hintEl) this.hintEl.style.display = "none"; }
  _hidePanels() {
    if (this.statsEl) this.statsEl.style.display = "none";
    if (this.legendEl) this.legendEl.style.display = "none";
    if (this.hud) this.hud.clear();
  }

  _ensureGraph() {
    if (this.graph) return;
    const bg = getComputedStyle(document.documentElement).getPropertyValue("--primary-dark").trim() || "#05060a";
    this.graph = ForceGraph3D()(this.canvasEl)
      .backgroundColor(bg)
      .showNavInfo(false)
      .nodeRelSize(4)
      .nodeOpacity(0.95)
      .nodeLabel(() => "") // default cursor tooltip replaced by the glass HUD
      .onNodeHover((n) => this._onHoverNode(n))
      .onLinkHover((l) => this._onHoverLink(l))
      .onNodeClick((n) => this._onNode(n));
    this._enableBloom();
  }

  _enableBloom() {
    try {
      const composer = this.graph.postProcessingComposer();
      const bloom = new UnrealBloomPass(undefined, 1.6, 0.5, 0.2);
      composer.addPass(bloom);
    } catch (e) {
      console.warn("GraphView: bloom unavailable, continuing without it:", e);
    }
  }

  async _loadEgo(noteId) {
    this.centerId = noteId;
    this._typeFilter = null;
    let data = { nodes: [], edges: [] };
    try {
      const res = await fetch(`${this.apiBase}/api/kb/${noteId}/ego-graph`);
      if (res.ok) data = await res.json();
    } catch (_) { /* offline */ }

    const nodes = data.nodes || [];
    const edges = data.edges || [];
    if (nodes.length < 2 || edges.length === 0) {
      this._showHint("Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen).");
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
      label: deriveTitle(n.content, 60),
      content: n.content || "",
      summary: n.summary || null,
      intent: n.intent || null,
      tags: Array.isArray(n.tags) ? n.tags : [],
      createdAt: n.created_at || null,
      isCenter: n.id === noteId,
      cluster: n.cluster_id ?? null,
      degree: degree.get(n.id) || 0,
    }));
    const links = edges.map((e) => {
      const isSemantic = !!e.connection_type;
      return {
        source: e.source, target: e.target, w: e.weight || 0, type: e.connection_type || null,
        color: isSemantic ? (colorOf.get(e.connection_type) || SIMILARITY_COLOR) : SIMILARITY_COLOR,
        isSemantic, axis: e.relationship_axis || null, explanation: e.deep_explanation || "",
        reasons: Array.isArray(e.reasons) ? e.reasons : [],
      };
    });

    // Per node: the most meaningful connection for the HUD — prefer the edge to
    // the center note, then higher weight. Plain data only (graphData() mutates
    // link source/target into object refs afterwards).
    this._nodeTitle = new Map(gnodes.map((g) => [g.id, g.label]));
    this._connOf = new Map();
    for (const l of links) {
      for (const [self, other] of [[l.source, l.target], [l.target, l.source]]) {
        const cand = {
          weight: l.w, type: l.type, axis: l.axis, explanation: l.explanation,
          reasons: l.reasons, toCenter: other === noteId, otherId: other,
        };
        const cur = this._connOf.get(self);
        if (!cur || (cand.toCenter && !cur.toCenter) ||
            (cand.toCenter === cur.toCenter && cand.weight > cur.weight)) {
          this._connOf.set(self, cand);
        }
      }
    }

    if (this.subEl) this.subEl.textContent = `${gnodes.length} Knoten · ${links.length} Kanten`;
    this._renderStats(summary);
    this._renderLegend(legend, similarity.length);

    try {
      this._ensureGraph();
      this.graph
        .nodeColor((n) => (n.isCenter ? CENTER_COLOR : clusterColor(n.cluster)))
        .nodeVal((n) => (n.isCenter ? 10 : 3 + Math.min(n.degree, 8)))
        .linkColor((l) => this._linkColor(l))
        .linkWidth((l) => this._linkWidth(l))
        .linkOpacity(0.5)
        .width(this.canvasEl.clientWidth)
        .height(this.canvasEl.clientHeight)
        .graphData({ nodes: gnodes, links });
      this.hud.setEmpty("Über Knoten oder Kanten hovern für Details");
      setTimeout(() => { try { this.graph.zoomToFit(600, 80); } catch (_) {} }, 500);
    } catch (err) {
      console.error("GraphView render failed:", err);
      this._showHint("Graph konnte nicht gerendert werden.");
    }
  }

  _linkColor(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(120,130,145,0.05)";
    if (l.isSemantic) return hexToRgba(l.color, 0.85);
    return "rgba(91,101,115,0.3)";
  }

  _linkWidth(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return 0.2;
    const base = l.isSemantic ? 0.8 : 0.3;
    return base + (l.w / this._maxW) * (l.isSemantic ? 1.6 : 0.8);
  }

  _onHoverNode(n) {
    this.canvasEl.style.cursor = n ? "pointer" : "";
    if (!n) return; // keep the last card visible — calmer than flicker on/off
    const conn = n.isCenter ? null : this._connOf?.get(n.id);
    this.hud.show({
      title: n.label,
      content: n.content,
      summary: n.summary,
      tags: n.tags,
      intent: n.isCenter ? "Aktuelle Notiz" : n.intent,
      createdAt: n.createdAt,
      clusterId: n.cluster,
      accentColor: n.isCenter ? CENTER_COLOR : clusterColor(n.cluster),
      connection: conn
        ? {
            label: conn.toCenter ? "Zur aktuellen Notiz" : "Stärkste Verbindung",
            weight: conn.weight,
            type: conn.type ? humanizeType(conn.type) : null,
            axis: conn.axis,
            explanation: conn.explanation,
            reasons: conn.reasons,
          }
        : null,
    });
  }

  _onHoverLink(l) {
    if (!l) return;
    const idOf = (x) => (typeof x === "object" && x !== null ? x.id : x);
    const a = this._nodeTitle?.get(idOf(l.source)) || "Notiz";
    const b = this._nodeTitle?.get(idOf(l.target)) || "Notiz";
    this.hud.show({
      title: `${a} ⟷ ${b}`,
      accentColor: l.isSemantic ? l.color : SIMILARITY_COLOR,
      connection: {
        label: l.isSemantic ? "Semantische Kante" : "Ähnlichkeit",
        weight: l.w,
        type: l.type ? humanizeType(l.type) : null,
        axis: l.axis,
        explanation: l.explanation,
        reasons: l.reasons,
      },
    });
  }

  _renderStats(summary) {
    if (!this.statsEl) return;
    const cell = (n, k) => `<div class="gv-stat"><div class="n">${n}</div><div class="k">${k}</div></div>`;
    this.statsEl.innerHTML =
      cell(summary.nodes, "Knoten") + cell(summary.edges, "Kanten") +
      cell(summary.semanticCount, "Semantisch") + cell(summary.typeCount, "Typen");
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
        if (t === "__similarity__") return;
        this._setTypeFilter(this._typeFilter === t ? null : t);
      });
    });
  }

  _setTypeFilter(type) {
    this._typeFilter = type;
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) =>
      el.classList.toggle("on", el.dataset.type === type));
    this._refresh();
  }

  // Re-setting a styling accessor re-applies link materials (3d-force-graph
  // renders continuously, so the change is picked up on the next frame).
  _refresh() { if (this.graph) this.graph.linkColor(this.graph.linkColor()); }

  _onNode(n) {
    if (!n) return;
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (n.id !== this.centerId) this._loadEgo(n.id);
  }
}

export default GraphView;
