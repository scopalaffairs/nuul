import { describe, it, expect } from "vitest";
import { readdirSync, statSync, existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const BUDGET_BYTES = 700 * 1024;
const distAssets = resolve(process.cwd(), "dist/assets");

/** Surfaces that must stay behind `import()`. Each is rare enough that paying
 *  for it on every cold load is not worth it, and each drags in weight the
 *  writing path never needs (paper.js, d3, marked+DOMPurify). */
const LAZY_MODULES = [
  "graph-view",
  "timeline-view",
  "drawing-modal",
  "file-upload-modal",
  "lookup-card",
];

function requireDist() {
  if (!existsSync(distAssets)) {
    throw new Error("dist/assets missing — run `npm run build` before this test");
  }
}

function entryChunkName() {
  const entries = readdirSync(distAssets).filter((f) => /^main-.*\.js$/.test(f));
  expect(entries.length, "expected exactly one entry chunk").toBe(1);
  return entries[0];
}

describe("bundle budget", () => {
  it("keeps the entry chunk under 700 KB", () => {
    requireDist();
    const bytes = statSync(resolve(distAssets, entryChunkName())).size;
    expect(bytes, `entry chunk is ${Math.round(bytes / 1024)} KB`).toBeLessThan(BUDGET_BYTES);
  });
});

/**
 * The byte budget alone cannot catch one surface regressing to a static
 * import — re-inlining any single one of these still fits under 700 KB. This
 * checks the shape of the emitted graph instead: each surface is its own chunk,
 * reached only through `import()`, and never preloaded by index.html.
 */
describe("deferred surfaces", () => {
  for (const name of LAZY_MODULES) {
    it(`ships ${name} as a chunk the entry only reaches through import()`, () => {
      requireDist();
      const chunks = readdirSync(distAssets).filter((f) =>
        new RegExp(`^${name}-[A-Za-z0-9_-]+\\.js$`).test(f)
      );
      expect(chunks.length, `expected one lazy chunk for ${name}, got ${chunks.join(", ")}`).toBe(1);

      const entry = readFileSync(resolve(distAssets, entryChunkName()), "utf8");
      expect(
        entry.includes(`import("./${chunks[0]}")`),
        `${name} is not dynamically imported by the entry chunk`
      ).toBe(true);
      expect(
        entry.includes(`from"./${chunks[0]}"`),
        `${name} is statically imported by the entry chunk — it would load on every cold start`
      ).toBe(false);

      const html = readFileSync(resolve(process.cwd(), "dist/index.html"), "utf8");
      expect(
        html.includes(chunks[0]),
        `${name} is preloaded from index.html — it would load on every cold start`
      ).toBe(false);
    });
  }
});
