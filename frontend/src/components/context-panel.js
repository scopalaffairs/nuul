/**
 * ContextPanel - Zeigt intelligente Assoziationen nach dem Speichern
 *
 * Zeigt: Related Notes, Images, Tags, Cross-domain Connections
 */

import toast from "../utils/toast.js";
import { previewText, formatTocTimestamp } from "./conversation-toc.js";
import { NodeHoverCard, shortLabel } from "./node-hover-card.js";
import { humanizeType } from "./graph-semantics.js";
import { clusterColor } from "./cluster-colors.js";
import { onLongPress } from "../utils/long-press.js";
import { icon } from "../assets/icons.js";
import viewport from "../services/viewport.js";
import { openSheet } from "./sheet.js";

const DIALOG_PAGE = 40;
// Bounds the paging that looks for the opened note, so a huge session cannot loop.
const MAX_HIGHLIGHT_PAGES = 10;

export class ContextPanel {
  constructor(options = {}) {
    this.containerId = options.containerId || "context-panel-container";
    this.onItemClick = options.onItemClick || null;
    this.onInstrumentChange = options.onInstrumentChange || null;

    this.currentNoteId = null;
    this._suggestionRequest = null;
    this.contextData = null;
    this.isLoading = false;
    // Side-rail collapsed by default; remember the user's last toggle.
    this.isCollapsed = (() => {
      try {
        const stored = localStorage.getItem("ctx_rail_collapsed");
        return stored === null ? true : stored === "1";
      } catch (_) { return true; }
    })();
    this.relevanceThreshold = 0.4; // hide weak (<40%) associations by default

    // Collapsible sections (phone affordance only — desktop forces all open via CSS,
    // see the min-width: 1024px override in context-panel.css). Only "related" starts
    // open; everything else starts collapsed on first render.
    this._openSections = new Set(["related"]);

    // Glass hover card for the neighborhood mini-graph (shared component with GraphView)
    this._hoverCard = new NodeHoverCard({ mode: "float", hint: "Klick öffnet die Notiz" });
    this._egoNeighborData = new Map();

    this.init();
  }

  init() {
    const container = document.getElementById(this.containerId);
    if (!container) {
      console.error(`Container #${this.containerId} not found`);
      return;
    }

    this._injectContextStyles();

    // No "collapsed" class on .context-panel: the rail collapses at container
    // level (applyRailState toggles it on #context-panel-container, which
    // shell.css slides by transform below 1024px and collapses by flex-basis
    // above). Emitting it here set a class that nothing ever removed, since
    // applyRailState never touches this element.
    container.innerHTML = `
      <div class="right-instrument-tabs" role="tablist" aria-label="Rechtes Werkzeug" hidden>
        <button type="button" role="tab" data-instrument="context" aria-controls="knowledge-context-instrument" aria-selected="true">
          ${icon("circle-info")}<span>Kontext</span>
        </button>
        <button type="button" role="tab" data-instrument="work-node" aria-controls="work-inspector-instrument" aria-selected="false">
          ${icon("list-check")}<span>Werk</span>
        </button>
      </div>
      <div class="context-panel" id="knowledge-context-instrument">
        <div class="context-header">
          <h3>Sidebar & Assoziationen</h3>
          <div style="display: flex; gap: 0.5rem; align-items: center;">
            <button class="refresh-btn deep-analyze-btn" id="triggerDeepAnalysis" title="Layer-2 Tiefenanalyse starten" aria-label="Layer-2 Tiefenanalyse starten" style="display:none;">
              ${icon("brain")}
            </button>
            <button class="refresh-btn" id="refreshContext" title="Sidebar aktualisieren" aria-label="Sidebar aktualisieren">
              ${icon("sync")}
            </button>
          </div>
        </div>
        <div class="context-content" id="contextContent">
          <div class="context-empty">
            <p>Speicher eine Notiz, um verwandte Inhalte zu sehen</p>
          </div>
        </div>
      </div>
    `;

    // Setup refresh button
    document.getElementById("refreshContext")?.addEventListener("click", () => {
      if (this.currentNoteId) {
        this.loadContext(this.currentNoteId);
      }
    });

    // Setup deep analysis trigger button
    document.getElementById("triggerDeepAnalysis")?.addEventListener("click", async () => {
      if (this.currentNoteId) {
        await this.triggerDeepAnalysis(this.currentNoteId);
      }
    });

    // Section headers are re-rendered wholesale on every render(), so this listener
    // is delegated on `container` (which persists) instead of bound per-header —
    // one listener, never re-attached, never leaked.
    container.addEventListener("click", (e) => {
      const instrument = e.target.closest("[data-instrument]")?.dataset.instrument;
      if (instrument) {
        this.onInstrumentChange?.(instrument);
        return;
      }
      const head = e.target.closest("[data-section]");
      if (!head) return;
      const key = head.dataset.section;
      if (this._openSections.has(key)) this._openSections.delete(key);
      else this._openSections.add(key);
      this.render();
    });

    container.addEventListener("keydown", (event) => {
      const current = event.target.closest('[role="tab"]');
      if (!current) return;
      const tabs = [...container.querySelectorAll('[role="tab"]')];
      const index = tabs.indexOf(current);
      if (index < 0) return;
      const targetIndex = {
        ArrowRight: (index + 1) % tabs.length,
        ArrowDown: (index + 1) % tabs.length,
        ArrowLeft: (index - 1 + tabs.length) % tabs.length,
        ArrowUp: (index - 1 + tabs.length) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      }[event.key];
      if (targetIndex === undefined) return;
      event.preventDefault();
      const target = tabs[targetIndex];
      target.focus();
      this.onInstrumentChange?.(target.dataset.instrument);
    });

    // Long-press path for the neighborhood-graph nodes on touch — mirrors the
    // mouseenter/mouseleave hover-card path attached per-node in
    // _attachGraphHoverListeners() for pointer devices. Delegated on `container`
    // (persists across renders) rather than the individual .ctx-graph-node
    // elements (recreated on every render() call), so this is registered exactly
    // once instead of leaking a new listener per re-render.
    onLongPress(
      container,
      (e) => {
        if (!viewport.isPhone()) return;
        const id = e.longPressTarget?.dataset?.graphId;
        if (!id) return;
        this._openItemSheet(id);
      },
      { selector: ".ctx-graph-node" }
    );

    this.applyRailState();

    // Section-header caret/aria-expanded reflects viewport.isDesktop() at
    // render time (see _sectionHead()) — re-render on every device-class
    // change so that stays true across a live resize past the 1024px
    // breakpoint, not just at the render that happened to run before it.
    viewport.onChange(() => {
      if (this.contextData) this.render();
    });

    console.log("ContextPanel initialized");
  }

  async loadContext(noteId) {
    if (!noteId) return;

    this._suggestionRequest = null;
    this.currentNoteId = noteId;
    this.isLoading = true;
    this.showLoading();

    try {
      // Parallel requests for better performance
      const [relatedNotes, searchResults, kbRelated, deepConnections, deepStatus, backlinksData] = await Promise.all([
        this.fetchRelatedNotes(noteId),
        Promise.resolve({ results: [] }), // RRF search dropped: related now uses KB cosine edges
        this.fetchKBRelated(noteId),
        this.fetchDeepConnections(noteId),
        this.fetchDeepAnalysisStatus(noteId),
        this.fetchBacklinks(noteId),
      ]);

      this.contextData = {
        relatedNotes,
        searchResults,
        kbRelated,
        deepConnections,
        deepStatus,
        backlinksData,
        // Null rather than [] on purpose: null means "not asked for yet",
        // [] means "asked, and there are none". Suggestions cost an LLM call,
        // so they are fetched only when the user opens the Vorschläge section.
        suggestions: null,
      };

      // Show/hide deep analysis button based on status
      this._updateDeepAnalysisButton(deepStatus);

      this.render();
    } catch (error) {
      console.error("Failed to load context:", error);
      this.showError(error.message);
    } finally {
      this.isLoading = false;
    }
  }

  /**
   * Total renderable items across all sections — drives the bottom-nav badge
   * (shell.setContextBadge()). Reads the already-populated this.contextData,
   * which is null until the first loadContext() resolves (see the constructor).
   *
   * Verified property paths against loadContext()'s assignment (above) and each
   * fetch method's return shape:
   *   - relatedNotes: fetchRelatedNotes() returns { items }
   *   - searchResults: loadContext() assigns Promise.resolve({ results: [] })
   *   - kbRelated: fetchKBRelated() returns { nodes, edges }
   *   - backlinksData: fetchBacklinks() returns { backlinks } (note: the field
   *     on contextData is "backlinksData", not "backlinks" — "backlinks" is the
   *     property *inside* that object)
   *   - suggestions: a flat array (or null before the user requests them via
   *     requestSuggestions() — see _renderSuggestionsSection()), NOT an object
   *     with an .items property
   */
  itemCount() {
    const d = this.contextData || {};
    return (
      (d.relatedNotes?.items?.length || 0) +
      (d.searchResults?.results?.length || 0) +
      (d.kbRelated?.nodes?.length || 0) +
      (d.backlinksData?.backlinks?.length || 0) +
      (d.suggestions?.length || 0)
    );
  }

  async fetchRelatedNotes(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      // KB cosine-blended related items (weight 0.4–0.8), NOT the RRF search.
      const response = await fetch(`${API_BASE}/api/kb/${noteId}/related?k=12&min_weight=0.4`);
      if (!response.ok) return { items: [] };
      const data = await response.json();
      const items = (data.related_items || []).map((it) => ({
        id: it.id,
        message_id: it.id,
        content: it.content,
        score: it.weight, // real blended cosine similarity (0.4–0.8)
        reasons: it.reasons || [],
        created_at: it.created_at,
      }));
      return { items };
    } catch (error) {
      console.warn("Related notes fetch failed:", error);
      return { items: [] };
    }
  }

  async fetchBacklinks(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";
      const response = await fetch(`${API_BASE}/api/kb/${noteId}/backlinks`);
      if (!response.ok) return { backlinks: [] };
      return await response.json();
    } catch (error) {
      console.warn("Backlinks fetch failed:", error);
      return { backlinks: [] };
    }
  }

  async requestSuggestions() {
    if (!this.currentNoteId) return;
    const noteId = this.currentNoteId;
    const contextData = this.contextData;
    const requestToken = Symbol("suggestions-request");
    this._suggestionRequest = requestToken;
    const isCurrentRequest = () => (
      this._suggestionRequest === requestToken
      && this.currentNoteId === noteId
      && this.contextData === contextData
    );
    const API_BASE = window.location.hostname === "localhost" ? "http://localhost:8000" : "";
    const btn = document.getElementById("ctxSuggestBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Suche läuft…"; }

    try {
      const generation = await fetch(`${API_BASE}/api/kb/${noteId}/suggest-links`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      if (!generation.ok) {
        const payload = await generation.json().catch(() => ({}));
        throw new Error(payload.detail || `HTTP ${generation.status}`);
      }
      if (!isCurrentRequest()) return;

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/pending-suggestions`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (!isCurrentRequest()) return;
      this.contextData.suggestions = data.pending_suggestions || [];
    } catch (error) {
      if (!isCurrentRequest()) return;
      console.warn("Suggestions request failed:", error);
      toast.error(`Vorschläge konnten nicht geladen werden: ${error.message}`);
    } finally {
      const shouldRender = isCurrentRequest();
      if (this._suggestionRequest === requestToken) this._suggestionRequest = null;
      if (shouldRender) this._rerenderSuggestions();
    }
  }

  async _actOnSuggestion(edgeId, action) {
    const API_BASE = window.location.hostname === "localhost" ? "http://localhost:8000" : "";
    try {
      await fetch(`${API_BASE}/api/kb/suggestions/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ edge_ids: [edgeId] }),
      });
      if (action === "confirm") toast.success("Verknüpfung bestätigt");
      this.contextData.suggestions = (this.contextData.suggestions || []).filter(
        (s) => s.edge_id !== edgeId
      );
      this._rerenderSuggestions();
    } catch (error) {
      console.warn(`Suggestion ${action} failed:`, error);
      toast.error("Aktion fehlgeschlagen");
    }
  }

  _rerenderSuggestions() {
    const el = document.getElementById("ctxSuggestionItems");
    const btn = document.getElementById("ctxSuggestBtn");
    if (btn) { btn.disabled = false; btn.textContent = "Verwandtes vorschlagen"; }
    if (el) {
      el.innerHTML = this._renderSuggestionItems();
      this._attachSuggestionListeners();
    }
  }

  _attachSuggestionListeners() {
    // The button persists across _rerenderSuggestions() (only #ctxSuggestionItems'
    // innerHTML is replaced there, not the button itself) — guard against binding
    // a duplicate click handler on the same node each time this runs, which would
    // otherwise stack and re-fire the LLM-backed suggest-links call N times per click.
    const suggestBtn = document.getElementById("ctxSuggestBtn");
    if (suggestBtn && !suggestBtn.dataset.listenerBound) {
      suggestBtn.addEventListener("click", () => this.requestSuggestions());
      suggestBtn.dataset.listenerBound = "1";
    }
    // Confirm/dismiss buttons live inside #ctxSuggestionItems, which IS fully
    // replaced (innerHTML) on every render/rerender, so their old nodes+listeners
    // are discarded and rebinding here is always correct (no stacking risk).
    document.querySelectorAll(".ctx-confirm-btn").forEach((btn) => {
      btn.addEventListener("click", () => this._actOnSuggestion(btn.dataset.edgeId, "confirm"));
    });
    document.querySelectorAll(".ctx-dismiss-btn").forEach((btn) => {
      btn.addEventListener("click", () => this._actOnSuggestion(btn.dataset.edgeId, "dismiss"));
    });
  }

  async fetchSemanticSearch(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      // Get the note content first to search by it
      const noteResponse = await fetch(`${API_BASE}/api/messages/${noteId}`);
      if (!noteResponse.ok) return { results: [] };

      const note = await noteResponse.json();

      // Use first 200 chars stripped of markdown headings for focused search.
      // Full content drowns out specific terms (e.g. "Berge") in generic vocabulary.
      const query = (note.content || "")
        .replace(/^#+\s+.*/gm, "")  // strip markdown headings
        .replace(/\s+/g, " ")        // collapse whitespace
        .trim()
        .slice(0, 200);

      if (!query.trim()) return { results: [] };

      const response = await fetch(
        `${API_BASE}/api/analytics/search?query=${encodeURIComponent(
          query
        )}&limit=10`
      );
      if (!response.ok) return { results: [] };

      return await response.json();
    } catch (error) {
      console.warn("Semantic search failed:", error);
      return { results: [] };
    }
  }

  async fetchKBRelated(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/ego-graph`);
      if (!response.ok) return { nodes: [], edges: [] };
      return await response.json();
    } catch (error) {
      console.warn("KB graph fetch failed:", error);
      return { nodes: [], edges: [] };
    }
  }

  async fetchDeepConnections(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";
      const response = await fetch(`${API_BASE}/api/deep-analysis/connections/${noteId}`);
      if (!response.ok) return { deep_connections: [], total_count: 0 };
      return await response.json();
    } catch (error) {
      console.warn("Deep connections fetch failed:", error);
      return { deep_connections: [], total_count: 0 };
    }
  }

  async fetchDeepAnalysisStatus(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";
      const response = await fetch(`${API_BASE}/api/deep-analysis/status/${noteId}`);
      if (!response.ok) return { is_analyzed: false };
      return await response.json();
    } catch (error) {
      console.warn("Deep analysis status fetch failed:", error);
      return { is_analyzed: false };
    }
  }

  async triggerDeepAnalysis(noteId) {
    const btn = document.getElementById("triggerDeepAnalysis");
    if (btn) {
      btn.disabled = true;
      btn.title = "Analyse läuft...";
      btn.innerHTML = icon("spinner", { className: "icon-spin" });
    }

    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";
      const response = await fetch(
        `${API_BASE}/api/deep-analysis/analyze/${noteId}`,
        { method: "POST" }
      );
      if (!response.ok) {
        let detail = response.statusText;
        try {
          const err = await response.json();
          detail = err.detail || detail;
        } catch (_) {}

        // Inline, actionable recovery instead of a raw alert() that leaked the endpoint path.
        const needsEdges = /kb edge|build-edges|layer 1/i.test(detail);
        if (needsEdges) {
          toast.action("Diese Notiz hat noch keine Knowledge-Graph-Kanten.", {
            type: "warning",
            title: "Tiefenanalyse braucht zuerst Layer 1",
            actions: [
              {
                label: "Edges jetzt bauen",
                primary: true,
                onClick: () => this._buildEdgesThenAnalyze(noteId),
              },
              { label: "Später" },
            ],
          });
        } else {
          toast.error(`Tiefenanalyse fehlgeschlagen: ${detail}`);
        }
        return;
      }

      // Poll for completion (max 30s)
      let attempts = 0;
      const poll = setInterval(async () => {
        attempts++;
        const status = await this.fetchDeepAnalysisStatus(noteId);
        if (status.is_analyzed || attempts >= 15) {
          clearInterval(poll);
          await this.loadContext(noteId);
        }
      }, 2000);
    } catch (error) {
      console.error("Trigger deep analysis failed:", error);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = icon("brain");
        btn.title = "Layer-2 Tiefenanalyse starten";
      }
    }
  }

  // Builds Layer-1 KB edges for this note, then re-triggers the deep analysis.
  async _buildEdgesThenAnalyze(noteId) {
    const API_BASE =
      window.location.hostname === "localhost" ? "http://localhost:8000" : "";
    const building = toast.loading("Layer 1: Knowledge-Graph-Kanten werden gebaut…");
    try {
      const res = await fetch(`${API_BASE}/api/kb/build-edges`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_ids: [noteId], force: false, k: 15 }),
      });
      building.remove();
      if (!res.ok) {
        let d = res.statusText;
        try {
          const e = await res.json();
          d = e.detail || d;
        } catch (_) {}
        toast.error(`Edge-Aufbau fehlgeschlagen: ${d}`);
        return;
      }
      toast.success("Kanten erstellt — starte Tiefenanalyse…");
      this.triggerDeepAnalysis(noteId);
    } catch (err) {
      building.remove();
      toast.error(`Edge-Aufbau fehlgeschlagen: ${err.message}`);
    }
  }

  _updateDeepAnalysisButton(deepStatus) {
    const btn = document.getElementById("triggerDeepAnalysis");
    if (!btn) return;

    btn.hidden = deepStatus?.eligible === false;
    btn.disabled = btn.hidden;
    btn.style.display = btn.hidden ? "none" : "block";
    if (btn.hidden) return;

    if (deepStatus?.is_analyzed) {
      btn.title = "Tiefenanalyse aktualisieren";
      btn.innerHTML = icon("brain");
      btn.classList.add("analyzed");
    } else {
      btn.title = "Layer-2 Tiefenanalyse starten";
      btn.innerHTML = icon("brain");
      btn.classList.remove("analyzed");
    }
  }

  showLoading() {
    const content = document.getElementById("contextContent");
    if (!content) return;

    content.innerHTML = `
      <div class="context-loading">
        <div class="loading-spinner"></div>
        <p>Lade Assoziationen...</p>
      </div>
    `;
  }

  showError(message) {
    const content = document.getElementById("contextContent");
    if (!content) return;

    content.innerHTML = `
      <div class="context-error">
        <p>Fehler beim Laden: ${message}</p>
        <button onclick="window.contextPanel?.loadContext('${this.currentNoteId}')">
          Erneut versuchen
        </button>
      </div>
    `;
  }

  render() {
    const content = document.getElementById("contextContent");
    if (!content || !this.contextData) return;

    const { relatedNotes, searchResults, kbRelated, deepConnections } = this.contextData;

    // Filter and deduplicate
    const allItems = this.deduplicateItems([
      ...(relatedNotes?.items || []),
      ...(searchResults?.results || []),
    ]);

    const deepItems = deepConnections?.deep_connections || [];

    if (
      allItems.length === 0 &&
      (!kbRelated?.nodes || kbRelated.nodes.length === 0) &&
      deepItems.length === 0
    ) {
      content.innerHTML = `
        <div class="context-empty">
          <p>Keine Assoziationen gefunden</p>
          <p class="context-hint">Schreib mehr Notizen für bessere Verbindungen.</p>
        </div>
      `;
      return;
    }

    // Group items by type
    const images = allItems.filter((item) => this.isImage(item));
    const notes = allItems.filter((item) => !this.isImage(item));

    // Transform KB edges into note items with content
    const kbNotes = this.transformKBEdgesToNotes(kbRelated);

    content.innerHTML = `
      ${this._relevanceControl()}
      ${this.renderDeepConnectionsSection(deepItems)}
      ${this.renderSection("Verwandte Notizen", notes, "notes", "related")}
      ${this._renderNeighborhoodGraph(kbRelated)}
      ${this._renderBacklinksSection()}
      ${this._renderSuggestionsSection()}
      ${this.renderSection("Bilder & Medien", images, "images", "images")}
      ${this.renderTags()}
    `;

    this.attachEventListeners();
    this._attachGraphHoverListeners();
    this._attachSuggestionListeners();
    this._applyThreshold();
  }

  // --- Relevance threshold UI (hides low-signal associations) ---

  _relevanceControl() {
    const pct = Math.round((this.relevanceThreshold || 0) * 100);
    return `
      <div class="context-controls">
        <div class="ctx-thresh-row">
          <span class="ctx-thresh-label">Relevanz ≥ <b id="ctxThreshVal">${pct}%</b></span>
          <input type="range" id="ctxThresh" min="0" max="90" value="${pct}"
                 oninput="window.contextPanel && window.contextPanel._onThreshold(this.value)">
        </div>
        <div class="ctx-hidden-note" id="ctxHiddenNote"></div>
      </div>`;
  }

  _onThreshold(val) {
    this.relevanceThreshold = (parseInt(val, 10) || 0) / 100;
    const lbl = document.getElementById("ctxThreshVal");
    if (lbl) lbl.textContent = `${parseInt(val, 10) || 0}%`;
    this._applyThreshold();
  }

  _applyThreshold() {
    const content = document.getElementById("contextContent");
    if (!content) return;
    const th = this.relevanceThreshold || 0;
    let hidden = 0;
    let shown = 0;
    content.querySelectorAll(".context-item[data-score]").forEach((el) => {
      const s = parseFloat(el.dataset.score) || 0;
      const hide = s < th;
      el.style.display = hide ? "none" : "";
      hide ? hidden++ : shown++;
    });
    // Collapse sections whose scored items are all hidden (leave tags etc. alone)
    content.querySelectorAll(".context-section").forEach((sec) => {
      const items = sec.querySelectorAll(".context-item[data-score]");
      if (items.length === 0) return;
      const anyVisible = [...items].some((el) => el.style.display !== "none");
      sec.style.display = anyVisible ? "" : "none";
    });
    const note = document.getElementById("ctxHiddenNote");
    if (note) {
      note.textContent = hidden
        ? `${hidden} schwächere Treffer ausgeblendet · ${shown} gezeigt`
        : `${shown} Assoziationen gezeigt`;
    }
  }

  // Color-coded relevance badge with a mini bar (replaces the bare "2%").
  _scoreBadge(frac) {
    if (frac == null || isNaN(frac)) return "";
    const pct = Math.round(frac * 100);
    const color =
      pct >= 70 ? "#22c55e"
      : pct >= 40 ? "var(--accent-blue-light)"
      : pct >= 20 ? "#f59e0b"
      : "#ef4444";
    return `<div class="item-score" style="color:${color}">${pct}%
      <span class="score-bar"><i style="width:${Math.max(pct, 4)}%;background:${color}"></i></span></div>`;
  }

  _injectContextStyles() {
    if (document.getElementById("ctx-rail-styles")) return;
    const el = document.createElement("style");
    el.id = "ctx-rail-styles";
    el.textContent = `
      .context-controls{padding:8px 10px 10px;margin-bottom:6px;border-bottom:1px solid var(--border-subtle)}
      .ctx-thresh-row{display:flex;align-items:center;gap:10px}
      .ctx-thresh-label{font-size:12px;color:var(--text-secondary);white-space:nowrap}
      .ctx-thresh-label b{color:var(--accent-blue-light)}
      #ctxThresh{flex:1;accent-color:var(--accent-blue);cursor:pointer}
      .ctx-hidden-note{font-size:11px;color:var(--text-muted);margin-top:6px}
      .score-bar{display:inline-block;width:46px;height:4px;border-radius:99px;background:var(--surface-glass-hover);
        overflow:hidden;vertical-align:middle;margin-left:6px}
      .score-bar > i{display:block;height:100%;border-radius:99px}
      .ctx-graph-section{margin-top:6px}
      .ctx-mini-graph{display:block;width:100%;height:auto;margin-top:6px;
        background:radial-gradient(circle at 50% 50%,rgba(var(--accent-rgb),.07),transparent 70%);
        border:1px solid var(--border-subtle);border-radius:12px}
      .ctx-graph-node{cursor:pointer;transition:opacity .15s}
      /* Hover only where a real pointer exists. This node is the mini-graph's
         tap target — it carries the long-press sheet, inside a panel that is a
         full-screen view on phone — so without the guard a tap leaves it stuck
         highlighted until the user taps elsewhere. :active gives the tap its
         own press feedback, and never sticks. */
      @media (hover:hover){.ctx-graph-node:hover{opacity:1;stroke:var(--text-primary);stroke-width:1.5}}
      .ctx-graph-node:active{opacity:1;stroke:var(--text-primary);stroke-width:2}
      .ctx-graph-label{font-size:9px;fill:var(--text-secondary);pointer-events:none}
      .ctx-graph-label-center{font-size:9.5px;fill:var(--text-muted);font-style:italic}
    `;
    document.head.appendChild(el);
  }

  /**
   * A section header rendered as a button (tap + keyboard operable), carrying
   * the collapsed/expanded state in aria-expanded and a caret glyph. Collapsing
   * is a phone affordance only — context-panel.css forces the body visible at
   * >=1024px regardless of aria-expanded, so desktop density is unaffected.
   * `title` may contain markup (the deep-connections header embeds an icon and
   * a count badge) — callers control it, it is never raw user content.
   *
   * `open` reflects the EFFECTIVE state, not just the phone-only
   * `_openSections` set: at desktop width the CSS forces every section body
   * visible regardless of `_openSections`, so aria-expanded="false" there
   * would be a real accessibility defect (a screen reader announcing
   * "collapsed" for content that is actually in view), not just a cosmetic
   * caret mismatch. viewport.isDesktop() is re-checked on every render(), and
   * init() subscribes to viewport.onChange() to re-render whenever the
   * device class changes — including a live resize across the 1024px
   * boundary after the initial render, not only at first load — so this
   * stays truthful rather than only being correct at mount time.
   */
  _sectionHead(title, key) {
    const open = viewport.isDesktop() || this._openSections.has(key);
    return `<button class="section-title" data-section="${key}" aria-expanded="${open}">
      <span class="section-caret" aria-hidden="true">${open ? "▾" : "▸"}</span>${title}
    </button>`;
  }

  renderDeepConnectionsSection(deepConnections) {
    if (!deepConnections || deepConnections.length === 0) return "";

    const items = deepConnections
      .map((conn) => {
        const preview = this.truncateText(conn.target_content_preview || "", 150);
        const score = conn.deep_weight ? `${Math.round(conn.deep_weight * 100)}%` : "";
        const axis = (conn.relationship_axis || []).slice(0, 2);

        return `
          <div class="context-item kb-note-item has-deep-analysis" data-id="${conn.target_id}" data-score="${conn.deep_weight || 0}">
            <div class="item-content">
              ${conn.connection_type ? `
                <div class="connection-type-badge">
                  ${this.formatConnectionType(conn.connection_type)}
                </div>` : ""}
              <p class="item-preview">${this.escapeHtml(preview)}</p>
              ${conn.explanation ? `
                <p class="deep-explanation">${this.escapeHtml(conn.explanation)}</p>` : ""}
              ${axis.length > 0 ? `
                <div class="relationship-axis">
                  ${axis.map((a) => `<span class="axis-badge">${this.escapeHtml(a)}</span>`).join("")}
                </div>` : ""}
              <div class="item-actions">
                <button class="item-action-btn view-note-btn" data-message-id="${conn.target_id}">View</button>
              </div>
            </div>
            ${score ? `<div class="item-score kb-score">${score}</div>` : ""}
          </div>
        `;
      })
      .join("");

    return `
      <div class="context-section deep-connections-section">
        ${this._sectionHead(
          `<span style="margin-right:0.4rem;color:var(--accent-purple)">${icon("brain")}</span>
          Tiefe Verbindungen
          <span class="deep-count-badge">${deepConnections.length}</span>`,
          "deep"
        )}
        <div class="context-items kb-notes">
          ${items}
        </div>
      </div>
    `;
  }

  renderSection(title, items, type, key) {
    if (!items || items.length === 0) return "";

    return `
      <div class="context-section">
        ${this._sectionHead(title, key)}
        <div class="context-items ${type}">
          ${items.map((item) => this.renderItem(item, type)).join("")}
        </div>
      </div>
    `;
  }

  renderItem(item, type) {
    switch (type) {
      case "notes":
        return this.renderNoteItem(item);
      case "kb-notes":
        return this.renderKBNoteItem(item);
      case "images":
        return this.renderImageItem(item);
      case "connections":
        return this.renderConnectionItem(item);
      default:
        return "";
    }
  }

  renderNoteItem(item) {
    const preview = this.truncateText(item.content || "", 150);
    const score = item.score ? `${Math.round(item.score * 100)}%` : "";
    const messageId = item.message_id || item.id;
    const conversationId = item.conversation_id;

    return `
      <div class="context-item note-item" data-id="${messageId}" data-score="${item.score || 0}" data-conversation-id="${
      conversationId || ""
    }">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(preview)}</p>
          ${
            item.tags && item.tags.length > 0
              ? `
            <div class="item-tags">
              ${item.tags
                .slice(0, 3)
                .map(
                  (tag) => `<span class="tag">${this.escapeHtml(tag)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          <div class="item-actions">
            <button class="item-action-btn ctx-backlink-btn" onclick="window.contextPanel && window.contextPanel._insertBacklink('${messageId}')" title="Als Backlink in die Notiz einfügen" aria-label="Als Backlink in die Notiz einfügen">⊕ Backlink</button>
            <button class="item-action-btn view-conversation-btn" data-message-id="${messageId}" title="Vollständige Unterhaltung ansehen" aria-label="Vollständige Unterhaltung ansehen">
              Conversation
            </button>
          </div>
        </div>
        ${this._scoreBadge(item.score)}
      </div>
    `;
  }

  renderKBNoteItem(item) {
    const preview = this.truncateText(item.content || "", 150);
    const score = `${Math.round(item.weight * 100)}%`;
    const messageId = item.id;
    const reasons = item.reasons || [];

    // Layer 2: Deep connection analysis
    const connectionType = item.connection_type;
    const deepExplanation = item.deep_explanation;
    const relationshipAxis = item.relationship_axis || [];

    return `
      <div class="context-item kb-note-item ${connectionType ? 'has-deep-analysis' : ''}" data-id="${messageId}" data-score="${item.weight || 0}">
        <div class="item-content">
          ${
            connectionType
              ? `
            <div class="connection-type-badge">
              ${this.formatConnectionType(connectionType)}
            </div>
          `
              : ""
          }
          <p class="item-preview">${this.escapeHtml(preview)}</p>
          ${
            deepExplanation
              ? `
            <p class="deep-explanation">${this.escapeHtml(deepExplanation)}</p>
          `
              : ""
          }
          ${
            relationshipAxis.length > 0
              ? `
            <div class="relationship-axis">
              ${relationshipAxis
                .map(
                  (axis) => `<span class="axis-badge">${this.escapeHtml(axis)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          ${
            reasons.length > 0
              ? `
            <div class="item-reasons">
              ${reasons
                .map(
                  (reason) => `<span class="reason-badge">${this.escapeHtml(reason)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          <div class="item-actions">
            <button class="item-action-btn view-note-btn" data-message-id="${messageId}" title="Notiz ansehen" aria-label="Notiz ansehen">
              View
            </button>
          </div>
        </div>
        <div class="item-score kb-score" title="Connection Strength">${score}</div>
      </div>
    `;
  }

  renderImageItem(item) {
    const imageUrl = item.media_url || `/api/media/render/${item.media_id}`;

    return `
      <div class="context-item image-item" data-id="${
        item.message_id || item.id
      }">
        <img src="${imageUrl}" alt="Related image" loading="lazy">
      </div>
    `;
  }

  renderConnectionItem(edge) {
    return `
      <div class="context-item connection-item">
        <div class="connection-label">${this.escapeHtml(
          edge.relationship || "related"
        )}</div>
        <div class="connection-strength">${Math.round(
          (edge.weight || 0.5) * 100
        )}%</div>
      </div>
    `;
  }

  renderTags() {
    // Extract tags from all items
    const allTags = new Set();

    if (this.contextData?.relatedNotes?.items) {
      this.contextData.relatedNotes.items.forEach((item) => {
        if (item.tags) {
          item.tags.forEach((tag) => allTags.add(tag));
        }
      });
    }

    if (this.contextData?.searchResults?.results) {
      this.contextData.searchResults.results.forEach((item) => {
        if (item.tags) {
          item.tags.forEach((tag) => allTags.add(tag));
        }
      });
    }

    if (allTags.size === 0) return "";

    return `
      <div class="context-section">
        ${this._sectionHead("Tags", "tags")}
        <div class="context-tags">
          ${Array.from(allTags)
            .map(
              (tag) =>
                `<span class="context-tag" data-tag="${this.escapeHtml(
                  tag
                )}">${this.escapeHtml(tag)}</span>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  attachEventListeners() {
    // Click on note items (load into editor)
    document.querySelectorAll(".note-item").forEach((item) => {
      item.addEventListener("click", (e) => {
        // Don't trigger if clicking on button
        if (e.target.closest(".view-conversation-btn")) return;

        const id = item.dataset.id;
        if (this.onItemClick) {
          this.onItemClick("note", id);
        }
      });
    });

    // Click on KB note items (load into editor)
    document.querySelectorAll(".kb-note-item").forEach((item) => {
      item.addEventListener("click", (e) => {
        // Don't trigger if clicking on button
        if (e.target.closest(".view-note-btn")) return;

        const id = item.dataset.id;
        if (this.onItemClick) {
          this.onItemClick("note", id);
        }
      });
    });

    // Click on "View Conversation" buttons
    document.querySelectorAll(".view-conversation-btn").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation(); // Prevent note loading
        const messageId = btn.dataset.messageId;
        await this.showFullConversation(messageId);
      });
    });

    // Click on "View Note" buttons for KB items
    document.querySelectorAll(".view-note-btn").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation(); // Prevent note loading
        const messageId = btn.dataset.messageId;
        if (this.onItemClick) {
          this.onItemClick("note", messageId);
        }
      });
    });

    // Click on tags
    document.querySelectorAll(".context-tag").forEach((tag) => {
      tag.addEventListener("click", () => {
        const tagName = tag.dataset.tag;
        if (this.onItemClick) {
          this.onItemClick("tag", tagName);
        }
      });
    });
  }

  async showFullConversation(messageId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      // First, get the message to find its conversation_id
      const messageResponse = await fetch(
        `${API_BASE}/api/messages/${messageId}`
      );
      if (!messageResponse.ok) {
        throw new Error("Failed to load message");
      }

      const message = await messageResponse.json();
      const conversationId = message.conversation_id;

      if (!conversationId) {
        throw new Error("No conversation found for this message");
      }

      // Lazy: the renderer is only needed once a conversation is opened, and
      // the initial payload has no headroom (bundle-budget.test.js).
      const render = await import("./conversation-render.js");
      const dialog = { id: conversationId, title: "", items: [], nextOffset: null, notice: "" };
      const loadPage = async (offset) => {
        const res = await fetch(
          `${API_BASE}/api/conversations/${conversationId}/dialog?offset=${offset}&limit=${DIALOG_PAGE}`
        );
        if (!res.ok) throw new Error("Failed to load conversation");
        const page = await res.json();
        dialog.title = page.title || dialog.title;
        dialog.items.push(...page.items);
        dialog.nextOffset = page.next_offset;
        return page.items;
      };
      dialog.loadMore = async () => loadPage(dialog.nextOffset);

      // The opened note may sit beyond the first page: keep paging until it
      // shows up, the conversation ends, or the cap is hit.
      const holdsTarget = (items) => items.some((it) => it.message_id === messageId);
      let found = holdsTarget(await loadPage(0));
      for (let pages = 1; !found && dialog.nextOffset != null && pages < MAX_HIGHLIGHT_PAGES; pages++) {
        found = holdsTarget(await dialog.loadMore());
      }
      if (!found && dialog.nextOffset != null) {
        dialog.notice = "Die geöffnete Notiz liegt weiter hinten im Gespräch. Mit „Mehr laden“ weiterlesen.";
      }

      this.renderConversationModal(dialog, messageId, render);
    } catch (error) {
      console.error("Failed to load conversation:", error);
      toast.error(`Fehler beim Laden der Conversation: ${error.message}`);
    }
  }

  renderConversationModal(dialog, highlightMessageId, render) {
    // Create modal if it doesn't exist
    let modal = document.getElementById("conversationModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "conversationModal";
      modal.className = "conversation-modal";
      document.body.appendChild(modal);
    }

    const { renderDialog, escapeHtml } = render;
    const turnCount = (items) => items.filter((it) => it.type === "turn").length;

    modal.innerHTML = `
      <div class="modal-overlay" onclick="this.parentElement.remove()"></div>
      <div class="modal-content conversation-modal-content">
        <div class="modal-header">
          <h2>${escapeHtml(dialog.title || "Gespräch")}</h2>
          <p class="modal-subtitle"></p>
          <button class="conversation-toc-toggle">Übersicht</button>
          <button class="modal-close" onclick="this.closest('.conversation-modal').remove()">✕</button>
        </div>
        <div class="modal-body">
          <div class="conversation-toc"></div>
          <div class="conversation-timeline"></div>
        </div>
        <div class="modal-footer">
          <button class="modal-btn secondary conversation-more" hidden>Mehr laden</button>
          <button class="modal-btn secondary" onclick="this.closest('.conversation-modal').remove()">
            Close
          </button>
        </div>
      </div>
    `;

    const toc = modal.querySelector(".conversation-toc");
    const timeline = modal.querySelector(".conversation-timeline");
    const more = modal.querySelector(".conversation-more");

    // Steps rows are display-only here; expanding them lives in the Gespräche
    // workspace, so the rows must not look clickable.
    const append = (items) => {
      timeline.insertAdjacentHTML("beforeend", renderDialog(items));
      timeline.querySelectorAll(".conv-steps:not([disabled])").forEach((b) => {
        b.disabled = true;
        b.title = "Schritte im Reiter Gespräche öffnen";
      });
      [...timeline.querySelectorAll(".conv-turn")]
        .find((el) => el.dataset.messageId === highlightMessageId)
        ?.classList.add("message-highlighted");
      toc.insertAdjacentHTML("beforeend", this.renderConversationToc(items, highlightMessageId));
      more.hidden = dialog.nextOffset == null;
      modal.querySelector(".modal-subtitle").textContent =
        `${turnCount(dialog.items)} Beiträge geladen${dialog.nextOffset == null ? "" : " …"}`;
    };
    append(dialog.items);
    if (dialog.notice) {
      timeline.insertAdjacentHTML("afterbegin", `<p class="conversation-notice">${escapeHtml(dialog.notice)}</p>`);
    }

    more.addEventListener("click", async () => {
      more.disabled = true;
      try {
        append(await dialog.loadMore());
      } catch (error) {
        toast.error(`Fehler beim Laden: ${error.message}`);
      }
      more.disabled = false;
    });

    // Show modal
    modal.style.display = "block";

    // TOC entry click → scroll the matching timeline message into view and
    // move the active highlight (TOC + timeline) to it.
    toc.addEventListener("click", (e) => {
      const entry = e.target.closest(".toc-entry");
      if (!entry) return;
      const target = [...timeline.querySelectorAll(".conv-turn")].find(
        (el) => el.dataset.messageId === entry.dataset.messageId
      );
      if (!target) return;

      modal
        .querySelectorAll(".message-highlighted")
        .forEach((el) => el.classList.remove("message-highlighted"));
      modal
        .querySelectorAll(".toc-entry-active")
        .forEach((el) => el.classList.remove("toc-entry-active"));

      target.classList.add("message-highlighted");
      entry.classList.add("toc-entry-active");
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    // Mobile: toggle the TOC sidebar
    const tocToggle = modal.querySelector(".conversation-toc-toggle");
    if (tocToggle) {
      tocToggle.addEventListener("click", () => {
        toc.classList.toggle("toc-open");
      });
    }

    // Scroll to highlighted message (timeline + TOC) on open
    setTimeout(() => {
      const highlighted = modal.querySelector(".message-highlighted");
      if (highlighted) {
        highlighted.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      const activeTocEntry = modal.querySelector(".toc-entry-active");
      if (activeTocEntry) {
        activeTocEntry.scrollIntoView({ block: "center" });
      }
    }, 100);
  }

  renderConversationToc(items, highlightMessageId) {
    return items
      .filter((it) => it.type === "turn")
      .map((it) => {
        const isActive = it.message_id === highlightMessageId;
        const roleIcon = it.role === "user" ? "user" : "robot";
        return `
          <button class="toc-entry ${
            isActive ? "toc-entry-active" : ""
          }" data-message-id="${this.escapeHtml(it.message_id)}">
            <span class="toc-role">${icon(roleIcon)}</span>
            <span class="toc-preview">${this.escapeHtml(
              previewText(it.content || "")
            )}</span>
            <span class="toc-time">${formatTocTimestamp(
              it.created_at
            )}</span>
          </button>
        `;
      })
      .join("");
  }

  _renderBacklinksSection() {
    const items = (this.contextData?.backlinksData?.backlinks) || [];
    if (items.length === 0) return "";

    const rows = items.map((b) => `
      <div class="context-item note-item" data-id="${b.id}">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(this.truncateText(b.content || "", 150))}</p>
        </div>
      </div>
    `).join("");

    return `
      <div class="context-section">
        ${this._sectionHead(`⤺ Backlinks (${items.length})`, "backlinks")}
        <div class="context-items notes">${rows}</div>
      </div>
    `;
  }

  _renderSuggestionsSection() {
    // Button + items share one wrapper so the CSS collapse rule
    // (.section-title[aria-expanded="false"] + *), which only reaches the
    // single immediate next sibling, hides both together instead of only
    // whichever element happened to land right after the header button.
    return `
      <div class="context-section ctx-suggestions-section">
        ${this._sectionHead("Vorschläge", "suggestions")}
        <div class="section-body">
          <button class="refresh-btn ctx-suggest-btn" id="ctxSuggestBtn">Verwandtes vorschlagen</button>
          <div class="context-items suggestions" id="ctxSuggestionItems">
            ${this._renderSuggestionItems()}
          </div>
        </div>
      </div>
    `;
  }

  _renderSuggestionItems() {
    const suggestions = this.contextData?.suggestions;
    if (suggestions === null || suggestions === undefined) return "";
    if (suggestions.length === 0) {
      return `<p class="context-hint">Keine offenen Vorschläge.</p>`;
    }
    return suggestions.map((s) => `
      <div class="context-item suggestion-item">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(this.truncateText(s.target_content || "", 150))}</p>
          <p class="context-hint">${this.escapeHtml(s.reason || "")}</p>
        </div>
        <div class="item-actions">
          <button class="item-action-btn ctx-confirm-btn" data-edge-id="${s.edge_id}" title="Verknüpfung bestätigen" aria-label="Verknüpfung bestätigen">✓ Bestätigen</button>
          <button class="item-action-btn ctx-dismiss-btn" data-edge-id="${s.edge_id}" title="Vorschlag verwerfen" aria-label="Vorschlag verwerfen">✕ Verwerfen</button>
        </div>
      </div>
    `).join("");
  }

  // Helper methods
  // Renders the current note's KB neighborhood as a radial graph with labels.
  // Hovering a node shows the glass card (real summary/tags via enriched ego-graph).
  _renderNeighborhoodGraph(kbRelated) {
    const nodes = (kbRelated && kbRelated.nodes) || [];
    const edges = (kbRelated && kbRelated.edges) || [];
    this._egoNeighborData = new Map();
    if (nodes.length < 2 || edges.length === 0) return "";

    const nodeById = new Map(nodes.map((n) => [n.id, n]));

    // Strongest edge per neighbor (either direction, excluding the note itself)
    const edgeById = new Map();
    edges.forEach((e) => {
      const other = e.target === this.currentNoteId ? e.source
        : e.source === this.currentNoteId ? e.target : null;
      if (!other || other === this.currentNoteId) return;
      const prev = edgeById.get(other);
      if (!prev || (e.weight || 0) > (prev.weight || 0)) edgeById.set(other, e);
    });

    const neighbors = [...edgeById.entries()]
      .map(([id, edge]) => ({ id, w: edge.weight || 0, edge }))
      .sort((a, b) => b.w - a.w)
      .slice(0, 8);
    if (neighbors.length === 0) return "";

    const cx = 160, cy = 140, R = 92;
    const color = (w) => (w >= 0.7 ? "#22c55e" : w >= 0.4 ? "var(--accent-blue-light)" : "var(--accent-blue)");
    let lines = "";
    let dots = "";
    let labels = "";
    neighbors.forEach((nb, i) => {
      const node = nodeById.get(nb.id) || {};
      this._egoNeighborData.set(nb.id, { node, edge: nb.edge });

      const ang = (i / neighbors.length) * Math.PI * 2 - Math.PI / 2;
      const cos = Math.cos(ang), sin = Math.sin(ang);
      const x = cx + cos * R;
      const y = cy + sin * R;
      const r = 5 + (nb.w || 0) * 7;
      const op = (0.12 + (nb.w || 0) * 0.3).toFixed(2);
      lines += `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="rgba(var(--surface-rgb),${op})" stroke-width="1"/>`;
      dots += `<circle class="ctx-graph-node" data-graph-id="${nb.id}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}" fill="${color(nb.w)}" onclick="window.contextPanel && window.contextPanel._openNeighbor('${nb.id}')"></circle>`;

      // Radial label just outside the node
      const lx = cx + cos * (R + r + 7);
      const ly = cy + sin * (R + r + 7);
      const anchor = cos > 0.35 ? "start" : cos < -0.35 ? "end" : "middle";
      const dy = sin > 0.35 ? 9 : sin < -0.35 ? -4 : 3;
      labels += `<text class="ctx-graph-label" x="${lx.toFixed(1)}" y="${(ly + dy).toFixed(1)}" text-anchor="${anchor}">${this.escapeHtml(shortLabel(node.content, 15))}</text>`;
    });

    const centerNode = nodeById.get(this.currentNoteId) || {};
    const centerLabel = this.escapeHtml(shortLabel(centerNode.content, 18));

    return `
      <div class="context-section ctx-graph-section">
        ${this._sectionHead("⟢ Nachbarschaft dieser Notiz", "neighborhood")}
        <svg class="ctx-mini-graph" viewBox="0 0 320 280" width="100%" preserveAspectRatio="xMidYMid meet">
          ${lines}
          <circle cx="${cx}" cy="${cy}" r="17" fill="none" stroke="var(--accent-blue-light)" stroke-width="1" opacity="0.4"/>
          <circle cx="${cx}" cy="${cy}" r="11" fill="var(--accent-blue)" stroke="var(--primary-medium)" stroke-width="1.5"/>
          <text class="ctx-graph-label ctx-graph-label-center" x="${cx}" y="${cy + 30}" text-anchor="middle">${centerLabel}</text>
          ${dots}
          ${labels}
        </svg>
      </div>`;
  }

  // Hover wiring for the mini-graph nodes → glass card next to the node.
  // Pointer devices only: on phone there is no hover, so the equivalent
  // affordance is the long-press → sheet path registered once in init()
  // (delegated on the persistent container, not these per-render nodes).
  // Without this guard, mouseenter would still fire from a tap's synthetic
  // pointer events on some touch browsers, leaving a hover card stuck open
  // with no hover-driven way to dismiss it on a device with no mouse.
  _attachGraphHoverListeners() {
    if (viewport.isPhone()) return;
    const content = document.getElementById("contextContent");
    if (!content) return;
    content.querySelectorAll(".ctx-graph-node").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const data = this._egoNeighborData.get(el.dataset.graphId);
        if (!data) return;
        const { node, edge } = data;
        this._hoverCard.show(
          {
            content: node.content,
            summary: node.summary,
            tags: node.tags || [],
            intent: node.intent,
            createdAt: node.created_at,
            clusterId: node.cluster_id,
            accentColor: clusterColor(node.cluster_id ?? null),
            connection: edge
              ? {
                  label: "Zur aktuellen Notiz",
                  weight: edge.weight,
                  type: edge.connection_type ? humanizeType(edge.connection_type) : null,
                  axis: edge.relationship_axis,
                  explanation: edge.deep_explanation,
                  reasons: edge.reasons,
                }
              : null,
          },
          el.getBoundingClientRect()
        );
      });
      el.addEventListener("mouseleave", () => this._hoverCard.hide());
    });
  }

  _openNeighbor(id) {
    if (this.onItemClick) this.onItemClick("note", id);
    else if (window.app && typeof window.app.loadNote === "function") window.app.loadNote(id);
  }

  // Touch equivalent of the neighborhood graph's hover card + click-to-open:
  // long-pressing a .ctx-graph-node (see the delegated onLongPress in init())
  // opens a sheet offering the same two actions the desktop path exposes
  // (click the node to open it; the ⊕ Backlink button on note cards elsewhere
  // in the panel to link it) so neither is reachable only via hover or a
  // node-only click.
  async _openItemSheet(id) {
    if (!id) return;
    const choice = await openSheet({
      title: "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "backlink", icon: "⊕", label: "Als Backlink einfügen" },
      ],
    });
    if (choice === "open") this._openNeighbor(id);
    else if (choice === "backlink") this._insertBacklink(id);
  }

  _titleForId(id) {
    const d = this.contextData || {};
    const pools = [...(d.relatedNotes?.items || []), ...(d.searchResults?.results || [])];
    let txt = (pools.find((it) => (it.message_id || it.id) === id) || {}).content || "";
    if (!txt && d.kbRelated?.nodes) {
      txt = (d.kbRelated.nodes.find((n) => n.id === id) || {}).content || "";
    }
    return (txt || "Notiz").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 40);
  }

  // Insert a backlink to this note into the editor (via the global FocusWriter).
  _insertBacklink(id) {
    const title = this._titleForId(id);
    if (window.focusWriter && typeof window.focusWriter.insertBacklink === "function") {
      window.focusWriter.insertBacklink(title, id);
      toast.success("Backlink eingefügt");
    } else {
      toast.error("Editor nicht verfügbar");
    }
  }

  transformKBEdgesToNotes(kbRelated) {
    if (!kbRelated || !kbRelated.edges || !kbRelated.nodes) {
      return [];
    }

    const nodeMap = new Map();
    kbRelated.nodes.forEach(node => {
      nodeMap.set(node.id, node);
    });

    // Transform edges into note-like items with target node content
    return kbRelated.edges
      .filter(edge => edge.target !== this.currentNoteId) // Exclude self-references
      .map(edge => {
        const targetNode = nodeMap.get(edge.target);
        if (!targetNode) return null;

        return {
          id: targetNode.id,
          content: targetNode.content,
          created_at: targetNode.created_at,
          weight: edge.weight,
          reasons: edge.reasons || [],
          // Layer 2: Deep LLM analysis
          connection_type: edge.connection_type,
          deep_explanation: edge.deep_explanation,
          relationship_axis: edge.relationship_axis || [],
          deep_analysis_weight: edge.deep_analysis_weight,
          source: "kb_graph"
        };
      })
      .filter(item => item !== null)
      .sort((a, b) => b.weight - a.weight); // Sort by weight descending
  }

  isImage(item) {
    return (
      item.media_id ||
      item.media_url ||
      (item.content && item.content.includes("<img"))
    );
  }

  deduplicateItems(items) {
    const seen = new Set();
    return items.filter((item) => {
      const id = item.message_id || item.id;
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
  }

  truncateText(text, maxLength) {
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength) + "...";
  }

  formatConnectionType(connectionType) {
    if (!connectionType) return "";
    // Convert snake_case to Title Case
    return connectionType
      .split("_")
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ");
  }

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  // Public API
  clear() {
    this._suggestionRequest = null;
    this.currentNoteId = null;
    this.contextData = null;

    const content = document.getElementById("contextContent");
    if (content) {
      content.innerHTML = `
        <div class="context-empty">
          <p>Speicher eine Notiz, um verwandte Inhalte zu sehen</p>
        </div>
      `;
    }
  }

  hide() {
    const panel = document.querySelector(".context-panel");
    if (panel) {
      panel.hidden = true;
      panel.setAttribute("aria-hidden", "true");
    }
  }

  show() {
    const panel = document.querySelector(".context-panel");
    if (panel) {
      panel.hidden = false;
      panel.setAttribute("aria-hidden", "false");
    }
  }

  setInstrumentNavigation({ visible, active, workMode = "work-node" }) {
    const container = document.getElementById(this.containerId);
    const tabs = container?.querySelector(".right-instrument-tabs");
    if (!tabs) return;
    tabs.hidden = !visible;
    const workTab = tabs.querySelector('[data-instrument="work-node"], [data-instrument="work-overview"]');
    if (workTab) workTab.dataset.instrument = workMode;
    for (const tab of tabs.querySelectorAll('[role="tab"]')) {
      const selected = tab.dataset.instrument === active;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    }
  }

  toggleCollapse() {
    this.isCollapsed = !this.isCollapsed;
    try {
      localStorage.setItem("ctx_rail_collapsed", this.isCollapsed ? "1" : "0");
    } catch (_) {}
    this.applyRailState();
  }

  expand() {
    this.isCollapsed = false;
    try { localStorage.setItem("ctx_rail_collapsed", "0"); } catch (_) {}
    this.applyRailState();
  }

  collapse() {
    this.isCollapsed = true;
    try { localStorage.setItem("ctx_rail_collapsed", "1"); } catch (_) {}
    this.applyRailState();
  }

  // Drives the rail at container level (width), plus chevron + header button state.
  applyRailState() {
    const container = document.getElementById("context-panel-container");
    if (container) container.classList.toggle("collapsed", this.isCollapsed);

    const toggleIcon = document.querySelector("#toggleCollapse .rotate");
    if (toggleIcon) toggleIcon.classList.toggle("down", !this.isCollapsed);

    const toggleBtn = document.getElementById("toggleCollapse");
    if (toggleBtn) toggleBtn.title = this.isCollapsed ? "Erweitern" : "Minimieren";

    const railBtn = document.getElementById("toggleRail");
    if (railBtn) railBtn.classList.toggle("active", !this.isCollapsed);
  }
}

export default ContextPanel;
