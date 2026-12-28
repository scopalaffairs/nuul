import { describe, it, expect } from "vitest";
import { detectLocale, translate } from "./i18n.js";

describe("detectLocale", () => {
  it("picks English for any en-* browser language", () => {
    expect(detectLocale({ language: "en-US" })).toBe("en");
    expect(detectLocale({ language: "en-GB" })).toBe("en");
  });

  it("defaults to German for German and anything else", () => {
    expect(detectLocale({ language: "de-DE" })).toBe("de");
    expect(detectLocale({ language: "fr-FR" })).toBe("de");
    expect(detectLocale({ language: "" })).toBe("de");
  });
});

describe("translate", () => {
  const dict = {
    "x.greeting": { de: "Hallo {name}", en: "Hello {name}" },
    "x.deOnly": { de: "Nur Deutsch" },
  };

  it("picks the requested locale and interpolates placeholders", () => {
    expect(translate(dict, "x.greeting", "en", { name: "Ada" })).toBe("Hello Ada");
    expect(translate(dict, "x.greeting", "de", { name: "Ada" })).toBe("Hallo Ada");
  });

  it("falls back to German when a locale is missing", () => {
    expect(translate(dict, "x.deOnly", "en")).toBe("Nur Deutsch");
  });

  it("returns the key itself for an unknown key", () => {
    expect(translate(dict, "x.unknown", "en")).toBe("x.unknown");
  });
});
