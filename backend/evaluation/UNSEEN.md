# Accuracy on repositories that the engine had never seen

These figures are not rewritten by a program. After this run the repositories count as seen: later figures on them say nothing about unknown code.

## The figures to quote

Measured once on 2026-12-25 with engine 2026.12.21 on eleven public repositories, one per language, that no engine had read before. The rules were written first (`RESERVE_PROTOCOL.md`). No language model was used. Brackets give 95% Wilson limits. "Proven" means that the lower limit reaches 95%.

### Is a verified call right?

| Language | Right | Limits | Conclusion |
| --- | --- | --- | --- |
| C++ | 573 of 585 (97.9%) | 96 to 99% | proven |
| Go | 48 of 49 (98.0%) | 89 to 100% | too few cases to say |
| C# | 22 of 22 | 85 to 100% | too few cases to say |
| Rust | 22 of 22 | 85 to 100% | too few cases to say |
| Ruby | 31 of 31 | 89 to 100% | too few cases to say |
| PHP | 37 of 37 | 91 to 100% | too few cases to say |
| Python | 48 of 48 | 93 to 100% | too few cases to say |
| C | 113 of 113 | 97 to 100% | proven |
| JavaScript | 270 of 270 | 99 to 100% | proven |
| Java | 672 of 672 | 99 to 100% | proven |
| TypeScript | 6909 of 6909 | 100% | proven |

### Shown as certain, but wrong

| What | Wrong |
| --- | --- |
| Python: web addresses (Flask, blueprint imported inside the application factory) | 17 of 35 |
| Go: a guard named for a route that it does not protect | 1 of the 2 checked for this |
| Go: calls | 1 of 49 |
| C++: calls | 12 of 585 |

All other verified calls, imports, base classes and web addresses that could be judged were right.

### How many calls are found?

| Language | Found | Limits |
| --- | --- | --- |
| C | 113 of 211 (53.6%) | 47 to 60% |
| C++ | 838 of 1409 (59.5%) | 57 to 62% |
| Rust | 22 of 33 (66.7%) | 50 to 80% |
| JavaScript | 239 of 295 (81.0%) | 76 to 85% |
| C# | 33 of 40 (82.5%) | 68 to 91% |
| Go | 52 of 61 (85.2%) | 74 to 92% |
| TypeScript | 6865 of 7666 (89.6%) | 89 to 90% |
| Ruby | 47 of 52 (90.4%) | 79 to 96% |
| PHP | 38 of 42 (90.5%) | 78 to 96% |
| Java | 750 of 776 (96.6%) | 95 to 98% |
| Python | 75 of 75 (100%) | 95 to 100% |

### Inferred calls

Rust 0 of 1, C++ 287 of 560 (51.2%), Ruby 15 of 22 (68.2%), Java 265 of 285 (93.0%), C# 16 of 17, PHP 1 of 1, Python 4 of 4, Go 5 of 5, TypeScript 10 of 10.

### Web addresses, base classes, functions

| Measure | Result |
| --- | --- |
| C#: web addresses found (built by reflection at start) | 0 of 5 |
| Python: web addresses found | 18 of 35 (51.4%) |
| Rust, Go, JavaScript: web addresses found | 2 of 2, 22 of 22 (all marked uncertain), 102 of 102 |
| C++: base classes found | 88 of 113 (77.9%) |
| PHP: base classes found | 36 of 40 (90.0%) |
| Python, C#, TypeScript, Java, Ruby: base classes found | 3 of 3, 19 of 19, 24 of 24, 49 of 49, 143 of 143 |
| JavaScript: functions found | 87 of 91 (95.6%; 89 to 98%) |
| C: functions found | not measured on its own; functions declared through a macro are not recognised |

### Questions

| Measure | Result | Limits |
| --- | --- | --- |
| Several steps: steps of the chain named | 8 of 22 (36.4%) | 20 to 57% |
| Several steps: right code cited | 4 of 8 | 22 to 78% |
| One answer: right code cited | 11 of 18 (61.1%) | 39 to 80% |
| One answer: right code among the first 5 results | 10 of 18 (55.6%) | 34 to 75% |
| Unanswerable questions declined | 29 of 29 | 88 to 100% |
| Citations that exist | 130 of 130 | 97 to 100% |
| Citations that contain what they are cited for | 118 of 118 | 97 to 100% |

### Corrections after the run

Nothing was run again and no label file was changed. These judgements were corrected after reading the source; the uncorrected figures are given so that everybody can see the effect.

| Correction | Judgements | Before | After |
| --- | --- | --- | --- |
| Go: imports of the root package were missing from the truth | 315 | 115 of 430 right | 430 of 430 |
| C++: base classes behind an export macro were missing from the truth | 79, and the list of base classes was made again | 9 of 88 right; 9 of 11 found | 88 of 88; 88 of 113 |
| C: includes whose folder only the build settles are not judged | 75 | 0 of 75 right (inferred) | not judged |
| Java: `import a.b.*` was missing from the truth | 33 | 0 of 33 right (inferred) | 33 of 33 |
| TypeScript: workspace packages and `typeof import(...)` | 22 | 5339 of 5361 right | 5361 of 5361 |
| C++: a call shown at the declaration of the same function, or a constructor shown as its class | 12 | 561 of 585 right | 573 of 585 |
| Java: overloads on types that are generated at build time, chosen wrongly by the truth | 4 | 668 of 672 right | 672 of 672 |
| A cited string shortened with an ellipsis | 1 | 117 of 118 | 118 of 118 |
| PHP: a template that names a web asset is not an import | 1 | 0 of 1 (inferred) | not judged |

One reviewer made and corrected all of this. Settings, data access, events, trace, behaviour, impact, compare, lifecycle and explanations were not measured on unseen code.

## The repositories

| Language | Repository | Commit |
| --- | --- | --- |
| TypeScript | umami-software/umami | `71b7be542490` |
| JavaScript | sahat/hackathon-starter | `23512af14bfe` |
| Java | spring-petclinic/spring-petclinic-rest | `476026ae8bc5` |
| Go | benbjohnson/wtf | `05bc90c940d5` |
| C# | jasontaylordev/CleanArchitecture | `daf46a6d250f` |
| PHP | laravelio/laravel.io | `cb857dee86b2` |
| Ruby | rubyforgood/human-essentials | `e0d407eda3c2` |
| Rust | svenstaro/miniserve | `5a3544d0b4c6` |
| C | DaveGamble/cJSON | `6d9f2443ab07` |
| C++ | gabime/spdlog | `c8143c8df9ba` |
| Python | miguelgrinberg/microblog | `a975ef648643` |

## Changed afterwards

Engine 2026.12.22 corrects these causes. It was not measured again on unknown code, so the figures above stay as they are.

- Python: a router that is made in one file and used in another keeps its prefix (17 of 35 addresses were wrong).
- Go: middleware belongs to the block in which its router was declared. Calls such as `(&T{}).Run()`.
- C: functions whose return type stands inside a macro, such as `PET_PUBLIC(int) feed(int a)`.
- TypeScript: functions that an exported object lists, also after `const { find } = db`.
- C#: extension methods, when the type of the value is known.
