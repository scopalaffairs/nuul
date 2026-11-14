import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * type-tokens.test.js keeps every size on the scale. It cannot see that the same
 * role was set on different steps: a row title was 13px in the Timeline, 15px in
 * Kontext and the Binder, 16px in the Inspector and in Gespräche, and the text
 * action in Kontext was as large as the panel title above it. One role, one
 * value. Each selector below is named by the role it plays, and the role names
 * the size.
 *
 * The Binder is the reference for these values but is not listed: it is rebuilt
 * on its own schedule and a renamed class would fail this guard. Add its
 * selectors here once its markup settles.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");
const norm = (s) => s.trim().replace(/\s+/g, " ");

const SOURCES = [...stylesheetsFromIndexHtml(), ...[...walkLiveSources()].filter((f) => f.endsWith(".js"))]
  .filter((f) => !f.endsWith("tokens.css"))
  .map((f) => ({ file: f, text: strip(read(f)) }));

const RULES = SOURCES.flatMap(({ file, text }) =>
  [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selectors, body]) => ({
    file,
    selectors: selectors.split(",").map(norm),
    body,
  })),
);

/** Every value any rule gives `prop` on exactly `selector`, whitespace removed. */
function declared(selector, prop) {
  const decl = new RegExp(`(?<![a-z-])${prop}\\s*:\\s*([^;}]+)`, "g");
  return RULES.filter((r) => r.selectors.includes(selector)).flatMap((r) =>
    [...r.body.matchAll(decl)].map((m) => ({ file: r.file, value: m[1].replace(/\s+/g, "") })),
  );
}

const ROLES = [
  {
    role: "row title",
    size: "var(--text-ui)",
    selectors: [".item-preview", ".cv-row-title", ".tl-item-title", ".cv-card-title", ".work-binder-node", ".work-overview-meta dt", ".work-overview-meta dd"],
  },
  {
    role: "row meta and form label",
    size: "var(--text-xs)",
    selectors: [".item-score", ".cv-row-meta", ".tl-item-sub", ".work-inspector-form > label:not(.work-inspector-check)"],
  },
  {
    role: "section label",
    size: "var(--text-xs)",
    transform: "uppercase",
    tracking: "var(--tracking-label)",
    selectors: [".section-title", ".tl-day", ".cv-section", ".work-inspector-kicker", ".work-binder-kicker"],
  },
  {
    role: "panel title",
    size: "var(--text-lg)",
    lineHeight: "var(--line-height-tight)",
    selectors: [".context-header h3", ".work-inspector-header h2"],
  },
  {
    role: "text action in a panel body",
    size: "var(--text-ui)",
    selectors: [".refresh-btn", ".work-inspector-save"],
  },
];

/** Elements that take their size from the base rule of their role and must not set one. */
const INHERIT_ROLE = [
  [".kb-score", "row meta, set by .item-score"],
  [".ctx-suggest-btn", "text action, set by .refresh-btn"],
];

const expectAll = (selector, prop, target, role) => {
  const found = declared(selector, prop);
  const wrong = found.filter((d) => d.value !== target.replace(/\s+/g, ""));
  expect(found.length, `${selector} sets no ${prop}, the ${role} role is ${target}`).toBeGreaterThan(0);
  expect(
    wrong.map((d) => `${d.file}: ${selector} { ${prop}: ${d.value} }`),
    `the ${role} role is ${prop}: ${target}, fix the rule that sets it and add no override on top`,
  ).toEqual([]);
};

describe("type roles", () => {
  for (const { role, size, transform, tracking, lineHeight, selectors } of ROLES) {
    describe(role, () => {
      it.each(selectors)(`%s is ${size}`, (selector) => expectAll(selector, "font-size", size, role));

      if (transform) it.each(selectors)(`%s is ${transform} with ${tracking}`, (selector) => {
        expectAll(selector, "text-transform", transform, role);
        expectAll(selector, "letter-spacing", tracking, role);
      });

      if (lineHeight) it.each(selectors)(`%s has ${lineHeight}`, (selector) => expectAll(selector, "line-height", lineHeight, role));
    });
  }

  it.each(INHERIT_ROLE)("%s sets no font-size of its own (%s)", (selector) => {
    expect(declared(selector, "font-size"), `${selector} takes its role's size from the base rule, delete the declaration`).toEqual([]);
  });
});
