"""Writes small SCIP indexes for tests, field by field as scip.proto numbers them."""

from __future__ import annotations


def varint(n: int) -> bytes:
    out = b""
    while n > 0x7F:
        out, n = out + bytes([n & 0x7F | 0x80]), n >> 7
    return out + bytes([n])


def part(no: int, data: bytes | str) -> bytes:
    data = data.encode() if isinstance(data, str) else data
    return varint(no << 3 | 2) + varint(len(data)) + data


def number(no: int, n: int) -> bytes:
    return varint(no << 3) + varint(n)


def occurrence(line: int, start: int, end: int, symbol: str, roles: int = 0, typed: bool = False) -> bytes:
    """Lines and columns count from 0. ``typed`` uses the newer form of a range."""
    where = part(8, number(1, line) + number(2, start) + number(3, end)) if typed else part(1, varint(line) + varint(start) + varint(end))
    return part(2, where + part(2, symbol) + (number(3, roles) if roles else b""))


def named(source: str, places: list[tuple[int, str, str, int]], typed: bool = False, encoding: str = "utf-32") -> bytes:
    """Occurrences from (line from 1, text, symbol, roles): the first place of the text on that line."""
    out, width = b"", {"utf-8": 1, "utf-16-le": 2, "utf-32": 1}[encoding]
    for line, text, symbol, roles in places:
        row = source.split("\n")[line - 1]
        at, size = row.index(text), len(text)
        if encoding != "utf-32":
            at, size = len(row[:at].encode(encoding)) // width, len(text.encode(encoding)) // width
        out += occurrence(line - 1, at, at + size, symbol, roles, typed)
    return out


def document(path: str, occurrences: bytes, related: list[tuple[str, str]] = (), encoding: int = 0) -> bytes:
    infos = b"".join(part(3, part(1, a) + part(4, part(1, b) + number(3, 1))) for a, b in related)
    return part(2, part(4, "Test") + part(1, path) + occurrences + infos + (number(6, encoding) if encoding else b""))


def index(*documents: bytes, tool: str = "scip-test", version: str = "1.2.3") -> bytes:
    return part(1, part(2, part(1, tool) + part(2, version)) + part(3, "file:///x")) + b"".join(documents)
