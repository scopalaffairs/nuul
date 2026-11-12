/**
 * ConversationsView — "Gespräche": synced and imported sessions as titled,
 * chronological conversations with tool steps collapsed.
 *
 * Data: GET /api/conversations/overview (list), /{id}/dialog (paged reader),
 * /{id}/steps (one collapsed group, fetched on first expand).
 * Variable-height turns do not fit VirtualList, so the DOM grows only when the
 * user presses "Mehr laden". Message text is only ever rendered through
 * conversation-render.js, which escapes first.
 */
import { escapeHtml, renderDialog } from "./conversation-render.js";

const LIST_PAGE = 50;
const DIALOG_PAGE = 40;
const SEARCH_DEBOUNCE_MS = 250;
// Shorter queries make the server scan for ~12 s (see command-palette.js).
const CONTENT_MIN_CHARS = 3;
const CONTENT_LIMIT = 50;
const SNIPPET_CHARS = 120;

const PROVIDERS = [["", "Alle Quellen"], ["claude", "Claude"], ["chatgpt", "ChatGPT"], ["other", "Andere"]];
const PROVIDER_LABEL = { claude: "Claude", chatgpt: "ChatGPT", other: "Andere" };
const fmtDate = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });

function dateOf(iso) {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? fmtDate.format(d) : "";
}

export class ConversationsView {
  constructor({ apiBase = "" } = {}) {
    this.apiBase = apiBase;
    this.state = { q: "", provider: "", all: false };
    this._list = { items: [], total: 0 };
    this._content = []; // [{ conversationId, snippet, createdAt }]
    this._current = null; // { id, nextOffset }
    this._listSeq = 0;
    this._contentSeq = 0;
    this._dialogSeq = 0;
    this._debounce = null;
    this._loadedOnce = false;
    this.root = null;
  }

  mount(host) {
    this.root = document.createElement("div");
    this.root.className = "conv-root workspace";
    this.root.dataset.screen = "list";
    this.root.innerHTML = `
      <section class="cv-list-pane" aria-label="Gespräche">
        <div class="cv-toolbar">
          <input type="search" class="cv-search" placeholder="Titel und Inhalt durchsuchen…" aria-label="Titel und Inhalt durchsuchen">
          <select class="cv-provider" aria-label="Quelle">
            ${PROVIDERS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}
          </select>
          <label class="cv-all"><input type="checkbox" class="cv-all-toggle"> Alle</label>
        </div>
        <div class="cv-list" role="list"></div>
        <button type="button" class="cv-more cv-list-more" hidden>Mehr laden</button>
      </section>
      <section class="cv-reader-pane" aria-label="Gespräch lesen">
        <div class="cv-reader-head">
          <button type="button" class="cv-back" aria-label="Zurück zur Liste">←</button>
          <div class="cv-reader-title"></div>
        </div>
        <div class="cv-reader">
          <div class="cv-empty">Wähle ein Gespräch aus der Liste.</div>
        </div>
        <button type="button" class="cv-more cv-dialog-more" hidden>Mehr laden</button>
      </section>`;
    host.appendChild(this.root);

    const $ = (s) => this.root.querySelector(s);
    this.listEl = $(".cv-list");
    this.listMore = $(".cv-list-more");
    this.readerEl = $(".cv-reader");
    this.titleEl = $(".cv-reader-title");
    this.dialogMore = $(".cv-dialog-more");

    $(".cv-search").addEventListener("input", (e) => {
      clearTimeout(this._debounce);
      this._debounce = setTimeout(() => { this.state.q = e.target.value.trim(); this._loadList(true); }, SEARCH_DEBOUNCE_MS);
    });
    $(".cv-provider").addEventListener("change", (e) => { this.state.provider = e.target.value; this._loadList(true); });
    $(".cv-all-toggle").addEventListener("change", (e) => { this.state.all = e.target.checked; this._loadList(true); });
    this.listMore.addEventListener("click", () => this._loadList(false));
    this.dialogMore.addEventListener("click", () => this._loadDialog(false));
    $(".cv-back").addEventListener("click", () => { this.root.dataset.screen = "list"; });
    this.listEl.addEventListener("click", (e) => {
      const row = e.target.closest(".cv-row");
      if (row) this._open(row.dataset.id);
    });
    this.readerEl.addEventListener("click", (e) => {
      const btn = e.target.closest(".conv-steps");
      if (btn) this._toggleSteps(btn);
      const more = e.target.closest(".cv-steps-more");
      if (more) this._loadSteps(more.closest(".cv-steps-body"), more.dataset.after);
    });
  }

  show() {
    this.root.classList.add("is-active"); // synchronous — this IS the switch
    if (!this._loadedOnce) {
      this._loadedOnce = true;
      this._loadList(true);
    }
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
      this.listEl.innerHTML = `<div class="cv-empty">Fehler beim Laden: ${escapeHtml(err.message)}</div>`;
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
          seen.set(r.conversation_id, { conversationId: r.conversation_id, snippet: r.content || "", createdAt: r.created_at });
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
      ? `<div class="cv-section">Im Inhalt gefunden</div>` + hits.map((h) => {
        const line = h.snippet.replace(/\s+/g, " ").trim();
        const title = line.length > SNIPPET_CHARS ? `${line.slice(0, SNIPPET_CHARS)}…` : line;
        return `<button type="button" class="cv-row" role="listitem" data-id="${escapeHtml(h.conversationId)}">
          <span class="cv-row-title">${escapeHtml(title || "Ohne Titel")}</span>
          <span class="cv-row-meta">${escapeHtml(dateOf(h.createdAt))}</span>
        </button>`;
      }).join("")
      : "";
    this.listEl.innerHTML = (items.length
      ? items.map((c) => {
        const meta = [PROVIDER_LABEL[c.provider] || c.provider, c.project, dateOf(c.last_message_at || c.started_at)]
          .filter(Boolean).map(escapeHtml).join(" · ");
        return `<button type="button" class="cv-row" role="listitem" data-id="${escapeHtml(c.id)}">
          <span class="cv-row-title">${escapeHtml(c.title || "Ohne Titel")}</span>
          <span class="cv-row-meta">${meta}</span>
        </button>`;
      }).join("")
      : hits.length ? "" : `<div class="cv-empty">Keine Gespräche gefunden.</div>`) + contentHtml;
    this.listMore.hidden = items.length >= total;
  }

  // ---------------------------------------------------------------- reader

  _open(id) {
    const row = this._list.items.find((c) => c.id === id);
    this._current = { id, nextOffset: 0 };
    this.titleEl.textContent = row?.title || "Gespräch";
    this.readerEl.innerHTML = "";
    this.root.dataset.screen = "reader";
    return this._loadDialog(true);
  }

  async _loadDialog(reset) {
    const cur = this._current;
    if (!cur) return;
    const seq = ++this._dialogSeq;
    const offset = reset ? 0 : cur.nextOffset;
    try {
      const res = await fetch(`${this.apiBase}/api/conversations/${encodeURIComponent(cur.id)}/dialog?offset=${offset}&limit=${DIALOG_PAGE}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (seq !== this._dialogSeq) return;
      if (data.title) this.titleEl.textContent = data.title;
      if (reset && !(data.items || []).length) {
        this.readerEl.innerHTML = `<div class="cv-empty">Dieses Gespräch hat keine lesbaren Beiträge.</div>`;
      } else {
        this.readerEl.insertAdjacentHTML("beforeend", renderDialog(data.items));
      }
      cur.nextOffset = data.next_offset;
      this.dialogMore.hidden = data.next_offset == null;
    } catch (err) {
      if (seq !== this._dialogSeq) return;
      this.readerEl.insertAdjacentHTML("beforeend", `<div class="cv-empty">Fehler beim Laden: ${escapeHtml(err.message)}</div>`);
      this.dialogMore.hidden = true;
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
          <a class="cv-step-open" href="${escapeHtml(`${this.apiBase}/api/messages/${encodeURIComponent(s.message_id)}`)}" target="_blank" rel="noopener">Volltext</a>
        </div>`).join(""));
      if (data.next_after) {
        body.insertAdjacentHTML("beforeend", `<button type="button" class="cv-more cv-steps-more" data-after="${escapeHtml(data.next_after)}">Mehr Schritte</button>`);
      }
    } catch (err) {
      body.insertAdjacentHTML("beforeend", `<div class="cv-empty">Fehler beim Laden: ${escapeHtml(err.message)}</div>`);
    }
  }
}
