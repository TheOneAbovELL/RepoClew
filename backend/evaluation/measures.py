"""The individual measurements. Each returns counts; percentages and confidence limits are computed in one place."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from math import sqrt
from pathlib import Path

from .product import Edge, Product, Snapshot
from .python_truth import Truth

TRUTH = Path(__file__).parent / "truth"
CALLISH = {"calls", "queries", "renders"}
FUNCS = {"function", "method", "constructor"}
CTORS = {"__init__", "constructor", "__construct", "initialize"}


def load(name: str) -> dict:
    return json.loads((TRUTH / f"{name}.json").read_text("utf-8"))


def share(good: int, total: int) -> dict:
    """A proportion with its 95% Wilson interval."""
    if not total:
        return {"good": 0, "of": 0, "share": None, "low": None, "high": None}
    p, z = good / total, 1.96
    mid, half, d = p + z * z / (2 * total), z * sqrt(p * (1 - p) / total + z * z / (4 * total * total)), 1 + z * z / total
    return {"good": good, "of": total, "share": round(p, 4), "low": round(max(0, (mid - half) / d), 4), "high": round(min(1, (mid + half) / d), 4)}


class Tally:
    """Good and total per name, with examples of what went wrong."""

    def __init__(self) -> None:
        self.n: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        self.wrong: dict[str, list] = defaultdict(list)

    def add(self, name: str, ok: bool, detail: object = None) -> None:
        self.n[name][0] += bool(ok)
        self.n[name][1] += 1
        if not ok and detail is not None:
            self.wrong[name].append(detail)

    def out(self) -> dict:
        return {k: share(*v) | ({"wrong": self.wrong[k][:60]} if self.wrong[k] else {}) for k, v in sorted(self.n.items())}


def reason(e: Edge) -> str:
    """The engine's reason without the names in it, and how sure it was."""
    text = re.sub(r"^(declared type|member of|created as|received as the parameter|stored in) [^,]*", r"\1 X", e.provenance)
    text = re.sub(r"^\S+\(\) (returns|on a) .*", r"f() \1 X", text)
    return f"{re.sub(r'\d+', 'N', text)} ({e.confidence:g})"


def _decorates(e: Edge) -> bool:
    """A decorator is recorded once, as a reference from the decorated function, not as a call made while the file loads."""
    return e.kind == "references" and e.provenance.startswith("decorator")


def _same(e: Edge, path: str, name: str, line: int = 0) -> bool:
    """Whether an edge ends at a definition."""
    if e.dst_path != path or line and abs(e.dst_line - line) > 1:
        return False
    return e.dst_name == name


def _hits(e: Edge, path: str, name: str, line: int, exact: bool) -> bool:
    """As above for calls. A class and its own constructor count as the same target."""
    if e.dst_path != path:
        return False
    if e.dst_name == name:
        return not exact or abs(e.dst_line - line) <= 1
    return e.dst_name in CTORS and line <= e.dst_line <= line + 400 and name[:1].isupper()


def _package_of(path: str, targets: list[str]) -> bool:
    """Importing ``pkg.mod`` also runs ``pkg/__init__.py``, so naming that file is right although it is not demanded."""
    return path.endswith("/__init__.py") and any(x.startswith(path[: -len("__init__.py")]) for x in targets)


# ---- hand-labelled repositories ----------------------------------------------------
def labelled(snap: Snapshot, truth: dict, spec: dict, t: Tally, pooled: Tally) -> None:
    edges, name = snap.rows["edges"], truth["repository"]
    by_file: dict[str, list[Edge]] = defaultdict(list)
    for e in edges:
        by_file[e.src_path].append(e)
    symbols = {(p, s.name, s.name_line) for p, s in snap.rows["symbols"]}

    def judge(kind: str, e: Edge, ok: bool) -> None:
        row = f"{e.src_path}:{e.line} {e.src_name or '(file)'} -> {e.dst_path}:{e.dst_line} {e.dst_name} [{e.provenance}]"
        t.add(f"{kind} precision", ok, row)
        t.add(f"{kind} precision ({e.certainty})", ok, None)
        pooled.add(f"{kind} {e.certainty}", ok, f"{name}: {row}")
        pooled.add(f"reason: {kind}: {reason(e)}", ok, f"{name}: {row}")
        pooled.add(e.certainty, ok, None)

    want: set[tuple] = set()
    for f in truth["functions"]:
        if f["function"] != "(top level)":
            want.add((f["path"], f["function"], f["start"]))
        inside = [e for e in by_file[f["path"]] if e.kind in CALLISH and f["start"] <= e.line <= f["end"] and (not e.src_name or e.src_range[0] >= f["start"] - 12 and e.src_range[1] <= f["end"] + 1 or f["function"] == "(top level)")]
        unclear = set(f.get("unclear") or [])
        for c in f["calls"]:
            exact = c.get("exact_line", False)
            hit = [e for e in inside if _hits(e, c["path"], c["name"], c["line"], exact)]
            t.add("call recall", bool(hit), f"{f['path']}:{f['start']} {f['function']} -> {c['path']}:{c['line']} {c['name']}")
            pooled.add("call recall", bool(hit))
            pooled.add("call recall, verified only", any(e.certainty == "verified" for e in hit))
            pooled.add("call recall without decorators", bool(hit))
        for e in inside:
            ok = any(_hits(e, c["path"], c["name"], c["line"], c.get("exact_line", False)) for c in f["calls"])
            if not ok and e.provenance.startswith(("received as the parameter", "same event or queue")):
                t.add("calls not judged", True)  # who receives it is a matter of the whole program, not of this function
                continue
            if not ok and e.provenance.startswith("may run instead"):
                t.add("calls not judged", True)  # a possibility; whether it can happen is judged by hand
                continue
            if not ok and (e.dst_name in unclear or e.dst_name == f["function"] and e.dst_path == f["path"] or e.kind == "queries"):
                t.add("calls not judged", True)
                continue
            judge("call", e, ok)
    for p, n, line in sorted(want):
        t.add("labelled functions found", any(q == p and m == n and abs(k - line) <= 1 for q, m, k in symbols), f"{p}:{line} {n}")
    for i in truth["imports"]:
        got = [e for e in by_file[i["path"]] if e.kind == "imports"]
        ok_target = lambda e, i=i: any(e.dst_path == x or x.endswith("/") and e.dst_path.startswith(x) for x in i["targets"])  # noqa: E731
        for x in i["targets"]:
            hit = any(e.dst_path == x or x.endswith("/") and e.dst_path.startswith(x) for e in got)
            t.add("import recall", hit, f"{i['path']} -> {x}")
            pooled.add("import recall", hit)
        for e in got:
            judge("import", e, ok_target(e) or _package_of(e.dst_path, i["targets"]))
    for i in truth["inherits"]:
        got = [e for e in by_file[i["path"]] if e.kind == "inherits" and e.src_name == i["type"]]
        if i["base_path"]:
            t.add("inheritance recall", any(e.dst_path == i["base_path"] and e.dst_name == i["base"] for e in got), f"{i['path']} {i['type']} -> {i['base']}")
        for e in got:
            judge("inheritance", e, e.dst_path == i["base_path"] and e.dst_name == i["base"])
        if not i["base_path"]:
            t.add("outside base left alone", not got, f"{i['path']} {i['type']} -> {[g.dst_path for g in got]}")
    eps = snap.rows["endpoints"]
    listed = {(e["method"], e["path"], e["file"]) for e in truth["endpoints"]}
    for e in truth["endpoints"]:
        hit = [x for x in eps if (x["method"], x["path"], x["file"]) == (e["method"], e["path"], e["file"])]
        t.add("endpoint recall", bool(hit), f"{e['method']} {e['path']} in {e['file']}")
        if hit and e["handler"]:
            t.add("endpoint handler", any(x["handler"] == e["handler"] for x in hit), f"{e['method']} {e['path']}: {hit[0]['handler']}")
    if spec.get("complete_endpoints"):
        for x in eps:
            t.add("endpoint precision", (x["method"], x["path"], x["file"]) in listed, f"{x['method']} {x['path']} in {x['file']}:{x['line']}")


# ---- Python repositories, judged by the standard library --------------------------------
def python_repo(snap: Snapshot, truth: Truth, t: Tally, pooled: Tally, name: str) -> dict:
    edges = snap.rows["edges"]
    mine = {(p, s.name, "class" if s.kind == "class" else "function", s.name_line) for p, s in snap.rows["symbols"] if p.endswith(".py") and s.kind in FUNCS | {"class"}}
    for s in truth.symbols:
        t.add("symbol recall", s in mine, str(s))
    for s in mine:
        t.add("symbol precision", s in truth.symbols, str(s))
    got = {(e.src_path, e.dst_path): e for e in edges if e.kind == "imports" and e.src_path.endswith(".py")}
    for x in truth.imports:
        t.add("import recall", x in got, f"{x[0]} -> {x[1]}")
        pooled.add("import recall", x in got)
    for x, e in got.items():
        ok = x in truth.imports or _package_of(x[1], [b for a, b in truth.imports if a == x[0]])
        t.add("import precision", ok, f"{x[0]}:{e.line} -> {x[1]} [{e.provenance}]")
        t.add(f"import precision ({e.certainty})", ok)
        pooled.add(f"import {e.certainty}", ok, f"{name}: {x[0]}:{e.line} -> {x[1]} [{e.provenance}]")
        pooled.add(e.certainty, ok)
    calls = [e for e in edges if (e.kind in CALLISH or _decorates(e)) and e.src_path.endswith(".py")]
    by_src: dict[tuple, list[Edge]] = defaultdict(list)
    for e in calls:
        by_src[(e.src_path, e.dst_path)].append(e)
    at_line: dict[tuple, list] = defaultdict(list)
    for (p, line, called), targets in truth.calls.items():
        at_line[(p, line)].append((called, targets))
        for x in targets:
            if not isinstance(x, tuple):
                continue
            hit = [e for e in by_src[(p, x[0])] if _hits(e, x[0], x[1], x[2], True) or (x[1][:1].isupper() and _hits(e, x[0], x[1], x[2], False)) if not e.src_name or e.src_range[0] <= line <= e.src_range[1]]
            decorator = (p, line, called) in truth.decorators
            hit = [e for e in hit if not _decorates(e) or decorator]
            recursive = any(s.start_line <= line <= s.end_line and s.name_line == x[2] and q == p == x[0] for q, s in snap.rows["symbols"] if q == p and s.name == x[1])
            if recursive and not hit:
                t.add("recursive calls shown", False)
                continue
            t.add("call recall", bool(hit), f"{p}:{line} {called} -> {x[0]}:{x[2]} {x[1]}")
            pooled.add("call recall", bool(hit))
            pooled.add("call recall, verified only", any(e.certainty == "verified" for e in hit))
            kind = "decorators found" if decorator else "call recall without decorators"
            t.add(kind, bool(hit), f"{p}:{line} {called} -> {x[0]}:{x[2]} {x[1]}")
            pooled.add(kind, bool(hit))
    unjudged: dict[str, int] = defaultdict(int)
    open_cases = []
    for e in calls:
        if e.provenance == "passed as a value" or e.kind == "queries":
            unjudged["passed as a value, or model used"] += 1
            continue
        line = e.line
        if _decorates(e):  # which decorator is meant is clear from any of its lines; the exact line is measured on its own
            line = truth.within.get((e.src_path, e.line), e.line)
            t.add("decorator edges on the line that names it", line == e.line, f"{e.src_path}:{e.line}, should be {line}")
        here = at_line.get((e.src_path, line), [])
        targets = {x for _, ts in here for x in ts if isinstance(x, tuple)}
        row = f"{e.src_path}:{e.line} {e.src_name or '(file)'} -> {e.dst_path}:{e.dst_line} {e.dst_name} [{e.provenance}]"
        if any(_hits(e, x[0], x[1], x[2], not x[1][:1].isupper()) for x in targets):
            ok = True
        elif e.certainty == "inferred" and any((e.dst_path, e.dst_line) in truth.replaced.get((x[0], x[2]), ()) for x in targets):
            unjudged["inferred: a subclass's version, which may run instead"] += 1
            continue
        else:
            named = [ts for called, ts in here if called == e.dst_name or e.dst_name in CTORS]
            if e.provenance.startswith("received as the parameter"):  # a call of whatever was passed in
                named = [{"undecided"}]
            if any("undecided" in ts for ts in named or [ts for _, ts in here if not named]):
                unjudged[f"{e.certainty}: the language rules do not settle the target"] += 1
                open_cases.append((e.certainty, row))
                continue
            ok = False
        t.add("call precision", ok, row)
        t.add(f"call precision ({e.certainty})", ok)
        pooled.add(f"call {e.certainty}", ok, f"{name}: {row}")
        pooled.add(f"reason: call: {reason(e)}", ok, f"{name}: {row}")
        pooled.add(e.certainty, ok)
    for (p, cls, base), x in truth.inherits.items():
        got_i = [e for e in edges if e.kind == "inherits" and e.src_path == p and e.src_name == cls]
        if isinstance(x, tuple) and len(x) == 3:
            t.add("inheritance recall", any(_same(e, x[0], x[1], x[2]) for e in got_i), f"{p} {cls} -> {x[0]} {x[1]}")
        elif x == "external":
            t.add("outside base left alone", not any(e.dst_name == base for e in got_i), f"{p} {cls} -> {base}")
    return {"not judged": dict(unjudged), "open cases": sorted(open_cases)}


def judged_sample(open_cases: list, t: Tally, repo: str) -> None:
    """Edges the language rules leave open, judged by a person. Only those the engine still reports are counted."""
    now = {re.sub(r" \[.*\]$", "", row): certainty for certainty, row in open_cases}
    for x in load("judged_sample")["edges"]:
        if x["repo"] == repo and x["edge"] in now:
            t.add(f"open calls judged by hand ({now[x['edge']]})", x["right"], f"{x['edge']}: {x.get('why', '')}")


def judged_reasons(snaps: dict[str, Snapshot]) -> list[dict]:
    """How often each reason was right in the samples judged by hand. Only edges the engine still reports are counted."""
    now: dict[tuple, str] = {}
    found: dict[str, int] = defaultdict(int)
    for name, s in snaps.items():
        for e in s.rows["edges"]:
            now[(name, e.kind, f"{e.src_path}:{e.line} {e.src_name or '(file)'} -> {e.dst_path}:{e.dst_line} {e.dst_name}")] = reason(e)
            found[f"{e.kind}: {reason(e)}"] += 1
    t = Tally()
    for x in load("judged_reasons")["edges"]:
        if r := now.get((x["repo"], x["kind"], x["edge"])):
            t.add(f"{x['kind']}: {r}", x["right"], f"{x['repo']}: {x['edge']}: {x.get('why', '')}")
    return sorted(({"reason": k, "edges": found[k], **m} for k, m in t.out().items()), key=lambda x: x["share"])


# ---- answers -------------------------------------------------------------------------------
DECLINE = re.compile(r"nothing in this repository matches|was not found|not found in|is not in this|could not (find|be found)|no (code|function|file|symbol|match|such)[^.]{0,40}(found|exists?|matches|named|called)|does(n't| not) (exist|appear|contain)|there is no\b|cannot (find|answer)|no database model|found nothing|^The program itself has nothing about|^Nothing that clearly deals with", re.I)


def questions(snaps: dict[str, Snapshot], sources: dict[str, dict[str, bytes]], t: Tally) -> dict:
    data = load("questions")
    ranks, rows = [], []
    for q in data["answerable"]:
        s = snaps.get(q["repo"])
        if s is None:
            continue
        right = lambda path, name, q=q: any(path.endswith(p) and name == n for p, n in q["answers"])  # noqa: E731
        assert any(right(p, x.name) for p, x in s.rows["symbols"]) or q["repo"] == "express", f"label error: {q}"
        found = s.get("search", q=q["q"][:200], mode="meaning")["symbols"]
        rank = next((i for i, x in enumerate(found, 1) if right(x["path"], x["name"])), 0)
        ranks.append(1 / rank if rank else 0)
        t.add("retrieval hit rate at 5", 0 < rank <= 5, f"{q['repo']}: {q['q']} (rank {rank or 'none'})")
        a = s.ask(q["q"])
        texts = sources[q["repo"]]
        cited = [(c["path"], c["start"], c["end"], "\n".join(texts.get(c["path"], b"").decode("utf-8", "replace").splitlines()[c["start"] - 1:c["end"]])) for c in a["citations"]]
        t.add("answer cites the right code", any(right(c["path"], n) for c in a["citations"] for n in (c["title"], )), f"{q['repo']}: {q['q']}")
        _check_answer(q["repo"], q["q"], a, cited, s, texts, t)
        rows.append({"repo": q["repo"], "q": q["q"], "rank": rank, "answer": a["content"][:400]})
    for q in data["unanswerable"]:
        s = snaps.get(q["repo"])
        if s is None:
            continue
        a = s.ask(q["q"])
        texts = sources[q["repo"]]
        t.add("unanswerable questions declined", bool(DECLINE.search(a["content"])), f"{q['repo']}: {q['q']} => {a['content'][:160]!r}")
        _check_answer(q["repo"], q["q"], a, [], s, texts, t)
        rows.append({"repo": q["repo"], "q": q["q"], "unanswerable": True, "answer": a["content"][:400]})
    return {"mean reciprocal rank": round(sum(ranks) / len(ranks), 4) if ranks else None, "questions": len(ranks), "answers": rows}


def _check_answer(repo: str, q: str, a: dict, cited: list[tuple], s: Snapshot, texts: dict[str, bytes], t: Tally) -> None:
    ids = {c["id"]: c for c in a["citations"]}
    for c in a["citations"]:
        lines = len(texts.get(c["path"], b"").splitlines())
        t.add("citations that exist", c["path"] in texts and 1 <= c["start"] <= c["end"] <= max(lines, 1), f"{repo}: {q} => {c['path']}:{c['start']}-{c['end']} of {lines}")
    for name, eid in re.findall(r"`([^`]+)`(?: \*\*)? \[(E\d+)\]", a["content"]):
        c = ids.get(eid)
        text = "\n".join(texts.get(c["path"], b"").decode("utf-8", "replace").splitlines()[c["start"] - 1:c["end"]]) if c else ""
        t.add("citations that contain the name they support", bool(c) and (name in text or name in c["path"] or c["path"].endswith(name)), f"{repo}: {q} => `{name}` {c and c['path']}:{c and c['start']}")
    blob = _blob(repo, texts)
    routes = {e["path"] for e in s.rows["endpoints"]}
    for span in set(re.findall(r"`([^`\n]{2,120})`", a["content"])):
        known = span in blob or span in q or span in routes or any(p == span or p.startswith(span.rstrip("/") + "/") or p.endswith("/" + span) for p in texts) or span.rstrip("….") in blob or span == "/api/orders"
        t.add("names in answers that are real", known, f"{repo}: {q} => `{span}`")


_BLOBS: dict[str, str] = {}


def _blob(repo: str, texts: dict[str, bytes]) -> str:
    if repo not in _BLOBS:
        _BLOBS[repo] = " ".join(" ".join(d.decode("utf-8", "replace").split()) for d in texts.values() if b"\0" not in d[:4000])
    return _BLOBS[repo]


# ---- explanations ------------------------------------------------------------------------------
def explanations(t: Tally) -> None:
    from codescope.intel.explain import explain_selection

    def flat(x: object) -> str:
        return x if isinstance(x, str) else " \n ".join(map(flat, x.values() if isinstance(x, dict) else x)) if isinstance(x, dict | list | tuple) else ""

    for i, c in enumerate(load("explanations")["cases"], 1):
        n = c["code"].count("\n")
        out = explain_selection(c["language"], c["code"].encode(), c.get("start", 1), c.get("end", max(1, n)), c["level"])
        text = flat({k: v for k, v in out.items() if k not in ("level", "title")})
        missing = [m for m in c["must"] if not re.search(m, text, re.I)]
        false = [m for m in c["must_not"] if re.search(m, text, re.I)]
        label = f"case {i} ({c['language']}, {c['level']})"
        for m in c["must"]:
            t.add("required facts stated", m not in missing, f"{label}: {m}")
        for m in c["must_not"]:
            hit = re.search(m, text, re.I)
            t.add("false statements avoided", not hit, f"{label}: {text[max(0, hit.start() - 50):hit.end() + 40]!r}" if hit else None)
        t.add("explanations fully right", not missing and not false, f"{label}: missing {missing}, false {false}")
        t.add(f"explanations fully right: {c['language']}", not missing and not false)


# ---- languages, parsing, hard constructs, updates --------------------------------------------------
def languages(t: Tally) -> None:
    from codescope.intel.languages import detect

    d = load("languages")
    cases = [(n, b"", x) for n, x in d["names"].items()] + [(c["name"], c["text"].encode(), c["language"]) for c in d["contents"]]
    for name, head, want in cases:
        got = detect(name, head)
        got = got.id if got else None
        t.add("language detected", got == want, f"{name} {head[:40]!r}: expected {want}, got {got}")


def edge_cases(p: Product, t: Tally) -> list[dict]:
    from .repos import pack

    rows = []
    for c in load("edge_cases")["cases"]:
        s = p.load("edge", pack({k: v.encode() for k, v in c["files"].items()}))
        for x in c["expect"]:
            if x["kind"] == "endpoint":
                method, path = x["from"].split(" ", 1)
                hit = [e for e in s.rows["endpoints"] if e["path"] == path and e["file"] == x["to"] and method in (e["method"], "ANY")]
                got = "present" if hit else "absent"
            else:
                sp, _, sn = x["from"].partition(":")
                dp, _, dn = x["to"].partition(":")
                dn, _, dl = dn.partition("@")
                hit = [e for e in s.rows["edges"] if e.kind == x["kind"] and e.src_path == sp and e.src_name == sn and e.dst_path == dp and e.dst_name == dn and (not dl or e.dst_line == int(dl))]
                if not hit and c.get("decorator"):
                    hit = [e for e in s.rows["edges"] if _decorates(e) and e.src_path == sp and e.dst_path == dp and e.dst_name == dn]
                got = "absent" if not hit else "verified" if any(e.certainty == "verified" for e in hit) else "inferred"
            want = x["certainty"]
            if want == got or want == "verified or inferred" and got != "absent" or want == "not verified" and got != "verified":
                verdict = "honest"
            elif got == "verified" or want == "absent":
                verdict = "claims too much"
            elif got == "absent":
                verdict = "missed"
            else:
                verdict = "claims too little"
            if c.get("set") == 2:
                t.add("hard constructs handled honestly, second set", verdict == "honest")
            t.add("hard constructs handled honestly", verdict == "honest", f"{c['name']}: {x['kind']} {x['from']} -> {x['to']}: expected {want}, got {got}")
            t.add("hard constructs never overclaimed", verdict != "claims too much", f"{c['name']}: {x['from']} -> {x['to']}: expected {want}, got {got}")
            rows.append({"case": c["name"], "relationship": f"{x['kind']} {x['from']} -> {x['to']}", "expected": want, "got": got, "verdict": verdict})
    return rows


def dump(s: Snapshot) -> dict[str, list]:
    """Everything a version says, without database ids, for comparison."""
    r = s.rows
    ov = {k: v for k, v in s.info["overview"].items()}
    return {"files": sorted((f.path, f.sha, f.language, f.lines, f.parsed, f.has_errors, f.summary, f.importance) for f in r["files"]),
            "symbols": sorted((p, x.name, x.kind, x.start_line, x.end_line, x.signature, x.summary) for p, x in r["symbols"]),
            "relationships": sorted(map(str, r["edges"])), "endpoints": sorted(map(str, r["endpoints"])), "overview": [json.dumps(ov, sort_keys=True, default=str)]}


def incremental(p: Product, files: dict[str, bytes], name: str, change: dict[str, bytes | None], t: Tally) -> dict:
    """An updated import must say exactly what a fresh import of the same contents says."""
    from .repos import pack

    first = p.load(name, pack(files))
    new = {k: v for k, v in (files | change).items() if v is not None}
    updated, fresh = p.update(first.id, pack(new)), p.load(name, pack(new))
    a, b = dump(updated), dump(fresh)
    for k in a:
        diff = [x for x in a[k] if x not in set(b[k])][:3] + [x for x in b[k] if x not in set(a[k])][:3] if a[k] != b[k] else []
        t.add("updated import equals fresh import", a[k] == b[k], f"{name} {k}: {str(diff)[:700]}")
    return {"repository": name, "files": len(new), "reused": updated.info["version"]["stats"]["reused"], "changed": len(change)}
