import { describe, it, expect } from "vitest";
import { stripPastedColors } from "./focus-writer.js";

describe("stripPastedColors", () => {
  it("drops a pasted page's text colour but keeps other styles", () => {
    const out = stripPastedColors('<p><span style="color: rgb(245, 245, 245); font-weight: 700">hi</span></p>');
    expect(out).not.toMatch(/color/);
    expect(out).toMatch(/font-weight: 700/);
    expect(out).toMatch(/hi/);
  });

  it("keeps colours copied inside the editor", () => {
    const html = '<p data-pm-slice="1 1 []"><span style="color: #ef4444">red</span></p>';
    expect(stripPastedColors(html)).toBe(html);
  });
});
