/** Where cables leave and enter their boxes, and the lines they follow. No React here. */
export interface Rect { x: number; y: number; width: number; height: number }
export interface Point { x: number; y: number }
/** A place on the way of a line. `back` where it runs against the reading direction. */
export interface Stop extends Point { back?: boolean }
export interface End { source: string; target: string; /** The ways that it takes around other boxes. */ via?: readonly Stop[] }
export interface Port { from: number; to: number }

/**
 * Every link gets a place of its own on the side of a box, in the order in which the other ends lie. So lines do not meet in one point, and do not cross right at the box.
 * The numbers are distances from the middle of that side.
 */
export function portsOf(links: readonly End[], rects: ReadonlyMap<string, Rect>, down: boolean, gap = 14): Port[] {
  const out: Port[] = links.map(() => ({ from: 0, to: 0 })), sides = new Map<string, { i: number; end: "from" | "to"; other: number }[]>();
  const middle = (key: string) => { const r = rects.get(key); return r ? (down ? r.x + r.width / 2 : r.y + r.height / 2) : 0; };
  links.forEach((l, i) => {
    const first = l.via?.[0], last = l.via?.at(-1), across = (p: Point) => (down ? p.x : p.y);
    for (const [key, end, other] of [[l.source, "from", first ? across(first) : middle(l.target)], [l.target, "to", last ? across(last) : middle(l.source)]] as const) { const side = `${end}\n${key}`; sides.set(side, [...(sides.get(side) ?? []), { i, end, other }]); }
  });
  for (const [side, list] of sides) {
    const r = rects.get(side.slice(side.indexOf("\n") + 1)), room = Math.max(0, (r ? (down ? r.width : r.height) : 0) - 22), step = list.length > 1 ? Math.min(gap, room / (list.length - 1)) : 0;
    list.sort((a, b) => a.other - b.other || a.i - b.i).forEach((p, n) => { out[p.i]![p.end] = (n - (list.length - 1) / 2) * step; });
  }
  return out;
}

/**
 * The places where a line has to pass between boxes of a column, as the two ends of a straight piece beside them.
 * `points` is the way that the layout found, from box to box. A line that runs backwards leaves on the usual side, turns, and passes both of its own boxes as well: `ends` are those two, and `beside` how far from them.
 */
export function lanesOf(points: readonly Point[], rects: readonly Rect[], down: boolean, ends?: readonly [Rect, Rect], beside = 11): Stop[] {
  const first = points[0], last = points.at(-1);
  if (!first || !last) return [];
  const along = (p: Point) => (down ? p.y : p.x), over = (p: Point) => (down ? p.x : p.y), make = (a: number, b: number, back: boolean): Stop => ({ ...(down ? { x: b, y: a } : { x: a, y: b }), ...(back ? { back } : {}) });
  const near = (r: Rect) => (down ? r.y : r.x), far = (r: Rect) => near(r) + (down ? r.height : r.width), top = (r: Rect) => (down ? r.x : r.y), low = (r: Rect) => top(r) + (down ? r.width : r.height);
  const back = along(first) > along(last);
  if (back && !ends) return [];
  const out: Stop[] = [];
  for (const p of points.slice(1, -1)) {
    const column = rects.filter((r) => along(p) > near(r) && along(p) < far(r));
    if (!column.length) continue;
    const a = Math.min(...column.map(near)) - 8, b = Math.max(...column.map(far)) + 8, before = out.at(-1);
    if (before && (back ? along(before) <= b : along(before) >= a)) continue; // Columns that overlap are passed in one piece.
    out.push(make(back ? b : a, over(p), back), make(back ? a : b, over(p), back));
  }
  if (!back) return out;
  const [s, t] = ends!, side = (r: Rect, to: number) => (to < (top(r) + low(r)) / 2 ? top(r) - beside : low(r) + beside);
  const leave = side(s, out[0] ? over(out[0]) : (top(t) + low(t)) / 2), enter = side(t, out.length ? over(out.at(-1)!) : (top(s) + low(s)) / 2);
  return [make(far(s) + 12, leave, true), make(near(s) - 12, leave, true), ...out, make(far(t) + 12, enter, true), make(near(t) - 12, enter, true)];
}

export interface Curve { path: string; at: (t: number) => Point }
/** A soft S from the right side of one box to the left side of another, or from the lower side to the upper one, through the lanes on its way. */
export function curve(from: Point, to: Point, down: boolean, via: readonly Stop[] = []): Curve {
  const stops: Stop[] = [from, ...via, to], parts = stops.slice(1).map((b, i) => {
    const a = stops[i]!, way = down ? b.y - a.y : b.x - a.x, turn = !!a.back !== !!b.back, bend = turn ? 20 : (a.back ? -way : way) > 0 ? Math.min(Math.abs(way) * 0.5, 110) : Math.min(220, 60 + Math.abs(way) * 0.35), p = a.back ? -bend : bend, q = b.back ? bend : -bend;
    return { a, b, c: down ? { x: a.x, y: a.y + p } : { x: a.x + p, y: a.y }, d: down ? { x: b.x, y: b.y + q } : { x: b.x + q, y: b.y }, long: Math.abs(b.x - a.x) + Math.abs(b.y - a.y) };
  });
  const total = parts.reduce((n, p) => n + p.long, 0) || 1, mix = (t: number, p: number, q: number, r: number, s: number) => (1 - t) ** 3 * p + 3 * (1 - t) ** 2 * t * q + 3 * (1 - t) * t ** 2 * r + t ** 3 * s;
  return {
    path: `M${from.x},${from.y}${parts.map((p) => ` C${p.c.x},${p.c.y} ${p.d.x},${p.d.y} ${p.b.x},${p.b.y}`).join("")}`,
    at: (t) => { let rest = t * total; for (const p of parts) { if (rest <= p.long || p === parts.at(-1)) { const u = Math.min(1, rest / (p.long || 1)); return { x: mix(u, p.a.x, p.c.x, p.d.x, p.b.x), y: mix(u, p.a.y, p.c.y, p.d.y, p.b.y) }; } rest -= p.long; } return to; },
  };
}

/** Labels lie nearer to the end where fewer links meet, because there the lines are apart. */
export const labelAt = (leaving: number, entering: number): number => (entering > leaving ? 0.42 : leaving > entering ? 0.58 : 0.5);
const TRIES = [0, -0.14, 0.14, -0.26, 0.26, -0.36, 0.36];
/** A place on each line where its label covers neither a box nor another label, as near as possible to the one that was wished for. */
export function placeLabels(labels: readonly { curve: Curve; at: number; width: number }[], boxes: readonly Rect[]): number[] {
  const taken: Rect[] = [], meets = (a: Rect, b: Rect) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  return labels.map((l) => {
    const spots = TRIES.map((d) => l.at + d).filter((t) => t > 0.08 && t < 0.92).map((t) => { const p = l.curve.at(t); return { t, r: { x: p.x - l.width / 2 - 3, y: p.y - 12, width: l.width + 6, height: 24 } }; });
    const best = spots.find((s) => !taken.some((x) => meets(x, s.r)) && !boxes.some((x) => meets(x, s.r))) ?? spots.find((s) => !taken.some((x) => meets(x, s.r))) ?? spots[0]!;
    taken.push(best.r);
    return best.t;
  });
}
/** The line of a link in the middle of its strands, as it will be drawn. */
export function cableOf(link: End, port: Port, rects: ReadonlyMap<string, Rect>, down: boolean): Curve {
  const a = rects.get(link.source)!, b = rects.get(link.target)!;
  return down ? curve({ x: a.x + a.width / 2 + port.from, y: a.y + a.height }, { x: b.x + b.width / 2 + port.to, y: b.y }, down, link.via) : curve({ x: a.x + a.width, y: a.y + a.height / 2 + port.from }, { x: b.x, y: b.y + b.height / 2 + port.to }, down, link.via);
}

/** Thickness of one strand, by how many links it stands for. */
export const strandWidth = (count: number): number => Math.min(3.5, 1.4 + Math.log2(Math.max(1, count)) / 3);
