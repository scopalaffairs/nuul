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
import { loadLayout, saveLayout } from "./canvas-store.js";

let stylesInjected = false;

/** Camera/layout writes are debounced by this much — a pan gesture produces a
 *  stream of zoom events, and localStorage.setItem is synchronous. */
const SAVE_DEBOUNCE_MS = 300;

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
    // The persisted layout seeds user state once, at mount. camera comes back
    // exactly as left; cards are rendered from their positions by the cards
    // task. loadLayout never throws — a corrupt value starts an empty board,
    // by design (see canvas-store.js).
    const layout = loadLayout();
    this.state.camera = layout.camera;
    this._applyCamera();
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
    /* touch-action:none so wheel/pinch/drag reach d3.zoom instead of scrolling
       the pane — the shell never scrolls, so there is nothing to lose here. */
    .cv-viewport{flex:1;position:relative;min-height:0;overflow:hidden;touch-action:none}
    /* The world moves by transform only — never top/left — so pans and zooms
       stay on the compositor. */
    .cv-world{position:absolute;transform-origin:0 0;will-change:transform}
    .cv-hint{color:var(--text-muted);font-size:14px;text-align:center;padding:24px;
      position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none}`;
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
      </div>
      <div class="cv-viewport">
        <div class="cv-world"></div>
        <div class="cv-hint">Füge Notizen hinzu, um das Board zu füllen.</div>
      </div>`;
    this.host.appendChild(this.root);
    this.viewportEl = this.root.querySelector(".cv-viewport");
    this.worldEl = this.root.querySelector(".cv-world");
    this.hintEl = this.root.querySelector(".cv-hint");

    // d3.zoom owns the gesture stream (wheel, drag-pan, pinch) and reports one
    // transform; _setCamera is the single seam between d3 and state.
    this.zoom = d3.zoom()
      .scaleExtent([0.25, 2.5])
      .on("zoom", (ev) => this._setCamera(ev.transform))
      .on("end", () => this._scheduleSave());
    d3.select(this.viewportEl).call(this.zoom).on("dblclick.zoom", null);
  }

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

  /** Synchronous reveal first — that IS the switch. The stale gate is what
   *  makes a revisit free: nothing invalidated, no work at all. _revalidate is
   *  filled in by the staleness task; the gate is the contract the guard pins. */
  show(noteId) {
    this.root.classList.add("is-active");   // synchronous — before any await
    this._currentNoteId = noteId ?? null;
    this._restoreCamera();
    if (this._stale) { this._stale = false; this._revalidate(); }
  }

  _revalidate() {
    // Stub: card content does not exist yet in the skeleton task. What matters
    // here is the gate in show(), not the body — see workspace-state.test.js.
  }

  hide() {
    this._flushSave();
    this.root.classList.remove("is-active");
  }
}
