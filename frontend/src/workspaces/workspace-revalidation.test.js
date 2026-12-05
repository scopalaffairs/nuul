import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { GraphView } from "../components/graph-view.js";
import { TimelineView } from "../components/timeline-view.js";
import { CanvasView } from "../components/canvas-view.js";

/**
 * The stale flag on the ERROR path.
 *
 * Task 4 replaced "refetch on every show" with "refetch only when something
 * invalidated me". That trade quietly removed a recovery the old behaviour got
 * for free: a load that failed used to be retried the next time you looked at
 * the workspace, because every visit reloaded.
 *
 * Both views swallow their own load errors into an on-screen message rather
 * than throwing, and both set centerId / _loadedOnce before that message is
 * rendered. So if the flag were cleared unconditionally, one failed load would
 * latch: GraphView's `centerId === noteId && !_stale` early return would match
 * forever and pin the user to an empty canvas, and TimelineView would keep
 * "Fehler beim Laden" on screen until an unrelated save happened to invalidate
 * it.
 *
 * The source-text guards in workspace-state.test.js cannot see any of this —
 * `this._stale` appears in show() either way. It has to be executed.
 *
 * The fakes below carry the minimum state each real prototype method touches
 * (same approach as timeline-view.test.js's fakeTimeline): the methods under
 * test are the real ones, so a regression in show(), _loadEgo or _reloadAll is
 * caught rather than mirrored.
 */

const okJson = (body) => Promise.resolve({ ok: true, json: () => Promise.resolve(body) });

/** d3 selection stub — only the calls the failure paths make. */
const deadSelection = () => ({ selectAll: () => ({ remove() {} }) });

function fakeGraph() {
  return {
    apiBase: "",
    centerId: null,
    _stale: false,
    _sim: null,
    state: { camera: null, selectedId: null, typeFilter: null },
    overlay: { classList: { add() {}, remove() {} } },
    nodeLayer: deadSelection(),
    linkLayer: deadSelection(),
    _showHint: vi.fn(),
    _hideHint: vi.fn(),
    _hidePanels: vi.fn(),
    _restoreCamera: vi.fn(),
    show: GraphView.prototype.show,
    _loadEgo: GraphView.prototype._loadEgo,
  };
}

function fakeTimeline() {
  return {
    apiBase: "",
    _stale: false,
    _loadedOnce: false,
    _buckets: {},
    _bucketMaps: {},
    _total: 0,
    _domain: null,
    state: { q: "", tag: "", intent: "", dateField: "created", zoomT: null, brushRange: null },
    overlay: { classList: { add() {}, remove() {} } },
    chartEl: {},
    // Real node: the "no notes match" path clears it through d3.select().
    svgEl: document.createElementNS("http://www.w3.org/2000/svg", "svg"),
    granEl: { textContent: "" },
    _escHandler: () => {},
    _resizeHandler: () => {},
    _paneObserver: null,
    _loadFacets: vi.fn(),
    _renderListShell: vi.fn(),
    _updateCount: vi.fn(),
    show: TimelineView.prototype.show,
    _reloadAll: TimelineView.prototype._reloadAll,
    _fetchHistogram: TimelineView.prototype._fetchHistogram,
    _storeBuckets: TimelineView.prototype._storeBuckets,
    _params: TimelineView.prototype._params,
    _filterActive: TimelineView.prototype._filterActive,
  };
}

let originalFetch;
beforeEach(() => { originalFetch = globalThis.fetch; });
afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

describe("a failed load leaves the workspace willing to retry", () => {
  describe("GraphView", () => {
    it("retries on the next show() after the fetch rejects", async () => {
      const g = fakeGraph();
      const fetchMock = vi.fn(() => Promise.reject(new Error("offline")));
      globalThis.fetch = fetchMock;

      await g.show("note-1");
      expect(fetchMock, "first visit did not load at all").toHaveBeenCalledTimes(1);
      expect(
        g._stale,
        "the load failed but the stale flag was cleared — centerId is already " +
          "note-1, so show() will early-return forever and the user is stuck on " +
          "an empty canvas"
      ).toBe(true);

      await g.show("note-1");
      expect(fetchMock, "the second visit did not retry the failed load").toHaveBeenCalledTimes(2);
    });

    it("treats a non-ok response as a failure too, not as an empty graph", async () => {
      const g = fakeGraph();
      globalThis.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 500 }));

      await g.show("note-1");
      expect(g._stale).toBe(true);
      expect(g._showHint).toHaveBeenCalled();
    });

    it("stops retrying once a load succeeds", async () => {
      const g = fakeGraph();
      const fetchMock = vi.fn(() => okJson({ nodes: [], edges: [] }));
      globalThis.fetch = fetchMock;

      await g.show("note-1");
      expect(
        g._stale,
        "a note that simply has no edges is a successful load — retrying it on " +
          "every visit is the round trip this task exists to remove"
      ).toBe(false);

      await g.show("note-1");
      expect(fetchMock, "re-fetched a neighbourhood that was already loaded").toHaveBeenCalledTimes(1);
    });

    it("keeps the legend filter on a revisit of the same note, and drops it for another", async () => {
      const g = fakeGraph();
      globalThis.fetch = vi.fn(() => okJson({ nodes: [], edges: [] }));
      await g.show("note-1");
      g.state.typeFilter = "supports";

      g._stale = true;
      await g.show("note-1");
      expect(g.state.typeFilter, "a revisit of the same note lost the filter").toBe("supports");

      await g.show("note-2");
      expect(g.state.typeFilter).toBeNull();
    });

    it("keeps an invalidation that arrives while the load is in flight", async () => {
      const g = fakeGraph();
      let release;
      globalThis.fetch = vi.fn(() => new Promise((r) => { release = () => r({ ok: true, json: () => Promise.resolve({ nodes: [], edges: [] }) }); }));

      const pending = g.show("note-1");
      g._stale = true;            // what the agentic:note-saved listener does
      release();
      await pending;

      expect(
        g._stale,
        "clearing the flag after the await would swallow a save that landed " +
          "during the load"
      ).toBe(true);
    });
  });

  describe("TimelineView", () => {
    it("retries on the next show() after the first load fails", async () => {
      const t = fakeTimeline();
      const fetchMock = vi.fn(() => Promise.reject(new Error("offline")));
      globalThis.fetch = fetchMock;

      await t.show();
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(
        t._stale,
        "the first load failed but the stale flag was cleared — _loadedOnce is " +
          "already true, so every later visit returns early and 'Fehler beim " +
          "Laden' stays on screen for good"
      ).toBe(true);

      await t.show();
      expect(fetchMock, "the second visit did not retry the failed load").toHaveBeenCalledTimes(2);
    });

    it("retries after a stale revalidation fails", async () => {
      const t = fakeTimeline();
      globalThis.fetch = vi.fn(() => okJson({ buckets: [], min_date: null, max_date: null }));
      await t.show();                       // first visit succeeds
      expect(t._stale).toBe(false);

      t._stale = true;                      // a save happened
      globalThis.fetch = vi.fn(() => Promise.reject(new Error("offline")));
      await t.show();
      expect(t._stale, "a failed revalidation must stay stale").toBe(true);
    });

    it("does not refetch when a successful load left nothing invalidated", async () => {
      const t = fakeTimeline();
      const fetchMock = vi.fn(() => okJson({ buckets: [], min_date: null, max_date: null }));
      globalThis.fetch = fetchMock;

      await t.show();
      expect(t._stale).toBe(false);
      await t.show();
      expect(fetchMock, "revisited a timeline nothing had invalidated").toHaveBeenCalledTimes(1);
    });

    it("keeps an invalidation that arrives while the load is in flight", async () => {
      const t = fakeTimeline();
      let release;
      globalThis.fetch = vi.fn(() => new Promise((r) => {
        release = () => r({ ok: true, json: () => Promise.resolve({ buckets: [], min_date: null, max_date: null }) });
      }));

      const pending = t.show();
      t._stale = true;            // what the agentic:note-saved listener does
      release();
      await pending;

      expect(t._stale).toBe(true);
    });
  });
});

describe("CanvasView revalidates card content without touching positions", () => {
  /**
   * The board's revalidation has two properties the other views do not share:
   * it must never move a card (positions are the user's arrangement, not
   * refetchable data), and a total failure must re-arm the stale flag or the
   * next visit shows content it believes is fresh. The fake carries the
   * minimum the real methods touch; the methods under test are the real ones.
   */
  function fakeCanvas() {
    const worldEl = document.createElement("div");
    worldEl.innerHTML =
      `<div class="cv-card" data-id="n1">` +
      `<div class="cv-card-title">alt</div><div class="cv-card-snippet">alt</div></div>`;
    return {
      apiBase: "",
      _stale: true,
      state: { camera: null, cards: new Map([["n1", { x: 40, y: 50, title: "alt", snippet: "alt" }]]) },
      worldEl,
      root: { classList: { add() {}, remove() {} } },
      _restoreCamera() {},
      _markCurrent() {},
      _cardEl: CanvasView.prototype._cardEl,
      _revalidate: CanvasView.prototype._revalidate,
      show: CanvasView.prototype.show,
    };
  }

  const NOTE = { id: "n1", content: "# Neu\n\nNeuer Text." };

  it("a failed revalidation re-arms the stale flag, and the next show() retries", async () => {
    const c = fakeCanvas();
    const fetchMock = vi.fn(() => Promise.reject(new Error("offline")));
    globalThis.fetch = fetchMock;

    await c._revalidate();
    expect(
      c._stale,
      "all refetches failed but the stale flag stayed down — the board now " +
        "shows content it believes is fresh, and nothing will ever refetch it"
    ).toBe(true);

    c.show("n1");
    expect(fetchMock.mock.calls.length, "the retry did not happen on the next visit")
      .toBeGreaterThan(1);
  });

  it("a successful revalidation updates titles in place and keeps positions", async () => {
    const c = fakeCanvas();
    globalThis.fetch = vi.fn(() => okJson(NOTE));

    // Through show(), as in the app: show() clears the flag, revalidate runs
    // underneath, and a successful run leaves it down.
    await c.show("n1");
    expect(c._stale).toBe(false);
    const card = c.state.cards.get("n1");
    expect(card.title).toBe("Neu");
    expect(
      { x: card.x, y: card.y },
      "revalidation moved a card — the arrangement is user state, not data"
    ).toEqual({ x: 40, y: 50 });
    expect(c.worldEl.querySelector(".cv-card-title").textContent).toBe("Neu");
  });

  it("show() with nothing invalidated issues no fetch at all", async () => {
    const c = fakeCanvas();
    c._stale = false;
    globalThis.fetch = vi.fn(() => okJson(NOTE));
    c.show("n1");
    expect(globalThis.fetch, "a clean revisit hit the network").not.toHaveBeenCalled();
  });

  it("keeps an invalidation that arrives while the refetch is in flight", async () => {
    const c = fakeCanvas();
    let release;
    globalThis.fetch = vi.fn(() => new Promise((r) => { release = () => r({ ok: true, json: () => Promise.resolve(NOTE) }); }));

    const pending = c.show("n1");   // clears the flag, starts the refetch
    c._stale = true;                // a save lands mid-flight
    release();
    await pending;

    expect(
      c._stale,
      "revalidation finished by clearing a flag that was set DURING its run — " +
        "the save it raced is now invisible"
    ).toBe(true);
  });
});

describe("GraphView renders the selection it preserves", () => {  it("applies is-selected to the picked node and to nothing else", () => {
    const g = {
      state: { selectedId: "b" },
      _nodeEls: null,
      _refreshSelection: GraphView.prototype._refreshSelection,
    };
    // Minimal d3-selection stand-in: classed(name, fn) is the whole contract.
    const marks = {};
    g._nodeEls = {
      classed: (name, fn) => { for (const id of ["a", "b", "c"]) marks[id] = { name, on: fn({ id }) }; },
    };

    g._refreshSelection();
    expect(marks.b).toEqual({ name: "is-selected", on: true });
    expect(marks.a.on).toBe(false);
    expect(marks.c.on).toBe(false);
  });

  it("is a no-op before the first render, rather than throwing", () => {
    const g = { state: { selectedId: "b" }, _nodeEls: null, _refreshSelection: GraphView.prototype._refreshSelection };
    expect(() => g._refreshSelection()).not.toThrow();
  });
});
