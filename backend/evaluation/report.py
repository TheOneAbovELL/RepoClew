"""Turns results.json into a page a person can read."""

from __future__ import annotations


def pct(m: dict | None) -> str:
    if not m or m["share"] is None:
        return "not measured"
    return f"{m['share'] * 100:.1f}% ({m['good']} of {m['of']}; {m['low'] * 100:.0f} to {m['high'] * 100:.0f}%)"


def write(r: dict) -> str:
    o, c = r["overall"], r["certainty"]
    row = lambda *x: "| " + " | ".join(str(v).replace("|", "\\|") for v in x) + " |"  # noqa: E731
    out = ["# How accurate RepoWeave is", "", "**The figures to quote are in [UNSEEN.md](UNSEEN.md)**: they come from repositories that the engine had never seen. This file measures repositories on which it was improved.", "",
           f"Measured {r['date']} with engine {r['engine']} on {r['system']}, Python {r['python']}, in {r['seconds']:.0f} seconds. No language model was used. Written by `uv run python -m evaluation.run`; every miss is listed in `results.json`.", "",
           "## What these numbers do not show", "",
           "- **One reviewer.** All labels and all judgements by hand were made by one reviewer. Nobody has checked them independently.",
           "- **Not a blind test.** The engine was improved on misses that earlier runs of this evaluation reported. flask, express, gin, ripgrep, spring-petclinic, laravel and the bundled sample are therefore closer to a regression test than to a prediction for a new repository.",
           "- **Only `requests` and `click` were added after those improvements.** They are Python, and only what Python's own rules can settle is checked there. They are not fully unseen any more: samples of the engine's guesses were drawn from them too, and what was wrong there (some inferred reasons in click) was reported and restricted. For the other languages there is no unseen repository.",
           "- **Explanations and hard constructs are regression checks.** Every miss they once showed was reported and fixed, so a full score says that those cases work, not that all others do.",
           "- **Samples are small** where people had to judge. Read the limits, not only the share.", "",
           "Brackets give the count and the 95% confidence limits (Wilson). Small counts give wide limits: read those first.", "",
           "## Is \"verified\" right?", "", "A relationship shown as verified should be right at least 95% of the time.", "", row("Relationship", "Right"), row("---", "---")]
    names = {"verified": "All verified", "inferred": "All inferred", "call verified": "Calls, verified", "call inferred": "Calls, inferred", "import verified": "Imports, verified", "import inferred": "Imports, inferred", "inheritance verified": "Inheritance, verified", "inheritance inferred": "Inheritance, inferred"}
    out += [row(label, pct(c.get(k))) for k, label in names.items() if k in c]
    out += ["", row("Found out of what exists", ""), row("---", "---"), *[row(k.capitalize(), pct(c.get(k))) for k in ("import recall", "call recall", "call recall without decorators", "decorators found", "call recall, verified only") if k in c]]
    out += ["", "A decorator is recorded once, as a reference from the decorated function, and not also as a call made while the file loads. Python's rules make applying it a call, so such a reference counts as having found that call. The row without decorators leaves them out altogether and is not affected by this decision."]
    v = c.get("verified")
    if v:
        verdict = "meets the 95% goal, also at the lower confidence limit" if v["low"] >= 0.95 else "reaches 95% in this sample, but the lower confidence limit is below it" if v["share"] >= 0.95 else "does **not** reach the 95% goal"
        out += ["", f"Verdict: \"verified\" {verdict}."]
    if h := r.get("held out"):
        out += ["", "### Repositories added after the main improvements", "",
                "The misses of the first runs were given to the people who work on the engine, so the numbers above describe data it was improved on. `requests` and `click` were added afterwards and are checked with `ast` only (Python). The one later change that used them concerns inferred reasons, after samples from click showed wrong guesses. Verified calls that Python's rules cannot settle are not in this table: a random 30 of 440 were read by hand with engine 2026.12.2, and all named the right function.", "", row("Measure", "Result"), row("---", "---")]
        out += [row(label, pct(h.get(k))) for k, label in names.items() if k in h] + [row(k.capitalize(), pct(h.get(k))) for k in ("import recall", "call recall", "call recall without decorators", "decorators found")]
    if r.get("reasons"):
        out += ["", "## How good each guess is", "", "Random samples for each reason the interface shows, judged by reading the source after seeing the output (`truth/judged_reasons.json`). For \"may run instead\", right means that the override can really run at that call. The number in brackets is the engine's own confidence.", "",
                row("Reason", "Edges in these repositories", "Right in the sample"), row("---", "---", "---")]
        out += [row(x["reason"], x["edges"], pct(x)) for x in r["reasons"]]
    out += ["", "## By repository", ""]
    for n, x in r["repositories"].items():
        out += [f"### {n}", "", f"{x['files']} files, indexed in {x['index seconds']} s" + (f", commit `{x['commit'][:12]}`" if x["commit"] else ", bundled sample") + ".", "", row("Measure", "Result"), row("---", "---")]
        out += [row(k.capitalize(), m["of"] if k == "calls not judged" else pct(m)) for k, m in x["measures"].items()]
        if x.get("not judged"):
            out += ["", "Not judged: " + "; ".join(f"{k}: {v}" for k, v in x["not judged"].items()) + "."]
        out.append("")
    out += ["## Questions, explanations, languages and updates", "", row("Measure", "Result"), row("---", "---")]
    out += [row(k.capitalize(), pct(m)) for k, m in o.items() if ": " not in k]
    out += [row("Mean reciprocal rank of the first right symbol", f"{r['answers']['mean reciprocal rank']} over {r['answers']['questions']} questions")]
    out += ["", "Explanations by language: " + ", ".join(f"{k.split(': ')[1]} {m['good']}/{m['of']}" for k, m in o.items() if k.startswith("explanations fully right: ")) + ".", ""]
    out += ["## Hard constructs", "", "Expected is the honest answer decided beforehand. The second set (the last 18 rows) was written after the engine had been improved on the first; its two misses were then reported and fixed as well.", "", row("Case", "Relationship", "Expected", "Got", "Verdict"), row(*["---"] * 5)]
    out += [row(x["case"], f"`{x['relationship']}`", x["expected"], x["got"], x["verdict"]) for x in r["hard constructs"]]
    out += ["", "## Method", "",
            "- **Python (flask, requests, click):** the truth comes from Python's own `ast` and `symtable`, run without importing any repository code. It decides a call only when the language rules settle it. Calls on objects of unknown type are counted as not judged, so call precision covers the decidable calls only. A decorator counts as a call, and is matched by any of its lines; how often the engine gives the line that names it is a row of its own. An inferred edge to a subclass's version of a method is not judged.",
            "- **Open calls judged by hand:** a sample of the calls that `ast` could not settle was judged by reading the source, after seeing the output (`truth/judged_sample.json` says which). It measures precision only. An edge to a typing overload of the right function counts as right.",
            "- **express, gin, ripgrep, spring-petclinic, laravel, bookshop:** read by hand (`truth/*.json`, with file and line) before any RepoWeave output was seen. Each listed function has its complete list of calls into the repository, so an extra edge counts as wrong and a missing one as missed. The functions were chosen by hand for their variety, not at random, so the limits describe these functions rather than the whole repository.",
            "- **Laravel** is a skeleton with little code. Its labels mostly test that nothing is claimed.",
            "- **Relationships between a function and itself** (recursion) are left out of recall, and counted for flask under \"recursive calls shown\".",
            "- **Questions** avoid the exact names where possible. \"Hit rate at 5\" uses the meaning search. \"Names in answers that are real\" checks every name in code style against the repository's text.",
            "- **Explanations** are checked with patterns for facts that must appear and statements that would be false. This finds missing facts and clear falsehoods; it does not judge how well a text teaches.",
            "- **Labels:** made by one reviewer; nobody has checked them independently. The same reviewer read a random 30 of the 298 hand-written relationship labels again and changed none. Comparing results with the source led to these corrections, most of which raise the score: one missing ripgrep import, five missing calls in an Express example (the engine had two of them and misses three), three import roots, two explanation checks, and decorators, package `__init__.py` imports, overriding methods and calls through parameters in the checking code.", ""]
    return "\n".join(out)
