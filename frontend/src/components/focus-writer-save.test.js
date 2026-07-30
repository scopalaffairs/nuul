import { describe, it, expect } from "vitest";
import { hasSavableContent } from "../utils/has-savable-content.js";

function fakeEditor({ text = "", json = { type: "doc", content: [] } }) {
  return {
    getText: () => text,
    getJSON: () => json,
  };
}

describe("hasSavableContent", () => {
  it("is false for a truly empty document", () => {
    const editor = fakeEditor({ text: "", json: { type: "doc", content: [] } });
    expect(hasSavableContent(editor)).toBe(false);
  });

  it("is false for whitespace-only text", () => {
    const editor = fakeEditor({ text: "   \n  ", json: { type: "doc", content: [] } });
    expect(hasSavableContent(editor)).toBe(false);
  });

  it("is true when plain text is present", () => {
    const editor = fakeEditor({
      text: "Hello",
      json: { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "Hello" }] }] },
    });
    expect(hasSavableContent(editor)).toBe(true);
  });

  it("is true for an image-only document with no text (the reported bug)", () => {
    const editor = fakeEditor({
      text: "",
      json: {
        type: "doc",
        content: [{ type: "image", attrs: { src: "http://example/api/media/render/abc" } }],
      },
    });
    expect(hasSavableContent(editor)).toBe(true);
  });

  it("is true for a video/pdf/audio-only document", () => {
    for (const type of ["video", "pdf", "audio"]) {
      const editor = fakeEditor({
        text: "",
        json: { type: "doc", content: [{ type, attrs: { src: "http://example/x" } }] },
      });
      expect(hasSavableContent(editor)).toBe(true);
    }
  });

  it("is true when media is nested inside other block nodes", () => {
    const editor = fakeEditor({
      text: "",
      json: {
        type: "doc",
        content: [
          {
            type: "blockquote",
            content: [{ type: "image", attrs: { src: "http://example/x" } }],
          },
        ],
      },
    });
    expect(hasSavableContent(editor)).toBe(true);
  });
});
