"""Reading a unified diff that somebody pasted. It is untrusted text: nothing here opens a file, and every loop has a limit.

``parse`` turns the text into files and hunks. ``place`` finds the lines of a hunk in the stored file and checks that they
are the same, because a diff against another state of the file says nothing about this one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_TEXT, MAX_FILES, MAX_HUNKS, MAX_COMPARED = 600_000, 200, 3000, 2_000_000
HUNK = re.compile(r"@@ -(\d{1,8})(?:,(\d{1,8}))? \+(\d{1,8})(?:,(\d{1,8}))? @@")
_ESCAPED = {"n": 10, "t": 9, "r": 13, '"': 34, "\\": 92, "a": 7, "b": 8, "f": 12, "v": 11}


@dataclass
class Group:
    """Neighbouring lines that change together: what goes, and what comes in its place."""

    at: int  # the old line that is first removed, or that the new lines are put before
    old: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)


@dataclass
class Hunk:
    start: int  # first old line; for a hunk without old lines, the line after which it is put, plus one
    old: list[str]  # the old side: context and removed lines
    groups: list[Group]


@dataclass
class FileDiff:
    old: str = ""  # as written, with a/ and without a date; empty when there was no such file
    new: str = ""
    change: str = "changed"  # changed | added | removed | renamed
    hunks: list[Hunk] = field(default_factory=list)
    problem: str = ""


class NotADiff(ValueError):
    pass


def _path(raw: str) -> str:
    raw = raw.rstrip("\r")
    if raw.startswith('"') and (end := re.match(r'"((?:[^"\\]|\\.)*)"', raw)):
        out = bytearray()
        for m in re.finditer(r"\\([0-7]{3})|\\(.)|([^\\]+)", end[1]):
            out += bytes([int(m[1], 8) & 255]) if m[1] else bytes([_ESCAPED.get(m[2], ord(m[2]) & 255)]) if m[2] else m[3].encode()
        return out.decode("utf-8", "replace")
    return raw.split("\t", 1)[0].strip()


def candidates(path: str) -> list[str]:
    """The names under which a path of a diff can be stored: as written, and without the letter that git puts before it."""
    path = path.replace("\\", "/")
    return [path[2:], path] if re.match(r"[abciow]/", path) else [path]


def parse(said: str) -> tuple[list[FileDiff], bool]:
    """(files of the diff, whether some were left out). Raises NotADiff when the text holds none."""
    lines = said[:MAX_TEXT].split("\n")
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    cut, hunks, i = len(said) > MAX_TEXT, 0, 0

    def begin() -> FileDiff:
        files.append(FileDiff())
        return files[-1]

    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --") or line.startswith("Index: "):
            if len(files) >= MAX_FILES:
                cut = True
                break
            cur = begin()
            if m := re.match(r"diff --git (\"(?:[^\"\\]|\\.)*\"|a/.*?) (\"(?:[^\"\\]|\\.)*\"|b/.*)$", line.rstrip("\r")):
                cur.old, cur.new = _path(m[1]), _path(m[2])
            elif line.startswith("diff --cc") or line.startswith("diff --combined"):
                cur.old = cur.new = _path(line.split(" ", 2)[-1])
                cur.problem = "This is the diff of a merge with several parents, which is not read."
        elif line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            if cur is None or cur.hunks:
                if len(files) >= MAX_FILES:
                    cut = True
                    break
                cur = begin()
            old, new = _path(line[4:]), _path(lines[i + 1][4:])
            if old == "/dev/null":
                cur.change, cur.old, cur.new = "added", "", new
            elif new == "/dev/null":
                cur.change, cur.old, cur.new = "removed", old, ""
            else:
                cur.old, cur.new = old, new
            i += 1
        elif cur is not None and line.startswith("new file mode"):
            cur.change, cur.old = "added", ""
        elif cur is not None and line.startswith("deleted file mode"):
            cur.change, cur.new = "removed", ""
        elif cur is not None and line.startswith("rename from "):
            cur.change, cur.old = "renamed", _path(line[12:])
        elif cur is not None and line.startswith("rename to "):
            cur.change, cur.new = "renamed", _path(line[10:])
        elif cur is not None and line.startswith(("Binary files ", "GIT binary patch")):
            cur.problem = "The file is binary, so what changed in it cannot be read."
        elif line.startswith("@@@"):
            if cur is not None:
                cur.problem = "This is the diff of a merge with several parents, which is not read."
        elif cur is not None and (m := HUNK.match(line)):
            hunks += 1
            if hunks > MAX_HUNKS:
                cur.problem, cut = "The diff is too long, so not all of this file was read.", True
                break
            i = _hunk(cur, m, lines, i + 1)
            continue
        elif cur is not None and line.startswith("@@ "):
            cur.problem = "The position of a change cannot be read."
        i += 1
    if cut and files and not files[-1].problem:
        files[-1].problem = "The diff was cut here, so not all of this file was read."
    files = [f for f in files if f.old or f.new]
    if not files:
        raise NotADiff
    return files, cut


def _hunk(f: FileDiff, m: re.Match, lines: list[str], i: int) -> int:
    """Read the lines of one hunk. The numbers in its head decide where it ends, so a removed line that starts with -- is no new file."""
    start, left_old, left_new = int(m[1]), int(m[2] or 1), int(m[4] or 1)
    h = Hunk(start if left_old else start + 1, [], [])
    at, group = h.start, None
    while left_old > 0 or left_new > 0:
        line = lines[i] if i < len(lines) else None
        kind = line[:1] if line else " "
        if line is None or kind not in " +-\\" or kind == " " and not (left_old and left_new) or kind == "-" and not left_old or kind == "+" and not left_new:
            f.problem = "A change is shorter or longer than its head says, so its lines cannot be placed."
            return i
        i += 1
        body = line[1:].rstrip("\r")
        if kind == "\\":
            continue
        if kind == " ":
            group = None
            h.old.append(body)
            at, left_old, left_new = at + 1, left_old - 1, left_new - 1
            continue
        if group is None:
            group = Group(at)
            h.groups.append(group)
        if kind == "-":
            group.old.append(body)
            h.old.append(body)
            at, left_old = at + 1, left_old - 1
        else:
            group.new.append(body)
            left_new -= 1
    f.hunks.append(h)
    return i


def _same(stored: str, said: str) -> bool:
    if stored == said:
        return True
    return "\ufffd" in stored and re.sub(r"[^\x20-\x7e]+", "", stored) == re.sub(r"[^\x20-\x7e]+", "", said)  # another encoding


class Placer:
    """Finds hunks in stored files. The work of all files together is limited."""

    def __init__(self) -> None:
        self.left = MAX_COMPARED

    def _fits(self, stored: list[str], h: Hunk, start: int) -> bool:
        if start < 1 or start - 1 + len(h.old) > len(stored):
            return False
        for n, said in enumerate(h.old):
            self.left -= 1
            if self.left < 0 or not _same(stored[start - 1 + n], said):
                return False
        return True

    def place(self, stored: list[str], h: Hunk) -> int | None:
        """How far the hunk has to be moved to fit, or None when it does not fit or fits in several places."""
        if self._fits(stored, h, h.start):
            return 0
        solid = [n for n, x in enumerate(h.old) if x.strip()]
        if len(solid) < 3:
            return None
        rare = max(solid, key=lambda n: len(h.old[n]))
        found = []
        for i, x in enumerate(stored, 1):
            if x == h.old[rare] and self.left > 0 and self._fits(stored, h, i - rare):
                found.append(i - rare)
                if len(found) > 1:
                    return None
        return found[0] - h.start if found else None


@dataclass
class Applied:
    """The file after the change, in memory only, with the new number of each old line."""

    lines: list[str]
    number: list[int]  # index is the old line; for a removed line, the line that stands there now


def apply(stored: list[str], hunks: list[Hunk]) -> Applied | None:
    """None when the hunks overlap or are out of order."""
    out: list[str] = []
    number = [0] * (len(stored) + 2)
    at = 1

    def keep(until: int) -> None:
        nonlocal at
        while at < until:
            out.append(stored[at - 1])
            number[at] = len(out)
            at += 1

    for h in hunks:
        for x in h.groups:
            if x.at < at or x.at + len(x.old) - 1 > len(stored):
                return None
            keep(x.at)
            first = len(out) + 1
            out += x.new
            for n in range(len(x.old)):
                number[at] = first + min(n, max(0, len(x.new) - 1))
                at += 1
    keep(len(stored) + 1)
    number[at] = len(out) + 1
    return Applied(out, number)


__all__ = ["MAX_TEXT", "Applied", "FileDiff", "Group", "Hunk", "NotADiff", "Placer", "apply", "candidates", "parse"]
