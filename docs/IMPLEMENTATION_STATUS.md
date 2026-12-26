# Implementation status

State on 26 December 2026, engine 2026.12.28. "Verified" means that it was run and checked by the tests named in `QUALITY_REPORT.md` or by hand in a browser.

## Complete and verified

| Area | Notes |
| --- | --- |
| Installation | One package with interface and sample, run with `uvx` from an empty folder without Node.js (Windows by hand, Linux in CI); one Docker command that makes its own secret, alone and with PostgreSQL (CI) |
| Accounts, projects, repositories | Sessions, limits, audit log, complete deletion |
| Shared projects | Roles (reader, editor, owner), invitations, shared notes and tours. Every route was attacked as a stranger, a reader and an editor |
| Password reset and address verification | Through an SMTP server that the operator sets up; tested with a local stand-in |
| Import | ZIP, folder, bundled sample, notebooks as scripts; update with reuse of unchanged files; cancel and retry; the first lesson is prepared during the import |
| Engine | Parsing, symbols, links with confidence and reason, entry points |
| Frameworks | 64 marked as supported, each read on a real project ([table](SUPPORTED_FRAMEWORKS.md)) |
| Explanations | Five levels, line by line, stories, technologies, an architecture lesson, also over several repositories |
| Reasons written by people | Always shown as the words of that person |
| Navigation, flow, impact, behaviour, comparison, renaming | See `AGENTS.md` for what each answers |
| Requests through helpers of a project | Also with an object as argument |
| Several repositories as one system | Requests, gRPC, packages (also C#, PHP), events, data, settings |
| Map | Filter by technology, two parts side by side, changes and impact on it |
| Views for sign-in, events and infrastructure | |
| Rules for dependencies | Written by the owner, checked in every version |
| Impact of a pasted change or of a pull request | The pull request part against a stand-in for GitHub |
| Access for coding assistants (MCP), extension for VS Code | The extension was started in a real VS Code in CI |
| Interface texts and lessons in catalogues | English only; ready for translation |
| SQLite and PostgreSQL 18, backup and restore | |
| Chromium, Firefox and WebKit | The browser suite runs in all three in CI |

## Implemented, not fully verified

| Area | What is missing |
| --- | --- |
| Explanations and answers from an AI provider | One small evaluation with one model. No measurement of explanations, because no free key was given for it |
| GitHub import, pull requests and sign-in | Tested against a stand-in, not the real service |
| E-mail | Tested against a local stand-in, not a real mail server |
| S3 storage | Tested against an imitation |
| Compiler indexes (SCIP) | Tried with TypeScript and Python indexes only |
| macOS | Only if the CI run with all systems was started, see `QUALITY_REPORT.md` |
| Search by meaning | Works; small measured benefit; off by default |

## Partial

- Languages without a "Full" mark in `SUPPORTED_LANGUAGES.md` and frameworks marked as partial in `SUPPORTED_FRAMEWORKS.md`.
- Texts that are still in the code: line by line explanations (`intel/explain.py`, `intel/explain_more.py`), phrases of the graph and messages of the server.
- Overload protection counts per API process.
- Privacy and terms pages are templates that an operator must review.

## Not implemented

A published package or image, second factor, billing, GitLab and Bitbucket, a desktop application, PDF or Word export.

## Open defects

| Severity | Defect |
| --- | --- |
| Medium | Questions that need several steps: on unknown code 8 of 22 expected steps were named and the right code was cited in 11 of 18 answers |
| Medium | Calls found on unknown code: C 54%, C++ 59%, Rust 22 of 33 |
| Medium | Tracing in Python reaches too far: 49 of 89 places that a value does not reach, on hard test cases |
| Medium | An update of a very large repository takes long even when one file changed (Kubernetes 48 s), and needs up to 2.3 GB |
| Low | A call with a common method name on an object of unknown type is counted as unresolved, not linked |
| Low | Some small hostile files take the full time limit before they are skipped |
