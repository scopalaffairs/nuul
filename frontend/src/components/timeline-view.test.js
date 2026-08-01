import { describe, it, expect, vi } from "vitest";
import { rowHtml, shouldVirtualize, isNearListBottom, shouldLoadMore } from "./timeline-view.js";
import { VirtualList } from "../utils/virtual-list.js";

describe("rowHtml", () => {
  const baseRow = {
    message_id: "abc123",
    preview: "# Title\nBody text here",
    intent: "idea",
    tags: ["a", "b", "c", "d", "e"],
  };
  const dt = new Date("2026-07-30T10:15:00Z");

  it("includes the delete button when showDelete is true (desktop path)", () => {
    const html = rowHtml(baseRow, dt, true);
    expect(html).toContain("tl-item-del");
    expect(html).toContain('data-del-id="abc123"');
  });

  it("omits the delete button when showDelete is false (phone path — reached via long-press instead)", () => {
    const html = rowHtml(baseRow, dt, false);
    expect(html).not.toContain("tl-item-del");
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
