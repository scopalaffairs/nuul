/**
 * Whether a Tiptap editor's document has anything worth persisting.
 *
 * editor.getText() ignores non-text nodes, so an image/video/pdf/audio-only
 * note (no typed caption) looks empty to a plain text check even though it
 * has real content — that silently dropped saves for image-only notes.
 */
const MEDIA_NODE_TYPES = new Set(["image", "video", "pdf", "audio"]);

function containsMediaNode(node) {
  if (!node) return false;
  if (MEDIA_NODE_TYPES.has(node.type)) return true;
  return (node.content || []).some(containsMediaNode);
}

export function hasSavableContent(editor) {
  if (editor.getText().trim()) return true;
  return containsMediaNode(editor.getJSON());
}
