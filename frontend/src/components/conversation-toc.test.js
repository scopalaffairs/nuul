import { describe, it, expect } from "vitest";
import { previewText, formatTocTimestamp } from "./conversation-toc.js";

describe("previewText", () => {
  it("returns short content unchanged", () => {
    expect(previewText("Hallo Welt")).toBe("Hallo Welt");
  });

  it("truncates long content with an ellipsis", () => {
    const long = "a".repeat(100);
    const result = previewText(long, 70);
    expect(result).toBe(`${"a".repeat(70)}…`);
    expect(result.length).toBe(71);
  });

  it("strips markdown heading markers", () => {
    expect(previewText("### Wichtiger Titel")).toBe("Wichtiger Titel");
  });

  it("strips bold and italic markers", () => {
    expect(previewText("**fett** und *kursiv*")).toBe("fett und kursiv");
  });

  it("collapses newlines and repeated whitespace into single spaces", () => {
    expect(previewText("Zeile eins\n\nZeile   zwei")).toBe(
      "Zeile eins Zeile zwei"
    );
  });

  it("returns empty string for falsy input", () => {
    expect(previewText(null)).toBe("");
    expect(previewText("")).toBe("");
  });
});

describe("formatTocTimestamp", () => {
  it("formats a timestamp as DD.MM. HH:MM (zero-padded, no comma)", () => {
    const iso = "2025-08-22T23:35:24Z";
    const date = new Date(iso);
    const pad = (n) => String(n).padStart(2, "0");
    const expected = `${pad(date.getDate())}.${pad(date.getMonth() + 1)}. ${pad(date.getHours())}:${pad(date.getMinutes())}`;

    const result = formatTocTimestamp(iso);
    expect(result).toBe(expected);
    expect(result).toMatch(/^\d{2}\.\d{2}\. \d{2}:\d{2}$/);
  });

  it("returns empty string for falsy input", () => {
    expect(formatTocTimestamp(null)).toBe("");
    expect(formatTocTimestamp(undefined)).toBe("");
  });

  it("returns empty string for an invalid date string", () => {
    expect(formatTocTimestamp("not-a-date")).toBe("");
  });
});
