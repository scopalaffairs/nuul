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
  it("formats an ISO timestamp as DD.MM. HH:MM (locale-rendered, timezone-independent)", () => {
    const iso = "2025-08-22T23:35:24Z";
    const expected = new Date(iso).toLocaleString("de-DE", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
    expect(formatTocTimestamp(iso)).toBe(expected);
  });

  it("returns empty string for falsy input", () => {
    expect(formatTocTimestamp(null)).toBe("");
    expect(formatTocTimestamp(undefined)).toBe("");
  });

  it("returns empty string for an invalid date string", () => {
    expect(formatTocTimestamp("not-a-date")).toBe("");
  });
});
