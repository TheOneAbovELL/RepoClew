# AI architecture

The graph supplies facts. A model may supply wording. With no provider configured the product still explains, answers, teaches and documents, using text composed from static analysis and labelled that way.

## Two switches

A request goes to a provider only when both are on:

1. A provider is set up: by the person, with a key of their own (settings, *AI providers*), or by the operator for everybody (`REPOWEAVE_AI_*`). Keys under other names on the machine are ignored on purpose.
2. The owner turns AI on for that repository, after reading what will be sent and to whom. It is off by default.

What is sent: the selected lines, what static analysis found, the nearby and related code chosen as evidence, a short overview, and the question. Never the complete repository.

## Providers

Setting them up and adding new ones: [PROVIDERS.md](PROVIDERS.md).

| Module | Job |
| --- | --- |
| `ai/vendors.py` | Known companies with address, limits and what is special. No model names: they are asked from the provider |
| `ai/providers.py` | Two protocols behind `structured` (JSON that follows a schema), `stream` (text) and `models`. The chat-completions protocol covers Groq, OpenAI, Gemini, OpenRouter, Ollama and compatible servers; Anthropic has its own |
| `ai/routing.py` | Chooses who answers. `route(db, user, repository, task)` returns something that looks like one provider |

What the router does:

- **Order.** The first of the person's own providers. Another one takes over only where its owner ticked that. The operator's provider is used by people who have none of their own.
- **Task.** Summaries and explanations of a few lines go to the model for short tasks, if one is chosen; everything else to the main model.
- **Size.** Each provider has a budget for one request (4,500 tokens for Groq, 24,000 for most). Prompts are built to fit: the selection first, then the evidence that says most, and the overview shortened. Tokens are estimated as a third of the characters, which is rather too many than too few.
- **Limits.** After "too many requests" it waits up to 5 seconds; for longer waits the provider is left alone until the time is over. A daily limit that the person set is kept.
- **Failure.** One more try if a provider cannot be reached. Then the next one, or the static answer with a line that says why. Half an answer is never continued by another model.

With Anthropic, a declined request may be answered by another of the provider's models. Some models require that the provider keeps data for 30 days; choose one that fits your agreement.

## From a question to an answer, without a model

`ai/pipeline.py` runs these steps. Each is a module of its own and is tested on its own in `tests/test_questions.py`.

| Step | Module | What it does |
| --- | --- | --- |
| Understand | `question.py` | Splits a message into questions. Gives each one an intent, such as `callers`, `path`, `before` or `failure`, the phrases it is about, filters and the level of the reader. It reads the words only and knows no repository. |
| Resolve | `resolve.py` | Finds the code that a phrase means. An exact name wins, then the place that the question mentions, then code of the program over tests and examples. Other definitions of the same name are named in the answer. |
| Search | `retrieval.py`, `wordindex.py`, `vocabulary.py` | For questions without names: finds and ranks functions and types, see below. |
| Walk | `traverse.py`, `runs.py` | Paths between two functions, everything built on a type, places that change a value, and execution as told by `services/execution.py`. Every walk has a limit, and the answer says when it was reached. |
| Compose | `subject_answers.py`, `run_answers.py`, `change_answers.py`, `data_answers.py`, `list_answers.py`, `repository.py` | One function for each intent. The answer comes first, then the steps in order. `answers.py` is the table of intents. |
| Say what is missing | `absence.py` | See below. |
| Check | `compose.py` | Every reference has to point at lines that exist and contain the name it is cited for. A list item that fails is taken out, and the plan says so. |

The `done` event carries a `plan`: the intent, what the question was taken to be about, what was looked at, and what was not found.

If the process that reads source is busy, the request ends with "try again". An answer that silently leaves something out would be worse.

### Search

1. Exact names in the question.
2. Words, ranked by BM25 over names, documentation, signatures and paths. Names are cut into words. Other forms of a word are searched only if the repository uses them: *configuration* finds `config`, *validated* finds `validate`, *signs in* finds `login`, and *collect static files* finds `collectstatic`.
3. What the best matches call or are called by.
4. Local embeddings, if `REPOWEAVE_EMBEDDINGS=model2vec` is set. They are off by default, computed on the server and never sent out. Without them nothing in the interface is called semantic.

The best 30 are then ordered again by how much of the question their name, their first sentence, all their documentation and their source cover. Rare words count more. Data files, tests and examples rank below the program.

Filters work in questions and in the search field: `lang:`, `path:`, `kind:`, `name:`, `calls:`, `calledby:` and `test:`.

The word index is made at the end of an import and stored as `words.npz` next to the source. It covers the 200,000 most important functions and types of a version. A version from before this existed gets its index with the first question. All indexes in memory together are kept near 150 MB; the one used longest ago leaves first.

### Web addresses

Every address in an answer is written by `addresses.py`. If the source does not settle it, it is marked "address not certain" and the reason is given once. A question that names an address prefers certain ones. If only the end of an address could be compared, the answer says so.

### Saying what is not there

A question is declined when a word that carries its subject has no trace in the program, or when it asks for something well known, such as GraphQL, e-mail or background jobs, and none of the usual traces is found. The answer names what was searched. Words that occur only in documentation or tests are reported as such. "Why does it use X?" is answered with the fact that no sign of X was found.

An empty result is never presented as proof. "No check was found" comes with the places that were searched and with what would not show there.

## Evidence for a model

The question is first answered without a model. The model gets that answer as "what static analysis found", the source behind each of its references under the same markers, and then what a search for the question adds, until the budget of the provider is used. So a model with little room still gets the chain of calls, and all have the same facts. If the model fails, the static answer is already there.

## Keeping answers honest

- Repository text is wrapped in a delimiter that changes on every request and is declared to be data, not instructions. The model has no tools, so an injected instruction has nothing to act with.
- Markers such as `[E3]` that do not exist are removed, and the reader is told how many. File names that are not in the repository are marked "not found in this repository". Line numbers outside the selection are dropped.
- Conclusions beyond the evidence belong in `uncertain`, which the interface shows.
- For wording by a model, checks prove that a cited place exists, not that the sentence about it is right. The interface keeps the source one click away for that reason.

## Measuring answers

`tests/questions.jsonl` holds 176 questions about eight repositories, with facts that an answer must and must not contain. The tests run those about the bundled sample. `uv run python scripts/ask_questions.py <folder with archives>` runs all of them. The set was written and used while this pipeline was built, so its result shows regressions, not how well unknown questions are answered. `evaluation/` holds questions that were prepared separately.

## Cost and caching

An explanation is cached under a hash of the source, range, level, evidence, prompt version and model. A change to an unrelated file keeps it; a change to the file or to its callers does not. For the operator's provider each account has a daily allowance (`REPOWEAVE_AI_DAILY_TOKENS_PER_USER`); for their own, people set a limit themselves. When it is used up, or the provider fails, the static answer is shown with a notice.
