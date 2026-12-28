import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { CanvasView } from "./canvas-view.js";
import { saveLayout } from "./canvas-store.js";

/**
 * "The camera survives" has no failing symptom a user would report as a bug —
 * the board just quietly re-centres, and the arrangement they built is gone.
 * GraphView regressed exactly that way once (show() reloaded unconditionally),
 * which is why workspace-state.test.js exists at all.
 *
 * These run the real class against jsdom rather than grepping its source,
 * because the property is behavioural: seed a camera, mount, switch, and the
 * world element must sit exactly where the user left it. d3.zoom attaches its
 * listeners fine in jsdom; no gesture simulation is needed — the camera is
 * driven through state, the way show() drives it.
 */

let originalFetch;
beforeEach(() => {
  originalFetch = globalThis.fetch;
  localStorage.clear();
  document.body.innerHTML = `<div id="host"></div>`;
});

const host = () => document.getElementById("host");

function mountedView() {
  const view = new CanvasView({});
  view.mount(host());
  return view;
}

describe("CanvasView chrome", () => {
  it("uses monochrome local SVG icons for board actions", () => {
    const view = mountedView();
    expect(view.root.querySelector('[data-act="new"] .icon-plus')).toBeTruthy();
    expect(view.root.querySelector('[data-act="boards"] .icon-folder-open')).toBeTruthy();
    expect(view.root.querySelector('[data-act="save"] .icon-floppy-disk')).toBeTruthy();
    expect(view.root.querySelector('[data-act="add"] .icon-file-circle-plus')).toBeTruthy();
    expect(view.root.querySelector(".cv-actions").textContent).not.toMatch(/[🗂💾]/u);
  });

  it("gives all four bar buttons the same form: icon, label, aria-label", () => {
    const view = mountedView();
    const buttons = [...view.root.querySelectorAll(".cv-actions .toolbar-btn")];
    expect(buttons.map((b) => b.querySelector(".toolbar-btn-label")?.textContent)).toEqual(["Neu", "Öffnen", "Speichern", "Notiz"]);
    for (const b of buttons) {
      expect(b.querySelector("svg.icon"), `${b.dataset.act} icon`).toBeTruthy();
      // The label is hidden below 640px, so the name has to live on the button, and it has to contain the visible label.
      expect(b.getAttribute("aria-label").toLowerCase(), `${b.dataset.act} aria-label`).toContain(b.querySelector(".toolbar-btn-label").textContent.toLowerCase());
    }
  });
});

describe("CanvasView card actions", () => {
  const injectedCss = () => [...document.querySelectorAll("style")].map((s) => s.textContent).join("\n");

  it("shows Zum Werk hinzufügen on hover, focus within and the current card only, without leaving the tab order", () => {
    const view = mountedView();
    const rule = (sel) => injectedCss().match(new RegExp(`${sel.replace(/[.:]/g, "\\$&")}\\s*\\{([^}]*)\\}`))?.[1] ?? "";
    const css = injectedCss();
    const outsideHover = css.replace(/@media \(hover:hover\)\{[\s\S]*$/, "");
    const hoverBlock = css.slice(outsideHover.length);

    // Hidden by opacity: display:none or visibility:hidden would take the button out of keyboard reach.
    const base = rule(".cv-card-add-work");
    expect(base, "without hover the button stays visible").not.toMatch(/opacity:0|pointer-events:none/);
    expect(css).not.toMatch(/\.cv-card-add-work\{[^}]*(display:\s*none|visibility:\s*hidden)/);
    // 44px floor below 1024px stays on the button itself.
    expect(base).toMatch(/min-height:44px/);

    expect(outsideHover, "hover belongs inside @media (hover:hover)").not.toMatch(/\.cv-card:hover \.cv-card-add-work/);
    expect(hoverBlock).toMatch(/\.cv-card-add-work\{opacity:0;pointer-events:none\}/);
    expect(hoverBlock).toMatch(/\.cv-card:hover \.cv-card-add-work,\s*\.cv-card:focus-within \.cv-card-add-work,\s*\.cv-card\.is-current \.cv-card-add-work\{opacity:1;pointer-events:auto\}/);

    view.state.cards.set("n1", { x: 0, y: 0, title: "T", snippet: "" });
    view._renderCard("n1");
    const button = view.root.querySelector(".cv-card-add-work");
    expect(button.tagName).toBe("BUTTON");
    expect(button.hidden).toBe(false);
    expect(button.tabIndex).toBe(0);
  });
});

const worldTransform = (view) => view.worldEl.style.transform;

describe("CanvasView plane and camera", () => {
  it("normalizes an invalid persisted board work id to null", () => {
    saveLayout({
      camera: null,
      cards: {},
      canvas: { id: "canvas-1", title: "Board", workId: "not-a-uuid" },
    });

    const view = mountedView();

    expect(view.state.canvas.workId).toBeNull();
    view._flushSave();
    expect(JSON.parse(localStorage.getItem("agentic_canvas_layout")).canvas.workId).toBeNull();
  });

  it("restores the persisted camera on mount", () => {
    saveLayout({ camera: { x: 12, y: -40, k: 1.5 }, cards: {} });
    const view = mountedView();
    expect(view.state.camera).toEqual({ x: 12, y: -40, k: 1.5 });
  });

  it("applies the camera to the world element", () => {
    saveLayout({ camera: { x: 12, y: -40, k: 1.5 }, cards: {} });
    const view = mountedView();
    // Piecemeal on purpose: the exact string is the implementation's choice,
    // the three numbers are the contract.
    expect(worldTransform(view)).toContain("12px");
    expect(worldTransform(view)).toContain("-40px");
    expect(worldTransform(view)).toContain("1.5");
  });

  it("starts at the identity transform when nothing was persisted", () => {
    const view = mountedView();
    expect(view.state.camera).toBeNull();
    const t = worldTransform(view);
    expect(t).toContain("0px");
    expect(t).toContain("scale(1)");
  });

  it("show() re-applies the camera — the switch is lossless", () => {
    const view = mountedView();
    view.state.camera = { x: 5, y: 6, k: 2 };
    view.show(null);
    expect(worldTransform(view)).toContain("5px");
    expect(worldTransform(view)).toContain("6px");
    expect(worldTransform(view)).toContain("scale(2)");
  });

  it("a zoom gesture writes state.camera and persists it", () => {
    const view = mountedView();
    // Drive the zoom behaviour the way d3 does: through its own API, so the
    // same handler runs that a wheel/pinch would trigger.
    view._setCamera({ x: 30, y: 10, k: 0.5 });
    expect(view.state.camera).toEqual({ x: 30, y: 10, k: 0.5 });
    expect(worldTransform(view)).toContain("30px");
    view._flushSave();
    expect(JSON.parse(localStorage.getItem("agentic_canvas_layout")).camera)
      .toEqual({ x: 30, y: 10, k: 0.5 });
  });

  it("hide() flushes a pending debounced save — nothing is lost on a switch", () => {
    const view = mountedView();
    view._setCamera({ x: 1, y: 2, k: 1 });
    view._scheduleSave();
    view.hide();
    expect(JSON.parse(localStorage.getItem("agentic_canvas_layout")).camera)
      .toEqual({ x: 1, y: 2, k: 1 });
  });
});

/**
 * Cards. Same rationale as the camera tests above: these run the real class
 * with a mocked fetch, because a card that silently never appears — or a tap
 * that drags — has no error to read, only a user who stops trusting the board.
 * Pointer handlers are called directly with stand-in events: the gesture
 * plumbing (threshold, tap-vs-drag) is the logic under test, not jsdom's
 * event dispatch.
 */
describe("CanvasView cards", () => {
  const okJson = (body) => Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
  const NOTE = { id: "n1", content: "# Erster Titel\n\nEtwas Fließtext zum Andenken." };

  function viewWithFetch(fetchImpl, extra = {}) {
    globalThis.fetch = vi.fn(fetchImpl);
    const view = new CanvasView({ onOpenNote: vi.fn(), ...extra });
    view.mount(host());
    return view;
  }

  afterEach(() => { globalThis.fetch = originalFetch; });

  it("adding a note puts a card in state and in the DOM", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");

    const card = view.state.cards.get("n1");
    expect(card, "no card in state").toBeTruthy();
    expect(card.title).toBe("Erster Titel");
    expect(card.snippet).toContain("Fließtext");
    expect(Number.isFinite(card.x) && Number.isFinite(card.y)).toBe(true);

    const el = view.worldEl.querySelector('.cv-card[data-id="n1"]');
    expect(el, "no card element in the world").toBeTruthy();
    expect(el.textContent).toContain("Erster Titel");
  });

  it("persists a new card's position", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");
    view._flushSave();
    const stored = JSON.parse(localStorage.getItem("agentic_canvas_layout")).cards;
    expect(stored.n1).toEqual({ x: view.state.cards.get("n1").x, y: view.state.cards.get("n1").y });
  });

  it("restores persisted cards on mount, content fetched in place", async () => {
    saveLayout({ camera: null, cards: { n1: { x: 40, y: 50 } } });
    const view = viewWithFetch(() => okJson(NOTE));
    await view._hydration;

    const el = view.worldEl.querySelector('.cv-card[data-id="n1"]');
    expect(el, "persisted card was not rendered").toBeTruthy();
    expect(el.textContent).toContain("Erster Titel");
    expect(view.state.cards.get("n1")).toMatchObject({ x: 40, y: 50 });
  });

  it("removing a card keeps the note — no DELETE is ever issued", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");
    view._removeCard("n1");

    expect(view.state.cards.has("n1")).toBe(false);
    expect(view.worldEl.querySelector('.cv-card[data-id="n1"]')).toBeNull();
    for (const call of globalThis.fetch.mock.calls) {
      expect(call[1]?.method ?? "GET", "a card removal hit the network with a write").toBe("GET");
      expect(String(call[0]), "removal must not touch the note's URL").not.toMatch(/DELETE/);
    }
    view._flushSave();
    expect(JSON.parse(localStorage.getItem("agentic_canvas_layout")).cards).toEqual({});
  });

  it("refuses to add a note that is already on the board", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");
    const callsBefore = globalThis.fetch.mock.calls.length;
    await view._addNote("n1");
    expect(view.worldEl.querySelectorAll('.cv-card[data-id="n1"]').length).toBe(1);
    expect(globalThis.fetch.mock.calls.length, "a duplicate add re-fetched the note").toBe(callsBefore);
  });

  it("filters board members out of picker candidates", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");
    const candidates = view._available([
      { message_id: "n1", content: "x" },
      { message_id: "n2", content: "y" },
    ]);
    expect(candidates.map((n) => n.message_id)).toEqual(["n2"]);
  });

  it("a tap opens the note in the editor; a drag moves the card instead", async () => {
    const view = viewWithFetch(() => okJson(NOTE));
    await view._addNote("n1");
    const before = { x: view.state.cards.get("n1").x, y: view.state.cards.get("n1").y };
    const ev = (x, y) => ({ pointerId: 1, clientX: x, clientY: y, stopPropagation() {}, preventDefault() {} });

    // Tap: press and release inside the threshold → open, position unchanged.
    view._onCardPointerDown("n1", ev(100, 100));
    view._onCardPointerUp("n1", ev(101, 102));
    expect(view.onOpenNote).toHaveBeenCalledWith("n1", { leave: true });
    expect(view.state.cards.get("n1")).toMatchObject(before);

    // Drag: beyond the threshold → position changes, no open.
    view.onOpenNote.mockClear();
    view._onCardPointerDown("n1", ev(100, 100));
    view._onCardPointerMove("n1", ev(160, 140));
    view._onCardPointerUp("n1", ev(160, 140));
    expect(view.onOpenNote, "a drag opened the note").not.toHaveBeenCalled();
    expect(view.state.cards.get("n1").x).toBeGreaterThan(before.x);
    expect(view.state.cards.get("n1").y).toBeGreaterThan(before.y);
  });

  it("moving a canvas card never calls the work endpoint", async () => {
    const onAddNoteToWork = vi.fn();
    const view = viewWithFetch(() => okJson(NOTE), { onAddNoteToWork });
    await view._addNote("n1");
    const ev = (x, y) => ({ pointerId: 1, clientX: x, clientY: y, stopPropagation() {}, preventDefault() {} });

    view._onCardPointerDown("n1", ev(100, 100));
    view._onCardPointerMove("n1", ev(180, 140));
    view._onCardPointerUp("n1", ev(180, 140));

    expect(globalThis.fetch.mock.calls.some(([url]) => String(url).includes("/api/works"))).toBe(false);
    expect(onAddNoteToWork).not.toHaveBeenCalled();
  });

  it("adds a card note to the work only when its explicit action is pressed", async () => {
    const onAddNoteToWork = vi.fn();
    const view = viewWithFetch(() => okJson(NOTE), { onAddNoteToWork });
    await view._addNote("n1");

    view._cardEl("n1").querySelector('[data-action="add-note-to-work"]').click();

    expect(onAddNoteToWork).toHaveBeenCalledWith("n1", "Erster Titel");
  });

  it("showNote adds an absent note to the board", async () => {
    const view = viewWithFetch(() => okJson(NOTE));

    await view.showNote("n1");

    expect(view.state.cards.has("n1")).toBe(true);
  });
});
