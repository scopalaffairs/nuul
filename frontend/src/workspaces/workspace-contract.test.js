import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { WORKSPACES } from "./registry.js";

/**
 * The architecture test. Everything else in this pass is in service of one
 * claim: adding a workspace costs a registry descriptor and a class, and
 * touches no shell file. Nothing errors when that stops being true — the shell
 * just quietly grows a second place that has to know about workspaces, which is
 * the state this refactor started from.
 *
 * The line this draws: IDs as data are fine. `setView("graph")` is navigation,
 * `data-view-active="graph"` is state. What is not fine is `if (id === "graph")`
 * in the shell — that is a behaviour branch, and every one of them is a place a
 * new workspace has to be remembered.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

const mainFocus = stripComments(read("src/main-focus.js"));
const appShell = stripComments(read("src/components/app-shell.js"));
const shellCss = stripComments(read("src/styles/shell.css"));

const WORKSPACE_IDS = WORKSPACES.map((w) => w.id);

/** Body of `name`'s method declaration, braces counted. */
function methodBody(src, name) {
  const head = new RegExp(`(?:async\\s+)?\\b${name}\\s*\\([^)]*\\)\\s*\\{`).exec(src);
  if (!head) throw new Error(`no ${name}() found`);
  const open = src.indexOf("{", head.index);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(open + 1, i);
  }
  throw new Error(`unbalanced braces in ${name}()`);
}

describe("the workspace contract", () => {
  it("gives every workspace class mount, show and hide", async () => {
    for (const w of WORKSPACES) {
      // Resolve through the descriptor's own load(), never by rebuilding a
      // path from the id — a convention the registry does not enforce would
      // make this guard pass or fail for the wrong reason.
      const Cls = w.load ? await w.load() : (await import("./editor-workspace.js")).EditorWorkspace;
      expect(Cls, `${w.id} resolves to no class`).toBeTruthy();
      for (const method of ["mount", "show", "hide"]) {
        expect(
          typeof Cls.prototype[method],
          `${w.id} does not implement ${method}() — the contract is exactly these three`
        ).toBe("function");
      }
    }
  });

  it("never destroys DOM or state in hide()", async () => {
    for (const [file, name] of [
      ["src/components/graph-view.js", "GraphView"],
      ["src/components/timeline-view.js", "TimelineView"],
      ["src/components/canvas-view.js", "CanvasView"],
      ["src/components/conversations-view.js", "ConversationsView"],
      ["src/workspaces/editor-workspace.js", "EditorWorkspace"],
    ]) {
      const body = methodBody(stripComments(read(file)), "hide");
      for (const forbidden of ["remove()", "innerHTML", "removeChild", "= null"]) {
        expect(
          body.includes(forbidden),
          `${name}.hide() contains "${forbidden}". hide() means "not visible right now"; ` +
            `tearing anything down is what made switching slow and lossy.`
        ).toBe(false);
      }
    }
  });
});

describe("the shell branches on no workspace id", () => {
  /**
   * Every shape a literal comparison takes, not just `===`. The first version
   * of this guard matched `===` alone, which left `!==`, `==`, `!=` and
   * `switch (id) { case "graph": }` free to reintroduce exactly the branch it
   * bans — a guard that reads stricter than it is. `[!=]==?` covers all four
   * operators; both operand orders are checked, since `"graph" === id` is the
   * same coupling written backwards.
   *
   * Comparing an id against a *variable* stays legal and must not match:
   * `_setView` legitimately contains `w.id !== id` and `this._activeView !== id`.
   * Requiring a quoted literal on one side is what draws that line.
   */
  it("_setView compares no id against a literal", () => {
    const body = methodBody(mainFocus, "_setView");
    for (const id of WORKSPACE_IDS) {
      const compared = new RegExp(
        `[!=]==?\\s*["']${id}["']` + // id === "graph", id !== "graph", id == / !=
          `|["']${id}["']\\s*[!=]==?` + // "graph" === id, written the other way round
          `|case\\s*["']${id}["']` // switch (id) { case "graph": ... }
      );
      expect(
        compared.test(body),
        `_setView compares against "${id}". Passing an id as a value is navigation; ` +
          `comparing it is a behaviour branch, and every branch is a place the next ` +
          `workspace has to be remembered. Dispatch over the registry instead.`
      ).toBe(false);
    }
  });

  it("app-shell.js names no workspace", () => {
    for (const id of WORKSPACE_IDS) {
      expect(
        new RegExp(`["']${id}["']`).test(appShell),
        `app-shell.js mentions "${id}" — it renders from WORKSPACES and needs no ` +
          `knowledge of which workspaces exist`
      ).toBe(false);
    }
  });

  it("shell.css has no per-workspace rule", () => {
    for (const id of WORKSPACE_IDS) {
      expect(
        shellCss.includes(`[data-view-active="${id}"]`),
        `shell.css styles "${id}" specifically. Visibility belongs to .workspace/.is-active; ` +
          `a per-id rule is a third place a new workspace has to be added.`
      ).toBe(false);
    }
  });

  /**
   * Anti-vacuous. Every assertion above is a `.toBe(false)` over a list built
   * from WORKSPACES, so an empty registry — or one whose descriptors lost their
   * `id` — would make the whole suite pass having compared nothing at all.
   */
  it("is checking against a real workspace list", () => {
    expect(
      WORKSPACE_IDS.filter((id) => typeof id === "string" && id.length).length,
      "WORKSPACES yielded no usable ids, so the branch checks above compared nothing"
    ).toBeGreaterThan(2);
  });
});

describe("the boot workspace comes from the registry", () => {
  /**
   * The app boots into "whichever workspace the registry lists first". That
   * fact has exactly one source of truth — WORKSPACES[0].id — and three
   * readers: app-shell.js's initial nav highlight, main-focus.js's
   * DEFAULT_WORKSPACE, and index.html's markup seeds, which cannot import.
   * A literal at any of the first two reintroduces the silent desync this
   * refactor exists to remove: reorder WORKSPACES and the nav highlights one
   * workspace while another is mounted and shown.
   */
  const indexHtml = read("index.html");

  it("main-focus.js derives the boot workspace, not writes it down", () => {
    expect(
      /WORKSPACES\[0\]\.id/.test(mainFocus),
      "main-focus.js lost its WORKSPACES[0].id read — the boot workspace must be " +
        "derived from the registry, or reordering WORKSPACES desyncs the mounted " +
        "workspace from the nav highlight"
    ).toBe(true);
    for (const id of WORKSPACE_IDS) {
      const bootLiteral = new RegExp(
        `_activeView\\s*=\\s*["']${id}["']` + // this._activeView = "editor"
          `|_mount\\(\\s*["']${id}["']` // this._mount("editor") at boot
      );
      expect(
        bootLiteral.test(mainFocus),
        `main-focus.js boots into "${id}" by literal. That is a second source of ` +
          `truth for a fact the registry already states.`
      ).toBe(false);
    }
  });

  it("index.html's seeds name the registry's first workspace", () => {
    const boot = WORKSPACES[0].id;
    // HTML cannot import the registry, so these two literals are seeds, not
    // reads — the exception to the one-source-of-truth rule, documented at the
    // markup. What they must never do is drift from WORKSPACES[0].id quietly.
    expect(
      indexHtml.includes(`data-view-active="${boot}"`),
      `index.html seeds data-view-active with something other than "${boot}" — ` +
        `reorder WORKSPACES and this seed goes stale, and it only ever misleads a reader`
    ).toBe(true);
    expect(
      new RegExp(`<div class="workspace is-active" id="ws-${boot}"`).test(indexHtml),
      `index.html marks no #ws-${boot} pane is-active. The boot workspace's pane ` +
        `must be visible before the first _setView runs.`
    ).toBe(true);
  });
});
