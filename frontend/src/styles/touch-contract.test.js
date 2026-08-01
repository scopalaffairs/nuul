import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const SHEETS = [
  "shell.css",
  "focus-writer.css",
  "toast.css",
  "context-panel.css",
  "file-upload-modal.css",
  "drawing-modal.css",
];
const read = (f) => readFileSync(resolve(process.cwd(), "src/styles", f), "utf8");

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
    file: "shell.css",
    selector: ".sheet-grip",
    property: "width",
    reason:
      "drag-handle pill at the top of a sheet — a visual affordance, not itself a tap target (the sheet's drag/dismiss gesture is bound to the sheet, not this element).",
  },
  {
    file: "shell.css",
    selector: ".sheet-item-icon",
    property: "width",
    reason:
      "the icon column inside a .sheet-item row; the tappable target is .sheet-item itself, which already carries min-height: var(--touch-min).",
  },
  {
    file: "focus-writer.css",
    selector: ".toolbar-divider",
    property: "height",
    reason: "a vertical rule separating toolbar groups — no cursor:pointer, no click handler, purely visual.",
  },
  {
    file: "focus-writer.css",
    selector: ".bubble-divider",
    property: "height",
    reason: "a vertical rule separating bubble-menu groups — same as .toolbar-divider above.",
  },
  {
    file: "focus-writer.css",
    selector: ".color-btn",
    property: "width",
    reason:
      "a colour swatch identifying a text-colour choice, sized for a dense 4-column grid. Its container (.toolbar-dropdown) is display:none below 640px, so this size is never phone-reachable.",
  },
  {
    file: "focus-writer.css",
    selector: ".color-btn",
    property: "height",
    reason: "see .color-btn width above — same element, same reasoning.",
  },
  {
    file: "context-panel.css",
    selector: ".loading-spinner",
    property: "width",
    reason: "an animated loading indicator — no cursor:pointer, no click handler, not interactive.",
  },
  {
    file: "context-panel.css",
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
    for (const file of SHEETS) {
      const withoutComments = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
      const totalHovers = (withoutComments.match(/:hover/g) || []).length;
      if (totalHovers === 0) continue;

      // Sum :hover occurrences strictly INSIDE an @media (hover: hover)
      // block's body, not just check that such a block exists somewhere in
      // the file. A file that already has one guard block would otherwise
      // let any NEW unguarded :hover rule added elsewhere in the same file
      // slip through undetected — exactly the "test that can't fail"
      // failure mode this task exists to close.
      let guardedHovers = 0;
      const headRe = /@media\s*\([^)]*hover:\s*hover[^)]*\)/g;
      let match;
      while ((match = headRe.exec(withoutComments))) {
        const span = bracedSpan(withoutComments, match.index);
        if (!span) break;
        const body = withoutComments.slice(span.bodyStart, span.bodyEnd);
        guardedHovers += (body.match(/:hover/g) || []).length;
      }

      const unguarded = totalHovers - guardedHovers;
      expect(
        unguarded,
        `${file} has ${unguarded} :hover rule(s) outside any @media (hover: hover) block ` +
          `(${totalHovers} total, ${guardedHovers} guarded)`
      ).toBe(0);
    }
  });
});

/**
 * Several panels don't have a static stylesheet at all — they inject their
 * own `<style>` from a `const css = \`...\`;` template literal at runtime
 * (command-palette.js, lookup-card.js, node-hover-card.js, graph-view.js,
 * timeline-view.js). The "touch contract" describe block above only reads
 * `src/styles/*.css`, so none of that CSS was ever inspected — a component
 * could inject an unguarded `:hover` rule today and every existing test
 * would stay green.
 *
 * `injectedCss()` pulls the CSS out of that template literal by regex. All
 * five injectors share the exact same `const css = \`...\`;` shape (verified
 * by hand against each file) — if a future refactor changes that shape, the
 * extraction silently returns "" instead of throwing, which would make the
 * hover-guard check below pass vacuously (no :hover found → skipped) even
 * though the file may be full of unguarded hover rules the test never saw.
 * The first `it` below exists specifically to turn that silent failure loud:
 * per the task-11 ruling this guard must be unable to pass by finding
 * nothing.
 */
const INJECTORS = [
  "src/components/graph-view.js",
  "src/components/timeline-view.js",
  "src/components/command-palette.js",
  "src/components/lookup-card.js",
  "src/components/node-hover-card.js",
];

const MIN_EXTRACTED_CSS_LENGTH = 300;

function injectedCss(file) {
  const src = readFileSync(resolve(process.cwd(), file), "utf8");
  const match = /const css = `([\s\S]*?)`;/.exec(src);
  return match ? match[1] : "";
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
    const headRe = /@media\s*\([^)]*hover:\s*hover[^)]*\)/g;

    for (const file of INJECTORS) {
      const css = injectedCss(file);

      // These injectors write the guard header as `hover:hover` (no space),
      // unlike the static CSS files above which write `hover: hover` — and
      // "hover:hover" itself contains the substring ":hover", which would
      // otherwise inflate the total count by one per guard header (double-
      // counting the guard as if it were a guarded rule). Strip headers out
      // before counting the total so a file with only ever-guarded hovers
      // reports total === guarded, not total === guarded + header-count.
      let headerless = css;
      headRe.lastIndex = 0;
      let headerMatch;
      while ((headerMatch = headRe.exec(css))) headerless = headerless.replace(headerMatch[0], "");
      const totalHovers = (headerless.match(/:hover/g) || []).length;
      if (totalHovers === 0) continue;

      // Same counting technique as the static-CSS check above: sum :hover
      // occurrences strictly INSIDE an @media (hover: hover) block's body,
      // not just check that such a block exists somewhere in the file.
      let guardedHovers = 0;
      headRe.lastIndex = 0;
      let match;
      while ((match = headRe.exec(css))) {
        const span = bracedSpan(css, match.index);
        if (!span) break;
        const body = css.slice(span.bodyStart, span.bodyEnd);
        guardedHovers += (body.match(/:hover/g) || []).length;
      }

      const unguarded = totalHovers - guardedHovers;
      expect(
        unguarded,
        `${file} injects ${unguarded} :hover rule(s) with no @media (hover: hover) guard ` +
          `(${totalHovers} total, ${guardedHovers} guarded)`
      ).toBe(0);
    }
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
