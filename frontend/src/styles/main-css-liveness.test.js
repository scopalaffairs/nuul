import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources } from "./live-sources.js";

const ROOT = process.cwd();

const LIVE_SOURCES = [...walkLiveSources()];

/** Classes produced by Tiptap/ProseMirror or third-party libs, not by our source. */
const EXTERNAL_CLASS_ALLOWLIST = [
  "ProseMirror", "tiptap", "is-editor-empty", "is-empty",
  "hljs", "katex", "tableWrapper", "column-resize-handle", "selectedCell",
];

function liveText() {
  return LIVE_SOURCES.map((p) => {
    try { return readFileSync(resolve(ROOT, p), "utf8"); } catch { return ""; }
  }).join("\n");
}

/** Every class name used as a selector in the stylesheet. */
function classSelectorsIn(css) {
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const names = new Set();
  for (const match of withoutComments.matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)) names.add(match[1]);
  return [...names];
}

describe("main.css liveness reachability walk", () => {
  it("resolves a known-live deep dependency reachable only via main-focus.js", () => {
    expect(LIVE_SOURCES).toContain("src/services/viewport.js");
  });

  it("does not resolve a known-dead, unreachable module", () => {
    expect(LIVE_SOURCES).not.toContain("src/components/sidebar-panel.js");
  });
});

describe("main.css contains no dead selectors", () => {
  it("every class it styles appears in a live source file", () => {
    const css = readFileSync(resolve(ROOT, "src/styles/main.css"), "utf8");
    const live = liveText();
    const dead = classSelectorsIn(css).filter(
      (cls) => !EXTERNAL_CLASS_ALLOWLIST.includes(cls) && !live.includes(cls)
    );
    expect(dead, `dead selectors in main.css: ${dead.join(", ")}`).toEqual([]);
  });
});
