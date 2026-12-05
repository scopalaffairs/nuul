import { describe, it, expect } from "vitest";
import {
  BOW_PX,
  DEFAULT_RELATION,
  RELATIONS,
  boundaryPoint,
  bowOffset,
  centerOf,
  edgePath,
  effectivelyIdentical,
  normalizeLabel,
  pairKey,
  parallelIndex,
  relationOf,
  sameEndpoints,
} from "./canvas-connections.js";

/**
 * The connection module is pure on purpose: vocabulary, identity and geometry
 * with no DOM anywhere, so the properties that actually decide how edges look
 * and behave can be asserted on numbers instead of on a rendered plane.
 *
 * Two of these guard decisions that were explicitly argued and could
 * plausibly be "simplified" back by a later reader:
 *
 *   * effectivelyIdentical is INTERACTION POLICY. The data model is a
 *     multigraph and nothing may dedupe by {source, target}. This function
 *     exists only so a plain re-drag does not stack an invisible duplicate.
 *   * bowOffset must return exactly 0 for a lone edge. If it ever returns a
 *     small non-zero offset, every single-edge board silently gains a curve.
 */

const rect = (x, y, w = 240, h = 80) => ({ x, y, w, h });
const conn = (over = {}) => ({
  id: "c1", source: "a", target: "b", relation: DEFAULT_RELATION, label: "", ...over,
});

describe("relation vocabulary", () => {
  it("is exactly five relations, and only leads_to is directed", () => {
    expect(Object.keys(RELATIONS).sort()).toEqual(
      ["contrasts", "leads_to", "questions", "relates", "supports"]
    );
    expect(Object.entries(RELATIONS).filter(([, r]) => r.directed).map(([n]) => n))
      .toEqual(["leads_to"]);
  });

  it("gives every relation the label and mark the sheet renders", () => {
    for (const [name, r] of Object.entries(RELATIONS)) {
      expect(r.label, `${name} has no German label`).toBeTruthy();
      expect(r.mark, `${name} has no mark for the sheet row`).toBeTruthy();
    }
  });

  it("coerces an unknown relation to the default rather than throwing", () => {
    expect(relationOf("causes")).toBe(DEFAULT_RELATION);
    expect(relationOf(undefined)).toBe(DEFAULT_RELATION);
    expect(relationOf("leads_to")).toBe("leads_to");
  });

  it("only contrasts is dashed, only supports and questions carry a glyph", () => {
    expect(RELATIONS.contrasts.dash).toBeTruthy();
    expect(RELATIONS.relates.dash).toBeFalsy();
    expect(RELATIONS.supports.glyph).toBe("+");
    expect(RELATIONS.questions.glyph).toBe("?");
    expect(RELATIONS.relates.glyph).toBe("");
  });
});

describe("normalizeLabel", () => {
  it("ignores case, surrounding space and repeated whitespace", () => {
    expect(normalizeLabel("  Same   Avoidance ")).toBe(normalizeLabel("same avoidance"));
  });

  it("treats null and empty as the same empty label", () => {
    expect(normalizeLabel(null)).toBe("");
    expect(normalizeLabel(undefined)).toBe("");
    expect(normalizeLabel("   ")).toBe("");
  });
});

describe("sameEndpoints", () => {
  it("is undirected for an undirected relation", () => {
    expect(sameEndpoints(conn(), conn({ source: "b", target: "a" }))).toBe(true);
  });

  it("is directed for leads_to, because an arrow makes the two distinguishable", () => {
    const forward = conn({ relation: "leads_to" });
    const backward = conn({ relation: "leads_to", source: "b", target: "a" });
    expect(sameEndpoints(forward, backward)).toBe(false);
    expect(sameEndpoints(forward, conn({ relation: "leads_to" }))).toBe(true);
  });

  it("is false for a different pair entirely", () => {
    expect(sameEndpoints(conn(), conn({ target: "z" }))).toBe(false);
  });
});

describe("effectivelyIdentical — interaction policy, not data truth", () => {
  it("collapses a plain re-drag in either direction", () => {
    expect(effectivelyIdentical(conn(), conn({ id: "c2", source: "b", target: "a" })))
      .toBe(true);
  });

  it("does NOT collapse when the relation differs", () => {
    expect(effectivelyIdentical(conn(), conn({ id: "c2", relation: "contrasts" })))
      .toBe(false);
  });

  it("does NOT collapse when the label differs — that is a second reading", () => {
    expect(effectivelyIdentical(
      conn({ label: "eine Lesart" }),
      conn({ id: "c2", label: "eine andere" }),
    )).toBe(false);
  });

  it("treats labels differing only in case and spacing as the same", () => {
    expect(effectivelyIdentical(
      conn({ label: "Dieselbe Vermeidung" }),
      conn({ id: "c2", label: "  dieselbe   vermeidung " }),
    )).toBe(true);
  });

  it("a labelled edge never blocks a fresh plain drag between the same pair", () => {
    const labelled = conn({ label: "vielleicht dieselbe Vermeidung?" });
    const freshDrag = conn({ id: "new", relation: DEFAULT_RELATION, label: "" });
    expect(effectivelyIdentical(labelled, freshDrag)).toBe(false);
  });
});

describe("parallel edges", () => {
  it("pairKey is order-independent", () => {
    expect(pairKey("a", "b")).toBe(pairKey("b", "a"));
    expect(pairKey("a", "b")).not.toBe(pairKey("a", "c"));
  });

  it("a lone edge gets index 0 of 1 and therefore no bow at all", () => {
    const index = parallelIndex([conn()]);
    expect(index.get("c1")).toEqual({ i: 0, n: 1 });
    expect(bowOffset(0, 1)).toBe(0);
  });

  it("two edges between the same pair bow symmetrically apart", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", relation: "contrasts" })]);
    const offsets = ["c1", "c2"].map((id) => {
      const { i, n } = index.get(id);
      return bowOffset(i, n);
    });
    expect(offsets).toEqual([-BOW_PX / 2, BOW_PX / 2]);
    expect(offsets[0] + offsets[1]).toBe(0);
  });

  it("groups by unordered pair, so a reversed edge is still parallel", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", source: "b", target: "a" })]);
    expect(index.get("c1").n).toBe(2);
    expect(index.get("c2").n).toBe(2);
  });

  it("edges between different pairs are each alone", () => {
    const index = parallelIndex([conn(), conn({ id: "c2", target: "z" })]);
    expect(index.get("c1")).toEqual({ i: 0, n: 1 });
    expect(index.get("c2")).toEqual({ i: 0, n: 1 });
  });

  it("orders parallel edges by id, so a repaint does not reshuffle them", () => {
    const forward = parallelIndex([conn({ id: "b1" }), conn({ id: "a1" })]);
    const reversed = parallelIndex([conn({ id: "a1" }), conn({ id: "b1" })]);
    expect(forward.get("a1").i).toBe(reversed.get("a1").i);
    expect(forward.get("a1").i).toBe(0);
  });

  it("three parallel edges put the middle one straight", () => {
    const ids = ["c1", "c2", "c3"];
    const index = parallelIndex(ids.map((id) => conn({ id })));
    expect(bowOffset(index.get("c2").i, 3)).toBe(0);
  });
});

describe("boundaryPoint", () => {
  it("leaves through the right edge for a target due east", () => {
    const p = boundaryPoint(rect(0, 0), 1000, 40);
    expect(p.x).toBeCloseTo(240, 5);
    expect(p.y).toBeCloseTo(40, 5);
  });

  it("leaves through the top edge for a target due north", () => {
    const p = boundaryPoint(rect(0, 0), 120, -1000);
    expect(p.x).toBeCloseTo(120, 5);
    expect(p.y).toBeCloseTo(0, 5);
  });

  it("always lands ON the rect boundary, never inside or beyond it", () => {
    const r = rect(10, 20, 240, 96);
    for (const [tx, ty] of [[500, 500], [-500, 300], [130, -400], [11, 700]]) {
      const p = boundaryPoint(r, tx, ty);
      const onVertical = Math.abs(p.x - r.x) < 1e-6 || Math.abs(p.x - (r.x + r.w)) < 1e-6;
      const onHorizontal = Math.abs(p.y - r.y) < 1e-6 || Math.abs(p.y - (r.y + r.h)) < 1e-6;
      expect(onVertical || onHorizontal, `(${tx},${ty}) did not land on the boundary`).toBe(true);
      expect(p.x).toBeGreaterThanOrEqual(r.x - 1e-6);
      expect(p.x).toBeLessThanOrEqual(r.x + r.w + 1e-6);
      expect(p.y).toBeGreaterThanOrEqual(r.y - 1e-6);
      expect(p.y).toBeLessThanOrEqual(r.y + r.h + 1e-6);
    }
  });

  it("returns a finite point for a target at the centre rather than dividing by zero", () => {
    const p = boundaryPoint(rect(0, 0), 120, 40);
    expect(Number.isFinite(p.x)).toBe(true);
    expect(Number.isFinite(p.y)).toBe(true);
  });
});

describe("edgePath", () => {
  const a = rect(0, 0);
  const b = rect(600, 0);

  it("draws a straight line at zero offset", () => {
    const { d } = edgePath(a, b, 0);
    expect(d).toMatch(/^M[\d.-]+,[\d.-]+L[\d.-]+,[\d.-]+$/);
    expect(d).not.toContain("Q");
  });

  it("attaches to the facing boundaries, not the centres", () => {
    const { d } = edgePath(a, b, 0);
    const [sx, , tx] = d.match(/^M([\d.-]+),([\d.-]+)L([\d.-]+),([\d.-]+)$/).slice(1);
    expect(Number(sx)).toBeCloseTo(240, 1);   // right edge of A
    expect(Number(tx)).toBeCloseTo(600, 1);   // left edge of B
  });

  it("curves at a non-zero offset", () => {
    const { d } = edgePath(a, b, BOW_PX);
    expect(d).toContain("Q");
  });

  it("puts the midpoint between the two cards on a straight edge", () => {
    const { mid } = edgePath(a, b, 0);
    expect(mid.x).toBeCloseTo(420, 1);
    expect(mid.y).toBeCloseTo(40, 1);
  });

  it("pushes the midpoint off the centre line when bowed, and to opposite sides", () => {
    const up = edgePath(a, b, BOW_PX).mid;
    const down = edgePath(a, b, -BOW_PX).mid;
    expect(up.y).not.toBeCloseTo(40, 1);
    expect(up.y - 40).toBeCloseTo(-(down.y - 40), 5);
  });

  it("produces finite coordinates for overlapping cards", () => {
    const { d, mid } = edgePath(rect(0, 0), rect(0, 0), 0);
    expect(d).not.toContain("NaN");
    expect(Number.isFinite(mid.x)).toBe(true);
  });

  it("rounds coordinates so a drag does not churn long decimal paths", () => {
    const { d } = edgePath(rect(0.123456, 0.987654), rect(600.5555, 3.3333), 0);
    for (const n of d.match(/[\d.-]+/g)) {
      expect(n.split(".")[1]?.length ?? 0).toBeLessThanOrEqual(1);
    }
  });
});