/**
 * Sheet — the one modal surface for phone-sized interaction.
 *
 * Everything that would be a hover menu, a right-click menu or a native
 * confirm() on desktop becomes a sheet on touch. Centralised so focus trapping,
 * safe-area padding and scroll locking are correct in exactly one place.
 *
 * Styles live in styles/shell.css (.sheet, .sheet-backdrop, .sheet-item).
 */

import { icon } from "../assets/icons.js";

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const openSheets = new Set();

function trapFocus(root, event) {
  const focusable = root.querySelectorAll(
    'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
  );
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

export function openSheet({ title = "", items = [], content = null, dismissible = true } = {}) {
  const opener = document.activeElement;

  const backdrop = document.createElement("div");
  backdrop.className = "sheet-backdrop";

  const sheet = document.createElement("div");
  sheet.className = "sheet";
  sheet.setAttribute("role", "dialog");
  sheet.setAttribute("aria-modal", "true");
  if (title) sheet.setAttribute("aria-label", title);

  const head = title
    ? `<div class="sheet-head"><span class="sheet-grip" aria-hidden="true"></span><h2 class="sheet-title">${esc(title)}</h2></div>`
    : `<div class="sheet-head"><span class="sheet-grip" aria-hidden="true"></span></div>`;

  const renderItem = (item) => `
      <button class="sheet-item${item.danger ? " danger" : ""}" data-sheet-item="${esc(item.id)}"${item.disabled ? " disabled" : ""}>
        ${item.iconName || item.icon ? `<span class="sheet-item-icon" aria-hidden="true">${item.iconName ? icon(item.iconName) : esc(item.icon)}</span>` : ""}
        <span class="sheet-item-label">${esc(item.label)}</span>
      </button>`;

  let list = "";
  let activeSection = null;
  for (const item of items) {
    const section = item.section || "";
    if (section !== activeSection) {
      if (activeSection !== null) list += "</div>";
      activeSection = section;
      if (section) {
        list += `<div class="sheet-section" data-sheet-section="${esc(section)}">
          <h3 class="sheet-section-title">${esc(section)}</h3>`;
      } else {
        list += '<div class="sheet-section sheet-section-unlabelled">';
      }
    }
    list += renderItem(item);
  }
  if (activeSection !== null) list += "</div>";

  sheet.innerHTML = `${head}<div class="sheet-body">${list}</div>`;
  if (content) sheet.querySelector(".sheet-body").appendChild(content);

  document.body.appendChild(backdrop);
  document.body.appendChild(sheet);
  document.body.classList.add("sheet-open");

  // Next frame so the transform transition actually runs.
  requestAnimationFrame(() => sheet.classList.add("sheet-on"));

  const handle = { backdrop, sheet, resolve: null, onKeydown: null };
  openSheets.add(handle);

  return new Promise((resolve) => {
    let done = false;
    const settle = (value) => {
      if (done) return;
      done = true;
      document.removeEventListener("keydown", handle.onKeydown, true);
      backdrop.remove();
      sheet.remove();
      openSheets.delete(handle);
      if (!openSheets.size) document.body.classList.remove("sheet-open");
      if (opener && typeof opener.focus === "function") opener.focus();
      resolve(value);
    };
    handle.resolve = settle;

    sheet.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-sheet-item]");
      if (!btn || btn.disabled) return;
      settle(btn.dataset.sheetItem);
    });

    if (dismissible) backdrop.addEventListener("click", () => settle(null));

    handle.onKeydown = (e) => {
      if (e.key === "Escape" && dismissible) {
        e.preventDefault();
        // Swallow it. A sheet is aria-modal and always the topmost surface,
        // so this Escape belongs to the sheet and to nothing else. Hosts
        // routinely keep their own document-level Escape handler alive while
        // a sheet is open (TimelineView registers one in show() that closes
        // the entire overlay), and without this a single Escape used to
        // cancel a delete confirmation ALSO tore down the host — losing the
        // Timeline's date brush, search text and filters. Stopping here fixes
        // every current and future host at once, rather than teaching each
        // one to notice that a sheet is open.
        e.stopPropagation();
        settle(null);
      } else if (e.key === "Tab") {
        trapFocus(sheet, e);
      }
    };
    document.addEventListener("keydown", handle.onKeydown, true);

    const firstItem = sheet.querySelector("[data-sheet-item]:not([disabled])");
    (firstItem || sheet).focus?.();
  });
}

export function closeAllSheets() {
  [...openSheets].forEach((h) => h.resolve?.(null));
}
