/**
 * CanvasView — a spatial board of note cards.
 *
 * An infinite, pannable/zoomable plane (d3.zoom) holding cards the user placed
 * there. The arrangement is the content: camera and card positions are user
 * state, live in `this.state`, survive every workspace switch for free
 * (hide() never tears down) and survive reloads through canvas-store.js.
 *
 * A workspace by the deciding question — you can *be* there. Contract:
 *   mount(host)   build DOM once, append to host. Called at most once.
 *   show(noteId)  add "is-active" synchronously, before any await. noteId is
 *                 the note open in the editor: its card gets the is-current
 *                 mark; the camera never moves for it.
 *   hide()        remove "is-active". Never destroy DOM or state.
 *
 * Lazy by construction: the registry descriptor import()s this module, so it
 * is never on the boot path. Styles are injected from the module (the lazy
 * surface pattern) — no index.html edit, which is the whole point.
 */
import * as d3 from "d3";
import toast from "../utils/toast.js";
import { openSheet } from "./sheet.js";
import { loadLayout, saveLayout } from "./canvas-store.js";

let stylesInjected = false;

/** Camera/layout writes are debounced by this much — a pan gesture produces a
 *  stream of zoom events, and localStorage.setItem is synchronous. */
const SAVE_DEBOUNCE_MS = 300;

/** Movement below this many screen px between pointerdown and pointerup is a
 *  tap (open the note), not a drag. Both gestures live on the same surface, so
 *  the threshold is what keeps "open" from becoming "nudge". */
const DRAG_THRESHOLD_PX = 4;

/** Card box width in world units; the spawn offset below centres new cards. */
const CARD_W = 240;

/** New cards cascade by this many world px per unpositioned card, so a run of
 *  adds does not stack into one invisible pile. */
const CASCADE_PX = 24;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** CSS.escape with a fallback: note ids are uuids in practice, but the
 *  selector must not break on a stray quote — and jsdom has no global CSS. */
const escSel = (s) =>
  globalThis.CSS?.escape ? CSS.escape(s) : String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"');

/** Title = first content line, markdown stripped; snippet = the rest, one
 *  line. In the spirit of timeline-view's firstLine — a card and a timeline
 *  row summarise a note the same way. */
function firstLine(content) {
  const lines = String(content || "").split("\n").map((l) => l.trim()).filter(Boolean);
  const strip = (l) => l.replace(/^#{1,6}\s*/, "").replace(/^[-*>]\s+/, "").replace(/[*_`]/g, "");
  return {
    title: strip(lines[0] || ""),
    snippet: strip(lines.slice(1).join(" ")).replace(/\s+/g, " ").slice(0, 140),
  };
}

export class CanvasView {
  /** Same constructor shape as GraphView/TimelineView so the shell's _mount
   *  stays generic. `onLeave` is accepted for uniformity and dropped: opening
   *  a card goes through onOpenNote(id, { leave: true }) — reading happens in
   *  the editor. */
  constructor({ apiBase = "", onOpenNote = null, onLeave = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;

    /** User state — the camera the user placed and the cards they arranged.
     *  It survives every workspace switch, which is why it lives on the
     *  instance and not in the DOM or a global. cards: noteId → { x, y,
     *  title, snippet }; camera: { x, y, k } | null. */
    this.state = { camera: null, cards: new Map() };
    this._stale = false;
    this._currentNoteId = null;
    this._saveTimer = 0;
    this._drag = null;
    this._pickToken = 0;
    this._hydration = Promise.resolve();

    // Card content goes stale when anything is written; the current-note mark
    // when the open note changes. The view subscribes itself: a dependsOn
    // field in the registry would make the shell responsible for knowing what
    // invalidates a board. Written out rather than looped so the event names
    // stay greppable literals — workspace-state.test.js reads this file as
    // text, and a loop variable tells it nothing.
    const invalidate = () => { this._stale = true; };
    window.addEventListener("agentic:note-current", invalidate);
    window.addEventListener("agentic:note-saved", invalidate);

    this.host = null;
    this.root = null;
  }

  /** Workspace contract: build DOM once and append it to `host`.
   *  `host` is #workspace-host in the app shell, which is position: relative
   *  and sized to the editor pane — this view is a pane inside the shell, not
   *  a layer over it. */
  mount(host) {
    this.host = host;
    this._injectStyles();
    this._build();
    // The persisted layout seeds user state once, at mount. The camera comes
    // back exactly as left; persisted cards are re-placed at their positions
    // and their content refetched in place. loadLayout never throws — a
    // corrupt value starts an empty board, by design (see canvas-store.js).
    const layout = loadLayout();
    this.state.camera = layout.camera;
    this._applyCamera();
    this._hydration = this._hydrate(layout.cards);
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    /* Absolute inside #workspace-host (the shell's workspace pane), not fixed over
       the document. No z-index: there is no layer to win, only the pane it fills. */
    .cv-root{position:absolute;inset:0;display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(var(--accent-rgb),.10),transparent 60%),
                 var(--primary-dark)}
    .cv-root.is-active{display:flex}
    .cv-head{display:flex;align-items:center;justify-content:space-between;
      padding:14px calc(18px + var(--safe-r)) 14px calc(18px + var(--safe-l));
      border-bottom:1px solid var(--border-subtle);flex-shrink:0;gap:14px}
    .cv-title{font-size:1.05rem;font-weight:700;color:var(--text-primary);white-space:nowrap}
    .cv-add{min-height:var(--touch-min);padding:0 16px;border-radius:99px;
      background:rgba(var(--panel-rgb),.92);border:1px solid var(--border-subtle);
      color:var(--text-secondary);font-size:13px;cursor:pointer;touch-action:manipulation}
    /* touch-action:none so wheel/pinch/drag reach d3.zoom instead of scrolling
       the pane — the shell never scrolls, so there is nothing to lose here. */
    .cv-viewport{flex:1;position:relative;min-height:0;overflow:hidden;touch-action:none}
    /* The world and every card move by transform only — never top/left — so
       pans, zooms and drags stay on the compositor. */
    .cv-world{position:absolute;transform-origin:0 0;will-change:transform}
    .cv-card{position:absolute;width:${CARD_W}px;padding:12px 14px;border-radius:12px;
      background:rgba(var(--panel-rgb),.92);border:1px solid var(--border-subtle);
      box-shadow:var(--shadow-subtle);cursor:grab;user-select:none;touch-action:none}
    .cv-card:active{cursor:grabbing}
    .cv-card.is-current{border-color:var(--accent-blue-light)}
    .cv-card-title{font-size:14px;font-weight:700;color:var(--text-primary);
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding-right:36px}
    .cv-card-snippet{font-size:12px;color:var(--text-muted);margin-top:4px;
      display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
    .cv-card-remove{position:absolute;top:0;right:0;min-width:var(--touch-min);min-height:var(--touch-min);
      border:0;background:transparent;color:var(--text-muted);font-size:12px;cursor:pointer;
      border-radius:0 12px 0 8px}
    .cv-hint{color:var(--text-muted);font-size:14px;text-align:center;padding:24px;
      position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none}
    .cv-picker{display:flex;flex-direction:column;gap:10px}
    .cv-pick-input{min-height:var(--touch-min);padding:0 14px;border-radius:10px;
      border:1px solid var(--border-subtle);background:rgba(var(--surface-rgb),.06);
      color:var(--text-primary);font-size:var(--text-input-min,16px)}
    .cv-pick-results{display:flex;flex-direction:column;gap:2px;max-height:50vh;overflow:auto}
    .cv-pick-row{min-height:var(--touch-min);display:flex;align-items:center;gap:8px;
      padding:6px 10px;border:0;border-radius:8px;background:transparent;text-align:left;
      color:var(--text-secondary);font-size:14px;cursor:pointer}
    .cv-pick-row small{color:var(--text-muted)}
    .cv-pick-empty{color:var(--text-muted);font-size:13px;padding:10px;text-align:center}`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.root = document.createElement("div");
    this.root.className = "cv-root workspace";
    this.root.innerHTML = `
      <div class="cv-head">
        <div class="cv-title">⬚ Canvas</div>
        <button class="cv-add" aria-label="Notiz hinzufügen">＋ Notiz</button>
      </div>
      <div class="cv-viewport">
        <div class="cv-world"></div>
        <div class="cv-hint">Füge Notizen hinzu, um das Board zu füllen.</div>
      </div>`;
    this.host.appendChild(this.root);
    this.viewportEl = this.root.querySelector(".cv-viewport");
    this.worldEl = this.root.querySelector(".cv-world");
    this.hintEl = this.root.querySelector(".cv-hint");
    this.root.querySelector(".cv-add").addEventListener("click", () => this._openPicker());

    // d3.zoom owns the plane's gesture stream (wheel, drag-pan, pinch) and
    // reports one transform; _setCamera is the single seam between d3 and
    // state. Card gestures stopPropagation on pointerdown so a card drag
    // never pans the plane underneath it.
    this.zoom = d3.zoom()
      .scaleExtent([0.25, 2.5])
      .on("zoom", (ev) => this._setCamera(ev.transform))
      .on("end", () => this._scheduleSave());
    d3.select(this.viewportEl).call(this.zoom).on("dblclick.zoom", null);

    // Drag tracking lives at window level because a pointer leaves the card
    // mid-drag; the listeners are inert unless _drag says a gesture is open.
    window.addEventListener("pointermove", (ev) => {
      if (this._drag) this._onCardPointerMove(this._drag.id, ev);
    });
    window.addEventListener("pointerup", (ev) => {
      if (this._drag) this._onCardPointerUp(this._drag.id, ev);
    });
  }

  // ---------------------------------------------------------------- camera

  /** The one place a new camera enters: from the d3 zoom handler, from
   *  _restoreCamera, or from a test driving the same seam. */
  _setCamera(t) {
    this.state.camera = { x: t.x, y: t.y, k: t.k };
    this._applyCamera();
  }

  _applyCamera() {
    const c = this.state.camera ?? { x: 0, y: 0, k: 1 };
    this.worldEl.style.transform = `translate(${c.x}px, ${c.y}px) scale(${c.k})`;
  }

  /** Put the user's camera back when the workspace is shown. Reads
   *  this.state — never the DOM — and drives the zoom behaviour so the next
   *  wheel tick continues from the restored transform instead of jumping. */
  _restoreCamera() {
    if (!this.state.camera) return;
    const { x, y, k } = this.state.camera;
    d3.select(this.viewportEl).call(this.zoom.transform, d3.zoomIdentity.translate(x, y).scale(k));
  }

  // ------------------------------------------------------------ persistence

  _scheduleSave() {
    clearTimeout(this._saveTimer);
    this._saveTimer = setTimeout(() => this._flushSave(), SAVE_DEBOUNCE_MS);
  }

  /** Write state to the store now, cancelling any pending debounce. hide()
   *  calls this so the last fraction of a gesture is not lost on a switch. */
  _flushSave() {
    clearTimeout(this._saveTimer);
    saveLayout({
      camera: this.state.camera,
      cards: Object.fromEntries(
        [...this.state.cards].map(([id, c]) => [id, { x: c.x, y: c.y }])
      ),
    });
  }

  /** Re-place persisted cards at their positions and refetch their content in
   *  place. A card whose note no longer loads keeps its position with a
   *  fallback title — a transient error must not silently reshape the board,
   *  and a deleted note is still where the user left it until they remove it. */
  _hydrate(cards) {
    return Promise.allSettled(
      Object.entries(cards).map(([noteId, p]) => this._addNote(noteId, p, { fallback: true }))
    );
  }

  // ----------------------------------------------------------------- cards

  /** Add a note to the board. Returns whether a card was added; adding a note
   *  already on the board is a no-op (and costs no fetch). */
  async _addNote(noteId, pos = null, { fallback = false } = {}) {
    if (this.state.cards.has(noteId)) return false;
    let title = "", snippet = "";
    try {
      const res = await fetch(`${this.apiBase}/api/messages/${noteId}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const note = await res.json();
      ({ title, snippet } = firstLine(note.content));
    } catch (err) {
      if (!fallback) {
        toast.error("Notiz konnte nicht geladen werden.");
        return false;
      }
      title = "Notiz nicht geladen";
    }
    const p = pos ?? this._spawnPosition();
    this.state.cards.set(noteId, { x: p.x, y: p.y, title, snippet });
    this._renderCard(noteId);
    this._updateHint();
    this._scheduleSave();
    return true;
  }

  /** Remove a card from the board. The note itself is never touched — no
   *  request leaves this method; the board is a view, not a container. */
  _removeCard(noteId) {
    if (!this.state.cards.has(noteId)) return;
    this.state.cards.delete(noteId);
    this.worldEl.querySelector(`.cv-card[data-id="${escSel(noteId)}"]`)?.remove();
    this._updateHint();
    this._scheduleSave();
  }

  /** Picker candidates = notes not already on the board. A note can be in
   *  exactly one place on a plane, so offering it again would either stack
   *  two cards or silently move the existing one. */
  _available(notes) {
    return (notes || []).filter((n) => !this.state.cards.has(n.message_id || n.id));
  }

  /** Where a card without a position lands: the viewport's centre in world
   *  coordinates, cascaded a little per card already on the board. */
  _spawnPosition() {
    const c = this.state.camera ?? { x: 0, y: 0, k: 1 };
    const w = this.viewportEl.clientWidth || 360;
    const h = this.viewportEl.clientHeight || 480;
    const n = this.state.cards.size % 5;
    return {
      x: Math.round((w / 2 - c.x) / c.k - CARD_W / 2 + n * CASCADE_PX),
      y: Math.round((h / 2 - c.y) / c.k - 40 + n * CASCADE_PX),
    };
  }

  _renderCard(noteId) {
    const card = this.state.cards.get(noteId);
    const el = document.createElement("div");
    el.className = "cv-card";
    el.dataset.id = noteId;
    el.innerHTML = `
      <div class="cv-card-title">${esc(card.title || "Ohne Titel")}</div>
      <div class="cv-card-snippet">${esc(card.snippet)}</div>
      <button class="cv-card-remove" aria-label="Vom Board entfernen">✕</button>`;
    el.style.transform = `translate(${card.x}px, ${card.y}px)`;
    el.addEventListener("pointerdown", (ev) => this._onCardPointerDown(noteId, ev));
    // The remove button is inside the card's drag surface: its pointerdown
    // must not open a drag, and its click must not read as a tap-to-open.
    el.querySelector(".cv-card-remove").addEventListener("pointerdown", (ev) => ev.stopPropagation());
    el.querySelector(".cv-card-remove").addEventListener("click", (ev) => {
      ev.stopPropagation();
      this._removeCard(noteId);
    });
    this.worldEl.appendChild(el);
    if (noteId === this._currentNoteId) el.classList.add("is-current");
  }

  _cardEl(noteId) {
    return this.worldEl.querySelector(`.cv-card[data-id="${escSel(noteId)}"]`);
  }

  _updateHint() {
    this.hintEl.style.display = this.state.cards.size ? "none" : "flex";
  }

  // ------------------------------------------------------------- card drag

  _onCardPointerDown(noteId, ev) {
    // Keep d3.zoom out of this gesture: without stopPropagation the plane
    // pans along underneath every card drag.
    ev.stopPropagation();
    const card = this.state.cards.get(noteId);
    if (!card) return;
    this._drag = { id: noteId, sx: ev.clientX, sy: ev.clientY, ox: card.x, oy: card.y, moved: false };
  }

  _onCardPointerMove(noteId, ev) {
    const d = this._drag;
    if (!d || d.id !== noteId) return;
    if (!d.moved && Math.hypot(ev.clientX - d.sx, ev.clientY - d.sy) < DRAG_THRESHOLD_PX) return;
    d.moved = true;
    const k = (this.state.camera ?? { k: 1 }).k;
    const card = this.state.cards.get(noteId);
    card.x = Math.round(d.ox + (ev.clientX - d.sx) / k);
    card.y = Math.round(d.oy + (ev.clientY - d.sy) / k);
    const el = this._cardEl(noteId);
    if (el) el.style.transform = `translate(${card.x}px, ${card.y}px)`;
  }

  _onCardPointerUp(noteId, ev) {
    const d = this._drag;
    if (!d || d.id !== noteId) return;
    this._drag = null;
    if (d.moved) {
      this._scheduleSave();
    } else {
      // A tap: reading and writing happen in the editor, so the workspace is
      // left — the same choice Timeline makes for its rows.
      this.onOpenNote?.(noteId, { leave: true });
    }
  }

  // ---------------------------------------------------------------- picker

  async _openPicker() {
    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = `
      <input class="cv-pick-input" type="search" placeholder="Notizen suchen…" aria-label="Notizen suchen">
      <div class="cv-pick-results"></div>`;
    const resultsEl = content.querySelector(".cv-pick-results");

    const row = (id, label, hint = "") =>
      `<button class="cv-pick-row" data-sheet-item="${esc(id)}">${esc(label)}${hint ? ` <small>${esc(hint)}</small>` : ""}</button>`;

    const renderRows = (list, { withCurrent = false } = {}) => {
      const rows = [];
      if (withCurrent && this._currentNoteId && !this.state.cards.has(this._currentNoteId)) {
        rows.push(row(this._currentNoteId, "Aktuelle Notiz", "geöffnet"));
      }
      for (const n of this._available(list)) {
        const id = n.message_id || n.id;
        rows.push(row(id, firstLine(n.content).title || "Ohne Titel"));
      }
      resultsEl.innerHTML = rows.length
        ? rows.join("")
        : `<div class="cv-pick-empty">Keine Notizen gefunden.</div>`;
    };

    // The token guards the race a sheet cannot: a slow "recent" answer must
    // not paint over live search results. Bumped at REQUEST time — last
    // request wins — same pattern as the command palette's _searchToken.
    const load = (url, opts) => {
      const token = ++this._pickToken;
      fetch(url)
        .then((r) => (r.ok ? r.json() : { results: [] }))
        .then((d) => { if (token === this._pickToken) renderRows(d.results, opts); })
        .catch(() => {});
    };

    const recentUrl = `${this.apiBase}/api/messages/recent?limit=20`;
    // Before the first keystroke: recently edited notes.
    load(recentUrl, { withCurrent: true });

    let debounce = 0;
    content.querySelector(".cv-pick-input").addEventListener("input", (ev) => {
      const q = ev.target.value.trim();
      clearTimeout(debounce);
      if (!q) { load(recentUrl, { withCurrent: true }); return; }
      debounce = setTimeout(() => {
        // The palette's proven fast path: lexical only, no embedding call.
        load(`${this.apiBase}/api/analytics/search?query=${encodeURIComponent(q)}&limit=12&semantic=false`);
      }, 300);
    });

    const picked = await openSheet({ title: "Notiz hinzufügen", content });
    // Any answer still in flight belongs to a closed sheet.
    this._pickToken++;
    if (picked) await this._addNote(picked);
  }

  // ------------------------------------------------------------- contract

  /** Synchronous reveal first — that IS the switch. The stale gate is what
   *  makes a revisit free: nothing invalidated, no work at all. The returned
   *  promise is for tests and fire-and-forget callers alike — the shell never
   *  awaits it; the board updates underneath an already-visible pane. */
  show(noteId) {
    this.root.classList.add("is-active");   // synchronous — before any await
    this._currentNoteId = noteId ?? null;
    this._restoreCamera();
    this._markCurrent();
    if (this._stale) { this._stale = false; return this._revalidate(); }
  }

  /** The current note's card carries the mark; the camera never moves for it
   *  — the arrangement is the user's, not the app's. Pure DOM class shuffling,
   *  no network. */
  _markCurrent() {
    for (const el of this.worldEl.querySelectorAll(".cv-card.is-current")) {
      el.classList.remove("is-current");
    }
    if (this._currentNoteId) this._cardEl(this._currentNoteId)?.classList.add("is-current");
  }

  /** Refetch the content of the cards on the board and update titles and
   *  snippets in place. Positions are never touched — the arrangement is user
   *  state, not refetchable data. If EVERY refetch failed the flag is
   *  re-armed, so the next visit retries instead of trusting content a failed
   *  run left behind (see workspace-revalidation.test.js). A save landing
   *  mid-flight is never swallowed: this method only ever sets _stale, and
   *  only on total failure. */
  async _revalidate() {
    const results = await Promise.allSettled(
      [...this.state.cards.keys()].map(async (noteId) => {
        const res = await fetch(`${this.apiBase}/api/messages/${noteId}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const note = await res.json();
        const card = this.state.cards.get(noteId);
        if (!card) return;   // removed while the fetch was in flight
        const { title, snippet } = firstLine(note.content);
        card.title = title;
        card.snippet = snippet;
        const el = this._cardEl(noteId);
        if (el) {
          el.querySelector(".cv-card-title").textContent = title || "Ohne Titel";
          el.querySelector(".cv-card-snippet").textContent = snippet;
        }
      })
    );
    if (results.length && results.every((r) => r.status === "rejected")) {
      this._stale = true;
    }
  }

  hide() {
    this._flushSave();
    this.root.classList.remove("is-active");
  }
}
