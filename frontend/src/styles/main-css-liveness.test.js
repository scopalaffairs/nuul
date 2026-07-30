import { describe, it, expect } from "vitest";
import { readFileSync, existsSync, statSync } from "node:fs";
import { resolve, dirname, join, sep } from "node:path";

const ROOT = process.cwd();

/** Turn an absolute path back into a repo-relative, forward-slash path. */
function toRepoPath(absPath) {
  return absPath.slice(ROOT.length + 1).split(sep).join("/");
}

/** The entry module index.html boots via <script type="module" src="...">. */
function entryModuleFromIndexHtml() {
  const html = readFileSync(resolve(ROOT, "index.html"), "utf8");
  const match = html.match(
    /<script\s+type=["']module["']\s+src=["']([^"']+)["']/
  );
  if (!match) {
    throw new Error(
      'index.html has no <script type="module" src="..."> entry point'
    );
  }
  return match[1].replace(/^\.\//, "");
}

/** All static/dynamic import specifiers referenced in a module's source text. */
function importSpecifiersIn(src) {
  const specifiers = [];
  const patterns = [
    /\bimport\s+[^'";]*?\bfrom\s+["']([^"']+)["']/g, // import x from "y"
    /\bexport\s+[^'";]*?\bfrom\s+["']([^"']+)["']/g, // export { x } from "y"
    /\bimport\(\s*["']([^"']+)["']\s*\)/g, // dynamic import("y")
    /^\s*import\s+["']([^"']+)["']/gm, // side-effect only import "y"
  ];
  for (const re of patterns) {
    for (const m of src.matchAll(re)) specifiers.push(m[1]);
  }
  return specifiers;
}

/** Resolve a relative import specifier against the importing file's directory.
 *  Tries the exact path, then "<path>.js", then "<path>/index.js".
 *  Returns null for bare/package specifiers (no leading "." ) or unresolved paths. */
function resolveImport(specifier, fromRepoPath) {
  if (!specifier.startsWith(".")) return null;
  const fromDir = dirname(resolve(ROOT, fromRepoPath));
  const target = resolve(fromDir, specifier);
  for (const candidate of [target, `${target}.js`, join(target, "index.js")]) {
    if (existsSync(candidate) && statSync(candidate).isFile()) {
      return toRepoPath(candidate);
    }
  }
  return null;
}

/** BFS from index.html's entry module over static + dynamic relative imports.
 *  Returns the set of reachable *.js files (excluding *.test.js) plus "index.html". */
function walkLiveSources() {
  const entry = entryModuleFromIndexHtml();
  const visited = new Set(["index.html"]);
  const queue = [entry];
  while (queue.length) {
    const file = queue.shift();
    if (visited.has(file) || file.endsWith(".test.js")) continue;
    const abs = resolve(ROOT, file);
    if (!existsSync(abs)) continue;
    visited.add(file);
    const src = readFileSync(abs, "utf8");
    for (const spec of importSpecifiersIn(src)) {
      const resolved = resolveImport(spec, file);
      if (resolved && !visited.has(resolved) && !resolved.endsWith(".test.js")) {
        queue.push(resolved);
      }
    }
  }
  return visited;
}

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
