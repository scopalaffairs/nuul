/**
 * Toolbar action inventory.
 *
 * The phone toolbar keeps only Save beside the permanent three-button note
 * navigation and the overflow trigger; everything else the TOOLBAR's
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
 * The three navigation controls bypass this inventory because they are app
 * chrome, not editing actions. Five controls total (back, forward, new
 * session, save, overflow) fit a 320px viewport at the 44px touch minimum.
 */

export const PRIMARY_ACTIONS = ["save"];

export const OVERFLOW_ACTIONS = [
  { id: "undo", label: "Rückgängig", iconName: "rotate-left" },
  { id: "redo", label: "Wiederholen", iconName: "rotate-right" },
  { id: "bold", label: "Fett", iconName: "bold" },
  { id: "italic", label: "Kursiv", iconName: "italic" },
  { id: "bullet-list", label: "Aufzählung", iconName: "list-ul" },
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
  { id: "focus-fullscreen", label: "Full Focus", iconName: "expand" },
  { id: "export-markdown", label: "Als Markdown exportieren", iconName: "file-arrow-down" },
  { id: "upload-files", label: "Dateien importieren", iconName: "file-arrow-up" },
  { id: "new-session", label: "Neue Session", iconName: "file-circle-plus" },
];

export function allActionIds() {
  return [...PRIMARY_ACTIONS, ...OVERFLOW_ACTIONS.map((a) => a.id)];
}
