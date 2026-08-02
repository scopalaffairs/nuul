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

function chunkText(name) {
  return readFileSync(resolve(distAssets, name), "utf8");
}

/** Static `from"./x.js"` / `import"./x.js"` edges, but NOT `import("./x.js")`
 *  — after `import` a `(` means the edge is deferred, and that distinction is
 *  the whole point of these guards. */
function staticEdges(name) {
  return [...chunkText(name).matchAll(/(?:from|import)"\.\/([^"]+\.js)"/g)].map((m) => m[1]);
}

/**
 * Every chunk the browser must fetch and execute before `root` can run: itself
 * plus the transitive closure of its static imports. This is also what vite
 * emits `modulepreload` tags for, so it is the real cold-load payload — the
 * entry chunk's own byte count is only a fraction of it.
 *
 * Transitivity is load-bearing. A guard that only inspected the entry's direct
 * `from"./…"` list would miss a heavy dependency re-added one hop away, which
 * is exactly how katex would come back: statically importing the mathematics
 * extension puts `vendor-mathematics` in the entry's imports and `vendor-katex`
 * only in *its* imports.
 */
function staticClosure(root) {
  const seen = new Set([root]);
  const queue = [root];
  while (queue.length) {
    for (const next of staticEdges(queue.pop())) {
      if (seen.has(next)) continue;
      seen.add(next);
      queue.push(next);
    }
  }
  return seen;
}

function chunkMatching(pattern) {
  const found = readdirSync(distAssets).filter((f) => pattern.test(f));
  expect(found.length, `expected exactly one chunk matching ${pattern}, got: ${found.join(", ") || "none"}`).toBe(1);
  return found[0];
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

/**
 * katex is 262 kB — the second largest chunk in the build — and it can only be
 * registered with Tiptap at Editor construction, never per math node. The
 * phone editor is therefore built without the Mathematics extension and never
 * fetches it; off-phone it arrives through `import()` while the shell paints.
 *
 * The point of these assertions is the *static* half. Once katex is off the
 * boot path nothing in the app's behaviour reveals that it has crept back —
 * desktop math keeps working either way — so only the shape of the emitted
 * graph can catch it.
 */
describe("katex stays off the boot path", () => {
  it("is not reachable from the entry chunk through static imports", () => {
    requireDist();
    const katex = chunkMatching(/^vendor-katex-.*\.js$/);
    const closure = staticClosure(entryChunkName());
    expect(
      closure.has(katex),
      `${katex} is in the entry chunk's static import closure ` +
        `(${[...closure].sort().join(", ")}) — it would be fetched on every cold ` +
        `start, including on phones that never render a formula`
    ).toBe(false);
  });

  it("is not preloaded by index.html", () => {
    requireDist();
    const katex = chunkMatching(/^vendor-katex-.*\.js$/);
    const html = readFileSync(resolve(process.cwd(), "dist/index.html"), "utf8");
    expect(
      html.includes(katex),
      `${katex} is referenced by index.html — vite only emits modulepreload for ` +
        `the entry's static closure, so this means it is back on the boot path`
    ).toBe(false);
  });

  /**
   * The cheap way to satisfy the two assertions above is to delete the
   * Mathematics extension outright, silently costing desktop its formulas.
   * This is the assertion that says katex is *deferred* rather than *gone*:
   * the entry must still carry a dynamic edge to the chunk that owns it.
   *
   * Two shapes were tried first and discarded for being unfalsifiable, both
   * confirmed against deliberately broken builds:
   *
   *  - "a vendor-katex chunk exists" — `manualChunks` lists katex explicitly,
   *    and rollup emits a chunk for a named manual chunk whether or not
   *    anything still imports it. It passes with the extension deleted.
   *  - "some chunk the entry import()s reaches katex" — rollup mirrors the
   *    entry's dependency list into every lazy chunk as bare `import"./…"`
   *    statements to fix execution order, so when katex is back on the static
   *    path EVERY lazy chunk statically imports it too. It passes in exactly
   *    the state the first assertion exists to catch.
   */
  it("is deferred rather than deleted — the entry still import()s the extension", () => {
    requireDist();
    const mathematics = chunkMatching(/^vendor-mathematics-.*\.js$/);
    expect(
      chunkText(entryChunkName()).includes(`import("./${mathematics}")`),
      `the entry chunk has no import("./${mathematics}"). The Mathematics ` +
        `extension is either gone — desktop silently loses formula rendering — ` +
        `or it moved onto the static path, which the assertions above report.`
    ).toBe(true);
  });
});
