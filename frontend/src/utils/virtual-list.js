/**
 * Windowed list rendering.
 *
 * The windowing math is a pure function so it can be tested without layout;
 * VirtualList is the thin DOM wrapper around it.
 *
 * Uniform row height is a PRECONDITION, not an observation: padTop/padBottom
 * are computed as index * rowHeight, so if the rendered rows are shorter than
 * rowHeight the content drifts upward relative to the scrollbar — a blank
 * strip at the bottom, rows sliding relative to the finger, and a scroll
 * height that does not match the real content. It is the caller's job to make
 * every row exactly rowHeight tall, in CSS, for as long as the list is
 * windowed. The timeline does this with a `.tl-virtualized` marker class on
 * its scroll container (see ROW_HEIGHT in components/timeline-view.js), scoped
 * so the non-windowed list keeps its content-sized rows.
 *
 * That precondition is also why rowHeight is a required option rather than
 * something measured: there is nothing meaningful to measure until the caller
 * has enforced it.
 */

export function windowFor({ scrollTop, viewportHeight, rowHeight, total, overscan = 3 }) {
  if (!total) return { start: 0, end: 0, padTop: 0, padBottom: 0 };

  const visible = Math.ceil(viewportHeight / rowHeight);
  const rawStart = Math.floor(scrollTop / rowHeight) - overscan;
  const start = Math.max(0, rawStart);
  // Use rawStart (pre-clamp), not start, so overscan lost to clamping at the
  // top of the list isn't wrongly redistributed to the bottom of the window.
  const end = Math.min(total, rawStart + visible + overscan * 2);

  return {
    start,
    end,
    padTop: start * rowHeight,
    padBottom: (total - end) * rowHeight,
  };
}

export class VirtualList {
  constructor({ container, rowHeight, overscan = 3, renderRow }) {
    this.container = container;
    this.rowHeight = rowHeight;
    this.overscan = overscan;
    this.renderRow = renderRow;
    this.total = 0;
    this._frame = null;

    this._onScroll = () => {
      if (this._frame) return;
      this._frame = requestAnimationFrame(() => {
        this._frame = null;
        this.refresh();
      });
    };
    this.container.addEventListener("scroll", this._onScroll, { passive: true });
  }

  setTotal(total) {
    this.total = total;
    this.refresh();
  }

  refresh() {
    const { start, end, padTop, padBottom } = windowFor({
      scrollTop: this.container.scrollTop,
      viewportHeight: this.container.clientHeight || 640,
      rowHeight: this.rowHeight,
      total: this.total,
      overscan: this.overscan,
    });

    const rows = [];
    for (let i = start; i < end; i++) rows.push(this.renderRow(i));

    this.container.innerHTML =
      `<div style="height:${padTop}px"></div>` +
      rows.join("") +
      `<div style="height:${padBottom}px"></div>`;
  }

  destroy() {
    cancelAnimationFrame(this._frame);
    this.container.removeEventListener("scroll", this._onScroll);
  }
}
