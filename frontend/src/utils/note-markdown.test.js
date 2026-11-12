import { describe, expect, it } from "vitest";
import { noteMarkdownToHtml } from "./note-markdown.js";

describe("noteMarkdownToHtml", () => {
  it("renders a lone indented heading line as text, not code", () => {
    const html = noteMarkdownToHtml(
      "Here's a detailed discussion of HHC:\n\n        1. Chemical Structure and Properties\n\n* **Chemical Formula**: C21H32O2\n"
    );
    expect(html).not.toContain("<pre>");
    expect(html).toContain("Chemical Structure and Properties");
  });

  it("renders a lone indented line inside a list item as text", () => {
    const html = noteMarkdownToHtml("* item\n\n        deeper text\n");
    expect(html).not.toContain("<pre>");
    expect(html).toContain("deeper text");
  });

  it("keeps a multi-line indented block as code", () => {
    const html = noteMarkdownToHtml("intro\n\n    a = 1\n    b = 2\n");
    expect(html).toContain("<pre><code>");
  });

  it("keeps a fenced block with its language", () => {
    const html = noteMarkdownToHtml("```js\nlet a = 1;\n```\n");
    expect(html).toContain('<pre><code class="language-js">');
  });

  it("treats indented single lines separated by blank lines as text", () => {
    const html = noteMarkdownToHtml("Intro.\n\n        1. Metabolism with Alcohol\n\n            1. Metabolism of THC and CBD\n\nWhen THC is consumed.");
    expect(html).not.toContain("<pre>");
    expect(html).toContain("Metabolism with Alcohol");
    expect(html).toContain("Metabolism of THC and CBD");
  });
});
