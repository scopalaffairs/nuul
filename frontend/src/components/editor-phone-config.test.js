import { describe, it, expect } from "vitest";
import { buildEditorPhoneConfig } from "./editor-phone-config.js";

describe("buildEditorPhoneConfig", () => {
  it("disables the bubble menu and table resize, and docks a format bar on phone", () => {
    expect(buildEditorPhoneConfig(true)).toEqual({
      registerBubbleMenu: false,
      tableResizable: false,
      bubbleMenuElementClass: "format-bar",
    });
  });

  it("keeps the floating bubble menu and table resize, with no bar class, off-phone", () => {
    expect(buildEditorPhoneConfig(false)).toEqual({
      registerBubbleMenu: true,
      tableResizable: true,
      bubbleMenuElementClass: null,
    });
  });
});
