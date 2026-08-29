/**
 * TimelineView — browse notes by date.
 *
 * Zoomable D3 histogram (day/week/month buckets, auto-switching by visible
 * span) with a brushable range selection, quick presets, Von/Bis inputs,
 * text/tag/intent filters and a created/updated toggle. Below the chart:
 * the notes of the active range, grouped by day; click opens the editor.
 *
 * Interaction model:
 *   wheel        = zoom around cursor
 *   drag         = select range (brush)
 *   drag select. = move the selected range
 *   double click = reset to full domain
 *
 * Data: GET /api/messages/date-histogram + GET /api/messages/by-date.
 * All chart math is UTC (matches the backend's date_trunc buckets);
 * list timestamps/day-groups are shown in local time.
 */
import * as d3 from "d3";
import toast from "../utils/toast.js";
import { icon } from "../assets/icons.js";
import { confirmAction } from "../utils/confirm.js";
import viewport from "../services/viewport.js";
import { onLongPress } from "../utils/long-press.js";
import { openSheet } from "./sheet.js";
import { VirtualList } from "../utils/virtual-list.js";

let stylesInjected = false;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const DAY_MS = 86400000;
const PAGE_SIZE = 100;

// Above this many loaded rows, the list switches from one big innerHTML
// write to windowed rendering (VirtualList) so the DOM node count stays
// bounded regardless of how many "Mehr laden" pages a session accumulates.
// A normal session (a few dozen notes in range) never crosses this — it's
// only long browsing/filter-cleared sessions that do.
const VIRTUALIZE_ABOVE = 150;
/**
 * Row height of the WINDOWED path only, in px.
 *
 * `.tl-item` is content-sized above a 44px floor, and its height is driven by
 * content rather than by CSS: `_rowHtml` emits the `.tl-item-sub` line and the
 * `.tl-item-meta` chip row only when the note actually has them, so a bare
 * untagged row is ~44px while a row with both is ~70px. "Keep this in sync
 * with the CSS" was therefore unfollowable — there was no single CSS height to
 * stay in sync with.
 *
 * So the precondition is enforced instead of assumed, and only where it is
 * actually needed: while windowed, `.tl-list` carries `.tl-virtualized` and
 * the rule below pins `.tl-item` to exactly this height. The constant is
 * interpolated into that rule, so the windowing math and the CSS cannot drift
 * apart — there is one value, not two.
 *
 * Scoped to the windowed path on purpose: forcing this height globally would
 * inflate every row from ~44px to 72px in the common (<= VIRTUALIZE_ABOVE,
 * non-virtualized) case, a visible regression to the default experience for a
 * problem that only exists above the threshold.
 *
 * The value is the fullest row variant (title + sub-line + chip row), which
 * measures ~70px, plus a little headroom — so nothing is clipped in practice
 * and shorter rows simply carry trailing whitespace.
 */
const ROW_HEIGHT = 72;

// Postgres date_trunc('week') is ISO (Monday) → use utcMonday, not utcWeek.
const GRAN_INTERVAL = { day: d3.utcDay, week: d3.utcMonday, month: d3.utcMonth };
const GRAN_LABEL = { day: "Tag", week: "Woche", month: "Monat" };

d3.timeFormatDefaultLocale({
  dateTime: "%A, der %e. %B %Y, %X",
  date: "%d.%m.%Y",
  time: "%H:%M:%S",
  periods: ["AM", "PM"],
  days: ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"],
  shortDays: ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"],
  months: ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
    "August", "September", "Oktober", "November", "Dezember"],
  shortMonths: ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
});

const fmtDayHeader = new Intl.DateTimeFormat("de-DE", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const fmtTime = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" });
const fmtDate = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });

/** Naive-UTC ISO (no Z) — what the backend's fromisoformat expects. */
const toNaiveIso = (d) => d.toISOString().slice(0, 19);
/** Parse the backend's naive-UTC isoformat into a real Date. */
const parseUtc = (iso) => (iso ? new Date(/Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z") : null);
/** UTC calendar date "YYYY-MM-DD" for <input type=date>. */
const toDateInput = (d) => d.toISOString().slice(0, 10);

function idealGranularity(spanMs) {
  const days = spanMs / DAY_MS;
  if (days <= 92) return "day";
  if (days <= 550) return "week";
  return "month";
}

function firstLine(content) {
  const lines = String(content || "").split("\n").map((l) => l.trim()).filter(Boolean);
  const strip = (l) => l.replace(/^#{1,6}\s*/, "").replace(/^[-*>]\s+/, "").replace(/[*_`]/g, "");
  return { title: strip(lines[0] || ""), rest: strip(lines.slice(1).join(" ")).replace(/\s+/g, " ") };
}

/** Whether the loaded-row count crosses into the windowed rendering path. */
export function shouldVirtualize(count, threshold = VIRTUALIZE_ABOVE) {
  return count > threshold;
}

/**
 * True once the scroll position is within one viewport-height of the
 * bottom — used to trigger the next "Mehr laden" page automatically while
 * virtualized (no button fits the uniform-row-height windowing math there).
 */
export function isNearListBottom({ scrollTop, scrollHeight, clientHeight }) {
  return scrollHeight - scrollTop - clientHeight < clientHeight;
}

/**
 * Full decision for the infinite-scroll auto-loader: fire the next page
 * fetch only when virtualized, not already loading, more rows remain, and
 * the scroll position is near the bottom. Pulled out of the scroll handler
 * so the guard combination (the part most likely to regress into a
 * fetch-storm against a real API) is unit-testable without a DOM/d3
 * TimelineView instance.
 */
export function shouldLoadMore({ scrollTop, scrollHeight, clientHeight, loading, loaded, total, virtualized }) {
  if (!virtualized || loading) return false;
  if (loaded >= total) return false;
  return isNearListBottom({ scrollTop, scrollHeight, clientHeight });
}

/**
 * Single-row markup, pure so both render paths (grouped-by-day and
 * windowed) produce identical rows and so it can be unit-tested without a
 * full TimelineView/d3 instance. `showDelete` is false on phone — the
 * 26x26 inline delete button is both under the touch minimum and sits
 * inside an otherwise-tappable row; on phone, delete is reached via the
 * long-press row sheet instead (see _openRowSheet).
 */
export function rowHtml(r, dt, showDelete) {
  const { title, rest } = firstLine(r.preview);
  const chips = [];
  if (r.intent) chips.push(`<span class="tl-chip intent">${esc(r.intent)}</span>`);
  (r.tags || []).slice(0, 4).forEach((t) => chips.push(`<span class="tl-chip">${esc(t)}</span>`));
  if ((r.tags || []).length > 4) chips.push(`<span class="tl-chip">+${r.tags.length - 4}</span>`);
  return `
        <div class="tl-item" data-id="${esc(r.message_id)}" title="Notiz öffnen">
          <span class="tl-time">${dt ? fmtTime.format(dt) : "–"}</span>
          <div class="tl-item-main">
            <div class="tl-item-title">${esc(title.slice(0, 140)) || "(leer)"}</div>
            ${rest ? `<div class="tl-item-sub">${esc(rest.slice(0, 180))}</div>` : ""}
            ${chips.length ? `<div class="tl-item-meta">${chips.join("")}</div>` : ""}
          </div>
          ${showDelete ? `<button class="tl-item-del" data-del-id="${esc(r.message_id)}" aria-label="Notiz löschen" title="Notiz löschen">
            ${icon("trash")}
          </button>` : ""}
        </div>`;
}

export class TimelineView {
  constructor({ apiBase = "", onOpenNote = null, onLeave = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    /** Called when Escape leaves the view. Not a close button — the view is
     *  left by picking another tab; Escape is a shortcut for that. */
    this.onClose = onLeave;

    // Filters, plus the two view fields that used to be loose (_zoomT,
    // _brushRange). All of it is user state: it survives every workspace
    // switch, so it lives in one named object on the instance.
    this.state = {
      q: "", tag: "", intent: "", dateField: "created",
      zoomT: d3.zoomIdentity,
      brushRange: null,   // [Date, Date] explicit selection, or null
    };
    this._stale = false;

    // The timeline lists notes by date, so a write invalidates it. Which note
    // is being edited does not.
    window.addEventListener("agentic:note-saved", () => { this._stale = true; });

    this.granularity = "day";
    this._buckets = {};          // granularity -> [{date: Date, count}]
    this._bucketMaps = {};       // granularity -> Map(+date -> count), for tooltips
    this._domain = null;         // [Date, Date] full zoomable domain (padded)

    this._results = [];
    this._total = 0;
    this._listSeq = 0;
    this._loadedOnce = false;

    this.host = null;
  }

  /** Workspace contract: build DOM once and append it to `host`.
   *  Split out of the constructor so construction is cheap and the contract
   *  is a method the guard can assert on.
   *
   *  `host` is #workspace-host in the app shell, sized to the editor pane, not
   *  document.body. See GraphView's mount() for why these two stopped being
   *  full-screen overlays. */
  mount(host) {
    this.host = host;
    this._injectStyles();
    this._build();
  }

  // ------------------------------------------------------------------ DOM

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    /* Absolute inside #workspace-host, not fixed over the document — see the
       matching comment in graph-view.js. --safe-t goes with it: the app header
       owns the top inset now. */
    .tl-overlay{position:absolute;inset:0;display:none;flex-direction:column;color:var(--text-primary);
      background:radial-gradient(1100px 700px at 70% -10%,rgba(var(--accent-rgb),.12),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(var(--accent-rgb),.10),transparent 55%),var(--primary-dark)}
    .tl-overlay.is-active{display:flex}
    .tl-head{display:flex;align-items:center;justify-content:space-between;
      padding:14px calc(18px + var(--safe-r)) 14px calc(18px + var(--safe-l));
      border-bottom:1px solid var(--border-subtle);flex-shrink:0;gap:14px}
    .tl-title{font-size:1.05rem;font-weight:700;color:var(--text-primary);white-space:nowrap}
    .tl-sub{font-size:12px;color:var(--text-muted);margin-left:10px;font-weight:400}
    .tl-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;padding:10px 18px;
      border-bottom:1px solid rgba(var(--surface-rgb),.06);flex-shrink:0}
    .tl-toolbar label{display:flex;align-items:center;gap:6px;font-size:11.5px;color:var(--text-muted)}
    .tl-in,.tl-toolbar select,.tl-toolbar input{background:rgba(var(--surface-rgb),.06);border:1px solid var(--border-subtle);
      color:var(--text-primary);border-radius:8px;padding:6px 9px;font-size:12.5px;outline:none;font-family:inherit}
    .tl-toolbar input:focus,.tl-toolbar select:focus{border-color:rgba(var(--accent-rgb),.55)}
    .tl-toolbar input[type=search]{min-width:0;flex:1 1 100%;height:var(--touch-min);font-size:16px}
    .tl-seg{display:flex;border:1px solid var(--border-subtle);border-radius:8px;overflow:hidden}
    .tl-seg button{background:transparent;border:none;color:var(--text-muted);padding:6px 11px;font-size:12px;cursor:pointer;min-height:var(--touch-min)}
    .tl-seg button.on{background:rgba(var(--accent-rgb),.22);color:var(--text-primary)}
    .tl-seg button:not(.on):active{background:rgba(var(--surface-rgb),.07);color:var(--text-secondary)}
    .tl-presets{display:flex;gap:4px;flex-wrap:wrap}
    .tl-presets button{background:rgba(var(--surface-rgb),.06);border:1px solid var(--border-subtle);color:var(--text-secondary);
      border-radius:8px;padding:6px 10px;font-size:12px;cursor:pointer;min-height:var(--touch-min)}
    .tl-presets button:active{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
    .tl-reset{background:rgba(var(--surface-rgb),.06);border:1px solid var(--border-subtle);color:var(--text-secondary);
      border-radius:8px;padding:6px 10px;font-size:12px;cursor:pointer;min-height:var(--touch-min);white-space:nowrap}
    .tl-reset:active{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
    .tl-spacer{flex:1}
    .tl-chart{position:relative;flex-shrink:0;padding:6px 18px 0}
    .tl-chart svg{display:block;width:100%;height:120px;touch-action:none}
    .tl-chart .tl-bar{fill:var(--accent-blue);opacity:.85}
    .tl-chart .tick text{fill:var(--text-muted);font-size:10.5px}
    .tl-chart .domain,.tl-chart .tick line{stroke:rgba(var(--surface-rgb),.16)}
    .tl-chart .selection{fill:rgba(var(--accent-rgb),.16);stroke:rgba(var(--accent-rgb),.65);stroke-width:1;rx:2}
    .tl-gran{position:absolute;top:10px;right:26px;font-size:10.5px;color:var(--text-muted);
      background:rgba(var(--panel-rgb),.82);border:1px solid var(--border-subtle);border-radius:6px;padding:3px 8px;pointer-events:none}
    .tl-tt{position:absolute;top:6px;display:none;padding:4px 9px;font-size:11px;color:var(--text-primary);white-space:nowrap;
      background:rgba(var(--panel-rgb),.94);border:1px solid var(--border-subtle);border-radius:7px;pointer-events:none;z-index:4}
    .tl-hint{text-align:center;font-size:11px;color:var(--text-muted);padding:2px 18px 8px;flex-shrink:0}
    .tl-list{flex:1;overflow-y:auto;padding:4px 18px 32px}
    .tl-list-inner{max-width:920px;margin:0 auto}
    .tl-day{position:sticky;top:0;z-index:2;font-size:11.5px;font-weight:700;text-transform:uppercase;
      letter-spacing:.05em;color:var(--accent-blue-light);padding:12px 8px 6px;background:rgba(var(--panel-rgb),.92);backdrop-filter:var(--blur-panel)}
    .tl-item{display:flex;gap:12px;padding:9px 10px;border-radius:10px;cursor:pointer;align-items:baseline;
      min-height:var(--touch-min);touch-action:manipulation}
    .tl-item:active{background:rgba(var(--surface-rgb),.06)}
    /* The windowed path's uniform-row-height precondition, enforced in CSS
       rather than assumed (see ROW_HEIGHT). Applies only while .tl-list
       carries .tl-virtualized, i.e. only while VirtualList owns the list —
       below the threshold rows stay content-sized and compact. align-items
       stays baseline: a baseline-sharing group is placed flush against the
       cross-start edge, so the content sits at the top of the fixed box and
       any leftover space falls below it, which is what a fixed-height row
       should look like. overflow:hidden so an unusually tall row clips
       instead of overlapping the row beneath it. */
    .tl-virtualized .tl-item{height:${ROW_HEIGHT}px;overflow:hidden}
    .tl-time{color:var(--text-muted);font-size:12px;font-variant-numeric:tabular-nums;flex-shrink:0;width:40px}
    .tl-item-main{min-width:0;flex:1}
    .tl-item-del{flex-shrink:0;align-self:center;width:var(--touch-min);height:var(--touch-min);border-radius:7px;cursor:pointer;
      background:transparent;border:1px solid transparent;color:var(--text-muted);opacity:0;transition:all .15s ease;
      display:flex;align-items:center;justify-content:center;font-size:12px}
    .tl-item-title{font-size:13.5px;color:var(--text-primary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .tl-item-sub{font-size:12px;color:var(--text-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
    .tl-item-meta{display:flex;gap:5px;margin-top:4px;flex-wrap:wrap}
    .tl-chip{font-size:10px;color:var(--text-secondary);background:rgba(var(--surface-rgb),.07);border:1px solid var(--border-subtle);
      border-radius:99px;padding:1px 7px}
    .tl-chip.intent{color:var(--accent-blue-light);background:rgba(var(--accent-rgb),.14);border-color:rgba(var(--accent-rgb),.35)}
    .tl-empty,.tl-loading{text-align:center;color:var(--text-muted);font-size:13px;padding:40px 0}
    .tl-more{display:block;margin:14px auto 0;background:rgba(var(--surface-rgb),.06);border:1px solid var(--border-subtle);
      color:var(--text-secondary);border-radius:8px;padding:8px 16px;font-size:12.5px;cursor:pointer;min-height:var(--touch-min);width:100%}
    .tl-more:active{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
    /* Hover styling only where a real pointer exists — a tap has no hover to
       leave "stuck" on a touch device, so these are pointer-only enhancements
       layered on top of the :active feedback above (which touch does get). */
    @media (hover:hover){
      .tl-seg button:not(.on):hover{background:rgba(var(--surface-rgb),.07);color:var(--text-secondary)}
      .tl-presets button:hover{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
      .tl-reset:hover{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
      .tl-chart .tl-bar:hover{fill:var(--accent-blue-light);opacity:1}
      .tl-item:hover{background:rgba(var(--surface-rgb),.06)}
      .tl-item:hover .tl-item-del{opacity:1}
      .tl-item-del:hover{background:rgba(239,68,68,.16);border-color:rgba(239,68,68,.4);color:#f87171}
      .tl-more:hover{background:rgba(var(--accent-rgb),.22);border-color:rgba(var(--accent-rgb),.45);color:var(--text-primary)}
    }
    @media (min-width:640px){
      .tl-toolbar input[type=search]{flex:0 1 auto;min-width:190px}
      .tl-chart svg{height:190px}
    }
    @media (min-width:1024px){
      .tl-item-del{width:26px;height:26px}
      .tl-seg button,.tl-presets button,.tl-reset{min-height:auto}
      .tl-toolbar input[type=search]{height:auto;font-size:12.5px}
    }`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.overlay = document.createElement("div");
    this.overlay.className = "tl-overlay workspace";
    this.overlay.innerHTML = `
      <div class="tl-head">
        <div class="tl-title">▤ Timeline <span class="tl-sub" id="tlCount"></span></div>
      </div>
      <div class="tl-toolbar">
        <div class="tl-presets" id="tlPresets">
          <button data-days="7">7 T</button>
          <button data-days="30">30 T</button>
          <button data-days="90">90 T</button>
          <button data-days="365">1 J</button>
          <button data-days="all">Alles</button>
        </div>
        <label>Von <input type="date" id="tlStart"></label>
        <label>Bis <input type="date" id="tlEnd"></label>
        <div class="tl-seg" id="tlField" title="Nach Erstell- oder Bearbeitungsdatum browsen">
          <button data-f="created" class="on">Erstellt</button>
          <button data-f="updated">Bearbeitet</button>
        </div>
        <button class="tl-reset" id="tlReset" aria-label="Zeitraum zurücksetzen">⟲ Alle</button>
        <span class="tl-spacer"></span>
        <input type="search" id="tlQ" placeholder="Im Zeitraum filtern…">
        <select id="tlTag"><option value="">Alle Tags</option></select>
        <select id="tlIntent"><option value="">Alle Intents</option></select>
      </div>
      <div class="tl-chart" id="tlChart">
        <svg id="tlSvg"></svg>
        <div class="tl-gran" id="tlGran"></div>
        <div class="tl-tt" id="tlTt"></div>
      </div>
      <div class="tl-hint">Scrollen = Zoom · Ziehen = Bereich wählen · Auswahl ziehen = verschieben · Doppelklick = Alles</div>
      <div class="tl-list" id="tlList"><div class="tl-list-inner" id="tlListInner"></div></div>`;
    this.host.appendChild(this.overlay);

    const $ = (id) => this.overlay.querySelector("#" + id);
    this.chartEl = $("tlChart");
    this.svgEl = $("tlSvg");
    this.granEl = $("tlGran");
    this.ttEl = $("tlTt");
    this.countEl = $("tlCount");
    this.listEl = $("tlList");
    this.listInnerEl = $("tlListInner");
    this.startInput = $("tlStart");
    this.endInput = $("tlEnd");
    this.qInput = $("tlQ");
    this.tagSel = $("tlTag");
    this.intentSel = $("tlIntent");

    $("tlReset").addEventListener("click", () => this._applyPreset("all"));

    $("tlPresets").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-days]");
      if (b) this._applyPreset(b.dataset.days);
    });

    $("tlField").querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => {
        if (this.state.dateField === b.dataset.f) return;
        this.state.dateField = b.dataset.f;
        $("tlField").querySelectorAll("button").forEach((x) =>
          x.classList.toggle("on", x.dataset.f === this.state.dateField));
        this._onFiltersChanged();
      })
    );

    const onDateInput = () => this._applyDateInputs();
    this.startInput.addEventListener("change", onDateInput);
    this.endInput.addEventListener("change", onDateInput);

    this.qInput.addEventListener("input", () => {
      clearTimeout(this._qTimer);
      this._qTimer = setTimeout(() => {
        const v = this.qInput.value.trim();
        if (v === this.state.q) return;
        this.state.q = v;
        this._onFiltersChanged();
      }, 300);
    });
    this.tagSel.addEventListener("change", () => { this.state.tag = this.tagSel.value; this._onFiltersChanged(); });
    this.intentSel.addEventListener("change", () => { this.state.intent = this.intentSel.value; this._onFiltersChanged(); });

    // Delegated note-open / delete
    this.listEl.addEventListener("click", (e) => {
      const del = e.target.closest(".tl-item-del[data-del-id]");
      if (del) {
        e.stopPropagation();
        this._deleteItem(del.dataset.delId);
        return;
      }
      const item = e.target.closest(".tl-item[data-id]");
      if (item) this.onOpenNote?.(item.dataset.id, { leave: true });
      const more = e.target.closest(".tl-more");
      if (more) this._loadList(false);
    });

    // Long-press row action sheet (phone's stand-in for the inline delete
    // button, which is hidden on phone — see _rowHtml). Delegated once on
    // `listEl`, the stable scroll container, rather than re-attached after
    // every render: the list is rebuilt wholesale on every filter change and
    // "Mehr laden" click, so a per-render subscription would either leak
    // (each press firing the sheet once per accumulated subscription) or
    // require careful unsubscribe bookkeeping on every render path. Because
    // onLongPress's selector match is evaluated fresh at each pointerdown
    // against whatever is currently in the DOM, one subscription against the
    // never-replaced `listEl` node is correct for the component's entire
    // (singleton, never-destroyed) lifetime.
    onLongPress(
      this.listEl,
      (e) => {
        if (!viewport.isPhone()) return; // read at call time, not construction
        this._openRowSheet(e.longPressTarget);
      },
      { selector: ".tl-item" }
    );

    // Windowed rendering (see _renderList) only ever holds the currently
    // fetched page(s) in `_results`; once virtualized, the "Mehr laden"
    // button no longer exists in the DOM (it doesn't fit the uniform
    // row-height windowing math), so pagination continues via infinite
    // scroll instead. Attached once, unconditionally: it is a no-op
    // whenever `_virtual` is unset (the common, non-virtualized case still
    // uses the "Mehr laden" button).
    this.listEl.addEventListener(
      "scroll",
      () => {
        if (
          !shouldLoadMore({
            scrollTop: this.listEl.scrollTop,
            scrollHeight: this.listEl.scrollHeight,
            clientHeight: this.listEl.clientHeight,
            loading: this._loadingMore,
            loaded: this._results.length,
            total: this._total,
            virtualized: !!this._virtual,
          })
        )
          return;
        this._loadingMore = true;
        this._loadList(false).finally(() => { this._loadingMore = false; });
      },
      { passive: true }
    );

    this._escHandler = (e) => {
      if (e.key !== "Escape") return;
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "SELECT")) { t.blur(); return; }
      this.onClose?.();
    };
    this._resizeHandler = () => {
      if (!this.overlay.classList.contains("is-active") || !this._domain) return;
      clearTimeout(this._rzTimer);
      this._rzTimer = setTimeout(() => { this._buildChart(); this._redraw(); }, 150);
    };
    // The pane this view lives in can change width without the window doing
    // so — collapsing the Kontext rail resizes #workspace-host in place — and
    // _buildChart() reads chartEl.clientWidth. A window-resize listener alone
    // never fires for that, leaving bars and brush drawn to a stale width.
    // Guarded because jsdom (the test environment) has no ResizeObserver.
    this._paneObserver =
      typeof ResizeObserver === "function" ? new ResizeObserver(() => this._resizeHandler()) : null;
  }

  // ------------------------------------------------------------- show/hide

  async show() {
    this.overlay.classList.add("is-active");   // synchronous — this IS the switch
    document.addEventListener("keydown", this._escHandler);
    window.addEventListener("resize", this._resizeHandler);
    this._paneObserver?.observe(this.chartEl);

    // Same rule in both branches, and the same one GraphView.show() uses: clear
    // the flag BEFORE the load so an invalidation arriving mid-flight survives,
    // and re-arm it after if the load reported failure. _reloadAll swallows its
    // own errors into a "Fehler beim Laden" shell, so without the second half a
    // single failed load would leave that message on screen permanently — the
    // unconditional refetch this replaced retried on every visit.
    if (!this._loadedOnce) {
      this._loadedOnce = true;
      this._stale = false;
      this._loadFacets();                        // fire-and-forget
      if (!(await this._reloadAll({ keepView: false }))) this._stale = true;
      return;
    }

    // Nothing was written while we were away: no round trip, and the zoom and
    // brush the user left behind are still on screen.
    if (!this._stale) return;
    this._stale = false;
    if (!(await this._reloadAll({ keepView: true }))) this._stale = true;
  }

  hide() {
    this.overlay.classList.remove("is-active");
    document.removeEventListener("keydown", this._escHandler);
    window.removeEventListener("resize", this._resizeHandler);
    this._paneObserver?.disconnect();
  }

  // ------------------------------------------------------------------ data

  _params(extra = {}) {
    const p = new URLSearchParams();
    if (this.state.q) p.set("q", this.state.q);
    if (this.state.tag) p.set("tag", this.state.tag);
    if (this.state.intent) p.set("intent", this.state.intent);
    p.set("date_field", this.state.dateField);
    for (const [k, v] of Object.entries(extra)) if (v != null) p.set(k, v);
    return p;
  }

  async _fetchHistogram(granularity) {
    const p = this._params({ granularity });
    const res = await fetch(`${this.apiBase}/api/messages/date-histogram?${p}`);
    if (!res.ok) throw new Error(`Histogramm: HTTP ${res.status}`);
    const data = await res.json();
    return {
      buckets: (data.buckets || []).map((b) => ({ date: parseUtc(b.date), count: b.count })),
      min: parseUtc(data.min_date),
      max: parseUtc(data.max_date),
    };
  }

  _storeBuckets(granularity, buckets) {
    this._buckets[granularity] = buckets;
    this._bucketMaps[granularity] = new Map(buckets.map((b) => [+b.date, b.count]));
  }

  async _ensureBuckets(granularity) {
    if (!this._buckets[granularity]) {
      const h = await this._fetchHistogram(granularity);
      this._storeBuckets(granularity, h.buckets);
    }
    return this._buckets[granularity];
  }

  /**
   * @returns {Promise<boolean>} whether this reload actually produced a
   *   timeline. false means the histogram probe or the list fetch failed and
   *   the pane is showing an error shell; show() re-arms the stale flag on
   *   that so the next visit retries. "No notes match the filters" is a
   *   successful load of an empty range, not a failure.
   */
  async _reloadAll({ keepView }) {
    try {
      this._buckets = {};
      this._bucketMaps = {};
      const probe = await this._fetchHistogram("month");
      this._storeBuckets("month", probe.buckets);

      if (!probe.min) { // no notes under current filters
        this._domain = null;
        d3.select(this.svgEl).selectAll("*").remove();
        this.granEl.textContent = "";
        this._renderListShell(`<div class="tl-empty">Keine Notizen gefunden${this._filterActive() ? " (Filter aktiv)" : ""}.</div>`);
        this._total = 0;
        this._updateCount();
        return true;
      }
      this._domain = [d3.utcDay.offset(probe.min, -1), d3.utcDay.offset(probe.max, 2)];
      if (!keepView) { this.state.zoomT = d3.zoomIdentity; this.state.brushRange = null; }

      this._buildChart();
      const gran = idealGranularity(this._visibleSpanMs());
      await this._ensureBuckets(gran);
      this.granularity = gran;
      this._redraw();
      this._updateDateInputs();
      return await this._loadList(true);
    } catch (err) {
      console.error("[Timeline] reload failed:", err);
      this._renderListShell(`<div class="tl-empty">Fehler beim Laden: ${esc(err.message)}</div>`);
      return false;
    }
  }

  _filterActive() {
    return !!(this.state.q || this.state.tag || this.state.intent);
  }

  _onFiltersChanged() {
    this._reloadAll({ keepView: true });
  }

  // ----------------------------------------------------------------- chart

  _buildChart() {
    const w = this.chartEl.clientWidth - 36; // padding 18px each side
    const width = Math.max(320, w);
    const height = 190;
    this._m = { top: 10, right: 4, bottom: 24, left: 42 };
    this._w = width;
    this._h = height;

    const svg = d3.select(this.svgEl)
      .attr("viewBox", `0 0 ${width} ${height}`)
      .attr("preserveAspectRatio", "none");
    svg.selectAll("*").remove();

    this._x0 = d3.scaleUtc().domain(this._domain).range([this._m.left, width - this._m.right]);
    this._y = d3.scaleLinear().range([height - this._m.bottom, this._m.top]);

    svg.append("defs").append("clipPath").attr("id", "tlClip").append("rect")
      .attr("x", this._m.left).attr("y", 0)
      .attr("width", width - this._m.left - this._m.right)
      .attr("height", height - this._m.bottom);

    this._gBars = svg.append("g").attr("clip-path", "url(#tlClip)");
    this._gX = svg.append("g").attr("transform", `translate(0,${height - this._m.bottom})`);
    this._gY = svg.append("g").attr("transform", `translate(${this._m.left},0)`);

    // Brush (drag = select range, drag selection = move it)
    this.brush = d3.brushX()
      .extent([[this._m.left, this._m.top], [width - this._m.right, height - this._m.bottom]])
      .on("end", (e) => {
        if (!e.sourceEvent) return; // ignore programmatic moves
        const x = this._x();
        this.state.brushRange = e.selection
          ? [x.invert(e.selection[0]), x.invert(e.selection[1])]
          : null;
        this._updateDateInputs();
        this._loadList(true);
      });
    this._gBrush = svg.append("g").call(this.brush);

    // Bucket tooltip — the brush overlay sits above the bars, so :hover/<title>
    // on the bars would never fire; track the pointer on the overlay instead.
    // Pointer events give the same tooltip to a finger as to a mouse (mouse
    // handlers stay too — some browsers fire both for the same interaction,
    // and mouse listeners are harmless no-ops on a touch-only device).
    this._gBrush.selectAll(".overlay, .selection")
      .on("mousemove.tt", (e) => this._showTooltip(e))
      .on("mouseleave.tt", () => this._hideTooltip())
      .on("pointerdown.tt", (e) => this._showTooltip(e))
      .on("pointermove.tt", (e) => this._showTooltip(e))
      .on("pointerup.tt", () => this._hideTooltip());

    // Zoom: wheel only; drag stays with the brush
    this.zoom = d3.zoom()
      .scaleExtent([1, 5000])
      .extent([[this._m.left, this._m.top], [width - this._m.right, height - this._m.bottom]])
      .translateExtent([[this._m.left, -Infinity], [width - this._m.right, Infinity]])
      .filter((e) => e.type === "wheel")
      .on("zoom", (e) => {
        this.state.zoomT = e.transform;
        this._redraw();
        clearTimeout(this._zoomTimer);
        this._zoomTimer = setTimeout(() => this._onViewSettled(), 250);
      });
    svg.call(this.zoom).on("dblclick.zoom", null);
    svg.on("dblclick", () => this._applyPreset("all"));
    svg.call(this.zoom.transform, this.state.zoomT); // restore/clamp previous view
  }

  _x() { return this.state.zoomT.rescaleX(this._x0); }

  _visibleSpanMs() {
    const [a, b] = this._x().domain();
    return b - a;
  }

  _visibleRange() {
    const [a, b] = this._x().domain();
    return [new Date(Math.max(a, this._domain[0])), new Date(Math.min(b, this._domain[1]))];
  }

  _isIdentity() {
    return Math.abs(this.state.zoomT.k - 1) < 1e-6 && Math.abs(this.state.zoomT.x) < 0.5;
  }

  /** Active range for the list: explicit brush > zoomed viewport > everything. */
  _activeRange() {
    if (this.state.brushRange) return this.state.brushRange;
    if (!this._isIdentity()) return this._visibleRange();
    return null;
  }

  async _onViewSettled() {
    const gran = idealGranularity(this._visibleSpanMs());
    if (gran !== this.granularity) {
      try {
        await this._ensureBuckets(gran);
        this.granularity = gran;
        this._redraw();
      } catch (err) { console.error("[Timeline] bucket switch failed:", err); }
    }
    if (!this.state.brushRange) { // viewport is the range
      this._updateDateInputs();
      this._loadList(true);
    }
  }

  _redraw() {
    if (!this._domain) return;
    const x = this._x();
    const iv = GRAN_INTERVAL[this.granularity];
    const buckets = this._buckets[this.granularity] || [];
    const [d0, d1] = x.domain();
    const visible = buckets.filter((b) => iv.offset(b.date, 1) > d0 && b.date < d1);

    const yMax = d3.max(visible, (b) => b.count) || 1;
    this._y.domain([0, yMax * 1.08]);
    const bottom = this._h - this._m.bottom;

    this._gBars.selectAll("rect")
      .data(visible, (b) => +b.date)
      .join("rect")
      .attr("class", "tl-bar")
      .attr("x", (b) => x(b.date) + 0.5)
      .attr("width", (b) => Math.max(1, x(iv.offset(b.date, 1)) - x(b.date) - 1))
      .attr("y", (b) => this._y(b.count))
      .attr("height", (b) => Math.max(0, bottom - this._y(b.count)))
      .attr("rx", 1.5);

    this._gX.call(d3.axisBottom(x).ticks(Math.max(3, Math.round((this._w - 46) / 110))).tickSizeOuter(0));
    this._gY.call(d3.axisLeft(this._y).ticks(Math.min(4, yMax)).tickFormat(d3.format("d")));

    // Keep the brush glued to its dates while zooming/panning
    if (this.state.brushRange) {
      const left = this._m.left, right = this._w - this._m.right;
      let p0 = x(this.state.brushRange[0]), p1 = x(this.state.brushRange[1]);
      if (p1 <= left || p0 >= right) {
        this._gBrush.call(this.brush.move, null);
      } else {
        this._gBrush.call(this.brush.move, [Math.max(left, p0), Math.min(right, p1)]);
      }
    } else {
      this._gBrush.call(this.brush.move, null);
    }

    this.granEl.textContent = `Raster: ${GRAN_LABEL[this.granularity]}`;
  }

  _showTooltip(e) {
    if (!this._domain) return;
    const [mx] = d3.pointer(e, this.svgEl);
    const x = this._x();
    const iv = GRAN_INTERVAL[this.granularity];
    const b0 = iv.floor(x.invert(mx));
    const count = (this._bucketMaps[this.granularity] || new Map()).get(+b0) || 0;
    let label;
    if (this.granularity === "day") label = fmtDate.format(b0);
    else if (this.granularity === "week") label = `KW ${d3.utcFormat("%V")(b0)} · ab ${fmtDate.format(b0)}`;
    else label = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" }).format(b0);
    this.ttEl.textContent = `${label} · ${count} ${count === 1 ? "Notiz" : "Notizen"}`;
    this.ttEl.style.display = "block";
    const [cx] = d3.pointer(e, this.chartEl);
    const maxLeft = this.chartEl.clientWidth - this.ttEl.offsetWidth - 8;
    this.ttEl.style.left = Math.max(8, Math.min(cx + 12, maxLeft)) + "px";
  }

  _hideTooltip() {
    this.ttEl.style.display = "none";
  }

  // ----------------------------------------------------- range shortcuts

  _applyPreset(v) {
    if (!this._domain) return;
    if (v === "all") {
      this.state.brushRange = null;
      d3.select(this.svgEl).call(this.zoom.transform, d3.zoomIdentity);
      clearTimeout(this._zoomTimer);
      this._onViewSettled();
      return;
    }
    const days = Number(v);
    const end = new Date(Math.min(Date.now() + DAY_MS, +this._domain[1]));
    const start = new Date(+end - days * DAY_MS);
    this.state.brushRange = [start, end];
    this._zoomToRange(start, end);
  }

  _applyDateInputs() {
    if (!this._domain) return;
    const s = this.startInput.value ? new Date(this.startInput.value + "T00:00:00Z") : this._domain[0];
    let e = this.endInput.value ? new Date(this.endInput.value + "T00:00:00Z") : this._domain[1];
    e = d3.utcDay.offset(e, 1); // "Bis" is inclusive
    if (+e <= +s) return;
    this.state.brushRange = [s, e];
    this._zoomToRange(s, e);
  }

  _zoomToRange(r0, r1) {
    // Zoom so the range fills ~84% of the plot, then let _onViewSettled sync.
    const pad = (+r1 - +r0) * 0.1;
    const p0 = new Date(+r0 - pad), p1 = new Date(+r1 + pad);
    const k = Math.max(1, (this._w - this._m.left - this._m.right) / (this._x0(p1) - this._x0(p0)));
    const t = d3.zoomIdentity.translate(this._m.left - k * this._x0(p0), 0).scale(k);
    d3.select(this.svgEl).call(this.zoom.transform, t);
    clearTimeout(this._zoomTimer);
    this._onViewSettled();
    this._updateDateInputs();
    this._loadList(true);
  }

  _updateDateInputs() {
    const r = this._activeRange();
    this.startInput.value = r ? toDateInput(r[0]) : "";
    this.endInput.value = r ? toDateInput(new Date(+r[1] - 1)) : "";
  }

  // ------------------------------------------------------------------ list

  /** @returns {Promise<boolean>} false only when THIS fetch failed. A response
   *  that arrives after a newer request superseded it returns true: a retry is
   *  already in flight and it, not this call, decides. */
  async _loadList(reset) {
    const seq = ++this._listSeq;
    if (reset) {
      this._results = [];
      this._total = 0;
      this.listEl.scrollTop = 0;
      this._renderListShell(`<div class="tl-loading">Lade Notizen…</div>`);
    }
    const r = this._activeRange();
    const p = this._params({
      sort: "desc",
      limit: PAGE_SIZE,
      offset: this._results.length,
      start: r ? toNaiveIso(r[0]) : null,
      end: r ? toNaiveIso(r[1]) : null,
    });
    let ok = true;
    try {
      const res = await fetch(`${this.apiBase}/api/messages/by-date?${p}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (seq !== this._listSeq) return true; // stale response
      this._total = data.total || 0;
      this._results.push(...(data.results || []));
      this._renderList();
    } catch (err) {
      if (seq !== this._listSeq) return true;
      console.error("[Timeline] list failed:", err);
      this._renderListShell(`<div class="tl-empty">Fehler beim Laden: ${esc(err.message)}</div>`);
      ok = false;
    }
    this._updateCount();
    return ok;
  }

  _itemDate(r) {
    const iso = this.state.dateField === "updated" ? (r.updated_at || r.created_at) : r.created_at;
    return parseUtc(iso);
  }

  /** Per-row markup, identical whichever path renders it (see _renderList). */
  _rowHtml(r) {
    return rowHtml(r, this._itemDate(r), !viewport.isPhone());
  }

  /**
   * Tears down an active VirtualList and rebuilds the `.tl-list-inner`
   * wrapper. Needed because VirtualList (see _renderList) is handed `listEl`
   * itself as its container — it must be, to read the real scroll position/
   * height — which means while it's active it owns listEl's innerHTML
   * directly and the original `.tl-list-inner` node this._build() created
   * is no longer in the document. destroy()ing the VirtualList only drops
   * its scroll listener; it does not restore that structure. Without this,
   * switching back to the non-virtualized path would write into a detached
   * `this.listInnerEl` and silently render nothing.
   */
  _teardownVirtual() {
    // Dropped unconditionally, before the early return: the marker must never
    // outlive the windowed path, or the compact non-virtualized list would
    // keep rendering 72px rows.
    this.listEl.classList.remove("tl-virtualized");
    if (!this._virtual) return;
    this._virtual.destroy();
    this._virtual = null;
    this.listEl.innerHTML = "";
    this.listInnerEl = document.createElement("div");
    this.listInnerEl.className = "tl-list-inner";
    this.listInnerEl.id = "tlListInner";
    this.listEl.appendChild(this.listInnerEl);
  }

  _renderListShell(html) {
    this._teardownVirtual();
    this.listInnerEl.innerHTML = html;
  }

  _renderList() {
    if (!this._results.length) {
      this._renderListShell(`<div class="tl-empty">Keine Notizen im gewählten Zeitraum.</div>`);
      return;
    }

    if (shouldVirtualize(this._results.length)) {
      // Windowed path: bounded DOM node count regardless of how many pages
      // have been loaded. Two deliberate trade-offs, neither a bug: rows are
      // pinned to ROW_HEIGHT (see `.tl-virtualized .tl-item`), so they lose
      // the compact content-sizing of the list below; and the `.tl-day` date
      // separators are dropped, because a non-row element in the flow would
      // break the uniform row height the windowing math relies on. A normal
      // session (well under VIRTUALIZE_ABOVE notes in range) never reaches
      // this path and always sees the compact grouped-by-day list below.
      // Turns on the fixed .tl-item height the windowing math depends on.
      // Idempotent, and paired with the removal in _teardownVirtual().
      this.listEl.classList.add("tl-virtualized");
      if (!this._virtual) {
        this.listInnerEl = null; // VirtualList takes over listEl's innerHTML directly
        this._virtual = new VirtualList({
          container: this.listEl,
          rowHeight: ROW_HEIGHT,
          renderRow: (i) => this._rowHtml(this._results[i]),
        });
      }
      this._virtual.setTotal(this._results.length);
      return;
    }

    this._teardownVirtual();
    const parts = [];
    let lastKey = null;
    for (const r of this._results) {
      const dt = this._itemDate(r);
      const key = dt ? `${dt.getFullYear()}-${dt.getMonth()}-${dt.getDate()}` : "?";
      if (key !== lastKey) {
        parts.push(`<div class="tl-day">${dt ? esc(fmtDayHeader.format(dt)) : "Ohne Datum"}</div>`);
        lastKey = key;
      }
      parts.push(this._rowHtml(r));
    }
    if (this._results.length < this._total) {
      parts.push(`<button class="tl-more">Mehr laden (${this._results.length} von ${this._total})</button>`);
    }
    this._renderListShell(parts.join(""));
  }

  async _openRowSheet(row) {
    const id = row?.dataset?.id;
    if (!id) return;
    const choice = await openSheet({
      title: "Notiz",
      items: [
        { id: "open", icon: "↗", label: "Notiz öffnen" },
        { id: "delete", iconName: "trash", label: "Notiz löschen", danger: true },
      ],
    });
    if (choice === "open") this.onOpenNote?.(id, { leave: true });
    if (choice === "delete") await this._deleteItem(id);
  }

  async _deleteItem(id) {
    if (!(await confirmAction({
      title: "Notiz löschen?",
      message: "Notiz endgültig löschen? Das kann nicht rückgängig gemacht werden.",
    }))) return;
    try {
      const res = await fetch(`${this.apiBase}/api/messages/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      this._results = this._results.filter((r) => r.message_id !== id);
      this._total = Math.max(0, this._total - 1);
      this._renderList();
      this._updateCount();
      toast.success("Notiz gelöscht");
    } catch (err) {
      console.error("[Timeline] delete failed:", err);
      toast.error(`Löschen fehlgeschlagen: ${err.message}`);
    }
  }

  _updateCount() {
    const r = this._activeRange();
    const rangeTxt = r ? `${fmtDate.format(r[0])} – ${fmtDate.format(new Date(+r[1] - 1))}` : "Alles";
    const n = this._total;
    this.countEl.textContent = `${n} ${n === 1 ? "Notiz" : "Notizen"} · ${rangeTxt}`;
  }

  // ---------------------------------------------------------------- facets

  async _loadFacets() {
    try {
      const res = await fetch(`${this.apiBase}/api/analytics/tags/frequent?limit=50`);
      if (res.ok) {
        const tags = await res.json();
        for (const t of tags) {
          const o = document.createElement("option");
          o.value = t.tag;
          o.textContent = `${t.tag} (${t.count})`;
          this.tagSel.appendChild(o);
        }
      }
    } catch (_) { this.tagSel.style.display = "none"; }
    try {
      const res = await fetch(`${this.apiBase}/api/analytics/stats/intent-distribution?limit=25`);
      if (res.ok) {
        const data = await res.json();
        for (const i of data.intents || []) {
          const o = document.createElement("option");
          o.value = i.intent;
          o.textContent = `${i.intent} (${i.count})`;
          this.intentSel.appendChild(o);
        }
      }
    } catch (_) { this.intentSel.style.display = "none"; }
  }
}

export default TimelineView;
