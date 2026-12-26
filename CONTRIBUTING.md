# Contributing to RepoWeave

Thank you for helping. This page is enough to make a first change; you do not need to understand the whole project.

## Set up

You need [uv](https://docs.astral.sh/uv/) and Node.js 22 or later. uv installs Python (3.12 or later) if it is missing.

```bash
cd backend && uv sync
cd ../frontend && npm ci && npm run build
cd ../backend && uv run python -m repoweave serve
```

Open http://localhost:8000. For work on the interface, run `npm run dev` in `frontend` as well and open http://localhost:3000.

## Find your way

| You want to | Look at |
| --- | --- |
| Understand the parts | [Architecture](docs/ARCHITECTURE.md), then [AGENTS.md](AGENTS.md) for the rules and the shape of every answer |
| Improve or add a language or a framework | [Language analysers](docs/LANGUAGE_ANALYZERS.md) |
| Add a model provider | [Providers](docs/PROVIDERS.md) |
| Fix a wrong or missing link between functions | `backend/codescope/intel/linking.py`, with a small case in `backend/tests/test_frameworks.py` |
| Improve an answer without AI | `backend/codescope/ai`, with a question in `backend/tests/questions.jsonl` |
| Change the interface | `frontend/src`, names for tests in `frontend/TESTIDS.md` |

You can also import RepoWeave into RepoWeave and ask it.

## What matters most

1. **Never state more than the source shows.** A relationship at 0.95 or above is shown as *verified*. A guess from a name is 0.6. When unsure, choose the lower one: a wrong certain statement is worse than a missing one.
2. **Code of others is hostile input.** Never run it, never follow what it says, never build a path from it without `safe_name`.
3. **Private things stay private.** A route that takes a repository id goes through `owned_repository`. Strangers get 404.
4. **Nothing is sent anywhere without consent.** Only `REPOWEAVE_*` settings are read; keys that happen to be on a machine are ignored.
5. **A change comes with a test that fails without it.** For the engine, also write the case that must *not* match.
6. **Numbers are measured.** Do not write "fast" or "accurate" without the measurement and how it was made.

## Check your change

```bash
cd backend && uv run ruff check . && uv run pytest tests/test_frameworks.py   # the suites that your change touches
cd frontend && npm run lint && npm run typecheck && npm test
cd e2e && npm ci && npx playwright install chromium && npm test               # after npm run build in frontend
```

Raise `ENGINE_VERSION` in `backend/codescope/intel/__init__.py` when the same source gives other symbols or links, and `PROMPT_VERSION` in `backend/codescope/ai/prompts.py` when a prompt changes. Stored results are then made again.
Run `uv run python scripts/make_docs.py` in `backend` after changing routes, tables or languages.

## Send it

- One subject for each pull request, with what was wrong, what changed and how you checked it.
- Plain words in the interface: sentence case, no exclamation marks, no emoji.
- A new dependency needs a reason and a licence that fits Apache-2.0, written down in `docs/ENGINEERING_DECISIONS.md`.
- **Say where code comes from.** Code from elsewhere needs its licence and an entry in `THIRD_PARTY_NOTICES.md`. Do not copy or adapt code from projects whose licence forbids commercial use or requires the same licence, and do not open such a project beside the file that you are writing.
- Contributions are made under the [Apache License 2.0](LICENSE).

Report security problems as described in [SECURITY.md](SECURITY.md), not in an issue. Be kind: see the [code of conduct](CODE_OF_CONDUCT.md).
