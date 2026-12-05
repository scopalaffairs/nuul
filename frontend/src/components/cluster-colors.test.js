import { describe, it, expect } from "vitest";
import { clusterColor, CENTER_COLOR, UNCLUSTERED_COLOR } from "./cluster-colors.js";

describe("clusterColor", () => {
  it("is deterministic for the same id", () => {
    expect(clusterColor(3)).toBe(clusterColor(3));
  });
  it("returns distinct values for different ids", () => {
    expect(clusterColor(0)).not.toBe(clusterColor(1));
  });
  it("returns an hsl string in the tuned ramp", () => {
    expect(clusterColor(2)).toMatch(/^hsl\(\d+(\.\d+)?, 70%, 62%\)$/);
  });
  it("falls back for null / non-finite", () => {
    expect(clusterColor(null)).toBe(UNCLUSTERED_COLOR);
    expect(clusterColor(undefined)).toBe(UNCLUSTERED_COLOR);
    expect(clusterColor(NaN)).toBe(UNCLUSTERED_COLOR);
  });
  it("exports the constants", () => {
    expect(CENTER_COLOR).toBe("#e4e4e7");
    expect(UNCLUSTERED_COLOR).toBe("#5b6573");
  });
});
