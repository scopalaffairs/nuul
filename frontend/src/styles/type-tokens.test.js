import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * The type layer had no shared source: ten font stacks, 36 literal font sizes,
 * fifty untokenised weights. Nothing errors when a new one is added, the UI
 * just gets a little less calm. Every type declaration in a linked sheet or in
 * CSS a live module injects must use the roles and scale in tokens.css.
 * tokens.css itself is exempt, it is where the literals live.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const SHEETS = stylesheetsFromIndexHtml().filter((f) => !f.endsWith("tokens.css"));
const MODULES = [...walkLiveSources()].filter((f) => f.endsWith(".js")).sort();
const SOURCES = [...SHEETS, ...MODULES].map((f) => ({ file: f, text: strip(read(f)) }));

/** font-family values contain quotes, so only that property may run through them. */
function declarations(text, prop) {
  const stop = prop === "font-family" ? ";}`\\n" : ";}\"'`\\n";
  const re = new RegExp(`(?<![a-z-])${prop}\\s*:\\s*([^${stop}]+)`, "g");
  return [...text.matchAll(re)].map((m) => m[1].trim().replace(/\s+/g, " ")).filter((v) => !v.startsWith("${"));
}

function offenders(prop, ok) {
  return SOURCES.flatMap(({ file, text }) =>
    declarations(text, prop).filter((v) => !ok(v)).map((v) => `${file}: ${prop}: ${v}`),
  );
}

const jsApiForms = (names) =>
  MODULES.flatMap((f) => {
    const text = strip(read(f));
    const hits = [];
    const prop = new RegExp(`\\b(${names.camel})\\b`, "g");
    for (const m of text.matchAll(prop)) hits.push(`${f}: ${m[1]}`);
    const attr = new RegExp(`\\.attr\\(\\s*["'](${names.css})["']`, "g");
    for (const m of text.matchAll(attr)) hits.push(`${f}: .attr("${m[1]}") cannot take var(), use .style()`);
    return hits;
  });

describe("font families", () => {
  it("every font-family is a role token or inherit", () => {
    const bad = offenders("font-family", (v) => /^(var\(--font-(ui|display|reading|mono)\)|inherit)$/.test(v));
    expect(bad, `write var(--font-ui|display|reading|mono) or inherit instead:\n${bad.join("\n")}`).toEqual([]);
  });

  it("no JS sets a font family outside CSS text", () => {
    const bad = jsApiForms({ camel: "fontFamily|ctx\\.font\\s*=", css: "font-family" });
    expect(bad, `set it in CSS with var(--font-*):\n${bad.join("\n")}`).toEqual([]);
  });
});

describe("font weights", () => {
  it("only regular and bold exist", () => {
    const bad = offenders("font-weight", (v) => /^(400|700|normal|bold|inherit)$/.test(v));
    expect(bad, `Arial and Georgia have two cuts, write 400 or 700, or delete it if 400 is inherited:\n${bad.join("\n")}`).toEqual([]);
  });

  it("no JS sets a weight outside CSS text", () => {
    const bad = jsApiForms({ camel: "fontWeight", css: "font-weight" });
    expect(bad, `set it in CSS text, 400 or 700:\n${bad.join("\n")}`).toEqual([]);
  });
});
