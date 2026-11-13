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

function offenders(prop, ok) {
  return SOURCES.flatMap(({ file, text }) =>
    declarations(text, prop).filter((v) => !ok(v)).map((v) => `${file}: ${prop}: ${v}`),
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
