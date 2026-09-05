import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { deriveExportFilename, downloadMarkdownFile } from "./export-markdown.js";

describe("deriveExportFilename", () => {
  const fallbackDate = new Date("2026-03-05T12:00:00Z");

  it("uses a short title-like first line as the filename", () => {
    expect(deriveExportFilename("Einkaufsliste\n\nMilch, Brot, Eier", fallbackDate))
      .toBe("Einkaufsliste.md");
  });

  it("strips a Markdown heading marker from the first line", () => {
    expect(deriveExportFilename("# Projektidee\n\nEin paar Notizen.", fallbackDate))
      .toBe("Projektidee.md");
  });

  it("falls back to the date for a long flowing-prose first line", () => {
    const longLine = "Das war heute wirklich ein ziemlich langer und ereignisreicher Tag für mich";
    expect(longLine.length).toBeGreaterThan(60);
    expect(deriveExportFilename(longLine, fallbackDate)).toBe("2026-03-05.md");
  });

  it("treats a first line of exactly 60 characters as a title, pinning the <= boundary", () => {
    const exactlySixty = "A".repeat(60);
    expect(exactlySixty.length).toBe(60);
    expect(deriveExportFilename(exactlySixty, fallbackDate)).toBe(`${exactlySixty}.md`);
  });

  it("falls back to the date when the first line ends in sentence punctuation, even if short", () => {
    expect(deriveExportFilename("Das war ein guter Tag.", fallbackDate))
      .toBe("2026-03-05.md");
  });

  it("falls back to the date for empty content", () => {
    expect(deriveExportFilename("", fallbackDate)).toBe("2026-03-05.md");
  });

  it("falls back to the date for whitespace-only content", () => {
    expect(deriveExportFilename("   \n\t\n   ", fallbackDate)).toBe("2026-03-05.md");
  });

  it("sanitizes illegal filesystem characters out of a title line", () => {
    const result = deriveExportFilename("Notiz: Reise/Plan <Entwurf>", fallbackDate);
    expect(result.endsWith(".md")).toBe(true);
    expect(result).not.toMatch(/[/\\:*?"<>|]/);
  });

  it("evaluates the real first non-empty line, not a blank leading line", () => {
    expect(deriveExportFilename("\n   \nEinkaufsliste\n\nMilch, Brot", fallbackDate))
      .toBe("Einkaufsliste.md");
  });

  it("falls back to the date if sanitizing a title leaves nothing usable", () => {
    expect(deriveExportFilename("///:::***", fallbackDate)).toBe("2026-03-05.md");
  });

  it("collapses repeated whitespace and replaces spaces with hyphens", () => {
    expect(deriveExportFilename("Meine   Notiz  Idee", fallbackDate))
      .toBe("Meine-Notiz-Idee.md");
  });
});

describe("downloadMarkdownFile", () => {
  let createObjectURL;
  let revokeObjectURL;

  beforeEach(() => {
    createObjectURL = vi.fn(() => "blob:mock-url");
    revokeObjectURL = vi.fn();
    globalThis.URL.createObjectURL = createObjectURL;
    globalThis.URL.revokeObjectURL = revokeObjectURL;
  });

  afterEach(() => {
    delete globalThis.URL.createObjectURL;
    delete globalThis.URL.revokeObjectURL;
    vi.restoreAllMocks();
  });

  it("creates and clicks a transient anchor with the right download name", () => {
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const appendSpy = vi.spyOn(document.body, "appendChild");

    downloadMarkdownFile("Einkaufsliste.md", "# Einkaufsliste\n\nMilch");

    expect(createObjectURL).toHaveBeenCalledOnce();
    const [blobArg] = createObjectURL.mock.calls[0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect(blobArg.type).toBe("text/markdown;charset=utf-8");

    expect(appendSpy).toHaveBeenCalledOnce();
    const anchor = appendSpy.mock.calls[0][0];
    expect(anchor.tagName).toBe("A");
    expect(anchor.getAttribute("download")).toBe("Einkaufsliste.md");
    expect(anchor.href).toBe("blob:mock-url");
    expect(clickSpy).toHaveBeenCalledOnce();
    expect(document.body.contains(anchor)).toBe(false);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });
});
