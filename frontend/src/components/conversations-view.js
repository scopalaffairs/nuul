/**
 * ConversationsView — "Gespräche": synced and imported sessions as titled,
 * chronological conversations with tool steps collapsed.
 *
 * Data: GET /api/conversations/overview (list), /{id}/dialog (paged reader, forward
 * with `offset`, backward with `before`), /at/{messageId}/dialog (the page that starts
 * at a message), /{id}/steps (one collapsed group, fetched on first expand).
 * Variable-height turns do not fit VirtualList, so the DOM grows only when the
 * user presses "Mehr laden" or "Frühere Beiträge". Message text is only ever
 * rendered through conversation-render.js, which escapes first.
 *
 * Reader state is one object per opened conversation, `_current`
 * { id, start, end, from }; its identity is the stale-response token. `start` / `end`
 * are item indices of the loaded window (end null = loaded to the end), `from` says
 * what the back arrow returns to: "list" or "writer".
 */
import { escapeHtml, formatMessageContent, renderDialog } from "./conversation-render.js";
import { renderMermaidBlocks } from "./mermaid-diagram.js";
import { t } from "../i18n.js";

const LIST_PAGE = 50;
const DIALOG_PAGE = 40;
const SEARCH_DEBOUNCE_MS = 250;
// Shorter queries make the server scan for ~12 s (see command-palette.js).
const CONTENT_MIN_CHARS = 3;
const CONTENT_LIMIT = 50;
const SNIPPET_CHARS = 120;

const PROVIDERS = [["", t("conversations.allSources")], ["claude", "Claude"], ["chatgpt", "ChatGPT"], ["other", t("conversations.other")]];
const PROVIDER_LABEL = { claude: "Claude", chatgpt: "ChatGPT", other: t("conversations.other") };
const fmtDate = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });

function dateOf(iso) {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? fmtDate.format(d) : "";
}

export class ConversationsView {
  constructor({ apiBase = "", onOpenNote = () => {}, onLeave = () => {} } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onLeave = onLeave;
    this.state = { q: "", provider: "", all: false };
    this._list = { items: [], total: 0 };
    this._content = []; // [{ conversationId, messageId, snippet, createdAt }]
    this._current = null; // OpenConversation, see the header
    this._edited = null; // message id sent to the writer, refreshed on the next plain show()
    this._listSeq = 0;
    this._contentSeq = 0;
    this._debounce = null;
    this._loadedOnce = false;
    this.root = null;
  }

  mount(host) {
    this.root = document.createElement("div");
    this.root.className = "conv-root workspace";
    this.root.dataset.screen = "list";
    this.root.innerHTML = `
      <section class="cv-list-pane" aria-label="${t("conversations.sectionLabel")}">
        <div class="cv-toolbar">
          <input type="search" class="cv-search" placeholder="${t("conversations.searchPlaceholder")}" aria-label="${t("conversations.searchLabel")}">
          <select class="cv-provider" aria-label="${t("conversations.sourceLabel")}">
            ${PROVIDERS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}
          </select>
          <label class="cv-all"><input type="checkbox" class="cv-all-toggle"> ${t("conversations.allToggle")}</label>
        </div>
        <div class="cv-list" role="list"></div>
        <button type="button" class="cv-more cv-list-more" hidden>${t("conversations.loadMore")}</button>
      </section>
      <section class="cv-reader-pane" aria-label="${t("conversations.readerLabel")}">
        <div class="cv-reader-head">
          <button type="button" class="cv-back" aria-label="${t("conversations.backToList")}">←</button>
          <div class="cv-reader-title"></div>
        </div>
        <button type="button" class="cv-more cv-dialog-earlier" hidden>${t("conversations.earlier")}</button>
        <div class="cv-reader">
          <div class="cv-empty">${t("conversations.selectPrompt")}</div>
        </div>
        <button type="button" class="cv-more cv-dialog-more" hidden>${t("conversations.loadMore")}</button>
      </section>`;
    host.appendChild(this.root);

    const $ = (s) => this.root.querySelector(s);
    this.listEl = $(".cv-list");
    this.listMore = $(".cv-list-more");
    this.readerEl = $(".cv-reader");
    this.titleEl = $(".cv-reader-title");
    this.dialogMore = $(".cv-dialog-more");
    this.dialogEarlier = $(".cv-dialog-earlier");
    this.paneEl = $(".cv-reader-pane");
    this.backEl = $(".cv-back");

    $(".cv-search").addEventListener("input", (e) => {
      clearTimeout(this._debounce);
      this._debounce = setTimeout(() => { this.state.q = e.target.value.trim(); this._loadList(true); }, SEARCH_DEBOUNCE_MS);
    });
    $(".cv-provider").addEventListener("change", (e) => { this.state.provider = e.target.value; this._loadList(true); });
    $(".cv-all-toggle").addEventListener("change", (e) => { this.state.all = e.target.checked; this._loadList(true); });
    this.listMore.addEventListener("click", () => this._loadList(false));
    this.dialogMore.addEventListener("click", () => this._loadPage("later"));
    this.dialogEarlier.addEventListener("click", () => this._loadPage("earlier"));
    this.backEl.addEventListener("click", () => this._back());
    this.listEl.addEventListener("click", (e) => {
      const row = e.target.closest(".cv-row");
      if (!row) return;
      const { messageId, id } = row.dataset;
      this._open(messageId ? { messageId } : { conversationId: id }, "list");
    });
    this.readerEl.addEventListener("click", (e) => {
      const edit = e.target.closest(".conv-turn-edit");
      if (edit) {
        this._edited = edit.closest(".conv-turn").dataset.messageId;
        this.onOpenNote(this._edited, { leave: true });
        return;
      }
      const btn = e.target.closest(".conv-steps");
      if (btn) this._toggleSteps(btn);
      const more = e.target.closest(".cv-steps-more");
      if (more) this._loadSteps(more.closest(".cv-steps-body"), more.dataset.after);
    });
  }

  /** @param {string|null} _noteId ignored
   *  @param {{ messageId: string }} [target] open the conversation at this message */
  show(_noteId, target) {
    this.root.classList.add("is-active"); // synchronous — this IS the switch
    if (!this._loadedOnce) {
      this._loadedOnce = true;
      this._loadList(true);
    }
    if (target) this._open({ messageId: target.messageId }, "writer");
    else if (this._edited) this._refreshEdited();
  }

  hide() {
    this.root.classList.remove("is-active");
    clearTimeout(this._debounce);
  }

  // ------------------------------------------------------------------ list

  async _loadList(reset) {
    const seq = ++this._listSeq;
    const offset = reset ? 0 : this._list.items.length;
    const p = new URLSearchParams({ limit: LIST_PAGE, offset });
    if (this.state.q) p.set("q", this.state.q);
    if (this.state.provider) p.set("provider", this.state.provider);
    if (this.state.all) p.set("all", "true");
    if (reset) {
      // Its own counter: paging bumps _listSeq and must not discard this answer.
      const contentSeq = ++this._contentSeq;
      this._content = [];
      this._titlesLoaded = false;
      if (this.state.q.length >= CONTENT_MIN_CHARS) {
        this._searchContent(this.state.q).then((rows) => {
          if (contentSeq !== this._contentSeq) return;
          this._content = rows;
          // Before the titles land the list still shows the previous query.
          if (this._titlesLoaded) this._renderList();
        });
      }
    }
    try {
      const res = await fetch(`${this.apiBase}/api/conversations/overview?${p}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (seq !== this._listSeq) return; // a newer filter superseded this answer
      this._list = {
        items: reset ? data.items || [] : this._list.items.concat(data.items || []),
        total: data.total || 0,
      };
      this._titlesLoaded = true;
      this._renderList();
    } catch (err) {
      if (seq !== this._listSeq) return;
      this.listEl.innerHTML = `<div class="cv-empty">${t("conversations.loadError", { message: escapeHtml(err.message) })}</div>`;
      this.listMore.hidden = true;
    }
  }

  // Same search the command palette uses; a failure only costs the extra section.
  async _searchContent(q) {
    try {
      const res = await fetch(`${this.apiBase}/api/analytics/search?query=${encodeURIComponent(q)}&limit=${CONTENT_LIMIT}&semantic=false`);
      if (!res.ok) return [];
      const data = await res.json();
      const seen = new Map();
      for (const r of data.results || []) {
        if (r.conversation_id && !seen.has(r.conversation_id)) {
          seen.set(r.conversation_id, { conversationId: r.conversation_id, messageId: r.message_id || r.id, snippet: r.content || "", createdAt: r.created_at });
        }
      }
      return [...seen.values()];
    } catch {
      return [];
    }
  }

  _renderList() {
    const { items, total } = this._list;
    const titled = new Set(items.map((c) => c.id));
    const hits = this._content.filter((h) => !titled.has(h.conversationId));
    const contentHtml = hits.length
      ? `<div class="cv-section">${t("conversations.foundInContent")}</div>` + hits.map((h) => {
        const line = h.snippet.replace(/\s+/g, " ").trim();
        const title = line.length > SNIPPET_CHARS ? `${line.slice(0, SNIPPET_CHARS)}…` : line;
        return `<button type="button" class="cv-row" role="listitem" data-id="${escapeHtml(h.conversationId)}"${h.messageId ? ` data-message-id="${escapeHtml(h.messageId)}"` : ""}>
          <span class="cv-row-title">${escapeHtml(title || t("conversations.untitled"))}</span>
          <span class="cv-row-meta">${escapeHtml(dateOf(h.createdAt))}</span>
        </button>`;
      }).join("")
      : "";
    this.listEl.innerHTML = (items.length
      ? items.map((c) => {
        const meta = [PROVIDER_LABEL[c.provider] || c.provider, c.project, dateOf(c.last_message_at || c.started_at)]
          .filter(Boolean).map(escapeHtml).join(" · ");
        return `<button type="button" class="cv-row" role="listitem" data-id="${escapeHtml(c.id)}">
          <span class="cv-row-title">${escapeHtml(c.title || t("conversations.untitled"))}</span>
          <span class="cv-row-meta">${meta}</span>
        </button>`;
      }).join("")
      : hits.length ? "" : `<div class="cv-empty">${t("conversations.noneFound")}</div>`) + contentHtml;
    this.listMore.hidden = items.length >= total;
  }

  // ---------------------------------------------------------------- reader

  /** The one way the reader opens a conversation.
   *  @param {{ conversationId: string } | { messageId: string }} at
   *  @param {"list" | "writer"} from */
  async _open(at, from) {
    const row = at.conversationId && this._list.items.find((c) => c.id === at.conversationId);
    const cur = (this._current = { id: at.conversationId ?? null, start: 0, end: 0, from });
    this.titleEl.textContent = row?.title || t("conversations.defaultTitle");
    this.readerEl.innerHTML = "";
    this.dialogEarlier.hidden = this.dialogMore.hidden = true;
    this.root.dataset.screen = "reader";
    this.root.dataset.from = from;
    this.backEl.setAttribute("aria-label", from === "writer" ? t("conversations.backToWriter") : t("conversations.backToList"));
    const url = at.messageId
      ? `/api/conversations/at/${encodeURIComponent(at.messageId)}/dialog?limit=${DIALOG_PAGE}`
      : `/api/conversations/${encodeURIComponent(at.conversationId)}/dialog?offset=0&limit=${DIALOG_PAGE}`;
    try {
      const data = await this._fetchPage(url);
      if (cur !== this._current) return;
      cur.id = data.conversation_id ?? cur.id;
      cur.start = data.offset ?? 0;
      cur.end = data.next_offset;
      if (data.title) this.titleEl.textContent = data.title;
      if (!(data.items || []).length) {
        this.readerEl.innerHTML = `<div class="cv-empty">${t("conversations.noReadableTurns")}</div>`;
      } else {
        this.readerEl.innerHTML = renderDialog(data.items);
        renderMermaidBlocks(this.readerEl);
        if (at.messageId) {
          const target = this.readerEl.firstElementChild;
          target.classList.add("is-target");
          target.scrollIntoView?.({ block: "start" });
        }
      }
      this._syncMore();
      if (at.messageId && cur.start > 0) await this._loadPage("earlier");
    } catch (err) {
      if (cur !== this._current) return;
      const text = err.status === 404 && at.messageId ? t("conversations.messageNotFound") : t("conversations.loadError", { message: escapeHtml(err.message) });
      this.readerEl.innerHTML = `<div class="cv-empty">${text}</div>`;
    }
  }

  async _fetchPage(url) {
    const res = await fetch(`${this.apiBase}${url}`);
    if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status });
    return res.json();
  }

  _syncMore() {
    const { start, end } = this._current;
    this.dialogEarlier.hidden = start <= 0;
    this.dialogMore.hidden = end == null;
  }

  /** @param {"earlier" | "later"} dir */
  async _loadPage(dir) {
    const cur = this._current;
    if (!cur) return;
    if (cur[dir]) return; // one request per direction at a time, per opened conversation
    cur[dir] = true;
    const button = dir === "later" ? this.dialogMore : this.dialogEarlier;
    const cursor = dir === "later" ? `offset=${cur.end}` : `before=${cur.start}`;
    try {
      const data = await this._fetchPage(`/api/conversations/${encodeURIComponent(cur.id)}/dialog?${cursor}&limit=${DIALOG_PAGE}`);
      if (cur !== this._current) return;
      if (dir === "later") {
        this.readerEl.insertAdjacentHTML("beforeend", renderDialog(data.items));
        renderMermaidBlocks(this.readerEl);
        cur.end = data.next_offset;
      } else {
        // The pane scrolls; adding content above would push the reader down.
        const before = this.paneEl.scrollHeight;
        this.readerEl.insertAdjacentHTML("afterbegin", renderDialog(data.items));
        renderMermaidBlocks(this.readerEl);
        this.paneEl.scrollTop += this.paneEl.scrollHeight - before;
        cur.start = data.offset ?? 0;
      }
      this._syncMore();
    } catch (err) {
      if (cur !== this._current) return;
      this.readerEl.insertAdjacentHTML(dir === "later" ? "beforeend" : "afterbegin", `<div class="cv-empty">${t("conversations.loadError", { message: escapeHtml(err.message) })}</div>`);
      button.hidden = true;
    } finally {
      cur[dir] = false;
    }
  }

  _back() {
    if (this._current?.from === "writer") this.onLeave();
    else this.root.dataset.screen = "list";
  }

  // The writer may have changed the message; the hidden reader would otherwise show the old text.
  async _refreshEdited() {
    const id = this._edited;
    this._edited = null;
    try {
      const res = await fetch(`${this.apiBase}/api/messages/${encodeURIComponent(id)}`);
      if (!res.ok) return;
      const { content } = await res.json();
      const body = [...this.readerEl.querySelectorAll(".conv-turn")].find((t) => t.dataset.messageId === id)?.querySelector(".conv-turn-body");
      if (body) {
        body.innerHTML = formatMessageContent(content || "");
        renderMermaidBlocks(body);
      }
    } catch {
      // the reader keeps the text it has
    }
  }

  // ----------------------------------------------------------------- steps

  _toggleSteps(btn) {
    let body = btn.nextElementSibling;
    if (!body?.classList.contains("cv-steps-body")) {
      body = document.createElement("div");
      body.className = "cv-steps-body";
      btn.after(body);
      btn.setAttribute("aria-expanded", "true");
      return this._loadSteps(body, null, btn.dataset.first);
    }
    body.hidden = !body.hidden;
    btn.setAttribute("aria-expanded", String(!body.hidden));
  }

  async _loadSteps(body, after, first) {
    first = first || body.dataset.first;
    body.dataset.first = first;
    const p = new URLSearchParams({ first, limit: 50 });
    if (after) p.set("after", after);
    body.querySelector(".cv-steps-more")?.remove();
    try {
      const res = await fetch(`${this.apiBase}/api/conversations/${encodeURIComponent(this._current.id)}/steps?${p}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      body.insertAdjacentHTML("beforeend", (data.items || []).map((s) => `
        <div class="cv-step">
          <span class="cv-step-kind">${escapeHtml(s.kind)}</span>
          <span class="cv-step-preview">${escapeHtml(s.preview)}${s.truncated ? "…" : ""}</span>
          <a class="cv-step-open" href="${escapeHtml(`${this.apiBase}/api/messages/${encodeURIComponent(s.message_id)}`)}" target="_blank" rel="noopener">${t("conversations.fullText")}</a>
        </div>`).join(""));
      if (data.next_after) {
        body.insertAdjacentHTML("beforeend", `<button type="button" class="cv-more cv-steps-more" data-after="${escapeHtml(data.next_after)}">${t("conversations.moreSteps")}</button>`);
      }
    } catch (err) {
      body.insertAdjacentHTML("beforeend", `<div class="cv-empty">${t("conversations.loadError", { message: escapeHtml(err.message) })}</div>`);
    }
  }
}
