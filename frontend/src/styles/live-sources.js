/**
 * Derived import-reachability walk, shared by tests that need to know which
 * source files are actually live (reachable from index.html's entry module)
 * versus dead code sitting in the tree unreferenced.
 *
 * Originally written for main-css-liveness.test.js; extracted here so other
 * guards (e.g. z-order-guard.test.js) can reuse the exact same derivation
 * instead of hardcoding a parallel file list that can drift out of sync.
 */
import { readFileSync, existsSync, statSync } from "node:fs";
import { resolve, dirname, join, sep } from "node:path";

const ROOT = process.cwd();

/** Turn an absolute path back into a repo-relative, forward-slash path. */
function toRepoPath(absPath) {
  return absPath.slice(ROOT.length + 1).split(sep).join("/");
}

/** The entry module index.html boots via <script type="module" src="...">. */
export function entryModuleFromIndexHtml() {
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

/** Every `<link rel="stylesheet" href="...">` index.html loads directly —
 *  these are live CSS the JS-import walk below can never see, since they
 *  are wired up as <link> tags, not imported by any JS module. */
export function stylesheetsFromIndexHtml() {
  const html = readFileSync(resolve(ROOT, "index.html"), "utf8");
  const hrefs = [];
  for (const m of html.matchAll(/<link\s+[^>]*rel=["']stylesheet["'][^>]*>/g)) {
    const hrefMatch = m[0].match(/href=["']([^"']+)["']/);
    if (hrefMatch && hrefMatch[1].startsWith(".")) {
      hrefs.push(hrefMatch[1].replace(/^\.\//, ""));
    }
  }
  return hrefs;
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
 *  Returns the set of reachable *.js files (excluding *.test.js) plus
 *  "index.html", and any *.css files reached via a JS side-effect import
 *  (e.g. `import "./styles/foo.css"`). */
export function walkLiveSources() {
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
