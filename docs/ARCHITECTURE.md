# Architecture

One application with clear internal borders, run as two kinds of process. Every part and every flow is drawn in [DIAGRAMS.md](DIAGRAMS.md).

```mermaid
flowchart LR
  B[Browser: Next.js export, Monaco] -->|HTTPS, cookie| A[API: FastAPI]
  A --> D[(SQLite or PostgreSQL)]
  A --> S[(Local folder or S3)]
  W[Worker] --> D
  W --> S
  W -. import .-> G[GitHub]
  A -. only with consent .-> M[Model provider]
```

- **Interface.** Static files, served by the API from the same origin. There is no Node server in production.
- **API.** Accounts, projects, reading, explaining, asking. Stateless: any number can run against one database.
- **Worker.** Takes jobs from the database, reads the archive, parses, links and stores. `serve` runs it beside the API for one machine; `worker` runs it alone.
- **Engine** (`codescope.intel`). Pure Python over bytes, with no knowledge of the web or the database. A desktop version can use it as it is.

## From archive to understanding

1. **Read.** The archive is streamed and checked for size, ratio, entry count, path escapes and links. Dependencies, build output, binaries and likely secrets are left out, and the counts are shown to the owner.
2. **Parse.** Tree-sitter turns each file into symbols, imports, calls, assignments, routes, requests and models. Unchanged files reuse the earlier result.
3. **Link.** Imports are resolved to files, calls to symbols, routes to handlers, browser requests to routes, queries to models. Each edge gets a confidence and the reason for it.
4. **Summarise.** Modules, layers, entry points, external services, important files.
5. **Store.** Everything is written under a new version, which becomes current in one step.

Explanations, flows, impact, architecture views, lessons and documents all read this one graph. A model provider, if enabled, receives selected evidence from the graph and returns text whose citations are then checked against it.

## Growing

| Need | Path |
| --- | --- |
| More imports at once | Start more workers |
| More readers | Start more API processes on PostgreSQL |
| Storage | `REPOWEAVE_STORAGE=s3` |
| Types from a compiler | Import a SCIP index with the archive (`scip.py`, `scip_merge.py`). Another analyser can add edges with their own provenance in the link step; everything downstream already handles confidence |
| A desktop version | Wrap the static interface and the engine; both are free of server assumptions |
| Very large repositories | The limits are settings; measured behaviour is in `BENCHMARKS.md` |

# Inside the parts

## Engine

**Detection** (`languages.py`) uses the file name, extension, first line and, for ambiguous headers, contents. The same registry states what each language supports.

**Parsing** (`parsing.py`, `imports.py`, `frameworks.py`) walks the syntax tree once and returns a `ParsedFile`: symbols with ranges, signatures, documentation and parameters; imports in a common form; calls with receiver and caller; assignments that reveal types; routes, HTTP requests, models, external services. It is plain data and can be stored as JSON, which is what makes unchanged files free on the next import. A file with syntax errors still yields what could be read and is marked.

**Linking** (`linking.py`) sees all files. In order:

1. Imports to files, using each language's rules (relative paths, packages, `tsconfig` paths, Go modules, namespaces, barrels).
2. Inheritance.
3. Calls. The receiver is resolved through imports, the enclosing class and its bases, and types seen in annotations and constructors. If only the name is left, a unique match is linked with low confidence and a common name is not linked at all.
4. Routes to handlers, with router prefixes; browser requests to routes by method and path.
5. Entry points and an importance score from the number and kind of incoming edges.

**Confidence.** A direct definition or an explicit import is 0.95 or more. A match that relies on convention is lower. That is also the line between "verified" and "inferred" in the interface. "Verified" means established from the source; what happens at run time can still differ.

**Explanations** (`explain.py`, `concepts.py`) work from the syntax tree of the selection. The node types of all languages map to common ideas (loop, condition, call, assignment, function), so one explainer serves them all, with language details where they matter. Level changes vocabulary and content.

**Control and data flow** (`flow.py`) builds a graph for one function on request. It is not stored: parsing one file takes milliseconds.

## Indexing job

`services/indexer.py` runs five steps, and each leaves its result in the database or the storage:

1. **Read.** The archive is checked and streamed. Contents go to packs, one row per file to the database. The version is then `readable`: `/tree`, `/file` and text search answer from it. `classify.py` decides which files are generated, vendored or only data.
2. **Parse.** Separate processes parse one file each. Results are saved every 2,000 files or 20 seconds. The number of processes depends on processors, on the amount of source and on free memory.
3. **Link.** Needs the definitions of all files at once, so this step decides how much memory an import takes. `parsed.py` keeps them small. After an update, linking starts from the saved result of the version before.
4. **Store.** `rows.py` copies the rows of unchanged files inside the database and writes the rest, in short transactions, under a version that nobody reads yet.
5. **Publish.** One transaction finishes the job and makes the version current.

A job that is started again continues after the last finished step. Failure leaves the previous version in place, and cancelling removes what was written. `tests/test_scaling.py` checks that an update, and a job that was interrupted in any step, give exactly the same index as a fresh import.

The worker has two lanes. The first takes any job; the second takes archives of up to 10 MB while the first is occupied.

## Repository graph

`services/graph.py` is the only reader of index rows. Everything else asks it for context, callers, flow, impact, search and views, and receives symbol references in one shape. It is created per request with an already authorised version.

- **Flow** walks outgoing calls, requests and queries from a start, and stops at cycles and limits, saying so.
- **Impact** walks incoming edges. Confidence is multiplied along the path, so a distant effect through two guesses looks as uncertain as it is.

## Explaining over HTTP

`POST /explain` always computes the static explanation and context. If a provider is allowed, it looks in the cache, then checks the allowance, calls the provider, validates the result and merges it over the static one. Any failure returns the static explanation with a notice.

## Interface

The selection (file, lines, symbol) is one piece of shared state; every panel reads it. Server data goes through one query cache keyed by repository version, so an update refreshes everything and nothing else does. Monaco is served locally and read-only.

## Changing things

| Change | Where |
| --- | --- |
| Add a language | Registry entry, node types in `parsing.py`, import rules, a fixture folder, a row in `tests/test_languages.py` |
| Add a framework | A detector in `frameworks.py` that produces endpoints or models, and a test |
| Add a provider | One entry in `ai/vendors.py`, or a class for another protocol: [PROVIDERS.md](PROVIDERS.md) |
| Change parser output | Raise `ENGINE_VERSION`: old results are then parsed again |
| Change the schema | Edit `models.py`, then `uv run alembic revision --autogenerate -m "..."`, read the result, and run `scripts/make_docs.py` |
