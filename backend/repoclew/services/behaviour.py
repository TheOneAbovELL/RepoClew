"""What a function or a class does to the world around it: effects, errors, what it needs and what it leaves behind.

Effects of called functions count too, with the path of calls that leads to them. The walk is bounded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..intel.flow_effects import effect_of
from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..models import Relationship, Symbol
from .graph import RepoGraph, how_sure, kind_of
from .reader import Fn, Reader

DEPTH, FUNCTIONS, MAX_EFFECTS, MAX_RAISES = 4, 40, 60, 40
SHOWN_AS = {"response": "output", "page": "output"}
FRAMEWORK_ERRORS = {"HTTPException": "The web framework turns it into an answer with an error code.", "Http404": "Django turns it into a “not found” answer.", "PermissionDenied": "Django turns it into a “not allowed” answer.", "ResponseStatusException": "Spring turns it into an answer with an error code.",
                    "HttpException": "The web framework turns it into an answer with an error code.", "NotFoundException": "The web framework may turn it into a “not found” answer."}
PARENTS = {"KeyError": "LookupError", "IndexError": "LookupError", "FileNotFoundError": "OSError", "PermissionError": "OSError", "FileExistsError": "OSError", "ConnectionError": "OSError", "TimeoutError": "OSError", "IOError": "OSError", "UnicodeDecodeError": "ValueError", "UnicodeError": "ValueError",
           "JSONDecodeError": "ValueError", "ZeroDivisionError": "ArithmeticError", "OverflowError": "ArithmeticError", "ModuleNotFoundError": "ImportError", "NotImplementedError": "RuntimeError", "RecursionError": "RuntimeError", "UnboundLocalError": "NameError",
           "IllegalArgumentException": "RuntimeException", "IllegalStateException": "RuntimeException", "NullPointerException": "RuntimeException", "UnsupportedOperationException": "RuntimeException", "NumberFormatException": "IllegalArgumentException", "IndexOutOfBoundsException": "RuntimeException",
           "FileNotFoundException": "IOException", "ArgumentNullException": "ArgumentException", "TypeError": "Exception", "RangeError": "Error"}
ENDINGS = re.compile(r"^(close|__exit__|__aexit__|__del__|dispose|Dispose|DisposeAsync|destroy|shutdown|stop|cleanup|teardown|finalize|Close|Shutdown|Stop|ngOnDestroy|componentWillUnmount|disconnect|release|__destruct|deinit|drop|onDestroy|tearDown)$")
STARTINGS = re.compile(r"^(__init__|__new__|__enter__|__aenter__|constructor|init|setup|setUp|start|open|connect|initialize|ngOnInit|componentDidMount|__construct|afterPropertiesSet|onCreate|Start|Open|__post_init__)$")


@dataclass
class Visit:
    fn: Fn
    chain: list[tuple[Fn, dict]]  # the calls that lead here: (function, its call)
    confidence: float


class Walk:
    """The functions that run when some function runs, nearest first."""

    def __init__(self, g: RepoGraph, reader: Reader, roots: list[Fn], depth: int = DEPTH, most: int = FUNCTIONS):
        self.g, self.r, self.cut = g, reader, False
        self.visits: list[Visit] = [Visit(fn, [], 1.0) for fn in roots]
        seen = {fn.key for fn in roots}
        level = list(self.visits)
        for _ in range(depth):
            wanted: list[tuple[Visit, dict, Symbol, float]] = []
            for v in level:
                for i, found in reader.targets(v.fn).items():
                    c = v.fn.calls[i]
                    for e, s in found[:3]:
                        body = reader.body_of(s, c)[0]
                        if e.kind in ("calls", "renders") and kind_of(e) != "publishes" and body.kind in FUNCTION_KINDS and c["live"]:
                            wanted.append((v, c, body, v.confidence * e.confidence * (0.8 if c["nested"] else 1)))
            if not wanted:
                break
            reader.want(reader.place(body) for _, _, body, _ in wanted)
            level = []
            for v, c, body, conf in wanted:
                fn = reader.of(body)
                if fn is None or fn.key in seen:
                    continue
                if len(self.visits) >= most:
                    self.cut = True
                    break
                seen.add(fn.key)
                level.append(Visit(fn, [*v.chain, (v.fn, c)], conf))
            self.visits += level
        else:
            self.cut = self.cut or bool(level)


def _short(t: str, limit: int = 90) -> str:
    return t if len(t) <= limit else t[: limit - 1] + "…"


def effects_of(g: RepoGraph, walk: Walk) -> list[dict]:
    out: dict[tuple, dict] = {}

    def add(v: Visit, kind: str, text: str, line: int, conf: float, when: list[dict]) -> None:
        through = [g.ref(fn.symbol) | {"at": fn.file.path, "line": c["line"]} for fn, c in v.chain[1:] if fn.symbol is not None]
        if v.chain and v.fn.symbol is not None:
            through.append(g.ref(v.fn.symbol) | {"at": v.chain[-1][0].file.path, "line": v.chain[-1][1]["line"]})
        if v.chain:
            when = v.chain[0][1]["if"] or when
        out.setdefault((kind, v.fn.file.path, line, text), {"kind": kind, "text": text, "path": v.fn.file.path, "line": line, "through": through, "certainty": how_sure(conf), "confidence": round(conf, 3), "when": [{"text": c["text"], "line": c["line"]} for c in when[-3:]]})

    for v in walk.visits:
        targets = walk.r.targets(v.fn)
        for i, c in enumerate(v.fn.calls):
            if not c["live"]:
                continue
            found = targets.get(i, [])
            conf = v.confidence * (0.8 if c["nested"] else 1)
            special = False
            for e, s in found:
                if walk.r.is_query(c, e, s):
                    verb = {"reads": "Reads", "writes": "Changes"}.get(e.label, "Reads or changes")
                    add(v, "database", f"{verb} {s.name}: {_short(c['text'])}", c["line"], conf * e.confidence, c["if"])
                    special = True
                elif kind_of(e) == "publishes":
                    add(v, "process", f"Hands work to {s.name}, which runs later", c["line"], conf * e.confidence, c["if"])
                    special = True
                elif e.kind == "requests":
                    add(v, "network", f"Sends {e.label or 'a request'}", c["line"], conf * e.confidence, c["if"])
                    special = True
            if special or any(e.confidence >= 0.8 and e.kind in ("calls", "renders") for e, _ in found):
                continue
            x = effect_of(v.fn.file.language, c["callee"], any(a["index"] >= 0 for a in c["args"]), c["lib"])
            if x is not None:
                add(v, SHOWN_AS.get(x.kind, x.kind), f"{x.text}: {_short(c['text'])}", c["line"], conf * (1 if x.sure else 0.85), c["if"])
        for n, name, line in _records(walk.r, v.fn):
            add(v, "database", f"Changes {n['n']}.{n['w']}, a field of a stored {name}. It is kept when the change is saved", line, v.confidence * 0.8, [])
        for x in walk.r.changes(v.fn):
            if x["what"] == "argument" and v.chain:
                continue  # which object that is depends on the caller
            if x["what"] == "field" and any(fn.symbol is not None and fn.symbol.kind == "constructor" for fn in [v.fn, *(fn for fn, _ in v.chain[1:])]) and v.chain:
                continue  # the object is being made here, so nobody has seen another state of it
            owner = g.symbol(v.fn.symbol.parent_id).name if v.chain and x["what"] == "field" and v.fn.symbol is not None and v.fn.symbol.parent_id else ""
            text = {"field": f"Changes the field {x['field']} of {owner}" if owner else f"Changes the field {x['name']}", "argument": f"Changes {x['name']}, which the caller passed in", "outside": f"Changes {x['name']}, which is shared with other functions"}[x["what"]]
            add(v, "state", text, x["line"], v.confidence * (1 if x["sure"] else 0.8), [])
    return sorted(out.values(), key=lambda e: (len(e["through"]), e["path"], e["line"]))


def _records(reader: Reader, fn: Fn) -> list[tuple[dict, str, int]]:
    """Fields that are written on an object that came out of the database: (node, name of the model, line)."""
    loaded: dict[str, str] = {}
    targets = reader.targets(fn)
    for i, n in enumerate(fn.nodes):
        for a, *_ in fn.into.get(i, []) if n["k"] == "def" and not n.get("w") else []:
            if fn.nodes[a]["k"] == "call":
                c = fn.calls[fn.nodes[a]["call"]]
                for e, s in targets.get(fn.nodes[a]["call"], []):
                    if reader.is_query(c, e, s):
                        loaded[n["n"]] = s.name
    return [(n, loaded[n["n"]], n["l"]) for n in fn.nodes if n["k"] == "def" and n.get("w") and not n["w"].startswith("#") and n["n"] in loaded]


class Handlers:
    """Whether a handler catches an error type, using the class hierarchy that is in the repository."""

    def __init__(self, g: RepoGraph):
        self.g = g
        self._above: dict[str, set[str]] = {}

    def above(self, name: str) -> set[str]:
        if name not in self._above:
            out, todo = {name}, [name]
            while todo and len(out) < 20:
                x = todo.pop()
                bases = [PARENTS[x]] if x in PARENTS else []
                if s := next((s for s in self.g.named([x], 5)[x] if s.kind in TYPE_KINDS), None):
                    bases += [re.split(r"\.|::|\\", re.sub(r"[<\[(].*", "", b))[-1] for b in s.bases or []]
                todo += [b for b in bases if b not in out]
                out |= set(bases)
            self._above[name] = out
        return self._above[name]

    def match(self, kind: str, caught: list[dict]) -> dict | None:
        for h in caught:
            if h["all"] or kind and self.above(kind) & set(h["types"]):
                return h
        return None


def raises_of(g: RepoGraph, walk: Walk) -> tuple[list[dict], bool]:
    """(errors that can arise with the place that catches them, whether callers had to be left out)."""
    handlers, out, escaping, cut = Handlers(g), {}, [], False
    for v in walk.visits:
        for r in v.fn.facts["raises"]:
            kind = r["type"]
            hit, place = handlers.match(kind, r["caught"]), v.fn
            if hit is None:
                for fn, c in reversed(v.chain):
                    if (hit := handlers.match(kind, c["caught"])) is not None:
                        place = fn
                        break
            row = {"type": kind or ("panic" if r["panic"] else "an error whose type is not visible"), "path": v.fn.file.path, "line": r["line"], "text": r["text"], "when": [{"text": c["text"], "line": c["line"]} for c in r["if"][-3:]], "again": r["again"],
                   "raised_in": g.ref(v.fn.symbol) if v.fn.symbol is not None else {}, "handled_by": None, "escapes": hit is None, "certainty": how_sure(v.confidence), "confidence": round(v.confidence, 3)}
            if hit is not None:
                row["handled_by"] = _handler(g, place, hit)
            elif kind in FRAMEWORK_ERRORS:
                row["handled_by"] = {"name": "the framework", "path": "", "line": 0, "text": FRAMEWORK_ERRORS[kind], "symbol": {}}
                row["certainty"] = "inferred"
            else:
                escaping.append((row, kind))
            out.setdefault((row["type"], row["path"], row["line"]), row)
    if escaping:
        cut = _outside(g, walk, handlers, escaping)
    return list(out.values())[:MAX_RAISES], cut


def _handler(g: RepoGraph, fn: Fn, h: dict) -> dict:
    return {"name": fn.symbol.name if fn.symbol is not None else fn.file.path, "path": fn.file.path, "line": h["line"], "text": "Catches " + (" or ".join(h["types"]) or "every error"), "symbol": g.ref(fn.symbol) if fn.symbol is not None else {}}


def _outside(g: RepoGraph, walk: Walk, handlers: Handlers, escaping: list[tuple[dict, str]]) -> bool:
    """Look for handlers in the callers of the function, two levels up, and among handlers registered for a type."""
    for row, kind in escaping:
        for s in g.named([kind], 3)[kind] if kind else []:
            rows = [e for e in g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind.in_(("handles", "references")), limit=20) if kind_of(e) == "handles" and e.src_symbol_id]
            if rows:
                h = g.symbol(rows[0].src_symbol_id)
                row["handled_by"] = {"name": h.name, "path": g.file_by_id(h.file_id).path, "line": h.start_line, "text": f"Registered for {kind}", "symbol": g.ref(h)}
                row["certainty"] = "inferred"
    level, cut = [v.fn for v in walk.visits if not v.chain], False
    seen = {fn.key for fn in level}
    for _ in range(2):
        places = []
        for fn in level:
            rows = [e for e in walk.r.callers(fn.symbol, 9) if e.kind == "calls"] if fn.symbol is not None else []
            cut |= len(rows) > 8
            places += [(g.file_by_id(e.src_file_id), e.line, e) for e in rows[:8]]
        walk.r.want((f, line) for f, line, _ in places)
        following = []
        for f, line, e in places:
            caller = walk.r.at(f, line)
            if caller is None:
                continue
            for i, found in walk.r.targets(caller).items():
                if not any(x.id == e.id for x, _ in found):
                    continue
                for row, kind in escaping:
                    if row["handled_by"] is None and (h := handlers.match(kind, caller.calls[i]["caught"])) is not None:
                        row["handled_by"] = _handler(g, caller, h) | {"note": "Other callers may not catch it."}
                        row["certainty"] = "inferred" if e.confidence < 0.95 else row["certainty"]
            if caller.key not in seen:
                seen.add(caller.key)
                following.append(caller)
        level = following
        if not level or all(row["handled_by"] for row, _ in escaping):
            break
    return cut


def guards_of(g: RepoGraph, s: Symbol) -> list[dict]:
    """What runs before a handler: middleware, dependencies and filters, in the order that the index knows."""
    out: dict[tuple, dict] = {}
    rows = _same_side(g, s, g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind == "guards", limit=60))
    for x, e in sorted(zip(g.links(rows, False), rows, strict=True), key=lambda p: (_order(p[1]), p[1].line)):
        ref = x["symbol"] or {}
        out.setdefault((ref.get("id") or x["label"], x["at"]), {"name": ref.get("name") or x["label"], "symbol": ref, "path": x["at"], "line": e.line, "text": ref.get("summary") or x["label"] or e.provenance, "certainty": x["certainty"], "how": e.provenance})
    if s.id in g.handlers():
        for x, e in _everywhere(g, s):
            ref = x["symbol"] or {}
            out.setdefault((ref.get("id") or x["label"], x["at"]), {"name": ref.get("name") or x["label"], "symbol": ref, "path": x["at"], "line": e.line, "text": ref.get("summary") or x["label"] or e.provenance, "certainty": "inferred", "how": e.provenance})
        out = dict(sorted(out.items(), key=lambda kv: _position(kv[1]["how"])))
    if s.kind in FUNCTION_KINDS:
        injected = [e for e in g.edges(Relationship.src_symbol_id == s.id, Relationship.kind == "calls", limit=200) if "dependency injection" in f"{e.provenance} {e.label}"]
        for x, e in zip(g.links(injected, True), injected, strict=True):
            ref = x["symbol"] or {}
            if ref and not any(v["symbol"].get("id") == ref["id"] for v in out.values()):
                out[(ref["id"], x["at"])] = {"name": ref["name"], "symbol": ref, "path": x["at"], "line": e.line, "text": ref["summary"], "certainty": x["certainty"], "how": "Asked for as a parameter; the framework runs it first"}
    if s.parent_id and s.id in g.handlers() and g.file_by_id(s.file_id).language in ("java", "kotlin"):
        for m in g.members([s.parent_id], 200):  # Spring fills the model with these before each handler of the controller
            marks = " ".join(map(str, (m.meta or {}).get("decorators", [])))
            if m.id != s.id and m.id not in g.handlers() and (hit := re.search(r"@(ModelAttribute|InitBinder)\b", marks)):
                ref = g.ref(m)
                out.setdefault((m.id, ref["path"]), {"name": m.name, "symbol": ref, "path": ref["path"], "line": m.name_line or m.start_line, "text": ref["summary"], "certainty": "verified", "how": f"@{hit[1]}: the framework runs it before each handler of this class"})
    if s.id in g.handlers():  # a decorator such as login_required wraps the handler, so its code runs first
        rows = [e for e in g.edges(Relationship.src_symbol_id == s.id, Relationship.kind.in_(("references", "calls")), limit=200) if "decorated by" in f"{e.label} {e.provenance}"]
        for x, e in zip(g.links(rows, True), rows, strict=True):
            ref = x["symbol"] or {}
            if ref.get("kind") in FUNCTION_KINDS and not re.fullmatch(r"route|get|post|put|patch|delete|head|options|api_view|action|websocket|add_url_rule|command", ref["name"]) and not any(v["symbol"].get("id") == ref["id"] for v in out.values()):
                out[(ref["id"], x["at"])] = {"name": ref["name"], "symbol": ref, "path": x["at"], "line": e.line, "text": ref["summary"], "certainty": "inferred", "how": "Written above the handler as a decorator, so its code usually runs first"}
    return list(out.values())[:30]


def _same_side(g: RepoGraph, s: Symbol, rows: list[Relationship]) -> list[Relationship]:
    """Without checks that a test puts in front of the program's own handlers: they are not there when it really runs."""
    if g.file_by_id(s.file_id).is_test:
        return rows
    g.load_files(e.src_file_id for e in rows)
    return [e for e in rows if not g.file_by_id(e.src_file_id).is_test]


def _everywhere(g: RepoGraph, s: Symbol) -> list[tuple[dict, Relationship]]:
    """Checks in front of a whole application are stored once, with the file that registers them.

    They count for ``s`` when that file leads to it through imports, or when the repository has only one such file.
    """
    rows = _same_side(g, s, g.edges(Relationship.kind == "guards", Relationship.dst_symbol_id.is_(None), limit=120))
    homes = {e.dst_file_id for e in rows}
    if len(homes) > 1:
        reached, front = {s.file_id}, {s.file_id}
        for _ in range(5):  # walk from the handler to the files that import it
            front = {e.src_file_id for e in g.edges(Relationship.dst_file_id.in_(list(front)[:200]), Relationship.kind == "imports", limit=1000)} - reached
            reached |= front
            if not front:
                break
        rows = [e for e in rows if e.dst_file_id in reached]
    return sorted(zip(g.links(rows, False), rows, strict=True), key=lambda p: (_order(p[1]), p[1].line))


def _position(how: str) -> int:
    m = re.search(r"(\d+) of \d+ before", how)
    return int(m[1]) if m else 0  # without a place in the order it surrounds everything


def _order(e: Relationship) -> int:
    m = re.search(r"\d+", f"{e.provenance} {e.label}")
    return int(m[0]) if m else 0


def _tests(g: RepoGraph, ids: list[int]) -> list[dict]:
    rows = g.edges(Relationship.dst_symbol_id.in_(ids[:400]), Relationship.kind.in_(("tests", "calls")), Relationship.src_symbol_id.is_not(None), limit=400)
    found = g.load(e.src_symbol_id for e in rows)
    out = {}
    for e in rows:
        t = found.get(e.src_symbol_id)
        if t is not None and g.file_by_id(t.file_id).is_test:
            out.setdefault(t.id, g.ref(t) | {"certainty": how_sure(e.confidence)})
    return list(out.values())[:20]


def _type(g: RepoGraph, s: Symbol, reader: Reader) -> dict:
    """What a class consists of, what it builds on, who builds on it and who creates it."""
    members = g.members([s.id], 400)
    out: dict = {"members": [{"id": m.id, "name": m.name, "kind": m.kind, "line": m.name_line or m.start_line, "summary": g.ref(m)["summary"], "signature": m.signature} for m in sorted(members, key=lambda m: m.start_line)[:120]]}
    methods = [m for m in members if m.kind in FUNCTION_KINDS]
    fields: dict[str, dict] = {f["name"]: {"name": f["name"], "type": f.get("type", ""), "line": f.get("line") or s.start_line, "set_in": ""} for f in (s.meta or {}).get("fields", []) if f.get("name")}
    for a in (s.meta or {}).get("attrs", []):
        row = fields.setdefault(a["name"], {"name": a["name"], "type": "", "line": s.start_line, "set_in": ""})
        row |= {"type": a.get("type") or row["type"], "line": a.get("line") or row["line"], "set_in": a.get("set_in") or row["set_in"]} | {k: a[k] for k in ("access", "static", "const", "embedded") if a.get(k)}
    first = sorted(methods, key=lambda m: (m.kind != "constructor" and m.name not in ("__init__", "constructor"), m.start_line))[:25]
    reader.want(reader.place(m) for m in first)
    parts: list[dict] = []
    for m in first:
        fn = reader.of(m)
        if fn is None:
            continue
        targets = reader.targets(fn)
        for x in reader.changes(fn):
            if x["what"] == "field" and x["field"]:
                fields.setdefault(x["field"], {"name": x["field"], "type": "", "line": x["line"], "set_in": m.name})
        for i, n in enumerate(fn.nodes):
            if n["k"] != "def" or not n.get("own"):
                continue
            for a, *_ in fn.into.get(i, []):
                if fn.nodes[a]["k"] != "call":
                    continue
                for e, d in targets.get(fn.nodes[a]["call"], []):
                    owner = g.symbol(d.parent_id) if d.kind == "constructor" and d.parent_id else d
                    if owner.kind in TYPE_KINDS and owner.id != s.id:
                        parts.append({"field": n["own"], "symbol": g.ref(owner), "path": fn.file.path, "line": n["l"], "certainty": how_sure(e.confidence), "text": f"Creates its own {owner.name} and keeps it in {n['own']}"})
    held = [e for e in g.edges(Relationship.src_symbol_id == s.id, Relationship.kind == "references", limit=300) if e.label in ("has a", "has many")]
    typed = {re.sub(r"\W.*", "", f["type"]): f["name"] for f in fields.values() if f["type"]}
    for x, e in zip(g.links(held, True), held, strict=True):
        if (ref := x["symbol"]) and not any(p["symbol"]["id"] == ref["id"] for p in parts):
            name = typed.get(ref["name"]) or next((f["name"] for f in fields.values() if f["line"] == e.line or re.search(rf"\b{re.escape(ref['name'])}\b", f["type"])), "")
            parts.append({"field": name, "symbol": ref, "path": x["at"], "line": e.line, "certainty": x["certainty"], "text": f"{'Holds several' if e.label == 'has many' else 'Holds one'} {ref['name']}{f' in {name}' if name else ''}"})
    out["fields"] = list(fields.values())[:80]
    out["composition"] = list({(p["field"], p["symbol"]["id"]): p for p in parts}.values())[:30]
    related = g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind.in_(("inherits", "implements")), limit=100)
    out["implementations"] = [x["symbol"] | {"certainty": x["certainty"], "kind_of_link": x["kind"]} for x in g.links(related, False) if x["symbol"]][:60]
    out["builds_on"] = [x["symbol"] | {"certainty": x["certainty"], "kind_of_link": x["kind"]} for x in g.links(g.edges(Relationship.src_symbol_id == s.id, Relationship.kind.in_(("inherits", "implements")), limit=40), True) if x["symbol"]]
    own = {m.id: m.name for m in methods}
    rows = g.edges(Relationship.src_symbol_id.in_(list(own)[:400]), Relationship.kind == "overrides", limit=200)
    out["overrides"] = [{"name": own[e.src_symbol_id], "symbol": x["symbol"], "line": e.line, "certainty": x["certainty"]} for x, e in zip(g.links(rows, True), rows, strict=True) if x["symbol"]][:60]
    makers = [m.id for m in methods if m.kind == "constructor"]
    rows = sorted((e for e in g.edges(Relationship.dst_symbol_id.in_([s.id, *makers]), Relationship.kind == "calls", limit=200) if e.src_symbol_id not in own), key=lambda e: -e.confidence)
    out["created_by"] = sorted(({"symbol": x["symbol"] or {}, "path": x["at"], "line": e.line, "certainty": x["certainty"], "test": bool((x["symbol"] or x).get("test"))} for x, e in zip(g.links(rows, False), rows, strict=True)), key=lambda x: x["test"])[:30]
    out["lifecycle"] = [{"stage": "start" if STARTINGS.match(m.name) or m.kind == "constructor" else "end", "name": m.name, "line": m.name_line or m.start_line, "text": g.ref(m)["summary"] or ("Runs when an object is made" if m.kind == "constructor" else "")} for m in sorted(methods, key=lambda m: m.start_line) if m.kind == "constructor" or STARTINGS.match(m.name) or ENDINGS.match(m.name)]
    return out


def behaviour(g: RepoGraph, s: Symbol) -> dict:
    """The answer for one symbol. What is missing is said in ``limits``."""
    reader, limits = Reader(g, 3.0, FUNCTIONS + 30), {}
    out = {"symbol": g.ref(s), "effects": [], "raises": [], "requires": [], "ensures": [], "changes": [], "members": [], "implementations": [], "guards": guards_of(g, s), "tests": [], "settings": [], "limits": [], "truncated": False}
    if s.kind in FUNCTION_KINDS:
        own, base = [s], []
        rows = g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind == "overrides", limit=60)
        out["implementations"] = [x["symbol"] | {"certainty": x["certainty"], "kind_of_link": "overrides"} for x in g.links(rows, False) if x["symbol"]]
        base = g.edges(Relationship.src_symbol_id == s.id, Relationship.kind == "overrides", limit=20)
        out["builds_on"] = [x["symbol"] | {"certainty": x["certainty"], "kind_of_link": "overrides"} for x in g.links(base, True) if x["symbol"]]
    elif s.kind in TYPE_KINDS:
        out |= _type(g, s, reader)
        own = [m for m in g.members([s.id], 400) if m.kind in FUNCTION_KINDS][:25]
    else:
        own = []
    reader.want(reader.place(x) for x in own)
    roots = [fn for fn in (reader.of(x) for x in own) if fn is not None]
    if own and not roots:
        limits[next(iter(reader.why), "") or f"{s.name} has no body that could be read, so only its connections are shown."] = None
    walk = Walk(g, reader, roots)
    effects = effects_of(g, walk)
    raises, cut = raises_of(g, walk)
    out["effects"], out["raises"] = effects[:MAX_EFFECTS], raises
    if s.kind in FUNCTION_KINDS and roots:
        facts = roots[0].facts
        out["requires"] = [{"text": f"{p['name']} must be given", "line": facts["function"]["start"], "kind": "argument"} for p in facts["params"] if not p["optional"]] + [x | {"kind": "check"} for x in facts["requires"]]
        out["ensures"] = facts["ensures"]
        out["changes"] = [{"name": x["name"], "line": x["line"], "what": x["what"], "certainty": "verified" if x["sure"] else "inferred"} for x in reader.changes(roots[0])]
        for note in facts["notes"]:
            limits[note] = None
        if facts["yields"]:
            limits["It hands out values one at a time, so its body runs only as far as the caller asks."] = None
    elif roots:
        out["changes"] = [{"name": x["name"], "line": x["line"], "what": x["what"], "certainty": "verified" if x["sure"] else "inferred"} for fn in roots for x in reader.changes(fn) if x["what"] == "field"][:60]
    from .impact import covering

    ids = [s.id, *(m.id for m in own)]
    tied = [t["symbol"] | {"certainty": t["certainty"], "how": t["how"], "path": t["path"], "line": t["line"]} for t in covering(g, ids, 20)]
    seen = {t.get("id") for t in tied}
    out["tests"] = [*tied, *(t | {"how": "direct"} for t in _tests(g, ids) if t["id"] not in seen)][:20]
    reached = {v.fn.symbol.id: v for v in walk.visits if v.fn.symbol is not None}
    settings = {(x["name"], x["path"], x["read_by"].get("id")): x | {"through": [g.ref(fn.symbol) for fn, _ in v.chain[1:] if fn.symbol is not None] + ([g.ref(v.fn.symbol)] if v.chain else [])} for x in g.settings_of([*ids, *reached]) if (v := reached.get(x["read_by"].get("id"))) is not None}
    out["settings"] = sorted(settings.values(), key=lambda x: (len(x["through"]), not x["described"], x["name"]))[:40]
    lang = g.file_by_id(s.file_id).language
    if roots:
        limits["Effects are recognised by the names of well-known libraries. A library that is not known, or code chosen while the program runs, can do more than is listed."] = None
    if any(r["escapes"] and r["handled_by"] is None for r in raises):
        limits["“No handler found” means that none was found in this function or two levels of callers."] = None
    if lang == "go" and s.kind in FUNCTION_KINDS:
        limits["Go gives errors back as values. They are shown under what it returns, not as raised errors."] = None
    if s.kind in FUNCTION_KINDS and not raises and roots:
        limits["Errors that called libraries raise are not known."] = None
    if walk.cut or reader.full:
        limits[f"Called functions are followed {DEPTH} levels deep and up to {FUNCTIONS} functions."] = None
    if cut:
        limits["Not every caller was searched for a handler."] = None
    if (note := g.file_by_id(s.file_id).note):
        limits[note] = None
    out["limits"], out["truncated"] = list(limits), walk.cut or reader.full or len(effects) > MAX_EFFECTS
    return out


__all__ = ["Handlers", "Walk", "behaviour", "effects_of", "guards_of", "raises_of"]
