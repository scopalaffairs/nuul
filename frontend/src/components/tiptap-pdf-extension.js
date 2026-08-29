/**
 * Custom Tiptap PDF Extension
 *
 * Clickable PDF card that works in edit mode
 * Shows styled preview with filename and "Open" button
 */

import { Node, mergeAttributes } from '@tiptap/core';
import { icon as iconMarkup } from '../assets/icons.js';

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
        getAttrs: (element) => {
          return {
            src: element.getAttribute('data-src'),
            filename: element.getAttribute('data-filename'),
          };
        },
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    const { src, filename } = HTMLAttributes;

    // Simple structure for Markdown serialization (no nested arrays!)
    // addNodeView() handles the rich display
    return [
      'div',
      {
        'data-type': 'pdf',
        'data-src': src,
        'data-filename': filename,
      },
      `PDF: ${filename || 'PDF'}`,
    ];
  },

  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement('div');
      dom.setAttribute('data-type', 'pdf');
      dom.className = 'pdf-preview';
      dom.style.cssText = 'padding: 1rem; background: rgba(var(--accent-rgb), 0.1); border: 2px solid rgba(var(--accent-rgb), 0.3); border-radius: 8px; margin: 1rem 0; cursor: pointer;';

      const container = document.createElement('div');
      container.style.cssText = 'display: flex; align-items: center; gap: 0.75rem;';

      const iconEl = document.createElement('div');
      iconEl.style.cssText = 'display:flex; color:var(--text-primary);';
      iconEl.innerHTML = iconMarkup('file-pdf', { size: 28 });

      const info = document.createElement('div');
      info.style.cssText = 'flex: 1;';

      const filenameDiv = document.createElement('div');
      filenameDiv.style.cssText = 'font-weight: 600; color: var(--accent-blue); margin-bottom: 0.25rem;';
      filenameDiv.textContent = node.attrs.filename;

      const typeDiv = document.createElement('div');
      typeDiv.style.cssText = 'font-size: 0.875rem; color: var(--accent-blue-light);';
      typeDiv.textContent = 'PDF-Dokument';

      const button = document.createElement('div');
      button.className = 'pdf-open-button';
      button.style.cssText = 'padding: 0.5rem 1rem; background: var(--accent-blue); color: white; border-radius: 6px; font-weight: 500; white-space: nowrap;';
      button.textContent = 'Öffnen';

      info.appendChild(filenameDiv);
      info.appendChild(typeDiv);

      container.appendChild(iconEl);
      container.appendChild(info);
      container.appendChild(button);

      dom.appendChild(container);

      // Make clickable in edit mode
      dom.addEventListener('click', (e) => {
        e.preventDefault();

        // Construct absolute URL
        let pdfUrl = node.attrs.src;

        // If URL is relative (starts with /), prepend the API base
        if (pdfUrl && pdfUrl.startsWith('/')) {
          const API_BASE = window.location.hostname === 'localhost'
            ? 'http://localhost:8000'
            : '';
          pdfUrl = `${API_BASE}${pdfUrl}`;
        }

        window.open(pdfUrl, '_blank', 'noopener,noreferrer');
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
