/**
 * Custom Tiptap Iframe Extension
 *
 * Supports inline iframe embeds for:
 * - PDFs (via browser PDF viewer)
 * - Other embeddable content
 * - Configurable width/height
 */

import { Node, mergeAttributes } from '@tiptap/core';

export const Iframe = Node.create({
  name: 'iframe',

  group: 'block',

  draggable: true,

  addAttributes() {
    return {
      src: {
        default: null,
      },
      width: {
        default: '100%',
      },
      height: {
        default: '500px',
      },
      frameborder: {
        default: '0',
      },
      allowfullscreen: {
        default: 'true',
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'iframe[src]',
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    return ['iframe', mergeAttributes(HTMLAttributes, {
      style: 'max-width: 100%; border-radius: var(--radius-md); border: 1px solid rgba(255,255,255,0.1);',
      sandbox: 'allow-same-origin allow-scripts allow-popups allow-forms',
    })];
  },

  addCommands() {
    return {
      setIframe: (options) => ({ commands }) => {
        return commands.insertContent({
          type: this.name,
          attrs: options,
        });
      },
    };
  },
});

export default Iframe;
