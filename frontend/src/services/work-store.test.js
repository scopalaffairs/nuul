import { describe, expect, it, vi } from "vitest";

import { WorkConflictError } from "./work-client.js";
import { WorkStore } from "./work-store.js";

const WORK_ID = "30000000-0000-4000-8000-000000000001";
const REVISION_1 = "40000000-0000-4000-8000-000000000001";
const REVISION_2 = "40000000-0000-4000-8000-000000000002";
const REVISION_3 = "40000000-0000-4000-8000-000000000003";

function work(overrides = {}) {
  return {
    workId: WORK_ID,
    revisionId: REVISION_1,
    title: "Essay",
    workType: "essay",
    status: "active",
    nodes: [],
    ...overrides,
  };
}

function client(overrides = {}) {
  return {
    createWork: vi.fn(async (_apiBase, document) => work(document)),
    loadWork: vi.fn(async () => work()),
    replaceWork: vi.fn(async (_apiBase, document) => ({
      changed: true,
      work: { ...document, revisionId: REVISION_2 },
    })),
    ...overrides,
  };
}

function deferred() {
  let resolve;
  const promise = new Promise((resolvePromise) => { resolve = resolvePromise; });
  return { promise, resolve };
}

describe("WorkStore", () => {
  it("opens and creates Works through the configured boundary", async () => {
    const api = client();
    const store = new WorkStore({ apiBase: "/backend", client: api });
    const events = [];
    store.subscribe((event) => events.push(event));

    const opened = await store.open(WORK_ID);
    const created = await store.create({ title: "New", workType: "research", status: "active", nodes: [] });

    expect(api.loadWork).toHaveBeenCalledWith("/backend", WORK_ID);
    expect(api.createWork).toHaveBeenCalledWith("/backend", {
      title: "New", workType: "research", status: "active", nodes: [],
    });
    expect(opened.title).toBe("Essay");
    expect(created.title).toBe("New");
    expect(store.work).toBe(created);
    expect(events.map(({ type }) => type)).toEqual(["work-opened", "work-created"]);
  });

  it("does not mutate subscriber-visible Work objects in place", async () => {
    const store = new WorkStore({ client: client() });
    const seen = [];
    store.subscribe((event) => seen.push(event.work));
    await store.open(WORK_ID);
    const opened = seen[0];

    await store.mutate((draft) => { draft.title = "Revised"; });

    expect(opened.title).toBe("Essay");
    expect(store.work.title).toBe("Revised");
    expect(store.work).not.toBe(opened);
    expect(() => { opened.title = "tampered"; }).toThrow(TypeError);
  });

  it("serializes writes in invocation order and drafts each from the latest revision", async () => {
    let releaseFirst;
    const firstResponse = new Promise((resolve) => { releaseFirst = resolve; });
    const replaceWork = vi.fn()
      .mockImplementationOnce(() => firstResponse)
      .mockImplementationOnce(async (_apiBase, document) => ({
        changed: true,
        work: { ...document, revisionId: REVISION_3 },
      }));
    const store = new WorkStore({ client: client({ replaceWork }) });
    await store.open(WORK_ID);

    const first = store.mutate((draft) => { draft.title = "First"; });
    const second = store.mutate((draft) => { draft.status = "complete"; });
    await vi.waitFor(() => expect(replaceWork).toHaveBeenCalledTimes(1));
    releaseFirst({
      changed: true,
      work: { ...replaceWork.mock.calls[0][1], revisionId: REVISION_2 },
    });
    await Promise.all([first, second]);

    expect(replaceWork).toHaveBeenCalledTimes(2);
    expect(replaceWork.mock.calls[0][1]).toMatchObject({ revisionId: REVISION_1, title: "First" });
    expect(replaceWork.mock.calls[1][1]).toMatchObject({
      revisionId: REVISION_2,
      title: "First",
      status: "complete",
    });
    expect(store.work.revisionId).toBe(REVISION_3);
  });

  it("does not notify a structural change for an API no-op", async () => {
    const replaceWork = vi.fn(async (_apiBase, document) => ({ changed: false, work: document }));
    const store = new WorkStore({ client: client({ replaceWork }) });
    await store.open(WORK_ID);
    const seen = [];
    store.subscribe((event) => seen.push(event.type));

    await store.mutate((draft) => draft);

    expect(seen).not.toContain("work-changed");
  });

  it("preserves conflict revision details and never retries a stale write", async () => {
    const conflict = new WorkConflictError(REVISION_2, "Work changed");
    const replaceWork = vi.fn().mockRejectedValue(conflict);
    const store = new WorkStore({ client: client({ replaceWork }) });
    await store.open(WORK_ID);

    const error = await store.mutate((draft) => { draft.title = "Stale"; }).catch((caught) => caught);

    expect(error).toBe(conflict);
    expect(error.currentRevisionId).toBe(REVISION_2);
    expect(replaceWork).toHaveBeenCalledTimes(1);
    expect(store.work).toMatchObject({ revisionId: REVISION_1, title: "Essay" });
  });

  it("continues the invocation queue after a rejected write", async () => {
    const replaceWork = vi.fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockImplementationOnce(async (_apiBase, document) => ({
        changed: true,
        work: { ...document, revisionId: REVISION_2 },
      }));
    const store = new WorkStore({ client: client({ replaceWork }) });
    await store.open(WORK_ID);

    const failed = store.mutate((draft) => { draft.title = "Lost"; });
    const recovered = store.mutate((draft) => { draft.status = "paused"; });

    await expect(failed).rejects.toThrow("offline");
    await expect(recovered).resolves.toMatchObject({ title: "Essay", status: "paused" });
    expect(replaceWork.mock.calls[1][1]).toMatchObject({
      revisionId: REVISION_1,
      title: "Essay",
      status: "paused",
    });
  });

  it("keeps a later open selected after an earlier pending mutation completes", async () => {
    const mutation = deferred();
    const workA = work({ workId: "work-a", title: "A" });
    const workB = work({ workId: "work-b", title: "B" });
    const replaceWork = vi.fn(() => mutation.promise);
    const store = new WorkStore({
      client: client({
        loadWork: vi.fn().mockResolvedValueOnce(workA).mockResolvedValueOnce(workB),
        replaceWork,
      }),
    });
    await store.open(workA.workId);

    const saveA = store.mutate((draft) => { draft.title = "A revised"; });
    await vi.waitFor(() => expect(replaceWork).toHaveBeenCalledTimes(1));
    const openB = store.open(workB.workId);
    mutation.resolve({ changed: true, work: { ...replaceWork.mock.calls[0][1], revisionId: REVISION_2 } });

    await Promise.all([saveA, openB]);

    expect(store.work).toMatchObject({ workId: "work-b", title: "B" });
  });

  it("keeps the latest concurrent open selected", async () => {
    const loadA = deferred();
    const loadB = deferred();
    const store = new WorkStore({
      client: client({
        loadWork: vi.fn().mockImplementationOnce(() => loadA.promise).mockImplementationOnce(() => loadB.promise),
      }),
    });

    const openA = store.open("work-a");
    const openB = store.open("work-b");
    loadB.resolve(work({ workId: "work-b", title: "B" }));
    loadA.resolve(work({ workId: "work-a", title: "A" }));

    await Promise.all([openA, openB]);

    expect(store.work).toMatchObject({ workId: "work-b", title: "B" });
  });

  it("rejects a mutation captured during a Work switch without writing across Works", async () => {
    const loadB = deferred();
    const replaceWork = vi.fn();
    const store = new WorkStore({
      client: client({
        loadWork: vi.fn()
          .mockResolvedValueOnce(work({ workId: "work-a", title: "A" }))
          .mockImplementationOnce(() => loadB.promise),
        replaceWork,
      }),
    });
    await store.open("work-a");

    const openB = store.open("work-b");
    const saveDuringSwitch = store.mutate((draft) => { draft.title = "wrong target"; });
    loadB.resolve(work({ workId: "work-b", title: "B" }));

    await openB;
    await expect(saveDuringSwitch).rejects.toThrow("Work changed before mutation started");
    expect(replaceWork).not.toHaveBeenCalled();
    expect(store.work).toMatchObject({ workId: "work-b", title: "B" });
  });

  it("removes a complete node branch and deterministically normalizes sibling positions", async () => {
    const replaceWork = vi.fn(async (_apiBase, document) => ({
      changed: true,
      work: { ...document, revisionId: REVISION_2 },
    }));
    const api = client({
      loadWork: vi.fn(async () => work({ nodes: [
        { nodeId: "a", parentNodeId: null, noteId: null, position: 3, kind: "section" },
        { nodeId: "a-child", parentNodeId: "a", noteId: "note-a", position: 7, kind: "section" },
        { nodeId: "b", parentNodeId: null, noteId: "note-b", position: 9, kind: "section" },
      ] })),
      replaceWork,
      deleteWork: vi.fn(),
    });
    const store = new WorkStore({ client: api });
    await store.open(WORK_ID);

    await store.removeNode("a");

    expect(replaceWork).toHaveBeenCalledTimes(1);
    expect(replaceWork.mock.calls[0][1].nodes).toEqual([
      expect.objectContaining({ nodeId: "b", parentNodeId: null, position: 0 }),
    ]);
    expect(api.deleteWork).not.toHaveBeenCalled();
  });

  it("inserts duplicate Note references with valid unique IDs and deterministic positions", async () => {
    const existing = {
      nodeId: "10000000-0000-4000-8000-000000000001",
      parentNodeId: null,
      noteId: "20000000-0000-4000-8000-000000000001",
      position: 9,
      kind: "section",
      titleOverride: null,
      synopsis: null,
      nodeStatus: "draft",
      targetWords: null,
      includeInCompile: true,
      metadata: {},
      noteMissing: false,
    };
    const newNodeId = "10000000-0000-4000-8000-000000000002";
    const replaceWork = vi.fn(async (_apiBase, document) => ({
      changed: true,
      work: { ...document, revisionId: REVISION_2 },
    }));
    const store = new WorkStore({
      client: client({ loadWork: vi.fn(async () => work({ nodes: [existing] })), replaceWork }),
      idFactory: () => newNodeId,
    });
    await store.open(WORK_ID);

    await store.insertNote(existing.noteId);

    expect(replaceWork.mock.calls[0][1].nodes).toEqual([
      { ...existing, position: 0 },
      {
        nodeId: newNodeId,
        parentNodeId: null,
        noteId: existing.noteId,
        position: 1,
        kind: "section",
        titleOverride: null,
        synopsis: null,
        nodeStatus: "draft",
        targetWords: null,
        includeInCompile: true,
        metadata: {},
        noteMissing: false,
      },
    ]);
  });

  it("stores a given note title and treats a blank one as none", async () => {
    const replaceWork = vi.fn(async (_apiBase, document) => ({
      changed: true,
      work: { ...document, revisionId: REVISION_2 },
    }));
    const store = new WorkStore({
      client: client({ loadWork: vi.fn(async () => work({ nodes: [] })), replaceWork }),
      idFactory: () => "10000000-0000-4000-8000-000000000003",
    });
    await store.open(WORK_ID);

    await store.insertNote("note-a", { title: "\n# Erster Titel \nText" });
    await store.insertNote("note-b", { title: "   " });

    expect(store.work.nodes.map((node) => node.titleOverride)).toEqual(["Erster Titel", null]);
  });

  it("inserts a structural container without inventing a Note", async () => {
    const newNodeId = "10000000-0000-4000-8000-000000000003";
    const replaceWork = vi.fn(async (_apiBase, document) => ({
      changed: true,
      work: { ...document, revisionId: REVISION_2 },
    }));
    const store = new WorkStore({
      client: client({ replaceWork }),
      idFactory: () => newNodeId,
    });
    await store.open(WORK_ID);

    await store.insertContainer({ titleOverride: "Neuer Abschnitt" });

    expect(replaceWork.mock.calls[0][1].nodes).toEqual([{
      nodeId: newNodeId,
      parentNodeId: null,
      noteId: null,
      position: 0,
      kind: "section",
      titleOverride: "Neuer Abschnitt",
      synopsis: null,
      nodeStatus: "draft",
      targetWords: null,
      includeInCompile: true,
      metadata: {},
      noteMissing: false,
    }]);
  });
});
