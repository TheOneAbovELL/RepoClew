// Every diagram of the project, with the text that goes with it. `node docs/diagrams/build.mjs` writes the files.
// Each one names the source files it was drawn from: when those change, read the diagram again.
import { Figure } from "./draw.mjs";

const B = "backend/codescope/";

export function figures(count) {
  const all = [];
  const add = (f, about) => all.push({ f, id: f.id, ...about });

  // ---- the system -----------------------------------------------------------------------------
  {
    const f = new Figure("system", 1200, 852);
    f.zone(16, 16, 290, 470, "Browser");
    f.box("pages", 36, 54, 250, 64, "Pages", ["Projects, import, overview, learn,", "docs, compare, settings"], "step", { left: true });
    f.box("work", 36, 132, 250, 64, "Workspace", ["Monaco editor with explain, context,", "execution flow, learn and ask"], "step", { left: true });
    f.box("arch", 36, 210, 250, 64, "Architecture", ["Map, flows and change impact, drawn", "with React Flow and dagre"], "step", { left: true });
    f.box("folder", 36, 288, 250, 64, "Folder import", ["Packs a folder into a ZIP before", "it is sent"], "step", { left: true });
    f.box("cache", 36, 392, 250, 74, "Query cache", ["TanStack Query, by repository.", "Dropped when a new version is ready"], "step", { left: true });

    f.zone(400, 16, 420, 470, "API process", "FastAPI, keeps no state of its own");
    f.box("guard", 420, 54, 380, 46, "Guard", ["Request id, origin and size checks, security headers"]);
    f.box("static", 420, 118, 182, 58, "Static interface", ["Built pages, no Node here"]);
    f.box("routes", 618, 118, 182, 58, "Routes", [`${count.routes} addresses under /api`]);
    f.box("access", 420, 194, 380, 46, "Access", ["Session, ownership, rate limits, slots per person"]);
    f.box("ai", 420, 258, 380, 46, "Answers (ai)", ["Questions, evidence, checks, choice of provider"]);
    f.box("services", 420, 322, 380, 46, "Graph readers (services)", ["RepoGraph and everything that reads through it"]);
    f.box("iso", 420, 408, 370, 52, "Analysis processes, up to 3", ["Parse source for one request, killed when too slow"], "many");

    f.box("engine", 400, 512, 420, 56, "Engine: codescope.intel", ["Languages, parsing, linking, explanations, flow. Pure functions."], "step", { hl: true });

    f.zone(400, 594, 420, 242, "Worker");
    f.box("parse", 420, 634, 168, 74, ["Parsing processes", "1 to 6"], ["One file at a time"], "many");
    f.box("job", 618, 634, 182, 84, "Job process", ["Read, parse, link,", "store, publish"]);
    f.box("sup", 420, 754, 380, 62, "Supervisor", ["Claims jobs, reports every 10 s, ends a job after 60 min.", "A second lane takes small archives meanwhile"]);

    f.zone(900, 130, 284, 390, "Kept data");
    f.box("db", 930, 168, 224, 146, "Database", ["SQLite or PostgreSQL", "Accounts, sessions, queue", "Files, symbols, relationships", "Conversations, notes, usage"], "store");
    f.box("st", 930, 336, 224, 164, "Object storage", ["Local folder or S3", "Source and parse results in packs", "Word index, state of the links", "Uploads until they are read"], "store");
    f.box("model", 930, 32, 224, 74, "Model provider", ["Optional. Gets selected code only,", "if the owner switched AI on"], "out");
    f.box("github", 930, 700, 224, 58, "GitHub", ["Optional. Fixed hosts only"], "out");

    f.zone(16, 512, 290, 324, "Same computer, on request", "", "off");
    f.box("assistant", 36, 552, 250, 46, "Coding assistant", [], "out");
    f.box("mcp", 36, 672, 250, 126, "MCP server", ["python -m repoweave mcp", "", "Read-only, 10 tools, and only the", "repositories named at the start"], "step");

    f.line([306, 77], "guard:l", { label: ["HTTPS,", "cookie"], at: [353, 77] });
    f.line("guard:b-99", "static:t").line("guard:b+99", "routes:t").line("routes:b", "access:t+99").line("access:b", "ai:t").line("ai:b", "services:t").line("services:b-5", "iso:t");
    f.line("ai:r", "model:l", { dash: true, mid: 846 });
    f.line("services:r-8", "db:l+10", { mid: 866 }).line("services:r+8", "st:l-65");
    f.line("iso:b+5", "engine:t", { label: "runs", at: [610, 494] });
    f.line("parse:t+20", "engine:b-86", { label: "runs", at: [524, 582] }).line("job:t", "engine:b+99", { label: "links with", at: [709, 582] });
    f.line("job:l", "parse:r+5").line("sup:r-10", "db:l+42", { mid: 888 });
    f.line("sup:t+99", "job:b");
    f.line("job:r-26", "db:l+42", { mid: 888 }).line("job:r-26", "st:l+30", { mid: 888 }).line("job:r+26", "github:l", { dash: true, mid: 866 });
    f.line("assistant:b", "mcp:t", { label: "standard input and output", both: true });
    f.line("mcp:r", "services:l", { mid: 353, label: ["same graph", "readers"], at: [353, 440] });
    add(f, {
      name: "The whole system", title: "Two kinds of process share one engine, one database and one store",
      text: "The API answers people. The worker imports repositories. They never talk to each other directly: a job is a row in the database, and results are rows and packs. GitHub is asked by both, the API for the description of a repository and the worker for its archive. Both processes call the same engine, which knows nothing about the web or the database.",
      from: [B + "main.py", B + "guard.py", B + "worker.py", B + "mcp.py", B + "services/isolated.py", B + "storage.py", B + "db.py"],
      alt: "Browser, API process, worker, engine, database, object storage and the optional GitHub, model provider and MCP connections",
    });
  }

  // ---- layers ---------------------------------------------------------------------------------
  {
    const f = new Figure("layers", 1200, 848);
    const band = (y, h, label, note, groups, kind) => {
      f.zone(16, y, 884, h, label, note);
      const gap = 10, w = (848 - gap * (groups.length - 1)) / groups.length;
      groups.forEach(([title, ...names], i) => f.box(`${label}/${title}`, 34 + i * (w + gap), y + 38, w, h - 52, title, names, "step", { left: true, mono: true, top: true, hl: kind === "hl" }));
    };
    const n = (d) => `${count.modules[d].files} modules, ${count.modules[d].lines.toLocaleString("en")} lines`;
    band(16, 96, "Interface", `frontend/src, ${count.modules.frontend.lines.toLocaleString("en")} lines of TypeScript`, [["Pages"], ["Workspace"], ["Graphs and map"], ["Shared parts"], ["State and API client"]]);
    band(140, 92, "api", n("api"), [["accounts"], ["repositories"], ["comprehension"], ["analysis"], ["providers"], ["schemas"]]);
    band(260, 170, "ai", n("ai"), [["Question", "pipeline", "question", "resolve", "task", "answers"], ["Search", "retrieval", "wordindex", "vocabulary", "words", "absence"], ["Answers", "subject_answers", "run_answers", "change_answers", "data_answers", "list_answers", "repository"],
      ["Walks", "traverse", "runs", "statements", "kinds", "notes"], ["Wording", "compose", "comprehension", "summaries", "markdown", "addresses"], ["Model", "assistant", "prompts", "routing", "providers", "vendors"]]);
    band(458, 176, "services", n("services"), [["Import", "indexer, archive", "classify, parsed", "parse_job, rows", "github, scip_job", "compiler_index", "unresolved"], ["Graph", "graph", "reader", "navigation", "textsearch", "owners"], ["Follow", "flows", "execution", "trace", "verdict", "behaviour"],
      ["Change", "impact", "contracts", "compare", "pending, patch", "signature"], ["Show", "map", "learning", "documents", "semantic"], ["Isolation", "isolated", "analysis_jobs"]]);
    band(662, 170, "intel", `the engine, ${n("intel")}`, [["Languages", "languages", "templates", "markup"], ["Parsing", "parsing", "imports", "classes", "model"], ["Frameworks", "frameworks", "wiring, events", "stages", "configuring", "rust_routes"], ["Linking", "linking", "linkstate", "connecting", "scip", "scip_merge", "common_names"],
      ["Explaining", "explain", "concepts", "naming", "navigate"], ["Flow", "flow", "flow_facts", "flow_effects", "fields", "library"], ["Project", "overview", "hierarchy", "units", "lifecycle", "ownership"]], "hl");
    f.line([458, 112], [458, 140]).line([458, 232], [458, 260]).line([458, 430], [458, 458]).line([458, 634], [458, 662]);
    f.line([250, 458], [250, 430], { kind: "stop" });
    f.text(262, 449, "documents and indexer", "d").text(470, 131, "HTTP only", "d").text(470, 251, "imports", "d").text(470, 449, "imports", "d").text(470, 653, "imports", "d");
    f.zone(930, 140, 254, 494, "Beside the layers");
    f.box("core1", 948, 178, 218, 84, "Start", ["__main__, main", "worker, mcp"], "step", { left: true, mono: true });
    f.box("core2", 948, 276, 218, 84, "Protect", ["guard", "security"], "step", { left: true, mono: true });
    f.box("core3", 948, 374, 218, 100, "Keep", ["db, models, migrations", "storage", "backup, housekeeping"], "step", { left: true, mono: true });
    f.box("core4", 948, 488, 218, 84, "Run", ["config", "logs"], "step", { left: true, mono: true });
    f.line([900, 186], [930, 186]).line([900, 345], [930, 345]).line([900, 546], [930, 546]);
    f.box("pure", 930, 705, 254, 84, "No web, no database, no AI", ["Standard library and tree-sitter", "only, so a desktop version", "can reuse it"], "out");
    f.line("pure:l", [900, 747], { plain: true, dash: true });
    add(f, {
      name: "Layers and modules", title: "Each layer may use the ones below it",
      text: "A layer can use everything beneath it, not only its neighbour. The red arrow marks the two places that reach upwards today: services/documents.py uses the wording and routing of ai, and services/indexer.py builds the word index there.",
      from: ["AGENTS.md", B + "services/documents.py", B + "services/indexer.py", B + "intel/__init__.py"],
      alt: "Five layers: interface, api, ai, services and intel, with their modules, and the shared modules beside them",
    });
  }

  // ---- worker ---------------------------------------------------------------------------------
  {
    const f = new Figure("worker", 1200, 420);
    f.box("queue", 24, 60, 168, 230, "Queue", ["The jobs table.", "Accounts with the", "fewest running jobs", "go first"], "store");
    f.zone(326, 16, 858, 388, "Worker", "a small tree of processes, because imported code is hostile input");
    f.box("l1", 350, 70, 200, 78, "First lane", ["Takes any job"], "step", { hl: true });
    f.box("l2", 350, 196, 200, 78, "Second lane", ["Archives up to 10 MB, only", "while the first is busy"]);
    f.box("clean", 350, 322, 200, 62, "Housekeeping", ["Every 6 hours, when idle"]);
    f.box("j1", 654, 70, 200, 78, "Job process", ["Does the import. Never", "parses source itself"]);
    f.box("j2", 654, 196, 200, 78, "Second job process", ["Exists only when needed,", "ends after 60 s without work"]);
    f.box("p1", 950, 70, 206, 78, "Parsing processes, 1 to 6", ["By processors, free memory", "and amount of source"], "many");
    f.box("p2", 950, 196, 206, 78, "Parsing processes", ["The same rules"], "many");
    f.box("old", 654, 322, 502, 62, "Removes", ["Expired sessions and counters, old audit rows, files that nothing refers to"]);
    f.line("queue:r-84", "l1:l-18", { label: "next job", at: [258, 91] }).line("l1:l+18", "queue:r-48", { label: "alive, every 10 s", at: [258, 127] }).line("queue:r+60", "l2:l", { label: "a small one", at: [258, 235] });
    f.line("l1:r", "j1:l", { label: ["one job, killed", "after 60 min"], on: true }).line("l2:r", "j2:l", { on: true });
    f.line("j1:r", "p1:l", { label: ["a file,", "10 s"], on: true }).line("j2:r", "p2:l");
    f.line("clean:r", "old:l");
    add(f, {
      name: "Inside the worker", title: "Every process that touches imported code can be killed without losing the job",
      text: "The supervisor only claims, watches and ends. If a file is too slow, its parsing process dies and that one file is marked. If the job process dies, the job goes back to the queue and continues after its last finished step.",
      from: [B + "worker.py", B + "services/isolated.py", B + "housekeeping.py"],
      alt: "The queue feeds two lanes of the worker, each with a job process and parsing processes",
    });
  }
  {
    const f = new Figure("states", 1200, 520);
    f.zone(16, 16, 1168, 286, "Job", "jobs.status");
    f.box("q", 60, 104, 170, 50, "queued", [], "end").box("run", 470, 104, 170, 50, "running", [], "end").box("done", 960, 104, 170, 50, "done", [], "end", { hl: true }).box("fail", 470, 230, 170, 50, "failed", [], "stop");
    f.line("q:r", "run:l", { label: "claimed by a worker, attempt + 1", on: true }).line("run:r", "done:l", { label: "published in one transaction", on: true });
    f.line("run:t", "q:t", { via: [{ y: 66 }], label: "no sign of life for 90 s, or the worker was stopped", at: [350, 66], on: true });
    f.line("run:b", "fail:t", { kind: "stop", label: "cancelled, refused, over 60 min, or an error", at: [572, 192], anchor: "start", on: true });
    f.line("q:b+20", "fail:l-10", { kind: "stop", label: "cancelled, or three attempts used up", at: [320, 245], on: true });
    f.line("fail:l+12", "q:b-20", { label: "try again", at: [320, 267], on: true });
    f.zone(16, 324, 1168, 180, "Version", "repository_versions.status");
    f.box("vq", 60, 376, 150, 50, "queued", [], "end").box("vi", 300, 376, 150, 50, "indexing", [], "end").box("vr", 540, 376, 150, 50, "readable", [], "end").box("vy", 780, 376, 150, 50, "ready", [], "end", { hl: true }).box("vf", 1000, 376, 150, 50, "failed", [], "stop");
    f.line("vq:r", "vi:l").line("vi:r", "vr:l").line("vr:r", "vy:l").line("vr:t", "vf:t", { kind: "stop", via: [{ y: 352 }], on: true, label: "the job failed, here or earlier", at: [845, 352] });
    f.text(375, 448, "The archive is being read", "d", "middle").text(615, 448, "Tree, files and text", "d", "middle").text(615, 464, "search already answer", "d", "middle").text(855, 448, "Current. Its rows", "d", "middle").text(855, 464, "never change again", "d", "middle").text(1075, 448, "The version before", "d", "middle").text(1075, 464, "stays in use", "d", "middle").text(135, 448, "Waiting", "d", "middle");
    add(f, {
      name: "States of a job", title: "A version becomes current in one step or not at all",
      text: "A lease protects each attempt: every write first checks that the job still belongs to this worker, so two workers can never mix their rows.",
      from: [B + "worker.py", B + "models.py", B + "services/indexer.py", B + "api/repositories.py"],
      alt: "A job goes from queued to running to done or failed; a version from queued over indexing and readable to ready",
    });
  }

  // ---- import ---------------------------------------------------------------------------------
  {
    const f = new Figure("import", 1200, 760);
    const col = [[10, 272, "Read"], [292, 236, "Parse"], [538, 272, "Link"], [820, 196, "Store"], [1026, 164, "Publish"]];
    for (const [x, w, t] of col) f.zone(x, 16, w, 560, t);
    f.box("a1", 26, 56, 240, 46, "Get the archive", ["Upload, sample or GitHub"], "end");
    f.box("a2", 26, 126, 240, 78, "Check every entry", ["Names, links, size, ratio. Secrets,", "dependencies and binaries stay out"]);
    f.box("a3", 56, 228, 180, 88, ["Same contents", "as before?"], [], "ask");
    f.box("a4", 26, 352, 112, 62, "Use the old", ["pack and result"]).box("a5", 154, 352, 112, 62, "Write to a", ["new pack"]);
    f.box("a6", 26, 456, 240, 62, "One row for each file", ["Language, hash, kind: source,", "test, generated, vendored, data"]);
    f.line("a1:b", "a2:t").line("a2:b", "a3:t").line("a3:b", "a4:t", { label: "yes", at: [106, 334], on: true }).line("a3:b", "a5:t", { label: "no", at: [186, 334], on: true });
    f.line("a4:b", "a6:t-64").line("a5:b", "a6:t+64");

    f.box("b1", 310, 56, 202, 62, "Files without a result", ["Largest first"]);
    f.box("b2", 310, 152, 194, 62, "Parsing processes", ["Tree-sitter, one file each"], "many");
    f.box("b3", 330, 250, 162, 84, ["Finished", "in 10 s?"], [], "ask");
    f.box("b4", 316, 372, 190, 62, "Save the results", ["Every 2,000 files or 20 s"]);
    f.box("b5", 316, 476, 190, 78, "Once more, alone", ["Then marked as not", "analysed, still readable"], "stop");
    f.line("a6:r", "b1:l", { mid: 287 }).line("b1:b", "b2:t+4").line("b2:b+4", "b3:t").line("b3:b", "b4:t", { label: "yes", on: true }).line("b3:l", "b5:l", { via: [{ x: 304 }], kind: "stop", label: "no", at: [304, 345], on: true });

    f.box("c1", 562, 56, 232, 62, "Load all results", ["Needs every definition", "of the repository at once"]);
    f.box("c2", 562, 146, 232, 62, "Take over earlier links", ["Only files whose facts have", "changed are resolved again"]);
    f.box("c3", 562, 236, 232, 78, "Linker", ["Its own diagram:", "order of linking"], "part", { hl: true });
    f.box("c4", 562, 342, 232, 62, "Overview and coverage", ["Modules, layers, starts, services"]);
    f.box("c5", 562, 474, 232, 78, "Copy unchanged rows", ["Inside the database, at the", "same time as the linker works"]);
    f.line("b4:r", "c1:l-10", { mid: 533 }).line("c1:b", "c2:t").line("c2:b", "c3:t").line("c3:b", "c4:t").line("c1:l+14", "c5:l", { via: [{ x: 550 }] });

    f.box("d1", 834, 56, 168, 94, "Write what is new", ["Symbols, links,", "addresses, in short", "transactions"]);
    f.box("d2", 834, 186, 168, 62, "Embeddings", ["Only if switched on"], "step", { dash: true });
    f.box("d3", 834, 284, 168, 62, "Word index", ["For search and questions"]);
    f.line("c4:r", "d1:l", { mid: 815 }).line("c5:r", "d1:l", { mid: 815 }).line("d1:b", "d2:t").line("d2:b", "d3:t");
    f.box("e1", 1040, 56, 136, 110, "Make it current", ["One transaction:", "job done, version", "ready and in use"], "step", { hl: true });
    f.box("e2", 1040, 206, 136, 94, "Clean up", ["The upload, and", "all but the last", "3 versions"]);
    f.line("d3:r", "e1:l", { mid: 1021 }).line("e1:b", "e2:t");

    const left = [["Source packs", "Rows of the files"], ["Parse packs", "One result for each file"], ["State of the links", "Calls that stay open"], ["Rows of the index", "words.npz"], ["Current version"]];
    col.forEach(([x, w], i) => { f.box(`s${i}`, x + 16, 602, w - 32, 74, left[i][0], left[i].slice(1), "store"); f.line([x + w / 2, 576], `s${i}:t`); });
    f.box("v1", 10, 706, 272, 34, "indexing", [], "end").box("v2", 292, 706, 724, 34, "readable: the tree, files and text search already answer", [], "end").box("v3", 1026, 706, 164, 34, "ready", [], "end", { hl: true });
    add(f, {
      name: "Importing a repository", title: "Each step leaves its result behind, so an interrupted import continues",
      text: "Below the five steps stands what each one leaves, and what people can already do with the version at that moment. An update runs the same way, while the version before stays in use: unchanged files keep their packs, results and rows, and only files whose facts have changed are linked again. A new engine version parses everything once more.",
      from: [B + "services/indexer.py", B + "services/archive.py", B + "services/classify.py", B + "services/rows.py", B + "ai/wordindex.py"],
      alt: "Flowchart of the import: read, parse, link, store, publish, with what each step leaves in the database and the storage",
    });
  }

  // ---- linking --------------------------------------------------------------------------------
  {
    const f = new Figure("linking", 1200, 400);
    const step = (id, i, row, title, kinds, text, opts) => f.box(id, 16 + i * 200, row ? 180 : 24, 168, 104, title, [], "step", { top: true, left: true, ...opts })
      .raw(`<g class="box left${opts?.hl ? " hl" : ""}">${[...kinds.map((k) => ["m strong", k]), ...text.map((k) => ["d", k])].map(([c, t], n) => `<text class="${c}" x="${30 + i * 200}" y="${(row ? 180 : 24) + 40 + n * 16.5}">${t}</text>`).join("")}</g>`);
    step("i", 0, 0, "Imports", ["imports"], ["By the rules of each", "language"]);
    step("h", 1, 0, "Inheritance", ["inherits, implements", "overrides"], []);
    step("c", 2, 0, "Calls", ["calls, renders", "queries, references"], ["How: next diagram"], { hl: true });
    step("x", 3, 0, "Compiler index", [], ["Only with a SCIP file.", "Where both speak about", "a name, it wins"], { dash: true });
    step("e", 4, 0, "Events and queues", ["publishes, handles"], []);
    step("p", 5, 0, "Web addresses", ["requests"], ["Routes to handlers, the", "browser's requests to", "routes"]);
    step("g", 5, 1, "Guards", ["guards"], ["Checks before a handler,", "in their order"]);
    step("s", 4, 1, "Settings", ["configures"], ["From a file or key to the", "code that reads it"]);
    step("t", 3, 1, "Tests", ["tests"], ["Direct, by a request", "or indirect"]);
    step("n", 2, 1, "Starts", [], ["Where the program", "begins"]);
    step("w", 1, 1, "Importance", [], ["From the number and kind", "of links that arrive"]);
    step("d", 0, 1, "Differences", [], ["Files whose links are not", "those of the last version"]);
    for (const [a, b] of ["ih", "hc", "cx", "xe", "ep"]) f.line(`${a}:r`, `${b}:l`);
    f.line("p:b", "g:t");
    for (const [a, b] of ["gs", "st", "tn", "nw", "wd"]) f.line(`${a}:l`, `${b}:r`);
    f.zone(16, 312, 1168, 72, "");
    f.text(36, 344, "Every link is one row:", "big");
    const cells = [["kind", 214], ["from → to", 296], ["file and line", 402], ["confidence, 0 to 1", 524], ["how it was found", 690]];
    for (const [t, x] of cells) f.text(x, 344, t, "m strong");
    f.text(36, 368, "0.95 and above is shown as verified, everything below as inferred. The reader can always open the line and look.", "d");
    add(f, {
      name: "Order of linking", title: "Links are made in a fixed order, because each step needs the one before",
      text: "The names in the code font are the kinds of relationship that a step writes. A call can only be resolved once imports and base classes are known; a request from the browser can only find its route once the prefixes of all routers are.",
      from: [B + "intel/linking.py", B + "intel/connecting.py", B + "intel/configuring.py", B + "intel/scip_merge.py", B + "intel/linkstate.py"],
      alt: "Twelve linking steps from imports to differences, and the parts of a relationship row",
    });
  }
  {
    const f = new Figure("call", 1200, 650);
    f.box("start", 16, 296, 140, 56, "A call", ["object.name()"], "end", { mono: true });
    f.box("q1", 196, 272, 170, 104, ["Is there an", "object in front?"], [], "ask");
    f.line("start:r", "q1:l");
    f.box("q2", 416, 40, 170, 104, ["Is it the", "parent class?"], [], "ask");
    f.box("q3", 646, 40, 170, 104, ["Is its type or", "module known?"], [], "ask");
    f.box("q4", 876, 40, 170, 104, ["Defined in this", "repository?"], [], "ask");
    f.line("q1:t", "q2:l", { label: "yes", at: [281, 200] }).line("q2:r", "q3:l", { label: "no" }).line("q3:r", "q4:l", { label: "yes" });
    f.box("r2", 416, 196, 170, 62, "Method of the parent", ["0.95, 0.8 with several"]);
    f.box("r4", 1010, 196, 174, 62, "Its method", ["up to 1.0, inherited 0.95"], "step", { hl: true });
    f.box("n4", 820, 196, 174, 62, "No link", ["It belongs to a library"], "stop");
    f.line("q2:b", "r2:t", { label: "yes", at: [501, 168] }).line("q4:r", "r4:t+37", { via: [{ x: 1134 }], label: "yes", at: [1134, 150] }).line("q4:b", "n4:t", { mid: 170, label: "no", at: [935, 160] });
    f.box("q5", 616, 290, 230, 128, ["Only one method", "with this name, and", "not a common one?"], [], "ask");
    f.line("q3:b", "q5:t", { label: "no", at: [731, 220] });
    f.box("r5", 876, 296, 174, 46, "That one, as a guess", ["0.6"]);
    f.box("n5", 876, 366, 308, 46, "Not linked, but counted as open", ["so that numbers of callers say “at least”"], "stop");
    f.line("q5:r", "r5:l", { mid: 861, label: "yes", at: [852, 318] }).line("q5:r", "n5:l", { mid: 861, label: "no", at: [852, 392] });
    f.box("q6", 416, 480, 170, 104, ["Hidden by a", "local variable?"], [], "ask");
    f.box("q7", 646, 480, 170, 104, ["In this file, or", "imported?"], [], "ask");
    f.box("q8", 876, 480, 170, 104, ["Same package,", "or a wildcard?"], [], "ask");
    f.line("q1:b", "q6:l", { label: "no", at: [281, 450] }).line("q6:r", "q7:l", { label: "no" }).line("q7:r", "q8:l", { label: "no" });
    f.box("r6", 416, 604, 170, 40, "What it stands for, 0.8", []);
    f.box("r7", 646, 604, 170, 40, "That function, 1.0", [], "step", { hl: true });
    f.box("r8", 876, 604, 170, 40, "0.95, or 0.7 if several", []);
    f.box("r9", 1070, 502, 114, 60, "Only one", ["of its name: 0.7", "or no link"]);
    f.line("q6:b", "r6:t").line("q7:b", "r7:t").line("q8:b", "r8:t").line("q8:r", "r9:l");
    f.text(511, 598, "yes", "d", "start").text(741, 598, "yes", "d", "start").text(971, 598, "yes", "d", "start").text(1050, 524, "no", "d");
    add(f, {
      name: "How a call finds its target", title: "A call gets the confidence of the weakest step that led to its target",
      text: "The numbers are the confidence stored with the link. This is the main path; single languages have rules of their own, such as extension methods in C#, crates in Rust or functions that Composer loads in PHP.",
      from: [B + "intel/linking.py", B + "intel/common_names.py", B + "services/unresolved.py"],
      alt: "Decision tree for resolving one call, with the confidence of each result between 0.6 and 1.0",
    });
  }

  // ---- readers --------------------------------------------------------------------------------
  {
    const f = new Figure("readers", 1200, 472);
    f.box("rows", 16, 60, 180, 124, "Index", ["Files, symbols,", "relationships, addresses", "of one version"], "store");
    f.box("packs", 16, 230, 180, 108, "Packs", ["Source text and", "parse results"], "store");
    f.box("graph", 262, 60, 170, 278, "RepoGraph", ["The door to the index:", "all readers start here.", "", "Made for one request,", "one owner and", "one version"], "step", { hl: true });
    f.box("iso", 262, 372, 160, 72, "Analysis processes", ["Facts that need the", "source parsed again"], "many");
    f.line("rows:r", "graph:l-77").line("packs:r", "graph:l+85").line("graph:b", "iso:t+5", { both: true, label: "on demand", at: [347, 355] });
    f.zone(486, 16, 698, 440, "What reads through it", "with the address under /api/repositories/{id}");
    f.line("graph:r", [486, 199]);
    f.list("g1", 504, 56, 210, "Find", [["Search", "/search"], ["Tree, files", "/tree /file"], ["Definition", "/definition"], ["All uses", "/references"]], { h: 204, step: 26 });
    f.list("g2", 730, 56, 210, "Understand", [["Explanation", "/explain"], ["Context", "/context"], ["Behaviour", "/behaviour"], ["Summary", "/summary"], ["Control flow", "/control-flow"], ["Data flow", "/data-flow"]], { h: 204, step: 26 });
    f.list("g3", 956, 56, 210, "Follow", [["Execution", "/flow"], ["Main flows", "/catalogue"], ["A value", "/trace"], ["From outside", "/reach"], ["Start-up", "/lifecycle"]], { h: 204, step: 26 });
    f.list("g4", 504, 276, 210, "Change", [["Impact", "/impact"], ["Pasted diff", "/impact/diff"], ["Two versions", "/compare"]], { h: 160, step: 26 });
    f.list("g5", 730, 276, 210, "See", [["Map", "/map"], ["How A reaches B", "/connection"], ["Views", "/architecture"]], { h: 160, step: 26 });
    f.list("g6", 956, 276, 210, "Ask and learn", [["Questions", "/ask"], ["Lessons, quizzes", "/lessons"], ["Documents", "/documents"], ["Notes", "/notes"]], { h: 160, step: 26 });
    add(f, {
      name: "What reads the graph", title: "All features read one graph, so they start from the same facts",
      text: "Explanations, flows, impact, the map, lessons and answers get their facts from the same rows. Everything else that needs source text parsed goes to a process that can be stopped. Notes are the exception: they are stored beside the graph and only point into it.",
      from: [B + "services/graph.py", B + "services/reader.py", B + "services/analysis_jobs.py", B + "api/comprehension.py", B + "api/analysis.py"],
      alt: "RepoGraph reads the index and the packs, and six groups of features read through it",
    });
  }

  // ---- request --------------------------------------------------------------------------------
  {
    const f = new Figure("request", 1200, 330);
    f.zone(120, 16, 288, 298, "Guard", "every write");
    f.zone(424, 16, 436, 298, "Access", "every route of a repository");
    const y = 76, ask = (id, x, t) => f.box(id, x, y, 132, 92, t, [], "ask"), no = (id, x, c, t) => f.box(`${id}n`, x + 6, 226, 120, 62, c, t, "stop");
    f.box("in", 12, 98, 90, 48, "Request", [], "end");
    ask("a", 130, ["Sent by", "RepoWeave?"]); no("a", 130, "403", ["Another site"]);
    ask("b", 268, ["Size stated", "and fine?"]); no("b", 268, "411, 413", ["Unknown, too big"]);
    ask("c", 434, ["Signed", "in?"]); no("c", 434, "401", ["No session"]);
    ask("d", 574, ["Under the", "limits?"]); no("d", 574, "429", ["Too many"]);
    ask("e", 714, ["Theirs, and", "ready?"]); no("e", 714, "404", ["Like a missing one"]);
    f.box("g", 884, 98, 96, 48, "RepoGraph", [], "step", { hl: true });
    f.box("p", 1000, 214, 184, 78, "Analysis process", ["429 when all are busy,", "503 when it was too slow"], "part");
    f.box("out", 1094, 98, 90, 48, "Answer", [], "end");
    f.line("in:r", "a:l").line("a:r", "b:l").line("b:r", "c:l").line("c:r", "d:l").line("d:r", "e:l").line("e:r", "g:l").line("g:r", "out:l");
    for (const i of "abcde") f.line(`${i}:b`, `${i}n:t`, { kind: "stop", label: "no", on: true });
    f.line("g:b", "p:l", { label: "parses", at: [932, 200] }).line("p:t+47", "out:b");
    add(f, {
      name: "Checks before an answer", title: "Another person's repository looks exactly like one that does not exist",
      text: "Limits are counted twice: requests in a time window in the database, so that all processes share them, and requests at the same moment in memory, for each process. A test walks through every address of the API as a stranger and signed out.",
      from: [B + "guard.py", B + "security.py", B + "api/comprehension.py", B + "main.py"],
      alt: "A request passes the guard and the access checks before the graph is read; each refusal has its status code",
    });
  }

  // ---- ask ------------------------------------------------------------------------------------
  {
    const f = new Figure("ask", 1200, 650);
    f.zone(16, 16, 1168, 316, "Always", "answered from the graph");
    f.box("q", 34, 80, 110, 48, "Question", [], "end");
    f.box("u", 176, 66, 150, 76, "Understand", ["Up to 3 parts, one of", `${count.intents} intents for each`]);
    f.box("s", 358, 66, 150, 76, "Resolve", ["Names, files, settings,", "“it” from before"]);
    f.box("n", 540, 54, 150, 100, ["Does it name", "any code?"], [], "ask");
    f.box("w", 730, 66, 140, 76, "Walk the graph", ["Every walk has a", "limit and says so"]);
    f.box("c", 902, 66, 124, 76, "Compose", ["Answer first,", "then the steps"]);
    f.box("k", 1058, 66, 110, 76, "Check", ["Cited lines", "contain it"], "step", { hl: true });
    f.box("r", 540, 214, 150, 92, "Search", ["Names, then BM25", "over words, then", "neighbours; ranked"]);
    f.box("m", 725, 210, 150, 100, ["Does anything", "deal with it?"], [], "ask");
    f.box("x", 902, 229, 124, 62, "Say what", ["is missing"], "stop");
    f.line("q:r", "u:l").line("u:r", "s:l").line("s:r", "n:l").line("n:r", "w:l", { label: "yes", on: true }).line("w:r", "c:l").line("c:r", "k:l");
    f.line("n:b", "r:t", { label: "no", on: true }).line("r:r", "m:l").line("m:t", "w:b", { label: "yes", on: true }).line("m:r", "x:l", { }).line("x:t", "c:b");
    f.text(878, 253, "no", "d");
    f.zone(16, 354, 836, 280, "Only if allowed", "a model words the same facts", "off");
    f.box("al", 1038, 380, 150, 100, ["Is a model", "allowed here?"], [], "ask");
    f.line("k:b", "al:t");
    f.box("ev", 686, 392, 148, 76, "Collect evidence", ["The answer above, its", "source, then more"]);
    f.box("md", 506, 392, 148, 76, "Model provider", ["Streams text, has", "no tools"], "out");
    f.box("ok", 330, 380, 144, 100, ["Complete", "answer?"], [], "ask");
    f.box("ve", 186, 392, 112, 76, "Verify", ["Unknown marks", "are removed"]);
    f.box("a1", 34, 404, 120, 52, "Answer", ["a model's wording"], "end");
    f.box("a2", 886, 547, 298, 56, "Answer from static analysis", ["with citations and the plan"], "end", { hl: true });
    f.box("no", 317, 544, 170, 62, "Keep the first answer", ["and say why"]);
    f.line("al:l", "ev:r", { label: "yes" }).line("ev:l", "md:r").line("md:l", "ok:r").line("ok:l", "ve:r").line("ve:l", "a1:r");
    f.text(326, 422, "yes", "d", "end");
    f.line("al:b", "a2:t+78", { label: "no" }).line("ok:b", "no:t", { label: "no", on: true }).line("no:r", "a2:l", { });
    add(f, {
      name: "From a question to an answer", title: "The answer exists before any model is asked",
      text: "A model never supplies facts. It receives the finished answer and the source behind it and may word them better. If it fails, or was never allowed, the first answer is shown as it is.",
      from: [B + "ai/pipeline.py", B + "ai/question.py", B + "ai/resolve.py", B + "ai/retrieval.py", B + "ai/absence.py", B + "ai/compose.py", B + "ai/assistant.py"],
      alt: "Flowchart from a question over the graph to a checked answer, with an optional second lane through a model",
    });
  }

  // ---- explain --------------------------------------------------------------------------------
  {
    const f = new Figure("explain", 1200, 420);
    f.box("s", 16, 78, 120, 52, "Selection", ["lines or a file"], "end");
    f.box("a", 168, 58, 160, 92, "Explain", ["From the syntax tree,", "in one of four levels:", "beginner to deep"], "part", { hl: true });
    f.box("c", 360, 58, 160, 92, "Add the context", ["Role, callers, what", "it uses, from", "the graph"]);
    f.box("q1", 552, 52, 150, 104, ["Is a model", "allowed here?"], [], "ask");
    f.box("q2", 744, 52, 150, 104, ["Same code and", "evidence before?"], [], "ask");
    f.box("m", 936, 58, 116, 92, "Model", ["Fills a fixed", "form, within", "the budget"], "out");
    f.box("v", 1080, 58, 104, 92, "Validate", ["Lines and", "marks must", "exist"]);
    f.line("s:r", "a:l").line("a:r", "c:l").line("c:r", "q1:l").line("q1:r", "q2:l", { label: "yes" }).line("q2:r", "m:l", { label: "no" }).line("m:r", "v:l");
    f.box("o1", 517, 300, 220, 62, "Static explanation", ["RepoWeave static analysis"], "end", { hl: true });
    f.box("o2", 772, 300, 180, 62, "The same, with a line", ["that says what failed"], "end");
    f.box("o3", 1004, 300, 180, 62, "Worded by a model", ["over the static one"], "end");
    f.line("q1:b", "o1:t", { label: "no" }).line("q2:b", "o3:t-60", { mid: 236, label: "yes, from the cache", at: [880, 236] });
    f.line("m:b-40", "o2:t+40", { kind: "stop", mid: 264, label: ["fails, or the", "allowance is used up"], at: [964, 186], anchor: "start" }).line("v:b", "o3:t+38", { label: "kept in the cache", at: [1132, 262] });
    f.text(16, 316, "What the cache looks at", "big").text(16, 340, "The hash of the file, the lines, the level, the evidence,", "d").text(16, 358, "the callers, the prompt, the engine and the model.", "d").text(16, 376, "A change in an unrelated file keeps an explanation.", "d");
    add(f, {
      name: "Explaining a selection", title: "The static explanation is always computed first",
      text: "Parsing the selection takes place in a process that can be killed. The model's text only replaces fields that pass validation; line numbers outside the selection and references to code that was not provided are dropped.",
      from: [B + "ai/comprehension.py", B + "services/analysis_jobs.py", B + "intel/explain.py", B + "intel/concepts.py", B + "ai/prompts.py"],
      alt: "Flowchart from a selection to a static explanation or one that a model worded",
    });
  }

  // ---- provider -------------------------------------------------------------------------------
  {
    const f = new Figure("provider", 1200, 520);
    f.box("t", 16, 86, 110, 52, "A task", ["for a model"], "end");
    f.box("q1", 158, 60, 160, 104, ["AI on for this", "repository?"], [], "ask");
    f.box("q2", 358, 60, 160, 104, ["Has the person", "a provider?"], [], "ask");
    f.box("own", 560, 81, 186, 62, "Their own, in order", ["The next only where ticked"]);
    f.box("q3", 358, 226, 160, 104, ["Did the operator", "set one up?"], [], "ask");
    f.box("op", 560, 247, 186, 62, "The operator's", ["With a limit for each day"]);
    f.box("q4", 800, 60, 170, 104, ["Free to use,", "and does it fit?"], [], "ask");
    f.box("go", 1020, 81, 164, 62, "Send the request", ["Short tasks: fast model"], "out");
    f.box("q5", 1017, 226, 170, 104, ["Did it", "answer?"], [], "ask");
    f.box("q6", 800, 226, 170, 104, ["Worth a", "second try?"], [], "ask");
    f.box("q7", 800, 386, 170, 104, ["Is another one", "allowed?"], [], "ask");
    f.box("yes", 1042, 412, 120, 52, "Answer", [], "end", { hl: true });
    f.box("no", 358, 407, 160, 62, "Static answer", ["with the reason"], "end", { hl: true });
    f.line("t:r", "q1:l").line("q1:r", "q2:l", { label: "yes" }).line("q2:r", "own:l", { label: "yes" }).line("own:r", "q4:l").line("q2:b", "q3:t", { label: "no" }).line("q3:r", "op:l", { label: "yes" }).line("op:r", "q4:l", { mid: 773 });
    f.line("q1:b", "no:l", { via: [{ y: 438 }], label: "no: nothing is sent", at: [238, 340] }).line("q3:b", "no:t", { label: "no" });
    f.line("q4:r", "go:l", { label: "yes" }).line("go:b", "q5:t").line("q5:b", "yes:t", { label: "yes" }).line("q5:l", "q6:r", { label: "no" }).line("q6:b", "q7:t", { label: "no" }).line("q7:l", "no:r", { label: "no", at: [650, 438] });
    f.line("q6:t+40", "go:b-40", { label: "once", at: [990, 186], mid: 186 });
    f.line("q4:b-40", "q7:l-22", { via: [{ y: 196 }, { x: 778 }], label: "no", at: [778, 350] });
    f.line("q7:b", "own:t", { via: [{ y: 508 }, { x: 1194 }, { y: 18 }], label: "yes: the next in the order", at: [900, 18] });
    add(f, {
      name: "Which provider answers", title: "Code goes only where its owner agreed",
      text: "A second try happens once, when a provider cannot be reached or asks to wait up to five seconds. “Free to use” means: no daily limit reached and no pause after too many requests. A provider that has begun to answer is never continued by another one.",
      from: [B + "ai/routing.py", B + "ai/providers.py", B + "ai/vendors.py", B + "api/providers.py"],
      alt: "Decision tree for choosing a model provider, ending in an answer or in the static one",
    });
  }

  // ---- impact ---------------------------------------------------------------------------------
  {
    const f = new Figure("impact", 1200, 420);
    f.box("s", 16, 150, 160, 92, "What changes", ["A function, file, folder", "or a pasted diff"], "end");
    f.box("w", 212, 142, 180, 108, "Walk the links back", ["Who calls, renders,", "requests, queries, builds", "on it: up to 7 steps"]);
    f.box("m", 428, 150, 160, 92, "Multiply", ["the confidence of all", "links along the way"], "step", { hl: true });
    f.line("s:r", "w:l").line("w:r", "m:l");
    const lv = [["direct", "One step away, 0.75 or more"], ["transitive", "Further away, 0.75 or more"], ["possible", "Below 0.75, or through a queue,", "a framework or a base type"], ["uncertain", "Below 0.5"]];
    lv.forEach(([t, ...d], i) => { f.box(t, 660, 26 + i * 96, 220, 72, t, d); f.line("m:r", `${t}:l`, { mid: 624 }); });
    f.list("also", 950, 26, 234, "Found along the way", [["Web addresses and fields"], ["Tests that reach it"], ["Settings, stored data"], ["Owners of the files"], ["Calls that stay open"]], { h: 168 });
    f.box("risk", 950, 254, 234, 132, "Risk, with its reasons", ["low, from 0.3 medium,", "from 0.6 high.", "For a pasted diff also", "“not known”"], "end");
    f.line([900, 110], "also:l").line("also:b", "risk:t");
    f.raw(`<path class="line" d="M880 62H900V350H880M880 158H900M880 254H900"/>`);
    add(f, {
      name: "What a change can reach", title: "A distant effect through two guesses looks as uncertain as it is",
      text: "The walk goes against the direction of the links. A guard or a setting is followed forwards, because it influences what comes after it. A file or a folder is followed for five steps.",
      from: [B + "services/impact.py", B + "services/contracts.py", B + "services/pending.py", B + "services/signature.py", B + "services/owners.py"],
      alt: "Flowchart from a change over the incoming links to four levels of effect and a risk",
    });
  }

  // ---- data model -----------------------------------------------------------------------------
  {
    const f = new Figure("data", 1200, 900);
    const X = [16, 216, 416, 616, 816, 1016], W = 168;
    const table = (id, c, y, cols, opts = {}) => f.list(id, X[c] + (opts.dx ?? 0), y, opts.w ?? W, id, cols.map((t) => [t]), { mono: true, step: 16, h: 44 + cols.length * 16, ...opts });
    table("users", 0, 24, ["id", "email", "password_hash", "preferences"]);
    table("projects", 1, 24, ["id", "owner_id", "name", "description"]);
    table("repositories", 2, 24, ["id", "project_id", "source, branch", "ai_enabled", "current_version_id"]);
    table("repository_versions", 3, 24, ["id", "repository_id", "number, status", "engine_version", "overview, stats"]);
    table("files", 4, 24, ["id", "version_id", "path, language, sha", "pack, parse_pack", "importance, note"]);
    table("symbols", 5, 24, ["id", "version_id, file_id", "parent_id", "name, kind, lines", "signature, summary"]);
    f.line("users:r-20", "projects:l-20", { crow: true }).line("projects:r-20", "repositories:l-28", { crow: true }).line("repositories:r-28", "repository_versions:l-28", { crow: true }).line("repository_versions:r-28", "files:l-28", { crow: true }).line("files:r-28", "symbols:l-28", { crow: true });

    table("auth_sessions", 0, 206, ["user_id", "token_hash", "expires_at"]);
    table("github_credentials", 0, 322, ["user_id", "login, kind", "token_encrypted"]);
    table("ai_providers", 0, 438, ["user_id", "vendor, model", "key_encrypted", "position, fallback", "daily_tokens"]);
    table("audit_log", 0, 586, ["user_id", "action, target", "ip"]);
    table("notes", 1, 206, ["user_id", "repository_id", "path, lines", "text"]);
    table("lesson_progress", 1, 338, ["user_id", "repository_id", "lesson, done", "answers"]);
    table("usage_records", 1, 470, ["user_id", "repository_id", "provider_id", "tokens, cached"]);
    table("conversations", 1, 602, ["id", "user_id", "repository_id", "title"]);
    table("jobs", 2, 206, ["repository_id", "version_id, user_id", "status, stage", "worker, attempts", "heartbeat_at"]);
    table("explanations", 2, 354, ["repository_id", "key: what it rests on", "payload"]);
    table("documents", 2, 470, ["repository_id", "version_id", "kind, content"]);
    table("messages", 2, 760, ["conversation_id", "role, content", "citations"]);
    for (const [t, side] of [["auth_sessions", "r"], ["github_credentials", "r"], ["ai_providers", "r"], ["audit_log", "r"], ["notes", "l"], ["lesson_progress", "l"], ["usage_records", "l"], ["conversations", "l"]]) f.line("users:r+24", `${t}:${side}`, { crow: t !== "github_credentials", plain: t === "github_credentials", mid: 200 });
    for (const [t, side] of [["notes", "r"], ["lesson_progress", "r"], ["usage_records", "r"], ["conversations", "r"], ["jobs", "l"], ["explanations", "l"], ["documents", "l"]]) f.line("repositories:l+28", `${t}:${side}`, { crow: true, mid: 400 });
    f.line("conversations:b", "messages:l", { crow: true });

    f.list("relationships", 816, 250, 368, "relationships", [["version_id", ""], ["kind", "calls, imports, requests, tests …"], ["src_file_id, src_symbol_id", "from"], ["dst_file_id, dst_symbol_id", "to"], ["line", "where the source shows it"], ["confidence", "0 to 1"], ["provenance", "how it was found"], ["label", "what kind of use"]], { mono: true, step: 20, h: 206, hl: true });
    f.line("files:b", "relationships:t-100", { crow: true, label: "from and to", at: [900, 200] }).line("symbols:b", "relationships:t+100", { crow: true, label: "from and to", at: [1100, 200] });
    f.list("endpoints", 816, 496, 368, "endpoints", [["version_id, file_id, line"], ["method, path", "GET /api/orders"], ["symbol_id, handler", "what answers"], ["confidence, note", "why it is uncertain"]], { mono: true, step: 20, h: 126 });
    for (const t of ["relationships", "endpoints"]) f.line("repository_versions:r+28", `${t}:l`, { crow: true, mid: 800 });
    f.zone(616, 660, 568, 216, "Not tied to a repository or a person");
    table("id_blocks", 3, 704, ["name", "next"], { dx: 20 });
    table("rate_counters", 4, 704, ["key, window", "count"], { dx: 4 });
    f.text(636, 812, "id_blocks hands out numbers in blocks, so that an import can write rows of several", "d").text(636, 829, "tables at once. rate_counters are the limits that all processes share.", "d");
    add(f, {
      name: "Data model", title: `${count.tables} tables, and one of them is the graph`,
      text: "The upper row is the chain of ownership: deleting a user, project or repository deletes everything to its right. The most important columns are shown; the complete list is in DATABASE_DESIGN.md. Links to a version or a person that repeat elsewhere are named in the tables and not drawn. Rows of the audit log stay, without the person.",
      from: [B + "models.py", "docs/DATABASE_DESIGN.md"],
      alt: "Entity diagram: users, projects, repositories, versions, files and symbols, with the tables that belong to them",
    });
  }

  // ---- interface ------------------------------------------------------------------------------
  {
    const f = new Figure("journey", 1200, 560);
    f.box("a", 16, 40, 100, 52, "Landing", ["/"], "end", { mono: true });
    f.box("b", 146, 30, 150, 72, "Sign in", ["/login  /register"], "step", { mono: true });
    f.box("c", 326, 30, 150, 72, "Projects", ["/app"], "step", { mono: true });
    f.box("d", 506, 30, 176, 72, "Import", ["ZIP, folder, GitHub", "or the sample"]);
    f.box("p", 712, 30, 170, 72, "Progress", ["On the overview page,", "asked for every 0.7 s"]);
    f.box("e", 930, 14, 160, 104, ["Can files", "be read yet?"], [], "ask");
    f.box("g", 900, 160, 220, 72, "Workspace, early", ["Read and search while the", "analysis goes on"], "step", { dash: true });
    f.box("o", 506, 160, 176, 72, "Overview", ["/app/repo"], "step", { hl: true, mono: true });
    f.line("a:r", "b:l").line("b:r", "c:l").line("c:r", "d:l").line("d:r", "p:l").line("p:r", "e:l").line("e:b", "g:t", { label: "yes" }).line("e:r", "p:t", { via: [{ x: 1120 }, { y: 8 }], label: "not yet", at: [900, 8] }).line("g:l", "o:r", { label: "ready", at: [850, 196] }).line("p:b", "o:r", { via: [{ y: 196 }] }).line("c:b", "o:l", { label: "open one", at: [440, 196] }).line("o:b", [594, 286]);
    const L = [["Workspace", "/workspace", ["Files, search, outline", "Explain, behaviour", "Repository context", "Execution flow, values", "Learn, ask, notes"]], ["Architecture", "/architecture", ["Map", "Calls, API, data", "Execution flow", "Change impact", "Pasted changes"]], ["Learn", "/learn", ["Lessons from the code", "Quizzes", "Progress"]], ["Docs", "/docs", ["Written from the graph", "Overview, onboarding", "API and more"]],
      ["Compare", "/compare", ["Two versions", "Changed symbols", "Risks, tests"]], ["Settings", "/settings", ["Level, theme", "AI providers, GitHub", "Sessions, usage", "Delete the account"]]];
    f.zone(16, 286, 984, 258, "Pages of a repository", "addresses under /app");
    L.forEach(([t, addr, rows], i) => { const x = i === 5 ? 1020 : 34 + i * 194; f.list(t, x, 328, i === 5 ? 164 : 172, t, [[addr], ...rows.map((x) => [x])], { h: 196, step: 23 }); });
    add(f, {
      name: "A person's way through the interface", title: "Reading can start before the analysis is finished",
      text: "Every page keeps its place in the address, so a link opens the same file, line and view. The selection in the workspace is one shared state: explanation, context, flow and questions always speak about the same lines.",
      from: ["frontend/src/components/app/shell.tsx", "frontend/src/components/workspace/workspace-page.tsx", "frontend/src/components/graph/architecture-page.tsx", "frontend/src/lib/hooks.ts"],
      alt: "From the landing page over sign-in, projects and import to the overview and the pages of a repository",
    });
  }

  // ---- deployment -----------------------------------------------------------------------------
  {
    const f = new Figure("deploy", 1200, 480);
    f.zone(16, 16, 500, 448, "One computer", "python -m repoweave serve");
    f.box("m", 176, 60, 180, 46, "Migrate", ["schema, once at the start"]);
    f.box("api", 40, 176, 200, 62, "API and interface", ["localhost:8000"], "step", { hl: true });
    f.box("wk", 292, 176, 200, 62, "Worker", ["Started again if it ends"]);
    f.line("m:b-20", "api:t", { mid: 140 }).line("m:b+20", "wk:t", { mid: 140 }).line("api:r", "wk:l", { label: "starts", on: true });
    f.box("sq", 50, 316, 180, 104, "SQLite", ["codescope.db", "in the data folder"], "store", {}).box("lf", 302, 316, 180, 104, "Folder", ["storage", "in the data folder"], "store", {});
    f.line("api:b", "sq:t").line("wk:b", "lf:t").line("api:b+40", "lf:t-60", { mid: 276 }).line("wk:b-30", "sq:t+50", { mid: 292 });

    f.zone(540, 16, 644, 448, "Containers", "docker compose, written and reviewed, never run", "off");
    f.box("px", 564, 176, 124, 62, "Your proxy", ["HTTPS"], "out");
    f.box("mg", 770, 60, 190, 46, "migrate", ["runs once, then ends"], "step");
    f.box("ap", 740, 176, 170, 62, "app", ["API and interface"], "step", { hl: true });
    f.box("wo", 970, 176, 180, 62, "worker", ["--scale worker=2"], "many", { mono: true });
    f.line("px:r", "ap:l").line("mg:b-40", "ap:t", { mid: 140 }).line("mg:b+40", "wo:t", { mid: 140 });
    f.box("pg", 730, 316, 190, 104, "db", ["PostgreSQL 18"], "store").box("vo", 970, 316, 190, 104, "data", ["A shared volume,", "or S3"], "store");
    f.line("ap:b", "pg:t").line("wo:b+5", "vo:t").line("ap:b+40", "vo:t-64", { mid: 276 }).line("wo:b-24", "pg:t+50", { mid: 292 });
    add(f, {
      name: "Where it runs", title: "The same program runs alone or in parts",
      text: "On one computer a single command starts everything. For more people the parts run apart: more workers for more imports, more API processes for more readers. The container files have not been run yet, because the machine they were written on has no Docker.",
      from: [B + "__main__.py", "docker-compose.yml", "Dockerfile", "docs/DEPLOYMENT_GUIDE.md"],
      alt: "Deployment on one computer with SQLite, and with containers and PostgreSQL",
    });
  }
  return all;
}
