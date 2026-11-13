/**
 * GraphView — 2D force-directed knowledge graph (d3-force + SVG).
 *
 * Ego mode: per-note neighbourhood from /api/kb/:id/ego-graph. Nodes coloured
 * by cluster, edges by semantic connection_type. Clicking a node recenters and
 * loads that note. Every node carries a floating caption (short excerpt), same
 * idea as the mini ego-graph under Kontext > "Nachbarschaft dieser Notiz" — this
 * view is effectively that widget's physics-driven big sibling.
 *
 * It fills the shell's view pane (#workspace-host), not the screen: the header
 * stays visible and the Graph tab is how you arrive and leave, so there is no
 * close button.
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
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";
import { capEgoGraph } from "../utils/graph-node-cap.js";

/** Ego graph is unbounded server-side (no depth/limit query param exists —
 *  see the fetch in _loadEgo). On a phone a dense neighbourhood is both
 *  unreadable and expensive for d3-force to settle, so it's trimmed
 *  client-side after the fetch, before anything is rendered. */
const PHONE_MAX_NODES = 60;

let stylesInjected = false;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const hexToRgba = (hex, a) => {
  const h = String(hex).replace("#", "");
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
};

const idOf = (x) => (typeof x === "object" && x !== null ? x.id : x);

export class GraphView {
  /** `onLeave` is accepted for uniformity with the other workspaces and is
   *  never called: clicking a node re-centres the ego graph on it, so leaving
   *  would destroy the thing the user is looking at. See _onNode(). */
  constructor({ apiBase = "", onOpenNote = null, onLeave = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onLeave = onLeave;
    /** User state — the camera the user placed, the node they picked, the edge
     *  type they filtered to. It survives every workspace switch, which is why
     *  it lives on the instance and not in the DOM or a global. */
    this.state = { camera: null, selectedId: null, typeFilter: null };
    this.centerId = null;
    this._stale = false;

    // The ego graph is centred on the current note, so it goes stale both when
    // that note changes and when anything is written. It subscribes itself:
    // a dependsOn field in the registry would make the shell responsible for
    // knowing what invalidates a graph. Written out rather than looped over an
    // array so the event names stay greppable literals — workspace-state.test.js
    // reads this file as text, and a loop variable tells it nothing.
    const invalidate = () => { this._stale = true; };
    window.addEventListener("agentic:note-current", invalidate);
    window.addEventListener("agentic:note-saved", invalidate);

    this._maxW = 1;
    this._sim = null;
    this.host = null;
  }

  /** Workspace contract: build DOM once and append it to `host`.
   *  Split out of the constructor so construction is cheap and the contract
   *  is a method the guard can assert on.
   *
   *  `host` is #workspace-host in the app shell, which is position: relative
   *  and sized to the editor pane. It is not document.body: this view is a
   *  pane inside the shell, not a layer over it, so the header's view tabs
   *  stay visible and reachable while it is up. */
  mount(host) {
    this.host = host;
    this._injectStyles();
    this._build();
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    /* Absolute inside #workspace-host (the shell's workspace pane), not fixed over
       the document: the shell chrome must stay on top of nothing and visible
       around it. No z-index for the same reason — there is no layer to win,
       only the pane it fills. --safe-t is gone with the fixed positioning:
       this box no longer touches the top of the screen, the app header does. */
    .gv-overlay{position:absolute;inset:0;display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(var(--accent-rgb),.10),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(var(--accent-rgb),.08),transparent 55%),var(--primary-dark)}
    .gv-overlay.is-active{display:flex}
    .gv-head{display:flex;align-items:center;justify-content:space-between;
      padding:14px calc(18px + var(--safe-r)) 14px calc(18px + var(--safe-l));
      border-bottom:1px solid var(--border-subtle);flex-shrink:0;gap:14px}
    .gv-title{font-size:var(--text-body);color:var(--text-primary);white-space:nowrap}
    .gv-sub{font-size:var(--text-xs);color:var(--text-muted);margin-left:10px}
    .gv-canvas{flex:1;position:relative;min-height:0}
    .gv-svg{width:100%;height:100%;display:block;cursor:grab;touch-action:none}
    .gv-svg:active{cursor:grabbing}
    .gv-node{cursor:pointer}
    .gv-node .gv-hit{cursor:pointer}
    .gv-node .gv-node-label{font-size:var(--text-2xs);fill:var(--text-secondary);pointer-events:none;user-select:none}
    /* The node the user picked. A CSS rule rather than another .attr() call in
       _render: presentation attributes lose to stylesheets, so this overrides
       the per-node stroke set there without _render needing to know about
       selection at all. Reuses the centre node's own ring colour, one step
       heavier, so the two read as the same visual language. */
    .gv-node.is-selected .gv-node-circle{stroke:var(--accent-blue-light);stroke-width:3.5;stroke-opacity:.95}
    .gv-node.is-selected .gv-node-label{fill:var(--text-primary)}
    .gv-chip{position:absolute;right:calc(12px + var(--safe-r));bottom:calc(12px + var(--safe-b));
      min-height:var(--touch-min);padding:0 14px;border-radius:var(--radius-pill);z-index:4;
      background:rgba(var(--panel-rgb),.92);border:1px solid var(--border-subtle);
      color:var(--text-secondary);font-size:var(--text-sm);cursor:pointer;touch-action:manipulation}
    @media (min-width:640px){.gv-chip{display:none}}
    .gv-hud-sheet{display:flex;flex-direction:column;gap:16px}
    .gv-hud-sheet-stats{display:flex;gap:18px;flex-wrap:wrap}
    .gv-hint{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      color:var(--text-muted);font-size:var(--text-ui);text-align:center;padding:24px;z-index:2;pointer-events:none}
    .gv-panel{position:absolute;background:rgba(var(--panel-rgb),.82);border:1px solid var(--border-subtle);
      border-radius:var(--radius-md);backdrop-filter:var(--blur-panel);-webkit-backdrop-filter:var(--blur-panel);
      box-shadow:var(--shadow-subtle);z-index:3}
    .gv-stats{left:16px;bottom:16px;display:flex;gap:18px;padding:12px 16px}
    .gv-stat .n{font-size:var(--text-xl);color:var(--text-primary);line-height:1}
    .gv-stat .k{font-size:var(--text-2xs);text-transform:uppercase;letter-spacing:var(--tracking-label);color:var(--text-muted);margin-top:4px}
    .gv-legend{right:16px;bottom:16px;max-width:280px;padding:10px 12px;max-height:46vh;overflow:auto}
    .gv-legend h4{font-size:var(--text-2xs);text-transform:uppercase;letter-spacing:var(--tracking-label);color:var(--text-muted);margin:0 0 8px}
    .gv-legend-row{display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:var(--radius-sm);cursor:pointer;
      font-size:var(--text-xs);color:var(--text-secondary);transition:background .12s}
    @media (hover:hover){.gv-legend-row:hover{background:rgba(var(--surface-rgb),.06)}}
    .gv-legend-row.on{background:rgba(var(--surface-rgb),.10)}
    .gv-legend-row i{width:9px;height:9px;border-radius:var(--radius-pill);flex-shrink:0}
    .gv-legend-row .lbl{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .gv-legend-row .cnt{color:var(--text-muted);font-variant-numeric:tabular-nums}
    .gv-legend-row.sim i{background:${SIMILARITY_COLOR};opacity:.7}
    .gv-legend-note{font-size:var(--text-2xs);color:var(--text-muted);margin-top:8px;line-height:var(--line-height-tight)}`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.overlay = document.createElement("div");
    this.overlay.className = "gv-overlay workspace";
    this.overlay.innerHTML = `
      <div class="gv-head">
        <div class="gv-title">⟢ Knowledge Graph <span class="gv-sub" id="gvSub"></span></div>
      </div>
      <div class="gv-canvas" id="gvCanvas">
        <div class="gv-hint" id="gvHint">Öffne oder speichere eine Notiz (und baue KB-Edges), um den Graphen zu sehen.</div>
        <div class="gv-panel gv-stats" id="gvStats" style="display:none"></div>
        <div class="gv-panel gv-legend" id="gvLegend" style="display:none"></div>
        <button class="gv-chip" id="gvChip" aria-label="Legende und Statistik">⊙ Legende</button>
      </div>`;
    this.host.appendChild(this.overlay);
    this.canvasEl = this.overlay.querySelector("#gvCanvas");
    this.hintEl = this.overlay.querySelector("#gvHint");
    this.subEl = this.overlay.querySelector("#gvSub");
    this.statsEl = this.overlay.querySelector("#gvStats");
    this.legendEl = this.overlay.querySelector("#gvLegend");
    this.overlay.querySelector("#gvChip").addEventListener("click", () => this._openHudSheet());

    this.svg = d3.select(this.canvasEl).append("svg").attr("class", "gv-svg");
    this.viewport = this.svg.append("g").attr("class", "gv-viewport");
    this.linkLayer = this.viewport.append("g").attr("class", "gv-links");
    this.nodeLayer = this.viewport.append("g").attr("class", "gv-nodes");
    this.zoom = d3.zoom().scaleExtent([0.15, 4]).on("zoom", (ev) => {
      this.viewport.attr("transform", ev.transform);
      this.state.camera = ev.transform;
    });
    this.svg.call(this.zoom).on("dblclick.zoom", null);

    // Docked glass HUD (top right): fills on node/edge hover, keeps the last
    // hovered item so the panel stays calm while the layout settles.
    this.hud = new NodeHoverCard({ mode: "dock", host: this.canvasEl, hint: "Klick öffnet die Notiz" });
    this.hud.clear();
    window.addEventListener("resize", () => this._resize());
  }

  _resize() {
    // SVG scales via CSS (width/height:100%); the simulation's center force
    // keeps using the size captured at load time. Unchanged by the move into
    // #workspace-host: the layout is off-centre after a resize either way, and
    // re-seeding the simulation would throw away the settled layout the user
    // is looking at.
  }

  async show(noteId) {
    this.overlay.classList.add("is-active");   // synchronous — this IS the switch

    if (!noteId) {
      this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz.");
      this._hidePanels();
      return;
    }

    // Already showing this note's neighbourhood and nothing has invalidated it:
    // no network, no re-layout, camera and selection exactly where they were.
    if (this.centerId === noteId && !this._stale) return;

    // Whether this is a refresh of the neighbourhood the user is looking at or
    // a move to a different one. _loadEgo overwrites centerId, so it has to be
    // read first.
    const sameNeighbourhood = this.centerId === noteId;

    // Cleared BEFORE the load so an invalidation that arrives while it is in
    // flight is not swallowed, and re-armed after it if the load reported
    // failure. _loadEgo sets centerId and swallows its own errors, so without
    // the second half a failed load would pin the user to an empty canvas: the
    // early return above would match on every later visit. The unconditional
    // refetch this replaced retried for free; this is that recovery, kept.
    this._stale = false;
    const ok = await this._loadEgo(noteId);
    if (!ok) this._stale = true;
    else if (sameNeighbourhood) this._restoreCamera();
  }

  /** Put the user's camera back after a reload replaced the SVG contents.
   *  A fresh graph with no camera yet keeps _loadEgo's own centering, and so
   *  does a graph that just re-centred on a different note: the old camera
   *  points at a region of a layout that no longer exists, so restoring it
   *  there would park the user on empty canvas. */
  _restoreCamera() {
    if (!this.state.camera) return;
    this.svg.call(this.zoom.transform, this.state.camera);
  }

  hide() {
    this.overlay.classList.remove("is-active");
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

  /**
   * @returns {Promise<boolean>} whether this load actually produced a graph.
   *   false means the fetch or the render failed — show() re-arms the stale
   *   flag on that, so the next visit retries instead of leaving the user on
   *   an empty canvas forever. A successful fetch that returns a note with no
   *   edges is NOT a failure: retrying it would never produce anything new.
   */
  async _loadEgo(noteId) {
    if (this.centerId !== noteId) this.state.typeFilter = null;
    this.centerId = noteId;
    let data = null;
    try {
      const res = await fetch(`${this.apiBase}/api/kb/${noteId}/ego-graph`);
      if (res.ok) data = await res.json();
    } catch (_) { /* offline */ }

    if (!data) {
      this._showHint("Graph konnte nicht geladen werden — bitte später erneut versuchen.");
      this._hidePanels();
      if (this._sim) this._sim.stop();
      this.nodeLayer.selectAll("*").remove();
      this.linkLayer.selectAll("*").remove();
      return false;
    }

    let nodes = data.nodes || [];
    let edges = data.edges || [];
    // Endpoint unchanged (no depth/limit param) — trim the already-fetched
    // graph to a readable, cheap-to-settle size on phones only.
    if (viewport.isPhone()) {
      ({ nodes, edges } = capEgoGraph(nodes, edges, noteId, PHONE_MAX_NODES));
    }
    if (nodes.length < 2 || edges.length === 0) {
      this._showHint("Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen).");
      this._hidePanels();
      if (this._sim) this._sim.stop();
      this.nodeLayer.selectAll("*").remove();
      this.linkLayer.selectAll("*").remove();
      return true;   // loaded fine, there is simply nothing to draw yet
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
      return false;
    }
    return true;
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
      .style("cursor", "pointer");
    // No affordance may be hover-only: on pointer devices a hover fills the
    // dock HUD; on phones (no hover) a tap does the same. The dock HUD
    // (.nhc-dock, node-hover-card.js) is always visible top-right — never
    // one of the panels this task hides on phone — so the filled content is
    // reachable either way, even without a dedicated action sheet for edges.
    if (!viewport.isPhone()) {
      this._linkEls.on("mouseenter", (ev, l) => this._onHoverLink(l));
    } else {
      this._linkEls.on("click", (ev, l) => this._onHoverLink(l));
    }

    const nodeSel = this.nodeLayer.selectAll("g.gv-node").data(nodes, (d) => d.id);
    nodeSel.exit().remove();
    const nodeEnter = nodeSel.enter().append("g").attr("class", "gv-node");
    // Invisible hit circle appended FIRST (sits behind the visible circle)
    // so small nodes still get a >=44px touch target without changing how
    // they look. Radius is computed per-node below, floored at 22 (44px
    // diameter) so even the smallest node clears --touch-min.
    nodeEnter.append("circle").attr("class", "gv-hit").attr("fill", "transparent").attr("pointer-events", "all");
    nodeEnter.append("circle").attr("class", "gv-node-circle");
    nodeEnter.append("text").attr("class", "gv-node-label").attr("text-anchor", "middle");
    this._nodeEls = nodeEnter.merge(nodeSel);

    this._nodeEls.select("circle.gv-hit")
      .attr("r", (d) => Math.max(this._nodeRadius(d), 22));

    this._nodeEls.select("circle.gv-node-circle")
      .attr("r", (d) => this._nodeRadius(d))
      .attr("fill", (d) => (d.isCenter ? CENTER_COLOR : clusterColor(d.cluster)))
      .attr("stroke", (d) => (d.isCenter ? "var(--accent-blue-light)" : "none"))
      .attr("stroke-width", (d) => (d.isCenter ? 2.5 : 0))
      .attr("stroke-opacity", 0.6);

    this._nodeEls.select("text")
      .text((d) => shortLabel(d.content, 20))
      .attr("y", (d) => this._nodeRadius(d) + 13);

    // Tap opens the sheet (reveal-before-commit) on phones; a bare click
    // opens the note directly on pointer devices, same as before.
    this._nodeEls
      .on("click", (ev, d) => {
        if (viewport.isPhone()) this._openNodeSheet(d);
        else this._onNode(d);
      })
      .call(this._dragBehavior());

    if (!viewport.isPhone()) {
      this._nodeEls
        .on("mouseenter", (ev, d) => this._onHoverNode(d))
        .on("mouseleave", () => this._onHoverNode(null));
    }

    this._refreshSelection();
    this._tick();
    this._fitView(nodes, width, height);

    // Let it settle a bit further with visible motion, then it cools on its
    // own; the explicit "end" tick guarantees a final settled frame once
    // alpha decays past alphaMin, instead of relying on whatever the last
    // "tick" happened to render.
    sim.alpha(0.25).on("tick", () => this._tick()).on("end", () => this._tick()).restart();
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
    if (this.state.typeFilter && l.type !== this.state.typeFilter) return "rgba(var(--surface-rgb),0.08)";
    if (l.isSemantic) return hexToRgba(l.color, 0.75);
    return "rgba(var(--surface-rgb),0.25)";
  }

  _linkWidth(l) {
    if (l.origin === "manual") return 2.4;
    if (this.state.typeFilter && l.type !== this.state.typeFilter) return 0.5;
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
    // Docked panel hidden on phone (content only surfaces via the chip's
    // sheet) — driven from viewport.isPhone() rather than a CSS breakpoint
    // so it can never disagree with the single source of truth for device
    // class.
    this.statsEl.style.display = viewport.isPhone() ? "none" : "flex";
  }

  _renderLegend(legend, similarityCount) {
    if (!this.legendEl) return;
    let html = `<h4>Verbindungstypen</h4>`;
    for (const row of legend) {
      const on = this.state.typeFilter === row.type ? " on" : "";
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
    // On phone the docked panel stays hidden (display:none) — its content
    // only ever surfaces through the chip's sheet — while the sheet's own
    // copy, if one happens to be open across a re-render, keeps working via
    // the same _bindLegendRows() wiring.
    this.legendEl.style.display = viewport.isPhone() ? "none" : "block";
    this._bindLegendRows(this.legendEl);
  }

  /**
   * Wires .gv-legend-row clicks to _setTypeFilter. Called on BOTH the
   * docked legend and the sheet's copy (_openHudSheet) so there is exactly
   * one filtering implementation — a legend that renders in the sheet but
   * silently stops filtering is the single easiest regression to introduce
   * here, so this is the only place row clicks are ever bound.
   */
  _bindLegendRows(root) {
    root.querySelectorAll(".gv-legend-row").forEach((el) => {
      el.addEventListener("click", () => {
        const t = el.dataset.type;
        if (t === "__similarity__") return;
        this._setTypeFilter(this.state.typeFilter === t ? null : t);
      });
    });
  }

  _setTypeFilter(type) {
    this.state.typeFilter = type;
    // Keep the docked legend AND the sheet's copy (if the sheet happens to
    // be open) visually in sync — both were bound by _bindLegendRows above.
    for (const root of [this.legendEl, this._hudSheetBody]) {
      if (!root) continue;
      root.querySelectorAll(".gv-legend-row").forEach((el) =>
        el.classList.toggle("on", el.dataset.type === type));
    }
    this._refresh();
  }

  /**
   * The only place the selection ring is applied, so a tap and a re-render
   * cannot disagree. Called from _render — which is what makes the preserved
   * state visible again after a reload — and from both tap handlers.
   */
  _refreshSelection() {
    if (!this._nodeEls) return;
    this._nodeEls.classed("is-selected", (d) => d.id === this.state.selectedId);
  }

  _refresh() {
    if (!this._linkEls) return;
    this._linkEls
      .attr("stroke", (l) => this._linkColor(l))
      .attr("stroke-width", (l) => this._linkWidth(l));
  }

  /** Phone tap path for a node: reveal via the same HUD hover uses, then let
   *  an explicit choice decide whether to open the note or just recenter —
   *  opening on a bare tap would be too destructive for exploration. */
  async _openNodeSheet(node) {
    this.state.selectedId = node.id;
    this._refreshSelection();
    this._onHoverNode(node);
    const choice = await openSheet({
      title: deriveTitle(node.content) || "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "center", icon: "⊙", label: "Hier zentrieren" },
      ],
    });
    // _onNode both opens the note (via onOpenNote) AND recenters the graph
    // on it if it isn't already the centre — identical to what a desktop
    // click already does, so "Notiz öffnen" matches existing behaviour
    // rather than inventing a narrower one.
    if (choice === "open") this._onNode(node);
    // show() recenters the ego graph on `node` without opening it in the
    // editor — the "just look around from here" action.
    if (choice === "center") this.show(node.id);
  }

  /** Phone chip: docked stats + legend collapsed into one sheet. The
   *  legend's filtering keeps working because _bindLegendRows() (the same
   *  function bound to the docked legend) is bound to this copy too, and
   *  _setTypeFilter() updates both roots. */
  async _openHudSheet() {
    const body = document.createElement("div");
    body.className = "gv-hud-sheet";
    const statsWrap = document.createElement("div");
    statsWrap.className = "gv-hud-sheet-stats";
    statsWrap.innerHTML = this.statsEl.innerHTML;
    const legendWrap = document.createElement("div");
    legendWrap.innerHTML = this.legendEl.innerHTML;
    body.appendChild(statsWrap);
    body.appendChild(legendWrap);
    this._bindLegendRows(legendWrap);

    this._hudSheetBody = body;
    await openSheet({ title: "Legende & Statistik", content: body, items: [] });
    this._hudSheetBody = null;
  }

  _onNode(n) {
    if (!n) return;
    // The pointer path's counterpart to _openNodeSheet's first line, so
    // state.selectedId means "the node the user picked" on both devices
    // rather than only on phone.
    this.state.selectedId = n.id;
    this._refreshSelection();
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (n.id !== this.centerId) this._loadEgo(n.id);
  }
}

export default GraphView;
