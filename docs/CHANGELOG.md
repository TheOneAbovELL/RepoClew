# Changelog

No version has been released yet. Entries are grouped by phase, newest first.

## Unreleased, second phase (from 24 December 2026)

### Changed names
- The product is called RepoClew. It was CodeScope and then RepoWeave. The command is `python -m repoclew`, settings begin with `REPOCLEW_`, the Python package is `repoclew`. Settings with `REPOWEAVE_` or `CODESCOPE_` still work, an existing database file and session are used as they are, and older backups can be read. The commands `python -m repoweave` and `python -m codescope` are gone.

### Added
- One command to start: a package with interface and sample inside, data in the user's own folder, no Node.js; Docker with a secret that it makes itself.
- Shared projects with roles and invitations, shared notes and tours, reasons that people write about the code, rules for allowed dependencies.
- Password reset and address verification by e-mail, through a server that the operator sets up.
- One lesson across several repositories; lessons are prepared during the import.
- The impact of a pull request; two parts of a system side by side; the map filtered by technology; views for sign-in, events and infrastructure.
- An extension for Visual Studio Code.
- Elixir, Solidity, Astro and Jupyter notebooks.
- Pages of React Router, Vue Router, Angular, Remix, Astro and Nuxt; form actions of SvelteKit; Angular templates; folders that Fastify loads; Phoenix.
- GraphQL, tRPC and gRPC operations with the function behind them and who calls them; addresses that only an OpenAPI document states; messages between the parts of Electron and Tauri programs; WebSocket connections; scripts inside HTML pages; values and named templates of Helm.
- Requests through helpers with an object as argument, queue names in constants, more forms of routers in Express, Hono, Gin, Echo, Fiber, Laravel and Rails.
- [What is supported for each framework](SUPPORTED_FRAMEWORKS.md), measured on 54 real projects.
- All texts of the interface and of the lessons lie in catalogues, ready for translation.
- Several repositories as one system: connections with evidence, search over all, change impact into the others.
- Stories: what, why, how, where and what if, for functions, types, files, folders and repositories. A fifth level for people who learn to program.
- An architecture lesson with a drawing for each chapter, explanations of technologies from zero, learning paths with progress, bookmarks and the place where a person was.
- Requests whose address is put together with "+" are recognised.
- New dark and light themes with neutral surfaces, and a side rail instead of tabs at the top.
- Vue and Svelte components: script, template, the components they show, page addresses of Nuxt and SvelteKit. SCSS, Sass and Less names through their imports.
- Links in Terraform, GraphQL, Protocol Buffers, Dockerfiles, YAML, JSON references, XML, INI, CSS, Prisma, SQL and Markdown.
- Ktor, Exposed, Vapor, Fluent, SwiftUI, Flutter, shelf, go_router, http4s, Akka and Pekko HTTP, Diesel, sqlx, GoogleTest, Catch2, Qt, Crow, plumber, Shiny and Lapis.
- Size and history: every file as an area, coloured by how often it changes or who changed it, from a Git log that the person exports.
- Guided tours over the map, made from the analysis or from one's own notes.
- `python -m repoclew watch`: a new version whenever the files of a folder change.
- A preview of a new name for a function, type or method, with a patch of the proven places.
- The map saved as SVG or PNG.
- "Does not apply" in the table of languages, apart from "not supported yet".
- Model providers with a key of one's own: Groq, OpenAI, Anthropic, Google Gemini, OpenRouter, Ollama and compatible servers. Order, takeover only where allowed, daily limits, pauses after "too many requests", and requests that fit small free plans.
- A model gets what static analysis found and the source behind it, not only search results.
- Licence (Apache-2.0), guides for contributors, language analysers and providers.
- Relationships for what runs before a handler, queues and events, reads and writes of stored data, settings and environment variables, tests, and implementations.
- Following a value between functions, forward and backward; values from outside that reach sensitive places.
- What a function or class does to the world around it: effects, errors and where they are caught, conditions, state.
- Impact in levels with reasons, for functions, files and folders. Execution flow with conditions, checks, responses and later work.
- Comparison of two stored versions. Start-up of the application.
- Files can be read and searched while links are still being worked out. Interrupted imports continue.
- Control and data flow in Scala and Lua, control flow in Swift and Dart.
- Every place that uses a symbol, by file, apart from places that only contain its name. Owners from CODEOWNERS.
- One map from the whole system down to a function, which also shows changes and impact. It replaces the separate system and folder views.
- The main behaviours of a repository as a list of flows.
- The impact of a pasted change that has not been imported. What cannot be mapped is listed, and the risk is then "not known".
- Fields of requests and answers against the code that reads and writes them.
- Knowledge about libraries from the CodeQL project (MIT): which calls bring values from outside and which arguments are sensitive.
- Tables created by Laravel and Rails migrations.
- Access for coding assistants through MCP.
- SCIP indexes that a project's own CI made are read as an additional source of relationships.

### Changed
- Links on the map and in all diagrams say what they are: a colour, a head and words for requests, calls, data, screens, set-up, tests, types and imports. The key filters them. Lines are led around boxes, and labels do not cover each other.
- The overview begins with a picture of the system: its layers, what runs between them, and how much code each holds. New colours in both themes.
- A new look for the whole interface, in both themes: a canvas with sheets on it, one set of icons, colours for languages and kinds of symbols, clearer buttons and choices. The overview begins with the ways on from there, and a repository in the list of projects leads straight to its code and its map. Nothing was removed.
- An update of a very large repository takes a good third less time: the search index keeps what did not change, and the overview asks about each file once.
- An update links only what a change can affect. The result is tested to equal a complete import.
- Generated, vendored and data files are listed but not analysed like source code.
- Default limits: 40,000 files and 60 minutes for one import.
- The assistant plans a route through the code for each question instead of matching phrases.

### Fixed
- Helm templates that begin with a condition were dropped as a whole.
- With a Prisma schema and its migrations, queries were connected to neither.
- A Django model whose base class stands in another file, a class of Entity Framework Core and a GORM model without tags were not known as stored data.
- JavaScript files with types of Flow lost most of what follows the first type.
- Handlers of Rust named by their module were taken for the function that registers them.
- References that a model writes as `【E8】`, `[E1-E3]`, `(see E5)` or with invisible characters are understood, and special spaces and hyphens in names are made ordinary.
- An answer says when the model names code that it was not shown.
- Questions such as "what happens when a donation is changed?" start at the address or the function that does it.
- Failures were hidden, or the page kept loading for ever, when the network was gone, a session had ended, a repository was deleted elsewhere or a file could not be read.
- Folder names above the code did nothing that could be seen. They now show what the folder is for.
- `typing.Mapping` was shown as a verified use of a class `Mapping` in the same file. A name written after a module, a package or an object is now resolved through what stands before it, in all languages.
- Python packages imported by name (`from db import models`) were not followed when the package is a folder. On Django this adds 18,948 relationships; 30 of 30 sampled ones were right.
- Routers of FastAPI that are connected in a loop were shown without their prefix.
- The assistant dropped answers because of words such as "step" and "path", and took "when a pet is deleted" for a change to the code.
- C++: fields with annotations such as `GUARDED_BY(m)` lost their type, and a class declared and written in one file counted as two versions.
- Express routes written as a chain over several lines, Go routes with a list of methods, dependencies behind `Annotated` types, and Ruby methods called without brackets were missed.
- A trace entered the first constructor of a class instead of the one that fits the arguments.
- Questions about "a request" in general, or about what happens when something is saved, start at the function that receives the request.
- An import failed when a program calls into files that are not analysed.
- A local variable that hides a function was shown as a verified use of that function.
- Ordinary archives with well-compressed files were refused as decompression bombs.
- Descriptions separated from their function by one blank line were ignored.
- Saved links are signed, and changed ones are rejected.

## Unreleased, first phase (23 and 24 December 2026)

- Accounts, projects, import from ZIP, folder, sample and GitHub, versions, worker, SQLite and PostgreSQL, local and S3 storage, backup.
- Analysis engine, explanations at four levels, navigation, execution flow, impact, control and data flow, architecture views, assistant with citations, lessons, documents.
- Interface with workspace, architecture, learning, documents and settings, for laptop, tablet and phone, dark and light.
- Isolation of all parsing in processes that can be stopped, limits per person, security headers.
