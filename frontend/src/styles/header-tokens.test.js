import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Header controls used to disagree on geometry: .header-btn carried an 8px
 * radius next to .cmd-pill's 9px, the desktop block spelled 40px out three
 * separate times, and the gap was written as 0.5rem, 1rem and 12px in three
 * places. Nothing errors when they drift — the row just looks subtly wrong,
 * which is exactly the class of bug nobody files.
 *
 * Every header control derives from the three tokens instead. A raw px height
 * or radius on one of these selectors is what this test exists to catch.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const tokens = stripComments(read("src/styles/tokens.css"));
const shell = stripComments(read("src/styles/shell.css"));

const HEADER_CONTROLS = [".cmd-pill", ".view-seg", ".view-seg button", ".header-btn"];

/** Every declaration block in `css` whose selector list contains `selector`
 *  as a whole token (so ".view-seg" does not match ".view-seg button"). */
function blocksFor(css, selector) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    const selectors = m[1].split(",").map((s) => s.trim());
    if (selectors.includes(selector)) out.push(m[2]);
  }
  return out;
}

describe("header control tokens", () => {
  it("defines all three tokens on :root", () => {
    for (const token of ["--header-control-height", "--header-control-radius", "--header-gap"]) {
      expect(tokens, `${token} is not defined in tokens.css`).toMatch(
        new RegExp(`${token}\\s*:`)
      );
    }
  });

  it("overrides height and gap at the desktop breakpoint", () => {
    const desktop = /@media\s*\(min-width:\s*1024px\)\s*\{[\s\S]*?\n\}/.exec(tokens);
    expect(desktop, "tokens.css has no @media (min-width: 1024px) block").not.toBeNull();
    expect(desktop[0]).toMatch(/--header-control-height\s*:/);
    expect(desktop[0]).toMatch(/--header-gap\s*:/);
  });

  it("gives every header control its height from the token", () => {
    for (const sel of HEADER_CONTROLS) {
      const blocks = blocksFor(shell, sel);
      expect(blocks.length, `shell.css has no rule for ${sel}`).toBeGreaterThan(0);
      const heights = blocks.join("\n").match(/(?:min-)?height\s*:\s*([^;]+)/g) || [];
      expect(heights.length, `${sel} declares no height at all`).toBeGreaterThan(0);
      for (const decl of heights) {
        expect(
          decl,
          `${sel} declares a raw height ("${decl.trim()}") instead of var(--header-control-height)`
        ).toMatch(/var\(--header-control-height\)/);
      }
    }
  });

  it("gives every header control its radius from the token", () => {
    for (const sel of HEADER_CONTROLS) {
      const blocks = blocksFor(shell, sel);
      expect(blocks.length, `shell.css has no rule for ${sel}`).toBeGreaterThan(0);
      const radii = blocks.join("\n").match(/border-radius\s*:\s*([^;]+)/g) || [];
      // Without this the loop below is vacuous: a control that declares no
      // border-radius at all iterates zero times and passes. Deleting
      // .cmd-pill's radius used to leave this guard green — the same defect the
      // sibling height check three lines up already guards against.
      expect(radii.length, `${sel} declares no border-radius at all`).toBeGreaterThan(0);
      for (const decl of radii) {
        expect(
          decl,
          `${sel} declares a raw radius ("${decl.trim()}") instead of var(--header-control-radius)`
        ).toMatch(/var\(--header-control-radius\)/);
      }
    }
  });

  it("spaces the header from the gap token", () => {
    const header = blocksFor(shell, ".app-header").join("\n");
    expect(header).toMatch(/gap\s*:\s*var\(--header-gap\)/);
    const desktopHeader = /@media\s*\(min-width:\s*1024px\)\s*\{[\s\S]*\}/.exec(shell)?.[0] || "";
    expect(
      /\.app-header\s*\{[^}]*gap\s*:\s*(?!var\(--header-gap\))/.test(desktopHeader),
      "the desktop block re-declares .app-header's gap with a literal; override the token instead"
    ).toBe(false);
  });
});
