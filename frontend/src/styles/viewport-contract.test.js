import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { BREAKPOINTS } from "../services/viewport.js";
import { stylesheetsFromIndexHtml } from "./live-sources.js";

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
      .map((m) => Number(m[1]));
    // A set, not a list. The contract is which breakpoints exist, not how many
    // blocks use each: the desktop query is written twice on purpose — once for
    // layout, once for icon sizing next to the sprite rules it belongs with —
    // and merging them to satisfy a length check would scatter the reasoning.
    // Every distinct value must still be one viewport.js knows.
    expect([...new Set(minWidths)].sort((a, b) => a - b)).toEqual([
      BREAKPOINTS.tablet,
      BREAKPOINTS.desktop,
    ]);
    expect(minWidths.length, "expected at least one query per breakpoint").toBeGreaterThanOrEqual(2);
  });

  // The check above only ever read shell.css, so the rest of the live CSS
  // could disagree with the system and nothing said so — conversation-modal.css
  // and tiptap-extensions.css both carried `@media (max-width: 768px)`, a
  // breakpoint belonging to no device class here. At a 700px viewport that
  // meant the tablet rules (min-width: 640px) and the phone rules
  // (max-width: 768px) both applied, so "phone" and "tablet" overlapped for a
  // 128px-wide band. Sweeping every <link>ed sheet is only possible because
  // the file list is derived from index.html rather than hardcoded.
  it("every live stylesheet is mobile-first on the viewport.js breakpoints", () => {
    const allowed = [BREAKPOINTS.tablet, BREAKPOINTS.desktop];
    const offenders = [];
    let widthQueriesSeen = 0;

    for (const file of stylesheetsFromIndexHtml()) {
      const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      for (const m of css.matchAll(/@media[^{]*/g)) {
        const head = m[0].trim();
        // Feature queries — (hover: hover), (prefers-color-scheme: dark),
        // (prefers-reduced-motion: reduce) — carry no width and are not
        // breakpoints; only width-based queries are in scope here.
        if (!/\d+px/.test(head)) continue;
        widthQueriesSeen++;

        if (/max-width/.test(head)) {
          offenders.push(`${file}: desktop-first query "${head}" — invert it to a min-width restore`);
        }
        for (const w of head.matchAll(/min-width:\s*(\d+)px/g)) {
          const px = Number(w[1]);
          if (!allowed.includes(px)) {
            offenders.push(
              `${file}: "${head}" uses ${px}px, which is not a viewport.js breakpoint (${allowed.join(", ")})`
            );
          }
        }
      }
    }

    // Anti-vacuous-pass safeguard: if the sheet derivation or the @media
    // scan broke, the loop above inspects nothing and this test passes by
    // finding no offenders in no files.
    expect(
      widthQueriesSeen,
      `expected a substantial number of width-based @media queries across the live stylesheets; ` +
        `got ${widthQueriesSeen}. If this dropped near zero, the sheet derivation or the scan in ` +
        `this test broke rather than the stylesheets actually losing their responsive rules.`
    ).toBeGreaterThanOrEqual(10);

    expect(offenders, `breakpoint violations: ${offenders.join(" | ")}`).toEqual([]);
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
