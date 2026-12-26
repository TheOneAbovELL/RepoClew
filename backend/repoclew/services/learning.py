"""Lessons built from the repository itself. Questions and answers come from indexed facts, never from a template about "code in general"."""

from __future__ import annotations

import hashlib
import random
import re
import time

from sqlalchemy import func, select

from ..intel.concepts import CONCEPTS
from ..intel.explain import code, join
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import ASIDE, is_secondary
from ..models import File, Relationship, Symbol
from . import analysis_jobs, isolated
from .graph import RepoGraph

EXAMPLES = [("loop", re.compile(r"^\s*(for|foreach)\b.*")), ("condition", re.compile(r"^\s*(if|unless)\b.*")), ("error", re.compile(r"^\s*(try|begin)\b.*")),
            ("async", re.compile(r"^\s*(const|let|var)?.*\bawait\b.*")), ("return", re.compile(r"^\s*return\s+\S.*"))]


def key_for(path: str) -> str:
    return "module-" + hashlib.sha1(path.encode()).hexdigest()[:10]


_facts: dict[str, tuple] = {}


def outline(g: RepoGraph) -> list[dict]:
    return [dict(x) for x in _remembered(g)[0]]


def _remembered(g: RepoGraph) -> tuple[list[dict], int | None]:
    """The outline and the best journey. A version never changes, so they are worked out once per version."""
    if g.v.id not in _facts:
        while len(_facts) >= 200:
            _facts.pop(next(iter(_facts)), None)
        start = _find_journey(g)
        _facts[g.v.id] = (_outline(g, start is not None), start.id if start is not None else None)
    return _facts[g.v.id]


def _journey_start(g: RepoGraph) -> Symbol | None:
    sid = _remembered(g)[1]
    return g.symbol(sid) if sid else None


def _outline(g: RepoGraph, journey: bool) -> list[dict]:
    ov = g.v.overview
    out = [{"key": "overview", "title": "The big picture", "kind": "Orientation", "about": f"What {ov['name']} is and how it is divided", "minutes": 4}]
    if ov["entry_points"]:
        out.append({"key": "start", "title": "Where it starts", "kind": "Orientation", "about": "The first code that runs", "minutes": 3})
    if any(f["share"] for f in ov["languages"]):
        out.append({"key": "concepts", "title": "Ideas you will meet", "kind": "Foundations", "about": "Programming concepts, shown with lines from this repository", "minutes": 7})
    for m in _module_order(ov):
        out.append({"key": key_for(m["path"]), "title": m["name"], "kind": "Module", "about": m["summary"], "minutes": max(3, min(12, 2 + m["files"])), "layer": m["layer"]})
    if g.models():
        out.append({"key": "data", "title": "What is stored", "kind": "Connections", "about": "The data the program keeps, and how it is linked", "minutes": 4})
    if g.db.scalar(select(Relationship.id).where(Relationship.version_id == g.v.id, Relationship.kind == "requests").limit(1)):
        out.append({"key": "requests", "title": "How the parts talk", "kind": "Connections", "about": "Requests between the interface and the backend", "minutes": 4})
    if _richest_handler(g) is not None:
        out.append({"key": "request", "title": "The life of a request", "kind": "Connections", "about": "What runs before, during and after one web request", "minutes": 5})
    if g.handlers():
        out.append({"key": "value", "title": "Follow one value", "kind": "Connections", "about": "From where it comes in to where it ends up", "minutes": 5})
    if len(g.versions()) > 1:
        out.append({"key": "changes", "title": "What changed last", "kind": "Connections", "about": "The difference to the version before, and what it affects", "minutes": 4})
    if journey:
        out.append({"key": "journey", "title": "Follow one action", "kind": "Connections", "about": "One operation from beginning to end", "minutes": 5})
    return out


def _module_order(ov: dict, limit: int = 9) -> list[dict]:
    """Modules that others build on come first, so each lesson rests on earlier ones."""
    mods = {m["path"]: m for m in ov["modules"] if m["layer"] not in ASIDE and m["lines"] > 5 and not re.search(r"(^|/)\.", m["path"])}
    mods = {p: m for p, m in mods.items() if m["layer"] != "Infrastructure"} or mods  # how it is built teaches little about what it does
    key_paths = {k["path"]: k["score"] for k in ov["key_files"]}
    weight = {p: sum(key_paths.get(f, 0) for f in m["key_files"]) + m["endpoints"] * 0.1 for p, m in mods.items()}
    chosen = sorted(mods, key=lambda p: -weight[p])[:limit]
    needs = {p: {x["target"] for x in ov["module_links"] if x["source"] == p and x["target"] in chosen} - {p} for p in chosen}
    order: list[str] = []
    while needs:
        ready = sorted((p for p in needs if not needs[p] - set(order)), key=lambda p: -weight[p]) or [min(needs, key=lambda p: (len(needs[p] - set(order)), -weight[p]))]
        order.append(ready[0])
        needs.pop(ready[0])
    return [mods[p] for p in order]


def _richest_handler(g: RepoGraph) -> Symbol | None:
    """The endpoint of the program itself whose handler calls the most."""
    eps = [e for e in g.endpoints_of() if e.symbol_id in g.handlers()][:200]
    program = [e for e in eps if not is_secondary(g.file_by_id(e.file_id).path)] or eps
    ids = {e.symbol_id for e in program}
    if not ids:
        return None
    counts = dict(g.db.execute(select(Relationship.src_symbol_id, func.count()).where(Relationship.src_symbol_id.in_(ids), Relationship.kind.in_(("calls", "queries", "publishes"))).group_by(Relationship.src_symbol_id)).all())
    first = sorted((i for i in ids if counts.get(i, 0) > 1), key=lambda i: (-counts[i], i))[:8]
    best, size, stop = None, 0, time.monotonic() + 1
    for i in first:
        if time.monotonic() > stop:
            break
        n = _size(g.flow(g.symbol(i), depth=4, limit=30, detail=False)["root"])
        if n > size:
            best, size = i, n
    return g.symbol(best) if best else None


def _find_journey(g: RepoGraph) -> Symbol | None:
    starts = g.flow_starts()
    best, size, stop = None, 1, time.monotonic() + 2  # a very connected repository gets a good journey, not the longest one
    for s in [x for x in starts if x["group"] == "User actions"][:6] + [x for x in starts if x["group"] == "API endpoints"][:10] + starts[-2:]:
        if time.monotonic() > stop:
            break
        n = _size(g.flow(g.symbol(s["symbol"]["id"]), depth=6, limit=30, detail=False)["root"])
        if n > size:
            best, size = s["symbol"]["id"], n
    return g.symbol(best) if best else None


def _size(n: dict) -> int:
    return 1 + sum(_size(c) for c in n["children"])


# ---- blocks --------------------------------------------------------------------
def _text(t: str) -> dict:
    return {"type": "text", "text": t}


def _code(g: RepoGraph, path: str, start: int, end: int, note: str = "") -> dict:
    f = g.file(path)
    end = min(end, start + 27)
    return {"type": "code", "path": path, "start": start, "end": end, "language": f.language, "code": g.lines(f, start, end), "note": note}


def _links(items: list[dict]) -> dict:
    return {"type": "links", "items": items}


def _item(path: str, start: int, end: int, title: str, text: str) -> dict:
    return {"path": path, "start": start, "end": end, "title": title, "text": text}


class Quiz:
    def __init__(self, seed: str):
        self.rng, self.items = random.Random(seed), []  # noqa: S311 - only shuffles answers

    def ask(self, prompt: str, right: str, wrong: list[str], why: str) -> None:
        wrong = [w for w in dict.fromkeys(wrong) if w and w != right]
        if len(wrong) < 2 or len(self.items) >= 4:
            return
        options = [right, *self.rng.sample(sorted(wrong), min(3, len(wrong)))]
        self.rng.shuffle(options)
        self.items.append({"id": f"q{len(self.items) + 1}", "prompt": prompt, "options": options, "answer": options.index(right), "why": why})


def lesson(g: RepoGraph, key: str) -> dict:
    head = next((x for x in outline(g) if x["key"] == key), None)
    if head is None:
        raise LookupError("There is no such lesson for this version.")
    ov, quiz, blocks = g.v.overview, Quiz(f"{g.v.id}:{key}"), []
    mods = [m for m in ov["modules"] if m["layer"] not in ASIDE]
    if key == "overview":
        if ov["about"]:
            blocks.append(_text(ov["about"]))
        blocks += [_text(ov["structure"]), _text("The code is divided into folders. Each has its own job:"),
                   _links([_item(m["key_files"][0], 1, 1, m["name"], m["summary"]) for m in mods[:8] if m["key_files"]]),
                   _text("You do not need to understand all of it at once. The next lessons take one part at a time, beginning with the parts that others rely on.")]
        for m in sorted(mods, key=lambda m: -m["lines"])[:6]:
            if m["endpoints"]:
                quiz.ask("Which folder receives requests from the web?", m["name"], [x["name"] for x in mods if not x["endpoints"]], f"{m['name']} defines {m['endpoints']} endpoints.")
                break
        if ov["languages"]:
            top = ov["languages"][0]
            quiz.ask("Which language is most of this repository written in?", top["name"], [x["name"] for x in ov["languages"][1:]] + ["Java", "Go", "Ruby"], f"{top['name']} makes up {top['share']:.0%} of the lines of code.")
        k = ov["key_files"]
        if len(k) > 3:
            quiz.ask("Which of these files is most connected to the rest of the code?", k[0]["path"], [x["path"] for x in k[4:]] or [x["path"] for x in k[2:]], f"More of the code uses or starts from {k[0]['path']} than any other file.")
    elif key == "start":
        blocks.append(_text("A program has to begin somewhere. The entry point is the first code that runs, and everything else is reached from there."))
        for e in ov["entry_points"][:3]:
            blocks += [_text(f"{code(e['file'])}: {e['why']}."), _code(g, e["file"], e["line"], e["line"] + 24)]
            f = g.file(e["file"])
            brings = [g.link(x, True) for x in g.edges(Relationship.src_file_id == f.id, Relationship.kind == "imports")][:6]
            if brings:
                blocks += [_text("From here it brings in:"), _links([_item(b["file"], 1, 1, b["file"], b["summary"]) for b in brings])]
        steps = [y for x in g.lifecycle()["starts"][:2] for y in x["steps"]][:12]
        if len(steps) > 2:
            blocks += [_text("Then, in the order of the source, this is set up:"), {"type": "steps", "items": [_item(y["path"], y["line"], y["line"], y["symbol"].get("name") or f"Line {y['line']}", y["text"]) | {"stage": "Start"} for y in steps]}]
        e = ov["entry_points"][0]
        quiz.ask("Where does this program start?", e["file"], [x["path"] for x in ov["key_files"] if x["path"] not in {y["file"] for y in ov["entry_points"]}], e["why"] + ".")
    elif key == "concepts":
        blocks.append(_text("These ideas appear again and again. Each example below is real code from this repository."))
        found = _concept_examples(g)
        for (cid, f, line, end), ex in found:
            c = CONCEPTS[cid]
            blocks += [{"type": "heading", "text": c.name}, _text(c.beginner + (f" {c.analogy}" if c.analogy else "")), _code(g, f.path, line, end), _text(f"Here: {ex['simple']}")]
        for (cid, f, line, _), _ in found[:3]:
            snippet = g.lines(f, line, line).strip()
            quiz.ask(f"What idea does this line show? {code(snippet, 90)}", CONCEPTS[cid].name, [CONCEPTS[x[0]].name for x, _ in found if x[0] != cid] + ["Import", "Class"], CONCEPTS[cid].beginner)
    elif key == "data":
        models = [m for m in g.models() if m.kind != "table"] or g.models()
        blocks.append(_text("The program keeps some information after it stops. Each kind of record is described in the code, with the pieces of information it holds."))
        for m in models[:5]:
            p = g.file_by_id(m.file_id).path
            fields = [x["name"] for x in m.meta.get("fields", [])]
            blocks += [{"type": "heading", "text": m.name}, _text((m.summary + " " if m.summary else "") + (f"It holds {join([code(x) for x in fields[:8]])}." if fields else "")), _code(g, p, m.start_line, m.end_line)]
        all_fields = {m.name: {x["name"] for x in m.meta.get("fields", [])} for m in models}
        for m in models:
            own = [x for x in all_fields[m.name] if not any(x in s for n, s in all_fields.items() if n != m.name)]
            if own:
                pick = sorted(own)[0]
                quiz.ask(f"Which kind of record has a field called {code(pick)}?", m.name, [x.name for x in models] + ["None of them", "All of them"], f"{code(pick)} is declared in {m.name}.")
    elif key == "requests":
        links = g.edges(Relationship.kind == "requests")
        blocks.append(_text("The interface runs in a browser and the backend on a server. They cannot call each other's functions directly, so one sends a request to an address and the other answers."))
        pairs = []
        for e in links[:6]:
            a, b = g.link(e, False), g.link(e, True)
            if a["symbol"] and b["symbol"]:
                pairs.append((e.label, a["symbol"], b["symbol"]))
        for label, a, b in pairs[:3]:
            blocks += [{"type": "heading", "text": label}, _text(f"{code(a['name'])} sends the request:"), _code(g, a["path"], a["start"], a["end"]), _text(f"{code(b['name'])} answers it:"), _code(g, b["path"], b["start"], b["end"])]
        handlers = [e.handler for e in g.endpoints_of()]
        for label, _, b in pairs:
            quiz.ask(f"Which function answers **{label}**?", b["name"], handlers, f"{b['name']} in {b['path']} is registered for that address.")
    elif key == "request":
        _request(g, blocks, quiz)
    elif key == "value":
        _value(g, blocks, quiz)
    elif key == "changes":
        _changes(g, blocks, quiz)
    elif key == "journey":
        s = _journey_start(g)
        flow = g.flow(s, depth=6, limit=20)
        blocks.append(_text("Reading files one by one shows the pieces. Following one action shows how they work together."))
        steps: list[dict] = [{"symbol": u["symbol"], "stage": u["stage"]} for u in flow["upstream"] if u["symbol"]]

        def walk(n: dict) -> None:
            if len(steps) < 12 and n["provenance"] != "passed as a value":
                steps.append(n)
                for c in n["children"]:
                    walk(c)

        walk(flow["root"])
        blocks.append({"type": "steps", "items": [_item(x["symbol"]["path"], x["symbol"]["start"], x["symbol"]["end"], x["symbol"]["name"], x["symbol"]["summary"] or x["symbol"]["kind"]) | {"stage": x["stage"]} for x in steps]})
        blocks.append(_text("This order was read from the source. While the program runs, conditions can make it skip steps."))
        for x in (n for n in _all(flow["root"]) if len(n["children"]) and n["children"][0]["symbol"]["kind"] in FUNCTION_KINDS):
            first = next((c["symbol"]["name"] for c in x["children"] if c["provenance"] != "passed as a value"), None)
            if first:
                me = g.symbol(x["symbol"]["id"])
                quiz.ask(f"Which of these does {code(me.name)} call?", first, [y["symbol"]["name"] for y in _all(flow["root"]) if y["symbol"]["name"] not in (first, me.name) and not _names(g, me, y["symbol"]["name"])], f"The call is inside {me.name}, in {x['symbol']['path']}.")
    else:
        m = next(x for x in ov["modules"] if key_for(x["path"]) == key)
        _module(g, m, blocks, quiz)
    return head | {"blocks": blocks, "questions": quiz.items}


def _when(conditions: list[dict]) -> str:
    return f" It happens only if {join([code(c['text'], 80) for c in conditions[-2:]])}." if conditions else ""


def _request(g: RepoGraph, blocks: list[dict], quiz: Quiz) -> None:
    """One endpoint from the checks before it to its answers."""
    s = _richest_handler(g)
    if s is None:
        return
    flow = g.flow(s, depth=3, limit=25)
    e = flow["root"]["endpoint"] or {"method": "", "path": s.name}
    path = g.file_by_id(s.file_id).path
    blocks += [_text(f"A browser or another program sends {code(e['method'] + ' ' + e['path'])}. The framework looks up which function answers that address: {code(s.name)}."), _code(g, path, s.start_line, s.end_line)]
    if flow["guards"]:
        blocks += [_text("Before it runs, the framework runs these. Each of them can stop the request:"), _links([_item(x["path"], x["symbol"].get("start") or x["line"], x["symbol"].get("end") or x["line"], x["name"], x["text"] or "Runs first") for x in flow["guards"][:6]])]
    steps = [c for c in flow["root"]["children"] if c["provenance"] != "passed as a value"]
    now, later = [c for c in steps if not c["later"]], [c for c in steps if c["later"]]
    if now:
        blocks += [_text("Then the function does its work:"), {"type": "list", "items": [f"{code(c['symbol']['name'])} on line {c['line']}: {c['symbol']['summary'] or c['stage']}{_when(c['conditions'])}" for c in now[:8]]}]
    if later:
        blocks += [_text("This is only handed on. It runs later, and the answer does not wait for it:"), {"type": "list", "items": [f"{code(c['symbol']['name'])}: {c['symbol']['summary'] or c['stage']}" for c in later[:4]]}]
    if flow["response"]:
        blocks += [_text("These answers are possible:"), {"type": "list", "items": [f"Line {x['line']}: {code(x['text'], 90)}{' with status ' + x['status'] if x['status'] else ''}{_when(x['when'])}" for x in flow["response"][:6]]}]
    blocks.append(_text("All of this was read from the source. Which way a real request takes depends on its data."))
    names = [x["name"] for x in flow["guards"]]
    others = [h.name for h in list(g.load(sorted(g.handlers())[:40]).values()) if h.name not in names and h.name != s.name]
    if names:
        quiz.ask(f"Which of these runs before {code(s.name)}?", names[0], others, f"{names[0]} is a check or dependency of {s.name}.")
    stop = next((x for x in flow["response"] if x["status"] and x["when"]), None)
    if stop:
        quiz.ask(f"When does {code(s.name)} answer with status {stop['status']}?", f"When {code(stop['when'][-1]['text'], 70)}", ["Always", "Never", "Only when the address is wrong"], f"See line {stop['line']} of {path}.")


def _value(g: RepoGraph, blocks: list[dict], quiz: Quiz) -> None:
    """A value from a request, on the way that crosses the most functions."""
    from .trace import reaches

    try:
        paths = reaches(g)["paths"]
    except isolated.Busy:
        paths = []
    crossing = lambda p: len({(x["path"], x["symbol"].get("name")) for x in p["steps"]})  # noqa: E731
    best = max(paths, key=lambda p: (crossing(p), p["certainty"] == "verified", -len(p["steps"])), default=None)
    if best is None:
        blocks.append(_text("No value could be followed from a web request to where it ends up. The connections between the functions were not certain enough."))
        return
    steps = best["steps"] if len(best["steps"]) <= 14 else [*best["steps"][:8], *best["steps"][-6:]]
    ends = {"database": "the database", "response": "the answer", "network": "another service", "file": "a file", "process": "another program", "page": "the page"}
    blocks += [_text(f"Data changes its name as it moves from function to function. This value comes in as {code(best['source']['text'])} and ends up in {ends[best['sink']['kind']]}."),
               {"type": "steps", "items": [_item(x["path"], x["line"], x["line"], x["name"] or code(x["text"], 50), code(x["text"], 110) + (" (inferred)" if x["certainty"] != "verified" else "")) | {"stage": {"parameter": "Passed in", "argument": "Handed on", "returned": "Given back", "field": "Kept", "sink": "Arrives", "origin": "Comes in"}.get(x["role"], "Stored")} for x in steps]}]
    if len(steps) < len(best["steps"]):
        blocks.append(_text(f"{len(best['steps']) - len(steps)} steps in the middle are left out here."))
    blocks.append(_text((best["cleaned"] or best["note"]) + (" " if best["cleaned"] or best["note"] else "") + "To follow another value, choose a variable in the code view and open its trace."))
    names = [x["symbol"]["name"] for x in best["steps"] if x["symbol"].get("name")]
    if len(dict.fromkeys(names)) > 1:
        wrong = [s.name for s in g.load(sorted(g.handlers())[:40]).values() if s.name not in names]
        quiz.ask("In which function does this value arrive at the end?", names[-1], [*dict.fromkeys(names[:-1]), *wrong], f"Line {best['sink']['line']} of {best['sink']['path']}.")


def _changes(g: RepoGraph, blocks: list[dict], quiz: Quiz) -> None:
    """The last two versions, with what deserves attention first."""
    from .compare import between

    r = between(g, None, None)
    c = r["counts"]
    if not r["files"]:
        blocks.append(_text(f"Versions {r['from']} and {r['to']} have the same contents."))
        return
    blocks.append(_text(f"Between version {r['from']} and version {r['to']}, {c['files']} file{'s' if c['files'] != 1 else ''} changed."))
    words = {"signature": "takes or gives back something else", "body": "has different code", "moved": "moved or has another name", "added": "is new", "removed": "is gone"}
    told = [s for how in ("signature", "removed", "body", "added", "moved") for s in r["symbols"] if s["change"] == how][:10]
    here = [s for s in told if s["change"] != "removed"]
    if here:
        blocks.append(_links([_item(s["symbol"]["path"], s["symbol"]["start"], s["symbol"]["end"], s["symbol"]["name"], f"It {words[s['change']]}.") for s in here]))
    if gone := [s for s in told if s["change"] == "removed"]:
        blocks.append(_text(f"Gone: {join([code(s['symbol']['name']) for s in gone])}."))
    if r["risks"]:
        blocks += [_text("These places deserve a look:"), _links([_item(x["path"], x["line"], x["line"], x["path"].rsplit("/", 1)[-1], x["text"]) for x in r["risks"][:6]])]
    if r["tests"]:
        blocks.append(_text(f"Tests that use what changed: {join([code(t['path']) for t in r['tests'][:6]])}."))
    kinds = {"signature": "What it takes or gives back", "body": "The code inside it", "added": "It is new", "removed": "It was removed", "moved": "It moved or has another name"}
    for s in told[:2]:
        quiz.ask(f"What changed about {code(s['symbol']['name'])}?", kinds[s["change"]], [v for k, v in kinds.items() if k != s["change"]], f"Before: {s['before'] or 'nothing'}. After: {s['after'] or 'nothing'}.")


def _all(n: dict) -> list[dict]:
    return [n] + [x for c in n["children"] for x in _all(c)]


def _module(g: RepoGraph, m: dict, blocks: list[dict], quiz: Quiz) -> None:
    ov = g.v.overview
    blocks.append(_text(m["summary"]))
    uses = [x["target"] for x in ov["module_links"] if x["source"] == m["path"]]
    used = [x["source"] for x in ov["module_links"] if x["target"] == m["path"]]
    name = lambda p: code(p or "(top level)")  # noqa: E731
    if uses or used:
        blocks.append(_text(" ".join(filter(None, [f"It relies on {join([name(p) for p in dict.fromkeys(uses)])}." if uses else "No import of another folder was found.", f"It is used by {join([name(p) for p in dict.fromkeys(used)])}." if used else ""]))))
    blocks.append(_links([_item(p, 1, 1, p.rsplit("/", 1)[-1], g.file(p).summary) for p in m["key_files"]]))
    files = [g.file(p) for p in m["key_files"]]
    syms = [s for f in files for s in g.symbols_in(f) if s.kind in FUNCTION_KINDS and s.kind != "constructor" and s.end_line - s.start_line >= 2]
    ids = [s.id for s in syms[:80]]
    count = lambda end: dict(g.db.execute(select(end, func.count()).where(Relationship.version_id == g.v.id, end.in_(ids)).group_by(end)).all())  # noqa: E731
    into, out_of = count(Relationship.dst_symbol_id), count(Relationship.src_symbol_id)
    score = {s.id: into.get(s.id, 0) * 2 + out_of.get(s.id, 0) + (2 if s.summary_source == "documentation" else 0) for s in syms[:80]}
    top = sorted(syms[:80], key=lambda s: -score[s.id])[:3]
    told = analysis_jobs.explain_all(g, [(g.file_by_id(s.file_id), s.start_line, s.end_line, "beginner") for s in top])
    for s, ex in zip(top, told, strict=True):
        f = g.file_by_id(s.file_id)
        blocks += [{"type": "heading", "text": s.name}, _text(ex["simple"]), _code(g, f.path, s.start_line, s.end_line)]
        if len(ex["execution"]) > 1:
            blocks.append({"type": "list", "items": ex["execution"][:7]})
    others = [s.name for s in syms if s not in top]
    described = [s for s in top if s.summary_source == "documentation"]
    for s in described[:2]:
        quiz.ask(f"Which function does this? “{s.summary}”", s.name, [x.name for x in syms if x.name != s.name] + others, f"That is how {s.name} is described in {g.file_by_id(s.file_id).path}.")
    for s in top:
        callers = [e for e in g.callers(s) if e.src_symbol_id and e.confidence >= 0.95 and e.kind == "calls"]
        if callers:
            known = g.load(e.src_symbol_id for e in callers)
            c = known[callers[0].src_symbol_id]
            all_callers = {x.name for x in known.values()}
            pool = list(g.db.scalars(select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind.in_(FUNCTION_KINDS), File.is_test.is_(False)).order_by(File.importance.desc()).limit(40)))
            quiz.ask(f"Which of these calls {code(s.name)}?", c.name, [n.name for n in pool if n.name not in all_callers and n.name != s.name and not _names(g, n, s.name)], f"{c.name} calls it on line {callers[0].line} of {g.file_by_id(c.file_id).path}.")


def _names(g: RepoGraph, s: Symbol, name: str) -> bool:
    """Whether a function's text contains a name. The index can miss a call, so a wrong answer has to be certain."""
    return re.search(rf"\b{re.escape(name)}\b", g.lines(g.file_by_id(s.file_id), s.start_line, s.end_line)) is not None


def _concept_examples(g: RepoGraph) -> list[tuple[tuple[str, File, int, int], dict]]:
    """A short piece of real code for each idea, with its explanation."""
    files = list(g.db.scalars(select(File).where(File.version_id == g.v.id, File.parsed.is_(True), File.is_test.is_(False), File.size < 300_000).order_by(File.importance.desc()).limit(40)))
    files = [f for f in files if f.language not in ("sql", "markdown", "json", "yaml", "css", "html", "toml") and not analysis_jobs.refusal(g, f)]
    texts = {f.id: g.source(f).decode("utf-8", "replace").splitlines()[:1500] for f in files}
    options: list[tuple[str, File, int, int]] = []
    for cid, rx in EXAMPLES:
        found: list[tuple[int, int, File, int, int]] = []
        for rank, f in enumerate(files):
            for i, ln in enumerate(texts[f.id], 1):
                if len(ln) < 110 and rx.match(ln):
                    end = _block_end(texts[f.id], i)
                    if end - i <= 9 and not (cid in ("loop", "condition", "error") and end == i):
                        found.append(((end - i) * 10 + len(ln), rank, f, i, end))
            if len(found) > 40:
                break
        options += [(cid, f, i, end) for _, _, f, i, end in sorted(found, key=lambda x: x[:2])[:2]]
    told = analysis_jobs.explain_all(g, [(f, i, end, "beginner") for _, f, i, end in options])
    best: dict[str, tuple] = {}
    for option, ex in zip(options, told, strict=True):
        if ex["lines"]:
            best.setdefault(option[0], (option, ex))
    return list(best.values())


def _block_end(lines: list[str], i: int) -> int:
    base = len(lines[i - 1]) - len(lines[i - 1].lstrip())
    end = i
    for j in range(i, min(len(lines), i + 14)):
        ln = lines[j]
        if ln.strip():
            ind = len(ln) - len(ln.lstrip())
            if ind < base or ind == base and not re.match(r"\s*([)}\]]|else|elif|except|catch|finally|end\b|fi\b|done\b)", ln):
                break
            end = j + 1
    return end
