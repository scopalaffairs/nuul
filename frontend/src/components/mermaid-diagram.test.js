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

import { renderMermaidBlocks, showDiagram } from "./mermaid-diagram.js";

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

describe("showDiagram zoom", () => {
  // jsdom has no layout: give the diagram a natural width of 1000 and a column of 400.
  const mount = (shown = 400) => {
    const box = document.createElement("div");
    box.className = "mermaid-diagram";
    showDiagram(box, '<svg viewBox="0 0 1000 500" width="100%" style="max-width: 1000px"></svg>');
    const [bar, view] = box.children;
    const svg = view.querySelector("svg");
    Object.defineProperty(view, "clientWidth", { value: 400 });
    svg.getBoundingClientRect = () => ({ width: shown });
    const [out, grow, toggle] = bar.children;
    return { box, view, svg, out, grow, toggle };
  };

  it("zooms in from the fitted size and back out to fit", () => {
    const { box, svg, out, grow, toggle } = mount(400);
    grow.click();
    expect(svg.style.width).toBe("500px"); // 0.4 * 1.25 of the natural 1000
    expect(box.classList.contains("is-zoomed")).toBe(true);
    expect(toggle.textContent).toBe("Einpassen");
    svg.getBoundingClientRect = () => ({ width: 500 });
    out.click(); // 0.4 again: that is the fitted size, so it goes back to fit
    expect(svg.style.width).toBe("");
    expect(svg.style.maxWidth).toBe("1000px");
    expect(box.classList.contains("is-zoomed")).toBe(false);
  });

  it("jumps to 100 % and back with the one button", () => {
    const { svg, toggle } = mount(400);
    expect(toggle.textContent).toBe("100 %");
    toggle.click();
    expect(svg.style.width).toBe("1000px");
    expect(svg.style.maxWidth).toBe("none");
    toggle.click();
    expect(svg.style.width).toBe("");
  });

  it("never zooms out below the fitted size and stops at 4x", () => {
    const { svg, out, grow } = mount(400);
    out.click();
    expect(svg.style.width).toBe("");
    svg.getBoundingClientRect = () => ({ width: 3900 });
    grow.click();
    expect(svg.style.width).toBe("4000px");
  });

  it("shows the buttons only while the diagram is shrunk or zoomed", () => {
    const { box, toggle } = mount(400);
    expect(box.classList.contains("is-shrunk")).toBe(true); // column 400 < natural 1000
    toggle.click();
    expect(box.classList.contains("is-shrunk")).toBe(true); // zoomed
  });

  it("adds no controls to something that is not a sized svg", () => {
    const box = document.createElement("div");
    showDiagram(box, "<svg></svg>");
    expect(box.querySelector(".mermaid-zoom")).toBeNull();
  });

  // jsdom has no Touch; the handler only reads touches[i].clientX / clientY.
  const touch = (view, type, points) => {
    const e = new Event(type, { bubbles: true, cancelable: true });
    e.touches = points.map(([clientX, clientY]) => ({ clientX, clientY }));
    view.dispatchEvent(e);
    return e;
  };

  it("pinches: fingers apart zoom in, together back to fit, and the page is not zoomed", () => {
    const { view, svg } = mount(400);
    expect(touch(view, "touchstart", [[100, 50], [200, 50]]).defaultPrevented).toBe(true);
    touch(view, "touchmove", [[50, 50], [250, 50]]); // the gap doubles, 0.4 -> 0.8 of the natural 1000
    expect(svg.style.width).toBe("800px");
    touch(view, "touchmove", [[90, 50], [110, 50]]); // a fifth of the gap: below the fitted size
    expect(svg.style.width).toBe("");
  });

  it("leaves one finger to the browser's own scrolling, and stops when a finger lifts", () => {
    const { view, svg } = mount(400);
    expect(touch(view, "touchstart", [[100, 50]]).defaultPrevented).toBe(false);
    touch(view, "touchstart", [[100, 50], [200, 50]]);
    touch(view, "touchend", [[100, 50]]); // one finger left
    touch(view, "touchmove", [[0, 50], [500, 50]]);
    expect(svg.style.width).toBe("");
  });
});
