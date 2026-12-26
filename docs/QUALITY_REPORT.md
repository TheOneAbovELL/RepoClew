# Quality report

## What is tested, and how

| Layer | Where | What it proves |
| --- | --- | --- |
| Engine | `backend/tests/test_languages.py`, `test_linking.py`, `test_frameworks.py`, `test_explain.py` | Symbols, links and explanations on hand-made files in every code language, and the cases that usually go wrong: hidden names, overloads, re-exports, dynamic calls, decorators, injection |
| Analysis and answers | `test_analysis.py`, `test_answers.py`, `test_ai.py` | Control and data flow against hand-checked graphs; questions and citations; both provider protocols against a local stand-in |
| Application | `test_api.py`, `test_integrations.py`, `test_operations.py` | The journey over HTTP, updates, storage, GitHub (stand-in), S3 (imitation), workers, backup, the real start command |
| Security | `test_security.py` | Every route as a stranger and signed out; hostile archives and source; overload; forged requests |
| Interface | `frontend`: `npm test` | Logic such as links, redirects, contrast |
| Whole product | `e2e`: `npm test` | Playwright in Chromium, Firefox and WebKit: account, import, reading, explaining, asking, learning, deleting, phone, keyboard, accessibility checks |
| Frameworks | `backend/tests/test_framework_support.py` | One small project for each framework; and no framework is called supported without a real project and a test |
| Editor extension | `editors/vscode` | The program behind it, and the extension in a real VS Code |
| Installation | `scripts/try_install.py` | The package from an empty folder without Node.js |
| Accuracy | `backend/evaluation` | How often RepoClew is right on real projects |

Tests use no network and no AI provider.

## The last complete run

27 December 2026, engine 2026.12.28, in CI on commit `ae0401a`, no failure and no test repeated. Installation on Windows and macOS was checked on the commit before it, and the frameworks on 26 December.

| Suite | Result |
| --- | --- |
| Backend on SQLite, Linux | 2,097 passed, 1 skipped |
| Backend on PostgreSQL 18, Linux | 2,093 passed, 5 skipped |
| Interface | 133 passed, types and lint clean |
| Browser: Chromium, Firefox, WebKit | 46 passed in each |
| Installation of the package without Node.js | Linux, Windows, macOS |
| Containers: one alone, and with PostgreSQL | started, data kept after a restart, backup made |
| Editor extension in VS Code | passed |
| Frameworks on 54 real projects (by hand, needs the network) | 610 of 610 statements, after improvements; 333 of 552 before |

A second run of the same commit at the same time failed in two tests that depended on timing. One was a fault of RepoClew: a history that took too long could be reported as missing. Both are corrected since.

## Running

```powershell
cd backend; uv run pytest
```

```powershell
cd frontend; npm test; npm run build
```

```powershell
cd e2e; npm ci; npx playwright install chromium; npm test
```

```powershell
cd backend; uv run python -m evaluation.run
```

To run the backend suites on PostgreSQL, set `REPOCLEW_TEST_DATABASE_URL` to a database that may be wiped.

## Accuracy

**On frameworks**, see [`SUPPORTED_FRAMEWORKS.md`](SUPPORTED_FRAMEWORKS.md).

**On unknown code** ([`UNSEEN.md`](../backend/evaluation/UNSEEN.md), measured once on 25 December 2026): links shown as verified were right in at least 95% of cases in C++, C, JavaScript, Java and TypeScript, with the lower confidence limit above 95%. For Go, C#, Rust, Ruby, PHP and Python every sample but one was right, but there were too few cases to prove it. All 29 unanswerable questions were declined; the lower limit is 88%, so "at least 90%" is not proven either. How many calls are found runs from 54% (C) to 100% (Python). For questions that need several steps, 8 of 22 expected steps were named and the right code was cited in 11 of 18 answers: this is the weakest part.

**On repositories it was improved on**, the numbers in [`RESULTS.md`](../backend/evaluation/RESULTS.md) flatter it. One reviewer made the labels; a mechanical check confirmed that all 345 call labels of that set name real definitions, but not that every judgement is right.

**With a language model** (25 December 2026, `openai/gpt-oss-120b` at Groq, requests of at most 4,500 tokens). The questions are those of the unknown projects, which were seen by then, so these numbers compare and prove nothing about unknown code.

| 18 answerable questions | Without a model | With it, first try | With it, after corrections |
| --- | --- | --- | --- |
| Expected steps named, of 22 | 8, then 11 | 15 | 16 |
| Right code cited, of 18 | 10 | 5 | 10 |

- Two of the 16 steps were good guesses: the model named a function that it had not been shown. The answer now carries a warning when that happens.
- In the first try references were lost because the model wrote them in its own way. They are understood now.
- All 6 unanswerable questions that were asked were declined, with and without the model.
- An answer took 2 to 75 seconds and about 3,700 tokens; one request of 42 failed and was answered without the model.
- Afterwards the search for the starting point was improved. Without a model, 13 of 22 steps are named now and the right code is cited in 18 of all 26 answerable questions. This was not repeated with the model.

## Stories

`uv run python -m evaluation.story_quality DATA_FOLDER` tells 245 stories: 49 subjects from Bookshop, Django core, Express, Flask, Gin, ripgrep and Spring Petclinic, at five levels. It uses no model. Measured on 26 December 2026.

| | First result | Last result |
| --- | --- | --- |
| Places and names that could not be found, of about 7,700 | 34 | 6 |
| Points that repeat another one in the same story | 0 | 0 |
| Text that two levels share, average | 25.0% | 17.5% |
| Text that the two closest levels share | 49.8% | 29.6% |
| Words in a sentence for beginners | 10.4 | 10.4 |
| Sentences for beginners with more than 25 words | 1.1% | 1.1% |
| Stories that answer what, why, how, where, what if | 100, 95.9, 95.1, 100, 98.8% | 100, 95.9, 95.1, 100, 98.8% |
| Things said to be unknown, per story | 1.0 | 1.0 |
| Seconds for the first level, median and most | 0.12 and 1.90 | 0.15 and 2.32 |
| Seconds for another level, median | 0.012 | 0.02 |

- The first result was taken after a first round of corrections by reading, so it is not the state before this work.
- Part of the fall from 34 to 6 comes from the check: since then it also accepts a name that stands elsewhere in the repository, because authors mention such names. Of the 6, five are one Django command that is known by the name of its file, and one is a long condition that was turned round and cut.
- The levels are compared by sequences of three words, without code and quotations. That shows different wording and not that a reader learns more.
- Words of the trade are found with the same list that explains them (`intel/glossary.py`), so a word missing from the list is not noticed. No person outside this project has read the stories yet.
- The first story after a start can take several seconds more, while the analysis process starts.

## Speed

See [`BENCHMARKS.md`](BENCHMARKS.md).

## Not tested

See the end of [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md).
