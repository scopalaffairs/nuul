/**
 * GraphView — 2D force-directed knowledge graph (d3-force + SVG).
 *
 * Ego mode: per-note neighbourhood from /api/kb/:id/ego-graph. Nodes coloured
 * by cluster, edges by semantic connection_type. Clicking a node recenters and
 * loads that note. Every node carries a floating caption (short excerpt), same
 * idea as the mini ego-graph under Kontext > "Nachbarschaft dieser Notiz" — this
 * view is effectively that widget's full-screen, physics-driven big sibling.
 *
 * Replaced an earlier 3d-force-graph/Three.js/UnrealBloom version: the bloom
 * pass made captions and mid-bright colors blow out into unreadable glowing
 * blobs, and looked worse the more it was tuned. Plain SVG + d3-force reads
 * crisp at any zoom and follows the app's light/dark theme like everything else.
 */
import * as d3 from "d3";
import {
  classifyEdges, buildColorMap, summarize, humanizeType, SIMILARITY_COLOR,
} from "./graph-semantics.js";
import { clusterColor, CENTER_COLOR } from "./cluster-colors.js";
import { NodeHoverCard, deriveTitle, shortLabel } from "./node-hover-card.js";

let stylesInjected = false;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const hexToRgba = (hex, a) => {
  const h = String(hex).replace("#", "");
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
};

const idOf = (x) => (typeof x === "object" && x !== null ? x.id : x);

export class GraphView {
  constructor({ apiBase = "", onOpenNote = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onClose = null;
    this.centerId = null;
    this._typeFilter = null;
    this._maxW = 1;
    this._sim = null;
    this._injectStyles();
    this._build();
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    .gv-overlay{position:fixed;inset:0;z-index:var(--z-overlay);display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(var(--accent-rgb),.10),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(var(--accent-rgb),.08),transparent 55%),var(--primary-dark)}
    .gv-overlay.gv-on{display:flex}
    .gv-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;
      border-bottom:1px solid var(--border-subtle);flex-shrink:0;gap:14px}
    .gv-title{font-size:1.05rem;font-weight:700;color:var(--text-primary);white-space:nowrap}
    .gv-sub{font-size:12px;color:var(--text-muted);margin-left:10px;font-weight:400}
    .gv-close{width:34px;height:34px;border-radius:8px;background:var(--surface-glass-hover);
      border:1px solid var(--border-subtle);color:var(--text-secondary);font-size:15px;cursor:pointer}
    .gv-close:hover{background:rgba(var(--surface-rgb),.12);color:var(--text-primary)}
    .gv-canvas{flex:1;position:relative;min-height:0}
    .gv-svg{width:100%;height:100%;display:block;cursor:grab}
    .gv-svg:active{cursor:grabbing}
    .gv-node{cursor:pointer}
    .gv-node .gv-node-label{font-size:10.5px;fill:var(--text-secondary);pointer-events:none;user-select:none}
    .gv-hint{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      color:var(--text-muted);font-size:14px;text-align:center;padding:24px;z-index:2;pointer-events:none}
    .gv-panel{position:absolute;background:rgba(var(--panel-rgb),.82);border:1px solid var(--border-subtle);
      border-radius:10px;backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
      box-shadow:0 8px 32px rgba(0,0,0,.25);z-index:3}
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

    this.svg = d3.select(this.canvasEl).append("svg").attr("class", "gv-svg");
    this.viewport = this.svg.append("g").attr("class", "gv-viewport");
    this.linkLayer = this.viewport.append("g").attr("class", "gv-links");
    this.nodeLayer = this.viewport.append("g").attr("class", "gv-nodes");
    this.zoom = d3.zoom().scaleExtent([0.15, 4]).on("zoom", (ev) => {
      this.viewport.attr("transform", ev.transform);
    });
    this.svg.call(this.zoom).on("dblclick.zoom", null);

    // Docked glass HUD (top right): fills on node/edge hover, keeps the last
    // hovered item so the panel stays calm while the layout settles.
    this.hud = new NodeHoverCard({ mode: "dock", host: this.canvasEl, hint: "Klick öffnet die Notiz" });
    this.hud.clear();
    this.overlay.querySelector("#gvClose").addEventListener("click", () => {
      this.hide();
      if (this.onClose) this.onClose();
    });
    window.addEventListener("resize", () => this._resize());
  }

  _resize() {
    // SVG scales via CSS (width/height:100%); the simulation's center force
    // keeps using the size captured at load time, which is fine for a modal view.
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

  hide() {
    this.overlay.classList.remove("gv-on");
    if (this._sim) this._sim.stop();
  }

  _showHint(msg) { if (this.hintEl) { this.hintEl.textContent = msg; this.hintEl.style.display = "flex"; } }
  _hideHint() { if (this.hintEl) this.hintEl.style.display = "none"; }
  _hidePanels() {
    if (this.statsEl) this.statsEl.style.display = "none";
    if (this.legendEl) this.legendEl.style.display = "none";
    if (this.hud) this.hud.clear();
  }

  _nodeRadius(n) {
    return n.isCenter ? 20 : 8 + Math.min(n.degree, 8) * 1.5;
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
      if (this._sim) this._sim.stop();
      this.nodeLayer.selectAll("*").remove();
      this.linkLayer.selectAll("*").remove();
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
        origin: e.origin || "auto",
      };
    });

    // Per node: the most meaningful connection for the HUD — prefer the edge to
    // the center note, then higher weight. Plain data only (forceLink mutates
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
      this._render(gnodes, links);
      this.hud.setEmpty("Über Knoten oder Kanten hovern für Details");
    } catch (err) {
      console.error("GraphView render failed:", err);
      this._showHint("Graph konnte nicht gerendert werden.");
    }
  }

  _render(nodes, links) {
    if (this._sim) this._sim.stop();

    const width = this.canvasEl.clientWidth || 800;
    const height = this.canvasEl.clientHeight || 600;

    const sim = d3.forceSimulation(nodes)
      .force("link", d3.forceLink(links).id((d) => d.id)
        .distance((l) => 70 + (1 - l.w) * 90)
        .strength((l) => 0.05 + l.w * 0.25))
      .force("charge", d3.forceManyBody().strength(-260))
      .force("center", d3.forceCenter(width / 2, height / 2))
      .force("collide", d3.forceCollide((d) => this._nodeRadius(d) + 30))
      .stop();
    this._sim = sim;

    // Pre-warm synchronously so the graph appears already settled instead of
    // visibly flying around chaotically on open.
    for (let i = 0; i < 300; i++) sim.tick();

    const linkSel = this.linkLayer.selectAll("line").data(links);
    linkSel.exit().remove();
    this._linkEls = linkSel.enter().append("line")
      .attr("stroke-linecap", "round")
      .merge(linkSel)
      .attr("stroke", (l) => this._linkColor(l))
      .attr("stroke-width", (l) => this._linkWidth(l))
      .style("cursor", "pointer")
      .on("mouseenter", (ev, l) => this._onHoverLink(l));

    const nodeSel = this.nodeLayer.selectAll("g.gv-node").data(nodes, (d) => d.id);
    nodeSel.exit().remove();
    const nodeEnter = nodeSel.enter().append("g").attr("class", "gv-node");
    nodeEnter.append("circle");
    nodeEnter.append("text").attr("class", "gv-node-label").attr("text-anchor", "middle");
    this._nodeEls = nodeEnter.merge(nodeSel);

    this._nodeEls.select("circle")
      .attr("r", (d) => this._nodeRadius(d))
      .attr("fill", (d) => (d.isCenter ? CENTER_COLOR : clusterColor(d.cluster)))
      .attr("stroke", (d) => (d.isCenter ? "var(--accent-blue-light)" : "none"))
      .attr("stroke-width", (d) => (d.isCenter ? 2.5 : 0))
      .attr("stroke-opacity", 0.6);

    this._nodeEls.select("text")
      .text((d) => shortLabel(d.content, 20))
      .attr("y", (d) => this._nodeRadius(d) + 13);

    this._nodeEls
      .on("mouseenter", (ev, d) => this._onHoverNode(d))
      .on("mouseleave", () => this._onHoverNode(null))
      .on("click", (ev, d) => this._onNode(d))
      .call(this._dragBehavior());

    this._tick();
    this._fitView(nodes, width, height);

    // Let it settle a bit further with visible motion, then it cools on its own.
    sim.alpha(0.25).on("tick", () => this._tick()).restart();
  }

  _tick() {
    if (this._linkEls) {
      this._linkEls
        .attr("x1", (d) => d.source.x).attr("y1", (d) => d.source.y)
        .attr("x2", (d) => d.target.x).attr("y2", (d) => d.target.y);
    }
    if (this._nodeEls) {
      this._nodeEls.attr("transform", (d) => `translate(${d.x},${d.y})`);
    }
  }

  _fitView(nodes, width, height, padding = 70) {
    if (!nodes.length) return;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const n of nodes) {
      const r = this._nodeRadius(n);
      minX = Math.min(minX, n.x - r);
      maxX = Math.max(maxX, n.x + r);
      minY = Math.min(minY, n.y - r - 24); // room for the caption below
      maxY = Math.max(maxY, n.y + r);
    }
    const w = Math.max(maxX - minX, 1);
    const h = Math.max(maxY - minY, 1);
    const scale = Math.min(2.5, Math.min((width - padding * 2) / w, (height - padding * 2) / h));
    const tx = width / 2 - scale * (minX + maxX) / 2;
    const ty = height / 2 - scale * (minY + maxY) / 2;
    const t = d3.zoomIdentity.translate(tx, ty).scale(scale);
    this.svg.transition().duration(450).call(this.zoom.transform, t);
  }

  _dragBehavior() {
    return d3.drag()
      .on("start", (ev, d) => {
        if (!ev.active) this._sim.alphaTarget(0.15).restart();
        d.fx = d.x; d.fy = d.y;
      })
      .on("drag", (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
      .on("end", (ev, d) => {
        if (!ev.active) this._sim.alphaTarget(0);
        d.fx = null; d.fy = null;
      });
  }

  _linkColor(l) {
    if (l.origin === "manual") return "var(--accent-blue-light)";
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(var(--surface-rgb),0.08)";
    if (l.isSemantic) return hexToRgba(l.color, 0.75);
    return "rgba(var(--surface-rgb),0.25)";
  }

  _linkWidth(l) {
    if (l.origin === "manual") return 2.4;
    if (this._typeFilter && l.type !== this._typeFilter) return 0.5;
    const base = l.isSemantic ? 1 : 0.6;
    return base + (l.w / this._maxW) * (l.isSemantic ? 2 : 1);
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

  _refresh() {
    if (!this._linkEls) return;
    this._linkEls
      .attr("stroke", (l) => this._linkColor(l))
      .attr("stroke-width", (l) => this._linkWidth(l));
  }

  _onNode(n) {
    if (!n) return;
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (n.id !== this.centerId) this._loadEgo(n.id);
  }
}

export default GraphView;
