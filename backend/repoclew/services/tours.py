"""Guided tours: a short way through the code, made from what the version already knows, and tours that people write.

No model takes part. A generated stop says what the documentation or the analysis says and names the line where that can
be checked. What is not known is left out. Text that was only guessed from a name is not used.
"""

from __future__ import annotations

import math
import re
import threading
from collections import defaultdict

from sqlalchemy import func, or_, select

from ..intel import ENGINE_VERSION
from ..intel.explain import join
from ..intel.hierarchy import Node
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import ASIDE, is_secondary
from ..intel.texts import say
from ..models import File, Relationship, Symbol, Tour, User
from . import flows
from .analysis_jobs import Bounded
from .graph import NotFound, RepoGraph, how_sure
from .map import Symbols

MOST_TOURS, FLOW_TOURS, FLOW_STOPS = 50, 12, 10
SMALL_LINES = 8
MAX_ENDS = 4  # data, requests and events that one tour of a flow always visits
SAID = 260  # characters of a description


class Refused(ValueError):
    """A tour that cannot be saved. The message is shown to the user."""


class Full(Refused):
    """There is no room for another tour."""


# ---- places ------------------------------------------------------------------------
class _Keys:
    """The names that boxes have on the map."""

    def __init__(self, g: RepoGraph):
        self.g = g
        self._files: dict[str, Symbols] = {}

    def of_file(self, f: File) -> Symbols:
        if f.path not in self._files:
            found = Symbols(self.g, None)  # type: ignore[arg-type]  # the whole map is not needed for one file
            found.of(Node(f.path, "file", f.path, f.path, file=f.id))
            self._files[f.path] = found
        return self._files[f.path]

    def of(self, f: File, symbol_id: int | None) -> str:
        node = self.of_file(f).by_id.get(symbol_id) if symbol_id else None
        return node.key if node is not None else f.path


class _Writer:
    """Collects the stops of one tour."""

    def __init__(self, g: RepoGraph):
        self.g, self.keys = g, _Keys(g)
        self.stops: list[dict] = []

    def add(self, title: str, text: str, why: str, path: str, line: int = 1, end: int = 0, symbol: Symbol | None = None, certainty: str = "verified", question: str = "") -> None:
        f = self.g.file(path)
        line = max(1, min(line, f.lines or 1))
        self.stops.append({"title": title[:160], "text": text, "why": why, "path": path, "line": line, "end": max(line, min(end or line, f.lines or 1)), "key": self.keys.of(f, symbol.id if symbol is not None else None),
                           "symbol": self.g.ref(symbol) if symbol is not None else {}, "certainty": certainty, "question": question})

    def tour(self, tour_id: str, title: str, text: str) -> dict:
        return {"id": tour_id, "title": title[:200], "text": text, "own": False, "stops": self.stops}


# ---- words -------------------------------------------------------------------------
def _sentences(text: str, most: int = 2) -> str:
    """The first sentences of a description, as plain text."""
    text = " ".join(text.replace("`", "").split())
    parts = re.split(r"(?<=[.!?])\s+", text[:2000])[:most]
    while len(parts) > 1 and len(" ".join(parts)) > SAID:
        parts.pop()
    out = " ".join(parts)
    if len(out) > SAID:
        out = out[:SAID].rsplit(" ", 1)[0] + " …"
    return out if not out or out[-1] in ".!?:…" else out + "."


def _says(ref: dict) -> str:
    """What the documentation says about a function or type. Empty when there is none."""
    text = ref.get("summary", "") if ref.get("summary_source") == "documentation" else ""
    return "" if re.match(r"\W*[-=*#~_]{3}", text) else _sentences(text)  # a line that only divides the file


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:] if text[1:2].islower() or text[1:2] == " " else text


def _many(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else say("tours.s")}"


def _names(names: list[str], most: int = 4) -> str:
    names = list(dict.fromkeys(names))
    return join(names) if len(names) <= most else say("tours.and-more", ', '.join(names[:most]), len(names) - most)


def _base(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _text(*parts: str) -> str:
    return " ".join(p for p in parts if p)


# ---- a tour of one flow ------------------------------------------------------------
def _access(step: dict) -> str:
    return {"reads": "reads", "writes": "writes", "reads and writes": say("tours.reads-and-writes")}.get(step["label"], "uses")


def _small(step: dict, s: Symbol | None) -> bool:
    """A helper that says little about the flow."""
    if s is None or s.kind not in FUNCTION_KINDS:
        return True
    return s.summary_source != "documentation" and (s.end_line - s.start_line < SMALL_LINES or flows._MINOR.match(s.name) is not None)


def _main_steps(g: RepoGraph, steps: list[dict]) -> list[dict]:
    """The steps worth a stop, in their order: the start, where the flow ends and the way there, then other work."""
    by_number = {s["step"]: s for s in steps}
    above = {s["from"] for s in steps}
    seen: set[int] = set()
    must = {1}
    ends = sorted((s for s in steps if s["does"] in ("data", "request", "event")), key=lambda s: ("writes" not in s["label"] and s["does"] == "data", s["step"]))
    for s in ends:
        if s["id"] in seen or len(seen) >= MAX_ENDS:
            continue
        seen.add(s["id"])
        way, at = [], s["step"]
        while at > 1:
            way.append(at)
            at = by_number[at]["from"]
        if len(must | set(way)) <= FLOW_STOPS:
            must |= set(way)
    known = g.load(s["id"] for s in steps)
    for s in steps:
        if len(must) >= FLOW_STOPS:
            break
        if s["does"] in ("call", "passed") and (s["step"] in above or not _small(s, known.get(s["id"]))) and (s["from"] in must or not _small(s, known.get(s["id"]))):
            must.add(s["step"])
    return [by_number[n] for n in sorted(must)]


def _arrives(f: dict) -> str:
    """How something outside starts a flow."""
    name, label = f["steps"][0]["name"], f["steps"][0]["label"]
    if f["addresses"]:
        a = f["addresses"][0]
        return say("tours.a-request-to-runs", a['method'], a['path'], name) + (say("tours.the-address-is-not-certain", f['note']) if f["note"] else "")
    if f["kind"] == "action":
        return say("tours.the-page-runs", name) + (say("tours.on", label) if label else say("tours.when-someone-acts-on-it"))
    if f["kind"] == "event":
        return say("tours.runs-when-the-event-or-task", name, label) if label else say("tours.runs-when-its-event-or-task", name)
    if f["kind"] == "command":
        return say("tours.the-command-runs", label or name, name)
    if f["kind"] == "start":
        return f"{_sentences(label, 1)}" if label else say("tours.runs-when-the-program-starts", _base(f['path']))
    return say("tours.other-code-calls-nothing-in-the", name)


def _leads(f: dict) -> str:
    """Where a flow goes, in one sentence."""
    data, parts = f["touches"]["data"], []
    for access, verb in (("writes", "writes"), (say("tours.reads-and-writes"), say("tours.reads-and-writes")), ("reads", "reads"), ("", "uses")):
        names = [x["name"] for x in data if x["access"] == access]
        if names:
            parts.append(f"{verb} {_names(names)}")
    if f["touches"]["requests"]:
        parts.append(say("tours.sends", _names([x['name'] for x in f['touches']['requests']], 3)))
    if f["touches"]["events"]:
        parts.append(say("tours.hands-work-over-as", _names([x['name'] for x in f['touches']['events']], 3)))
    return f"It {join(parts)}." if parts else ""


def _flow_stop(w: _Writer, f: dict, s: dict, number: int, total: int) -> None:
    """One step of a flow as a stop."""
    by_number = {x["step"]: x for x in f["steps"]}
    before = by_number.get(s["from"])
    known = w.g.load([s["id"], before["id"] if before else None])
    here, caller = known.get(s["id"]), known.get(before["id"]) if before else None
    below = [x for x in f["steps"] if x["from"] == s["step"]]
    calls = [x["name"] for x in below if x["does"] in ("call", "passed")]
    ref = w.g.ref(here) if here is not None else {}
    said = _says(ref)
    why = say("tours.step-of-in-this-flow", s['step'], f['length'])
    if s["does"] == "start":
        fails = next((x["name"] for x in below if x["does"] == "call" and x["how"] != "passed as a value" and x["kind"] in FUNCTION_KINDS), "")
        w.add(s["name"] if here is not None else _base(s["path"]), _text(_arrives(f), said, say("tours.from-here-the-code-goes-on", _names(calls)) if calls else ""), say("tours.the-flow-starts-here"), s["path"], s["line"], here.end_line if here is not None else 0, here, s["certainty"],
              say("tours.what-happens-in-when-fails", s['name'], fails) if fails and here is not None else "")
        return
    if s["does"] == "data":
        verb, name = _access(s), before["name"] if before else _base(s["at"])
        fields = [x["name"] for x in (here.meta or {}).get("fields", [])] if here is not None else []
        question = say("tours.which-fields-of-does-this-code", s['name']) if "writes" in s["label"] and fields else say("tours.what-does-do-when-no-is", name, s['name']) if s["label"] == "reads" and caller is not None else ""
        w.add(f"{name} {verb} {s['name']}", _text(say("tours.line-which-is-stored-data", s['at_line'], verb, s['name']), f"{s['name']}: {_lower(said)}" if said else say("tours.holds", s['name'], _names(fields, 6)) if fields else ""), say("tours.the-access-was-found-as", why, s['how']),
              s["at"], s["at_line"], 0, caller, s["certainty"], question)
        return
    at = say("tours.line-of", s['at_line'], _base(s['at']))
    if s["does"] == "request":
        how = say("tours.sends-and-the-method-and-address", at[:1].upper() + at[1:], s['label'] or 'a request')
    elif s["does"] == "event":
        how = say("tours.hands-work-over", at[:1].upper() + at[1:]) + (say("tours.as", s['label']) if s["label"] else "") + say("tours.it-can-run-later-and-somewhere")
    elif "dependency injection" in s["label"]:
        how = say("tours.the-framework-runs-it-and-gives", before['name'] if before else _base(s['at']), at)
    elif s["does"] == "passed" or s["how"] == "passed as a value":
        how = say("tours.it-is-passed-on-as-a", at)
    else:
        how = say("tours.calls-it-on", caller.name, at) if caller is not None else say("tours.calls-it", at[:1].upper() + at[1:])
    silent = say("tours.the-source-does-not-describe-it") + (say("tours.it-is-declared-as", ref['signature']) if 0 < len(ref.get("signature", "")) <= 120 else ".")
    question = say("tours.what-would-do-without-the-result", before['name'], s['name']) if number == total and before and caller is not None and s["does"] == "call" else ""
    w.add(s["name"], _text(how, said or silent, say("tours.it-goes-on-to", _names(calls)) if calls else ""), f"{why}." + ("" if s["certainty"] == "verified" else say("tours.the-link-is-a-reasoned-guess", s['how'])), s["path"], s["line"], here.end_line if here is not None else 0, here, s["certainty"], question)


def _of_flow(g: RepoGraph, f: dict) -> dict | None:
    chosen = _main_steps(g, f["steps"])
    if len(chosen) < 2:
        return None
    w = _Writer(g)
    for i, s in enumerate(chosen, 1):
        _flow_stop(w, f, s, i, len(chosen))
    left = f["length"] - len(chosen)
    skipped = say("tours.left-out", _many(left, 'other step'), say("tours.is") if left == 1 else say("tours.are")) if left else ""
    return w.tour(f"flow-{f['id']}", f["name"], _text(_leads(f) or say("tours.in-the-order-of-the-source", _many(len(chosen), 'step').capitalize()), skipped))


# ---- the first tour ------------------------------------------------------------------
def _what_it_is(w: _Writer, ov: dict) -> None:
    about, source = _sentences(ov.get("about", "")), ov.get("about_source", "")
    if about and source:
        w.add(say("tours.what-is", ov['name']), _text(about, ov.get("structure", "")), say("tours.the-first-sentences-are-from-the", source), source, ov.get("about_line", 1))
    elif ov.get("key_files"):
        w.add(say("tours.what-is", ov['name']), _text(ov.get("structure", ""), say("tours.no-readme-describes-it-so-this")), say("tours.this-file-is-the-one-most"), ov["key_files"][0]["path"])


def _where_it_starts(w: _Writer, g: RepoGraph, ov: dict) -> None:
    entries = [e for e in ov.get("entry_points", []) if not is_secondary(e["file"])]
    e = next((e for e in entries if e["kind"] != "library"), entries[0] if entries else None)
    if e is None:
        return
    f = g.file(e["file"])
    s = next(iter(g.symbols_in(f, Symbol.name == e["symbol"], limit=1)), None) if e.get("symbol") else None
    steps = [y for x in g.lifecycle()["starts"] for y in x["steps"] if y["path"] == e["file"] and y["line"] > e["line"]]
    first = [next(y for y in steps if y.get("stage", "") == stage) for stage in dict.fromkeys(y.get("stage", "") for y in steps)][:2]
    others = [x for x in entries if x["kind"] != e["kind"] and x["file"] != e["file"]]
    text = _text(say("tours.line", e['file'], e['line'], _lower(_sentences(e['why'], 1))), *(say("tours.line-2", y['line'], _lower(_sentences(y['text'], 1))) for y in first), say("tours.another-part-starts-in", others[0]['file']) if others else "")
    w.add(say("tours.where-other-code-comes-in") if e["kind"] == "library" else say("tours.where-it-starts"), text, say("tours.the-analysis-recognised-this-as-an"), e["file"], e["line"], s.end_line if s is not None else first[-1]["line"] if first else 0, s, "verified",
          say("tours.what-would-stop-working-without-line", first[0]['line']) if first else "")


def _main_flow(g: RepoGraph, c: flows.Catalogue) -> dict | None:
    """The first flow of the catalogue that writes stored data, or else reads it, or else has at least three steps."""
    near = [i for i, f in enumerate(c.flows) if not f.start.beside][:60]

    def rank(i: int) -> int:
        kinds = [s.row for s in c.flows[i].steps]
        return 0 if any(r.kind == "queries" and "writes" in r.label for r in kinds) else 1 if any(r.kind == "queries" for r in kinds) else 2

    good = [i for i in near if len(c.flows[i].steps) >= 2]
    best = min(good, key=lambda i: (rank(i), c.flows[i].start.kind == "start", i), default=None)  # a request says more than "the program runs"
    return flows.show(g, c, [best])[0] if best is not None else None


def _behaviour(w: _Writer, g: RepoGraph, f: dict) -> None:
    """Up to three stops: where it comes in, where most of the work is, and where it reaches data."""
    steps = {s["step"]: s for s in f["steps"]}
    top, root = steps[1], g.load([steps[1]["id"]]).get(steps[1]["id"])
    below: dict[int, list[dict]] = defaultdict(list)
    for s in f["steps"][1:]:
        below[s["from"]].append(s)
    calls = [x for x in below[1] if x["does"] == "call" and x["how"] != "passed as a value"]
    chosen = say("tours.it-comes-first-among-the-behaviours") + (say("tours.write-stored-data") if any("writes" in x["label"] for x in f["steps"] if x["does"] == "data") else say("tours.read-stored-data") if f["touches"]["data"] else say("tours.do-more-than-one-thing"))
    w.add(f["name"], _text(_arrives(f), _says(g.ref(root)) if root is not None else "", _leads(f)), chosen, top["path"], top["line"], root.end_line if root is not None else 0, root, f["certainty"],
          say("tours.what-does-do-when-fails", top['name'], calls[-1]['name']) if calls and root is not None else "")
    ends = sorted((s for s in f["steps"] if s["does"] in ("data", "request", "event")), key=lambda s: (s["does"] != "data", "writes" not in s["label"], s["certainty"] != "verified", s["step"]))
    end = ends[0] if ends else None
    way, at = [], end["from"] if end else 0
    while at > 1:
        way.append(steps[at])
        at = steps[at]["from"]
    work = max(way or [s for s in f["steps"][1:] if s["does"] == "call"], key=lambda s: (len(below[s["step"]]), -s["step"]), default=None)
    if work is not None and work["id"] and below[work["step"]]:
        s = g.symbol(work["id"])
        then = [x["name"] for x in below[work["step"]] if x["does"] == "call"]
        w.add(say("tours.the-work", s.name), _text(_says(g.ref(s)), say("tours.in-the-order-of-the-source-2", _names(then)) if then else ""), say("tours.of-the-functions-on-this-way", s.name), work["path"], work["line"], s.end_line, s, work["certainty"],
              say("tours.which-of-these-calls-has-to", s.name) if len(then) > 1 else "")
    if end is not None:
        _flow_stop(w, f, end, 0, 0)


def _most_used(w: _Writer, g: RepoGraph, ov: dict) -> None:
    paths = [k["path"] for k in ov.get("key_files", []) if not is_secondary(k["path"])]
    been = {s["path"] for s in w.stops}
    ids = dict(g.db.execute(select(File.id, File.path).where(File.version_id == g.v.id, File.path.in_(paths))).all())
    apart = (Relationship.version_id == g.v.id, Relationship.src_file_id != Relationship.dst_file_id, File.is_test.is_(False))
    used = g.db.execute(select(Relationship.dst_file_id, func.count(func.distinct(Relationship.src_file_id))).join(File, File.id == Relationship.src_file_id).where(*apart, Relationship.dst_file_id.in_(ids)).group_by(Relationship.dst_file_id)).all()
    best = min(((-n, ids[i], i) for i, n in used if n > 1 and ids[i] not in been), default=None)
    if best is None:
        return
    n, path, fid = -best[0], best[1], best[2]
    count = func.count(func.distinct(Relationship.src_file_id))
    top = g.db.execute(select(Relationship.dst_symbol_id, count, func.max(Relationship.confidence)).join(File, File.id == Relationship.src_file_id).where(*apart, Relationship.dst_file_id == fid, Relationship.dst_symbol_id.is_not(None), Relationship.confidence >= flows.SURE_ENOUGH).group_by(Relationship.dst_symbol_id).order_by(count.desc(), Relationship.dst_symbol_id).limit(1)).first()
    s = g.symbol(top[0]) if top and top[1] > 1 else None
    f = g.file(path)
    about = _sentences(f.summary, 1) if f.summary and not f.summary.startswith("Defines ") else ""
    part = _text(say("tours.of-them-use", f"{top[1]:,}", s.name), _says(g.ref(s))) if s is not None else ""
    question = "" if s is None else say("tours.if-gave-back-something-else-which", s.name) if s.kind in FUNCTION_KINDS else say("tours.what-do-the-files-that-use", s.name)
    w.add(say("tours.what-much-of-the-code-relies", _base(path)), _text(say("tours.use-tests-not-counted", _many(n, 'other file'), _base(path)), about, part), say("tours.counted-from-the-relationships-between-files"), path, s.start_line if s is not None else 1, s.end_line if s is not None else 0, s, how_sure(top[2]) if s is not None else "verified", question)


def _stored_data(w: _Writer, g: RepoGraph) -> None:
    models = [m for m in g.models() if not is_secondary(g.file_by_id(m.file_id).path)]
    models = [m for m in models if m.kind != "table"] or models
    if not models:
        return
    ids = [m.id for m in models][:400]
    links: dict[int, int] = defaultdict(int)
    for column in (Relationship.src_symbol_id, Relationship.dst_symbol_id):
        for i, n in g.db.execute(select(column, func.count()).where(Relationship.version_id == g.v.id, Relationship.kind.in_(("relates", "queries")), column.in_(ids)).group_by(column)):
            links[i] += n
    told = " ".join(s["title"] for s in w.stops)
    m = min(models, key=lambda m: (re.search(rf"\b{re.escape(m.name)}\b", told) is not None, -links[m.id], m.id))
    fields = [x["name"] for x in (m.meta or {}).get("fields", [])]
    names = list(dict.fromkeys(x.name for x in models))
    others = [n for n in names if n != m.name]
    path = g.file_by_id(m.file_id).path
    w.add(say("tours.what-it-stores"), _text(say("tours.the-code-describes-of-stored-data", _many(len(names), 'kind'), _names(names, 6)) if others else say("tours.the-code-describes-one-kind-of", m.name), f"{m.name}: {_lower(_says(g.ref(m)))}" if _says(g.ref(m)) else "", say("tours.it-holds", _names(fields, 6)) if fields else ""),
          say("tours.is-described-here", m.name), path, m.start_line, m.end_line, m, "verified", say("tours.which-part-of-points-to-other", m.name) if others and any(re.search(r"_ids?$|[a-z]Ids?$", x) for x in fields) else "")


def _tests(w: _Writer, g: RepoGraph, ov: dict, f: dict | None) -> None:
    files = ov.get("counts", {}).get("tests", 0)
    if not files:
        return
    direct = (Relationship.version_id == g.v.id, Relationship.kind == "tests", Relationship.label == "direct", Relationship.src_symbol_id.is_not(None), Relationship.dst_symbol_id.is_not(None))
    in_flow = [s["id"] for s in f["steps"] if s["id"]] if f else []
    leads = {s["id"]: sum(x["from"] == s["step"] for x in f["steps"]) for s in f["steps"]} if f else {}
    q = select(Relationship).where(*direct).order_by(Relationship.confidence.desc(), Relationship.id)
    near = g.db.scalars(q.where(Relationship.dst_symbol_id.in_(in_flow)).limit(500)).all()
    e = max(near, key=lambda e: (leads[e.dst_symbol_id], e.confidence, -e.id), default=None) or g.db.scalar(q.limit(1))  # what leads to more says more
    have = say("tours.the-repository-has", _many(files, 'test file'))
    if e is None:
        path = g.db.scalar(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(True), File.parsed.is_(True)).order_by(File.lines.desc(), File.path).limit(1))
        if path:
            w.add(say("tours.how-it-is-tested"), _text(have, say("tours.none-of-them-calls-a-function")), say("tours.this-is-the-longest-of-them"), path)
        return
    tested = g.db.scalar(select(func.count(func.distinct(Relationship.dst_symbol_id))).where(*direct))
    test, target = g.symbol(e.src_symbol_id), g.symbol(e.dst_symbol_id)
    w.add(say("tours.how-it-is-tested"), _text(have, say("tours.tests-call-or-types-of-the", _many(tested, 'function')) if tested > 1 else "", say("tours.this-one-calls-on-line", test.name, target.name, e.line)), say("tours.is-part-of-the-behaviour-shown", target.name) if target.id in in_flow else say("tours.it-is-the-surest-link-from"),
          g.file_by_id(e.src_file_id).path, test.start_line, test.end_line, test, how_sure(e.confidence), say("tours.which-case-of-does-this-test", target.name))


def _go_on(w: _Writer, g: RepoGraph, ov: dict, c: flows.Catalogue, f: dict | None) -> None:
    been = {s["path"] for s in w.stops}
    left = [m for m in ov.get("modules", []) if m["layer"] not in ASIDE and m["key_files"] and not any(p.startswith(m["path"] + "/") if m["path"] else "/" not in p for p in been)]
    m = max(left, key=lambda m: (m["lines"], m["path"]), default=None)
    seen = {f["id"], *(s["continues"] for s in f["steps"])} if f else set()
    i = next((i for i, x in enumerate(c.flows) if not x.start.beside and x.id not in seen and len(x.steps) >= 2), None)
    more = say("tours.the-largest-part-this-tour-did", m['name'], _many(m['files'], 'file'), _many(m['lines'], 'line')) if m else ""
    if i is not None:
        x = flows.show(g, c, [i])[0]
        s = g.load([x["steps"][0]["id"]]).get(x["steps"][0]["id"])
        w.add(say("tours.where-to-go-on"), _text(say("tours.another-main-behaviour-is", x['name'], _leads(x)).strip(), more), say("tours.it-is-the-next-one-in"), x["path"], x["line"], s.end_line if s is not None else 0, s, x["certainty"])
    elif m is not None:
        w.add(say("tours.where-to-go-on"), more, say("tours.chosen-by-the-number-of-lines"), m["key_files"][0])


def _start(g: RepoGraph, c: flows.Catalogue) -> dict | None:
    ov, w = g.v.overview, _Writer(g)
    f = _main_flow(g, c)
    _what_it_is(w, ov)
    _where_it_starts(w, g, ov)
    if f is not None:
        _behaviour(w, g, f)
    _most_used(w, g, ov)
    _stored_data(w, g)
    _tests(w, g, ov, f)
    _go_on(w, g, ov, c, f)
    if not w.stops:
        return None
    return w.tour("start", say("tours.a-first-look-at", ov['name']), f"{_many(len(w.stops), 'stop')}" + (say("tours.with-as-the-example", f['name']) if f is not None else ".") + say("tours.read-from-the-source-nothing-was"))


# ---- generated tours ---------------------------------------------------------------------
_made = Bounded(8)  # version -> {id: tour}; a finished version never changes
_making = threading.Lock()


def _generated(g: RepoGraph) -> dict[str, dict]:
    key = (g.v.id, ENGINE_VERSION)
    hit = _made.get(key)
    if hit is None:
        with _making:
            hit = _made.get(key)
            if hit is None:
                c = flows.catalogue(g)
                near = [i for i, f in enumerate(c.flows) if not f.start.beside and len(f.steps) >= 2][:FLOW_TOURS * 2]
                found = [_start(g, c), *[t for f in flows.show(g, c, near) if (t := _of_flow(g, f)) and len(t["stops"]) >= 3][:FLOW_TOURS]]
                hit = {t["id"]: t for t in found if t}
                _made.put(key, hit)
    return hit


def _flow_tour(g: RepoGraph, flow_id: str) -> dict:
    c = flows.catalogue(g)
    i = next((i for i, f in enumerate(c.flows) if f.id == flow_id), None)
    t = _of_flow(g, flows.show(g, c, [i])[0]) if i is not None else None
    if t is None:
        raise NotFound("There is no such tour for this version.")
    return t


# ---- tours that people write ---------------------------------------------------------------
def _line_text(g: RepoGraph, f: File, line: int) -> str:
    return g.lines(f, line, line).strip()[:400]


def _anchor(g: RepoGraph, keys: _Keys, files: dict[str, File], stop: dict) -> dict:
    """A stop as it is stored, with the function around it and the text of its line, so that it can be found again."""
    f = files.get(stop["path"])
    if f is None:
        raise Refused(f"There is no file “{stop['path'][:200]}” in this version.")
    if stop["line"] > max(1, f.lines):
        raise Refused(f"{f.path} has only {_many(f.lines, 'line')}.")
    end = min(max(stop["line"], stop["end"]), max(1, f.lines))
    nodes = keys.of_file(f).by_id
    around = next((nodes[s.id] for s in g.enclosing(f, stop["line"], end) if s.id in nodes), None)
    return {"title": stop["title"], "text": stop["text"], "question": stop["question"], "path": f.path, "line": stop["line"], "end": end, "version": g.v.id, "snippet": _line_text(g, f, stop["line"]),
            "in": around.key if around is not None else "", "name": around.label if around is not None else "", "offset": stop["line"] - around.line if around is not None else 0}


def _files(g: RepoGraph, paths: set[str]) -> dict[str, File]:
    return {f.path: f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.path.in_(paths)))}


def _anchored(g: RepoGraph, stops: list[dict], before: list[dict]) -> list[dict]:
    keys, files, out = _Keys(g), _files(g, {s["path"] for s in stops if s["path"]}), []
    for s in stops:
        if s["path"]:
            out.append(_anchor(g, keys, files, s))
            continue
        old = next((x for x in before if s["was"] and x["path"] == s["was"] and x["title"] == s["title"]), None) or next((x for x in before if s["was"] and x["path"] == s["was"]), None)
        if old is None:
            raise Refused("Every stop needs a place in the code: give a path.")
        out.append(old | {k: s[k] for k in ("title", "text", "question")})  # its place has gone; what is known about it stays
    return out


def _find(g: RepoGraph, keys: _Keys, f: File | None, x: dict) -> tuple[int, str, str]:
    """(line in this version or 0, certainty, why)."""
    if f is None:
        return 0, "inferred", say("tours.is-not-in-this-version-any", x['path'])
    if x["version"] == g.v.id:
        return x["line"], "verified", ""
    lines = g.source(f).decode("utf-8", "replace").splitlines()
    same = [i for i, t in enumerate(lines, 1) if t.strip()[:400] == x["snippet"]] if x["snippet"] else []
    node = keys.of_file(f).by_key.get(x["in"]) if x["in"] else None
    if node is not None:
        line = max(1, min(node.line + x["offset"], len(lines) or 1))
        if line in same:
            return line, "verified", ""
        near = [i for i in same if node.line <= i < node.line + node.lines]
        return (near[0], "verified", "") if near else (line, "inferred", say("tours.the-code-in-has-changed-since", x['name']))
    if len(same) == 1:
        return same[0], "verified", ""
    if x["in"]:
        return 0, "inferred", say("tours.is-no-longer-in", x['name'], x['path'])
    if x["line"] in same:
        return x["line"], "verified", ""
    return max(1, min(x["line"], len(lines) or 1)), "inferred", say("tours.this-line-has-changed-since-the")


def _shown(g: RepoGraph, t: Tour) -> dict:
    keys, files, stops = _Keys(g), _files(g, {x["path"] for x in t.stops}), []
    for x in t.stops:
        f = files.get(x["path"])
        line, certainty, why = _find(g, keys, f, x)
        base = {"title": x["title"], "text": x["text"], "why": why, "question": x["question"], "certainty": certainty}
        if not line or f is None:
            stops.append(base | {"path": "", "line": 1, "end": 1, "key": "", "symbol": {}, "was": x["path"]})
            continue
        end = min(max(1, f.lines), line + x["end"] - x["line"])
        nodes = keys.of_file(f).by_id
        s = next((s for s in g.enclosing(f, line, max(line, end)) if s.id in nodes), None)
        stops.append(base | {"path": f.path, "line": line, "end": max(line, end), "key": keys.of(f, s.id if s is not None else None), "symbol": g.ref(s) if s is not None else {}})
    return {"id": str(t.id), "title": t.title, "text": t.text, "own": True, "shared": t.shared, "stops": stops}


def _mine(g: RepoGraph, user_id: str, tour_id: str) -> Tour:
    t = g.db.scalar(select(Tour).where(Tour.id == int(tour_id), Tour.repository_id == g.repo.id, Tour.user_id == user_id)) if re.fullmatch(r"[1-9][0-9]{0,17}", tour_id) else None
    if t is None:
        raise NotFound("Tour not found.")
    return t


def _visible(g: RepoGraph, user_id: str, tour_id: str) -> Tour:
    t = g.db.scalar(select(Tour).where(Tour.id == int(tour_id), Tour.repository_id == g.repo.id, or_(Tour.user_id == user_id, Tour.shared.is_(True)))) if re.fullmatch(r"[1-9][0-9]{0,17}", tour_id) else None
    if t is None:
        raise NotFound("Tour not found.")
    return t


def create(g: RepoGraph, user_id: str, title: str, text: str, stops: list[dict]) -> dict:
    if g.db.scalar(select(func.count()).select_from(Tour).where(Tour.repository_id == g.repo.id, Tour.user_id == user_id)) >= MOST_TOURS:
        raise Full(f"You can keep {MOST_TOURS} tours for a repository. Remove one to add another.")
    t = Tour(user_id=user_id, repository_id=g.repo.id, title=title, text=text, stops=_anchored(g, stops, []))
    g.db.add(t)
    g.db.commit()
    return _with_author(g, user_id, t)


def change(g: RepoGraph, user_id: str, tour_id: str, title: str | None, text: str | None, stops: list[dict] | None, shared: bool | None = None) -> dict:
    t = _mine(g, user_id, tour_id)
    t.shared = shared if shared is not None else t.shared
    t.title = title if title is not None else t.title
    t.text = text if text is not None else t.text
    if stops is not None:
        t.stops = _anchored(g, stops, t.stops)
    g.db.commit()
    return _with_author(g, user_id, t)


def remove(g: RepoGraph, user_id: str, tour_id: str) -> None:
    g.db.delete(_mine(g, user_id, tour_id))
    g.db.commit()


# ---- answers -----------------------------------------------------------------------------------
def _head(tour_id: str, title: str, text: str, own: bool, stops: int) -> dict:
    return {"id": tour_id, "title": title, "text": text, "own": own, "stops": stops, "minutes": max(1, math.ceil(stops * 0.7))}


def listing(g: RepoGraph, user_id: str) -> dict:
    """The first tour, then those that the person wrote, then the main flows."""
    made = [_head(t["id"], t["title"], t["text"], False, len(t["stops"])) for t in _generated(g).values()]
    rows = g.db.execute(select(Tour, User.name).join(User, User.id == Tour.user_id).where(Tour.repository_id == g.repo.id, or_(Tour.user_id == user_id, Tour.shared.is_(True))).order_by(Tour.id))
    own = [_head(str(t.id), t.title, t.text, True, len(t.stops)) | {"shared": t.shared, "mine": t.user_id == user_id, "author": name or "Somebody"} for t, name in rows]
    first = [t for t in made if t["id"] == "start"]
    return {"tours": [*first, *own, *(t for t in made if t["id"] != "start")]}


def _with_author(g: RepoGraph, user_id: str, t: Tour) -> dict:
    return _shown(g, t) | {"mine": t.user_id == user_id, "author": g.db.scalar(select(User.name).where(User.id == t.user_id)) or "Somebody"}


def tour(g: RepoGraph, user_id: str, tour_id: str) -> dict:
    hit = _generated(g).get(tour_id) if tour_id == "start" or tour_id.startswith("flow-") else None
    if hit is not None:
        return hit
    return _flow_tour(g, tour_id.removeprefix("flow-")) if tour_id.startswith("flow-") else _with_author(g, user_id, _visible(g, user_id, tour_id))


__all__ = ["MOST_TOURS", "Full", "Refused", "change", "create", "listing", "remove", "tour"]
