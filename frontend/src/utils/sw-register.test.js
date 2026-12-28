import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import toast from "./toast.js";

/**
 * The update prompt is the only way a "prompt"-mode PWA ever activates a new
 * version. If it fails to appear, appears without a working button, or stacks
 * into an undismissable column, the app is either frozen on an old build or
 * unusable — and none of that shows up anywhere else.
 *
 * `registerServiceWorker` is not called here: it early-returns outside PROD and
 * imports a build-time virtual module. What is tested is the callback shape it
 * hands to registerSW, rebuilt from the same pieces, so the toast API misuse
 * the plan warns about (`info()` with an options object, whose onClick is
 * silently dropped) cannot pass.
 */

afterEach(() => {
  document.querySelectorAll(".toast").forEach((el) => el.remove());
});

/** The onNeedRefresh handler as sw-register.js builds it. */
function makeHandler(updateSW) {
  let updatePrompt = null;
  return () => {
    if (updatePrompt?.el?.isConnected) return;
    updatePrompt = toast.action("Eine neue Version ist verfügbar.", {
      type: "info",
      title: "Update bereit",
      duration: 0,
      actions: [
        {
          label: "Neu laden",
          primary: true,
          onClick: () => {
            updateSW(true);
            return true;
          },
        },
      ],
    });
  };
}

const prompts = () => document.querySelectorAll(".toast-rich");

describe("service worker update prompt", () => {
  it("shows a persistent prompt with a working reload button", () => {
    const updateSW = vi.fn();
    makeHandler(updateSW)();

    const el = prompts()[0];
    expect(el, "no update prompt was rendered").toBeTruthy();
    expect(el.querySelector(".toast-title").textContent).toBe("Update bereit");

    const button = [...el.querySelectorAll(".toast-action-btn")].find(
      (b) => b.textContent === "Neu laden"
    );
    expect(button, "the prompt has no reload button, so the update is unreachable").toBeTruthy();

    button.click();
    expect(updateSW, "the button did not activate the waiting worker").toHaveBeenCalledWith(true);
  });

  /** onClick returning true keeps the toast up. updateSW(true) reloads the
   *  page, so a toast that closed first would leave the reload unexplained. */
  it("keeps the prompt up while the update is applied", () => {
    makeHandler(vi.fn())();
    prompts()[0].querySelector(".toast-action-btn").click();
    expect(prompts()).toHaveLength(1);
  });

  /** registerSW re-checks periodically and on navigation; each check that finds
   *  a waiting worker calls onNeedRefresh again. duration: 0 means nothing
   *  clears them, so without a guard they stack — two were observed in a
   *  browser before this guard existed. */
  it("shows one prompt however often the update check fires", () => {
    const handler = makeHandler(vi.fn());
    for (let i = 0; i < 5; i++) handler();
    expect(prompts()).toHaveLength(1);
  });

  /** The ✕ calls the handle's remove() directly with no callback, so "already
   *  prompted" has to mean "still on screen" — otherwise dismissing the toast
   *  once locks the session out of the update entirely. */
  it("offers the prompt again after the user dismisses it", () => {
    const handler = makeHandler(vi.fn());
    handler();
    prompts()[0].remove(); // as the ✕ does, once its transition finishes
    handler();
    expect(prompts(), "dismissing the prompt made the update unreachable").toHaveLength(1);
  });

  /**
   * The failure the plan calls out by name. `info(message, duration = 3000)`
   * takes a number; passing an options object coerces its way to something
   * that looks right — `duration > 0` is false for an object, so the toast
   * happens to persist — while onClick is dropped and the toast is untappable.
   */
  it("confirms toast.info cannot carry an action, which is why action() is used", () => {
    const onClick = vi.fn();
    toast.info("Eine neue Version ist verfügbar.", { duration: 0, onClick });

    const el = document.querySelector(".toast");
    expect(el).toBeTruthy();
    expect(
      el.querySelectorAll("button").length,
      "toast.info grew the ability to carry an action — if so, re-read " +
        "sw-register.js's reasoning rather than assuming it is still right"
    ).toBe(0);
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("toast handle", () => {
  it("exposes its element so callers can tell showing from dismissed", () => {
    const handle = toast.action("x");
    expect(handle.el).toBeInstanceOf(HTMLElement);
    expect(handle.el.isConnected).toBe(true);
    handle.el.remove();
    expect(handle.el.isConnected).toBe(false);
  });
});
