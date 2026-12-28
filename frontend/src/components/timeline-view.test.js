import { describe, it, expect, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import TimelineView, { rowHtml, shouldVirtualize, isNearListBottom, shouldLoadMore } from "./timeline-view.js";
import { VirtualList } from "../utils/virtual-list.js";

describe("rowHtml", () => {
  const baseRow = {
    message_id: "abc123",
    preview: "# Title\nBody text here",
    intent: "idea",
    tags: ["a", "b", "c", "d", "e"],
  };
  const dt = new Date("2026-07-30T10:15:00Z");

  it("never exposes note deletion from a timeline row", () => {
    const html = rowHtml(baseRow, dt, true);
    expect(html).not.toContain("tl-item-del");
    expect(html).not.toContain("data-del-id");
  });

  it("shows the passage that matched instead of the start of the note", () => {
    const html = rowHtml({ ...baseRow, excerpt: "…die <b>Quersumme</b>…" }, dt);
    expect(html).toContain("…die &lt;b&gt;Quersumme&lt;/b&gt;…");
    expect(html).not.toContain("Body text here");
  });

  it("escapes row content against injection via message_id and tags", () => {
    const row = { message_id: '"><img src=x onerror=alert(1)>', preview: "hi", tags: ["<script>bad</script>"] };
    const html = rowHtml(row, dt, true);
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<script>");
  });

  it("caps rendered tags at 4 and adds a +N overflow chip", () => {
    const html = rowHtml(baseRow, dt, true);
    // 5 tags -> 4 plain chips (class="tl-chip") + 1 overflow chip (also
    // class="tl-chip", plain) = 5 matches of the bare (non-"intent") class.
    expect((html.match(/tl-chip"/g) || []).length).toBe(5);
    expect(html).toContain(">+1<"); // 5th tag folded into an overflow chip
  });

  it("renders an em dash instead of a time when there is no date", () => {
    const html = rowHtml(baseRow, null, true);
    expect(html).toContain(">–<");
  });
});

describe("shouldVirtualize", () => {
  it("stays on the grouped-by-day path at the threshold", () => {
    expect(shouldVirtualize(150)).toBe(false);
  });

  it("switches to windowed rendering just above the threshold", () => {
    expect(shouldVirtualize(151)).toBe(true);
  });
});

describe("isNearListBottom", () => {
  it("is false with more than a viewport of room left below", () => {
    expect(isNearListBottom({ scrollTop: 0, scrollHeight: 3000, clientHeight: 600 })).toBe(false);
  });

  it("is true within one viewport height of the end", () => {
    expect(isNearListBottom({ scrollTop: 2500, scrollHeight: 3000, clientHeight: 600 })).toBe(true);
  });
});

// This is the guard combination behind the infinite-scroll auto-loader: if
// any one of these checks were dropped, a near-bottom scroll position could
// re-fire "load more" repeatedly while a fetch is already in flight,
// hammering the API. Each test below isolates one guard.
describe("shouldLoadMore", () => {
  const nearBottom = { scrollTop: 2500, scrollHeight: 3000, clientHeight: 600 };
  const farFromBottom = { scrollTop: 0, scrollHeight: 3000, clientHeight: 600 };

  it("fires when virtualized, idle, more rows remain, and scrolled near the bottom", () => {
    expect(
      shouldLoadMore({ ...nearBottom, loading: false, loaded: 150, total: 500, virtualized: true })
    ).toBe(true);
  });

  it("does not fire while a load is already in flight", () => {
    expect(
      shouldLoadMore({ ...nearBottom, loading: true, loaded: 150, total: 500, virtualized: true })
    ).toBe(false);
  });

  it("does not fire once every row is already loaded", () => {
    expect(
      shouldLoadMore({ ...nearBottom, loading: false, loaded: 500, total: 500, virtualized: true })
    ).toBe(false);
  });

  it("does not fire on the non-virtualized path (pagination is the 'Mehr laden' button there)", () => {
    expect(
      shouldLoadMore({ ...nearBottom, loading: false, loaded: 150, total: 500, virtualized: false })
    ).toBe(false);
  });

  it("does not fire far from the bottom", () => {
    expect(
      shouldLoadMore({ ...farFromBottom, loading: false, loaded: 150, total: 500, virtualized: true })
    ).toBe(false);
  });
});

// TimelineView is this VirtualList's first real consumer, and per the
// utility's own comment, an un-laid-out container (clientHeight 0) falls
// back to a 640px viewport assumption rather than rendering nothing. jsdom
// never computes real layout, so `container.clientHeight` is always 0 here
// — exactly the "before layout" case — making this the natural place to
// confirm that fallback actually produces rows instead of an empty list.
describe("VirtualList against an unlaid-out container (task-5's first real usage)", () => {
  it("uses the documented 640px fallback when clientHeight is 0, instead of rendering zero rows", () => {
    document.body.innerHTML = `<div id="list"></div>`;
    const container = document.getElementById("list");
    expect(container.clientHeight).toBe(0); // confirms the scenario, not just asserts the outcome

    const renderRow = vi.fn((i) => `<div class="row" data-i="${i}"></div>`);
    const vlist = new VirtualList({ container, rowHeight: 64, overscan: 3, renderRow });
    vlist.setTotal(1000);

    // windowFor({scrollTop:0, viewportHeight:640, rowHeight:64, total:1000, overscan:3}):
    // visible = ceil(640/64) = 10; rawStart = 0 - 3 = -3 (clamped to 0);
    // end = min(1000, rawStart + visible + overscan*2) = min(1000, -3+10+6) = 13.
    // If the 640 fallback weren't applied (e.g. a real 0 viewportHeight got
    // through instead), visible would be 0 and end would clamp to 0 — no rows.
    expect(renderRow).toHaveBeenCalledTimes(13);
    expect(container.querySelectorAll(".row").length).toBe(13);

    vlist.destroy();
  });
});

/**
 * VirtualList positions its window as `index * rowHeight`, so every rendered
 * row must really be rowHeight tall. `.tl-item` is content-sized above a 44px
 * floor and `rowHtml` emits the sub-line and the chip row only when the note
 * has them, so a bare untagged row is ~44px and a full one ~70px — the
 * variance is content-driven and no amount of "keep the CSS in sync" fixes it.
 * The fix scopes the uniform height to the windowed path via a marker class,
 * leaving the common (<= 150 rows) list compact.
 *
 * jsdom computes no layout, so the height itself cannot be observed here. What
 * IS checkable, and what actually broke, is (a) that the marker class tracks
 * the windowed path exactly and (b) that the CSS rule behind it is driven by
 * the same ROW_HEIGHT constant the math uses rather than a second copy of the
 * number.
 */
const SRC = readFileSync(resolve(process.cwd(), "src/components/timeline-view.js"), "utf8");

/** Derived, never hardcoded: VIRTUALIZE_ABOVE is module-private, so probe the
 *  exported predicate for the first row count that takes the windowed path. */
const VIRTUALIZE_ABOVE_PLUS_ONE = (() => {
  for (let n = 1; n <= 5000; n++) if (shouldVirtualize(n)) return n;
  throw new Error("shouldVirtualize never returns true — the probe below would test nothing");
})();

/** Body of a top-level rule in the injected CSS template literal. Anchored to
 *  a line start so `.tl-item` cannot accidentally match inside the
 *  `.tl-virtualized .tl-item` selector, and brace-counted rather than
 *  `[^}]*` so a `${...}` interpolation inside the rule does not truncate it. */
function ruleBody(selector) {
  const m = new RegExp(`\\n\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\{`).exec(SRC);
  if (!m) return null;
  const open = m.index + m[0].length - 1;
  let depth = 0;
  for (let i = open; i < SRC.length; i++) {
    if (SRC[i] === "{") depth++;
    else if (SRC[i] === "}" && --depth === 0) return SRC.slice(open + 1, i);
  }
  return null;
}

/** Builds the minimum `this` _renderList needs, so the render-path branch can
 *  be exercised without a live TimelineView (which wants d3, fetch and a
 *  laid-out chart). The prototype methods under test are the real ones. */
function fakeTimeline(rowCount) {
  document.body.innerHTML = `<div class="tl-list" id="tlL"><div class="tl-list-inner" id="tlI"></div></div>`;
  return {
    listEl: document.getElementById("tlL"),
    listInnerEl: document.getElementById("tlI"),
    _virtual: null,
    _total: rowCount,
    _results: Array.from({ length: rowCount }, (_, i) => ({ message_id: `m${i}`, preview: `Notiz ${i}` })),
    _rowHtml: (r) => `<div class="tl-item" data-id="${r.message_id}"></div>`,
    _itemDate: () => new Date("2026-07-30T10:15:00Z"),
    _renderList: TimelineView.prototype._renderList,
    _renderListShell: TimelineView.prototype._renderListShell,
    _teardownVirtual: TimelineView.prototype._teardownVirtual,
  };
}

describe("the windowed path enforces its own uniform-row-height precondition", () => {
  it("marks the scroll container while windowed and unmarks it on the way back", () => {
    const t = fakeTimeline(VIRTUALIZE_ABOVE_PLUS_ONE);
    t._renderList();
    expect(t._virtual, "did not actually take the windowed path").toBeTruthy();
    expect(t.listEl.querySelectorAll(".tl-item").length, "windowed path rendered no rows").toBeGreaterThan(0);
    expect(
      t.listEl.classList.contains("tl-virtualized"),
      "windowed rows are positioned at index * ROW_HEIGHT but nothing pins them to that height"
    ).toBe(true);

    // Back below the threshold (a delete, or a filter that narrows the range).
    t._results = t._results.slice(0, 10);
    t._total = 10;
    t._renderList();
    expect(t._virtual, "VirtualList was not torn down").toBeNull();
    expect(
      t.listEl.classList.contains("tl-virtualized"),
      "the marker outlived the windowed path — the compact list would keep rendering fixed-height rows"
    ).toBe(false);
  });

  it("drops the marker when the list empties out entirely", () => {
    const t = fakeTimeline(VIRTUALIZE_ABOVE_PLUS_ONE);
    t._renderList();
    expect(t.listEl.classList.contains("tl-virtualized")).toBe(true);
    t._results = [];
    t._renderList();
    expect(t.listEl.classList.contains("tl-virtualized")).toBe(false);
  });

  it("pins .tl-item to the interpolated ROW_HEIGHT, so the math and the CSS cannot be two numbers", () => {
    const body = ruleBody(".tl-virtualized .tl-item");
    expect(body, "no `.tl-virtualized .tl-item` rule in the injected CSS").not.toBeNull();
    expect(
      body,
      "the height is a second, hand-copied number instead of the ROW_HEIGHT the windowing math uses"
    ).toMatch(/(^|;)height:\$\{ROW_HEIGHT\}px(;|$)/);
    expect(body, "a taller-than-expected row would overlap the row beneath it").toContain("overflow:hidden");
  });

  it("leaves the non-windowed rows content-sized, so the common case keeps its compact look", () => {
    const body = ruleBody(".tl-item");
    expect(body, "no base `.tl-item` rule found — the extraction above is broken, not the CSS").not.toBeNull();
    expect(body).toContain("min-height:var(--touch-min)");
    expect(
      body.replace(/min-height/g, ""),
      "a fixed height on the base rule inflates every row of every non-virtualized list"
    ).not.toMatch(/height:/);
  });

  it("keeps ROW_HEIGHT a real number at or above the touch minimum", () => {
    // Anti-vacuous: if the constant were renamed or removed, the interpolation
    // assertion above would still pass against a stale-looking rule body.
    const m = /const ROW_HEIGHT = (\d+);/.exec(SRC);
    expect(m, "ROW_HEIGHT is no longer declared as a plain number").not.toBeNull();
    expect(Number(m[1])).toBeGreaterThanOrEqual(44); // --touch-min
  });
});
