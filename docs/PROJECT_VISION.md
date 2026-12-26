# Product requirements

## Purpose

People meet code that they did not write and cannot follow. RepoWeave lets them point at any part of a repository and learn what it does, why it is there, how it runs and what depends on it, at the depth they need, with the source as proof.

## Who it is for

| Reader | Needs |
| --- | --- |
| Someone learning to program | Everyday words, order of execution, what values look like |
| A developer new to a codebase | Structure, entry points, a reading order, the path of one request |
| An experienced engineer about to change something | Callers, impact, risk, assumptions, uncertainty |
| A lead or reviewer | Architecture, dependencies, documentation that states its version |

## Requirements

**Understand first.** Files, symbols and relationships are indexed before anything is explained. Every relationship states how sure it is and why.

**Select anything.** Expression, line, block, function, class, file. The explanation appears beside the code. Changing the level (beginner, intermediate, advanced, deep) keeps the selection.

**Explain completely.** What it does, line by line, purpose, concepts, inputs and outputs, place in the repository, related code, execution, edge cases, an example, and what cannot be known from the source.

**Follow the code.** Definitions, callers, execution from a click or a request to the database, control flow and data flow in a function, impact and risk of a change, architecture views.

**Ask.** Questions about the repository get answers with links to the lines that support them, or an honest "nothing here matches".

**Learn.** Lessons and quizzes built from the reader's own repository, with progress and notes.

**Document.** Generated documents that name the version they describe.

**Bring a repository** as a ZIP, from GitHub or from a local folder; update it, and re-analyse only what changed.

**Stay in control.** Private by default, complete deletion, nothing sent to a model provider without two explicit choices, useful with no provider at all.

## Qualities

- Wrong statements are worse than missing ones.
- The editor works when explanations or AI do not.
- Usable by keyboard, by screen reader and on a phone.
- Limits are stated: language support comes from the registry, performance from measurements.

## Out of scope for this version

Editing or running code, billing, teams and shared projects, a desktop build, IDE plug-ins, Git hosts other than GitHub.
