/**
 * Custom Tiptap Audio Extension
 *
 * Supports inline audio playback for:
 * - .mp3, .wav, .aif, .aiff, .flac, .ogg, .aac, .m4a
 * - Native HTML5 audio player with controls
 */

import { Node, mergeAttributes } from '@tiptap/core';

export const Audio = Node.create({
  name: 'audio',

  group: 'block',

  draggable: true,

  addAttributes() {
    return {
      src: {
        default: null,
      },
      controls: {
        default: true,
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'audio[src]',
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    return ['audio', mergeAttributes(HTMLAttributes, {
      controls: true,
      style: 'max-width: 100%; border-radius: var(--radius-md); margin: 1rem 0;',
    })];
  },

  addCommands() {
    return {
      setAudio: (options) => ({ commands }) => {
        return commands.insertContent({
          type: this.name,
          attrs: options,
        });
      },
    };
  },
});

export default Audio;
