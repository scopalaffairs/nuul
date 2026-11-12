import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { confirmAction } = vi.hoisted(() => ({ confirmAction: vi.fn() }));
vi.mock("./utils/confirm.js", () => ({ confirmAction }));
import FocusWriterApp from "./main-focus.js";
import { FocusWriter } from "./components/focus-writer.js";
import { ContextPanel } from "./components/context-panel.js";
import wsService from "./services/ws-service.js";
import toast from "./utils/toast.js";

beforeEach(() => {
  confirmAction.mockReset();
});

describe("opening a note cannot retarget a pending autosave", () => {
  it("chooses Knowledge context and clears Work binding for an unbound Note", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._activeWorkNodeId = "node-1";
    app._activeWorkNode = { nodeId: "node-1", noteId: "note-1" };
    app.setRightInstrument = vi.fn();
    app.editor = { flushAutosave: vi.fn(), setNavigationState: vi.fn() };
    app._history = {
      navigate: vi.fn(),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn();

    await app.loadNote("unbound-note");

    expect(app._activeWorkNodeId).toBeNull();
    expect(app._activeWorkNode).toBeNull();
    expect(app.setRightInstrument).toHaveBeenCalledWith("context");
  });

  it("cancels an unsaved Work insertion when another Note is opened", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._pendingWorkNoteStore = { work: { workId: "work-1" } };
    app._clearWorkInstrument = vi.fn();
    app.editor = { flushAutosave: vi.fn(), setNavigationState: vi.fn() };
    app._history = {
      navigate: vi.fn(),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn();

    await app.loadNote("different-note");

    expect(app._pendingWorkNoteStore).toBeNull();
  });

  it("keeps exactly one right-hand instrument visible while switching modes", () => {
    document.body.innerHTML = `
      <div class="app-container">
        <div id="context-panel-container">
          <section class="context-panel"></section>
          <section class="work-inspector" hidden></section>
        </div>
      </div>`;
    const app = Object.create(FocusWriterApp.prototype);
    app.root = document.querySelector(".app-container");
    app._activeWorkNodeId = "node-1";
    app._activeWorkNode = { nodeId: "node-1", noteId: "note-1" };
    app.contextPanel = {
      show: () => { document.querySelector(".context-panel").hidden = false; },
      hide: () => { document.querySelector(".context-panel").hidden = true; },
      expand: vi.fn(),
      setInstrumentNavigation: vi.fn(),
    };
    app._workInspector = {
      showNode: vi.fn(() => { document.querySelector(".work-inspector").hidden = false; }),
      showWork: vi.fn(() => { document.querySelector(".work-inspector").hidden = false; }),
      hide: vi.fn(() => { document.querySelector(".work-inspector").hidden = true; }),
    };

    app.setRightInstrument("work-node");
    expect(document.querySelectorAll("#context-panel-container > :not([hidden])")).toHaveLength(1);
    expect(document.querySelector(".work-inspector").hidden).toBe(false);

    app.setRightInstrument("context");
    expect(document.querySelectorAll("#context-panel-container > :not([hidden])")).toHaveLength(1);
    expect(document.querySelector(".context-panel").hidden).toBe(false);
  });

  it("returns from Kontext to the Work overview when no Work node is selected", () => {
    document.body.innerHTML = `
      <div class="app-container">
        <div id="context-panel-container"></div>
      </div>`;
    const app = Object.create(FocusWriterApp.prototype);
    app.root = document.querySelector(".app-container");
    app._activeWorkNodeId = null;
    app._activeWorkNode = null;
    app._workInspector = {
      showNode: vi.fn(),
      showWork: vi.fn(),
      hide: vi.fn(),
    };
    app.contextPanel = new ContextPanel({
      onInstrumentChange: (mode) => app.setRightInstrument(mode),
    });

    app.setRightInstrument("work-overview");
    document.querySelector('[data-instrument="context"]').click();
    document.querySelector('[data-instrument^="work-"]').click();

    expect(app._rightInstrument).toBe("work-overview");
    expect(app._workInspector.showWork).toHaveBeenCalledTimes(2);
  });

  it("flushes the current editor before changing navigation or note identity", async () => {
    const order = [];
    const app = Object.create(FocusWriterApp.prototype);
    app.editor = {
      flushAutosave: vi.fn(async () => order.push("flush-current")),
      setNavigationState: vi.fn(),
    };
    app._history = {
      navigate: (id) => order.push(`navigate:${id}`),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn(async (id) => order.push(`open:${id}`));

    await app.loadNote("next-note");

    expect(order).toEqual([
      "flush-current",
      "navigate:next-note",
      "open:next-note",
    ]);
  });

  it("flushes before traversing back history", async () => {
    const order = [];
    const app = Object.create(FocusWriterApp.prototype);
    app.editor = {
      flushAutosave: vi.fn(async () => order.push("flush-current")),
      setNavigationState: vi.fn(),
    };
    app._history = {
      canGoBack: () => true,
      canGoForward: () => false,
      goBack: () => {
        order.push("history-back");
        return "previous-note";
      },
    };
    app._applyNote = vi.fn(async (id) => order.push(`open:${id}`));

    await app._goBack();

    expect(order).toEqual([
      "flush-current",
      "history-back",
      "open:previous-note",
    ]);
  });

  it("clears the Work Inspector selection before opening an unbound history Note", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._activeWorkNodeId = "work-node";
    app._activeWorkNode = { nodeId: "work-node", noteId: "work-note" };
    app._pendingWorkNoteStore = { work: { workId: "work-1" } };
    app.setRightInstrument = vi.fn();
    app.editor = { flushAutosave: vi.fn(), setNavigationState: vi.fn() };
    app._history = {
      canGoBack: () => true,
      canGoForward: () => false,
      goBack: () => "unbound-history-note",
    };
    app._applyNote = vi.fn();

    await app._goBack();

    expect(app._activeWorkNodeId).toBeNull();
    expect(app._activeWorkNode).toBeNull();
    expect(app._pendingWorkNoteStore).toBeNull();
    expect(app.setRightInstrument).toHaveBeenCalledWith("context");
    expect(app._applyNote).toHaveBeenCalledWith("unbound-history-note");
  });

  it("clears the Work Inspector selection before advancing to an unbound history Note", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._activeWorkNodeId = "work-node";
    app._activeWorkNode = { nodeId: "work-node", noteId: "work-note" };
    app.setRightInstrument = vi.fn();
    app.editor = { flushAutosave: vi.fn(), setNavigationState: vi.fn() };
    app._history = {
      canGoBack: () => false,
      canGoForward: () => true,
      goForward: () => "unbound-history-note",
    };
    app._applyNote = vi.fn();

    await app._goForward();

    expect(app._activeWorkNodeId).toBeNull();
    expect(app._activeWorkNode).toBeNull();
    expect(app.setRightInstrument).toHaveBeenCalledWith("context");
    expect(app._applyNote).toHaveBeenCalledWith("unbound-history-note");
  });

  it("ignores a second back tap while the first note transition is in flight", async () => {
    let release;
    const pending = new Promise((resolve) => { release = resolve; });
    const app = Object.create(FocusWriterApp.prototype);
    app.editor = {
      flushAutosave: vi.fn(() => pending),
      setNavigationState: vi.fn(),
    };
    app._history = {
      canGoBack: () => true,
      canGoForward: () => false,
      goBack: vi.fn(() => "previous-note"),
    };
    app._applyNote = vi.fn(async () => {});

    const first = app._goBack();
    const second = app._goBack();
    release();
    await Promise.all([first, second]);

    expect(app._history.goBack).toHaveBeenCalledTimes(1);
    expect(app._applyNote).toHaveBeenCalledTimes(1);
  });

  it("flushes before starting a new note", async () => {
    const order = [];
    const app = Object.create(FocusWriterApp.prototype);
    app.editor = {
      flushAutosave: vi.fn(async () => order.push("flush-current")),
      focus: vi.fn(async () => order.push("focus")),
      setNavigationState: vi.fn(),
    };
    app._history = {
      navigate: (id) => order.push(`navigate:${id}`),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn(async (id) => order.push(`open:${id}`));

    await app.newNote();

    expect(order).toEqual([
      "flush-current",
      "navigate:null",
      "open:null",
      "focus",
    ]);
  });

  it("does not attach a global new Note merely because a Work is open", async () => {
    const store = { work: { workId: "work-1" }, insertNote: vi.fn() };
    const app = Object.create(FocusWriterApp.prototype);
    app._workStore = store;
    app.editor = {
      flushAutosave: vi.fn(),
      focus: vi.fn(),
      setNavigationState: vi.fn(),
    };
    app._history = {
      navigate: vi.fn(),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn();

    await app.newNote();

    expect(app._pendingWorkNoteStore).toBeNull();
  });

  it("remembers the open Work when its Binder starts a new Note", async () => {
    const store = { work: { workId: "work-1" }, insertNote: vi.fn() };
    const app = Object.create(FocusWriterApp.prototype);
    app._workStore = store;
    app.editor = {
      flushAutosave: vi.fn(),
      focus: vi.fn(),
      setNavigationState: vi.fn(),
    };
    app._history = {
      navigate: vi.fn(),
      canGoBack: () => false,
      canGoForward: () => false,
    };
    app._applyNote = vi.fn();

    await app.newNote({ attachToOpenWork: true });

    expect(app._pendingWorkNoteStore).toBe(store);
  });

  it("resets app-owned note identity after starting a new session", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = "old-note";
    app.currentRevisionId = "old-revision";
    app._activeWorkNodeId = "work-node";
    app._activeWorkNode = { nodeId: "work-node", noteId: "work-note" };
    app.setRightInstrument = vi.fn();
    app.editor = {
      newSession: vi.fn(async () => true),
      setNavigationState: vi.fn(),
    };
    app._history = {
      navigate: vi.fn(),
      canGoBack: () => true,
      canGoForward: () => false,
    };
    app.contextPanel = { clear: vi.fn() };
    app.shell = { setContextBadge: vi.fn(), setNoteState: vi.fn(), setTitle: vi.fn() };
    app._signal = vi.fn();

    await app.newSession();

    expect(app.currentEditingNoteId).toBeNull();
    expect(app.currentRevisionId).toBeNull();
    expect(app._activeWorkNodeId).toBeNull();
    expect(app._activeWorkNode).toBeNull();
    expect(app.setRightInstrument).toHaveBeenCalledWith("context");
    expect(app._history.navigate).toHaveBeenCalledWith(null);
    expect(app.shell.setNoteState).toHaveBeenCalledWith({ canDelete: false });
  });

  it("finishes loading editor content before changing the active note identity", async () => {
    const order = [];
    const app = Object.create(FocusWriterApp.prototype);
    app.editor = {
      setContent: vi.fn(async () => order.push("content-ready")),
      setBrowserSource: vi.fn(async () => {}),
      setNoteDates: vi.fn(),
    };
    app.contextPanel = {
      loadContext: vi.fn(async () => {}),
      itemCount: () => 0,
    };
    app.shell = { setContextBadge: vi.fn() };
    app._signal = vi.fn();
    app.updateEditIndicator = vi.fn(() => order.push("identity-ready"));
    app._apiBase = () => "";
    global.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ content: "next", created_at: null, updated_at: null }),
    }));

    await app._applyNote("next-note");

    expect(order).toEqual(["content-ready", "identity-ready"]);
  });
});

describe("FocusWriter.flushAutosave", () => {
  it("cancels the pending timer and persists dirty content before a note switch", async () => {
    const writer = Object.create(FocusWriter.prototype);
    writer.autosaveTimer = setTimeout(() => {}, 60_000);
    writer.isDirty = true;
    writer.save = vi.fn(async () => {});

    await writer.flushAutosave();

    expect(writer.autosaveTimer).toBeNull();
    expect(writer.save).toHaveBeenCalledOnce();
  });

  it("marks a timer-driven save as autosave", async () => {
    vi.useFakeTimers();
    const writer = Object.create(FocusWriter.prototype);
    writer.autosaveDelay = 3000;
    writer.autosaveTimer = null;
    writer.isDirty = true;
    writer.save = vi.fn(async () => {});

    writer.scheduleAutosave();
    await vi.advanceTimersByTimeAsync(3000);

    expect(writer.save).toHaveBeenCalledWith("autosave");
    vi.useRealTimers();
  });

  it("keeps edits made during an in-flight save dirty", async () => {
    let finishSave;
    const writer = Object.create(FocusWriter.prototype);
    writer.isDirty = true;
    writer.changeVersion = 1;
    writer._saveInFlight = null;
    writer._whenReady = vi.fn(async () => true);
    writer.updateSaveIndicator = vi.fn();
    writer.scheduleAutosave = vi.fn();
    writer.editor = {
      storage: { markdown: { getMarkdown: () => "first snapshot" } },
      getText: () => "first snapshot",
      getJSON: () => ({
        type: "doc",
        content: [{ type: "paragraph", content: [{ type: "text", text: "first" }] }],
      }),
    };
    writer.onSave = vi.fn(() => new Promise(resolve => { finishSave = resolve; }));

    const saving = writer.save("autosave");
    await Promise.resolve();
    writer.changeVersion = 2;
    finishSave("note-1");
    await saving;

    expect(writer.isDirty).toBe(true);
    expect(writer.scheduleAutosave).toHaveBeenCalledOnce();
  });
});

describe("revision-aware saves", () => {
  it("adds a newly saved Note to its pending Work exactly once", async () => {
    const store = { work: { workId: "work-1" }, insertNote: vi.fn(async () => {}) };
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = null;
    app.currentRevisionId = null;
    app.currentEditSessionId = "session-1";
    app._pendingWorkNoteStore = store;
    app._setSave = vi.fn();
    app._apiBase = () => "";
    app.getSessionId = () => "capture-session";
    app._signal = vi.fn();
    app.updateEditIndicator = vi.fn();
    app.editor = { setNoteDates: vi.fn() };
    app._history = { setCurrent: vi.fn() };
    app._syncNavigationState = vi.fn();
    app._syncManualLinks = vi.fn();
    app.contextPanel = { loadContext: vi.fn(), itemCount: () => 0 };
    app.shell = { setContextBadge: vi.fn() };
    global.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ message_id: "note-new", revision_id: "revision-new" }),
    }));

    const saving = app.handleSave("New content", "New content", { saveKind: "autosave" });
    await vi.waitFor(() => expect(store.insertNote).toHaveBeenCalledWith("note-new", { title: "New content" }));
    const contextReady = wsService.listeners.get("context_ready").at(-1);
    contextReady({ note_id: "note-new" });
    await saving;

    expect(store.insertNote).toHaveBeenCalledTimes(1);
    expect(app._pendingWorkNoteStore).toBeNull();
  });

  it("sends the loaded revision and preserves dates for an unchanged save", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = "note-1";
    app.currentRevisionId = "revision-1";
    app.currentEditSessionId = "session-1";
    app._noteDates = {
      createdAt: "2025-03-20T10:00:00",
      updatedAt: "2025-03-21T10:00:00",
    };
    app._setSave = vi.fn();
    app._apiBase = () => "";
    app._signal = vi.fn();
    app.updateEditIndicator = vi.fn();
    app.editor = { setNoteDates: vi.fn() };
    app._history = { setCurrent: vi.fn() };
    app._syncManualLinks = vi.fn();
    app.contextPanel = { loadContext: vi.fn(), itemCount: () => 0 };
    app.shell = { setContextBadge: vi.fn() };
    global.fetch = vi.fn(async (_url, request) => ({
      ok: true,
      json: async () => ({
        status: "unchanged",
        message_id: "note-1",
        revision_id: "revision-1",
      }),
      request,
    }));

    const result = await app.handleSave("same content", "same content", {
      saveKind: "autosave",
    });

    const request = global.fetch.mock.calls[0][1];
    expect(JSON.parse(request.body)).toEqual({
      content: "same content",
      base_revision_id: "revision-1",
      edit_session_id: "session-1",
      save_kind: "autosave",
    });
    expect(result).toBe("note-1");
    expect(app._noteDates.updatedAt).toBe("2025-03-21T10:00:00");
    expect(app._signal).not.toHaveBeenCalledWith("note-saved");
    expect(app._syncManualLinks).not.toHaveBeenCalled();
  });

  it("groups consecutive autosaves from one editing session", () => {
    const app = Object.create(FocusWriterApp.prototype);
    const revisions = [
      { id: "r4", save_kind: "checkpoint", edit_session_id: "s2" },
      { id: "r3", save_kind: "autosave", edit_session_id: "s1" },
      { id: "r2", save_kind: "autosave", edit_session_id: "s1" },
      { id: "r1", save_kind: "initial", edit_session_id: null },
    ];

    expect(app._groupRevisions(revisions)).toEqual([
      { revision: revisions[0], revisionIds: ["r4"], count: 1 },
      { revision: revisions[1], revisionIds: ["r3", "r2"], count: 2 },
      { revision: revisions[3], revisionIds: ["r1"], count: 1 },
    ]);
  });
});

describe("referenced Note deletion", () => {
  function appForDelete() {
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = "note-1";
    app._apiBase = () => "";
    app._signal = vi.fn();
    app.newNote = vi.fn();
    app._workStore = { work: { workId: "work-1", revisionId: "revision-1" } };
    return app;
  }

  it("names deduplicated Works and retries exactly once with force=true after confirmation", async () => {
    const app = appForDelete();
    const originalWork = structuredClone(app._workStore.work);
    confirmAction.mockResolvedValueOnce(true).mockResolvedValueOnce(true);
    global.fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 409,
        json: async () => ({
          detail: {
            code: "note_referenced_by_work",
            references: [
              { work_id: "work-1", work_title: "Essay", node_id: "node-1" },
              { work_id: "work-1", work_title: "Essay", node_id: "node-2" },
              { work_id: "work-2", work_title: "Research", node_id: "node-3" },
            ],
          },
        }),
      })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ deleted: "note-1" }) });

    await app.deleteCurrentNote();

    expect(confirmAction).toHaveBeenCalledTimes(2);
    expect(confirmAction.mock.calls[1][0].message).toContain("Essay");
    expect(confirmAction.mock.calls[1][0].message).toContain("Research");
    expect(confirmAction.mock.calls[1][0].message.match(/Essay/g)).toHaveLength(1);
    expect(global.fetch.mock.calls).toEqual([
      ["/api/messages/note-1", { method: "DELETE" }],
      ["/api/messages/note-1?force=true", { method: "DELETE" }],
    ]);
    expect(app._workStore.work).toEqual(originalWork);
    expect(app.newNote).toHaveBeenCalledOnce();
  });

  it("leaves both Note and Work untouched when forced deletion is cancelled", async () => {
    const app = appForDelete();
    const originalWork = structuredClone(app._workStore.work);
    confirmAction.mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 409,
      json: async () => ({
        detail: {
          code: "note_referenced_by_work",
          references: [{ work_id: "work-1", work_title: "Essay", node_id: "node-1" }],
        },
      }),
    });

    await app.deleteCurrentNote();

    expect(global.fetch).toHaveBeenCalledTimes(1);
    expect(app.currentEditingNoteId).toBe("note-1");
    expect(app._workStore.work).toEqual(originalWork);
    expect(app._signal).not.toHaveBeenCalled();
    expect(app.newNote).not.toHaveBeenCalled();
  });
});

describe("saving does not wait for the Kontext panel", () => {
  function appForUpdate() {
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = "note-1";
    app.currentRevisionId = "revision-1";
    app.currentEditSessionId = "session-1";
    app._noteDates = { createdAt: null, updatedAt: null };
    app._setSave = vi.fn();
    app._apiBase = () => "";
    app._signal = vi.fn();
    app.updateEditIndicator = vi.fn();
    app.editor = { setNoteDates: vi.fn() };
    app._history = { setCurrent: vi.fn() };
    app._syncNavigationState = vi.fn();
    app._syncManualLinks = vi.fn();
    app.contextPanel = { loadContext: vi.fn(), itemCount: () => 0 };
    app.shell = { setContextBadge: vi.fn() };
    global.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ status: "updated", message_id: "note-1", revision_id: "revision-2" }),
    }));
    return app;
  }
  const contextReady = () => [...wsService.listeners.get("context_ready")];

  // Each save leaves a 10 s fallback timer and a listener behind until its
  // context_ready arrives; settle them so nothing outlives the test.
  afterEach(() => {
    for (const listener of contextReady()) listener({ note_id: "note-1" });
  });

  it("returns once the note is saved, then loads context when context_ready arrives", async () => {
    const app = appForUpdate();

    await expect(app.handleSave("text", "text", { saveKind: "autosave" })).resolves.toBe("note-1");
    expect(app.contextPanel.loadContext).not.toHaveBeenCalled();

    contextReady().at(-1)({ note_id: "note-1" });
    await vi.waitFor(() => expect(app.contextPanel.loadContext).toHaveBeenCalledWith("note-1"));
    expect(app.shell.setContextBadge).toHaveBeenCalledWith(0);
  });

  it("does not load context for a note that is no longer open", async () => {
    const app = appForUpdate();
    await app.handleSave("text", "text", { saveKind: "autosave" });

    app.currentEditingNoteId = "note-2";
    contextReady().at(-1)({ note_id: "note-1" });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(app.contextPanel.loadContext).not.toHaveBeenCalled();
  });

  it("lets only the latest save of a note refresh the panel", async () => {
    const app = appForUpdate();
    await app.handleSave("one", "one", { saveKind: "autosave" });
    const first = contextReady().at(-1);
    await app.handleSave("two", "two", { saveKind: "autosave" });
    const second = contextReady().at(-1);

    first({ note_id: "note-1" });
    second({ note_id: "note-1" });
    await vi.waitFor(() => expect(app.contextPanel.loadContext).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(app.contextPanel.loadContext).toHaveBeenCalledTimes(1);
  });

  it("lets a save outlive the page for small notes only", async () => {
    const app = appForUpdate();

    await app.handleSave("short", "short", { saveKind: "autosave" });
    await app.handleSave("x".repeat(25_000), "x", { saveKind: "autosave" });

    expect(global.fetch.mock.calls[0][1].keepalive).toBe(true);
    expect(global.fetch.mock.calls[1][1].keepalive).toBe(false);
  });
});

describe("FocusWriter saves when the page goes away", () => {
  function writer({ dirty }) {
    const w = Object.create(FocusWriter.prototype);
    w.isDirty = dirty;
    w.flushAutosave = vi.fn(async () => {});
    w._flushOnHide();
    return w;
  }
  const setHidden = (hidden) =>
    Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
  let w;

  afterEach(() => {
    w._stopHide.abort();
    delete document.hidden;
  });

  it("saves dirty content when the page is hidden", () => {
    w = writer({ dirty: true });
    setHidden(true);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(w.flushAutosave).toHaveBeenCalledOnce();
  });

  it("does nothing while the page is visible", () => {
    w = writer({ dirty: true });
    setHidden(false);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(w.flushAutosave).not.toHaveBeenCalled();
  });

  it("does nothing when there is nothing to save", () => {
    w = writer({ dirty: false });
    setHidden(true);
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("pagehide"));
    expect(w.flushAutosave).not.toHaveBeenCalled();
  });

  it("saves dirty content when the page is closed", () => {
    w = writer({ dirty: true });
    window.dispatchEvent(new Event("pagehide"));
    expect(w.flushAutosave).toHaveBeenCalledOnce();
  });

  it("swallows a failed save: the save itself already told the user", async () => {
    w = writer({ dirty: true });
    w.flushAutosave = vi.fn(async () => { throw new Error("offline"); });
    window.dispatchEvent(new Event("pagehide"));
    await new Promise((resolve) => setTimeout(resolve, 0)); // an unhandled rejection would fail the run
    expect(w.flushAutosave).toHaveBeenCalledOnce();
  });

  it("stops listening once unbound", () => {
    w = writer({ dirty: true });
    w._stopHide.abort();
    window.dispatchEvent(new Event("pagehide"));
    expect(w.flushAutosave).not.toHaveBeenCalled();
  });
});

describe("history sources follow note loading", () => {
  it("opens the loaded history metadata without putting the preview into note content", async () => {
    const { BrowserSourcePreview } = await import("./components/browser-source-preview.js");
    const host = document.createElement("section");
    document.body.append(host);
    const preview = new BrowserSourcePreview(host);
    const app = Object.create(FocusWriterApp.prototype);
    let content;
    app.editor = {
      setContent: async (value) => { content = value; },
      setBrowserSource: async (meta) => preview.setSource(meta),
      setNoteDates() {},
    };
    app.contextPanel = { loadContext: async () => {}, itemCount: () => 0 };
    app.shell = { setContextBadge() {} };
    app._signal = () => {};
    app.updateEditIndicator = () => {};
    app._apiBase = () => "";
    const originalFetch = global.fetch;
    const body = {
      content: "Original URL — (brave_history, 2026-09-15)\n\nMein Eindruck: Armut",
      meta: { type: "browsing", url: "https://example.org/waypoint", ts: "2026-09-15T18:53:32Z" },
    };
    global.fetch = async () => ({ ok: true, json: async () => body });
    try {
      await app._applyNote("history-note");
      expect(host.querySelector("iframe")?.getAttribute("src")).toBe("https://example.org/waypoint");
      expect(content).toBe(body.content);
      global.fetch = async () => ({ ok: true, json: async () => ({ content: "An ordinary note" }) });
      await app._applyNote("ordinary-note");
      expect(host.querySelector("iframe")).toBeNull();
      expect(host.hidden).toBe(true);
    } finally {
      global.fetch = originalFetch;
      host.remove();
    }
  });
});


describe("optional browser preview lifecycle", () => {
  function loadedApp(setBrowserSource) {
    const app = Object.create(FocusWriterApp.prototype);
    app.currentEditingNoteId = "previous-note";
    app.editor = { setContent: async () => {}, setBrowserSource, setNoteDates() {} };
    app.contextPanel = { loadContext: async () => {}, itemCount: () => 0 };
    app.shell = { setContextBadge() {} };
    app._signal = () => {};
    app.updateEditIndicator = () => {};
    app._apiBase = () => "";
    return app;
  }

  it("sets the loaded identity before a delayed optional preview", async () => {
    let finish;
    const pending = new Promise(resolve => { finish = resolve; });
    const app = loadedApp(vi.fn(() => {
      expect(app.currentEditingNoteId).toBe("loaded-note");
      return pending;
    }));
    const previousFetch = global.fetch;
    global.fetch = async () => ({ ok: true, json: async () => ({ content: "Loaded", meta: { type: "browsing" } }) });
    try {
      await app._applyNote("loaded-note");
      expect(app.currentEditingNoteId).toBe("loaded-note");
    } finally { finish(); global.fetch = previousFetch; }
  });

  it("keeps the loaded identity and context when preview loading fails", async () => {
    const app = loadedApp(vi.fn(async () => { throw new Error("chunk unavailable"); }));
    app.contextPanel.loadContext = vi.fn(async () => {});
    const previousFetch = global.fetch;
    global.fetch = async () => ({ ok: true, json: async () => ({ content: "Loaded" }) });
    try {
      await app._applyNote("loaded-note");
      await Promise.resolve();
      expect(app.currentEditingNoteId).toBe("loaded-note");
      expect(app.contextPanel.loadContext).toHaveBeenCalledWith("loaded-note");
    } finally { global.fetch = previousFetch; }
  });

  it.each([true, false])("clears a source only when New Session is confirmed: %s", async (proceed) => {
    const writer = Object.create(FocusWriter.prototype);
    writer._whenReady = async () => true;
    writer.isDirty = true;
    writer.setBrowserSource = vi.fn(async () => {});
    writer.editor = { commands: { clearContent: vi.fn(), focus: vi.fn() } };
    writer.setNoteDates = vi.fn();
    writer.updateSaveIndicator = vi.fn();
    confirmAction.mockResolvedValueOnce(proceed);
    expect(await writer.newSession()).toBe(proceed);
    expect(writer.setBrowserSource).toHaveBeenCalledTimes(proceed ? 1 : 0);
    if (proceed) expect(writer.setBrowserSource).toHaveBeenCalledWith(null);
  });
});

describe("adding a Canvas note to the open Work", () => {
  it("passes the card title on as the node title", async () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._workBinder = { addNote: vi.fn(async () => {}) };

    await app._addNoteToOpenWork("note-1", "Erster Titel");

    expect(app._workBinder.addNote).toHaveBeenCalledWith("note-1", "Erster Titel");
  });

  it("warns instead of staying silent when no Work is open", () => {
    const app = Object.create(FocusWriterApp.prototype);
    const warning = vi.spyOn(toast, "warning").mockImplementation(() => {});

    app._addNoteToOpenWork("note-1", "Erster Titel");

    expect(warning).toHaveBeenCalledWith("Öffne zuerst ein Werk.");
    warning.mockRestore();
  });
});
