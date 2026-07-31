import { describe, it, expect } from "vitest";
import { ContextPanel } from "./context-panel.js";

/**
 * itemCount() only reads this.contextData, so a panel constructed against a
 * containerId with no matching DOM element is safe here: init() logs and
 * no-ops (see context-panel.js init()), contextData stays null (the
 * constructor's default) until a test sets it directly.
 */
function makePanel() {
  return new ContextPanel({ containerId: "nonexistent-container-for-test" });
}

describe("ContextPanel.itemCount", () => {
  it("returns 0 before the first load (contextData is null)", () => {
    const panel = makePanel();
    expect(panel.contextData).toBeNull();
    expect(panel.itemCount()).toBe(0);
  });

  it("returns 0 for an empty contextData object", () => {
    const panel = makePanel();
    panel.contextData = {};
    expect(panel.itemCount()).toBe(0);
  });

  it("sums items across all five sections using their real (verified) shapes", () => {
    const panel = makePanel();
    panel.contextData = {
      relatedNotes: { items: [{}, {}] }, // fetchRelatedNotes() -> { items }
      searchResults: { results: [{}] }, // loadContext() -> Promise.resolve({ results: [] })
      kbRelated: { nodes: [{}, {}, {}] }, // fetchKBRelated() -> { nodes, edges }
      backlinksData: { backlinks: [{}, {}] }, // fetchBacklinks() -> { backlinks }; the
      // contextData FIELD is "backlinksData", the array lives at .backlinks inside it
      suggestions: [{}, {}, {}, {}], // flat array (or null), not { items: [...] }
    };
    expect(panel.itemCount()).toBe(2 + 1 + 3 + 2 + 4);
  });

  it("treats suggestions === null (not yet requested) as zero, not a throw", () => {
    const panel = makePanel();
    panel.contextData = {
      relatedNotes: { items: [{}] },
      suggestions: null, // this.contextData.suggestions starts null until requestSuggestions()
    };
    expect(() => panel.itemCount()).not.toThrow();
    expect(panel.itemCount()).toBe(1);
  });

  it("never throws on a fully empty/undefined-field contextData", () => {
    const panel = makePanel();
    panel.contextData = { relatedNotes: null, searchResults: undefined, kbRelated: {} };
    expect(() => panel.itemCount()).not.toThrow();
    expect(panel.itemCount()).toBe(0);
  });

  it("does not read the shapes the original task brief specified (both wrong)", () => {
    // Regression guard for two documented errors in the original task-3 brief:
    // it read `d.backlinks?.items?.length` — wrong field name (contextData has
    // no top-level "backlinks", only "backlinksData") AND wrong shape
    // (backlinksData holds { backlinks: [...] }, not { items: [...] }).
    //
    // Plants a decoy at the wrong field/shape (`backlinks: { items: [...] }`)
    // alongside the correct one (`backlinksData: { backlinks: [...] }`). An
    // implementation using the brief's original wrong path would count the
    // decoy's 2 items instead of the real 3, giving 4 instead of 5 below —
    // this is exactly the case the falsification transcript in
    // task-3-report.md reproduces by deliberately reintroducing that path.
    const panel = makePanel();
    panel.contextData = {
      backlinksData: { backlinks: [{}, {}, {}] }, // correct path: 3
      backlinks: { items: [{}, {}] }, // decoy: must NOT be counted
      suggestions: [{}, {}], // correct (flat-array) path: 2
    };
    expect(panel.itemCount()).toBe(5);
  });
});
