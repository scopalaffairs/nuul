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

import { t } from "../i18n.js";

export const PRIMARY_ACTIONS = ["save"];

export const OVERFLOW_ACTIONS = [
  { id: "undo", label: t("shell.undo"), iconName: "rotate-left" },
  { id: "redo", label: t("shell.redo"), iconName: "rotate-right" },
  { id: "bold", label: t("shell.bold"), iconName: "bold" },
  { id: "italic", label: t("shell.italic"), iconName: "italic" },
  { id: "bullet-list", label: t("shell.bulletList"), iconName: "list-ul" },
  { id: "underline", label: t("shell.underline"), iconName: "underline" },
  { id: "strike", label: t("shell.strikethrough"), iconName: "strikethrough" },
  { id: "paragraph", label: t("shell.normalText"), iconName: "file-lines" },
  { id: "heading-1", label: t("shell.heading1"), iconName: "heading" },
  { id: "heading-2", label: t("shell.heading2"), iconName: "heading" },
  { id: "heading-3", label: t("shell.heading3"), iconName: "heading" },
  { id: "ordered-list", label: t("shell.orderedList"), iconName: "list-ol" },
  { id: "task-list", label: t("shell.taskList"), iconName: "list-check" },
  { id: "align-left", label: t("shell.alignLeft"), iconName: "align-left" },
  { id: "align-center", label: t("shell.alignCenter"), iconName: "align-center" },
  { id: "align-right", label: t("shell.alignRight"), iconName: "align-right" },
  { id: "highlight", label: t("shell.highlight"), iconName: "highlighter" },
  { id: "link", label: t("shell.insertLink"), iconName: "link" },
  { id: "code-block", label: t("shell.codeBlock"), iconName: "code" },
  { id: "table", label: t("shell.insertTable"), iconName: "table" },
  { id: "math", label: t("shell.insertFormula"), iconName: "square-root-variable" },
  { id: "image", label: t("shell.insertImage"), iconName: "image" },
  { id: "video", label: t("shell.insertVideo"), iconName: "video" },
  { id: "audio", label: t("shell.insertAudio"), iconName: "music" },
  { id: "pdf", label: t("shell.insertPdf"), iconName: "file-pdf" },
  { id: "drawing", label: t("shell.insertDrawing"), iconName: "pencil" },
  { id: "export-markdown", label: t("shell.exportMarkdown"), iconName: "file-arrow-down" },
  { id: "upload-files", label: t("shell.importFiles"), iconName: "file-arrow-up" },
  { id: "new-session", label: t("shell.newSession"), iconName: "file-circle-plus" },
];

export function allActionIds() {
  return [...PRIMARY_ACTIONS, ...OVERFLOW_ACTIONS.map((a) => a.id)];
}
