# Diagrams

Drawn from the source, engine 2026.12.22. The words that belong to them are in [ARCHITECTURE.md](ARCHITECTURE.md) and [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md).

Rounded: start or end. Diamond: a decision. Cylinder: stored data. Double sides: has a diagram or a process of its own. Offset copies: several at once. Grey without a border: outside RepoWeave. Red: refused, failed or not found. Dashed: only when it is switched on. Yellow: what the diagram is about. Brackets: a border between processes, machines or parts.

- [The whole system](#the-whole-system)
- [Layers and modules](#layers-and-modules)
- [Inside the worker](#inside-the-worker)
- [States of a job](#states-of-a-job)
- [Importing a repository](#importing-a-repository)
- [Order of linking](#order-of-linking)
- [How a call finds its target](#how-a-call-finds-its-target)
- [What reads the graph](#what-reads-the-graph)
- [Checks before an answer](#checks-before-an-answer)
- [From a question to an answer](#from-a-question-to-an-answer)
- [Explaining a selection](#explaining-a-selection)
- [Which provider answers](#which-provider-answers)
- [What a change can reach](#what-a-change-can-reach)
- [Data model](#data-model)
- [A person's way through the interface](#a-persons-way-through-the-interface)
- [Where it runs](#where-it-runs)

## The whole system

**Two kinds of process share one engine, one database and one store.** The API answers people. The worker imports repositories. They never talk to each other directly: a job is a row in the database, and results are rows and packs. GitHub is asked by both, the API for the description of a repository and the worker for its archive. Both processes call the same engine, which knows nothing about the web or the database.

![Browser, API process, worker, engine, database, object storage and the optional GitHub, model provider and MCP connections](diagrams/system.svg)

Drawn from [main.py](../backend/codescope/main.py), [guard.py](../backend/codescope/guard.py), [worker.py](../backend/codescope/worker.py), [mcp.py](../backend/codescope/mcp.py), [services/isolated.py](../backend/codescope/services/isolated.py), [storage.py](../backend/codescope/storage.py), [db.py](../backend/codescope/db.py).

## Layers and modules

**Each layer may use the ones below it.** A layer can use everything beneath it, not only its neighbour. The red arrow marks the two places that reach upwards today: services/documents.py uses the wording and routing of ai, and services/indexer.py builds the word index there.

![Five layers: interface, api, ai, services and intel, with their modules, and the shared modules beside them](diagrams/layers.svg)

Drawn from [AGENTS.md](../AGENTS.md), [services/documents.py](../backend/codescope/services/documents.py), [services/indexer.py](../backend/codescope/services/indexer.py), [intel/__init__.py](../backend/codescope/intel/__init__.py).

## Inside the worker

**Every process that touches imported code can be killed without losing the job.** The supervisor only claims, watches and ends. If a file is too slow, its parsing process dies and that one file is marked. If the job process dies, the job goes back to the queue and continues after its last finished step.

![The queue feeds two lanes of the worker, each with a job process and parsing processes](diagrams/worker.svg)

Drawn from [worker.py](../backend/codescope/worker.py), [services/isolated.py](../backend/codescope/services/isolated.py), [housekeeping.py](../backend/codescope/housekeeping.py).

## States of a job

**A version becomes current in one step or not at all.** A lease protects each attempt: every write first checks that the job still belongs to this worker, so two workers can never mix their rows.

![A job goes from queued to running to done or failed; a version from queued over indexing and readable to ready](diagrams/states.svg)

Drawn from [worker.py](../backend/codescope/worker.py), [models.py](../backend/codescope/models.py), [services/indexer.py](../backend/codescope/services/indexer.py), [api/repositories.py](../backend/codescope/api/repositories.py).

## Importing a repository

**Each step leaves its result behind, so an interrupted import continues.** Below the five steps stands what each one leaves, and what people can already do with the version at that moment. An update runs the same way, while the version before stays in use: unchanged files keep their packs, results and rows, and only files whose facts have changed are linked again. A new engine version parses everything once more.

![Flowchart of the import: read, parse, link, store, publish, with what each step leaves in the database and the storage](diagrams/import.svg)

Drawn from [services/indexer.py](../backend/codescope/services/indexer.py), [services/archive.py](../backend/codescope/services/archive.py), [services/classify.py](../backend/codescope/services/classify.py), [services/rows.py](../backend/codescope/services/rows.py), [ai/wordindex.py](../backend/codescope/ai/wordindex.py).

## Order of linking

**Links are made in a fixed order, because each step needs the one before.** The names in the code font are the kinds of relationship that a step writes. A call can only be resolved once imports and base classes are known; a request from the browser can only find its route once the prefixes of all routers are.

![Twelve linking steps from imports to differences, and the parts of a relationship row](diagrams/linking.svg)

Drawn from [intel/linking.py](../backend/codescope/intel/linking.py), [intel/connecting.py](../backend/codescope/intel/connecting.py), [intel/configuring.py](../backend/codescope/intel/configuring.py), [intel/scip_merge.py](../backend/codescope/intel/scip_merge.py), [intel/linkstate.py](../backend/codescope/intel/linkstate.py).

## How a call finds its target

**A call gets the confidence of the weakest step that led to its target.** The numbers are the confidence stored with the link. This is the main path; single languages have rules of their own, such as extension methods in C#, crates in Rust or functions that Composer loads in PHP.

![Decision tree for resolving one call, with the confidence of each result between 0.6 and 1.0](diagrams/call.svg)

Drawn from [intel/linking.py](../backend/codescope/intel/linking.py), [intel/common_names.py](../backend/codescope/intel/common_names.py), [services/unresolved.py](../backend/codescope/services/unresolved.py).

## What reads the graph

**All features read one graph, so they start from the same facts.** Explanations, flows, impact, the map, lessons and answers get their facts from the same rows. Everything else that needs source text parsed goes to a process that can be stopped. Notes are the exception: they are stored beside the graph and only point into it.

![RepoGraph reads the index and the packs, and six groups of features read through it](diagrams/readers.svg)

Drawn from [services/graph.py](../backend/codescope/services/graph.py), [services/reader.py](../backend/codescope/services/reader.py), [services/analysis_jobs.py](../backend/codescope/services/analysis_jobs.py), [api/comprehension.py](../backend/codescope/api/comprehension.py), [api/analysis.py](../backend/codescope/api/analysis.py).

## Checks before an answer

**Another person's repository looks exactly like one that does not exist.** Limits are counted twice: requests in a time window in the database, so that all processes share them, and requests at the same moment in memory, for each process. A test walks through every address of the API as a stranger and signed out.

![A request passes the guard and the access checks before the graph is read; each refusal has its status code](diagrams/request.svg)

Drawn from [guard.py](../backend/codescope/guard.py), [security.py](../backend/codescope/security.py), [api/comprehension.py](../backend/codescope/api/comprehension.py), [main.py](../backend/codescope/main.py).

## From a question to an answer

**The answer exists before any model is asked.** A model never supplies facts. It receives the finished answer and the source behind it and may word them better. If it fails, or was never allowed, the first answer is shown as it is.

![Flowchart from a question over the graph to a checked answer, with an optional second lane through a model](diagrams/ask.svg)

Drawn from [ai/pipeline.py](../backend/codescope/ai/pipeline.py), [ai/question.py](../backend/codescope/ai/question.py), [ai/resolve.py](../backend/codescope/ai/resolve.py), [ai/retrieval.py](../backend/codescope/ai/retrieval.py), [ai/absence.py](../backend/codescope/ai/absence.py), [ai/compose.py](../backend/codescope/ai/compose.py), [ai/assistant.py](../backend/codescope/ai/assistant.py).

## Explaining a selection

**The static explanation is always computed first.** Parsing the selection takes place in a process that can be killed. The model's text only replaces fields that pass validation; line numbers outside the selection and references to code that was not provided are dropped.

![Flowchart from a selection to a static explanation or one that a model worded](diagrams/explain.svg)

Drawn from [ai/comprehension.py](../backend/codescope/ai/comprehension.py), [services/analysis_jobs.py](../backend/codescope/services/analysis_jobs.py), [intel/explain.py](../backend/codescope/intel/explain.py), [intel/concepts.py](../backend/codescope/intel/concepts.py), [ai/prompts.py](../backend/codescope/ai/prompts.py).

## Which provider answers

**Code goes only where its owner agreed.** A second try happens once, when a provider cannot be reached or asks to wait up to five seconds. “Free to use” means: no daily limit reached and no pause after too many requests. A provider that has begun to answer is never continued by another one.

![Decision tree for choosing a model provider, ending in an answer or in the static one](diagrams/provider.svg)

Drawn from [ai/routing.py](../backend/codescope/ai/routing.py), [ai/providers.py](../backend/codescope/ai/providers.py), [ai/vendors.py](../backend/codescope/ai/vendors.py), [api/providers.py](../backend/codescope/api/providers.py).

## What a change can reach

**A distant effect through two guesses looks as uncertain as it is.** The walk goes against the direction of the links. A guard or a setting is followed forwards, because it influences what comes after it. A file or a folder is followed for five steps.

![Flowchart from a change over the incoming links to four levels of effect and a risk](diagrams/impact.svg)

Drawn from [services/impact.py](../backend/codescope/services/impact.py), [services/contracts.py](../backend/codescope/services/contracts.py), [services/pending.py](../backend/codescope/services/pending.py), [services/signature.py](../backend/codescope/services/signature.py), [services/owners.py](../backend/codescope/services/owners.py).

## Data model

**22 tables, and one of them is the graph.** The upper row is the chain of ownership: deleting a user, project or repository deletes everything to its right. The most important columns are shown; the complete list is in DATABASE_DESIGN.md. Links to a version or a person that repeat elsewhere are named in the tables and not drawn. Rows of the audit log stay, without the person.

![Entity diagram: users, projects, repositories, versions, files and symbols, with the tables that belong to them](diagrams/data.svg)

Drawn from [models.py](../backend/codescope/models.py), [docs/DATABASE_DESIGN.md](../docs/DATABASE_DESIGN.md).

## A person's way through the interface

**Reading can start before the analysis is finished.** Every page keeps its place in the address, so a link opens the same file, line and view. The selection in the workspace is one shared state: explanation, context, flow and questions always speak about the same lines.

![From the landing page over sign-in, projects and import to the overview and the pages of a repository](diagrams/journey.svg)

Drawn from [frontend/src/components/app/shell.tsx](../frontend/src/components/app/shell.tsx), [frontend/src/components/workspace/workspace-page.tsx](../frontend/src/components/workspace/workspace-page.tsx), [frontend/src/components/graph/architecture-page.tsx](../frontend/src/components/graph/architecture-page.tsx), [frontend/src/lib/hooks.ts](../frontend/src/lib/hooks.ts).

## Where it runs

**The same program runs alone or in parts.** On one computer a single command starts everything. For more people the parts run apart: more workers for more imports, more API processes for more readers. The container files have not been run yet, because the machine they were written on has no Docker.

![Deployment on one computer with SQLite, and with containers and PostgreSQL](diagrams/deploy.svg)

Drawn from [__main__.py](../backend/codescope/__main__.py), [docker-compose.yml](../docker-compose.yml), [Dockerfile](../Dockerfile), [docs/DEPLOYMENT_GUIDE.md](../docs/DEPLOYMENT_GUIDE.md).

## Changing a diagram

This page and the pictures are written by a script. Edit `docs/diagrams/figures.mjs`, then:

```powershell
node docs/diagrams/build.mjs
```

It counts modules, addresses, tables and question types in the source, and stops when a file that a diagram was drawn from is gone. Whether a diagram still tells the truth, only reading the source can show. `docs/diagrams/index.html` is the same set as one page, in light and dark.
