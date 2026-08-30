import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { WorkStore } from "../services/work-store.js";
import { WorkInspector } from "./work-inspector.js";

function node(overrides = {}) {
  return {
    nodeId: "node-1",
    parentNodeId: null,
    noteId: "note-1",
    position: 0,
    kind: "section",
    titleOverride: "Einleitung",
    synopsis: "Ausgangslage",
    nodeStatus: "draft",
    targetWords: 900,
    includeInCompile: true,
    metadata: {},
    noteMissing: false,
    ...overrides,
  };
}

function work(nodes = [node()]) {
  return {
    workId: "work-1",
    revisionId: "revision-1",
    title: "Essay",
    workType: "essay",
    status: "active",
    nodes,
  };
}

async function realStore(initialWork = work()) {
  const replacements = [];
  const client = {
    loadWork: async () => structuredClone(initialWork),
    replaceWork: async (_apiBase, document) => {
      const persisted = structuredClone(document);
      replacements.push(persisted);
      return {
        changed: true,
        work: { ...persisted, revisionId: `revision-${replacements.length + 1}` },
      };
    },
  };
  const store = new WorkStore({ client });
  await store.open(initialWork.workId);
  return { store, replacements };
}

beforeEach(() => {
  document.body.innerHTML = '<div id="context-panel-container"></div>';
});

afterEach(() => {
  document.body.innerHTML = "";
});

describe("WorkInspector", () => {
  it("mounts once and uses hidden semantics for deterministic visibility", async () => {
    const { store } = await realStore();
    const inspector = new WorkInspector({ store });
    const container = document.getElementById("context-panel-container");

    inspector.mount(container);
    inspector.mount(container);
    expect(container.querySelectorAll(".work-inspector")).toHaveLength(1);
    expect(container.querySelector(".work-inspector").hidden).toBe(true);

    inspector.showNode("node-1");
    expect(container.querySelector(".work-inspector").hidden).toBe(false);
    inspector.hide();
    expect(container.querySelector(".work-inspector").hidden).toBe(true);
  });

  it("saves every editable node field through one real queued Work mutation", async () => {
    const { store, replacements } = await realStore();
    const inspector = new WorkInspector({ store });
    inspector.mount(document.getElementById("context-panel-container"));
    inspector.showNode("node-1");

    const setValue = (selector, value) => {
      const field = document.querySelector(selector);
      field.value = value;
      field.dispatchEvent(new Event("change", { bubbles: true }));
    };
    setValue('[name="title-override"]', "Kernthese");
    setValue('[name="synopsis"]', "Core argument");
    setValue('[name="node-status"]', "revision");
    setValue('[name="kind"]', "chapter");
    setValue('[name="target-words"]', "1250");
    const include = document.querySelector('[name="include-in-compile"]');
    include.checked = false;
    include.dispatchEvent(new Event("change", { bubbles: true }));

    document.querySelector('[data-action="save-node-metadata"]').click();
    await new Promise((resolve) => setTimeout(resolve, 0));

    const saved = store.work.nodes[0];
    expect(saved).toMatchObject({
      titleOverride: "Kernthese",
      synopsis: "Core argument",
      nodeStatus: "revision",
      kind: "chapter",
      targetWords: 1250,
      includeInCompile: false,
    });
    expect(replacements).toHaveLength(1);
    expect(replacements[0].nodes[0]).toMatchObject(saved);
  });

  it("renders an accessible Work overview and only local monochrome icons", async () => {
    const { store } = await realStore(work([
      node({ titleOverride: '<img src=x onerror="alert(1)">' }),
      node({ nodeId: "node-2", noteId: null, position: 1 }),
    ]));
    const inspector = new WorkInspector({ store });
    inspector.mount(document.getElementById("context-panel-container"));

    inspector.showWork();

    const root = document.querySelector(".work-inspector");
    expect(root.getAttribute("aria-label")).toBe("Werk-Inspektor");
    expect(root.textContent).toContain("Essay");
    expect(root.textContent).toContain("2 Einträge");
    expect(root.querySelector("img")).toBeNull();
    expect(root.querySelector("svg[aria-hidden=true]")).toBeTruthy();
  });
});
