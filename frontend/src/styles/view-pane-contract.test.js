import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Two properties that are invisible until a human looks at the running page,
 * and that both regressed once already:
 *
 * 1. Graph and Timeline are PANES inside #workspace-host, not overlays. They
 *    used to be `position: fixed; inset: 0; z-index: var(--z-overlay)` roots
 *    appended to document.body, which covered the header's view tabs and the
 *    phone bottom nav — so each needed its own ✕ to get out of, and the tabs
 *    could not switch between them. Nothing in the app errors if one of them
 *    drifts back to document.body or to position: fixed; it just silently
 *    swallows the shell again.
 *
 * 2. The phone docked format bar is hidden from 640px up. editor-phone-config
 *    decides ONCE per Editor whether #bubbleMenu becomes that bar, so a session
 *    booted at phone width and then widened keeps the .format-bar class — and
 *    the bar stayed pinned across the bottom of the desktop window, full-bleed
 *    and undismissable, for the rest of the session. Only a viewport rule can
 *    catch that, and only this test can catch the viewport rule going missing.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");

const shellCss = stripComments(read("src/styles/shell.css"));
const focusWriterCss = stripComments(read("src/styles/focus-writer.css"));
const indexHtml = read("index.html");

/** Body of the first `@media (min-width: <px>)` block in `css`, braces counted
 *  (the block contains many nested rule bodies, so indexOf("}") is wrong). */
function mediaBlock(css, minWidth) {
  const head = new RegExp(`@media\\s*\\(min-width:\\s*${minWidth}px\\)`).exec(css);
  if (!head) throw new Error(`no @media (min-width: ${minWidth}px) block found`);
  const open = css.indexOf("{", head.index);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}" && --depth === 0) return css.slice(open + 1, i);
  }
  throw new Error(`unbalanced braces in the ${minWidth}px block`);
}

describe("the view pane hosts Graph and Timeline instead of an overlay", () => {
  it("index.html provides #workspace-host inside .editor-area", () => {
    expect(indexHtml).toMatch(/id="workspace-host"/);
    // Order matters only in that it must be a sibling inside the editor area,
    // which is what makes it share the pane's box with the editor.
    const area = /<div class="editor-area">([\s\S]*?)<\/div>\s*<nav/.exec(indexHtml);
    expect(area, "could not find .editor-area's children in index.html").not.toBeNull();
    expect(area[1]).toMatch(/id="workspace-host"/);
  });

  it("shell.css gives #workspace-host a containing block for its absolute children", () => {
    const rule = /#workspace-host\s*\{([^}]*)\}/.exec(shellCss);
    expect(rule, "shell.css has no #workspace-host rule").not.toBeNull();
    expect(
      rule[1],
      "#workspace-host must be position: relative — both views position their root " +
        "absolute; inset: 0 and would otherwise resolve against the viewport, i.e. go " +
        "full-screen again"
    ).toMatch(/position:\s*relative/);
  });

  it("shows workspaces by class, with no per-id rule", () => {
    expect(shellCss).toMatch(/#workspace-host\s*>\s*\.workspace\s*\{[^}]*display:\s*none/);
    expect(shellCss).toMatch(/#workspace-host\s*>\s*\.workspace\.is-active\s*\{[^}]*display:\s*flex/);
    for (const id of ["editor", "graph", "timeline"]) {
      expect(
        shellCss,
        `shell.css still has a [data-view-active="${id}"] rule — visibility is the ` +
          `is-active class's job, and a per-id rule is what a new workspace would ` +
          `have to remember to add`
      ).not.toMatch(new RegExp(`\\[data-view-active="${id}"\\]`));
    }
  });

  for (const [file, rootClass] of [
    ["src/components/graph-view.js", "gv-overlay"],
    ["src/components/timeline-view.js", "tl-overlay"],
  ]) {
    describe(file, () => {
      const src = read(file);

      it("mounts into the host it was given, not document.body", () => {
        expect(
          src,
          "appending the root to document.body puts it back outside the shell's pane"
        ).not.toMatch(/document\.body\.appendChild\(\s*this\.overlay\s*\)/);
        expect(src).toMatch(/this\.host\.appendChild\(\s*this\.overlay\s*\)/);
      });

      it(`positions .${rootClass} absolutely, with no z-index`, () => {
        const rule = new RegExp(`\\.${rootClass}\\{([^}]*)\\}`).exec(stripComments(src));
        expect(rule, `no .${rootClass} rule found in the injected CSS`).not.toBeNull();
        expect(rule[1]).toMatch(/position:\s*absolute/);
        expect(
          rule[1],
          "a z-index here means the view is being layered over the shell again rather " +
            "than filling a pane inside it"
        ).not.toMatch(/z-index/);
      });

      it("has no close button — the view tabs are how you leave", () => {
        expect(src).not.toMatch(/aria-label="Schließen"/);
      });
    });
  }

  // Canvas satisfies the same contract with different member names: it builds
  // `this.root` (class .cv-root) rather than `this.overlay`, so the loop above
  // cannot cover it. It was left unguarded until 2026-08-11, which meant Canvas
  // could drift back to document.body, grow a z-index, or grow a ✕ — all three
  // of the regressions the loop exists to prevent — with nothing failing.
  describe("src/components/canvas-view.js", () => {
    const src = read("src/components/canvas-view.js");

    it("mounts into the host it was given, not document.body", () => {
      expect(
        src,
        "appending the root to document.body puts it back outside the shell's pane"
      ).not.toMatch(/document\.body\.appendChild\(\s*this\.root\s*\)/);
      expect(src).toMatch(/this\.host\.appendChild\(\s*this\.root\s*\)/);
    });

    it("positions .cv-root absolutely, with no z-index", () => {
      const rule = /\.cv-root\{([^}]*)\}/.exec(stripComments(src));
      expect(rule, "no .cv-root rule found in the injected CSS").not.toBeNull();
      expect(rule[1]).toMatch(/position:\s*absolute/);
      expect(
        rule[1],
        "a z-index here means the view is being layered over the shell again rather " +
          "than filling a pane inside it"
      ).not.toMatch(/z-index/);
    });

    it("has no close button — the view tabs are how you leave", () => {
      expect(src).not.toMatch(/aria-label="Schließen"/);
    });

    it("never uses position: fixed for the pane itself", () => {
      // fixed is reserved for dialogs, anchored transients and notifications.
      // Canvas injects its own CSS, so overlay-policy.test.js — which reads
      // linked stylesheets — cannot see this file.
      const css = stripComments(src);
      const cvRoot = /\.cv-root\{([^}]*)\}/.exec(css);
      expect(cvRoot[1]).not.toMatch(/position:\s*fixed/);
    });
  });
});

describe("the phone format bar never survives into a wide viewport", () => {
  it("focus-writer.css hides .bubble-menu.format-bar from 640px up", () => {
    const tablet = mediaBlock(focusWriterCss, 640);
    const rule = /\.bubble-menu\.format-bar\s*\{([^}]*)\}/.exec(tablet);
    expect(
      rule,
      "the @media (min-width: 640px) block has no .bubble-menu.format-bar rule — a session " +
        "that booted at phone width and was widened will show the docked bar over the desktop editor"
    ).not.toBeNull();
    expect(rule[1]).toMatch(/display:\s*none/);
  });
});
