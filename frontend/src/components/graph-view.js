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
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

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
      background:radial-gradient(1100px 700px at 70% -10%,rgba(139,92,246,.12),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(59,130,246,.10),transparent 55%),#08090c}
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
        .nodeCanvasObject((n, ctx, scale) => this._renderNode(n, ctx, scale))
        .nodePointerAreaPaint((n, color, ctx) => {
          const r = n.isCenter ? 9 : 4 + Math.min(n.degree, 8) * 0.7;
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(n.x, n.y, r, 0, 2 * Math.PI);
          ctx.fill();
        })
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

  // Glowing-star node renderer. Center note is brightest/largest; neighbors
  // scale with degree. Labels show only for the center or at high zoom.
  _renderNode(node, ctx, globalScale) {
    // Force-graph assigns x/y a tick after graphData is set; skip drawing
    // until then so createRadialGradient never gets a non-finite value.
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) return;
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
      const label = (node.label || "");
      const text = label.length > 28 ? label.slice(0, 27) + "…" : label;
      ctx.fillText(text, node.x, node.y + r * 3.4);
    }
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
