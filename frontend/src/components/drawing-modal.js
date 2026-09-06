/**
 * DrawingModal - Paper.js Canvas Drawing Tool
 * Allows drawing and inserting sketches into editor
 */

import paper from "paper";
import { confirmAction } from "../utils/confirm.js";
import { icon } from "../assets/icons.js";

export class DrawingModal {
  constructor(options = {}) {
    this.onSave = options.onSave || null;
    this.canvas = null;
    this.tool = null;
    this.path = null;
    this.currentColor = "#3b82f6";
    this.currentWidth = 3;
    this.isEraser = false;
  }

  open() {
    // Create modal HTML
    const modal = document.createElement("div");
    modal.id = "drawingModal";
    modal.className = "drawing-modal";
    modal.innerHTML = `
      <div class="drawing-modal-overlay"></div>
      <div class="drawing-modal-content">
        <div class="drawing-header">
          <h3>${icon("pencil")} Zeichnen</h3>
          <button class="close-btn" id="closeDrawing" aria-label="Schließen">
            ${icon("times")}
          </button>
        </div>

        <div class="drawing-toolbar">
          <div class="tool-group">
            <button class="tool-btn active" data-tool="pen" title="Stift" aria-label="Stift">
              ${icon("pen")}
            </button>
            <button class="tool-btn" data-tool="eraser" title="Radierer" aria-label="Radierer">
              ${icon("eraser")}
            </button>
            <button class="tool-btn" data-tool="clear" title="Alles löschen" aria-label="Alles löschen">
              ${icon("trash")}
            </button>
          </div>

          <div class="tool-group">
            <label for="colorPicker">Farbe:</label>
            <input type="color" id="colorPicker" value="${this.currentColor}">
          </div>

          <div class="tool-group drawing-width">
            <label for="widthSlider">Dicke:</label>
            <input type="range" id="widthSlider" min="1" max="20" value="${this.currentWidth}">
            <span id="widthValue">${this.currentWidth}px</span>
          </div>
        </div>

        <div class="drawing-canvas-container">
          <canvas id="drawingCanvas" resize></canvas>
        </div>

        <div class="drawing-footer">
          <button class="modal-btn secondary" id="cancelDrawing">
            Abbrechen
          </button>
          <button class="modal-btn primary" id="saveDrawing">
            ${icon("check")} Einfügen
          </button>
        </div>
      </div>
    `;

    document.body.appendChild(modal);

    // Initialize Paper.js
    this.canvas = document.getElementById("drawingCanvas");

    // Set canvas dimensions BEFORE Paper.js setup
    const canvasWidth = 800;
    const canvasHeight = 600;
    this.canvas.width = canvasWidth;
    this.canvas.height = canvasHeight;

    // Now setup Paper.js
    paper.setup(this.canvas);

    // Add white background rectangle
    const background = new paper.Path.Rectangle({
      point: [0, 0],
      size: paper.view.size,
      fillColor: "white",
    });
    background.sendToBack();
    paper.view.onResize = () => {
      background.bounds = paper.view.bounds;
    };

    // Initialize drawing tool
    this.initializeTool();

    // Activate the tool
    this.tool.activate();

    // Setup event listeners
    this.setupEventListeners();

    // Show modal
    setTimeout(() => modal.classList.add("active"), 10);
  }

  initializeTool() {
    this.tool = new paper.Tool();
    this.path = null;

    this.tool.onMouseDown = (event) => {
      if (this.isEraser) {
        // Eraser mode: find and remove paths
        const hitResult = paper.project.hitTest(event.point, {
          stroke: true,
          fill: true,
          tolerance: 10,
        });
        if (hitResult && hitResult.item) {
          hitResult.item.remove();
        }
      } else {
        // Drawing mode: start new path
        this.path = new paper.Path();
        this.path.strokeColor = this.currentColor;
        this.path.strokeWidth = this.currentWidth;
        this.path.strokeCap = "round";
        this.path.strokeJoin = "round";
      }
    };

    this.tool.onMouseDrag = (event) => {
      if (this.isEraser) {
        // Eraser mode: remove paths while dragging
        const hitResult = paper.project.hitTest(event.point, {
          stroke: true,
          fill: true,
          tolerance: 10,
        });
        if (hitResult && hitResult.item) {
          hitResult.item.remove();
        }
      } else if (this.path) {
        // Drawing mode: add point to path
        this.path.add(event.point);
      }
    };

    this.tool.onMouseUp = () => {
      if (this.path && !this.isEraser) {
        // Simplify path for smoother curves
        this.path.simplify(10);
      }
      this.path = null;
    };
  }

  setupEventListeners() {
    // Tool buttons
    document.querySelectorAll("[data-tool]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const tool = e.currentTarget.dataset.tool;

        if (tool === "clear") {
          if (await confirmAction({
            title: "Zeichnung löschen?",
            message: "Alle Zeichnungen werden entfernt.",
            confirmLabel: "Löschen",
          })) {
            // Keep white background, remove everything else
            const items = paper.project.activeLayer.children;
            for (let i = items.length - 1; i >= 0; i--) {
              if (items[i].fillColor?.toCSS(true) !== "#ffffff") {
                items[i].remove();
              }
            }
          }
          return;
        }

        // Update active button
        document
          .querySelectorAll("[data-tool]")
          .forEach((b) => b.classList.remove("active"));
        e.currentTarget.classList.add("active");

        // Set tool mode and reset path
        this.isEraser = tool === "eraser";
        this.path = null; // Reset path when switching tools
      });
    });

    // Color picker
    document.getElementById("colorPicker").addEventListener("input", (e) => {
      this.currentColor = e.target.value;
    });

    // Width slider
    const widthSlider = document.getElementById("widthSlider");
    const widthValue = document.getElementById("widthValue");
    widthSlider.addEventListener("input", (e) => {
      this.currentWidth = parseInt(e.target.value);
      widthValue.textContent = `${this.currentWidth}px`;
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
    // Export canvas as data URL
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
        modal.remove();
      }, 300);
    }
  }
}

export default DrawingModal;
