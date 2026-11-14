import { icon } from "../assets/icons.js";
import toast from "../utils/toast.js";

function byPosition(left, right) {
  return left.position - right.position || String(left.nodeId).localeCompare(String(right.nodeId));
}

function siblings(nodes, parentNodeId) {
  return nodes
    .filter((node) => (node.parentNodeId ?? null) === (parentNodeId ?? null))
    .sort(byPosition);
}

function normalizePositions(nodes) {
  const parents = new Set(nodes.map((node) => node.parentNodeId ?? null));
  for (const parentNodeId of parents) {
    siblings(nodes, parentNodeId).forEach((node, position) => { node.position = position; });
  }
}

function descendantsOf(nodes, nodeId) {
  const descendants = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const node of nodes) {
      if (!descendants.has(node.nodeId)
        && (node.parentNodeId === nodeId || descendants.has(node.parentNodeId))) {
        descendants.add(node.nodeId);
        changed = true;
      }
    }
  }
  return descendants;
}

/**
 * Mutates one Work draft using the operation shared by pointer, keyboard and the section picker:
 * "up" | "down" | "indent" | "outdent", "before" (target sibling) and "into" (last child of the
 * target, or a root when it is null). Returns false when the move is not valid for the current tree.
 */
export function moveWorkNode(draft, nodeId, operation, targetNodeId = null) {
  const nodes = draft?.nodes;
  if (!Array.isArray(nodes)) return false;
  normalizePositions(nodes);
  const moving = nodes.find((node) => node.nodeId === nodeId);
  if (!moving) return false;

  if (operation === "up" || operation === "down") {
    const peers = siblings(nodes, moving.parentNodeId);
    const from = peers.indexOf(moving);
    const to = operation === "up" ? from - 1 : from + 1;
    if (from < 0 || to < 0 || to >= peers.length) return false;
    [moving.position, peers[to].position] = [peers[to].position, moving.position];
    normalizePositions(nodes);
    return true;
  }

  if (operation === "indent") {
    const peers = siblings(nodes, moving.parentNodeId);
    const from = peers.indexOf(moving);
    if (from <= 0) return false;
    const parent = peers[from - 1];
    moving.parentNodeId = parent.nodeId;
    moving.position = siblings(nodes, parent.nodeId).filter((node) => node !== moving).length;
    normalizePositions(nodes);
    return true;
  }

  if (operation === "outdent") {
    if (moving.parentNodeId == null) return false;
    const parent = nodes.find((node) => node.nodeId === moving.parentNodeId);
    if (!parent) return false;
    const destination = siblings(nodes, parent.parentNodeId).filter((node) => node !== moving);
    moving.parentNodeId = parent.parentNodeId ?? null;
    for (const peer of destination) {
      if (peer.position > parent.position) peer.position += 1;
    }
    moving.position = parent.position + 1;
    normalizePositions(nodes);
    return true;
  }

  if (operation === "into") {
    const parentNodeId = targetNodeId ?? null;
    if (parentNodeId !== null
      && (!nodes.some((node) => node.nodeId === parentNodeId)
        || parentNodeId === moving.nodeId
        || descendantsOf(nodes, moving.nodeId).has(parentNodeId))) return false;
    const peers = siblings(nodes, parentNodeId);
    if ((moving.parentNodeId ?? null) === parentNodeId && peers[peers.length - 1] === moving) return false;
    moving.parentNodeId = parentNodeId;
    moving.position = peers.length;
    normalizePositions(nodes);
    return true;
  }

  if (operation === "before") {
    const target = nodes.find((node) => node.nodeId === targetNodeId);
    if (!target || target === moving || descendantsOf(nodes, moving.nodeId).has(target.nodeId)) return false;
    const destinationParent = target.parentNodeId ?? null;
    const destination = siblings(nodes, destinationParent).filter((node) => node !== moving);
    const targetIndex = destination.indexOf(target);
    if (targetIndex < 0) return false;
    moving.parentNodeId = destinationParent;
    destination.splice(targetIndex, 0, moving);
    destination.forEach((node, position) => { node.position = position; });
    normalizePositions(nodes);
    return true;
  }

  return false;
}

// The last " - X", " – X", " — X" or " | X" of a title.
const SITE_SUFFIX = /\s[-–—|]\s+(?=\S)(?!.*\s[-–—|]\s)/;

/**
 * The site-name segment (separator included, e.g. " - Google Maps") that ends more than half of
 * the sibling titles, or "" when fewer than three titles are given or none repeats that often.
 * Display only: the stored title is never shortened. A title that nothing would be left of does
 * not count toward the suffix.
 */
export function commonTitleSuffix(titles) {
  if (titles.length < 3) return "";
  const counts = new Map();
  for (const title of titles) {
    const hit = SITE_SUFFIX.exec(title);
    if (!hit || !title.slice(0, hit.index).trim()) continue;
    const suffix = title.slice(hit.index);
    counts.set(suffix, (counts.get(suffix) || 0) + 1);
  }
  for (const [suffix, count] of counts) if (count * 2 > titles.length) return suffix;
  return "";
}

function orderedTree(nodes) {
  const ordered = [];
  const visit = (parentNodeId, level) => {
    for (const node of siblings(nodes, parentNodeId)) {
      ordered.push({ node, level });
      visit(node.nodeId, level + 1);
    }
  };
  visit(null, 1);
  return ordered;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function nodeTitle(node) {
  if (node.titleOverride?.trim()) return node.titleOverride.trim();
  if (node.noteMissing) return "Fehlende Notiz";
  if (node.noteId) return "Notiz";
  const kindLabels = {
    section: "Abschnitt",
    chapter: "Kapitel",
    scene: "Szene",
    sequence: "Sequenz",
    material: "Material",
    frontmatter: "Vorspann",
  };
  return kindLabels[node.kind] || "Abschnitt";
}

export class WorkBinder {
  constructor({
    store,
    onOpenNote = () => {},
    onSelectNode = () => {},
    onShowOnCanvas = () => {},
    onCreateNote = () => {},
    onInsertCurrentNote = () => {},
    onClose = () => {},
  }) {
    if (!store) throw new Error("WorkBinder requires a WorkStore");
    this.store = store;
    this.onOpenNote = onOpenNote;
    this.onSelectNode = onSelectNode;
    this.onShowOnCanvas = onShowOnCanvas;
    this.onCreateNote = onCreateNote;
    this.onInsertCurrentNote = onInsertCurrentNote;
    this.onClose = onClose;
    this.root = null;
    this._selectedNodeId = null;
    this._unsubscribe = null;
    this._draggedNodeId = null;
    this._host = null;
    this._onClick = (event) => this._handleClick(event);
    this._onKeydown = (event) => this._handleKeydown(event);
    this._onDragStart = (event) => this._handleDragStart(event);
    this._onDragOver = (event) => this._handleDragOver(event);
    this._onDrop = (event) => this._handleDrop(event);
    this._onStoreChange = () => this._render();
  }

  mount(host) {
    if (!host) throw new Error("WorkBinder requires a mount host");
    if (this.root && this._host === host && this.root.isConnected) return;
    if (this.root || this._unsubscribe) this.destroy();
    this.root = document.createElement("aside");
    this.root.className = "work-binder";
    this.root.setAttribute("aria-label", "Werk-Binder");
    host.prepend(this.root);
    host.classList.add("has-work-binder");
    this._host = host;
    this._attach();
    this._unsubscribe = this.store.subscribe(this._onStoreChange);
    this._render();
  }

  destroy() {
    this._detach();
    this._unsubscribe?.();
    this._unsubscribe = null;
    const host = this._host;
    this.root?.remove();
    if (host && !host.querySelector(".work-binder")) host.classList.remove("has-work-binder");
    this.root = null;
    this._host = null;
    this._selectedNodeId = null;
    this._draggedNodeId = null;
  }

  show() {
    if (!this.root) return;
    this.root.hidden = false;
    this.root.classList.add("is-open");
    this.root.setAttribute("aria-hidden", "false");
    this.root.querySelector('[data-action="close-binder"]')?.focus();
  }

  hide() {
    if (!this.root) return;
    this.root.hidden = true;
    this.root.classList.remove("is-open");
    this.root.setAttribute("aria-hidden", "true");
  }

  /** Adds a note on behalf of another workspace, which has no button here to carry the feedback. */
  async addNote(noteId, title) {
    try {
      await this.store.insertNote(noteId, { title });
      toast.success(`Zu „${this.store.work.title}“ hinzugefügt`);
    } catch (error) {
      console.error("Work action failed:", error);
      toast.error(`Werk konnte nicht geändert werden: ${error?.message || "Unbekannter Fehler"}`);
    }
  }

  selectNode(nodeId) {
    const node = this.store.work?.nodes?.find((entry) => entry.nodeId === nodeId);
    if (!node) return false;
    this._selectedNodeId = nodeId;
    this._render();
    this._focusNode(nodeId);
    this.onSelectNode(nodeId, node);
    if (node.noteId && !node.noteMissing) this.onOpenNote(node.noteId);
    return true;
  }

  _attach() {
    this.root.addEventListener("click", this._onClick);
    this.root.addEventListener("keydown", this._onKeydown);
    this.root.addEventListener("dragstart", this._onDragStart);
    this.root.addEventListener("dragover", this._onDragOver);
    this.root.addEventListener("drop", this._onDrop);
  }

  _detach() {
    if (!this.root) return;
    this.root.removeEventListener("click", this._onClick);
    this.root.removeEventListener("keydown", this._onKeydown);
    this.root.removeEventListener("dragstart", this._onDragStart);
    this.root.removeEventListener("dragover", this._onDragOver);
    this.root.removeEventListener("drop", this._onDrop);
  }

  _handleDragStart(event) {
    const item = event.target.closest("[data-node-id]");
    if (!item) return;
    this._draggedNodeId = item.dataset.nodeId;
    event.dataTransfer?.setData("text/plain", this._draggedNodeId);
    if (event.dataTransfer) event.dataTransfer.effectAllowed = "move";
  }

  // Only the body's own empty area counts, not the gaps between rows, which are the list's.
  _isEndZone(event) {
    return event.target.classList?.contains("work-binder-body");
  }

  _handleDragOver(event) {
    if (event.target.closest("[data-node-id]") || this._isEndZone(event)) event.preventDefault();
  }

  _handleDrop(event) {
    const target = event.target.closest("[data-node-id]");
    const movingId = event.dataTransfer?.getData("text/plain") || this._draggedNodeId;
    this._draggedNodeId = null;
    if (!movingId || !(target || this._isEndZone(event))) return;
    event.preventDefault();
    if (target) this._commitMove(movingId, "before", target.dataset.nodeId);
    else this._commitMove(movingId, "into", null);
  }

  async _handleClick(event) {
    const action = event.target.closest("[data-action]")?.dataset.action;
    if (!action) return;
    if (action === "close-binder") {
      this.hide();
      this.onClose();
      return;
    }
    if (["create-work-note", "insert-current-note", "add-container"].includes(action)) {
      const actionButton = event.target.closest("button[data-action]");
      if (actionButton) actionButton.disabled = true;
      try {
        if (action === "create-work-note") await this.onCreateNote();
        if (action === "insert-current-note") await this.onInsertCurrentNote();
        if (action === "add-container") await this.store.insertContainer();
      } catch (error) {
        console.error("Work action failed:", error);
        toast.error(`Werk konnte nicht geändert werden: ${error?.message || "Unbekannter Fehler"}`);
      } finally {
        if (actionButton?.isConnected) actionButton.disabled = false;
      }
      return;
    }
    const item = event.target.closest("[data-node-id]");
    if (!item) return;
    const nodeId = item.dataset.nodeId;
    if (action === "select-node") {
      this.selectNode(nodeId);
    } else if (action === "show-on-canvas") {
      const note = this.store.work?.nodes?.find((node) => node.nodeId === nodeId);
      if (note?.noteId && !note.noteMissing) this.onShowOnCanvas(note.noteId);
    } else if (action === "remove-node") {
      await this._removeNode(nodeId);
    } else {
      const operation = {
        "move-up": "up",
        "move-down": "down",
        indent: "indent",
        outdent: "outdent",
      }[action];
      if (operation) await this._commitMove(nodeId, operation);
    }
  }

  _handleKeydown(event) {
    if (!event.altKey) return;
    const item = event.target.closest("[data-node-id]");
    if (!item) return;
    const operation = {
      ArrowUp: "up",
      ArrowDown: "down",
      ArrowRight: "indent",
      ArrowLeft: "outdent",
    }[event.key];
    if (!operation) return;
    event.preventDefault();
    this._commitMove(item.dataset.nodeId, operation);
  }

  async _removeNode(nodeId) {
    const nodes = this.store.work?.nodes || [];
    const ordered = orderedTree(nodes).map(({ node }) => node.nodeId);
    const index = ordered.indexOf(nodeId);
    const removed = descendantsOf(nodes, nodeId);
    removed.add(nodeId);
    const nextFocus = ordered.slice(index + 1).find((id) => !removed.has(id))
      || ordered.slice(0, index).reverse().find((id) => !removed.has(id))
      || null;
    await this.store.removeNode(nodeId);
    if (this._selectedNodeId === nodeId) this._selectedNodeId = nextFocus;
    this._render();
    if (nextFocus) this._focusNode(nextFocus);
    else this.root?.querySelector('[data-action="close-binder"]')?.focus();
  }

  async _commitMove(nodeId, operation, targetNodeId = null) {
    const preview = structuredClone(this.store.work);
    if (!moveWorkNode(preview, nodeId, operation, targetNodeId)) return false;
    await this.store.mutate((draft) => {
      moveWorkNode(draft, nodeId, operation, targetNodeId);
    });
    this._selectedNodeId = nodeId;
    this._render();
    this._focusNode(nodeId);
    return true;
  }

  _focusNode(nodeId) {
    const item = [...(this.root?.querySelectorAll("[data-node-id]") || [])]
      .find((entry) => entry.dataset.nodeId === nodeId);
    item?.querySelector('[data-action="select-node"]')?.focus();
  }

  _render() {
    if (!this.root) return;
    const work = this.store.work;
    const flat = orderedTree(work?.nodes || []);
    if (this._selectedNodeId && !flat.some(({ node }) => node.nodeId === this._selectedNodeId)) {
      this._selectedNodeId = null;
    }
    const selectedId = this._selectedNodeId;
    const childParents = new Set((work?.nodes || []).map((node) => node.parentNodeId).filter(Boolean));
    this.root.innerHTML = `
      <div class="work-binder-header">
        <div>
          <span class="work-binder-kicker">Werk</span>
          <h2 class="work-binder-title">${escapeHtml(work?.title || "Kein Werk geöffnet")}</h2>
        </div>
        <button class="work-binder-close" data-action="close-binder" type="button" aria-label="Binder schließen" title="Binder schließen">
          ${icon("xmark")}
        </button>
      </div>
      <div class="work-binder-create-actions" role="group" aria-label="Werk erweitern">
        <button data-action="create-work-note" type="button">${icon("file-circle-plus")}<span>Neue Notiz im Werk</span></button>
        <button data-action="insert-current-note" type="button">${icon("file-lines")}<span>Aktuelle Notiz</span></button>
        <button data-action="add-container" type="button">${icon("folder-open")}<span>Abschnitt</span></button>
      </div>
      <div class="work-binder-body">
        ${flat.length ? `
          <ul class="work-binder-tree" role="tree" aria-label="Werkstruktur">
            ${flat.map(({ node, level }) => this._nodeMarkup(node, level, childParents, selectedId)).join("")}
          </ul>` : '<p class="work-binder-empty">Dieses Werk hat noch keine Einträge.</p>'}
      </div>`;
  }

  _nodeMarkup(node, level, childParents, selectedId) {
    const hasChildren = childParents.has(node.nodeId);
    const selected = selectedId === node.nodeId;
    const canMoveUp = siblings(this.store.work.nodes, node.parentNodeId)[0]?.nodeId !== node.nodeId;
    const peers = siblings(this.store.work.nodes, node.parentNodeId);
    const canMoveDown = peers[peers.length - 1]?.nodeId !== node.nodeId;
    const canIndent = canMoveUp;
    const canOutdent = node.parentNodeId != null;
    const title = escapeHtml(nodeTitle(node));
    return `
      <li class="work-binder-item${node.noteMissing ? " is-missing" : ""}"
          role="treeitem" aria-level="${level}" aria-selected="${selected}"
          ${hasChildren ? 'aria-expanded="true"' : ""} data-node-id="${escapeHtml(node.nodeId)}"
          draggable="true" style="--binder-level:${level}">
        <div class="work-binder-row">
          <button class="work-binder-node" data-action="select-node" type="button" tabindex="${selected || (!selectedId && level === 1) ? "0" : "-1"}">
            <span class="work-binder-node-icon">${icon(node.noteId ? "file-lines" : "folder-open")}</span>
            <span class="work-binder-node-title">${title}</span>
            ${node.noteMissing ? '<span class="work-binder-missing">Fehlt</span>' : ""}
          </button>
          <div class="work-binder-actions" role="group" aria-label="Eintrag verschieben und verwalten">
            <button data-action="move-up" type="button" ${canMoveUp ? "" : "disabled"}>Hoch</button>
            <button data-action="move-down" type="button" ${canMoveDown ? "" : "disabled"}>Runter</button>
            <button data-action="indent" type="button" ${canIndent ? "" : "disabled"}>Einrücken</button>
            <button data-action="outdent" type="button" ${canOutdent ? "" : "disabled"}>Ausrücken</button>
            ${node.noteId && !node.noteMissing ? '<button data-action="show-on-canvas" type="button">Canvas</button>' : ""}
            <button class="work-binder-remove" data-action="remove-node" type="button" aria-label="Aus Werk entfernen" title="Aus Werk entfernen">${icon("trash")}</button>
          </div>
        </div>
      </li>`;
  }
}
