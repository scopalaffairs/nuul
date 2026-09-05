/**
 * Filename derivation and download for "Als Markdown exportieren".
 *
 * deriveExportFilename is pure (no DOM) so it can be unit tested without a
 * browser; downloadMarkdownFile is the DOM-side-effecting half that actually
 * triggers the save.
 */

const HEADING_MARKER = /^#{1,6}\s+/;
const ILLEGAL_FILENAME_CHARS = /[/\\:*?"<>|\x00-\x1f]/g;

function formatDateFallback(fallbackDate) {
  return `${fallbackDate.toISOString().split("T")[0]}.md`;
}

function firstNonEmptyLine(content) {
  return (content || "").split("\n").find((line) => line.trim().length > 0) || null;
}

function sanitizeTitleToFilename(line) {
  return line
    .replace(ILLEGAL_FILENAME_CHARS, "")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/ /g, "-");
}

/**
 * Derives a `.md` filename from a note's content: a short, non-sentence
 * first line becomes the title; anything else (long prose, a line ending in
 * `.`/`!`/`?`, or no content at all) falls back to the note's date.
 */
export function deriveExportFilename(content, fallbackDate) {
  const rawLine = firstNonEmptyLine(content);
  if (!rawLine) return formatDateFallback(fallbackDate);

  const stripped = rawLine.trim().replace(HEADING_MARKER, "").trim();
  if (!stripped) return formatDateFallback(fallbackDate);

  const lastChar = stripped[stripped.length - 1];
  const isTitle = stripped.length <= 60 && !".!?".includes(lastChar);
  if (!isTitle) return formatDateFallback(fallbackDate);

  const sanitized = sanitizeTitleToFilename(stripped);
  if (!sanitized) return formatDateFallback(fallbackDate);

  return `${sanitized}.md`;
}

/**
 * Triggers a client-side download of `content` as `filename`. The anchor is
 * transient — created, clicked, and removed in one tick — and the object URL
 * is revoked immediately after, since the browser has already read the Blob
 * synchronously during click().
 */
export function downloadMarkdownFile(filename, content) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
