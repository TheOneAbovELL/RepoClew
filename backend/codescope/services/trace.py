"""Following a value between functions, forwards to where it ends up or backwards to where it comes from.

Inside a function the facts of ``intel.flow_facts`` are used. Between functions a value travels as an argument, as a
returned value, in a field of an object, or in a web request. A value that entered a function from one call leaves
it only to that call. Everything is bounded, and what was cut or cannot be known is listed in ``limits``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import or_

from ..intel.flow import JS
from ..intel.flow_effects import ABOUT, KEEPS, SINKS, effect_of, source_of
from ..intel.library import argument
from ..intel.model import FUNCTION_KINDS
from ..models import File, Relationship, Symbol
from .graph import RepoGraph, how_sure, kind_of
from .reader import Fn, Reader
from .verdict import APART, NORMALISED, TEXT, UNKNOWN, built, compared, inside, judge

MAX_NODES, MAX_DEPTH, MAX_STACK = 120, 40, 6
MAX_CALLERS, MAX_READERS = 12, 12
ROLES = {"def": "assignment", "param": "parameter", "outer": "assignment", "arg": "argument", "ret": "returned", "cond": "condition", "page": "sink", "call": "argument", "use": "assignment"}
ALWAYS = "A value inside a list, a dictionary or an object is followed by the name of its field or key only, one level deep."

Key = tuple[int, int]


@dataclass(frozen=True)
class State:
    fn: Key
    node: int
    part: str = ""
    stack: tuple[tuple[Key, int], ...] = ()


class Tracer:
    def __init__(self, g: RepoGraph, backward: bool, reader: Reader, nodes: int = MAX_NODES):
        self.g, self.back, self.r, self.most = g, backward, reader, nodes
        self.fns: dict[Key, Fn] = {}
        self.out: dict[tuple[Key, int], dict] = {}
        self.edges: dict[tuple[str, str], dict] = {}
        self.seen: set[State] = set()
        self.limits: dict[str, None] = {}
        self.cut = False
        self.waiting: list[tuple[File, int, object]] = []

    # -- output ------------------------------------------------------------------
    def show(self, fn: Fn, i: int, came: dict | None, how: str, conf: float, change: str = "") -> dict | None:
        """The output node for a place, joined to the one it was reached from. None when there is no room."""
        at = (fn.key, i)
        node = self.out.get(at)
        if node is None:
            if len(self.out) >= self.most:
                self.cut = True
                return None
            n = fn.nodes[i]
            role = ROLES[n["k"]]
            if n["k"] == "use":
                role = {"argument": "argument", "returned": "returned", "condition": "condition"}.get(n.get("role", ""), "assignment")
            if n["k"] == "def" and n.get("own"):
                role = "field"
            text = n["t"]
            node = self.out[at] = {"id": f"n{len(self.out) + 1}", "path": fn.file.path, "line": n["l"], "name": n.get("n") or "", "text": text, "symbol": self.g.ref(fn.symbol) if fn.symbol is not None else {}, "role": role, "sink": "page" if n["k"] == "page" else "",
                                   "change": change, "certainty": how_sure(conf), "confidence": round(conf, 3), "source": ""}
        elif conf > node["confidence"]:
            node["confidence"], node["certainty"] = round(conf, 3), how_sure(conf)
        if change and not node["change"]:
            node["change"] = change
        if came is not None and came is not node:
            pair = (node["id"], came["id"]) if self.back else (came["id"], node["id"])
            self.edges.setdefault(pair, {"source": pair[0], "target": pair[1], "how": how, "certainty": "verified"})
        return node

    def by_id(self, ident: str) -> dict:
        return next(n for n in self.out.values() if n["id"] == ident)

    def connect(self, came: dict | None, node: dict | None, sure: float) -> None:
        if came is None or node is None or came is node:
            return
        pair = (node["id"], came["id"]) if self.back else (came["id"], node["id"])
        if (e := self.edges.get(pair)) is not None and sure < 0.95:
            e["certainty"] = "inferred"

    # -- the search ----------------------------------------------------------------
    def run(self, starts: list[tuple[Fn, int, str]]) -> None:
        work = []
        for fn, i, part in starts:
            self.fns[fn.key] = fn
            node = self.show(fn, i, None, "", 1.0)
            if node is not None:
                node["role"] = "origin" if not self.back else node["role"]
                work.append((State(fn.key, i, part), node, 1.0, 0))
        while work:
            if self.r.late:
                self.cut = True
                self.limits.setdefault("The search was stopped because it took too long, so more places can follow.")
                break
            following = []
            for state, node, conf, depth in work:
                if state in self.seen:
                    continue
                self.seen.add(state)
                if depth >= MAX_DEPTH or conf < 0.1:
                    self.cut = True
                    continue
                (self.backward if self.back else self.forward)(state, node, conf, depth, following)
            self.r.want((f, line) for f, line, _ in self.waiting)
            ready, self.waiting = self.waiting, []
            for f, line, then in ready:
                fn = self.r.at(f, line)
                if fn is not None:
                    self.fns.setdefault(fn.key, fn)
                then(fn, following)  # type: ignore[operator]
            work = following
        if self.r.full:
            self.cut = True
            self.limits.setdefault("Only a limited number of functions is read for one answer, so more places can follow.")
        if self.cut and len(self.out) >= self.most:
            self.limits.setdefault(f"Only the first {self.most} places are shown.")
        for f in list({f.file.path: f.file for f in self.fns.values() if f.file.note}.values())[:3]:
            self.limits.setdefault(f"{f.path}: {f.note}")
        for why in list(self.r.why)[:3]:
            self.limits.setdefault(why)

    def later(self, s: Symbol, then) -> None:  # noqa: ANN001
        self.waiting.append((*self.r.place(s), then))

    # -- forwards ---------------------------------------------------------------------
    def forward(self, st: State, node: dict, conf: float, depth: int, todo: list) -> None:
        fn = self.fns[st.fn]
        n = fn.nodes[st.node]
        if n["k"] in ("def", "param", "outer"):
            if n["k"] == "def" and (n.get("own") or n.get("outside")):
                self.fields(fn, n, st, node, conf, depth, "read")
            for u, sure in fn.uses.get(st.node, ()):
                use = fn.nodes[u]
                part = _through(st.part, use.get("p", ""))
                if part is None:
                    continue
                self.leave(fn, u, part, st.stack, node, conf * (1 if sure else 0.8), depth, todo, sure)
        elif n["k"] == "use":
            self.leave(fn, st.node, st.part, st.stack, node, conf, depth, todo)
        elif n["k"] == "call":
            self.leave(fn, st.node, st.part, st.stack, node, conf, depth, todo)
        elif n["k"] == "arg":
            self.pass_on(fn, st, node, conf, depth, todo)
        elif n["k"] == "ret":
            self.give_back(fn, st, node, conf, depth, todo)

    def leave(self, fn: Fn, i: int, part: str, stack: tuple, came: dict, conf: float, depth: int, todo: list, whole: bool = True, how: str = "", change: str = "", part_sure: bool = True) -> None:
        """From a use, or from the result of a call, to every place that receives the value."""
        for t, way, sure, said, dpart, lost in fn.out.get(i, ()):
            n = fn.nodes[t]
            now = "" if lost else part
            if dpart:
                now = dpart
            if n["k"] in ("def", "param") and n.get("p"):
                if now and now != n["p"]:
                    continue
                now = ""
            if n["k"] == "def" and n.get("w"):
                now, way = n["w"], "stored"
            if n["k"] == "def" and n.get("own"):
                way = "stored"
            if n["k"] == "arg" and not self.matters(fn, n):
                continue
            certain = conf * (1 if sure and part_sure else 0.8)
            label = how or {"arg": "passed", "ret": "returned"}.get(n["k"], way)
            if said and label in ("passed", "returned") and way == "transformed" and not how:
                label = "transformed"
            target = self.show(fn, t, came, label, certain, said or change)
            self.connect(came, target, 1 if sure and whole and part_sure and conf >= 0.95 * came["confidence"] else 0.8)
            if target is None:
                continue
            if n["k"] == "def" and n.get("w") in ("innerHTML", "outerHTML") and fn.file.language in JS:
                target["role"], target["sink"] = "sink", "page"
            if n["k"] == "def" and n.get("sink"):
                target["role"], target["sink"] = "sink", n["sink"]
            if n["k"] == "ret" and fn.symbol is not None and self.is_handler(fn.symbol):
                target["role"], target["sink"] = "sink", "response"
            if n["k"] == "arg":
                self.mark(fn, n, target)
                target["carried"] = came.get("carried") or came["name"]
                target["key"] = came.get("key") or now
            if n["k"] not in ("cond", "page"):
                todo.append((State(fn.key, t, now, stack), target, certain, depth + 1))

    def matters(self, fn: Fn, n: dict) -> bool:
        """False for the object of a call whose result nobody uses and whose code is not here: ``items`` in ``items.append(x)``."""
        i = n["call"]
        c = fn.calls[i]
        return any(a["index"] >= 0 and fn.nodes[a["node"]] is n for a in c["args"]) or bool(fn.out.get(c["result"])) or bool(self.r.targets(fn).get(i))

    def mark(self, fn: Fn, n: dict, target: dict) -> None:
        """Say so when an argument goes to something outside the program."""
        c = fn.calls[n["call"]]
        found = self.r.targets(fn).get(n["call"], [])
        if any(self.r.is_query(c, e, s) for e, s in found):
            target["role"], target["sink"] = "sink", "database"
            return
        if any(e.kind in ("calls", "renders") and e.confidence >= 0.8 for e, _ in found):
            return
        if (lib := c["lib"]) and (kind := lib["sinks"].get(argument(lib, next(a for a in c["args"] if fn.nodes[a["node"]] is n)))) in SINKS:
            target["role"], target["sink"] = "sink", kind
            return
        x = effect_of(fn.file.language, c["callee"])
        if x is None or x.kind not in SINKS:
            return
        if n is fn.nodes[next((a["node"] for a in c["args"] if a["index"] == -1), -1)] and any(a["index"] == -1 for a in c["args"]) and x.kind != "process":
            return  # the object that offers the operation, not something that is handed over
        target["role"], target["sink"] = "sink", x.kind

    def pass_on(self, fn: Fn, st: State, node: dict, conf: float, depth: int, todo: list) -> None:
        """An argument: into the function that is called, or through a call whose code is not here."""
        i = fn.nodes[st.node]["call"]
        c = fn.calls[i]
        arg = next(a for a in c["args"] if a["node"] == st.node)
        found = [(e, s) for e, s in self.r.targets(fn).get(i, []) if not self.r.is_query(c, e, s)]
        result = c["result"]
        step, unlikely = _step(c, arg) if not found else (0.0, False)
        if arg["index"] == -1:
            if ABOUT.match(c["name"]) and not step or node["sink"]:
                return
            known = bool(KEEPS.match(c["name"]) or step == 1) and not found
            if found:
                self.limits.setdefault("When a method of a value is called, the value itself is not followed into that method.")
            self.leave(fn, result, "", st.stack, node, conf * (1 if known else 0.8), depth, todo, how="transformed", change=f"{c['name']}()", part_sure=known)
            return
        bodies = [(e, s, *self.r.body_of(s, c)) for e, s in found]
        entered = False
        for e, _, body, fits in bodies[:4]:
            if body.kind not in FUNCTION_KINDS:
                continue  # a type without a constructor in the source
            entered = True
            later = kind_of(e) == "publishes"
            if (fn.key, i) in st.stack:
                self.limits.setdefault(f"{body.name} calls itself. Each call is followed once.")
                continue
            if len(st.stack) >= MAX_STACK:
                self.cut = True
                self.limits.setdefault(f"Calls are followed {MAX_STACK} levels deep.")
                continue
            sure = (1.0 if e.confidence >= 0.95 else e.confidence) * fits
            self.later(body, self._enter(fn, st, arg, c, body, node, conf * sure, sure, depth, later, e))
        made = c["new"] or any(s.kind not in FUNCTION_KINDS for _, s in found) or any(b.kind == "constructor" for _, _, b, _ in bodies)
        if step:
            self.leave(fn, result, "", st.stack, node, conf * step, depth, todo, how="transformed", change=f"{c['name']}()", part_sure=step == 1)
        elif made:
            field = arg["kw"] or ""
            self.leave(fn, result, field, st.stack, node, conf * 0.8, depth, todo, how="stored", change=f"inside the new {c['name']}", part_sure=False)
        elif not entered and not node["sink"] and not ABOUT.match(c["name"]) or node["sink"] == "response":
            if c["component"] or unlikely and node["sink"] != "response":
                return
            known = bool(KEEPS.match(c["name"]))
            if not known and node["sink"] != "response":
                self.limits.setdefault("The code of some called functions is not part of this repository or was not identified. What they give back is assumed to depend on what they receive, and is marked inferred.")
            self.leave(fn, result, "", st.stack, node, conf * (1 if known else 0.7), depth, todo, how="transformed", change=f"{c['name']}()", part_sure=known)

    def _enter(self, caller: Fn, st: State, arg: dict, c: dict, body: Symbol, node: dict, conf: float, sure: float, depth: int, later: bool, e: Relationship):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            if fn is None or fn.facts["module"]:
                self.bodyless(body, lambda s: self.later(s, self._enter(caller, st, arg, c, s, node, conf * 0.8, 0.8, depth, later, e)) if s.id != body.id else None)
                return
            sent = _sent(fn, node) if e.kind == "requests" else None
            for i, n in enumerate(fn.nodes):
                if n["k"] != "param":
                    continue
                fits, part, exact = self.fits(fn, n, arg, c, st.part)
                if sent is not None:
                    fits, part, exact = n["n"] in sent, sent.get(n["n"], ""), False
                if not fits:
                    continue
                certain = conf * (1 if exact else 0.8)
                target = self.show(fn, i, node, "passed", certain, "runs later" if later else "sent in a web request" if e.kind == "requests" else "")
                self.connect(node, target, sure * (1 if exact else 0.8))
                if target is not None:
                    todo.append((State(fn.key, i, part, (*st.stack, (caller.key, fn_call(caller, c)))), target, certain, depth + 1))
        return then

    def bodyless(self, s: Symbol, then) -> None:  # noqa: ANN001
        """A method without a body: go on with what overrides it."""
        rows = self.g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind == "overrides", limit=4)
        self.g.load(e.src_symbol_id for e in rows)
        for e in rows[:3]:
            then(self.g.symbol(e.src_symbol_id))
        if rows:
            self.limits.setdefault(f"{s.name} has several implementations, or one that is chosen while the program runs. Those that were found are shown as inferred.")

    @staticmethod
    def fits(fn: Fn, n: dict, arg: dict, c: dict, part: str) -> tuple[bool, str, bool]:
        """(whether a parameter receives this argument, the part of it, whether that is certain)."""
        slot, own = n.get("slot", -1), n.get("p", "")
        if c["component"]:  # <Card title={x}/> hands over one object with a field for each attribute
            return (own == arg["kw"], part, True) if own else (slot == 0, arg["kw"], True)
        if arg["spread"]:
            return False, "", False
        declared = next((p for p in fn.facts["params"] if p["name"] == n["n"]), {"text": ""})["text"]
        if arg["kw"]:
            if _plain(n["n"]) == arg["kw"]:
                return True, part, True
            return declared.startswith("**"), arg["kw"], False
        rest = declared.startswith(("*", "...")) and not declared.startswith("**") or "..." in declared
        if rest:
            return arg["index"] >= slot, "", False
        if any(a["spread"] and a["index"] < arg["index"] for a in c["args"]):
            return False, "", False
        if slot != arg["index"]:
            return False, "", False
        if own:
            return (not part or part == own), "", True
        return True, part, True

    def give_back(self, fn: Fn, st: State, node: dict, conf: float, depth: int, todo: list) -> None:
        """A returned value: to the call that led here, or to every caller when the search began inside."""
        if st.stack:
            key, i = st.stack[-1]
            caller = self.fns.get(key)
            if caller is not None:
                call = caller.calls[i]
                if not call["new"] and call["name"] != "__init__":
                    self.leave(caller, call["result"], st.part, st.stack[:-1], node, conf, depth, todo, how="returned")
            return
        if fn.symbol is None:
            return
        for s in self.injected_into(fn.symbol):
            self.later(s, self._inject(fn.symbol, st, node, conf, depth))
        rows = self.r.callers(fn.symbol, MAX_CALLERS + 1)
        if len(rows) > MAX_CALLERS:
            self.cut = True
            self.limits.setdefault(f"{fn.symbol.name} has more callers than the {MAX_CALLERS} that are followed.")
        for e in rows[:MAX_CALLERS]:
            sure = 1.0 if e.confidence >= 0.95 else e.confidence
            self.waiting.append((self.g.file_by_id(e.src_file_id), e.line, self._return_to(fn.symbol, e, st, node, conf * sure, sure, depth)))

    def _return_to(self, s: Symbol, e: Relationship, st: State, node: dict, conf: float, sure: float, depth: int):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            if fn is None:
                return
            for i in self.calls_to(fn, s, e):
                self.leave(fn, fn.calls[i]["result"], st.part, (), node, conf, depth, todo, how="returned", change="answer to a web request" if e.kind == "requests" else "", part_sure=sure >= 0.95)
        return then

    def injected_into(self, s: Symbol) -> list[Symbol]:
        """Handlers that ask the framework for the result of this function (``Depends`` in FastAPI)."""
        rows = [e for e in self.g.edges(or_(Relationship.src_symbol_id == s.id, Relationship.dst_symbol_id == s.id), Relationship.kind.in_(("guards", "calls", "references")), limit=100) if e.src_symbol_id and e.dst_symbol_id]
        others = self.g.load((e.dst_symbol_id if e.kind == "guards" else e.src_symbol_id) for e in rows)
        return [x for x in others.values() if x.id != s.id and any(m[1].split(".")[-1] == s.name for m in DEPENDS.finditer(x.signature))][:MAX_CALLERS]

    def _inject(self, s: Symbol, st: State, node: dict, conf: float, depth: int):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            for i in self.injected(fn, s.name):
                target = self.show(fn, i, node, "passed", conf * 0.9, "handed over by the framework")  # type: ignore[arg-type]
                self.connect(node, target, 0.9)
                if target is not None:
                    todo.append((State(fn.key, i, st.part), target, conf * 0.9, depth + 1))  # type: ignore[union-attr]
        return then

    @staticmethod
    def injected(fn: Fn | None, name: str) -> list[int]:
        if fn is None:
            return []
        wanted = {p["name"] for p in fn.facts["params"] if (m := DEPENDS.search(p["text"])) and m[1].split(".")[-1] == name}
        return [i for i, n in enumerate(fn.nodes) if n["k"] == "param" and n["n"] in wanted]

    def calls_to(self, fn: Fn, s: Symbol, e: Relationship) -> list[int]:
        """The calls on the line of a row that reach a symbol."""
        return [i for i, found in self.r.targets(fn).items() if any(x.id == e.id for x, _ in found)]

    # -- fields -------------------------------------------------------------------------
    def fields(self, fn: Fn, n: dict, st: State, node: dict, conf: float, depth: int, want: str) -> None:
        """From a field that is written to the methods that read it, or the other way round."""
        name = n.get("own") or ""
        if not name:
            self.shared(fn, n, st, node, conf, depth, want)
            return
        if fn.symbol is None or fn.symbol.parent_id is None:
            return
        self.limits.setdefault("A field is matched by its name and class. Whether both places work on the same object cannot be known from the source, so these steps are inferred.")
        rows = self.siblings(fn.symbol, name)
        if want == "written" and (home := self.declared_in(fn.symbol, name)) is not None:
            node["role"], (node["line"], node["text"]) = "origin", home
        if len(rows) > MAX_READERS:
            self.cut = True
            self.limits.setdefault(f"The field {name} is used in more than {MAX_READERS} methods. The first are shown.")
        for f, line, own_class in rows[:MAX_READERS]:
            self.waiting.append((f, line, self._field(fn, name, st, node, conf * (0.85 if own_class else 0.7), depth, want)))

    def declared_in(self, s: Symbol, name: str) -> tuple[int, str] | None:
        """The line in the body of a class, outside its methods, that gives a field its first value."""
        g, owner = self.g, self.g.symbol(s.parent_id)  # type: ignore[arg-type]
        methods = [(m.start_line, m.end_line) for m in g.members([owner.id], 600) if m.kind in FUNCTION_KINDS]
        rx = re.compile(rf"^\s*(?:[\w<>\[\],.?]+\s+)*[$@]*{re.escape(name)}\s*(?::[^=]+)?=(?!=)")
        for i, line in enumerate(g.lines(g.file_by_id(owner.file_id), owner.start_line, owner.end_line).splitlines(), owner.start_line):
            if rx.match(line) and not any(a <= i <= z for a, z in methods):
                return i, line.strip()[:160]
        return None

    def shared(self, fn: Fn, n: dict, st: State, node: dict, conf: float, depth: int, want: str) -> None:
        """The same for a variable at the top level of a file, among the functions of that file."""
        name = _plain(n["n"])
        members = [m for m in self.g.symbols_in(fn.file, Symbol.kind.in_(FUNCTION_KINDS), limit=600) if fn.symbol is None or m.id != fn.symbol.id]
        rows = self.naming(members, name)
        if rows:
            self.limits.setdefault(f"{n['n']} lives outside the functions that use it. In which order they run cannot be known from the source, so these steps are inferred.")
        for f, line, _ in rows[:MAX_READERS]:
            self.waiting.append((f, line, self._field(fn, name, st, node, conf * 0.7, depth, want, False)))

    def _field(self, home: Fn, name: str, st: State, node: dict, conf: float, depth: int, want: str, own: bool = True):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            if fn is None or fn.symbol is None:
                return
            for i, n in enumerate(fn.nodes):
                if (n.get("own") if own else _plain(n["n"]) if n["k"] == "outer" or n.get("outside") else "") != name:
                    continue
                if want == "read" and n["k"] == "outer":
                    if fn.key == home.key:
                        continue
                    target = self.show(fn, i, node, "stored", conf, f"read from the field {name}" if own else f"read from {name}")
                    self.connect(node, target, 0.8)
                    if target is not None:
                        target["role"], target["line"], target["text"] = "field", *self.first_use(fn, i, target)
                        todo.append((State(fn.key, i, st.part), target, conf, depth + 1))
                elif want == "written" and n["k"] == "def":
                    target = self.show(fn, i, node, "stored", conf, f"written to the field {name}" if own else f"written to {name}")
                    self.connect(node, target, 0.8)
                    if target is not None:
                        todo.append((State(fn.key, i, st.part), target, conf, depth + 1))
        return then

    @staticmethod
    def first_use(fn: Fn, i: int, node: dict) -> tuple[int, str]:
        rows = [fn.nodes[u] for u, _ in fn.uses.get(i, ())]
        first = min(rows, key=lambda n: n["l"], default=None)
        return (first["l"], first["t"]) if first is not None else (node["line"], node["text"])

    def siblings(self, s: Symbol, name: str) -> list[tuple[File, int, bool]]:
        """Methods that contain a field's name: of the class itself, then of its bases and derived types."""
        g = self.g
        types = [s.parent_id]
        rows = g.edges(or_(Relationship.src_symbol_id == s.parent_id, Relationship.dst_symbol_id == s.parent_id), Relationship.kind.in_(("inherits", "implements")), limit=20)
        types += [i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id) if i and i != s.parent_id]
        home = g.file_by_id(s.file_id)
        members = g.members(types, 600)
        g.load_files(m.file_id for m in members)
        return [(f, line, m.parent_id == s.parent_id and f.id == home.id) for f, line, m in self.naming(sorted(members, key=lambda m: (types.index(m.parent_id), m.start_line)), name)]

    def naming(self, members: list[Symbol], name: str) -> list[tuple[File, int, Symbol]]:
        """Those functions whose text contains a name."""
        g = self.g
        found: list[tuple[File, int, Symbol]] = []
        rx = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
        texts: dict[int, list[str]] = {}
        for m in members:
            if m.kind not in FUNCTION_KINDS:
                continue
            f = g.file_by_id(m.file_id)
            if f.id not in texts:
                if len(texts) >= 12:
                    continue
                texts[f.id] = g.source(f).decode("utf-8", "replace").splitlines()
            if any(rx.search(x) for x in texts[f.id][m.start_line - 1:m.end_line]):
                found.append((f, m.name_line or m.start_line, m))
        return found

    # -- backwards ------------------------------------------------------------------------
    def backward(self, st: State, node: dict, conf: float, depth: int, todo: list) -> None:
        fn = self.fns[st.fn]
        n = fn.nodes[st.node]
        if n["k"] == "outer":
            if n.get("own"):
                self.fields(fn, n, st, node, conf, depth, "written")
            else:
                self.outside(fn, n, st, node, conf, depth)
            return
        if n["k"] == "param":
            self.given(fn, n, st, node, conf, depth, todo)
            return
        if n["k"] == "use":
            self.arrive(fn, st.node, st.part, st.stack, node, conf, depth, todo, "", "", 1)
            return
        want = st.part
        if n["k"] == "def":
            if n.get("w"):
                if want and want != n["w"]:
                    return
                want = ""
            elif n.get("p"):
                want = n["p"]
        rows = fn.into.get(st.node, [])
        if n.get("source") or not rows:
            node["role"] = "origin" if n["k"] in ("def", "arg") and not node["sink"] else node["role"]
        for a, way, sure, said, dpart, lost in rows:
            part = want
            if lost:
                part = ""
            elif dpart:
                if want and want != dpart:
                    continue
                part = ""
            label = "stored" if n.get("w") or n.get("own") or way == "stored" else {"arg": "passed", "ret": "returned"}.get(n["k"], way)
            self.arrive(fn, a, part, st.stack, node, conf * (1 if sure else 0.8), depth, todo, way if way == "transformed" else label, said, 1 if sure else 0.8)

    def arrive(self, fn: Fn, a: int, part: str, stack: tuple, came: dict, conf: float, depth: int, todo: list, how: str, change: str, local: float) -> None:
        """Backwards into a use, and on to the definitions that reach it, or into the call that made the value."""
        n = fn.nodes[a]
        if n["k"] == "call":
            self.result_of(fn, n["call"], part, stack, came, conf, depth, todo, change)
            return
        if kind := n.get("outer") or source_of(fn.file.language, n.get("source", "")):
            came["source"] = kind
        up = n.get("p", "")
        want = up or part
        if up and part:
            local = min(local, 0.8)  # a part of a part: only one level is told apart
        defs = fn.defs.get(a, [])
        for d, sure in defs:
            x = fn.nodes[d]
            if x.get("w") and want and x["w"] != want:
                continue
            if x["k"] == "outer" and came["source"]:
                came["role"] = "origin"
                continue
            certain = conf * (1 if sure and local >= 0.95 else 0.8)
            target = self.show(fn, d, came, how or "assigned", certain)
            if target is None:
                continue
            if change and not came["change"]:
                came["change"] = change
            self.connect(came, target, 1 if sure and local >= 0.95 else 0.8)
            todo.append((State(fn.key, d, "" if x.get("w") else want, stack), target, certain, depth + 1))

    def result_of(self, fn: Fn, i: int, part: str, stack: tuple, came: dict, conf: float, depth: int, todo: list, change: str) -> None:
        """Backwards into a call: what the called function returns, or what went into a call whose code is not here."""
        c = fn.calls[i]
        found = self.r.targets(fn).get(i, [])
        lang = fn.file.language
        if kind := source_of(lang, c["callee"], c["lib"]):
            came["source"], came["role"] = kind, "origin" if came["role"] in ("assignment", "argument", "field") else came["role"]
            return
        ways = {a["node"]: _step(c, a) for a in c["args"]} if not found else {}
        x = effect_of(lang, c["callee"], lib=c["lib"]) if not any(w for w, _ in ways.values()) else None
        stored = any(self.r.is_query(c, e, s) for e, s in found)
        if stored or x is not None and x.kind in ("database", "network", "file") and not any(e.confidence >= 0.8 for e, _ in found):
            came["source"] = "database" if stored or x is None else x.kind
            came["role"] = "origin" if came["role"] in ("assignment", "argument", "field") else came["role"]
            return
        made = c["new"] or any(s.kind not in FUNCTION_KINDS or s.kind == "constructor" for _, s in found)
        entered = False
        for e, s in found[:4]:
            if made or e.kind not in ("calls", "requests") or s.kind not in FUNCTION_KINDS or kind_of(e) == "publishes":
                continue
            if (fn.key, i) in stack:
                entered = True
                self.limits.setdefault(f"{s.name} calls itself. Each call is followed once.")
                continue
            if len(stack) >= MAX_STACK:
                self.cut = True
                continue
            entered = True
            sure = 1.0 if e.confidence >= 0.95 else e.confidence
            self.later(s, self._returned(fn, i, s, part, stack, came, conf * sure, sure, depth))
        if entered:
            return
        known = bool(KEEPS.match(c["name"]) or ABOUT.match(c["name"]))
        inputs = [a for a in c["args"] if not a["constant"] and (a["index"] >= 0 or c["callee"] != c["name"] and not made) and not (made and part and a["kw"] and a["kw"] != part)]
        inputs = [a for a in inputs if fn.into.get(a["node"]) and not (a["node"] in ways and ways[a["node"]][1] and not known)]
        useful = [a for a in inputs if any(fn.nodes[u]["k"] == "call" or any(fn.nodes[d]["k"] != "outer" or fn.nodes[d].get("own") for d, _ in fn.defs.get(u, ())) for u, *_ in fn.into[a["node"]])]
        if not useful:
            came["role"] = "origin" if came["role"] in ("assignment", "argument", "field") else came["role"]
            return
        if not known and not made and not any(ways.get(a["node"], (0, False))[0] for a in useful):
            self.limits.setdefault("The code of some called functions is not part of this repository or was not identified. What they give back is assumed to depend on what they receive, and is marked inferred.")
        for a in useful:
            sure = 1.0 if known else ways.get(a["node"], (0, False))[0] or 0.8
            target = self.show(fn, a["node"], came, "stored" if made else "transformed", conf * sure, "")
            self.connect(came, target, sure)
            if target is not None:
                if not came["change"]:
                    came["change"] = f"inside the new {c['name']}" if made else f"{c['name']}()"
                todo.append((State(fn.key, a["node"], "", stack), target, conf * sure, depth + 1))

    def _returned(self, caller: Fn, i: int, s: Symbol, part: str, stack: tuple, came: dict, conf: float, sure: float, depth: int):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            if fn is None or fn.facts["module"]:
                self.bodyless(s, lambda x: self.later(x, self._returned(caller, i, x, part, stack, came, conf * 0.8, 0.8, depth)) if x.id != s.id else None)
                return
            for j, n in enumerate(fn.nodes):
                if n["k"] != "ret":
                    continue
                target = self.show(fn, j, came, "returned", conf)
                self.connect(came, target, sure)
                if target is not None:
                    todo.append((State(fn.key, j, part, (*stack, (caller.key, i))), target, conf, depth + 1))
        return then

    def _made(self, st: State, came: dict, conf: float, depth: int):  # noqa: ANN202
        def then(fn: Fn | None, todo: list) -> None:
            for j, n in enumerate(fn.nodes if fn is not None else ()):
                if n["k"] == "ret":
                    target = self.show(fn, j, came, "returned", conf)  # type: ignore[arg-type]
                    self.connect(came, target, 0.9)
                    if target is not None:
                        todo.append((State(fn.key, j, st.part), target, conf, depth + 1))  # type: ignore[union-attr]
        return then

    def given(self, fn: Fn, n: dict, st: State, node: dict, conf: float, depth: int, todo: list) -> None:
        """Backwards from a parameter to the arguments of the call that led here, or of every caller."""
        part = n.get("p") or st.part
        if st.stack:
            key, i = st.stack[-1]
            caller = self.fns.get(key)
            if caller is not None:
                self.hand(caller, i, fn, n, part, st.stack[:-1], node, conf, 1, depth, todo)
            return
        s = fn.symbol
        if s is None:
            return
        declared = next((p["text"] for p in fn.facts["params"] if p["name"] == n["n"]), "")
        if m := DEPENDS.search(declared):
            name = m[1].split(".")[-1]
            rows = self.g.edges(or_(Relationship.src_symbol_id == s.id, Relationship.dst_symbol_id == s.id), Relationship.kind.in_(("guards", "calls", "references")), limit=100)
            near = self.g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id) if i and i != s.id)
            maker = next((x for x in near.values() if x.name == name and x.kind in FUNCTION_KINDS), None)
            if maker is not None:
                node["change"] = node["change"] or f"handed over by the framework from {name}"
                self.later(maker, self._made(st, node, conf * 0.9, depth))
                return
        if n["n"] in self.g.request_parameters(s) or FROM_REQUEST.search(declared):
            node["source"], node["role"] = "request", "origin"
        rows = self.r.callers(s, MAX_CALLERS + 1)
        if len(rows) > MAX_CALLERS:
            self.cut = True
            self.limits.setdefault(f"{s.name} has more callers than the {MAX_CALLERS} that are followed.")
        if not rows:
            node["role"] = "origin"
            if not node["source"]:
                self.limits.setdefault(f"No caller of {s.name} was found, so where its parameter {n['n']} comes from is not known.")
        for e in rows[:MAX_CALLERS]:
            sure = 1.0 if e.confidence >= 0.95 else e.confidence

            def then(caller: Fn | None, todo: list, e: Relationship = e, sure: float = sure) -> None:
                for i in self.calls_to(caller, s, e) if caller is not None else []:
                    self.hand(caller, i, fn, n, part, (), node, conf * sure, sure, depth, todo, e.kind == "requests")
            self.waiting.append((self.g.file_by_id(e.src_file_id), e.line, then))

    def hand(self, caller: Fn, i: int, fn: Fn, n: dict, part: str, stack: tuple, came: dict, conf: float, sure: float, depth: int, todo: list, web: bool = False) -> None:
        c = caller.calls[i]
        for a in c["args"]:
            if a["index"] < 0:
                continue
            fits, _, exact = self.fits(fn, n, a, c, "")
            if web:
                fits, exact = _plain(n["n"]) in _names(caller.nodes[a["node"]]["t"]), False
            if not fits:
                continue
            certain = conf * (1 if exact else 0.8)
            target = self.show(caller, a["node"], came, "passed", certain)
            self.connect(came, target, sure * (1 if exact else 0.8))
            if target is not None:
                todo.append((State(caller.key, a["node"], "" if c["component"] else part, stack), target, certain, depth + 1))

    def outside(self, fn: Fn, n: dict, st: State, node: dict, conf: float, depth: int) -> None:
        """A name from outside the function: the definition at the top level of the same file, or an import."""
        node["role"] = "origin"
        name = _plain(n["n"])
        s = next(iter(self.g.symbols_in(fn.file, Symbol.name == name, Symbol.parent_id.is_(None), limit=1)), None)
        if s is not None:
            node["line"] = s.name_line or s.start_line
            node["text"] = self.g.lines(fn.file, node["line"], node["line"]).strip()[:160]
            node["symbol"] = self.g.ref(s)
            if s.kind in FUNCTION_KINDS or s.kind == "class":
                return

        def then(top: Fn | None, todo: list) -> None:
            found = False
            for i, x in enumerate(top.nodes if top is not None and top.facts["module"] else ()):
                if x["k"] == "def" and _plain(x["n"]) == name and x.get("kind") != "import":
                    found = True
                    target = self.show(top, i, node, "assigned", conf * 0.8)
                    self.connect(node, target, 0.8)
                    if target is not None:
                        node["role"] = "assignment"
                        todo.append((State(top.key, i, st.part), target, conf * 0.8, depth + 1))
            if not found and s is None and not node["source"]:
                self.limits.setdefault(f"{n['n']} comes from outside this function, and where it is defined was not found in this file.")
        if not fn.facts["module"]:
            self.waiting.append((fn.file, 0, then))
            if not source_of(fn.file.language, node["text"]):
                self.shared(fn, n, st, node, conf, depth, "written")

    def is_handler(self, s: Symbol) -> bool:
        return s.id in self.g.handlers()


def fn_call(fn: Fn, c: dict) -> int:
    return fn.nodes[c["result"]]["call"]


def _step(c: dict, arg: dict) -> tuple[float, bool]:
    """(how far a library is known to make its result from this argument, whether it is known to use others only)."""
    lib = c["lib"]
    ways = lib["steps"] if lib else {}
    if any(to.startswith("result") for to in ways.get(argument(lib, arg), ())):
        return (1.0 if lib["sure"] else 0.8), False
    return 0.0, bool(lib and lib["sure"] and not lib.get("more") and any(to.startswith("result") for way in ways.values() for to in way))


def _through(part: str, read: str) -> str | None:
    """Reading the part ``read`` of a variable that holds the value in ``part``. None when that is another part."""
    if part and read:
        return "" if part == read else None
    return "" if read else part


def _sent(fn: Fn, node: dict) -> dict[str, str]:
    """Parameters of a request handler that can receive what a request carries -> the field, judging by names.

    A parameter with the name of something in the request fits. Otherwise the only parameter that can hold a body does.
    """
    said, came = _names(node["text"]), node.get("carried") or ""
    keys = [node["key"]] if node.get("key") else []
    params = [p for p in fn.facts["params"] if not re.search(r"\b(Depends|Header|Cookie|Session|Request|Response|Model)\b|\bsession\b", p["text"]) and p["name"] not in ("req", "res", "next", "ctx", "c", "w", "r")]
    named = [p["name"] for p in params if _plain(p["name"]) in ({came, *keys} if came else said)]
    if named:
        return dict.fromkeys(named, "")
    whole = [p["name"] for p in params if re.search(r"[A-Z]\w+", p["text"])]
    return {whole[0]: keys[0] if keys else ""} if len(whole) == 1 else {}


FROM_REQUEST = re.compile(r"= *(Header|Query|Body|Form|Cookie|Path|File)\(|@(RequestParam|PathVariable|RequestBody|ModelAttribute|RequestHeader|FromBody|FromQuery|FromRoute)\b")
DEPENDS = re.compile(r"\b(?:Depends|Security)\(\s*([\w.]+)")


def _plain(name: str) -> str:
    return re.sub(r"^(?:self|this|\$this)(?:\.|->|\?\.)#?|^[@$:*&]+", "", name)


def _names(t: str) -> set[str]:
    return set(re.findall(r"\w+", t))


def _find(fn: Fn, line: int, name: str) -> tuple[list[int], list[int], str]:
    """(definitions on the line, uses on the line, part) for a variable written as ``name`` or ``name.part``."""
    m = re.fullmatch(r"((?:self|this|\$this)(?:\.|->)#?\w+|\$?@{0,2}[\w$]+)(?:(?:\.|->)(\w+))?", name.strip())
    base, part = (m[1], m[2] or "") if m else (name.strip(), "")
    fits = [i for i, n in enumerate(fn.nodes) if n["k"] in ("def", "param", "use", "outer") and (n["n"] == base or _plain(n["n"]) == _plain(base) and (n["n"] != _plain(n["n"]) or base != _plain(base)))]
    if not fits:
        fits = [i for i, n in enumerate(fn.nodes) if n["k"] in ("def", "use") and n.get("own") == _plain(base)]
    return [i for i in fits if fn.nodes[i]["k"] in ("def", "param") and fn.nodes[i]["l"] == line], [i for i in fits if fn.nodes[i]["k"] == "use" and fn.nodes[i]["l"] == line], part


def _starts(fn: Fn, line: int, name: str, back: bool) -> tuple[list[int], str]:
    defs, uses, part = _find(fn, line, name)
    every = [i for i, n in enumerate(fn.nodes) if n["k"] in ("def", "param", "outer") and _plain(n["n"]) == _plain(name.split(".")[0] if part else name)]
    if back:
        if uses:
            told = {(tuple(d for d, _ in fn.defs.get(u, ())), fn.nodes[u].get("p", ""), fn.nodes[u].get("role")): u for u in reversed(uses)}
            return sorted(told.values())[:4], part
        last = [i for i, n in enumerate(fn.nodes) if n["k"] == "use" and _plain(n["n"]) == _plain(name)]
        return defs[:4] or last[-1:] or every[-1:], part
    if defs:
        return defs[:4], part
    reached = list(dict.fromkeys(d for u in uses for d, _ in fn.defs.get(u, ())))
    return reached[:6] or every[:1], part


def names_of(fn: Fn) -> list[str]:
    return list(dict.fromkeys(n["n"] for n in fn.nodes if n["k"] in ("param", "def") and n["n"]))[:80]


def trace(g: RepoGraph, path: str, line: int, name: str, direction: str = "forward") -> dict:
    """Where a value goes, or where it comes from, across functions."""
    f = g.file(path)
    empty = {"supported": False, "reason": "", "name": name, "direction": direction, "symbol": {}, "limits": [], "truncated": False, "nodes": [], "edges": [], "names": []}
    reader, back = Reader(g), direction == "backward"
    fn = reader.at(f, line)
    if fn is None:
        return empty | {"reason": next(iter(reader.why), "").partition(": ")[2] or "This place could not be analysed."}
    empty |= {"names": names_of(fn), "symbol": g.ref(fn.symbol) if fn.symbol is not None else {}}
    if not name:
        return empty | {"reason": "Choose a variable."}
    starts, part = _starts(fn, line, name, back)
    if not starts:
        return empty | {"reason": f"“{name}” is not a variable of this function."}
    t = Tracer(g, back, reader)
    t.run([(fn, i, part) for i in starts])
    t.limits.setdefault(ALWAYS)
    if not back:
        for ident, label in labels(t).items():
            t.by_id(ident)["label"] = label
    nodes = list(t.out.values())
    _described(g, t)
    for n in nodes:
        n.pop("carried", None)
        n.pop("key", None)
    if not back and len(nodes) == 1:
        t.limits.setdefault("No further use of this value was found in this function.")
    return empty | {"supported": True, "limits": [*fn.facts["notes"], *t.limits], "truncated": t.cut, "nodes": nodes, "edges": list(t.edges.values())}


def _described(g: RepoGraph, t: Tracer) -> None:
    """Say for values from the environment where the variable is set."""
    asked = [(t.fns[key], n) for (key, _), n in t.out.items() if n["source"] == "environment"]
    if not asked:
        return
    rows = g.settings_of([fn.symbol.id for fn, _ in asked if fn.symbol is not None], [fn.file.id for fn, _ in asked])
    for fn, n in asked:
        hits = [x for x in rows if x["described"] and x["name"] and x["name"] in _names(n["text"]) and x["read_in"] == fn.file.path]
        if hits:
            n["defined"] = [{"name": x["name"], "path": x["path"], "line": x["line"], "certainty": x["certainty"]} for x in hits[:4]]
        elif any(x["name"] in _names(n["text"]) for x in rows):
            t.limits.setdefault("A variable of the environment is read here that no file of the repository describes.")


# ---- values that reach --------------------------------------------------------------
NOTICE = "These are paths along which a value from outside can arrive. They are not proof of a fault: checks that work in another way are not recognised, and paths can be missing."


def reaches(g: RepoGraph, path: str = "", line: int = 0, limit: int = 40) -> dict:
    """Values that come from outside and reach a database, a file, another program, the network, an answer or a page."""
    reader = Reader(g, seconds=4.0, functions=80)
    if path:
        places = [(g.file(path), line or 1)]
    else:
        eps = [e for e in g.endpoints_of() if e.symbol_id][:40]
        g.load(e.symbol_id for e in eps)
        places = [reader.place(g.symbol(e.symbol_id)) for e in eps]
    out, limits, cut = [], {}, False
    reader.want(places)
    checked = 0
    for f, at in dict.fromkeys(places):
        fn = reader.at(f, at)
        if fn is None:
            continue
        if reader.late or len(out) >= limit:
            cut = True
            limits["The search was stopped before every starting point was looked at."] = None
            break
        checked += 1
        for i, kind in _sources(g, fn):
            t = Tracer(g, False, reader, 80)
            t.run([(fn, i, "")])
            cut |= t.cut
            limits |= t.limits
            found = _paths(t, fn, fn.nodes[i], kind)
            if fn.nodes[i]["k"] == "param" and (fixed := _number(fn, fn.nodes[i])):
                found = [p | {"verdict": APART, "safe": True, "cleaned": fixed, "note": ""} for p in found]
            out += found
    best: dict[tuple, dict] = {}
    for p in sorted(out, key=lambda p: (-p["confidence"], len(p["steps"]))):
        best.setdefault((p["source"]["path"], p["source"]["line"], p["sink"]["path"], p["sink"]["line"], p["sink"]["kind"]), p)
    out = list(best.values())
    out.sort(key=lambda p: ((TEXT, UNKNOWN).index(p["verdict"]) if not p["safe"] else 2, -p["confidence"]))
    if not checked and cut:
        return {"supported": False, "reason": "There was not enough time to start. Try again.", "notice": NOTICE, "starts": 0, "paths": [], "limits": list(limits), "truncated": True}
    return {"supported": bool(checked), "reason": "" if checked else next(iter(reader.why), "").partition(": ")[2] or "No place where a value comes in from outside was recognised.", "notice": NOTICE, "starts": checked, "paths": out[:limit], "limits": list(limits)[:8], "truncated": cut or len(out) > limit}


def _sources(g: RepoGraph, fn: Fn) -> list[tuple[int, str]]:
    """Places in a function where a value comes in from outside."""
    lang, found = fn.file.language, {}
    given = g.request_parameters(fn.symbol) if fn.symbol is not None else set()
    for i, n in enumerate(fn.nodes):
        if n["k"] == "param" and n["n"] in given:
            found[i] = "request"
        elif n["k"] == "use" and (kind := n.get("outer") or source_of(lang, n.get("source", ""))):
            found[i] = kind
        elif n["k"] == "call" and (kind := source_of(lang, (c := fn.calls[n["call"]])["callee"], c["lib"] if c["lib"] and c["lib"]["source"] in ("request", "input", "environment") else None)):
            found[i] = kind  # what the program stored or asked for itself is not a starting point
    return list(found.items())[:24]


def _number(fn: Fn, n: dict) -> str:
    """Words for a parameter whose declared type leaves no room for text, in a framework that enforces it."""
    declared = next((p["text"] for p in fn.facts["params"] if p["name"] == n["n"]), "")
    kind = r"(int|Integer|long|Long|double|Double|float|Float|bool|boolean|Boolean|Int|UUID|Guid|decimal|date|datetime|LocalDate)"
    fits = re.match(rf"\w+\s*:\s*{kind}\s*(=|$)", declared) if fn.file.language in ("python", "kotlin") else re.search(rf"\b{kind}\??\s+\w+(\s*=.*)?$", declared) if fn.file.language in ("java", "csharp") else None
    return f"It is declared as {fits[1]}, and the framework refuses anything else." if fits else ""


LABELS = ("joined into text", "raw", "path normalised", "path checked", "compared")  # the least safe first


def labels(t: Tracer) -> dict[str, str]:
    """What is known about the value at each place of a forward search. Where several ways lead there, the least safe one counts."""
    nodes = {n["id"]: (t.fns[key], t.fns[key].nodes[i], n) for (key, i), n in t.out.items()}
    into: dict[str, list[str]] = {}
    onto: dict[str, list[str]] = {}
    for a, b in t.edges:
        into.setdefault(b, []).append(a)
        onto.setdefault(a, []).append(b)
    first = next(iter(nodes), "")

    def open_ways(without: set[str]) -> set[str]:
        seen, stack = set(), [first]
        while stack:
            if (x := stack.pop()) not in seen and x not in without:
                seen.add(x)
                stack.extend(onto.get(x, ()))
        return seen

    def holds(x: str, test) -> set[str]:  # noqa: ANN001
        """Variables of the same function of which a condition in front of a call says something."""
        fn, n, _ = nodes[x]
        rules = [c for c in fn.calls[n["call"]]["if"] if c["kind"] == "if"] if n["k"] == "arg" else []
        return {y for y, (home, v, _) in nodes.items() if rules and home is fn and v["k"] in ("def", "param") and v["n"] and not v.get("p") and not v.get("w")
                and any((c["line"] > v["l"] or v["k"] == "param") and test(c["text"], v["n"]) and not _again(fn, v, c["line"], n["l"]) for c in rules)}

    fixed = {x for x in nodes if (some := holds(x, compared)) and x not in open_ways(some)}
    free = open_ways(fixed)
    out = {first: "raw"} if first else {}
    todo = [first] if first else []
    for _ in range(2000):
        if not todo:
            break
        x = todo.pop(0)
        for y in onto.get(x, ()):
            change, now = nodes[y][2]["change"], out[x]
            if built([nodes[y][2]]):
                now = LABELS[0]
            elif NORMALISED.search(change) and now != "path checked":
                now = "path normalised"
            elif now == "path normalised" and x in holds(y, inside):
                now = "path checked"
            if y not in out or LABELS.index(now) < LABELS.index(out[y]):
                out[y] = now
                todo.append(y)
    return {x: "compared" if x not in free else out.get(x, "raw") for x in nodes}


def _again(fn: Fn, v: dict, since: int, until: int) -> bool:
    """Whether a variable is written once more between a check and the place that relies on it."""
    return any(n["k"] == "def" and n["n"] == v["n"] and n is not v and since <= n["l"] <= until for n in fn.nodes)


def _paths(t: Tracer, fn: Fn, start: dict, kind: str) -> list[dict]:
    """One path for each sink that was reached: the shortest."""
    nodes = {n["id"]: n for n in t.out.values()}
    calls = {n["id"]: (t.fns[key], t.fns[key].nodes[i]) for (key, i), n in t.out.items()}
    came: dict[str, str] = {}
    first = next(iter(nodes), None)
    queue = [first] if first else []
    leaving: dict[str, list[str]] = {}
    for a, b in t.edges:
        leaving.setdefault(a, []).append(b)
    seen = set(queue)
    out, known = [], labels(t)
    while queue:
        x = queue.pop(0)
        for y in leaving.get(x, []):
            if y not in seen:
                seen.add(y)
                came[y] = x
                queue.append(y)
    for ident, n in nodes.items():
        if not n["sink"] or ident not in seen or ident == first:
            continue
        way, cur = [ident], ident
        while cur in came:
            cur = came[cur]
            way.append(cur)
        steps = [nodes[x] for x in reversed(way)]
        passed = []
        for x in reversed(way[1:]):
            owner, place = calls[x]
            if place["k"] == "arg":
                passed.append((owner.file.language, owner.calls[place["call"]]))
        owner, place = calls[ident]
        call = owner.calls[place["call"]] if place["k"] == "arg" else None
        arg = next((a for a in call["args"] if owner.nodes[a["node"]] is place), None) if call else None
        mapped = call is not None and any(t.r.is_query(call, e, s) and e.confidence >= 0.95 for e, s in t.r.targets(owner).get(place["call"], []))
        conf = min(s["confidence"] for s in steps)
        out.append({"source": {"kind": kind, "path": fn.file.path, "line": start["l"], "text": start["t"] if start["k"] == "call" else start.get("source") or start["n"] or start["t"]}, "sink": {"kind": n["sink"], "path": n["path"], "line": n["line"], "text": n["text"]},
                    "steps": steps, **judge(owner.file.language, n, call, arg, steps, passed, mapped, known.get(ident, "")), "certainty": how_sure(conf), "confidence": conf})
    return out


__all__ = ["Tracer", "reaches", "trace"]
