"""Plain data structures produced by parsing. All are JSON-serialisable so results can be cached."""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from typing import Any

FUNCTION_KINDS = {"function", "method", "constructor", "rpc"}
TYPE_KINDS = {"class", "interface", "struct", "enum", "trait", "type", "object", "protocol", "record", "table", "message", "model"}
GIVEN = dict.fromkeys(("add", "delete", "merge", "persist", "remove", "save", "saveandflush", "update", "insert", "attach", "saveorupdate"), "writes") | {"refresh": "reads"}  # what a session does with an object handed to it
PARENT = re.compile(r"^(?:super(?:\(.*\))?|base|parent)$")  # what a call on the base class is written on


@dataclass(slots=True)
class Symbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    signature: str = ""
    doc: str = ""
    parent: int | None = None  # index into ParsedFile.symbols
    exported: bool = False
    bases: list[str] = field(default_factory=list)
    params: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    name_line: int = 0


@dataclass(slots=True)
class ImportRef:
    module: str
    names: list[str] = field(default_factory=list)  # imported names, original spelling
    aliases: dict[str, str] = field(default_factory=dict)  # local name -> original name ("*" = module)
    line: int = 0
    kind: str = "import"


@dataclass(slots=True)
class CallRef:
    name: str
    line: int
    receiver: str = ""
    caller: int | None = None  # index into ParsedFile.symbols
    kind: str = "call"  # call | new | render | ref | type | event | sql | decorator | depends | indirect
    arg0: str = ""  # first string literal argument, used by framework analysis
    argc: int = -1  # number of arguments written at the call; -1 when a spread makes it unknowable
    via: str = ""  # what joins receiver and name: "." and "->" need a value, "::" needs a type or module
    args: Sequence[str] = ()  # arguments that are plain names, by position ("" otherwise)


@dataclass(slots=True)
class EndpointRef:
    method: str
    path: str
    line: int
    handler: str = ""
    framework: str = ""
    router: str = ""  # variable the route was registered on
    symbol: int | None = None
    host: str = ""  # subdomain or host that the route is limited to
    needs_mount: bool = False  # the address is only a part until something mounts it
    unsure: bool = False  # a part of the address is not written here as text


@dataclass(slots=True)
class HttpCall:
    method: str
    path: str
    line: int
    caller: int | None = None
    base: str = ""  # variable that held the base URL, when there was one
    elsewhere: bool = False  # it names another host beside the path, as test clients do


@dataclass
class ParsedFile:
    language: str
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    calls: list[CallRef] = field(default_factory=list)
    endpoints: list[EndpointRef] = field(default_factory=list)
    http_calls: list[HttpCall] = field(default_factory=list)
    mounts: list[dict] = field(default_factory=list)  # {"target", "prefix", "on"}: router mounted under a prefix
    prefixes: dict[str, str] = field(default_factory=dict)  # router variable -> its own prefix
    package: str = ""
    default_export: str = ""
    exports: dict[str, str] = field(default_factory=dict)  # public name -> local name, when they are stated separately
    tables: list[dict] = field(default_factory=list)  # {"name", "owner", "items"}: functions stored in a dictionary or list
    channels: list[dict] = field(default_factory=list)  # {"role", "name", "line", "caller", "handler"}: queues and events
    wires: list[dict] = field(default_factory=list)  # what frameworks connect without a call; ``wiring`` lists the kinds
    bindings: dict[str, str] = field(default_factory=dict)  # interface -> implementation registered with a container
    unresolved: list[dict] = field(default_factory=list)  # {"kind", "line", "text"}: targets known only at run time
    inner: list[str] = field(default_factory=list)  # parameters of unnamed functions written at file level
    flag_lines: dict[str, int] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)  # main_guard, app_instance, react_root, listens
    doc: str = ""
    has_errors: bool = False
    parsed: bool = False
    note: str = ""
    aside: bool = False  # copied from another project, generated or minified: see ``set_aside``

    def set_aside(self) -> None:
        """Keep what is defined here and nothing that would make it part of this program: no calls, routes, events, settings or stored data."""
        self.aside, self.calls = True, []
        self.endpoints, self.http_calls, self.mounts, self.channels, self.wires, self.flags, self.tables, self.unresolved = [], [], [], [], [], [], [], []
        self.prefixes, self.bindings, self.flag_lines = {}, {}, {}
        if any("model" in s.meta for s in self.symbols):
            for s in (kept := self.symbols):
                for key in ("model", "table", "fields", "refs", "task", "repos", "entity"):
                    s.meta.pop(key, None)
            self.symbols = kept

    def to_dict(self) -> dict:
        """Plain data for JSON. It shares lists with this object, so it is for writing, not for changing."""
        d = {k: v for k, v in vars(self).items() if v or k in ("language", "parsed")}
        for key, (_, names) in _PARTS.items():
            d[key] = [{k: v for k in names if (v := getattr(x, k)) or k in _KEPT or v.__class__ is int} for x in getattr(self, key)]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> ParsedFile:
        d = dict(d)
        for key, (typ, _) in _PARTS.items():
            d[key] = [typ(**x) for x in d.get(key, [])]
        for x in [*d["symbols"], *d["calls"]]:  # the same few names come back thousands of times
            x.name, x.kind = sys.intern(x.name), sys.intern(x.kind)
        for c in d["calls"]:
            c.receiver, c.via = sys.intern(c.receiver), sys.intern(c.via)
        return cls(**d)


_PARTS = {key: (typ, tuple(f.name for f in fields(typ))) for key, typ in (("symbols", Symbol), ("imports", ImportRef), ("calls", CallRef), ("endpoints", EndpointRef), ("http_calls", HttpCall))}
_KEPT = {"name", "kind", "module", "method", "path"}  # written even when empty: they have no default


@dataclass(slots=True)
class Edge:
    """A relationship. ``confidence`` is 1.0 only when resolution was exact."""

    kind: str  # imports | calls | inherits | overrides | renders | requests | queries | references | relates
    src_file: str
    dst_file: str | None
    src_symbol: tuple[str, int] | None = None  # (path, symbol index)
    dst_symbol: tuple[str, int] | None = None
    line: int = 0
    confidence: float = 1.0
    provenance: str = ""
    label: str = ""
