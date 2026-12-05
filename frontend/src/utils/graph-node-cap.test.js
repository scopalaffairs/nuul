import { describe, it, expect } from "vitest";
import { capEgoGraph } from "./graph-node-cap.js";

const node = (id) => ({ id });
const edge = (source, target, weight) => ({ source, target, weight });

describe("capEgoGraph", () => {
  it("is a no-op when the graph is already under the cap", () => {
    const nodes = [node("c"), node("a"), node("b")];
    const edges = [edge("c", "a", 1), edge("c", "b", 1)];
    const result = capEgoGraph(nodes, edges, "c", 60);
    expect(result.nodes).toEqual(nodes);
    expect(result.edges).toEqual(edges);
  });

  it("always keeps the centre node even when it would rank last", () => {
    // centre "c" has the weakest incident edge; every other node outranks it.
    const nodes = [node("c"), node("a"), node("b"), node("d")];
    const edges = [
      edge("c", "a", 0.01),
      edge("a", "b", 10),
      edge("b", "d", 10),
      edge("a", "d", 10),
    ];
    const result = capEgoGraph(nodes, edges, "c", 2);
    const ids = result.nodes.map((n) => n.id);
    expect(ids).toContain("c");
    expect(ids.length).toBe(2);
  });

  it("respects the cap", () => {
    const nodes = Array.from({ length: 100 }, (_, i) => node(`n${i}`));
    const edges = nodes.slice(1).map((n, i) => edge("n0", n.id, i + 1));
    const result = capEgoGraph(nodes, edges, "n0", 60);
    expect(result.nodes.length).toBe(60);
  });

  it("drops edges whose endpoints were removed by the cap", () => {
    const nodes = [node("c"), node("a"), node("b"), node("orphan1"), node("orphan2")];
    // "c"-"a" and "c"-"b" are strong and survive; orphan1<->orphan2 is a weak
    // pair disconnected from the centre and should be dropped along with
    // both its endpoints.
    const edges = [
      edge("c", "a", 10),
      edge("c", "b", 9),
      edge("orphan1", "orphan2", 0.1),
    ];
    const result = capEgoGraph(nodes, edges, "c", 3);
    const ids = new Set(result.nodes.map((n) => n.id));
    expect(ids).toEqual(new Set(["c", "a", "b"]));
    for (const e of result.edges) {
      expect(ids.has(e.source)).toBe(true);
      expect(ids.has(e.target)).toBe(true);
    }
    expect(result.edges.some((e) => e.source === "orphan1" || e.target === "orphan1")).toBe(false);
  });

  it("picks the highest-weight nodes, not array order", () => {
    // Node "z" is declared last but has the strongest incident edge; "a" is
    // declared first but is weak. A cap that kept array order would keep
    // "a" and drop "z" — the opposite of what should happen.
    const nodes = [node("c"), node("a"), node("m"), node("z")];
    const edges = [
      edge("c", "a", 0.1),
      edge("c", "m", 0.2),
      edge("c", "z", 5),
    ];
    const result = capEgoGraph(nodes, edges, "c", 2);
    const ids = result.nodes.map((n) => n.id);
    expect(ids).toContain("z");
    expect(ids).not.toContain("a");
  });

  it("is safe on empty input", () => {
    expect(capEgoGraph([], [], "c", 60)).toEqual({ nodes: [], edges: [] });
    expect(capEgoGraph(null, null, "c", 60)).toEqual({ nodes: [], edges: [] });
  });

  it("handles a centre that isn't present in the node list", () => {
    const nodes = [node("a"), node("b"), node("c")];
    const edges = [edge("a", "b", 1), edge("b", "c", 1)];
    const result = capEgoGraph(nodes, edges, "missing-centre", 2);
    expect(result.nodes.length).toBe(2);
  });
});
