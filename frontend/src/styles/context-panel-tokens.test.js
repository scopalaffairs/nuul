import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const read = (path) => readFileSync(resolve(process.cwd(), path), "utf8");

describe("Sidebar design tokens", () => {
  it("defines every custom property used by the Kontext and Werk instruments", () => {
    const tokenSource = read("src/styles/tokens.css");
    const panelSource = read("src/styles/context-panel.css");
    const defined = new Set(
      [...tokenSource.matchAll(/(--[\w-]+)\s*:/g)].map((match) => match[1])
    );
    const used = new Set(
      [...panelSource.matchAll(/var\((--[\w-]+)/g)].map((match) => match[1])
    );
    const undefinedTokens = [...used].filter((token) => !defined.has(token)).sort();

    expect(
      undefinedTokens,
      `context-panel.css uses undefined design tokens: ${undefinedTokens.join(", ")}`
    ).toEqual([]);
  });
});
