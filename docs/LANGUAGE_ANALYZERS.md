# Language analysers

How to improve or add a language without changing the rest. All of this lives in `backend/codescope/intel`, which only knows bytes: no database, no web, no AI.

## Levels

| Level | What people get | What it needs |
| --- | --- | --- |
| 1. Known | Name, colours in the editor, search | An entry in `languages.py` |
| 2. Structure | Outline, symbols, explanations | A tree-sitter grammar and its node types |
| 3. Links | Callers, references, impact | How imports, calls and types are written |
| 4. Flow | Control and data flow | Node types in `flow.py` and `flow_facts.py` |
| 5. Frameworks | Web addresses, stored data, checks before a handler, events | Patterns in `frameworks.py`, `wiring.py`, `events.py`, `configuring.py` |

State only what is reached. `partial` means common forms; `full` means that ordinary code works and a test shows it. A language that can be parsed is not a language that is supported.

## Add a language

1. **Look at the tree.** Grammars come from `tree-sitter-language-pack`.

   ```bash
   cd backend && uv run python -c "
   from tree_sitter_language_pack import get_parser
   print(get_parser('lua').parse(b'function feed(a) return a end').root_node)"
   ```

2. **Add an entry** to `LANGUAGES` in `languages.py`: file endings, `grammar`, `functions` and `types` (node type to kind), `calls` (node types), `capabilities`. For many languages this already gives symbols and explanations.
3. **Imports** go to `imports.py`: turn an import into an `ImportRef` with the module, the names and their aliases.
4. **Resolving** a module to files is in `linking.py`, `resolve_module`. Languages that share names belong to one family there.
5. **Tests.** Add the language to the cases in `tests/test_languages.py`. Then write a small project of two or three files in `tests/test_unseen_systems.py` with the links that must be found **and those that must not**: a local variable that hides a function, a method with the same name on another type, a name from a library.
6. Run `uv run python scripts/make_docs.py`, which rewrites the table in `SUPPORTED_LANGUAGES.md`.

## Add a framework

Routes are `EndpointRef`, mounted routers `mounts`, checks before a handler `wires` of kind `guard`. `_js_routes`, `_python_routes` and `_go_routes` in `frameworks.py` are the examples to follow. If a part of an address cannot be read from the source, say so with `unsure`; an address that lacks its beginning must never look certain.

## Confidence

| Value | Use it when |
| --- | --- |
| 1.0 | The language's own rules settle it: same scope, a direct import |
| 0.95 | It is settled through one declared step, such as the stated type of a variable |
| 0.8 | Likely, but something could replace it, such as a function passed as a value |
| 0.6 | Only the name fits, and it is the only one |

Give every link a `provenance` in plain words: people read it.

## Measure

```bash
cd backend && uv run python -m evaluation.run            # projects the engine was improved on
cd backend && uv run python -m evaluation.robustness ... # an update must equal a fresh import
```

Try the change on a real project of the language and read twenty of the new links in the source before you trust them. Figures for unknown code are in `backend/evaluation/UNSEEN.md`; how they were made is in `RESERVE_PROTOCOL.md`.

## Better links from a compiler

Where a project already makes a [SCIP](https://github.com/sourcegraph/scip) index, RepoWeave reads it and lets it settle links (`scip.py`, `scip_merge.py`). It was tried with indexes for TypeScript and Python. Trying another indexer and reporting what happens is a good first contribution.
