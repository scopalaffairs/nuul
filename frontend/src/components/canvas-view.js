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

let stylesInjected = false;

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
        <div class="cv-hint">Füge Notizen hinzu, um das Board zu füllen.</div>
      </div>`;
    this.host.appendChild(this.root);
    this.viewportEl = this.root.querySelector(".cv-viewport");
    this.hintEl = this.root.querySelector(".cv-hint");
  }

  /** Synchronous reveal first — that IS the switch. The stale gate is what
   *  makes a revisit free: nothing invalidated, no work at all. _revalidate is
   *  filled in by the staleness task; the gate is the contract the guard pins. */
  show(noteId) {
    this.root.classList.add("is-active");   // synchronous — before any await
    this._currentNoteId = noteId ?? null;
    if (this._stale) { this._stale = false; this._revalidate(); }
  }

  _revalidate() {
    // Stub: card content does not exist yet in the skeleton task. What matters
    // here is the gate in show(), not the body — see workspace-state.test.js.
  }

  hide() {
    this.root.classList.remove("is-active");
  }
}
