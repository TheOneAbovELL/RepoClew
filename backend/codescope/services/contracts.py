"""The fields of a web interface against their use, on both sides of a request.

One side is the handler: the literal keys that it answers with, or the fields of the type that it gives back, and what it
reads from the request. The other side is the code that sends the request: what it sends, and which fields of the answer it
reads, followed through variables, destructuring, returned values and arguments.

A field that is read and that no answer has is reported only when every answer of the handler can be read completely. One
object that is built elsewhere is enough to stay silent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..intel.fields import asks
from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..models import Endpoint, File, Relationship, Symbol
from . import analysis_jobs
from .graph import RepoGraph, how_sure
from .reader import Fn, Reader

MAX_SENDERS, MAX_DEPTH, MAX_READS = 12, 3, 200
SURE_LINK = 0.85  # below this it is not certain enough that the request reaches this handler
JS = {"javascript", "jsx", "typescript", "tsx", "vue", "svelte"}
_FETCH = re.compile(r"(?:(?:window|globalThis|self)\.)?fetch$")
_AXIOS = re.compile(r"axios(?:\.\w+)?$")
_PYTHON = re.compile(r"(?:requests|httpx|(?:self\.)?_?\w*(?:client|session|http))\.(?:get|post|put|patch|delete|request)$")
_RETURNS = re.compile(r"(?i)fastapi|flask|litestar|django|nest|fastify|laravel|symfony|next|hono|express-style")
_BUILT_IN = {"length", "size", "map", "forEach", "filter", "then", "catch", "json", "ok", "status", "items", "keys", "values", "get", "toString"}
_ALIASED = re.compile(r"(?i)\balias|JsonProperty|JsonIgnore|JsonNaming|SerializedName|serialize|@Expose|@Exclude|camel|computed_field|@property|\bto_representation|model_dump|SerializerMethodField")
_COMMON = {"error", "errors", "message", "detail", "details", "code", "status", "success", "msg"}  # often added by code around the handlers
_CATCH_ALL = re.compile(r":path\b|<path:|\*|\{\w+\+\}|\[\.\.\.")  # it takes every address that nothing else answers, so a request may be meant for another handler
_PLAIN = re.compile(r"(?i)^(?:list|sequence|set|iterable|page|collection|array|responseentity|actionresult|task|promise|optional|mono|flux|awaitable|observable|ienumerable|ilist)$")


@dataclass
class Read:
    name: str
    file: File
    line: int
    code: str
    symbol: Symbol | None
    confidence: float
    optional: bool = False
    declared: bool = False  # a field of a type that the caller gives to the answer, not a place that reads it


@dataclass
class Side:
    """What is known about one set of fields."""

    fields: dict[str, dict] = field(default_factory=dict)
    known: bool = False
    why: str = ""


def _type_name(said: str) -> str:
    """The type inside list[Order], ResponseEntity<List<Order>>, Promise<Order[]>. Empty when there is more than one."""
    names = [n for n in re.findall(r"[A-Za-z_]\w*", re.sub(r"\b\w+\.(?=\w)", "", said)) if not _PLAIN.match(n) and n not in ("None", "null", "undefined", "readonly", "typing", "models", "schemas")]
    return names[0] if len(set(names)) == 1 and re.match(r"[A-Z]", names[0]) else ""


def _fields_of(g: RepoGraph, name: str, near: File) -> tuple[list[dict], bool, Symbol | None]:
    """(fields of a type with their lines, whether these are all, the type). Fields of base types in the repository count too."""
    found = [s for s in g.named([name], 20)[name] if s.kind in TYPE_KINDS]
    g.load_files(s.file_id for s in found)
    found = [s for s in found if s.file_id == near.id or not g.file_by_id(s.file_id).is_test]
    here = [s for s in found if s.file_id == near.id]
    if not here:  # the one that this file imports
        imported = {e.dst_file_id for e in g.edges(Relationship.src_file_id == near.id, Relationship.kind == "imports", limit=300)}
        here = [s for s in found if s.file_id in imported] or (found if len(found) == 1 else [])
    if len(here) != 1:
        return [], False, None
    out, whole, todo, seen = [], True, [here[0]], set()
    while todo and len(seen) < 8:
        s = todo.pop()
        seen.add(s.id)
        f = g.file_by_id(s.file_id)
        said = g.lines(f, s.start_line, s.end_line)
        rows = said.split("\n")
        for a in (s.meta or {}).get("attrs", []) or [x | {"line": s.start_line} for x in (s.meta or {}).get("fields", [])]:
            if a.get("static") or a["name"].startswith("_") or a["name"] in ("model_config", "Config", "Meta"):
                continue
            line = rows[a["line"] - s.start_line] if 0 <= a["line"] - s.start_line < len(rows) else ""
            line = re.sub(r"=\s*Field\((?=\.\.\.|\)|(?!.*\bdefault)[a-z_]+\s*=).*", "", line)  # limits only, and no default
            optional = bool(re.search(r"\?\s*:|=(?!=)|\bOptional\b|\|\s*(None|null|undefined)\b|@Nullable", line))
            if all(a["name"] != x["name"] for x in out):
                out.append({"name": a["name"], "file": f, "line": a["line"], "optional": optional})
        whole = whole and not _ALIASED.search(said)
        for b in s.bases or []:
            base = re.split(r"[.\\]", re.sub(r"[<\[(].*", "", b))[-1]
            if base in ("BaseModel", "object", "Base", "DeclarativeBase", "TypedDict", "SQLModel", "NamedTuple"):
                continue
            up = [x for x in g.named([base], 5)[base] if x.kind in TYPE_KINDS and x.id not in seen]
            if len(up) == 1:
                todo.append(up[0])
            else:
                whole = False
    return out, whole and bool(out), here[0]


# ---- the handler ------------------------------------------------------------------------------------
def _stated_type(g: RepoGraph, e: Endpoint, s: Symbol) -> str:
    """The type that a handler gives back according to its head. Empty when it does not say."""
    f = g.file_by_id(s.file_id)
    said = " ".join(map(str, (s.meta or {}).get("decorators", [])))
    if m := re.search(r"response_model\s*=\s*([\w.\[\]| ]+)", said):
        return _type_name(m[1])
    if f.language == "python":
        m = re.search(r"->\s*([^:]+?)\s*:?\s*$", s.signature or "")
        return _type_name(m[1]) if m else ""
    if f.language in ("java", "kotlin", "csharp"):
        body = said + " " + (" ".join(map(str, g.symbol(s.parent_id).meta.get("decorators", []))) if s.parent_id else "")
        if f.language == "java" and not re.search(r"RestController|ResponseBody|Path\(", body) and "ResponseEntity" not in (s.signature or ""):
            return ""
        m = re.search(rf"([\w.<>\[\], ?]+)\s+{re.escape(s.name)}\s*\(", s.signature or "")
        return _type_name(re.sub(r"\b(public|private|protected|internal|static|final|async|virtual|override)\b", "", m[1])) if m else ""
    if f.language in ("typescript", "tsx"):
        m = re.search(r"\)\s*:\s*([\w<>\[\] |]+)", s.signature or "")
        return _type_name(m[1]) if m else ""
    return ""


def _uses(g: RepoGraph, f: File, library: bytes) -> bool:
    """Whether a file names a library. Flask and FastAPI write their routes alike."""
    return library in g.source(f)


def _answer(g: RepoGraph, e: Endpoint, s: Symbol, shape: dict | None) -> Side:
    f, side = g.file_by_id(s.file_id), Side()

    def put(name: str, file: File, line: int, when: str, source: str) -> None:
        have = side.fields.get(name)
        if have is None:
            side.fields[name] = {"name": name, "path": file.path, "line": line, "when": when, "source": source, "certainty": "verified" if source == "literal" else "inferred"}
        elif have["when"] != when:
            have["when"] = "both"

    stated = _stated_type(g, e, s)
    if stated:
        fields, whole, _ = _fields_of(g, stated, f)
        for x in fields:
            put(x["name"], x["file"], x["line"], "success", "type")
        side.known = whole
        side.why = "" if whole else f"The fields of {stated} cannot be read completely."
    for a in (shape or {}).get("answers", []):
        if stated and a["outcome"] != "error":
            continue  # the framework gives out the stated type, whatever the function hands over
        for k in a["keys"]:
            put(k["name"], f, k["line"], "success" if a["outcome"] == "either" else a["outcome"], "literal")
    if stated:
        return side
    good = [a for a in (shape or {}).get("answers", []) if a["outcome"] != "error"]
    if shape is None or not shape["supported"]:
        side.why = "The answers of this handler cannot be read from its source."
        return side
    side.known = bool(good) and not shape["open"]
    for a in shape["answers"]:
        if a["type"]:
            fields, whole, _ = _fields_of(g, a["type"], f)
            for x in fields:
                put(x["name"], x["file"], x["line"], a["outcome"] if a["outcome"] == "error" else "success", "type")
            side.known = side.known and whole and not a["open"]
        elif a["open"]:
            side.known = False
    if not side.known:
        side.why = "Other code can answer in its place." if shape["open"] else "An answer is put together elsewhere, so it can have more fields." if good else "No answer with fields was found."
    return side


def _request(g: RepoGraph, e: Endpoint, s: Symbol, shape: dict | None, reader: Reader) -> dict[str, Side]:
    """{"body", "query"}: what the handler reads, or what its types ask for."""
    f, out = g.file_by_id(s.file_id), {"body": Side(), "query": Side()}
    if _uses(g, f, b"fastapi"):
        fn, in_path = reader.of(s), set(re.findall(r"\{(\w+)\}", e.path))
        if fn is None:
            return out
        out["query"].known, models = True, []
        for p in fn.facts["params"]:
            said = p["text"]
            m = re.match(r"\w+\s*:\s*([^=]+)", said)
            stated = (m[1] if m else "").strip()
            if p["name"] in in_path or re.search(r"\b(Depends|Security|Header|Cookie|Request|Response|BackgroundTasks|WebSocket|Session)\b", said) or p["name"] in ("request", "self") and not stated:
                out["query"].known = out["query"].known and "Depends" not in said  # a dependency can read more
                continue
            name = _type_name(re.sub(r"Annotated\[([^,]+),.*", r"\1", stated))
            if name and name not in ("UUID", "Decimal", "Path", "Any") and not re.search(r"\b(Query|File|Form)\(", said):
                models.append(name)
            elif re.search(r"\b(File|Form|Body)\(", said):
                models.append("")
            else:
                out["query"].fields[p["name"]] = {"name": p["name"], "path": f.path, "line": s.name_line or s.start_line, "required": not p["optional"]}
        if len(models) == 1 and models[0]:
            fields, whole, _ = _fields_of(g, models[0], f)
            out["body"].known = whole
            out["body"].fields = {x["name"]: {"name": x["name"], "path": x["file"].path, "line": x["line"], "required": not x["optional"]} for x in fields}
        return out
    if shape is None or not shape["supported"]:
        return out
    guarded = bool(g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind == "guards", limit=1))
    for kind, side in out.items():
        x = shape[kind]
        side.fields = {k["name"]: {"name": k["name"], "path": f.path, "line": k["line"], "required": not k["optional"]} for k in x["keys"]}
        side.known = bool(x["keys"]) and not x["open"] and not guarded and not shape.get("open")
        side.why = "Code that runs before the handler can read the request too." if guarded else ""
    return out


# ---- the code that asks -------------------------------------------------------------------------------
class Consumer:
    """Follows the answer of a request through the code that asked for it."""

    def __init__(self, g: RepoGraph, reader: Reader):
        self.g, self.r = g, reader
        self.reads: list[Read] = []
        self.lost = False  # the answer goes somewhere that is not followed
        self.seen: set[tuple] = set()

    def run(self, e: Relationship) -> bool:
        """False when the way in which the request is sent is not known, so that nothing can be said about its answer."""
        fn = self.r.at(self.g.file_by_id(e.src_file_id), e.line)
        if fn is None:
            return False
        method = e.label.split(" ", 1)[0]
        calls = [c for c in fn.calls if c["line"] == e.line and asks(c["callee"], method) and any(a["index"] >= 0 for a in c["args"])]
        if len(calls) != 1:
            return False
        c, callee, js = calls[0], calls[0]["callee"], fn.file.language in JS
        stated = re.match(r"(?:await\s*)?[\w.$]+<([\w<>\[\]]+)>\(", c["text"]) if fn.file.language in ("typescript", "tsx", "vue") else None
        if stated:  # api.get<Order>(...): the type of the answer, whatever the client is
            self._expect(fn, stated[1], e.confidence)
        state = "fetch" if js and _FETCH.match(callee) else "axios" if js and _AXIOS.match(callee) else "python" if fn.file.language == "python" and _PYTHON.match(callee) else ""
        if state:
            self.follow(fn, c["result"], state, e.confidence, 0)
        return bool(state or stated)

    def follow(self, fn: Fn, start: int, state: str, conf: float, depth: int) -> None:
        todo = [(b, "item" if x == "each" else state) for b, x in self._out(fn, start, state)]
        self._inside(fn, start, state, conf)
        while todo:
            i, state = todo.pop()
            if (fn.key, i, state) in self.seen or len(self.reads) >= MAX_READS:
                continue
            self.seen.add((fn.key, i, state))
            n = fn.nodes[i]
            if n["k"] in ("def", "use", "param"):
                if n.get("w"):
                    continue
                if (nxt := self._part(fn, n, state, conf)) is None:
                    continue
                if n["k"] in ("def", "param"):
                    self._declared(fn, n, nxt, conf)
                    todo += [(u, nxt) for u, sure in fn.uses.get(i, []) if sure or state == "body"]
                else:
                    todo += [(b, "item" if x == "each" else nxt) for b, x in self._out(fn, i, nxt)]
                    self._inside(fn, i, nxt, conf)
            elif n["k"] == "arg":
                self._argument(fn, i, n, state, conf, depth, todo)
            elif n["k"] == "ret" and not n.get("nested") and depth < MAX_DEPTH:
                self._returned(fn, state, conf, depth)

    @staticmethod
    def _out(fn: Fn, i: int, state: str) -> list[tuple[int, str]]:
        """Where a value goes while it stays the same object, and the elements of a list."""
        out = []
        for b, how, _, change, part, lost in fn.out.get(i, []):
            if change == "each element" and state == "body":
                out.append((b, "each"))
            elif how == "assigned" and not lost and not part:
                out.append((b, ""))
        return out

    def _part(self, fn: Fn, n: dict, state: str, conf: float) -> str | None:
        """The state after the part that a node takes, or None when the way ends there."""
        part = n.get("p", "")
        if not part:
            return state
        if state in ("body", "item"):
            if part.startswith("#"):
                return "item"
            if part not in _BUILT_IN:
                self._read(fn, part, n["l"], n.get("source") or n["t"], conf, optional=n["k"] == "use" and n.get("role") == "condition")
            return None
        if state == "axios" and part == "data" or state == "python" and part == "json":
            return "body"
        return None

    def _read(self, fn: Fn, name: str, line: int, code: str, conf: float, optional: bool = False, declared: bool = False) -> None:
        self.reads.append(Read(name, fn.file, line, code, fn.symbol, conf, optional, declared))

    def _declared(self, fn: Fn, n: dict, state: str, conf: float) -> None:
        """``const order: Order = ...``: the fields of the type are what the author expects."""
        if state != "body" or fn.file.language not in ("typescript", "tsx", "vue"):
            return
        m = re.search(rf"\b{re.escape(n['n'])}\s*:\s*([\w<>\[\] ]+?)\s*=", n["t"]) or re.search(r"\bas\s+([\w<>\[\]]+)\s*;?$", n["t"])
        self._expect(fn, m[1] if m else "", conf)

    def _expect(self, fn: Fn, said: str, conf: float) -> None:
        if not (name := _type_name(said)):
            return
        fields, _, s = _fields_of(self.g, name, fn.file)
        for x in fields:
            if s is not None:
                self.reads.append(Read(x["name"], x["file"], x["line"], f"{x['name']} of {name}", s, conf, x["optional"], True))

    def _argument(self, fn: Fn, i: int, n: dict, state: str, conf: float, depth: int, todo: list) -> None:
        c = fn.calls[n["call"]]
        a = next(x for x in c["args"] if x["node"] == i)
        others = [fn.nodes[x["node"]]["t"] for x in c["args"] if x["index"] >= 0]
        if a["index"] == -1:
            if c["name"] in ("json", "get_json") and state in ("fetch", "python"):
                self._on(fn, c["result"], "body", conf, todo)
            elif c["name"] == "get" and state in ("body", "item") and others and (m := re.fullmatch(r"[\"']([^\"']+)[\"']", others[0])):
                self._read(fn, m[1], c["line"], c["text"], conf, optional=True)
            elif c["name"] == "raise_for_status" or c["name"] in ("catch", "finally"):
                self._on(fn, c["result"], state, conf, todo)
            elif c["name"] == "then" and others:
                if state == "fetch" and re.match(r"(?:async\s*)?\(?(\w+)(?:\s*:\s*\w+)?\)?\s*=>\s*\{?\s*(?:return\s+)?(?:await\s+)?\1\.json\(\)", others[0]):
                    self._on(fn, c["result"], "body", conf, todo)
                else:
                    self._callback(fn, others[0], c, state, conf)
            elif c["name"] in ("map", "forEach", "filter", "find", "some", "every", "flatMap") and state == "body" and others:
                self._callback(fn, others[0], c, "item", conf)
            return
        if depth >= MAX_DEPTH or state not in ("body", "item") or a["kw"]:
            return
        for e, s in self.r.targets(fn).get(n["call"], []):
            if e.kind != "calls" or e.confidence < SURE_LINK or s.kind not in FUNCTION_KINDS:
                continue
            into = self.r.of(s)
            if into is not None:
                shift = 1 if s.kind == "method" and into.file.language == "python" and into.facts["params"][:1] and into.facts["params"][0]["name"] in ("self", "cls") else 0
                for j, p in enumerate(into.nodes):
                    if p["k"] == "param" and p.get("slot") == a["index"] + shift:
                        self._enter(into, j, state, conf * e.confidence, depth + 1)

    def _enter(self, fn: Fn, i: int, state: str, conf: float, depth: int) -> None:
        nxt = self._part(fn, fn.nodes[i], state, conf)
        if nxt is not None:
            for u, _ in fn.uses.get(i, []):
                n = fn.nodes[u]
                if n["k"] == "use" and not n.get("w") and (fn.key, u, nxt) not in self.seen:
                    self.seen.add((fn.key, u, nxt))
                    if (after := self._part(fn, n, nxt, conf)) is not None:
                        for b, x in self._out(fn, u, after):
                            self._go(fn, b, "item" if x == "each" else after, conf, depth)

    def _go(self, fn: Fn, i: int, state: str, conf: float, depth: int) -> None:
        """Continue at one node of another function."""
        fn.out.setdefault(-1, [])
        before, fn.out[-1] = fn.out[-1], [(i, "assigned", True, "", "", False)]
        try:
            self.follow(fn, -1, state, conf, depth)
        finally:
            fn.out[-1] = before

    def _inside(self, fn: Fn, i: int, state: str, conf: float) -> None:
        """A field that is read from the answer without a variable in between: ``response.json()["total"]``."""
        if state not in ("body", "item"):
            return
        n = fn.nodes[i]
        said = n.get("source") or n["t"]
        for _, _, _, change, _, lost in fn.out.get(i, []):
            if not lost:
                continue
            name = change[4:] if change.startswith("its ") and change != "its a field" else ""
            if not name and change == "one element of it" and len(said) < 100:
                end = fn.calls[n["call"]]["end"] if "call" in n else n["l"]
                m = re.search(re.escape(said) + r"\)?\[[\"']([\w$-]+)[\"']\]", self.g.lines(fn.file, n["l"], end))
                name = m[1] if m else ""
            if name and name not in _BUILT_IN:
                self._read(fn, name, n["l"], self.g.lines(fn.file, n["l"], n["l"]).strip(), conf)

    def _on(self, fn: Fn, result: int, state: str, conf: float, todo: list) -> None:
        self._inside(fn, result, state, conf)
        todo += [(b, "item" if x == "each" else state) for b, x in self._out(fn, result, state)]

    def _callback(self, fn: Fn, said: str, c: dict, state: str, conf: float) -> None:
        """What a function that is written as an argument reads from its first parameter."""
        if "=>" not in said and not said.startswith("function"):
            return
        for x in (analysis_jobs.field_shapes(self.g, [("callback", fn.file, c["line"], said)], 1.5)[0] or [])[:60]:
            path = x["path"]
            if state == "axios":
                path = path[1:] if path[0] == "data" else []
            elif state not in ("body", "item"):
                path = []
            if path and path[0] not in _BUILT_IN:
                self._read(fn, path[0], x["line"], self.g.lines(fn.file, x["line"], x["line"]).strip(), conf, x["optional"])

    def _returned(self, fn: Fn, state: str, conf: float, depth: int) -> None:
        if fn.symbol is None:
            return
        if state == "body" and fn.file.language in ("typescript", "tsx") and (m := re.search(r"\)\s*:\s*([\w<>\[\] ]+)", fn.symbol.signature or "")):
            self._expect(fn, m[1], conf)
        rows = [e for e in self.r.callers(fn.symbol, 8) if e.kind == "calls" and e.confidence >= SURE_LINK]
        self.r.want((self.g.file_by_id(e.src_file_id), e.line) for e in rows)
        for e in rows:
            caller = self.r.at(self.g.file_by_id(e.src_file_id), e.line)
            if caller is None:
                continue
            for i, found in self.r.targets(caller).items():
                if any(x.id == e.id for x, _ in found):
                    self.follow(caller, caller.calls[i]["result"], state, conf * e.confidence, depth + 1)


# ---- both sides together ----------------------------------------------------------------------------------
def _senders(g: RepoGraph, e: Endpoint) -> list[Relationship]:
    if not e.symbol_id:
        return []
    rows = [x for x in g.edges(Relationship.dst_symbol_id == e.symbol_id, Relationship.kind == "requests", limit=400) if x.label == f"{e.method} {e.path}" or x.label.split(" ", 1)[-1] == e.path and e.method == "ANY"]
    g.load_files(x.src_file_id for x in rows)
    g.load(x.src_symbol_id for x in rows)
    return sorted(rows, key=lambda x: (g.file_by_id(x.src_file_id).is_test, -x.confidence, x.src_file_id, x.line))


def of_endpoints(g: RepoGraph, endpoints: list[Endpoint], seconds: float = 2.0) -> dict[int, dict]:
    """For each endpoint its fields on both sides. Endpoints that cannot be read at all are left out."""
    return {i: {k: v for k, v in x.items() if k != "reads"} for i, x in _read(g, endpoints, seconds).items()}


def lost(g_old: RepoGraph, g_new: RepoGraph, pairs: list[tuple[Endpoint, Endpoint]]) -> list[dict]:
    """Fields that an answer had in the old version and has no longer, and that code of the new version still reads;
    and fields that a handler has begun to need and that a request does not send."""
    before, after = _read(g_old, [a for a, _ in pairs], 2.0), _read(g_new, [b for _, b in pairs], 2.0)
    out = []
    for a, b in pairs:
        x, y = before.get(a.id), after.get(b.id)
        if x is None or y is None:
            continue
        had = {f["name"]: f for f in x["answer"]["fields"] if f["source"] != "framework" and f["when"] != "error"}
        has = {f["name"] for f in y["answer"]["fields"]}
        gone = {n for n in had if n not in has} if y["answer"]["complete"] else set()
        for name in sorted(gone):
            places = [p for p in y["reads"] if p["name"] == name]
            if not places:
                continue
            first, n = places[0], len(places)
            sure = first["certainty"] == "verified" and had[name]["certainty"] == "verified" and not first["declared"]
            fresh = sorted(has - {f["name"] for f in x["answer"]["fields"]})
            out.append({"level": "high" if sure and not first["test"] else "medium", "text": f"{b.method} {b.path} no longer answers with {name}{f' (new: {', '.join(fresh[:4])})' if fresh else ''}, but {n} place{'s' if n != 1 else ''} still {'read' if n != 1 else 'reads'} it.", "path": first["path"], "line": first["line"],
                        "kind": "removed answer field", "certainty": "verified" if sure else "inferred", "places": [{"path": p["path"], "line": p["line"]} for p in places[:30]]})
        needed = {(f["name"], f["where"]) for f in x["request"]["fields"] if f["required"]}
        for w in y["request"]["unmatched"]:
            if w["kind"] == "read, not sent" and (w["name"], w["where"]) not in needed:
                out.append({"level": "medium", "text": w["text"], "path": w["path"], "line": w["line"], "kind": "missing request field", "certainty": "inferred"})
    return out


def _read(g: RepoGraph, endpoints: list[Endpoint], seconds: float) -> dict[int, dict]:
    handlers = {e.id: g.symbol(e.symbol_id) for e in endpoints if e.symbol_id and e.symbol_id in g.handlers()}
    known = [e for e in endpoints if e.id in handlers]
    if not known:
        return {}
    places = {e.id: (g.file_by_id(s.file_id), s.name_line or s.start_line) for e in known for s in (handlers[e.id],)}
    senders = {e.id: _senders(g, e) for e in known}
    asked: list[tuple] = []
    for e in known:
        f, line = places[e.id]
        asked += [("answers", f, line, bool(_RETURNS.search(e.framework)) and not (f.language in JS and re.search(r"(?i)express", e.framework))), ("received", f, line, False)]
        asked += [("sent", g.file_by_id(x.src_file_id), x.line, x.label.split(" ", 1)[0]) for x in senders[e.id][:MAX_SENDERS]]
    shapes = iter(analysis_jobs.field_shapes(g, asked))
    reader = Reader(g, seconds, 80)  # its time begins now, after the analysis process has started
    reader.want((g.file_by_id(x.src_file_id), x.line) for e in known for x in senders[e.id][:MAX_SENDERS])
    out = {}
    for e in known:
        answer, received = next(shapes), next(shapes)
        sent = [next(shapes) for _ in senders[e.id][:MAX_SENDERS]]
        out[e.id] = _one(g, e, handlers[e.id], reader, answer, received, senders[e.id], sent)
    return {k: v for k, v in out.items() if v is not None}


def _place(g: RepoGraph, r: Read) -> dict:
    return {"path": r.file.path, "line": r.line, "code": r.code[:160], "symbol": g.ref(r.symbol) if r.symbol is not None else {}, "test": r.file.is_test, "declared": r.declared, "certainty": how_sure(r.confidence)}


def _one(g: RepoGraph, e: Endpoint, s: Symbol, reader: Reader, shape: dict | None, received: dict | None, senders: list[Relationship], sent: list[dict | None]) -> dict | None:
    answer = _answer(g, e, s, shape)
    fastapi = _uses(g, g.file_by_id(s.file_id), b"fastapi")
    if fastapi:
        answer.fields.setdefault("detail", {"name": "detail", "path": "", "line": 0, "when": "error", "source": "framework", "certainty": "inferred"})
    request = _request(g, e, s, received, reader)
    c, followed = Consumer(g, reader), 0
    for x in senders[:MAX_SENDERS]:
        if x.confidence >= SURE_LINK:
            followed += c.run(x)
    for name, x in answer.fields.items():
        x["read_by"] = [_place(g, r) for r in _unique(c.reads) if r.name == name][:20]
    unmatched, sure_address = [], e.confidence >= 0.95 and not _CATCH_ALL.search(g.lines(g.file_by_id(e.file_id), e.line, e.line))
    if answer.known and sure_address:
        for r in _unique(c.reads):
            if r.name in answer.fields or r.name in _COMMON or r.optional:  # an optional read already provides for a field that is not there
                continue
            literal = all(x["source"] == "literal" for x in answer.fields.values() if x["source"] != "framework")
            sure = "verified" if literal and r.confidence >= 0.95 and not r.declared else "inferred"
            verb = "expects" if r.declared else "reads"
            unmatched.append(_place(g, r) | {"name": r.name, "certainty": sure, "text": f"This {verb} {r.name}, and no answer of {e.method} {e.path} has a field with that name."})
    out_request, wrong = [], []
    for kind, side in request.items():
        by: dict[str, list[dict]] = {}
        for x, what in zip(senders, sent, strict=False):
            box = (what or {}).get(kind)
            if box is None or x.confidence < SURE_LINK:
                continue
            f = g.file_by_id(x.src_file_id)
            here = {"path": f.path, "symbol": g.ref(g.symbol(x.src_symbol_id)) if x.src_symbol_id else {}, "test": f.is_test, "certainty": how_sure(x.confidence)}
            for k in box["keys"]:
                by.setdefault(k["name"], []).append(here | {"line": k["line"]})
                if side.known and sure_address and k["name"] not in side.fields and not f.is_test and not box["many"]:
                    wrong.append(here | {"line": k["line"], "name": k["name"], "where": kind, "kind": "sent, not read", "certainty": "inferred", "text": f"This sends {k['name']}, and the handler of {e.method} {e.path} does not read a field with that name."})
            if kind == "body" and not box["open"] and not box["type"] and not box["call"] and not box["many"] and sure_address and not f.is_test:
                for name, y in side.fields.items():
                    if y["required"] and all(k["name"] != name for k in box["keys"]) and (side.known or fastapi):
                        wrong.append(here | {"line": box["line"], "name": name, "where": kind, "kind": "read, not sent", "certainty": "inferred", "text": f"{e.method} {e.path} needs {name}, and this request does not send it."})
        out_request += [y | {"where": kind, "sent_by": by.get(name, [])[:20]} for name, y in side.fields.items()]
    if not answer.fields and not out_request and not c.reads:
        return None
    limits = [x for x in (answer.why, *(y.why for y in request.values())) if x]
    if len(senders) > MAX_SENDERS:
        limits.append(f"The first {MAX_SENDERS} of {len(senders)} requests were read.")
    if senders and not followed:
        limits.append("The code that asks sends its request in a way that is not followed, so which fields it reads is not known.")
    if reader.full:
        limits.append("Not every place was read.")
    return {"reads": [_place(g, r) | {"name": r.name} for r in _unique(c.reads)], "answer": {"complete": answer.known, "fields": list(answer.fields.values()), "unmatched": unmatched[:40]}, "request": {"complete": request["body"].known, "fields": out_request, "unmatched": wrong[:40]}, "requests": len(senders), "limits": list(dict.fromkeys(limits))}


def _unique(reads: list[Read]) -> list[Read]:
    out: dict[tuple, Read] = {}
    for r in reads:
        have = out.get((r.name, r.file.id, r.line))
        if have is None or r.confidence > have.confidence:
            out[(r.name, r.file.id, r.line)] = r
    return sorted(out.values(), key=lambda r: (r.file.is_test, r.declared, r.file.path, r.line))


__all__ = ["lost", "of_endpoints"]
