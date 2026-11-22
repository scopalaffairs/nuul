/**
 * Code Block NodeView with Language Selector + Mini-Runtime
 *
 * JavaScript and Python blocks get a ▶-button: JS runs in a throwaway Web
 * Worker, Python via Pyodide/WASM — both strictly in the browser sandbox
 * (see code-runner.js for the security rationale). Output is ephemeral and
 * lives in a panel under the block; "⊕ In Notiz übernehmen" inserts it as a
 * code block so results can become part of the note deliberately.
 */

import { run as runCode, isRunnable } from './code-runner.js';

// Output panel colours. The panel is dark in both themes, like the code block
// it sits in, so these are fixed rather than theme tokens.
const TERM = { text: '#cbd5e1', dim: '#94a3b8', muted: '#8b95a5', ok: '#4ade80', err: '#f87171', ground: 'rgba(17,19,26,.55)' };

let runnerStylesInjected = false;
function injectRunnerStyles() {
  if (runnerStylesInjected) return;
  runnerStylesInjected = true;
  const st = document.createElement('style');
  st.textContent = `
    .code-block-toolbar{display:flex;align-items:center;gap:8px}
    .code-run-btn{display:none;align-items:center;gap:5px;padding:2px 10px;border-radius:var(--radius-sm);
      background:color-mix(in srgb, var(--success-color) 12%, transparent);border:1px solid var(--border-subtle);color:var(--success-color);
      font-size:var(--text-2xs);cursor:pointer;transition:all .15s;line-height:var(--line-height-relaxed)}
    .code-run-btn.on{display:inline-flex}
    @media (hover:hover){.code-run-btn:hover{background:color-mix(in srgb, var(--success-color) 22%, transparent)}}
    .code-run-btn:active{background:color-mix(in srgb, var(--success-color) 30%, transparent)}
    .code-run-btn:disabled{opacity:.5;cursor:default}
    .code-run-output{display:none;margin-top:2px;border:1px solid var(--border-subtle);
      border-radius:var(--radius-md);background:${TERM.ground};overflow:hidden}
    .code-run-output.on{display:block}
    .code-run-status{display:flex;align-items:center;gap:8px;padding:5px 10px;font-size:var(--text-2xs);
      color:${TERM.muted};border-bottom:1px solid var(--border-subtle)}
    .code-run-status .ok{color:${TERM.ok}}
    .code-run-status .err{color:${TERM.err}}
    .code-run-status .t{margin-left:auto;font-variant-numeric:tabular-nums}
    .code-run-body{margin:0;padding:8px 10px;font-size:var(--text-xs);line-height:var(--line-height-normal);color:${TERM.text};
      white-space:pre-wrap;word-break:break-word;max-height:240px;overflow-y:auto;
      font-family:var(--font-mono)}
    .code-run-body .res{color:${TERM.dim}}
    .code-run-actions{display:flex;gap:8px;padding:6px 10px;border-top:1px solid var(--border-subtle)}
    .code-run-actions button{padding:2px 9px;border-radius:var(--radius-sm);font-size:var(--text-2xs);cursor:pointer;
      background:color-mix(in srgb, ${TERM.text} 6%, transparent);border:1px solid var(--border-subtle);color:${TERM.text}}
    /* Hover only where a real pointer exists — these are run/insert buttons a
       phone user taps, and an unguarded :hover sticks after the tap. */
    @media (hover:hover){.code-run-actions button:hover{background:color-mix(in srgb, ${TERM.text} 12%, transparent)}}
    .code-run-actions button:active{background:color-mix(in srgb, ${TERM.text} 18%, transparent)}`;
  document.head.appendChild(st);
}

export function createCodeBlockNodeView({ node, view, getPos, decorations, extension, editor }) {
  // Validate parameters
  if (!node || !node.attrs) {
    console.error('createCodeBlockNodeView: node or node.attrs is undefined');

    // Return a simple fallback NodeView
    const fallbackDom = document.createElement('pre');
    const fallbackCode = document.createElement('code');
    fallbackDom.appendChild(fallbackCode);

    return {
      dom: fallbackDom,
      contentDOM: fallbackCode
    };
  }

  injectRunnerStyles();

  // Create wrapper
  const dom = document.createElement('div');
  dom.className = 'code-block-wrapper';

  // Toolbar: language selector + run button
  const toolbar = document.createElement('div');
  toolbar.className = 'code-block-toolbar';
  toolbar.contentEditable = 'false';

  // Create language selector
  const select = document.createElement('select');
  select.className = 'code-block-language-selector';
  select.contentEditable = 'false';

  // Language options
  const languages = [
    { value: 'null', label: 'auto' },
    { value: 'javascript', label: 'JavaScript' },
    { value: 'typescript', label: 'TypeScript' },
    { value: 'python', label: 'Python' },
    { value: 'java', label: 'Java' },
    { value: 'cpp', label: 'C++' },
    { value: 'csharp', label: 'C#' },
    { value: 'html', label: 'HTML' },
    { value: 'css', label: 'CSS' },
    { value: 'sql', label: 'SQL' },
    { value: 'bash', label: 'Bash' },
    { value: 'json', label: 'JSON' },
    { value: 'markdown', label: 'Markdown' },
    { value: 'mermaid', label: 'Mermaid' },
  ];

  // Populate select
  languages.forEach(lang => {
    const option = document.createElement('option');
    option.value = lang.value;
    option.textContent = lang.label;
    select.appendChild(option);
  });

  // Set current language - safe access
  const currentLang = node?.attrs?.language || 'null';
  select.value = currentLang;

  // Run button (only visible for runnable languages)
  const runBtn = document.createElement('button');
  runBtn.className = 'code-run-btn';
  runBtn.type = 'button';
  runBtn.innerHTML = '▶ Ausführen';
  runBtn.title = 'Im Browser-Sandkasten ausführen (Worker/WASM, kein Server)';

  // Output panel
  const output = document.createElement('div');
  output.className = 'code-run-output';
  output.contentEditable = 'false';

  // Mermaid blocks show their diagram under the source. The module (and mermaid
  // behind it) is only fetched once a block really is mermaid.
  const diagram = document.createElement('div');
  diagram.className = 'mermaid-diagram';
  diagram.contentEditable = 'false';
  diagram.hidden = true;
  let drawTimer;
  let drawn = 0;
  let lastSource;
  const syncDiagram = (lang) => {
    clearTimeout(drawTimer);
    const mine = ++drawn;
    if (lang !== 'mermaid') {
      diagram.hidden = true;
      lastSource = null;
      return;
    }
    // Debounced: update() fires on every keystroke in the block. A newer call bumps
    // `drawn`, so a slow render for older text never overwrites the newer one.
    drawTimer = setTimeout(async () => {
      const source = code.textContent || '';
      if (!source.trim() || source === lastSource) return;
      let mod, svg, error;
      try {
        mod = await import('./mermaid-diagram.js');
        svg = await mod.renderMermaid(source);
      } catch (err) {
        error = err;
      }
      if (mine !== drawn) return;
      lastSource = source;
      diagram.classList.toggle('is-error', !!error);
      if (error) diagram.textContent = String(error.message || error).split('\n')[0];
      else mod.showDiagram(diagram, svg);
      diagram.hidden = false;
    }, 400);
  };
  syncDiagram(currentLang);

  const syncRunBtn = (lang) => {
    runBtn.classList.toggle('on', isRunnable(lang));
    if (!isRunnable(lang)) output.classList.remove('on');
  };
  syncRunBtn(currentLang);

  // Handle language change
  select.addEventListener('change', (e) => {
    const newLang = e.target.value === 'null' ? null : e.target.value;
    syncRunBtn(newLang);

    if (typeof getPos === 'function') {
      const pos = getPos();
      const current = view.state.doc.nodeAt(pos);
      const tr = view.state.tr.setNodeMarkup(pos, null, {
        ...((current || node)?.attrs || {}),
        language: newLang
      });
      view.dispatch(tr);
    }
  });

  // Create pre > code structure
  const pre = document.createElement('pre');
  const code = document.createElement('code');

  if (currentLang && currentLang !== 'null') {
    code.className = `language-${currentLang}`;
  }

  pre.appendChild(code);

  // --- Run handling ---------------------------------------------------

  let lastOutputText = '';

  const renderOutput = ({ status, statusClass = '', body = '', done = false, durationMs = null }) => {
    output.classList.add('on');
    const t = durationMs != null ? `<span class="t">${durationMs} ms</span>` : '';
    output.innerHTML = `
      <div class="code-run-status"><span class="${statusClass}">${status}</span>${t}</div>
      ${body ? `<pre class="code-run-body">${body}</pre>` : ''}
      ${done ? `
        <div class="code-run-actions">
          ${lastOutputText ? '<button data-act="adopt">⊕ In Notiz übernehmen</button>' : ''}
          <button data-act="close">Schließen</button>
        </div>` : ''}`;

    output.querySelector('[data-act="close"]')?.addEventListener('click', () => {
      output.classList.remove('on');
    });
    output.querySelector('[data-act="adopt"]')?.addEventListener('click', () => {
      adoptOutput();
    });
  };

  const esc = (s) => {
    const d = document.createElement('div');
    d.textContent = String(s == null ? '' : s);
    return d.innerHTML;
  };

  // Insert the output as a plain code block right below this one.
  const adoptOutput = () => {
    if (!lastOutputText || typeof getPos !== 'function') return;
    try {
      const pos = getPos();
      const current = view.state.doc.nodeAt(pos);
      if (!current) return;
      const insertAt = pos + current.nodeSize;
      const type = current.type; // same codeBlock type
      const content = view.state.schema.text(`# Output\n${lastOutputText}`);
      const outNode = type.create({ language: null }, content);
      view.dispatch(view.state.tr.insert(insertAt, outNode));
      output.classList.remove('on');
    } catch (err) {
      console.error('adoptOutput failed:', err);
    }
  };

  runBtn.addEventListener('click', async () => {
    const lang = select.value === 'null' ? null : select.value;
    const source = code.textContent || '';
    if (!source.trim() || !isRunnable(lang)) return;

    runBtn.disabled = true;
    lastOutputText = '';
    renderOutput({ status: 'Führe aus…' });

    const res = await runCode(lang, source, {
      onStatus: (msg) => renderOutput({ status: esc(msg) }),
    });

    const parts = [];
    if (res.logs && res.logs.length) parts.push(esc(res.logs.join('\n')));
    if (res.ok && res.result !== undefined) parts.push(`<span class="res">→ ${esc(res.result)}</span>`);
    if (!res.ok) parts.push(`<span style="color:${TERM.err}">${esc(res.error)}</span>`);

    lastOutputText = [
      ...(res.logs || []),
      ...(res.ok && res.result !== undefined ? [`→ ${res.result}`] : []),
      ...(!res.ok ? [`Fehler: ${res.error}`] : []),
    ].join('\n');

    renderOutput({
      status: res.ok ? '✓ Fertig' : '✗ Fehler',
      statusClass: res.ok ? 'ok' : 'err',
      body: parts.join('\n') || `<span style="color:${TERM.muted}">(kein Output)</span>`,
      done: true,
      durationMs: res.durationMs ?? null,
    });
    runBtn.disabled = false;
  });

  // Assemble
  toolbar.appendChild(select);
  toolbar.appendChild(runBtn);
  dom.appendChild(toolbar);
  dom.appendChild(pre);
  dom.appendChild(output);
  dom.appendChild(diagram);

  return {
    dom,
    contentDOM: code,
    update: (updatedNode) => {
      if (!updatedNode || updatedNode.type !== node.type) {
        return false;
      }

      // Update language - safe access
      const newLang = updatedNode?.attrs?.language || 'null';
      select.value = newLang;
      code.className = newLang && newLang !== 'null' ? `language-${newLang}` : '';
      syncRunBtn(newLang === 'null' ? null : newLang);
      syncDiagram(newLang);

      return true;
    },
    // The output panel and diagram are ours, not ProseMirror's — ignore mutations inside.
    // Zoom buttons and scrolling in the diagram are not the editor's business.
    stopEvent: (e) => diagram.contains(e.target),
    ignoreMutation: (m) => output.contains(m.target) || diagram.contains(m.target) || toolbar.contains(m.target),
    selectNode: () => {
      dom.classList.add('ProseMirror-selectednode');
    },
    deselectNode: () => {
      dom.classList.remove('ProseMirror-selectednode');
    }
  };
}
