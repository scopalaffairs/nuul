/**
 * DrawingModal - p5.brush (standalone/WebGL2) freehand drawing tool
 * Allows drawing and inserting sketches into editor
 */

import * as brush from "p5.brush/standalone";
import { confirmAction } from "../utils/confirm.js";
import { icon } from "../assets/icons.js";
import { t } from "../i18n.js";

/**
 * Custom brushes, in the shape `brush.add(name, params)` expects. Design one
 * visually at https://acamposuribe.github.io/p5.brush/tools/brush-maker.html,
 * paste its generated config here, then add a matching entry to BRUSHES below
 * (`custom: true`, any existing icon name). Built-in brushes (see BRUSHES)
 * need no entry here at all.
 */
const CUSTOM_BRUSHES = {
  artPen: {
    type: "default",
    weight: 1.44,
    scatter: 0.5,
    sharpness: 0.47,
    grain: 0.97,
    opacity: 77,
    spacing: 0.19,
    noise: 0.35,
    pressure: {
      mode: "gaussian",
      curve: [0.16, 0.2],
      min_max: [1.07, 0.8],
    },
    rotate: "natural",
  },
};

// Paper and starting ink. The drawing is exported as a PNG, so it does not follow the theme.
const PAPER = { ground: "#ffffff", ink: "#1a1a1a" };

/** Curated brush picker. `id` is a p5.brush brush name (built-in or a key in
 *  CUSTOM_BRUSHES); `icon` is any name from assets/icons.js. */
const BRUSHES = [
  { id: "HB", label: t("widgets.brushPencil"), icon: "pencil" },
  { id: "pen", label: t("widgets.brushBallpoint"), icon: "pen" },
  { id: "marker", label: t("widgets.brushMarker"), icon: "highlighter" },
  { id: "artPen", label: t("widgets.brushArtPen"), icon: "palette", custom: true },
];

let customBrushesRegistered = false;
function registerCustomBrushes() {
  if (customBrushesRegistered) return;
  for (const [name, params] of Object.entries(CUSTOM_BRUSHES)) {
    brush.add(name, params);
  }
  customBrushesRegistered = true;
}

/** Shortest distance from point p ({x,y}) to segment a-b (each [x,y,...]). */
function distanceToSegment(p, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const lenSq = dx * dx + dy * dy;
  let t = lenSq === 0 ? 0 : ((p.x - a[0]) * dx + (p.y - a[1]) * dy) / lenSq;
  t = Math.max(0, Math.min(1, t));
  const cx = a[0] + t * dx;
  const cy = a[1] + t * dy;
  return Math.hypot(p.x - cx, p.y - cy);
}

export class DrawingModal {
  constructor(options = {}) {
    this.onSave = options.onSave || null;
    this.canvas = null;
    // Placeholder only — _sizeCanvasToContainer() overwrites both to match
    // the actual drawing surface before anything is drawn, so the exported
    // PNG's aspect ratio always matches what was visibly drawn on (a fixed
    // 4:3 here used to fight the full-bleed phone/tablet layout, which is
    // rarely 4:3, stretching the saved image relative to the on-screen
    // drawing).
    this.canvasWidth = 800;
    this.canvasHeight = 600;
    this.currentColor = PAPER.ink;
    this.currentWidth = 3;
    this.currentBrush = BRUSHES[0].id;
    this.isEraser = false;
    // Committed strokes: { brush, color, weight, points: [[x, y, pressure], ...] }.
    // p5.brush's standalone build is immediate-mode WebGL — there is no
    // retained scene graph to remove a single item from, so every redraw
    // replays this list from scratch (clear -> each stroke -> render).
    this.strokes = [];
    this.activeStroke = null;
    this.lastPoint = null; // {x, y, t}
  }

  open() {
    const modal = document.createElement("div");
    modal.id = "drawingModal";
    modal.className = "drawing-modal";
    modal.innerHTML = `
      <div class="drawing-modal-overlay"></div>
      <div class="drawing-modal-content">
        <div class="drawing-header">
          <h3>${icon("pencil")} ${t("widgets.drawingTitle")}</h3>

          <div class="drawing-toolbar">
            <button class="toolbar-toggle" id="toolbarToggle" title="${t("widgets.toolsLabel")}" aria-label="${t("widgets.toolsLabel")}" aria-expanded="false" aria-controls="toolbarPanel">
              ${icon("ellipsis")}
              <span class="toolbar-toggle-swatch" id="toolbarSwatch" style="background:${this.currentColor}"></span>
            </button>

            <div class="toolbar-panel" id="toolbarPanel">
              <div class="tool-group" role="group" aria-label="${t("widgets.brushesGroupLabel")}">
                ${BRUSHES.map(
                  (b, i) => `
                  <button class="tool-btn brush-btn${i === 0 ? " active" : ""}" data-brush="${b.id}" title="${b.label}" aria-label="${b.label}">
                    ${icon(b.icon)}
                  </button>`
                ).join("")}
              </div>

              <div class="tool-group">
                <button class="tool-btn" data-tool="eraser" title="${t("widgets.eraserLabel")}" aria-label="${t("widgets.eraserLabel")}">
                  ${icon("eraser")}
                </button>
                <button class="tool-btn" data-tool="clear" title="${t("widgets.clearAllLabel")}" aria-label="${t("widgets.clearAllLabel")}">
                  ${icon("trash")}
                </button>
              </div>

              <div class="tool-group">
                <label for="colorPicker">${t("widgets.colorLabel")}</label>
                <input type="color" id="colorPicker" value="${this.currentColor}">
              </div>

              <div class="tool-group drawing-width">
                <label for="widthSlider">${t("widgets.widthLabel")}</label>
                <input type="range" id="widthSlider" min="1" max="20" value="${this.currentWidth}">
                <span id="widthValue">${this.currentWidth}px</span>
              </div>
            </div>
          </div>

          <button class="close-btn" id="closeDrawing" aria-label="${t("widgets.close")}">
            ${icon("times")}
          </button>
        </div>

        <div class="drawing-canvas-container">
          <canvas id="drawingCanvas"></canvas>
        </div>

        <div class="drawing-footer">
          <button class="modal-btn secondary" id="cancelDrawing">
            ${t("widgets.cancel")}
          </button>
          <button class="modal-btn primary" id="saveDrawing">
            ${icon("check")} ${t("widgets.insert")}
          </button>
        </div>
      </div>
    `;

    document.body.appendChild(modal);

    this.canvas = document.getElementById("drawingCanvas");
    this._sizeCanvasToContainer();

    registerCustomBrushes();
    brush.load(this.canvas);

    this.strokes = [];
    this.activeStroke = null;
    this.lastPoint = null;
    this._redraw();

    this._setupPointerEvents();
    this.setupEventListeners();

    setTimeout(() => modal.classList.add("active"), 10);
  }

  /** Matches the canvas's internal pixel resolution to its own rendered CSS
   *  size (desktop's ~4:3 card, phone/tablet's full-bleed rectangle —
   *  whatever shape that currently is), scaled by devicePixelRatio (capped
   *  at 2) for crisp strokes on HiDPI screens. Measures the canvas element
   *  itself, not .drawing-canvas-container — the container's own box
   *  includes its desktop padding, which is bigger than what the canvas
   *  actually renders into; sizing from the container overshot the true
   *  canvas box and produced the same width:height ratio mismatch this
   *  exists to fix. Without this at all, a fixed 800x600 canvas gets
   *  stretched by CSS to fill a differently-shaped box, so the saved PNG
   *  (which carries the true 800x600 pixels, not the stretched on-screen
   *  look) comes out a different shape than what was actually drawn. */
  _sizeCanvasToContainer() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvasWidth = Math.max(100, Math.round(rect.width * dpr));
    this.canvasHeight = Math.max(100, Math.round(rect.height * dpr));
    this.canvas.width = this.canvasWidth;
    this.canvas.height = this.canvasHeight;
  }

  /** Maps a pointer event's viewport position to the canvas's internal
   *  (0..canvasWidth, 0..canvasHeight) coordinate space, independent of how
   *  large the element is drawn on screen. */
  _pointFromEvent(e) {
    const rect = this.canvas.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * this.canvasWidth;
    const y = ((e.clientY - rect.top) / rect.height) * this.canvasHeight;
    return { x, y, t: e.timeStamp };
  }

  /** Real stylus pressure when available; otherwise a value synthesized from
   *  drag speed (slow => thicker, fast => thinner), mimicking ink/brush
   *  behavior for mouse and touch input. */
  _pressureFor(e, lastPoint, point) {
    if (e.pointerType === "pen" && e.pressure > 0) {
      return 0.5 + e.pressure;
    }
    if (!lastPoint) return 1;
    const dist = Math.hypot(point.x - lastPoint.x, point.y - lastPoint.y);
    const dt = Math.max(1, point.t - lastPoint.t);
    const speed = dist / dt; // px/ms
    const t = Math.min(1, speed / 1.2);
    return 1.3 - t * 0.7;
  }

  _setupPointerEvents() {
    const canvas = this.canvas;

    canvas.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      canvas.setPointerCapture(e.pointerId);
      this._closeToolbarPanel();

      const point = this._pointFromEvent(e);

      if (this.isEraser) {
        this.lastPoint = point;
        this._eraseAt(point);
        return;
      }

      this.lastPoint = point;
      this.activeStroke = {
        brush: this.currentBrush,
        color: this.currentColor,
        weight: this.currentWidth,
        // p5.brush draws each stroke with its own internal randomness (grain,
        // scatter, noise); without pinning it, every redraw pass re-rolls that
        // randomness for every already-committed stroke too, so the whole
        // sketch visibly crackles while a new stroke is in progress. Seeding
        // per stroke before it's drawn (see _drawStroke) makes a given
        // stroke's appearance stable across redraws.
        seed: Math.floor(Math.random() * 1e9),
        points: [[point.x, point.y, this._pressureFor(e, null, point)]],
      };
      this._redraw(this.activeStroke);
    });

    canvas.addEventListener("pointermove", (e) => {
      const point = this._pointFromEvent(e);

      if (this.isEraser) {
        if (e.buttons === 0) return;
        this._eraseAt(point);
        this.lastPoint = point;
        return;
      }

      if (!this.activeStroke) return;
      const pressure = this._pressureFor(e, this.lastPoint, point);
      this.activeStroke.points.push([point.x, point.y, pressure]);
      this.lastPoint = point;
      this._redraw(this.activeStroke);
    });

    const finish = () => {
      if (this.isEraser) {
        this.lastPoint = null;
        return;
      }
      if (!this.activeStroke) return;
      if (this.activeStroke.points.length === 1) {
        // A single tap: nudge a duplicate point so spline() still renders a dot.
        const [x, y, p] = this.activeStroke.points[0];
        this.activeStroke.points.push([x + 0.01, y + 0.01, p]);
      }
      this.strokes.push(this.activeStroke);
      this.activeStroke = null;
      this.lastPoint = null;
      this._redraw();
    };
    canvas.addEventListener("pointerup", finish);
    canvas.addEventListener("pointercancel", finish);
  }

  /** Dismisses the mobile/tablet toolbar popover (a no-op at desktop widths,
   *  where it's always visible and static). Called after any tool pick so a
   *  leftover open popover never sits over the canvas blocking taps — the
   *  panel used to only close on the next canvas touch, which read as the
   *  UI being stuck right after switching brush/eraser. */
  _closeToolbarPanel() {
    const panel = document.getElementById("toolbarPanel");
    const toggle = document.getElementById("toolbarToggle");
    if (!panel?.classList.contains("open")) return;
    panel.classList.remove("open");
    toggle?.setAttribute("aria-expanded", "false");
  }

  _eraseAt(point) {
    const tolerance = Math.max(10, this.currentWidth * 2);
    const idx = this.strokes.findIndex((stroke) => {
      const pts = stroke.points;
      if (pts.length === 1) {
        return Math.hypot(pts[0][0] - point.x, pts[0][1] - point.y) <= tolerance;
      }
      for (let i = 0; i < pts.length - 1; i++) {
        if (distanceToSegment(point, pts[i], pts[i + 1]) <= tolerance) return true;
      }
      return false;
    });
    if (idx !== -1) {
      this.strokes.splice(idx, 1);
      this._redraw();
    }
  }

  _drawStroke(stroke) {
    if (stroke.points.length < 2) return;
    brush.seed(stroke.seed);
    brush.noiseSeed(stroke.seed);
    brush.set(stroke.brush, stroke.color, stroke.weight);
    brush.spline(stroke.points, 0.35);
  }

  /** Full redraw pass: clear -> every committed stroke -> optional in-progress
   *  stroke -> flush. Immediate-mode WebGL has no partial-update path. */
  _redraw(extraStroke = null) {
    brush.clear(PAPER.ground);
    brush.push();
    brush.translate(-this.canvasWidth / 2, -this.canvasHeight / 2);
    for (const stroke of this.strokes) this._drawStroke(stroke);
    if (extraStroke) this._drawStroke(extraStroke);
    brush.pop();
    brush.render();
  }

  setupEventListeners() {
    // Brush picker
    document.querySelectorAll("[data-brush]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        this.currentBrush = e.currentTarget.dataset.brush;
        this.isEraser = false;
        document.querySelectorAll("[data-brush]").forEach((b) => b.classList.remove("active"));
        e.currentTarget.classList.add("active");
        document.querySelector('[data-tool="eraser"]')?.classList.remove("active");
        this._closeToolbarPanel();
      });
    });

    // Eraser / clear
    document.querySelectorAll("[data-tool]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const tool = e.currentTarget.dataset.tool;
        this._closeToolbarPanel();

        if (tool === "clear") {
          if (await confirmAction({
            title: t("widgets.confirmClearDrawingTitle"),
            message: t("widgets.confirmClearDrawingMessage"),
            confirmLabel: t("widgets.delete"),
          })) {
            this.strokes = [];
            this.activeStroke = null;
            this._redraw();
          }
          return;
        }

        if (tool === "eraser") {
          this.isEraser = true;
          document.querySelectorAll("[data-brush]").forEach((b) => b.classList.remove("active"));
          e.currentTarget.classList.add("active");
        }
      });
    });

    // Color picker
    document.getElementById("colorPicker").addEventListener("input", (e) => {
      this.currentColor = e.target.value;
      const swatch = document.getElementById("toolbarSwatch");
      if (swatch) swatch.style.background = this.currentColor;
    });

    // Width slider
    const widthSlider = document.getElementById("widthSlider");
    const widthValue = document.getElementById("widthValue");
    widthSlider.addEventListener("input", (e) => {
      this.currentWidth = parseInt(e.target.value);
      widthValue.textContent = `${this.currentWidth}px`;
    });

    // Toolbar collapse toggle (mobile/tablet only; always open from desktop up)
    const toolbarToggle = document.getElementById("toolbarToggle");
    const toolbarPanel = document.getElementById("toolbarPanel");
    toolbarToggle.addEventListener("click", () => {
      const open = toolbarPanel.classList.toggle("open");
      toolbarToggle.setAttribute("aria-expanded", String(open));
    });

    // Close button
    document.getElementById("closeDrawing").addEventListener("click", () => {
      this.close();
    });

    // Cancel button
    document.getElementById("cancelDrawing").addEventListener("click", () => {
      this.close();
    });

    // Save button
    document.getElementById("saveDrawing").addEventListener("click", () => {
      this.save();
    });

    // Close on overlay click
    document
      .querySelector(".drawing-modal-overlay")
      .addEventListener("click", () => {
        this.close();
      });
  }

  save() {
    const dataURL = this.canvas.toDataURL("image/png");

    if (this.onSave) {
      this.onSave(dataURL);
    }

    this.close();
  }

  close() {
    const modal = document.getElementById("drawingModal");
    if (modal) {
      modal.classList.remove("active");
      setTimeout(() => {
        this._releaseCanvas();
        modal.remove();
      }, 300);
    }
  }

  /** Explicitly free the WebGL2 context. A fresh <canvas> is created on every
   *  open(), so without this, repeated open/close cycles leak GL contexts
   *  until the browser starts refusing new ones. */
  _releaseCanvas() {
    if (!this.canvas) return;
    const gl = this.canvas.getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    this.canvas = null;
  }
}

export default DrawingModal;
