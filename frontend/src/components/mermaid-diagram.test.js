import { describe, it, expect, vi, beforeEach } from "vitest";

// jsdom has no layout, so mermaid cannot draw here; what is tested is our wiring around it.
const mermaid = vi.hoisted(() => ({
  initialize: vi.fn(),
  parse: vi.fn(async (src) => {
    if (src.includes("broken") || src.includes("\\") || src.includes("&gt;")) throw new Error("Parse error on line 1");
  }),
  render: vi.fn(async () => ({ svg: "<svg></svg>" })),
}));
vi.mock("mermaid", () => ({ default: mermaid }));

import { renderMermaidBlocks } from "./mermaid-diagram.js";

const block = (lang, text) => `<pre><code class="language-${lang}">${text}</code></pre>`;
const dom = (html) => Object.assign(document.createElement("div"), { innerHTML: html });

describe("renderMermaidBlocks", () => {
  beforeEach(() => vi.clearAllMocks());

  it("swaps a mermaid block for its diagram and leaves other code alone", async () => {
    const root = dom(block("mermaid", "graph TD; A--&gt;B") + block("js", "x"));
    await renderMermaidBlocks(root);
    expect(root.querySelector(".mermaid-diagram svg")).not.toBeNull();
    expect(mermaid.render).toHaveBeenCalledWith(expect.any(String), "graph TD; A-->B");
    expect(root.querySelectorAll("pre")).toHaveLength(1);
  });

  it("keeps a block that does not parse as readable code", async () => {
    const root = dom(block("mermaid", "broken"));
    await renderMermaidBlocks(root);
    expect(root.querySelector("pre code")?.textContent).toBe("broken");
    expect(root.querySelector(".mermaid-diagram")).toBeNull();
    expect(mermaid.render).not.toHaveBeenCalled();
  });

  it("does not draw a block twice, nor retry a broken one", async () => {
    const root = dom(block("mermaid", "graph TD; A--&gt;B") + block("mermaid", "broken"));
    await Promise.all([renderMermaidBlocks(root), renderMermaidBlocks(root)]);
    await renderMermaidBlocks(root);
    expect(mermaid.render).toHaveBeenCalledTimes(1);
    expect(mermaid.parse).toHaveBeenCalledTimes(2);
  });

  it("draws a block mangled by a markdown/HTML round trip, from the cleaned text", async () => {
    // Escaped line ends and brackets, an HTML-escaped arrow, an autolinked file name.
    const mangled = String.raw`graph TD\
A --&gt; B\\\["media\\\_\[service.py\](http://service.py)"\\\]`;
    const root = dom(block("mermaid", mangled.replace(/&/g, "&amp;").replace(/"/g, "&quot;")));
    await renderMermaidBlocks(root);
    expect(mermaid.render).toHaveBeenCalledWith(expect.any(String), 'graph TD\nA --> B["media_service.py"]');
    expect(root.querySelector(".mermaid-diagram svg")).not.toBeNull();
  });
});
