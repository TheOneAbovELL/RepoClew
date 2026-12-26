import type { TreeFile } from "./types";

export interface Tile { path: string; name: string; folder: boolean; /** A folder that is drawn as a frame, with its parts as tiles of their own. */ open: boolean; lines: number; files: number; x: number; y: number; width: number; height: number; depth: number }
interface Part { path: string; name: string; lines: number; files: number; parts: Map<string, Part> | null }

/** Height of a folder's name, and the space around what lies in it. */
export const HEAD = 20;
const PAD = 3, DEPTH = 5;

function gather(files: readonly TreeFile[], root: string): Part {
  const top: Part = { path: root, name: root.slice(root.lastIndexOf("/") + 1), lines: 0, files: 0, parts: new Map() }, start = root ? root.length + 1 : 0;
  for (const f of files) {
    if (root && !f.path.startsWith(`${root}/`)) continue;
    const steps = f.path.slice(start).split("/"), lines = Math.max(1, f.lines);
    let at = top;
    at.lines += lines; at.files += 1;
    steps.forEach((name, i) => {
      let next = at.parts!.get(name);
      if (!next) at.parts!.set(name, next = { path: at.path ? `${at.path}/${name}` : name, name, lines: 0, files: 0, parts: i < steps.length - 1 ? new Map() : null });
      next.lines += lines; next.files += 1;
      at = next;
    });
  }
  return top;
}

/** Areas in proportion to their size, as near to squares as they come (Bruls, Huizing and van Wijk). Sizes come in falling order. */
export function squarify(sizes: readonly number[], x: number, y: number, width: number, height: number): { x: number; y: number; width: number; height: number }[] {
  const total = sizes.reduce((a, b) => a + b, 0), out: { x: number; y: number; width: number; height: number }[] = [];
  if (total <= 0 || width <= 0 || height <= 0) return sizes.map(() => ({ x, y, width: 0, height: 0 }));
  const scale = (width * height) / total;
  let i = 0;
  while (i < sizes.length) {
    const side = Math.max(0.0001, Math.min(width, height));
    let end = i + 1, sum = sizes[i]! * scale, most = sum, least = sum;
    const worst = (s: number, a: number, b: number) => Math.max((side * side * a) / (s * s), (s * s) / (side * side * b));
    while (end < sizes.length) {
      const next = Math.max(0.0001, sizes[end]! * scale), s = sum + next;
      if (worst(s, Math.max(most, next), Math.min(least, next)) > worst(sum, most, least)) break;
      sum = s; most = Math.max(most, next); least = Math.min(least, next); end += 1;
    }
    const thick = sum / side;
    let along = 0;
    for (; i < end; i++) {
      const long = (sizes[i]! * scale) / thick;
      out.push(width >= height ? { x, y: y + along, width: thick, height: long } : { x: x + along, y, width: long, height: thick });
      along += long;
    }
    if (width >= height) { x += thick; width = Math.max(0, width - thick); } else { y += thick; height = Math.max(0, height - thick); }
  }
  return out;
}

/** The files under a folder as tiles. A folder is opened as long as there is room to read what is in it. */
export function tilesOf(files: readonly TreeFile[], root: string, width: number, height: number): Tile[] {
  const out: Tile[] = [];
  const fill = (part: Part, x: number, y: number, w: number, h: number, depth: number) => {
    const parts = [...part.parts!.values()].sort((a, b) => b.lines - a.lines || (a.path < b.path ? -1 : 1)), boxes = squarify(parts.map((p) => p.lines), x, y, w, h);
    parts.forEach((found, i) => {
      const b = boxes[i]!;
      let p = found, name = p.name;
      if (b.width < 3 || b.height < 3) return;
      while (p.parts?.size === 1 && [...p.parts.values()][0]!.parts) { p = [...p.parts.values()][0]!; name += `/${p.name}`; }
      const open = !!p.parts && depth < DEPTH && b.width > 84 && b.height > 58;
      out.push({ path: p.path, name, folder: !!p.parts, open, lines: p.lines, files: p.files, ...b, depth });
      if (open) fill(p, b.x + PAD, b.y + HEAD, b.width - PAD * 2, b.height - HEAD - PAD, depth + 1);
    });
  };
  const top = gather(files, root);
  if (top.parts!.size) fill(top, 0, 0, width, height, 0);
  return out;
}

/** What a folder's tile shows: the values of its files, each counted by its size. */
export function spread(files: readonly TreeFile[], values: ReadonlyMap<string, number>): Map<string, number> {
  const sum = new Map<string, number>(), all = new Map<string, number>();
  for (const f of files) {
    const lines = Math.max(1, f.lines), v = values.get(f.path) ?? 0;
    for (let at = f.path.lastIndexOf("/"); at > 0; at = f.path.lastIndexOf("/", at - 1)) {
      const dir = f.path.slice(0, at);
      sum.set(dir, (sum.get(dir) ?? 0) + v * lines);
      all.set(dir, (all.get(dir) ?? 0) + lines);
    }
  }
  return new Map([...sum].map(([dir, v]) => [dir, v / all.get(dir)!]));
}
