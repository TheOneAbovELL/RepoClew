"""What linking remembers from one version of a repository to the next.

While the calls of a file are resolved, the linker notes every *fact* that it looks at. A fact is either a path, which
stands for the interface of that file (its symbols without line numbers and without what only its functions use), or a
tuple that names something smaller or wider:

| Fact | Value |
| --- | --- |
| ``("name", path, name)`` | what an imported name stands for in a file |
| ``("bindings" / "wildcards" / "reexports", path)`` | all imports of a file, of one sort |
| ``("inside", path)`` | the interface, the imports and the variables inside functions |
| ``("peers", family, scope, name)`` | a name in a package or, with a leading slash, in a folder |
| ``("parts", family, folder, type)`` | methods written outside their type |
| ``("only", function, family, name)`` | the one function or type with this name, if there is just one |
| ``("included", path, name)`` | what a C or C++ file sees under a name through its includes |
| ``("key", family, name)`` | functions that tables and object literals store under this name |
| ``("bodies", type, name)``, ``("helper", name)`` | bodies of a C or C++ function; the global PHP function with this name |
| ``("object", name)`` | the one JavaScript object with this name that has functions |
| ``("bases" / "derived" / "replaced", symbol)`` | neighbours in the class hierarchy |
| ``("model" / "store" / "bound", name)`` | stored types, sets of rows, registrations in a container |
| ``("exists", path)``, ``("rust",)`` | whether there is such a file; the module tree of Rust |

A file is resolved again when its content, its imports or one of its facts differ. That makes the result the same as
that of a full run, which ``tests/test_incremental.py`` checks with random edits.
"""

from __future__ import annotations

import functools
import marshal
import sys
import zlib
from array import array
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import blake2b

from .model import Edge

FORMAT = 1


def edges_digest(edges: list[Edge]) -> str:
    return digest([(e.kind, e.dst_file, e.src_symbol, e.dst_symbol, e.line, e.confidence, e.provenance, e.label) for e in edges]) if edges else ""


def short_digest(value: object) -> bytes:
    return blake2b(repr(value).encode("utf-8", "surrogatepass"), digest_size=8).digest()


def digest(value: object) -> str:
    return blake2b(repr(value).encode("utf-8", "surrogatepass"), digest_size=8).hexdigest()


class Note:
    """A remembered answer together with the facts it rests on. Notes can rest on other notes."""

    __slots__ = ("facts", "value")

    def __init__(self, value: object, facts: tuple):
        self.value, self.facts = value, facts


def remembered(store: str) -> Callable:
    """Answer the same question once, and pass on what the answer rests on each time it is used.

    For methods that change nothing and take plain arguments by position.
    """
    def wrap(fn: Callable) -> Callable:
        name = fn.__name__

        @functools.wraps(fn)
        def ask(self, *args):  # noqa: ANN001, ANN002, ANN202
            answers = self.__dict__[store].get(name)
            if answers is None:
                answers = self.__dict__[store][name] = {}
            note = answers.get(args)
            if note is None:
                outer, self._deps = self._deps, set()
                try:
                    value = fn(self, *args)
                finally:
                    inner, self._deps = self._deps, outer
                note = answers[args] = Note(value, tuple(inner))
            self._deps.add(note)
            return note.value
        return ask
    return wrap


def flatten(notes: set, own: str) -> list:
    """The facts behind a set of facts and notes. A file's own interface and imports are compared separately."""
    facts, seen, todo = set(), set(), list(notes)
    while todo:
        x = todo.pop()
        if x.__class__ is not Note:
            facts.add(x)
        elif id(x) not in seen:
            seen.add(id(x))
            todo.extend(x.facts)
    mine = {"name", "bindings", "wildcards", "reexports", "inside"}
    return [f for f in facts if f != own and (f.__class__ is str or f[0] not in mine or f[1] != own)]


@dataclass(slots=True)
class FileLinks:
    """The outcome of resolving the calls of one file."""

    edges: list[Edge] = field(default_factory=list)
    handed: list[tuple] = field(default_factory=list)  # (receiving function, function given to it, parameter)
    unknown: list[dict] = field(default_factory=list)
    routed: list[tuple] = field(default_factory=list)  # (function that registers routes on a parameter, arguments given to it, line)
    deps: array = field(default_factory=lambda: array("I"))  # numbers of the facts it rests on
    mark: str = ""  # digest of the edges
    unsolved: bytes = b""  # member calls without a target: [(name, cause, count, lines)]


@dataclass
class LinkState:
    """Everything a later run needs, without the source or the parse results."""

    shared: str = ""                                        # what every file depends on
    contents: dict[str, str] = field(default_factory=dict)  # path -> digest of the parse result
    imports: dict[str, str] = field(default_factory=dict)   # path -> digest of what its imports stand for
    links: dict[str, FileLinks] = field(default_factory=dict)
    facts: dict[object, int] = field(default_factory=dict)  # fact -> its number
    values: bytes = b""                                     # digest of each value, eight bytes each, by number
    edges: dict[str, str] = field(default_factory=dict)     # path -> digest of all edges that start there

    def dump(self) -> bytes:
        """Written in parts, so that the whole never exists twice in memory."""
        press, out = zlib.compressobj(1), []

        def put(part: object) -> None:
            raw = marshal.dumps(part)
            out.append(press.compress(len(raw).to_bytes(4, "little") + raw))

        put((self.shared, self.contents, self.imports, list(self.facts), self.values, self.edges, len(self.links)))
        rows = []
        for p, x in self.links.items():
            rows.append((p, x.mark, [(e.kind, e.dst_file, e.src_symbol and e.src_symbol[1], e.dst_symbol and e.dst_symbol[1], e.line, e.confidence, e.provenance, e.label) for e in x.edges],
                         x.handed, x.unknown, x.routed, x.deps.tobytes(), x.unsolved))
            if len(rows) == PART:
                put(rows)
                rows = []
        put(rows)
        body = b"".join([*out, press.flush()])
        return _seal(body) + body

    @classmethod
    def load(cls, blob: bytes) -> LinkState | None:
        """None when the bytes are damaged or come from another version of the engine: then link without it.

        ``marshal`` is only safe for bytes that this code wrote, which the seal in front makes sure of.
        """
        if len(blob) <= SEAL or blob[:SEAL] != _seal(memoryview(blob)[SEAL:]):
            return None
        source, words = BytesReader(memoryview(blob)[SEAL:]), {}
        shared, contents, imports, facts, values, edges, count = source.part()
        out = cls(shared, contents, imports, {}, {k: i for i, k in enumerate(facts)}, values, edges)
        same = words.setdefault  # parts are read one by one, so equal text has to be brought together again
        for x in contents:
            same(x, x)
        while len(out.links) < count:
            for path, mark, rows, handed, unknown, routed, deps, unsolved in source.part():
                path = same(path, path)
                links = out.links[path] = FileLinks([Edge(kind, path, dst := same(d, d), None if a is None else (path, a), None if b is None else (dst, b), line, conf, same(how, how), same(label, label))
                                                     for kind, d, a, b, line, conf, how, label in rows], handed, unknown, routed, array("I"), mark, unsolved)
                links.deps.frombytes(deps)
        return out


class BytesReader:
    """Reads back one part after the other."""

    def __init__(self, body: memoryview):
        self.press, self.body, self.at, self.ready = zlib.decompressobj(), body, 0, b""

    def _take(self, n: int) -> bytes:
        while len(self.ready) < n:
            self.ready += self.press.decompress(self.body[self.at: self.at + 1_000_000])
            self.at += 1_000_000
        got, self.ready = self.ready[:n], self.ready[n:]
        return got

    def part(self):  # noqa: ANN201
        return marshal.loads(self._take(int.from_bytes(self._take(4), "little")))


PART = 500  # files written at a time
SEAL = 16


def _seal(body: bytes | memoryview) -> bytes:
    from . import ENGINE_VERSION
    return blake2b(body, digest_size=SEAL, key=f"{FORMAT} {ENGINE_VERSION} {sys.version_info[:2]} {sys.byteorder}".encode()).digest()
