/**
 * Pure helpers for the conversation modal's table-of-contents sidebar.
 * No DOM — safe to unit test in plain node.
 */

export function previewText(content, maxLen = 70) {
  if (!content) return "";

  const stripped = content
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/\*(.+?)\*/g, "$1")
    .replace(/\s+/g, " ")
    .trim();

  if (stripped.length <= maxLen) return stripped;
  return `${stripped.slice(0, maxLen).trimEnd()}…`;
}

export function formatTocTimestamp(createdAt) {
  if (!createdAt) return "";

  const date = new Date(createdAt);
  if (Number.isNaN(date.getTime())) return "";

  return date.toLocaleString("de-DE", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
