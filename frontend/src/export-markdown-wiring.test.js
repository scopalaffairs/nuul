import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./utils/export-markdown.js", () => ({
  deriveExportFilename: vi.fn(() => "Einkaufsliste.md"),
  downloadMarkdownFile: vi.fn(),
}));

import FocusWriterApp from "./main-focus.js";
import toast from "./utils/toast.js";
import { deriveExportFilename, downloadMarkdownFile } from "./utils/export-markdown.js";

let app;

beforeEach(() => {
  vi.clearAllMocks();
  app = Object.create(FocusWriterApp.prototype);
  app._noteDates = null;
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("_exportMarkdown", () => {
  it("downloads the derived filename with the editor's content when there is content", async () => {
    app.editor = { getContent: vi.fn(() => "Einkaufsliste\n\nMilch, Brot") };
    app._noteDates = { createdAt: "2026-03-05T12:00:00Z" };

    await app._exportMarkdown();

    expect(deriveExportFilename).toHaveBeenCalledWith(
      "Einkaufsliste\n\nMilch, Brot",
      new Date("2026-03-05T12:00:00Z")
    );
    expect(downloadMarkdownFile).toHaveBeenCalledWith("Einkaufsliste.md", "Einkaufsliste\n\nMilch, Brot");
  });

  it("uses the current date as the fallback when no note is open yet", async () => {
    app.editor = { getContent: vi.fn(() => "Einkaufsliste") };

    await app._exportMarkdown();

    const [, fallbackDate] = deriveExportFilename.mock.calls[0];
    expect(fallbackDate).toBeInstanceOf(Date);
  });

  it("shows a toast and does not download when the editor is empty", async () => {
    app.editor = { getContent: vi.fn(() => "") };
    vi.spyOn(toast, "warning").mockImplementation(() => {});

    await app._exportMarkdown();

    expect(downloadMarkdownFile).not.toHaveBeenCalled();
    expect(toast.warning).toHaveBeenCalledWith("Nichts zu exportieren.");
  });

  it("shows a toast and does not download when the editor holds only whitespace", async () => {
    app.editor = { getContent: vi.fn(() => "   \n\t  ") };
    vi.spyOn(toast, "warning").mockImplementation(() => {});

    await app._exportMarkdown();

    expect(downloadMarkdownFile).not.toHaveBeenCalled();
    expect(toast.warning).toHaveBeenCalledWith("Nichts zu exportieren.");
  });

  it("shows a toast instead of failing silently when the derive/download step throws", async () => {
    app.editor = { getContent: vi.fn(() => "Einkaufsliste") };
    deriveExportFilename.mockImplementationOnce(() => {
      throw new Error("boom");
    });
    vi.spyOn(toast, "error").mockImplementation(() => {});
    vi.spyOn(console, "error").mockImplementation(() => {});

    await app._exportMarkdown();

    expect(downloadMarkdownFile).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalledWith("Export fehlgeschlagen: boom");
  });
});
