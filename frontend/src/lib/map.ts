/**
 * What the map draws, worked out from the answer of the server. No React here.
 * `rolesOf`, `tableOrder`, `heat` and `cellSize` follow CodeArchy (MIT), see THIRD_PARTY_NOTICES.md.
 */
import dagre from "@dagrejs/dagre";
import { lanesOf, type Point, type Stop } from "./cables";
import type { MapData, MapEdge, MapNode } from "./types";

export const edgeId = (e: Pick<MapEdge, "source" | "target">): string => `${e.source}\n${e.target}`;
export interface Box { x: number; y: number; width: number; height: number }

const HEAD = 42, PAD = 16, GAP = 18;
export const sizeOf = (n: MapNode): { width: number; height: number } => (n.kind === "outside" ? { width: 176, height: 58 } : n.kind === "symbol" ? { width: 208, height: 58 } : { width: 228, height: 62 });

/** Stand for everything outside a box, so that lines which enter or leave it are led around its other parts as well. */
const IN = "\0in", OUT = "\0out";

/** Places boxes inside boxes: each opened part is laid out on its own and then takes part in its surroundings as one box. Positions are relative to the parent, the ways of the lines are not. */
export function arrangeMap(nodes: readonly MapNode[], edges: readonly MapEdge[], down = false): { places: Map<string, Box>; ways: Map<string, Stop[]> } {
  const known = new Map(nodes.map((n) => [n.key, n])), kids = new Map<string, MapNode[]>(), places = new Map<string, Box>(), lanes = new Map<string, Map<string, Stop[]>>();
  const parentOf = (n: MapNode) => (known.has(n.parent) ? n.parent : "");
  for (const n of nodes) kids.set(parentOf(n), [...(kids.get(parentOf(n)) ?? []), n]);
  /** The box at the level of `parent` that holds a node, or nothing when it lies outside. */
  const at = (key: string, parent: string): string | undefined => { for (let n = known.get(key); n; n = known.get(n.parent)) if (parentOf(n) === parent) return n.key; };
  /** What a line does in one level: from one part to another, in from outside, or out. */
  const part = (e: MapEdge, parent: string): [string, string] | null => { const a = at(e.source, parent), b = at(e.target, parent); return (!a && !b) || a === b || (parent && (e.source === parent || e.target === parent)) ? null : [a ?? IN, b ?? OUT]; };
  const level = (parent: string): { width: number; height: number } => {
    const list = kids.get(parent) ?? [], size = new Map(list.map((n) => [n.key, n.open && kids.has(n.key) ? level(n.key) : sizeOf(n)]));
    const g = new dagre.graphlib.Graph(), linked = new Set<string>(), inside = edges.filter((e) => { const p = part(e, parent); return p && p[0] !== IN && p[1] !== OUT; }).length;
    g.setGraph({ rankdir: down ? "TB" : "LR", nodesep: 26, edgesep: 22, ranksep: down ? 74 : inside > 10 ? 96 : 132 });
    g.setDefaultEdgeLabel(() => ({}));
    for (const e of edges) {
      const p = part(e, parent);
      if (!p) continue;
      for (const k of p) if (k === IN || k === OUT) g.setNode(k, { width: 0, height: 0 }); else if (!linked.has(k)) { linked.add(k); g.setNode(k, { ...size.get(k)! }); }
      g.setEdge(p[0], p[1], { weight: 1 + Math.log2(e.weight) });
    }
    // The outside lies before and behind everything. Otherwise it would share a column with a box, and lines to it would run through that box.
    for (const k of linked) { if (g.hasNode(IN) && !g.inEdges(k)?.length) g.setEdge(IN, k, { weight: 0 }); if (g.hasNode(OUT) && !g.outEdges(k)?.length) g.setEdge(k, OUT, { weight: 0 }); }
    const [ox, oy] = parent ? [PAD, HEAD + PAD - 4] : [0, 0];
    let drawn = { width: 0, height: 0 };
    if (linked.size) {
      dagre.layout(g);
      const rects = [...linked].map((k) => { const p = g.node(k); return { x: p.x - p.width / 2, y: p.y - p.height / 2, width: p.width, height: p.height }; });
      const rect = new Map([...linked].map((k, i) => [k, rects[i]!])), turns = new Map<string, number>();
      const ways = new Map(g.edges().map((e): [string, Stop[]] => {
        const a = rect.get(e.v), b = rect.get(e.w), n = turns.get(e.v) ?? 0, lane = lanesOf(g.edge(e).points ?? [], rects, down, a && b && [a, b], 9 + (n % 3) * 5);
        if (lane[0]?.back) turns.set(e.v, n + 1);
        return [`${e.v}\n${e.w}`, lane];
      })), points = [...ways.values()].flat();
      // The places for the outside are cut off again. Lanes count, so that a line stays inside the box that it belongs to.
      const cross = points.map((p) => (down ? p.x : p.y)), left = Math.min(...rects.map((r) => r.x), ...(down ? cross : [])), top = Math.min(...rects.map((r) => r.y), ...(down ? [] : cross));
      const right = Math.max(...rects.map((r) => r.x + r.width), ...(down ? cross : [])), low = Math.max(...rects.map((r) => r.y + r.height), ...(down ? [] : cross));
      [...linked].forEach((k, i) => { const r = rects[i]!; places.set(k, { ...r, x: ox + r.x - left, y: oy + r.y - top }); });
      lanes.set(parent, new Map([...ways].map(([k, w]) => [k, w.map((p) => ({ ...p, x: ox + p.x - left, y: oy + p.y - top }))])));
      drawn = { width: right - left, height: low - top };
    }
    // Boxes without lines go into rows below the rest, about as wide as it is.
    const alone = list.filter((n) => !linked.has(n.key)), area = alone.reduce((a, n) => a + (size.get(n.key)!.width + GAP) * (size.get(n.key)!.height + GAP), 0), limit = Math.max(drawn.width, Math.sqrt(area * (down ? 0.9 : 1.8)));
    let x = 0, y = linked.size ? drawn.height + GAP * 1.5 : 0, row = 0, far = drawn.width;
    for (const n of alone) {
      const s = size.get(n.key)!;
      if (x && x + s.width > limit) { x = 0; y += row + GAP; row = 0; }
      places.set(n.key, { x: ox + x, y: oy + y, ...s });
      far = Math.max(far, x + s.width);
      x += s.width + GAP;
      row = Math.max(row, s.height);
    }
    return { width: Math.max(180, far + PAD * 2), height: (alone.length ? y + row : drawn.height) + HEAD + PAD * 2 };
  };
  level("");
  const start = (key: string): Point => { let x = 0, y = 0; for (let k: string = key; places.has(k); k = parentOf(known.get(k)!)) { x += places.get(k)!.x; y += places.get(k)!.y; } return { x, y }; };
  const above = (key: string): string[] => { const out: string[] = []; for (let k = parentOf(known.get(key)!); ; k = parentOf(known.get(k)!)) { out.push(k); if (!k) return out; } };
  // Lines that share a lane lie beside each other in it.
  const ways = new Map<string, Stop[]>(), taken = new Map<string, number>();
  for (const e of edges) {
    if (!known.has(e.source) || !known.has(e.target)) continue;
    const up = above(e.source), into = above(e.target), shared = up.find((k) => into.includes(k)) ?? "", route = [...up.slice(0, up.indexOf(shared) + 1), ...into.slice(0, into.indexOf(shared)).reverse()];
    ways.set(edgeId(e), route.flatMap((parent) => {
      const p = part(e, parent), key = p ? `${p[0]}\n${p[1]}` : "", lane = lanes.get(parent)?.get(key);
      if (!lane?.length) return [];
      const n = taken.get(`${parent}\n${key}`) ?? 0, off = (n % 2 ? 1 : -1) * Math.ceil(n / 2) * 7, s = parent ? start(parent) : { x: 0, y: 0 };
      taken.set(`${parent}\n${key}`, n + 1);
      return lane.map((q) => ({ ...q, x: s.x + q.x + (down ? off : 0), y: s.y + q.y + (down ? 0 : off) }));
    }));
  }
  return { places, ways };
}
export const placeBoxes = (nodes: readonly MapNode[], edges: readonly MapEdge[], down = false): Map<string, Box> => arrangeMap(nodes, edges, down).places;

/** Where to look: everything, or one box, as large as fits. When that would be too small to read, the size stays readable and the view starts at the left and the top. */
export function viewOf(places: ReadonlyMap<string, Box>, parents: ReadonlyMap<string, string>, focus: string | null, width: number, height: number, least: number, /** Room kept free at the lower edge. */ below = 28): { x: number; y: number; zoom: number } {
  const top = 64, side = 28;
  let [left, up, right, low] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [key, b] of places) {
    if (focus ? key !== focus : places.has(parents.get(key) ?? "")) continue;
    let { x, y } = b;
    for (let k = parents.get(key) ?? ""; places.has(k); k = parents.get(k) ?? "") { x += places.get(k)!.x; y += places.get(k)!.y; }
    [left, up, right, low] = [Math.min(left, x), Math.min(up, y), Math.max(right, x + b.width), Math.max(low, y + b.height)];
  }
  if (left > right) return { x: side, y: top, zoom: 1 };
  const [w, h] = [Math.max(1, width - side * 2), Math.max(1, height - top - below)];
  // A large screen has room to draw a small repository larger than life, which is easier to read from where one sits.
  const zoom = Math.min(focus ? 1 : width >= 1600 && height >= 900 ? 1.35 : 1.1, Math.max(least, Math.min(w / (right - left), h / (low - up))));
  const place = (from: number, to: number, room: number, before: number) => before + Math.max(0, (room - (to - from) * zoom) / 2) - from * zoom;
  return { x: place(left, right, w, side), y: place(up, low, h, top), zoom };
}

export interface Roles { chosen: Set<string>; lit: Set<string>; uses: Set<string>; usedBy: Set<string>; within: Set<string> }
/** How a selection lights the map: what it uses, what uses it, and what lies inside it. Everything else fades. */
export function rolesOf(d: Pick<MapData, "nodes" | "edges">, key: string): Roles {
  const up = new Map(d.nodes.map((n) => [n.key, n.parent])), chosen = new Set([key]);
  for (const n of d.nodes) for (let k: string | undefined = n.key; k; k = up.get(k)) if (k === key) { chosen.add(n.key); break; }
  const uses = new Set<string>(), usedBy = new Set<string>(), within = new Set<string>(), lit = new Set(chosen);
  for (const e of d.edges) {
    const from = chosen.has(e.source), to = chosen.has(e.target);
    if (!from && !to) continue;
    (from && to ? within : from ? uses : usedBy).add(edgeId(e));
    lit.add(e.source).add(e.target);
  }
  for (const k of [...lit]) for (let p = up.get(k); p; p = up.get(p)) lit.add(p); // What holds a lit box stays lit.
  return { chosen, lit, uses, usedBy, within };
}

/** The strongest links, and always those of the selection. */
export function strongest(edges: readonly MapEdge[], limit: number, always: ReadonlySet<string> = new Set()): MapEdge[] {
  if (edges.length <= limit) return [...edges];
  const top = new Set([...edges].sort((a, b) => b.weight - a.weight).slice(0, limit).map(edgeId));
  return edges.filter((e) => top.has(edgeId(e)) || always.has(edgeId(e)));
}

// ---- the table -------------------------------------------------------------------
/** Rows and columns: what others rest on comes first, so ordinary links fall below the diagonal and only circles reach above it. */
export function tableOrder(nodes: readonly MapNode[], edges: readonly Pick<MapEdge, "source" | "target">[]): { keys: string[]; circle: Map<string, number> } {
  const leaves = nodes.filter((n) => !n.open), known = new Set(leaves.map((n) => n.key)), next = new Map<string, string[]>(leaves.map((n) => [n.key, []]));
  for (const e of edges) if (known.has(e.source) && known.has(e.target) && e.source !== e.target) next.get(e.source)!.push(e.target);
  // Tarjan, without recursion. Groups come out with what they rely on before them, which is the order that is wanted.
  const index = new Map<string, number>(), low = new Map<string, number>(), on = new Set<string>(), stack: string[] = [], groups: string[][] = [];
  const name = new Map(leaves.map((n) => [n.key, n.label.toLowerCase()])), byName = (a: string, b: string) => name.get(a)!.localeCompare(name.get(b)!);
  for (const root of [...known].sort(byName)) {
    if (index.has(root)) continue;
    const work: { key: string; at: number }[] = [{ key: root, at: 0 }];
    while (work.length) {
      const w = work.at(-1)!, { key } = w;
      if (w.at === 0) { index.set(key, index.size); low.set(key, index.get(key)!); stack.push(key); on.add(key); }
      const to = next.get(key)![w.at++];
      if (to === undefined) {
        work.pop();
        const above = work.at(-1);
        if (above) low.set(above.key, Math.min(low.get(above.key)!, low.get(key)!));
        if (low.get(key) === index.get(key)) { const group = stack.splice(stack.indexOf(key)); group.forEach((k) => on.delete(k)); groups.push(group.sort(byName)); }
      } else if (!index.has(to)) work.push({ key: to, at: 0 });
      else if (on.has(to)) low.set(key, Math.min(low.get(key)!, index.get(to)!));
    }
  }
  return { keys: groups.flat(), circle: new Map(groups.filter((g) => g.length > 1).flatMap((g, i) => g.map((k): [string, number] => [k, i]))) };
}
/** Step 1 to 5 of the shading for a weight, on a log scale. */
export const heat = (weight: number, max: number): number => 1 + Math.min(4, Math.floor((Math.log1p(weight) / Math.log1p(Math.max(1, max))) * 4.999));
export const cellSize = (n: number, room: number): number => Math.max(n > 60 ? 16 : 24, Math.min(48, Math.floor(room / Math.max(1, n))));

// ---- finding places, and drawing changes onto the map --------------------------------
/** The keys to open so that a file can be seen. A package has a key of its own; the server ignores keys that do not exist. */
export function keysTo(path: string): string[] {
  const parts = path.split("/").slice(0, -1);
  return parts.flatMap((_, i) => { const p = parts.slice(0, i + 1).join("/"); return [p, `package:${p}`]; });
}
const holds = (n: MapNode, path: string): boolean => n.kind !== "outside" && n.kind !== "group" && n.kind !== "symbol" && !!n.path && (n.path === path || path.startsWith(`${n.path}/`));
/** The smallest visible box around a path. */
export function boxOf(nodes: readonly MapNode[], path: string): MapNode | undefined {
  let best: MapNode | undefined;
  for (const n of nodes) if (holds(n, path) && (!best || n.path.length > best.path.length)) best = n;
  return best;
}
export interface Mark { count: number; /** Some of them may lie in a neighbouring group instead. */ upTo: boolean }
/** How many of these files each visible box holds. A group lists what it holds; when that list is cut, what no box claims is given to the groups of that folder as a possibility. */
export function marksOf(nodes: readonly MapNode[], paths: Iterable<string>): Map<string, Mark> {
  const out = new Map<string, Mark>(), byKey = new Map(nodes.map((n) => [n.key, n])), groups = new Map<string, MapNode[]>();
  for (const n of nodes) if (n.kind === "group" && !n.open) groups.set(n.parent, [...(groups.get(n.parent) ?? []), n]);
  const add = (key: string, upTo: boolean) => { const m = out.get(key); out.set(key, { count: (m?.count ?? 0) + 1, upTo: !!m?.upTo || upTo }); };
  for (const path of new Set(paths)) {
    const box = boxOf(nodes, path), near = !box || box.open ? groups.get(box?.key ?? "") : undefined;
    const sure = near?.find((g) => g.holds?.some((h) => path === h || path.startsWith(`${h}/`)));
    if (sure) add(sure.key, false);
    else for (const g of near?.filter((x) => !x.holds || x.holds.length >= 500) ?? []) add(g.key, near!.length > 1);
    for (let n = box; n; n = byKey.get(n.parent)) add(n.key, false);
  }
  return out;
}
