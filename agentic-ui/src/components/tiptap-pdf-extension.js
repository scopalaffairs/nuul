/**
 * Custom Tiptap PDF Extension
 *
 * Clickable PDF card that works in edit mode
 * Shows styled preview with filename and "Open" button
 */

import { Node, mergeAttributes } from '@tiptap/core';

export const PDF = Node.create({
  name: 'pdf',

  group: 'block',

  draggable: true,

  addAttributes() {
    return {
      src: {
        default: null,
      },
      filename: {
        default: 'document.pdf',
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'div[data-type="pdf"]',
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    const { src, filename } = HTMLAttributes;

    return ['div', {
      'data-type': 'pdf',
      'class': 'pdf-preview',
      'style': 'padding: 1rem; background: rgba(59, 130, 246, 0.1); border: 2px solid rgba(59, 130, 246, 0.3); border-radius: 8px; margin: 1rem 0; cursor: pointer;',
    }, [
      ['div', {
        'style': 'display: flex; align-items: center; gap: 0.75rem;',
      }, [
        ['div', { 'style': 'font-size: 2rem;' }, '📄'],
        ['div', { 'style': 'flex: 1;' }, [
          ['div', {
            'style': 'font-weight: 600; color: #3b82f6; margin-bottom: 0.25rem;',
          }, filename],
          ['div', {
            'style': 'font-size: 0.875rem; color: #94a3b8;',
          }, 'PDF-Dokument'],
        ]],
        ['div', {
          'class': 'pdf-open-button',
          'style': 'padding: 0.5rem 1rem; background: #3b82f6; color: white; border-radius: 6px; font-weight: 500; white-space: nowrap;',
          'data-url': src,
        }, '📖 Öffnen'],
      ]],
    ]];
  },

  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement('div');
      dom.setAttribute('data-type', 'pdf');
      dom.className = 'pdf-preview';
      dom.style.cssText = 'padding: 1rem; background: rgba(59, 130, 246, 0.1); border: 2px solid rgba(59, 130, 246, 0.3); border-radius: 8px; margin: 1rem 0; cursor: pointer;';

      const container = document.createElement('div');
      container.style.cssText = 'display: flex; align-items: center; gap: 0.75rem;';

      const icon = document.createElement('div');
      icon.style.cssText = 'font-size: 2rem;';
      icon.textContent = '📄';

      const info = document.createElement('div');
      info.style.cssText = 'flex: 1;';

      const filenameDiv = document.createElement('div');
      filenameDiv.style.cssText = 'font-weight: 600; color: #3b82f6; margin-bottom: 0.25rem;';
      filenameDiv.textContent = node.attrs.filename;

      const typeDiv = document.createElement('div');
      typeDiv.style.cssText = 'font-size: 0.875rem; color: #94a3b8;';
      typeDiv.textContent = 'PDF-Dokument';

      const button = document.createElement('div');
      button.className = 'pdf-open-button';
      button.style.cssText = 'padding: 0.5rem 1rem; background: #3b82f6; color: white; border-radius: 6px; font-weight: 500; white-space: nowrap;';
      button.textContent = '📖 Öffnen';

      info.appendChild(filenameDiv);
      info.appendChild(typeDiv);

      container.appendChild(icon);
      container.appendChild(info);
      container.appendChild(button);

      dom.appendChild(container);

      // Make clickable in edit mode
      dom.addEventListener('click', (e) => {
        e.preventDefault();
        window.open(node.attrs.src, '_blank', 'noopener,noreferrer');
      });

      return {
        dom,
      };
    };
  },

  addCommands() {
    return {
      setPDF: (options) => ({ commands }) => {
        return commands.insertContent({
          type: this.name,
          attrs: options,
        });
      },
    };
  },
});

export default PDF;
