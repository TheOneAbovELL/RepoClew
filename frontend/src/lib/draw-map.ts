import { say } from "@/lib/say";
import { cableOf, portsOf, strandWidth, type Rect } from "./cables";
import { arrangeMap, edgeId, strongest } from "./map";
import { hueOfLayer, RELATIONS, strandsOf, strongestOf } from "./relations";
import type { MapData } from "./types";

/** Colours by name: "--text" gives the value in the present theme. */
export type Ink = (name: string) => string;

const safe = (s: string) => s.replace(/[^\t\n\r\x20-\uD7FF\uE000-\uFFFD]/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const cut = (s: string, room: number, each: number) => { const n = Math.max(3, Math.floor(room / each)); return s.length > n ? `${s.slice(0, n - 1)}…` : s; };

/** The map as a drawing of its own, with nothing that has to be loaded. Names come from the repository, so they are written as text and nothing else. */
export function drawMap(d: MapData, title: string, note: string, ink: Ink, lines = 60): string {
  const { places, ways } = arrangeMap(d.nodes, strongest(d.edges, lines * 2)), parents = new Map(d.nodes.map((n) => [n.key, n.parent])), rects = new Map<string, Rect>(), depth = new Map<string, number>();
  for (const [key, p] of places) {
    let { x, y } = p, deep = 0;
    for (let k = parents.get(key); k && places.has(k); k = parents.get(k)) { x += places.get(k)!.x; y += places.get(k)!.y; deep += 1; }
    rects.set(key, { ...p, x, y });
    depth.set(key, deep);
  }
  const all = [...rects.values()], left = Math.min(0, ...all.map((r) => r.x)) - 32, top = Math.min(0, ...all.map((r) => r.y)) - 76, width = Math.max(320, ...all.map((r) => r.x + r.width)) - left + 32, height = Math.max(80, ...all.map((r) => r.y + r.height)) - top + 48;
  const nodes = [...d.nodes].filter((n) => rects.has(n.key)).sort((a, b) => depth.get(a.key)! - depth.get(b.key)!), box = (open: boolean) => nodes.filter((n) => n.open === open).map((n) => {
    const r = rects.get(n.key)!, hue = ink(`--hue-${hueOfLayer(n.layer)}`), mono = n.kind === "file" || n.kind === "symbol", dashed = n.kind === "group" || n.kind === "outside" ? ' stroke-dasharray="5 4"' : "";
    const about = n.kind === "outside" ? "outside" : n.kind === "symbol" ? `line ${n.line}` : n.kind === "file" ? say("draw-map.lines", n.lines.toLocaleString("en-US")) : say("draw-map.files", n.files.toLocaleString("en-US"));
    return `<g><rect x="${r.x}" y="${r.y}" width="${r.width}" height="${r.height}" rx="12" fill="${open ? hue : ink("--raised")}" fill-opacity="${open ? 0.06 : 1}" stroke="${hue}" stroke-opacity="0.55"${dashed}/>`
      + (open ? "" : `<rect x="${r.x + 10}" y="${r.y + 12}" width="4" height="${r.height - 24}" rx="2" fill="${hue}"/>`)
      + `<text x="${r.x + (open ? 14 : 24)}" y="${r.y + (open ? 25 : r.height / 2 - 2)}" font-size="13" font-weight="600" fill="${ink("--text")}"${mono ? ' font-family="ui-monospace, Consolas, monospace"' : ""}>${safe(cut(n.label, r.width - 40, mono ? 7.9 : 7.1))}</text>`
      + (open ? "" : `<text x="${r.x + 24}" y="${r.y + r.height / 2 + 14}" font-size="11" fill="${ink("--muted")}">${safe(n.layer && n.layer !== "Other" && n.kind !== "outside" ? `${n.layer}, ${about}` : about)}</text>`) + "</g>";
  }).join("");
  const drawn = strongest(d.edges, lines), links = drawn.map((e) => ({ source: e.source, target: e.target, via: ways.get(edgeId(e)) })), ports = portsOf(links, rects, false, 16);
  const cables = drawn.map((e, i) => {
    if (!rects.has(e.source) || !rects.has(e.target)) return "";
    const main = strongestOf(strandsOf(e.kinds)), colour = ink(`--hue-${RELATIONS[main.family].hue}`), c = cableOf(links[i]!, ports[i]!, rects, false), tip = c.at(1);
    return `<path d="${c.path}" fill="none" stroke="${colour}" stroke-opacity="0.75" stroke-width="${strandWidth(main.count).toFixed(1)}"${e.certainty === "inferred" ? ' stroke-dasharray="6 4"' : ""}/><path d="M${tip.x - 8},${tip.y - 4.5} L${tip.x},${tip.y} L${tip.x - 8},${tip.y + 4.5} Z" fill="${colour}"/>`;
  }).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${left} ${top} ${width} ${height}" width="${Math.round(width)}" height="${Math.round(height)}" font-family="Atkinson Hyperlegible Next Variable, Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif">`
    + `<title>${safe(title)}</title><rect x="${left}" y="${top}" width="${width}" height="${height}" fill="${ink("--bg")}"/><text x="${left + 32}" y="${top + 34}" font-size="18" font-weight="600" fill="${ink("--text")}">${safe(title)}</text><text x="${left + 32}" y="${top + 54}" font-size="12" fill="${ink("--muted")}">${safe(note)}</text>${box(true)}${cables}${box(false)}</svg>`;
}

export function save(name: string, body: Blob): void {
  const href = URL.createObjectURL(body), a = Object.assign(document.createElement("a"), { href, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

/** The drawing as a picture, twice as fine as the screen and at most 8,000 points wide or high. */
export async function toPicture(svg: string): Promise<Blob> {
  const href = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    const image = new Image();
    image.src = href;
    await image.decode();
    const scale = Math.min(2, 8000 / Math.max(image.width, image.height)), canvas = Object.assign(document.createElement("canvas"), { width: Math.round(image.width * scale), height: Math.round(image.height * scale) }), ctx = canvas.getContext("2d");
    if (!ctx) throw new Error(say("draw-map.this-browser-cannot-make-a-picture"));
    ctx.scale(scale, scale);
    ctx.drawImage(image, 0, 0);
    return await new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error(say("draw-map.the-map-is-too-large-for")))), "image/png"));
  } finally { URL.revokeObjectURL(href); }
}
