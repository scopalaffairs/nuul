/**
 * GraphView - full-screen interactive knowledge graph (force-graph)
 *
 * Fed by the per-note ego-graph endpoint (/api/kb/:id/ego-graph). Clicking a
 * node recenters the graph on it and loads that note in the editor.
 */

import ForceGraph from "force-graph";

let stylesInjected = false;

export class GraphView {
  constructor({ apiBase = "", onOpenNote = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onClose = null;
    this.graph = null;
    this.centerId = null;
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
    .gv-legend{position:absolute;left:16px;bottom:16px;display:flex;gap:14px;font-size:11.5px;color:#8b95a5;
      background:rgba(20,22,28,.8);border:1px solid rgba(255,255,255,.1);border-radius:8px;padding:8px 12px;pointer-events:none}
    .gv-legend i{display:inline-block;width:9px;height:9px;border-radius:99px;margin-right:5px;vertical-align:middle}`;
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
        <div class="gv-legend">
          <span><i style="background:#a78bfa"></i>diese Notiz</span>
          <span><i style="background:#22c55e"></i>starke Kante</span>
          <span><i style="background:#3b82f6"></i>verbunden</span>
        </div>
      </div>`;
    document.body.appendChild(this.overlay);
    this.canvasEl = this.overlay.querySelector("#gvCanvas");
    this.hintEl = this.overlay.querySelector("#gvHint");
    this.subEl = this.overlay.querySelector("#gvSub");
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

  async _load(noteId) {
    this.centerId = noteId;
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
      this._showHint("Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen).");
      return;
    }
    this._hideHint();

    const maxW = Math.max(...edges.map((e) => e.weight || 0), 0.0001);
    const gnodes = nodes.map((n) => ({
      id: n.id,
      label:
        (n.content || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 60) || "Notiz",
      isCenter: n.id === noteId,
    }));
    const links = edges.map((e) => ({ source: e.source, target: e.target, w: e.weight || 0 }));
    if (this.subEl) this.subEl.textContent = `${gnodes.length} Knoten · ${links.length} Kanten`;

    try {
      this._ensureGraph();
      this.graph
        .backgroundColor("rgba(0,0,0,0)")
        .nodeLabel((n) => n.label)
        .nodeColor((n) => (n.isCenter ? "#a78bfa" : "#3b82f6"))
        .nodeVal((n) => (n.isCenter ? 8 : 3))
        .linkColor((l) => `rgba(255,255,255,${(0.08 + (l.w / maxW) * 0.27).toFixed(2)})`)
        .linkWidth((l) => 0.5 + (l.w / maxW) * 1.8)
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
