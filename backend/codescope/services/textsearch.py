"""Find words in all stored files of a version.

Reading is most of the work, and both reading and decompression run outside Python's interpreter lock,
so a few threads share it. Files are only decoded when they contain the words.
"""

from __future__ import annotations

import threading
import time
import zlib
from collections import OrderedDict
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from typing import Protocol

from ..storage import LocalStorage, Storage, get_storage

THREADS, BATCH = 4, 64
MAX_LINES = 20  # in one file


class Stored(Protocol):
    pack: str
    pack_offset: int
    pack_length: int


class _Reader(threading.local):
    """Slices of packs. On a local disk a pack is opened once per thread instead of once per file."""

    def __init__(self, storage: Storage):
        self.storage, self.open = storage, OrderedDict()

    def read(self, f: Stored) -> bytes:
        if not isinstance(self.storage, LocalStorage):
            return zlib.decompress(self.storage.get(f.pack, f.pack_offset, f.pack_length))
        if f.pack not in self.open:
            if len(self.open) >= 16:
                self.open.popitem(last=False)[1].close()
            self.open[f.pack] = self.storage.open(f.pack)
        self.open.move_to_end(f.pack)
        self.open[f.pack].seek(f.pack_offset)
        return zlib.decompress(self.open[f.pack].read(f.pack_length))

    def close(self) -> None:
        while self.open:
            self.open.popitem()[1].close()


def _part(c: str) -> bool:
    return c.isalnum() or c in "_$"


def _whole(line: str, needle: str, at: int) -> bool:
    """Whether the words stand on their own there. Words that begin or end with a sign have no such side."""
    end = at + len(needle)
    return not (at and _part(needle[0]) and _part(line[at - 1])) and not (end < len(line) and _part(needle[-1]) and _part(line[end]))


def _find(line: str, needle: str) -> tuple[int, bool]:
    """(place of the first whole word, True), or (first place, False), or (-1, False)."""
    first = at = line.find(needle)
    for _ in range(200):
        if at < 0:
            break
        if _whole(line, needle, at):
            return at, True
        at = line.find(needle, at + 1)
    return first, False


def _lines(data: bytes, needle: str, case: bool) -> list[dict]:
    """Lines with a match, in order. When there are too many, those with the whole word stay."""
    whole, partial = [], []
    for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        col, alone = _find(line if case else line.lower(), needle)
        kept = whole if alone else partial
        if col >= 0 and len(kept) < MAX_LINES:
            left = max(0, col - 60)
            kept.append({"line": i, "column": col + 1, "text": line[left: left + 220], "at": col - left, "whole": alone})
        if len(whole) >= MAX_LINES:
            break
    return sorted([*whole, *partial[:MAX_LINES - len(whole)]], key=lambda x: x["line"])


def matches(files: Iterable[Stored], words: str, case: bool, seconds: float) -> Iterator[tuple[Stored, list[dict]] | None]:
    """(file, lines) for every file with a match, in the given order. A None at the end says that time ran out."""
    needle = words if case else words.lower()
    raw = needle.encode()
    exact = case or needle.isascii()  # then lowering bytes finds what lowering text finds
    reader, stop = _Reader(get_storage()), time.monotonic() + seconds

    def look(f: Stored) -> list[dict]:
        if time.monotonic() > stop:
            return []
        data = reader.read(f)
        if exact and raw not in (data if case else data.lower()):
            return []
        return _lines(data, needle, case)

    def part(batch: list[Stored]) -> list[list[dict]]:
        try:
            return [look(f) for f in batch]
        finally:
            reader.close()  # an open file cannot be deleted on Windows

    rest = iter(files)
    with ThreadPoolExecutor(THREADS, "text-search") as pool:
        while batch := list(islice(rest, BATCH * THREADS)):
            parts = [batch[i:i + BATCH] for i in range(0, len(batch), BATCH)]
            for items, found in zip(parts, pool.map(part, parts), strict=True):
                for f, lines in zip(items, found, strict=True):
                    if lines:
                        yield f, lines
            if time.monotonic() > stop:
                yield None
                return


__all__ = ["matches"]
