import { describe, it, expect, afterEach } from "vitest";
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
});
