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
 * uses). The one dead module left in the tree, wellness-dashboard.js, is
 * deliberately out of scope: it still carries the ad-hoc raw z-index values
 * (9999, 10000, ...) that predate the --z-* scale and is not this guard's
 * concern until/unless it is wired back into the live app.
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

  /**
   * The check above only flags values ABOVE --z-toast, which left the entire
   * --z-rail..--z-toast interior unguarded — and that interior is where every
   * one of this branch's z-order defects has actually lived. Three raw
   * `z-index: 1000` declarations sat inside it undetected: .fum-overlay
   * (file-upload-modal.css), .conversation-modal and .dropdown-menu
   * (focus-writer.css). All three happened to equal --z-sheet exactly, so
   * nothing was visibly broken — but a raw number cannot move when the scale
   * moves, so the next time a token is renumbered they would silently land in
   * the wrong layer. .fum-overlay's own sibling, .drawing-modal, was migrated
   * onto a token in an earlier fix wave; this one was simply missed.
   *
   * Values BELOW --z-rail stay legal as bare numbers. Those are local
   * orderings inside one component's own stacking context (graph-view's
   * controls over its canvas, node-hover-card's dock, timeline-view's sticky
   * day header). They express "above my own sibling", not a position in the
   * app-wide layer stack, and giving them tokens would imply a cross-component
   * relationship that does not exist.
   */
  const RAW_Z_INDEX_ALLOWLIST = [
    // Intentionally empty. Every raw z-index in live code today is below
    // --z-rail and needs no exemption. If a genuinely app-wide value ever
    // cannot be expressed as a token, add it here as
    // { file, value, reason } with a reason a reviewer can check against the
    // source — and prefer adding or reusing a token first. Do not raise the
    // --z-rail threshold to make a failure go away; that re-opens exactly the
    // blind spot this test was added to close.
  ];

  it("uses tokens, not bare numbers, for any z-index at or above --z-rail", () => {
    const scale = readScaleFromTokens();
    const zRail = scale["--z-rail"];

    const liveFiles = [
      ...stylesheetsFromIndexHtml(),
      ...[...walkLiveSources()].filter((f) => f.endsWith(".js")),
    ];

    const offenders = [];
    let bareNumbersSeen = 0;

    for (const file of liveFiles) {
      for (const raw of zIndexDeclarationsIn(read(file))) {
        if (!/^-?\d+(?:\.\d+)?$/.test(raw)) continue; // token or calc() — fine
        bareNumbersSeen++;
        const value = Number(raw);
        if (value < zRail) continue;
        if (RAW_Z_INDEX_ALLOWLIST.some((e) => e.file === file && e.value === value)) continue;
        offenders.push(
          `${file}: bare "z-index: ${raw}" is at or above --z-rail (${zRail}) — use a --z-* token ` +
            `so it moves with the scale`
        );
      }
    }

    // Anti-vacuous-pass safeguard: if the live-source walk or the z-index
    // parsing breaks, bareNumbersSeen drops to 0 and the offenders check
    // below passes having inspected nothing. Live code legitimately contains
    // several sub---z-rail bare numbers, so this floor stays meaningful even
    // once every app-wide value is tokenized.
    expect(
      bareNumbersSeen,
      `expected to find several bare numeric z-index declarations (the legal sub---z-rail ones) ` +
        `across ${liveFiles.length} live files; got ${bareNumbersSeen}. If this dropped to zero, the ` +
        `live-source walk or the z-index parsing in this test broke rather than live code actually ` +
        `having none.`
    ).toBeGreaterThanOrEqual(5);

    expect(offenders, `bare z-index inside the token scale: ${offenders.join(" | ")}`).toEqual([]);
  });
});

/**
 * .bottom-nav declares `z-index: var(--z-nav)` with no `position`, which
 * reads like a dead declaration and was reported as one. It is not: per CSS
 * Flexbox §4.3 a flex item's z-index applies, and creates a stacking
 * context, even at position: static — and .bottom-nav is a direct child of
 * .app-container, which is display: flex.
 *
 * That distinction is load-bearing. .bubble-menu.format-bar is position:
 * fixed at the same --z-nav token, inside .editor-area — an earlier sibling
 * that creates no stacking context, so the format bar competes in the root
 * stacking context. The two tie at --z-nav and document order puts
 * .bottom-nav on top. Remove .bottom-nav's z-index and it falls to auto,
 * handing the win to the format bar. They are shown and hidden by
 * independent events, so there is a window where both are on screen and
 * overlapping at the bottom edge.
 *
 * The whole argument rests on .bottom-nav being a flex item. Nothing
 * asserted that, so a refactor of .app-container away from flex would
 * silently turn a real declaration into a dead one with no test objecting.
 */
describe("z-order guard — .bottom-nav's z-index depends on it being a flex item", () => {
  /** The declaration body of `selector { ... }` in a stylesheet. */
  function ruleBody(css, selector) {
    const re = new RegExp(`(^|[},])\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{([^{}]*)\\}`, "m");
    const m = css.match(re);
    if (!m) throw new Error(`z-order-guard: shell.css has no "${selector} { ... }" rule to inspect`);
    return m[2];
  }

  it("keeps .app-container a flex container and .bottom-nav its direct child", () => {
    const css = read("src/styles/shell.css");

    expect(
      ruleBody(css, ".app-container"),
      ".app-container is no longer display: flex — .bottom-nav's z-index only applies because " +
        ".bottom-nav is a FLEX ITEM (CSS Flexbox §4.3). Either restore the flex container or give " +
        ".bottom-nav an explicit position, otherwise its z-index goes inert and .bubble-menu.format-bar " +
        "starts painting over the nav during the window where both are visible."
    ).toMatch(/display:\s*flex/);

    expect(
      ruleBody(css, ".bottom-nav"),
      ".bottom-nav no longer declares z-index: var(--z-nav) — see the comment above this rule in " +
        "shell.css before removing it; it is not the dead declaration it looks like."
    ).toMatch(/z-index:\s*var\(--z-nav\)/);

    // Being a flex ITEM requires being a DIRECT child of the flex container.
    // Wrapping .bottom-nav in any new element would break the chain without
    // touching either CSS rule above, so walk index.html's tag nesting and
    // require .bottom-nav to appear at depth 0 inside .app-container.
    expect(
      bottomNavDepthInAppContainer(read("index.html")),
      ".bottom-nav is no longer a DIRECT child of .app-container — a wrapper element in between makes " +
        "it a flex item of the wrapper instead, so its z-index no longer orders it against .editor-area. " +
        "(-1 means it was not found inside .app-container at all.)"
    ).toBe(0);
  });
});

/** Nesting depth of `<nav class="bottom-nav">` relative to the inside of
 *  `<div class="app-container">`; 0 means direct child, -1 means absent. */
function bottomNavDepthInAppContainer(html) {
  const open = html.match(/<div class="app-container"[^>]*>/);
  if (!open) throw new Error('z-order-guard: index.html has no <div class="app-container"> to inspect');

  const VOID = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"]);
  const inner = html.slice(open.index + open[0].length);

  let depth = 0;
  for (const m of inner.matchAll(/<(\/?)([a-zA-Z][\w-]*)([^>]*)>/g)) {
    const closing = m[1] === "/";
    const tag = m[2].toLowerCase();
    const attrs = m[3];

    if (!closing && /\bclass\s*=\s*"[^"]*\bbottom-nav\b/.test(attrs)) return depth;
    if (VOID.has(tag) || /\/\s*$/.test(attrs)) continue;
    if (closing) {
      if (depth === 0) break; // this one closes .app-container itself
      depth--;
    } else {
      depth++;
    }
  }
  return -1;
}
