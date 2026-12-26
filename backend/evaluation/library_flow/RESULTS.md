# Flows that the tests of CodeQL expect

Measured on 2026-12-25 with `python -m evaluation.library_flow.run --held-out`. The files are divided by a hash of their name. The engine was improved on the other half only; of this half only the figures were looked at.

"Before" is the same engine with everything from `intel/library.py` taken out of the facts, so other changes of that day count in both columns.

| Set | Expected | Found before | Found after | False before | False after |
| --- | --- | --- | --- | --- | --- |
| Python | 102 | 42 | 58 (57%) | 0 | 4 |
| JavaScript | 316 | 38 | 145 (46%) | 0 | 11 |
| Java | 245 | 71 | 157 (64%) | 0 | 0 |
| Go | 64 | 26 | 28 (44%) | 7 | 13 |
| C# | 38 | 2 | 8 (21%) | 0 | 0 |
| Ruby (no library data) | 75 | 32 | 32 (43%) | 2 | 2 |
| Tracing inside Python | 226 | 176 | 176 (78%) | 49 of 89 | 49 of 89 |

- **Expected:** lines marked as an alert. **Found:** a value from outside reaches a sink there, or at most two lines away, and it is not called safe. "Not known" counts as found.
- **False:** lines without a mark for which RepoWeave says that the value becomes part of the text.
- **Tracing:** calls of `SINK` that `SOURCE` must reach, and calls that it must not reach.
- The cases are small programs made to be hard, and they come from the same project as the library data for Java, Go and C#. The figures say how the engine changes, not how often it is right on ordinary code.
- Lines about which CodeQL itself is said to be wrong are left out.
