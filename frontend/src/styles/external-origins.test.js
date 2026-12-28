import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import { ICONS } from "../assets/icons.js";

/**
 * The app must work with no route to the public internet.
 *
 * This is not hypothetical: it is reached over Tailscale, where a CDN hostname
 * does not resolve at all, and Plan 3 Task 5 precaches the shell for offline
 * use — a precached shell cannot fetch a third-party stylesheet. Three remote
 * dependencies were live when this guard was written, all three render-blocking
 * and none of them caught by any existing test:
 *
 *  - index.html linked Font Awesome from cdnjs.cloudflare.com. Offline, every
 *    iconed control in the app rendered blank.
 *  - tiptap-extensions.css `@import`ed katex's stylesheet from jsdelivr. That
 *    file is <link>ed from index.html, so it blocked render on every viewport
 *    — including phones, which never load katex's JS. Offline, desktop maths
 *    rendered as unstyled markup.
 *  - the same file `@import`ed highlight.js's atom-one-dark theme. Offline,
 *    code blocks lost their colours.
 *
 * The failure mode they share is silence: nothing errors, the UI just quietly
 * arrives wrong. Hence a build-output guard rather than a source-grep — what
 * matters is what the browser is told to fetch, and vite rewrites `@import`
 * on the way through.
 */

const dist = resolve(process.cwd(), "dist");
const distAssets = resolve(dist, "assets");

function requireDist() {
  if (!existsSync(distAssets)) {
    throw new Error("dist/assets missing — run `npm run build` before this test");
  }
}

/**
 * Origins that appear in built output but are never fetched, with the reason
 * each is inert. Anything outside this list is treated as a real network
 * dependency and fails.
 */
const INERT_ORIGINS = new Map([
  ["http://www.w3.org", "XML namespace URIs in inline SVG — identifiers, not fetched"],
  ["https://github.com", "licence and repository URLs in vendored comments"],
  ["https://prosemirror.net", "author URL in a vendored comment"],
  ["https://marijnhaverbeke.nl", "author URL in a vendored comment"],
  ["http://paperjs.org", "author URL in a vendored comment"],
  ["http://juerglehni.com", "author URL in a vendored comment"],
  ["https://puckey.studio", "author URL in a vendored comment"],
  ["https://example.com", "placeholder in a link-parsing fixture"],
  ["http://localhost", "the dev API base, chosen at runtime by hostname check"],
  ["https://bit.ly", "a docs link inside a workbox console.warn message"],
  // mermaid and its parser/layout dependencies, only loaded by the first diagram:
  ["http://engelschall.com", "author URL in cytoscape's licence comment"],
  ["http://opensource.org", "licence URL in cytoscape's licence comment"],
  ["https://jquery.org", "licence URL in cytoscape's licence comment"],
  ["https://tldrlegal.com", "licence URL in cytoscape's licence comment"],
  ["https://chevrotain.io", "docs link inside a chevrotain parser error message"],
  ["https://langium.org", "docs link inside a langium error message"],
  ["https://en.wikipedia.org", "reference inside a parser error message (http and https)"],
  ["http://en.wikipedia.org", "reference inside cytoscape's comments"],
  ["http://www.eclipse.org", "ELK/EMF model namespace identifiers, not fetched"],
  ["https://rolldown.rs", "docs link inside rolldown's require() shim error message"],
]);

/**
 * Origins that ARE fetched, deliberately, and why that is acceptable.
 *
 * The bar is not "no external request ever" — it is that nothing the shell
 * needs to render or to write a note is remote. A feature the user explicitly
 * invokes may still reach the network and degrade honestly when it cannot.
 */
const ALLOWED_FETCHES = new Map([
  [
    "https://cdn.jsdelivr.net",
    "Pyodide (~10 MB WASM), fetched by code-runner.js only when the user presses " +
      "Run on a Python code block. Never on boot, never for rendering; vendoring " +
      "10 MB into the shell would cost far more than the feature is worth. Offline " +
      "it fails with a message, and every other code-block feature still works.",
  ],
]);

/**
 * Everything shipped, not only dist/assets.
 *
 * The service worker and its workbox runtime are emitted to the dist *root*,
 * so an assets-only scan never saw them — and they are the files where an
 * unexpected origin matters most: a service worker's fetches do not appear in
 * the page's own network panel and outlive the tab that registered it.
 */
function builtFiles() {
  const rootFiles = readdirSync(dist).filter(
    (f) => f.endsWith(".js") || f.endsWith(".css") || f.endsWith(".html")
  );
  const assetFiles = readdirSync(distAssets)
    .filter((f) => f.endsWith(".js") || f.endsWith(".css"))
    .map((f) => `assets/${f}`);
  return [...rootFiles, ...assetFiles];
}

function originsIn(text) {
  return [...text.matchAll(/https?:\/\/[a-zA-Z0-9.-]+/g)].map((m) => m[0]);
}

describe("the built app makes no unintended external request", () => {
  it("references only origins that are inert or deliberately allowed", () => {
    requireDist();
    const unexpected = new Map();
    for (const file of builtFiles()) {
      for (const origin of originsIn(readFileSync(resolve(dist, file), "utf8"))) {
        if (INERT_ORIGINS.has(origin) || ALLOWED_FETCHES.has(origin)) continue;
        if (!unexpected.has(origin)) unexpected.set(origin, new Set());
        unexpected.get(origin).add(file);
      }
    }
    const report = [...unexpected].map(([o, f]) => `${o} (in ${[...f].join(", ")})`);
    expect(
      report,
      `the build references origins this test does not know about:\n  ${report.join(
        "\n  "
      )}\nIf one is a real dependency, add it to ALLOWED_FETCHES with the reason ` +
        `it is worth a network round trip; if it is a comment or a namespace, add ` +
        `it to INERT_ORIGINS. Do not add one without reading which file it is in — ` +
        `this guard exists because three render-blocking CDN links lived here for ` +
        `months without anyone noticing.`
    ).toEqual([]);
  });

  /**
   * The plan's completion criterion was a shell grep:
   *
   *   grep -rn 'https\?://' dist/ | grep -v -E 'schema|w3\.org|localhost'
   *
   * That filters whole *lines*, and minified JS is close to one line per file.
   * The chunk carrying Pyodide's CDN URL also contains the `hostname ===
   * "localhost"` API-base check, so the exclusion swallowed the entire chunk
   * and the grep reported a clean build while a real CDN reference sat in it.
   * This asserts the scan is per-URL, by proving it still finds that one.
   */
  it("finds a known origin that a line-based grep hides", () => {
    requireDist();
    const found = builtFiles().some((f) =>
      originsIn(readFileSync(resolve(dist, f), "utf8")).includes("https://cdn.jsdelivr.net")
    );
    expect(
      found,
      `the scan no longer finds Pyodide's CDN URL. Either code-runner.js stopped ` +
        `referencing it — in which case drop it from ALLOWED_FETCHES — or this ` +
        `scan regressed to matching lines instead of URLs, which is how the ` +
        `original shell-grep criterion passed on a build that had it.`
    ).toBe(true);
  });

  /**
   * The sharpest form of the rule, and the one that actually regressed: the
   * document the browser parses first must not name another host. A `<link>`
   * or `<script src>` to a CDN blocks first paint and simply never resolves on
   * a network without an internet route.
   */
  it("loads nothing from another host in index.html", () => {
    requireDist();
    const html = readFileSync(resolve(dist, "index.html"), "utf8");
    const remote = [...html.matchAll(/(?:src|href)="(https?:\/\/[^"]+)"/g)].map((m) => m[1]);
    expect(
      remote,
      `index.html loads ${remote.join(", ")} from another host — render-blocking, ` +
        `and absent both offline and on a network with no route to the internet.`
    ).toEqual([]);
  });

  /**
   * Same rule one level down: a remote `@import` inside a stylesheet index.html
   * links is just as render-blocking, and is what the katex and highlight.js
   * themes used. Vite leaves a remote `@import` in place — it cannot bundle
   * what it cannot fetch at build time — so it survives into dist verbatim.
   */
  it("has no remote @import in any built stylesheet", () => {
    requireDist();
    const offenders = [];
    for (const file of readdirSync(distAssets).filter((f) => f.endsWith(".css"))) {
      const css = readFileSync(resolve(distAssets, file), "utf8");
      // `\s*`, not `\s+`: the minifier drops the space, emitting
      // `@import"https://…"`. Requiring whitespace made this assertion pass
      // against a build that really did carry a remote @import — caught by
      // falsifying it rather than by reading it.
      for (const m of css.matchAll(/@import\s*(?:url\()?["']?(https?:\/\/[^"')]+)/g)) {
        offenders.push(`${file} → ${m[1]}`);
      }
    }
    expect(
      offenders,
      `remote @import survived into the build: ${offenders.join(", ")}. Import the ` +
        `package's own copy from the JS module that needs it instead, so it is ` +
        `bundled and travels with that module's chunk.`
    ).toEqual([]);
  });

  /**
   * The icon stylesheet specifically. Deleting the Font Awesome <link> without
   * replacing it would satisfy every assertion above while leaving the whole UI
   * icon-less, so this checks the replacement actually shipped: the sprite's
   * path data must be in the entry, since icons render before anything is
   * fetched.
   */
  it("ships the icon sprite in the build rather than merely dropping the CDN", () => {
    requireDist();
    const entry = readdirSync(distAssets).filter((f) => /^main-.*\.js$/.test(f));
    expect(entry.length, "expected exactly one entry chunk").toBe(1);
    // The entry plus the chunks it imports statically: rolldown (vite 8) puts the
    // sprite, shared with the lazy views, in its own boot-path chunk.
    const entryText = readFileSync(resolve(distAssets, entry[0]), "utf8");
    const text = [entryText]
      .concat([...entryText.matchAll(/(?:from|import)"\.\/([^"]+\.js)"/g)].map((m) =>
        readFileSync(resolve(distAssets, m[1]), "utf8")
      ))
      .join("\n");

    // Path data, not markup. The obvious check — a /viewBox="0 0 \d+ 512"/
    // regex — cannot work: `icon()` interpolates the width, so minification
    // leaves the two literal halves of that template on either side of an
    // expression and the pattern never matches, in a perfectly good build.
    // A `d` string survives minification intact because it is one literal.
    const trash = ICONS.trash.d;
    expect(
      text.includes(trash.slice(0, 60)),
      `the boot path does not contain the trash icon's path data, so icons.js ` +
        `is not reaching the boot path and no icon renders at all. Dropping the ` +
        `Font Awesome <link> without shipping the sprite satisfies every other ` +
        `assertion in this file while leaving the whole UI icon-less.`
    ).toBe(true);
  });
});
