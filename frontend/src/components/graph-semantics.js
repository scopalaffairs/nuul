/**
 * Pure helpers for the constellation knowledge graph.
 * No DOM and no force-graph import — safe to unit test in plain node.
 */

// Legible palette drawn from the app's existing color tokens.
export const TYPE_PALETTE = [
  "#a78bfa", // violet
  "#06b6d4", // cyan
  "#22c55e", // green
  "#f59e0b", // amber
  "#f472b6", // rose
  "#2dd4bf", // teal
  "#818cf8", // indigo
  "#a3e635", // lime
];

// Dim grey-blue for Layer-1-only ("similarity") edges.
export const SIMILARITY_COLOR = "#5b6573";

// Neutral hue for connection types beyond the palette size.
export const OVERFLOW_COLOR = "#94a3b8";

/** snake_case / kebab-case → Title Case words. "aspiration_to_action" → "Aspiration To Action". */
export function humanizeType(type) {
  if (!type) return "";
  return String(type)
    .replace(/[_-]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/** ["trauma","healing"] → "trauma → healing". Empty / non-array → "". */
export function formatAxis(axis) {
  if (!Array.isArray(axis)) return "";
  return axis
    .filter((p) => p != null && String(p).trim() !== "")
    .join(" → ");
}

/** Partition edges by presence of a truthy connection_type. */
export function classifyEdges(edges) {
  const semantic = [];
  const similarity = [];
  for (const e of edges || []) {
    if (e && e.connection_type) semantic.push(e);
    else similarity.push(e);
  }
  return { semantic, similarity };
}

/**
 * Assign a stable color to each distinct connection_type.
 * Order: descending count, ties broken alphabetically.
 * Returns { colorOf: Map<type,hex>, legend: [{type,label,count,color}] }.
 */
export function buildColorMap(semanticEdges) {
  const counts = new Map();
  for (const e of semanticEdges || []) {
    counts.set(e.connection_type, (counts.get(e.connection_type) || 0) + 1);
  }
  const ordered = [...counts.entries()].sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0])
  );
  const colorOf = new Map();
  const legend = ordered.map(([type, count], i) => {
    const color = i < TYPE_PALETTE.length ? TYPE_PALETTE[i] : OVERFLOW_COLOR;
    colorOf.set(type, color);
    return { type, label: humanizeType(type), count, color };
  });
  return { colorOf, legend };
}

/** Top-line counts for the stats panel. */
export function summarize(nodes, semantic, similarity) {
  const typeCount = new Set((semantic || []).map((e) => e.connection_type)).size;
  return {
    nodes: (nodes || []).length,
    edges: (semantic || []).length + (similarity || []).length,
    semanticCount: (semantic || []).length,
    typeCount,
  };
}
