// Writes src/data/preview.json: real engine output on samples/bookshop, shown on the landing page.
// Needs a running server (REPOWEAVE_API, default http://127.0.0.1:8000). Uses a throwaway account and deletes it.
import { randomBytes } from "node:crypto";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const base = `${process.env.REPOWEAVE_API ?? "http://127.0.0.1:8000"}/api`;
let cookie = "";
async function call(method, path, body) {
  const res = await fetch(base + path, { method, headers: { "X-RepoWeave": "1", "Content-Type": "application/json", cookie }, body: body && JSON.stringify(body) });
  cookie = res.headers.get("set-cookie")?.split(";")[0] ?? cookie;
  const text = await res.text();
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${text}`);
  return text.startsWith("data:") ? text.split("\n\n").filter(Boolean).map((x) => JSON.parse(x.slice(5))) : text ? JSON.parse(text) : null;
}

const password = randomBytes(18).toString("base64url");
await call("POST", "/auth/register", { email: `preview-${Date.now()}@example.com`, password, name: "Preview" });
try {
  const project = await call("POST", "/projects", { name: "Preview" });
  const { id } = await call("POST", `/projects/${project.id}/repositories/sample`);
  const repo = `/repositories/${id}`;
  for (let i = 0; ; i++) {
    const s = await call("GET", `${repo}/status`);
    if (s.ready) break;
    if (s.job?.status === "failed" || i > 120) throw new Error(`The sample was not indexed: ${s.job?.error}`);
    await new Promise((r) => setTimeout(r, 500));
  }
  const info = await call("GET", repo);
  const files = [];
  for (const [path, names] of [["backend/app/services/checkout.py", ["place_order", "reserve_stock"]], ["web/src/api.ts", ["submitOrder"]], ["backend/app/services/pricing.py", null]]) {
    const f = await call("GET", `${repo}/file?path=${encodeURIComponent(path)}`);
    const passages = [];
    for (const s of f.symbols.filter((x) => (names ? names.includes(x.name) : x.kind === "function"))) {
      const levels = {};
      for (const level of ["beginner", "learner", "intermediate", "advanced", "deep"]) {
        const x = await call("POST", `${repo}/explain`, { path, start: s.start, end: s.end, level, ai: false });
        levels[level] = { simple: x.simple, lines: x.lines.map(({ start, end, text, depth }) => ({ start, end, text, depth })), role: x.repository_role, edge: x.edge_cases };
      }
      passages.push({ name: s.name, start: s.start, end: s.end, levels });
    }
    files.push({ path, language: f.language, content: f.content, passages });
  }
  const find = async (name, path) => (await call("GET", `${repo}/search?mode=symbols&q=${name}`)).symbols.find((s) => s.name === name && s.path.includes(path));
  const flow = await call("GET", `${repo}/flow/${(await find("handleCheckout", "Cart")).id}`);
  const steps = [];
  (function walk(n, depth) {
    if (n.provenance === "passed as a value") return;
    steps.push({ name: n.symbol.name, path: n.symbol.path, line: n.symbol.start, stage: n.stage, summary: n.symbol.summary, certainty: n.certainty, provenance: n.provenance, endpoint: n.endpoint && `${n.endpoint.method} ${n.endpoint.path}`, depth });
    n.children.forEach((c) => walk(c, depth + 1));
  })(flow.root, 0);
  const impact = await call("GET", `${repo}/impact/${(await find("order_total", "pricing")).id}`);
  const question = "What uses `order_total`?";
  const answer = (await call("POST", `${repo}/ask`, { question, ai: false })).at(-1);
  if (answer.type !== "done" || !answer.content) throw new Error(`The assistant did not answer: ${JSON.stringify(answer)}`);
  const languages = await call("GET", "/languages");
  const brief = (a) => ({ name: a.name, path: a.path, depth: a.depth, certainty: a.certainty, test: a.test });
  const out = {
    sample: { name: info.name, files: info.counts.files, lines: info.counts.lines, engine: info.version.engine_version }, files, steps,
    impact: { name: impact.symbol.name, reached: [...impact.direct, ...impact.indirect].map(brief), endpoints: impact.endpoints.map((e) => `${e.method} ${e.path}`), tests: impact.tests, risk: impact.risk ?? null },
    ask: { question, content: answer.content, citations: answer.citations, engine: answer.engine }, languages,
  };
  const to = fileURLToPath(new URL("../src/data/preview.json", import.meta.url));
  writeFileSync(to, JSON.stringify(out));
  console.log(`Wrote ${to}: ${steps.length} steps, ${files.flatMap((f) => f.passages).length} passages, ${languages.languages.length} languages`);
} finally {
  await call("POST", "/me/delete", { password });
}
