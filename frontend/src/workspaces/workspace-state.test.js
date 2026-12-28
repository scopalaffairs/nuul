import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * "Switching tabs feels instantaneous" is a property with no failing symptom:
 * a workspace that refetches on every show still works, it just costs a round
 * trip and silently drops the camera the user placed. Both regressed exactly
 * that way before — GraphView.show() called _loadEgo() unconditionally.
 *
 * Two rules, both source-level because there is no way to observe them at
 * runtime in jsdom without a d3 canvas and a live API:
 *
 * 1. show() adds is-active before its first await. That IS the instant switch.
 * 2. User state lives in one named `state` object on the instance — not in
 *    loose fields, not in the DOM, not on window.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const stripComments = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

/** Body of `name`'s method declaration, braces counted. */
function methodBody(src, name) {
  const head = new RegExp(`(?:async\\s+)?${name}\\s*\\([^)]*\\)\\s*\\{`).exec(src);
  if (!head) throw new Error(`no ${name}() found`);
  const open = src.indexOf("{", head.index);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(open + 1, i);
  }
  throw new Error(`unbalanced braces in ${name}()`);
}

const VIEWS = [
  ["src/components/graph-view.js", "GraphView"],
  ["src/components/timeline-view.js", "TimelineView"],
  ["src/components/canvas-view.js", "CanvasView"],
];

describe("workspaces show instantly and keep their own state", () => {
  for (const [file, name] of VIEWS) {
    describe(name, () => {
      const src = stripComments(read(file));

      it("adds is-active before its first await", () => {
        const body = methodBody(src, "show");
        const activate = body.indexOf('classList.add("is-active")');
        expect(activate, "show() never adds is-active").toBeGreaterThan(-1);
        const firstAwait = body.indexOf("await");
        if (firstAwait > -1) {
          expect(
            activate,
            "show() awaits before revealing the workspace, so the switch waits on the " +
              "network instead of being a class toggle"
          ).toBeLessThan(firstAwait);
        }
      });

      it("revalidates only when something invalidated it", () => {
        const body = methodBody(src, "show");
        expect(
          body,
          "show() must gate its refetch on the stale flag — an unconditional reload " +
            "is a round trip on every single tab switch"
        ).toMatch(/this\._stale/);
      });

      it("subscribes itself to its own staleness signals", () => {
        expect(
          src,
          `${name} must decide for itself what invalidates it. A dependsOn field in the ` +
            `registry would make the shell responsible for knowing.`
        ).toMatch(/addEventListener\(\s*["']agentic:note-/);
      });

      it("keeps user state in one named state object", () => {
        expect(src).toMatch(/this\.state\s*=\s*\{/);
      });

      it("keeps no user state on window", () => {
        expect(
          src,
          "window is a debug handle for the instance, never a state store"
        ).not.toMatch(/window\.\w*[Ss]tate\s*=/);
      });
    });
  }

  it("GraphView tracks camera, selection and filter", () => {
    const src = read("src/components/graph-view.js");
    for (const key of ["camera", "selectedId", "typeFilter"]) {
      expect(src, `GraphView.state has no ${key}`).toMatch(new RegExp(`state\\.${key}`));
    }
  });

  it("TimelineView tracks zoom and brush in the same state object", () => {
    const src = read("src/components/timeline-view.js");
    for (const key of ["zoomT", "brushRange"]) {
      expect(src, `TimelineView.state has no ${key}`).toMatch(new RegExp(`state\\.${key}`));
    }
    // \b matters: `this._zoomTimer` is a legitimate, unrelated field (the
    // zoom-settled debounce) and a bare /this\._zoomT/ matches its prefix.
    expect(
      src,
      "_zoomT/_brushRange are loose fields; fold them into the existing this.state"
    ).not.toMatch(/this\._zoomT\b|this\._brushRange\b/);
  });

  it("CanvasView tracks camera and cards in the same state object", () => {
    const src = read("src/components/canvas-view.js");
    // The camera the user placed and the cards they arranged ARE the workspace.
    // Anywhere other than this.state they die on the first switch — hide() is
    // contractually forbidden from rebuilding them. Graph/Timeline are asserted
    // by usage site (state.camera = …); Canvas is asserted at the one place
    // both keys must exist from the skeleton on: the state object's literal.
    // Non-vacuous — no state object is a thrown failure, a dropped key a red one.
    const init = /this\.state\s*=\s*\{([^}]*)\}/.exec(src);
    expect(init, "CanvasView has no this.state object at all").toBeTruthy();
    for (const key of ["camera", "cards"]) {
      expect(
        new RegExp(`\\b${key}\\b`).test(init[1]),
        `CanvasView.state has no ${key} key`
      ).toBe(true);
    }
  });

  it("CanvasView restores the camera from state, not from the DOM", () => {
    // The restore must read this.state — a restore that read the world
    // element's style back would re-derive user state from the DOM, which is
    // the coupling this.state exists to remove.
    const body = methodBody(stripComments(read("src/components/canvas-view.js")), "_restoreCamera");
    expect(body, "_restoreCamera does not read state.camera").toMatch(/this\.state\.camera/);
  });

  it("main-focus dispatches both staleness events", () => {
    const src = read("src/main-focus.js");
    // _signal() owns the "agentic:" prefix, so no call site spells a full event
    // name out in one piece. Assert the prefixing and both call sites instead —
    // losing either one still fails, which is the property that matters.
    expect(src).toMatch(/new CustomEvent\(`agentic:\$\{name\}`\)/);
    expect(src).toMatch(/_signal\(['"]note-current['"]\)/);
    expect(src).toMatch(/_signal\(['"]note-saved['"]\)/);
  });
});
