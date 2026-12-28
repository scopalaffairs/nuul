/**
 * Pure HTML builders for the conversation reader (Gespräche workspace). Item shapes: GET /api/conversations/{id}/dialog.
 * No DOM. Every message-derived string passes escapeHtml before it is wrapped
 * in markup.
 */
import { Marked } from "marked";
import DOMPurify from "dompurify";
import { t } from "../i18n.js";

export function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// GFM tables (the chat models' favourite), line breaks as in chat. Raw HTML in a
// message stays text; DOMPurify is the second guard on whatever marked emits.
const chatMarked = new Marked({
  gfm: true,
  breaks: true,
  renderer: {
    html({ text }) { return escapeHtml(text); },
    heading({ tokens, depth }) {
      // Keep the reader's heading scale: # → h2, ## → h3, ### and deeper → h4.
      const level = Math.min(depth + 1, 4);
      return `<h${level}>${this.parser.parseInline(tokens)}</h${level}>`;
    },
  },
});

export function formatMessageContent(text) {
  return DOMPurify.sanitize(chatMarked.parse(String(text ?? "")));
}

export function stepsLabel(item) {
  if (item.agent_id || item.label === "subagent") {
    const first = item.samples?.[0]?.summary;
    return first ? t("conversations.subagentWithSummary", { summary: first }) : t("conversations.subagent");
  }
  const tools = Object.entries(item.tools || {}).sort((a, b) => b[1] - a[1]);
  if (!tools.length) return t("conversations.stepsCount", { count: item.count });
  return t("conversations.toolSteps", { count: item.count, tools: tools.map(([n, c]) => `${n} ×${c}`).join(", ") });
}

const fmtStamp = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

export function renderTurn(item) {
  const human = item.kind === "human" || item.role === "user";
  const d = item.created_at ? new Date(item.created_at) : null;
  const when = d && !Number.isNaN(d.getTime()) ? fmtStamp.format(d) : "";
  return `<article class="conv-turn conv-turn--${human ? "human" : "assistant"}" data-message-id="${escapeHtml(item.message_id)}">
  <header class="conv-turn-head"><span class="conv-turn-who">${human ? t("conversations.you") : t("conversations.assistant")}</span><span class="conv-turn-time">${escapeHtml(when)}</span><button type="button" class="conv-turn-edit">${t("conversations.openInWriter")}</button></header>
  <div class="conv-turn-body">${formatMessageContent(item.content || "")}</div>
</article>`;
}

export function renderSteps(item) {
  return `<button type="button" class="conv-steps" data-first="${escapeHtml(item.first_message_id)}" data-agent="${escapeHtml(item.agent_id || "")}" aria-expanded="false">▸ ${escapeHtml(stepsLabel(item))}</button>`;
}

export function renderDialog(items) {
  return (items || []).map((it) => (it.type === "steps" ? renderSteps(it) : renderTurn(it))).join("");
}
