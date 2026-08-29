/**
 * Toolbar action inventory.
 *
 * The phone toolbar shows six primary actions; everything else the TOOLBAR's
 * delegation handler (setupToolbar / handleToolbarAction in focus-writer.js)
 * can dispatch moves into an overflow sheet. Kept in its own module so a test
 * can prove no action reachable from the toolbar becomes unreachable on phone.
 *
 * Note: "lookup" is deliberately absent from both lists below. It is handled
 * exclusively by the BUBBLE MENU's delegation handler (setupBubbleMenu, a
 * separate switch around focus-writer.js:562) and is not a case in the
 * toolbar's switch — it only fires on a text selection, so it has no toolbar
 * button and no place in a toolbar overflow sheet.
 *
 * PRIMARY_ACTIONS is restricted to actions whose button is a direct,
 * standalone `.toolbar-btn` in the markup — never one nested inside a
 * `.dropdown-menu` (heading/color/insert dropdowns). A `.dropdown-menu` is
 * `display: none` until opened, so an ancestor with `display: none` can't be
 * un-hidden by giving its descendant `display: inline-flex` — CSS has no way
 * to reveal a box whose parent box doesn't render. Concretely this ruled out
 * "link", which only exists as a `data-action="link"` button inside the
 * Insert dropdown's `.dropdown-menu`; it stays reachable from the phone
 * toolbar via the overflow sheet (and, when text is selected, the bubble
 * menu) instead of being a bare toolbar button. "redo" pairs naturally with
 * "undo" and has a standalone button, so it takes the sixth slot.
 */

export const PRIMARY_ACTIONS = ["undo", "redo", "bold", "italic", "bullet-list", "save"];

export const OVERFLOW_ACTIONS = [
  { id: "underline", label: "Unterstrichen", iconName: "underline" },
  { id: "strike", label: "Durchgestrichen", iconName: "strikethrough" },
  { id: "paragraph", label: "Normaler Text", iconName: "file-lines" },
  { id: "heading-1", label: "Überschrift 1", iconName: "heading" },
  { id: "heading-2", label: "Überschrift 2", iconName: "heading" },
  { id: "heading-3", label: "Überschrift 3", iconName: "heading" },
  { id: "ordered-list", label: "Nummerierte Liste", iconName: "list-ol" },
  { id: "task-list", label: "Aufgabenliste", iconName: "list-check" },
  { id: "align-left", label: "Linksbündig", iconName: "align-left" },
  { id: "align-center", label: "Zentriert", iconName: "align-center" },
  { id: "align-right", label: "Rechtsbündig", iconName: "align-right" },
  { id: "highlight", label: "Markieren", iconName: "highlighter" },
  { id: "link", label: "Link einfügen", iconName: "link" },
  { id: "code-block", label: "Codeblock", iconName: "code" },
  { id: "table", label: "Tabelle einfügen", iconName: "table" },
  { id: "math", label: "Formel einfügen", iconName: "square-root-variable" },
  { id: "image", label: "Bild einfügen", iconName: "image" },
  { id: "video", label: "Video einfügen", iconName: "video" },
  { id: "audio", label: "Audio einfügen", iconName: "music" },
  { id: "pdf", label: "PDF einfügen", iconName: "file-pdf" },
  { id: "drawing", label: "Zeichnung einfügen", iconName: "pencil" },
  { id: "upload-files", label: "Dateien importieren", iconName: "file-arrow-up" },
  { id: "new-session", label: "Neue Session", iconName: "file-circle-plus" },
];

export function allActionIds() {
  return [...PRIMARY_ACTIONS, ...OVERFLOW_ACTIONS.map((a) => a.id)];
}
