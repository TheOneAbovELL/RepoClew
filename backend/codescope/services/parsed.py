"""Parse results as they are stored and as the import keeps them in memory: like ``ParsedFile``, but small.

Calls are most of what parsing finds in a large repository, and every step reads them one file
after the other. They are stored apart from the rest and stay packed until somebody asks for them,
so that memory grows with the number of definitions and not with the amount of code.
"""

from __future__ import annotations

import json
import zlib
from sys import intern

from ..intel.model import CallRef, ParsedFile
from ..intel.model import Symbol as ParsedSymbol

_FIELDS = tuple(CallRef.__dataclass_fields__)
_SYMBOL = tuple(ParsedSymbol.__dataclass_fields__)
_EMPTY = CallRef("", 0)
_DEFAULTS = [getattr(_EMPTY, k) for k in _FIELDS]


def _json(value: object) -> bytes:
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode(), 3)


def _pack(calls: list[CallRef]) -> bytes:
    """Calls as rows without names, and without the values at the end that are the default."""
    rows = []
    for c in calls:
        row = [getattr(c, k) for k in _FIELDS]
        while row and row[-1] == _DEFAULTS[len(row) - 1]:
            row.pop()
        rows.append(row)
    return _json(rows) if rows else b""


class StoredFile(ParsedFile):
    """``calls`` is a new list on every access. Changing that list changes nothing here; assign it to keep a change."""

    _packed: bytes = b""
    digest: str = ""  # stands for language, contents and engine, when they are known

    @property
    def calls(self) -> list[CallRef]:
        return [CallRef(*row) for row in json.loads(zlib.decompress(self._packed))] if self._packed else []

    @calls.setter
    def calls(self, value: list[CallRef]) -> None:
        self._packed = _pack(value)

    def to_dict(self) -> dict:
        d = super().to_dict()
        d.pop("_packed", None)
        d.pop("digest", None)
        return d


class StoredData(StoredFile):
    """A data file. Its symbols are keys, which take part in no relationship, so they stay packed as well."""

    _keys: bytes = b""

    @property
    def symbols(self) -> list[ParsedSymbol]:
        return _symbols(json.loads(zlib.decompress(self._keys))) if self._keys else []

    @symbols.setter
    def symbols(self, value: list[ParsedSymbol]) -> None:
        self._keys = _json([{k: getattr(s, k) for k in _SYMBOL} for s in value]) if value else b""

    def to_dict(self) -> dict:
        d = super().to_dict()
        d.pop("_keys", None)
        return d


DATA = {"json", "yaml", "toml", "xml", "ini", "env"}


def _symbols(rows: list[dict]) -> list[ParsedSymbol]:
    for s in rows:
        s["name"], s["kind"] = intern(s["name"]), intern(s["kind"])
    return [ParsedSymbol(**s) for s in rows]


def dump(pf: ParsedFile) -> bytes:
    """The stored form: the length of the first part, everything but the calls, the calls."""
    d = pf.to_dict()
    del d["calls"]
    head = _json(d)
    return len(head).to_bytes(4, "little") + head + _pack(pf.calls)


def load(chunk: bytes) -> StoredFile:
    n = int.from_bytes(chunk[:4], "little") + 4
    d = json.loads(zlib.decompress(chunk[4:n]))
    symbols = d.pop("symbols", ())
    if d["language"] in DATA:
        out = StoredData.from_dict(d)
        out._keys = _json(symbols) if symbols else b""
    else:
        out = StoredFile.from_dict(d)
        out.symbols = _symbols(symbols)
    out._packed = bytes(chunk[n:])
    if out._packed:
        zlib.decompress(out._packed)  # damage has to show here, where it costs one file, and not in the middle of linking
    return out


__all__ = ["StoredData", "StoredFile", "dump", "load"]
