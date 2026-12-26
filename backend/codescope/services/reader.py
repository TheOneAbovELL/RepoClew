"""Facts about functions, joined with the graph: which definition each call reaches, and who calls a function."""

from __future__ import annotations

import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select

from ..intel.flow_effects import effect_of
from ..intel.model import FUNCTION_KINDS
from ..models import File, Relationship, Symbol
from . import analysis_jobs
from .graph import CONTAINER_KINDS, STEPS, RepoGraph, kind_of

STORES = re.compile(r"^(save\w*!?|persist\w*|add|add_all|insert\w*|merge|bulk_\w+|update\w*!?|delete\w*|remove\w*|destroy!?)$")
NO_BODY = "It has no body that could be read here."


@dataclass
class Fn:
    """One function with its facts. ``symbol`` is None for the top level of a file and for functions without a name."""

    file: File
    facts: dict
    symbol: Symbol | None
    into: dict[int, list[tuple]] = field(default_factory=dict)  # node -> edges that arrive
    out: dict[int, list[tuple]] = field(default_factory=dict)  # node -> edges that leave
    uses: dict[int, list[tuple[int, bool]]] = field(default_factory=dict)  # definition -> uses
    defs: dict[int, list[tuple[int, bool]]] = field(default_factory=dict)  # use -> definitions
    targets: dict[int, list[tuple[Relationship, Symbol]]] | None = None

    @property
    def key(self) -> tuple[int, int]:
        return self.file.id, 0 if self.facts["module"] else self.facts["function"]["start"]

    @property
    def nodes(self) -> list[dict]:
        return self.facts["nodes"]

    @property
    def calls(self) -> list[dict]:
        return self.facts["calls"]

    def join(self) -> Fn:
        for a, b, *more in self.facts["edges"]:
            self.out.setdefault(a, []).append((b, *more))
            self.into.setdefault(b, []).append((a, *more))
        for d, u, sure in self.facts["same"]:
            self.uses.setdefault(d, []).append((u, sure))
            self.defs.setdefault(u, []).append((d, sure))
        return self


class Reader:
    """Loads functions in batches, within limits of number and time, and remembers what was left out."""

    def __init__(self, g: RepoGraph, seconds: float = 3.0, functions: int = 60):
        self.g, self.most = g, functions
        self.stop = time.monotonic() + seconds
        self.known: dict[tuple[int, int], Fn | None] = {}  # (file, line) -> function
        self.why: dict[str, None] = {}
        self.full = False

    @property
    def late(self) -> bool:
        return time.monotonic() > self.stop

    def want(self, places: Iterable[tuple[File, int]]) -> None:
        need = [(f, line) for (_, line), f in {(f.id, line): f for f, line in places if (f.id, line) not in self.known}.items()]
        room = max(0, self.most - len(self.known))
        if len(need) > room or self.late:
            self.full = True
            need = [] if self.late else need[:room]
        if not need:
            return
        began = time.monotonic()
        found = analysis_jobs.facts(self.g, need, max(0.3, min(2.0, self.stop - began)))
        if not self.known:  # the first request may have to wait for the analysis process to start
            self.stop += min(8.0, max(0.0, time.monotonic() - began - 0.5))
        for (f, line), facts in zip(need, found, strict=True):
            if facts["reason"]:
                self.why.setdefault(f"{f.path}: {facts['reason']}")
                self.known[(f.id, line)] = None
                continue
            fn = Fn(f, facts, self._symbol(f, facts)).join()
            same = self.known.get(fn.key) if fn.key[1] else None
            self.known[(f.id, line)] = same or fn
            if not facts["module"]:
                self.known.setdefault(fn.key, fn)

    def at(self, f: File, line: int) -> Fn | None:
        """The function around a line, if it could be loaded."""
        if (f.id, line) not in self.known:
            self.want([(f, line)])
        return self.known.get((f.id, line))

    def of(self, s: Symbol) -> Fn | None:
        """The facts for a symbol. None when it has no body, such as a method of an interface."""
        f = self.g.file_by_id(s.file_id)
        fn = self.at(f, self.place(s)[1])
        if fn is not None and fn.facts["module"] and s.end_line > s.start_line:  # a name on a line of its own above the function
            fn = self.at(f, s.end_line)
        if fn is None or fn.facts["module"] or not s.start_line <= fn.facts["function"]["start"] <= fn.facts["function"]["end"] <= s.end_line + 1:
            return None
        return fn

    def place(self, s: Symbol) -> tuple[File, int]:
        """Where to look for a symbol: its name, because the lines before it can be decorators of the function around it."""
        return self.g.file_by_id(s.file_id), s.name_line or s.start_line

    def _symbol(self, f: File, facts: dict) -> Symbol | None:
        if facts["module"]:
            return None
        about = facts["function"]
        rows = self.g.symbols_in(f, Symbol.start_line <= about["start"], Symbol.end_line >= about["end"], Symbol.kind.not_in(CONTAINER_KINDS))
        exact = [s for s in rows if s.kind in FUNCTION_KINDS and (s.name == about["name"].split("::")[-1] or (s.start_line, s.end_line) == (about["start"], about["end"]))]
        return min(exact, key=lambda s: s.end_line - s.start_line, default=None)

    # -- calls ---------------------------------------------------------------------
    def targets(self, fn: Fn) -> dict[int, list[tuple[Relationship, Symbol]]]:
        """For each call of a function, the definitions that the graph ties to it."""
        if fn.targets is not None:
            return fn.targets
        fn.targets = {}
        lines = {c["line"] for c in fn.calls}
        if not lines:
            return fn.targets
        g = self.g
        rows = g.edges(Relationship.src_file_id == fn.file.id, Relationship.line >= min(lines), Relationship.line <= max(c["end"] for c in fn.calls), Relationship.kind.in_(STEPS), Relationship.dst_symbol_id.is_not(None), limit=1500)
        rows = [e for e in rows if e.provenance != "passed as a value"]
        g.load(e.dst_symbol_id for e in rows)
        by_line: dict[int, list[int]] = {}
        for i, c in enumerate(fn.calls):
            by_line.setdefault(c["line"], []).append(i)
        left: list[Relationship] = []
        for e in rows:
            d = g.symbol(e.dst_symbol_id)
            names = {d.name}
            if d.kind == "constructor" and d.parent_id:
                names.add(g.symbol(d.parent_id).name)
            here = by_line.get(e.line) or sorted((i for i, c in enumerate(fn.calls) if c["line"] <= e.line <= c["end"]), key=lambda i: fn.calls[i]["end"] - fn.calls[i]["line"])[:1]
            hits = [i for i in here if fn.calls[i]["name"] in names]
            if want := {"requests": "network", "queries": "database"}.get(e.kind):  # the row names a line, the effect finds the call on it
                hits = [i for i in here if (x := effect_of(fn.file.language, fn.calls[i]["callee"], lib=fn.calls[i]["lib"])) and x.kind == want][:1] or [i for i in here if re.search(rf"(?i)\b{re.escape(d.name)}\b", fn.calls[i]["callee"]) and i not in hits][:1]
                if not hits and (e.kind == "requests" or e.label in ("reads", "writes")):
                    hits = here[:1]  # a row that only says that a model is mentioned proves no access
            elif kind_of(e) == "publishes" and not hits:
                hits = here[:1]
            if e.kind == "queries" and hits and fn.calls[hits[0]]["name"] == d.name:
                # the row stands where the record is made: the calls that store it come later
                hits += [i for i, c in enumerate(fn.calls) if c["line"] >= e.line and i not in hits and STORES.match(c["name"]) and any(a["index"] in (0, -1) for a in c["args"])][:4]
            for i in hits:
                fn.targets.setdefault(i, []).append((e, d))
            if not hits:
                left.append(e)
        for e in left:  # an imported name with an alias: the only call on the line without a target
            free = [i for i in by_line.get(e.line, []) if i not in fn.targets]
            if len(free) == 1 and sum(x.line == e.line for x in left) == 1 and e.kind == "calls":
                fn.targets[free[0]] = [(e, g.symbol(e.dst_symbol_id))]
        # the graph keeps one row for each pair of functions, with the first line: later calls written alike go the same way
        first = {fn.calls[i]["callee"]: found for i, found in sorted(fn.targets.items(), reverse=True) if any(e.kind in ("calls", "renders") for e, _ in found)}
        for i, c in enumerate(fn.calls):
            if i not in fn.targets and c["callee"] in first:
                fn.targets[i] = first[c["callee"]]
        return fn.targets

    @staticmethod
    def is_query(c: dict, e: Relationship, s: Symbol) -> bool:
        """Whether a call works on stored data. ``Order(total=1)`` only makes a record; what stores it comes later."""
        return e.kind == "queries" and c["name"] != s.name

    def changes(self, fn: Fn) -> list[dict]:
        """What a function leaves changed. A change that rests on the name of a method is dropped when the graph knows the method."""
        known = {fn.calls[i]["line"] for i, found in self.targets(fn).items() if any(e.confidence >= 0.8 and e.kind == "calls" for e, _ in found)}
        return [x for x in fn.facts["changes"] if x["sure"] or x["line"] not in known]

    def body_of(self, s: Symbol, call: dict | None = None) -> tuple[Symbol, float]:
        """The function that runs when a symbol is called, and how sure that is. A class can have several constructors: the arguments decide."""
        if s.kind in FUNCTION_KINDS:
            return s, 1.0
        g = self.g
        made = list(g.db.scalars(select(Symbol).where(Symbol.file_id == s.file_id, Symbol.parent_id == s.id, Symbol.kind == "constructor").order_by(Symbol.start_line).limit(20)))
        if len(made) < 2 or call is None:
            return (made[0], 1.0) if len(made) == 1 else (made[0], 0.5) if made else (s, 1.0)
        n, named = len([a for a in call["args"] if a["index"] >= 0 or a["kw"]]), {a["kw"] for a in call["args"] if a["kw"]}
        fits = [m for m in made if (a := (m.meta or {}).get("arity") or [len(m.params)] * 2)[0] <= n and (a[1] < 0 or n <= a[1]) and named <= set(m.params)]
        if len(fits) == 1:
            return fits[0], 1.0
        given = set(re.findall(r"\w+", call["text"].partition("(")[2]))
        return max(fits or made, key=lambda m: len(given & set(m.params))), 0.5

    def callers(self, s: Symbol, limit: int = 12) -> list[Relationship]:
        """Calls of a function, program code before tests, the surest first."""
        g, ids = self.g, [s.id]
        if s.kind == "constructor" and s.parent_id:
            ids.append(s.parent_id)
        rows = [e for e in g.edges(Relationship.dst_symbol_id.in_(ids), Relationship.kind.in_(("calls", "renders", "requests", "publishes")), limit=200) if e.provenance != "passed as a value"]
        g.load_files(e.src_file_id for e in rows)
        rows.sort(key=lambda e: (g.file_by_id(e.src_file_id).is_test, -e.confidence, e.line))
        program = [e for e in rows if not g.file_by_id(e.src_file_id).is_test]
        return (program or rows)[:limit]


__all__ = ["NO_BODY", "Fn", "Reader"]
