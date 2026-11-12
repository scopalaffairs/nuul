/**
 * Pure HTML builders for the conversation reader (Gespräche workspace). Item shapes: GET /api/conversations/{id}/dialog.
 * No DOM. Every message-derived string passes escapeHtml before it is wrapped
 * in markup.
 */

export function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export function formatMessageContent(text) {
  return escapeHtml(text)
    .replace(/^### (.+)$/gm, "<h4>$1</h4>")
    .replace(/^## (.+)$/gm, "<h3>$1</h3>")
    .replace(/^# (.+)$/gm, "<h2>$1</h2>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/\n/g, "<br>");
}

export function stepsLabel(item) {
  if (item.agent_id || item.label === "subagent") {
    const first = item.samples?.[0]?.summary;
    return first ? `Subagent · ${first}` : "Subagent";
  }
  const tools = Object.entries(item.tools || {}).sort((a, b) => b[1] - a[1]);
  if (!tools.length) return `${item.count} Schritte`;
  return `${item.count} Tool-Schritte (${tools.map(([n, c]) => `${n} ×${c}`).join(", ")})`;
}

const fmtStamp = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

export function renderTurn(item) {
  const human = item.kind === "human" || item.role === "user";
  const d = item.created_at ? new Date(item.created_at) : null;
  const when = d && !Number.isNaN(d.getTime()) ? fmtStamp.format(d) : "";
  return `<article class="conv-turn conv-turn--${human ? "human" : "assistant"}" data-message-id="${escapeHtml(item.message_id)}">
  <header class="conv-turn-head"><span class="conv-turn-who">${human ? "Du" : "Assistant"}</span><span class="conv-turn-time">${escapeHtml(when)}</span><button type="button" class="conv-turn-edit">Im Writer öffnen</button></header>
  <div class="conv-turn-body">${formatMessageContent(item.content || "")}</div>
</article>`;
}

export function renderSteps(item) {
  return `<button type="button" class="conv-steps" data-first="${escapeHtml(item.first_message_id)}" data-agent="${escapeHtml(item.agent_id || "")}" aria-expanded="false">▸ ${escapeHtml(stepsLabel(item))}</button>`;
}

export function renderDialog(items) {
  return (items || []).map((it) => (it.type === "steps" ? renderSteps(it) : renderTurn(it))).join("");
}
