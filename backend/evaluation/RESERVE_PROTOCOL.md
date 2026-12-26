# How the final figures are measured

Written on 2026-12-25, before any engine was run on the reserve. It is not changed after the run.

## The data

Eleven public repositories, one each for TypeScript, JavaScript, Java, Go, C#, PHP, Ruby, Rust, C, C++ and Python, pinned by commit. No engine has read them and nobody but the evaluator knows which they are. They are run once, on the frozen release engine, with `python -m evaluation.unseen`. Results are published as they come out, worst language first. A failed language has its claim lowered; it is not repaired and run again under the same name.

## Truth and sample sizes

| Language | Source of truth for calls | Size |
| --- | --- | --- |
| TypeScript, JavaScript | TypeScript compiler | every call it resolves inside the repository |
| Java | javac, without annotation processing | every call it resolves inside the repository |
| C, C++ | gcc call graphs of the files that compile here | every named call in those files |
| Python | `ast` and Python's own rules | every call these settle |
| Go | hand labels | 30 random functions, 61 calls; 22 routes |
| Rust | hand labels | 35 random functions, 33 calls; 2 routes |
| C# | hand labels | 35 random functions, 40 calls; 5 routes |
| PHP | hand labels | 30 random functions, 42 calls |
| Ruby | hand labels | 28 random functions, 52 calls |

Also: all routes of the JavaScript and Python repositories (102 and 35), imports in Go, PHP, C and C++ by path rules, and base classes in C#, PHP, Ruby and C++.
**The hand-labelled samples stay small.** With every shown call right, about 73 judged calls are needed before the lower limit reaches 95%. Go, Rust, C#, PHP and Ruby will not reach that, so for them the result can only be "too few cases to say" or "failed", never "proven".
Questions: 18 with one answer, 8 that need several steps, 29 that cannot be answered. A share of 90% is proven only when the lower limit reaches it; 29 of 29 gives a lower limit of 88%.
Not covered by the reserve: explanations, guards beyond a few, data access, events, settings, trace, behaviour, impact, compare and lifecycle. Figures for those come from the first eleven repositories and are labelled "seen".

## What counts as right

- **Call found:** the engine links the caller, or its file, to the definition. Counted once per caller and target. A constructor may be shown as its class, a call through an interface as the implementation.
- **Call right:** the shown target is the one the truth names. Calls the truth leaves open are not counted.
- **Route right:** method and full address agree. Names of parameters do not matter; capitals do not matter in ASP.NET.
- **Certain but wrong:** a false statement shown as verified. Reported on its own, per kind and language. A wrong address marked as uncertain counts as a miss, not here.
- All shares carry 95% Wilson limits.

## Thresholds

- "Verified" is right at least 95% of the time, for every language claimed in full: the lower limit must reach 95% to say "proven", the share alone only allows "measured".
- Unanswerable questions declined at least 90%: 29 new questions, written before the run.
- Every citation exists and contains what it is cited for: one failure fails it.

## Known weaknesses of the method

One reviewer. On 17 random functions the hand labels agreed with the compilers on 37 of 38 calls. The judge itself had faults that were found by reading its misses in the source; on the reserve the same reading is allowed, but every correction of the judge or of a label is listed with the results.

## Changes since this was written, all before any engine read the reserve

- The Ruby repository was replaced: the first choice had only 19 functions. No engine had read either of them.
- Labels for five languages were enlarged, and the questions were added.
- The refusal "The program itself has nothing about ..." at the start of an answer counts as declined. The old pattern did not know that wording.
- So does "Nothing that clearly deals with ...".
- A JavaScript name that the compiler only follows to a re-export (`exports.a = require(...)`) is no longer judged.
- Page addresses in route groups, and guards whose handler is a class in another file, are read correctly.
