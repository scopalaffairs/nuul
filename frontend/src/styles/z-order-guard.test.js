import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

const ROOT = process.cwd();
const read = (repoPath) => readFileSync(resolve(ROOT, repoPath), "utf8");

/**
 * This is the THIRD z-order defect on this branch (see task-6-7-report.md).
 * Two prior rounds each fixed a popup/dialog that had drifted above --z-toast
 * or below --z-sheet without anything noticing. Nothing enforced the scale
 * itself, and nothing enforced that live code actually stays inside it — so
 * this guard exists to make a fourth recurrence loud instead of silent.
 *
 * "Live" = reachable from index.html -> src/main-focus.js, per the shared
 * walk in live-sources.js (the same derivation main-css-liveness.test.js
 * uses). Dead modules are deliberately out of scope: they still carry the
 * ad-hoc raw z-index values (9999, 10000, 30000, ...) that predate the
 * --z-* scale and are not this guard's concern until/unless they are wired
 * back into the live app.
 */

/** The token scale's *names*, in the order tokens.css's own comment declares
 *  they must sit in a --z-rail < --z-nav < --z-overlay < --z-sheet <
 *  --z-prompt < --z-toast). The NUMBERS behind each name are read from
 *  tokens.css below, never restated here — this array only fixes which name
 *  is supposed to outrank which, not by how much. */
const SCALE_ORDER = ["--z-rail", "--z-nav", "--z-overlay", "--z-sheet", "--z-prompt", "--z-toast"];

/** Pulls every `--z-foo: <number>;` custom-property definition out of
 *  tokens.css into a { "--z-foo": number } map. Throws if a name in
 *  SCALE_ORDER is missing from the file — a silently-absent token would
 *  otherwise make every assertion below vacuously pass by comparing
 *  `undefined` values with nothing to complain about. */
function readScaleFromTokens() {
  const css = readFileSync(resolve(ROOT, "src/styles/tokens.css"), "utf8");
  const map = {};
  for (const match of css.matchAll(/(--z-[\w-]+):\s*(-?\d+(?:\.\d+)?)\s*;/g)) {
    map[match[1]] = Number(match[2]);
  }
  for (const name of SCALE_ORDER) {
    if (!(name in map)) {
      throw new Error(`tokens.css defines no "${name}: <number>;" — z-order-guard cannot verify the scale`);
    }
  }
  return map;
}

/** Every `z-index: <value>;` or `z-index: <value>}` declaration in `text`
 *  (the `}` alternative covers minified injected CSS with no trailing
 *  semicolon before the closing brace, e.g. node-hover-card.js's
 *  `.nhc-dock{...z-index:5}`). Comments are stripped first so a commented-out
 *  z-index can't be mistaken for a live one. */
function zIndexDeclarationsIn(text) {
  const withoutComments = text.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...withoutComments.matchAll(/z-index:\s*([^;}]+)[;}]/g)].map((m) => m[1].trim());
}

/** Resolves one z-index declaration's raw text to a number, given the token
 *  scale map. Recognizes: a bare number, `var(--z-foo)`, and
 *  `calc(var(--z-foo) + N)` / `calc(var(--z-foo) - N)` (shell.css's sheet
 *  stacks one above its own backdrop this way). Anything else throws rather
 *  than being silently skipped — an unrecognized shape must not make this
 *  guard blind to it. */
function resolveZIndex(raw, scale) {
  let m = raw.match(/^-?\d+(?:\.\d+)?$/);
  if (m) return Number(raw);

  m = raw.match(/^var\(\s*(--[\w-]+)\s*\)$/);
  if (m) {
    if (!(m[1] in scale)) throw new Error(`z-order-guard: unresolvable token "${m[1]}" in "z-index: ${raw}"`);
    return scale[m[1]];
  }

  m = raw.match(/^calc\(\s*var\(\s*(--[\w-]+)\s*\)\s*([+-])\s*(\d+(?:\.\d+)?)\s*\)$/);
  if (m) {
    if (!(m[1] in scale)) throw new Error(`z-order-guard: unresolvable token "${m[1]}" in "z-index: ${raw}"`);
    return scale[m[1]] + (m[2] === "+" ? 1 : -1) * Number(m[3]);
  }

  throw new Error(
    `z-order-guard: could not parse "z-index: ${raw}" — recognized shapes are a bare number, ` +
      `var(--z-foo), or calc(var(--z-foo) +/- N). If a new shape is legitimate, teach resolveZIndex ` +
      `about it rather than letting it fall through unchecked.`
  );
}

describe("z-order guard — token scale", () => {
  it("keeps --z-rail < --z-nav < --z-overlay < --z-sheet < --z-prompt < --z-toast", () => {
    const scale = readScaleFromTokens();
    for (let i = 1; i < SCALE_ORDER.length; i++) {
      const prev = SCALE_ORDER[i - 1];
      const cur = SCALE_ORDER[i];
      expect(
        scale[prev],
        `${prev} (${scale[prev]}) must be less than ${cur} (${scale[cur]}) — tokens.css scale is out of order`
      ).toBeLessThan(scale[cur]);
    }
  });
});

describe("z-order guard — live code stays inside the scale", () => {
  it("no z-index in a live static stylesheet or JS-injected CSS outranks --z-toast", () => {
    const scale = readScaleFromTokens();
    const zToast = scale["--z-toast"];

    const liveCssFiles = stylesheetsFromIndexHtml();
    const liveJsFiles = [...walkLiveSources()].filter((f) => f.endsWith(".js"));
    const liveFiles = [...liveCssFiles, ...liveJsFiles];

    const offenders = [];
    let totalDeclarations = 0;

    for (const file of liveFiles) {
      const text = read(file);
      for (const raw of zIndexDeclarationsIn(text)) {
        totalDeclarations++;
        const value = resolveZIndex(raw, scale);
        if (value > zToast) {
          offenders.push(`${file}: z-index: ${raw} (resolves to ${value}, > --z-toast's ${zToast})`);
        }
      }
    }

    // Anti-vacuous-pass safeguard, same technique as touch-contract.test.js:
    // if the live-source walk or the z-index regex above ever breaks (e.g.
    // index.html stops listing <link rel="stylesheet">, or a syntax change
    // makes the regex stop matching), totalDeclarations could silently drop
    // to 0 and the offenders check below would pass by finding nothing to
    // complain about. A minimum count turns that into a loud failure.
    expect(
      totalDeclarations,
      `expected a substantial number of z-index declarations across ${liveFiles.length} live files; ` +
        `got ${totalDeclarations}. If this dropped near zero, the live-source walk or the z-index ` +
        `parsing in this test likely broke rather than live code actually dropping its z-index usage.`
    ).toBeGreaterThanOrEqual(15);

    expect(offenders, `z-index above --z-toast in live code: ${offenders.join(" | ")}`).toEqual([]);
  });
});
