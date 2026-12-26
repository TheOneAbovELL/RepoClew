# Language support

Support differs by language, and the product says so in its interface. The table is generated from the registry in `backend/repoclew/intel/languages.py`, which the application itself uses.

- **Full** means that the feature works on ordinary code in that language and is covered by a test.
- **Partial** means that it works for common forms and misses others.
- **n/a** means that the language has no such thing, such as calls in a JSON file.
- **–** means that it is not available. The file can still be read, searched and asked about.

No compiler, type checker or language server is run. That keeps imports safe (nothing from a repository is executed) and quick, and it has a cost: a call that depends on types decided at run time, reflection or generated code is reported as inferred, or not at all. For that reason cross-file definitions and calls are never marked as full.

<!-- generated -->
| Language | identification | syntax | ast | symbols | definitions | references | dependencies | calls | frameworks | explanations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C# | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Elixir | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Partial |
| Go | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Java | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| PHP | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Python | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Ruby | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Solidity | Full | Full | Full | Full | Partial | Partial | Full | Partial | n/a | Partial |
| Dockerfile | Full | Full | Full | Full | Partial | Partial | n/a | n/a | n/a | Partial |
| Environment template | Full | n/a | n/a | Full | n/a | n/a | n/a | n/a | n/a | Partial |
| GraphQL | Full | Full | Full | Full | Partial | Partial | n/a | n/a | n/a | Partial |
| HCL | Full | Full | Full | Full | Partial | Partial | n/a | n/a | n/a | Partial |
| INI | Full | n/a | n/a | Full | Partial | Partial | n/a | n/a | n/a | Partial |
| JSON | Full | Full | Full | Full | Partial | Partial | Partial | n/a | n/a | Partial |
| Prisma | Full | Full | Full | Full | Partial | Partial | n/a | n/a | Partial | Partial |
| Protocol Buffers | Full | Full | Full | Full | Partial | Partial | Partial | n/a | n/a | Partial |
| TOML | Full | Full | Full | Full | n/a | n/a | n/a | n/a | n/a | Partial |
| Terraform | Full | Full | Full | Full | Partial | Partial | Partial | n/a | n/a | Partial |
| XML | Full | Full | Full | Partial | Partial | Partial | Partial | n/a | n/a | Partial |
| YAML | Full | Full | Full | Full | Partial | Partial | Partial | n/a | Partial | Partial |
| R | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| SQL | Full | Full | Full | Full | Partial | Partial | n/a | n/a | Partial | Partial |
| Scala | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Markdown | Full | Full | Full | Full | Partial | Partial | Partial | n/a | n/a | Partial |
| Plain text | Full | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | Partial |
| Dart | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Kotlin | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Swift | Full | Full | Full | Full | Partial | Partial | Partial | Partial | Partial | Full |
| Bash | Full | Full | Full | Full | Partial | Partial | Full | Partial | n/a | Full |
| Lua | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| PowerShell | Full | Full | Full | Full | Partial | Partial | Full | Partial | n/a | Full |
| C | Full | Full | Full | Partial | Partial | Partial | Full | Partial | – | Full |
| C++ | Full | Full | Full | Partial | Partial | Partial | Full | Partial | Partial | Full |
| Rust | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Astro | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Partial |
| CSS | Full | Full | Full | Full | Partial | Partial | Partial | n/a | n/a | Partial |
| HTML | Full | Full | Full | Full | Partial | Partial | Full | – | n/a | Partial |
| JSX | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| JavaScript | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| SCSS | Full | Partial | Partial | Full | Partial | Partial | Full | Partial | n/a | Partial |
| Svelte | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Partial |
| TSX | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| TypeScript | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Full |
| Vue | Full | Full | Full | Full | Partial | Partial | Full | Partial | Partial | Partial |
<!-- /generated -->

## Measured on unknown code

One repository per language that the engine had never read (25 December 2026, [method and limits](../backend/evaluation/UNSEEN.md)). "Right" is about links shown as verified.

| Language | Calls found | Verified calls right |
| --- | --- | --- |
| Python | 75 of 75 | 48 of 48, too few to be sure |
| Java | 97% | 672 of 672 |
| PHP | 38 of 42 | 37 of 37, too few to be sure |
| Ruby | 47 of 52 | 31 of 31, too few to be sure |
| TypeScript | 90% | 6,909 of 6,909 |
| Go | 52 of 61 | 48 of 49, too few to be sure |
| C# | 33 of 40 | 22 of 22, too few to be sure |
| JavaScript | 81% | 270 of 270 |
| Rust | 22 of 33 | 22 of 22, too few to be sure |
| C++ | 59% | 573 of 585 |
| C | 54% | 113 of 113 |

So a verified link can be relied on, and a missing link proves nothing, above all in C, C++ and Rust.

## Known gaps

- Files that mix languages (server templates, single-file components) are read by their main language.
- SQL dialects differ. Vendor-specific statements can be skipped while the rest of the file is read.
- Preprocessor macros in C and C++ are not expanded.
- `zsh` scripts are read with the Bash grammar.
- Files above the size limit (3 MB by default) are listed but not analysed.
