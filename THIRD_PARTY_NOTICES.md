# Third-party notices

## CodeArchy

Parts of RepoClew's map follow the design and the code of CodeArchy closely. They are rewritten in Python.

| RepoClew | Follows (under `packages/core/src/hierarchy/`) |
| --- | --- |
| `backend/repoclew/intel/hierarchy.py`: shortening folder chains, folding small folders, splitting wide folders, group keys | `build.ts` |
| `backend/repoclew/intel/hierarchy.py`: `communities` | `cluster.ts` |
| `backend/repoclew/services/map.py`: adding file links up between the visible boxes, links to what lies outside the root | `project.ts` |
| `frontend/src/lib/map.ts`: `rolesOf`, `tableOrder`, `heat`, `cellSize` | `packages/ui/src/model.ts` (`flowRoles`, `matrixOrder`, `heatStep`), `Matrix.tsx` (`matrixCell`) |
| `frontend/src/components/map/canvas.tsx`, `table.tsx`: opening in place, fading what a selection does not touch, the matrix | `packages/ui/src/MapCanvas.tsx`, `Matrix.tsx` |

```
MIT License

Copyright (c) 2024 CodeArchy Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## CodeQL libraries and tests

Source: https://github.com/github/codeql, commit `ccd3eda728b17545911a130c6803d9b93aaed12a`. The CodeQL engine is not part of RepoClew and is not used by it.

| RepoClew | What it is |
| --- | --- |
| `backend/repoclew/intel/library_models.json.gz` | A selection of the library models (`*/ql/lib/**/*.model.json` and `*.model.yml`) for Java, Go, C#, Swift, C, C++ and Rust. **Modified:** filtered, merged and converted by `backend/scripts/build_library_models.py` |
| `backend/repoclew/intel/library.py` | The entries for Python and JavaScript, and what calls give back, were written after the models in `python/ql/lib/semmle/python/frameworks` and `javascript/ql/lib/semmle/javascript/frameworks` |
| `backend/evaluation/library_flow/cases.zip` | Test files for the evaluation, unchanged. Not part of the running product |

```
MIT License

Copyright (c) 2006-2025 GitHub, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Libraries

RepoClew is under the Apache License 2.0. The libraries it uses keep their own licences; they are installed from their package registries, not copied into this repository. On 25 December 2026 all of them were under MIT, BSD, Apache-2.0, ISC, MPL-2.0, PSF, OFL-1.1 (the fonts) or similar terms, with two that have more conditions:

- **psycopg** (LGPL-3.0), needed only with PostgreSQL, is used unmodified as a separate library.
- **sharp / libvips** (LGPL-3.0-or-later) can be installed as an optional build tool of Next.js. It is not part of the built interface.

A container image contains these libraries, so their licence files must stay in it.

### Fonts

Bundled from the `@fontsource-variable` packages and served by RepoClew itself, each under the SIL Open Font License 1.1:

| Font | Used for | Copyright |
| --- | --- | --- |
| Atkinson Hyperlegible Next | Interface text | The Atkinson Hyperlegible Next Project Authors (Braille Institute) |
| Bricolage Grotesque | Headings and the wordmark | The Bricolage Grotesque Project Authors |
| JetBrains Mono | Code | The JetBrains Mono Project Authors |

The wordmark in `frontend/src/components/ui/logo.tsx` is the outline of the name set in Bricolage Grotesque. The logo, the app icons and the icons for places were drawn for RepoClew.

## Studied, but not used

GitNexus (PolyForm Noncommercial) and the enterprise parts of Sourcegraph may not be used in a product like this. Their ideas were described in general terms; nothing was copied or adapted from their code, and those who wrote RepoClew's counterparts had no access to it.
