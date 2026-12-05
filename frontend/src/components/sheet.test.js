import { describe, it, expect, vi, afterEach } from "vitest";
import { openSheet, closeAllSheets } from "./sheet.js";

afterEach(() => {
  closeAllSheets();
  document.body.innerHTML = "";
});

const sheetEl = () => document.querySelector(".sheet");

describe("openSheet", () => {
  it("renders a titled sheet with its items", async () => {
    openSheet({ title: "Aktionen", items: [{ id: "del", label: "Löschen" }] });
    expect(sheetEl()).toBeTruthy();
    expect(sheetEl().textContent).toContain("Aktionen");
    expect(sheetEl().textContent).toContain("Löschen");
  });

  it("groups items into labelled sections without turning headings into actions", () => {
    openSheet({
      items: [
        { id: "save", label: "Speichern", section: "Allgemein" },
        { id: "delete", label: "Löschen", section: "Danger Zone", danger: true },
      ],
    });
    expect([...document.querySelectorAll("[data-sheet-section]")].map((el) => el.dataset.sheetSection))
      .toEqual(["Allgemein", "Danger Zone"]);
    expect(document.querySelectorAll("[data-sheet-item]")).toHaveLength(2);
    expect(document.querySelector('[data-sheet-section="Danger Zone"] [data-sheet-item="delete"]'))
      .toBeTruthy();
  });

  it("renders local monochrome SVG icons by name", () => {
    openSheet({ items: [{ id: "delete", label: "Löschen", iconName: "trash" }] });
    const item = document.querySelector('[data-sheet-item="delete"]');
    expect(item.querySelector("svg.icon-trash")).toBeTruthy();
    expect(item.querySelector(".sheet-item-icon").textContent).toBe("");
  });

  it("resolves with the id of the tapped item", async () => {
    const result = openSheet({ items: [{ id: "del", label: "Löschen" }] });
    document.querySelector('[data-sheet-item="del"]').click();
    await expect(result).resolves.toBe("del");
  });

  it("resolves null when the backdrop is tapped", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector(".sheet-backdrop").click();
    await expect(result).resolves.toBeNull();
  });

  it("resolves null on Escape", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await expect(result).resolves.toBeNull();
  });

  // Regression: one Escape used to close two things. sheet.js listens on
  // `document` in the CAPTURE phase; TimelineView registers its own
  // `document` keydown handler (bubble phase) in show() whose action is
  // `this.hide(); this.onClose?.()`. Cancelling a delete-confirmation sheet
  // with Escape therefore settled the sheet AND tore down the whole Timeline
  // overlay, losing the date brush, search text, tag and intent filters.
  // A sheet is aria-modal and topmost, so the Escape is unambiguously its own.
  it("does not let Escape reach a host's own document-level keydown handler", async () => {
    const hostEsc = vi.fn();
    document.addEventListener("keydown", hostEsc); // bubble phase, like TimelineView._escHandler
    try {
      const result = openSheet({ items: [{ id: "a", label: "A" }] });
      // Dispatched from the focused sheet item, i.e. the real event path:
      // button -> ... -> body -> html -> document, capture first.
      document.activeElement.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })
      );
      await expect(result).resolves.toBeNull();
      expect(hostEsc, "the host's Escape handler ran too — one keypress closed two surfaces").not.toHaveBeenCalled();
    } finally {
      document.removeEventListener("keydown", hostEsc);
    }
  });

  // The counterpart to the test above: the sheet may only swallow the key it
  // actually acts on. Swallowing everything would break host shortcuts that
  // legitimately stay live behind a sheet.
  it("still lets other keys through to the host", async () => {
    const hostKey = vi.fn();
    document.addEventListener("keydown", hostKey);
    try {
      openSheet({ items: [{ id: "a", label: "A" }] });
      document.activeElement.dispatchEvent(
        new KeyboardEvent("keydown", { key: "k", bubbles: true, cancelable: true })
      );
      expect(hostKey).toHaveBeenCalledTimes(1);
    } finally {
      document.removeEventListener("keydown", hostKey);
    }
  });

  it("ignores backdrop and Escape when not dismissible", async () => {
    let settled = false;
    const result = openSheet({ items: [{ id: "a", label: "A" }], dismissible: false });
    result.then(() => { settled = true; });
    document.querySelector(".sheet-backdrop").click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await Promise.resolve();
    expect(settled).toBe(false);
    document.querySelector('[data-sheet-item="a"]').click();
    await expect(result).resolves.toBe("a");
  });

  it("does not resolve for a disabled item", async () => {
    let settled = false;
    const result = openSheet({ items: [{ id: "a", label: "A", disabled: true }] });
    result.then(() => { settled = true; });
    document.querySelector('[data-sheet-item="a"]').click();
    await Promise.resolve();
    expect(settled).toBe(false);
  });

  it("removes the sheet from the DOM once resolved", async () => {
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector('[data-sheet-item="a"]').click();
    await result;
    expect(sheetEl()).toBeNull();
  });

  it("marks the sheet as a modal dialog for assistive tech", () => {
    openSheet({ title: "Aktionen", items: [{ id: "a", label: "A" }] });
    expect(sheetEl().getAttribute("role")).toBe("dialog");
    expect(sheetEl().getAttribute("aria-modal")).toBe("true");
  });

  it("moves focus into the sheet", () => {
    openSheet({ items: [{ id: "a", label: "A" }] });
    expect(document.activeElement.dataset.sheetItem).toBe("a");
  });

  it("restores focus to the opener when closed", async () => {
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    const result = openSheet({ items: [{ id: "a", label: "A" }] });
    document.querySelector('[data-sheet-item="a"]').click();
    await result;
    expect(document.activeElement).toBe(opener);
  });

  it("renders a title containing markup as text, not as an element", () => {
    openSheet({ title: '<img src=x onerror="alert(1)">', items: [{ id: "a", label: "A" }] });
    expect(sheetEl().querySelector("img")).toBeNull();
    expect(sheetEl().querySelector(".sheet-title").textContent).toContain(
      '<img src=x onerror="alert(1)">'
    );
  });

  it("renders an item label containing markup as text, not as an element", () => {
    openSheet({ items: [{ id: "a", label: '<img src=x onerror="alert(1)">' }] });
    expect(sheetEl().querySelector("img")).toBeNull();
    expect(document.querySelector('[data-sheet-item="a"]').textContent).toContain(
      '<img src=x onerror="alert(1)">'
    );
  });

  it("escapes a quote character in an item id and still resolves with the exact id", async () => {
    const result = openSheet({ items: [{ id: 'a"b', label: "A" }] });
    const items = sheetEl().querySelectorAll("[data-sheet-item]");
    expect(items.length).toBe(1);
    expect(items[0].dataset.sheetItem).toBe('a"b');
    items[0].click();
    await expect(result).resolves.toBe('a"b');
  });
});
