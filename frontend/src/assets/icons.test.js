import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { ICONS, icon, spriteMarkup } from "./icons.js";
import { walkLiveSources } from "../styles/live-sources.js";

/**
 * Every live source, derived rather than listed. The previous version named
 * `src/main-focus.js`, `index.html`, all of `src/components/` and exactly one
 * file out of `src/utils/` — so an `icon("typo")` anywhere in `src/workspaces/`,
 * `src/services/` or the rest of `src/utils/` was unchecked, and would have
 * rendered as nothing with no test objecting. Nothing lived in those directories
 * when the list was written; `src/workspaces/` did not exist yet. Using the
 * shared reachability walk (the same one z-order-guard.test.js uses) means the
 * scope grows with the app instead of needing to be remembered.
 */
const SOURCES = [...walkLiveSources()].filter((f) => /\.(js|html)$/.test(f));

function readSource(file) {
  try {
    return readFileSync(resolve(process.cwd(), file), "utf8");
  } catch {
    return "";
  }
}

/** Every `fa-*` class still written in source. During the migration this is the
 *  work list; afterwards it should be empty, and any non-empty result means a
 *  Font Awesome class came back — which would render as nothing at all, since
 *  the stylesheet that gave those classes meaning is gone. */
function fontAwesomeNames() {
  const names = new Set();
  for (const file of SOURCES) {
    for (const m of readSource(file).matchAll(/\bfa-([a-z0-9-]+)/g)) {
      if (["solid", "regular", "fw", "spin"].includes(m[1])) continue;
      names.add(m[1]);
    }
  }
  return [...names];
}

/** Every name passed to `icon("…")` as a literal. This is the guard that
 *  outlives the migration: once the `fa-` classes are gone the scan above has
 *  nothing left to find, while this one keeps growing with the app. `icon()`
 *  returns "" for an unknown name, so a typo is silent — no console error, no
 *  broken-image glyph, just a control with no icon.
 *
 *  Both quote styles. Matching only `"` missed `icon('xmark', …)` in
 *  utils/toast.js, and would have kept missing single-quoted calls in the
 *  directories the SOURCES walk above newly brought into scope — a widened
 *  scope in front of a half-blind matcher is still blind. */
function spriteCallNames() {
  const names = new Set();
  for (const file of SOURCES) {
    for (const m of readSource(file).matchAll(/\bicon\(\s*["']([a-z0-9-]+)["']/g)) {
      names.add(m[1]);
    }
  }
  return [...names];
}

describe("icon sprite", () => {
  it("covers every icon still referenced in source", () => {
    const missing = fontAwesomeNames().filter((n) => !ICONS[n]);
    expect(missing, `icons missing from the sprite: ${missing.join(", ")}`).toEqual([]);
  });

  it("covers every name passed to icon()", () => {
    const called = spriteCallNames();
    const missing = called.filter((n) => !ICONS[n]);
    expect(
      missing,
      `icon("…") is called with names the sprite does not have: ${missing.join(", ")}. ` +
        `icon() returns "" for an unknown name, so these render as nothing.`
    ).toEqual([]);
    // A guard that finds no call sites is not passing, it is asleep.
    expect(called.length, "found no icon(\"…\") call sites to check").toBeGreaterThan(20);
  });

  it("renders an accessible svg when given a label", () => {
    const html = icon("trash", { label: "Notiz löschen" });
    expect(html).toContain("<svg");
    expect(html).toContain('aria-label="Notiz löschen"');
    expect(html).not.toContain('aria-hidden="true"');
  });

  it("hides decorative icons from assistive tech", () => {
    expect(icon("trash")).toContain('aria-hidden="true"');
  });

  it("returns an empty string for an unknown icon rather than broken markup", () => {
    expect(icon("does-not-exist")).toBe("");
  });

  it("emits one symbol per icon in the sprite block", () => {
    const markup = spriteMarkup();
    expect((markup.match(/<symbol /g) || []).length).toBe(Object.keys(ICONS).length);
    expect(markup).toContain('id="i-trash"');
  });

  /** Path data copied by hand is the failure mode this task risks: a truncated
   *  or mistyped `d` renders as a silent blob rather than an error. A real
   *  Font Awesome path is hundreds of characters and starts with a moveto, and
   *  every glyph is 512 tall by one of six widths. */
  it("has plausible geometry for every icon", () => {
    const bad = Object.entries(ICONS)
      .filter(
        ([, g]) =>
          !g ||
          typeof g.d !== "string" ||
          !/^[Mm]/.test(g.d) ||
          g.d.length < 40 ||
          !Number.isInteger(g.w) ||
          g.w < 128 ||
          g.w > 640
      )
      .map(([name]) => name);
    expect(bad, `implausible icon geometry: ${bad.join(", ")}`).toEqual([]);
  });

  /** Aspect ratio, not a square: `size` is the height, and a 320-wide glyph
   *  must come out narrower than a 640-wide one at the same height. Forcing
   *  both into a square box is the mistake this asserts against. */
  it("scales width from the glyph's own aspect ratio", () => {
    expect(icon("caret-down", { size: 32 })).toContain('width="20"'); // 320/512
    expect(icon("caret-down", { size: 32 })).toContain('height="32"');
    expect(icon("robot", { size: 32 })).toContain('width="40"'); // 640/512
    expect(icon("trash", { size: 32 })).toContain('viewBox="0 0 448 512"');
  });

  it("escapes a label rather than letting it end the attribute", () => {
    const html = icon("trash", { label: '"><script>x</script>' });
    expect(html).not.toContain("<script>");
    expect(html).toContain("&quot;");
  });
});
