import { describe, expect, it } from "vitest";
import { drawMap } from "./draw-map";
import { HISTORY_COMMAND, mainPeople, stepOf } from "./history";
import { spread, squarify, tilesOf } from "./treemap";
import type { FileHistory, MapData, MapNode, TreeFile } from "./types";

const file = (path: string, lines: number): TreeFile => ({ path, lines, language: "python", size: lines * 30, importance: 0, test: false, summary: "", stored: true });

describe("areas", () => {
  it("fill the room exactly and in proportion", () => {
    const sizes = [60, 30, 20, 9, 1, 0.5], boxes = squarify(sizes, 10, 20, 400, 300), area = 400 * 300, total = 120.5;
    boxes.forEach((b, i) => expect(b.width * b.height).toBeCloseTo((area * sizes[i]!) / total, 3));
    for (const b of boxes) { expect(b.x).toBeGreaterThanOrEqual(9.99); expect(b.y).toBeGreaterThanOrEqual(19.99); expect(b.x + b.width).toBeLessThanOrEqual(410.01); expect(b.y + b.height).toBeLessThanOrEqual(320.01); }
    boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => expect(Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) > 0.01 && Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) > 0.01).toBe(false)));
  });
  it("keep files in their folders, join folders that hold only a folder, and look at one folder alone", () => {
    const files = [file("src/main/java/a.java", 300), file("src/main/java/b.java", 100), file("docs/x.md", 50), file("empty.txt", 0)], tiles = tilesOf(files, "", 800, 600);
    expect(tiles.find((t) => t.folder && t.path === "src/main/java")?.name).toBe("src/main/java");
    const outer = tiles.find((t) => t.path === "src/main/java")!, inner = tiles.find((t) => t.path.endsWith("a.java"))!;
    expect(inner.x >= outer.x && inner.y >= outer.y && inner.x + inner.width <= outer.x + outer.width + 0.01 && inner.y + inner.height <= outer.y + outer.height + 0.01).toBe(true);
    expect(tilesOf(files, "docs", 400, 300).map((t) => t.path)).toEqual(["docs/x.md"]);
    expect(tilesOf(files, "do", 400, 300)).toEqual([]);
    expect(tilesOf([], "", 400, 300)).toEqual([]);
  });
  it("draws a large repository quickly", () => {
    const many = Array.from({ length: 30_000 }, (_, i) => file(`a${i % 40}/b${i % 700}/f${i}.py`, (i * 7919) % 900)), began = performance.now(), tiles = tilesOf(many, "", 1200, 800);
    expect(performance.now() - began).toBeLessThan(1500);
    expect(tiles.length).toBeLessThan(6000);
  });
  it("gives a folder the values of its files by size", () => {
    expect(spread([file("a/x", 300), file("a/b/y", 100)], new Map([["a/x", 1]])).get("a")).toBeCloseTo(0.75);
  });
});

it("names steps of change, and the people with the most of it", () => {
  expect([0, 0.01, 0.3, 0.6, 1].map(stepOf)).toEqual([0, 1, 2, 3, 4]);
  const f = (changed: number, ...people: [string, number][]): FileHistory => ({ path: "", commits: 1, recent: 0, changed, last: "", heat: 0, single: false, why: "", people: people.map(([name, share]) => ({ name, share, commits: 1, last: "" })) });
  expect(mainPeople({ files: [f(100, ["Ada", 0.9], ["Bo", 0.1]), f(500, ["Bo", 1])] })).toEqual(["Bo", "Ada"]);
  expect(HISTORY_COMMAND).toContain("--numstat");
});

it("draws a map that carries names as text only", () => {
  const node = (key: string, more: Partial<MapNode>): MapNode => ({ key, parent: "", kind: "file", label: key, open: false, children: 0, files: 1, lines: 10, layer: "Logic", role: "", path: key, line: 1, symbol_id: null, tested: "", cycle: false, used_by: 0, uses: 0, reason: "", ...more });
  const d: MapData = { root: "", crumbs: [], truncated: false, hidden: { nodes: 0, edges: 0 }, nodes: [node("src", { kind: "folder", open: true, children: 2 }), node("src/a.py", { parent: "src", label: `<script>alert("1")</script>` }), node("src/b.py", { parent: "src" })],
    edges: [{ source: "src/a.py", target: "src/b.py", kinds: { calls: 2 }, weight: 2, verified: 1, certainty: "inferred", cycle: false, implied: false, evidence: [] }] };
  const svg = drawMap(d, "A & B", "note", () => "#123456");
  expect(svg).not.toMatch(/<script|NaN|undefined/);
  expect(svg).toContain("&lt;script&gt;");
  expect(svg).toContain("A &amp; B");
  expect(svg.match(/<path[^>]*stroke-dasharray/g)?.length).toBe(1);
});

it("measures the longest way, also when parts rely on each other", async () => {
  const { longest } = await import("@/components/learn/diagram"), e = (source: string, target: string) => ({ source, target });
  expect([longest([]), longest([e("a", "b")]), longest([e("a", "b"), e("b", "c"), e("c", "a"), e("c", "d")])]).toEqual([0, 1, 3]);
});
