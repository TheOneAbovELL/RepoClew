"""Walks over the graph that several kinds of answer share. Each has a limit and says when it was reached."""

from __future__ import annotations

import heapq
import re
import time
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import String, cast, or_, select

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import File, Relationship, Symbol
from ..services.graph import CONTAINER_KINDS, STEPS, RepoGraph, how_sure, kind_of

MAX_VISITED = 3000
MAX_DEPTH = 14


@dataclass(frozen=True)
class Hop:
    """One step of a path. ``edge`` is None when the target is simply defined inside the source."""

    src: int
    dst: int
    edge: Relationship | None

    @property
    def certainty(self) -> str:
        return "verified" if self.edge is None else how_sure(self.edge.confidence)


@dataclass
class Path:
    hops: list[Hop] = field(default_factory=list)
    visited: int = 0
    complete: bool = True  # False when the search stopped at its limit, so "no path" is not a finding


def _children(g: RepoGraph, ids: Iterable[int]) -> list[tuple[int, int]]:
    """(parent, function defined inside it)."""
    known = g.load(ids)
    files = {s.file_id for s in known.values()}
    rows = g.db.execute(select(Symbol.parent_id, Symbol.id).where(Symbol.file_id.in_(files), Symbol.parent_id.in_(list(known)), Symbol.kind.in_(FUNCTION_KINDS)).limit(4000))
    return [(p, i) for p, i in rows]


def _cost(e: Relationship) -> float:
    if e.provenance == "passed as a value":
        return 2.2
    return 1.0 if e.confidence >= 0.95 else 1.3 if e.confidence >= 0.75 else 2.5


def path_between(g: RepoGraph, start: Iterable[int], goal: Iterable[int], tests: bool = False) -> Path:
    """The surest short way along execution from one symbol to another. Guessed links cost more than settled ones."""
    first, goals = set(start), set(goal)
    best = dict.fromkeys(first, 0.0)
    came: dict[int, Hop] = {}
    queue = [(0.0, 0, i) for i in first]
    heapq.heapify(queue)
    done: set[int] = set()
    out = Path()
    while queue:
        batch: list[tuple[float, int, int]] = []
        while queue and len(batch) < 60 and (not batch or queue[0][0] <= batch[0][0] + 0.5):
            cost, depth, i = heapq.heappop(queue)
            if i in done or cost > best[i]:
                continue
            batch.append((cost, depth, i))
        reached = [i for _, _, i in batch if i in goals and (i not in first or len(goals) == 1)]
        if reached:
            at = reached[0]
            while at in came:
                out.hops.insert(0, came[at])
                at = came[at].src
            break
        done |= {i for _, _, i in batch}
        if len(done) > MAX_VISITED:
            out.complete = False
            break
        go = {i: (cost, depth) for cost, depth, i in batch if depth < MAX_DEPTH}
        if len(go) < len(batch):
            out.complete = False
        if not go:
            continue
        hops = [Hop(p, c, None) for p, c in _children(g, go)]
        rows = g.edges(Relationship.src_symbol_id.in_(list(go)), Relationship.dst_symbol_id.is_not(None), Relationship.kind.in_(STEPS), limit=4000)
        g.load_files(e.dst_file_id for e in rows)
        hops += [Hop(e.src_symbol_id, e.dst_symbol_id, e) for e in rows if tests or not g.file_by_id(e.dst_file_id).is_test]
        for h in hops:
            cost, depth = go[h.src]
            new = cost + (0.4 if h.edge is None else _cost(h.edge))
            if h.dst not in done and new < best.get(h.dst, 1e9):
                best[h.dst], came[h.dst] = new, h
                heapq.heappush(queue, (new, depth + 1, h.dst))
    out.visited = len(done)
    return out


def inside(g: RepoGraph, s: Symbol) -> list[int]:
    """A symbol with the functions that belong to it: methods of a class, handlers of a component."""
    return list(dict.fromkeys([*g._with_members(s), *(c for _, c in _children(g, [s.id]))]))


def by_name(g: RepoGraph, start: list[int], goal: list[int]) -> tuple[int, int, int, list[Hop]] | None:
    """When no resolved way exists: (function, line, target it seems to call, resolved hops from there), found by an equal name."""
    back: dict[int, Hop | None] = dict.fromkeys(goal)
    frontier = list(goal)
    for _ in range(3):
        rows = [e for e in g.edges(Relationship.dst_symbol_id.in_(frontier), Relationship.kind.in_(STEPS), limit=300) if e.src_symbol_id and e.src_symbol_id not in back]
        frontier = []
        for e in rows:
            if e.src_symbol_id not in back and len(back) < 120:
                back[e.src_symbol_id] = Hop(e.src_symbol_id, e.dst_symbol_id, e)
                frontier.append(e.src_symbol_id)
    near = {*start, *(e.dst_symbol_id for e in g.edges(Relationship.src_symbol_id.in_(start), Relationship.kind.in_(STEPS), limit=60) if e.dst_symbol_id)}
    found = g.load([*back, *near])
    names = {}
    for i in back:
        s = found.get(i)
        if s is not None and i not in near and s.kind in FUNCTION_KINDS and not g.file_by_id(s.file_id).is_test:
            names.setdefault(s.name, i)
    for i in [*start, *sorted(near - set(start))]:
        s = found.get(i)
        if s is None or s.kind not in FUNCTION_KINDS:
            continue
        for n, line in enumerate(g.lines(g.file_by_id(s.file_id), s.start_line, min(s.end_line, s.start_line + 300)).splitlines(), s.start_line):
            for name in re.findall(r"(?:\.|->|::)([A-Za-z_]\w*)\s*\(", line) if n > s.start_line and not re.match(r"\s*(?:#|//|\*)", line) else []:
                if name in names:
                    hops, at = [], names[name]
                    while back.get(at) is not None:
                        hops.append(back[at])
                        at = back[at].dst
                    return i, n, names[name], hops
    return None


def common_callers(g: RepoGraph, a: Iterable[int], b: Iterable[int], limit: int = 5) -> list[int]:
    """Functions that use both directly."""
    def back(ids: Iterable[int]) -> set[int]:
        return {e.src_symbol_id for e in g.edges(Relationship.dst_symbol_id.in_(list(ids)), Relationship.kind.in_(STEPS), limit=600) if e.src_symbol_id}

    both = sorted(back(a) & back(b))
    g.load(both)
    both.sort(key=lambda i: (g.file_by_id(g.symbol(i).file_id).is_test, is_secondary(g.file_by_id(g.symbol(i).file_id).path)))
    return both[:limit]


# ---- text, tied back to symbols ------------------------------------------------------------
@dataclass
class Place:
    path: str
    line: int
    text: str
    symbol: Symbol | None
    test: bool
    prose: bool  # documentation or other text without behaviour


PROSE = {"markdown", "text", "rst", ""}
TEXT_SECONDS = 6.0  # reading all source for one answer, over all searches together. What was not read is reported as not searched


def places(g: RepoGraph, needle: str, pattern: str = "", limit: int = 400, case: bool = True) -> tuple[list[Place], bool]:
    """(lines that contain ``needle`` and match ``pattern``, whether all files were read), the program's own code first."""
    spent = getattr(g, "text_seconds", 0.0)
    if spent > TEXT_SECONDS:
        return [], False
    began = time.monotonic()
    found = g.search_text(needle, limit, case=case)
    g.text_seconds = spent + time.monotonic() - began
    rx = re.compile(pattern, 0 if case else re.I) if pattern else None
    out = []
    names = [h["path"] for h in found["files"]]
    files = {f.path: f for i in range(0, len(names), 400) for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.path.in_(names[i:i + 400])))}
    for h in found["files"]:
        f = files[h["path"]]
        g._files.setdefault(f.id, f)
        for m in h["matches"]:
            if rx is None or rx.search(m["text"]):
                out.append(Place(f.path, m["line"], m["text"].strip(), None, f.is_test, f.language in PROSE))
    out.sort(key=lambda p: (p.test, p.prose, is_secondary(p.path)))
    for p in out[:60]:
        f = files[p.path]
        if f.parsed and not p.prose:
            p.symbol = next((s for s in g.enclosing(f, p.line, p.line) if s.kind not in CONTAINER_KINDS), None)
    return out, not found["truncated"]


_WRITES = re.compile(r"\b(?:insert|update|delete|replace\s+into|truncate|merge)\b", re.I)
_READS = re.compile(r"^\s*(?:select|with)\b", re.I)
_WRITE_CALLS = r"\b(?:add|add_all|save|saveAll|create|createMany|insert\w*|update\w*|upsert|delete\w*|remove|destroy|persist|merge|store|bulk_\w+|commit|execute_update|put)\s*\("


def access(g: RepoGraph, e: Relationship) -> str:
    """``reads``, ``writes`` or empty for a query. Versions indexed earlier hold the method or the SQL text instead."""
    if e.label in ("reads", "writes", ""):
        return e.label
    if _READS.match(e.label):
        return "reads"
    if " " in e.label and _WRITES.search(e.label):
        return "writes"
    if not e.src_symbol_id:
        return ""
    s = g.symbol(e.src_symbol_id)
    f = g.file_by_id(s.file_id)
    line = g.lines(f, e.line, e.line)
    body = g.lines(f, e.line, min(s.end_line, e.line + 12))
    name = g.symbol(e.dst_symbol_id).name if e.dst_symbol_id else ""
    if re.search(rf"(?<![\w.])(?:new\s+)?{re.escape(name)}\s*[({{]", line) and re.search(_WRITE_CALLS, body):
        return "writes"
    if re.search(rf"{re.escape(name)}[\w.]*\.{_WRITE_CALLS[2:]}", line):
        return "writes"
    return "reads" if re.search(r"\b(?:get|find\w*|select|query|scalars?|all|first|filter|where|count|exists)\s*\(", line) else ""


_MODELS: OrderedDict[str, list[int]] = OrderedDict()  # stored types by version, which never change


def models(g: RepoGraph) -> list[Symbol]:
    """``g.models()``, remembered between questions, and without unpacking the properties of every symbol of a large repository."""
    if g._models is None:
        ids = _MODELS.get(g.v.id)
        if ids is None:
            kinds = ("class", "struct", "table", "model", "variable", "record", "interface")
            q = select(Symbol.id).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, File.is_test.is_(False), Symbol.kind.in_(kinds), cast(Symbol.meta, String).like('%"model"%')).limit(400)
            ids = [i for i, s in g.load(g.db.scalars(q)).items() if (s.meta or {}).get("model")]
            _MODELS[g.v.id] = ids
            while len(_MODELS) > 64:
                _MODELS.popitem(last=False)
        found = g.load(ids)
        g._models = sorted(found.values(), key=lambda s: (is_secondary(g.file_by_id(s.file_id).path), s.id))
    return g._models


def users_of(g: RepoGraph, models: list[Symbol]) -> list[tuple[Relationship, str]]:
    """Code outside the tests that works with stored data, with ``reads`` or ``writes`` where that is known."""
    ids = [m.id for m in models]
    rows = [e for e in g.edges(Relationship.kind == "queries", Relationship.dst_symbol_id.in_(ids), limit=600) if e.src_symbol_id]
    g.load([*(e.src_symbol_id for e in rows), *ids])
    g.load_files(e.src_file_id for e in rows)
    return [(e, access(g, e)) for e in rows if not g.file_by_id(e.src_file_id).is_test]


def assignments(g: RepoGraph, name: str) -> list[Place]:
    """Lines that give a field or variable a new value. They are found by name, so the object may be another one."""
    n = re.escape(name)
    pattern = rf"(?<![\w$])(?:[\w$\])]+(?:\.|->|\?\.))?{n}\s*(?:[-+*/|&^%]|<<|>>|\?\?|\|\|)?=(?![=>])|(?<![\w$]){n}(?:\+\+|--)|\bset\s+{n}\s*=|\bset{re.escape(name[:1].upper() + name[1:])}\s*\("
    found, _ = places(g, name, pattern, 300)
    more: list[Place] = []
    if name.islower():
        more, _ = places(g, f"set{name[:1].upper()}{name[1:]}", r"\(", 100)
    seen: set[tuple[str, int]] = set()
    out = []
    for p in [*found, *more]:
        if (p.path, p.line) not in seen and not p.prose:
            seen.add((p.path, p.line))
            out.append(p)
    return out


def derived(g: RepoGraph, s: Symbol, limit: int = 200) -> list[tuple[Relationship, int]]:
    """(row, how many steps away) for types built on this one, directly or through others."""
    seen, out, frontier = {s.id}, [], [s.id]
    for depth in range(1, 6):
        rows = g.edges(Relationship.dst_symbol_id.in_(frontier), Relationship.kind.in_(("inherits", "implements")), Relationship.src_symbol_id.is_not(None), limit=limit)
        frontier = []
        for e in rows:
            if e.src_symbol_id not in seen:
                seen.add(e.src_symbol_id)
                frontier.append(e.src_symbol_id)
                out.append((e, depth))
        if not frontier or len(out) >= limit:
            break
    g.load(e.src_symbol_id for e, _ in out)
    return out[:limit]


def configured(g: RepoGraph, key: str) -> list[Relationship]:
    """Rows that tie a setting to the code that reads it, when the index has them."""
    return [e for e in g.edges(Relationship.kind == "configures", or_(Relationship.label == key, Relationship.label.like(f"%{re.sub(r'([%_])', '', key)}%")), limit=60) if key in e.label]


__all__ = ["Hop", "Path", "Place", "access", "assignments", "by_name", "common_callers", "configured", "derived", "inside", "kind_of", "models", "path_between", "places", "users_of"]
