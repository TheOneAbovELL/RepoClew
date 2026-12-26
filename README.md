# RepoClew

**Understand the system. Not just the code.**

RepoClew is open-source software for understanding codebases that you did not write. It reads your repositories, works out how their parts are connected, and teaches you the result: from the first question of someone who has never programmed to the reach of a change that an expert plans.

![A lesson about one real order, from the click to the stored data](docs/images/architecture-lesson.jpg)

Files, functions, calls, web requests, events and stored data are first connected into one map. Explanations, lessons, answers and drawings all come from it, point to the lines that prove them, and say when something is only likely. This works without any AI service. A model can be switched on for better wording, one repository at a time.

## Start

**Get the code:**

```
git clone https://github.com/TheOneAbovELL/RepoClew.git
cd RepoClew
```

**On your computer**, with [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org) 22 and Python: build it once, then start it.

```
python scripts/build_package.py
uvx --from backend/dist/repoclew-0.1.0-py3-none-any.whl repoclew
```

The browser opens. Create an account (it stays on your computer), then choose **Open the sample** or add your own ZIP, folder or GitHub repository. Your data is kept in your own user folder. Node.js is needed only for the build.

> RepoClew is not on PyPI yet, so `uvx repoclew` does not work.

**With Docker**, from the same folder:

```
docker compose up --detach --build
```

Then open http://localhost:8000. Nothing has to be set; it makes its own secret key. More in the [deployment guide](docs/DEPLOYMENT_GUIDE.md).

## What you can do

- **Start from zero.** Learning paths lead from "what is this" to a first safe change. [Learning with RepoClew](docs/LEARNING.md)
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

- **Work together**: share a project with roles, write down why something is as it is, and set rules for what may depend on what. [Sharing](docs/SHARING.md)
- **Stay in your editor**: an extension for Visual Studio Code explains the lines you select. [The extension](editors/vscode/README.md)

Languages and frameworks differ in how much is understood. [Languages](docs/SUPPORTED_LANGUAGES.md) and [frameworks](docs/SUPPORTED_FRAMEWORKS.md) say what is read, what is not, and on which real projects that was checked.

## Privacy

Imported code is never run. Each account sees only its own repositories. Nothing is sent to an AI provider unless one is set up and you turn it on for that repository. Deleting removes the stored code. Details: [security model](docs/SECURITY.md).

## AI is optional, and yours

Explanations, answers, lessons and documents work without any language model. If you want one, add your own key in the settings: Groq, OpenAI, Anthropic, Google Gemini, OpenRouter, a local Ollama or another compatible server. It receives only the passages that RepoClew selects, only for repositories you allow, and what it costs is between you and the provider. [How it works](docs/PROVIDERS.md)

## Documents

| For | Read |
| --- | --- |
| Beginning | [Getting started](docs/GETTING_STARTED.md), [learning with RepoClew](docs/LEARNING.md), [projects with several repositories](docs/PROJECTS.md), [sharing](docs/SHARING.md) |
| Running it | [Deployment guide](docs/DEPLOYMENT_GUIDE.md), `.env.example` |
| What works and what does not | [Implementation status](docs/IMPLEMENTATION_STATUS.md), [known limitations](docs/KNOWN_LIMITATIONS.md) |
| How it is built | [Architecture](docs/ARCHITECTURE.md), [diagrams](docs/DIAGRAMS.md), [database](docs/DATABASE_DESIGN.md), [API](docs/API_SPECIFICATION.md), [AI](docs/AI_ARCHITECTURE.md), [decisions](docs/ENGINEERING_DECISIONS.md) |
| Changing it | [Contributing](CONTRIBUTING.md), [language analysers](docs/LANGUAGE_ANALYZERS.md), [model providers](docs/PROVIDERS.md), [translating](docs/TRANSLATING.md), [rules and answer shapes](AGENTS.md) |
| How well it works | [Testing](docs/QUALITY_REPORT.md), [a script for testing with beginners](docs/BEGINNER_TEST.md), [accuracy on unknown code](backend/evaluation/UNSEEN.md) |
| What it is for and what comes next | [Requirements](docs/PROJECT_VISION.md), [roadmap](docs/ROADMAP.md) |

## Licence

[Apache License 2.0](LICENSE). Parts that come from other projects are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Report security problems as described in [SECURITY.md](SECURITY.md).
