import { describe, it, expect } from "vitest";
import { WORKSPACES, PANELS, workspaceById } from "./registry.js";

/**
 * The registry is DATA. A descriptor that starts describing behaviour — a
 * dependsOn list, an alsoRail flag, a capability bitmask — forces the shell to
 * learn what that field means, which is exactly the coupling the workspace
 * shell exists to remove. This test pins the allowed field set.
 */

const ALLOWED_FIELDS = new Set(["id", "label", "icon", "load"]);

describe("the workspace registry", () => {
  it("lists editor, graph, timeline and canvas", () => {
    expect(WORKSPACES.map((w) => w.id)).toEqual(["editor", "graph", "timeline", "canvas"]);
  });

  it("lists Kontext as a panel, not a workspace", () => {
    expect(PANELS.map((p) => p.id)).toEqual(["context"]);
    expect(WORKSPACES.map((w) => w.id)).not.toContain("context");
  });

  it("gives every entry an id, a German label and an icon", () => {
    for (const entry of [...WORKSPACES, ...PANELS]) {
      expect(entry.id, "missing id").toBeTruthy();
      expect(entry.label, `${entry.id} has no label`).toBeTruthy();
      expect(entry.icon, `${entry.id} has no icon`).toBeTruthy();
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
    for (const id of ["graph", "timeline", "canvas"]) {
      expect(typeof workspaceById(id).load, `${id} must be lazy`).toBe("function");
    }
  });

  it("looks entries up by id", () => {
    expect(workspaceById("graph").label).toBe("Graph");
    expect(workspaceById("context"), "panels are not workspaces").toBeUndefined();
    expect(workspaceById("nope")).toBeUndefined();
  });
});
