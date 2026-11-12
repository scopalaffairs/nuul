import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const css = read("src/styles/conversations.css");
const canvas = read("src/components/canvas-view.js");

describe("Gespräche layout", () => {
  it("lays list and reader side by side from 1024px, beating shell.css by id", () => {
    const start = css.indexOf("@media (min-width: 1024px)");
    expect(start).toBeGreaterThan(-1);
    expect(css.slice(start)).toMatch(/#workspace-host\s*>\s*\.conv-root\.is-active\s*\{[^}]*flex-direction:\s*row/);
  });

  it("shares no class with Canvas's injected CSS", () => {
    const classes = new Set([...css.matchAll(/\.((?:conv|cv)-[a-z-]+)/g)].map((m) => m[1]));
    const shared = [...classes].filter((c) => new RegExp(`\\.${c}(?![\\w-])`).test(canvas));
    expect(shared).toEqual([]);
  });
});
