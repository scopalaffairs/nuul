import { describe, it, expect, beforeEach } from "vitest";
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

beforeEach(() => {
  localStorage.clear();
  document.body.innerHTML = `<div id="host"></div>`;
});

const host = () => document.getElementById("host");

function mountedView() {
  const view = new CanvasView({});
  view.mount(host());
  return view;
}

const worldTransform = (view) => view.worldEl.style.transform;

describe("CanvasView plane and camera", () => {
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
