# Release checklist

A box is ticked only with evidence: a test, a measurement or a recorded check. The five stages are different things.

| Stage | Meaning | Reached |
| --- | --- | --- |
| Development complete | Everything planned for this release is implemented and connected | No |
| Locally verified | All suites pass on one commit-like state, and the main journeys were used in a browser | Yes, 26 December 2026, engine 2026.12.28, in CI as well |
| Release candidate | Locally verified, evaluated on unseen projects, no known release-blocking fault | Not yet: the open boxes below |
| Deployment-ready | Containers, HTTPS set-up, e-mail, backups and monitoring were tried on a real server | No |
| Production-validated | Real people used it for a time under observation | No |

## Release candidate

### Product
- [ ] A newcomer imports a project and understands one function without help — *open:* walked through by a script in a browser; no person who is new to it has tried it. The script for that is `BEGINNER_TEST.md`
- [x] No visible control without a function, no invented data — about 590 controls pressed on 19 views by a script, 25 December 2026; none without effect. The data shown was not compared with the source control by control
- [x] New analysis views reviewed on real projects in both themes and three widths — 29 views, 3 widths, both themes, 25 December 2026: no accessibility violation, console error or sideways scrolling
- [ ] Errors, empty states, cancelling and slow states were seen and are clear — *open:* all requests and streams reviewed in the code and about 20 faults fixed; ended session, no network and a broken stream were not yet seen in a browser

### Intelligence
- [ ] "Verified" is right at least 95% of the time on unseen projects, for every language claimed in full. The lower confidence limit counts, not the percentage; a language with too few cases is published as "too few cases to say" — *open:* proven for C++, C, JavaScript, Java and TypeScript; for Go, C#, Rust, Ruby, PHP and Python nearly every sample was right, but there were too few
- [x] Results per language and relationship are published, the worst first — `backend/evaluation/UNSEEN.md`
- [ ] Unanswerable questions are declined at least 90% of the time on unseen questions — *open:* 29 of 29 declined; the lower confidence limit is 88%
- [x] Every citation exists and contains what it is cited for — no error in the unseen evaluation

### Scale
- [x] Django, Home Assistant, Kubernetes and VS Code import completely within stated memory — `docs/BENCHMARKS.md`, 25 December 2026
- [x] An update equals a fresh import, on every language tested — 44 rounds of random edits on 11 languages, `evaluation/robustness.py`
- [x] A job killed at any moment ends with the same result — 11 of 11, killed one or two times each
- [x] The interface stays usable with 30,000 files — Home Assistant, 31,890 files, in Chromium: every view opened in about 3 s or less, worst frame while scrolling 29 ms, no errors, 25 December 2026

### Security
- [x] Every route refuses strangers, including the new ones — tests walk over every route of the API description
- [x] One account cannot stop the service for others, including through new routes — four groups of requests, including the newest routes
- [x] Hostile archives and source files are contained — `tests/test_security.py`
- [x] No known vulnerable dependency — `npm audit` and `pip-audit`, 25 December 2026

### Engineering
- [x] All backend suites pass on SQLite and PostgreSQL; interface and browser suites pass — see the numbers and the date in `QUALITY_REPORT.md`
- [x] Migration from the previous schema with data in it — `tests/test_scaling.py`
- [x] Clean installation from the README on this machine — copied to an empty folder and installed as the README says, 25 December 2026
- [x] Backup restored into an empty installation — `tests/test_operations.py`

### Documentation
- [x] Every document describes the code as it is; limits and open faults are listed — 16 documents compared with the code, 25 December 2026

## Before other people use it (deployment-ready)

- [x] Containers built and started, alone and with PostgreSQL, data kept after a restart, backup made — CI
- [x] Linux — all suites, the package and the containers, in CI
- [ ] E-mail for address verification and password reset — *open:* built and tested with a local stand-in; no real mail server was used
- [ ] Package, image and editor extension published — a decision of the owner
- [ ] HTTPS behind a proxy, backups on a schedule, somebody who receives errors
- [ ] Privacy and terms reviewed by a person responsible for them
- [ ] An outside security review

These need accounts, money or decisions that belong to the owner.
