// Erinnert: for the paragraph marked in the editor, the earlier passages from the
// user's own corpus, verbatim. Lazy: reached only through the bubble menu's
// "Erinnern" button, so none of this is on the boot path.
//
// It lives inside the Kontext instrument, above the per-note associations, because
// it answers a different question: not "what relates to this note" but "what did I
// already say about this passage". It never writes text of its own into the note;
// "Zitieren" inserts the stored passage as a quote with a link to its source.
import { icon } from "../assets/icons.js";
import { resolveApiBase } from "../config/app-config.js";
import toast from "../utils/toast.js";
import { t } from "../i18n.js";

const MIN_CHARS = 20;
const CLAMP_CHARS = 420;
const FAMILY = {
  chatgpt: "ChatGPT",
  llm: "Claude",
  bulk: t("graph.recallFamilyDocument"),
  focus: t("graph.recallFamilyNote"),
  session: t("graph.recallFamilyNote"),
};

let state = null;
let request = null;

function escapeHtml(value) {
  const node = document.createElement("div");
  node.textContent = value ?? "";
  return node.innerHTML;
}

function germanDate(iso) {
  const [year, month, day] = (iso || "").split("-");
  return day ? `${day}.${month}.${year}` : t("graph.recallNoDate");
}

function marked(passage, words) {
  let html = escapeHtml(passage);
  for (const word of words) {
    html = html.replace(new RegExp(`(${word})`, "gi"), "<mark>$1</mark>");
  }
  return html;
}

function reasons(hit) {
  const chips = [];
  if (hit.similarity != null) chips.push(t("graph.recallSimilarityPct", { pct: Math.round(hit.similarity * 100) }));
  if (hit.words.length) chips.push(t("graph.recallMentions", { words: hit.words.slice(0, 3).join(", ") }));
  return chips.map((chip) => `<span class="tag">${escapeHtml(chip)}</span>`).join("");
}

function renderHit(hit) {
  const source = [FAMILY[hit.family] || hit.family, hit.title].filter(Boolean).join(" · ");
  const date = hit.date_reliable ? germanDate(hit.date) : t("graph.recallDateUncertain");
  const long = hit.passage.length > CLAMP_CHARS;
  return `
    <article class="context-item recall-item" data-id="${hit.message_id}">
      <div class="recall-meta">${escapeHtml(date)} · ${escapeHtml(source)}${hit.truncated ? ` · ${escapeHtml(t("graph.recallExcerpt"))}` : ""}</div>
      <div class="item-tags">${reasons(hit)}</div>
      <p class="recall-passage${long ? " is-clamped" : ""}">${marked(hit.passage, hit.words)}</p>
      <div class="item-actions">
        ${long ? `<button type="button" class="item-action-btn" data-recall="more" aria-expanded="false">${escapeHtml(t("graph.recallShowFull"))}</button>` : ""}
        <button type="button" class="item-action-btn" data-recall="quote">${escapeHtml(t("graph.recallQuote"))}</button>
        <button type="button" class="item-action-btn" data-recall="conversation">${escapeHtml(t("graph.recallShowInConversation"))}</button>
        <button type="button" class="item-action-btn" data-recall="open">${escapeHtml(t("graph.recallOpenAsNote"))}</button>
      </div>
    </article>`;
}

function renderGroup(title, iconName, hits) {
  if (!hits.length) return "";
  return `
    <div class="recall-group">
      <h5>${icon(iconName)}<span>${title}</span> <span class="recall-count">${hits.length}</span></h5>
      ${hits.map(renderHit).join("")}
    </div>`;
}

function legNote(legs) {
  if (legs.similar?.startsWith("failed")) {
    return t("graph.recallSimilarityFailed");
  }
  if (legs.mentions?.startsWith("failed")) {
    return t("graph.recallWordSearchFailed");
  }
  return "";
}

function renderBody() {
  if (state.status === "loading") {
    return `<div class="context-loading"><div class="loading-spinner"></div><p>${escapeHtml(t("graph.recallSearching"))}</p></div>`;
  }
  if (state.status === "error") {
    return `<div class="context-error"><p>${escapeHtml(t("graph.recallFailed", { error: state.error }))}</p>
      <button type="button" class="item-action-btn" data-recall="retry">${escapeHtml(t("graph.recallRetry"))}</button></div>`;
  }
  const { own, assistant, legs } = state.data;
  const note = legNote(legs);
  const groups = renderGroup(t("graph.recallFromYou"), "user", own) + renderGroup(t("graph.recallFromAssistant"), "robot", assistant);
  return `
    ${note ? `<p class="recall-note" role="status">${note}</p>` : ""}
    ${groups || `<div class="context-empty"><p>${escapeHtml(t("graph.recallEmpty"))}</p></div>`}`;
}

function render() {
  const host = document.getElementById("contextRecall");
  if (!host || !state) return;
  const excerpt = state.text.length > 160 ? `${state.text.slice(0, 160)} …` : state.text;
  host.hidden = false;
  host.innerHTML = `
    <div class="recall-head">
      <h4>${escapeHtml(t("graph.recallTitle"))}</h4>
      <button type="button" class="refresh-btn" data-recall="close" aria-label="${escapeHtml(t("graph.recallCloseAria"))}" title="${escapeHtml(t("graph.recallCloseTitle"))}">${icon("xmark")}</button>
    </div>
    <blockquote class="recall-query">${escapeHtml(excerpt)}</blockquote>
    ${renderBody()}`;
}

function close() {
  request?.abort();
  state = null;
  const host = document.getElementById("contextRecall");
  if (host) {
    host.hidden = true;
    host.innerHTML = "";
  }
}

function hitById(id) {
  return [...state.data.own, ...state.data.assistant].find((hit) => hit.message_id === id);
}

// The stored passage goes in as a quote after the marked block, followed by a link to
// its source in the same form a backlink uses, so saving records the connection.
export function quoteIntoNote(editor, hit, insertAt) {
  const paragraphs = hit.passage.split(/\n\s*\n/).map((part) => part.trim()).filter(Boolean);
  const label = `↗ ${String(hit.title || t("graph.recallSourceFallback")).slice(0, 40)}${hit.date_reliable ? `, ${germanDate(hit.date)}` : ""}`;
  editor.chain().focus().insertContentAt(insertAt, [
    {
      type: "blockquote",
      content: paragraphs.map((part) => ({ type: "paragraph", content: [{ type: "text", text: part }] })),
    },
    {
      type: "paragraph",
      content: [{ type: "text", text: label, marks: [{ type: "link", attrs: { href: `#note/${hit.message_id}` } }] }],
    },
  ]).run();
}

function onClick(event) {
  const action = event.target.closest("[data-recall]")?.dataset.recall;
  if (!action || !state) return;
  if (action === "close") return close();
  if (action === "retry") return load();
  const item = event.target.closest(".recall-item");
  const hit = item && hitById(item.dataset.id);
  if (!hit) return;
  if (action === "more") {
    const clamped = item.querySelector(".recall-passage").classList.toggle("is-clamped");
    event.target.textContent = clamped ? t("graph.recallShowFull") : t("graph.recallCollapse");
    event.target.setAttribute("aria-expanded", String(!clamped));
  } else if (action === "quote") {
    quoteIntoNote(state.editor, hit, state.insertAt);
    toast.success(t("graph.recallQuoteInserted"));
  } else if (action === "conversation") {
    window.app?.handleContextItemClick("conversation", hit.message_id);
  } else if (action === "open") {
    window.app?.handleContextItemClick("note", hit.message_id);
  }
}

function onNoteChange() {
  // An unsaved note gets its id on first save; that is still the same note.
  if (state?.noteId && window.app?.currentEditingNoteId !== state.noteId) close();
}

function mount() {
  let host = document.getElementById("contextRecall");
  if (!host) {
    host = document.createElement("section");
    host.id = "contextRecall";
    host.className = "recall";
    host.setAttribute("aria-label", t("graph.recallTitle"));
    document.getElementById("contextContent")?.before(host);
    host.addEventListener("click", onClick);
    window.addEventListener("agentic:note-current", onNoteChange);
  }
  return host;
}

async function load() {
  request?.abort();
  request = new AbortController();
  state.status = "loading";
  render();
  const mine = state;
  try {
    const response = await fetch(`${resolveApiBase()}/api/recall`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: mine.text.slice(0, 8000), source_message_id: mine.noteId, limit: 8 }),
      signal: request.signal,
    });
    if (!response.ok) throw new Error(t("graph.recallServerError", { status: response.status }));
    mine.data = await response.json();
    mine.status = "done";
  } catch (error) {
    if (error.name === "AbortError") return;
    mine.status = "error";
    mine.error = error.message;
  }
  if (state === mine) render();
}

export async function recallSelection(writer) {
  const { from, to, empty, $to } = writer.editor.state.selection;
  const text = empty ? "" : writer.editor.state.doc.textBetween(from, to, "\n\n").trim();
  if (text.length < MIN_CHARS) {
    toast.warning(t("graph.recallSelectSentence"));
    return;
  }
  const app = window.app;
  app?.setRightInstrument?.("context");
  if (app?.root && app.root.getAttribute("data-panel-open") !== "context") app._togglePanel("context");
  mount();
  state = {
    text,
    noteId: app?.currentEditingNoteId || null,
    editor: writer.editor,
    insertAt: $to.after(),
    status: "loading",
  };
  await load();
}
