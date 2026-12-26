// Writes docs/DIAGRAMS.md, one SVG for each diagram and the page index.html: node docs/diagrams/build.mjs
// Numbers in the diagrams are counted in the source here, so they are right whenever this has run.
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { STYLE } from "./draw.mjs";
import { figures } from "./figures.mjs";

const HERE = dirname(fileURLToPath(import.meta.url)), ROOT = join(HERE, "..", ".."), CODE = join(ROOT, "backend", "codescope");
const read = (...p) => readFileSync(join(...p), "utf8");
const lines = (t) => (t ? t.split("\n").length - (t.endsWith("\n") ? 1 : 0) : 0);
const matches = (t, rx) => (t.match(rx) ?? []).length;

function counts() {
  const modules = {};
  for (const d of ["api", "ai", "services", "intel"]) {
    const names = readdirSync(join(CODE, d)).filter((n) => n.endsWith(".py"));
    modules[d] = { files: names.filter((n) => n !== "__init__.py").length, lines: names.reduce((n, f) => n + lines(read(CODE, d, f)), 0) };
  }
  const web = readdirSync(join(ROOT, "frontend", "src"), { recursive: true }).filter((n) => /\.tsx?$/.test(n));
  modules.frontend = { files: web.length, lines: web.reduce((n, f) => n + lines(read(ROOT, "frontend", "src", f)), 0) };
  const routes = readdirSync(join(CODE, "api")).filter((n) => n.endsWith(".py")).reduce((n, f) => n + matches(read(CODE, "api", f), /^@router\.(get|post|put|patch|delete)\(/gm), 0);
  // The table of intents takes in a second one, from repository.py.
  const intents = ["answers.py", "repository.py"].reduce((n, f) => n + matches(/^HANDLERS[^{]*\{([\s\S]*?)^\}|^HANDLERS[^{]*\{(.*)\}$/m.exec(read(CODE, "ai", f))?.[0] ?? "", /"\w+":/g), 0);
  return { modules, routes, tables: matches(read(CODE, "models.py"), /^class \w+\(Base\):/gm), intents };
}

// The interface's own colours (frontend/src/app/globals.css).
const LIGHT = { bg: "#fbfbf9", panel: "#f4f4f0", raised: "#ffffff", hover: "#ebebe5", line: "#dddcd4", strong: "#8b8f88", text: "#1a1e1d", muted: "#4c5552", marker: "#f3d75b", "on-marker": "#1a1e1d", danger: "#ad3019" };
const DARK = { bg: "#0f1213", panel: "#151919", raised: "#1b2021", hover: "#222829", line: "#262c2d", strong: "#66706e", text: "#e4e8e6", muted: "#adb7b4", marker: "#e8c547", "on-marker": "#121515", danger: "#ee917f" };
const vars = (c) => Object.entries(c).map(([k, v]) => `--${k}:${v}`).join(";");
const fixed = STYLE.replace(/var\(--([\w-]+)\)/g, (_, k) => LIGHT[k]).replaceAll(".diagram ", "").replace(/^\.diagram\{/m, "svg{");

const count = counts(), all = figures(count), esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
for (const { from, id } of all) for (const p of from) if (!existsSync(join(ROOT, p))) throw new Error(`${id}: ${p} does not exist any more. Read the diagram again.`);

// ---- one file for each diagram ------------------------------------------------
for (const { f, id, alt } of all) {
  const svg = f.svg(alt, `<style>${fixed}</style>`).replace("</style>", `</style><rect width="${f.width}" height="${f.height}" fill="${LIGHT.bg}"/>`);
  writeFileSync(join(HERE, `${id}.svg`), svg + "\n");
}

// ---- docs/DIAGRAMS.md -----------------------------------------------------------
const KEY = "Rounded: start or end. Diamond: a decision. Cylinder: stored data. Double sides: has a diagram or a process of its own. Offset copies: several at once. Grey without a border: outside RepoWeave. Red: refused, failed or not found. Dashed: only when it is switched on. Yellow: what the diagram is about. Brackets: a border between processes, machines or parts.";
writeFileSync(join(ROOT, "docs", "DIAGRAMS.md"), `# Diagrams

Drawn from the source, engine ${/ENGINE_VERSION = "([^"]+)"/.exec(read(CODE, "intel", "__init__.py"))[1]}. The words that belong to them are in [ARCHITECTURE.md](ARCHITECTURE.md) and [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md).

${KEY}

${all.map((x) => `- [${x.name}](#${x.name.toLowerCase().replace(/[^\w\s-]/g, "").replace(/\s/g, "-")})`).join("\n")}

${all.map((x) => `## ${x.name}

**${x.title}.** ${x.text}

![${x.alt}](diagrams/${x.id}.svg)

Drawn from ${x.from.map((p) => `[${p.replace("backend/codescope/", "")}](../${p})`).join(", ")}.`).join("\n\n")}

## Changing a diagram

This page and the pictures are written by a script. Edit \`docs/diagrams/figures.mjs\`, then:

\`\`\`powershell
node docs/diagrams/build.mjs
\`\`\`

It counts modules, addresses, tables and question types in the source, and stops when a file that a diagram was drawn from is gone. Whether a diagram still tells the truth, only reading the source can show. \`docs/diagrams/index.html\` is the same set as one page, in light and dark.
`);

// ---- the page ---------------------------------------------------------------------
const mark = '<svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true"><path d="M7.5 3.5H4v17h3.5M16.5 3.5H20v17h-3.5" fill="none" stroke="currentColor" stroke-width="2"/><rect x="7" y="10" width="10" height="4" fill="var(--marker)"/></svg>';
const key = [["end", "Start or end"], ["ask", "Decision"], ["store", "Stored data"], ["part", "Has its own part"], ["many", "Several at once"], ["out", "Outside RepoWeave"], ["stop", "Refused or failed"], ["step dash", "Only if switched on"], ["step hl", "What it is about"]];
const shape = (k) => `<svg viewBox="0 0 44 26" width="44" height="26" class="diagram" aria-hidden="true"><g class="box ${k}">${k === "ask" ? '<path class="s" d="M22 1L43 13L22 25L1 13Z"/>' : k === "store" ? '<path class="s" d="M4 5a18 4 0 0 1 36 0V21a18 4 0 0 1-36 0Z"/><path class="s n" d="M4 5a18 4 0 0 0 36 0"/>'
  : `${k === "many" ? '<rect class="s" x="7" y="7" width="34" height="17" rx="3"/>' : ""}<rect class="s" x="2" y="2" width="${k === "many" ? 34 : 40}" height="${k === "many" ? 17 : 22}" rx="${k === "end" ? 11 : 3}"/>${k === "part" ? '<path class="s n" d="M7 2V24M37 2V24"/>' : ""}`}</g></svg>`;
const section = (x) => `<section id="${x.id}">
<h2>${esc(x.name)}</h2>
<p class="claim">${esc(x.title)}.</p>
<p>${esc(x.text)}</p>
<figure><div class="scroll" tabindex="0" role="group" aria-label="${esc(x.name)}">${x.f.svg(x.alt)}</div></figure>
<p class="from">Drawn from ${x.from.map((p) => `<code>${esc(p.replace("backend/codescope/", ""))}</code>`).join(" ")}</p>
</section>`;
writeFileSync(join(HERE, "index.html"), `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>RepoWeave architecture</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;560;620;640;680&family=JetBrains+Mono:wght@400&display=swap">
<style>
:root{color-scheme:light;${vars(LIGHT)}}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;${vars(DARK)}}}
:root[data-theme=light]{color-scheme:light;${vars(LIGHT)}}
:root[data-theme=dark]{color-scheme:dark;${vars(DARK)}}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:64px}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 "Hanken Grotesk","Segoe UI",system-ui,sans-serif;overflow-x:clip}
header,section,footer{max-width:1240px;margin:0 auto;padding-inline:20px}
header{padding-block:28px 4px;display:grid;grid-template-columns:auto 1fr;gap:4px 14px;align-items:center}
h1{font-size:clamp(30px,4vw,40px);line-height:1.05;font-weight:680;letter-spacing:-.02em;margin:0}
header p{grid-column:1/-1;margin:8px 0 0;max-width:68ch;color:var(--muted)}
nav{position:sticky;top:0;z-index:1;background:var(--bg);border-bottom:1px solid var(--line);margin-top:14px}
nav div{max-width:1240px;margin:0 auto;padding-inline:10px;display:flex;overflow-x:auto;scrollbar-width:none}
nav a{flex:none;padding:12px 10px;font-size:14px;color:var(--muted);text-decoration:none;border-bottom:2px solid transparent}
nav a:hover{color:var(--text)}
nav a[aria-current]{color:var(--text);border-color:var(--marker)}
a:focus-visible,.scroll:focus-visible{outline:2px solid var(--strong);outline-offset:2px}
section{padding-block:34px 30px}
section+section{border-top:1px solid var(--line)}
h2{font-size:27px;line-height:1.15;font-weight:660;letter-spacing:-.012em;margin:0 0 6px}
section p{margin:0;max-width:74ch;color:var(--muted)}
section p.claim{color:var(--text);font-size:18px;line-height:1.4;font-weight:560;margin-bottom:6px}
figure{margin:20px 0 14px}
.scroll{overflow-x:auto}
.scroll svg{display:block;width:100%;min-width:980px;height:auto}
.from{font-size:13.5px}
section p.from{max-width:none}
code{font:12.5px "JetBrains Mono",Consolas,monospace;overflow-wrap:anywhere;margin-right:8px}
.key{display:flex;flex-wrap:wrap;gap:8px 22px;list-style:none;margin:0 auto;padding:16px 20px 0;max-width:1240px;font-size:14px;color:var(--muted)}
.key li{display:flex;align-items:center;gap:8px}
footer{padding-block:20px 48px;font-size:14px;color:var(--muted);border-top:1px solid var(--line)}
@media print{nav{position:static}.scroll svg{min-width:0}section{break-inside:avoid}}
${STYLE}</style>
</head>
<body>
<header>${mark}<h1>RepoWeave architecture</h1><p>How the parts work together, from the browser to the engine. ${all.length} diagrams, drawn from the source and not from the plan.</p></header>
<nav aria-label="Diagrams"><div>${all.map((x) => `<a href="#${x.id}">${esc(x.name)}</a>`).join("")}</div></nav>
<main>
${section(all[0])}
<ul class="key" aria-label="What the shapes mean">${key.map(([k, t]) => `<li>${shape(k)}${t}</li>`).join("")}</ul>
${all.slice(1).map(section).join("\n")}
</main>
<footer>Modules, addresses, tables and question types were counted in the source when this page was written.</footer>
<script>{
const links = [...document.querySelectorAll("nav a")], bar = document.querySelector("nav div");
const watch = new IntersectionObserver((seen) => {
  for (const s of seen) if (s.isIntersecting) for (const a of links) {
    const on = a.hash === "#" + s.target.id;
    if (on) { a.setAttribute("aria-current", "true"); bar.scrollLeft = a.offsetLeft - bar.clientWidth / 2 + a.offsetWidth / 2; } else a.removeAttribute("aria-current");
  }
}, { rootMargin: "-30% 0px -65% 0px" });
document.querySelectorAll("section").forEach((s) => watch.observe(s));
}</script>
</body>
</html>
`);
console.log(`${all.length} diagrams, ${count.routes} addresses, ${count.tables} tables, ${count.intents} intents`, count.modules);
