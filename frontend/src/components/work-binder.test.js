import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { AppShell } from "./app-shell.js";
import { closeAllSheets } from "./sheet.js";
import { commonTitleSuffix, moveWorkNode, WorkBinder } from "./work-binder.js";
import viewport from "../services/viewport.js";

const { toastError, toastSuccess } = vi.hoisted(() => ({ toastError: vi.fn(), toastSuccess: vi.fn() }));
vi.mock("../utils/toast.js", () => ({ default: { error: toastError, success: toastSuccess } }));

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
    insertContainer: vi.fn(async () => {
      store.work.nodes.push(node({
        nodeId: "new-container",
        noteId: null,
        position: store.work.nodes.filter((entry) => entry.parentNodeId == null).length,
        titleOverride: "Neuer Abschnitt",
      }));
      for (const listener of listeners) listener({ type: "work-changed", work: store.work });
      return store.work;
    }),
    listenerCount: () => listeners.size,
    emit: () => {
      for (const listener of listeners) listener({ type: "work-changed", work: store.work });
    },
  };
  return store;
}

function mountBinder(options = {}) {
  const store = options.store || fakeStore(workWithNodes([node()]));
  const onOpenNote = options.onOpenNote || vi.fn();
  const binder = new WorkBinder({
    store,
    onOpenNote,
    onSelectNode: options.onSelectNode || vi.fn(),
    onShowOnCanvas: options.onShowOnCanvas || vi.fn(),
    onCreateNote: options.onCreateNote || vi.fn(),
    onInsertCurrentNote: options.onInsertCurrentNote || vi.fn(),
    onClose: options.onClose || vi.fn(),
  });
  binder.mount(document.getElementById("ws-editor"));
  return { binder, store, onOpenNote };
}

let originalFetch;

beforeEach(() => {
  toastError.mockReset();
  toastSuccess.mockReset();
  originalFetch = globalThis.fetch;
  document.body.innerHTML = `
    <div class="app-container">
      <header class="app-header" id="appHeader"></header>
      <div class="editor-area">
        <div id="workspace-host"><div class="workspace is-active" id="ws-editor"><div class="focus-writer"></div></div></div>
        <div id="context-panel-container"><div class="context-panel"></div></div>
      </div>
      <nav class="bottom-nav" id="bottomNav"></nav>
    </div>`;
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  closeAllSheets();
  document.querySelectorAll("style[data-work-binder-layout-test]").forEach((style) => style.remove());
});

describe("WorkBinder", () => {
  it("wins the real desktop cascade as a 280px side rail beside a shrinkable writer", () => {
    const shell = readFileSync(resolve(process.cwd(), "src/styles/shell.css"), "utf8");
    const binderCss = readFileSync(resolve(process.cwd(), "src/styles/work-binder.css"), "utf8");
    const mediaBodies = (css) => {
      const bodies = [];
      for (const match of css.matchAll(/@media\s*\(min-width:\s*(640|1024)px\)/g)) {
        const open = css.indexOf("{", match.index);
        let depth = 0;
        for (let index = open; index < css.length; index += 1) {
          if (css[index] === "{") depth += 1;
          if (css[index] === "}") depth -= 1;
          if (depth === 0) {
            bodies.push(css.slice(open + 1, index));
            break;
          }
        }
      }
      return bodies.join("\n");
    };
    const style = document.createElement("style");
    style.dataset.workBinderLayoutTest = "";
    // Preserve the linked-file cascade: all effective shell rules precede all
    // effective Binder rules, exactly as index.html loads them at desktop.
    style.textContent = `${shell}\n${mediaBodies(shell)}\n${binderCss}\n${mediaBodies(binderCss)}`;
    document.head.appendChild(style);
    const store = fakeStore(workWithNodes([node()]));

    mountBinder({ store });

    const workspace = document.getElementById("ws-editor");
    const rail = document.querySelector(".work-binder");
    const writer = document.querySelector(".focus-writer");
    const rowRule = [...style.sheet.cssRules]
      .filter((rule) => rule.selectorText && rule.style?.getPropertyValue("flex-direction") === "row")
      .find((rule) => rule.selectorText.includes("has-work-binder"));
    expect(
      rowRule?.selectorText,
      "the Binder row rule must meet or exceed the active workspace selector's specificity"
    ).toBe("#workspace-host > .workspace.is-active.has-work-binder");
    expect(getComputedStyle(workspace).flexDirection).toBe("row");
    expect(getComputedStyle(rail).width).toBe("280px");
    expect(getComputedStyle(rail).flexBasis).toBe("280px");
    expect(getComputedStyle(writer).minWidth).toBe("0");
    style.remove();
  });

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

  it("offers explicit actions to create, insert, and structure Work content", async () => {
    const onCreateNote = vi.fn();
    const onInsertCurrentNote = vi.fn();
    const store = fakeStore(workWithNodes([]));
    mountBinder({ store, onCreateNote, onInsertCurrentNote });

    document.querySelector('[data-action="create-work-note"]').click();
    document.querySelector('[data-action="insert-current-note"]').click();
    document.querySelector('[data-action="add-container"]').click();

    await vi.waitFor(() => expect(document.querySelector('[data-node-id="new-container"]')).toBeTruthy());
    expect(onCreateNote).toHaveBeenCalledOnce();
    expect(onInsertCurrentNote).toHaveBeenCalledOnce();
    expect(store.insertContainer).toHaveBeenCalledOnce();
  });

  it("reports a rejected Work action and makes it retryable", async () => {
    const onInsertCurrentNote = vi.fn().mockRejectedValue(new Error("offline"));
    mountBinder({ onInsertCurrentNote });
    const button = document.querySelector('[data-action="insert-current-note"]');

    button.click();
    await vi.waitFor(() => expect(onInsertCurrentNote).toHaveBeenCalledOnce());
    await vi.waitFor(() => expect(toastError).toHaveBeenCalledWith("Werk konnte nicht geändert werden: offline"));

    expect(button.disabled).toBe(false);
  });

  it("confirms a note added from another workspace and names the Werk", async () => {
    const { binder, store } = mountBinder();
    store.insertNote = vi.fn(async () => {});

    await binder.addNote("note-9", "Titel");

    expect(store.insertNote).toHaveBeenCalledWith("note-9", { title: "Titel" });
    expect(toastSuccess).toHaveBeenCalledWith("Zu „Essay“ hinzugefügt");
  });

  it("reports a failed add from another workspace", async () => {
    const { binder, store } = mountBinder();
    store.insertNote = vi.fn().mockRejectedValue(new Error("offline"));

    await binder.addNote("note-9", "Titel");

    expect(toastError).toHaveBeenCalledWith("Werk konnte nicht geändert werden: offline");
    expect(toastSuccess).not.toHaveBeenCalled();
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

  it("reports every accepted programmatic selection exactly once before opening a Note", () => {
    const onSelectNode = vi.fn();
    const onOpenNote = vi.fn();
    const section = node({ nodeId: "section", noteId: null, titleOverride: "Teil" });
    const noteNode = node({ nodeId: "chapter", parentNodeId: "section" });
    const store = fakeStore(workWithNodes([section, noteNode]));
    const { binder } = mountBinder({ store, onSelectNode, onOpenNote });

    expect(binder.selectNode("section")).toBe(true);
    expect(binder.selectNode("chapter")).toBe(true);
    expect(binder.selectNode("missing")).toBe(false);

    expect(onSelectNode.mock.calls).toEqual([
      ["section", section],
      ["chapter", noteNode],
    ]);
    expect(onOpenNote).toHaveBeenCalledTimes(1);
    expect(onOpenNote).toHaveBeenCalledWith("note-1");
  });

  it("does not loop a pointer selection back through the Binder callback", () => {
    const onSelectNode = vi.fn();
    const { binder } = mountBinder({ onSelectNode });

    document.querySelector('[data-node-id="node-1"] [data-action="select-node"]').click();

    expect(onSelectNode).toHaveBeenCalledTimes(1);
    expect(binder._selectedNodeId).toBe("node-1");
  });

  it("removing a node updates only the Work store and focuses a surviving row", async () => {
    globalThis.fetch = vi.fn();
    const store = fakeStore(workWithNodes([
      node(),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    const { binder } = mountBinder({ store });

    binder.selectNode("node-1");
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
    const { binder } = mountBinder({ store });

    binder.selectNode("section");
    document.querySelector('[data-node-id="section"] [data-action="remove-node"]').click();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="confirm"]')).toBeTruthy());
    expect(store.removeNode).not.toHaveBeenCalled();
    document.querySelector('[data-sheet-item="confirm"]').click();

    await vi.waitFor(() => {
      expect(store.removeNode).toHaveBeenCalledWith("section");
      expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("after");
    });
  });

  it("keeps a section and its entries when the removal is cancelled", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
      node({ nodeId: "child", parentNodeId: "section", position: 0 }),
    ]));
    const { binder } = mountBinder({ store });

    binder.selectNode("section");
    document.querySelector('[data-node-id="section"]').dispatchEvent(new KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="cancel"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="cancel"]').click();
    await vi.waitFor(() => expect(document.querySelector(".sheet")).toBeNull());

    expect(store.removeNode).not.toHaveBeenCalled();
    expect(document.querySelector('[data-node-id="child"]')).toBeTruthy();
  });

  it("opens the section sheet from the keyboard", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
      node({ nodeId: "loose", noteId: "note-2", position: 1, titleOverride: "Lose" }),
    ]));
    const { binder } = mountBinder({ store });

    binder.selectNode("loose");
    document.querySelector('[data-node-id="loose"]').dispatchEvent(new KeyboardEvent("keydown", { key: "m", bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="section"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="section"]').click();

    await vi.waitFor(() => expect(store.work.nodes.find((n) => n.nodeId === "loose").parentNodeId).toBe("section"));
  });

  it("says so when a move cannot be saved", async () => {
    const store = fakeStore(workWithNodes([
      node(),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    store.mutate.mockRejectedValueOnce(new Error("offline"));
    const { binder } = mountBinder({ store });

    binder.selectNode("node-2");
    document.querySelector('[data-node-id="node-2"]').dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", altKey: true, bubbles: true, cancelable: true }));

    await vi.waitFor(() => expect(toastError).toHaveBeenCalledWith("Werk konnte nicht geändert werden: offline"));
  });

  it("moves by drag and by keyboard, with no move buttons on any row", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    const { binder } = mountBinder({ store });
    binder.selectNode("node-2");

    const second = document.querySelector('[data-node-id="node-2"]');
    expect(second.getAttribute("draggable")).toBe("true");
    for (const action of ["move-up", "move-down", "indent", "outdent"]) {
      expect(document.querySelector(`[data-action="${action}"]`)).toBeNull();
    }
  });

  it("supports Alt+Arrow keyboard reordering through the same mutation path", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });

    document.querySelector('[data-node-id="node-2"]').dispatchEvent(new KeyboardEvent("keydown", {
      key: "ArrowUp", altKey: true, bubbles: true, cancelable: true,
    }));
    await vi.waitFor(() => {
      expect(store.mutate).toHaveBeenCalledTimes(1);
      expect(document.activeElement.closest('[data-node-id]')?.dataset.nodeId).toBe("node-2");
    });

    expect(store.work.nodes.find((entry) => entry.nodeId === "node-2").position).toBe(0);
  });

  it("moves a node to the end when it is dropped on the empty area below the list", async () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "node-1", position: 0 }),
      node({ nodeId: "node-2", noteId: "note-2", position: 1, titleOverride: "Mitte" }),
      node({ nodeId: "node-3", noteId: "note-3", position: 2, titleOverride: "Schluss" }),
    ]));
    mountBinder({ store });
    const transfer = { setData: vi.fn(), getData: vi.fn(() => "node-1"), effectAllowed: "" };
    const drag = new Event("dragstart", { bubbles: true, cancelable: true });
    Object.defineProperty(drag, "dataTransfer", { value: transfer });
    document.querySelector('[data-node-id="node-1"]').dispatchEvent(drag);
    const body = document.querySelector(".work-binder-body");
    const over = new Event("dragover", { bubbles: true, cancelable: true });
    body.dispatchEvent(over);
    const drop = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(drop, "dataTransfer", { value: transfer });
    body.dispatchEvent(drop);
    await vi.waitFor(() => expect(store.mutate).toHaveBeenCalledTimes(1));

    expect(over.defaultPrevented).toBe(true);
    const order = [...store.work.nodes].sort((a, b) => a.position - b.position).map((entry) => entry.nodeId);
    expect(order).toEqual(["node-2", "node-3", "node-1"]);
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

  it("releases subscriptions and DOM listeners, then remounts without stale ownership", () => {
    const store = fakeStore(workWithNodes([node()]));
    const onOpenNote = vi.fn();
    const { binder } = mountBinder({ store, onOpenNote });
    const firstRoot = binder.root;
    expect(store.listenerCount()).toBe(1);

    binder.hide();
    binder.show();
    expect(store.listenerCount(), "hide/show should preserve the active projection").toBe(1);

    binder.destroy();
    expect(store.listenerCount()).toBe(0);
    expect(document.body.contains(firstRoot)).toBe(false);
    firstRoot.querySelector('[data-action="select-node"]').click();
    expect(onOpenNote, "the detached root retained a click listener").not.toHaveBeenCalled();

    binder.mount(document.getElementById("ws-editor"));
    expect(store.listenerCount()).toBe(1);
    expect(document.querySelectorAll("#ws-editor > .work-binder")).toHaveLength(1);
    store.work.title = "Neu geladen";
    store.emit();
    expect(document.querySelector(".work-binder-title").textContent).toBe("Neu geladen");
  });
});

function press(key, init = {}) {
  const target = document.activeElement;
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const rowIds = () => [...document.querySelectorAll("[data-node-id]")].map((row) => row.dataset.nodeId);
const rowOf = (nodeId) => document.querySelector(`[data-node-id="${nodeId}"]`);

describe("WorkBinder outline", () => {
  const sectionTree = () => workWithNodes([
    node({ nodeId: "intro", position: 0, titleOverride: "Einstieg" }),
    node({ nodeId: "part", noteId: null, position: 1, titleOverride: "Teil" }),
    node({ nodeId: "part-1", parentNodeId: "part", position: 0, titleOverride: "Erstes" }),
    node({ nodeId: "part-2", parentNodeId: "part", position: 1, titleOverride: "Zweites" }),
    node({ nodeId: "last", position: 2, titleOverride: "Schluss" }),
  ]);

  it("renders 201 nodes with no action group and no move buttons until one row is selected", () => {
    const nodes = Array.from({ length: 201 }, (_, index) => node({
      nodeId: `n${index}`, noteId: `note-${index}`, position: index, titleOverride: `Eintrag ${index}`,
    }));
    const { binder } = mountBinder({ store: fakeStore(workWithNodes(nodes)) });

    expect(document.querySelectorAll('[role="treeitem"]')).toHaveLength(201);
    expect(document.querySelectorAll(".work-binder-actions")).toHaveLength(0);
    expect(document.querySelector(".work-binder").textContent).not.toMatch(/Hoch|Runter|Einrücken|Ausrücken/);

    binder.selectNode("n42");

    const groups = document.querySelectorAll(".work-binder-actions");
    expect(groups).toHaveLength(1);
    expect(rowOf("n42").contains(groups[0])).toBe(true);
    expect(document.querySelector(".work-binder").textContent).not.toMatch(/Hoch|Runter|Einrücken|Ausrücken/);
  });

  it("gives the selected row labelled icon buttons, and none for a canvas it cannot show", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "live", position: 0 }),
      node({ nodeId: "gone", noteId: "note-2", noteMissing: true, position: 1, titleOverride: null }),
    ]));
    const { binder } = mountBinder({ store });

    binder.selectNode("live");
    const labels = [...rowOf("live").querySelectorAll(".work-binder-actions button")]
      .map((button) => [button.getAttribute("aria-label"), button.title]);
    expect(labels).toEqual([
      ["In Abschnitt verschieben", "In Abschnitt verschieben"],
      ["Auf Canvas zeigen", "Auf Canvas zeigen"],
      ["Aus Werk entfernen", "Aus Werk entfernen"],
    ]);
    expect(rowOf("live").querySelector(".work-binder-actions svg")).toBeTruthy();

    binder.selectNode("gone");
    expect([...rowOf("gone").querySelectorAll(".work-binder-actions button")].map((button) => button.dataset.action))
      .toEqual(["move-node", "remove-node"]);
    expect(rowOf("live").querySelector(".work-binder-actions")).toBeNull();
  });

  it("marks a missing note and keeps it out of the canvas", () => {
    const store = fakeStore(workWithNodes([node({ nodeId: "gone", noteMissing: true, titleOverride: null })]));
    mountBinder({ store });

    const row = rowOf("gone");
    expect(row.classList).toContain("is-missing");
    expect(row.querySelector(".work-binder-missing").textContent).toBe("Fehlt");
    expect(row.getAttribute("title")).toBe("Fehlende Notiz");
  });

  it("shows containers as section rows with a caret and the count of everything below them", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "part", noteId: null, position: 0, titleOverride: "Teil" }),
      node({ nodeId: "chapter", noteId: null, parentNodeId: "part", position: 0, titleOverride: "Kapitel" }),
      node({ nodeId: "scene", parentNodeId: "chapter", position: 0, titleOverride: "Szene" }),
      node({ nodeId: "empty", noteId: null, position: 1, titleOverride: "Leer" }),
      node({ nodeId: "plain", position: 2, titleOverride: "Notiz" }),
    ]));
    mountBinder({ store });

    expect(rowOf("part").classList).toContain("is-container");
    expect(rowOf("part").querySelector(".work-binder-caret")).toBeTruthy();
    expect(rowOf("part").querySelector(".work-binder-count").textContent).toBe("2");
    expect(rowOf("chapter").querySelector(".work-binder-count").textContent).toBe("1");
    expect(rowOf("empty").classList).toContain("is-container");
    expect(rowOf("empty").querySelector(".work-binder-caret")).toBeNull();
    expect(rowOf("empty").hasAttribute("aria-expanded")).toBe(false);
    expect(rowOf("plain").classList).not.toContain("is-container");
    expect(rowOf("plain").querySelector(".icon-file-lines")).toBeTruthy();
  });

  it("collapses and expands a container, hiding and showing its rows and reflecting it in aria-expanded", () => {
    mountBinder({ store: fakeStore(sectionTree()) });

    expect(rowOf("part").getAttribute("aria-expanded")).toBe("true");
    rowOf("part").querySelector('[data-action="toggle-node"]').click();

    expect(rowIds()).toEqual(["intro", "part", "last"]);
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("false");
    expect(rowOf("part").querySelector(".work-binder-count").textContent).toBe("2");

    rowOf("part").querySelector('[data-action="toggle-node"]').click();

    expect(rowIds()).toEqual(["intro", "part", "part-1", "part-2", "last"]);
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("true");
  });

  it("keeps the collapsed state on the instance, across store changes, and not past a destroy", () => {
    const store = fakeStore(sectionTree());
    const { binder } = mountBinder({ store });
    rowOf("part").querySelector('[data-action="toggle-node"]').click();

    store.work.title = "Umbenannt";
    store.emit();
    expect(rowIds()).toEqual(["intro", "part", "last"]);

    binder.destroy();
    binder.mount(document.getElementById("ws-editor"));
    expect(rowIds()).toEqual(["intro", "part", "part-1", "part-2", "last"]);
  });

  it("moves a selection that a collapse hides up to the container, and reveals a node that is selected below one", () => {
    const { binder } = mountBinder({ store: fakeStore(sectionTree()) });
    binder.selectNode("part-2");

    rowOf("part").querySelector('[data-action="toggle-node"]').click();
    expect(rowOf("part").getAttribute("aria-selected")).toBe("true");

    binder.selectNode("part-2");
    expect(rowIds()).toContain("part-2");
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("true");
  });

  it("rebuilds only the rows that changed, so the others keep their elements, focus and scroll", () => {
    const store = fakeStore(sectionTree());
    const { binder } = mountBinder({ store });
    const untouched = rowOf("last");
    const selectedBefore = rowOf("intro");

    binder.selectNode("intro");
    store.work.title = "Umbenannt";
    store.emit();

    expect(rowOf("last")).toBe(untouched);
    expect(rowOf("intro")).not.toBe(selectedBefore);
    expect(rowOf("intro").getAttribute("aria-selected")).toBe("true");
  });

  it("keeps exactly one row in the tab order, the selected one, else the first", () => {
    const { binder } = mountBinder({ store: fakeStore(sectionTree()) });
    const tabbable = () => [...document.querySelectorAll('[role="treeitem"][tabindex="0"]')].map((row) => row.dataset.nodeId);

    expect(tabbable()).toEqual(["intro"]);
    binder.selectNode("last");
    expect(tabbable()).toEqual(["last"]);
  });

  it("names a section row by what it shows, title and count", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "section", noteId: null, titleOverride: "Teil" }),
      node({ nodeId: "child", parentNodeId: "section", position: 0 }),
    ]));
    mountBinder({ store });

    expect(rowOf("section").getAttribute("aria-label")).toBe("Teil 1");
  });

  it("hides the site name that most siblings share, keeping the full title in title and name", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "a", position: 0, titleOverride: "1 Muster-Straße - Google Maps" }),
      node({ nodeId: "b", position: 1, titleOverride: "Bahnhof - Google Maps" }),
      node({ nodeId: "c", position: 2, titleOverride: "Brücke - Google Maps" }),
      node({ nodeId: "d", position: 3, titleOverride: "Notizen zum Ort" }),
    ]));
    mountBinder({ store });

    expect(rowOf("a").querySelector(".work-binder-node-title").textContent).toBe("1 Muster-Straße");
    expect(rowOf("a").getAttribute("title")).toBe("1 Muster-Straße - Google Maps");
    expect(rowOf("a").getAttribute("aria-label")).toBe("1 Muster-Straße - Google Maps");
    expect(rowOf("d").querySelector(".work-binder-node-title").textContent).toBe("Notizen zum Ort");
    expect(store.work.nodes.find((entry) => entry.nodeId === "a").titleOverride).toBe("1 Muster-Straße - Google Maps");
    expect(store.mutate).not.toHaveBeenCalled();
  });

  it("works out the shared site name per set of siblings", () => {
    const store = fakeStore(workWithNodes([
      node({ nodeId: "part", noteId: null, position: 0, titleOverride: "Orte" }),
      node({ nodeId: "p1", parentNodeId: "part", position: 0, titleOverride: "A - Maps" }),
      node({ nodeId: "p2", parentNodeId: "part", position: 1, titleOverride: "B - Maps" }),
      node({ nodeId: "p3", parentNodeId: "part", position: 2, titleOverride: "C - Maps" }),
      node({ nodeId: "q1", position: 1, titleOverride: "D - Maps" }),
      node({ nodeId: "q2", position: 2, titleOverride: "E - Maps" }),
      node({ nodeId: "q3", position: 3, titleOverride: "F" }),
    ]));
    mountBinder({ store });

    expect(rowOf("p1").querySelector(".work-binder-node-title").textContent).toBe("A");
    expect(rowOf("q1").querySelector(".work-binder-node-title").textContent).toBe("D - Maps");
  });

  it("sets one line per row at --touch-min below 1024px and 32px from there, with the key hint only on desktop", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/work-binder.css"), "utf8");
    const desktopBody = (() => {
      const open = css.indexOf("{", css.indexOf("@media (min-width: 1024px)"));
      let depth = 0;
      for (let index = open; index < css.length; index += 1) {
        if (css[index] === "{") depth += 1;
        if (css[index] === "}") depth -= 1;
        if (depth === 0) return css.slice(open + 1, index);
      }
      return "";
    })();
    const style = document.createElement("style");
    style.dataset.workBinderLayoutTest = "";
    document.head.appendChild(style);
    mountBinder({ store: fakeStore(sectionTree()) });
    const row = document.querySelector(".work-binder-row");
    const hint = document.querySelector(".work-binder-hint");

    style.textContent = css;
    expect(getComputedStyle(row).minHeight).toBe("var(--touch-min)");
    expect(getComputedStyle(hint).display).toBe("none");
    style.textContent = `${css}\n${desktopBody}`;
    expect(getComputedStyle(row).minHeight).toBe("32px");
    expect(getComputedStyle(hint).display).toBe("block");
    expect(getComputedStyle(hint).whiteSpace).toBe("nowrap");
    expect(hint.textContent).toBe("↑↓ wählen · ⌥↑↓ verschieben · M Abschnitt · ⌫ entfernen");
    expect(getComputedStyle(document.querySelector(".work-binder-item")).backgroundColor).toMatch(/^(rgba\(0, 0, 0, 0\)|transparent)$/);
  });
});

describe("WorkBinder keyboard", () => {
  const tree = () => workWithNodes([
    node({ nodeId: "intro", position: 0, titleOverride: "Einstieg" }),
    node({ nodeId: "part", noteId: null, position: 1, titleOverride: "Teil" }),
    node({ nodeId: "part-1", parentNodeId: "part", position: 0, titleOverride: "Erstes" }),
    node({ nodeId: "part-2", parentNodeId: "part", position: 1, titleOverride: "Zweites" }),
    node({ nodeId: "last", position: 2, titleOverride: "Schluss" }),
  ]);
  const focused = () => document.activeElement.dataset.nodeId;

  it("moves the node at sibling index 150 to index 3 and indents it with the keyboard alone, one mutation per key", async () => {
    const nodes = Array.from({ length: 201 }, (_, index) => node({
      nodeId: `n${index}`, noteId: `note-${index}`, position: index, titleOverride: `Eintrag ${index}`,
    }));
    const store = fakeStore(workWithNodes(nodes));
    const { binder } = mountBinder({ store });
    binder.selectNode("n150");

    for (let step = 0; step < 147; step += 1) {
      press("ArrowUp", { altKey: true });
      await settle();
    }
    const rootOrder = () => store.work.nodes
      .filter((entry) => entry.parentNodeId == null)
      .sort((left, right) => left.position - right.position)
      .map((entry) => entry.nodeId);
    expect(rootOrder().slice(0, 5)).toEqual(["n0", "n1", "n2", "n150", "n3"]);
    expect(store.mutate).toHaveBeenCalledTimes(147);
    expect(focused()).toBe("n150");

    const tab = press("ArrowRight", { altKey: true });
    await settle();

    expect(tab.defaultPrevented).toBe(true);
    expect(store.mutate).toHaveBeenCalledTimes(148);
    expect(store.work.nodes.find((entry) => entry.nodeId === "n150")).toMatchObject({ parentNodeId: "n2", position: 0 });
    expect(rootOrder()).toHaveLength(200);
    expect(rootOrder().slice(0, 4)).toEqual(["n0", "n1", "n2", "n3"]);
    expect(focused()).toBe("n150");
    expect(rowOf("n150").getAttribute("aria-level")).toBe("2");
  }, 30000);

  it("moves selection and focus through visible rows only, and never opens a note by arrowing", () => {
    const onOpenNote = vi.fn();
    const { binder } = mountBinder({ store: fakeStore(tree()), onOpenNote });
    binder.selectNode("intro");
    onOpenNote.mockClear();
    rowOf("part").querySelector('[data-action="toggle-node"]').click();

    press("ArrowDown");
    expect(focused()).toBe("part");
    expect(rowOf("part").getAttribute("aria-selected")).toBe("true");
    press("ArrowDown");
    expect(focused()).toBe("last");
    press("ArrowDown");
    expect(focused()).toBe("last");
    press("ArrowUp");
    expect(focused()).toBe("part");
    press("Home");
    expect(focused()).toBe("intro");
    press("End");
    expect(focused()).toBe("last");
    expect(onOpenNote).not.toHaveBeenCalled();
  });

  it("expands with ArrowRight, then enters the container; collapses with ArrowLeft, then climbs to the parent", () => {
    const { binder } = mountBinder({ store: fakeStore(tree()) });
    binder.selectNode("part");
    press("ArrowLeft");
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("false");
    expect(rowIds()).toEqual(["intro", "part", "last"]);
    expect(focused()).toBe("part");

    press("ArrowRight");
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("true");
    expect(focused()).toBe("part");
    press("ArrowRight");
    expect(focused()).toBe("part-1");
    press("ArrowRight");
    expect(focused()).toBe("part-1");
    press("ArrowLeft");
    expect(focused()).toBe("part");
    press("ArrowLeft");
    press("ArrowLeft");
    expect(rowOf("part").getAttribute("aria-expanded")).toBe("false");
    expect(focused()).toBe("part");
  });

  it("opens the note on Enter, as a click does", () => {
    const onOpenNote = vi.fn();
    const onSelectNode = vi.fn();
    const { binder } = mountBinder({ store: fakeStore(tree()), onOpenNote, onSelectNode });
    binder.selectNode("part");
    press("ArrowDown");
    expect(onOpenNote).not.toHaveBeenCalled();

    press("Enter");

    expect(onOpenNote).toHaveBeenCalledOnce();
    expect(onOpenNote).toHaveBeenCalledWith("note-1");
    expect(onSelectNode).toHaveBeenLastCalledWith("part-1", expect.objectContaining({ nodeId: "part-1" }));
  });

  it("moves among siblings with Alt+ArrowUp and Alt+ArrowDown, keeping focus on the row", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("last");

    const up = press("ArrowUp", { altKey: true });
    await settle();
    expect(up.defaultPrevented).toBe(true);
    expect(store.work.nodes.find((entry) => entry.nodeId === "last").position).toBe(1);
    expect(rowIds()).toEqual(["intro", "last", "part", "part-1", "part-2"]);
    expect(focused()).toBe("last");

    press("ArrowDown", { altKey: true });
    await settle();
    expect(rowIds()).toEqual(["intro", "part", "part-1", "part-2", "last"]);
    expect(focused()).toBe("last");
    expect(store.mutate).toHaveBeenCalledTimes(2);
  });

  it("still indents and outdents with Alt+ArrowRight and Alt+ArrowLeft", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("last");

    press("ArrowRight", { altKey: true });
    await settle();
    expect(store.work.nodes.find((entry) => entry.nodeId === "last")).toMatchObject({ parentNodeId: "part", position: 2 });
    press("ArrowLeft", { altKey: true });
    await settle();
    expect(store.work.nodes.find((entry) => entry.nodeId === "last").parentNodeId).toBeNull();
    expect(focused()).toBe("last");
  });

  it("leaves Tab to the browser, so tabbing through never changes the Work", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("last");

    const forward = press("Tab");
    const back = press("Tab", { shiftKey: true });
    await settle();

    expect(forward.defaultPrevented).toBe(false);
    expect(back.defaultPrevented).toBe(false);
    expect(store.mutate).not.toHaveBeenCalled();
  });

  it("ignores a second move until the first is saved", async () => {
    const store = fakeStore(tree());
    let release;
    const original = store.mutate.getMockImplementation();
    store.mutate.mockImplementationOnce(async (mutator) => { await new Promise((resolve) => { release = resolve; }); return original(mutator); });
    const { binder } = mountBinder({ store });
    binder.selectNode("last");

    press("ArrowUp", { altKey: true });
    press("ArrowUp", { altKey: true });
    release();
    await settle();

    expect(store.mutate).toHaveBeenCalledTimes(1);
  });

  it("keeps the moved node visible when it lands inside a collapsed container", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    rowOf("part").querySelector('[data-action="toggle-node"]').click();
    binder.selectNode("last");

    press("ArrowRight", { altKey: true });
    await settle();

    expect(rowOf("part").getAttribute("aria-expanded")).toBe("true");
    expect(rowIds()).toContain("last");
    expect(focused()).toBe("last");
  });

  it("removes a node on Delete and on Backspace through the store's remove path, and ignores a held key", async () => {
    globalThis.fetch = vi.fn();
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("last");

    const del = press("Delete");
    await vi.waitFor(() => expect(store.removeNode).toHaveBeenCalledWith("last"));
    expect(del.defaultPrevented).toBe(true);
    expect(focused()).toBe("part-2");

    press("Backspace", { repeat: true });
    await settle();
    expect(store.removeNode).toHaveBeenCalledTimes(1);

    press("Backspace");
    await vi.waitFor(() => expect(store.removeNode).toHaveBeenLastCalledWith("part-2"));
    expect(store.removeNode).toHaveBeenCalledTimes(2);
    expect(focused()).toBe("part-1");
    expect(globalThis.fetch).not.toHaveBeenCalled();
    expect(store.mutate).not.toHaveBeenCalled();
  });

  it("leaves modified keys and keys pressed on a button to the browser", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("part-1");

    const meta = press("Backspace", { metaKey: true });
    const ctrl = press("ArrowUp", { ctrlKey: true });
    const shift = press("ArrowDown", { shiftKey: true });
    rowOf("part-1").querySelector('[data-action="remove-node"]').dispatchEvent(
      new KeyboardEvent("keydown", { key: "Delete", bubbles: true, cancelable: true }),
    );
    await settle();

    expect([meta, ctrl, shift].map((event) => event.defaultPrevented)).toEqual([false, false, false]);
    expect(store.removeNode).not.toHaveBeenCalled();
    expect(focused()).toBe("part-1");
  });

  it("puts focus back on the same row after the store re-renders the list", () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("part-2");
    press("ArrowUp");
    expect(focused()).toBe("part-1");

    store.work.title = "Umbenannt";
    store.emit();

    expect(focused()).toBe("part-1");
    expect(document.querySelector(".work-binder-title").textContent).toBe("Umbenannt");
  });
});

describe("WorkBinder section picker", () => {
  const tree = () => workWithNodes([
    node({ nodeId: "top", noteId: null, position: 0, titleOverride: "Oben" }),
    node({ nodeId: "sub", noteId: null, parentNodeId: "top", position: 0, titleOverride: "Unter" }),
    node({ nodeId: "deep", parentNodeId: "sub", position: 0, titleOverride: "Tief" }),
    node({ nodeId: "leaf", parentNodeId: "top", position: 1, titleOverride: "Blatt" }),
    node({ nodeId: "other", noteId: null, position: 1, titleOverride: "Anderes" }),
    node({ nodeId: "chapter", position: 2, titleOverride: "Kapitel" }),
    node({ nodeId: "scene", parentNodeId: "chapter", position: 0, titleOverride: "Szene" }),
    node({ nodeId: "plain", position: 3, titleOverride: "Einzeln" }),
  ]);
  const labels = () => [...document.querySelectorAll(".sheet-item-label")].map((label) => label.textContent);
  const openPicker = (binder, nodeId) => {
    binder.selectNode(nodeId);
    rowOf(nodeId).querySelector('[data-action="move-node"]').click();
  };

  it("lists the top level and every container except the current parent and the node's own branch", async () => {
    const { binder } = mountBinder({ store: fakeStore(tree()) });

    openPicker(binder, "leaf");
    await vi.waitFor(() => expect(document.querySelector(".sheet")).toBeTruthy());
    expect(document.querySelector(".sheet").getAttribute("aria-label")).toBe("In Abschnitt verschieben");
    expect(labels()).toEqual(["Oberste Ebene", "Unter", "Anderes", "Kapitel"]);
    closeAllSheets();

    openPicker(binder, "sub");
    await vi.waitFor(() => expect(document.querySelector(".sheet")).toBeTruthy());
    expect(labels()).toEqual(["Oberste Ebene", "Anderes", "Kapitel"]);
  });

  it("makes the node the last child of the chosen section in one mutation and keeps it in view", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });
    binder.selectNode("chapter");
    rowOf("chapter").querySelector('[data-action="toggle-node"]').click();
    expect(rowIds()).not.toContain("scene");

    openPicker(binder, "leaf");
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="chapter"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="chapter"]').click();
    await vi.waitFor(() => expect(store.mutate).toHaveBeenCalledTimes(1));
    await settle();

    expect(store.work.nodes.find((entry) => entry.nodeId === "leaf")).toMatchObject({ parentNodeId: "chapter", position: 1 });
    expect(rowOf("chapter").getAttribute("aria-expanded")).toBe("true");
    expect(rowIds().indexOf("leaf")).toBe(rowIds().indexOf("scene") + 1);
    expect(document.activeElement.dataset.nodeId).toBe("leaf");
    expect(document.querySelector(".sheet")).toBeNull();
  });

  it("makes the node the last root when Oberste Ebene is chosen", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });

    openPicker(binder, "deep");
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="top-level"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="top-level"]').click();
    await vi.waitFor(() => expect(store.mutate).toHaveBeenCalledTimes(1));
    await settle();

    expect(store.work.nodes.find((entry) => entry.nodeId === "deep")).toMatchObject({ parentNodeId: null, position: 4 });
    expect(rowOf("deep").getAttribute("aria-level")).toBe("1");
  });

  it("changes nothing when the sheet is dismissed", async () => {
    const store = fakeStore(tree());
    const { binder } = mountBinder({ store });

    openPicker(binder, "leaf");
    await vi.waitFor(() => expect(document.querySelector(".sheet")).toBeTruthy());
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    await settle();

    expect(store.mutate).not.toHaveBeenCalled();
    expect(document.querySelector(".sheet")).toBeNull();
  });
});

describe("moveWorkNode", () => {
  it("indents after existing children and outdents immediately after the parent", () => {
    const draft = workWithNodes([
      node({ nodeId: "a", noteId: null, position: 0 }),
      node({ nodeId: "a-child", parentNodeId: "a", position: 0 }),
      node({ nodeId: "b", noteId: null, position: 1 }),
    ]);

    expect(moveWorkNode(draft, "b", "indent")).toBe(true);
    expect(draft.nodes.find(({ nodeId }) => nodeId === "b")).toMatchObject({ parentNodeId: "a", position: 1 });
    expect(moveWorkNode(draft, "a-child", "outdent")).toBe(true);
    expect(draft.nodes.find(({ nodeId }) => nodeId === "a-child")).toMatchObject({ parentNodeId: null, position: 1 });
  });

  it("moves across parents without cycles and refuses a drop into its own branch", () => {
    const draft = workWithNodes([
      node({ nodeId: "a", noteId: null, position: 0 }),
      node({ nodeId: "a-child", parentNodeId: "a", position: 0 }),
      node({ nodeId: "b", noteId: null, position: 1 }),
      node({ nodeId: "b-child", parentNodeId: "b", position: 0 }),
    ]);

    expect(moveWorkNode(draft, "a-child", "before", "b-child")).toBe(true);
    expect(draft.nodes.find(({ nodeId }) => nodeId === "a-child")).toMatchObject({ parentNodeId: "b", position: 0 });
    expect(draft.nodes.find(({ nodeId }) => nodeId === "b-child")).toMatchObject({ parentNodeId: "b", position: 1 });
    const beforeCycleAttempt = structuredClone(draft);
    expect(moveWorkNode(draft, "b", "before", "a-child")).toBe(false);
    expect(draft).toEqual(beforeCycleAttempt);
  });
});

describe("moveWorkNode into", () => {
  const tree = () => workWithNodes([
    node({ nodeId: "a", noteId: null, position: 0 }),
    node({ nodeId: "a-child", parentNodeId: "a", position: 0 }),
    node({ nodeId: "b", noteId: null, position: 1 }),
    node({ nodeId: "b-child", parentNodeId: "b", position: 0 }),
    node({ nodeId: "c", position: 2 }),
  ]);
  const find = (draft, nodeId) => draft.nodes.find((entry) => entry.nodeId === nodeId);

  it("makes the node the last child of the target", () => {
    const draft = tree();

    expect(moveWorkNode(draft, "c", "into", "b")).toBe(true);

    expect(find(draft, "c")).toMatchObject({ parentNodeId: "b", position: 1 });
    expect(find(draft, "b-child")).toMatchObject({ parentNodeId: "b", position: 0 });
  });

  it("makes the node the last root when the target is null, closing the gap it leaves", () => {
    const draft = tree();

    expect(moveWorkNode(draft, "a-child", "into", null)).toBe(true);
    expect(find(draft, "a-child")).toMatchObject({ parentNodeId: null, position: 3 });

    expect(moveWorkNode(draft, "a", "into", null)).toBe(true);
    expect(["b", "c", "a-child", "a"].map((id) => find(draft, id).position)).toEqual([0, 1, 2, 3]);
  });

  it("refuses to move a node into itself, into its own descendant or into a missing node", () => {
    const draft = tree();
    const before = structuredClone(draft);

    expect(moveWorkNode(draft, "a", "into", "a")).toBe(false);
    expect(moveWorkNode(draft, "a", "into", "a-child")).toBe(false);
    expect(moveWorkNode(draft, "a", "into", "nowhere")).toBe(false);
    expect(draft).toEqual(before);
  });

  it("reports a node that already is the last child of the target as no move", () => {
    const draft = tree();

    expect(moveWorkNode(draft, "b-child", "into", "b")).toBe(false);
    expect(moveWorkNode(draft, "c", "into", null)).toBe(false);
  });
});

describe("commonTitleSuffix", () => {
  it("returns the segment that ends a majority of the sibling titles", () => {
    expect(commonTitleSuffix(["Bahnhof - Google Maps", "Markt - Google Maps", "Brücke - Google Maps", "Notiz"]))
      .toBe(" - Google Maps");
  });

  it("returns nothing for a minority, and exactly half is not a majority", () => {
    expect(commonTitleSuffix(["A - Maps", "B - Maps", "C", "D", "E"])).toBe("");
    expect(commonTitleSuffix(["A - Maps", "B - Maps", "C", "D"])).toBe("");
  });

  it("returns nothing for fewer than three siblings", () => {
    expect(commonTitleSuffix(["A - Maps", "B - Maps"])).toBe("");
    expect(commonTitleSuffix([])).toBe("");
  });

  it.each([[" - "], [" – "], [" — "], [" | "]])("recognises the separator %j", (separator) => {
    expect(commonTitleSuffix([`A${separator}Site`, `B${separator}Site`, `C${separator}Site`])).toBe(`${separator}Site`);
  });

  it("takes the last segment of a title that has several", () => {
    expect(commonTitleSuffix(["A - B - Maps", "C - Maps", "D | Maps"])).toBe(" - Maps");
  });

  it("does not treat a hyphen without surrounding spaces as a separator", () => {
    expect(commonTitleSuffix(["Anna-Beispiel-Straße", "Muster-Straße", "Otto-Muster-Straße"])).toBe("");
  });

  it("does not count a title that would be left empty", () => {
    expect(commonTitleSuffix([" - Maps", " - Maps", "A - Maps", "B"])).toBe("");
    expect(commonTitleSuffix([" - Maps", "A - Maps", "B - Maps", "C - Maps"])).toBe(" - Maps");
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
    const canvas = { showNote: vi.fn() };
    app._setView = vi.fn(async () => canvas);
    app._live = new Map([["canvas", canvas]]);
    app._apiBase = () => "";
    app.editor = { focus: vi.fn() };
    app.root = document.querySelector(".app-container");
    app.contextPanel = {
      hide: vi.fn(() => { document.querySelector(".context-panel").hidden = true; }),
      show: vi.fn(() => { document.querySelector(".context-panel").hidden = false; }),
      expand: vi.fn(),
      setInstrumentNavigation: vi.fn(),
    };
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
    expect(document.querySelector(".work-inspector:not([hidden]) [data-view=work-overview]")).toBeTruthy();
    expect(document.querySelector(".context-panel").hidden).toBe(true);
    document.querySelector('[data-node-id="node-1"] [data-action="select-node"]').click();
    expect(app.loadNote).toHaveBeenCalledWith("note-1", { fromWork: true });
    expect(document.querySelector(".work-inspector:not([hidden]) [data-view=work-node]")).toBeTruthy();
    expect(document.querySelector(".context-panel").hidden).toBe(true);
    expect(app.contextPanel.setInstrumentNavigation).toHaveBeenLastCalledWith({
      visible: true,
      active: "work-node",
      workMode: "work-node",
    });
    document.querySelector('[data-node-id="node-1"] [data-action="show-on-canvas"]').click();
    await vi.waitFor(() => expect(canvas.showNote).toHaveBeenCalledWith("note-1"));

    const binder = document.querySelector(".work-binder");
    expect(binder.hidden, "the Binder stays open off the phone").toBe(false);
    const phone = vi.spyOn(viewport, "isPhone").mockReturnValue(true);
    document.querySelector('[data-node-id="node-1"] [data-action="select-node"]').click();
    phone.mockRestore();
    expect(binder.hidden, "on a phone, picking a Note returns to writing").toBe(true);
  });

  it("keeps the Inspector/Kontext switcher visible in work-overview mode, before any node is selected", async () => {
    const FocusWriterApp = (await import("../main-focus.js")).default;
    const app = Object.create(FocusWriterApp.prototype);
    app.loadNote = vi.fn();
    app._setView = vi.fn(async () => {});
    app._live = new Map();
    app._apiBase = () => "";
    app.editor = { focus: vi.fn() };
    app.root = document.querySelector(".app-container");
    app.contextPanel = {
      hide: vi.fn(() => { document.querySelector(".context-panel").hidden = true; }),
      show: vi.fn(() => { document.querySelector(".context-panel").hidden = false; }),
      expand: vi.fn(),
      setInstrumentNavigation: vi.fn(),
    };
    const response = (body) => ({ ok: true, status: 200, json: async () => body });
    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([{
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
      }]))
      .mockResolvedValueOnce(response({
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
        nodes: [],
      }));

    const opening = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-1"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-1"]').click();
    await opening;

    // No node is selected yet (work-overview mode, _activeWorkNode is null),
    // but the switcher must stay reachable so the user has a way back to
    // Kontext — visibility tracks "a Work is open", not "a node is bound".
    expect(app.contextPanel.setInstrumentNavigation).toHaveBeenCalledWith({
      visible: true,
      active: "work-overview",
      workMode: "work-overview",
    });
  });

  it("switches to a different Work by tearing down the old Binder/Inspector/Store first", async () => {
    const FocusWriterApp = (await import("../main-focus.js")).default;
    const app = Object.create(FocusWriterApp.prototype);
    app.loadNote = vi.fn();
    app._setView = vi.fn(async () => {});
    app._live = new Map();
    app._apiBase = () => "";
    app.editor = { focus: vi.fn() };
    app.root = document.querySelector(".app-container");
    app.contextPanel = {
      hide: vi.fn(() => { document.querySelector(".context-panel").hidden = true; }),
      show: vi.fn(() => { document.querySelector(".context-panel").hidden = false; }),
      expand: vi.fn(),
      setInstrumentNavigation: vi.fn(),
    };
    const response = (body) => ({ ok: true, status: 200, json: async () => body });

    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([{
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
      }]))
      .mockResolvedValueOnce(response({
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
        nodes: [],
      }));
    const firstOpen = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-1"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-1"]').click();
    await firstOpen;

    const firstBinder = app._workBinder;
    const firstStore = app._workStore;
    expect(document.querySelector("#ws-editor > .work-binder")).toBeTruthy();

    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([
        { work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active" },
        { work_id: "work-2", revision_id: "revision-2", title: "Novel", work_type: "book", status: "active" },
      ]))
      .mockResolvedValueOnce(response({
        work_id: "work-2", revision_id: "revision-2", title: "Novel", work_type: "book", status: "active",
        nodes: [],
      }));
    const secondOpen = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-2"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-2"]').click();
    await secondOpen;

    // A fresh Binder/Store were built for the newly chosen Work — not a
    // re-show of the first one — and the old Binder's DOM was torn down
    // rather than left behind.
    expect(app._workBinder).not.toBe(firstBinder);
    expect(app._workStore).not.toBe(firstStore);
    expect(app._workStore.work.workId).toBe("work-2");
    expect(document.querySelectorAll("#ws-editor > .work-binder").length).toBe(1);
    expect(document.querySelector("#ws-editor > .work-binder .work-binder-title").textContent).toBe("Novel");
  });

  it("keeps the current Work open when loading the replacement fails", async () => {
    const FocusWriterApp = (await import("../main-focus.js")).default;
    const app = Object.create(FocusWriterApp.prototype);
    app.loadNote = vi.fn();
    app._setView = vi.fn(async () => {});
    app._live = new Map();
    app._apiBase = () => "";
    app.editor = { focus: vi.fn() };
    app.root = document.querySelector(".app-container");
    app.contextPanel = {
      hide: vi.fn(() => { document.querySelector(".context-panel").hidden = true; }),
      show: vi.fn(() => { document.querySelector(".context-panel").hidden = false; }),
      expand: vi.fn(),
      setInstrumentNavigation: vi.fn(),
    };
    const response = (body) => ({ ok: true, status: 200, json: async () => body });
    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([{
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active",
      }]))
      .mockResolvedValueOnce(response({
        work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active", nodes: [],
      }));
    const firstOpen = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-1"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-1"]').click();
    await firstOpen;
    const firstBinder = app._workBinder;
    const firstStore = app._workStore;

    globalThis.fetch = vi.fn()
      .mockResolvedValueOnce(response([
        { work_id: "work-1", revision_id: "revision-1", title: "Essay", work_type: "essay", status: "active" },
        { work_id: "work-2", revision_id: "revision-2", title: "Novel", work_type: "book", status: "active" },
      ]))
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        statusText: "Unavailable",
        json: async () => ({ detail: "offline" }),
      });
    const failedSwitch = app.openWorkBinder();
    await vi.waitFor(() => expect(document.querySelector('[data-sheet-item="work-2"]')).toBeTruthy());
    document.querySelector('[data-sheet-item="work-2"]').click();
    await failedSwitch;

    expect(app._workBinder).toBe(firstBinder);
    expect(app._workStore).toBe(firstStore);
    expect(document.querySelector("#ws-editor > .work-binder .work-binder-title").textContent).toBe("Essay");
  });
});
