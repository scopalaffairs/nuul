import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { walkLiveSources, stylesheetsFromIndexHtml } from "./live-sources.js";

/**
 * The architectural rule:
 *
 *   position: fixed is reserved for dialogs, anchored transients and
 *   notifications. No workspace and no feature view is ever fixed.
 *
 * Graph and Timeline were both `position: fixed; inset: 0` roots on
 * document.body once. They covered the header tabs and the bottom nav, so each
 * needed its own ✕ to escape and the tabs could not switch between them. The
 * editor's fullscreen mode did the same thing and additionally threw on the way
 * out, stranding the user in it.
 *
 * Nothing errors when a view drifts back to fixed. It just swallows the shell
 * again. So every fixed selector must be listed here with a reason, and a new
 * one fails until someone writes down why it is not a view.
 */

const ALLOWED = {
  // Dialogs and their scrims — the one thing fixed is actually for.
  ".sheet": "bottom-sheet dialog (shell.css)",
  ".sheet-backdrop": "bottom-sheet scrim (shell.css)",
  ".cmdp-scrim": "command palette scrim + panel; one fixed rule covers both (command-palette.js)",
  ".toast-prompt-overlay": "service-worker update prompt, a dialog (toast.css)",
  ".drawing-modal": "dialog (drawing-modal.css)",
  ".fum-overlay": "file-import dialog's scrim — the modal root is .fum-overlay, not .file-upload-modal (file-upload-modal.css)",
  ".conversation-modal": "dialog (conversation-modal.css)",

  // Anchored transients: positioned from getBoundingClientRect(), so the
  // viewport IS their coordinate space. fixed is correct here, not a shortcut.
  ".fw-link-chip": "anchored to a link's client rect (focus-writer.js)",
  ".nhc-float": "anchored to a graph node's client rect (node-hover-card.js)",
  ".lkc-card": "anchored to a wikilink's client rect (lookup-card.js)",
  ".nla-dropdown": "anchored to the caret's client rect (note-link-autocomplete.js)",

  // Notifications.
  ".toast-container": "toasts, viewport-anchored by definition (toast.css)",

  // Keyboard chrome: docks to --kb-height, published by services/viewport.js
  // from the VisualViewport API. Documented exception — it is chrome, not a
  // view, and it cannot dock to anything but the viewport.
  ".bubble-menu.format-bar": "phone format bar, docked above the software keyboard (focus-writer.css)",

  // Decoration.
  "body::before": "background pattern (main.css)",

  // Not a selector: an inline style on a throwaway probe element that is
  // appended, measured and removed within one synchronous function, never
  // painted. It is listed by the name of the method that writes it, so
  // renaming or moving that code fails here and gets re-read rather than
  // silently inheriting an exemption.
  "_resolveSafeBottomInset()": "off-screen measurement probe for --safe-b (focus-writer.js)",
};

/**
 * Every selector in `css` whose block declares position: fixed.
 *
 * Two things this has to survive that a pure-CSS parser would not. Live rules
 * are not all in .css files — four of the fixed selectors below live in
 * template literals inside JS modules that inject a <style> at first use, and a
 * guard that only read stylesheetsFromIndexHtml() would be blind to every one
 * of them. And in a JS file the text preceding a rule is code, not a selector,
 * so the captured "selector" is normalized to its last line: without that,
 * `.cmdp-scrim` arrives as four lines of the function that emits it and can
 * never match an allowlist key.
 */
function fixedSelectors(css) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    if (!/position\s*:\s*fixed/.test(m[2])) continue;
    for (const sel of m[1].split(",")) {
      const clean = sel.split("\n").pop().split("`").pop().trim();
      if (clean && !clean.startsWith("@")) out.push(clean);
    }
  }
  return out;
}

const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

describe("position: fixed is reserved for dialogs, transients and notifications", () => {
  const found = new Map(); // selector -> file

  const files = [
    ...stylesheetsFromIndexHtml(),
    ...[...walkLiveSources()].filter((f) => f.endsWith(".js")),
  ];
  for (const file of files) {
    const src = stripComments(readFileSync(resolve(process.cwd(), file), "utf8"));
    for (const sel of fixedSelectors(src)) if (!found.has(sel)) found.set(sel, file);
  }

  it("found some, so the walk is actually reading files", () => {
    expect(found.size, "no position: fixed anywhere — the source walk is broken").toBeGreaterThan(3);
  });

  it("lists every fixed selector in the allowlist with a reason", () => {
    const unlisted = [...found].filter(([sel]) => !(sel in ALLOWED));
    expect(
      unlisted,
      "unlisted position: fixed selector(s). If this is a dialog, an anchored " +
        "transient or a notification, add it to ALLOWED with a reason. If it is a " +
        "workspace or a feature view, it belongs inside #workspace-host instead — " +
        "that is the rule this guard exists for.\n" +
        unlisted.map(([sel, file]) => `  ${sel}  (${file})`).join("\n")
    ).toEqual([]);
  });

  it("allows no feature view", () => {
    for (const sel of Object.keys(ALLOWED)) {
      for (const banned of [".gv-overlay", ".tl-overlay", ".focus-writer", ".workspace"]) {
        expect(
          sel.startsWith(banned),
          `"${sel}" is a workspace root. A workspace fills a pane inside the shell; ` +
            `it never layers over it.`
        ).toBe(false);
      }
    }
  });

  /**
   * The allowlist is the document here, and an entry that no longer matches
   * anything is a stale claim about the codebase — the shape of rot this whole
   * plan exists to stop. It also silently weakens the guard: a dead key can
   * shadow a real selector that later takes the same name.
   */
  it("carries no entry for a selector that no longer exists", () => {
    const stale = Object.keys(ALLOWED).filter((sel) => !found.has(sel));
    expect(
      stale,
      `allowlisted but no longer position: fixed anywhere live: ${stale.join(", ")}. ` +
        `Delete the entry — a reason for a rule that is gone reads as a rule that is still there.`
    ).toEqual([]);
  });
});
