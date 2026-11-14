import { describe, it, expect } from "vitest";
import { WORKSPACES, PANELS, workspaceById } from "./registry.js";
import { ICONS } from "../assets/icons.js";

/**
 * The registry is DATA. A descriptor that starts describing behaviour — a
 * dependsOn list, an alsoRail flag, a capability bitmask — forces the shell to
 * learn what that field means, which is exactly the coupling the workspace
 * shell exists to remove. This test pins the allowed field set.
 */

const ALLOWED_FIELDS = new Set(["id", "label", "icon", "load"]);

describe("the workspace registry", () => {
  it("lists editor, graph, timeline, canvas and conversations", () => {
    expect(WORKSPACES.map((w) => w.id)).toEqual(["editor", "graph", "timeline", "canvas", "conversations"]);
  });

  it("lists the Sidebar as a panel, not a workspace", () => {
    expect(PANELS.map((p) => p.id)).toEqual(["context"]);
    expect(WORKSPACES.map((w) => w.id)).not.toContain("context");
  });

  it("uses the Sidebar wording and hamburger symbol", () => {
    expect(PANELS[0]).toMatchObject({ label: "Sidebar", icon: "bars" });
  });

  it("holds exactly one panel, because the shell is single-panel", () => {
    // PANELS is a list so the nav and palette can render it with the same
    // loop as WORKSPACES — not because panels are pluggable. The shell derives
    // the badge from PANELS[0], and `data-panel-open` is one boolean for the
    // whole container. A second entry renders a second button that opens
    // Kontext, and gets no badge.
    //
    // If you are adding a real second panel: make `data-panel-open` carry
    // which panel, decide whether two may be open at once, then change this
    // test. Do not just delete it.
    expect(
      PANELS.length,
      "adding a panel is a design change, not an array push — see registry.js"
    ).toBe(1);
  });

  it("gives every entry an id, a German label and an icon", () => {
    for (const entry of [...WORKSPACES, ...PANELS]) {
      expect(entry.id, "missing id").toBeTruthy();
      expect(entry.label, `${entry.id} has no label`).toBeTruthy();
      expect(entry.icon, `${entry.id} has no icon`).toBeTruthy();
    }
  });

  it("names a sprite icon, not a glyph", () => {
    // The shell renders `icon(entry.icon)`, which is "" for an unknown name, so a
    // typo or a pasted glyph would leave a tab without a symbol and nothing would say so.
    for (const entry of [...WORKSPACES, ...PANELS]) {
      expect(ICONS[entry.icon], `${entry.id}: "${entry.icon}" is not in the icon sprite, see frontend/CLAUDE.md > Icons`).toBeTruthy();
    }
  });

  it("uses unique ids across workspaces and panels", () => {
    const ids = [...WORKSPACES, ...PANELS].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("carries no field beyond id, label, icon and load", () => {
    for (const w of WORKSPACES) {
      for (const key of Object.keys(w)) {
        expect(
          ALLOWED_FIELDS.has(key),
          `"${key}" on workspace "${w.id}" makes the descriptor describe behaviour ` +
            `rather than identity. Put it in the workspace class instead.`
        ).toBe(true);
      }
    }
  });

  it("gives every lazy workspace a load() and the boot one none", () => {
    expect(workspaceById("editor").load).toBeUndefined();
    for (const id of ["graph", "timeline", "canvas", "conversations"]) {
      expect(typeof workspaceById(id).load, `${id} must be lazy`).toBe("function");
    }
  });

  it("looks entries up by id", () => {
    expect(workspaceById("graph").label).toBe("Graph");
    expect(workspaceById("context"), "panels are not workspaces").toBeUndefined();
    expect(workspaceById("nope")).toBeUndefined();
  });
});
