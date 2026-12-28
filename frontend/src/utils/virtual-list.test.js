import { describe, it, expect } from "vitest";
import { windowFor } from "./virtual-list.js";

const base = { rowHeight: 64, viewportHeight: 640, total: 1000, overscan: 3 };

describe("windowFor", () => {
  it("starts at zero when unscrolled", () => {
    const w = windowFor({ ...base, scrollTop: 0 });
    expect(w.start).toBe(0);
    expect(w.padTop).toBe(0);
  });

  it("renders the viewport plus overscan", () => {
    const w = windowFor({ ...base, scrollTop: 0 });
    // 640 / 64 = 10 visible, + 3 overscan below
    expect(w.end).toBe(13);
  });

  it("moves the window as it scrolls", () => {
    const w = windowFor({ ...base, scrollTop: 640 });
    expect(w.start).toBe(7); // 10 - 3 overscan
    expect(w.padTop).toBe(7 * 64);
  });

  it("never starts before zero", () => {
    const w = windowFor({ ...base, scrollTop: 64 });
    expect(w.start).toBe(0);
    expect(w.padTop).toBe(0);
  });

  it("never ends past the total", () => {
    const w = windowFor({ ...base, scrollTop: 1000 * 64 });
    expect(w.end).toBe(1000);
    expect(w.padBottom).toBe(0);
  });

  it("keeps padTop + rendered + padBottom equal to the full height", () => {
    const w = windowFor({ ...base, scrollTop: 3200 });
    const rendered = (w.end - w.start) * base.rowHeight;
    expect(w.padTop + rendered + w.padBottom).toBe(base.total * base.rowHeight);
  });

  it("renders everything when the total fits the viewport", () => {
    const w = windowFor({ ...base, total: 5, scrollTop: 0 });
    expect(w.start).toBe(0);
    expect(w.end).toBe(5);
    expect(w.padBottom).toBe(0);
  });

  it("handles an empty list", () => {
    const w = windowFor({ ...base, total: 0, scrollTop: 0 });
    expect(w).toEqual({ start: 0, end: 0, padTop: 0, padBottom: 0 });
  });
});
