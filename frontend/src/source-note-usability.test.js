import { afterEach, describe, expect, it, vi } from "vitest";
import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import FocusWriterApp from "./main-focus.js";
import { CommandPalette } from "./components/command-palette.js";
import { BrowserSourcePreview } from "./components/browser-source-preview.js";

const editors = [];
afterEach(() => { editors.splice(0).forEach(editor => editor.destroy()); document.body.replaceChildren(); vi.unstubAllGlobals(); });

function searchApp(results) {
  const app = Object.create(FocusWriterApp.prototype);
  app._apiBase = () => "";
  app.loadNote = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ results }) })));
  return app;
}

const source = { kind: "browser_history", title: "12 Sample Ave - Google Maps", url: "https://example.org/source", provider: "brave_history", visited_at: "2026-09-10T12:00:32.123456Z", annotation: "Schöner Platz. Gedanken zur Ruhe." };

describe("source-aware note search", () => {
  it("shows the thought, source and real visit time instead of an RRF percentage", async () => {
    const app = searchApp([{ message_id: "waypoint", content: "👤 Long raw URL", score: 0.016, source }]);
    const commands = await app._searchNotes("Ruhe");
    const palette = new CommandPalette({ commands });
    palette.open();
    const item = palette.list.querySelector(".cmdp-item");
    expect(item.textContent).toContain("Schöner Platz");
    expect(item.textContent).toContain("12 Sample Ave");
    expect(item.textContent).toContain("10.09.2026");
    expect(item.textContent).toContain("Browser-History");
    expect(item.textContent).not.toContain("2%");
    item.click();
    expect(app.loadNote).toHaveBeenCalledWith("waypoint");
  });

  it("shows the matching passage and offers every hit in Timeline and Gespräche", async () => {
    const app = searchApp([
      { message_id: "n1", type: "hybrid_rrf", content: "👤 Anfang der Notiz", excerpt: "…die Quersumme im Text…" },
      { message_id: "sha", type: "media", content: "[image/png] scan.png" },
    ]);
    app._setView = vi.fn();
    const commands = await app._searchNotes("quersumme");
    expect(commands).toHaveLength(3); // an image cannot be opened as a note
    expect(commands[0].subtitle).toContain("…die Quersumme im Text…");
    commands[1].run();
    commands[2].run();
    expect(app._setView.mock.calls).toEqual([["timeline", { q: "quersumme" }], ["conversations", { q: "quersumme" }]]);
  });

  it("distinguishes otherwise identical locations by visit time", async () => {
    const app = searchApp([32, 54].map(second => ({ message_id: `waypoint-${second}`, content: "Same place", source: { ...source, annotation: "", visited_at: `2026-09-10T12:00:${second}Z` } })));
    const commands = await app._searchNotes("Sample");
    expect(commands[0].title).toBe("12 Sample Ave - Google Maps");
    expect(commands[0].subtitle).not.toBe(commands[1].subtitle);
  });

  it("escapes source metadata and annotations when rendering", async () => {
    const app = searchApp([{ message_id: "note", content: "Original", source: { ...source, annotation: "<img src=x onerror=alert(1)>", title: "<script>bad()</script>" } }]);
    const palette = new CommandPalette({ commands: await app._searchNotes("test") });
    palette.open();
    expect(palette.list.querySelector("img,script")).toBeNull();
    expect(palette.list.textContent).toContain("<img");
  });
});

describe("write a thought at the source", () => {
  it("unloads the preview and focuses an annotation in the same document, preserving the original", () => {
    const host = document.createElement("section");
    const editorHost = document.createElement("div");
    document.body.append(host, editorHost);
    const editor = new Editor({ element: editorHost, extensions: [StarterKit], content: "<p>Original source URL and visit timestamp</p>" });
    editors.push(editor);
    const preview = new BrowserSourcePreview(host, editor);
    preview.setSource({ type: "browsing", title: "Source", url: "https://example.org/source" });
    const annotate = [...host.querySelectorAll("button")].find(button => button.textContent === "Gedanken notieren");
    expect(annotate).toBeDefined();
    annotate.click();
    expect(host.querySelector("iframe")).toBeNull();
    editor.commands.insertContent("Ruhe — mein eigener Gedanke");
    expect(editor.state.doc.firstChild.textContent).toBe("Original source URL and visit timestamp");
    expect(editor.state.doc.lastChild.textContent).toBe("Ruhe — mein eigener Gedanke");
    annotate.click();
    const paragraphs = editor.state.doc.childCount;
    annotate.click();
    expect(editor.state.doc.childCount).toBe(paragraphs);
    expect(editor.getText()).toContain("Ruhe — mein eigener Gedanke");
  });
});


describe("deep analysis availability in the UI", () => {
  it("offers no action for a history source and restores it for an ordinary note", async () => {
    const { ContextPanel } = await import("./components/context-panel.js");
    document.body.innerHTML = '<button id="triggerDeepAnalysis">Analyze</button>';
    const panel = Object.create(ContextPanel.prototype);
    const button = document.getElementById("triggerDeepAnalysis");
    panel._updateDeepAnalysisButton({ eligible: false, is_analyzed: false });
    expect(button.hidden || button.style.display === "none").toBe(true);
    panel._updateDeepAnalysisButton({ eligible: true, is_analyzed: false });
    expect(button.hidden).toBe(false);
    expect(button.style.display).toBe("block");
    expect(button.disabled).toBe(false);
  });
});
