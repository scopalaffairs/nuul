import { icon } from "../assets/icons.js";

const KINDS = ["section", "chapter", "scene", "sequence", "material", "frontmatter"];
const STATUSES = ["idea", "draft", "revision", "done"];

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function option(value, selected) {
  return `<option value="${value}"${value === selected ? " selected" : ""}>${value}</option>`;
}

export class WorkInspector {
  constructor({ store }) {
    if (!store) throw new Error("WorkInspector requires a WorkStore");
    this.store = store;
    this.root = null;
    this._host = null;
    this._mode = null;
    this._nodeId = null;
    this._unsubscribe = null;
    this._onClick = (event) => {
      if (event.target.closest('[data-action="save-node-metadata"]')) this._saveNodeMetadata();
    };
    this._onStoreChange = () => this._render();
  }

  mount(container) {
    if (!container) throw new Error("WorkInspector requires a mount container");
    if (this.root?.isConnected && this._host === container) return;
    this.destroy();
    this.root = document.createElement("section");
    this.root.id = "work-inspector-instrument";
    this.root.className = "work-inspector";
    this.root.setAttribute("aria-label", "Werk-Inspektor");
    this.root.hidden = true;
    this.root.setAttribute("aria-hidden", "true");
    this.root.addEventListener("click", this._onClick);
    container.appendChild(this.root);
    this._host = container;
    this._unsubscribe = this.store.subscribe(this._onStoreChange);
    this._render();
  }

  destroy() {
    this._unsubscribe?.();
    this._unsubscribe = null;
    this.root?.removeEventListener("click", this._onClick);
    this.root?.remove();
    this.root = null;
    this._host = null;
  }

  showNode(nodeId) {
    if (!this.store.work?.nodes?.some((node) => node.nodeId === nodeId)) return false;
    this._mode = "work-node";
    this._nodeId = nodeId;
    this._render();
    this._show();
    return true;
  }

  showWork() {
    this._mode = "work-overview";
    this._nodeId = null;
    this._render();
    this._show();
  }

  hide() {
    if (!this.root) return;
    this.root.hidden = true;
    this.root.setAttribute("aria-hidden", "true");
  }

  _show() {
    if (!this.root) return;
    this.root.hidden = false;
    this.root.setAttribute("aria-hidden", "false");
  }

  async _saveNodeMetadata() {
    if (!this.root || !this._nodeId) return;
    const form = this.root.querySelector("form");
    if (!form) return;
    const data = new FormData(form);
    const target = String(data.get("target-words") ?? "").trim();
    const values = {
      titleOverride: String(data.get("title-override") ?? "").trim() || null,
      synopsis: String(data.get("synopsis") ?? "").trim() || null,
      nodeStatus: String(data.get("node-status")),
      kind: String(data.get("kind")),
      targetWords: target === "" ? null : Number.parseInt(target, 10),
      includeInCompile: data.get("include-in-compile") === "on",
    };
    const status = this.root.querySelector("[data-save-status]");
    try {
      await this.store.mutate((draft) => {
        const node = draft.nodes.find((entry) => entry.nodeId === this._nodeId);
        if (node) Object.assign(node, values);
      });
      if (status) status.textContent = "Gespeichert";
    } catch (error) {
      if (status) status.textContent = `Speichern fehlgeschlagen: ${error.message}`;
    }
  }

  _render() {
    if (!this.root) return;
    if (this._mode === "work-node") this._renderNode();
    else this._renderOverview();
  }

  _renderOverview() {
    const work = this.store.work;
    this.root.innerHTML = `
      <div class="work-inspector-view" data-view="work-overview">
        <header class="work-inspector-header">
          ${icon("book-open")}
          <div><span class="work-inspector-kicker">Werk</span><h2>${escapeHtml(work?.title || "Kein Werk geöffnet")}</h2></div>
        </header>
        <dl class="work-overview-meta">
          <div><dt>Typ</dt><dd>${escapeHtml(work?.workType || "—")}</dd></div>
          <div><dt>Status</dt><dd>${escapeHtml(work?.status || "—")}</dd></div>
          <div><dt>Umfang</dt><dd>${work?.nodes?.length || 0} Einträge</dd></div>
        </dl>
      </div>`;
  }

  _renderNode() {
    const node = this.store.work?.nodes?.find((entry) => entry.nodeId === this._nodeId);
    if (!node) {
      this._renderOverview();
      return;
    }
    this.root.innerHTML = `
      <div class="work-inspector-view" data-view="work-node">
        <header class="work-inspector-header">
          ${icon(node.noteId ? "file-lines" : "folder-open")}
          <div><span class="work-inspector-kicker">Eintrag</span><h2>${escapeHtml(node.titleOverride || "Ohne Titel")}</h2></div>
        </header>
        <form class="work-inspector-form">
          <label>Titel<input name="title-override" value="${escapeHtml(node.titleOverride)}"></label>
          <label>Synopsis<textarea name="synopsis" rows="4">${escapeHtml(node.synopsis)}</textarea></label>
          <label>Status<select name="node-status">${STATUSES.map((value) => option(value, node.nodeStatus)).join("")}</select></label>
          <label>Art<select name="kind">${KINDS.map((value) => option(value, node.kind)).join("")}</select></label>
          <label>Zielwörter<input name="target-words" type="number" min="0" step="1" value="${node.targetWords ?? ""}"></label>
          <label class="work-inspector-check"><input name="include-in-compile" type="checkbox"${node.includeInCompile ? " checked" : ""}>In Kompilat aufnehmen</label>
          <button class="work-inspector-save" type="button" data-action="save-node-metadata">${icon("floppy-disk")}<span>Metadaten speichern</span></button>
          <p class="work-inspector-save-status" data-save-status aria-live="polite"></p>
        </form>
      </div>`;
  }
}

export default WorkInspector;
