import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { PRIMARY_ACTIONS, OVERFLOW_ACTIONS, allActionIds } from "./toolbar-actions.js";

/**
 * Actions the toolbar's shared switch (handleToolbarAction) can dispatch that
 * must NOT appear in PRIMARY_ACTIONS/OVERFLOW_ACTIONS: either true chrome
 * (the overflow trigger, note back/forward — not editing actions at all), or
 * an action reachable only from its own hardcoded desktop toolbar button and
 * deliberately absent from the phone "Werkzeuge" overflow sheet. Full Focus
 * is the latter — it duplicated into two menus on phone (the app-shell's
 * header "..." AND this sheet, one row further down); the header entry is
 * the one that stays.
 */
const CHROME_ACTIONS = ["overflow", "note-back", "note-forward", "focus-fullscreen"];

const src = readFileSync(resolve(process.cwd(), "src/components/focus-writer.js"), "utf8");

/**
 * Extracts the `{ ... }` body that immediately follows the first match of
 * `headRe`, by counting braces. A plain `indexOf` of some closing marker is
 * wrong the moment the body itself contains nested braces (arrow functions,
 * object literals, if-blocks) — the same reason shell-desktop-rail-flex.test.js's
 * `extractBracedBlock` exists. Reused here verbatim for the same reason.
 */
function extractBracedBlock(text, headRe) {
  const headMatch = headRe.exec(text);
  if (!headMatch) throw new Error(`extractBracedBlock: no match for ${headRe}`);
  const openIdx = text.indexOf("{", headMatch.index);
  if (openIdx === -1) throw new Error(`extractBracedBlock: no "{" after ${headRe}`);
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === "{") depth++;
    else if (text[i] === "}") {
      depth--;
      if (depth === 0) return text.slice(openIdx + 1, i);
    }
  }
  throw new Error(`extractBracedBlock: unbalanced braces for ${headRe}`);
}

function caseIdsIn(body) {
  return [...body.matchAll(/case\s+"([a-z0-9-]+)":/g)].map((m) => m[1]);
}

/**
 * Every data-action the editor's TOOLBAR delegation handler (handleToolbarAction,
 * the switch shared by setupToolbar's click listener and _openToolbarOverflow's
 * sheet) can dispatch.
 *
 * Anchored on the METHOD DECLARATION `handleToolbarAction(action) {`, not the
 * bare identifier "handleToolbarAction" — that string also appears at call
 * sites (`this.handleToolbarAction(btn.dataset.action)` in setupToolbar,
 * `this.handleToolbarAction(choice)` in _openToolbarOverflow), and neither of
 * those is followed by "(action) {". A previous version of this test anchored
 * on the bare method NAME "setupToolbar()", which ALSO occurs at its own call
 * site in init() ("this.setupToolbar();") — indexOf() returns the first hit,
 * which was that earlier call site, not the method declaration. The "body" it
 * then sliced out (a few characters up to the next anchor) contained zero
 * `case` statements, so `toolbarHandledActions()` always returned `[]` and
 * "covers every action" passed vacuously no matter what PRIMARY_ACTIONS /
 * OVERFLOW_ACTIONS contained. Anchoring on a signature string that only the
 * declaration matches, plus extracting via brace-counting instead of a second
 * indexOf, closes both holes at once.
 */
function toolbarHandledActions() {
  const body = extractBracedBlock(src, /handleToolbarAction\(action\)\s*\{/);
  return caseIdsIn(body).filter((id) => !CHROME_ACTIONS.includes(id));
}

/**
 * Every data-action the bubble menu's OWN delegation handler (setupBubbleMenu,
 * a separate switch for the text-selection popup) can dispatch. Anchored on
 * the method declaration "setupBubbleMenu() {" — the call site in init() is
 * "this.setupBubbleMenu();", which ends in ");" rather than ") {", so it can't
 * be mistaken for the declaration either.
 *
 * This is scanned the same brace-counted way (not a hardcoded skip-list like
 * `["lookup"]`) so that if the bubble menu ever gains or loses an action, the
 * set of "bubble-menu-exclusive" ids used below stays derived from the real
 * source instead of silently going stale.
 */
function bubbleMenuHandledActions() {
  const body = extractBracedBlock(src, /setupBubbleMenu\(\)\s*\{/);
  return caseIdsIn(body);
}

/**
 * The hand-written phone un-hide list in focus-writer.css (`.toolbar-left >
 * [data-action="undo"], ... { display: inline-flex; }`). It exists because
 * `.toolbar-left > [data-action]` / `.toolbar-right > [data-action]` hide
 * every toolbar button by default on phone (see the comment above that rule
 * in focus-writer.css), and this second selector list un-hides only the
 * PRIMARY_ACTIONS buttons (plus the "overflow" chrome button). Nothing ties
 * the two lists together — PRIMARY_ACTIONS is data, the un-hide list is CSS
 * someone has to remember to update by hand.
 */
function phoneUnhiddenActionIds() {
  const cssPath = resolve(process.cwd(), "src/styles/focus-writer.css");
  const css = readFileSync(cssPath, "utf8");
  const headRe = /\.toolbar-right > \[data-action="save"\][\s\S]*?\{/;
  const match = headRe.exec(css);
  if (!match) {
    throw new Error(
      'phoneUnhiddenActionIds: could not find the phone un-hide selector list in focus-writer.css (expected to start with `.toolbar-right > [data-action="save"]`)'
    );
  }
  return [...match[0].matchAll(/data-action="([a-z0-9-]+)"/g)].map((m) => m[1]);
}

describe("toolbar action inventory", () => {
  it("keeps only Save beside the permanent note navigation on phone", () => {
    expect(PRIMARY_ACTIONS).toEqual(["save"]);
  });

  it("never lists an action in both groups", () => {
    const overflow = OVERFLOW_ACTIONS.map((a) => a.id);
    expect(PRIMARY_ACTIONS.filter((id) => overflow.includes(id))).toEqual([]);
  });

  it("gives every overflow entry a German label", () => {
    for (const action of OVERFLOW_ACTIONS) {
      expect(action.label, `${action.id} has no label`).toBeTruthy();
      expect(action.label).not.toMatch(/^[a-z-]+$/);
    }
  });

  it("uses monochrome local icons and never exposes deletion as an editor tool", () => {
    expect(OVERFLOW_ACTIONS.map((action) => action.id)).not.toContain("delete");
    for (const action of OVERFLOW_ACTIONS) {
      expect(action.iconName, `${action.id} has no local icon`).toBeTruthy();
      expect(action).not.toHaveProperty("icon");
    }
  });

  it("keeps Full Focus out of the phone Werkzeuge sheet (reachable via the header's ... menu instead)", () => {
    expect(OVERFLOW_ACTIONS.map((a) => a.id)).not.toContain("focus-fullscreen");
  });

  it("keeps Markdown export reachable from the phone writing tools", () => {
    expect(OVERFLOW_ACTIONS).toContainEqual({
      id: "export-markdown",
      label: "Als Markdown exportieren",
      iconName: "file-arrow-down",
    });
  });

  it("actually located the toolbar's switch (guards the guard)", () => {
    // If the anchor regex ever silently stops matching handleToolbarAction
    // (renamed, moved, reformatted), extractBracedBlock throws — good, loud.
    // But a MISDIRECTED anchor (matching the wrong, mostly-empty brace pair)
    // would NOT throw; it would just return a small/empty body, and "covers
    // every action" below would then pass vacuously on an empty `handled`
    // array — exactly the bug this file previously had. A minimum case-count
    // sanity check turns that silent pass into a loud failure.
    expect(toolbarHandledActions().length).toBeGreaterThanOrEqual(25);
  });

  it("covers every action the toolbar handler can dispatch", () => {
    const handled = toolbarHandledActions();
    const covered = allActionIds();
    const missing = handled.filter((id) => !covered.includes(id));
    expect(missing, `actions reachable in the toolbar's switch but unreachable from the UI: ${missing.join(", ")}`).toEqual([]);
  });

  it("never lists a chrome or bubble-menu-exclusive action in either group", () => {
    const covered = allActionIds();
    const toolbarHandled = toolbarHandledActions();
    // Bubble-menu ids that ALSO have a real toolbar case (bold, italic, link, …)
    // are fine to appear in PRIMARY/OVERFLOW — they're toolbar-owned too. Only
    // ids the bubble menu handles that the toolbar does NOT (e.g. "lookup",
    // derived here rather than hardcoded) must stay out of the toolbar's UI.
    const bubbleOnly = bubbleMenuHandledActions().filter((id) => !toolbarHandled.includes(id));
    for (const id of [...CHROME_ACTIONS, ...bubbleOnly]) {
      expect(covered, `"${id}" is chrome or bubble-menu-exclusive and must not be in PRIMARY_ACTIONS/OVERFLOW_ACTIONS`).not.toContain(id);
    }
  });

  it("un-hides every PRIMARY_ACTIONS button on phone (focus-writer.css)", () => {
    const unhidden = phoneUnhiddenActionIds();
    const missing = PRIMARY_ACTIONS.filter((id) => !unhidden.includes(id));
    expect(
      missing,
      `PRIMARY_ACTIONS id(s) with no un-hide selector in focus-writer.css, so they'd ship display:none on phone: ${missing.join(", ")}`
    ).toEqual([]);
    expect(unhidden.filter((id) => id !== "overflow")).toEqual(PRIMARY_ACTIONS);
  });
});
