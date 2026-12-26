# Implementation status

State on 25 December 2026, engine 2026.12.22. "Verified" means that it was run and checked, by the tests named in `QUALITY_REPORT.md` or by hand in a browser.

## Complete and verified

| Area | Notes |
| --- | --- |
| Accounts, projects, repositories | Sessions, limits, audit log, complete deletion |
| Import | ZIP, local folder, bundled sample; update with reuse of unchanged files; cancel and retry |
| Engine | Parsing, symbols, links with confidence and reason, frameworks, entry points. Checked on Flask, Express, Gin, ripgrep, Spring PetClinic, Laravel, requests, click and Django |
| Explanations | Four levels, quoted comments, repository role, edge cases, limits |
| Navigation | Definitions, callers, search by text, symbol, file and words |
| Execution flow, impact and risk, control flow, data flow | The last two in 14 languages, control flow in two more |
| Following a value between functions, values from outside that reach sensitive places | Paths worth reading, not proof; see the limits |
| Behaviour of a function, start-up, main flows of a program | Effects, errors, conditions, checks before a handler |
| Comparing versions, impact of a pasted change, fields of requests and answers | |
| Map from the whole system down to a function, with changes and impact on it | Also as a table and a list; checked in a browser on projects up to Django |
| All uses of a symbol, owners from CODEOWNERS | Places that only contain the word are kept apart |
| Access for coding assistants (MCP) | Tested over its own protocol, not with every assistant |
| Architecture views and findings | Calls, API, data |
| Assistant without AI | Citations, follow-up questions, honest refusals |
| Lessons, quizzes, notes, generated documents | |
| Interface | All pages, dark and light, laptop, tablet and phone widths, keyboard |
| Isolation and overload protection | Attacked by a separate reviewer, fixed, attacked again |
| SQLite and PostgreSQL 18, backup and restore | |

## Implemented, not fully verified

| Area | What is missing |
| --- | --- |
| Explanations and answers from an AI provider, with a key of one's own or of the operator | Tested against a local stand-in only. No real provider was called, because that sends code out and costs money |
| GitHub import and sign-in | Tested against a stand-in, not the real service |
| S3 storage | Tested against an imitation |
| Dockerfile, Compose, CI workflow | Reviewed; pinned versions exist; never run |
| Linux and macOS | Never run |
| Folder import through the browser's own picker | The fallback input was tested |
| Compiler indexes (SCIP) | Tried with TypeScript and Python indexes only; the interface was not seen with a real one |
| Owners, field mismatches, uncertain addresses in the interface | Tested, but not seen with data of a real project |
| Search by meaning | Works; small measured benefit; off by default |

## Partial

- Languages without a "Full" mark in `SUPPORTED_LANGUAGES.md`.
- Overload protection counts per API process.
- Privacy and terms pages are templates that an operator must review.

## Not implemented

E-mail (verification, password reset), second factor, teams, billing, other Git hosts, desktop application, language servers, links between repositories, tours on the map, PDF or Word export.

## Open defects

| Severity | Defect |
| --- | --- |
| Medium | Questions that need several steps: on unknown code 8 of 22 expected steps were named and the right code was cited in 11 of 18 answers |
| Medium | Calls found on unknown code: C 54%, C++ 59%, Rust 22 of 33 (measured before the last corrections) |
| Medium | Tracing in Python reaches too far: 49 of 89 places that a value does not reach, on hard test cases |
| Medium | An update of a very large repository takes long even when one file changed (Kubernetes 48 s; VS Code 129 s before the last improvements), and needs up to 2.3 GB |
| Low | C# routes that are built by reflection at the start are not found |
| Low | A call with a common method name on an object of unknown type is counted as unresolved, not linked |
| Low | Some small hostile files take the full time limit before they are skipped |

## Needed from the operator

Nothing, for use on one computer. For other features: an AI provider key, a GitHub OAuth app, a server with HTTPS.
