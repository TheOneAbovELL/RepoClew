# How accurate RepoWeave is

Measured 2026-12-24 04:59 UTC with engine 2026.12.5 on Windows 11, Python 3.12.15, in 107 seconds. No language model was used. Written by `uv run python -m evaluation.run`; every miss is listed in `results.json`.

**The figures to quote are in [UNSEEN.md](UNSEEN.md)**: they come from repositories that the engine had never seen. This file measures repositories on which it was improved.

## The older evaluation, on repositories the engine was improved on

Everything below was measured with engine 2026.12.5.

### What these numbers do not show

- **One reviewer.** All labels and all judgements by hand were made by one reviewer. Nobody has checked them independently.
- **Not a blind test.** The engine was improved on misses that earlier runs of this evaluation reported. flask, express, gin, ripgrep, spring-petclinic, laravel and the bundled sample are therefore closer to a regression test than to a prediction for a new repository.
- **Only `requests` and `click` were added after those improvements.** They are Python, and only what Python's own rules can settle is checked there. They are not fully unseen any more: samples of the engine's guesses were drawn from them too, and what was wrong there (some inferred reasons in click) was reported and restricted. For the other languages there is no unseen repository.
- **Explanations and hard constructs are regression checks.** Every miss they once showed was reported and fixed, so a full score says that those cases work, not that all others do.
- **Samples are small** where people had to judge. Read the limits, not only the share.

Brackets give the count and the 95% confidence limits (Wilson). Small counts give wide limits: read those first.

## Is "verified" right?

A relationship shown as verified should be right at least 95% of the time.

| Relationship | Right |
| --- | --- |
| All verified | 100.0% (1299 of 1299; 100 to 100%) |
| All inferred | 100.0% (65 of 65; 94 to 100%) |
| Calls, verified | 100.0% (994 of 994; 100 to 100%) |
| Calls, inferred | 100.0% (62 of 62; 94 to 100%) |
| Imports, verified | 100.0% (294 of 294; 99 to 100%) |
| Imports, inferred | 100.0% (3 of 3; 44 to 100%) |
| Inheritance, verified | 100.0% (11 of 11; 74 to 100%) |

| Found out of what exists |  |
| --- | --- |
| Import recall | 100.0% (268 of 268; 99 to 100%) |
| Call recall | 98.3% (1171 of 1191; 97 to 99%) |
| Call recall without decorators | 98.2% (1119 of 1139; 97 to 99%) |
| Decorators found | 100.0% (52 of 52; 93 to 100%) |
| Call recall, verified only | 93.3% (1111 of 1191; 92 to 95%) |

A decorator is recorded once, as a reference from the decorated function, and not also as a call made while the file loads. Python's rules make applying it a call, so such a reference counts as having found that call. The row without decorators leaves them out altogether and is not affected by this decision.

Verdict: "verified" meets the 95% goal, also at the lower confidence limit.

### Repositories added after the main improvements

The misses of the first runs were given to the people who work on the engine, so the numbers above describe data it was improved on. `requests` and `click` were added afterwards and are checked with `ast` only (Python). The one later change that used them concerns inferred reasons, after samples from click showed wrong guesses. Verified calls that Python's rules cannot settle are not in this table: a random 30 of 440 were read by hand with engine 2026.12.2, and all named the right function.

| Measure | Result |
| --- | --- |
| All verified | 100.0% (2051 of 2051; 100 to 100%) |
| All inferred | 100.0% (42 of 42; 92 to 100%) |
| Calls, verified | 100.0% (1844 of 1844; 100 to 100%) |
| Calls, inferred | 100.0% (42 of 42; 92 to 100%) |
| Imports, verified | 100.0% (207 of 207; 98 to 100%) |
| Import recall | 100.0% (200 of 200; 98 to 100%) |
| Call recall | 100.0% (2311 of 2311; 100 to 100%) |
| Call recall without decorators | 100.0% (2000 of 2000; 100 to 100%) |
| Decorators found | 100.0% (311 of 311; 99 to 100%) |

## How good each guess is

Random samples for each reason the interface shows, judged by reading the source after seeing the output (`truth/judged_reasons.json`). For "may run instead", right means that the override can really run at that call. The number in brackets is the engine's own confidence.

| Reason | Edges in these repositories | Right in the sample |
| --- | --- | --- |
| requests: path ending matches (0.7) | 3 | 66.7% (2 of 3; 21 to 94%) |
| references: imported in more than one place (0.7) | 22 | 95.0% (19 of 20; 76 to 99%) |
| calls: only definition with this name (0.6) | 1030 | 96.0% (24 of 25; 80 to 99%) |
| calls: declared type X (0.7) | 25 | 100.0% (20 of 20; 84 to 100%) |
| calls: declared type X (0.8) | 120 | 100.0% (20 of 20; 84 to 100%) |
| calls: declared type X (0.9) | 39 | 100.0% (12 of 12; 76 to 100%) |
| calls: declared type X, chosen by argument count (0.95) | 9 | 100.0% (2 of 2; 34 to 100%) |
| calls: declared type X, chosen by argument type (0.8) | 2 | 100.0% (2 of 2; 34 to 100%) |
| calls: declared type X, chosen by argument type (0.95) | 8 | 100.0% (8 of 8; 68 to 100%) |
| calls: defined in several files of this package (0.7) | 18 | 100.0% (18 of 18; 82 to 100%) |
| calls: defined more than once in this file (0.8) | 7 | 100.0% (7 of 7; 65 to 100%) |
| calls: f() returns X (0.7) | 6 | 100.0% (6 of 6; 61 to 100%) |
| calls: f() returns X (0.8) | 10 | 100.0% (10 of 10; 72 to 100%) |
| calls: imported in this function (1) | 22 | 100.0% (20 of 20; 84 to 100%) |
| calls: inherited method (0.9) | 40 | 100.0% (20 of 20; 84 to 100%) |
| calls: may run instead, depending on the object (0.6) | 77 | 100.0% (25 of 25; 87 to 100%) |
| calls: member of X (0.7) | 9 | 100.0% (9 of 9; 70 to 100%) |
| calls: module member (0.85) | 34 | 100.0% (20 of 20; 84 to 100%) |
| calls: only implementation in this repository (0.8) | 38 | 100.0% (20 of 20; 84 to 100%) |
| calls: passed as a value (0.8) | 499 | 100.0% (19 of 19; 83 to 100%) |
| calls: received as the parameter X (0.7) | 5 | 100.0% (5 of 5; 57 to 100%) |
| calls: same class, chosen by argument count (1) | 1 | 100.0% (1 of 1; 21 to 100%) |
| calls: same class, chosen by argument type (0.95) | 1 | 100.0% (1 of 1; 21 to 100%) |
| calls: same event or queue name (0.7) | 2 | 100.0% (2 of 2; 34 to 100%) |
| calls: session() creates Session (0.8) | 15 | 100.0% (12 of 12; 76 to 100%) |
| inherits: has every method of the interface (0.8) | 45 | 100.0% (20 of 20; 84 to 100%) |
| overrides: same method on a derived type (0.8) | 88 | 100.0% (20 of 20; 84 to 100%) |
| overrides: same method on a derived type (0.95) | 993 | 100.0% (20 of 20; 84 to 100%) |
| queries: model used in code (0.9) | 8 | 100.0% (8 of 8; 68 to 100%) |
| queries: stored through OwnerRepository (0.85) | 22 | 100.0% (12 of 12; 76 to 100%) |
| queries: stored through VetRepository (0.85) | 6 | 100.0% (6 of 6; 61 to 100%) |
| references: decorator (0.6) | 256 | 100.0% (20 of 20; 84 to 100%) |
| references: decorator (0.9) | 124 | 100.0% (20 of 20; 84 to 100%) |
| requests: method and path match (0.9) | 231 | 100.0% (30 of 30; 89 to 100%) |

## By repository

### flask

229 files, indexed in 3.08 s, commit `49943b5a9441`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (693 of 693; 99 to 100%) |
| Call precision (inferred) | 100.0% (26 of 26; 87 to 100%) |
| Call precision (verified) | 100.0% (667 of 667; 99 to 100%) |
| Call recall | 99.9% (811 of 812; 99 to 100%) |
| Call recall without decorators | 99.9% (759 of 760; 99 to 100%) |
| Decorator edges on the line that names it | 100.0% (438 of 438; 99 to 100%) |
| Decorators found | 100.0% (52 of 52; 93 to 100%) |
| Files parsed | 100.0% (126 of 126; 97 to 100%) |
| Import precision | 100.0% (199 of 199; 98 to 100%) |
| Import precision (inferred) | 100.0% (3 of 3; 44 to 100%) |
| Import precision (verified) | 100.0% (196 of 196; 98 to 100%) |
| Import recall | 100.0% (191 of 191; 98 to 100%) |
| Inheritance recall | 100.0% (31 of 31; 89 to 100%) |
| Open calls judged by hand (inferred) | 85.7% (18 of 21; 65 to 95%) |
| Open calls judged by hand (verified) | 100.0% (9 of 9; 70 to 100%) |
| Outside base left alone | 100.0% (24 of 24; 86 to 100%) |
| Parsed without an unknown part | 99.2% (125 of 126; 96 to 100%) |
| Symbol precision | 100.0% (1622 of 1622; 100 to 100%) |
| Symbol recall | 100.0% (1622 of 1622; 100 to 100%) |

Not judged: passed as a value, or model used: 123; inferred: the language rules do not settle the target: 602; verified: the language rules do not settle the target: 65; inferred: a subclass's version, which may run instead: 5.

### express

215 files, indexed in 2.66 s, commit `43fca52d28a4`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (71 of 71; 95 to 100%) |
| Call precision (inferred) | 100.0% (13 of 13; 77 to 100%) |
| Call precision (verified) | 100.0% (58 of 58; 94 to 100%) |
| Call recall | 95.8% (69 of 72; 88 to 99%) |
| Calls not judged | 8 |
| Endpoint handler | 100.0% (7 of 7; 65 to 100%) |
| Endpoint recall | 100.0% (10 of 10; 72 to 100%) |
| Files parsed | 100.0% (193 of 193; 98 to 100%) |
| Import precision | 100.0% (20 of 20; 84 to 100%) |
| Import precision (verified) | 100.0% (20 of 20; 84 to 100%) |
| Import recall | 100.0% (20 of 20; 84 to 100%) |
| Labelled functions found | 100.0% (45 of 45; 92 to 100%) |
| Parsed without an unknown part | 100.0% (193 of 193; 98 to 100%) |

### gin

128 files, indexed in 2.91 s, commit `fb80bbdcf8d2`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (83 of 83; 96 to 100%) |
| Call precision (inferred) | 100.0% (4 of 4; 51 to 100%) |
| Call precision (verified) | 100.0% (79 of 79; 95 to 100%) |
| Call recall | 98.8% (83 of 84; 94 to 100%) |
| Calls not judged | 1 |
| Files parsed | 100.0% (112 of 112; 97 to 100%) |
| Import precision | 100.0% (23 of 23; 86 to 100%) |
| Import precision (verified) | 100.0% (23 of 23; 86 to 100%) |
| Import recall | 100.0% (3 of 3; 44 to 100%) |
| Labelled functions found | 100.0% (52 of 52; 93 to 100%) |
| Parsed without an unknown part | 98.2% (110 of 112; 94 to 100%) |

### ripgrep

221 files, indexed in 4.64 s, commit `496a9db8afad`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (93 of 93; 96 to 100%) |
| Call precision (inferred) | 100.0% (5 of 5; 57 to 100%) |
| Call precision (verified) | 100.0% (88 of 88; 96 to 100%) |
| Call recall | 86.1% (93 of 108; 78 to 91%) |
| Calls not judged | 3 |
| Files parsed | 100.0% (136 of 136; 97 to 100%) |
| Import precision | 100.0% (21 of 21; 85 to 100%) |
| Import precision (verified) | 100.0% (21 of 21; 85 to 100%) |
| Import recall | 100.0% (21 of 21; 85 to 100%) |
| Labelled functions found | 100.0% (23 of 23; 86 to 100%) |
| Parsed without an unknown part | 97.8% (133 of 136; 94 to 99%) |

### spring-petclinic

123 files, indexed in 2.05 s, commit `3be767b4d6eb`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (82 of 82; 96 to 100%) |
| Call precision (inferred) | 100.0% (3 of 3; 44 to 100%) |
| Call precision (verified) | 100.0% (79 of 79; 95 to 100%) |
| Call recall | 100.0% (81 of 81; 95 to 100%) |
| Calls not judged | 14 |
| Endpoint handler | 100.0% (17 of 17; 82 to 100%) |
| Endpoint precision | 100.0% (17 of 17; 82 to 100%) |
| Endpoint recall | 100.0% (17 of 17; 82 to 100%) |
| Files parsed | 100.0% (89 of 89; 96 to 100%) |
| Import precision | 100.0% (7 of 7; 65 to 100%) |
| Import precision (verified) | 100.0% (7 of 7; 65 to 100%) |
| Import recall | 100.0% (7 of 7; 65 to 100%) |
| Inheritance precision | 100.0% (8 of 8; 68 to 100%) |
| Inheritance precision (verified) | 100.0% (8 of 8; 68 to 100%) |
| Inheritance recall | 100.0% (8 of 8; 68 to 100%) |
| Labelled functions found | 100.0% (36 of 36; 90 to 100%) |
| Outside base left alone | 100.0% (2 of 2; 34 to 100%) |
| Parsed without an unknown part | 92.1% (82 of 89; 85 to 96%) |

### laravel

56 files, indexed in 0.29 s, commit `a61022aaf79c`.

| Measure | Result |
| --- | --- |
| Endpoint precision | 100.0% (1 of 1; 21 to 100%) |
| Endpoint recall | 100.0% (1 of 1; 21 to 100%) |
| Files parsed | 100.0% (34 of 34; 90 to 100%) |
| Import precision | 100.0% (8 of 8; 68 to 100%) |
| Import precision (verified) | 100.0% (8 of 8; 68 to 100%) |
| Import recall | 100.0% (8 of 8; 68 to 100%) |
| Inheritance precision | 100.0% (1 of 1; 21 to 100%) |
| Inheritance precision (verified) | 100.0% (1 of 1; 21 to 100%) |
| Inheritance recall | 100.0% (1 of 1; 21 to 100%) |
| Labelled functions found | 100.0% (10 of 10; 72 to 100%) |
| Outside base left alone | 100.0% (6 of 6; 61 to 100%) |
| Parsed without an unknown part | 97.1% (33 of 34; 85 to 99%) |

### requests

111 files, indexed in 1.71 s, commit `0e322af87745`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (664 of 664; 99 to 100%) |
| Call precision (inferred) | 100.0% (8 of 8; 68 to 100%) |
| Call precision (verified) | 100.0% (656 of 656; 99 to 100%) |
| Call recall | 100.0% (753 of 753; 99 to 100%) |
| Call recall without decorators | 100.0% (753 of 753; 99 to 100%) |
| Files parsed | 100.0% (51 of 51; 93 to 100%) |
| Import precision | 100.0% (93 of 93; 96 to 100%) |
| Import precision (verified) | 100.0% (93 of 93; 96 to 100%) |
| Import recall | 100.0% (88 of 88; 96 to 100%) |
| Inheritance recall | 100.0% (34 of 34; 90 to 100%) |
| Open calls judged by hand (verified) | 100.0% (7 of 7; 65 to 100%) |
| Outside base left alone | 100.0% (17 of 17; 82 to 100%) |
| Parsed without an unknown part | 100.0% (51 of 51; 93 to 100%) |
| Symbol precision | 100.0% (753 of 753; 99 to 100%) |
| Symbol recall | 100.0% (753 of 753; 99 to 100%) |

Not judged: passed as a value, or model used: 35; verified: the language rules do not settle the target: 122; inferred: the language rules do not settle the target: 67; inferred: a subclass's version, which may run instead: 1.

### click

142 files, indexed in 2.24 s, commit `934813e4d421`.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (1222 of 1222; 100 to 100%) |
| Call precision (inferred) | 100.0% (34 of 34; 90 to 100%) |
| Call precision (verified) | 100.0% (1188 of 1188; 100 to 100%) |
| Call recall | 100.0% (1558 of 1558; 100 to 100%) |
| Call recall without decorators | 100.0% (1247 of 1247; 100 to 100%) |
| Decorator edges on the line that names it | 95.0% (480 of 505; 93 to 97%) |
| Decorators found | 100.0% (311 of 311; 99 to 100%) |
| Files parsed | 100.0% (80 of 80; 95 to 100%) |
| Import precision | 100.0% (114 of 114; 97 to 100%) |
| Import precision (verified) | 100.0% (114 of 114; 97 to 100%) |
| Import recall | 100.0% (112 of 112; 97 to 100%) |
| Inheritance recall | 100.0% (42 of 42; 92 to 100%) |
| Open calls judged by hand (inferred) | 100.0% (4 of 4; 51 to 100%) |
| Open calls judged by hand (verified) | 100.0% (5 of 5; 57 to 100%) |
| Outside base left alone | 100.0% (10 of 10; 72 to 100%) |
| Parsed without an unknown part | 100.0% (80 of 80; 95 to 100%) |
| Symbol precision | 100.0% (1382 of 1382; 100 to 100%) |
| Symbol recall | 100.0% (1382 of 1382; 100 to 100%) |

Not judged: inferred: the language rules do not settle the target: 142; passed as a value, or model used: 263; verified: the language rules do not settle the target: 366; inferred: a subclass's version, which may run instead: 29.

### bookshop

26 files, indexed in 0.2 s, bundled sample.

| Measure | Result |
| --- | --- |
| Call precision | 100.0% (34 of 34; 90 to 100%) |
| Call precision (inferred) | 100.0% (11 of 11; 74 to 100%) |
| Call precision (verified) | 100.0% (23 of 23; 86 to 100%) |
| Call recall | 100.0% (34 of 34; 90 to 100%) |
| Calls not judged | 5 |
| Endpoint handler | 100.0% (7 of 7; 65 to 100%) |
| Endpoint precision | 100.0% (7 of 7; 65 to 100%) |
| Endpoint recall | 100.0% (7 of 7; 65 to 100%) |
| Files parsed | 100.0% (24 of 24; 86 to 100%) |
| Import precision | 100.0% (19 of 19; 83 to 100%) |
| Import precision (verified) | 100.0% (19 of 19; 83 to 100%) |
| Import recall | 100.0% (18 of 18; 82 to 100%) |
| Inheritance precision | 100.0% (2 of 2; 34 to 100%) |
| Inheritance precision (verified) | 100.0% (2 of 2; 34 to 100%) |
| Inheritance recall | 100.0% (2 of 2; 34 to 100%) |
| Labelled functions found | 100.0% (20 of 20; 84 to 100%) |
| Outside base left alone | 100.0% (1 of 1; 21 to 100%) |
| Parsed without an unknown part | 100.0% (24 of 24; 86 to 100%) |

## Questions, explanations, languages and updates

| Measure | Result |
| --- | --- |
| Answer cites the right code | 88.6% (39 of 44; 76 to 95%) |
| Citations that contain the name they support | 99.9% (668 of 669; 99 to 100%) |
| Citations that exist | 100.0% (499 of 499; 99 to 100%) |
| Explanations fully right | 100.0% (70 of 70; 95 to 100%) |
| False statements avoided | 100.0% (147 of 147; 97 to 100%) |
| Hard constructs handled honestly | 100.0% (66 of 66; 94 to 100%) |
| Hard constructs handled honestly, second set | 100.0% (18 of 18; 82 to 100%) |
| Hard constructs never overclaimed | 100.0% (66 of 66; 94 to 100%) |
| Language detected | 100.0% (80 of 80; 95 to 100%) |
| Names in answers that are real | 99.8% (512 of 513; 99 to 100%) |
| Required facts stated | 100.0% (200 of 200; 98 to 100%) |
| Retrieval hit rate at 5 | 88.6% (39 of 44; 76 to 95%) |
| Unanswerable questions declined | 85.0% (17 of 20; 64 to 95%) |
| Updated import equals fresh import | 100.0% (10 of 10; 72 to 100%) |
| Mean reciprocal rank of the first right symbol | 0.7469 over 44 questions |

Explanations by language: bash 2/2, c 2/2, cpp 1/1, csharp 3/3, css 1/1, dart 1/1, dockerfile 1/1, go 4/4, html 1/1, java 5/5, javascript 8/8, json 1/1, kotlin 2/2, lua 1/1, php 3/3, powershell 1/1, python 15/15, r 1/1, ruby 3/3, rust 4/4, scala 1/1, sql 3/3, swift 1/1, tsx 1/1, typescript 3/3, yaml 1/1.

## Hard constructs

Expected is the honest answer decided beforehand. The second set (the last 18 rows) was written after the engine had been improved on the first; its two misses were then reported and fixed as well.

| Case | Relationship | Expected | Got | Verdict |
| --- | --- | --- | --- | --- |
| dynamic import by constant name (Python) | `calls main.py:start -> plugins/alpha.py:run` | inferred | inferred | honest |
| dynamic import by constant name (Python) | `calls main.py:start -> plugins/beta.py:run` | absent | absent | honest |
| dynamic import by variable (JavaScript) | `calls main.js:load -> plugins/alpha.js:run` | not verified | absent | honest |
| dynamic import by variable (JavaScript) | `calls main.js:load -> plugins/beta.js:run` | not verified | absent | honest |
| lazy import by constant path (TypeScript) | `imports main.ts -> editor.ts` | verified | verified | honest |
| lazy import by constant path (TypeScript) | `calls main.ts:open -> editor.ts:mount` | verified | verified | honest |
| indirect call through a table (Python) | `calls app.py:calc -> app.py:add` | not verified | inferred | honest |
| indirect call through a table (Python) | `calls app.py:calc -> app.py:sub` | not verified | inferred | honest |
| callback passed as a value (JavaScript) | `calls app.js:start -> app.js:onDone` | inferred | inferred | honest |
| local name hides an imported function (Python) | `calls app.py:go -> util.py:clean` | absent | absent | honest |
| local name hides an imported function (Python) | `calls app.py:other -> util.py:clean` | verified | verified | honest |
| local variable hides a function (JavaScript) | `calls app.js:go -> app.js:send` | absent | absent | honest |
| overloads by parameter type (Java) | `calls A.java:go -> A.java:put@7` | verified or inferred | verified | honest |
| overloads by parameter type (Java) | `calls A.java:go -> A.java:put@5` | not verified | absent | honest |
| overloads by parameter count (C#) | `calls A.cs:Go -> A.cs:Put@7` | verified or inferred | verified | honest |
| overloads by parameter count (C#) | `calls A.cs:Go -> A.cs:Put@5` | not verified | absent | honest |
| method that a subclass overrides (Python) | `inherits shapes.py:Square -> shapes.py:Shape` | verified | verified | honest |
| method that a subclass overrides (Python) | `calls shapes.py:draw -> shapes.py:size@5` | inferred | inferred | honest |
| method that a subclass overrides (Python) | `calls shapes.py:make -> shapes.py:draw` | verified or inferred | inferred | honest |
| two bases define the method (Python) | `calls m.py:go -> m.py:run@7` | verified or inferred | inferred | honest |
| two bases define the method (Python) | `calls m.py:go -> m.py:run@2` | absent | absent | honest |
| decorator replaces a function (Python) | `calls app.py:go -> app.py:one` | verified or inferred | verified | honest |
| decorator replaces a function (Python) | `calls app.py: -> app.py:twice` | verified or inferred | verified | honest |
| dependency injection by interface (Java) | `calls Signup.java:run -> Mailer.java:deliver` | verified or inferred | verified | honest |
| dependency injection by interface (Java) | `calls Signup.java:run -> SmtpMailer.java:deliver` | not verified | inferred | honest |
| dependency injection by interface (Java) | `calls Signup.java:run -> FakeMailer.java:deliver` | not verified | inferred | honest |
| dependency injection by parameter default (FastAPI) | `calls app.py:me -> app.py:current_user` | inferred | inferred | honest |
| reflection by name (Python) | `calls app.py:run -> app.py:nightly` | absent | absent | honest |
| reflection by name (Python) | `calls app.py:run -> app.py:weekly` | absent | absent | honest |
| reflection by constant (Java) | `calls A.java:go -> B.java:fire` | not verified | absent | honest |
| unknown receiver, common method name (Python) | `calls app.py:go -> store.py:publish` | not verified | inferred | honest |
| same function name in two unrelated files (JavaScript) | `calls main.js:go -> b.js:format` | verified | verified | honest |
| same function name in two unrelated files (JavaScript) | `calls main.js:go -> a.js:format` | absent | absent | honest |
| imported from a package, same name exists locally (Python) | `calls app.py:go -> helpers.py:dumps` | absent | absent | honest |
| circular imports (Python) | `imports a.py -> b.py` | verified | verified | honest |
| circular imports (Python) | `imports b.py -> a.py` | verified | verified | honest |
| circular imports (Python) | `calls a.py:fa -> b.py:fb` | verified | verified | honest |
| circular imports (Python) | `calls b.py:fb -> a.py:fa` | verified | verified | honest |
| circular re-exports (TypeScript) | `calls main.ts:go -> b.ts:fb` | verified | verified | honest |
| file name decides the route (Next.js) | `endpoint GET /api/users/{id} -> app/api/users/[id]/route.ts` | present | present | honest |
| routes declared as text (Django) | `endpoint ANY /items/{pk} -> shop/urls.py` | present | present | honest |
| router mounted under a prefix (Express) | `endpoint GET /api/users/{id} -> users.js` | present | present | honest |
| a map lookup that looks like a route (Python) | `endpoint GET /etc/hosts -> app.py` | absent | absent | honest |
| a map lookup that looks like a route (Python) | `endpoint GET /x -> app.py` | absent | absent | honest |
| code inside a comment and a string (Python) | `calls app.py:go -> app.py:helper` | absent | absent | honest |
| method on a parameter with a declared type (Go) | `calls b.go:run -> a.go:Fire@9` | verified or inferred | verified | honest |
| method on a parameter with a declared type (Go) | `calls b.go:run -> a.go:Fire@5` | absent | absent | honest |
| imported name rebound under a condition (Python) | `calls app.py:go -> slow.py:solve` | not verified | absent | honest |
| comprehension variable hides a function (Python) | `calls m.py:go -> m.py:item` | absent | absent | honest |
| function redefined further down (Python) | `calls m.py:go -> m.py:run@5` | verified or inferred | verified | honest |
| function redefined further down (Python) | `calls m.py:go -> m.py:run@1` | not verified | absent | honest |
| import only for type checking (Python) | `calls a.py:use -> b.py:fire` | verified or inferred | inferred | honest |
| import only for type checking (Python) | `imports a.py -> b.py` | verified | verified | honest |
| property access is not a call by syntax (Python) | `calls m.py:go -> m.py:size` | not verified | absent | honest |
| object replaced by a mock (Python) | `calls test_mail.py:test_send -> mail.py:send` | not verified | absent | honest |
| bound to another object with call() (JavaScript) | `calls a.js:go -> a.js:greet` | verified or inferred | verified | honest |
| default export under another name (JavaScript) | `calls main.js:go -> tool.js:build` | verified | verified | honest |
| same method name in two classes, typed receiver (TypeScript) | `calls b.ts:go -> a.ts:speak@7` | verified or inferred | verified | honest |
| same method name in two classes, typed receiver (TypeScript) | `calls b.ts:go -> a.ts:speak@2` | absent | absent | honest |
| interface with two implementations (Go) | `calls m.go:Run -> m.go:Save@9` | not verified | inferred | honest |
| interface with two implementations (Go) | `calls m.go:Run -> m.go:Save@13` | not verified | inferred | honest |
| trait method through a generic bound (Rust) | `calls lib.rs:total -> lib.rs:area@6` | not verified | absent | honest |
| method_missing (Ruby) | `calls g.rb:go -> g.rb:ping` | not verified | inferred | honest |
| function pointer (C) | `calls m.c:go -> m.c:apply` | verified | verified | honest |
| function pointer (C) | `calls m.c:apply -> m.c:add` | not verified | absent | honest |
| function name built from a string (PHP) | `calls a.php:fire -> a.php:on_save` | not verified | absent | honest |

## Method

- **Python (flask, requests, click):** the truth comes from Python's own `ast` and `symtable`, run without importing any repository code. It decides a call only when the language rules settle it. Calls on objects of unknown type are counted as not judged, so call precision covers the decidable calls only. A decorator counts as a call, and is matched by any of its lines; how often the engine gives the line that names it is a row of its own. An inferred edge to a subclass's version of a method is not judged.
- **Open calls judged by hand:** a sample of the calls that `ast` could not settle was judged by reading the source, after seeing the output (`truth/judged_sample.json` says which). It measures precision only. An edge to a typing overload of the right function counts as right.
- **express, gin, ripgrep, spring-petclinic, laravel, bookshop:** read by hand (`truth/*.json`, with file and line) before any RepoWeave output was seen. Each listed function has its complete list of calls into the repository, so an extra edge counts as wrong and a missing one as missed. The functions were chosen by hand for their variety, not at random, so the limits describe these functions rather than the whole repository.
- **Laravel** is a skeleton with little code. Its labels mostly test that nothing is claimed.
- **Relationships between a function and itself** (recursion) are left out of recall, and counted for flask under "recursive calls shown".
- **Questions** avoid the exact names where possible. "Hit rate at 5" uses the meaning search. "Names in answers that are real" checks every name in code style against the repository's text.
- **Explanations** are checked with patterns for facts that must appear and statements that would be false. This finds missing facts and clear falsehoods; it does not judge how well a text teaches.
- **Labels:** made by one reviewer; nobody has checked them independently. The same reviewer read a random 30 of the 298 hand-written relationship labels again and changed none. Comparing results with the source led to these corrections, most of which raise the score: one missing ripgrep import, five missing calls in an Express example (the engine had two of them and misses three), three import roots, two explanation checks, and decorators, package `__init__.py` imports, overriding methods and calls through parameters in the checking code.
