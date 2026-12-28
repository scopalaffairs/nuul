import { describe, it, expect, afterEach } from "vitest";
import toast from "./toast.js";

/**
 * Toast was the one place icons were built imperatively rather than in a
 * template literal, so converting it off Font Awesome was the least mechanical
 * part of dropping the CDN — and the least visible if it went wrong. A toast
 * with a missing icon still shows its message; nobody files that bug.
 *
 * Two shapes in particular have no other guard:
 *
 *  - `show().update(msg, type)` used to re-type the icon by assigning a class.
 *    An <svg> carries baked-in path data, so the element has to be replaced.
 *    Assigning `.className` on the svg would silently leave the old glyph.
 *  - `action()` builds its icon with createElement, and its `icon` option is
 *    public API that changed meaning (Font Awesome class → sprite name).
 */

/** Clear the toasts, never the container. Toast is a singleton that captured
 *  its container element at import time — remove that node and every later
 *  toast is appended to a detached element, which reads as "no toast rendered"
 *  in every test after the first. */
afterEach(() => {
  document.querySelectorAll(".toast").forEach((el) => el.remove());
});

function iconOf(el) {
  return el.querySelector("svg.icon");
}

describe("toast icons", () => {
  it("renders an svg for every toast type", () => {
    for (const type of ["success", "error", "warning", "info", "loading"]) {
      toast.show(`msg ${type}`, type);
      const el = [...document.querySelectorAll(".toast")].pop();
      const svg = iconOf(el);
      expect(svg, `${type} toast has no sprite icon`).toBeTruthy();
      expect(svg.querySelector("path")?.getAttribute("d")?.length).toBeGreaterThan(40);
    }
  });

  it("spins the loading icon and only the loading icon", () => {
    toast.show("lädt", "loading");
    expect(iconOf(document.querySelector(".toast")).classList.contains("icon-spin")).toBe(true);
    document.querySelectorAll(".toast").forEach((el) => el.remove());

    toast.show("fertig", "success");
    expect(iconOf(document.querySelector(".toast")).classList.contains("icon-spin")).toBe(false);
  });

  it("replaces the icon element when update() re-types a toast", () => {
    const handle = toast.show("lädt", "loading");
    const el = document.querySelector(".toast");
    const before = iconOf(el).getAttribute("class");

    handle.update("gespeichert", "success");

    const after = iconOf(el);
    expect(after, "update() removed the icon instead of replacing it").toBeTruthy();
    expect(after.getAttribute("class")).not.toBe(before);
    expect(after.classList.contains("icon-circle-check")).toBe(true);
    expect(after.classList.contains("icon-spin")).toBe(false);
    expect(el.querySelector(".toast-message").textContent).toBe("gespeichert");
    // One icon, not two: assigning outerHTML replaces in place, but a careless
    // insert would leave the old glyph sitting next to the new one.
    expect(el.querySelectorAll("svg.icon")).toHaveLength(1);
  });

  it("gives a rich toast both a type icon and a close icon", () => {
    toast.action("Kanten fehlen", { type: "warning", title: "Layer 1 zuerst" });
    const el = document.querySelector(".toast-rich");
    expect(iconOf(el.querySelector(".toast-icon")).classList.contains("icon-triangle-exclamation")).toBe(true);
    expect(iconOf(el.querySelector(".toast-close")).classList.contains("icon-xmark")).toBe(true);
  });

  it("accepts a sprite name for action()'s icon option", () => {
    toast.action("Notiz gespeichert", { icon: "floppy-disk" });
    const el = document.querySelector(".toast-rich");
    expect(iconOf(el.querySelector(".toast-icon")).classList.contains("icon-floppy-disk")).toBe(true);
  });

  /** The message is user-controlled in places (error strings, note titles).
   *  show() interpolates it into innerHTML, which predates this change — this
   *  asserts the icon swap did not make it worse by moving anything else into
   *  an interpolated attribute. */
  it("keeps action()'s message as text, not markup", () => {
    toast.action('<img src=x onerror="x">');
    const el = document.querySelector(".toast-rich");
    expect(el.querySelector("img")).toBeNull();
    expect(el.querySelector(".toast-message").textContent).toBe('<img src=x onerror="x">');
  });
});
