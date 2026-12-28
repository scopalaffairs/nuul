import { describe, it, expect } from "vitest";
import { NoteHistory } from "./note-history.js";

describe("NoteHistory", () => {
  it("starts with the given initial id and no back/forward", () => {
    const h = new NoteHistory("a");
    expect(h.current()).toBe("a");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(false);
  });

  it("defaults to a null initial id", () => {
    const h = new NoteHistory();
    expect(h.current()).toBeNull();
  });

  it("navigate() pushes the previous current onto back and clears forward", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    expect(h.current()).toBe("b");
    expect(h.canGoBack()).toBe(true);
    expect(h.canGoForward()).toBe(false);
  });

  it("navigate() after a goBack clears the forward stack (new navigation kills redo)", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    h.goBack();
    expect(h.canGoForward()).toBe(true);
    h.navigate("c");
    expect(h.canGoForward()).toBe(false);
    expect(h.current()).toBe("c");
  });

  it("goBack() moves to the previous id and enables goForward()", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    const result = h.goBack();
    expect(result).toBe("a");
    expect(h.current()).toBe("a");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(true);
  });

  it("goBack() is a no-op returning undefined when there's nothing to go back to", () => {
    const h = new NoteHistory("a");
    expect(h.goBack()).toBeUndefined();
    expect(h.current()).toBe("a");
  });

  it("goForward() redoes a goBack", () => {
    const h = new NoteHistory("a");
    h.navigate("b");
    h.goBack();
    const result = h.goForward();
    expect(result).toBe("b");
    expect(h.current()).toBe("b");
    expect(h.canGoForward()).toBe(false);
    expect(h.canGoBack()).toBe(true);
  });

  it("goForward() is a no-op returning undefined when there's nothing to redo", () => {
    const h = new NoteHistory("a");
    expect(h.goForward()).toBeUndefined();
  });

  it("setCurrent() replaces the current id without touching back/forward stacks", () => {
    const h = new NoteHistory(null);
    h.setCurrent("new-id-after-save");
    expect(h.current()).toBe("new-id-after-save");
    expect(h.canGoBack()).toBe(false);
    expect(h.canGoForward()).toBe(false);
  });

  it("supports null as a valid history entry (the blank/new-note state)", () => {
    const h = new NoteHistory(null);
    h.navigate("a");
    const back = h.goBack();
    expect(back).toBeNull();
    expect(h.current()).toBeNull();
  });
});
