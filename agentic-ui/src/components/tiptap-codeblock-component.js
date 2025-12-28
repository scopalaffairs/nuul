/**
 * Custom Code Block Node View with Language Selector
 * Based on TipTap React example, implemented in Vanilla JS
 */

export class CodeBlockComponent {
  constructor(node, view, getPos, decorations, extension) {
    if (!node) {
      console.error('CodeBlockComponent: node is undefined');
      throw new Error('CodeBlockComponent requires a node');
    }

    this.node = node;
    this.view = view;
    this.getPos = getPos;
    this.extension = extension;

    // Create DOM structure
    this.dom = this.createDOM();
    this.contentDOM = this.dom.querySelector('code');
  }

  createDOM() {
    // Wrapper
    const wrapper = document.createElement('div');
    wrapper.className = 'code-block-wrapper';

    // Language selector
    const select = document.createElement('select');
    select.className = 'code-block-language-selector';
    select.contentEditable = 'false';

    // Add "auto" option
    const autoOption = document.createElement('option');
    autoOption.value = 'null';
    autoOption.textContent = 'auto';
    select.appendChild(autoOption);

    // Add divider
    const divider = document.createElement('option');
    divider.disabled = true;
    divider.textContent = '—';
    select.appendChild(divider);

    // Add all registered languages
    const languages = [
      'javascript',
      'typescript',
      'python',
      'java',
      'cpp',
      'csharp',
      'html',
      'xml',
      'css',
      'sql',
      'bash',
      'shell',
      'json',
      'markdown',
      'php',
      'ruby',
      'go',
      'rust',
      'swift',
      'kotlin',
    ];

    languages.forEach((lang) => {
      const option = document.createElement('option');
      option.value = lang;
      option.textContent = lang;
      select.appendChild(option);
    });

    // Set current language
    const currentLang = this.node?.attrs?.language || 'null';
    select.value = currentLang;

    // Handle language change
    select.addEventListener('change', (e) => {
      const newLang = e.target.value === 'null' ? null : e.target.value;
      this.updateAttributes({ language: newLang });
    });

    // Create pre/code structure
    const pre = document.createElement('pre');
    const code = document.createElement('code');

    if (currentLang && currentLang !== 'null') {
      code.className = `language-${currentLang}`;
    }

    pre.appendChild(code);

    // Assemble
    wrapper.appendChild(select);
    wrapper.appendChild(pre);

    return wrapper;
  }

  updateAttributes(attrs) {
    if (typeof this.getPos === 'function') {
      const pos = this.getPos();
      this.view.dispatch(
        this.view.state.tr.setNodeMarkup(pos, null, {
          ...this.node.attrs,
          ...attrs,
        })
      );
    }
  }

  update(node) {
    if (node.type !== this.node.type) {
      return false;
    }

    this.node = node;

    // Update language in selector and code element
    const select = this.dom.querySelector('select');
    const code = this.dom.querySelector('code');
    const currentLang = node.attrs.language || 'null';

    select.value = currentLang;

    // Update code class
    code.className = currentLang && currentLang !== 'null'
      ? `language-${currentLang}`
      : '';

    return true;
  }

  destroy() {
    // Cleanup if needed
  }

  selectNode() {
    this.dom.classList.add('ProseMirror-selectednode');
  }

  deselectNode() {
    this.dom.classList.remove('ProseMirror-selectednode');
  }
}
