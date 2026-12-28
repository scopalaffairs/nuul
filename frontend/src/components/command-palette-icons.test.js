import { describe, it, expect, afterEach } from "vitest";
import { CommandPalette } from "./command-palette.js";

afterEach(() => {
  document.querySelectorAll(".cmdp-scrim").forEach((node) => node.remove());
});

describe("CommandPalette icons", () => {
  it("renders command icons from the local monochrome sprite", () => {
    const palette = new CommandPalette({
      commands: [{ title: "Speichern", iconName: "floppy-disk", run() {} }],
    });
    palette.open();
    expect(palette.list.querySelector(".icon-floppy-disk")).toBeTruthy();
    expect(palette.scrim.textContent).not.toMatch(/[🔎💾🧩🔄💬🕐]/u);
  });
});
