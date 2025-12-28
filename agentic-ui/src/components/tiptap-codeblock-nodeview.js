/**
 * Simple Code Block NodeView with Language Selector
 * Simplified implementation for stability
 */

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

  // Create wrapper
  const dom = document.createElement('div');
  dom.className = 'code-block-wrapper';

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

  // Handle language change
  select.addEventListener('change', (e) => {
    const newLang = e.target.value === 'null' ? null : e.target.value;

    if (typeof getPos === 'function') {
      const pos = getPos();
      const tr = view.state.tr.setNodeMarkup(pos, null, {
        ...(node?.attrs || {}),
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

  // Assemble
  dom.appendChild(select);
  dom.appendChild(pre);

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

      return true;
    },
    selectNode: () => {
      dom.classList.add('ProseMirror-selectednode');
    },
    deselectNode: () => {
      dom.classList.remove('ProseMirror-selectednode');
    }
  };
}
