import { describe, it, expect, afterEach, vi } from "vitest";
import { ContextPanel } from "./context-panel.js";
import viewport from "../services/viewport.js";

// jsdom has no scrollIntoView; the modal scrolls on a 100 ms timer that outlives the test.
Element.prototype.scrollIntoView = vi.fn();

/**
 * itemCount() only reads this.contextData, so a panel constructed against a
 * containerId with no matching DOM element is safe here: init() logs and
 * no-ops (see context-panel.js init()), contextData stays null (the
 * constructor's default) until a test sets it directly.
 */
function makePanel() {
  return new ContextPanel({ containerId: "nonexistent-container-for-test" });
}

/**
 * A panel with a real container in the DOM, so render() actually writes into
 * #contextContent and section headers can be queried afterward.
 */
function makeRenderedPanel() {
  const containerId = "ctp-render-test-container";
  document.body.innerHTML = `<div id="${containerId}"></div>`;
  return new ContextPanel({ containerId });
}

describe("ContextPanel chrome", () => {
  it("uses Sidebar consistently in visible and accessible labels", () => {
    makeRenderedPanel();
    expect(document.querySelector(".context-header h3").textContent).toContain("Sidebar");
    expect(document.getElementById("refreshContext").getAttribute("aria-label")).toContain("Sidebar");
  });

  it("shows deliberate Knowledge and Work tabs only for a bound Work Note", () => {
    const onInstrumentChange = vi.fn();
    document.body.innerHTML = '<div id="context-panel-container"></div>';
    const panel = new ContextPanel({ onInstrumentChange });

    const tabs = document.querySelector(".right-instrument-tabs");
    expect(tabs.hidden).toBe(true);

    panel.setInstrumentNavigation({ visible: true, active: "work-node" });

    expect(tabs.hidden).toBe(false);
    expect(tabs.getAttribute("role")).toBe("tablist");
    expect(tabs.querySelector('[data-instrument="work-node"]').getAttribute("aria-selected")).toBe("true");
    tabs.querySelector('[data-instrument="context"]').click();
    expect(onInstrumentChange).toHaveBeenCalledOnce();
    expect(onInstrumentChange).toHaveBeenCalledWith("context");
  });

  it("activates the adjacent right-rail tab with Arrow keys", () => {
    const onInstrumentChange = vi.fn();
    document.body.innerHTML = '<div id="context-panel-container"></div>';
    const panel = new ContextPanel({ onInstrumentChange });
    panel.setInstrumentNavigation({ visible: true, active: "context" });

    const contextTab = document.querySelector('[data-instrument="context"]');
    const workTab = document.querySelector('[data-instrument="work-node"]');
    contextTab.focus();
    contextTab.dispatchEvent(new KeyboardEvent("keydown", {
      key: "ArrowRight", bubbles: true, cancelable: true,
    }));

    expect(document.activeElement).toBe(workTab);
    expect(onInstrumentChange).toHaveBeenCalledWith("work-node");
  });

  it("hides Knowledge context semantically while preserving the shared tab strip", () => {
    const panel = makeRenderedPanel();
    panel.setInstrumentNavigation({ visible: true, active: "work-node" });

    panel.hide();

    expect(document.querySelector(".context-panel").hidden).toBe(true);
    expect(document.querySelector(".right-instrument-tabs").hidden).toBe(false);
    panel.show();
    expect(document.querySelector(".context-panel").hidden).toBe(false);
  });
});

describe("ContextPanel suggestions", () => {
  it("stops after a failed generation request instead of fetching an empty success", async () => {
    const panel = makeRenderedPanel();
    panel.currentNoteId = "note-1";
    panel.contextData = fullFixtureContextData();
    panel.contextData.suggestions = null;
    panel.render();
    globalThis.fetch = vi.fn(async () => ({
      ok: false,
      status: 504,
      json: async () => ({ detail: "Suggestion generation timed out" }),
    }));

    await panel.requestSuggestions();

    expect(globalThis.fetch).toHaveBeenCalledTimes(1);
    expect(panel.contextData.suggestions).toBeNull();
    expect(document.getElementById("ctxSuggestBtn").disabled).toBe(false);
  });

  it("discards a generation result when navigation replaces its Note context", async () => {
    const panel = makeRenderedPanel();
    panel.currentNoteId = "note-a";
    panel.contextData = fullFixtureContextData();
    panel.contextData.suggestions = null;
    panel.render();
    let finishGeneration;
    globalThis.fetch = vi.fn(() => new Promise((resolve) => {
      finishGeneration = resolve;
    }));

    const request = panel.requestSuggestions();
    const noteBContext = fullFixtureContextData();
    noteBContext.suggestions = null;
    panel.currentNoteId = "note-b";
    panel.contextData = noteBContext;
    finishGeneration({ ok: true, status: 200, json: async () => ({}) });
    await request;

    expect(globalThis.fetch).toHaveBeenCalledOnce();
    expect(globalThis.fetch.mock.calls[0][0]).toContain("/note-a/suggest-links");
    expect(panel.contextData).toBe(noteBContext);
    expect(panel.contextData.suggestions).toBeNull();
  });
});

/** contextData with every one of the six sections' render conditions
 * satisfied, so a full render() produces all six .section-title headers:
 * deep connections, "Verwandte Notizen" (related), the neighborhood graph,
 * backlinks, suggestions, and "Bilder & Medien" (images) + Tags. */
function fullFixtureContextData() {
  return {
    relatedNotes: {
      items: [
        { id: "note1", message_id: "note1", content: "Note One", score: 0.5, tags: ["tag1"] },
        { id: "img1", message_id: "img1", content: "", media_url: "http://x/img.png" },
      ],
    },
    searchResults: { results: [] },
    kbRelated: {
      nodes: [
        { id: "current", content: "Current note" },
        { id: "n1", content: "Neighbor One" },
        { id: "n2", content: "Neighbor Two" },
      ],
      edges: [
        { source: "current", target: "n1", weight: 0.7 },
        { source: "current", target: "n2", weight: 0.4 },
      ],
    },
    deepConnections: {
      deep_connections: [
        { target_id: "d1", target_content_preview: "Deep connection preview", deep_weight: 0.5 },
      ],
    },
    deepStatus: { is_analyzed: false },
    backlinksData: { backlinks: [{ id: "b1", content: "Backlink content" }] },
    suggestions: [],
  };
}

function sectionTitleButtons() {
  return [...document.querySelectorAll(".section-title")];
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

describe("ContextPanel section headers", () => {
  const originalInnerWidth = window.innerWidth;

  afterEach(() => {
    document.body.innerHTML = "";
    // _syncDeviceClass() is a no-op when window.innerWidth already maps to
    // the current _deviceClass, so directly restore both to avoid leaking
    // viewport state (and window.innerWidth) into later tests/files.
    Object.defineProperty(window, "innerWidth", { value: originalInnerWidth, configurable: true });
    viewport._deviceClass = null;
  });

  it("gives every rendered .section-title a data-section and an aria-expanded attribute", () => {
    // Regression guard for the missed 6th header: _renderNeighborhoodGraph()'s
    // "⟢ Nachbarschaft dieser Notiz" heading was left as a raw
    // <h4 class="section-title"> when the other five were converted to
    // _sectionHead() — it matched the CSS (so it looked tappable) but carried
    // neither attribute, so it could never actually collapse. Iterating every
    // .section-title element (not a fixed list of expected keys) also catches
    // a FUTURE 7th section added the same raw way.
    const panel = makeRenderedPanel();
    panel.currentNoteId = "current";
    panel.contextData = fullFixtureContextData();
    panel.render();

    const titles = sectionTitleButtons();
    // Sanity floor so this doesn't pass vacuously if the fixture stops
    // rendering sections (e.g. a future refactor of the render conditions).
    // fullFixtureContextData() satisfies all seven render conditions: deep
    // connections, "Verwandte Notizen" (related), the neighborhood graph,
    // backlinks, suggestions, "Bilder & Medien" (images), and Tags (note1
    // carries a tag) — each of which calls _sectionHead() too.
    expect(titles.length).toBe(7);

    const missing = titles.filter(
      (el) => !el.hasAttribute("data-section") || !el.hasAttribute("aria-expanded")
    );
    expect(
      missing.map((el) => el.textContent.trim()),
      "every .section-title must be a real _sectionHead() button, not a raw heading"
    ).toEqual([]);
  });

  it("keeps every section's caret/aria-expanded truthful at desktop width regardless of _openSections", () => {
    // The caret must reflect the EFFECTIVE state, not just the phone-only
    // _openSections set: at >=1024px the CSS forces every section body
    // visible no matter what _openSections says, so aria-expanded="false"
    // there would misreport genuinely-visible content as collapsed (a real
    // a11y defect, not just a cosmetic mismatch).
    const panel = makeRenderedPanel();
    panel.currentNoteId = "current";
    panel.contextData = fullFixtureContextData();

    viewport._deviceClass = "phone";
    panel.render();
    // Only "related" starts in _openSections — everything else collapsed.
    const phoneStates = sectionTitleButtons().map((el) => el.getAttribute("aria-expanded"));
    expect(phoneStates).toContain("false");
    expect(
      document.querySelector('.section-title[data-section="related"]').getAttribute("aria-expanded")
    ).toBe("true");

    viewport._deviceClass = "desktop";
    panel.render();
    const desktopStates = sectionTitleButtons().map((el) => el.getAttribute("aria-expanded"));
    expect(desktopStates.every((v) => v === "true"), `expected every header to report aria-expanded="true" at desktop width; got [${desktopStates.join(", ")}]`).toBe(true);
    // Caret glyph must agree with aria-expanded, not just the attribute.
    const carets = [...document.querySelectorAll(".section-caret")].map((el) => el.textContent);
    expect(carets.every((c) => c === "▾"), `expected every caret to read "▾" at desktop width; got [${carets.join(", ")}]`).toBe(true);
  });

  it("stays truthful across a live resize past 1024px, not just at the render before it", () => {
    // Reproduces an actual cross-breakpoint resize (not just calling
    // render() a second time under a different viewport reading): starts at
    // phone width, then flips window.innerWidth and drives viewport's own
    // _syncDeviceClass(), which fires the onChange subscription
    // ContextPanel's init() registers — that subscription is what re-renders
    // without any code outside viewport.js/context-panel.js being involved.
    const panel = makeRenderedPanel();
    panel.currentNoteId = "current";
    panel.contextData = fullFixtureContextData();

    viewport._deviceClass = "phone";
    panel.render();
    const backlinksBefore = document.querySelector('.section-title[data-section="backlinks"]');
    expect(backlinksBefore.getAttribute("aria-expanded")).toBe("false");

    Object.defineProperty(window, "innerWidth", { value: 1280, configurable: true });
    viewport._syncDeviceClass();

    const backlinksAfter = document.querySelector('.section-title[data-section="backlinks"]');
    expect(backlinksAfter.getAttribute("aria-expanded")).toBe("true");
  });
});

describe("ContextPanel conversation modal", () => {
  const originalFetch = globalThis.fetch;
  afterEach(() => {
    globalThis.fetch = originalFetch;
    document.body.innerHTML = "";
  });

  const turn = (id, content, role = "user") => ({
    type: "turn", message_id: id, role, kind: role === "user" ? "human" : "assistant",
    created_at: "2026-10-12T09:14:00Z", content,
  });
  const steps = { type: "steps", count: 12, kinds: { tool_call: 6 }, tools: { Bash: 5, Read: 7 }, agent_id: null, first_message_id: "s1", last_message_id: "s12", samples: [] };

  function stub(pages) {
    const urls = [];
    globalThis.fetch = vi.fn(async (url) => {
      urls.push(String(url));
      const u = String(url);
      const body = u.endsWith("/api/messages/m2")
        ? { id: "m2", conversation_id: "c1" }
        : pages[Number(new URL(u, "http://x").searchParams.get("offset"))];
      return { ok: true, status: 200, json: async () => body };
    });
    return urls;
  }

  it("reads one page of /dialog, shows the title and marks the opened turn", async () => {
    const urls = stub({ 0: { title: "Audit der Startseite", next_offset: null, items: [turn("m1", "Frage"), turn("m2", "Antwort", "assistant"), steps] } });
    const panel = makeRenderedPanel();
    await panel.showFullConversation("m2");

    expect(urls.some((u) => /\/api\/conversations\/c1$/.test(u))).toBe(false);
    expect(urls.some((u) => u.includes("/api/conversations/c1/dialog?offset=0"))).toBe(true);
    const modal = document.getElementById("conversationModal");
    expect(modal.querySelector("h2").textContent).toBe("Audit der Startseite");
    expect(modal.querySelectorAll(".conv-steps")).toHaveLength(1);
    expect(modal.querySelector(".conv-steps").textContent).toContain("12 Tool-Schritte (Read ×7, Bash ×5)");
    expect(modal.querySelector(".message-highlighted").dataset.messageId).toBe("m2");
    expect(modal.querySelectorAll(".toc-entry")).toHaveLength(2);
  });

  it("keeps paging until the opened turn appears and then offers more", async () => {
    const urls = stub({
      0: { title: "T", next_offset: 40, items: [turn("m1", "a")] },
      40: { title: "T", next_offset: 80, items: [turn("m2", "b")] },
    });
    const panel = makeRenderedPanel();
    await panel.showFullConversation("m2");
    expect(urls.filter((u) => u.includes("/dialog"))).toHaveLength(2);
    const modal = document.getElementById("conversationModal");
    expect(modal.querySelector(".message-highlighted")).not.toBeNull();
    expect(modal.querySelector(".conversation-more").hidden).toBe(false);
  });

  it("escapes message content", async () => {
    stub({ 0: { title: "<i>t</i>", next_offset: null, items: [turn("m2", "<img src=x onerror=alert(1)>")] } });
    const panel = makeRenderedPanel();
    await panel.showFullConversation("m2");
    const modal = document.getElementById("conversationModal");
    expect(modal.querySelector("img, h2 i")).toBeNull();
  });
});
