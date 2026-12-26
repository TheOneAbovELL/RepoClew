"""What the authors wrote about their code: documentation above or inside it, and comments next to a line."""

from __future__ import annotations

import re

from ..models import Symbol
from ..services.graph import RepoGraph, plain

_MARK = re.compile(r"^\s*(?::\s|///?!?|#+!?|--|;+|\*+(?!/)|/\*+!?|%+)\s?|\s*\*+/\s*$")
_IS_COMMENT = re.compile(r"^\s*(?://|#(?!\[|!\[|include|define|if|endif|else|pragma|region)|--\s|/\*|\*(?:\s|/|$))")
_TRAILING = re.compile(r"\s(?://|#)\s+(\S.*)$")


def _clean(rows: list[str]) -> str:
    said = [_MARK.sub("", _MARK.sub("", r)).strip() for r in rows]
    keep = []
    for r in said:
        if re.match(r"@\w|:(?:param|return|rtype|raises)|Examples?:?\s*$|```", r):  # what follows is about parameters or shows code
            break
        keep.append(r)
    return "\n".join(keep).strip()


def above(g: RepoGraph, s: Symbol) -> tuple[str, int, int]:
    """(comment directly above a symbol, first line, last line). One empty line may stand between."""
    f = g.file_by_id(s.file_id)
    lines = g.lines(f, max(1, s.start_line - 60), s.start_line - 1).splitlines() if s.start_line > 1 else []
    base = s.start_line - len(lines)
    end = len(lines)
    if end and not lines[end - 1].strip() and end > 1 and lines[end - 2].strip().endswith("*/"):
        end -= 1
    start = end
    while start and _IS_COMMENT.match(lines[start - 1]):
        start -= 1
        if lines[start].lstrip().startswith("/*"):
            break
    if start == end:
        return "", 0, 0
    text = _clean(lines[start:end])
    if re.search(r"(?i)licen[cs]e|copyright|module (?:dependencies|exports|variables)|eslint|noqa", text[:200]):
        return "", 0, 0
    return text, base + start, base + end - 1


def written_about(g: RepoGraph, s: Symbol) -> tuple[str, int, int]:
    """(what the author wrote about a symbol, first line, last line of that text). Empty when there is nothing."""
    if s.doc.strip():
        text = _clean(s.doc.strip().splitlines()) or s.doc.strip()
        return text, s.start_line, min(s.end_line, s.start_line + text.count("\n") + 3)
    return above(g, s)


def _whole(parts: list[str]) -> list[str]:
    """Pieces joined again where the cut fell inside quotation marks or brackets."""
    out: list[str] = []
    for p in parts:
        if out and (out[-1].count('"') % 2 or out[-1].count("(") > out[-1].count(")")):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def sentences(text: str, limit: int = 420, most: int = 3) -> list[str]:
    """The first sentences of a text as plain prose, without examples, lists and markup."""
    out, used = [], 0
    for block in re.split(r"\n\s*\n", text):
        block = plain(re.sub(r"\s+", " ", block)).strip()
        if not block or re.match(r"(?:[-*•>|]|\.\. |\d+\.|::|<\w+)", block) or block.endswith("::") and len(block) < 40:
            continue
        if "::" in block:
            block = re.split(r"(?<=[.!?])\s+(?=[^.!?]*::)|::", block)[0].strip()
        block = re.sub(r"(?<![\w*])\*{1,2}(\w[^*]*?)\*{1,2}(?![\w*])", r"\1", block)
        block = re.sub(r"(?<!\w)_([A-Za-z]\w*)_(?!\w)", r"\1", block)
        if not re.search(r"[.!?)`\w]$", block):
            block = re.sub(r"(?:(?<=[.!?])|^)\s*[^.!?]*:$", "", block).strip()
        if not block:
            continue
        for one in _whole(re.split(r"(?<=[.!?])\s+(?=[A-Z`])", block)):
            if re.search(r"\s(?:=|=>|->|:=)\s|;\s|\w\([\"'][^)]*\)\s*$|[{}]\s*$", one) and "`" not in one:
                continue  # an example in code, not a sentence
            if len(out) >= most or used + len(one) > limit and out:
                return out
            out.append(one if len(one) <= limit else one[:limit - 1].rsplit(" ", 1)[0] + " …")
            used += len(one)
    return out


def comments(g: RepoGraph, s: Symbol, most: int = 400) -> list[tuple[str, int, int]]:
    """Comments inside a symbol, neighbouring lines joined: (text, first line, last line)."""
    f, out, rows, first = g.file_by_id(s.file_id), [], [], 0
    for n, line in enumerate(g.lines(f, s.start_line, min(s.end_line, s.start_line + most)).splitlines(), s.start_line):
        if _IS_COMMENT.match(line):
            first = first or n
            rows.append(line)
            continue
        if rows:
            out.append((re.sub(r"\s+", " ", _clean(rows)), first, n - 1))
            rows, first = [], 0
        if m := _TRAILING.search(line):
            if not re.search(r"noqa|type:\s*ignore|pragma|eslint|pylint", m[1]) and line[: m.start()].count('"') % 2 == 0 and line[: m.start()].count("'") % 2 == 0:
                out.append((m[1].strip(), n, n))
    if rows:
        out.append((re.sub(r"\s+", " ", _clean(rows)), first, s.end_line))
    return [x for x in out if len(x[0]) > 8]


__all__ = ["above", "comments", "sentences", "written_about"]
