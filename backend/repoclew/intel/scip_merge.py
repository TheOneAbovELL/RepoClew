"""Brings what compilers found (``scip``) into the relationships that our own linker worked out.

Our linker goes first and the index then corrects it. Where both speak about the same name on the same line, the
index wins, and how often it had to is counted: a free measure of our accuracy. A call stays a call only where our
parser saw one; every other occurrence is a reference, or a change would seem to reach further than it does.

The linker keeps one row for the same call in the same function, and so does this module.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

from .model import FUNCTION_KINDS, TYPE_KINDS, Edge, ParsedFile, Symbol
from .scip import Facts, last_name

SymRef = tuple[str, int]
CONFIDENCE = 0.97
MADE = {"call", "new", "render"}  # what our parser calls a call
CHANGED = {"calls", "renders", "references"}  # rows whose target an index can correct
_SPECIAL = re.compile(r"passed as a value|dependency injection|dependency container|through \.|unless a derived type|may run instead|only implementation|received as|decorator")


@dataclass
class IndexedFile:
    tool: str  # name and version of the indexer
    facts: bytes  # Facts.pack()


@dataclass
class Index:
    """Everything that all indexes of a version say, by path. ``result`` is filled by ``merge``."""

    files: dict[str, IndexedFile] = field(default_factory=dict)
    digest: str = ""
    result: dict = field(default_factory=dict)


def _spot(s: Symbol) -> int:
    return s.name_line or s.start_line


class _Definitions:
    """Which of our symbols each symbol of the index is."""

    def __init__(self, files: dict[str, ParsedFile], index: Index):
        self.files = files
        self.of: dict[str, list[SymRef]] = defaultdict(list)
        self.known: set[tuple[str, str]] = set()  # everything that the index defines, also what we do not list
        self.packages: set[str] = set()
        for path, x in index.files.items():
            at: dict[tuple[int, str], int] = {}
            makers: dict[int, int] = {}
            for i, s in enumerate(files[path].symbols):
                at.setdefault((_spot(s), s.name), i)
                if s.kind == "constructor":
                    makers[_spot(s)] = i
            for symbol, line, text in Facts.unpack(x.facts).definitions:
                key = self.key(path, symbol)
                self.known.add(key)
                self.packages.add(package(symbol))
                i = at.get((line, text), makers.get(line) if text == "constructor" else None)
                if i is not None and (path, i) not in self.of[key]:
                    self.of[key].append((path, i))

    @staticmethod
    def key(path: str, symbol: str) -> tuple[str, str]:
        return (path, symbol) if symbol.startswith("local ") else ("", symbol)

    def sym(self, ref: SymRef) -> Symbol:
        return self.files[ref[0]].symbols[ref[1]]

    def whole(self, ref: SymRef) -> SymRef:
        """The class for its constructor, because ``Cart()`` means both."""
        s = self.sym(ref)
        return (ref[0], s.parent) if s.kind == "constructor" and s.parent is not None else ref

    def same(self, ref: SymRef) -> tuple[str, int | None, str]:
        """Equal for a class and its constructor, and for all declarations of one overloaded function."""
        path, i = self.whole(ref)
        s = self.files[path].symbols[i]
        return path, s.parent, s.name


def package(symbol: str) -> str:
    """Manager and name, without the version, which differs between the source of a package and its published copy."""
    return " ".join(symbol.split(" ", 3)[1:3])


class _File:
    """One source file: who encloses a line, and what our parser saw there."""

    def __init__(self, path: str, pf: ParsedFile):
        self.path, self.symbols = path, pf.symbols
        self.scopes = sorted(((s.end_line - s.start_line, -i, s.start_line, s.end_line, i) for i, s in enumerate(pf.symbols) if s.kind in FUNCTION_KINDS | TYPE_KINDS))
        self.calls: dict[tuple[int, str], list] = defaultdict(list)
        for c in pf.calls:
            if c.kind in MADE:
                self.calls[(c.line, c.name)].append(c)
        self.first = min((s.start_line for s in pf.symbols if s.kind in FUNCTION_KINDS | TYPE_KINDS), default=1 << 30)
        self.imported = {n for i in pf.imports for n in (*i.names, *i.aliases)}
        self.import_lines = {i.line for i in pf.imports}
        self.aliases = {k: v for i in pf.imports for k, v in i.aliases.items()}
        self.rows: dict[int, list[Edge]] = defaultdict(list)  # what our linker found, by line
        self.last_import = max(self.import_lines, default=0)

    def around(self, line: int) -> SymRef | None:
        i = next((i for _, _, a, b, i in self.scopes if a <= line <= b), None)
        return None if i is None else (self.path, i)

    def rows_at(self, line: int, text: str, defs: _Definitions) -> list[Edge]:
        """Our rows for a name on a line, without those that say something else than "this name is that definition"."""
        named = {text, self.aliases.get(text, text)}
        return [e for e in self.rows.get(line, ()) if defs.sym(defs.whole(e.dst_symbol)).name in named and not _SPECIAL.search(e.provenance)]

    def binds(self, line: int, text: str) -> bool:
        """Whether a name at the top of a file is only being imported there."""
        return line in self.import_lines or text in self.imported and line <= self.last_import + 60 and line < self.first and not self.calls.get((line, text))


def _replacements(linker, ref: SymRef) -> set[SymRef]:  # noqa: ANN001
    """Methods that can run in place of this one."""
    out, todo = set(), [ref]
    while todo and len(out) < 500:
        for other in linker.replaced_by.get(todo.pop(), ()):
            if other not in out:
                out.add(other)
                todo.append(other)
    return out


def _one(refs: list[SymRef]) -> SymRef | None:
    """One definition out of several declarations of a symbol: the last in the file, which has the body. None across files."""
    return refs[-1] if refs and len({p for p, _ in refs}) == 1 else None


def merge(linker, index: Index) -> set[str]:  # noqa: ANN001
    """Correct and complete the relationships of ``linker``. Called after its calls are linked and before events, guards and tests.

    ``linker._from_calls`` marks the rows that the link state keeps for the next version. Those objects stay as our linker
    made them: this works on copies. Returns the files that the index speaks about, whose rows are then compared as a whole,
    so an update never keeps a row that only an earlier index supported.
    """
    files = linker.files
    index.files = {p: x for p, x in index.files.items() if p in files}
    defs = _Definitions(files, index)
    counts: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(("agreed", "corrected", "removed", "added"), 0))
    samples: list[dict] = []
    unclear = 0
    edges, (a, b) = linker.out.edges, linker._from_calls
    own = [e for e in edges[a:b] if e.src_file not in index.files]
    mine: dict[str, list[Edge]] = defaultdict(list)
    for e in edges[a:b]:
        if e.src_file in index.files:
            mine[e.src_file].append(replace(e))  # the original belongs to the link state
    joined = {(e.src_symbol, defs.same(e.dst_symbol)) for e in (*edges[:a], *edges[b:]) if e.dst_symbol and e.src_file in index.files}  # inheritance and the like already says it

    def note(kind: str, what: str, path: str, line: int, name: str, ours: SymRef | None, theirs: SymRef | None) -> None:
        counts[kind][what] += 1
        if what != "agreed":
            samples.append({"kind": kind, "what": what, "path": path, "line": line, "name": name, "ours": ours and f"{ours[0]}:{_spot(defs.sym(ours))}", "index": theirs and f"{theirs[0]}:{_spot(defs.sym(theirs))}"})

    merged: list[Edge] = []
    for path in files:
        if path not in index.files:
            continue
        x, f, rows = index.files[path], _File(path, files[path]), mine[path]
        how = f"compiler index ({x.tool})"[:80]
        for e in rows:
            if e.dst_symbol and e.kind in CHANGED:
                f.rows[e.line].append(e)
        have = {(e.src_symbol, defs.same(e.dst_symbol)): e for e in rows if e.dst_symbol}
        spots: dict[tuple[int, str], dict[object, bool]] = defaultdict(dict)
        for symbol, line, text in Facts.unpack(x.facts).uses:
            key = defs.key(path, symbol)
            refs = defs.of.get(key)
            if refs:
                spots[(line, text)][tuple(refs)] = True
            elif key in defs.known or symbol.startswith("local ") or package(symbol) in defs.packages:
                spots[(line, text)][None] = True  # it is ours, but not something that we list
            else:
                spots[(line, text)][last_name(symbol)[1]] = True  # it belongs to another package: only its kind is known

        # First what is wrong, because one row can stand for several lines: a line that really means it brings it back below.
        gone: dict[int, Edge] = {}
        settled: list[tuple[int, str, tuple[SymRef, ...]]] = []
        for (line, text), found in spots.items():
            kinds = {k for k in found if k.__class__ is str}
            if len(found) > 1 and len(kinds) < len(found):
                unclear += 1
                continue
            refs = next(iter(found))
            if refs is None or f.binds(line, text):
                continue
            if kinds:
                for e in f.rows_at(line, text, defs):
                    # an index can name the type of a result where we mean the method that gives it; that is no contradiction
                    if e.dst_file in index.files and ("type" in kinds) == (defs.sym(defs.whole(e.dst_symbol)).kind in TYPE_KINDS) and id(e) not in gone:
                        gone[id(e)] = e
                        note(e.kind, "removed", path, line, text, e.dst_symbol, None)
                continue
            settled.append((line, text, refs))
            fits = {defs.same(r) for r in refs}
            instead = {o for r in refs for o in _replacements(linker, r)}
            for e in f.rows_at(line, text, defs):
                if defs.same(e.dst_symbol) not in fits and e.dst_symbol not in instead:
                    gone[id(e)] = e
        for e in gone.values():
            if have.get((e.src_symbol, defs.same(e.dst_symbol))) is e:
                del have[(e.src_symbol, defs.same(e.dst_symbol))]

        new: list[Edge] = []
        noted: set[int] = set()
        for line, text, refs in settled:
            made = f.calls.get((line, text), ())
            wrong = [e for e in f.rows_at(line, text, defs) if id(e) in gone and id(e) not in noted and defs.same(e.dst_symbol) not in {defs.same(r) for r in refs}]
            for src in list(dict.fromkeys((path, c.caller) if c.caller is not None else None for c in made)) or [f.around(line)]:
                same = next((e for r in refs if (e := have.get((src, defs.same(r)))) is not None), None)
                target = same.dst_symbol if same is not None else _one(list(refs))
                if target is None:
                    unclear += 1
                    continue
                mine_here = [e for e in wrong if e.src_symbol == src]
                noted.update(map(id, mine_here))
                if same is not None:
                    if same.line == line and not mine_here:
                        note(same.kind, "agreed", path, line, text, None, target)
                    for e in mine_here:
                        note(e.kind, "corrected", path, line, text, e.dst_symbol, target)
                    if same.confidence < CONFIDENCE and same.kind in CHANGED and not _SPECIAL.search(same.provenance):
                        same.confidence, same.provenance = CONFIDENCE, how
                    continue
                if (src, defs.same(target)) in joined or src == target or src is not None and defs.same(src) == defs.same(target) and not made:
                    continue
                about = defs.sym(target).kind
                kind = "renders" if made and made[0].kind == "render" else "calls" if made and about in FUNCTION_KINDS | TYPE_KINDS else "references"
                label = "" if kind != "calls" else "calls itself" if src == target else "creates" if about not in FUNCTION_KINDS or made[0].kind == "new" else ""
                edge = Edge(kind, path, target[0], src, target, line, CONFIDENCE, how, label)
                if mine_here:
                    for e in mine_here:
                        note(e.kind, "corrected", path, line, text, e.dst_symbol, target)
                else:
                    note(kind, "added", path, line, text, None, target)
                have[(src, defs.same(target))] = edge
                new.append(edge)
        merged += [e for e in rows if id(e) not in gone] + new

    before, after = edges[:a], edges[b:]
    merged += _implementations(defs, index, before, after, note)
    linker.out.edges = [*before, *own, *after, *merged]
    index.result = {"comparison": dict(counts), "unclear": unclear, "samples": samples}
    return set(index.files)


def _implementations(defs: _Definitions, index: Index, before: list[Edge], after: list[Edge], note) -> list[Edge]:  # noqa: ANN001
    """Types that build on others, and methods that take the place of others."""
    kinds = {"inherits", "implements", "overrides"}
    places = {(e.src_symbol, e.dst_symbol): (part, i) for part in (before, after) for i, e in enumerate(part) if e.kind in kinds}
    out: list[Edge] = []
    for path, x in index.files.items():
        how = f"compiler index ({x.tool})"[:80]
        for symbol, base in Facts.unpack(x.facts).implementations:
            src, dst = _one(defs.of.get(defs.key(path, symbol), [])), _one(defs.of.get(defs.key(path, base), []))
            if src is None or dst is None or src == dst:
                continue
            s, t = defs.sym(src), defs.sym(dst)
            if s.kind in FUNCTION_KINDS and t.kind in FUNCTION_KINDS:
                kind = "overrides"
            elif s.kind in TYPE_KINDS and t.kind in TYPE_KINDS:
                kind = "implements" if t.kind in ("interface", "trait", "protocol") and s.kind != t.kind else "inherits"
            else:
                continue
            if place := places.get((src, dst)):
                part, i = place
                note(part[i].kind, "agreed", src[0], _spot(s), s.name, None, dst)
                if part[i].confidence < CONFIDENCE:
                    part[i] = replace(part[i], confidence=CONFIDENCE, provenance=how)
                continue
            places[(src, dst)] = out, len(out)
            out.append(Edge(kind, src[0], dst[0], src, dst, _spot(s), CONFIDENCE, how, t.name if kind != "overrides" else s.name))
            note(kind, "added", src[0], _spot(s), s.name, None, dst)
    return out


__all__ = ["Index", "IndexedFile", "merge"]
