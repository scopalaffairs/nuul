import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * Graph, Timeline and Canvas each wrote their own head (14px padding, a pill
 * button row in one of them) and the Writer a fourth toolbar, so the bars under
 * the app header disagreed on height, edge and button style. There is one bar,
 * `.workspace-bar` in main.css. A workspace that has a bar renders it and
 * declares no geometry of its own on it.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const BAR_MODULES = [
  "src/components/graph-view.js",
  "src/components/timeline-view.js",
  "src/components/canvas-view.js",
  "src/components/focus-writer.js",
];

const SOURCES = [...stylesheetsFromIndexHtml(), ...[...walkLiveSources()].filter((f) => f.endsWith(".js"))]
  .filter((f) => !f.endsWith("main.css"))
  .map((f) => ({ file: f, text: strip(read(f)) }));

const OWN_BAR = /\.(?:gv|tl|cv)-head\b|\.editor-toolbar\b/;
const GEOMETRY = /(?<![a-z-])(?:min-height|padding[a-z-]*|border-bottom)\s*:/;

describe("workspace bar", () => {
  it.each(BAR_MODULES)("%s renders .workspace-bar", (file) => {
    expect(read(file)).toMatch(/class="[^"]*\bworkspace-bar\b/);
  });

  it("a bar button's label is hidden below 640px and adds no height", () => {
    // Canvas's labelled buttons were 36px next to the icon-only 34px ones: the label's line box
    // is taller than a 16px icon. One rule on .toolbar-btn-label, not a height on a workspace's buttons.
    const css = strip(read("src/styles/focus-writer.css"));
    expect(css).toMatch(/\.toolbar-btn-label\s*\{[^}]*display:\s*none[^}]*line-height:\s*1\s*;/);
    expect(css).toMatch(/@media \(min-width: 640px\)\s*\{[\s\S]*?\.toolbar-btn-label\s*\{\s*display:\s*inline;/);
  });

  it("no workspace declares its own bar geometry", () => {
    const bad = SOURCES.flatMap(({ file, text }) =>
      [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
        .filter(([, sel, body]) => OWN_BAR.test(sel) && GEOMETRY.test(body))
        .map(([, sel]) => `${file}: ${sel.trim().replace(/\s+/g, " ")}`),
    );
    expect(bad, `Height, edge and line of a bar live on .workspace-bar in main.css only:\n${bad.join("\n")}`).toEqual([]);
  });
});
