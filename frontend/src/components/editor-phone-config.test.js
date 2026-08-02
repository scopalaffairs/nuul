import { describe, it, expect } from "vitest";
import { buildEditorPhoneConfig } from "./editor-phone-config.js";

describe("buildEditorPhoneConfig", () => {
  it("disables the bubble menu and table resize, and docks a format bar on phone", () => {
    expect(buildEditorPhoneConfig(true)).toEqual({
      registerBubbleMenu: false,
      tableResizable: false,
      bubbleMenuElementClass: "format-bar",
      loadMathematics: false,
      loadLowlight: false,
    });
  });

  it("keeps the floating bubble menu and table resize, with no bar class, off-phone", () => {
    expect(buildEditorPhoneConfig(false)).toEqual({
      registerBubbleMenu: true,
      tableResizable: true,
      bubbleMenuElementClass: null,
      loadMathematics: true,
      loadLowlight: true,
    });
  });

  /**
   * The two assertions above use toEqual on the whole object, so this is
   * already covered — but katex is the one decision here with a 259 kB
   * consequence, and a future edit flipping it to `true` unconditionally is
   * the regression worth naming in its own failure message.
   */
  it("never loads katex on phone", () => {
    expect(buildEditorPhoneConfig(true).loadMathematics).toBe(false);
  });

  /** Same reasoning as the katex assertion above: 67 kB of grammars plus an
   *  extension bundle that inlines the highlight.js engine, decided once here. */
  it("never loads lowlight on phone", () => {
    expect(buildEditorPhoneConfig(true).loadLowlight).toBe(false);
  });
});
