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
import { confirmAction } from "../utils/confirm.js";
import { openSheet } from "./sheet.js";
import { t } from "../i18n.js";
import { loadLayout, saveLayout } from "./canvas-store.js";
import { deleteCanvas, listCanvases, loadCanvas, normalizeWorkId, saveCanvas } from "./canvas-conversation.js";
import { icon } from "../assets/icons.js";
import { workspaceById } from "../workspaces/registry.js";
import {
  DEFAULT_RELATION,
  MAX_LABEL_LEN,
  RELATIONS,
  bowOffset,
  edgePath,
  effectivelyIdentical,
  parallelIndex,
  relationOf,
} from "./canvas-connections.js";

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

/** Cards are auto-height, so a rect is measured from the DOM. jsdom reports 0
 *  for every offsetHeight, and an edge to a zero-height card would collapse
 *  onto the card's top edge — this is the height used when measurement is
 *  unavailable, not a layout constant. */
const CARD_H_FALLBACK = 84;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** CSS.escape with a fallback: note ids are uuids in practice, but the
 *  selector must not break on a stray quote — and jsdom has no global CSS. */
const escSel = (s) =>
  globalThis.CSS?.escape ? CSS.escape(s) : String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"');

/** crypto.randomUUID everywhere it exists (every browser this app targets and
 *  Node's jsdom runner). The fallback keeps the uuid SHAPE because the server
 *  re-mints an id it cannot parse as a uuid, which would silently rename the
 *  connection between the save and the next load. */
function newConnectionId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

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
  constructor({ apiBase = "", onOpenNote = null, onAddNoteToWork = () => {}, onLeave = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onAddNoteToWork = onAddNoteToWork;

    /** User state — the camera the user placed and the cards they arranged.
     *  It survives every workspace switch, which is why it lives on the
     *  instance and not in the DOM or a global. cards: noteId → { x, y,
     *  title, snippet }; camera: { x, y, k } | null.
     *
     *  `canvas` is the saved board this plane is currently showing — a
     *  conversation id, its title, and the membership rule the server wrote it
     *  under — or null while the board is unsaved. The Map's insertion order
     *  is the paint order, and it is what gets persisted as z.
     *
     *  connections: id → { id, source, target, relation, label, createdAt,
     *  updatedAt } — the relations the user drew between cards on THIS board.
     *  They are canvas-local interpretations, never knowledge-graph edges; see
     *  canvas-connections.js and api/apps/canvas_connections.py. */
    this.state = { camera: null, cards: new Map(), canvas: null, connections: new Map() };
    this._stale = false;
    this._selectedEdgeId = null;
    /** Unsaved-changes tracking, modelled on focus-writer's `isDirty` so the
     *  app has ONE notion of "unsaved" rather than a Canvas-specific parallel
     *  one: same lifecycle (set on change, cleared on save), and the same
     *  confirmAction primitive guards the same kind of destructive action.
     *
     *  CONTENT sets it — cards and connections. The CAMERA never does: panning
     *  is navigation, and a board the user merely looked at must not prompt
     *  them to discard changes they did not make. The camera is still saved
     *  with the board; it just does not make the board dirty.
     *
     *  Unlike the editor's flag this one is persisted (canvas-store.js),
     *  because the working board itself survives a reload — the warning that
     *  protects unsaved work has to survive with it. */
    this._dirty = false;
    /** True while hydrate/reopen are re-placing cards. _addNote cannot tell a
     *  user's action from a restore on its own, and a freshly loaded board is
     *  not an edited board. */
    this._restoring = false;
    this._currentNoteId = null;
    this._saveTimer = 0;
    this._drag = null;
    this._connect = null;
    this._ghost = null;
    /** The in-flight ghost commit, so a test (and a later caller) can await
     *  the note creation a keystroke started. */
    this._ghostWork = Promise.resolve();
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
    this.state.canvas = layout.canvas
      ? { id: layout.canvas.id, title: layout.canvas.title || t("canvas.untitledBoard"), membership: layout.canvas.membership || null, workId: normalizeWorkId(layout.canvas.workId) }
      : null;
    this._applyCamera();
    this._updateBoardName();
    for (const conn of layout.connections || []) {
      this.state.connections.set(conn.id, { ...conn });
    }
    // Edges are drawn after the cards exist: _layoutEdges needs a rect for
    // both endpoints, and a card only has one once it is in the DOM.
    this._dirty = layout.dirty === true;
    this._hydration = this._hydrate(layout.cards).then(() => this._renderEdges());
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    /* Absolute inside #workspace-host (the shell's workspace pane), not fixed over
       the document. No z-index: there is no layer to win, only the pane it fills. */
    .cv-root{position:absolute;inset:0;display:none;flex-direction:column;
      background:var(--primary-dark)}
    .cv-root.is-active{display:flex}
    .cv-actions{display:flex;align-items:center;gap:8px;flex-shrink:0}
    /* touch-action:none so wheel/pinch/drag reach d3.zoom instead of scrolling
       the pane — the shell never scrolls, so there is nothing to lose here. */
    .cv-viewport{flex:1;position:relative;min-height:0;overflow:hidden;touch-action:none}
    /* The world and every card move by transform only — never top/left — so
       pans, zooms and drags stay on the compositor. */
    .cv-world{position:absolute;transform-origin:0 0;will-change:transform}
    .cv-card{position:absolute;width:${CARD_W}px;padding:12px 14px;border-radius:var(--radius-md);
      background:rgba(var(--panel-rgb),.92);border:1px solid var(--border-subtle);
      cursor:grab;user-select:none;touch-action:none}
    .cv-card:active{cursor:grabbing}
    .cv-card.is-current{border-color:var(--accent-blue-light)}
    .cv-card-title{font-size:var(--text-ui);color:var(--text-primary);
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding-right:36px}
    .cv-card-snippet{font-size:var(--text-xs);color:var(--text-muted);margin-top:4px;
      display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
    /* Hidden by opacity, never display:none: it stays in the tab order, and focus-within
       shows it. It keeps its box so a card's height, which the edges are drawn to, does
       not change when the pointer arrives. */
    .cv-card-add-work{margin-top:10px;min-height:44px;padding:0 10px;border-radius:var(--radius-md);
      border:1px solid var(--border-subtle);background:transparent;color:var(--text-secondary);
      font-size:var(--text-xs);cursor:pointer;
      transition:opacity var(--transition-fast,.15s) ease}
    .cv-card-remove{position:absolute;top:0;right:0;min-width:var(--touch-min);min-height:var(--touch-min);
      border:0;background:transparent;color:var(--text-muted);font-size:var(--text-xs);cursor:pointer;
      border-radius:0 var(--radius-md) 0 var(--radius-sm)}
    .cv-hint{color:var(--text-muted);font-size:var(--text-ui);text-align:center;padding:24px;
      position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none}
    .cv-picker{display:flex;flex-direction:column;gap:10px}
    .cv-pick-input{min-height:var(--touch-min);padding:0 14px;border-radius:var(--radius-md);
      border:1px solid var(--border-subtle);background:rgba(var(--surface-rgb),.06);
      color:var(--text-primary);font-size:var(--text-input-min,16px)}
    .cv-pick-results{display:flex;flex-direction:column;gap:2px;max-height:50vh;overflow:auto}
    .cv-pick-row{min-height:var(--touch-min);display:flex;align-items:center;gap:8px;
      padding:6px 10px;border:0;border-radius:var(--radius-md);background:transparent;text-align:left;
      color:var(--text-secondary);font-size:var(--text-ui);cursor:pointer}
    .cv-pick-row small{color:var(--text-muted)}
    .cv-pick-empty{color:var(--text-muted);font-size:var(--text-sm);padding:10px;text-align:center}
    /* A saved board is one row with two targets: open it, or delete it. Both
       are full touch targets rather than a row with a tiny corner ✕. */
    .cv-board-row{display:flex;align-items:center;gap:6px}
    .cv-board-row .cv-pick-row{flex:1;min-width:0}
    .cv-board-del{min-width:var(--touch-min);min-height:var(--touch-min);border:0;
      background:transparent;color:var(--text-muted);font-size:var(--text-sm);cursor:pointer;border-radius:var(--radius-md)}
    /* The edge layer lives INSIDE .cv-world, so it inherits the camera
       transform: a pan or a zoom moves cards and edges together with no
       recomputation. 1x1 with overflow visible because the world is unbounded
       — there is no viewport to size, only a coordinate origin. */
    .cv-edges{position:absolute;left:0;top:0;width:1px;height:1px;overflow:visible;
      pointer-events:none}
    /* Hit first, so the visible line paints over its own hitbox. */
    .cv-edge-hit{fill:none;stroke:transparent;stroke-width:18px;pointer-events:stroke;
      vector-effect:non-scaling-stroke;cursor:pointer}
    /* non-scaling-stroke does double duty: the line stays 1.5px at k=0.25
       instead of vanishing, and the hitbox stays a constant DEVICE width
       instead of shrinking exactly when it is hardest to hit. */
    .cv-edge-line{fill:none;stroke:var(--text-muted);stroke-width:1.5px;opacity:.6;
      vector-effect:non-scaling-stroke}
    .cv-edge.is-selected .cv-edge-line{stroke:var(--accent-blue-light);opacity:1}
    .cv-edge-text{font-size:var(--text-2xs);fill:var(--text-secondary);text-anchor:middle;
      paint-order:stroke;stroke:var(--primary-dark);stroke-width:4px;
      stroke-linejoin:round;pointer-events:none;user-select:none}
    .cv-edge-arrow{fill:var(--text-muted)}
    .cv-edge-delete{color:var(--error-color)}
    /* A ghost is a card that does not exist yet: same box, no data-id, no
       drag handler, and no note behind it until the user types one. */
    .cv-card.is-ghost{cursor:text;display:flex;align-items:center;
      border-style:dashed;border-color:var(--accent-blue-light)}
    .cv-ghost-input{width:100%;min-height:var(--touch-min);border:0;padding:0;
      background:transparent;color:var(--text-primary);
      font-size:var(--text-input-min,16px);outline:none}
    /* One handle per card, at the bottom-right corner: the remove button owns
       the top-right, and the corner is the one place on a card where an 18px
       overlap covers no text (the snippet is line-clamped above it). */
    .cv-conn-handle{position:absolute;right:-26px;bottom:-26px;
      min-width:var(--touch-min);min-height:var(--touch-min);
      display:flex;align-items:center;justify-content:center;
      border:0;background:transparent;padding:0;cursor:crosshair;
      touch-action:none;opacity:.5}
    .cv-conn-dot{width:10px;height:10px;border-radius:50%;
      background:var(--accent-blue-light);box-shadow:0 0 0 3px rgba(var(--panel-rgb),.92)}
    .cv-card.is-drop-target{border-color:var(--accent-blue-light)}
    .cv-edge-preview{fill:none;stroke:var(--accent-blue-light);stroke-width:1.5px;
      stroke-dasharray:4 4;vector-effect:non-scaling-stroke;opacity:.8}
    /* Hidden only where a pointer can reveal it. On touch there is no hover,
       so the handle stays visible rather than becoming unreachable — and the
       touch contract requires every :hover to sit inside this guard. */
    @media (hover:hover){
      .cv-conn-handle{opacity:0;transition:opacity var(--transition-fast,.15s) ease}
      .cv-card:hover .cv-conn-handle,
      .cv-card:focus-within .cv-conn-handle,
      .cv-card.is-connecting .cv-conn-handle{opacity:1}
      .cv-card-add-work{opacity:0;pointer-events:none}
      .cv-card:hover .cv-card-add-work,
      .cv-card:focus-within .cv-card-add-work,
      .cv-card.is-current .cv-card-add-work{opacity:1;pointer-events:auto}
    }`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.root = document.createElement("div");
    this.root.className = "cv-root workspace";
    this.root.innerHTML = `
      <div class="workspace-bar">
        <div class="workspace-bar-title">${icon(workspaceById("canvas").icon)} <span class="cv-board-name">${esc(t("canvas.untitledBoard"))}</span></div>
        <div class="cv-actions">
          <button class="toolbar-btn" data-act="new" aria-label="${esc(t("canvas.newBoard.action"))}" title="${esc(t("canvas.newBoard.action"))}">${icon("plus")}<span class="toolbar-btn-label">${esc(t("canvas.toolbarNew"))}</span></button>
          <button class="toolbar-btn" data-act="boards" aria-label="${esc(t("canvas.openBoard.action"))}" title="${esc(t("canvas.openBoard.action"))}">${icon("folder-open")}<span class="toolbar-btn-label">${esc(t("canvas.toolbarOpen"))}</span></button>
          <button class="toolbar-btn" data-act="save" aria-label="${esc(t("canvas.saveBoard.action"))}" title="${esc(t("canvas.saveBoard.action"))}">${icon("floppy-disk")}<span class="toolbar-btn-label">${esc(t("canvas.toolbarSave"))}</span></button>
          <button class="toolbar-btn" data-act="add" aria-label="${esc(t("canvas.addNote.action"))}" title="${esc(t("canvas.addNote.action"))}">${icon("file-circle-plus")}<span class="toolbar-btn-label">${esc(t("canvas.toolbarAddNote"))}</span></button>
        </div>
      </div>
      <div class="cv-viewport">
        <div class="cv-world"></div>
        <div class="cv-hint">${esc(t("canvas.emptyHint"))}</div>
      </div>`;
    this.host.appendChild(this.root);
    this.viewportEl = this.root.querySelector(".cv-viewport");
    this.worldEl = this.root.querySelector(".cv-world");
    this.hintEl = this.root.querySelector(".cv-hint");
    this.boardNameEl = this.root.querySelector(".cv-board-name");
    this.edgesEl = this._buildEdgeLayer();

    const actions = {
      add: () => this._openPicker(),
      save: () => this._openSave(),
      boards: () => this._openBoards(),
      new: () => this._newCanvas(),
    };
    this.root.querySelector(".cv-actions").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".toolbar-btn");
      if (btn) actions[btn.dataset.act]?.();
    });

    // d3.zoom owns the plane's gesture stream (wheel, drag-pan, pinch) and
    // reports one transform; _setCamera is the single seam between d3 and
    // state.
    //
    // filter() is how a card claims a gesture from the plane. d3.zoom binds
    // wheel/mousedown/dblclick/touchstart (d3-zoom/src/zoom.js) — it never
    // listens to pointerdown, so stopping the card's pointerdown did nothing
    // to it: the mousedown from the same press still started a pan, the plane
    // moved by the same delta the card did, and the card ran away at twice the
    // cursor's speed. Every d3 handler consults this predicate first, so it is
    // the one place that decides plane-or-card, for mouse and touch alike.
    this.zoom = d3.zoom()
      .scaleExtent([0.25, 2.5])
      .filter((ev) => {
        // d3's own default, kept: right-click opens the context menu, and
        // ctrl+wheel is the pinch-zoom browsers synthesise.
        if (ev.ctrlKey && ev.type !== "wheel") return false;
        if (ev.button) return false;
        // Zoom belongs to the plane wherever the pointer happens to rest —
        // scrolling the wheel over a card is not a card gesture. Same for a
        // second finger: a pinch is a plane gesture even if it starts on a card.
        if (ev.type === "wheel" || ev.touches?.length > 1) return true;
        // A press that starts on a card is that card's drag.
        return !ev.target?.closest?.(".cv-card");
      })
      .on("zoom", (ev) => this._setCamera(ev.transform))
      .on("end", () => this._scheduleSave());
    d3.select(this.viewportEl).call(this.zoom).on("dblclick.zoom", null);

    // Drag tracking lives at window level because a pointer leaves the card
    // mid-drag; the listeners are inert unless _drag says a gesture is open.
    // _drag and _connect are mutually exclusive by construction —
    // _onCardPointerDown sets exactly one — so `else if` states that rather
    // than relying on it.
    window.addEventListener("pointermove", (ev) => {
      if (this._drag) this._onCardPointerMove(this._drag.id, ev);
      else if (this._connect) this._onConnectPointerMove(ev);
    });
    window.addEventListener("pointerup", (ev) => {
      if (this._drag) this._onCardPointerUp(this._drag.id, ev);
      else if (this._connect) this._onConnectPointerUp(ev);
    });
    window.addEventListener("keydown", (ev) => this._onKeydown(ev));

    // Edge selection deliberately does NOT go through zoom.filter(): a press
    // on a line still pans the plane, and the edge claims only a press that
    // turned out to be a tap — the same threshold cards use for tap-vs-drag.
    // Excluding edges from the filter would disable panning wherever a line
    // crosses empty space.
    this.worldEl.addEventListener("pointerdown", (ev) => {
      const g = ev.target?.closest?.(".cv-edge");
      this._edgePress = g ? { id: g.dataset.edgeId, x: ev.clientX, y: ev.clientY } : null;
    });
    this.worldEl.addEventListener("click", (ev) => {
      const press = this._edgePress;
      this._edgePress = null;
      const g = ev.target?.closest?.(".cv-edge");
      if (!g || !press || g.dataset.edgeId !== press.id) {
        if (!g) this._selectEdge(null);
        return;
      }
      if (Math.hypot(ev.clientX - press.x, ev.clientY - press.y) >= DRAG_THRESHOLD_PX) return;
      this._selectEdge(press.id);
      this._openEdgeSheet(press.id);
    });
  }

  /** The SVG layer, inserted as the world's FIRST child so every card paints
   *  over it — edges are subordinate to notes, and that is expressed by
   *  document order rather than by a z-index nobody can find later. */
  _buildEdgeLayer() {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "cv-edges");
    svg.innerHTML = `
      <defs>
        <marker id="cv-arrow" viewBox="0 0 8 8" refX="7" refY="4"
                markerWidth="7" markerHeight="7" orient="auto-start-reverse"
                markerUnits="userSpaceOnUse">
          <path class="cv-edge-arrow" d="M0,0 L8,4 L0,8 z"/>
        </marker>
      </defs>`;
    this.worldEl.prepend(svg);
    return svg;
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

  /** The one place _dirty becomes true. Inert while restoring, so rebuilding
   *  a board from storage or from the server never counts as editing it. */
  _markDirty() {
    if (this._restoring) return;
    this._dirty = true;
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
      connections: [...this.state.connections.values()],
      dirty: this._dirty,
      // Which saved board this plane is showing — so a reload comes back to
      // the same board, not to an anonymous copy of its contents. Only the
      // reference is local; the board itself lives on the server.
      canvas: this.state.canvas
        ? { id: this.state.canvas.id, title: this.state.canvas.title, membership: this.state.canvas.membership, workId: normalizeWorkId(this.state.canvas.workId) }
        : null,
    });
  }

  /** Re-place persisted cards at their positions and refetch their content in
   *  place. A card whose note no longer loads keeps its position with a
   *  fallback title — a transient error must not silently reshape the board,
   *  and a deleted note is still where the user left it until they remove it. */
  _hydrate(cards) {
    this._restoring = true;
    return Promise.allSettled(
      Object.entries(cards).map(([noteId, p]) => this._addNote(noteId, p, { fallback: true }))
    ).finally(() => { this._restoring = false; });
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
        toast.error(t("canvas.noteLoadError"));
        return false;
      }
      title = t("canvas.noteNotLoaded");
    }
    const p = pos ?? this._spawnPosition();
    this.state.cards.set(noteId, { x: p.x, y: p.y, title, snippet });
    this._renderCard(noteId);
    this._updateHint();
    this._markDirty();
    this._scheduleSave();
    return true;
  }

  /** Remove a card from the board. The note itself is never touched — no
   *  request leaves this method; the board is a view, not a container. */
  _removeCard(noteId) {
    if (!this.state.cards.has(noteId)) return;
    this.state.cards.delete(noteId);
    this.worldEl.querySelector(`.cv-card[data-id="${escSel(noteId)}"]`)?.remove();
    // A connection to a card that left the board is not a connection. The
    // server prunes on write too; this is what makes the screen agree
    // immediately instead of at the next save.
    for (const [id, conn] of this.state.connections) {
      if (conn.source === noteId || conn.target === noteId) this.state.connections.delete(id);
    }
    this._renderEdges();
    this._updateHint();
    this._markDirty();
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
      <div class="cv-card-title">${esc(card.title || t("canvas.untitledNote"))}</div>
      <div class="cv-card-snippet">${esc(card.snippet)}</div>
      <button class="cv-card-remove" aria-label="${esc(t("canvas.removeFromBoard"))}">✕</button>
      <button class="cv-card-add-work" data-action="add-note-to-work" type="button">${esc(t("canvas.addNoteToWork"))}</button>
      <button class="cv-conn-handle" aria-label="${esc(t("canvas.drawConnection"))}"
        ><span class="cv-conn-dot" aria-hidden="true"></span></button>`;
    el.style.transform = `translate(${card.x}px, ${card.y}px)`;
    el.addEventListener("pointerdown", (ev) => this._onCardPointerDown(noteId, ev));
    // Nothing here has to fend off d3.zoom: the plane's filter() already
    // declines any press that starts inside a .cv-card (see _build).
    // The remove button is inside the card's drag surface: its pointerdown
    // must not open a drag, and its click must not read as a tap-to-open.
    el.querySelector(".cv-card-remove").addEventListener("pointerdown", (ev) => ev.stopPropagation());
    el.querySelector(".cv-card-remove").addEventListener("click", (ev) => {
      ev.stopPropagation();
      this._removeCard(noteId);
    });
    const addToWork = el.querySelector(".cv-card-add-work");
    addToWork.addEventListener("pointerdown", (ev) => ev.stopPropagation());
    addToWork.addEventListener("click", (ev) => {
      ev.stopPropagation();
      this.onAddNoteToWork(noteId, this.state.cards.get(noteId)?.title);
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

  // ----------------------------------------------------------------- edges

  /** A card's box in world coordinates. Height is measured because cards are
   *  auto-height; null when the note has no card, which is what lets
   *  _layoutEdges skip a connection whose endpoint is not on the board. */
  _cardRect(noteId) {
    const card = this.state.cards.get(noteId);
    if (!card) return null;
    const el = this._cardEl(noteId);
    return { x: card.x, y: card.y, w: CARD_W, h: el?.offsetHeight || CARD_H_FALLBACK };
  }

  /** Add a connection to the board. Returns its id.
   *
   *  This is the ONLY place a connection enters state, and it deliberately
   *  performs no duplicate check: the model is a multigraph. Declining a
   *  redundant DRAG is interaction policy and lives in _connectTo (see
   *  canvas-connections.js `effectivelyIdentical`). */
  _addConnection({ id, source, target, relation = DEFAULT_RELATION, label = "",
                   createdAt = null, updatedAt = null } = {}) {
    if (!source || !target || source === target) return null;
    const now = new Date().toISOString();
    const connectionId = id || newConnectionId();
    this.state.connections.set(connectionId, {
      id: connectionId,
      source,
      target,
      relation: relationOf(relation),
      label: String(label || ""),
      createdAt: createdAt || now,
      updatedAt: updatedAt || now,
    });
    this._renderEdges();
    this._markDirty();
    this._scheduleSave();
    return connectionId;
  }

  _updateEdge(id, patch) {
    const conn = this.state.connections.get(id);
    if (!conn) return;
    if (patch.relation !== undefined) conn.relation = relationOf(patch.relation);
    if (patch.label !== undefined) conn.label = String(patch.label || "");
    conn.updatedAt = new Date().toISOString();
    this._renderEdges();
    this._markDirty();
    this._scheduleSave();
  }

  _deleteEdge(id) {
    if (!this.state.connections.delete(id)) return;
    if (this._selectedEdgeId === id) this._selectedEdgeId = null;
    this._renderEdges();
    this._markDirty();
    this._scheduleSave();
  }

  /** Reconcile the DOM to state, then lay everything out. Called on any change
   *  to the SET of edges; a mere move calls _layoutEdges instead. */
  _renderEdges() {
    const NS = "http://www.w3.org/2000/svg";
    const wanted = new Set(this.state.connections.keys());

    for (const g of [...this.edgesEl.querySelectorAll(".cv-edge")]) {
      if (!wanted.has(g.dataset.edgeId)) g.remove();
    }
    for (const conn of this.state.connections.values()) {
      if (this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(conn.id)}"]`)) continue;
      const g = document.createElementNS(NS, "g");
      g.setAttribute("class", "cv-edge");
      g.dataset.edgeId = conn.id;
      const hit = document.createElementNS(NS, "path");
      hit.setAttribute("class", "cv-edge-hit");
      const line = document.createElementNS(NS, "path");
      line.setAttribute("class", "cv-edge-line");
      g.append(hit, line);
      this.edgesEl.appendChild(g);
    }
    this._layoutEdges();
  }

  /** Recompute geometry. With `onlyNoteId`, only the edges touching that card
   *  are recomputed — a drag rewrites two or three path strings rather than
   *  every one on the board.
   *
   *  Parallel-edge bowing is derived here, from the full connection list, and
   *  is never persisted: `n` and `i` come from the stored set alone, so a
   *  later routing change needs no migration. */
  _layoutEdges(onlyNoteId = null) {
    const NS = "http://www.w3.org/2000/svg";
    const all = [...this.state.connections.values()];
    const index = parallelIndex(all);

    for (const conn of all) {
      if (onlyNoteId && conn.source !== onlyNoteId && conn.target !== onlyNoteId) continue;
      const g = this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(conn.id)}"]`);
      if (!g) continue;

      const from = this._cardRect(conn.source);
      const to = this._cardRect(conn.target);
      if (!from || !to) {
        // An endpoint is not on the board. Leave the group empty rather than
        // drawing to nowhere; the server prunes these on the next save.
        g.querySelector(".cv-edge-hit").removeAttribute("d");
        g.querySelector(".cv-edge-line").removeAttribute("d");
        g.querySelector(".cv-edge-text")?.remove();
        continue;
      }

      const { i, n } = index.get(conn.id) ?? { i: 0, n: 1 };
      const { d, mid } = edgePath(from, to, bowOffset(i, n));
      const spec = RELATIONS[relationOf(conn.relation)];

      g.querySelector(".cv-edge-hit").setAttribute("d", d);
      const line = g.querySelector(".cv-edge-line");
      line.setAttribute("d", d);
      if (spec.dash) line.setAttribute("stroke-dasharray", spec.dash);
      else line.removeAttribute("stroke-dasharray");
      if (spec.directed) line.setAttribute("marker-end", "url(#cv-arrow)");
      else line.removeAttribute("marker-end");

      const caption = [spec.glyph, conn.label].filter(Boolean).join(" ");
      let text = g.querySelector(".cv-edge-text");
      if (!caption) {
        text?.remove();
      } else {
        if (!text) {
          text = document.createElementNS(NS, "text");
          text.setAttribute("class", "cv-edge-text");
          g.appendChild(text);
        }
        text.setAttribute("x", mid.x);
        text.setAttribute("y", mid.y - 6);
        text.textContent = caption;
      }
    }
  }

  // ------------------------------------------------------------- card drag

  _onCardPointerDown(noteId, ev) {
    // No stopPropagation here on purpose. It used to sit at the top of this
    // method claiming to keep d3.zoom out of the gesture; it never did, because
    // d3.zoom does not listen to pointerdown. The plane's zoom.filter() is the
    // real guard, and nothing between a card and the viewport listens for
    // pointerdown — so a call here would only look reassuring.
    //
    // This is also the ONE place a press on a card is assigned an owner. The
    // handle is a child of the card, so this is the only place that can tell
    // the two gestures apart — and doing it here is why nothing below needs a
    // stopPropagation to defend itself.
    if (ev.target?.closest?.(".cv-conn-handle")) {
      this._beginConnect(noteId, ev);
      return;
    }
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
    this._layoutEdges(noteId);
  }

  _onCardPointerUp(noteId, ev) {
    const d = this._drag;
    if (!d || d.id !== noteId) return;
    this._drag = null;
    if (d.moved) {
      this._markDirty();
      this._scheduleSave();
    } else {
      // A tap: reading and writing happen in the editor, so the workspace is
      // left — the same choice Timeline makes for its rows.
      this.onOpenNote?.(noteId, { leave: true });
    }
  }

  /** Escape cancels a gesture in flight; Delete/Backspace removes the
   *  selected edge. Both are guarded twice: the canvas must be the visible
   *  workspace, and the key must not have been meant for a text field — a
   *  Backspace inside the edge sheet's own label input would otherwise delete
   *  the edge being labelled. */
  _onKeydown(ev) {
    if (ev.key === "Escape" && this._connect) {
      this._cancelConnect();
      return;
    }
    if (ev.key !== "Delete" && ev.key !== "Backspace") return;
    if (!this._selectedEdgeId) return;
    if (!this.root?.classList.contains("is-active")) return;
    if (ev.target?.closest?.("input, textarea, [contenteditable=true]")) return;
    ev.preventDefault();
    this._deleteEdge(this._selectedEdgeId);
  }

  /** The edge's controls. A bottom sheet rather than a floating toolbar or an
   *  inspector: it is the primitive every other menu in this app already uses,
   *  it costs no permanent chrome on the plane, and it works the same on a
   *  phone as on a desktop.
   *
   *  Everything is passed as `content` rather than `items` so the free-text
   *  field can come first — the label matters more than the vocabulary. */
  async _openEdgeSheet(edgeId) {
    const conn = this.state.connections.get(edgeId);
    if (!conn) return;

    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = `
      <input class="cv-pick-input cv-edge-label" type="text"
        placeholder="${esc(t("canvas.connectionLabelPlaceholder"))}" aria-label="${esc(t("canvas.connectionLabelAria"))}"
        maxlength="${MAX_LABEL_LEN}" value="${esc(conn.label)}">
      <div class="cv-pick-results">
        ${Object.entries(RELATIONS).map(([name, spec]) => `
          <button class="cv-pick-row" data-sheet-item="rel:${esc(name)}">
            <span aria-hidden="true">${esc(spec.mark)}</span> ${esc(spec.label)}
            ${name === relationOf(conn.relation) ? `<small>${esc(t("canvas.currentRelation"))}</small>` : ""}
          </button>`).join("")}
      </div>
      <button class="cv-pick-row cv-edge-delete" data-sheet-item="del">${esc(t("canvas.deleteConnection"))}</button>`;

    const input = content.querySelector(".cv-edge-label");
    const picked = await openSheet({ title: t("canvas.connectionSheetTitle"), content });

    // The element has left the DOM by now; the reference still holds what the
    // user typed. Dismissing the sheet is not a cancel — it is how you leave
    // after typing a label, which is the single most common thing to do here.
    const label = input.value.trim().slice(0, MAX_LABEL_LEN);

    // The edge can be gone: the board revalidates, and a card can be removed,
    // while a sheet is open.
    if (!this.state.connections.has(edgeId)) return;
    if (picked === "del") {
      this._deleteEdge(edgeId);
      return;
    }
    this._updateEdge(edgeId, {
      relation: picked?.startsWith("rel:") ? picked.slice(4) : conn.relation,
      label,
    });
  }

  // -------------------------------------------------------- connect gesture

  /** Screen point → world coordinates, inverting the camera. The world is the
   *  coordinate system every card position and every edge path is written in. */
  _worldPoint(clientX, clientY) {
    const rect = this.viewportEl.getBoundingClientRect();
    const c = this.state.camera ?? { x: 0, y: 0, k: 1 };
    return {
      x: (clientX - rect.left - c.x) / c.k,
      y: (clientY - rect.top - c.y) / c.k,
    };
  }

  /** Which card is under the pointer, if any. A method rather than an inline
   *  elementFromPoint call so a test can answer it without a layout engine —
   *  what it wraps is browser geometry, not this view's logic. The ghost card
   *  has no data-id and is therefore never a drop target. */
  _cardAtPoint(clientX, clientY) {
    const el = document.elementFromPoint?.(clientX, clientY)?.closest?.(".cv-card");
    const id = el?.dataset?.id;
    return id && this.state.cards.has(id) ? id : null;
  }

  _beginConnect(noteId, ev) {
    if (!this.state.cards.has(noteId)) return;
    this._connect = { source: noteId, sx: ev.clientX, sy: ev.clientY, target: null };
    this._cardEl(noteId)?.classList.add("is-connecting");
  }

  _onConnectPointerMove(ev) {
    const c = this._connect;
    if (!c) return;

    const target = this._cardAtPoint(ev.clientX, ev.clientY);
    if (target !== c.target) {
      if (c.target) this._cardEl(c.target)?.classList.remove("is-drop-target");
      if (target && target !== c.source) this._cardEl(target)?.classList.add("is-drop-target");
      c.target = target;
    }
    this._drawPreview(this._worldPoint(ev.clientX, ev.clientY));
  }

  _onConnectPointerUp(ev) {
    const c = this._connect;
    if (!c) return;
    const moved = Math.hypot(ev.clientX - c.sx, ev.clientY - c.sy) >= DRAG_THRESHOLD_PX;
    const world = this._worldPoint(ev.clientX, ev.clientY);
    const target = c.target;
    this._cancelConnect();

    if (target && target !== c.source) {
      this._connectTo(c.source, target);
      return;
    }
    // A tap on the handle is not a gesture; only a real drag into open space
    // is an intent to put something there.
    if (!moved) return;
    this._openGhost(c.source, world);
  }

  _cancelConnect() {
    const c = this._connect;
    this._connect = null;
    if (!c) return;
    this._cardEl(c.source)?.classList.remove("is-connecting");
    if (c.target) this._cardEl(c.target)?.classList.remove("is-drop-target");
    this.edgesEl.querySelector(".cv-edge-preview")?.remove();
  }

  /** The provisional line from the source card to the pointer. Straight and
   *  dashed: it is not an edge yet, and it should not look like one. */
  _drawPreview(world) {
    const from = this._cardRect(this._connect.source);
    if (!from) return;
    let path = this.edgesEl.querySelector(".cv-edge-preview");
    if (!path) {
      path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("class", "cv-edge-preview");
      this.edgesEl.appendChild(path);
    }
    path.setAttribute("d", edgePath(from, { x: world.x, y: world.y, w: 0, h: 0 }, 0).d);
  }

  /**
   * Create the connection a completed drag asks for — or, when that would be
   * indistinguishable from one already on the board, select that one instead.
   *
   * THIS IS THE ONLY DUPLICATE CHECK IN THE SYSTEM, and it is about what a
   * DRAG does, not about what may be stored. The model is a multigraph:
   * storage, the wire format and the server all accept several connections
   * between the same pair, and a typed or labelled edge never blocks a new
   * one. See canvas-connections.js `effectivelyIdentical`.
   */
  _connectTo(source, target) {
    if (!source || !target || source === target) return null;
    const candidate = { source, target, relation: DEFAULT_RELATION, label: "" };
    const existing = [...this.state.connections.values()]
      .find((conn) => effectivelyIdentical(conn, candidate));
    if (existing) {
      this._selectEdge(existing.id);
      return existing.id;
    }
    return this._addConnection(candidate);
  }

  /** The selected edge, or null. Selection is pure class shuffling — no
   *  network, no state beyond the id. */
  _selectEdge(id) {
    this._selectedEdgeId = id ?? null;
    for (const g of this.edgesEl.querySelectorAll(".cv-edge.is-selected")) {
      g.classList.remove("is-selected");
    }
    if (id) {
      this.edgesEl.querySelector(`.cv-edge[data-edge-id="${escSel(id)}"]`)
        ?.classList.add("is-selected");
    }
  }

  // ------------------------------------------------------------ ghost card

  /** The editor's session, read the same way focus-writer reads it: a note
   *  made here belongs to the user's current session exactly as one typed in
   *  the editor does. */
  _sessionId() {
    let sessionId = localStorage.getItem("agentic_session_id");
    if (!sessionId) {
      sessionId = `focus_${Date.now()}`;
      localStorage.setItem("agentic_session_id", sessionId);
    }
    return sessionId;
  }

  /**
   * A card that does not exist yet, at the point the connector was released.
   *
   * NOTHING is created here. The note is written from what the user types,
   * after they type it — see _commitGhost for why that ordering is not a
   * stylistic choice.
   */
  _openGhost(sourceId, world) {
    this._closeGhost();

    const el = document.createElement("div");
    el.className = "cv-card is-ghost";
    el.style.transform = `translate(${Math.round(world.x)}px, ${Math.round(world.y)}px)`;
    el.innerHTML = `<input class="cv-ghost-input" type="text" placeholder="${esc(t("canvas.newNotePlaceholder"))}"
      aria-label="${esc(t("canvas.newNoteTitleLabel"))}">`;

    // No data-id: _cardAtPoint checks state.cards, so a ghost is never a drop
    // target and never a card the picker or the save path can see.
    this.worldEl.appendChild(el);
    this._ghost = {
      el, source: sourceId, x: Math.round(world.x), y: Math.round(world.y), busy: false,
    };
    this._ghostWork = Promise.resolve();

    const input = el.querySelector(".cv-ghost-input");
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        this._ghostWork = this._commitGhost();
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        this._closeGhost();
      }
      // Backspace must reach the input, not _onKeydown's edge delete. It does:
      // that handler ignores any key whose target is a text field.
    });
    input.addEventListener("blur", () => { this._ghostWork = this._commitGhost(); });
    input.focus();
  }

  /**
   * Turn the ghost into a real note, then connect it.
   *
   * THE ORDER IS THE POINT. POST /api/messages collapses byte-identical
   * content within one conversation and returns the EXISTING message_id
   * (routes/messages.py's importer idempotency guard). Creating the note first
   * with placeholder content would therefore hand the second ghost the first
   * ghost's id: one card where the user made two, joined by a self-edge.
   * Deriving the content from what was typed avoids that by construction.
   *
   * The guard can still fire on two genuinely identical titles, so the
   * duplicate answer is handled rather than assumed away: the ghost is
   * dropped and only the connection is drawn.
   */
  async _commitGhost() {
    const ghost = this._ghost;
    if (!ghost || ghost.busy) return;            // Enter then blur is one commit
    const input = ghost.el.querySelector(".cv-ghost-input");
    const content = input.value.trim();
    if (!content) {
      this._closeGhost();
      return;
    }
    ghost.busy = true;

    let noteId = null;
    try {
      const res = await fetch(`${this.apiBase}/api/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: this._sessionId(), content, role: "user" }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      noteId = data.message_id || data.id;
    } catch {
      // The ghost stays, holding the text. Losing a sentence the user just
      // typed because the network blinked is the one outcome worth avoiding.
      toast.error(t("canvas.noteCreateError"));
      ghost.busy = false;
      return;
    }

    const { source, x, y } = ghost;
    this._closeGhost();
    if (!noteId) return;

    const added = await this._addNote(noteId, { x, y });
    if (!added && noteId === source) return;     // collapsed onto its own source
    if (!added) toast.info(t("canvas.noteAlreadyOnBoard"));
    this._connectTo(source, noteId);
  }

  _closeGhost() {
    this._ghost?.el.remove();
    this._ghost = null;
  }

  // ---------------------------------------------------------------- picker

  async _openPicker() {
    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = `
      <input class="cv-pick-input" type="search" placeholder="${esc(t("canvas.searchNotesPlaceholder"))}" aria-label="${esc(t("canvas.searchNotesLabel"))}">
      <div class="cv-pick-results"></div>`;
    const resultsEl = content.querySelector(".cv-pick-results");

    const row = (id, label, hint = "") =>
      `<button class="cv-pick-row" data-sheet-item="${esc(id)}">${esc(label)}${hint ? ` <small>${esc(hint)}</small>` : ""}</button>`;

    const renderRows = (list, { withCurrent = false } = {}) => {
      const rows = [];
      if (withCurrent && this._currentNoteId && !this.state.cards.has(this._currentNoteId)) {
        rows.push(row(this._currentNoteId, t("canvas.currentNote"), t("canvas.currentNoteHint")));
      }
      for (const n of this._available(list)) {
        const id = n.message_id || n.id;
        rows.push(row(id, firstLine(n.content).title || t("canvas.untitledNote")));
      }
      resultsEl.innerHTML = rows.length
        ? rows.join("")
        : `<div class="cv-pick-empty">${esc(t("canvas.noNotesFound"))}</div>`;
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

    const picked = await openSheet({ title: t("canvas.addNote.action"), content });
    // Any answer still in flight belongs to a closed sheet.
    this._pickToken++;
    if (picked) await this._addNote(picked);
  }

  // ------------------------------------------------- board as conversation

  /** The board's name in the header. A saved board says what it is; an unsaved
   *  one keeps the generic label, which is the only cue that Speichern has not
   *  happened yet. */
  _updateBoardName() {
    if (this.boardNameEl) this.boardNameEl.textContent = this.state.canvas?.title || t("canvas.untitledBoard");
  }

  /**
   * Start a new board — the Canvas counterpart of focus-writer's Neue Session,
   * and deliberately the same shape: guard on unsaved changes with the shared
   * confirmAction, then reset identity and content together.
   *
   * This is NEW BOARD, not CLEAR BOARD, and the difference is `state.canvas`.
   * Dropping the reference is what makes the next Speichern create a new
   * conversation instead of overwriting the board the user just left — a
   * "clear" that kept the reference would quietly destroy it.
   *
   * Where focus-writer mints its session id here, this cannot: a canvas
   * conversation is created by the server, which assigns
   * `session_id = "canvas_<uuid>"` on POST. So a new board simply has no
   * identity until it is first saved, which is exactly what an unsaved board
   * has always been. Nothing is sent to the server, so the previous board
   * stays exactly as it was and is reopenable from the boards sheet.
   */
  async _newCanvas() {
    if (this._dirty) {
      const proceed = await confirmAction({
        title: t("canvas.unsavedChangesTitle"),
        message: t("canvas.unsavedChangesMessage"),
        confirmLabel: t("canvas.discardAndNew"),
        danger: false,
      });
      if (!proceed) return false;
    }

    // Any gesture or editor in flight belongs to the board being left.
    this._closeGhost();
    this._cancelConnect();
    this._drag = null;

    this._clearBoard();                 // cards, connections, selection
    this.state.canvas = null;           // no inherited identity or metadata
    this.state.camera = null;           // default viewpoint
    this._applyCamera();
    this._restoreCamera();
    this._dirty = false;
    this._updateBoardName();
    this._flushSave();

    toast.success(t("canvas.newBoardStarted"));
    return true;
  }

  /** Save. An unsaved board asks for a name and becomes a new conversation; a
   *  saved one offers both "update this board" and "save a copy", because
   *  silently doing either is the wrong guess — one loses the old arrangement,
   *  the other quietly breeds duplicate boards. */
  async _openSave() {
    if (!this.state.cards.size) {
      toast.error(t("canvas.boardEmpty"));
      return;
    }
    if (!this.state.canvas) {
      await this._saveAsNew();
      return;
    }
    const choice = await openSheet({
      title: this.state.canvas.title,
      items: [
        { id: "update", label: t("canvas.updateBoard") },
        { id: "new", label: t("canvas.saveAsNewBoard") },
      ],
    });
    if (choice === "update") await this._persist({ canvasId: this.state.canvas.id, title: this.state.canvas.title });
    else if (choice === "new") await this._saveAsNew();
  }

  async _saveAsNew() {
    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = `<input class="cv-pick-input" type="text" placeholder="${esc(t("canvas.boardNamePlaceholder"))}"
      aria-label="${esc(t("canvas.boardNameLabel"))}" value="${esc(this._suggestTitle())}">`;
    const input = content.querySelector(".cv-pick-input");
    const choice = await openSheet({
      title: t("canvas.saveBoard.action"), content, items: [{ id: "save", label: t("canvas.save") }],
    });
    // The element is gone from the DOM by now; the reference still holds what
    // the user typed, which is all this needs.
    if (choice === "save") await this._persist({ canvasId: null, title: input.value.trim() });
  }

  /** A board's default name is its first card's title — the same summary a
   *  card and a timeline row already show for a note. */
  _suggestTitle() {
    const first = [...this.state.cards.values()][0];
    return first?.title ? t("canvas.suggestedTitle", { title: first.title }).slice(0, 80) : t("canvas.newBoard.action");
  }

  /** The one write path. Nothing here decides what a card MEANS — it hands ids
   *  and geometry to canvas-conversation.js and records the membership the
   *  server reports back. */
  async _persist({ canvasId, title }) {
    try {
      const saved = await saveCanvas(this.apiBase, {
        canvasId,
        title: title || t("canvas.untitledBoard"),
        camera: this.state.camera,
        cards: this.state.cards,
        connections: this.state.connections,
        workId: normalizeWorkId(this.state.canvas?.workId),
      });
      this.state.canvas = { id: saved.canvasId, title: saved.title, membership: saved.membership, workId: saved.workId };
      this._updateBoardName();
      this._dirty = false;
      this._flushSave();
      toast.success(canvasId ? t("canvas.boardUpdated") : t("canvas.boardSaved"));
    } catch {
      toast.error(t("canvas.boardSaveError"));
    }
  }

  /** Saved boards: open one, or delete one. */
  async _openBoards() {
    let boards = [];
    try {
      boards = await listCanvases(this.apiBase);
    } catch {
      toast.error(t("canvas.boardsLoadError"));
      return;
    }

    const content = document.createElement("div");
    content.className = "cv-picker";
    content.innerHTML = boards.length
      ? `<div class="cv-pick-results">${boards.map((b) => `
          <div class="cv-board-row">
            <button class="cv-pick-row" data-sheet-item="open:${esc(b.canvasId)}">
              ${esc(b.title)} <small>${esc(t("canvas.cardCount", { count: b.cardCount }))}</small>
            </button>
            <button class="cv-board-del" data-sheet-item="del:${esc(b.canvasId)}"
              aria-label="${esc(t("canvas.deleteBoardLabel", { title: b.title }))}">✕</button>
          </div>`).join("")}</div>`
      : `<div class="cv-pick-empty">${esc(t("canvas.noSavedBoards"))}</div>`;

    // Both buttons are [data-sheet-item], so the sheet resolves with whichever
    // was pressed — the prefix says which verb was meant.
    const picked = await openSheet({ title: t("canvas.boardsTitle"), content });
    if (!picked) return;
    const [verb, canvasId] = [picked.slice(0, picked.indexOf(":")), picked.slice(picked.indexOf(":") + 1)];
    if (verb === "open") await this._openCanvas(canvasId);
    else if (verb === "del") await this._deleteBoard(boards.find((b) => b.canvasId === canvasId));
  }

  async _deleteBoard(board) {
    if (!board) return;
    const ok = await confirmAction({
      title: t("canvas.deleteBoardTitle"),
      message: t("canvas.deleteBoardMessage", { title: board.title }),
    });
    if (!ok) return;
    try {
      await deleteCanvas(this.apiBase, board.canvasId);
      // Only the reference is dropped — the cards stay on the plane, because
      // the user deleted a saved arrangement, not the board in front of them.
      if (this.state.canvas?.id === board.canvasId) {
        this.state.canvas = null;
        this._updateBoardName();
        this._flushSave();
      }
      toast.success(t("canvas.boardDeleted"));
    } catch {
      toast.error(t("canvas.boardDeleteError"));
    }
  }

  /** Reopen a saved board: REPLACE the plane, never merge into it. Merging is
   *  how a note ends up on a board twice and how two boards silently become
   *  one. */
  async _openCanvas(canvasId) {
    let saved;
    try {
      saved = await loadCanvas(this.apiBase, canvasId);
    } catch {
      toast.error(t("canvas.boardLoadError"));
      return;
    }
    if (!saved) return;

    this._clearBoard();
    this.state.canvas = { id: saved.canvasId, title: saved.title, membership: saved.membership, workId: saved.workId };
    this.state.camera = saved.camera;
    this._applyCamera();
    this._restoreCamera();
    this._updateBoardName();

    // In stored order, so paint order comes back with the arrangement. Content
    // is refetched per card exactly as a locally persisted board does it, and
    // a note that no longer loads keeps its place rather than vanishing.
    this._restoring = true;
    try {
      for (const card of saved.cards) {
        await this._addNote(card.noteId, { x: card.x, y: card.y }, { fallback: true });
      }
    } finally {
      this._restoring = false;
    }
    for (const conn of saved.connections || []) {
      this.state.connections.set(conn.id, { ...conn });
    }
    this._renderEdges();
    this._markCurrent();
    // A board just loaded from the server matches the server.
    this._dirty = false;
    this._flushSave();
  }

  _clearBoard() {
    this.state.cards.clear();
    this.state.connections.clear();
    this._selectedEdgeId = null;
    // replaceChildren would take the edge layer with it; the layer is built
    // once in _build and must outlive every board.
    for (const el of [...this.worldEl.querySelectorAll(".cv-card")]) el.remove();
    this._renderEdges();
    this._updateHint();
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

  /** Explicit Binder hand-off: put its note on this spatial board, or focus
   *  the existing card. No Work state is read or written here. */
  async showNote(noteId) {
    if (typeof noteId !== "string" || !noteId) return false;
    this._currentNoteId = noteId;
    const added = await this._addNote(noteId);
    this._markCurrent();
    return added || this.state.cards.has(noteId);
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
          el.querySelector(".cv-card-title").textContent = title || t("canvas.untitledNote");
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
