# Test ids

Every main control has a stable `data-testid`. Anything else should be found by role and name.
Pages end in `/` in the static export (`/login/`); requests without it are redirected.

## Everywhere
| Id | What it is |
| --- | --- |
| `theme-toggle` | Switches system, light and dark |
| `toast` | One message (`data-kind`: `info`, `success`, `error`) |
| `error-state`, `error-retry` | A failed request and its retry button |
| `empty-state` | A designed empty state |
| `confirm-dialog`, `confirm-input`, `confirm-ok`, `confirm-cancel` | Confirmation before something is removed |

## Public pages
| Id | What it is |
| --- | --- |
| `landing-cta-register`, `landing-cta-login` | Main links of the landing page |
| `landing-preview` | The interactive preview, `landing-preview-line` (`data-line`), `landing-preview-level-<level>` |
| `language-table`, `language-more` | Language support, and the button that shows every language |
| `auth-name`, `auth-email`, `auth-password`, `auth-submit`, `auth-error` | Sign in and register forms |

## Signed-in frame
| Id | What it is |
| --- | --- |
| `app-nav` | Top bar |
| `nav-overview`, `nav-workspace`, `nav-architecture`, `nav-learn`, `nav-docs` | Pages of the open repository |
| `open-palette`, `palette`, `palette-input`, `palette-item` | Command palette (ctrl/cmd-K) |
| `shortcut-help` | Shortcut dialog (?) |
| `account-menu`, `account-settings`, `sign-out` | Account menu |

## Dashboard and projects (`/app/`)
| Id | What it is |
| --- | --- |
| `new-project`, `project-name`, `project-description`, `project-save` | Create or rename a project |
| `project` (`data-project-id`), `project-menu`, `project-rename`, `project-delete`, `project-import` | One project |
| `repo-row` (`data-repo-id`) | One repository |
| `add-repository` | Opens the import page |

## Import (`/app/import/?project=ID`)
| Id | What it is |
| --- | --- |
| `import-project` | Which project it goes to |
| `import-tab-zip`, `import-tab-github`, `import-tab-folder`, `import-tab-sample` | Sources |
| `import-zip-input`, `import-folder-input` | File inputs (can be set directly) |
| `import-github-input`, `import-github-branch` | GitHub address and branch |
| `import-left-out` | What was left out of a folder |
| `import-sample` | Dashboard shortcut to the sample, shown while there are no repositories |
| `import-index`, `import-scip-input`, `import-scip-root` | An optional compiler index, folded away |
| `import-submit` | Starts the import of the chosen source |
| `import-error` | Reason a source was refused |

## Overview (`/app/repo/?repo=ID`)
| Id | What it is |
| --- | --- |
| `index-progress` (`data-status`, `data-stage`), `index-error`, `index-retry` | Indexing |
| `index-message` | What the server says about the current stage |
| `index-stuck` | Shown after 20 s without a worker |
| `index-cancel` | Stops the import; a first import asks first (`confirm-dialog`) |
| `index-cancelled` | A stopped import; `index-retry` starts it again |
| `discover`, `discover-question` (`data-lead`: `start`, `flow`, `behaviour`, `impact`, `data`), `discover-hide` | First questions, made from the repository |
| `repo-compiler-index`, `index-problem` | What a compiler index changed, or why it was not used |
| `repo-trust` | What the answers rest on and what cannot be known |
| `index-open-files` | Opens the workspace while connections are still being worked out |
| `repo-lifecycle` | What happens when the program starts |
| `repo-coverage` | Files that were left out or not analysed, `coverage-group` (`data-kind`) |
| `compare-latest`, `version-compare` (`data-version`) | Open the comparison: after an update, and from the list of versions |
| `repo-modules` | Parts of the repository, each opens a summary |
| `repo-title`, `repo-about`, `repo-structure` | What it is |
| `repo-system`, `system-node`, `repo-layers` | The layers of the system with the links between them, and how the lines of code divide among them |
| `repo-flows`, `flow-item` (`data-kind`) | What the program does: its main flows. Also in the Execution flow view and the workspace |
| `repo-key-files`, `repo-languages`, `repo-versions` | Sections |
| `repo-observations`, `arch-observations` | Findings about the structure, with evidence |
| `repo-summary` | Drill-down through repository, folder, file and symbol |
| `repo-sync` (GitHub), `repo-update`, `repo-update-input` (ZIP file or folder), `repo-menu`, `repo-rename`, `repo-delete`, `repo-update-index` with `update-scip-input` and `update-scip-next` | Management |
| `ai-switch` | Permission to send code to the AI provider |
| `ai-accept` | Confirms that permission |

## Compare two versions (`/app/compare/?repo=ID&from=1&to=2`)
Without numbers the last two versions are compared.
| Id | What it is |
| --- | --- |
| `compare` (`data-from`, `data-to`) | The page once the answer is there |
| `compare-from`, `compare-to` | The two versions |
| `compare-none` | There is nothing to compare yet |
| `compare-risks`, `compare-risk` (`data-level`) | What is worth checking |
| `compare-symbols`, `compare-symbol` (`data-change`: `added`, `removed`, `signature`, `body`, `moved`) | Functions and types, with before and after |
| `compare-files`, `compare-endpoints`, `compare-dependencies`, `compare-affected`, `compare-tests` | Other sections, shown when they hold something |

## Workspace (`/app/workspace/?repo=ID&path=P&line=N&end=M`)
| Id | What it is |
| --- | --- |
| `workspace` | The page (`data-path`: open file) |
| `pane-switch-files`, `pane-switch-code`, `pane-switch-explain` | Bottom bar on phones |
| `side-files`, `side-search`, `side-outline`, `side-recent` | Tabs of the left panel |
| `tree`, `tree-filter`, `tree-item` (`data-path`) | File tree |
| `search-input`, `search-mode-<all|text|symbols|files|meaning>`, `search-result` | Repository search |
| `tree-not-analysed`, `file-not-analysed` | A file whose analysis was stopped, in the tree and above the editor |
| `outline-item` (`data-line`) | Symbol in the open file |
| `editor` | Monaco host (`data-ready`) |
| `editor-tab` (`data-path`), `editor-tab-close`, `breadcrumbs` | Tabs and breadcrumbs |
| `level-<beginner|intermediate|advanced|deep>` | Explanation level |
| `tab-explain`, `tab-context`, `tab-flow`, `tab-dependencies`, `tab-learn`, `tab-ask` | Right panel |
| `explain-panel` (`data-level`, `data-start`, `data-end`), `explain-simple`, `explain-line` (`data-start`), `explain-engine` | Explanation |
| `scope` (`data-level`), `scope-<line|function|class|file|folder|system>` | What the right side talks about, from the line to the whole system |
| `first-steps`, `first-steps-explain` | A hint above the explanation of a whole file, until it was used or closed |
| `explain-view-words`, `explain-view-behaviour` | The two halves of the Explain tab |
| `behaviour-panel` (`data-symbol-id`) | What a function or class does: `behaviour-guards`, `behaviour-effects`, `behaviour-errors`, `behaviour-requires`, `behaviour-ensures`, `behaviour-changes`, `behaviour-tests`, and for classes `behaviour-fields`, `behaviour-composition`, `behaviour-implementations`, `behaviour-created-by`, `behaviour-lifecycle`. Shown when they hold something |
| `explain-whole-file`, `explain-widen`, `explain-cursor-line`, `explain-cursor-symbol` | Change what is explained |
| `context-panel`, `flow-panel`, `dependencies-panel` | Other tabs |
| `flow-part-<calls|inside|values>` | Parts of the Execution flow tab. `control-flow` is in `inside`, `data-flow` and `trace-panel` are in `values`. A part with nothing to show has `aria-disabled` and says why |
| `flow-step` (`data-state`: `established`, `possible`, `framework`), `flow-condition` | One call in the execution flow, and when it happens |
| `flow-guards`, `flow-response`, `flow-errors`, `flow-later` | What runs before, the answer, errors that leave, and later work |
| `value-name`, `value-view-<here|forward|backward>` | The variable, and how far it is followed |
| `trace-panel` (`data-name`, `data-direction`), `trace-step` (`data-path`, `data-line`, `data-current`) | A value followed through functions |
| `trace-ends` | Where the value ends up, or where it began |
| `trace-bar`, `trace-next`, `trace-prev`, `trace-stop` | Steps through the trace, above the code |
| `address` (`data-certainty`) | A web address, wherever one is shown |
| `part-of` | “Step 5 of 15 in”: the flows that a function belongs to |
| `links-part-<uses|change|needs>` | Parts of the Dependencies tab. `references` is in `uses`, `impact` is in `change` |
| `references` (`data-name`), `references-file` (`data-path`), `use`, `mention` (`data-line`), `peek` | Uses file by file, and apart from them the places that only contain the word. Arrow keys walk, Space peeks, Enter opens |
| `references-filter`, `references-kind-<kind>`, `references-release` | Narrow the list down, or go back to the selection |
| `contract-fields` | Fields of an answer and a request, with who reads and sends them |
| `impact-show-pasted`, `pasted`, `pasted-diff`, `pasted-run`, `pasted-result`, `pasted-unknown`, `pasted-calls` | A pasted change in the Change impact view. `impact-risk` can have the level `not known` |
| `unresolved`, `impact-owners` | Calls that could not be tied to a definition, and who owns the affected files |
| `reach`, `reach-open`, `reach-notice`, `reach-path` (`data-verdict`: `part of the text`, `kept apart`, `not known`) | Values from outside. In the workspace `reach-open` loads them |
| `impact`, `impact-risk` (`data-level`), `impact-level-<direct|transitive|possible|uncertain>`, `impact-item` | What a change reaches. The level buttons choose the list |
| `impact-parameters`, `impact-fields`, `impact-contracts`, `impact-configuration`, `impact-data`, `impact-modules`, `impact-tests` | Other parts of the impact, shown when they hold something |
| `nav-back`, `nav-forward`, `trail`, `trail-item` (`data-path`, `data-line`, `aria-current`) | Jumps, and the path of where you came from (shown after the first jump) |
| `symbol-menu`, `symbol-<open|explain|behaviour|flow|uses|change|ask|graph|copy>` | Context menu of any element with `data-symbol` (a name that can be opened) |
| `early-notice` | Files can be read, connections are still being worked out |
| `control-node` (`data-kind`, `data-start`) | One step inside a function |
| `note-input`, `note-save`, `note` | Notes |
| `ask-input`, `ask-send`, `ask-stop`, `ask-new`, `ask-history`, `ask-message` (`data-role`), `ask-plan`, `citation` (`data-path`, `data-start`) | Assistant |

## Architecture, learning, documents, settings
| Id | What it is |
| --- | --- |
| `arch-view-<map|calls|api|data|flow|impact>` (`map` replaces the former `system` and `modules`), `arch-graph`, `arch-node` (in `calls`, `api`, `data`), `arch-list-toggle`, `arch-list`, `arch-detail`, `symbol-search` | Architecture |
| `map-form-<map|table|list>` | The three forms of the map. The list is the first one on a phone |
| `map-node` (`data-key`, `data-kind`, `data-open`, `data-chosen`), `map-row` (`data-key`), `map-cell` | A box, a row of the list, a filled cell of the table. Click chooses, double click or Enter opens, Backspace goes up |
| `map-crumbs`, `map-hidden`, `map-table`, `map-list` | Where you are, links that were left out, and the other forms |
| `arch-detail` with `map-toggle`, `map-into`, `map-connect` | The chosen box: open or close it, look only at it, ask how it is connected |
| `map-link`, `map-evidence`, `map-connecting`, `map-connection` | The chosen link with its lines, choosing the other end, and the way between two parts |
| `relation-key`, `relation-kind` (`data-kind`: `requests`, `calls`, `data`, `shows`, `setup`, `tests`, `types`, `imports`) | The key under every drawing. Pointing at a kind shows it alone, pressing it keeps it so |
| `cable-label` | The words on a line. On the map it opens the evidence |
| `map-overlay`, `impact-on-map`, `compare-on-map` | Changes or affected files drawn onto the map, and the buttons that lead there |
| `arch-count`, `arch-more`, `arch-neighbours` | How much of a large graph is shown, and more of it |
| `flow-show-start`, `flow-show-outside`, `lifecycle` | In the Execution flow view: how the application starts, and values from outside (`reach`) |
| `lesson-link` (`data-key`), `lesson`, `lesson-done`, `quiz-option`, `quiz-result` | Learning |
| `doc-link` (`data-kind`), `doc-generate`, `doc-download`, `doc-content`, `doc-version` | Documents |
| `settings-name`, `settings-save-profile`, `settings-level`, `settings-theme-<system|light|dark>` | Profile and appearance |
| `password-current`, `password-new`, `password-save`, `session`, `session-end` | Security |
| `github-token`, `github-save`, `github-disconnect`, `github-status` | GitHub |
| `assistant-setup`, `assistant-repository`, `assistant-command` | How to connect a coding assistant |
| `usage-table`, `account-delete`, `account-delete-password`, `account-delete-confirm` | Usage and account |
