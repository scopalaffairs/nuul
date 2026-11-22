/**
 * Mermaid source to SVG, shared by the Gespräche reader and the Writer's code
 * block. `mermaid` is several MB across many chunks, so it is only ever reached
 * through import() from here, on the first diagram; nothing on the boot path
 * imports it.
 */
let loading;
const load = () => (loading ??= import("mermaid").then((m) => m.default));

const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

let seq = 0;

/**
 * Chat exports often arrive mangled by a markdown/HTML round trip, and Mermaid
 * rejects the result. Three layers, all undone here once the text as written
 * fails to parse (the stored note is never touched):
 *  - markdown escapes: a "\" ends every line, brackets and "_" read "\\\[ \\\] \\\_"
 *  - HTML entities: arrows read "--&gt;"
 *  - autolinked file names: "service.py" became "[service.py](http://service.py)"
 * Returns the source to draw.
 */
async function parseOrUnescape(mermaid, source) {
  try {
    await mermaid.parse(source);
    return source;
  } catch (err) {
    const fixed = source
      .replace(/\\+$/gm, "")
      .replace(/\\+([[\]_])/g, "$1")
      .replace(/\[([^\]\s]+)\]\(https?:\/\/\1\)/g, "$1")
      .replace(/&gt;/g, ">")
      .replace(/&lt;/g, "<")
      .replace(/&amp;/g, "&"); // last, so "&amp;gt;" does not turn into ">"
    if (fixed === source) throw err;
    await mermaid.parse(fixed); // throws its own error, which is the useful one: line numbers are unchanged
    return fixed;
  }
}

/** @returns {Promise<string>} SVG markup. Rejects on a syntax error. */
export async function renderMermaid(source) {
  const mermaid = await load();
  // Re-read on every render so a theme switch shows up in the next diagram.
  // shortcut: diagrams already on screen keep the theme they were drawn in, redraw on reload.
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    theme: "base",
    // Set in CSS terms: the app keeps every font family in CSS (type-tokens.test.js).
    themeCSS: "* { font-family: var(--font-ui); }",
    themeVariables: {
      background: "transparent",
      dropShadow: "none", // only floating layers have a shadow in this UI
      primaryColor: `rgb(${token("--panel-rgb")})`,
      primaryTextColor: token("--text-primary"),
      primaryBorderColor: token("--accent-blue-light"),
      lineColor: token("--text-secondary"),
      textColor: token("--text-primary"),
    },
  });
  // parse() throws on bad syntax; render() would instead leave an error graphic in <body>.
  const text = await parseOrUnescape(mermaid, source);
  const { svg } = await mermaid.render(`mermaid-${++seq}`, text);
  return svg;
}

/**
 * Replace every ```mermaid block under `root` with its diagram. A block that
 * does not parse stays as the code it was, so the source is still readable.
 */
export async function renderMermaidBlocks(root) {
  for (const code of root.querySelectorAll("pre > code.language-mermaid")) {
    // Checked here, not in the selector: a concurrent call may claim a block after this list was taken.
    if (code.dataset.mermaid) continue;
    code.dataset.mermaid = "pending";
    try {
      const diagram = document.createElement("div");
      diagram.className = "mermaid-diagram";
      diagram.innerHTML = await renderMermaid(code.textContent);
      code.parentElement.replaceWith(diagram);
    } catch {
      code.dataset.mermaid = "error";
    }
  }
}
