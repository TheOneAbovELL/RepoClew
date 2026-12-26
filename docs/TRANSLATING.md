# Translating RepoClew

There is no other language yet. Everything is prepared for one.

| What | Where | Texts |
| --- | --- | --- |
| Interface | `frontend/src/messages/en.json` | about 2,000 |
| Lessons, stories, tours | `backend/repoclew/intel/texts/en/lessons.json` | about 1,700 |
| Technologies | `backend/repoclew/intel/texts/en/technologies.json` | 184 entries with 7 or 8 texts |

`{0}` is a value that is put in. A language may change the order. `{{` is a brace.

## Interface

```powershell
cd frontend; node scripts/messages.mjs new de
```

Fill in `src/messages/de.json`. `node scripts/messages.mjs check de` lists what is missing or has other gaps than the English text. Then build with the variable `REPOCLEW_LANGUAGE=de`. The special language `xx` marks every text that comes from the catalogue with ⟦ ⟧, so that others stand out.

## Lessons and stories

Make the folder `backend/repoclew/intel/texts/de` with `lessons.json` and `technologies.json`; names that are left out stay English. Start the server with `REPOCLEW_LANGUAGE=de`. `tests/test_texts.py` checks the gaps.

## Not ready yet

- The line-by-line explanations of code (`intel/explain.py`), short texts of the graph such as "imported here", and messages of the server are still English sentences in the code.
- One installation has one language. A person cannot choose their own.
- Some sentences are put together from parts, for example with a list of names. In a language with other endings they may need a change in the code.
