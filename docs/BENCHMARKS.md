# Benchmarks

## Small and medium repositories, 24 December 2026, engine 2026.12.5

Measured on 24 December 2026 with `backend/scripts/benchmark.py`: AMD Ryzen 5 7530U, 16 GB, Windows 11, SQLite, one user, one run. Response times are medians of three to five requests through the complete application, without network.

| Repository | Files | Lines | Import | Import again | Peak memory | Explain | Impact | First question | Next question |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| spring-petclinic | 123 | 27,759 | 1.7 s | 0.8 s | 293 MB | 28 ms | 26 ms | 68 ms | 45 ms |
| express | 215 | 27,354 | 2.4 s | 1.0 s | 223 MB | 25 ms | – | 57 ms | 39 ms |
| gin | 128 | 30,842 | 2.8 s | 1.2 s | 231 MB | 27 ms | 25 ms | 156 ms | 67 ms |
| flask | 229 | 34,690 | 3.0 s | 1.4 s | 171 MB | 28 ms | 26 ms | 309 ms | 60 ms |
| ripgrep | 221 | 78,815 | 4.3 s | 2.4 s | 367 MB | 35 ms | 43 ms | 371 ms | 51 ms |
| django | 5,718 | 1,125,970 | 48 s | 37 s | 602 MB | 188 ms | 385 ms | 3.1 s | 197 ms |

"Import again" is an update with identical contents. Memory is that of all processes and includes what earlier imports in the same run left behind.

Under attack from one account with 12 threads, another account's explanations took 125 ms instead of 51 ms (median), and none failed.


## Large repositories, engine 2026.12.22, 25 December 2026

One run each on the same laptop while other programs were open (AMD Ryzen 5 7530U, 16 GB, Windows 11, SQLite).

| | Django | Home Assistant | Kubernetes | VS Code |
| --- | --- | --- | --- | --- |
| Files, lines | 5,718; 1.1 M | 31,890; 7.5 M | 25,728; 5.6 M | 21,409; 7.1 M |
| Relationships | 142,835 | 1,007,679 | 991,094 | 1,665,658 |
| Complete import | 51 s | 344 s | 277 s | 558 s |
| Files readable after | 2.9 s | 13.7 s | 12.7 s | 15.7 s |
| Update, nothing changed | 12.5 s | 88 s | 80 s | 128 s |
| Update, one file changed | 12.8 s | not measured | 81 s | 129 s |
| Peak memory in use, import | 413 MB | 1,362 MB | 1,182 MB | 2,005 MB |
| Peak memory in use, update | 503 MB | 1,624 MB | 1,405 MB | 2,266 MB |
| Database | 48 MB | 340 MB | 302 MB | 549 MB |

Kubernetes and VS Code were measured with 4 to 5 GB free. Kubernetes leaves out 5,299 vendored files. A Go or TypeScript project of this size needs about 2.5 GB for RepoWeave alone.

The overview step was made faster afterwards. Kubernetes measured again: import 270 s, update with nothing changed 66 s instead of 80 s, same contents. The other columns were not repeated.

**Updates, later the same day.** The search index now carries unchanged symbols over, and the overview and the matching of requests ask less often. One changed file, single runs: Kubernetes 48 s instead of 81 s, Django 10.2 s instead of 12.8 s. In Kubernetes the overview takes 6 s instead of 26 s and the search index 5 s instead of 19 s; linking (17 s) and reading (8 s) are the largest parts left. A faster check of file names came after these measurements. Home Assistant and VS Code were not measured again.

Compared with the day before, Django has about 20% more relationships, because imports of packages by name are followed now; that explains the larger database and the higher memory for linking.

## Large repositories, second phase, 24 December 2026

Provisional: single runs on a shared, busy laptop (AMD Ryzen 5 7530U as Windows reports it, 16 GB, Windows 11, SQLite). They will be repeated on the release state.

| | Django before | Django now | Home Assistant before | Home Assistant now |
| --- | --- | --- | --- | --- |
| Files, lines | 5,718; 1.1 M | same | 31,890; 7.5 M | same |
| Complete import | 97 s | 46.5 s | stopped for memory | 331 s |
| Files readable after | the end | 4.2 s | – | 17 s |
| One file changed | 84.5 s | 14.7 s | – | 105 s |
| Peak memory | 533 MB | 382 MB | more than 1,953 MB | 1,098 MB |
| Database | 38 MB | 37 MB | – | 270 MB |

"Before" is the state at the start of the second phase on the same busy machine, which is why Django is slower there than in the table above.

Kubernetes and VS Code could not be completed that day for lack of free memory; they were on 25 December, see above.
