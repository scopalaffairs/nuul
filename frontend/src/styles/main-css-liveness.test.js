import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { resolve, join } from "node:path";

/** Modules reachable from index.html -> src/main-focus.js, plus index.html itself. */
const LIVE_SOURCES = [
  "index.html",
  "src/main-focus.js",
  "src/components/focus-writer.js",
  "src/components/context-panel.js",
  "src/components/graph-view.js",
  "src/components/timeline-view.js",
  "src/components/command-palette.js",
  "src/components/node-hover-card.js",
  "src/components/lookup-card.js",
  "src/components/note-link-autocomplete.js",
  "src/components/drawing-modal.js",
  "src/components/file-upload-modal.js",
  "src/components/code-runner.js",
  "src/components/conversation-toc.js",
  "src/components/tiptap-codeblock-nodeview.js",
  "src/components/app-shell.js",
  "src/components/sheet.js",
  "src/utils/toast.js",
  "src/utils/confirm.js",
];

/** Classes produced by Tiptap/ProseMirror or third-party libs, not by our source. */
const EXTERNAL_CLASS_ALLOWLIST = [
  "ProseMirror", "tiptap", "is-editor-empty", "is-empty",
  "hljs", "katex", "tableWrapper", "column-resize-handle", "selectedCell",
];

function liveText() {
  return LIVE_SOURCES.map((p) => {
    try { return readFileSync(resolve(process.cwd(), p), "utf8"); } catch { return ""; }
  }).join("\n");
}

/** Every class name used as a selector in the stylesheet. */
function classSelectorsIn(css) {
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const names = new Set();
  for (const match of withoutComments.matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)) names.add(match[1]);
  return [...names];
}

describe("main.css contains no dead selectors", () => {
  it("every class it styles appears in a live source file", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles/main.css"), "utf8");
    const live = liveText();
    const dead = classSelectorsIn(css).filter(
      (cls) => !EXTERNAL_CLASS_ALLOWLIST.includes(cls) && !live.includes(cls)
    );
    expect(dead, `dead selectors in main.css: ${dead.join(", ")}`).toEqual([]);
  });
});
