/**
 * Client-side node cap for the ego graph on phones.
 *
 * The ego-graph endpoint takes no query parameters (verified against
 * graph-view.js's fetch call — nothing to request a smaller graph with), so
 * a dense neighbourhood always arrives in full. On a 390px screen that's
 * both unreadable and expensive for d3-force to settle, so we trim the
 * already-fetched graph before it's ever handed to the simulation.
 *
 * Pure and DOM-free so the retention rule (and the edge-dropping it forces)
 * can be unit-tested without d3 or a browser.
 */

/**
 * @param {Array<{id:string}>} nodes  raw ego-graph nodes
 * @param {Array<{source:string,target:string,weight?:number}>} edges raw ego-graph edges
 * @param {string} centreId  the note the ego graph is centred on — always kept
 * @param {number} maxNodes  cap on the number of returned nodes
 * @returns {{nodes:Array, edges:Array}}
 */
export function capEgoGraph(nodes, edges, centreId, maxNodes) {
  const safeNodes = Array.isArray(nodes) ? nodes : [];
  const safeEdges = Array.isArray(edges) ? edges : [];

  if (!safeNodes.length || safeNodes.length <= maxNodes) {
    return { nodes: safeNodes, edges: safeEdges };
  }

  // Retention signal: total incident edge weight — the same `weight` field
  // graph-view.js's `_maxW` is derived from (Math.max(...edges.map(e =>
  // e.weight || 0))). A node touched by several strong edges is more central
  // to the neighbourhood than one touched by a single weak edge, which plain
  // degree (edge count) can't distinguish.
  const score = new Map(safeNodes.map((n) => [n.id, 0]));
  for (const e of safeEdges) {
    const w = e.weight || 0;
    if (score.has(e.source)) score.set(e.source, score.get(e.source) + w);
    if (score.has(e.target)) score.set(e.target, score.get(e.target) + w);
  }

  const centre = safeNodes.find((n) => n.id === centreId) || null;
  const ranked = safeNodes
    .filter((n) => n.id !== centreId)
    .sort((a, b) => (score.get(b.id) || 0) - (score.get(a.id) || 0));

  const budget = centre ? Math.max(0, maxNodes - 1) : maxNodes;
  const keep = centre ? [centre, ...ranked.slice(0, budget)] : ranked.slice(0, budget);

  const keepIds = new Set(keep.map((n) => n.id));
  const keptEdges = safeEdges.filter((e) => keepIds.has(e.source) && keepIds.has(e.target));

  return { nodes: keep, edges: keptEdges };
}
