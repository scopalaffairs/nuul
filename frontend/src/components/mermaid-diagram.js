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

const observers = new WeakMap();
const MAX_ZOOM = 4;

/**
 * Put a rendered diagram into `box` with zoom controls; scrolling is the
 * browser's own. Mermaid draws a diagram at its natural size but the svg is
 * scaled to the column, so a big one ends up with unreadable text: the controls
 * (shown only while the diagram is shrunk or zoomed) go to 100 % and beyond.
 * shortcut: no pinch gesture, so on a phone the buttons are the zoom.
 */
export function showDiagram(box, svgMarkup) {
  observers.get(box)?.disconnect();
  box.classList.remove("is-shrunk", "is-zoomed");
  box.innerHTML = `<div class="mermaid-zoom"><button type="button" aria-label="Verkleinern">\u2212</button><button type="button" aria-label="Vergrößern">+</button><button type="button">100 %</button></div><div class="mermaid-view" role="region" tabindex="0" aria-label="Diagramm">${svgMarkup}</div>`;
  const [bar, view] = box.children;
  const [out, grow, toggle] = bar.children;
  const svg = view.querySelector("svg");
  const natural = Number(svg?.getAttribute("viewBox")?.split(/[\s,]+/)[2]);
  if (!natural) return bar.remove();

  const maxWidth = svg.style.maxWidth;
  let scale = null; // null: fitted to the column
  const fit = () => Math.min(1, view.clientWidth / natural);
  const sync = () => box.classList.toggle("is-shrunk", scale != null || view.clientWidth < natural);
  const set = (next) => {
    // Keep the middle of what is on screen in the middle.
    const x = (view.scrollLeft + view.clientWidth / 2) / (view.scrollWidth || 1);
    const y = (view.scrollTop + view.clientHeight / 2) / (view.scrollHeight || 1);
    scale = next;
    svg.style.maxWidth = next == null ? maxWidth : "none";
    svg.style.width = next == null ? "" : `${natural * next}px`;
    box.classList.toggle("is-zoomed", next != null);
    toggle.textContent = next == null ? "100 %" : "Einpassen";
    view.scrollLeft = x * view.scrollWidth - view.clientWidth / 2;
    view.scrollTop = y * view.scrollHeight - view.clientHeight / 2;
    sync();
  };
  const by = (factor) => {
    const next = (svg.getBoundingClientRect().width / natural) * factor;
    set(next <= fit() * 1.01 ? null : Math.min(next, MAX_ZOOM));
  };
  out.onclick = () => by(1 / 1.25);
  grow.onclick = () => by(1.25);
  toggle.onclick = () => set(scale == null ? 1 : null);
  // Trackpad pinch arrives as ctrl+wheel; a plain wheel keeps scrolling.
  view.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    by(Math.min(1.25, Math.max(0.8, Math.exp(-e.deltaY / 150))));
  }, { passive: false });
  // clientWidth is 0 while the box is hidden or detached; this runs once it has a size.
  if (typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(sync);
    ro.observe(view);
    observers.set(box, ro);
  }
  sync();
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
      showDiagram(diagram, await renderMermaid(code.textContent));
      code.parentElement.replaceWith(diagram);
    } catch {
      code.dataset.mermaid = "error";
    }
  }
}
