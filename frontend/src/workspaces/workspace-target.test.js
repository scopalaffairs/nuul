import { describe, it, expect, vi } from "vitest";
import FocusWriterApp from "../main-focus.js";

describe("addressing a workspace with a target", () => {
  it("_setView hands the target to the shown workspace as a second argument", async () => {
    const ws = { show: vi.fn(), hide: vi.fn() };
    const app = Object.create(FocusWriterApp.prototype);
    Object.assign(app, {
      shell: { setView: vi.fn() },
      root: { setAttribute: vi.fn(), removeAttribute: vi.fn() },
      _live: new Map(),
      _mount: vi.fn(async () => ws),
      currentEditingNoteId: "note-1",
    });

    await app._setView("conversations", { messageId: "m1" });

    expect(ws.show).toHaveBeenCalledWith("note-1", { messageId: "m1" });
  });

  it("a conversation click switches to Gespräche with the message id as target", () => {
    const app = Object.create(FocusWriterApp.prototype);
    app._setView = vi.fn();
    vi.spyOn(console, "log").mockImplementation(() => {});

    app.handleContextItemClick("conversation", "m1");

    expect(app._setView).toHaveBeenCalledWith("conversations", { messageId: "m1" });
  });
});
