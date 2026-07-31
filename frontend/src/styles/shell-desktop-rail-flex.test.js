import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Regression guard for the "Kontext rail ignores width: 380px at desktop" bug
 * (task 8 review, 2026-07-31): `#context-panel-container`'s *base* rule (applies
 * at every width, unguarded by a media query) sets `flex: 1`, which fixes
 * `flex-basis: 0%`. Flexbox sizing ignores the `width` property on a flex item
 * whenever `flex-basis` resolves to a definite value — so the desktop block's
 * `width: 380px` (and `.collapsed`'s `width: 0`) had zero effect: both
 * `#context-panel-container` and `#focus-writer-container` grew evenly and
 * split the available width ~50/50 regardless of collapsed state.
 *
 * This test parses the *effective* flex-grow/flex-basis for
 * `#context-panel-container` at desktop width (>=1024px) by merging the base
 * rule with the `@media (min-width: 1024px)` override, the same way a browser's
 * cascade would (same-specificity ID selectors — later declaration wins per
 * property). It asserts the property relationship that actually matters:
 * flex-grow must be pinned to 0 so `width` governs sizing, and toggling
 * `.collapsed` must actually reach a zero effective basis, not just `width: 0`
 * while a non-zero `flex-basis` from the shorthand keeps winning.
 *
 * Confirmed to fail against the pre-fix CSS (flex-grow effective 1, not 0)
 * before the shell.css fix landed.
 */

const css = readFileSync(resolve(process.cwd(), "src/styles/shell.css"), "utf8");
const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");

// Extracts the top-level braced block that follows the first match of
// `headRe` in `text`, by counting braces (rule bodies here never nest, but the
// @media block itself contains many `{...}` rules, so naive regex would stop
// at the first inner `}`).
function extractBracedBlock(text, headRe) {
  const headMatch = headRe.exec(text);
  if (!headMatch) throw new Error(`extractBracedBlock: no match for ${headRe}`);
  const openIdx = text.indexOf("{", headMatch.index);
  if (openIdx === -1) throw new Error(`extractBracedBlock: no "{" after ${headRe}`);
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === "{") depth++;
    else if (text[i] === "}") {
      depth--;
      if (depth === 0) return text.slice(openIdx + 1, i);
    }
  }
  throw new Error(`extractBracedBlock: unbalanced braces for ${headRe}`);
}

// Extracts the declaration body of a single (non-nested) rule whose selector
// matches `selectorRe` exactly up to its own `{`/`}` pair.
function extractRule(text, selectorRe) {
  const m = selectorRe.exec(text);
  if (!m) return null;
  const openIdx = text.indexOf("{", m.index);
  const closeIdx = text.indexOf("}", openIdx);
  return text.slice(openIdx + 1, closeIdx);
}

// Parses `flex: <shorthand>` into {grow, shrink, basis}, and folds any
// declaration body's flex-affecting longhands/shorthand into an accumulator,
// the same way later same-specificity CSS declarations override earlier ones
// property-by-property.
function applyDeclarations(body, acc) {
  if (!body) return acc;
  const decls = body
    .split(";")
    .map((d) => d.trim())
    .filter(Boolean);
  for (const decl of decls) {
    const idx = decl.indexOf(":");
    if (idx === -1) continue;
    const prop = decl.slice(0, idx).trim();
    const value = decl.slice(idx + 1).trim();
    if (prop === "flex") {
      const tokens = value.split(/\s+/);
      if (tokens.length === 1 && tokens[0] === "none") {
        acc.grow = "0"; acc.shrink = "0"; acc.basis = "auto";
      } else if (tokens.length === 1) {
        acc.grow = tokens[0]; acc.shrink = "1"; acc.basis = "0%";
      } else if (tokens.length === 2) {
        acc.grow = tokens[0]; acc.shrink = tokens[1]; acc.basis = "0%";
      } else {
        acc.grow = tokens[0]; acc.shrink = tokens[1]; acc.basis = tokens[2];
      }
    } else if (prop === "flex-grow") {
      acc.grow = value;
    } else if (prop === "flex-shrink") {
      acc.shrink = value;
    } else if (prop === "flex-basis") {
      acc.basis = value;
    } else if (prop === "width") {
      acc.width = value;
    }
  }
  return acc;
}

function effectiveFlexAtDesktop({ collapsed }) {
  // Base rule: unguarded, applies at every width (the `flex: 1` that caused
  // the bug — must stay unconditional, it's correct for the phone layout).
  const baseBody = extractRule(withoutComments, /#context-panel-container\s*\{/);
  // Desktop override.
  const desktopBlock = extractBracedBlock(withoutComments, /@media\s*\(min-width:\s*1024px\)/);
  const desktopBase = extractRule(desktopBlock, /#context-panel-container\s*\{/);
  const desktopCollapsed = extractRule(desktopBlock, /#context-panel-container\.collapsed\s*\{/);

  const acc = { grow: undefined, shrink: undefined, basis: undefined, width: undefined };
  applyDeclarations(baseBody, acc);
  applyDeclarations(desktopBase, acc);
  if (collapsed) applyDeclarations(desktopCollapsed, acc);
  return acc;
}

describe("shell.css: #context-panel-container is width-governed at desktop, not flex-grown", () => {
  it("pins flex-grow to 0 at >=1024px so width: 380px actually governs sizing", () => {
    const eff = effectiveFlexAtDesktop({ collapsed: false });
    expect(
      eff.grow,
      `expected effective flex-grow to be "0" at desktop width so the panel doesn't ` +
        `grow to share space 50/50 with #focus-writer-container (which also has ` +
        `flex-grow: 1); got "${eff.grow}". If this is "1", the base rule's ` +
        `unconditional "flex: 1" is winning over the desktop override again.`
    ).toBe("0");
  });

  it("does not leave a non-zero definite flex-basis fighting width: 380px", () => {
    const eff = effectiveFlexAtDesktop({ collapsed: false });
    // A definite (non-auto, non-0%) flex-basis takes priority over `width` for
    // main-axis sizing in a row flex container. Basis must be either "auto"
    // (so `width` governs) or explicitly the same 380px the panel should be.
    expect(["auto", "0%", "380px"].includes(eff.basis) || eff.basis === undefined).toBe(true);
    if (eff.basis !== undefined && eff.basis !== "auto") {
      expect(eff.basis).toBe(eff.width ?? "380px");
    }
  });

  it("collapses to an effective zero width, not just width: 0 alongside a stale non-zero basis", () => {
    const eff = effectiveFlexAtDesktop({ collapsed: true });
    const basisIsZero = eff.basis === "0" || eff.basis === "0%" || eff.basis === "0px";
    const basisIsAutoAndWidthZero = eff.basis === "auto" && (eff.width === "0" || eff.width === "0px");
    expect(
      basisIsZero || basisIsAutoAndWidthZero,
      `expected .collapsed to resolve to a zero-width flex item; got basis="${eff.basis}" width="${eff.width}". ` +
        `If the non-collapsed rule sets a definite non-zero flex-basis (e.g. via ` +
        `"flex: 0 0 380px"), ".collapsed" must reset flex-basis itself — "width: 0" ` +
        `alone will not win against a definite flex-basis.`
    ).toBe(true);
  });
});
