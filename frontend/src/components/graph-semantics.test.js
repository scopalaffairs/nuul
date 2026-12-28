import { describe, it, expect } from "vitest";
import {
  humanizeType,
  formatAxis,
  classifyEdges,
  buildColorMap,
  summarize,
  TYPE_PALETTE,
  OVERFLOW_COLOR,
} from "./graph-semantics.js";

describe("humanizeType", () => {
  it("title-cases snake_case words", () => {
    expect(humanizeType("aspiration_to_action")).toBe("Aspiration To Action");
    expect(humanizeType("wound-to-recovery")).toBe("Wound To Recovery");
  });
  it("returns empty string for falsy input", () => {
    expect(humanizeType(null)).toBe("");
    expect(humanizeType("")).toBe("");
  });
});

describe("formatAxis", () => {
  it("joins parts with an arrow", () => {
    expect(formatAxis(["trauma", "healing"])).toBe("trauma → healing");
  });
  it("handles empty arrays and non-arrays", () => {
    expect(formatAxis([])).toBe("");
    expect(formatAxis(null)).toBe("");
    expect(formatAxis(["only"])).toBe("only");
  });
});

describe("classifyEdges", () => {
  it("splits edges by presence of connection_type", () => {
    const edges = [
      { source: "a", target: "b", connection_type: "x" },
      { source: "a", target: "c", weight: 0.3 },
    ];
    const { semantic, similarity } = classifyEdges(edges);
    expect(semantic).toHaveLength(1);
    expect(similarity).toHaveLength(1);
    expect(semantic[0].connection_type).toBe("x");
  });
  it("handles empty / undefined input", () => {
    expect(classifyEdges([])).toEqual({ semantic: [], similarity: [] });
    expect(classifyEdges(undefined)).toEqual({ semantic: [], similarity: [] });
  });
});

describe("buildColorMap", () => {
  it("orders by count desc then alpha and assigns palette slots", () => {
    const edges = [
      { connection_type: "beta" },
      { connection_type: "alpha" },
      { connection_type: "alpha" },
    ];
    const { colorOf, legend } = buildColorMap(edges);
    expect(legend.map((l) => l.type)).toEqual(["alpha", "beta"]);
    expect(legend[0].count).toBe(2);
    expect(legend[0].label).toBe("Alpha");
    expect(colorOf.get("alpha")).toBe(TYPE_PALETTE[0]);
    expect(colorOf.get("beta")).toBe(TYPE_PALETTE[1]);
  });
  it("uses the overflow color beyond the palette size", () => {
    const edges = TYPE_PALETTE.map((_, i) => ({ connection_type: `t${i}` }));
    edges.push({ connection_type: "zzz_overflow" });
    const { colorOf } = buildColorMap(edges);
    expect(colorOf.get("zzz_overflow")).toBe(OVERFLOW_COLOR);
  });
});

describe("summarize", () => {
  it("counts nodes, total edges, semantic edges, and distinct types", () => {
    const nodes = [{ id: "a" }, { id: "b" }, { id: "c" }];
    const semantic = [
      { connection_type: "x" },
      { connection_type: "x" },
      { connection_type: "y" },
    ];
    const similarity = [{ weight: 0.2 }];
    expect(summarize(nodes, semantic, similarity)).toEqual({
      nodes: 3,
      edges: 4,
      semanticCount: 3,
      typeCount: 2,
    });
  });
});
