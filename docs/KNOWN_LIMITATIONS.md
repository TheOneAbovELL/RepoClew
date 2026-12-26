# Known limitations

## Understanding code

- **No type checker is run.** Calls that depend on run-time types, reflection, generated code or heavy metaprogramming are inferred or missing. Missing callers and tests are therefore reported as "not found", with what the search cannot see, and never as proof.
- **"Verified" is about the source.** It means that the source settles the relationship. Configuration, monkey patching or a subclass can still change what happens at run time.
- **Control flow and data flow** cover Python, JavaScript, TypeScript, Java, Go, C#, C, C++, PHP, Ruby, Rust, Kotlin, Scala and Lua; Swift and Dart have control flow only. Following a value between functions was tried on real code in Python, Go, Java, JavaScript and TypeScript; the others have unit tests only.
- **Following values too far:** on the same cases, tracing inside Python reached 176 of 226 expected places, and also 49 of 89 places that the value does not reach.
- **Following values:** fields are matched by name and class, one level deep, and are always inferred. A value is not followed into a method that is called on it. A trace stops at 120 places, about 60 functions or 3 seconds, and says so.
- **Effects** are recognised by the names of well-known libraries. What an unknown library does is missing. "No handler found" covers the function and two levels of callers.
- **Values from outside that reach sensitive places** are paths worth reading, not proof of a fault. Object mappers and templates are mostly "not known". On hard test cases of the CodeQL project it finds 57% of the expected paths in Python, 46% in JavaScript, 64% in Java, 44% in Go and 21% in C#; it is no replacement for a security scanner.
- **Comparing versions** recognises about half of the renamed methods; the others appear as removed and added.
- **Rust:** values from `match` arms, iterator items and closure parameters have no known type, so some calls are missed.
- **Java:** overloads with the same number of arguments are often listed as alternatives.
- **JavaScript:** small callbacks, for example in tests and event handlers, are not listed as functions of their own.
- **Mixed files:** templates are read as HTML with the template parts set aside. SQL dialects, C macros and `zsh` are read only in part.
- **C and C++:** no preprocessor and no templates. Many calls through macros, templates and overloads are missing.
- **Fields of requests and answers** are read for Python, JavaScript, TypeScript, PHP and Go (requests: the first three). A project's own HTTP client is followed only in simple forms, and a pasted change does not check them.
- **Pasted changes** need the version they were made from; places that no longer match are listed as unknown.
- **Architecture findings** rest on names, folders and imports. Most are marked inferred.

- **Frameworks:** `SUPPORTED_FRAMEWORKS.md` says for each one what is not read. The projects were used to improve the engine, so a new project will be understood less well: before the improvements 333 of 552 statements held. Frameworks marked as partial there were tested on small invented projects only.
- **Notebooks** become scripts when they are taken in. Results and pictures are left out, line numbers are those of the script, and a pasted diff of the JSON file does not fit.
- **Elixir and Solidity** have no control flow or data flow view. Their lines are explained by their form; what Elixir macros add is not seen.
- **GraphQL, tRPC and gRPC** operations are found by name. Two services with the same method names in one file can stay without a link.
- Less and indented Sass are read from their text without a grammar. A name in a template that is not called or handed over is not a use.
- GraphQL fields below the first level, `CREATE PROCEDURE` and scripts inside HTML attributes are not linked.
- A rename preview does not see names that are put together while a program runs, or names in other repositories. A line on which the name stands twice is only "likely".

## Teaching and several repositories

- No person outside the project has tried the lessons and stories. Their quality was measured by rules and read by their makers.
- Where code has no documentation, texts for beginners are thin. "Why" is often only the role in the graph.
- 197 technologies are explained; others are listed as not explained. What each one is was compared with its official page. Why it is used and what the project would do without it are our words and were not checked one by one.
- Connections between repositories do not include hostnames that no file names. Package manifests of Ruby were not tested.

## History and automatic updates

- The history says who changed lines in the past, not who wrote the lines of today. One person with two e-mail addresses counts as two.
- `watch` runs next to the database, sends the history only when the folder itself is the root of a Git repository, and makes no new version for a commit without changed files.

## Explanations and answers

- Text without AI is composed from the syntax tree. It is dependable but plain, long conditions and call chains read heavily, and it cannot tell why something exists when neither documentation nor comments say so.
- The assistant without AI recognises common kinds of question (purpose, callers, flow, impact, endpoints, data, location). For broad questions it lists the most closely related code rather than writing an essay.
- **Answers from a real AI provider were evaluated once, on a small scale:** 18 answerable questions with one model at Groq, see `QUALITY_REPORT.md`. Other models and providers were not tried. The Anthropic protocol, the routing and the settings were tested against local stand-ins. Checks make sure that cited places exist, not that a sentence about them is true.

## Scale and operation

- The limits per repository are 40,000 files, 800 MB unpacked and 3 MB per file, and can be changed. The largest repositories tested are Home Assistant (31,890 files) and VS Code (1.7 million relationships). A project of that size needs about 2.5 GB of memory, and each update takes one to two minutes. An import keeps the parsed data of the whole repository in memory.
- Text search stops after 3 seconds in very large repositories and says so.
- Limits on simultaneous requests count per API process, not across processes.
- The first start on Windows takes 10 to 15 seconds.

## Accounts and security

- E-mail needs an SMTP server that the operator sets up. Without one there is no address verification and no password reset by the person (an operator can use `reset-password`). Registration reveals whether an address already has an account.
- No second factor, no billing. A member who is removed from a project keeps what they have already read or copied.
- In somebody else's project a person's own AI key is never used, so members see explanations without a model.
- Secrets are recognised by file name. A key written inside ordinary source code is imported with it.
- Source code at rest is not encrypted by RepoClew.
- There has been no outside security review.

## Compiler indexes

- Tried with indexes of scip-typescript and scip-python only. Other indexers follow the same format but were not tried.
- An index is not carried over to the next version: each update needs its own.
- Two calls of one name on one line with different targets stay as our linker had them.

## Not tested

- GitHub import and pull requests against the real service, S3 against a real service, a real mail server: stand-ins were used.
- Screen readers and real phones. The browser tests use the size of a phone, not the device.
- A server on the internet with many people at once.
- PDF or Word export of documents does not exist; documents are Markdown.
