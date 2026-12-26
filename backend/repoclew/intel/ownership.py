"""CODEOWNERS files of GitHub and GitLab: who looks after a path, and which rule says so.

The last rule that matches wins. In GitLab's format each section has its own winner. Patterns are matched piece by
piece and never turned into regular expressions, because the file belongs to somebody else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

PLACES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS", ".gitlab/CODEOWNERS")  # in the order in which they are looked for
MAX_BYTES, MAX_RULES, MAX_PATTERN = 3_000_000, 10_000, 500
_SECTION = re.compile(r"^\^?\[([^\]]{1,200})\](?:\[\d{1,3}\])?(.*)$")
_OWNER = re.compile(r"^(@@?[\w.\-/]+|[^@\s]+@[^@\s]+)$")


@dataclass(slots=True)
class Rule:
    parts: tuple[str, ...]  # folders of the pattern; "**" stands for any number of them
    whole: bool  # it can also name a folder, and then holds for everything in it
    folder: bool  # it ends in "/": folders only
    owners: tuple[str, ...]
    line: int
    section: str = ""
    without: bool = False  # "!pattern" takes a path out of a section


@dataclass
class Owners:
    path: str
    rules: list[Rule] = field(default_factory=list)
    sections: bool = False

    def of(self, path: str) -> dict | None:
        """{"owners", "path", "line"} of the rule that decides, or None. A rule without owners means that nobody owns the path."""
        parts = path.split("/")
        found: dict[str, Rule] = {}
        for rule in reversed(self.rules):
            key = rule.section if self.sections else ""
            if key not in found and matches(rule, parts):
                found[key] = rule
                if not self.sections:
                    break
        named = [r for r in reversed(found.values()) if r.owners and not r.without]
        if not named:
            return None
        return {"owners": list(dict.fromkeys(o for r in named for o in r.owners)), "path": self.path, "line": named[0].line}


def _piece(pattern: str, name: str) -> bool:
    """One folder or file name against a pattern with ``*`` and ``?``. Time grows with the product of the lengths at most."""
    p = n = 0
    star, mark = -1, 0
    while n < len(name):
        if p < len(pattern) and pattern[p] == "*":
            star, mark, p = p, n, p + 1
        elif p < len(pattern) and pattern[p] in ("?", name[n]):
            p, n = p + 1, n + 1
        elif star >= 0:
            mark += 1
            p, n = star + 1, mark
        else:
            return False
    return all(c == "*" for c in pattern[p:])


def matches(rule: Rule, path: list[str]) -> bool:
    ends = {0}  # how much of the path the pattern has covered so far
    for part in rule.parts:
        if part == "**":
            ends = set(range(min(ends), len(path) + 1))
        else:
            ends = {i + 1 for i in ends if i < len(path) and _piece(part, path[i])}
        if not ends:
            return False
    if rule.parts[-1] == "**":
        return any(len(rule.parts) == 1 or i for i in ends)
    return (len(path) in ends and not rule.folder) or rule.whole and any(i < len(path) for i in ends)


def _words(line: str) -> list[str]:
    """Words of a line. ``\\ `` is a space inside a pattern, and ``#`` starts a comment."""
    out, word, i = [], "", 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            word += line[i + 1]
            i += 2
            continue
        if c == "#" and not word:
            break
        if c.isspace():
            if word:
                out.append(word)
            word = ""
        else:
            word += c
        i += 1
    return [*out, word] if word else out


def _rule(pattern: str, owners: list[str], line: int, section: str) -> Rule | None:
    without, pattern = pattern.startswith("!"), pattern.removeprefix("!")
    if not pattern.strip("/") and pattern != "/" or len(pattern) > MAX_PATTERN:
        return None
    folder = pattern.endswith("/")
    parts = [p for p in pattern.split("/") if p]
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    if not parts:
        parts = ["**"]
    elif not anchored:
        parts = ["**", *parts]
    # "docs/*" names the files directly in docs; "docs" and "docs/" name everything below
    whole = not (len(parts) > 1 and parts[-1] == "*" and anchored)
    return Rule(tuple(parts), whole, folder, tuple(o for o in owners if _OWNER.match(o))[:50], line, section, without)


def read_owners(path: str, data: bytes) -> Owners:
    out, section, default = Owners(path), "", []
    if len(data) > MAX_BYTES:
        return out
    for i, raw in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if m := _SECTION.match(line):
            section, default, out.sections = m[1].strip().lower(), _words(m[2]), True
            continue
        words = _words(line)
        rule = _rule(words[0], words[1:] or default, i, section) if words else None
        if rule is not None:
            out.rules.append(rule)
        if len(out.rules) >= MAX_RULES:
            break
    return out


__all__ = ["PLACES", "Owners", "read_owners"]
