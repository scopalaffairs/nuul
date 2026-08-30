import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "./app-shell.js";
import { closeAllSheets } from "./sheet.js";
import { WorkBinder } from "./work-binder.js";

function node(overrides = {}) {
  return {
    nodeId: "node-1",
    parentNodeId: null,
    noteId: "note-1",
    position: 0,
    kind: "section",
    titleOverride: "Einleitung",
    synopsis: null,
    nodeStatus: "draft",
    targetWords: null,
    includeInCompile: true,
    metadata: {},
    noteMissing: false,
    ...overrides,
  };
}

function workWithNodes(nodes) {
  return {
    workId: "work-1",
    revisionId: "revision-1",
    title: "Essay",
    workType: "essay",
    status: "active",
    nodes,
  };
}

function fakeStore(initialWork) {
  const listeners = new Set();
  const store = {
    work: structuredClone(initialWork),
    subscribe: vi.fn((listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    }),
    mutate: vi.fn(async (mutator) => {
      const draft = structuredClone(store.work);
      await mutator(draft);
      store.work = draft;
      for (const listener of listeners) listener({ type: "work-changed", work: store.work });
      return store.work;
    }),
    removeNode: vi.fn(async (nodeId) => {
      const removed = new Set([nodeId]);
      let changed = true;
      while (changed) {
        changed = false;
        for (const entry of store.work.nodes) {
          if (!removed.has(entry.nodeId) && removed.has(entry.parentNodeId)) {
            removed.add(entry.nodeId);
            changed = true;
          }
        }
      }
      store.work.nodes = store.work.nodes.filter((entry) => !removed.has(entry.nodeId));
      for (const listener of listeners) listener({ type: "work-changed", work: store.work });
      return store.work;
    }),
  };
  return store;
}

function mountBinder(options = {}) {
  const store = options.store || fakeStore(workWithNodes([node()]));
  const onOpenNote = options.onOpenNote || vi.fn();
  const binder = new WorkBinder({
    store,
    onOpenNote,
    onShowOnCanvas: options.onShowOnCanvas || vi.fn(),
    onClose: options.onClose || vi.fn(),
  });
  binder.mount(document.getElementById("ws-editor"));
  return { binder, store, onOpenNote };
}

let originalFetch;

beforeEach(() => {
  originalFetch = globalThis.fetch;
  document.body.innerHTML = `
    <div class="app-container">
      <header class="app-header" id="appHeader"></header>
      <div class="editor-area">
        <div id="workspace-host"><div class="workspace is-active" id="ws-editor"><div class="focus-writer"></div></div></div>
      </div>
      <nav class="bottom-nav" id="bottomNav"></nav>
    </div>`;
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  closeAllSheets();
});

describe("WorkBinder", () => {
  it("prepends an accessible tree without replacing the editor", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
      node({ nodeId: "child", parentNodeId: "section", position: 0, titleOverride: "Kapitel" }),
    ]));

    mountBinder({ store });

    const editor = document.querySelector(".focus-writer");
    const tree = document.querySelector('[role="tree"]');
    const items = [...tree.querySelectorAll('[role="treeitem"]')];
    expect(document.getElementById("ws-editor").firstElementChild.classList).toContain("work-binder");
    expect(editor).toBeTruthy();
    expect(tree.getAttribute("aria-label")).toBe("Werkstruktur");
    expect(items.map((item) => item.getAttribute("aria-level"))).toEqual(["1", "2"]);
    expect(items[0].getAttribute("aria-expanded")).toBe("true");
  });

  it("selects a Note-backed node and opens it through the injected editor flow", () => {
    const onOpenNote = vi.fn();
    const { binder } = mountBinder({ onOpenNote });

    binder.selectNode("node-1");

    expect(document.querySelector('[data-node-id="node-1"]').getAttribute("aria-selected")).toBe("true");
    expect(onOpenNote).toHaveBeenCalledWith("note-1");
  });

  it("does not open a Note when a structural container is selected", () => {
    const onOpenNote = vi.fn();
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
    ]));
    const { binder } = mountBinder({ store, onOpenNote });

    binder.selectNode("section");

    expect(onOpenNote).not.toHaveBeenCalled();
    expect(document.querySelector('[data-node-id="section"]').getAttribute("aria-selected")).toBe("true");
  });

  it("removing a node updates only the Work store and focuses a surviving row", async () => {
    globalThis.fetch = vi.fn();
    const store = fakeStore(workWithNodes([
      node(),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });

    document.querySelector('[data-node-id="node-1"] [data-action="remove-node"]').click();
    await vi.waitFor(() => expect(store.removeNode).toHaveBeenCalledWith("node-1"));

    expect(globalThis.fetch).not.toHaveBeenCalled();
    expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("node-2");
  });

  it("focuses outside a removed container branch", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
      node({ nodeId: "child", parentNodeId: "section", position: 0 }),
      node({ nodeId: "after", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });

    document.querySelector('[data-node-id="section"] [data-action="remove-node"]').click();

    await vi.waitFor(() => {
      expect(store.removeNode).toHaveBeenCalledWith("section");
      expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("after");
    });
  });

  it("offers keyboard movement beside drag movement and uses one mutation", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });

    const second = document.querySelector('[data-node-id="node-2"]');
    expect(second.querySelector('[data-action="move-up"]')).toBeTruthy();
    expect(second.querySelector('[data-action="indent"]')).toBeTruthy();
    expect(second.querySelector('[data-action="outdent"]')).toBeTruthy();
    expect(second.getAttribute("draggable")).toBe("true");

    second.querySelector('[data-action="move-up"]').click();
    await vi.waitFor(() => {
      expect(store.mutate).toHaveBeenCalledTimes(1);
      expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("node-2");
    });

    expect(store.work.nodes.find((entry) => entry.nodeId === "node-2").position).toBe(0);
  });

  it("supports Alt+Arrow keyboard reordering through the same mutation path", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });

    const secondLabel = document.querySelector('[data-node-id="node-2"] [data-action="select-node"]');
    secondLabel.dispatchEvent(new KeyboardEvent("keydown", {
      key: "ArrowUp", altKey: true, bubbles: true, cancelable: true,
    }));
    await vi.waitFor(() => {
      expect(store.mutate).toHaveBeenCalledTimes(1);
      expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("node-2");
    });

    expect(store.work.nodes.find((entry) => entry.nodeId === "node-2").position).toBe(0);
  });

  it("commits one mutation for one pointer drop", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });
    const first = document.querySelector('[data-node-id="node-1"]');
    const second = document.querySelector('[data-node-id="node-2"]');
    const transfer = { setData: vi.fn(), getData: vi.fn(() => "node-2"), effectAllowed: "" };
    const drag = new Event("dragstart", { bubbles: true, cancelable: true });
    Object.defineProperty(drag, "dataTransfer", { value: transfer });
    second.dispatchEvent(drag);
    const drop = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(drop, "dataTransfer", { value: transfer });
    first.dispatchEvent(drop);
    await vi.waitFor(() => expect(store.mutate).toHaveBeenCalledTimes(1));

    expect(store.work.nodes.find((entry) => entry.nodeId === "node-2").position).toBe(0);
  });

  it("renders user titles as text and uses only local monochrome SVG icons", () => {
    const store = fakeStore(workWithNodes([
      node({ titleOverride: '<img src=x onerror="alert(1)">', noteMissing: true }),
    ]));
    mountBinder({ store });

    expect(document.querySelector(".work-binder img")).toBeNull();
    expect(document.querySelector(".work-binder").textContent).toContain('<img src=x onerror="alert(1)">');
    expect(document.querySelector(".work-binder .icon-file-lines")).toBeTruthy();
    expect(document.querySelector(".work-binder").textContent).not.toMatch(/[📁🗑️]/u);
  });

  it("has deterministic show, hide, and close focus behavior", () => {
    const onClose = vi.fn();
    const { binder } = mountBinder({ onClose });
    binder.hide();
    expect(document.querySelector(".work-binder").hidden).toBe(true);

    binder.show();
    expect(document.querySelector(".work-binder").hidden).toBe(false);
    expect(document.activeElement).toBe(document.querySelector('[data-action="close-binder"]'));

    document.querySelector('[data-action="close-binder"]').click();
    expect(document.querySelector(".work-binder").hidden).toBe(true);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("Work command", () => {
  it("is an explicit local-icon shell command", async () => {
    const onCommand = vi.fn();
    new AppShell({ onCommand });

    document.getElementById("shellMore").click();
    const command = document.querySelector('[data-sheet-item="work"]');
    expect(command.querySelector(".icon-folder-open")).toBeTruthy();
    command.click();

    await vi.waitFor(() => expect(onCommand).toHaveBeenCalledWith("work"));
  });

  it("opens a chosen Work and routes Binder selection through loadNote", async () => {
    const FocusWriterApp = (await import("../main-focus.js")).default;
    const app = Object.create(FocusWriterApp.prototype);
    app.loadNote = vi.fn();
    app._setView = vi.fn();
    app._apiBase = () => "";
    app.editor = { focus: vi.fn() };
    const response = (body) => ({ ok: true, status: 200, json: async () => body });
    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([{
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
      }]))
      .mockResolvedValueOnce(response({
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
        nodes: [{
          node_id: "node-1", parent_node_id: null, note_id: "note-1", position: 0,
          kind: "section", title_override: "Einleitung", synopsis: null, node_status: "draft",
          target_words: null, include_in_compile: true, metadata: {}, note_missing: false,
        }],
      }));

    const opening = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-1"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-1"]').click();
    await opening;

    expect(globalThis.fetch.mock.calls.map(([url]) => url)).toEqual(["/api/works", "/api/works/work-1"]);
    expect(document.querySelector("#ws-editor > .work-binder")).toBeTruthy();
    document.querySelector('[data-node-id="node-1"] [data-action="select-node"]').click();
    expect(app.loadNote).toHaveBeenCalledWith("note-1");
  });
});
