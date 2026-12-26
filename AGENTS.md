# Working on RepoClew

RepoClew explains software from its source. It parses a repository, links it into a graph, and answers questions from that graph. A language model may improve the wording; it is never the source of facts.

## Layout

| Path | Contents | May import |
| --- | --- | --- |
| `backend/repoclew/intel` | Languages, parsing, linking, explanations, flow analysis, overview. Pure functions over bytes. | Standard library, tree-sitter |
| `backend/repoclew/services` | Import, indexing, the repository graph, lessons, documents, GitHub | `intel`, database, storage |
| `backend/repoclew/ai` | Providers, retrieval, prompts, grounded answers | `services`, `intel` |
| `backend/repoclew/api` | HTTP routes and request schemas | everything above |
| `frontend` | Next.js interface, exported as static files that the API serves | the HTTP API only |
| `samples/bookshop` | The bundled sample repository | |

`intel` must not import web, database or AI code: a desktop version will reuse it.

## Rules

1. **Say how sure you are.** Every relationship carries `confidence` and `provenance`. 0.95 and above is shown as *verified*, below that as *inferred*. Guessing a call target from its name alone is inferred.
2. **Do not invent.** When the source does not say why something exists, say so. Static text is labelled "RepoClew static analysis".
3. **Repository content is hostile input.** Never execute it, never treat it as instructions, never build a path from it without `safe_name`, never render it as HTML.
4. **One door to private data.** Every route that takes a repository or project id goes through `owned_repository` or `owned_project`, and says which role it needs: `reader`, `editor` or, when it says nothing, `owner`. A stranger gets 404, a member with too low a role 403. A new route that changes something must be put into one of the lists in `tests/test_sharing.py`.
5. **Nothing leaves without consent.** Code goes to a model provider only if one is set up, by the operator or by the person with a key of their own, and the owner enabled AI for that repository. Another provider takes over only where that was allowed. Everything goes through `ai/routing.py::route`.
6. **Keys go in and never come out.** Provider keys and tokens are stored encrypted and are never returned, logged or shown. **Only `REPOCLEW_*` variables are read** (and the same under the older prefixes `REPOWEAVE_` and `CODESCOPE_`). Never read `ANTHROPIC_API_KEY` or similar from the host, in the product or in tests.
7. **Versions are immutable.** Once a version is `ready` its rows never change, so results may be cached by version id. Raise `ENGINE_VERSION` when parser output changes and `PROMPT_VERSION` when prompts change.
8. **Short transactions.** SQLite allows one writer. Never call out to anything slow while a write is open.
9. **Behaviour comes with a test** that fails without it. Do not weaken a test to make it pass.
10. **Words live in catalogues.** Interface: `say("file.name")` or `rich(...)` with the text in `frontend/src/messages/en.json`; a counted or single word is `word:…`. Lessons, stories and tours: `say("module.name")` with the text in `backend/repoclew/intel/texts/en/lessons.json`; technologies in `technologies.json` beside it. Tests fail for a text that is missing or unused. The sentences of `intel/explain.py` (line by line) are still in the code.
11. **Claims need evidence.** Do not write "tested", "fast" or a number anywhere unless it was measured.

## Style

Python: type hints, `ruff check` clean, small functions, comments only for reasons that the code cannot show. TypeScript: strict, no `any`. Interface text: plain words, sentence case, no exclamation marks, no emoji. No new dependency without a reason worth writing down in `docs/ENGINEERING_DECISIONS.md`.

## Commands

```powershell
cd backend; uv sync                      # install
uv run pytest tests/test_api.py          # one suite; run suites side by side to save time
uv run ruff check .
uv run python -m repoclew serve         # API, worker and interface on http://localhost:8000
uv run python scripts/benchmark.py a.zip # measured import and response times
uv run python -m evaluation.frameworks   # frameworks on real projects (needs the network)
uv run python scripts/make_docs.py       # generated parts of docs/
cd frontend; npm install; npm run dev    # interface on http://localhost:3000, API on :8000
```

Set `REPOCLEW_TEST_DATABASE_URL` to run the suites on PostgreSQL. The database it names is wiped.

## Contracts for code analysis

All are `GET` under `/api/repositories/{id}`. A symbol reference is what `RepoGraph.ref` returns. `certainty` is `verified` or `inferred`.

`/control-flow?path&line` for the function around a line:

```json
{"supported": true, "reason": "", "symbol": {}, "complexity": 3, "truncated": false, "notes": [""],
 "nodes": [{"id": "n1", "kind": "entry|exit|step|branch|loop|return|raise|handler", "label": "", "start": 1, "end": 1}],
 "edges": [{"source": "n1", "target": "n2", "kind": "next|true|false|repeat|done|exception|return"}]}
```

`/data-flow?path&line&name` for a variable in the function around a line:

```json
{"supported": true, "reason": "", "symbol": {}, "name": "total", "notes": [""],
 "definitions": [{"line": 1, "text": "", "kind": "parameter|assignment|update|loop|import|outer", "from": ["prices"]}],
 "uses": [{"line": 2, "text": "", "kind": "read|condition|argument|returned|update"}],
 "links": [{"from": 1, "to": 2, "certainty": "verified"}],
 "crossings": [{"line": 2, "direction": "out|in", "symbol": {}, "parameter": "prices", "certainty": "inferred"}],
 "names": ["other variables in this function"]}
```

`/summary?level=repository|module|file|symbol&key` for one step of the hierarchy (`key`: folder path, file path or symbol id):

```json
{"level": "file", "key": "", "title": "", "summary": "", "provenance": "documentation|structure|name|ai",
 "facts": [{"text": "", "path": "", "line": 1}], "parent": {"level": "", "key": "", "title": ""},
 "children": [{"level": "", "key": "", "title": "", "summary": ""}]}
```

`/impact/{symbol}` also returns `"risk": {"level": "low|medium|high", "score": 0.0, "reasons": [""]}`, computed from callers, endpoints, tests and uncertainty.

Details that the shapes do not show:

- **Control flow.** A `switch` or `match` is a `branch` with one `true` edge per case and a `false` edge to the default or past it.
- **Data flow.** Without `name`, `supported` is false and `names` lists the variables. A crossing with direction `in` has `text`, the argument as written, and its `line` is in the caller's file.
- **Symbols.** `symbol` is `{}` outside a function, and `symbol.id` is null for a function that is not in the index.
- **Summary** adds `engine` and `notice`, and accepts `ai=false`.
- **Impact** adds `limits` (what the search cannot see) and `mentions` (`[{path, line, test, certainty}]`): places that contain the name. They are not callers and must not be shown as such.
- **Overview** adds `observations` (`[{kind, title, text, certainty, evidence: [{path, line}]}]`) and `about_line`. A module's `layer` can be `Feature`.

## Relationship kinds

One table, one meaning per kind. `CALLED_BY` and similar are the same row read backwards and are not stored.

| Kind | From → to | Notes |
| --- | --- | --- |
| `imports` | file → file | |
| `calls` | symbol or file → symbol | `label` says `creates` for constructors |
| `references` | symbol → symbol | Type mentions; `label` `decorated by` for decorators |
| `inherits`, `implements`, `overrides` | symbol → symbol | `implements` when the target is an interface, trait or protocol |
| `renders`, `requests`, `queries`, `relates` | as before | `queries` has `label` `reads`, `writes` or empty when unknown |
| `publishes`, `handles` | symbol → symbol or event name | Queue tasks, events, signals. The name is in `label` |
| `guards` | middleware, dependency or filter → handler | `provenance` has the order ("2 of 3 before the handler"). A guard from a library has no source symbol, only its name in `label`. One in front of more than 60 handlers is a single row without a target symbol: read guards through `guards_of`, never directly |
| `configures` | config file or key → symbol or file | Settings and environment variables to the code that reads them, services in Compose to the folders they build |
| `tests` | test symbol → symbol | `label` is `direct`, `request` or `indirect`. In addition to the `calls` row of the same place: never count both |

Every row has file, line, `confidence` and `provenance` (the method). The version is `version_id`. A reader must be able to open the line and see the evidence.

## Contracts for navigation

`GET /definition?path&line&name&column` (`column` is optional, counted from 1, and tells two uses of a name on one line apart):

```json
{"definition": {}, "certainty": "verified", "provenance": "", "candidates": [{}]}
```

Only what stands on that line is verified: a relationship, the definition itself, or a parameter or local variable of the function around it. A parameter or variable has `id: null`, `kind` `parameter` or `variable`, and its line as `start`. `candidates` is there only when there is more than one; `definition` is null when nothing is known.

`GET /references?path&line&name&column` or `?symbol_id=`, with `file` (part of the path), `kind` (a relationship kind, or `mention`) and `page` (50 files each):

```json
{"symbol": {}, "name": "", "certainty": "", "provenance": "", "candidates": [], "counts": {"calls": 3}, "links": 3, "mentions": 1,
 "files": [{"path": "", "language": "", "test": false, "owner": null, "total": 3, "checked": true,
            "links": [{"line": 1, "kind": "", "label": "", "certainty": "", "confidence": 1.0, "provenance": "", "symbol": {}, "text": ""}],
            "mentions": [{"line": 1, "column": 1, "text": ""}]}],
 "file_count": 2, "page": 1, "pages": 1, "truncated": false, "limits": [""]}
```

`links` are uses; `mentions` only contain the word and must never be shown or counted as uses. `symbol` in a link is the function that contains the use, or null at the top level of a file. Files with uses come first, then near folders before far ones, important files before others, tests last. `checked: false` means that comments and strings could not be left out in that file. For a local variable, the kinds are those of `/data-flow`.

**Owners.** `owner` is `{"owners": ["@team"], "path": ".github/CODEOWNERS", "line": 3}` or null. It is in `/file`, in `file` of `/context`, in the groups of `/references` and in `/impact`, which also has `owners`: the rules for all affected files, each with `files`.

`/search?mode=text` matches have `whole`: true for a whole word.

**Compiler indexes (SCIP).** Import and update accept a second file `scip` with `scip_root`, the folder it was made in. Files named `*.scip` in the archive are used too; their folder is the root. An index holds for that one version: an update without one goes back to our own linking. A row that an index settled has confidence 0.97 and provenance `compiler index (tool version)`. `overview.compiler_index` is there only when there was an index:

```json
{"indexes": [{"tool": "", "version": "", "from": "uploaded", "root": "", "documents": 0, "used": 0, "unknown": 0, "rejected": 0, "failed": 0, "occurrences": 0, "problem": ""}],
 "files": 0, "of": 0, "unclear": 0, "notice": "", "comparison": {"calls": {"agreed": 0, "corrected": 0, "removed": 0, "added": 0}},
 "examples": [{"kind": "", "what": "corrected|removed", "path": "", "line": 1, "name": "", "ours": "path:line", "index": "path:line"}]}
```

`files` of `of` files in the same languages are covered. `problem` says in plain words why an index was not used; it never stops an import. `comparison` counts how often our linker and the index said the same about one name on one line.

## Contracts for deeper analysis

`GET /trace?path&line&name&direction=forward|backward` follows a value between functions:

```json
{"supported": true, "reason": "", "name": "", "limits": [""], "truncated": false,
 "nodes": [{"id": "", "path": "", "line": 1, "name": "", "text": "", "symbol": {}, "role": "origin|assignment|parameter|argument|returned|field|condition|sink", "sink": "database|network|response|file|process|page|", "change": ""}],
 "edges": [{"source": "", "target": "", "how": "assigned|passed|returned|stored|transformed", "certainty": "verified|inferred"}]}
```

`GET /behaviour/{symbol}` says what a function or class does to the world around it:

```json
{"symbol": {}, "effects": [{"kind": "database|network|file|process|state|output|time|random", "text": "", "path": "", "line": 1, "through": [{}], "certainty": ""}],
 "raises": [{"type": "", "path": "", "line": 1, "handled_by": null, "certainty": ""}], "requires": [{"text": "", "line": 1}], "ensures": [{"text": "", "line": 1}],
 "changes": [{"name": "", "line": 1}], "members": [], "implementations": [], "guards": [], "tests": [], "limits": [""]}
```

`GET /impact/{symbol}` and `GET /impact?path=` (file or folder) add `levels`:

```json
{"levels": [{"level": "direct|transitive|possible|uncertain", "items": [{"symbol": {}, "path": "", "why": "", "via": [{"name": "", "path": "", "line": 1, "kind": ""}], "certainty": ""}]}],
 "contracts": [], "configuration": [], "data": [], "modules": []}
```

`GET /compare?from={number}&to={number}` compares two stored versions:

```json
{"from": 1, "to": 2, "files": [{"path": "", "change": "added|removed|changed|renamed", "from_path": ""}],
 "symbols": [{"change": "added|removed|signature|body|moved", "symbol": {}, "before": "", "after": ""}],
 "dependencies": [{"change": "added|removed", "kind": "", "from": "", "to": ""}], "endpoints": [{"change": "", "method": "", "path": "", "text": ""}],
 "affected": [], "tests": [], "risks": [{"level": "", "text": "", "path": "", "line": 1}], "truncated": false}
```

`GET /lifecycle` gives the start of the program: `{"starts": [{"title": "", "steps": [{"text": "", "path": "", "line": 1, "symbol": {}, "certainty": ""}]}]}`.

The done event of `POST /ask` adds `plan`: `{"intent": "", "about": [{}], "steps": [""], "missing": [""]}`.

`GET /status` adds `usable`: true as soon as files can be read, before links are ready; `overview.coverage` lists files that were not analysed, generated or vendored, with the reason: `{"files": 0, "analysed": 0, "groups": [{"kind": "generated|vendored|minified|lock|data|failed|too_large|over_limit|unknown", "files": 0, "lines": 0, "reason": "", "examples": [{"path": "", "reason": ""}]}]}`. `/tree`, `/file` and `/search` (modes `text` and `files`) add `complete`; while it is false they answer from a version that is still being analysed, without symbols, and the answer must not be cached. Every other route answers 404 until the first version is ready.

Forward `/trace` nodes have a `label` where it is known what a value has become: `raw`, `joined into text`, `path normalised`, `path checked` or `compared`.

`/trace` also returns `names` and `direction`, and each node has `certainty`, `confidence` and `source` (`request|form|input|environment|file|database|network`) when it comes from outside.

`GET /reach?path&line` lists values from outside that reach a sink; without a path it starts from the endpoints. Always show `notice`: these are values that reach, not proven faults.

```json
{"supported": true, "reason": "", "notice": "", "starts": 1, "limits": [""], "truncated": false,
 "paths": [{"source": {"kind": "", "path": "", "line": 1, "text": ""}, "sink": {"kind": "", "path": "", "line": 1, "text": ""},
            "steps": [], "safe": false, "cleaned": "", "certainty": "", "confidence": 1.0}]}
```

Fields beyond the shapes above:

- **`/flow`** nodes add `conditions` (`[{text, line, kind: if|case|exception}]`), `repeats`, `waits`, `later` and `state` (`established`: every normal way through the caller passes it; `possible`; `framework`: started by a framework, queue or web request). The answer adds `guards`, `response` (`[{text, line, kind: returned|sent|stopped|error, status, when}]`), `raises` and `limits`.
- **`/behaviour`** effects add `when` and `confidence`; raises add `text`, `when`, `raised_in`, `escapes`, and `handled_by` is null or `{name, path, line, text, symbol, note}`. Classes add `fields`, `composition`, `builds_on`, `overrides`, `created_by`, `lifecycle` (`[{stage, name, line, text}]`).
- **`/impact`** adds `parameters` (`[{name, optional, passed_by, left_out, unclear}]`) and `fields` (`[{name, total, used_by}]`). Each level has `total`; items have `confidence`, `depth`, `test`. Fields are matched by name and are inferred unless written as `self.x` in the class itself.
- **`/reach`** paths have `verdict`: `part of the text`, `kept apart` or `not known`, with `note`. Only the first deserves attention; `not known` must not look like an alarm.

`overview.lifecycle` is `[{title, file, kind, steps: [{text, path, line, stage, certainty, when, ordered, target}]}]`. `stage` is one of settings, logging, application, interface, database, middleware, routes, tasks, start, stop, server, call. `when` is the condition under which a step happens, empty when it always does; `ordered: false` means that the source does not settle its place. Read it through `GET /lifecycle`, which turns `target` into a symbol reference.

**Operations are endpoints too.** `intel/operations.py` turns GraphQL, tRPC and gRPC into endpoints whose method is `QUERY`, `MUTATION`, `SUBSCRIPTION` or `RPC` and whose path is the name of the operation (`feed`, `post.byId`, `/shop.Cart/AddItem`, without a slash in front for the first two). Pages of an interface have a framework that ends in ` page`; they never answer a request. `OpenAPI` marks an address that only a document states.

**Stored data can be decided elsewhere.** A parser that cannot tell whether a class is a table writes `meta["stored"]`; `intel/stored.py` sets or removes `model` for every version anew.

**Supported frameworks.** `backend/evaluation/framework_table.py` is the only place that says what is supported. A row needs a real project whose statements were written before the first run, and a case in the tests; `test_support_is_only_claimed_with_a_project_and_a_test` checks both.

**Web addresses can be uncertain.** An endpoint has `certainty` and `note` (why, for example "the prefix is not known"); in the backend read `Endpoint.doubt`. Wherever an address is shown, an uncertain one is marked in the same way as an inferred relationship, with the note on demand.

## The map

One canvas from the whole system down to a function. `GET /map?open=<key>,<key>&root=<key>&edges=all`:

```json
{"root": "", "crumbs": [{"key": "", "label": ""}], "truncated": false, "hidden": {"nodes": 0, "edges": 0},
 "nodes": [{"key": "", "parent": "", "kind": "package|folder|group|file|symbol|outside", "label": "", "open": false, "children": 0, "files": 0, "lines": 0, "layer": "", "role": "",
            "path": "", "line": 1, "symbol_id": null, "tested": "direct|indirect|none found|", "cycle": false, "used_by": 0, "uses": 0, "reason": ""}],
 "edges": [{"source": "", "target": "", "kinds": {"imports": 1}, "weight": 1, "verified": 1, "certainty": "verified|inferred", "cycle": false, "implied": false,
            "evidence": [{"path": "", "line": 1, "text": "", "kind": ""}]}]}
```

- Keys are stable: a folder or file key is its path, a package `package:<path>`, a group `group:<parent>:<name of its most connected file>`, a symbol `symbol:<path>#<qualified name>`, an outside service `outside:<name>`. So a list of changed or affected files can be drawn onto the map by path.
- Edges are the stored relationships added up between visible nodes; `certainty` is `verified` when at least one of them is, because one proven link proves that the parts are connected; `verified` of `weight` says how many are. `implied` edges are already explained by a path of others and are left out unless `edges=all`; `hidden` says how many.
- Groups split folders with very many children by how closely their files are connected. They are inferred, and `reason` says so; `holds` lists the paths of up to 500 folders and files inside.

`GET /connection?from=<key>&to=<key>` answers how A reaches B: `{"found": true, "paths": [{"steps": [{"from": {}, "to": {}, "kind": "", "path": "", "line": 1, "certainty": ""}], "certainty": ""}], "searched": "", "truncated": false}`.

### Flows, pasted diffs and fields

`GET /catalogue?kind&limit&offset` lists the main behaviours, best first. `GET /catalogue?symbol_id=` lists every flow of the catalogue that passes through a symbol, and adds `symbol` and, for each flow, `at` (the numbers of its steps):

```json
{"total": 0, "offset": 0, "kinds": {"endpoint": 0}, "left_out": {"contained": 0, "same work": 0, "without steps": 0, "functions": 0, "starts": 0}, "limits": [""],
 "flows": [{"id": "s12", "rank": 1, "name": "Place an order: POST /api/orders", "kind": "start|action|endpoint|event|command|function", "symbol": {}, "path": "", "line": 1, "addresses": [{"method": "", "path": ""}],
            "certainty": "", "note": "", "beside": false, "length": 5, "more": 0,
            "steps": [{"step": 2, "from": 1, "id": 1, "name": "", "kind": "", "path": "", "line": 1, "at": "", "at_line": 1, "does": "start|call|passed|data|request|event", "how": "", "label": "", "certainty": "", "continues": "s34"}],
            "touches": {"data": [{"name": "", "id": 1, "access": "reads|writes|reads and writes|", "certainty": "", "step": 3}], "requests": [], "events": [], "services": [{"name": "", "certainty": "inferred"}]}}]}
```

Steps are a tree in the order of the source: `from` is the number of the step before, `path` and `line` are the definition, `at` and `at_line` the place that leads there. `more` counts calls that are not listed. `continues` is the id of the flow that goes on behind a request or a queue; it can be on another page. `beside` marks examples and build scripts. `kind` `function` is a judgement about public functions, used where few places start the code from outside. Ids belong to one version. Read it through `flows.catalogue`, never by building it again.

`POST /impact/diff` with `{"diff": "<unified diff, at most 600,000 characters>"}` reads a change against the current version. Nothing is stored:

```json
{"supported": true, "reason": "", "version": 1, "truncated": false, "limits": [""],
 "files": [{"path": "", "change": "changed|added|removed|renamed", "to_path": "", "known": true, "reason": "", "moved": 0}],
 "symbols": [{"symbol": {}, "change": "body|signature|removed", "lines": [1], "before": "", "after": ""}], "outside": [{"path": "", "line": 1, "text": "", "kind": "import|code"}],
 "flows": [], "flows_total": 0, "endpoints": [{"address_changes": false, "why": "", "depth": 0}], "tests": [{"path": "", "how": "changed|direct|request|indirect", "why": "", "names": [""]}],
 "calls": [{"path": "", "line": 1, "text": "", "code": "", "symbol": {}, "caller": {}, "test": false, "kind": "does not fit|removed|removed field|import", "certainty": ""}],
 "levels": [], "unknown": [{"path": "", "line": 0, "text": ""}], "risk": {"level": "low|medium|high|not known", "score": 0.0, "reasons": [""]}}
```

`flows` are those of the catalogue without `steps`, with `at`. Line numbers are those of the stored version. `unknown` lists what could not be judged; `not known` must never look like `low`. `line` 0 means the whole file.

A contract of `GET /impact/{symbol}` has `fields` when the changed code handles the address itself (the first five):

```json
{"answer": {"complete": true, "fields": [{"name": "", "path": "", "line": 1, "when": "success|error|both", "source": "literal|type|framework", "certainty": "", "read_by": [{"path": "", "line": 1, "code": "", "symbol": {}, "test": false, "declared": false, "certainty": ""}]}],
            "unmatched": [{"name": "", "text": "", "path": "", "line": 1, "code": "", "declared": false, "certainty": ""}]},
 "request": {"complete": true, "fields": [{"name": "", "where": "body|query", "required": true, "path": "", "line": 1, "sent_by": [{"path": "", "line": 1, "symbol": {}, "test": false, "certainty": ""}]}],
             "unmatched": [{"kind": "sent, not read|read, not sent", "name": "", "where": "", "text": "", "path": "", "line": 1, "certainty": ""}]}, "requests": 0, "limits": [""]}
```

`declared` is a field of a type that the caller gives to the answer, not a place that reads it. `complete` false means that there can be more fields, so an empty `unmatched` says nothing. An empty `read_by` does not show that a field is unused. A field of the framework has no path. `/compare` adds risks of the kinds `removed answer field` (with `places`) and `missing request field`.

## History, tours and automatic updates

**History.** Git is never run by the server. Import and update accept a third file `history`: the text of exactly this command, made on the computer of the person,
`git -c core.fsmonitor=false log --no-ext-diff --no-textconv --no-merges -M --numstat --date=unix --format=%x01%H%x1f%at%x1f%aN%x1f%aE -n 20000`. It is untrusted text with limits. Without a new one, a version keeps the history of the version before. E-mail addresses are stored only as a keyed hash; names never go to a model.

`GET /history?path=` (all, or a file or folder; 404 only for a stranger):

```json
{"available": true, "commits": 0, "people": 0, "from": "", "to": "", "limits": [""],
 "files": [{"path": "", "commits": 0, "recent": 0, "changed": 0, "last": "", "people": [{"name": "", "share": 0.6, "commits": 3, "last": ""}], "heat": 0.0, "single": false, "why": ""}],
 "folders": [{"path": "", "commits": 0, "people": [{"name": "", "share": 0.6}], "heat": 0.0, "single": false}], "together": [{"a": "", "b": "", "times": 5, "share": 0.8, "linked": false}]}
```

`share` is the part of all changed lines in the recorded history, not authorship of the lines that exist today, and the interface says so. `heat` (0 to 1) grows with recent changes and size and decays with age; `why` explains it in words. `single`: one person made more than 80% of the changes. `together`: files that often change in the same commit; `linked` says whether the code shows a relationship. Files that are no longer in the version are left out.

- `commits`, `people`, `from` and `to` at the top always describe the whole recorded history, also with `path`. `people` in a file or folder holds the five largest shares. A folder is as hot as its five hottest files on average.
- Recent is counted back from the newest commit and never from today. Only the first 500 files of a commit count; commits with more than 200 files do not count for `together`, which lists at most 200 pairs.
- People are told apart by address, so one person with two addresses is two people; `limits` says so. Without a history, `available` is false and the lists are empty.
- The answers are worked out during the import and stored beside the version. Raise `LAYOUT` in `services/history.py` when they change.

`GET /tours` lists tours, `GET /tours/{id}` gives one. Generated tours have the ids `start` and `flow-<id of the flow>`, saved ones a number. `POST /tours`, `PATCH` and `DELETE /tours/{number}` are for tours that a person writes.

```json
{"tours": [{"id": "start", "title": "", "text": "", "own": false, "stops": 7, "minutes": 5}]}
{"id": "start", "title": "", "text": "", "own": false, "stops": [{"title": "", "text": "", "why": "", "path": "", "line": 1, "end": 1, "key": "", "symbol": {}, "certainty": "", "question": ""}]}
```

`key` is the key of the box on the map. Every stop names something that exists in this version; a saved stop whose place has gone is kept with `path` empty and `why` says so. Texts come from documentation or static analysis and never claim an intention that the source does not state.

A stop whose place has gone also has `was`, its old path. Send it back in `PATCH` with an empty `path` to keep the stop. A body for `POST` and `PATCH` is `{"title", "text", "stops": [{"title", "text", "question", "path", "line", "end", "was"}]}`; an unknown path or line gives 422, a 51st tour 409. In a later version a stop follows its function, or the text of its line, and is `inferred` when the code there has changed.

**Automatic updates.** `python -m repoclew watch <folder> --account EMAIL [--repository NAME] [--once]` runs on the computer of the person, next to the database, like `mcp`. It imports the folder, then watches it and makes a new version when files have been quiet for a moment. It sends `history` when the folder itself is a Git repository. Without a running worker, the import runs in that process, with and without `--once`. Contents that did not change make no version.

**New names.** `POST /rename` with `{"symbol_id": 1, "name": "", "everything": false}` previews a rename. Nothing is changed or stored. Only proven places go into `patch`; `everything` adds the inferred ones. `together` are methods that override each other and must keep one name, `left` are places with the same word that nothing connects to it, `conflicts` are files where the new name is taken:

```json
{"supported": true, "reason": "", "symbol": {}, "from": "", "to": "", "together": [{}], "files": [{"path": "", "test": false, "language": "", "edits": [{"line": 1, "before": "", "after": "", "certainty": "", "why": "", "in_patch": true}]}],
 "left": [{"path": "", "line": 1, "why": "", "text": ""}], "left_total": 0, "conflicts": [{"path": "", "line": 1, "text": ""}], "counts": {"verified": 0, "inferred": 0, "files": 0}, "patch": "", "limits": [""]}
```

## Several repositories in one workspace

A project is the workspace. Repositories stay separate: each has its own versions and index, and nothing is copied. What connects them is worked out from their finished indexes and stored beside the project under a key made of the current version ids, so a new version of one makes only its own part again. All routes go through `owned_project`. `level` of a connection is `verified` (both ends are proven and only one partner fits), `strong` (one end is worked out, or the address has unknown parts), or `possible` (something fits, but others could too). A name that merely looks alike is never a connection. What found no partner is listed in `unmatched`, not guessed.

`GET /projects/{id}/connections`:

```json
{"repositories": [{"id": "", "name": "", "ready": true, "files": 0, "lines": 0, "languages": [""], "role": "interface|service|library|infrastructure|other", "summary": "", "endpoints": 0, "requests": 0, "version": 1}],
 "links": [{"id": "", "from": "", "to": "", "kind": "api|package|event|data|type|config|service", "title": "GET /api/orders/{id}", "level": "verified|strong|possible", "why": "",
            "source": {"path": "", "line": 1, "text": "", "symbol": {}}, "target": {"path": "", "line": 1, "text": "", "symbol": {}}}],
 "counts": {"api": 0}, "unmatched": [{"repository": "", "kind": "", "text": "", "path": "", "line": 1, "why": ""}], "limits": [""], "truncated": false}
```

`from` and `to` are repository ids; `from` relies on `to`.

`GET /projects/{id}/search?q&kind&repository&limit` searches all of them. `kind` is empty or one of `symbol|file|endpoint|data|event|setting|package|text`:

```json
{"q": "", "searched": 2, "waiting": [""], "groups": [{"kind": "symbol", "total": 0, "items": [{"repository": {"id": "", "name": ""}, "title": "", "note": "", "path": "", "line": 1, "text": "", "symbol": {}, "used_by": 0, "across": 0}]}], "limits": [""]}
```

`across` is the number of connections to other repositories. `GET /projects/{id}/impact?repository&symbol_id` (or `&path`) gives what a change reaches in the others:

```json
{"subject": {"repository": {}, "symbol": {}, "path": ""}, "inside": {"direct": 0, "transitive": 0, "endpoints": 0}, "repositories": [{"repository": {}, "level": "", "total": 0,
  "items": [{"path": "", "line": 1, "text": "", "symbol": {}, "why": "", "level": "", "through": [{"repository": "", "name": "", "path": "", "line": 1, "how": ""}]}]}], "unknown": [""], "limits": [""]}
```

How it is built and what the shapes do not show:

- **Summaries.** `services/offers.py` makes one summary for each version during the import (`offers-1.json.z` beside the version); older versions get theirs in the background on the first request, and `limits` says so meanwhile. `services/connections.py` compares summaries only. The result is stored under `{project id}/connections/`. Raise `LAYOUT` in `offers.py` or `workspace.py` when either changes.
- **Levels of an address.** Without a named server, `verified` needs a relative address with at least two words and one repository that answers. A single word, a base address that is not known, or a part known only while running gives `strong`. Several answers, or a general address (`/health`, `/login`), give `possible`. A host in Compose or Kubernetes settles which one is meant. A port on `localhost` settles it only together with an address that fits, and never makes a `config` link alone.
- **Direction.** In an `event`, `from` handles what `to` sends. Links of the kinds `event`, `data` and `type` are followed both ways by `/impact`. An event is never `verified`: the source does not show that both use the same server.
- **Packages.** One link stands for the manifest and one for each imported name in each file ("formatPrice from @acme/shared"); "… as a whole" when the import names nothing.
- **Search** leaves out kinds without a result. **Impact** needs `repository` and one of `symbol_id` or `path` (else 422). `repository` in a step of `through` is an id.
- `unmatched` leaves out requests to servers on the internet; `limits` counts them. Tests, examples and documentation take no part.

## Teaching

**Five levels**, one meaning everywhere: `beginner` (never programmed), `learner` (is learning to program), `intermediate` (programs, but not here), `advanced` (experienced engineer), `deep` (expert who is about to change or judge it). Each level answers other questions; none is a longer version of the one before. Everything rests on facts that can be opened; where the source does not say why, `unknown` says so.

`GET /repositories/{id}/story?symbol_id&level` (or `&path`, a file or folder; without both, the whole repository) explains one thing in a fixed order:

```json
{"level": "", "subject": {"title": "", "kind": "function|type|file|folder|repository", "path": "", "start": 1, "end": 1, "symbol": {}}, "short": "",
 "sections": [{"key": "what|why|how|where|whatif", "title": "", "points": [{"text": "", "path": "", "line": 1, "certainty": "verified|inferred", "source": "code|documentation|tests|configuration|knowledge"}]}],
 "steps": [{"title": "", "text": "", "stage": "trigger|check|handler|work|data|outside|answer|error", "path": "", "line": 1, "symbol": {}, "certainty": ""}],
 "terms": [{"term": "", "text": ""}], "questions": [{"text": "", "kind": "ask|callers|flow|values|change|story", "symbol_id": null, "path": ""}], "next": [{"title": "", "why": "", "path": "", "symbol": {}}], "unknown": [""]}
```

`source` `knowledge` marks general knowledge about a technology that is not read from this repository.

`GET /repositories/{id}/technologies?level`: what the project is built with, only what its files prove:

```json
{"technologies": [{"id": "fastapi", "name": "FastAPI", "kind": "language|framework|library|database|service|tool|platform", "what": "", "analogy": "", "why": "", "role": "", "without": "", "files": 3, "main": true,
  "where": [{"path": "", "line": 1, "text": ""}], "works_with": [{"id": "", "how": ""}], "concepts": [{"term": "", "text": ""}], "certainty": ""}], "unknown": [""]}
```

`GET /repositories/{id}/architecture-lesson?level`: a lesson beside the map, in chapters that are left out when there is nothing to show:

```json
{"title": "", "about": "", "chapters": [{"key": "purpose|parts|jobs|talk|request|data|important|dependencies|failure|change", "title": "", "question": "", "minutes": 1,
  "points": [{"text": "", "path": "", "line": 1, "certainty": ""}], "focus": ["map key"], "open": ["map key"],
  "components": [{"key": "map key", "name": "", "job": "", "why": "", "path": "", "line": 1}], "journey": [{"from": "map key", "to": "map key", "carries": "", "why": "", "path": "", "line": 1, "certainty": ""}],
  "check": {"question": "", "options": [""], "answer": 0, "because": "", "path": "", "line": 1}}]}
```

`GET /repositories/{id}/learning` and what a person did there. `PUT /repositories/{id}/learning/steps/{key}` with `{"done": true}`; `POST /repositories/{id}/learning/bookmarks` with `{"title", "path", "line", "end"}`, `DELETE …/bookmarks/{id}`; `PUT …/learning/place` with `{"title", "kind", "target"}` remembers where a person was (the last 12):

```json
{"paths": [{"key": "start", "title": "", "for": "", "steps": [{"key": "", "title": "", "why": "", "kind": "story|technologies|architecture|lesson|tour|flow|change", "target": {}, "minutes": 3, "done": false}]}],
 "bookmarks": [{"id": "", "title": "", "path": "", "line": 1, "end": 1}], "recent": [{"title": "", "kind": "", "target": {}, "at": ""}], "resume": null}
```

- **Technologies.** Knowledge is in `intel/technologies.py` and is never read from a repository. A new entry needs all its texts. `unknown` names libraries without an entry. Files in examples and documentation are not read; what only tests import says so in `role`.
- **Lesson.** `check` is null when no question has an answer that is certain. `focus` holds at most five keys; all keys of a chapter can be seen when `open` is open. Texts are plain, without markup.
- **Learning.** `target` by kind: story `{}` (the repository), `{path}` or `{symbol_id, path}`; technologies `{}` or `{id}`; architecture `{chapter}`; lesson `{key}`; tour `{id}`; flow `{symbol_id, path, id}`; change `{symbol_id, path}`. The key of a step is made from its subject, so it stays done in a later version. Steps of the kind `lesson` share their state with `/lessons`. Bookmarks are notes: the title is the first line of the note, and removing one removes the note. `kind` of a place can also be `file` or `map`; places whose subject is gone are left out. `resume` is the newest place or null.
- Facts of the three are worked out at the first request and stored beside the version (`technologies.remembered`). Raise `LAYOUT` in the service when they change.

## People, reasons, rules and other views

**Sharing.** `GET /projects` lists own and shared projects; each has `role` and `owner` (the name, empty when it is one's own). `GET /projects/{id}/members`: `{"role", "members": [{"id", "name", "you", "role", "email"?}], "invitations": []}`; addresses and invitations only for the owner. `POST …/invitations` with `{"role", "label"}` returns `link` once; only its hash is stored. `POST /invitations/look` and `/invitations/accept` take `{"code"}` in the body, never in the address. `PATCH` and `DELETE …/members/{user_id}`; everybody can remove themselves. Notes and tours have `shared`, `mine` and `author`; only an editor can share, and only the author can change them. Conversations, progress and places stay private. In somebody else's project a person's own AI provider is never used.

**Reasons.** `PUT /repositories/{id}/reasons` with `{"symbol_id"}` or `{"path"}` and `text`; without both, the whole repository. `/story` has `reason` (or null), and its section `why` begins with a point whose `source` is `person`, with `author`, `at` and `changed` (the code changed since). It must always be shown as written by that person, never as a fact from the source.

**Rules.** `GET`, `PUT /repositories/{id}/rules` and `POST …/rules/try`: `{"rules": [{"kind": "never|only|no-circles", "from": "web/pages", "to": ["server/db"], "why": "", "tests": false, "state": "kept|broken|maybe broken|no files", "files", "total", "verified", "places": [{"path", "line", "text", "to", "kind", "certainty"}]}]}`.

**Sign-in, events, infrastructure.** `GET /repositories/{id}/access`: `{"routes": [{"method", "path", "at", "symbol", "state": "checked|inside|none found", "checks"}], "checks", "ways", "counts", "limits"}`. `none found` must never be called open or public. `/architecture?view=events|infrastructure` has the shape of the other views.

**Side by side.** `GET /repositories/{id}/side-by-side?a&b` (map keys of folders, packages, groups or files): `a` and `b` with their facts, `a_to_b` and `b_to_a` with evidence, `shared`. `GET /repositories/{id}/technologies/places` lists the files of each technology.

**Pull requests.** `GET /repositories/{id}/pulls` and `POST …/impact/pull` with `{"pull": "12 | owner/name#12 | address"}`: the answer of `/impact/diff` with `pull`. `same_base` false means that the stored version is another commit. Nothing is stored or written to GitHub.

**A lesson about a project.** `GET /projects/{id}/lesson?level`: the shape of `/architecture-lesson`; keys are repository ids, and points, components, journeys and checks have `repository`.

**Requests through helpers.** `intel/requesters.py` follows functions that hand an address on to a real request. `linked.sent` holds the requests of files in which that happens; read it instead of `ParsedFile.http_calls`.

**E-mail.** `services/mail.py`, only with `REPOCLEW_SMTP_HOST` and `REPOCLEW_SMTP_FROM`. Links are built from `REPOCLEW_PUBLIC_URL`, work once and stand behind a `#`. `POST /auth/forgot` answers the same for every address.
