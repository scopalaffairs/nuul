import { describe, it, expect } from "vitest";
import { deviceClassFor, keyboardHeightFor, BREAKPOINTS } from "./viewport.js";

describe("deviceClassFor", () => {
  it("classifies phone widths", () => {
    expect(deviceClassFor(320)).toBe("phone");
    expect(deviceClassFor(390)).toBe("phone");
    expect(deviceClassFor(639)).toBe("phone");
  });

  it("classifies tablet widths", () => {
    expect(deviceClassFor(640)).toBe("tablet");
    expect(deviceClassFor(768)).toBe("tablet");
    expect(deviceClassFor(1023)).toBe("tablet");
  });

  it("classifies desktop widths", () => {
    expect(deviceClassFor(1024)).toBe("desktop");
    expect(deviceClassFor(1440)).toBe("desktop");
  });

  it("exposes the breakpoints the CSS also uses", () => {
    expect(BREAKPOINTS).toEqual({ tablet: 640, desktop: 1024 });
  });
});

describe("keyboardHeightFor", () => {
  it("is zero when the visual viewport fills the window", () => {
    expect(keyboardHeightFor(844, 844, 0)).toBe(0);
  });

  it("is the occluded height when a keyboard is up", () => {
    expect(keyboardHeightFor(844, 500, 0)).toBe(344);
  });

  it("accounts for a scrolled visual viewport", () => {
    expect(keyboardHeightFor(844, 500, 44)).toBe(300);
  });

  it("never returns a negative height", () => {
    expect(keyboardHeightFor(844, 900, 0)).toBe(0);
  });

  it("ignores jitter below the noise floor", () => {
    // Browser chrome shifts of a few px must not read as a keyboard.
    expect(keyboardHeightFor(844, 830, 0)).toBe(0);
  });
});
