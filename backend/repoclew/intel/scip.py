"""Reader for SCIP indexes: what a compiler or type checker found out about a repository.

SCIP is an open protobuf format (Apache-2.0, https://github.com/sourcegraph/scip, ``scip.proto``) that free indexers
write in a project's own CI. This reads the few fields that are needed, one document at a time, and never the whole
index at once. The bytes come from a stranger: every length is checked against what is there, nothing is recursive,
and there are limits on everything that is counted. ``read_document`` is meant to run in a process that can be killed.

An index does not say which commit it was made from. So each document is compared with the source we have: where the
index says that a symbol is named, its name must stand there.
"""

from __future__ import annotations

import json
import re
import zlib
from collections.abc import Container, Iterator, Mapping
from dataclasses import dataclass, field
from typing import BinaryIO

MAX_INDEX = 1 << 30
MAX_DOCUMENT = 64 << 20
MAX_DOCUMENTS = 200_000
MAX_OCCURRENCES = 500_000  # in one document
MAX_SYMBOL = 4000  # characters of one symbol
MAX_RELATED = 200  # relationships of one symbol
MIN_MATCH = 0.7  # share of names that must stand where the index says
DEFINITION, IMPORT = 0x1, 0x2
UTF8, UTF16, UTF32 = 1, 2, 3
_WORD = re.compile(r"[^\W\d][\w$]*|[$@#][\w$]+")


class ScipError(ValueError):
    """The bytes are not a usable SCIP index. The message is safe to show."""


# ---- protobuf ---------------------------------------------------------------------
def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if at >= len(data) or shift > 63:
            raise ScipError("The index is damaged: a number is cut off.")
        b = data[at]
        at += 1
        value |= (b & 0x7F) << shift
        if b < 0x80:
            return value, at
        shift += 7


def fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """(field number, value) of one message. Groups, which nest without a length, do not occur in SCIP and are refused."""
    at, end = 0, len(data)
    while at < end:
        tag = data[at]
        at += 1
        if tag >= 0x80:
            tag, at = _varint(data, at - 1)
        kind = tag & 7
        if kind == 2:
            size = data[at] if at < end else 0x80
            if size >= 0x80:
                size, at = _varint(data, at)
            else:
                at += 1
            if size > end - at:
                raise ScipError("The index is damaged: a part is cut off.")
            yield tag >> 3, data[at:at + size]
            at += size
        elif kind == 0:
            value, at = _varint(data, at)
            yield tag >> 3, value
        elif kind in (1, 5):
            at += 8 if kind == 1 else 4
            if at > end:
                raise ScipError("The index is damaged: a part is cut off.")
        else:
            raise ScipError("This is not a SCIP index.")


def _number(value: int | bytes) -> int:
    """An int32 as written by protobuf. Negative or huge numbers become -1, which no position has."""
    return value if value.__class__ is int and value < 1 << 31 else -1


def _text(value: int | bytes, limit: int = MAX_SYMBOL) -> str:
    return value.decode("utf-8", "replace") if value.__class__ is bytes and len(value) <= limit else ""


def _numbers(value: int | bytes, out: list[int]) -> None:
    """``repeated int32``: packed into one part, or one field each."""
    if value.__class__ is int:
        out.append(_number(value))
        return
    at = 0
    while at < len(value) and len(out) < 5:
        n, at = _varint(value, at)
        out.append(_number(n))


# ---- the index as a stream -----------------------------------------------------------
@dataclass
class Tool:
    name: str = ""
    version: str = ""

    @property
    def label(self) -> str:
        return " ".join(x for x in (self.name, self.version) if x) or "unknown tool"


def _tool(data: bytes) -> Tool:
    tool = Tool()
    for no, value in fields(data):
        if no == 2 and value.__class__ is bytes:
            for part, text in fields(value):
                if part in (1, 2):
                    clean = re.sub(r"[^\w.+@/ -]", "", _text(text, 200))[:40]
                    setattr(tool, "name" if part == 1 else "version", clean)
    return tool


def _stream_varint(fh: BinaryIO) -> int | None:
    value = shift = 0
    while True:
        b = fh.read(1)
        if not b:
            if shift:
                raise ScipError("The index is damaged: it ends too early.")
            return None
        value |= (b[0] & 0x7F) << shift
        if b[0] < 0x80:
            return value
        shift += 7
        if shift > 63:
            raise ScipError("This is not a SCIP index.")


def parts(fh: BinaryIO) -> Iterator[Tool | bytes]:
    """The tool that wrote the index, and the bytes of each document. External symbols are passed over."""
    seen = documents = 0
    while (tag := _stream_varint(fh)) is not None:
        if tag & 7 != 2 or not 1 <= tag >> 3 <= 200:
            raise ScipError("This is not a SCIP index.")
        size = _stream_varint(fh)
        if size is None or (seen := seen + size) > MAX_INDEX:
            raise ScipError("The index is damaged or too large.")
        number = tag >> 3
        if number == 2:
            documents += 1
            if documents > MAX_DOCUMENTS:
                raise ScipError(f"The index has more than {MAX_DOCUMENTS:,} documents.")
        keep = number == 1 and size <= 1 << 20 or number == 2 and size <= MAX_DOCUMENT
        left, chunks = size, []
        while left:
            chunk = fh.read(min(left, 1 << 20))
            if not chunk:
                raise ScipError("The index is damaged: it ends too early.")
            left -= len(chunk)
            if keep:
                chunks.append(chunk)
        if keep:
            yield _tool(b"".join(chunks)) if number == 1 else b"".join(chunks)


def path_of(document: bytes) -> str:
    """The path in a document, without reading the rest. Producers write it among the first fields."""
    try:
        for i, (no, value) in enumerate(fields(document)):
            if no == 1:
                return _text(value, 1000)
            if i > 200_000:
                break
    except ScipError:
        pass
    return ""


# ---- symbols ---------------------------------------------------------------------------
def last_name(symbol: str) -> tuple[str, str]:
    """(name, kind) of the last descriptor of a symbol.

    ``npm pkg 1.0 src/`cart.ts`/Cart#total().`` gives ("total", "method"). Kinds: namespace, type, term, method, macro,
    meta, parameter, type parameter, local. ("", "") when it cannot be read.
    """
    if symbol.startswith("local "):
        return symbol[6:], "local"
    at = 0
    for _ in range(4):  # scheme, manager, package, version; a space inside one of them is written twice
        while True:
            at = symbol.find(" ", at)
            if at < 0:
                return "", ""
            if symbol[at + 1:at + 2] != " ":
                at += 1
                break
            at += 2
    name = kind = ""
    end = len(symbol)
    while at < end:
        c, opened = symbol[at], ""
        if c in "([":
            opened, at = c, at + 1
        if symbol[at:at + 1] == "`":
            start = at = at + 1
            while True:
                at = symbol.find("`", at)
                if at < 0:
                    return "", ""
                if symbol[at + 1:at + 2] != "`":
                    break
                at += 2
            name = symbol[start:at].replace("``", "`")
            at += 1
        else:
            start = at
            while at < end and (symbol[at].isalnum() or symbol[at] in "_+-$"):
                at += 1
            name = symbol[start:at]
        mark = symbol[at:at + 1]
        at += 1
        if opened:
            if mark != (")" if opened == "(" else "]"):
                return "", ""
            kind = "parameter" if opened == "(" else "type parameter"
        elif mark == "(":
            at = symbol.find(")", at) + 1
            if not at or symbol[at:at + 1] != ".":
                return "", ""
            at, kind = at + 1, "method"
        elif mark in ("/", "#", ".", ":", "!"):
            kind = {"/": "namespace", "#": "type", ".": "term", ":": "meta", "!": "macro"}[mark]
        else:
            return "", ""
    return name, kind


CONSTRUCTORS = {"<constructor>", "constructor", "<init>", "__init__", ".ctor", "new"}


# ---- one document -------------------------------------------------------------------------
@dataclass
class Facts:
    """What one document says about our copy of the file. Lines count from 1."""

    checked: int = 0  # occurrences whose name could be compared with the source
    matched: int = 0
    occurrences: int = 0
    truncated: bool = False
    definitions: list[tuple[str, int, str]] = field(default_factory=list)  # (symbol, line, text)
    uses: list[tuple[str, int, str]] = field(default_factory=list)
    implementations: list[tuple[str, str]] = field(default_factory=list)  # (symbol, what it implements or replaces)

    @property
    def trusted(self) -> bool:
        return self.checked == 0 or self.matched / self.checked >= MIN_MATCH

    def pack(self) -> bytes:
        """Compressed, with each symbol once: an index of a large repository names millions of places."""
        table: dict[str, int] = {}
        number = lambda s: table.setdefault(s, len(table))  # noqa: E731
        rows = [[(number(s), n, t) for s, n, t in part] for part in (self.definitions, self.uses)] + [[(number(a), number(b)) for a, b in self.implementations]]
        return zlib.compress(json.dumps([self.checked, self.matched, self.occurrences, self.truncated, list(table), *rows], separators=(",", ":")).encode(), 1)

    @classmethod
    def unpack(cls, blob: bytes) -> Facts:
        checked, matched, seen, cut, table, defs, uses, impl = json.loads(zlib.decompress(blob))
        return cls(checked, matched, seen, cut, [(table[s], n, t) for s, n, t in defs], [(table[s], n, t) for s, n, t in uses], [(table[a], table[b]) for a, b in impl])


def _slice(line: str, start: int, end: int, encoding: int) -> str:
    """Characters between two columns, which count bytes, UTF-16 units or characters."""
    if line.isascii() or encoding == UTF32:
        return line[start:end]
    if encoding == UTF8:
        return line.encode()[start:end].decode("utf-8", "replace")
    return line.encode("utf-16-le", "surrogatepass")[2 * start:2 * end].decode("utf-16-le", "replace")


def _range(data: bytes) -> tuple[int, int, int, int]:
    """A typed range: SingleLineRange has three numbers, MultiLineRange four. Absent numbers are 0."""
    got = {no: _number(v) for no, v in fields(data) if no <= 4}
    return got.get(1, 0), got.get(2, 0), got.get(3, 0), got.get(4, 0)


def _occurrence(data: bytes) -> tuple[int, int, int, str, int] | None:
    """(line, start, end, symbol, roles), all from 0. None for one that spans lines, is empty or has no symbol."""
    old: list[int] = []
    typed = None
    symbol, roles = "", 0
    for no, value in fields(data):
        if no == 1:
            _numbers(value, old)
        elif no == 2:
            symbol = _text(value)
        elif no == 3:
            roles = _number(value)
        elif no == 8 and value.__class__ is bytes:
            line, a, b, _ = _range(value)
            typed = (line, a, line, b)
        elif no == 9 and value.__class__ is bytes:
            typed = _range(value)
    if typed is None:
        if len(old) == 3:
            typed = (old[0], old[1], old[0], old[2])
        elif len(old) == 4:
            typed = (old[0], old[1], old[2], old[3])
        else:
            return None
    line, a, last, b = typed
    return (line, a, b, symbol, max(roles, 0)) if symbol and line == last and 0 <= line and 0 <= a < b else None


def _said(name: str) -> str:
    """The name as it is written: TypeScript's indexer calls the reading side of a property ``<get>total``."""
    return re.sub(r"^<(?:get|set)>", "", name)


def read_document(data: bytes, source: bytes, known: Container[tuple[int, str]] = (), aliases: Mapping[str, str] | None = None) -> bytes:
    """The facts of one document, checked against our source, as ``Facts.pack`` gives them.

    ``known`` has (line, name) of the symbols of the file: names that are local to a document matter only when they
    are one of those. ``aliases`` gives the names that the file uses for imported ones.
    """
    out, aliases = Facts(), aliases or {}
    lines = source.decode("utf-8", "replace").split("\n")
    encoding, raw, infos = 0, [], []
    for no, value in fields(data):
        if value.__class__ is not bytes:
            encoding = value if no == 6 else encoding
        elif no == 2:
            if len(raw) >= MAX_OCCURRENCES:
                out.truncated = True
                break
            raw.append(value)
        elif no == 3 and len(infos) < MAX_OCCURRENCES:
            infos.append(value)
    encodings = [encoding] if encoding in (UTF8, UTF16, UTF32) else [UTF16, UTF8, UTF32]
    names: dict[str, tuple[str, str]] = {}
    inner: list[tuple[str, int, str]] = []
    local: set[str] = set()
    for blob in raw:
        got = _occurrence(blob)
        if got is None:
            continue
        line, a, b, symbol, roles = got
        out.occurrences += 1
        if symbol not in names:
            names[symbol] = last_name(symbol)
        name, kind = names[symbol]
        if kind in ("", "namespace", "parameter", "type parameter", "meta"):
            continue
        written = [_slice(lines[line], a, b, e) for e in encodings] if line < len(lines) else [""]
        text = next((w for w in written if w == name), written[0])
        if kind == "local":
            if _WORD.fullmatch(text):
                if roles & DEFINITION:
                    if (line + 1, text) in known:
                        local.add(symbol)
                        out.definitions.append((symbol, line + 1, text))
                else:
                    inner.append((symbol, line + 1, text))
            continue
        name = _said(name)
        making = name in CONSTRUCTORS and kind == "method"
        right = text == name or making and bool(_WORD.fullmatch(text)) or aliases.get(text) == name or text.strip("\"'`") == name
        if text not in ("this", "super", "self", "default", "constructor", "export") and not making:
            out.checked += 1
            out.matched += right
        if right:
            (out.definitions if roles & DEFINITION else out.uses).append((symbol, line + 1, text.strip("\"'`")))
    out.uses += [x for x in inner if x[0] in local]
    for blob in infos:
        symbol, related = "", []
        for no, value in fields(blob):
            if no == 1:
                symbol = _text(value)
            elif no == 4 and value.__class__ is bytes and len(related) < MAX_RELATED:
                row = dict(fields(value))
                if row.get(3) and (target := _text(row.get(1, b""))):
                    related.append(target)
        if symbol and not (symbol.startswith("local ") and symbol not in local):
            out.implementations += [(symbol, t) for t in related if not t.startswith("local ")]
    if not out.trusted:
        out.definitions, out.uses, out.implementations = [], [], []
    return out.pack()


__all__ = ["CONSTRUCTORS", "Facts", "ScipError", "Tool", "last_name", "parts", "path_of", "read_document"]
