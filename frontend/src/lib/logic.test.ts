import { readFileSync } from "node:fs";
import { unzipSync } from "fflate";
import { describe, expect, it } from "vitest";
import { layout } from "@/components/graph/graph";
import { firstFunction, leads, questions, titleOf } from "./discover";
import { cableOf, curve, lanesOf, placeLabels, portsOf, type Rect } from "./cables";
import { countFamilies, FAMILIES, familyOf, hueOfLayer, layerOfStage, RELATIONS, strandsOf, strongestOf } from "./relations";
import { GLYPH, huesOf, hueOf, languageOfPath, shortOf } from "./hues";
import { longHex } from "./monaco";
import { arrangeMap, boxOf, edgeId, keysTo, marksOf, placeBoxes, rolesOf, strongest, tableOrder, viewOf } from "./map";
import { ago, notAnalysed, safeNext, shortNames, wasCancelled, where } from "./format";
import { tokenLines, tokenize } from "./highlight";
import { railOf } from "./rail";
import { linkCitations, parseCodeLink, pieces } from "./rich";
import { enclosing, linesOf, rowForLine, sameSelection, widen } from "./selection";
import { SseParser, readEvents } from "./sse";
import { ancestors, buildTree, filterFiles, visibleRows } from "./tree";
import { arrange, stepsIn } from "./flow";
import { difference, mostConnected } from "./ranking";
import { stepWords, traceSteps } from "./trace";
import { distance, pushStop, readTrail, sameStop, type Trail } from "./trail";
import type { FileSymbol, FlowNode, MapEdge, MapNode, ProgramFlow, SymbolRef, TraceNode, TreeFile } from "./types";
import { leaveOut, outputFolders, pack, plan, readDirectory } from "./zip";

const file = (path: string, importance = 0): TreeFile => ({ path, language: "python", lines: 1, size: 1, importance, test: false, summary: "", stored: true });
const sym = (name: string, start: number, end: number, kind = "function"): FileSymbol => ({ id: start, name, kind, start, end, line: start, parent: null, summary: "", signature: "" });

describe("languages and their colours", () => {
  it("gives every language of a bar a colour of its own", () => {
    const list = ["python", "tsx", "typescript", "sql", "css", "html"], hues = huesOf(list);
    expect(new Set(hues).size).toBe(list.length);
    expect(hues[0]).toBe(hueOf("python"));
  });
  it("still answers when there are more languages than colours", () => {
    expect(huesOf(Array.from({ length: 9 }, () => "python"))).toHaveLength(9);
  });
  it("reads the language of a file name, and at most two letters for it", () => {
    expect(["a/b.tsx", "Dockerfile", "docs/README.md", "LICENSE", ".gitignore"].map(languageOfPath)).toEqual(["tsx", "dockerfile", "markdown", "", ""]);
    expect(["python", "csharp", "dockerfile", "haskell"].every((l) => shortOf(l).length === 2)).toBe(true);
  });
  it("writes short colours out for the editor, which refuses them otherwise", () => {
    expect(["#fff", "#abcd", "#0e1718", "#f2cd4b21", ""].map(longHex)).toEqual(["#ffffff", "#aabbccdd", "#0e1718", "#f2cd4b21", ""]);
  });
});

describe("relationships", () => {
  it("gives every kind of the server a family, and unknown ones the quietest", () => {
    expect(["calls", "imports", "requests", "queries", "relates", "renders", "inherits", "implements", "overrides", "references", "publishes", "handles", "guards", "configures", "tests", "something new"].map(familyOf))
      .toEqual(["calls", "imports", "requests", "data", "data", "shows", "types", "types", "types", "types", "requests", "requests", "setup", "setup", "tests", "imports"]);
  });
  it("adds kinds up by family, and tells an import only where it stands alone", () => {
    expect(strandsOf({ imports: 4, inherits: 1, references: 2, calls: 3 })).toEqual([{ family: "calls", count: 3 }, { family: "types", count: 3 }]);
    expect(strandsOf({ imports: 4 })).toEqual([{ family: "imports", count: 4 }]);
    expect(strongestOf(strandsOf({ references: 90, calls: 2 })).family).toBe("calls");
    expect(countFamilies([{ calls: 9 }, { calls: 1, imports: 1 }, { imports: 1 }])).toEqual([{ family: "calls", count: 2 }, { family: "imports", count: 1 }]);
  });
  it("never leaves two families with the same colour and the same head", () => {
    expect(new Set(FAMILIES.map((f) => `${RELATIONS[f].hue} ${RELATIONS[f].head}`)).size).toBe(FAMILIES.length);
    expect(["Interface", "API request", "API endpoint", "Code", "Database", "Service (Stripe)"].map((s) => hueOfLayer(layerOfStage(s)))).toEqual(["rose", "violet", "violet", "blue", "teal", "slate"]);
  });
  const rects = new Map<string, Rect>([["a", { x: 0, y: 0, width: 100, height: 60 }], ["b", { x: 300, y: 0, width: 100, height: 60 }], ["c", { x: 300, y: 100, width: 100, height: 60 }], ["d", { x: 600, y: 0, width: 100, height: 60 }]]);
  it("gives each link a place of its own, in the order of the other ends", () => {
    const [low, high] = portsOf([{ source: "a", target: "c" }, { source: "a", target: "b" }], rects, false);
    expect(high!.from).toBeLessThan(low!.from);
    expect([low!.to, high!.to]).toEqual([0, 0]);
  });
  it("leads a long line beside the boxes on its way, and a backward one around its own", () => {
    const over = lanesOf([{ x: 100, y: 30 }, { x: 350, y: 80 }, { x: 600, y: 30 }], [...rects.values()], false);
    expect(over).toEqual([{ x: 292, y: 80 }, { x: 408, y: 80 }]);
    const back = lanesOf([{ x: 600, y: 30 }, { x: 450, y: 30 }, { x: 400, y: 30 }], [...rects.values()], false, [rects.get("d")!, rects.get("b")!]);
    expect(back.every((p) => p.back && [...rects.values()].every((r) => p.y <= r.y || p.y >= r.y + r.height || p.x <= r.x || p.x >= r.x + r.width))).toBe(true);
    const line = curve({ x: 100, y: 30 }, { x: 600, y: 30 }, false, over);
    for (let t = 0; t <= 1; t += 0.02) { const p = line.at(t), b = rects.get("b")!; expect(p.x > b.x && p.x < b.x + b.width && p.y > b.y && p.y < b.y + b.height).toBe(false); }
  });
  it("puts labels where they cover neither a box nor each other", () => {
    const links = [{ source: "a", target: "b" }, { source: "a", target: "c" }], ports = portsOf(links, rects, false), lines = links.map((l, i) => cableOf(l, ports[i]!, rects, false)), at = placeLabels(lines.map((curve) => ({ curve, at: 0.3, width: 60 })), [...rects.values()]);
    const [p, q] = lines.map((l, i) => l.at(at[i]!));
    expect(Math.abs(p!.x - q!.x) >= 60 || Math.abs(p!.y - q!.y) >= 24).toBe(true);
  });
});

describe("citations", () => {
  it("links known markers, drops unknown ones and leaves code alone", () => {
    expect(linkCitations("See `a[E1]` [E1] and [E9].\n```\nx[E1]\n```", new Set(["E1"]))).toBe("See `a[E1]` [E1](#cite-E1) and.\n```\nx[E1]\n```");
  });
  it("does not touch an unfinished code block while streaming", () => {
    expect(linkCitations("```py\nrows[E1]", new Set(["E1"]))).toBe("```py\nrows[E1]");
  });
  it("splits inline text", () => {
    expect(pieces("Go through `lines` **now** [E2].")).toEqual([
      { kind: "text", text: "Go through " }, { kind: "code", text: "lines" }, { kind: "text", text: " " }, { kind: "bold", text: "now" }, { kind: "text", text: " " }, { kind: "cite", id: "E2" }, { kind: "text", text: "." }]);
  });
  it("reads code containing backticks", () => {
    expect(pieces("``a`b``")).toEqual([{ kind: "code", text: "a`b" }]);
  });
  it("accepts only relative code links", () => {
    expect(parseCodeLink("src/a%20b.py#L3-L9")).toEqual({ path: "src/a b.py", start: 3, end: 9 });
    expect(parseCodeLink("Dockerfile")).toEqual({ path: "Dockerfile", start: 0, end: 0 });
    for (const bad of ["https://x.test/a", "javascript:alert(1)", "//x.test", "/etc/passwd", "../a", "a/../../b", "#top", "%E0%A4%A"]) expect(parseCodeLink(bad)).toBeNull();
  });
});

describe("event stream", () => {
  it("joins events split at any position", () => {
    const raw = 'data: {"type":"text","text":"a\\n\\nb"}\r\n\r\n: ping\n\ndata: {"type":"done"}\n\n';
    for (let i = 1; i < raw.length; i++) {
      const p = new SseParser();
      expect([...p.push(raw.slice(0, i)), ...p.push(raw.slice(i))]).toEqual([{ type: "text", text: "a\n\nb" }, { type: "done" }]);
    }
  });
  it("skips a broken event and keeps going", () => {
    expect(new SseParser().push('data: {oops\n\ndata: 1\n\n')).toEqual([1]);
  });
  it("decodes characters split between chunks and a missing last newline", async () => {
    const all = new TextEncoder().encode('data: "é→"');
    const body = new ReadableStream<Uint8Array>({ start(c) { for (const b of all) c.enqueue(new Uint8Array([b])); c.close(); } });
    const got: string[] = [];
    for await (const e of readEvents<string>(body)) got.push(e);
    expect(got).toEqual(["é→"]);
  });
});

describe("file tree", () => {
  const t = buildTree([file("src/main/java/App.java"), file("src/main/java/a10.java"), file("src/main/java/a2.java"), file("README.md")]);
  it("joins single folders, sorts numbers and puts folders first", () => {
    expect(visibleRows(t, new Set()).map((r) => r.name)).toEqual(["src/main/java", "README.md"]);
    expect(visibleRows(t, new Set(ancestors("src/main/java/x"))).map((r) => [r.name, r.depth])).toEqual([["src/main/java", 0], ["a2.java", 1], ["a10.java", 1], ["App.java", 1], ["README.md", 0]]);
  });
  it("ranks names above folders and finds letters in order", () => {
    const fs = [file("orders/util.py"), file("app/orders.py"), file("app/place_order.py")];
    expect(filterFiles(fs, "orders").map((f) => f.path)).toEqual(["app/orders.py", "orders/util.py"]);
    expect(filterFiles(fs, "plord").map((f) => f.path)).toEqual(["app/place_order.py"]);
    expect(filterFiles(fs, "app orders").map((f) => f.path)).toEqual(["app/orders.py"]);
  });
});

describe("folder import", () => {
  const max = 3 << 20;
  it.each([
    ["shop/node_modules/x/index.js", "dependencies"], ["shop/web/.git/config", "dependencies"], ["shop/web/.next/a.js", "build"], ["shop/.env", "secret"], ["shop/api/.env.production", "secret"],
    ["shop/keys/server.pem", "secret"], ["shop/logo.png", "binary"], ["shop/package-lock.json", "build"], ["shop/a.min.js", "build"],
    ["shop/src/app.ts", null], ["shop/src/build/plan.ts", null], ["shop/dist/app.js", null], ["shop/bin/tool.js", null], ["shop/.env.example", null], ["env/main.py", null], ["shop/.github/workflows/ci.yml", null],
  ])("%s: %s", (path, why) => expect(leaveOut(path, 10, max)).toBe(why));
  // The same table as test_only_folders_that_a_build_has_filled_are_left_out in backend/tests/test_scaling.py. Change both.
  const FOLDERS: [string, string[], boolean][] = [
    ["bin", ["bin/tool.js", "package.json"], false], ["bin", ["bin/console", "composer.json"], false], ["bin", ["App.csproj", "bin/App.cs"], true], ["bin", ["bin/Debug/net8.0/a.cs"], true],
    ["target", ["target/debug/build/x.rs"], true], ["target", ["src/target/mod.rs", "Cargo.toml"], false], ["build", ["build/webpack.config.js", "build/tasks/lint.js", "package.json"], false],
    ["build", ["build/tool.exe", ...Array.from({ length: 20 }, (_, i) => `build/lib/step${i}.ts`)], false], ["build", ["build/static/js/main.3f2a9c1b.js", "build/index.html"], true], ["dist", ["dist/index.js", "dist/util.js", "src/index.ts", "src/util.ts"], true], ["dist", ["dist/app.js", "dist/app.js.map"], true],
    ["out", ["src/out/writer.py"], false], ["env", ["src/env/server.ts"], false], ["env", ["env/pyvenv.cfg", "env/lib/python3.12/x.py"], true], ["coverage", ["coverage/lcov.info", "coverage/a.html"], true],
    ["coverage", ["pkg/coverage/report.go"], false], ["vendor", ["vendor/modules.txt", "vendor/github.com/a/b.go"], true], ["vendor", ["vendor/autoload.php", "vendor/acme/x.php"], true], ["vendor", ["static/vendor/chart.js"], false],
  ];
  it.each(FOLDERS)("%s with %s: left out %s", (folder, inside, skipped) => {
    for (const root of ["", "repo/"]) expect([...outputFolders(inside.map((x) => root + x))].some((f) => f.split("/").at(-1) === folder)).toBe(skipped);
  });
  it.each(FOLDERS)("reads the chosen folder the same way, by names first: %s with %s, %s", async (folder, inside, skipped) => {
    interface Fake { kind: "file" | "directory"; name: string; values?: () => AsyncIterable<Fake>; getFile?: () => Promise<File> }
    const opened: string[] = [];
    const dir = (name: string, paths: string[], at = ""): Fake => ({ kind: "directory", name, async *values() {
      for (const top of new Set(paths.map((p) => p.split("/")[0]!))) {
        const below = paths.filter((p) => p.startsWith(`${top}/`)).map((p) => p.slice(top.length + 1));
        yield below.length ? dir(top, below, `${at}${top}/`) : { kind: "file", name: top, getFile: async () => { opened.push(at + top); return new File(["x"], top); } };
      }
    } });
    const got = await readDirectory(dir("shop", inside) as unknown as FileSystemDirectoryHandle);
    expect(got.files.some((f) => f.path.split("/").slice(0, -1).includes(folder))).toBe(!skipped);
    expect(opened).toHaveLength(got.files.length);
    expect(got.skippedFolders).toBe(skipped ? 1 : 0);
  });
  it("counts what is left out and packs the rest", async () => {
    const f = (path: string, text: string) => ({ path, file: new File([text], path) });
    const p = plan([f("shop/a.py", "x = 1"), f("shop/.env", "KEY=1"), f("shop/b.py", "y"), f("shop/c.py", "z")], { files: 2, file_mb: 3 });
    expect([p.name, p.send.length, p.left.secret?.examples, p.left.limit?.count]).toEqual(["shop", 2, [".env"], 1]);
    const out = unzipSync(new Uint8Array(await (await pack(p, () => {})).arrayBuffer()));
    expect(Object.keys(out)).toEqual(["shop/a.py", "shop/b.py"]);
    expect(new TextDecoder().decode(out["shop/a.py"])).toBe("x = 1");
  });
  it("refuses files above the size limit", () => expect(leaveOut("a/big.sql", max + 1, max)).toBe("large"));
});

describe("selection", () => {
  const symbols = [sym("Shop", 1, 40, "class"), sym("total", 5, 20), sym("x", 6, 6, "variable"), sym("inner", 8, 12)];
  it("does not count a line that a drag only touches", () => {
    expect(linesOf({ startLineNumber: 3, startColumn: 1, endLineNumber: 6, endColumn: 1 })).toEqual({ start: 3, end: 5 });
    expect(linesOf({ startLineNumber: 3, startColumn: 1, endLineNumber: 3, endColumn: 1 })).toEqual({ start: 3, end: 3 });
  });
  it("lists what surrounds a line and widens step by step", () => {
    expect(enclosing(symbols, 9).map((s) => s.name)).toEqual(["Shop", "total", "inner"]);
    expect(widen(symbols, 9, 9)?.name).toBe("inner");
    expect(widen(symbols, 8, 12)?.name).toBe("total");
    expect(widen(symbols, 1, 40)).toBeNull();
  });
  it("matches a line to the closest row", () => {
    const rows = [{ start: 1, end: 10, text: "", depth: 0 }, { start: 4, end: 5, text: "", depth: 1 }];
    expect([rowForLine(rows, 4), rowForLine(rows, 9), rowForLine(rows, 11)]).toEqual([1, 0, -1]);
  });
  it("treats two whole-file selections as the same", () => {
    expect(sameSelection({ path: "a", start: 1, end: 1, whole: true }, { path: "a", start: 1, end: 9, whole: true })).toBe(true);
    expect(sameSelection({ path: "a", start: 1, end: 9, whole: false }, { path: "a", start: 1, end: 9, whole: true })).toBe(false);
  });
});

describe("highlighting and text", () => {
  it("never loses or changes source", () => {
    const code = 'def f(a):\n    """Doc # not a comment"""\n    return "x" + a  # sum\n';
    expect(tokenize(code, "python").map((t) => t.text).join("")).toBe(code);
    expect(tokenLines(code, "python").map((l) => l.map((t) => t.text).join("")).join("\n")).toBe(code);
    expect(tokenize(code, "python").filter((t) => t.kind === "c")).toHaveLength(1);
  });
  it("only returns to pages of the app after signing in", () => {
    const at = "https://code.test", go = (next: string | null) => safeNext(next, at);
    for (const good of ["/app", "/app/", "/app/repo/?repo=1", "/app/workspace/?repo=1&path=a%2Fb.ts#x"]) expect(go(good)).toBe(good);
    expect(go("/app/x/../repo/?repo=1")).toBe("/app/repo/?repo=1");
    expect(go(`${at}/app/docs/`)).toBe("/app/docs/");
    const bad = [
      "/app/../..//evil.test", "/app/..//evil.test", "/app/%2e%2e//evil.test", "/app/%2E%2E/%2e%2e//evil.test", "/app/.%2e//evil.test", "/app/../login/", "/app/..",
      "//evil.test", "///evil.test", "//evil.test/app/", "https://evil.test", "https://evil.test/app/", "https:evil.test/app/", "http://code.test/app/", "https://code.test@evil.test/app/",
      "/\\evil.test", "\\\\evil.test/app/", "/app\\..\\..\\\\evil.test", "/app/..\\\\evil.test", "/\t/evil.test/app/", " //evil.test/app/",
      "javascript:alert(1)", "data:text/html,x", "/application", "app/../..//evil.test", "%2Fapp%2F..%2F..%2F%2Fevil.test", "https://", "", null,
    ];
    for (const b of bad) expect(go(b), String(b)).toBe("/app/");
    // Whatever comes back must stay here when the browser resolves it again.
    for (const b of [...bad, "/app//evil.test", "/app/%5C%5Cevil.test"]) expect(new URL(go(b), at).origin).toBe(at);
  });
  it("describes time", () => expect(ago("2026-01-01T00:00:00Z", Date.parse("2026-01-01T02:10:00Z"))).toBe("2 h ago"));
});

describe("short file names", () => {
  it("adds folders only to names that repeat, and as many as it takes", () => {
    const paths = ["Cargo.toml", "crates/cli/Cargo.toml", "crates/a/src/lib.rs", "crates/b/src/lib.rs", "src/main.rs", "src/main.rs"];
    expect([...shortNames(paths).values()]).toEqual(["Cargo.toml", "cli/Cargo.toml", "a/src/lib.rs", "b/src/lib.rs", "main.rs"]);
  });
});

describe("states the server puts in words", () => {
  it("tells a cancelled import from a failed one, and a stopped analysis from other notes", () => {
    expect(wasCancelled({ status: "failed", error: "The import was cancelled." })).toBe(true);
    expect(wasCancelled({ status: "failed", error: "No source files were found." })).toBe(false);
    expect(wasCancelled({ status: "running", error: "" })).toBe(false);
    expect([notAnalysed("Not analysed: took too long"), notAnalysed("Larger than 3 MB: listed but not stored"), notAnalysed(undefined)]).toEqual([true, false, false]);
  });
});

describe("control flow rail", () => {
  const n = (id: string, kind: "entry" | "step" | "loop" | "exit" | "branch", label = id) => ({ id, kind, label, start: 1, end: 1 });
  it("skips the docstring but keeps the path, and gives crossing jumps their own lanes", () => {
    const r = railOf({
      nodes: [n("a", "entry"), n("doc", "step", '"""Text"""'), n("loop", "loop"), n("if", "branch"), n("x", "step"), n("y", "step"), n("end", "exit")],
      edges: [{ source: "a", target: "doc", kind: "next" }, { source: "doc", target: "loop", kind: "next" }, { source: "loop", target: "if", kind: "true" }, { source: "if", target: "x", kind: "true" }, { source: "if", target: "y", kind: "false" }, { source: "x", target: "y", kind: "next" }, { source: "y", target: "loop", kind: "repeat" }, { source: "loop", target: "end", kind: "done" }],
    });
    expect(r.nodes.map((x) => x.id)).toEqual(["a", "loop", "if", "x", "y", "end"]);
    expect(r.adjacent).toEqual([true, true, true, true, false, false]);
    expect(r.jumps.map((j) => [j.from, j.to, j.lane])).toEqual([[2, 4, 0], [4, 1, 1], [1, 5, 2]]);
  });
});

describe("a way into an unknown repository", () => {
  const ref = (id: number, name: string): SymbolRef => ({ id, name, kind: "function", path: "app/orders.py", start: 3, end: 9, summary: "", summary_source: "", signature: "", test: false });
  const flow = (name: string, kind: ProgramFlow["kind"], id: number, fn: string, method = ""): ProgramFlow => ({ id: `s${id}`, rank: id, name, kind, symbol: ref(id, fn), path: "app/orders.py", line: 3, addresses: method ? [{ method, path: "/x" }] : [], certainty: "verified", note: "", beside: false, length: 3, more: 0 });
  const counts = { files: 1, lines: 1, functions: 1, types: 0, endpoints: 1, models: 1, relationships: 0, tests: 0, parse_errors: 0 };
  const ov = { entry_points: [{ file: "main.py", line: 1, kind: "server", why: "", symbol: "" }], key_files: [{ path: "tests/conftest.py", score: 1, summary: "" }, { path: "app/db.py", score: 0.9, summary: "" }], counts };
  const starts = [flow("main.py: Serves requests", "start", 9, "main"), flow("Check the password: POST /login", "endpoint", 3, "login", "POST"), flow("Place an order: POST /orders", "endpoint", 2, "create_order", "POST")];
  it("asks about what is there, in an order that builds up", () => {
    const list = leads("r", ov, starts);
    expect(list.map((l) => l.question)).toEqual(["How does it start?", "What happens in “Place an order”?", "What does `create_order` need, and what can go wrong in it?", "What relies on `app/db.py`?", "What does it store, and how is that linked?"]);
    expect([list[1]!.href, list[2]!.open]).toEqual(["/app/architecture/?repo=r&view=flow&symbol=2", { path: "app/orders.py", start: 3, end: 9 }]);
  });
  it("tells the name of a flow from how it is reached", () => {
    expect(starts.map(titleOf)).toEqual([{ name: "Serves requests", rest: "main.py" }, { name: "Check the password", rest: "POST /login" }, { name: "Place an order", rest: "POST /orders" }]);
  });
  it("offers nothing that has no answer", () => {
    expect(leads("r", { entry_points: [], key_files: [], counts: { ...counts, models: 0 } }, [])).toEqual([]);
    expect(questions({ counts: { ...counts, models: 0, endpoints: 0 } }, [])).toEqual(["What does this repository do?"]);
    expect(questions({}, starts, "Cart")).toEqual(["What does Cart do?", "What uses Cart?", "What happens if I change Cart?"]);
  });
  it("starts a file with the function that answers requests, otherwise with the largest described one", () => {
    const list = [sym("__init__", 1, 90), sym("big", 1, 50), { ...sym("told", 60, 70), summary: "Does it." }, sym("served", 80, 82)];
    expect(firstFunction(list, [{ symbol_id: 80 }])?.name).toBe("served");
    expect(firstFunction(list, [])?.name).toBe("told");
    expect(firstFunction([sym("x", 1, 1, "variable")], [])).toBeUndefined();
  });
  it("writes every place the same way", () => {
    expect([where("a/b/c.py", 3), where("c.py", 3, 9), where("a/b/c.py")]).toEqual(["b/c.py:3", "c.py:3–9", "b/c.py"]);
  });
});

describe("very large repositories", () => {
  const files = Array.from({ length: 30_000 }, (_, i) => file(`pkg${i % 40}/part${i % 700}/module_${i}.py`));
  const timed = (run: () => unknown) => { const t = performance.now(); run(); return performance.now() - t; };
  it("filters and unfolds 30,000 files without a pause that can be felt", () => {
    const tree = buildTree(files), every = new Set(files.flatMap((f) => ancestors(f.path)));
    expect(visibleRows(tree, every).filter((r) => r.kind === "file")).toHaveLength(30_000);
    expect(filterFiles(files, "module_29999")[0]!.path).toContain("module_29999");
    expect(filterFiles(files, "mod")).toHaveLength(400);
    // Generous, because test machines are busy. Only the order of size matters.
    expect(Math.min(...[1, 2, 3].map(() => timed(() => filterFiles(files, "mod 29"))))).toBeLessThan(200);
    expect(Math.min(...[1, 2, 3].map(() => timed(() => visibleRows(tree, new Set(["pkg1", "pkg1/part1"])))))).toBeLessThan(100);
  });
  it("lays out a graph of 300 boxes and packs the ones without lines", () => {
    const nodes = Array.from({ length: 300 }, (_, i) => ({ id: `${i}`, width: 200, height: 44, body: null, label: `${i}` })), edges = Array.from({ length: 150 }, (_, i) => ({ source: `${i}`, target: `${i >> 1}` }));
    const at = [...layout(nodes, edges, false).values()];
    expect(at).toHaveLength(300);
    expect(new Set(at.map((p) => `${p.x},${p.y}`)).size).toBe(300);
    expect(new Set(at.slice(150).map((p) => p.x)).size).toBeGreaterThan(3);
  });
});

describe("the map", () => {
  const box = (key: string, parent = "", more: Partial<MapNode> = {}): MapNode => ({ key, parent, kind: "folder", label: key, open: false, children: 1, files: 1, lines: 1, layer: "", role: "", path: key, line: 1, symbol_id: null, tested: "", cycle: false, used_by: 0, uses: 0, reason: "", ...more });
  const line = (source: string, target: string, weight = 1): MapEdge => ({ source, target, kinds: {}, weight, verified: 0, certainty: "inferred", cycle: false, implied: false, evidence: [] });
  const nodes = [box("a", "", { open: true }), box("b"), box("a/x", "a"), box("a/y.py", "a", { kind: "file" }), box("group:a:z", "a", { kind: "group", path: "a" }), box("lone")], edges = [line("a/x", "a/y.py"), line("a/y.py", "b", 9), line("b", "a/x")];
  it("puts boxes inside their parent, beside each other", () => {
    const at = placeBoxes(nodes, edges), a = at.get("a")!, inside = ["a/x", "a/y.py", "group:a:z"].map((k) => at.get(k)!);
    for (const r of inside) expect(r.x >= 0 && r.y >= 30 && r.x + r.width <= a.width && r.y + r.height <= a.height).toBe(true);
    const apart = (p: typeof a, q: typeof a) => p.x + p.width <= q.x || q.x + q.width <= p.x || p.y + p.height <= q.y || q.y + q.height <= p.y;
    for (const set of [inside, ["a", "b", "lone"].map((k) => at.get(k)!)]) set.forEach((p, i) => set.slice(i + 1).forEach((q) => expect(apart(p, q)).toBe(true)));
  });
  it("never leads a line through a box that it does not belong to, also inside an opened one", () => {
    const n = [box("out"), box("p", "", { open: true }), box("p/first", "p"), box("p/second", "p"), box("p/third", "p"), box("end")], e = [line("p/first", "p/second"), line("p/second", "p/third"), line("out", "p/third"), line("p/first", "end"), line("end", "out"), line("out", "p/first")];
    const { places, ways } = arrangeMap(n, e), up = new Map(n.map((x) => [x.key, x.parent])), rects = new Map<string, Rect>();
    for (const [k, r] of places) { let { x, y } = r; for (let p = up.get(k); p; p = up.get(p)) { x += places.get(p)!.x; y += places.get(p)!.y; } rects.set(k, { ...r, x, y }); }
    const links = e.map((x) => ({ source: x.source, target: x.target, via: ways.get(edgeId(x)) })), ports = portsOf(links, rects, false);
    links.forEach((l, i) => {
      const c = cableOf(l, ports[i]!, rects, false), other = n.filter((x) => !x.open && x.key !== l.source && x.key !== l.target).map((x) => rects.get(x.key)!);
      for (let t = 0; t <= 1; t += 0.01) { const p = c.at(t); expect(other.some((r) => p.x > r.x + 1 && p.x < r.x + r.width - 1 && p.y > r.y + 1 && p.y < r.y + r.height - 1), `${l.source} to ${l.target} at ${t.toFixed(2)}`).toBe(false); }
    });
  });
  it("lights what a selection uses, what uses it and what holds that", () => {
    const r = rolesOf({ nodes, edges }, "b");
    expect([[...r.uses], [...r.usedBy], [...r.lit].sort()]).toEqual([[edgeId(edges[2]!)], [edgeId(edges[1]!)], ["a", "a/x", "a/y.py", "b"]]);
    expect([...rolesOf({ nodes, edges }, "a").within]).toEqual([edgeId(edges[0]!)]);
  });
  it("draws the strongest links, and those that are asked for", () => {
    expect(strongest(edges, 1, new Set([edgeId(edges[0]!)])).map((e) => e.weight)).toEqual([1, 9]);
  });
  it("orders the table so that only circles reach above the diagonal", () => {
    const flat = ["ui", "core", "p", "q"].map((k) => box(k)), t = tableOrder(flat, [line("ui", "core"), line("ui", "p"), line("p", "q"), line("q", "p"), line("p", "core")]);
    expect(t.keys).toEqual(["core", "p", "q", "ui"]);
    expect([...t.circle.keys()]).toEqual(["p", "q"]);
  });
  it("fits the map into the view, but never so small that it cannot be read", () => {
    const at = new Map([["a", { x: 0, y: 0, width: 400, height: 200 }], ["a/b", { x: 100, y: 50, width: 100, height: 50 }]]), up = new Map([["a", ""], ["a/b", "a"]]);
    expect(viewOf(at, up, null, 456, 292, 0.78)).toEqual({ x: 28, y: 64, zoom: 1 });
    expect(viewOf(at, up, null, 200, 292, 0.78)).toEqual({ x: 28, y: 64 + (200 - 200 * 0.78) / 2, zoom: 0.78 });
    expect(viewOf(at, up, "a/b", 156, 142, 0.78)).toEqual({ x: 28 - 100, y: 64 - 50, zoom: 1 });
  });
  it("counts files in the smallest box that holds them, and says when a group is only a guess", () => {
    const m = marksOf(nodes, ["a/x/1.py", "a/x/2.py", "a/y.py", "a/other.py", "elsewhere.py"]);
    expect([m.get("a/x"), m.get("a/y.py"), m.get("group:a:z"), m.get("a"), m.get("b")]).toEqual([{ count: 2, upTo: false }, { count: 1, upTo: false }, { count: 1, upTo: false }, { count: 4, upTo: false }, undefined]);
    expect(marksOf([...nodes, box("group:a:w", "a", { kind: "group", path: "a" })], ["a/other.py"]).get("group:a:z")).toEqual({ count: 1, upTo: true });
    const told = marksOf([box("a", "", { open: true }), box("group:a:z", "a", { kind: "group", path: "a", holds: ["a/z"] }), box("group:a:w", "a", { kind: "group", path: "a", holds: ["a/other.py"] })], ["a/other.py"]);
    expect([told.get("group:a:w"), told.get("group:a:z")]).toEqual([{ count: 1, upTo: false }, undefined]);
    expect([boxOf(nodes, "a/x/deep/1.py")?.key, boxOf(nodes, "ab/1.py"), keysTo("a/b/c.py")]).toEqual(["a/x", undefined, ["a", "package:a", "a/b", "package:a/b"]]);
  });
});

describe("the way through the code", () => {
  const at = (path: string, linked = true) => ({ path, start: 1, end: 1, whole: false, linked });
  const three: Trail = ["a", "b", "c"].reduce((t, p) => pushStop(t, at(p)), { stops: [], at: -1 } as Trail);
  it("drops what lay ahead when a jump starts from an earlier stop", () => {
    const t = pushStop({ ...three, at: 0 }, at("d"));
    expect([t.stops.map((s) => s.path), t.at]).toEqual([["a", "d"], 1]);
  });
  it("keeps the numbers of its stops when the oldest ones are forgotten", () => {
    let t = three;
    for (let i = 0; i < 70; i++) t = pushStop(t, at(`f${i}`));
    expect([t.stops.length, t.at, t.stops.at(-1)!.id, t.stops[0]!.id]).toEqual([60, 59, 73, 14]);
  });
  it("uses the browser's history only when no other page lies between", () => {
    expect([distance({ ...three, at: 2 }, 0), distance({ ...three, at: 0 }, 2)]).toEqual([-2, 2]);
    expect(distance(pushStop(three, at("d", false)), 1)).toBeNull();
  });
  it("starts afresh when what was kept cannot be used", () => {
    for (const bad of [null, "", "{", "[]", '{"stops":[{}],"at":0}']) expect(readTrail(bad)).toEqual({ stops: [], at: -1 });
    expect(readTrail(JSON.stringify({ ...three, at: 99 })).at).toBe(2);
    expect([sameStop(three.stops[0], at("a")), sameStop(undefined, at("a"))]).toEqual([true, false]);
  });
});

describe("following a value", () => {
  const node = (id: string, more: Partial<TraceNode> = {}): TraceNode => ({ id, path: "a.py", line: 1, name: "", text: id, symbol: {}, role: "argument", sink: "", change: "", certainty: "verified", ...more });
  const edge = (source: string, target: string, how = "passed") => ({ source, target, how, certainty: "inferred" as const });
  it("goes along one way to its end before the next one, and only indents where ways part", () => {
    const steps = traceSteps({ direction: "forward", nodes: ["a", "b", "c", "d", "e"].map((x) => node(x)), edges: [edge("a", "b"), edge("b", "c"), edge("b", "d"), edge("c", "e"), edge("e", "a")] });
    expect(steps.map((s) => [s.node.id, s.depth, s.from])).toEqual([["a", 0, -1], ["b", 0, 0], ["c", 1, 1], ["e", 1, 2], ["d", 1, 1]]);
  });
  it("reads the arrows the other way round when it looks for the origin", () => {
    expect(traceSteps({ direction: "backward", nodes: [node("use"), node("set")], edges: [edge("set", "use", "assigned")] }).map((s) => [s.node.id, s.how])).toEqual([["use", ""], ["set", "assigned"]]);
  });
  it("says where the value ends up, and keeps steps that nothing leads to", () => {
    const steps = traceSteps({ direction: "forward", nodes: [node("a"), node("b", { sink: "database" }), node("c", { source: "request" })], edges: [edge("a", "b")] });
    expect(steps.map((s) => stepWords(s, "forward"))).toEqual(["Start", "Reaches the database", "Arrives with a web request"]);
  });
});

describe("execution flow", () => {
  const ref = (id: number): SymbolRef => ({ id, name: `f${id}`, kind: "function", path: "a.py", start: 1, end: 2, summary: "", summary_source: "", signature: "", test: false });
  const call = (id: number, more: Partial<FlowNode> = {}, children: FlowNode[] = []): FlowNode => ({ symbol: ref(id), via: "calls", line: 1, at: "a.py", confidence: 1, certainty: "verified", provenance: "", label: "", endpoint: null, stage: "Code", cut: "", children, ...more });
  it("sets apart what runs before the handler and what runs later", () => {
    const root = call(1, {}, [call(2, { state: "framework" }, [call(3)]), call(4, {}, [call(5, { later: true }, [call(6)])]), call(7, { state: "framework" })]);
    const x = arrange({ root, guards: [{ name: "f2", symbol: ref(2), path: "a.py", line: 1, text: "", certainty: "verified", how: "" }] });
    expect([x.root.children.map((c) => c.symbol.id), x.before.map((c) => c.symbol.id), x.later.map((l) => [l.by.id, l.node.symbol.id])]).toEqual([[4, 7], [2], [[4, 5]]]);
    expect([stepsIn(x.root), stepsIn(x.later[0]!.node)]).toEqual([2, 1]);
  });
});

describe("large graphs and changes", () => {
  it("draws the best connected boxes, the ones asked for, and keeps their order", () => {
    const nodes = ["a", "b", "c", "d"].map((id) => ({ id })), edges = [{ source: "c", target: "b" }, { source: "c", target: "a" }, { source: "b", target: "a" }, { source: "c", target: "d" }];
    expect(mostConnected(nodes, edges, 2).map((n) => n.id)).toEqual(["a", "c"]);
    expect(mostConnected(nodes, edges, 2, new Set(["d"])).map((n) => n.id)).toEqual(["c", "d"]);
    expect(mostConnected(nodes, edges, 9)).toHaveLength(4);
  });
  it("marks whole words that differ, and nothing else", () => {
    expect(difference("def f(a, b)", "def f(a, root, b)")).toEqual({ before: ["def f(a, ", "", "b)"], after: ["def f(a, ", "root, ", "b)"] });
    expect(difference("load(x)", "loaded(x)").after).toEqual(["", "loaded", "(x)"]);
    expect(difference("same", "same").after).toEqual(["same", "", ""]);
  });
});

describe("colours", () => {
  const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");
  const rgba = (h: string) => [1, 3, 5, 7].map((i) => (h.length > i ? parseInt(h.slice(i, i + 2), 16) : 255));
  const light = (c: number[]) => [0.2126, 0.7152, 0.0722].reduce((sum, k, i) => { const x = c[i]! / 255; return sum + k * (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); }, 0);
  const contrast = (a: number[], b: number[]) => { const [x, y] = [light(a), light(b)]; return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const over = (top: number[], under: number[]) => under.map((u, i) => (top[i]! * top[3]! + u * (255 - top[3]!)) / 255);

  it.each(["light", "dark"])("keeps small text readable on every surface, marked or not: %s", (theme) => {
    const block = css.match(new RegExp(`\\[data-theme="${theme}"\\] \\{([^}]*)\\}`))![1]!;
    const v = Object.fromEntries([...block.matchAll(/--([\w-]+): (#\w+);/g)].map((m) => [m[1]!, rgba(m[2]!)]));
    for (const surface of ["bg", "panel", "raised", "hover"]) for (const mark of ["", "marker-soft", "marker-wash"]) for (const text of ["text", "muted", "faint", "marker-text", "danger", "ok", "code-keyword", "code-string", "code-number", "code-comment", "code-type"]) {
      const under = mark ? over(v[mark]!, v[surface]!) : v[surface]!;
      expect(contrast(v[text]!, under), `${text} on ${surface} ${mark}`).toBeGreaterThanOrEqual(4.5);
    }
    for (const text of ["text", "muted", "faint", "marker-text", "danger", "ok"]) expect(contrast(v[text]!, v.canvas!), `${text} on the canvas`).toBeGreaterThanOrEqual(4.5);
    for (const fill of ["primary", "primary-hover"]) expect(contrast(v["on-primary"]!, v[fill]!), `on ${fill}`).toBeGreaterThanOrEqual(4.5);
    for (const hue of ["blue", "teal", "green", "violet", "rose", "orange", "slate"]) for (const surface of ["bg", "panel", "raised", "hover"]) expect(contrast(v[`hue-${hue}`]!, v[surface]!), `${hue} on ${surface}`).toBeGreaterThanOrEqual(3);
    const tile = Number(/--tile: (\d+)%/.exec(block)![1]) / 100, some = (colour: number[], share: number) => [...colour.slice(0, 3), share * 255];
    for (const hue of ["blue", "teal", "green", "violet", "rose", "orange", "slate"].map((h) => v[`hue-${h}`]!)) for (const surface of ["bg", "panel", "raised", "hover"]) for (const under of [v[surface]!, over(v["marker-wash"]!, v[surface]!)]) expect(contrast(over(some(hue, GLYPH.letters), v.text!), over(some(hue, tile), under)), `letters of a glyph on ${surface}`).toBeGreaterThanOrEqual(4.5);
  });
  it.each(["light", "dark"])("keeps the colours of relationships apart, also for colour-blind readers: %s", (theme) => {
    // Distances in OKLab, times 100, after Machado's simulation: 15 for full colour vision and 8 for the two common kinds of red-green blindness.
    const block = css.match(new RegExp(`\\[data-theme="${theme}"\\] \\{([^}]*)\\}`))![1]!, linear = (hue: string) => rgba(new RegExp(`--hue-${hue}: (#\\w+);`).exec(block)![1]!).slice(0, 3).map((c) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4));
    const see: Record<string, number[][]> = { full: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]], protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]] };
    const lab = (c: number[], kind: string) => { const [r, g, b] = see[kind]!.map((row) => Math.max(0, Math.min(1, row[0]! * c[0]! + row[1]! * c[1]! + row[2]! * c[2]!))) as [number, number, number], l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b); return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s]; };
    const hues = ["rose", "violet", "blue", "teal", "orange", "green"];
    for (const [kind, least] of [["full", 15], ["deutan", 8], ["protan", 8]] as const) hues.forEach((a, i) => hues.slice(i + 1).forEach((b) => { const [p, q] = [lab(linear(a), kind), lab(linear(b), kind)]; expect(100 * Math.hypot(...p.map((x, k) => x - q[k]!)), `${a} and ${b}, ${kind}`).toBeGreaterThanOrEqual(least); }));
  });
  it("keeps text readable on the stage, which is dark in both themes", () => {
    const stage = rgba(css.match(/@utility stage \{[^}]*, (#[\da-f]{6});/)![1]!), dark = css.match(/\[data-theme="dark"\] \{([^}]*)\}/)![1]!;
    for (const text of ["text", "muted", "faint"]) expect(contrast(rgba(dark.match(new RegExp(`--${text}: (#\\w+);`))![1]!), stage), text).toBeGreaterThanOrEqual(4.5);
  });
});
