import { describe, it, expect } from "vitest";
import { deriveTitle, shortLabel, formatCardDate } from "./node-hover-card.js";

describe("deriveTitle", () => {
  it("prefers the first markdown heading", () => {
    expect(deriveTitle("Intro text\n## Alacritty Setup\nmehr text")).toBe("Alacritty Setup");
  });

  it("falls back to the first non-empty line", () => {
    expect(deriveTitle("\n\n  Erste Zeile der Notiz\nzweite Zeile")).toBe("Erste Zeile der Notiz");
  });

  it("strips html tags and markdown noise", () => {
    expect(deriveTitle("<p><strong>Fette</strong> Notiz</p>")).toBe("Fette Notiz");
    expect(deriveTitle("# *Kursiv* und `code`")).toBe("Kursiv und code");
  });

  it("truncates long titles with ellipsis", () => {
    const t = deriveTitle("a".repeat(200), 20);
    expect(t.length).toBeLessThanOrEqual(20);
    expect(t.endsWith("…")).toBe(true);
  });

  it("returns fallback for empty content", () => {
    expect(deriveTitle("")).toBe("Notiz");
    expect(deriveTitle(null)).toBe("Notiz");
    expect(deriveTitle("<img src='x'>")).toBe("Notiz");
  });
});

describe("shortLabel", () => {
  it("is a tight version of deriveTitle", () => {
    expect(shortLabel("## Eine ziemlich lange Überschrift hier", 15).length).toBeLessThanOrEqual(15);
  });
});

describe("formatCardDate", () => {
  it("formats ISO dates in de-DE", () => {
    const out = formatCardDate("2026-06-12T10:00:00Z");
    expect(out).toContain("2026");
    expect(out.toLowerCase()).toContain("jun");
  });

  it("returns empty string for invalid input", () => {
    expect(formatCardDate(null)).toBe("");
    expect(formatCardDate("kein datum")).toBe("");
  });
});
