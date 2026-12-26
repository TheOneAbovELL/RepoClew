"""What the index knows about a function or a type, gathered once for all levels of its story.

Everything here is plain data. Texts from the repository are kept as they are written, cut to one short line.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import func, select

from ..intel.explain import join
from ..intel.linking import is_beside, is_test_path
from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..intel.overview import is_secondary
from ..intel.texts import say
from ..models import File, Relationship, Symbol
from . import analysis_jobs, behaviour, execution, flows, history
from .graph import CONTAINER_KINDS, STEPS, RepoGraph, how_sure, kind_of, plain
from .impact import covering
from .reader import Fn, Reader

SECONDS = 1.2  # for reading functions; what is not read in that time is left out and said
REASON = re.compile(r"(?i)\b(because|so that|so we|otherwise|to avoid|avoid|in order to|prevent|ensure|needed|necessary|must|workaround|work around|for compat|backwards?[- ]compat|security|since|instead of|don't|do not|make sure|in case)\b")
OPEN_WORK = re.compile(r"\b(TODO|FIXME|HACK|XXX|BUG)\b")
PASSIVE = {"self", "cls", "this"}


def aside(path: str) -> bool:
    """Examples, documentation, tests and the tools around a program. What stands there is no fact about the program."""
    return is_secondary(path) or is_beside(path) or is_test_path(path) or path.startswith(".")


def about(f: File) -> str:
    """What a file says about itself. A count of its contents is no description."""
    return "" if re.match(r"(Defines|Contains|Automated tests:|\d+ )", f.summary or "") else tidy(f.summary, 160)


def tidy(text: str, most: int = 200) -> str:
    """One line of a text from the repository, without control characters."""
    t = re.sub(r"\s+", " ", "".join(c if ord(c) >= 32 and ord(c) != 127 else " " for c in plain(text or ""))).strip()
    if len(t) > most:
        t = t[: most - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t if t.count("`") % 2 == 0 else t.replace("`", "'")


def sentences(doc: str, most: int = 6) -> list[str]:
    """The sentences of a documentation text, without lists of parameters and examples."""
    body = re.split(r"\n\s*(?:Args?|Arguments|Parameters|Params|Returns?|Raises|Yields|Examples?|Usage|Notes?|See also)\s*:?\s*\n|\n\s*(?::(?:param|type|return|rtype|raises)|@(?:param|return|throws|since|author|see|link|private|public|api)|\.\. |>>> |```|#\s)|::\s*\n", doc or "", maxsplit=1)[0]
    out = []
    for block in re.split(r"\n\s*\n", body):
        if re.match(r"\s*([-*•|=+]|\d+\.)\s*", block):
            continue
        for x in re.split(r"(?<=[.!?])(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\betc\.)(?<!\bvs\.)\s+(?=[A-Z`\"'(])", re.sub(r"\s+", " ", block).strip()):
            x = tidy(re.sub(r"</?\w[^>]{0,80}>", "", x), 240)
            if len(re.findall(r"[A-Za-z]{2,}", x)) >= 3:
                out.append(x)
    return out[:most]


def _small(ref: dict) -> dict:
    return {k: ref[k] for k in ("id", "name", "kind", "path", "start", "end", "summary", "summary_source", "test")}


def links(g: RepoGraph, s: Symbol, own: set[int]) -> tuple[list[dict], list[dict]]:
    """(who uses it, tests that call it): one row per place that uses it, the surest first."""
    rows = [e for e in g.callers(s) if kind_of(e) in ("calls", "renders", "requests", "publishes", "handles", "references", "inherits", "implements", "queries") and (e.src_symbol_id is None or e.src_symbol_id not in own)]
    users: dict[object, dict] = {}
    for x in g.links(rows, False):
        ref = x["symbol"]
        key = ref["id"] if ref else x["file"]
        row = {"symbol": _small(ref) if ref else {}, "name": ref["name"] if ref else x["file"].rsplit("/", 1)[-1], "path": x["at"], "line": x["line"], "kind": x["kind"], "certainty": x["certainty"], "how": x["provenance"],
               "said": tidy(ref["summary"], 160) if ref and ref["summary_source"] == "documentation" else "", "test": (ref or x)["test"]}
        have = users.get(key)
        if have is None or have["kind"] == "references" and row["kind"] != "references":
            users[key] = row
    rank = {"calls": 0, "requests": 0, "renders": 0, "publishes": 1, "handles": 1, "queries": 1, "inherits": 2, "implements": 2, "references": 3}
    found = sorted(users.values(), key=lambda r: (aside(r["path"]), rank.get(r["kind"], 3), r["certainty"] != "verified", r["path"], r["line"]))
    home = g.file_by_id(s.file_id).path
    return [r for r in found if not r["test"] and (aside(home) or not aside(r["path"]))], [r for r in found if r["test"]]


def comments(g: RepoGraph, f: File, start: int, end: int) -> list[dict]:
    """What authors wrote inside the code: (line, text), several lines in a row as one."""
    out: list[dict] = []
    signs = r"#(?!!|\[|include|define|if|endif|pragma)" if f.language in ("python", "ruby", "bash", "yaml", "toml", "r", "powershell", "elixir", "perl", "dockerfile") else r"//+!?|/\*+|\*(?!/)"
    rx = re.compile(rf"^(?P<code>.*?)(?:^|(?<=\s))(?:{signs})\s?(?P<said>.*?)(?:\*/)?\s*$")
    for i, line in enumerate(g.lines(f, start, min(end, start + 400)).split("\n"), start):
        m = rx.match(line[:600])
        if not m or m["code"].count('"') % 2 or m["code"].count("'") % 2 or re.match(r"\s*(type:|noqa|pragma|pylint|eslint|ts-|nolint|prettier|isort|fmt:|region|endregion)", m["said"]):
            continue
        said = m["said"].strip(" -=*#/")
        if out and out[-1]["end"] == i - 1 and not m["code"].strip():
            out[-1] = out[-1] | {"text": f"{out[-1]['text']} {said}".strip(), "end": i}
        elif said:
            out.append({"line": i, "end": i, "text": said})
    return [x | {"text": tidy(x["text"], 220)} for x in out if len(re.findall(r"[A-Za-z]{2,}", x["text"])) >= 3 and not re.search(r"[;{}]\s*$|\w\(\)?;", x["text"])]


def work(g: RepoGraph, reader: Reader, fn: Fn) -> list[dict]:
    """The steps of a function that lead into other code, in the order of the source."""
    out, seen = [], set()
    targets = reader.targets(fn)
    for i, c in sorted(enumerate(fn.calls), key=lambda x: (x[1]["line"], x[0])):
        if not c["live"]:
            continue
        for e, d in targets.get(i, [])[:1]:
            home = g.symbol(d.parent_id) if d.kind == "constructor" and d.parent_id else d
            if home.id in seen or fn.symbol is not None and home.id == fn.symbol.id:
                continue
            seen.add(home.id)
            ref = g.ref(home)
            if ref["summary_source"] != "documentation" and home.end_line - home.start_line <= 3 and re.match(r"(get|set|is|has)[A-Z_]", home.name):
                continue  # it only hands out a field, and its name says so
            out.append({"line": c["line"], "symbol": _small(ref), "name": home.name, "kind": kind_of(e), "label": e.label, "creates": home.kind in TYPE_KINDS and e.kind != "queries", "certainty": how_sure(e.confidence), "how": e.provenance, "test": ref["test"],
                        "said": tidy(ref["summary"], 170) if ref["summary_source"] == "documentation" else "", "when": [{"text": tidy(x["text"], 120), "line": x["line"], "kind": x["kind"]} for x in c["if"] if x["kind"] != "loop"][-2:],
                        "repeats": any(x["kind"] == "loop" for x in c["if"]), "later": c["later"] or e.kind == "publishes", "nested": c["nested"], "text": tidy(c["text"], 90)})
    return out


def neighbours(g: RepoGraph, f: File, own: set[int]) -> list[dict]:
    """The other functions and types of the file, with what connects them inside it."""
    tops = [s for s in g.symbols_in(f, Symbol.parent_id.is_(None), Symbol.kind.not_in(CONTAINER_KINDS), limit=200) if s.id not in own]
    rows = g.edges(Relationship.src_file_id == f.id, Relationship.dst_file_id == f.id, Relationship.kind.in_((*STEPS, "inherits", "implements", "references")), limit=400)
    uses: dict[int, set[str]] = defaultdict(set)
    for e in rows:
        if e.src_symbol_id in own and e.dst_symbol_id not in own:
            uses[e.dst_symbol_id or 0].add(say("story_facts.used-by-it"))
        elif e.dst_symbol_id in own and e.src_symbol_id not in own:
            uses[e.src_symbol_id or 0].add("uses it")
    return sorted(({"symbol": _small(g.ref(s)), "how": sorted(uses.get(s.id, ())), "said": tidy(s.summary, 120) if s.summary_source == "documentation" else ""} for s in tops), key=lambda x: (not x["how"], x["symbol"]["start"]))


def _best_flow(c: flows.Catalogue, ids: list[int], beside: bool) -> tuple[int, int, int]:
    """(place of the flow that explains the subject best, number of its step there, how many flows pass through it)."""
    at = [(place, n) for i in ids for place, n in c.through.get(i, ()) if beside or not c.flows[place].start.beside]
    if not at:
        return -1, 0, 0
    order = {"endpoint": 0, "action": 0, "command": 1, "event": 1, "start": 2, "function": 3}
    place, n = min(at, key=lambda x: (c.flows[x[0]].start.beside, order[c.flows[x[0]].start.kind], x[0], x[1]))
    return place, n, len({p for p, _ in at})


def way(g: RepoGraph, ids: list[int], beside: bool = False) -> dict:
    """The main way through the program that the subject takes part in: from the trigger down to it, and what set that in motion."""
    c = flows.catalogue(g)
    place, number, count = _best_flow(c, ids, beside)
    if place < 0:
        return {"flow": {}, "above": [], "count": 0, "before": [], "names": []}
    flow = flows.show(g, c, [place])[0]
    by = {s["step"]: s for s in flow["steps"]}

    def up(steps: dict[int, dict], n: int) -> list[dict]:
        out = []
        while n:
            out.append(steps[n])
            n = steps[n]["from"]
        return out[::-1]

    before: list[dict] = []
    root = c.flows[place].start.root
    if flow["kind"] == "endpoint" and root > 0:  # who sends the request, when the interface is in the repository too
        for other, n in c.through.get(root, ()):
            if other != place and n > 1 and c.flows[other].start.kind in ("action", "function", "command", "event"):
                sender = flows.show(g, c, [other])[0]
                steps = {s["step"]: s for s in sender["steps"]}
                if steps[n]["does"] == "request":
                    before = [s | {"flow": sender["name"], "begins": sender["kind"], "by": steps[s["from"]]["name"] if s["from"] else ""} for s in up(steps, n)[:-1]]
                    by[1] |= {"at": steps[n]["at"], "at_line": steps[n]["at_line"], "how": steps[n]["how"], "reached": steps[n]["certainty"]}
                    break
    for s in flow["steps"]:
        s["by"] = by[s["from"]]["name"] if s["from"] else before[-1]["name"] if before else ""
    names = [c.flows[p].name for p in sorted({p for i in ids for p, _ in c.through.get(i, ()) if beside or not c.flows[p].start.beside})[:6]]
    return {"flow": flow, "above": up(by, number), "count": count, "before": before, "names": names, "below": [s for s in flow["steps"] if s["from"] == number]}


def _reach(g: RepoGraph, ids: list[int]) -> dict:
    """How far a change can go, counted without looking at each place: two levels of users and the addresses above them."""
    first = set(g.db.scalars(select(Relationship.src_symbol_id).where(Relationship.dst_symbol_id.in_(ids[:500]), Relationship.version_id == g.v.id, Relationship.kind.in_((*STEPS, "inherits", "implements", "overrides")), Relationship.src_symbol_id.is_not(None)).limit(2000))) - set(ids)
    seen, level, depth = set(first), first, 1
    while level and depth < 6 and len(seen) < 1500:
        following: set[int] = set()
        part = sorted(level)
        for i in range(0, len(part), 500):
            following |= set(g.db.scalars(select(Relationship.src_symbol_id).where(Relationship.dst_symbol_id.in_(part[i:i + 500]), Relationship.version_id == g.v.id, Relationship.kind.in_(STEPS), Relationship.confidence >= 0.75, Relationship.src_symbol_id.is_not(None)).limit(2000)))
        level = following - seen - set(ids)
        seen |= level
        depth += 1
    all_ids = sorted(seen | set(ids))
    tested: dict[int, bool] = {}
    places: dict[str, set[str]] = {"program": set(), "tests": set()}
    for i in range(0, len(all_ids), 500):
        for sid, path, test in g.db.execute(select(Symbol.id, File.path, File.is_test).join(File, File.id == Symbol.file_id).where(Symbol.id.in_(all_ids[i:i + 500]))):
            tested[sid] = test or aside(path)
            if test or not aside(path):
                places["tests" if test else "program"].add(path)
    inner = [i for i in all_ids if not tested.get(i)]
    eps = [e for i in range(0, min(len(inner), 1500), 500) for e in g.endpoints_of(inner[i:i + 500])]
    return {"direct": sum(not tested.get(i, False) for i in first), "all": sum(not tested.get(i, False) for i in seen), "more": len(seen) >= 1500, "files": sorted(places["program"]), "endpoints": [g.endpoint_ref(e) for e in eps if not aside(g.file_by_id(e.file_id).path)][:30], "tests": sorted(places["tests"])[:20]}


def past(g: RepoGraph, path: str) -> dict:
    """What the recorded history says about a file, when there is one."""
    v = history.view(g)
    if v is None:
        return {}
    row = next((x for x in v.files if x["path"] == path), None)
    pairs = history.answer(g, path)["together"][:12] if row else []
    return {"file": row, "together": [{"path": p["b"] if p["a"] == path else p["a"], "times": p["times"], "share": p["share"], "linked": p["linked"]} for p in pairs], "newest": v.head["to"]} if row else {}


def answers_of(g: RepoGraph, reader: Reader, root: int) -> list[dict]:
    """What a handler can answer."""
    s = g.symbol(root)
    fn = reader.of(s)
    if fn is None:
        return []
    path = g.file_by_id(s.file_id).path
    return [{"text": tidy(a["text"], 120), "line": a["line"], "kind": a["kind"], "status": a["status"], "when": [tidy(w["text"], 120) for w in a["when"]], "certainty": a["certainty"], "path": path} for a in execution.answers(fn)]


def gather(g: RepoGraph, s: Symbol) -> dict:
    """All facts that the levels choose from."""
    f, is_type = g.file_by_id(s.file_id), s.kind in TYPE_KINDS
    ids = g._with_members(s)
    own = set(ids)
    ref = g.ref(s)
    b = behaviour.behaviour(g, s)
    reader = Reader(g, SECONDS, 30)
    fn = reader.of(s) if s.kind in FUNCTION_KINDS else None
    users, testers = links(g, s, own)
    covered = covering(g, ids, 20)
    seen = {(t["path"], t["symbol"].get("id")) for t in covered}
    tests = [{"name": t["symbol"].get("name", ""), "symbol": _small(t["symbol"]) if t["symbol"] else {}, "path": t["path"], "line": t["line"], "how": t["how"], "said": t["symbol"].get("summary", "") if t["symbol"].get("summary_source") == "documentation" else "", "certainty": t["certainty"]} for t in covered]
    tests += [{"name": t["name"], "symbol": t["symbol"], "path": t["path"], "line": t["line"], "how": "direct", "said": t["said"], "certainty": t["certainty"]} for t in testers if (t["path"], t["symbol"].get("id")) not in seen]
    road = way(g, ids, aside(f.path))
    root = road["flow"].get("symbol", {}).get("id") if road["flow"].get("kind") == "endpoint" else None
    guards = behaviour.guards_of(g, g.symbol(root)) if root else b["guards"]
    parent = g.symbol(s.parent_id) if s.parent_id else None
    start = s.start_line
    while start > 1 and s.start_line - start < 12 and re.match(r"\s*(#|//|/\*|\*)", g.lines(f, start - 1, start - 1)):
        start -= 1
    return {"ref": ref, "is_type": is_type, "doc": sentences(s.doc), "kind": s.kind, "language": f.language, "file": {"path": f.path, "summary": about(f), "test": f.is_test, "lines": f.lines}, "test": ref["test"], "exported": s.exported,
            "params": [p for p in s.params if p and re.sub(r"\W", "", p) not in PASSIVE], "types": {k: tidy(v, 40) for k, v in ((s.meta or {}).get("types") or {}).items() if isinstance(v, str)}, "signature": tidy(s.signature, 160),
            "model": bool((s.meta or {}).get("model")), "table": (s.meta or {}).get("table") or "", "async": bool((s.meta or {}).get("async")), "parent": _small(g.ref(parent)) | {"doc": sentences(parent.doc, 1)} if parent is not None and parent.kind in TYPE_KINDS else {},
            "behaviour": b, "users": users, "tests": tests, "work": work(g, reader, fn) if fn is not None else [], "returns": [{"text": tidy(r["text"], 100), "line": r["line"], "when": [tidy(x["text"], 120) for x in r["if"] if x["kind"] != "loop"][-2:]} for r in fn.facts["returns"]] if fn is not None else [],
            "yields": bool(fn is not None and fn.facts["yields"]), "errors": {x["type"]: _error(g, x["type"]) for x in b["raises"] if x["type"]}, "comments": comments(g, f, start, s.end_line), "beside": neighbours(g, f, own), "way": road, "guards": guards,
            "answers": answers_of(g, reader, root) if root else [], "reach": _reach(g, ids), "past": past(g, f.path), "module": _module(g, f.path), "endpoints": [g.endpoint_ref(e) for e in g.endpoints_of(ids[:500])][:20], "blind": g.blind(s),
            "race": race(g, reader, fn) if fn is not None else {}, "after": after(g, reader, s, users) if fn is not None else {}, "read": fn is not None or is_type, "why_not": next(iter(reader.why), ""), "library": flows._is_library(g), "owner": (b.get("owner") or None)}


LOCKED = re.compile(r"(?i)for_update|\block|synchronized|mutex|atomic|serializable|\bF\(|version_id|compare_and")


def race(g: RepoGraph, reader: Reader, fn: Fn) -> dict:
    """A stored record that is read, checked and then changed in one function, without anything visible that keeps a second run out."""
    if fn.symbol is None or LOCKED.search(g.lines(fn.file, fn.facts["function"]["start"], fn.facts["function"]["end"])):
        return {}
    for n, model, line in behaviour._records(reader, fn):
        read = next((x["l"] for x in fn.nodes if x["k"] == "def" and x["n"] == n["n"] and not x.get("w") and x["l"] < line), 0)
        part = re.compile(rf"\b{re.escape(n['n'])}(?:\.|->){re.escape(n['w'])}\b")
        asked = [c["line"] for row in [*fn.calls, *fn.facts["raises"], *fn.facts["returns"]] for c in row["if"] if c["kind"] == "if" and read < c["line"] < line and part.search(c["text"])]
        if read and asked:
            return {"name": f"{n['n']}.{n['w']}", "model": model, "read": read, "check": min(asked), "write": line}
    return {}


def after(g: RepoGraph, reader: Reader, s: Symbol, users: list[dict]) -> dict:
    """What its main user still does after calling it that can fail, when nothing there is seen to undo or to catch."""
    user = next((u for u in users if u["symbol"] and u["kind"] == "calls"), None)
    fn = reader.of(g.symbol(user["symbol"]["id"])) if user else None
    if fn is None or re.search(r"(?i)rollback|atomic|transaction", g.lines(fn.file, fn.facts["function"]["start"], fn.facts["function"]["end"])):
        return {}
    later = [(c, d) for i, c in enumerate(fn.calls) if c["line"] > user["line"] and not c["caught"] for e, d in reader.targets(fn).get(i, [])[:1] if e.kind == "calls" and d.kind in FUNCTION_KINDS]
    for c, d in later[:4]:
        other = reader.of(d)
        thrown = next((r for r in other.facts["raises"] if r["type"] and not r["caught"]), None) if other is not None else None
        if thrown:
            return {"user": user["name"], "name": d.name, "type": thrown["type"], "path": fn.file.path, "line": c["line"]}
    return {}


def _error(g: RepoGraph, name: str) -> dict:
    """What the author says about a type of error that is defined in the repository."""
    s = next((x for x in g.named([name.split(".")[-1]], 3)[name.split(".")[-1]] if x.kind in TYPE_KINDS), None)
    return {} if s is None else _small(g.ref(s)) | {"said": tidy(s.summary, 160) if s.summary_source == "documentation" else ""}


def _module(g: RepoGraph, path: str) -> dict:
    folder = path.rpartition("/")[0]
    m = max((m for m in g.v.overview.get("modules", []) if folder == m["path"] or folder.startswith(m["path"] + "/") or not m["path"]), key=lambda m: len(m["path"]), default=None)
    return {k: m[k] for k in ("path", "name", "summary", "layer", "files")} if m else {}


def told(g: RepoGraph, f: File, s: Symbol, level: str) -> dict:
    """The explanation of the lines themselves, which stories reuse for what happens inside."""
    return analysis_jobs.explain(g, f, s.start_line, s.end_line, level)


def count_files(g: RepoGraph) -> int:
    return g.db.scalar(select(func.count()).select_from(File).where(File.version_id == g.v.id)) or 0


__all__ = ["OPEN_WORK", "REASON", "about", "aside", "comments", "gather", "join", "neighbours", "past", "sentences", "tidy", "told", "way", "work"]
