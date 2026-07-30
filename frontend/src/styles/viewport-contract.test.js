import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");

describe("viewport contract", () => {
  it("index.html opts into the safe-area viewport", () => {
    const html = read("index.html");
    expect(html).toMatch(/<meta name="viewport"[^>]*viewport-fit=cover/);
  });

  it("index.html links tokens.css before every other stylesheet", () => {
    const html = read("index.html");
    const links = [...html.matchAll(/<link rel="stylesheet" href="\.\/src\/styles\/([^"]+)"/g)].map((m) => m[1]);
    expect(links[0]).toBe("tokens.css");
  });

  it("tokens.css defines the safe-area and touch tokens", () => {
    const css = read("src/styles/tokens.css");
    for (const token of ["--safe-t", "--safe-r", "--safe-b", "--safe-l", "--touch-min", "--touch-nav", "--kb-height", "--bottom-nav-h"]) {
      expect(css).toContain(token);
    }
  });

  it("no full-height rule uses bare 100vh without a dvh companion", () => {
    for (const file of ["index.html", "src/styles/main.css", "src/styles/conversation-modal.css"]) {
      const src = read(file);
      const lines = src.split("\n");
      lines.forEach((line, i) => {
        if (/height:\s*100vh/.test(line)) {
          const next = lines[i + 1] || "";
          expect(next, `${file}:${i + 1} uses 100vh with no dvh fallback on the following line`).toMatch(/100dvh/);
        }
      });
    }
  });
});
