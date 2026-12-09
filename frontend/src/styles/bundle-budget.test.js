import { describe, it, expect } from "vitest";
import { readdirSync, statSync, existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

/** Spec §12: the initial JS payload must stay under 700 KB uncompressed. */
const PAYLOAD_TARGET = 700 * 1024;

/**
 * The enforced ratchet.
 *
 * Plan 3 Task 2b budgeted for this to be *looser* than the target — the
 * forecast was ~721 KiB, i.e. ~21 KiB over — so the plan asked for a ceiling at
 * "achieved + modest headroom" and for the shortfall to be reported rather than
 * hidden. The forecast was pessimistic: deferring lowlight also took
 * @tiptap/extension-code-block-lowlight's inlined copy of the highlight.js
 * engine out of the entry, and dropping the vendor-highlight manual chunk took
 * rollup's shared CommonJS interop helper off the boot path with it. The
 * payload came in *under* the target, so the ceiling is the target: there is no
 * reason to license more than the spec allows once the spec number is met.
 *
 * Headroom is thin (single-digit KiB) and this is a hard budget, not a
 * suggestion. If a later task pushes past it — Task 3's icon sprite is the
 * obvious candidate, since it lands in the entry — that is a real breach
 * wanting a decision, not a constant to raise.
 */
const PAYLOAD_CEILING = PAYLOAD_TARGET;

const distAssets = resolve(process.cwd(), "dist/assets");

/** Surfaces that must stay behind `import()`. Each is rare enough that paying
 *  for it on every cold load is not worth it, and each drags in weight the
 *  writing path never needs (paper.js, d3, marked+DOMPurify). */
const LAZY_MODULES = [
  "graph-view",
  "timeline-view",
  "canvas-view",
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

/** Whether `text` holds a deferred `import()` of `file`. Rolldown (vite 8) writes the
 *  specifier as a template literal, rollup wrote a double-quoted string. */
function dynamicallyImports(text, file) {
  return text.includes(`import("./${file}")`) || text.includes(`import(\`./${file}\`)`);
}

function chunkMatching(pattern) {
  const found = readdirSync(distAssets).filter((f) => pattern.test(f));
  expect(found.length, `expected exactly one chunk matching ${pattern}, got: ${found.join(", ") || "none"}`).toBe(1);
  return found[0];
}

/** `assets/vendor-tiptap-BXyMyAHx.js` → `vendor-tiptap`. Hashes change on every
 *  content edit, so anything asserted by name has to be compared hash-free.
 *  The `{8}` is vite's default hash length and is what keeps this from eating
 *  the hyphens inside a name like `file-upload-modal`. */
function chunkFamily(name) {
  return name.replace(/^.*\//, "").replace(/-[A-Za-z0-9_-]{8}\.js$/, "");
}

/** The `<script type="module">` plus every `<link rel="modulepreload">` in the
 *  built index.html, as bare chunk filenames. Vite emits preloads for exactly
 *  the entry's transitive *static* imports, which makes this an independent
 *  second opinion on staticClosure(). */
function bootChunksFromHtml() {
  const html = readFileSync(resolve(process.cwd(), "dist/index.html"), "utf8");
  const refs = [
    ...html.matchAll(/<script[^>]+src="([^"]+\.js)"/g),
    ...html.matchAll(/rel="modulepreload"[^>]*href="([^"]+\.js)"/g),
    ...html.matchAll(/href="([^"]+\.js)"[^>]*rel="modulepreload"/g),
  ];
  return new Set(refs.map((m) => m[1].replace(/^.*\//, "")));
}

const kib = (bytes) => `${(bytes / 1024).toFixed(2)} KiB`;

/**
 * The budget the spec actually cares about: everything a phone downloads and
 * executes before the app runs, which is the entry chunk *plus its transitive
 * static imports*, not the entry chunk alone.
 *
 * The distinction is not academic. Measuring the entry alone is a metric
 * `manualChunks` satisfies by construction — it relocates bytes into sibling
 * files that are still statically imported and still modulepreloaded. After
 * Plan 3 Task 1 the entry chunk read 434.92 KiB, comfortably "passing", while
 * a cold load actually pulled 1,046.80 KiB.
 */
describe("initial JS payload", () => {
  it("is the same set of chunks index.html preloads", () => {
    requireDist();
    const closure = staticClosure(entryChunkName());
    const preloaded = bootChunksFromHtml();

    const walkedOnly = [...closure].filter((c) => !preloaded.has(c)).sort();
    const htmlOnly = [...preloaded].filter((c) => !closure.has(c)).sort();

    expect(
      { walkedOnly, htmlOnly },
      `the static-import walk and index.html disagree about what loads on boot. ` +
        `Vite emits <link rel=modulepreload> for exactly the entry's static ` +
        `closure, so either this walk is wrong (check staticEdges() against the ` +
        `emitted syntax) or something became render-blocking without anyone ` +
        `noticing. Walked but not preloaded: ${walkedOnly.join(", ") || "none"}. ` +
        `Preloaded but not walked: ${htmlOnly.join(", ") || "none"}.`
    ).toEqual({ walkedOnly: [], htmlOnly: [] });
  });

  it("is the entry plus icons and vendor-tiptap, and nothing else", () => {
    requireDist();
    const families = [...staticClosure(entryChunkName())].map(chunkFamily).sort();
    expect(
      families,
      `the boot path is ${families.join(" + ")}. Everything else the app uses ` +
        `is reached through import() and paid for when it is opened; a new name ` +
        `here means something became render-blocking. If that is deliberate, ` +
        `say so here — the byte budget below will not catch it on its own, ` +
        `because a chunk can join the boot path without breaching it.`
      // icons: rolldown (vite 8) moves the icon sprite, which the entry and the lazy
      // views share, into its own chunk instead of keeping it in the entry. Same
      // bytes, one more preloaded file; the byte budget below still counts it.
    ).toEqual(["icons", "main", "vendor-tiptap"]);
  });

  it(`stays under the ${PAYLOAD_CEILING / 1024} KB budget`, () => {
    requireDist();
    const closure = [...staticClosure(entryChunkName())].sort();
    const sizes = closure.map((c) => [c, statSync(resolve(distAssets, c)).size]);
    const total = sizes.reduce((sum, [, bytes]) => sum + bytes, 0);

    const breakdown = sizes.map(([c, bytes]) => `${c} ${kib(bytes)}`).join(" + ");
    const distance =
      total <= PAYLOAD_TARGET
        ? `${kib(PAYLOAD_TARGET - total)} under`
        : `${kib(total - PAYLOAD_TARGET)} OVER`;

    // Printed unconditionally, not only on failure: the number this task exists
    // to make honest is worth reading on a green run too. Task 6's QA report
    // quotes it.
    console.log(
      `[bundle-budget] initial JS payload ${kib(total)} = ${breakdown} — ` +
        `${distance} the ${PAYLOAD_TARGET / 1024} KB target (spec §12)`
    );

    expect(
      total,
      `initial JS payload is ${kib(total)} (${breakdown}), ${distance} the ` +
        `${PAYLOAD_TARGET / 1024} KB target. This is what a phone downloads ` +
        `before the first keystroke — the entry chunk alone is only ` +
        `${kib(sizes.find(([c]) => c === entryChunkName())[1])} of it.`
    ).toBeLessThan(PAYLOAD_CEILING);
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
        dynamicallyImports(entry, chunks[0]),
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
    // The entry's dynamic edge points at our own wrapper module, which exists
    // so katex's *stylesheet* can be deferred alongside its JavaScript (Task 3
    // — it used to be a render-blocking remote @import). The wrapper is what
    // statically imports vendor-mathematics, so the check is two hops: the
    // entry defers the wrapper, and the wrapper still reaches katex.
    const wrapper = chunkMatching(/^mathematics-extension-.*\.js$/);
    const mathematics = chunkMatching(/^vendor-mathematics-.*\.js$/);
    expect(
      dynamicallyImports(chunkText(entryChunkName()), wrapper),
      `the entry chunk has no import("./${wrapper}"). The Mathematics ` +
        `extension is either gone — desktop silently loses formula rendering — ` +
        `or it moved onto the static path, which the assertions above report.`
    ).toBe(true);
    expect(
      staticClosure(wrapper).has(mathematics),
      `${wrapper} no longer reaches ${mathematics}, so the chunk the entry ` +
        `defers to does not actually carry the extension any more.`
    ).toBe(true);
  });

  /**
   * The stylesheet half of the same trade. katex's CSS was a remote @import in
   * tiptap-extensions.css, which index.html <link>s — so it was render-blocking
   * on every viewport including phones, and simply absent on a network with no
   * route to the public internet, leaving desktop maths rendering unstyled.
   *
   * Vite emits a lazy chunk's CSS as a separate file injected when the chunk
   * loads, so the guard is that katex's rules exist in the build but not in the
   * stylesheet index.html links.
   */
  it("ships katex's stylesheet with the lazy chunk, not with the shell", () => {
    requireDist();
    const cssFiles = readdirSync(distAssets).filter((f) => f.endsWith(".css"));
    const withKatexFonts = cssFiles.filter((f) =>
      readFileSync(resolve(distAssets, f), "utf8").includes("KaTeX_Main")
    );
    expect(
      withKatexFonts,
      `expected exactly one stylesheet to carry katex's rules, found: ` +
        `${withKatexFonts.join(", ") || "none"} — none at all means the CDN ` +
        `@import was dropped without a local replacement, and formulas render ` +
        `unstyled.`
    ).toHaveLength(1);

    const html = readFileSync(resolve(process.cwd(), "dist/index.html"), "utf8");
    expect(
      html.includes(withKatexFonts[0]),
      `index.html links ${withKatexFonts[0]}, so ~29 kB of katex CSS is ` +
        `render-blocking again — on phones too, which never load katex's JS.`
    ).toBe(false);
  });
});

/**
 * Same trade as katex, one file over: the lowlight-backed code block costs 67 kB
 * of grammars, plus @tiptap/extension-code-block-lowlight itself, whose
 * published bundle inlines a copy of the highlight.js engine — so the import
 * statement alone was ~25 kB of the entry chunk before anything was configured.
 * Tiptap fixes its extension list at Editor construction, so this is registered
 * before `new Editor()` or not at all. The phone editor registers the plain
 * `CodeBlock` instead and never fetches any of it; off-phone it arrives through
 * `import()` while the shell paints.
 *
 * Behaviour cannot guard this either. Desktop highlighting works identically
 * whether lowlight is fetched before the shell paints or after it, so only the
 * shape of the emitted graph shows a regression.
 *
 * `highlightAuto` is the signature used below. It is a public highlight.js API
 * name and survives minification as an object property; it is absent from every
 * boot-path chunk and present in the lazy one.
 */
describe("lowlight stays off the boot path", () => {
  const ENGINE_SIGNATURE = "highlightAuto";

  /**
   * Deliberately a content scan, not a chunk-name check. A static
   * `import { createLowlightCodeBlock } from "./lowlight-code-block.js"` does
   * not put a *new* chunk on the boot path — rollup merges the module and its
   * dependencies straight into the entry, because the entry is then their only
   * importer. The closure would still read `main + vendor-tiptap` and the
   * "nothing else" assertion above would still pass, 90 kB heavier.
   */
  it("puts no part of the highlight.js engine in the entry's static closure", () => {
    requireDist();
    const carrying = [...staticClosure(entryChunkName())]
      .filter((c) => chunkText(c).includes(ENGINE_SIGNATURE))
      .sort();
    expect(
      carrying,
      `${carrying.join(", ")} is on the boot path and contains "${ENGINE_SIGNATURE}", ` +
        `so the highlight.js engine is fetched on every cold start — including ` +
        `on phones, which never syntax-highlight anything. Check that ` +
        `focus-writer.js still reaches lowlight-code-block.js through import().`
    ).toEqual([]);
  });

  it("is not preloaded by index.html", () => {
    requireDist();
    const codeBlock = chunkMatching(/^lowlight-code-block-.*\.js$/);
    const html = readFileSync(resolve(process.cwd(), "dist/index.html"), "utf8");
    expect(
      html.includes(codeBlock),
      `${codeBlock} is referenced by index.html — vite only emits modulepreload ` +
        `for the entry's static closure, so this means it is back on the boot path`
    ).toBe(false);
  });

  /**
   * The cheap way to satisfy the two assertions above is to stop registering
   * the highlighted code block at all, silently costing desktop its syntax
   * colours. So: the entry must still carry a dynamic edge to the chunk, and
   * that chunk must still actually contain the engine.
   *
   * Read the comment on the katex equivalent before writing anything similar
   * here — two shapes were tried there and deleted for passing in the broken
   * state. In particular, do not assert "some chunk reached by import() carries
   * the engine": rollup mirrors the entry's static dependency list into every
   * lazy chunk as bare `import"./…"` statements to fix execution order, so when
   * the engine is back on the static path every lazy chunk carries it too.
   *
   * Unlike the katex case there is no `manualChunks` entry propping this chunk
   * up — it is named after our own module and exists only because something
   * `import()`s it, so `chunkMatching` failing to find it is itself a signal.
   */
  it("is deferred rather than deleted — the entry import()s a chunk that has the engine", () => {
    requireDist();
    const codeBlock = chunkMatching(/^lowlight-code-block-.*\.js$/);
    expect(
      dynamicallyImports(chunkText(entryChunkName()), codeBlock),
      `the entry chunk has no import("./${codeBlock}"). The highlighted code ` +
        `block is either gone — desktop silently loses syntax colours — or it ` +
        `moved onto the static path, which the assertions above report.`
    ).toBe(true);
    expect(
      chunkText(codeBlock).includes(ENGINE_SIGNATURE),
      `${codeBlock} does not contain "${ENGINE_SIGNATURE}", so the chunk is ` +
        `deferred but the grammars it exists to carry are gone. Desktop would ` +
        `render code blocks unhighlighted while still paying for the fetch.`
    ).toBe(true);
  });
});
