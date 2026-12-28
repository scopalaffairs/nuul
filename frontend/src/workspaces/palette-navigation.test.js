import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { WORKSPACES, PANELS } from "./registry.js";

/**
 * The Command Palette is meant to become the primary way to move around, with
 * tabs as convenient secondary navigation. That only holds if a new workspace
 * appears in the palette without anyone remembering to add it — which means
 * the commands are generated from the registry, not hand-listed.
 *
 * The hand-listed version rotted exactly as predicted: its Graph entry pointed
 * at window.knowledgeGraphExplorer for months after f634c7a deleted it.
 */

const src = readFileSync(resolve(process.cwd(), "src/main-focus.js"), "utf8");

describe("palette navigation", () => {
  it("generates a command per workspace instead of listing them", () => {
    expect(
      src,
      "_buildCommands must map over WORKSPACES — a hand-written entry per workspace " +
        "is what left a command pointing at deleted code"
    ).toMatch(/WORKSPACES\.map\(/);
  });

  it("passes registry icons as sprite names", () => {
    // The palette prints `icon` as text and renders `iconName` as a sprite.
    expect(src).toMatch(/iconName: w\.icon/);
    expect(src).toMatch(/iconName: p\.icon/);
  });

  it("generates a command per panel", () => {
    expect(src).toMatch(/PANELS\.map\(/);
  });

  it("references no deleted global", () => {
    expect(
      src,
      "knowledgeGraphExplorer was deleted in f634c7a; the command that calls it has " +
        "been falling through to a toast ever since"
    ).not.toMatch(/knowledgeGraphExplorer/);
  });

  it("covers every registry entry once the generators run", () => {
    // The generated titles are the registry labels, so the registry is the
    // whole inventory. This asserts the inventory is what we think it is,
    // which is what makes the two .map assertions above meaningful.
    expect(WORKSPACES.map((w) => w.label)).toEqual(["Schreiben", "Graph", "Timeline", "Canvas", "Gespräche"]);
    expect(PANELS.map((p) => p.label)).toEqual(["Sidebar"]);
  });

  it("keeps the hand-written action commands", () => {
    for (const key of ["misc.newNote", "misc.saveNote"]) {
      expect(src, `the "${key}" action command went missing`).toContain(`t('${key}')`);
    }
  });
});
