# RepoWeave

**Understand the system. Not just the code.**

RepoWeave is open-source software for understanding codebases that you did not write. It reads your repositories, works out how their parts are connected, and teaches you the result: from the first question of someone who has never programmed to the reach of a change that an expert plans.

![A lesson about one real order, from the click to the stored data](docs/images/architecture-lesson.jpg)

Files, functions, calls, web requests, events and stored data are first connected into one map. Explanations, lessons, answers and drawings all come from it, point to the lines that prove them, and say when something is only likely. This works without any AI service. A model can be switched on for better wording, one repository at a time.

## Start

You need [uv](https://docs.astral.sh/uv/) and Node.js 22.

```powershell
cd frontend; npm ci; npm run build
```

```powershell
cd ../backend; uv sync --no-dev; uv run --no-sync python -m repoweave serve
```

Open http://localhost:8000, create an account (it stays on your computer) and choose the bundled sample or your own ZIP, folder or GitHub repository.

If this folder is synchronised by OneDrive or a similar service, first set `REPOWEAVE_DATA_DIR` to a folder that is not. A live database can be damaged by synchronising.

## What you can do

- **Start from zero.** Learning paths lead from "what is this" to a first safe change. [Learning with RepoWeave](docs/LEARNING.md)
- **Choose who explanations are for.** Five levels, from "never programmed" to "about to change it". Each answers different questions, and you keep your place.
- **Learn how a system is built** in a lesson beside a drawing: its parts, what travels between them, what matters most and what happens when something fails.
- **Read what, why, how, where and what if** for a function, a type, a file, a folder or the whole repository.
- **See several repositories as one system.** Requests, packages, events and settings that connect them, one search over all, and what a change in one reaches in the others. [Projects](docs/PROJECTS.md)
- **Follow** definitions, uses, control flow, a value from function to function, or a click through browser and API to the database.
- **Check a change** before you make it: what relies on this code, which tests reach it, a pasted diff, a new name as a patch.
- **Use the Git history**: which files change most, who knows them, which change together.
- **Ask** in your own words, write documents, or connect a coding assistant on your computer (MCP).

| | |
| --- | --- |
| ![What and why, beside the code](docs/images/what-and-why.jpg) | ![Four repositories as one system](docs/images/project.jpg) |

Languages differ in how much is understood. [Language support](docs/SUPPORTED_LANGUAGES.md) lists each one.

## Privacy

Imported code is never run. Each account sees only its own repositories. Nothing is sent to an AI provider unless one is set up and you turn it on for that repository. Deleting removes the stored code. Details: [security model](docs/SECURITY.md).

## AI is optional, and yours

Explanations, answers, lessons and documents work without any language model. If you want one, add your own key in the settings: Groq, OpenAI, Anthropic, Google Gemini, OpenRouter, a local Ollama or another compatible server. It receives only the passages that RepoWeave selects, only for repositories you allow, and what it costs is between you and the provider. [How it works](docs/PROVIDERS.md)

## Documents

| For | Read |
| --- | --- |
| Beginning | [Getting started](docs/GETTING_STARTED.md), [learning with RepoWeave](docs/LEARNING.md), [projects with several repositories](docs/PROJECTS.md) |
| Running it | [Deployment guide](docs/DEPLOYMENT_GUIDE.md), `.env.example` |
| What works and what does not | [Implementation status](docs/IMPLEMENTATION_STATUS.md), [known limitations](docs/KNOWN_LIMITATIONS.md) |
| How it is built | [Architecture](docs/ARCHITECTURE.md), [diagrams](docs/DIAGRAMS.md), [database](docs/DATABASE_DESIGN.md), [API](docs/API_SPECIFICATION.md), [AI](docs/AI_ARCHITECTURE.md), [decisions](docs/ENGINEERING_DECISIONS.md) |
| Changing it | [Contributing](CONTRIBUTING.md), [language analysers](docs/LANGUAGE_ANALYZERS.md), [model providers](docs/PROVIDERS.md), [rules and answer shapes](AGENTS.md) |
| How well it works | [Testing](docs/QUALITY_REPORT.md), [accuracy on unknown code](backend/evaluation/UNSEEN.md) |
| What it is for and what comes next | [Requirements](docs/PROJECT_VISION.md), [roadmap](docs/ROADMAP.md) |

## Licence

[Apache License 2.0](LICENSE). Parts that come from other projects are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Report security problems as described in [SECURITY.md](SECURITY.md).
