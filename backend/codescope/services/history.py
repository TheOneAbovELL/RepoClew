"""Who changed what, how often, and which files change together: read from the text of ``git log``.

The text comes from the computer of a person and is hostile input. ``receive`` keeps only lines of the two shapes that
the command writes, and replaces e-mail addresses with a keyed hash before anything is stored. ``read`` turns the rest
into arrays: one entry for each file of each commit, under the path that the file has today. They belong to no version,
so a newer version can take them over; which files still exist is decided when somebody asks.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import io
import json
import logging
import math
import re
import tempfile
import threading
import time
import zipfile
import zlib
from array import array
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from heapq import nlargest
from typing import TYPE_CHECKING, BinaryIO

from sqlalchemy import select

from ..models import File, Relationship
from ..security import _derive
from ..storage import Missing, StorageError, get_storage
from .analysis_jobs import Bounded


class _Numpy:
    """Loaded on first use: it takes a noticeable part of the start and of the memory, and most requests never need it."""

    def __getattr__(self, name: str) -> object:
        import numpy

        return getattr(numpy, name)


np = _Numpy()

if TYPE_CHECKING:
    from .graph import RepoGraph

log = logging.getLogger("codescope.history")
GIT_LOG = ("-c", "core.fsmonitor=false", "log", "--no-ext-diff", "--no-textconv", "--no-merges", "-M", "--numstat", "--date=unix", "--format=%x01%H%x1f%at%x1f%aN%x1f%aE", "-n", "20000")
MAX_BYTES, MAX_LINE = 60 << 20, 8000
MAX_COMMITS, MAX_PER_COMMIT = 20_000, 500  # files counted for one commit, so that a mass change does not distort
MAX_TOUCHES, MAX_PATHS = 1_500_000, 300_000  # files of commits, and different paths, in one history
DAY = 86_400
RECENT_DAYS, HALF_LIFE_DAYS = 180, 90
MAX_NAME, PEOPLE_SHOWN, MAX_DEPTH = 80, 5, 30
SINGLE = 0.8
WIDE, TIMES, PART = 200, 4, 0.5  # for files that change together: commits with more files say nothing about a pair
MAX_PAIRS, PAIRS_SHOWN = 3_000_000, 200
LAYOUT = 1  # raise it when answers are worked out differently

_HEAD = re.compile(r"\x01([0-9a-f]{7,64})\x1f(-?\d{1,15})\x1f(.*)\x1f([^\x1f]*)")
_STAT = re.compile(r"(\d{1,9}|-)\t(\d{1,9}|-)\t(.+)")
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
_ESCAPE = re.compile(rb'\\([abfnrtv"\\]|[0-7]{3})')
_PLAIN = {b"a": b"\a", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r", b"t": b"\t", b"v": b"\v", b'"': b'"', b"\\": b"\\"}
SHARES = "Shares count the changed lines in the recorded history, not who wrote the lines that exist today."


class NotAHistory(ValueError):
    """The text is not what the command writes. The message is shown to the user."""


# ---- receiving ------------------------------------------------------------------
def _lines(fh: BinaryIO) -> Iterator[str]:
    """Lines without their end. PowerShell writes UTF-16 and a byte order mark. A line that is too long is left out as a whole."""
    head = fh.read(3)
    fh.seek(0)
    text = io.TextIOWrapper(fh, "utf-16" if head[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace", newline="\n")
    try:
        inside = False  # of a line that is too long
        while line := text.readline(MAX_LINE):
            ended = line.endswith("\n")
            if not inside and (ended or len(line) < MAX_LINE):
                yield line.rstrip("\r\n")
            inside = not ended
    finally:
        text.detach()  # the caller closes the file


def _person(email: str) -> str:
    return hmac.new(_derive("history"), email.strip().lower().encode(), hashlib.sha256).hexdigest()[:32]


def _name(raw: str) -> str:
    """A name that is safe to show. Some people have their address as their name, and addresses are not kept."""
    text = "".join(c if c.isprintable() else " " for c in raw[:200])
    words = (w if w.startswith("@") else w.partition("@")[0].lstrip("<(") if "@" in w else w for w in text.split())
    return " ".join(w for w in words if w)[:MAX_NAME] or "Unknown name"


def receive(fh: BinaryIO) -> BinaryIO:
    """A temporary file with the lines of the command, without e-mail addresses. Raises ``NotAHistory`` when there are none."""
    out = tempfile.TemporaryFile()
    commits = 0
    hashes: dict[str, str] = {}
    try:
        for line in _lines(fh):
            if m := _HEAD.fullmatch(line):
                commits += 1
                who = hashes.get(m[4]) or hashes.setdefault(m[4], _person(m[4] or f"name:{m[3]}"))
                line = f"\x01{m[1]}\x1f{m[2]}\x1f{_name(m[3])}\x1f{who}"
            elif not commits or not _STAT.fullmatch(line):
                continue
            out.write(line.encode("utf-8", "replace") + b"\n")
        if not commits:
            raise NotAHistory("This is not the text of the Git command. Copy the command as it is shown and upload what it writes.")
        out.seek(0)
        return out
    except BaseException:
        out.close()
        raise


# ---- reading --------------------------------------------------------------------
def _unquote(raw: str) -> str:
    """Git puts odd names in quotes and writes their bytes as octal numbers."""
    if not _QUOTED.fullmatch(raw):
        return raw
    return _ESCAPE.sub(lambda m: _PLAIN.get(m[1]) or bytes([int(m[1], 8) & 255]), raw[1:-1].encode()).decode("utf-8", "replace")


def names(raw: str) -> tuple[str, str]:
    """(path before, path after) of one line. They differ for a rename: ``old => new`` or ``a/{b => c}/d.py``."""
    if " => " not in raw:
        return (path := _unquote(raw)), path
    if raw.startswith('"'):
        first = _QUOTED.match(raw)
        if first is None or not raw.startswith(" => ", first.end()):
            return (path := _unquote(raw)), path  # the arrow is part of the name
        return _unquote(first[0]), _unquote(raw[first.end() + 4:])
    if raw.endswith('"') and (at := raw.find(' => "')) > 0:
        return raw[:at], _unquote(raw[at + 4:])
    arrow = raw.find(" => ")
    start = 0 if raw.startswith("{") else raw.find("/{") + 1
    if raw.startswith("{") or 0 < start < arrow:
        end = raw.find("}/", arrow)
        if end < 0 and raw.endswith("}"):
            end = len(raw) - 1
        if end > arrow:
            old, new = (raw[:start] + part + raw[end + 1:] for part in (raw[start + 1:arrow], raw[arrow + 4:end]))
            return old.replace("//", "/").lstrip("/"), new.replace("//", "/").lstrip("/")  # one side can be empty: a/{ => b}/c.py
    return raw[:arrow], raw[arrow + 4:]


class _Trail:
    """Which path of today a path of the past belongs to, while commits are read from new to old."""

    def __init__(self) -> None:
        self.now: dict[str, str | None] = {}

    def of(self, path: str) -> str | None:
        """None for an earlier file that only had the same path."""
        return self.now.get(path, path)

    def renamed(self, pairs: list[tuple[str, str]]) -> None:
        """All renames of one commit at once, because two files can swap their names."""
        ends = [(old, self.of(new)) for old, new in pairs]
        self.now.update({new: None for _, new in pairs})
        self.now.update(ends)


@dataclass
class History:
    at: np.ndarray  # one for each commit: seconds since 1970
    person: np.ndarray
    size: np.ndarray  # how many files the commit really touched
    commit: np.ndarray  # one for each file of a commit
    path: np.ndarray
    changed: np.ndarray  # lines added and removed
    moved: np.ndarray  # path -> the path it was given by a rename that is older than some of its changes, or -1
    paths: list[str] = field(default_factory=list)
    people: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)

    def pack(self) -> bytes:
        about = json.dumps({"paths": self.paths, "people": self.people, "limits": self.limits}, ensure_ascii=False).encode()
        out = io.BytesIO()
        np.savez_compressed(out, at=self.at, person=self.person, size=self.size, commit=self.commit, path=self.path, changed=self.changed, moved=self.moved, about=np.frombuffer(about, np.uint8))
        return out.getvalue()

    @classmethod
    def unpack(cls, data: bytes) -> History:
        with np.load(io.BytesIO(data), allow_pickle=False) as z:
            return cls(*(z[k] for k in ("at", "person", "size", "commit", "path", "changed", "moved")), **json.loads(z["about"].tobytes()))


def _commits(fh: BinaryIO) -> Iterator[tuple[re.Match[str], list[tuple[str, str, str]]]]:
    """(the first line of a commit, [(added, removed, path)]), newest first."""
    head, files = None, []
    for line in _lines(fh):
        if m := _HEAD.fullmatch(line):
            if head is not None:
                yield head, files
            head, files = m, []
        elif head is not None and (m := _STAT.fullmatch(line)):
            files.append(m.groups())
    if head is not None:
        yield head, files


def read(fh: BinaryIO, now: float | None = None) -> History:
    """What ``receive`` has kept, as arrays."""
    at, person, size = array("q"), array("i"), array("i")
    commit, path, changed = array("i"), array("i"), array("q")
    path_ids: dict[str, int] = {}
    who: dict[str, int] = {}
    called: list[Counter] = []
    trail, wide, full = _Trail(), 0, False
    for head, files in _commits(fh):
        if len(at) >= MAX_COMMITS or len(commit) >= MAX_TOUCHES or len(path_ids) >= MAX_PATHS:
            full = True
            break
        number = len(at)
        at.append(max(0, int(head[2])))
        size.append(len(files))
        me = who.setdefault(head[4], len(who))
        if me == len(called):
            called.append(Counter())
        called[me][head[3]] += 1
        person.append(me)
        renamed = []
        wide += len(files) > MAX_PER_COMMIT
        for i, (added, removed, raw) in enumerate(files):
            old, new = names(raw)
            if old != new:
                renamed.append((old, new))
            if i < MAX_PER_COMMIT and (today := trail.of(new)) is not None:
                commit.append(number)
                path.append(path_ids.setdefault(today, len(path_ids)))
                changed.append(sum(int(x) for x in (added, removed) if x != "-"))  # "-" is a binary file
        if renamed:
            trail.renamed(renamed)
    if not at:
        raise NotAHistory("The history has no commits.")
    moved = [path_ids.get(trail.now.get(p) or "", -1) for p in path_ids]
    shown = [c.most_common(1)[0][0] for c in called]
    times, future = _believable(np.array(at, np.int64), now)
    return History(times, np.array(person, np.int32), np.array(size, np.int32), np.array(commit, np.int32), np.array(path, np.int32), np.array(changed, np.int64), np.array(moved, np.int32),
                   list(path_ids), shown, _said(len(at), full, wide, future, shown))


def _believable(at: np.ndarray, now: float | None) -> tuple[np.ndarray, int]:
    """A clock that was wrong must not make every other commit look old: such a commit counts as the newest of the others."""
    ahead = at > int(now or time.time()) + DAY
    if not ahead.any():
        return at, 0
    return np.where(ahead, 0 if ahead.all() else at[~ahead].max(), at), int(ahead.sum())


def _said(commits: int, full: bool, wide: int, future: int, people: list[str]) -> list[str]:
    out = [SHARES, "Merge commits are not counted."]
    if full or commits >= MAX_COMMITS:
        out.append(f"Only the newest {commits:,} commits are recorded.")
    if wide:
        out.append(f"{wide:,} {'commit' if wide == 1 else 'commits'} touched more than {MAX_PER_COMMIT} files. Only the first {MAX_PER_COMMIT} of each are counted.")
    if future:
        out.append(f"{future:,} {'commit has a date' if future == 1 else 'commits have dates'} in the future and {'is' if future == 1 else 'are'} counted as the newest.")
    twice = [n for n, k in Counter(people).items() if k > 1 and n != "Unknown name"]
    if twice:
        out.append(f"{twice[0]}{f' and {len(twice) - 1} more names' if len(twice) > 1 else ''} used more than one e-mail address. Each address counts as one person.")
    if len(people) == 1:
        out.append("Only one person is in this history, so every file has a single author.")
    return out


# ---- keeping --------------------------------------------------------------------
def key(repo_id: str, version_id: str) -> str:
    return f"{repo_id}/{version_id}/history.npz"


def keys(repo_id: str, version_id: str) -> list[str]:
    """Everything that is stored for a version."""
    return [key(repo_id, version_id), _made_key(repo_id, version_id, "parts"), _made_key(repo_id, version_id, "whole")]


def _made_key(repo_id: str, version_id: str, what: str) -> str:
    return f"{repo_id}/{version_id}/history-{what}-{LAYOUT}.json.gz"


def keep(repo_id: str, version_id: str, upload: str = "", before: str | None = None) -> bool:
    """Give a new version the uploaded history, or that of the version before. A problem here never stops an import."""
    storage = get_storage()
    if upload:
        try:
            with storage.open(upload) as fh:
                data = read(fh).pack()
            storage.put(key(repo_id, version_id), data)
            return True
        except (NotAHistory, Missing) as exc:
            log.warning("An uploaded history was not used for version %s: %s", version_id, exc)
    if before:
        try:
            storage.put(key(repo_id, version_id), storage.get(key(repo_id, before)))
            return True
        except Missing:
            pass
    return False


def stored(repo_id: str, version_id: str) -> History | None:
    try:
        return History.unpack(get_storage().get(key(repo_id, version_id)))
    except Missing:
        return None
    except (StorageError, zipfile.BadZipFile, zlib.error, ValueError, KeyError, TypeError, EOFError, OSError):
        log.warning("The history of version %s cannot be read", version_id, exc_info=True)
        return None


# ---- answering ------------------------------------------------------------------
@lru_cache(maxsize=50_000)
def day(seconds: int) -> str:
    return datetime.fromtimestamp(int(seconds), UTC).date().isoformat()


@dataclass
class View:
    """A history as one version sees it."""

    head: dict
    files: list[dict]  # by path
    folders: list[dict]
    pairs: list[dict]
    whole: bytes = b""  # the complete answer, compressed


def _firsts(groups: np.ndarray) -> np.ndarray:
    """Where each group begins in a sorted array."""
    return np.flatnonzero(np.r_[True, groups[1:] != groups[:-1]]) if len(groups) else np.zeros(0, np.int64)


def _people(group: np.ndarray, person: np.ndarray, changed: np.ndarray, at: np.ndarray, called: list[str]) -> dict[int, tuple[list[dict], bool]]:
    """For each group: the people with the largest shares, and whether one person made nearly all changes."""
    if not len(group):
        return {}
    pair = group.astype(np.int64) * len(called) + person
    order = np.argsort(pair, kind="stable")
    pair, lines, when = pair[order], changed[order], at[order]
    first = _firsts(pair)
    commits = np.diff(np.r_[first, len(pair)])
    lines, when = np.add.reduceat(lines, first), np.maximum.reduceat(when, first)
    mine, who = pair[first] // len(called), pair[first] % len(called)
    start = _firsts(mine)
    count = np.diff(np.r_[start, len(mine)])
    all_lines, all_commits = np.repeat(np.add.reduceat(lines, start), count), np.repeat(np.add.reduceat(commits, start), count)
    share = np.where(all_lines > 0, lines / np.maximum(all_lines, 1), commits / all_commits)  # pictures have no lines
    order = np.lexsort((who, -commits, -share, mine))
    rank = np.arange(len(order)) - np.repeat(start, count)
    order = order[rank < PEOPLE_SHOWN]
    out: dict[int, tuple[list[dict], bool]] = {}
    for g, w, s, n, t in zip(mine[order].tolist(), who[order].tolist(), share[order].tolist(), commits[order].tolist(), when[order].tolist(), strict=True):
        have = out.get(g)
        if have is None:
            have = out[g] = ([], s > SINGLE)
        have[0].append({"name": called[w], "share": round(s, 4), "commits": n, "last": day(t)})
    return out


def _heat(activity: float, lines: int) -> float:
    """0 to 1. ``activity`` counts commits, each worth half as much for every 90 days of age. A long file is harder to change than a short one."""
    return round((1 - math.exp(-activity / 6)) * (0.4 + 0.6 * min(1.0, math.log1p(lines) / math.log1p(1000))), 3)


def _why(recent: int, commits: int, last: str, newest: str, lines: int) -> str:
    size = f"The file has {lines:,} {'line' if lines == 1 else 'lines'}."
    if not recent:
        return f"No change in the {RECENT_DAYS} days before {newest}. The last one was on {last}. {size}"
    return f"{recent:,} of its {commits:,} {'commit' if commits == 1 else 'commits'} {'is' if recent == 1 else 'are'} from the {RECENT_DAYS} days before {newest}, the last from {last}. {size}"


def _touches(h: History, files: dict[str, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(file, commit, changed lines) for files that exist in the version, sorted by file."""
    place = np.array([files.get(p, -1) for p in h.paths], np.int64)
    later = np.where(h.moved >= 0, place[h.moved], -1)  # changes made on another branch after the rename
    place = np.where(place >= 0, place, later)
    file = place[h.path]
    there = file >= 0
    both = file[there] * len(h.at) + h.commit[there]
    order = np.argsort(both, kind="stable")
    both, changed = both[order], h.changed[there][order]
    first = _firsts(both)
    return both[first] // len(h.at), both[first] % len(h.at), np.add.reduceat(changed, first) if len(first) else changed


def _file_rows(h: History, table: list[tuple[int, str, int]], file: np.ndarray, commit: np.ndarray, changed: np.ndarray) -> list[dict]:
    newest, at = int(h.at.max()), h.at[commit]
    first = _firsts(file)
    if not len(first):
        return []
    recent = np.add.reduceat((at >= newest - RECENT_DAYS * DAY).astype(np.int64), first)
    activity = np.add.reduceat(0.5 ** ((newest - at) / DAY / HALF_LIFE_DAYS), first)
    people, until = _people(file, h.person[commit], changed, at, h.people), day(newest)
    out = []
    for f, n, r, lines, last, a in zip(file[first].tolist(), np.diff(np.r_[first, len(file)]).tolist(), recent.tolist(), np.add.reduceat(changed, first).tolist(), np.maximum.reduceat(at, first).tolist(), activity.tolist(), strict=True):
        _, path, length = table[f]
        who, single = people[f]
        out.append({"path": path, "commits": n, "recent": r, "changed": lines, "last": day(last), "people": who, "heat": _heat(a, length), "single": single, "why": _why(r, n, day(last), until, length)})
    return out


def _folder_rows(h: History, table: list[tuple[int, str, int]], rows: list[dict], file: np.ndarray, commit: np.ndarray, changed: np.ndarray) -> list[dict]:
    above = {row["path"]: row["path"].split("/")[:-1][:MAX_DEPTH] for row in rows}
    warm: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        for i in range(len(above[row["path"]])):
            warm["/".join(above[row["path"]][:i + 1])].append(row["heat"])
    out = []
    for depth in range(max(map(len, above.values()), default=0)):  # folders of one depth never share a file
        known: dict[str, int] = {}
        of = np.full(len(table), -1, np.int64)
        for f in np.unique(file).tolist():
            parts = above[table[f][1]]
            if len(parts) > depth:
                of[f] = known.setdefault("/".join(parts[:depth + 1]), len(known))
        folder = of[file]
        inside = folder >= 0
        where, when = folder[inside], commit[inside]
        both = np.unique(where * len(h.at) + when) // len(h.at)
        commits = np.bincount(both, minlength=len(known)).tolist()
        people = _people(where, h.person[when], changed[inside], h.at[when], h.people)
        for path, i in known.items():
            hottest = nlargest(5, warm[path])
            who, single = people[i]
            out.append({"path": path, "commits": commits[i], "people": [{"name": x["name"], "share": x["share"]} for x in who], "heat": round(sum(hottest) / len(hottest), 3), "single": single})
    return sorted(out, key=lambda x: x["path"])


def _together(h: History, file: np.ndarray, commit: np.ndarray) -> tuple[list[tuple[int, int, int, float]], int]:
    """([(file, file, common commits, share)], the most files of a commit that was used)."""
    used = h.size[commit] <= WIDE
    file, commit = file[used], commit[used]
    count = np.bincount(file) if len(file) else np.zeros(1, np.int64)
    often = count[file] >= TIMES
    file, commit = file[often], commit[often]
    order = np.argsort(commit, kind="stable")  # inside one commit the files stay in order
    file, commit = file[order], commit[order]
    first = _firsts(commit)
    sizes = np.diff(np.r_[first, len(commit)])
    found, total, most = [], 0, WIDE
    for size in np.unique(sizes[sizes > 1]).tolist():
        starts = first[sizes == size]
        a, b = np.triu_indices(size, 1)
        if total + len(starts) * len(a) > MAX_PAIRS:
            most = size - 1
            break
        total += len(starts) * len(a)
        group = file[starts[:, None] + np.arange(size)]
        found.append((group[:, a] * len(count) + group[:, b]).ravel())
    if not found:
        return [], most
    pair, times = np.unique(np.concatenate(found), return_counts=True)
    a, b = pair // len(count), pair % len(count)
    share = times / np.minimum(count[a], count[b])
    good = np.flatnonzero((times >= TIMES) & (share >= PART))
    good = good[np.lexsort((pair[good], -share[good], -times[good]))]
    return [(int(a[i]), int(b[i]), int(times[i]), round(min(1.0, float(share[i])), 4)) for i in good[:20_000]], most


def _linked(g: RepoGraph, pairs: list[tuple[int, int]]) -> set[tuple[int, int]]:
    """Pairs of files, by id, between which the code shows a relationship in either direction."""
    out: set[tuple[int, int]] = set()
    for i in range(0, len(pairs), 100):
        part = pairs[i:i + 100]
        ends = sorted({x for p in part for x in p})
        rows = g.db.execute(select(Relationship.src_file_id, Relationship.dst_file_id).where(Relationship.version_id == g.v.id, Relationship.src_file_id.in_(ends), Relationship.dst_file_id.in_(ends), Relationship.src_file_id != Relationship.dst_file_id).distinct())
        have = {tuple(r) for r in rows}
        out |= {p for p in part if p in have or p[::-1] in have}
    return out


def _build(g: RepoGraph) -> View | None:
    h = stored(g.repo.id, g.v.id)
    if h is None:
        return None
    table = [tuple(r) for r in g.db.execute(select(File.id, File.path, File.lines).where(File.version_id == g.v.id).order_by(File.path))]
    file, commit, changed = _touches(h, {p: i for i, (_, p, _) in enumerate(table)})
    rows = sorted(_file_rows(h, table, file, commit, changed), key=lambda x: x["path"])
    folders = _folder_rows(h, table, rows, file, commit, changed)
    pairs, most = _together(h, file, commit)
    limits = list(h.limits)
    if most < WIDE:
        limits.append(f"Commits that touch more than {most} files are not used to find files that change together.")
    if not rows:
        limits.append("No file of this version is in the history under the same path. It may belong to another repository, or to a folder around this one.")
    head = {"available": True, "commits": len(h.at), "people": len(h.people), "from": day(h.at.min()), "to": day(h.at.max()), "limits": limits}
    together = [{"a": table[a][1], "b": table[b][1], "times": n, "share": s, "ids": (table[a][0], table[b][0])} for a, b, n, s in pairs]
    view = View(head, rows, folders, together)
    view.whole = _pack(g, view)
    return view


def _pack(g: RepoGraph, v: View) -> bytes:
    return gzip.compress(json.dumps(v.head | {"files": v.files, "folders": v.folders, "together": _shown(g, v.pairs)}, ensure_ascii=False, separators=(",", ":")).encode(), 4)


def _shown(g: RepoGraph, pairs: list[dict]) -> list[dict]:
    chosen = pairs[:PAIRS_SHOWN]
    known = _linked(g, [p["ids"] for p in chosen])
    return [{k: v for k, v in p.items() if k != "ids"} | {"linked": p["ids"] in known} for p in chosen]


def prepare(g: RepoGraph) -> None:
    """Work out the answers of a new version while it is imported, so that nobody waits for them."""
    v = _build(g)
    if v is not None:
        parts = {"head": v.head, "files": v.files, "folders": v.folders, "pairs": v.pairs}
        get_storage().put(_made_key(g.repo.id, g.v.id, "parts"), gzip.compress(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode(), 4))
        get_storage().put(_made_key(g.repo.id, g.v.id, "whole"), v.whole)


def _ready(g: RepoGraph, what: str) -> bytes | None:
    try:
        return get_storage().get(_made_key(g.repo.id, g.v.id, what))
    except StorageError:
        return None


def _prepared(g: RepoGraph) -> View | None:
    data = _ready(g, "parts")
    try:
        x = json.loads(gzip.decompress(data)) if data else None
        return View(x["head"], x["files"], x["folders"], [p | {"ids": tuple(p["ids"])} for p in x["pairs"]]) if x else None
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError):
        log.warning("The prepared history of version %s cannot be read", g.v.id)
        return None


_views = Bounded(4)  # version id -> (view or None,); a finished version never changes
_building = threading.Lock()


def view(g: RepoGraph) -> View | None:
    hit = _views.get(g.v.id)
    if hit is None:
        with _building:
            hit = _views.get(g.v.id)
            if hit is None:
                hit = (_prepared(g) or _build(g),)
                _views.put(g.v.id, hit)
    return hit[0]


NONE = {"available": False, "commits": 0, "people": 0, "from": "", "to": "", "limits": ["No Git history was sent with this version. It can be added with the next import."], "files": [], "folders": [], "together": []}


def answer(g: RepoGraph, path: str) -> dict:
    """The part of the history that belongs to a file or a folder. The numbers at the top describe all of it."""
    v = view(g)
    if v is None:
        return NONE
    path = path.strip("/")

    def inside(p: str) -> bool:
        return p == path or p.startswith(path + "/")

    return v.head | {"files": [x for x in v.files if inside(x["path"])], "folders": [x for x in v.folders if inside(x["path"])], "together": _shown(g, [x for x in v.pairs if inside(x["a"]) or inside(x["b"])])}


def everything(g: RepoGraph) -> bytes:
    """The answer for the whole repository, compressed. For 30,000 files it is made once and not for every request."""
    if (ready := _ready(g, "whole")) and ready[:2] == b"\x1f\x8b":
        return ready
    v = view(g)
    return v.whole or _pack(g, v) if v is not None else gzip.compress(json.dumps(NONE).encode())


__all__ = ["GIT_LOG", "MAX_BYTES", "History", "NotAHistory", "answer", "everything", "keep", "key", "keys", "names", "prepare", "read", "receive", "stored", "view"]
