/**
 * Custom Tiptap Video Extension
 *
 * Supports inline video playback for:
 * - .mp4, .webm, .mov, .ogg
 * - Auto-detects video URLs
 * - Native HTML5 video player
 */

import { Node, mergeAttributes } from '@tiptap/core';

export const Video = Node.create({
  name: 'video',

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
      width: {
        default: '100%',
      },
      height: {
        default: 'auto',
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'video[src]',
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    return ['video', mergeAttributes(HTMLAttributes, {
      controls: true,
      style: 'max-width: 100%; height: auto; border-radius: var(--radius-md);',
    })];
  },

  addCommands() {
    return {
      setVideo: (options) => ({ commands }) => {
        return commands.insertContent({
          type: this.name,
          attrs: options,
        });
      },
    };
  },
});

export default Video;
