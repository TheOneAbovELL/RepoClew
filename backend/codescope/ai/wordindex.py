"""The word index of a version: which symbols contain which words, packed into arrays.

It is made once, at the end of an import, and stored next to the source. Reading it back takes a moment, making it
takes seconds in a large repository. A version from before this existed gets its index when the first question comes.
"""

from __future__ import annotations

import io
import logging
import math
import re
import zipfile
from array import array
from collections.abc import Iterator
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import session_scope
from ..intel.overview import is_secondary
from ..models import File, RepositoryVersion, Symbol
from ..services.graph import CONTAINER_KINDS
from ..storage import Missing, StorageError, get_storage
from .vocabulary import forms, root, stem
from .words import tokenize

log = logging.getLogger("codescope.words")
FORMAT = 4  # raise it when words are cut or weighted differently: stored indexes are then made again
DATA_LANGUAGES = ("json", "yaml", "toml", "xml", "properties", "ini", "csv", "css", "scss", "markdown", "rst", "text", "svg")  # structure without behaviour
MAX_INDEXED = 200_000  # symbols of one version, those of the most important files first
FOR_TESTS = re.compile(r"(?i)(^|/)(testing|test_?(?:helpers?|utils?|support))(\.\w+$|/)")  # offered to those who test, not part of what runs
_NONE = np.zeros(0, np.int64), np.zeros(0, np.float32)


class Postings:
    """word -> (positions of the symbols, scores)."""

    def __init__(self, vocabulary: list[str], starts: np.ndarray, at: np.ndarray, score: np.ndarray, sids: np.ndarray):
        self.words = vocabulary
        self.number = {t: i for i, t in enumerate(vocabulary)}
        self.starts, self.at, self.score, self.sids = starts, at, score, sids

    def __contains__(self, t: str) -> bool:
        return t in self.number

    def __iter__(self) -> Iterator[str]:
        return iter(self.words)

    def __len__(self) -> int:
        return len(self.words)

    def rows(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        i = self.number.get(t)
        return _NONE if i is None else (self.at[self.starts[i]:self.starts[i + 1]], self.score[self.starts[i]:self.starts[i + 1]])

    def count(self, t: str) -> int:
        i = self.number.get(t)
        return 0 if i is None else int(self.starts[i + 1] - self.starts[i])

    def __getitem__(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        at, score = self.rows(t)
        return self.sids[at], score


class Names:
    """The words that the name of each symbol consists of."""

    def __init__(self, vocabulary: list[str], starts: np.ndarray, numbers: np.ndarray, place: Places):
        self.words, self.starts, self.numbers, self.place = vocabulary, starts, numbers, place

    def __len__(self) -> int:
        return max(0, len(self.starts) - 1)

    def row(self, i: int) -> frozenset[str]:
        return frozenset(self.words[n] for n in self.numbers[self.starts[i]:self.starts[i + 1]])

    def get(self, sid: int, default: frozenset[str] = frozenset()) -> frozenset[str]:
        i = self.place.of(sid)
        return default if i < 0 else self.row(i)

    def made_of(self, want: set[str], number: dict[str, int]) -> list[int]:
        """Positions of the symbols whose name consists of exactly these words."""
        ids = [number[t] for t in want if t in number]
        if len(ids) != len(want) or not ids:
            return []
        hit = np.isin(self.numbers, ids)
        found = np.flatnonzero(np.diff(self.starts) == len(ids))
        whole = np.concatenate(([0], np.cumsum(hit)))
        return [int(i) for i in found if whole[self.starts[i + 1]] - whole[self.starts[i]] == len(ids)]


class Places:
    """Symbol id -> position."""

    def __init__(self, sids: np.ndarray):
        self.order = np.argsort(sids)
        self.sorted = sids[self.order]

    def of(self, sid: int) -> int:
        i = int(np.searchsorted(self.sorted, sid))
        return int(self.order[i]) if i < self.sorted.size and self.sorted[i] == sid else -1


class Prior:
    """Tests and examples rank below the program itself."""

    def __init__(self, place: Places, values: np.ndarray):
        self.place, self.values = place, values

    def get(self, sid: int, default: float = 0.0) -> float:
        i = self.place.of(sid)
        return default if i < 0 else float(self.values[i])


@dataclass
class Index:
    postings: Postings | dict
    prior: Prior | dict
    names: Names | dict
    size: int = 0  # bytes, estimated
    sids: np.ndarray = field(default_factory=lambda: _NONE[0])
    weights: np.ndarray = field(default_factory=lambda: _NONE[1])
    roots: dict[str, tuple[str, ...]] = field(default_factory=dict)  # words that share a root, where there are several
    ends: tuple[list[str], list[str]] | None = None  # the words in order, and written backwards in order; made when first needed

    def weight(self, t: str) -> float:
        """How much a word tells: rare words more than common ones, between 0 and about 1."""
        n = len(self.names)
        return math.log(1 + (n + 1) / (self.postings.count(t) + 1)) / math.log(2 + n) if n else 0.0

    def _longer(self, t: str) -> list[str]:
        """Words that only add one or two letters in front of or after it: jsonp for json, pyfile for file, wetag for etag."""
        if len(t) < 3:
            return []
        if self.ends is None:
            plain = [w for w in self.postings if 5 <= len(w) <= 14]
            self.ends = sorted(plain), sorted(w[::-1] for w in plain)
        out = []
        for words_, key, back in ((self.ends[0], t, False), (self.ends[1], t[::-1], True)):
            from bisect import bisect_left

            for w in words_[bisect_left(words_, key):][:400]:
                if not w.startswith(key):
                    break
                if 0 < len(w) - len(key) <= 2:
                    out.append(w[::-1] if back else w)
        return [w for w in dict.fromkeys(out) if stem(w) != t][:6]

    def variants(self, t: str) -> dict[str, float]:
        """The word itself, and other forms of it that this repository uses."""
        near = {x: w for x, w in forms(t).items() if x in self.postings}
        near |= {x: 0.8 for x in (*self.roots.get(root(t), ()), root(t)) if x != t and x in self.postings}
        near |= {x: 0.6 for x in self._longer(t) if x not in near}
        return {t: 1.0} | near


# ---- making it ------------------------------------------------------------------------------
@dataclass
class Before:
    """The index of the version that an update starts from. A symbol with an id below ``end`` was copied from it, ``shift`` ids further on."""

    version_id: str
    shift: int
    end: int


@dataclass
class _Rows:
    """Which word occurs how often in which symbol. ``word`` counts through ``words``; ``at`` and ``name_at`` through the symbols."""

    words: list[str]
    word: np.ndarray
    at: np.ndarray
    times: np.ndarray
    name_word: np.ndarray
    name_at: np.ndarray


_FROM = select(Symbol.id, File.id, Symbol.parent_id, Symbol.kind, Symbol.name, func.substr(Symbol.doc, 1, 600), func.substr(Symbol.signature, 1, 200), File.path, File.language).join(File, File.id == Symbol.file_id)


def _counted(db: Session, version_id: str, wanted: dict[int, int], copied: int) -> tuple[_Rows, dict[int, bool]]:
    """Read and cut the text of the symbols in ``wanted`` (id -> place). Also says which of them are tests inside a source file."""
    number: dict[str, int] = {}
    word, at, times, name_word, name_at = array("I"), array("I"), array("H"), array("I"), array("I")
    paths: dict[str, list[str]] = {}
    owners: dict[int, tuple[str, ...]] = {}  # types only: what a method belongs to is part of what it is about
    tests: dict[int, bool] = {}
    q = _FROM.where(Symbol.version_id == version_id, Symbol.kind.not_in(CONTAINER_KINDS))
    if copied and min(wanted) >= copied:
        q = q.where(Symbol.id >= copied)
    elif copied and len(wanted) <= 500:  # one that had no room before, because others became less important
        q = q.where(Symbol.file_id.in_(select(Symbol.file_id).where(Symbol.id.in_(wanted))))
    for sid, _, parent, kind, name, doc, sig, path, lang in db.execute(q.order_by(Symbol.id).execution_options(yield_per=2000)):
        own = tuple(dict.fromkeys(tokenize(name))) if sid in wanted or kind not in ("function", "method", "constructor") else ()
        if kind not in ("function", "method", "constructor"):
            owners[sid] = own
        if (here := wanted.get(sid)) is None:
            continue
        if path not in paths:
            paths[path] = list(dict.fromkeys(tokenize(path)))
        c: dict[str, int] = dict.fromkeys(own, 4)
        for t in {*paths[path], *owners.get(parent, ())}:
            c[t] = c.get(t, 0) + 2
        lead, _, rest = doc.partition(".")
        for t in tokenize(lead):  # the first sentence says what it is for
            c[t] = c.get(t, 0) + 2
        for t in tokenize(f"{rest} {sig}"):
            c[t] = c.get(t, 0) + 1
        for t, n in c.items():
            if len(t) <= 40:
                word.append(number.setdefault(t, len(number)))
                at.append(here)
                times.append(min(n, 65_535))
        for t in own:
            if t in number:
                name_word.append(number[t])
                name_at.append(here)
        tests[here] = lang == "rust" and name.startswith("test_") or owners.get(parent) == ("test",)  # Rust keeps tests in a module at the end of the file that they check
    take = lambda x, kind: np.frombuffer(x, kind) if x else np.zeros(0, kind)  # noqa: E731
    return _Rows(list(number), take(word, np.uint32), take(at, np.uint32), take(times, np.uint16), take(name_word, np.uint32), take(name_at, np.uint32)), tests


def _carried(x: dict[str, np.ndarray], place: np.ndarray) -> _Rows:
    """The rows of an earlier index whose symbols are still there. ``place``: old place -> new place, or -1."""
    word = np.repeat(np.arange(len(x["starts"]) - 1, dtype=np.uint32), np.diff(x["starts"]))
    at, name_at = place[x["at"]], np.repeat(place, np.diff(x["name_starts"]))
    stay, name_stay = at >= 0, name_at >= 0
    return _Rows(_words(x["words"]), word[stay], at[stay].astype(np.uint32), x["times"][stay], x["name_words"][name_stay], name_at[name_stay].astype(np.uint32))


def _words(x: np.ndarray) -> list[str]:
    return x.tobytes().decode().split("\n") if x.size else []


def build(version_id: str, before: Before | None = None) -> dict[str, np.ndarray]:
    """The arrays of an index over names, documentation, signatures and paths of all functions and types.

    With ``before`` only new symbols are read; the result is the same to the last bit.
    """
    old = _stored(before.version_id) if before is not None else None
    with session_scope() as db:
        q = select(Symbol.id, File.path, File.is_test, File.importance, File.language).join(File, File.id == Symbol.file_id).where(Symbol.version_id == version_id, Symbol.kind.not_in(CONTAINER_KINDS))
        q = q.order_by(File.language.in_(DATA_LANGUAGES), File.is_test, File.importance.desc(), Symbol.id).limit(MAX_INDEXED)
        value: dict[str, float] = {}
        ids, prior = array("q"), array("f")
        for sid, path, test, importance, lang in db.execute(q.execution_options(yield_per=5000)):
            if path not in value:
                value[path] = (0.3 if test or lang in DATA_LANGUAGES else 0.45 if is_secondary(path) else 0.6 if FOR_TESTS.search(path) else 1.0) * (0.85 + 0.3 * min(1.0, importance))
            ids.append(sid)
            prior.append(value[path])
        sids, worth = np.array(ids, np.int64), np.array(prior, np.float32)
        n, inside = len(sids), np.zeros(len(sids), bool)
        carried = None
        wanted = np.ones(n, bool)
        if old is not None and before is not None and n and old["sids"].size:
            order = np.argsort(old["sids"])
            was = sids - before.shift
            spot = np.minimum(np.searchsorted(old["sids"][order], was), len(order) - 1)
            same = (sids < before.end) & (old["sids"][order][spot] == was)
            place = np.full(len(order), -1, np.int64)
            place[order[spot[same]]] = np.flatnonzero(same)
            carried, wanted = _carried(old, place), ~same
            inside[same] = old["inside"][order[spot[same]]]
        fresh, tests = _counted(db, version_id, {int(sids[i]): int(i) for i in np.flatnonzero(wanted)}, before.end if carried is not None and before is not None else 0) if wanted.any() else (None, {})
    for i, test in tests.items():
        inside[i] = test
    parts = [r for r in (carried, fresh) if r is not None]
    # Words are numbered in alphabetical order, so that it does not matter who came first.
    used = {r.words[i] for r in parts for i in np.unique(r.word)}
    vocabulary = sorted(used)
    number = {t: i for i, t in enumerate(vocabulary)}
    renumber = [np.array([number.get(t, 0) for t in r.words], np.uint32) for r in parts]
    together = lambda name, kind: np.concatenate([getattr(r, name) for r in parts]) if parts else np.zeros(0, kind)  # noqa: E731
    w = np.concatenate([m[r.word] for m, r in zip(renumber, parts, strict=True)]) if parts else np.zeros(0, np.uint32)
    a, times = together("at", np.uint32), together("times", np.uint16)
    order = np.argsort(w.astype(np.uint64) * max(1, n) + a)
    nw = np.concatenate([m[r.name_word] for m, r in zip(renumber, parts, strict=True)]) if parts else np.zeros(0, np.uint32)
    na = together("name_at", np.uint32)
    names = np.argsort(na.astype(np.uint64) * max(1, len(vocabulary)) + nw)
    known = dict(zip(_words(old["words"]), _words(old["roots"]), strict=True)) if carried is not None and old is not None else {}
    text = lambda x: np.frombuffer("\n".join(x).encode(), np.uint8)  # noqa: E731
    sums = lambda x, size: np.concatenate(([0], np.cumsum(np.bincount(x, minlength=size)))).astype(np.uint32)  # noqa: E731
    return {"format": np.array([FORMAT]), "words": text(vocabulary), "roots": text([known.get(t) or root(t) for t in vocabulary]), "starts": sums(w, len(vocabulary)), "at": a[order], "times": times[order],
            "sids": sids, "prior": np.where(inside, np.minimum(worth, np.float32(0.3)), worth), "inside": inside, "name_starts": sums(na, n), "name_words": nw[names]}


def _scores(x: dict[str, np.ndarray]) -> np.ndarray:
    """BM25: how much a word says about a symbol. Worked out when an index is opened, because it depends on all symbols."""
    n = x["sids"].size
    if not n or not x["at"].size:
        return np.zeros(0, np.float32)
    tf, counts = x["times"].astype(np.float32), np.diff(x["starts"].astype(np.int64))
    size = np.bincount(x["at"], weights=x["times"], minlength=n).astype(np.float32)
    norm = 1.2 * (0.25 + 0.75 * size / size.mean())
    idf = (np.log(1 + (n - counts + 0.5) / (counts + 0.5)) * 2.2).astype(np.float32)
    return (np.repeat(idf, counts) * tf / (tf + norm[x["at"]])).astype(np.float32)


def opened(x: dict[str, np.ndarray]) -> Index:
    vocabulary = _words(x["words"])
    roots: dict[str, list[str]] = {}
    for t, r in zip(vocabulary, _words(x["roots"]), strict=True):
        roots.setdefault(r, []).append(t)
    place, score = Places(x["sids"]), _scores(x)
    size = score.nbytes + sum(v.nbytes for v in x.values()) + 260 * len(vocabulary) + 32 * x["sids"].size  # words are held as text, by number and by root
    return Index(Postings(vocabulary, x["starts"], x["at"], score, x["sids"]), Prior(place, x["prior"]), Names(vocabulary, x["name_starts"], x["name_words"], place), size, x["sids"], x["prior"],
                 {r: tuple(ts) for r, ts in roots.items() if len(ts) > 1 or ts[0] != r})


# ---- keeping it --------------------------------------------------------------------------------
def _key(repo_id: str, version_id: str) -> str:
    return f"{repo_id}/{version_id}/words.npz"


def store(repo_id: str, version_id: str, before: Before | None = None) -> dict[str, np.ndarray]:
    """Make the index of a version and keep it. Search works without the stored copy, so a failure to write is only logged."""
    arrays = build(version_id, before)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:  # what np.load reads, packed in a fraction of the time
        for name, x in arrays.items():
            with z.open(f"{name}.npy", "w", force_zip64=True) as f:
                np.lib.format.write_array(f, np.ascontiguousarray(x), allow_pickle=False)
    try:
        get_storage().put(_key(repo_id, version_id), buf.getvalue())
    except StorageError:
        log.warning("The word index of version %s could not be stored; it will be made again when it is needed", version_id)
    return arrays


def _stored(version_id: str) -> dict[str, np.ndarray] | None:
    with session_scope() as db:
        repo_id = db.scalar(select(RepositoryVersion.repository_id).where(RepositoryVersion.id == version_id))
    if repo_id is None:
        return None
    try:
        with np.load(io.BytesIO(get_storage().get(_key(repo_id, version_id))), allow_pickle=False) as z:
            return {k: z[k] for k in z.files} if int(z["format"][0]) == FORMAT else None
    except Missing:
        pass
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        log.warning("The stored word index of version %s cannot be read (%s); it is made again", version_id, type(exc).__name__)
    return None


def of_version(version_id: str) -> Index:
    """The stored index, or a new one when there is none, or when it was made in another way."""
    if (x := _stored(version_id)) is not None:
        return opened(x)
    with session_scope() as db:
        repo_id = db.scalar(select(RepositoryVersion.repository_id).where(RepositoryVersion.id == version_id))
    return opened(store(repo_id, version_id) if repo_id is not None else build(version_id))


__all__ = ["DATA_LANGUAGES", "FORMAT", "FOR_TESTS", "Before", "Index", "build", "of_version", "opened", "store"]
