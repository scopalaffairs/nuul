import { describe, it, expect, afterEach } from "vitest";
import { confirmAction } from "./confirm.js";
import { closeAllSheets } from "../components/sheet.js";

afterEach(() => {
  closeAllSheets();
  document.body.innerHTML = "";
});

describe("confirmAction", () => {
  it("shows the title and message", () => {
    confirmAction({ title: "Notiz löschen?", message: "Kann nicht rückgängig gemacht werden." });
    const text = document.querySelector(".sheet").textContent;
    expect(text).toContain("Notiz löschen?");
    expect(text).toContain("Kann nicht rückgängig gemacht werden.");
  });

  it("resolves true when confirmed", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.querySelector('[data-sheet-item="confirm"]').click();
    await expect(result).resolves.toBe(true);
  });

  it("resolves false when cancelled", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.querySelector('[data-sheet-item="cancel"]').click();
    await expect(result).resolves.toBe(false);
  });

  it("resolves false when dismissed with Escape", async () => {
    const result = confirmAction({ title: "X", message: "Y" });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await expect(result).resolves.toBe(false);
  });

  it("uses German defaults for the buttons", () => {
    confirmAction({ title: "X", message: "Y" });
    expect(document.querySelector('[data-sheet-item="confirm"]').textContent).toContain("Löschen");
    expect(document.querySelector('[data-sheet-item="cancel"]').textContent).toContain("Abbrechen");
  });

  it("honours custom labels", () => {
    confirmAction({ title: "X", message: "Y", confirmLabel: "Fortfahren", cancelLabel: "Zurück" });
    expect(document.querySelector('[data-sheet-item="confirm"]').textContent).toContain("Fortfahren");
    expect(document.querySelector('[data-sheet-item="cancel"]').textContent).toContain("Zurück");
  });
});
