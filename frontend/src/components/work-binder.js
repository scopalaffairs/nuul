import { icon } from "../assets/icons.js";
import toast from "../utils/toast.js";
import { openSheet } from "./sheet.js";
import { confirmAction } from "../utils/confirm.js";
import { t } from "../i18n.js";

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
  if (node.noteMissing) return t("work.missingNote");
  if (node.noteId) return t("work.note");
  const kindLabels = {
    section: t("work.sectionButton"),
    chapter: t("work.kindChapter"),
    scene: t("work.kindScene"),
    sequence: t("work.kindSequence"),
    material: t("work.kindMaterial"),
    frontmatter: t("work.kindFrontmatter"),
  };
  return kindLabels[node.kind] || t("work.sectionButton");
}

/**
 * Every node in outline order, with what its row shows. `shown` is false below a collapsed
 * container, so the visible rows are the shown ones; `count` is every descendant, shown or not.
 */
function buildOutline(nodes, collapsed) {
  const children = new Map();
  for (const node of [...nodes].sort(byPosition)) {
    const key = node.parentNodeId ?? null;
    if (!children.has(key)) children.set(key, []);
    children.get(key).push(node);
  }
  const all = [];
  const visit = (parentNodeId, level, shown) => {
    const peers = children.get(parentNodeId) || [];
    const titles = peers.map(nodeTitle);
    const suffix = commonTitleSuffix(titles);
    let total = 0;
    peers.forEach((node, index) => {
      const title = titles[index];
      const stem = suffix && title.endsWith(suffix) ? title.slice(0, -suffix.length).trimEnd() : "";
      const hasChildren = children.has(node.nodeId);
      const row = {
        node,
        level,
        title,
        label: stem || title,
        hasChildren,
        container: hasChildren || !node.noteId,
        expanded: !collapsed.has(node.nodeId),
        shown,
        count: 0,
      };
      all.push(row);
      row.count = visit(node.nodeId, level + 1, shown && row.expanded);
      total += 1 + row.count;
    });
    return total;
  };
  visit(null, 1, true);
  return all;
}

const TOP_LEVEL = "top-level";

const SHELL_MARKUP = `
  <div class="work-binder-header">
    <div>
      <span class="work-binder-kicker">${t("work.kickerWork")}</span>
      <h2 class="work-binder-title"></h2>
    </div>
    <button class="work-binder-close" data-action="close-binder" type="button" aria-label="${t("work.closeBinder")}" title="${t("work.closeBinder")}">
      ${icon("xmark")}
    </button>
  </div>
  <div class="work-binder-create-actions" role="group" aria-label="${t("work.expandGroupLabel")}">
    <button data-action="create-work-note" type="button">${icon("file-circle-plus")}<span>${t("work.createNoteButton")}</span></button>
    <button data-action="insert-current-note" type="button">${icon("file-lines")}<span>${t("work.insertCurrentNoteButton")}</span></button>
    <button data-action="add-container" type="button">${icon("folder-open")}<span>${t("work.sectionButton")}</span></button>
  </div>
  <div class="work-binder-body">
    <ul class="work-binder-tree" role="tree" aria-label="${t("work.treeAriaLabel")}"></ul>
    <p class="work-binder-empty">${t("work.emptyState")}</p>
  </div>
  <p class="work-binder-hint">${t("work.hint")}</p>`;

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
    this._collapsed = new Set();
    this._rows = [];
    this._rowHtml = new Map();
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
    this.root.setAttribute("aria-label", t("work.binderAriaLabel"));
    this.root.innerHTML = SHELL_MARKUP;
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
    this._collapsed.clear();
    this._rowHtml = new Map();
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
      toast.success(t("work.addedToWork", { title: this.store.work.title }));
    } catch (error) {
      console.error("Work action failed:", error);
      toast.error(t("work.saveFailed", { message: error?.message || t("work.unknownError") }));
    }
  }

  selectNode(nodeId) {
    const node = this.store.work?.nodes?.find((entry) => entry.nodeId === nodeId);
    if (!node) return false;
    this._selectedNodeId = nodeId;
    this._reveal(nodeId);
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
        toast.error(t("work.saveFailed", { message: error?.message || t("work.unknownError") }));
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
    } else if (action === "toggle-node") {
      this._setExpanded(nodeId, this._collapsed.has(nodeId));
    } else if (action === "move-node") {
      await this._moveToSection(nodeId);
    } else if (action === "show-on-canvas") {
      const note = this.store.work?.nodes?.find((node) => node.nodeId === nodeId);
      if (note?.noteId && !note.noteMissing) this.onShowOnCanvas(note.noteId);
    } else if (action === "remove-node") {
      await this._removeNode(nodeId);
    }
  }

  // WAI-ARIA tree keys on the focused row, plus Alt+arrows for moving it.
  _handleKeydown(event) {
    const nodeId = event.target.dataset?.nodeId;
    if (!nodeId || event.ctrlKey || event.metaKey) return;
    if (event.altKey) {
      const operation = { ArrowUp: "up", ArrowDown: "down", ArrowRight: "indent", ArrowLeft: "outdent" }[event.key];
      if (!operation) return;
      event.preventDefault();
      this._commitMove(nodeId, operation);
      return;
    }
    if (event.shiftKey) return;
    const rows = this._rows;
    const index = rows.findIndex(({ node }) => node.nodeId === nodeId);
    const current = rows[index];
    if (!current) return;
    const goTo = (row) => {
      if (!row) return;
      this._selectedNodeId = row.node.nodeId;
      this._render();
      this._focusNode(row.node.nodeId);
    };
    switch (event.key) {
      case "ArrowDown": goTo(rows[index + 1]); break;
      case "ArrowUp": goTo(rows[index - 1]); break;
      case "Home": goTo(rows[0]); break;
      case "End": goTo(rows[rows.length - 1]); break;
      case "ArrowRight":
        if (current.hasChildren && !current.expanded) this._setExpanded(nodeId, true);
        else if (current.hasChildren) goTo(rows[index + 1]);
        break;
      case "ArrowLeft":
        if (current.hasChildren && current.expanded) this._setExpanded(nodeId, false);
        else goTo(rows.find(({ node }) => node.nodeId === current.node.parentNodeId));
        break;
      case "Enter": this.selectNode(nodeId); break;
      case "m":
      case "M": this._moveToSection(nodeId); break;
      case "Delete":
      case "Backspace":
        // Held down, the key would remove the next row as soon as focus lands on it.
        if (!event.repeat) this._removeNode(nodeId);
        break;
      default: return;
    }
    event.preventDefault();
  }

  async _removeNode(nodeId) {
    const nodes = this.store.work?.nodes || [];
    const ordered = this._rows.map(({ node }) => node.nodeId);
    const index = ordered.indexOf(nodeId);
    const removed = descendantsOf(nodes, nodeId);
    removed.add(nodeId);
    const nextFocus = ordered.slice(index + 1).find((id) => !removed.has(id))
      || ordered.slice(0, index).reverse().find((id) => !removed.has(id))
      || null;
    // One keypress on a section would otherwise drop its whole branch from the Work.
    if (this._saving) return;
    if (removed.size > 1 && !(await confirmAction({
      title: t("work.removeSectionTitle"),
      message: t("work.removeSectionMessage", { count: removed.size - 1 }),
      confirmLabel: t("work.removeConfirmLabel"),
    }))) return;
    this._saving = true;
    try {
      await this.store.removeNode(nodeId);
    } catch (error) {
      toast.error(t("work.saveFailed", { message: error?.message || t("work.unknownError") }));
      return;
    } finally {
      this._saving = false;
    }
    this._selectedNodeId = nextFocus;
    this._render();
    if (nextFocus) this._focusNode(nextFocus);
    else this.root?.querySelector('[data-action="close-binder"]')?.focus();
  }

  async _moveToSection(nodeId) {
    const nodes = this.store.work?.nodes || [];
    const moving = nodes.find((node) => node.nodeId === nodeId);
    if (!moving) return;
    const excluded = descendantsOf(nodes, nodeId).add(nodeId);
    const sections = buildOutline(nodes, this._collapsed)
      .filter(({ node, container }) => container && !excluded.has(node.nodeId) && node.nodeId !== moving.parentNodeId);
    const choice = await openSheet({
      title: t("work.moveToSectionTitle"),
      items: [
        ...(moving.parentNodeId == null ? [] : [{ id: TOP_LEVEL, iconName: "list-ul", label: t("work.topLevelLabel") }]),
        ...sections.map(({ node, title }) => ({ id: node.nodeId, iconName: "folder-open", label: title })),
      ],
    });
    if (choice) await this._commitMove(nodeId, "into", choice === TOP_LEVEL ? null : choice);
  }

  _canMove(nodeId, operation, targetNodeId = null) {
    return moveWorkNode(structuredClone(this.store.work), nodeId, operation, targetNodeId);
  }

  async _commitMove(nodeId, operation, targetNodeId = null) {
    // The store shows a change only once the server answers, so a key pressed meanwhile would be judged against the old tree.
    if (this._saving || !this._canMove(nodeId, operation, targetNodeId)) return false;
    this._saving = true;
    // Selection and reveal are set before the store notifies, so its one render shows the result.
    this._selectedNodeId = nodeId;
    try {
      await this.store.mutate((draft) => {
        moveWorkNode(draft, nodeId, operation, targetNodeId);
        this._reveal(nodeId, draft.nodes);
      });
    } catch (error) {
      toast.error(t("work.saveFailed", { message: error?.message || t("work.unknownError") }));
      return false;
    } finally {
      this._saving = false;
    }
    this._focusNode(nodeId);
    return true;
  }

  /** Opens every container above the node, so a selected or moved node is never hidden. */
  _reveal(nodeId, nodes = this.store.work?.nodes || []) {
    let node = nodes.find((entry) => entry.nodeId === nodeId);
    for (let hops = 0; node?.parentNodeId != null && hops < nodes.length; hops += 1) {
      this._collapsed.delete(node.parentNodeId);
      node = nodes.find((entry) => entry.nodeId === node.parentNodeId);
    }
  }

  _setExpanded(nodeId, expanded) {
    if (expanded) {
      this._collapsed.delete(nodeId);
    } else {
      this._collapsed.add(nodeId);
      // A selection hidden by the collapse moves up to the container that hid it.
      if (descendantsOf(this.store.work?.nodes || [], nodeId).has(this._selectedNodeId)) this._selectedNodeId = nodeId;
    }
    this._render();
  }

  _focusNode(nodeId, scroll = true) {
    const item = [...(this.root?.querySelectorAll("[data-node-id]") || [])]
      .find((entry) => entry.dataset.nodeId === nodeId);
    item?.focus({ preventScroll: true });
    if (scroll) item?.scrollIntoView?.({ block: "nearest" });
  }

  _render() {
    if (!this.root) return;
    const work = this.store.work;
    const all = buildOutline(work?.nodes || [], this._collapsed);
    const rows = all.filter((row) => row.shown);
    this._rows = rows;
    if (this._selectedNodeId && !all.some(({ node }) => node.nodeId === this._selectedNodeId)) {
      this._selectedNodeId = null;
    }
    const selectedId = this._selectedNodeId;
    const isShown = (nodeId) => rows.some(({ node }) => node.nodeId === nodeId);
    // The one row in the tab order: the selected row, else the first.
    const tabbableId = isShown(selectedId) ? selectedId : rows[0]?.node.nodeId;
    const focusedId = this.root.contains(document.activeElement)
      ? document.activeElement.closest("[data-node-id]")?.dataset.nodeId
      : null;
    this.root.querySelector(".work-binder-title").textContent = work?.title || t("work.noWorkOpen");
    this.root.querySelector(".work-binder-tree").hidden = !rows.length;
    this.root.querySelector(".work-binder-empty").hidden = rows.length > 0;
    this._syncRows(rows, selectedId, tabbableId);
    // Moving a row in the list drops its focus; put it back, on the nearest row left.
    const refocusId = isShown(focusedId) ? focusedId : selectedId;
    if (focusedId && document.activeElement?.dataset?.nodeId !== refocusId) this._focusNode(refocusId, false);
  }

  /** Re-parses only the rows whose markup changed; the rest keep their elements, scroll and focus. */
  _syncRows(rows, selectedId, tabbableId) {
    const list = this.root.querySelector(".work-binder-tree");
    const markup = new Map(rows.map((row) => [
      row.node.nodeId,
      this._rowMarkup(row, row.node.nodeId === tabbableId, row.node.nodeId === selectedId),
    ]));
    const kept = new Map([...list.children]
      .filter((item) => this._rowHtml.get(item.dataset.nodeId) === markup.get(item.dataset.nodeId))
      .map((item) => [item.dataset.nodeId, item]));
    const template = document.createElement("template");
    template.innerHTML = [...markup].filter(([nodeId]) => !kept.has(nodeId)).map(([, html]) => html).join("");
    const fresh = new Map([...template.content.children].map((item) => [item.dataset.nodeId, item]));
    list.replaceChildren(...[...markup.keys()].map((nodeId) => kept.get(nodeId) ?? fresh.get(nodeId)));
    this._rowHtml = markup;
  }

  _rowMarkup({ node, level, title, label, hasChildren, container, expanded, count }, tabbable, selected) {
    const name = escapeHtml(title);
    const lead = hasChildren
      ? `<span class="work-binder-lead work-binder-caret" data-action="toggle-node">${icon("caret-down")}</span>`
      : `<span class="work-binder-lead">${container ? "" : icon("file-lines")}</span>`;
    const canvas = node.noteId && !node.noteMissing
      ? `<button data-action="show-on-canvas" type="button" aria-label="${t("work.showOnCanvas")}" title="${t("work.showOnCanvas")}">${icon("table")}</button>`
      : "";
    const actions = selected ? `
          <div class="work-binder-actions" role="group" aria-label="${t("work.manageEntryGroupLabel")}">
            <button data-action="move-node" type="button" aria-label="${t("work.moveToSectionTitle")}" title="${t("work.moveToSectionTitle")}">${icon("folder-open")}</button>
            ${canvas}
            <button class="work-binder-remove" data-action="remove-node" type="button" aria-label="${t("work.removeFromWork")}" title="${t("work.removeFromWork")}">${icon("trash")}</button>
          </div>` : "";
    return `
      <li class="work-binder-item${container ? " is-container" : ""}${node.noteMissing ? " is-missing" : ""}"
          role="treeitem" aria-level="${level}" aria-selected="${selected}" aria-label="${name}${node.noteMissing ? ` ${t("work.missingBadge")}` : ""}${container && count ? ` ${count}` : ""}" title="${name}"
          ${hasChildren ? `aria-expanded="${expanded}"` : ""} data-node-id="${escapeHtml(node.nodeId)}"
          tabindex="${tabbable ? "0" : "-1"}" draggable="true" style="--binder-level:${level}">
        <div class="work-binder-row">
          <div class="work-binder-node" data-action="select-node">
            ${lead}
            <span class="work-binder-node-title">${escapeHtml(label)}</span>
            ${node.noteMissing ? `<span class="work-binder-missing">${t("work.missingBadge")}</span>` : ""}
            ${container && count ? `<span class="work-binder-count">${count}</span>` : ""}
          </div>${actions}
        </div>
      </li>`;
  }
}
