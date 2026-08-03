import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

const ROOT = process.cwd();
const read = (repoPath) => readFileSync(resolve(ROOT, repoPath), "utf8");

/**
 * DERIVED, never hardcoded. Both lists below used to be hand-written arrays,
 * and both drifted: a hand-written SHEETS list missed conversation-modal.css
 * and tiptap-extensions.css (both <link>ed in index.html), and a hand-written
 * INJECTORS list missed context-panel.js, focus-writer.js,
 * note-link-autocomplete.js and tiptap-codeblock-nodeview.js. That was the
 * THIRD occurrence of "the guard covers a stale subset of the live set" on
 * this branch — a reviewer proved it by injecting unguarded :hover rules and
 * sub-44px controls into the uncovered files and watching every test stay
 * green.
 *
 * live-sources.js already exports the reachability walk that z-order-guard
 * and main-css-liveness use; deriving from it here means a newly <link>ed
 * stylesheet or a newly written style-injecting component is covered the
 * moment it goes live, with nothing to remember to update.
 *
 * SHEETS entries are repo-relative paths ("src/styles/shell.css"), because
 * that is what stylesheetsFromIndexHtml() returns — DECORATIVE_ALLOWLIST
 * `file` fields must use the same form.
 */
const SHEETS = stylesheetsFromIndexHtml();

/** A module is a CSS injector if it builds a `<style>` element at runtime.
 *  Its CSS never reaches src/styles/*.css, so the sweeps below would never
 *  see it unless the module is enumerated here. */
const CREATES_STYLE_ELEMENT_RE = /document\.createElement\(\s*["']style["']\s*\)/;

const INJECTORS = [...walkLiveSources()]
  .filter((f) => f.endsWith(".js") && CREATES_STYLE_ELEMENT_RE.test(read(f)))
  .sort();

/**
 * Selector + property pairs that the 20-44px sweep below would otherwise
 * flag, but that are decorative boxes rather than interactive controls —
 * per the task-11 ruling, the 44px threshold itself is never weakened to
 * accommodate these; each entry instead documents a specific, checkable
 * reason the flagged box isn't something a user taps. Never add a whole
 * file or a bare pixel value here — only a selector+property pair with a
 * reason a reviewer can verify against the CSS.
 */
const DECORATIVE_ALLOWLIST = [
  {
    file: "src/styles/shell.css",
    selector: ".sheet-grip",
    property: "width",
    reason:
      "drag-handle pill at the top of a sheet — a visual affordance, not itself a tap target (the sheet's drag/dismiss gesture is bound to the sheet, not this element).",
  },
  {
    file: "src/styles/shell.css",
    selector: ".sheet-item-icon",
    property: "width",
    reason:
      "the icon column inside a .sheet-item row; the tappable target is .sheet-item itself, which already carries min-height: var(--touch-min).",
  },
  {
    file: "src/styles/focus-writer.css",
    selector: ".toolbar-divider",
    property: "height",
    reason: "a vertical rule separating toolbar groups — no cursor:pointer, no click handler, purely visual.",
  },
  {
    file: "src/styles/focus-writer.css",
    selector: ".bubble-divider",
    property: "height",
    reason: "a vertical rule separating bubble-menu groups — same as .toolbar-divider above.",
  },
  {
    file: "src/styles/focus-writer.css",
    selector: ".color-btn",
    property: "width",
    reason:
      "a colour swatch identifying a text-colour choice, sized for a dense 4-column grid. Its container (.toolbar-dropdown) is display:none below 640px, so this size is never phone-reachable.",
  },
  {
    file: "src/styles/focus-writer.css",
    selector: ".color-btn",
    property: "height",
    reason: "see .color-btn width above — same element, same reasoning.",
  },
  {
    file: "src/styles/context-panel.css",
    selector: ".loading-spinner",
    property: "width",
    reason: "an animated loading indicator — no cursor:pointer, no click handler, not interactive.",
  },
  {
    file: "src/styles/context-panel.css",
    selector: ".loading-spinner",
    property: "height",
    reason: "see .loading-spinner width above — same element, same reasoning.",
  },
];

/** Viewport widths at/above which a restored "compact" size is legitimate
 *  desktop/tablet density, not a phone-reachable touch target. Matches the
 *  project's tablet (640px) and desktop (1024px) breakpoints. */
const COMPACT_RESTORE_MIN_WIDTH = 640;

/** Finds the `{...}` span starting at or after `fromIndex` in `text`,
 *  counting braces so nested rule blocks (e.g. inside a @media block)
 *  don't fool a naive indexOf of the first "}". Returns null if `text` has
 *  no "{" at/after fromIndex, and throws on unbalanced braces (loud failure
 *  beats a silently wrong span). */
function bracedSpan(text, fromIndex) {
  const openIdx = text.indexOf("{", fromIndex);
  if (openIdx === -1) return null;
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === "{") depth++;
    else if (text[i] === "}") {
      depth--;
      if (depth === 0) {
        return { start: fromIndex, end: i + 1, bodyStart: openIdx + 1, bodyEnd: i };
      }
    }
  }
  throw new Error(`bracedSpan: unbalanced braces from index ${fromIndex}`);
}

/** Excises every `@media (...min-width: Npx...) { ... }` block (header AND
 *  body) where N >= threshold. These are the tablet/desktop density
 *  restores this task's own pattern relies on (raise to --touch-min on
 *  phone, restore the compact value inside a min-width query) — a value
 *  gated behind one is never phone-reachable, so the size sweep below must
 *  not see it. */
function stripCompactRestoreBlocks(css, threshold = COMPACT_RESTORE_MIN_WIDTH) {
  let out = css;
  const headRe = /@media\s*\([^)]*min-width:\s*(\d+)px[^)]*\)/g;
  let match;
  while ((match = headRe.exec(out))) {
    const n = Number(match[1]);
    if (n >= threshold) {
      const span = bracedSpan(out, match.index);
      if (!span) break;
      out = out.slice(0, span.start) + out.slice(span.end);
      headRe.lastIndex = 0; // string shifted — restart the scan
    }
  }
  return out;
}

/** Unwraps every remaining `@media (...) { ... }` down to its inner rules
 *  (drops the header, keeps the body in place) so the rule-block scan below
 *  sees flat `selector { decls }` pairs regardless of which media query, if
 *  any, they live in. Safe here because none of these stylesheets nest a
 *  @media inside another @media. */
function unwrapMediaBlocks(css) {
  let out = css;
  let again = true;
  while (again) {
    again = false;
    const m = /@media[^{]*/.exec(out);
    if (!m) break;
    const span = bracedSpan(out, m.index);
    if (!span) break;
    out = out.slice(0, span.start) + out.slice(span.bodyStart, span.bodyEnd) + out.slice(span.end);
    again = true;
  }
  return out;
}

/** Splits flattened (no-media-nesting) CSS into { selector, body } pairs. */
function ruleBlocks(flatCss) {
  return [...flatCss.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selector: m[1].trim(),
    body: m[2],
  }));
}

const SIZE_PROP_RE = /(min-width|min-height|width|height):\s*(\d+)px/g;

/** The `@media (hover: hover)` guard header, in either spacing. The static
 *  stylesheets write it `hover: hover`; the runtime injectors minify it to
 *  `hover:hover`. */
const HOVER_MEDIA_HEAD_RE = /@media\s*\([^)]*hover:\s*hover[^)]*\)/g;

/** Counts `:hover` occurrences, NOT counting the guard headers themselves.
 *  A header written without a space — `@media (hover:hover)` — contains the
 *  literal substring ":hover", so counting naively inflates the total by one
 *  per guard block and makes an entirely-guarded file look like it has an
 *  unguarded rule. Strip the headers first; their bodies are untouched, so
 *  the rules inside a guard still count toward the total. */
function totalHoverCount(css) {
  return (css.replace(HOVER_MEDIA_HEAD_RE, "").match(/:hover/g) || []).length;
}

/** Counts `:hover` occurrences strictly INSIDE the body of an
 *  `@media (hover: hover)` block, rather than merely checking that such a
 *  block exists somewhere in the file. A file that already has one guard
 *  block would otherwise let any NEW unguarded :hover rule added elsewhere
 *  in the same file slip through undetected — exactly the "test that can't
 *  fail" failure mode this file exists to close. */
function guardedHoverCount(css) {
  let guarded = 0;
  HOVER_MEDIA_HEAD_RE.lastIndex = 0;
  let match;
  while ((match = HOVER_MEDIA_HEAD_RE.exec(css))) {
    const span = bracedSpan(css, match.index);
    if (!span) break;
    guarded += (css.slice(span.bodyStart, span.bodyEnd).match(/:hover/g) || []).length;
  }
  return guarded;
}

describe("touch contract — the guarded file set is derived, not hardcoded", () => {
  // Deriving SHEETS/INJECTORS fixes drift, but swaps one failure mode for
  // another: if index.html stops matching the <link> regex, or the live-source
  // walk breaks, both lists silently become [] and EVERY sweep in this file
  // passes by inspecting nothing. These assertions name the specific files a
  // reviewer already proved were live, so an empty or shrunken derivation
  // fails loudly here first.
  it("derives every <link>ed stylesheet from index.html", () => {
    expect(SHEETS.length).toBeGreaterThanOrEqual(8);
    for (const f of [
      "src/styles/shell.css",
      "src/styles/conversation-modal.css",
      "src/styles/tiptap-extensions.css",
    ]) {
      expect(SHEETS, `${f} is <link>ed in index.html but not in the derived sheet list`).toContain(f);
    }
  });

  it("derives every live style-injecting module from the reachability walk", () => {
    expect(INJECTORS.length).toBeGreaterThanOrEqual(8);
    for (const f of [
      "src/components/context-panel.js",
      "src/components/note-link-autocomplete.js",
      "src/components/tiptap-codeblock-nodeview.js",
      "src/components/graph-view.js",
    ]) {
      expect(INJECTORS, `${f} injects a <style> element but is not in the derived injector list`).toContain(f);
    }
  });
});

describe("touch contract", () => {
  it("declares no interactive element smaller than the touch minimum", () => {
    const offenders = [];
    let totalSizeDeclarations = 0;
    const allowlistHits = new Map(
      DECORATIVE_ALLOWLIST.map((e) => [`${e.file}|${e.selector}|${e.property}`, 0])
    );

    for (const file of SHEETS) {
      const withoutComments = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      const flat = unwrapMediaBlocks(stripCompactRestoreBlocks(withoutComments));

      for (const { selector, body } of ruleBlocks(flat)) {
        for (const match of body.matchAll(SIZE_PROP_RE)) {
          totalSizeDeclarations++;
          const px = Number(match[2]);
          const property = match[1];
          // Only flag values that look like a control box, not icons or borders.
          if (px >= 20 && px < 44) {
            const key = `${file}|${selector}|${property}`;
            if (allowlistHits.has(key)) {
              allowlistHits.set(key, allowlistHits.get(key) + 1);
            } else {
              offenders.push(`${file}: ${selector} { ${match[0]} }`);
            }
          }
        }
      }
    }

    // Structural safeguard: if a future refactor breaks bracedSpan/ruleBlocks
    // parsing (e.g. a selector syntax change), the loops above could start
    // silently matching nothing, and both the offenders check AND the
    // allowlist-usage check below would pass vacuously. A minimum count
    // turns that into a loud failure instead of a silently vacuous guard.
    expect(
      totalSizeDeclarations,
      `expected to find a substantial number of min-width/min-height/width/height declarations ` +
        `across ${SHEETS.join(", ")}; got ${totalSizeDeclarations}. If this dropped near zero, the ` +
        `CSS parsing in this test likely broke rather than the stylesheets actually shrinking.`
    ).toBeGreaterThanOrEqual(15);

    // Every allowlist entry must actually match something currently in the
    // CSS — a stale entry (selector renamed, property changed, rule
    // deleted) would otherwise sit there unnoticed, silently widening what
    // the test accepts beyond what was ever justified.
    for (const [key, hits] of allowlistHits) {
      expect(hits, `DECORATIVE_ALLOWLIST entry "${key}" matched nothing — remove it or fix the selector/property`).toBeGreaterThan(0);
    }

    expect(offenders, `sub-44px control sizes: ${offenders.join(" | ")}`).toEqual([]);
  });

  it("guards every hover rule behind a hover media query", () => {
    const offenders = [];
    let totalHoversSeen = 0;

    for (const file of SHEETS) {
      const withoutComments = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      const totalHovers = totalHoverCount(withoutComments);
      totalHoversSeen += totalHovers;
      if (totalHovers === 0) continue;

      const guardedHovers = guardedHoverCount(withoutComments);

      const unguarded = totalHovers - guardedHovers;
      // Accumulate rather than assert per file: asserting inside the loop
      // aborts at the FIRST offending sheet, so a single run can only ever
      // name one file and the next one only surfaces after a fix+rerun cycle.
      if (unguarded !== 0) {
        offenders.push(
          `${file} has ${unguarded} :hover rule(s) outside any @media (hover: hover) block ` +
            `(${totalHovers} total, ${guardedHovers} guarded)`
        );
      }
    }

    // Anti-vacuous-pass safeguard: with zero :hover occurrences found anywhere
    // (empty SHEETS, a broken read, a comment-stripping bug) every per-file
    // check above is skipped and this test passes having inspected nothing.
    expect(
      totalHoversSeen,
      `expected to find a substantial number of :hover rules across ${SHEETS.length} live stylesheets; ` +
        `got ${totalHoversSeen}. If this dropped near zero, the sheet derivation or the scanning in ` +
        `this test likely broke rather than the stylesheets actually dropping their hover styling.`
    ).toBeGreaterThanOrEqual(20);

    expect(offenders, `unguarded :hover rules: ${offenders.join(" | ")}`).toEqual([]);
  });
});

/**
 * Several panels don't have a static stylesheet at all — they build a
 * `<style>` element at runtime and fill it from a template literal. The
 * "touch contract" describe block above only reads the `<link>`ed
 * `src/styles/*.css`, so none of that CSS is inspected there — a component
 * could inject an unguarded `:hover` rule and every sheet-based test would
 * stay green. INJECTORS (derived at the top of this file) closes that hole.
 *
 * The injectors use TWO shapes, not one:
 *   1. `const css = \`...\`;` then `el.textContent = css;`
 *      (command-palette, graph-view, lookup-card, node-hover-card,
 *       timeline-view)
 *   2. `<styleEl>.textContent = \`...\`;` directly
 *      (context-panel, focus-writer, note-link-autocomplete,
 *       tiptap-codeblock-nodeview)
 * An earlier version of this extractor only knew shape 1, so the four shape-2
 * modules returned "" — which would have made every check below pass
 * vacuously for them (no :hover found → skipped) even though three of them
 * DO inject unguarded hover rules. Both shapes are handled now.
 *
 * Shape 2 is matched only for identifiers actually bound to
 * `document.createElement("style")`, so an unrelated
 * `label.textContent = \`${pct}%\`` is never mistaken for CSS.
 *
 * If a future refactor introduces a THIRD shape, extraction degrades to ""
 * silently rather than throwing — so the first `it` below asserts a non-
 * trivial extracted length per injector, turning that silence into a loud
 * failure. Per the task-11 ruling this guard must be unable to pass by
 * finding nothing.
 */
const MIN_EXTRACTED_CSS_LENGTH = 300;

/** Identifiers bound to a freshly created `<style>` element, e.g. the `st` in
 *  `const st = document.createElement('style');`. */
function styleElementBindings(src) {
  return [
    ...src.matchAll(
      /(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*document\.createElement\(\s*["']style["']\s*\)/g
    ),
  ].map((m) => m[1]);
}

function injectedCss(file) {
  const src = read(file);
  const chunks = [];

  // Shape 1: a template literal bound to a const whose name mentions "css".
  for (const m of src.matchAll(/(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*`([\s\S]*?)`\s*;/g)) {
    if (/css/i.test(m[1])) chunks.push(m[2]);
  }

  // Shape 2: a template literal assigned straight onto a <style> element.
  for (const name of styleElementBindings(src)) {
    const re = new RegExp(`\\b${name}\\.textContent\\s*=\\s*\`([\\s\\S]*?)\``, "g");
    for (const m of src.matchAll(re)) chunks.push(m[1]);
  }

  // Strip CSS comments, exactly as the static-sheet sweeps do at their call
  // sites. A `/* ... */` inside one of these template literals really is a
  // CSS comment (the browser drops it), and the sheet convention of leaving
  // a `/* :hover moved to the trailing @media (hover: hover) block */`
  // marker behind is only usable in injectors if the marker's own ":hover"
  // text is not counted as an unguarded rule.
  return chunks.join("\n").replace(/\/\*[\s\S]*?\*\//g, "");
}

/** Same purpose as DECORATIVE_ALLOWLIST above, for the CSS these JS files
 *  inject rather than a static stylesheet — see that constant's docstring
 *  for the rules (never a whole file, never a bare pixel value, only a
 *  selector+property pair with a reason a reviewer can verify). */
const INJECTED_DECORATIVE_ALLOWLIST = [
  {
    file: "src/components/timeline-view.js",
    selector: ".tl-time",
    property: "width",
    reason:
      "the timestamp label inside a .tl-item row — decorative text, not itself a tap target (the row, which already carries min-height: var(--touch-min), is).",
  },
  {
    file: "src/components/command-palette.js",
    selector: ".cmdp-ico",
    property: "width",
    reason:
      "the icon box inside a .cmdp-item row — decorative, not itself a tap target (the item, which carries min-height: var(--touch-min) on phone, is).",
  },
  {
    file: "src/components/command-palette.js",
    selector: ".cmdp-ico",
    property: "height",
    reason: "see .cmdp-ico width above — same element, same reasoning.",
  },
  {
    file: "src/components/node-hover-card.js",
    selector: ".nhc-head",
    property: "min-height",
    reason: "a flex header row reserving vertical space for its contents — not interactive, no click handler.",
  },
];

describe("touch contract — runtime-injected CSS", () => {
  it("extracted a non-trivial amount of CSS from every injector (parser sanity check)", () => {
    for (const file of INJECTORS) {
      const css = injectedCss(file);
      expect(
        css.length,
        `expected to extract a substantial 'const css = \`...\`;' template literal from ${file}; ` +
          `got ${css.length} chars. If this dropped near zero, the extraction regex in this test ` +
          `likely broke (e.g. the injector stopped naming its template literal "css") rather than ` +
          `the component actually shrinking its injected styles — and every check below would then ` +
          `pass vacuously by finding nothing to complain about.`
      ).toBeGreaterThanOrEqual(MIN_EXTRACTED_CSS_LENGTH);
    }
  });

  it("declares no interactive element in injected CSS smaller than the touch minimum", () => {
    const offenders = [];
    let totalSizeDeclarations = 0;
    const allowlistHits = new Map(
      INJECTED_DECORATIVE_ALLOWLIST.map((e) => [`${e.file}|${e.selector}|${e.property}`, 0])
    );

    for (const file of INJECTORS) {
      const flat = unwrapMediaBlocks(stripCompactRestoreBlocks(injectedCss(file)));
      for (const { selector, body } of ruleBlocks(flat)) {
        for (const match of body.matchAll(SIZE_PROP_RE)) {
          totalSizeDeclarations++;
          const px = Number(match[2]);
          const property = match[1];
          if (px >= 20 && px < 44) {
            const key = `${file}|${selector}|${property}`;
            if (allowlistHits.has(key)) {
              allowlistHits.set(key, allowlistHits.get(key) + 1);
            } else {
              offenders.push(`${file}: ${selector} { ${match[0]} }`);
            }
          }
        }
      }
    }

    // Same anti-vacuous-pass safeguard as the static-CSS size sweep above.
    expect(
      totalSizeDeclarations,
      `expected to find a substantial number of min-width/min-height/width/height declarations ` +
        `across the injected CSS of ${INJECTORS.join(", ")}; got ${totalSizeDeclarations}. If this ` +
        `dropped near zero, the extraction/parsing in this test likely broke rather than the ` +
        `injected styles actually shrinking.`
    ).toBeGreaterThanOrEqual(15);

    for (const [key, hits] of allowlistHits) {
      expect(hits, `INJECTED_DECORATIVE_ALLOWLIST entry "${key}" matched nothing — remove it or fix the selector/property`).toBeGreaterThan(0);
    }

    expect(offenders, `sub-44px control sizes in injected CSS: ${offenders.join(" | ")}`).toEqual([]);
  });

  it("guards every injected hover rule behind a hover media query", () => {
    const offenders = [];
    let totalHoversSeen = 0;

    for (const file of INJECTORS) {
      const css = injectedCss(file);
      const totalHovers = totalHoverCount(css);
      totalHoversSeen += totalHovers;
      if (totalHovers === 0) continue;

      const guardedHovers = guardedHoverCount(css);

      const unguarded = totalHovers - guardedHovers;
      // Accumulate rather than assert per file — same reason as the
      // static-sheet hover check above: asserting inside the loop aborts at
      // the FIRST offending injector, so a single run can only ever name one
      // file and the rest stay hidden until a fix+rerun cycle. That is how
      // context-panel.js masked note-link-autocomplete.js and
      // tiptap-codeblock-nodeview.js.
      if (unguarded !== 0) {
        offenders.push(
          `${file} injects ${unguarded} :hover rule(s) with no @media (hover: hover) guard ` +
            `(${totalHovers} total, ${guardedHovers} guarded)`
        );
      }
    }

    // Anti-vacuous-pass safeguard: with zero :hover occurrences found across
    // every injector (empty INJECTORS, a broken read, an extraction regex
    // that stopped matching) every per-file check above is skipped and this
    // test passes having inspected nothing.
    expect(
      totalHoversSeen,
      `expected to find a substantial number of :hover rules across the injected CSS of ` +
        `${INJECTORS.join(", ")}; got ${totalHoversSeen}. If this dropped near zero, the injector ` +
        `derivation or the CSS extraction in this test likely broke rather than the components ` +
        `actually dropping their hover styling.`
    ).toBeGreaterThanOrEqual(15);

    expect(offenders, `unguarded injected :hover rules: ${offenders.join(" | ")}`).toEqual([]);
  });

  it("labels every icon-only button (a title without an aria-label)", () => {
    const offenders = [];
    for (const file of [...INJECTORS, "src/components/file-upload-modal.js", "src/components/drawing-modal.js"]) {
      const src = readFileSync(resolve(process.cwd(), file), "utf8");
      for (const match of src.matchAll(/<button[^>]*>/g)) {
        const tag = match[0];
        if (tag.includes("title=") && !tag.includes("aria-label")) offenders.push(`${file}: ${tag.slice(0, 80)}`);
      }
    }
    expect(offenders, `buttons with title but no aria-label: ${offenders.join(" | ")}`).toEqual([]);
  });
});
