import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * The surface layer had no shared source: 35 shadow declarations of 14 values on
 * things that do not float, 121 literal radii, and the same reds and greens
 * written thirty times. Nothing errors when one more is added, the UI just gets
 * a little heavier. Every shadow, radius, line and colour in a linked sheet or
 * in CSS a live module injects must use the tokens in tokens.css. tokens.css
 * itself is exempt, it is where the literals live.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const SHEETS = stylesheetsFromIndexHtml().filter((f) => !f.endsWith("tokens.css"));
const MODULES = [...walkLiveSources()].filter((f) => f.endsWith(".js")).sort();
const SOURCES = [...SHEETS, ...MODULES].map((f) => ({ file: f, text: strip(read(f)) }));

function declarations(text, prop) {
  const re = new RegExp(`(?<![a-z-])${prop}\\s*:\\s*([^;}"'\`\\n]+)`, "g");
  return [...text.matchAll(re)].map((m) => m[1].trim().replace(/\s+/g, " ")).filter((v) => !v.startsWith("${"));
}

/** Split on commas that are not inside parentheses. */
const topLevel = (v) => {
  const parts = [];
  let depth = 0;
  let cur = "";
  for (const ch of v) {
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "," && depth === 0) { parts.push(cur.trim()); cur = ""; } else cur += ch;
  }
  return [...parts, cur.trim()];
};

function offenders(prop, ok, label = prop) {
  return SOURCES.flatMap(({ file, text }) =>
    declarations(text, prop).filter((v) => !ok(v)).map((v) => `${file}: ${label}: ${v}`),
  );
}

describe("shadows", () => {
  it("a shadow is the floating-layer token, none, or a ring", () => {
    const ok = (v) =>
      topLevel(v).every((p) => /^(var\(--shadow-(subtle|medium)\)|none|inherit)$/.test(p) || /^0 0 0 \d+(px)? \S.*$/.test(p));
    const bad = offenders("box-shadow", ok);
    expect(
      bad,
      `A shadow means this layer floats above the page. Floating layers (palette, dialog, sheet, dropdown, popover, toast, hover card) write var(--shadow-medium), or var(--shadow-subtle) for a small popover. Everything else deletes it. A ring is "0 0 0 Npx colour":\n${bad.join("\n")}`,
    ).toEqual([]);
  });
});

describe("radii", () => {
  it("every radius is a step, the header radius, a pill, a circle or zero", () => {
    const part = /^(var\(--radius-(sm|md|lg|pill)\)|var\(--header-control-radius\)|0|50%|inherit)$/;
    const bad = offenders("border(?:-(?:top|bottom)-(?:left|right))?-radius", (v) => v.split(/[\s/]+/).every((p) => part.test(p)), "border-radius");
    expect(
      bad,
      `Write var(--radius-sm) for 2-6px, var(--radius-md) for 7-10px, var(--radius-lg) for 12-16px, var(--radius-pill) for a fully rounded end, 50% for a circle:\n${bad.join("\n")}`,
    ).toEqual([]);
  });

  it("no JS sets a radius outside CSS text", () => {
    const bad = MODULES.flatMap((f) => [...strip(read(f)).matchAll(/\bborderRadius\b/g)].map(() => `${f}: borderRadius`));
    expect(bad, `set it in CSS text with a token:\n${bad.join("\n")}`).toEqual([]);
  });
});

describe("lines", () => {
  it("a line colour is a token, never a literal or the surface alpha", () => {
    const prop = "(?:border(?:-(?:top|right|bottom|left))?(?:-color)?|outline(?:-color)?)";
    const bad = offenders(prop, (v) => !/#[0-9a-f]{3,8}\b|rgba?\(\s*\d|hsla?\(\s*\d|rgba?\(var\(--surface-rgb\)/i.test(v), "line");
    expect(
      bad,
      `A resting line is "1px solid var(--border-subtle)". Never write a literal colour or rgba(var(--surface-rgb), x) for a line. An accent or status line is for focus, hover, selected, active, drag-over and error only:\n${bad.join("\n")}`,
    ).toEqual([]);
  });
});

describe("canvas card", () => {
  // The visible slate line on a card belonged to .is-current (the note open in the editor, or the
  // one "Auf Canvas zeigen" focused), which reads as a resting border when most boards show it.
  const css = strip(read("src/components/canvas-view.js"));
  const rules = [...css.matchAll(/(\.cv-card[^{},]*)\{((?:\$\{[^}]*\}|[^{}])*)\}/g)].map(([, sel, body]) => ({ sel: sel.trim(), body }));

  it("rests on the subtle line and the middle radius", () => {
    const base = rules.find((r) => r.sel === ".cv-card");
    expect(base.body).toMatch(/border:1px solid var\(--border-subtle\)/);
    expect(base.body).toMatch(/border-radius:var\(--radius-md\)/);
  });

  it("sets an accent line only on a state class", () => {
    const accent = /border(?:-color)?:[^;]*var\(--accent-/;
    const bad = rules.filter((r) => accent.test(r.body) && !/\.cv-card\.is-/.test(r.sel)).map((r) => r.sel);
    expect(bad, `an accent line marks a state (.is-current, .is-drop-target, .is-ghost), not the card at rest:\n${bad.join("\n")}`).toEqual([]);
  });
});

/**
 * Colours that encode data or that the user picks, not chrome. Each module keeps
 * them in one named table. Everything else uses a token.
 */
const COLOUR_DATA = {
  "src/components/cluster-colors.js": "cluster colours of the graph",
  "src/components/graph-semantics.js": "edge-type palette of the graph",
  "src/components/focus-writer.js": "TEXT_COLORS, the text colour the user picks",
  "src/components/drawing-modal.js": "PAPER, the exported drawing's ground and ink",
  "src/components/tiptap-codeblock-nodeview.js": "TERM, the output panel colours, dark in both themes like the code block",
};

describe("colours", () => {
  const LITERAL = /(?<![&\w])#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?)\(\s*\d/gi;
  const hits = (files) =>
    files.flatMap((f) => {
      const text = strip(read(f));
      return [...text.matchAll(LITERAL)].map((m) => `${f}: ${m[0]}`);
    });

  it("no literal colour in a linked sheet", () => {
    const bad = hits(SHEETS);
    expect(
      bad,
      `Status colours are var(--success-color|error-color|warning-color), a tint is color-mix(in srgb, var(--error-color) 16%, transparent). Text on an accent fill is var(--on-accent), a dimming backdrop var(--scrim), a surface rgba(var(--panel-rgb), a). Never a hex or rgb():\n${bad.join("\n")}`,
    ).toEqual([]);
  });

  it("no literal colour in live JS outside the data tables", () => {
    const bad = hits(MODULES.filter((f) => !(f in COLOUR_DATA)));
    expect(bad, `Use the same tokens in CSS text. A colour that is data belongs in a named table in a module listed in COLOUR_DATA:\n${bad.join("\n")}`).toEqual([]);
  });

  it("the data allowlist names live modules only", () => {
    expect(Object.keys(COLOUR_DATA).filter((f) => !MODULES.includes(f))).toEqual([]);
  });

  it("no invented --color-* names and no purple or cyan aliases", () => {
    const bad = SOURCES.flatMap(({ file, text }) =>
      [...text.matchAll(/var\(--(color-[a-z-]+|accent-purple|accent-cyan)/g)].map((m) => `${file}: var(--${m[1]}`),
    );
    expect(bad, `--color-* is defined nowhere, write the plain token. Use --accent-blue for purple and cyan:\n${bad.join("\n")}`).toEqual([]);
  });
});

describe("tokens", () => {
  it("every token in tokens.css is read somewhere", () => {
    const tokens = read("src/styles/tokens.css");
    const haystack = [tokens, ...SOURCES.map((s) => s.text)].join("\n");
    const dead = [...new Set([...strip(tokens).matchAll(/^\s*(--[a-z0-9-]+)\s*:/gm)].map((m) => m[1]))].filter(
      (name) => !new RegExp(`${name}(?![a-z0-9-])(?!\\s*:)`).test(haystack),
    );
    expect(dead, `Delete these tokens, nothing reads them:\n${dead.join("\n")}`).toEqual([]);
  });
});
