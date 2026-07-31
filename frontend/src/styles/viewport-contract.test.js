import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { BREAKPOINTS } from "../services/viewport.js";

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");

describe("viewport contract", () => {
  it("index.html opts into the safe-area viewport", () => {
    const html = read("index.html");
    expect(html).toMatch(/<meta name="viewport"[^>]*viewport-fit=cover/);
  });

  it("index.html links tokens.css before every other stylesheet", () => {
    const html = read("index.html");
    const links = [...html.matchAll(/<link rel="stylesheet" href="\.\/src\/styles\/([^"]+)"/g)].map((m) => m[1]);
    expect(links[0]).toBe("tokens.css");
  });

  it("tokens.css defines the safe-area and touch tokens", () => {
    const css = read("src/styles/tokens.css");
    for (const token of ["--safe-t", "--safe-r", "--safe-b", "--safe-l", "--touch-min", "--touch-nav", "--kb-height", "--bottom-nav-h"]) {
      expect(css).toContain(token);
    }
  });

  // shell.js's comment claims "Mobile-first: base = phone, min-width queries
  // add tablet/desktop" and that these stay in sync with services/viewport.js
  // (the "single source of truth for device class" per that file's own
  // header comment) — but nothing ever asserted it. Changing shell.css's
  // tablet query to e.g. `min-width: 700px` previously passed every test:
  // CSS and JS would silently disagree on where "tablet" starts.
  it("shell.css breakpoints match viewport.js BREAKPOINTS", () => {
    const css = read("src/styles/shell.css");
    const minWidths = [...css.matchAll(/@media\s*\(min-width:\s*(\d+)px\)/g)]
      .map((m) => Number(m[1]))
      .sort((a, b) => a - b);
    expect(minWidths).toEqual([BREAKPOINTS.tablet, BREAKPOINTS.desktop]);
  });

  it("no full-height rule uses bare 100vh without a dvh companion", () => {
    for (const file of ["index.html", "src/styles/main.css", "src/styles/conversation-modal.css"]) {
      const src = read(file);
      const lines = src.split("\n");
      lines.forEach((line, i) => {
        if (/height:\s*100vh/.test(line)) {
          const next = lines[i + 1] || "";
          expect(next, `${file}:${i + 1} uses 100vh with no dvh fallback on the following line`).toMatch(/100dvh/);
        }
      });
    }
  });
});
