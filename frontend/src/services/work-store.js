import * as defaultClient from "./work-client.js";
import { t } from "../i18n.js";

function deepFreeze(value) {
  if (!value || typeof value !== "object" || Object.isFrozen(value)) return value;
  for (const child of Object.values(value)) deepFreeze(child);
  return Object.freeze(value);
}

function immutableClone(value) {
  return value == null ? value : deepFreeze(structuredClone(value));
}

function normalizeSiblingPositions(nodes) {
  const originalIndex = new Map(nodes.map((node, index) => [node, index]));
  const byParent = new Map();
  for (const node of nodes) {
    const parent = node.parentNodeId ?? null;
    if (!byParent.has(parent)) byParent.set(parent, []);
    byParent.get(parent).push(node);
  }
  for (const siblings of byParent.values()) {
    siblings
      .sort((left, right) => (
        left.position - right.position
        || originalIndex.get(left) - originalIndex.get(right)
        || String(left.nodeId).localeCompare(String(right.nodeId))
      ))
      .forEach((node, position) => { node.position = position; });
  }
}

function defaultIdFactory() {
  return globalThis.crypto.randomUUID();
}

export class WorkStore {
  constructor({ apiBase = "", client = defaultClient, idFactory = defaultIdFactory } = {}) {
    this.apiBase = apiBase;
    this.client = client;
    this.idFactory = idFactory;
    this._work = null;
    this._subscribers = new Set();
    this._stateQueue = Promise.resolve();
  }

  get work() {
    return this._work;
  }

  subscribe(listener) {
    this._subscribers.add(listener);
    return () => this._subscribers.delete(listener);
  }

  open(id) {
    return this._enqueue(async () => {
      this._setWork(await this.client.loadWork(this.apiBase, id), "work-opened");
      return this.work;
    });
  }

  create(document) {
    return this._enqueue(async () => {
      this._setWork(await this.client.createWork(this.apiBase, document), "work-created");
      return this.work;
    });
  }

  mutate(mutator) {
    const workId = this._work?.workId ?? null;
    return this._enqueue(async () => {
      if (!workId) throw new Error("No Work is open");
      if (this._work?.workId !== workId) throw new Error("Work changed before mutation started");
      const draft = structuredClone(this._work);
      const replacement = await mutator(draft);
      const document = replacement === undefined ? draft : structuredClone(replacement);
      const result = await this.client.replaceWork(this.apiBase, document);
      this._work = immutableClone(result.work);
      if (result.changed) this._notify("work-changed");
      return this.work;
    });
  }

  _enqueue(operation) {
    const queued = this._stateQueue.then(operation);
    this._stateQueue = queued.catch(() => undefined);
    return queued;
  }

  removeNode(nodeId) {
    return this.mutate((draft) => {
      const removed = new Set([nodeId]);
      let foundDescendant = true;
      while (foundDescendant) {
        foundDescendant = false;
        for (const node of draft.nodes) {
          if (!removed.has(node.nodeId) && removed.has(node.parentNodeId)) {
            removed.add(node.nodeId);
            foundDescendant = true;
          }
        }
      }
      draft.nodes = draft.nodes.filter((node) => !removed.has(node.nodeId));
      normalizeSiblingPositions(draft.nodes);
    });
  }

  /** `title` may be a bare title or the note's markdown: its first non-empty line names the node. */
  insertNote(noteId, { title, ...options } = {}) {
    const line = String(title || "").split("\n").map((l) => l.trim()).find(Boolean) || "";
    const titleOverride = line.replace(/^#{1,6}\s*/, "").replace(/^[-*>]\s+/, "").replace(/[*_`]/g, "").trim() || null;
    return this._insertNode({ ...options, titleOverride, noteId });
  }

  insertContainer({
    parentNodeId = null,
    position = null,
    kind = "section",
    titleOverride = t("work.newSectionDefaultTitle"),
  } = {}) {
    return this._insertNode({ parentNodeId, position, kind, titleOverride, noteId: null });
  }

  _insertNode({
    noteId,
    parentNodeId = null,
    position = null,
    kind = "section",
    titleOverride = null,
  }) {
    return this.mutate((draft) => {
      normalizeSiblingPositions(draft.nodes);
      const siblings = draft.nodes
        .filter((node) => (node.parentNodeId ?? null) === parentNodeId)
        .sort((left, right) => left.position - right.position);
      const insertionPosition = Number.isInteger(position)
        ? Math.max(0, Math.min(position, siblings.length))
        : siblings.length;
      for (const sibling of siblings) {
        if (sibling.position >= insertionPosition) sibling.position += 1;
      }
      draft.nodes.push({
        nodeId: this.idFactory(),
        parentNodeId,
        noteId,
        position: insertionPosition,
        kind,
        titleOverride,
        synopsis: null,
        nodeStatus: "draft",
        targetWords: null,
        includeInCompile: true,
        metadata: {},
        noteMissing: false,
      });
    });
  }

  _setWork(work, eventType) {
    this._work = immutableClone(work);
    this._notify(eventType);
  }

  _notify(type) {
    const event = Object.freeze({ type, work: this._work });
    for (const listener of this._subscribers) listener(event);
  }
}
