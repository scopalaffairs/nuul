import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { PRIMARY_ACTIONS, OVERFLOW_ACTIONS, allActionIds } from "./toolbar-actions.js";

/** Toolbar chrome, not an editing action — must not appear in either group. */
const CHROME_ACTIONS = ["overflow"];

/**
 * Every data-action the editor's TOOLBAR delegation handler can dispatch.
 *
 * focus-writer.js has two independent [data-action] delegation handlers:
 * setupToolbar() (the toolbar row, source of truth for this test) and
 * setupBubbleMenu() (a separate handler for the text-selection bubble menu,
 * around line 562). Scanning the whole file for `case "...":` would also pick
 * up bubble-menu-only actions like "lookup", which has no toolbar button and
 * must not be demanded of the toolbar's overflow sheet. So this scan is
 * bounded to the setupToolbar() method body only.
 */
function actionsHandledBySource() {
  const src = readFileSync(resolve(process.cwd(), "src/components/focus-writer.js"), "utf8");
  const start = src.indexOf("setupToolbar()");
  const end = src.indexOf("setupBubbleMenu()");
  if (start === -1 || end === -1 || end <= start) {
    throw new Error("could not locate setupToolbar()..setupBubbleMenu() bounds in focus-writer.js");
  }
  const body = src.slice(start, end);
  return [...body.matchAll(/case\s+"([a-z0-9-]+)":/g)]
    .map((m) => m[1])
    .filter((id) => !CHROME_ACTIONS.includes(id));
}

describe("toolbar action inventory", () => {
  it("keeps exactly six primary actions", () => {
    expect(PRIMARY_ACTIONS).toHaveLength(6);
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

  it("covers every action the toolbar handler can dispatch", () => {
    const handled = actionsHandledBySource();
    const covered = allActionIds();
    const missing = handled.filter((id) => !covered.includes(id));
    expect(missing, `actions reachable in the toolbar's switch but unreachable from the UI: ${missing.join(", ")}`).toEqual([]);
  });

  it("never lists a chrome or bubble-menu-only action in either group", () => {
    const covered = allActionIds();
    // "overflow" is chrome (the button that opens the sheet itself).
    // "lookup" only exists in the bubble menu's own delegation handler.
    for (const id of [...CHROME_ACTIONS, "lookup"]) {
      expect(covered).not.toContain(id);
    }
  });
});
