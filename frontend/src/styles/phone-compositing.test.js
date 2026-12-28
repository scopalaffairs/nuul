import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * `backdrop-filter: blur()` is expensive on mid-range Android GPUs, and the app
 * had fourteen live sites using it — none of them cheap, all of them running on
 * phones. They now read a `--blur-*` token that is `none` below 1024px.
 *
 * The property is easy to reintroduce: it is one line, it looks good on the
 * desktop the author is developing on, and nothing about a phone's dropped
 * frames shows up in a test run. Hence a source guard.
 *
 * Scoped to *live* sources deliberately. That scoping used to matter a great
 * deal: most `backdrop-filter` hits under src/styles/ were in dead stylesheets
 * that could not affect anything, and editing them to satisfy this guard would
 * have been pure noise. Those stylesheets were removed on 2026-08-03, so every
 * sheet the walk now finds is one the browser actually loads. The scoping
 * stays because it is the correct rule, not because there is currently
 * anything for it to exclude.
 */

const liveFiles = () => [...new Set([...stylesheetsFromIndexHtml(), ...walkLiveSources()])];

/** Strips comments so prose about blurs is not mistaken for a declaration. */
function codeOf(file) {
  try {
    return readFileSync(file, "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "");
  } catch {
    return "";
  }
}

const rel = (f) => f.replace(`${process.cwd()}/`, "");

describe("phone compositing", () => {
  /**
   * `@supports not ((backdrop-filter: …))` is a feature test, not a
   * declaration — node-hover-card.js uses one to pick an opaque background on
   * browsers without the property, and it must not be read as a blur site.
   */
  const DECLARATION = /(?:^|[;{\s])(?:-webkit-)?backdrop-filter\s*:\s*([^;}]+)/g;

  it("every live backdrop-filter reads a token rather than a literal blur", () => {
    const offenders = [];
    for (const file of liveFiles()) {
      for (const m of codeOf(file).matchAll(DECLARATION)) {
        const value = m[1].trim();
        if (value.startsWith("var(--blur-") || value === "none") continue;
        offenders.push(`${rel(file)}: backdrop-filter: ${value}`);
      }
    }
    expect(
      offenders,
      `these composite a blur on phones, where it is expensive:\n  ${offenders.join(
        "\n  "
      )}\nUse one of the --blur-* tokens from tokens.css: they resolve to none ` +
        `below 1024px and to the literal value above it. If a new radius is ` +
        `genuinely needed, add a token rather than a literal here.`
    ).toEqual([]);
  });

  /** Anti-vacuous: if live-sources.js or the regex broke, the loop above
   *  inspects nothing and passes by finding no offenders in no files. */
  it("actually finds the blur sites it is guarding", () => {
    const sites = liveFiles().flatMap((f) =>
      [...codeOf(f).matchAll(DECLARATION)].map(() => rel(f))
    );
    expect(
      sites.length,
      `expected to find the app's backdrop-filter declarations; found ${sites.length}. ` +
        `That means the live-source walk or the scan broke, not that the blurs went away.`
    ).toBeGreaterThanOrEqual(10);
  });

  /**
   * The tokens have to be `none` at the base and real blurs only inside the
   * desktop query. Defining them the other way round — real values at the base
   * — would leave every site passing the check above while every phone still
   * composited fourteen blurs.
   */
  it("defines the blur tokens as none outside the desktop query", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/tokens.css"), "utf8");
    const desktopBlock = css.slice(css.indexOf("@media (min-width: 1024px)", css.indexOf("--blur-scrim-sm")));
    const base = css.slice(0, css.indexOf("@media (min-width: 1024px)", css.indexOf("--blur-scrim-sm")));

    const names = [...css.matchAll(/(--blur-[a-z-]+)\s*:/g)].map((m) => m[1]);
    expect(new Set(names).size, "expected a handful of --blur-* tokens").toBeGreaterThanOrEqual(4);

    for (const name of new Set(names)) {
      expect(
        new RegExp(`${name}\\s*:\\s*none`).test(base),
        `${name} is not defined as none outside the desktop query, so phones still composite it`
      ).toBe(true);
      expect(
        new RegExp(`${name}\\s*:\\s*blur\\(`).test(desktopBlock),
        `${name} has no real blur inside the desktop query, so desktop lost an effect it had`
      ).toBe(true);
    }
  });

  /**
   * Transitions on width/height/max-height/top/left animate layout: every frame
   * re-runs the layout pass for the subtree, which is the expensive kind of
   * animation on a phone. transform and opacity composite instead.
   *
   * Scoped to the live stylesheets, like the blur check above — the dead
   * sheets are full of these and cannot affect anything.
   */
  it("animates no layout property in the live stylesheets", () => {
    const LAYOUT_PROPS = /\b(width|height|max-height|max-width|top|left|right|bottom|padding|margin)\b/;
    const offenders = [];
    for (const file of stylesheetsFromIndexHtml()) {
      for (const m of codeOf(file).matchAll(/transition(?:-property)?\s*:\s*([^;}]+)/g)) {
        const value = m[1].trim();
        // `all` is not itemised here: it is common in this codebase, predates
        // the mobile work, and in practice animates paint properties on
        // elements whose box does not change. Narrowing it is a separate
        // change from removing an explicit layout transition.
        if (value.startsWith("all")) continue;
        if (LAYOUT_PROPS.test(value)) offenders.push(`${rel(file)}: transition: ${value}`);
      }
    }
    expect(
      offenders,
      `these animate layout rather than compositing:\n  ${offenders.join("\n  ")}\n` +
        `Use transform/opacity instead — a transform animation runs on the ` +
        `compositor, a height animation re-lays-out the subtree every frame.`
    ).toEqual([]);
  });

  /**
   * Shadow geometry is softened on phones and restored at 1024px. The restore
   * is a single `:root` rule, which both dark-theme blocks out-specify — so it
   * can only work because those blocks set *alpha* and never geometry. If a
   * shadow declaration reappears in a theme block, dark desktop silently keeps
   * the phone geometry, which is exactly the defect this arrangement avoids.
   */
  it("keeps shadow geometry out of the theme blocks", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/tokens.css"), "utf8");
    const themeBlocks = [
      ...css.matchAll(/@media \(prefers-color-scheme: dark\)[\s\S]*?\n}\n/g),
      ...css.matchAll(/:root\[data-theme="dark"\][\s\S]*?\n}/g),
    ].map((m) => m[0]);

    expect(themeBlocks.length, "expected both dark-theme blocks").toBeGreaterThanOrEqual(2);
    for (const block of themeBlocks) {
      expect(
        /--shadow-(subtle|medium|geo-\w+)\s*:/.test(block),
        `a dark-theme block sets shadow geometry. It out-specifies the ` +
          `min-width: 1024px restore ((0,2,0) vs (0,1,0)), so dark desktop would ` +
          `keep the phone's tighter shadow while light desktop got the right one. ` +
          `Theme blocks set --shadow-alpha-* only.`
      ).toBe(false);
    }
  });
});
