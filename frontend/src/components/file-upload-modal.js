/**
 * FileUploadModal - Drag & Drop / File Picker UI for Bulk Import
 *
 * Uploads .md, .txt, .json files to /api/bulk-import/upload
 * and polls for job completion.
 */

import toast from "../utils/toast.js";
import { AppConfig } from "../config/app-config.js";
import viewport from "../services/viewport.js";
import { icon } from "../assets/icons.js";

const API_BASE = AppConfig.api.baseUrl;
const ACCEPTED_EXTENSIONS = [".md", ".txt", ".json"];
const ACCEPTED_MIME = [
  "text/markdown",
  "text/plain",
  "application/json",
  "text/x-markdown",
];

export class FileUploadModal {
  constructor() {
    this.modal = null;
    this.dropzone = null;
    this.fileInput = null;
    this.pendingFiles = [];
    this._onDragOver = this._onDragOver.bind(this);
    this._onDragLeave = this._onDragLeave.bind(this);
    this._onDrop = this._onDrop.bind(this);
  }

  open() {
    if (this.modal) return;
    this._render();
    document.body.appendChild(this.modal);
    requestAnimationFrame(() => this.modal.classList.add("fum-show"));
  }

  close() {
    if (!this.modal) return;
    this.modal.classList.remove("fum-show");
    this.modal.addEventListener(
      "transitionend",
      () => {
        this.modal?.remove();
        this.modal = null;
        this.pendingFiles = [];
      },
      { once: true }
    );
  }

  _render() {
    this.modal = document.createElement("div");
    this.modal.className = "fum-overlay";
    this.modal.innerHTML = `
      <div class="fum-dialog" role="dialog" aria-modal="true" aria-label="Dateien hochladen">
        <div class="fum-header">
          <span class="fum-title">
            ${icon("file-arrow-up")} Dateien importieren
          </span>
          <button class="fum-close" aria-label="Schließen">
            ${icon("xmark")}
          </button>
        </div>

        <div class="fum-dropzone" id="fumDropzone">
          ${icon("cloud-arrow-up", { size: 32, className: "fum-drop-icon" })}
          <p class="fum-drop-text">${viewport.isPhone() ? "Tippen, um Dateien auszuwählen" : "Dateien hier ablegen"}</p>
          <p class="fum-drop-hint">.md · .txt · .json — ChatGPT- &amp; Claude-Exporte (conversations.json) werden automatisch erkannt</p>
          <button class="fum-pick-btn" id="fumPickBtn">
            ${icon("folder-open")} Dateien wählen
          </button>
          <input type="file" id="fumFileInput" multiple
            accept=".md,.txt,.json,text/markdown,text/plain,application/json"
            style="display:none">
        </div>

        <div class="fum-file-list" id="fumFileList"></div>

        <div class="fum-footer">
          <label class="fum-option">
            <input type="checkbox" id="fumAutoTag" checked>
            <span>Auto-Tagging</span>
          </label>
          <label class="fum-option">
            <input type="checkbox" id="fumCluster" checked>
            <span>Clustering</span>
          </label>
          <div class="fum-footer-actions">
            <button class="fum-btn fum-btn-cancel" id="fumCancel">Abbrechen</button>
            <button class="fum-btn fum-btn-upload" id="fumUpload" disabled>
              ${icon("upload")} Hochladen
            </button>
          </div>
        </div>
      </div>
    `;

    // Wire up elements
    this.dropzone = this.modal.querySelector("#fumDropzone");
    this.fileInput = this.modal.querySelector("#fumFileInput");

    // Events
    this.modal.querySelector(".fum-close").addEventListener("click", () => this.close());
    this.modal.querySelector("#fumCancel").addEventListener("click", () => this.close());
    this.modal.addEventListener("click", (e) => {
      if (e.target === this.modal) this.close();
    });

    this.modal.querySelector("#fumPickBtn").addEventListener("click", () => {
      this.fileInput.click();
    });

    this.fileInput.addEventListener("change", (e) => {
      this._addFiles(Array.from(e.target.files));
      e.target.value = ""; // reset so same file can be re-added
    });

    // HTML5 drag & drop does not exist on iOS Safari (and is awkward on touch
    // generally) — wire it up for pointer devices only. The dropzone is a
    // native-picker tap target on every device (see the click listener below).
    if (!viewport.isPhone()) {
      this.dropzone.addEventListener("dragover", this._onDragOver);
      this.dropzone.addEventListener("dragleave", this._onDragLeave);
      this.dropzone.addEventListener("drop", this._onDrop);
    }

    this.dropzone.addEventListener("click", (e) => {
      if (e.target.closest("#fumPickBtn")) return; // its own handler already opens the picker
      this.fileInput?.click();
    });

    this.modal.querySelector("#fumUpload").addEventListener("click", () => {
      this._upload();
    });
  }

  _onDragOver(e) {
    e.preventDefault();
    this.dropzone.classList.add("fum-dragover");
  }

  _onDragLeave(e) {
    if (!this.dropzone.contains(e.relatedTarget)) {
      this.dropzone.classList.remove("fum-dragover");
    }
  }

  _onDrop(e) {
    e.preventDefault();
    this.dropzone.classList.remove("fum-dragover");
    const files = Array.from(e.dataTransfer.files);
    this._addFiles(files);
  }

  _isAccepted(file) {
    const ext = "." + file.name.split(".").pop().toLowerCase();
    return ACCEPTED_EXTENSIONS.includes(ext) || ACCEPTED_MIME.includes(file.type);
  }

  _addFiles(files) {
    const rejected = [];
    files.forEach((f) => {
      if (!this._isAccepted(f)) {
        rejected.push(f.name);
        return;
      }
      // Avoid duplicates by name
      if (!this.pendingFiles.find((p) => p.name === f.name)) {
        this.pendingFiles.push(f);
      }
    });

    if (rejected.length) {
      toast.warning(`Nicht unterstützt: ${rejected.join(", ")}`);
    }

    this._renderFileList();
    this._syncUploadBtn();
  }

  _removeFile(name) {
    this.pendingFiles = this.pendingFiles.filter((f) => f.name !== name);
    this._renderFileList();
    this._syncUploadBtn();
  }

  _renderFileList() {
    const list = this.modal.querySelector("#fumFileList");
    if (!this.pendingFiles.length) {
      list.innerHTML = "";
      return;
    }

    list.innerHTML = this.pendingFiles
      .map((f) => {
        const ext = f.name.split(".").pop().toLowerCase();
        // Bare sprite names, not Font Awesome classes — and named fileIcon, since
        // `icon` is now the imported renderer and shadowing it here would break
        // every other call in this module.
        const iconMap = { md: "file-lines", txt: "file-alt", json: "file-code" };
        const fileIcon = iconMap[ext] || "file";
        const size = f.size < 1024
          ? `${f.size} B`
          : f.size < 1024 * 1024
          ? `${(f.size / 1024).toFixed(1)} KB`
          : `${(f.size / 1024 / 1024).toFixed(1)} MB`;
        return `
          <div class="fum-file-item" data-name="${f.name}">
            ${icon(fileIcon, { size: 14, className: "fum-file-icon" })}
            <span class="fum-file-name" title="${f.name}">${f.name}</span>
            <span class="fum-file-size">${size}</span>
            <button class="fum-file-remove" data-remove="${f.name}" aria-label="Entfernen">
              ${icon("xmark")}
            </button>
          </div>
        `;
      })
      .join("");

    list.querySelectorAll("[data-remove]").forEach((btn) => {
      btn.addEventListener("click", () => this._removeFile(btn.dataset.remove));
    });
  }

  _syncUploadBtn() {
    const btn = this.modal.querySelector("#fumUpload");
    btn.disabled = this.pendingFiles.length === 0;
  }

  async _upload() {
    if (!this.pendingFiles.length) return;

    const autoTag = this.modal.querySelector("#fumAutoTag").checked;
    const cluster = this.modal.querySelector("#fumCluster").checked;

    // Disable UI
    const uploadBtn = this.modal.querySelector("#fumUpload");
    uploadBtn.disabled = true;
    uploadBtn.innerHTML = `${icon("spinner", { className: "icon-spin" })} Lädt hoch…`;

    const formData = new FormData();
    this.pendingFiles.forEach((f) => formData.append("files", f));
    formData.append("auto_tag", autoTag ? "true" : "false");
    formData.append("cluster", cluster ? "true" : "false");

    const loadingToast = toast.loading(
      `${this.pendingFiles.length} Datei${this.pendingFiles.length > 1 ? "en" : ""} wird hochgeladen…`
    );

    try {
      const res = await fetch(`${API_BASE}/api/bulk-import/upload`, {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      const jobId = data.job_id;

      if (jobId) {
        loadingToast.update("Verarbeite Dateien…", "loading");
        await this._pollJob(jobId, loadingToast);
      } else {
        loadingToast.remove();
        toast.success("Dateien erfolgreich importiert.");
        this.close();
      }
    } catch (err) {
      loadingToast.remove();
      toast.error(`Upload fehlgeschlagen: ${err.message}`);
      uploadBtn.disabled = false;
      uploadBtn.innerHTML = `${icon("upload")} Hochladen`;
    }
  }

  async _pollJob(jobId, loadingToast) {
    const maxAttempts = 150; // 150 × 2s = 5 min (LLM-Exporte brauchen länger)
    let attempt = 0;

    while (attempt < maxAttempts) {
      await new Promise((r) => setTimeout(r, 2000));
      attempt++;

      try {
        const res = await fetch(`${API_BASE}/api/bulk-import/status/${jobId}`);
        if (!res.ok) continue;

        const status = await res.json();
        const {
          processed = 0,
          total = 0,
          errors = 0,
          conversations_imported: convs = 0,
        } = status.progress || {};

        if (convs > 0) {
          loadingToast.update(
            `${convs} Konversation${convs !== 1 ? "en" : ""} importiert…`,
            "loading"
          );
        } else if (total > 0) {
          loadingToast.update(
            `Verarbeite ${processed}/${total} Dateien…`,
            "loading"
          );
        }

        if (status.status === "completed") {
          loadingToast.remove();
          const msg = errors > 0
            ? `${processed} Datei${processed !== 1 ? "en" : ""} importiert, ${errors} Fehler.`
            : `${processed} Datei${processed !== 1 ? "en" : ""} erfolgreich importiert.`;
          errors > 0 ? toast.warning(msg) : toast.success(msg);
          this.close();
          return;
        }

        if (status.status === "failed") {
          loadingToast.remove();
          toast.error("Import fehlgeschlagen. Bitte prüfe die Dateien.");
          this.close();
          return;
        }
      } catch {
        // continue polling on transient errors
      }
    }

    loadingToast.remove();
    toast.warning("Import läuft noch im Hintergrund weiter.");
    this.close();
  }
}
