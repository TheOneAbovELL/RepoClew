import type { ControlFlow } from "./types";

type Node = ControlFlow["nodes"][number];
type Edge = ControlFlow["edges"][number];
export interface Jump { from: number; to: number; lane: number; kind: Edge["kind"] }
export interface Rail { nodes: Node[]; edges: Edge[]; adjacent: boolean[]; jumps: Jump[]; lanes: number }

/** Steps in source order. Edges to the next step are a straight line; all others get a lane in the gutter, short ones innermost. */
export function railOf(d: Pick<ControlFlow, "nodes" | "edges">): Rail {
  // A docstring is a step for the parser, but nothing happens there.
  const quiet = new Set(d.nodes.filter((n) => n.kind === "step" && /^[rubf]*("""|''')/i.test(n.label)).map((n) => n.id));
  let edges = d.edges;
  for (const id of quiet) {
    const next = edges.find((e) => e.source === id)?.target;
    edges = edges.filter((e) => e.source !== id).flatMap((e) => (e.target !== id ? [e] : next ? [{ ...e, target: next }] : []));
  }
  const nodes = d.nodes.filter((n) => !quiet.has(n.id)), at = new Map(nodes.map((n, i) => [n.id, i]));
  const adjacent = nodes.map(() => false), jumps: Jump[] = [];
  for (const e of edges) {
    const from = at.get(e.source), to = at.get(e.target);
    if (from === undefined || to === undefined) continue;
    if (to === from + 1) adjacent[from] = true;
    else jumps.push({ from, to, lane: 0, kind: e.kind });
  }
  const span = (j: Jump): [number, number] => [Math.min(j.from, j.to), Math.max(j.from, j.to)];
  jumps.sort((a, b) => Math.abs(a.to - a.from) - Math.abs(b.to - b.from) || a.from - b.from);
  const used: [number, number][][] = [];
  for (const j of jumps) {
    const [lo, hi] = span(j);
    let lane = used.findIndex((l) => l.every(([a, b]) => hi < a || lo > b));
    if (lane < 0) lane = used.push([]) - 1;
    used[lane]!.push([lo, hi]);
    j.lane = lane;
  }
  return { nodes, edges, adjacent, jumps, lanes: used.length };
}
