# Security model

## What is protected

Private source code, GitHub tokens, accounts, and the machine that runs RepoWeave.

## Who might attack

An uploader with a hostile archive; an account holder looking for other people's code; a website the user visits while signed in; the author of a repository that contains instructions aimed at an AI; someone who obtains a copy of the database.

## Defences

| Threat | Defence |
| --- | --- |
| Running imported code | It is never run, installed, built or imported. Parsing is done by tree-sitter grammars. |
| Path escape, links, bombs, huge archives | Names are normalised and refused if absolute, containing `..`, drive letters or control characters. Links are skipped. Sizes are counted while unpacking, not taken from the archive's own headers. Files are stored under generated keys, never under names from the archive. |
| Secrets in an import | `.env`, private keys and similar files are left out, and the owner sees that they were. This works by file name: a secret written inside an ordinary source file is stored like the rest of that file. |
| Reading another account's code | Every route resolves the repository or project through one ownership check. Others receive 404. A test walks every route in the API description and repeats it as a stranger and signed out. |
| Forged requests from other sites | `SameSite=Lax` cookie, required custom header, origin check. |
| Scripts in names, source or documents | The interface renders text, not HTML. The content security policy allows only RepoWeave's own scripts. |
| Password guessing | Argon2; limits per address and per account, kept in the database so that all processes share them. |
| Stolen session | Only a hash is stored. Changing the password ends other sessions. Sessions are listed and expire. |
| Stolen database | GitHub tokens and keys of model providers are encrypted; the key is in the environment, not in the database. Source code is in storage and is not encrypted by RepoWeave: use an encrypted disk or bucket. |
| Requests to internal addresses | GitHub import accepts `owner/name` only and contacts fixed hosts. Redirects elsewhere are refused, and the token is not passed on. |
| An address for a model provider that points into the operator's network | In production people can only choose known companies, whose addresses are fixed. Other addresses need `REPOWEAVE_AI_USER_PROVIDERS=any`. Redirects are not followed, and plain HTTP is allowed only inside the own network |
| A stored key that leaks | It is never returned, shown or logged. The page shows the last four characters |
| Instructions hidden in a repository | See `AI_ARCHITECTURE.md`. The model has no tools and sees one repository. |
| Code sent out unnoticed | Two switches, both off by default. |
| Exhausted server | Limits on size, count, repositories, imports, questions and request bodies; jobs run apart from the API. |

Sign-ins, password changes, imports, deletions, GitHub connections, added, changed and removed AI providers and AI switches are recorded in `audit_log`.

## Left to the operator

TLS and a reverse proxy (set `REPOWEAVE_TRUST_PROXY=true` only behind one), disk or bucket encryption, backups, a strong `REPOWEAVE_SECRET_KEY` (production refuses to start without it), and network limits for the worker.

## Not covered

No e-mail verification or self-service password recovery (an operator can run `reset-password`), no second factor, no malware scan, no outside penetration test. Do not describe the product as certified for any standard.
