import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Regression guard for "class toggled from JS has no matching CSS rule" bugs
 * (e.g. AppShell/main-focus.js flipping `.header-btn.active` or `.save-status.saving`
 * with nothing in shell.css to render it, or sheet.js emitting `.sheet-item-label`
 * with no layout rule). shell.css is where all of these live now that the inline
 * <style> block in index.html is gone — a silently-dropped rule here is invisible
 * until a human looks at the rendered page, which this test replaces.
 *
 * This is a targeted list, not an exhaustive JS-to-CSS class scan: it covers every
 * class app-shell.js and sheet.js are known to toggle/emit on shell-owned elements,
 * plus confirm.js's sheet-message and main-focus.js's remaining header-btn state.
 */
const css = readFileSync(resolve(process.cwd(), "src/styles/shell.css"), "utf8");
const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");

const REQUIRED_SELECTORS = [
  // main-focus.js / AppShell: #toggleRail's active state (context-panel.js:1424
  // does classList.toggle("active", ...) on the #toggleRail .header-btn).
  { label: ".header-btn.active", re: /\.header-btn\.active\b/ },
  { label: ".header-btn:disabled", re: /\.header-btn:disabled\b/ },

  // main-focus.js _setSave() / AppShell.setSaveState(): save-status state classes.
  { label: ".save-status.saving", re: /\.save-status\.saving\b/ },
  { label: ".save-status.dirty", re: /\.save-status\.dirty\b/ },

  // AppShell.setView() / main-focus.js _setView(): active-tab class on the segmented control.
  { label: ".view-seg button.seg-on", re: /\.view-seg\s+button\.seg-on\b/ },

  // AppShell._updateNavVisibility() (app-shell.js:169): hides the bottom nav
  // while the software keyboard is open or the editor is focused, so the
  // docked format bar isn't covered by it. Without a rule here the nav never
  // actually hides — it stays under the format bar, the exact bug this class
  // was added to fix.
  { label: ".bottom-nav.nav-hidden", re: /\.bottom-nav\.nav-hidden\b/ },

  // sheet.js: every class it creates or toggles (openSheet/closeAllSheets).
  { label: ".sheet-backdrop", re: /\.sheet-backdrop\b/ },
  { label: ".sheet (bare)", re: /\.sheet(?![-\w])/ },
  { label: ".sheet.sheet-on", re: /\.sheet\.sheet-on\b/ },
  { label: ".sheet-head", re: /\.sheet-head\b/ },
  { label: ".sheet-grip", re: /\.sheet-grip\b/ },
  { label: ".sheet-title", re: /\.sheet-title\b/ },
  { label: ".sheet-body", re: /\.sheet-body\b/ },
  { label: ".sheet-item", re: /\.sheet-item\b/ },
  { label: ".sheet-item.danger", re: /\.sheet-item\.danger\b/ },
  { label: ".sheet-item:disabled", re: /\.sheet-item:disabled\b/ },
  { label: ".sheet-item-icon", re: /\.sheet-item-icon\b/ },
  { label: ".sheet-item-label", re: /\.sheet-item-label\b/ },
  { label: "body.sheet-open", re: /\.sheet-open\b/ },

  // confirm.js: the message paragraph appended into the sheet body.
  { label: ".sheet-message", re: /\.sheet-message\b/ },
];

describe("shell.css has a rule for every class JS toggles on shell-owned elements", () => {
  for (const { label, re } of REQUIRED_SELECTORS) {
    it(`styles ${label}`, () => {
      expect(re.test(withoutComments), `expected shell.css to contain a rule matching ${re} for ${label}`).toBe(true);
    });
  }
});
