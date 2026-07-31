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
  { id: "underline", label: "Unterstrichen", icon: "U" },
  { id: "strike", label: "Durchgestrichen", icon: "S" },
  { id: "paragraph", label: "Normaler Text", icon: "¶" },
  { id: "heading-1", label: "Überschrift 1", icon: "H1" },
  { id: "heading-2", label: "Überschrift 2", icon: "H2" },
  { id: "heading-3", label: "Überschrift 3", icon: "H3" },
  { id: "ordered-list", label: "Nummerierte Liste", icon: "1." },
  { id: "task-list", label: "Aufgabenliste", icon: "☑" },
  { id: "align-left", label: "Linksbündig", icon: "⬅" },
  { id: "align-center", label: "Zentriert", icon: "↔" },
  { id: "align-right", label: "Rechtsbündig", icon: "➡" },
  { id: "highlight", label: "Markieren", icon: "🖍" },
  { id: "link", label: "Link einfügen", icon: "🔗" },
  { id: "code-block", label: "Codeblock", icon: "</>" },
  { id: "table", label: "Tabelle einfügen", icon: "▦" },
  { id: "math", label: "Formel einfügen", icon: "∑" },
  { id: "image", label: "Bild einfügen", icon: "🖼" },
  { id: "video", label: "Video einfügen", icon: "🎬" },
  { id: "audio", label: "Audio einfügen", icon: "🎵" },
  { id: "pdf", label: "PDF einfügen", icon: "📄" },
  { id: "drawing", label: "Zeichnung einfügen", icon: "✏" },
  { id: "fullscreen", label: "Vollbild", icon: "⛶" },
  { id: "upload-files", label: "Dateien importieren", icon: "⬆" },
  { id: "new-session", label: "Neue Session", icon: "＋" },
  { id: "delete", label: "Notiz löschen", icon: "🗑" },
];

export function allActionIds() {
  return [...PRIMARY_ACTIONS, ...OVERFLOW_ACTIONS.map((a) => a.id)];
}
