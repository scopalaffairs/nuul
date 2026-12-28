/**
 * FileUploadModal - Drag & Drop / File Picker UI for Bulk Import
 *
 * Uploads .md, .txt, .json files one at a time via tus-js-client (chunked,
 * resumable) to AppConfig.api.tusBaseUrl, then polls
 * GET /api/bulk-import/status/{jobId} for job completion — jobId is the tus
 * upload id, which the backend reuses as the bulk-import job id.
 */

import toast from "../utils/toast.js";
import { AppConfig } from "../config/app-config.js";
import viewport from "../services/viewport.js";
import { icon } from "../assets/icons.js";
import * as tus from "tus-js-client";
import { t } from "../i18n.js";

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
      <div class="fum-dialog" role="dialog" aria-modal="true" aria-label="${t("widgets.uploadDialogLabel")}">
        <div class="fum-header">
          <span class="fum-title">
            ${icon("file-arrow-up")} ${t("widgets.importFilesTitle")}
          </span>
          <button class="fum-close" aria-label="${t("widgets.close")}">
            ${icon("xmark")}
          </button>
        </div>

        <div class="fum-dropzone" id="fumDropzone">
          ${icon("cloud-arrow-up", { size: 32, className: "fum-drop-icon" })}
          <p class="fum-drop-text">${viewport.isPhone() ? t("widgets.tapToSelectFiles") : t("widgets.dropFilesHere")}</p>
          <p class="fum-drop-hint">${t("widgets.importHint")}</p>
          <button class="fum-pick-btn" id="fumPickBtn">
            ${icon("folder-open")} ${t("widgets.chooseFiles")}
          </button>
          <input type="file" id="fumFileInput" multiple
            accept=".md,.txt,.json,text/markdown,text/plain,application/json"
            style="display:none">
        </div>

        <div class="fum-file-list" id="fumFileList"></div>

        <div class="fum-footer">
          <label class="fum-option">
            <input type="checkbox" id="fumAutoTag" checked>
            <span>${t("widgets.autoTagging")}</span>
          </label>
          <label class="fum-option">
            <input type="checkbox" id="fumCluster" checked>
            <span>${t("widgets.clustering")}</span>
          </label>
          <div class="fum-footer-actions">
            <button class="fum-btn fum-btn-cancel" id="fumCancel">${t("widgets.cancel")}</button>
            <button class="fum-btn fum-btn-upload" id="fumUpload" disabled>
              ${icon("upload")} ${t("widgets.upload")}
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
      toast.warning(t("widgets.unsupportedFiles", { names: rejected.join(", ") }));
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
            <button class="fum-file-remove" data-remove="${f.name}" aria-label="${t("widgets.removeFile")}">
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
    uploadBtn.innerHTML = `${icon("spinner", { className: "icon-spin" })} ${t("widgets.uploadingInProgress")}`;

    const loadingToast = toast.loading(
      `${this.pendingFiles.length} ${t(this.pendingFiles.length > 1 ? "widgets.filesUploadingMany" : "widgets.filesUploadingOne")}`
    );

    // Sequential, not parallel: keeps progress reporting and error handling
    // per-file simple.
    //
    // Terminal UI — removing the loading toast, the success/error toast and
    // close() — lives HERE, once per batch, and never inside _pollJob. When
    // _pollJob owned it (a leftover from the single-request-for-all-files
    // era) file 1 of N closed the modal and declared success while this loop
    // silently kept uploading files 2..N with the toast already gone.
    let processed = 0;
    let errors = 0;
    let stillRunning = false;

    for (const file of this.pendingFiles) {
      try {
        const result = await this._uploadOneFile(
          file,
          { autoTag, cluster },
          loadingToast
        );
        processed += result.processed;
        errors += result.errors;
        if (result.timedOut) stillRunning = true;
      } catch (err) {
        loadingToast.remove();
        toast.error(
          err.isImportFailure
            ? err.message
            : t("widgets.uploadFailed", { message: err.message })
        );
        uploadBtn.disabled = false;
        uploadBtn.innerHTML = `${icon("upload")} ${t("widgets.upload")}`;
        return;
      }
    }

    loadingToast.remove();
    if (stillRunning) {
      toast.warning(t("widgets.importStillRunning"));
    } else {
      const msg = t(
        errors > 0
          ? (processed !== 1 ? "widgets.filesImportedWithErrorsMany" : "widgets.filesImportedWithErrorsOne")
          : (processed !== 1 ? "widgets.filesImportedSuccessMany" : "widgets.filesImportedSuccessOne"),
        { processed, errors }
      );
      errors > 0 ? toast.warning(msg) : toast.success(msg);
    }
    this.close();
  }

  _uploadOneFile(file, { autoTag, cluster }, loadingToast) {
    return new Promise((resolve, reject) => {
      const uploadType = file.name.endsWith(".json") ? "chatgpt_production" : "bulk_import";

      const upload = new tus.Upload(file, {
        endpoint: AppConfig.api.tusBaseUrl,
        chunkSize: 5 * 1024 * 1024,
        retryDelays: [0, 1000, 3000, 5000, 10000],
        metadata: {
          upload_type: uploadType,
          original_filename: file.name,
          auto_tag: String(autoTag),
          cluster: String(cluster),
        },
        onProgress: (bytesSent, bytesTotal) => {
          const pct = Math.round((bytesSent / bytesTotal) * 100);
          loadingToast.update(`${file.name}: ${pct}%`, "loading");
        },
        onSuccess: async () => {
          const jobId = upload.url.split("/").pop();
          loadingToast.update(t("widgets.processingFilesGeneric"), "loading");
          try {
            resolve(await this._pollJob(jobId, loadingToast));
          } catch (err) {
            reject(err);
          }
        },
        onError: (err) => reject(err),
      });
      upload.start();
    });
  }

  /**
   * Polls one job to a terminal state and reports it back to _upload().
   *
   * Non-terminal by design: it updates the shared loading toast's text but
   * never removes it, never raises a success/error toast, and never calls
   * close() — a batch of N files runs this N times, and the batch's own
   * ending belongs to _upload().
   *
   * Resolves `{ processed, errors, timedOut }`; rejects with an
   * `isImportFailure`-tagged Error when the job reports "failed".
   */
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
            t(convs !== 1 ? "widgets.conversationsImportedMany" : "widgets.conversationsImportedOne", { count: convs }),
            "loading"
          );
        } else if (total > 0) {
          loadingToast.update(
            t("widgets.processingFiles", { processed, total }),
            "loading"
          );
        }

        if (status.status === "completed") {
          return { processed, errors, timedOut: false };
        }

        if (status.status === "failed") {
          const err = new Error(t("widgets.importFailedMessage"));
          err.isImportFailure = true;
          throw err;
        }
      } catch (err) {
        // A real import failure must propagate; a transient fetch/JSON error
        // must not — it just means the next poll tick tries again.
        if (err?.isImportFailure) throw err;
      }
    }

    return { processed: 0, errors: 0, timedOut: true };
  }
}
