/**
 * The syntax-highlighting code block, isolated so it can be `import()`ed.
 *
 * Everything in this module is weight the writing path does not need:
 *
 *  - `lowlight` + the nine highlight.js grammars below are the `vendor-highlight`
 *    chunk (67 KiB).
 *  - `@tiptap/extension-code-block-lowlight` is not merely a thin wrapper around
 *    `@tiptap/extension-code-block`: its published bundle inlines a copy of the
 *    highlight.js engine (80 KiB of source), so the *import statement alone*
 *    put weight into whatever chunk contained it — previously the entry.
 *
 * focus-writer.js therefore imports none of it statically. Off-phone it reaches
 * this module through `import()`, which moves the whole lot off the boot path
 * and out of index.html's modulepreloads; on phone it is never fetched and the
 * editor registers the plain `CodeBlock` instead (see editor-phone-config.js).
 *
 * The grammar list is deliberately small — nine registrations, not all ~190 —
 * because `highlight.js/lib/languages/*` are separate modules and only the
 * imported ones are bundled. Adding one here is not free.
 */

import CodeBlockLowlight from "@tiptap/extension-code-block-lowlight";
import { createLowlight } from "lowlight";
// The theme travels with the highlighter. It was a remote @import at the top
// of tiptap-extensions.css — render-blocking on every viewport, including
// phones that never load lowlight, and unreachable with no route to the
// public internet. Here it lands in this chunk's own stylesheet, which vite
// injects when the chunk loads.
import "highlight.js/styles/atom-one-dark.min.css";

import javascript from "highlight.js/lib/languages/javascript";
import python from "highlight.js/lib/languages/python";
import typescript from "highlight.js/lib/languages/typescript";
import css from "highlight.js/lib/languages/css";
import xml from "highlight.js/lib/languages/xml"; // HTML
import json from "highlight.js/lib/languages/json";
import bash from "highlight.js/lib/languages/bash";
import sql from "highlight.js/lib/languages/sql";
import markdown from "highlight.js/lib/languages/markdown";

const lowlight = createLowlight();
// No grammar: without one, auto-detection paints a mermaid source in whatever language it resembles.
lowlight.register("mermaid", () => ({ name: "mermaid", contains: [] }));
lowlight.register("javascript", javascript);
lowlight.register("python", python);
lowlight.register("typescript", typescript);
lowlight.register("css", css);
lowlight.register("html", xml);
lowlight.register("xml", xml);
lowlight.register("json", json);
lowlight.register("bash", bash);
lowlight.register("shell", bash);
lowlight.register("sql", sql);
lowlight.register("markdown", markdown);

/**
 * The extension focus-writer.js registers off-phone.
 *
 * `nodeView` is passed in rather than imported here so this module stays
 * concerned only with highlighting: the copy/language/run chrome in
 * tiptap-codeblock-nodeview.js is used on phone too, attached to the plain
 * `CodeBlock`, and must not be dragged behind this import.
 */
export function createLowlightCodeBlock(nodeView) {
  return CodeBlockLowlight.extend({
    addNodeView() {
      return nodeView;
    },
  }).configure({
    lowlight,
    defaultLanguage: null,
  });
}

export default createLowlightCodeBlock;
