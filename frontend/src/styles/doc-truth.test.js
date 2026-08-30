import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources } from "./live-sources.js";

/**
 * frontend/CLAUDE.md drifted until half of what it described did not exist.
 * At the time this guard was written the file documented six modules under
 * `src/` root, both services and the markdown renderer — every one of them
 * unreachable — and never mentioned `src/main-focus.js`, the actual entry
 * point. 39 modules were live; 39 more were dead; the document described a
 * third set that overlapped neither cleanly.
 *
 * Prose cannot be tested, and most of that file is prose. What *can* be pinned
 * is the part that rotted: which modules the document claims exist. So the
 * module table lives between markers and is checked against reachability from
 * index.html, in both directions — a document that omits a live module misleads
 * by silence, and one that lists a dead module sends a reader to code that
 * cannot run.
 *
 * The dead modules this guard originally described were removed from the
 * repo on 2026-08-03 (see
 * docs/superpowers/specs/2026-08-03-frontend-dead-code-removal-design.md).
 * Two files remain unreachable by decision — `live-sources.js` is the walk
 * itself, `wellness-dashboard.js` is kept for possible revival — and are
 * documented as such, in a section this guard does not read: now a two-row
 * table, not a list of 39.
 */

/** Modules listed between the BEGIN/END markers in frontend/CLAUDE.md. */
function documentedModules() {
  const md = readFileSync(resolve(process.cwd(), "CLAUDE.md"), "utf8");
  const block = md.match(
    /<!-- BEGIN LIVE MODULES -->([\s\S]*?)<!-- END LIVE MODULES -->/
  );
  if (!block) throw new Error("CLAUDE.md is missing the LIVE MODULES markers");
  return [...block[1].matchAll(/`(src\/[^`]+\.js)`/g)].map((m) => m[1]);
}

const liveModules = () =>
  [...walkLiveSources()].filter((f) => f.endsWith(".js")).sort();

// Foundation Tasks 4-7 make these modules reachable before Task 8 updates the
// guarded handbook inventory. Keep the exception exact and temporary rather
// than weakening the live/dead comparison for unrelated modules.
const WRITER_MODULES_AWAITING_TASK_8_DOCS = new Set([
  "src/components/work-binder.js",
  "src/components/work-inspector.js",
  "src/services/work-client.js",
  "src/services/work-store.js",
]);

function staticImportSpecifiers(source) {
  const found = [];
  for (const pattern of [
    /^\s*import\s+[^'";]*?\bfrom\s+["']([^"']+)["']\s*;?/gm,
    /^\s*import\s+["']([^"']+)["']\s*;?/gm,
  ]) {
    for (const match of source.matchAll(pattern)) found.push({ index: match.index, path: match[1] });
  }
  return found.sort((left, right) => left.index - right.index).map(({ path }) => path);
}

describe("frontend/CLAUDE.md documents the live module set", () => {
  it("documents every live module", () => {
    const documented = new Set(documentedModules());
    const missing = liveModules().filter(
      (f) => !documented.has(f) && !WRITER_MODULES_AWAITING_TASK_8_DOCS.has(f)
    );
    expect(
      missing,
      `live but undocumented: ${missing.join(", ")}. A reader looking for where ` +
        `a behaviour lives will not find these, and the omission looks exactly ` +
        `like the module not existing.`
    ).toEqual([]);
  });

  it("documents no module that is actually dead", () => {
    const live = new Set(liveModules());
    const phantom = documentedModules().filter((f) => !live.has(f));
    expect(
      phantom,
      `documented but unreachable: ${phantom.join(", ")}. Nothing imports these ` +
        `from index.html, so editing them changes nothing that runs. If one is ` +
        `meant to be live, the bug is in the wiring, not in this table.`
    ).toEqual([]);
  });

  /**
   * Anti-vacuous. Both assertions above pass trivially against an empty table
   * and an empty walk — which is precisely the state a broken `walkLiveSources`
   * or a mangled marker block would produce.
   */
  it("is checking a real table against a real walk", () => {
    expect(
      documentedModules().length,
      "the LIVE MODULES block parsed to nothing — check the paths are in backticks"
    ).toBeGreaterThan(20);
    expect(
      liveModules().length,
      "the reachability walk found almost nothing — that is a live-sources.js bug, " +
        "not a documentation one"
    ).toBeGreaterThan(20);
  });

  /**
   * The entry point specifically. It is the one path a reader most needs and
   * the one the document omitted for longest, and it would satisfy the two
   * assertions above merely by appearing in the table — this says it must be
   * named as the entry point in the prose too.
   */
  it("names the real entry point", () => {
    const md = readFileSync(resolve(process.cwd(), "CLAUDE.md"), "utf8");
    expect(md).toContain("src/main-focus.js");
    expect(
      /index\.html[^\n]*main-focus\.js|main-focus\.js[^\n]*index\.html/.test(md),
      "CLAUDE.md never connects index.html to src/main-focus.js, so the entry " +
        "point is still something a reader has to discover"
    ).toBe(true);
  });

  it("keeps Writer JavaScript behind the explicit Work command", () => {
    const main = readFileSync(resolve(process.cwd(), "src/main-focus.js"), "utf8");
    const staticImports = staticImportSpecifiers(main);
    expect(staticImports.some((path) => /work-(binder|store|client)\.js$/.test(path))).toBe(false);
    expect(main).toMatch(/import\(["']\.\/components\/work-binder\.js["']\)/);
  });

  it("recognizes side-effect static imports without mistaking import() for one", () => {
    const fixture = `
      import "./services/work-store.js";
      import { safe } from "./safe.js";
      const lazy = import("./components/work-binder.js");
    `;
    expect(staticImportSpecifiers(fixture)).toEqual([
      "./services/work-store.js",
      "./safe.js",
    ]);
  });

  /**
   * Three claims that were true once and are now actively wrong. Each named a
   * dependency or an approach that a reader would reasonably act on: reaching
   * for force-graph, adding an `<i class="fa-...">`, or writing a max-width
   * media query.
   */
  it("no longer claims force-graph, the Font Awesome CDN, or a desktop-first strategy", () => {
    const md = readFileSync(resolve(process.cwd(), "CLAUDE.md"), "utf8");
    const stale = [];

    // Saying "force-graph was removed" is the correct thing to document; the
    // failure is presenting it as something the app uses. So the check is
    // per-line, and a line that mentions it must also say it is gone.
    const claimsForceGraph = md
      .split("\n")
      .filter((line) => /force-graph/i.test(line))
      .filter((line) => !/\b(removed|no longer|gone|gestrichen|gilt nicht)\b/i.test(line));
    if (claimsForceGraph.length) {
      stale.push(
        `force-graph as a live dependency (removed in Plan 3 Task 1; the graph ` +
          `is plain d3 SVG) — "${claimsForceGraph[0].trim().slice(0, 60)}"`
      );
    }
    if (/cdnjs\.cloudflare\.com/.test(md)) {
      stale.push("the Font Awesome CDN (removed in Plan 3 Task 3; see src/assets/icons.js)");
    }
    if (/Desktop First/i.test(md)) {
      stale.push("a desktop-first responsive strategy (inverted to mobile-first in Plans 1-3)");
    }
    expect(stale, `CLAUDE.md still asserts: ${stale.join("; ")}`).toEqual([]);
  });
});
