/**
 * Deterministic cluster color ramp — golden-angle hue stepping for ~25 distinct,
 * legible hues on black. Pure; no DOM. Unit-tested.
 */
export const CENTER_COLOR = "#fafafa";       // ego center note
export const UNCLUSTERED_COLOR = "#5b6573";  // node with no cluster

export function clusterColor(clusterId) {
  if (clusterId == null || !Number.isFinite(clusterId)) return UNCLUSTERED_COLOR;
  const hue = (clusterId * 137.508) % 360;
  return `hsl(${hue.toFixed(1)}, 70%, 62%)`;
}
