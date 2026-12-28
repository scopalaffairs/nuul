/**
 * The katex-backed Mathematics extension, isolated so it can be `import()`ed
 * together with its stylesheet.
 *
 * focus-writer.js used to `import("@tiptap/extension-mathematics")` directly,
 * which deferred the 262 kB of katex *JavaScript* — but katex's CSS came from a
 * remote `@import` at the top of tiptap-extensions.css, a stylesheet that is
 * `<link>`ed from index.html. So the CSS stayed render-blocking, on every
 * viewport, for a feature phones do not even load; and on a network with no
 * route to the public internet it simply never arrived, leaving desktop maths
 * rendering as unstyled markup.
 *
 * Importing it here instead puts it in the lazy chunk's own stylesheet, which
 * vite injects when the chunk loads. Phones never fetch either half. The font
 * files katex's CSS references are emitted into dist/assets by vite and fetched
 * by the browser only when a glyph actually needs one.
 */

import Mathematics from "@tiptap/extension-mathematics";
import "katex/dist/katex.min.css";

export function createMathematics() {
  return Mathematics.configure({
    katexOptions: {
      throwOnError: false,
      displayMode: false,
    },
  });
}

export default createMathematics;
