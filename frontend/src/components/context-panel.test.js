import { describe, it, expect, afterEach, beforeEach, vi } from "vitest";
import { ContextPanel } from "./context-panel.js";
import viewport from "../services/viewport.js";
import toast from "../utils/toast.js";

// jsdom has no scrollIntoView; the modal scrolls on a 100 ms timer that outlives the test.
Element.prototype.scrollIntoView = vi.fn();

/**
 * shownCount() only reads the rendered list, so a panel constructed against a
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
  let toastError;
  beforeEach(() => {
    toastError = vi.spyOn(toast, "error").mockImplementation(() => {});
    vi.spyOn(console, "warn").mockImplementation(() => {});
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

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

  /** A rendered panel on a note, with fetch answering the POST and the pending list. */
  function panelWithSuggestionApi({ post = {}, pending = [] } = {}) {
    const panel = makeRenderedPanel();
    panel.currentNoteId = "note-1";
    panel.contextData = fullFixtureContextData();
    panel.contextData.suggestions = null;
    panel.render();
    globalThis.fetch = vi.fn(async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url.endsWith("/suggest-links") ? post : { pending_suggestions: pending }),
    }));
    return panel;
  }

  const emptyReasonSentences = {
    too_short: "Die Notiz ist zu kurz, um Verwandtes zu finden.",
    no_candidates: "Nichts Ähnliches gefunden, das nicht schon verknüpft ist.",
    declined: "Keine Verbindung gefunden, die sich lohnt.",
  };

  it("shows the sentence for each empty_reason", async () => {
    for (const [reason, sentence] of Object.entries(emptyReasonSentences)) {
      const panel = panelWithSuggestionApi({ post: { suggestions: [], empty_reason: reason } });

      await panel.requestSuggestions();

      expect(panel.contextData.suggestionsEmptyReason).toBe(reason);
      expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe(sentence);
    }
  });

  it('shows "Keine offenen Vorschläge." for an empty list without a reason', async () => {
    const panel = panelWithSuggestionApi({ post: { suggestions: [], empty_reason: null } });

    await panel.requestSuggestions();

    expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe("Keine offenen Vorschläge.");
  });

  it("shows older pending suggestions even when the search itself declined", async () => {
    const panel = panelWithSuggestionApi({
      post: { suggestions: [], empty_reason: "declined" },
      pending: [{ edge_id: "e1", target_content: "Eine ältere Notiz", reason: "passt" }],
    });

    await panel.requestSuggestions();

    expect(panel.contextData.suggestionsEmptyReason).toBeNull();
    const items = document.getElementById("ctxSuggestionItems");
    expect(items.textContent).toContain("Eine ältere Notiz");
    expect(items.textContent).not.toContain(emptyReasonSentences.declined);
  });

  it("falls back to the plain sentence for an unknown empty_reason", async () => {
    const panel = panelWithSuggestionApi({ post: { suggestions: [], empty_reason: "constructor" } });

    await panel.requestSuggestions();

    expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe("Keine offenen Vorschläge.");
  });

  it("falls back to the plain sentence for a null response body without an error toast", async () => {
    const panel = panelWithSuggestionApi({ post: null });

    await panel.requestSuggestions();

    expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe("Keine offenen Vorschläge.");
    expect(toastError).not.toHaveBeenCalled();
  });

  it("shows the plain sentence after the user dismisses every older pending suggestion of a declined search", async () => {
    const panel = panelWithSuggestionApi({
      post: { suggestions: [], empty_reason: "declined" },
      pending: [
        { edge_id: "e1", target_content: "Erste ältere Notiz", reason: "passt" },
        { edge_id: "e2", target_content: "Zweite ältere Notiz", reason: "passt auch" },
      ],
    });
    await panel.requestSuggestions();

    for (const btn of document.querySelectorAll(".ctx-dismiss-btn")) btn.click();

    await vi.waitFor(() => {
      expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe("Keine offenen Vorschläge.");
    });
  });

  it("clears the empty reason when the note changes", async () => {
    const panel = panelWithSuggestionApi({ post: { suggestions: [], empty_reason: "too_short" } });
    await panel.requestSuggestions();
    expect(panel.contextData.suggestionsEmptyReason).toBe("too_short");
    panel.fetchRelatedNotes = async () => ({ items: [] });
    panel.fetchKBRelated = async () => ({ nodes: [], edges: [] });
    panel.fetchDeepConnections = async () => ({ deep_connections: [] });
    panel.fetchDeepAnalysisStatus = async () => ({ is_analyzed: false });
    panel.fetchBacklinks = async () => ({ backlinks: [] });

    await panel.loadContext("note-2");

    expect(panel.contextData.suggestionsEmptyReason).toBeNull();
    expect(panel._renderSuggestionItems()).toBe("");
  });

  const failingFetch = () => vi.fn(async () => ({
    ok: false,
    status: 502,
    json: async () => ({ detail: "suggestion generation failed" }),
  }));

  it("keeps a failed request retryable and toasts the server error", async () => {
    const panel = panelWithSuggestionApi();
    globalThis.fetch = failingFetch();

    await panel.requestSuggestions();

    expect(toastError).toHaveBeenCalledWith("Vorschläge konnten nicht geladen werden: suggestion generation failed");
    expect(panel.contextData.suggestions).toBeNull();
    expect(document.getElementById("ctxSuggestBtn").disabled).toBe(false);
  });

  it("drops an earlier empty-search sentence when the retry fails", async () => {
    const panel = panelWithSuggestionApi({ post: { suggestions: [], empty_reason: "too_short" } });
    await panel.requestSuggestions();
    expect(document.getElementById("ctxSuggestionItems").textContent).toContain("zu kurz");
    globalThis.fetch = failingFetch();

    await panel.requestSuggestions();

    expect(document.getElementById("ctxSuggestionItems").textContent.trim()).toBe("");
    expect(document.getElementById("ctxSuggestBtn").disabled).toBe(false);
  });

  it("keeps older pending suggestions on screen when the retry fails", async () => {
    const panel = panelWithSuggestionApi({
      pending: [{ edge_id: "e1", target_content: "Eine ältere Notiz", reason: "passt" }],
    });
    await panel.requestSuggestions();
    globalThis.fetch = failingFetch();

    await panel.requestSuggestions();

    expect(document.getElementById("ctxSuggestionItems").textContent).toContain("Eine ältere Notiz");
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

describe("ContextPanel.shownCount", () => {
  afterEach(() => { document.body.innerHTML = ""; });

  it("returns 0 when nothing is rendered", () => {
    document.body.innerHTML = "";
    expect(makePanel().shownCount()).toBe(0);
  });

  it("counts rendered items and leaves out the ones the threshold hid", () => {
    document.body.innerHTML = `<div id="contextContent">
      <div class="context-item"></div>
      <div class="context-item" style="display:none"></div>
      <div class="context-item"></div></div>`;
    expect(makePanel().shownCount()).toBe(2);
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

describe("ContextPanel conversation button", () => {
  it("asks the app to show the message in its conversation and does not load the note", () => {
    const panel = makeRenderedPanel();
    panel.onItemClick = vi.fn();
    document.body.insertAdjacentHTML("beforeend",
      '<div class="note-item" data-id="m2"><button class="view-conversation-btn" data-message-id="m2"></button></div>');
    panel.attachEventListeners();

    document.querySelector(".view-conversation-btn").click();

    expect(panel.onItemClick).toHaveBeenCalledTimes(1);
    expect(panel.onItemClick).toHaveBeenCalledWith("conversation", "m2");
  });
});
