"""What a new name for a function, a type or a method would change: every place, how sure it is, and a patch.

Nothing is ever changed here. A place goes into the patch only when it is proven to mean this definition;
everything else that contains the word is listed, so that a person can decide.
"""

from __future__ import annotations

import difflib
import keyword
import re
from collections import defaultdict

from sqlalchemy import or_, select

from ..intel.languages import BY_ID
from ..models import File, Relationship, Symbol
from . import navigation
from .graph import CONTAINER_KINDS, JS_FAMILY, RepoGraph

MAX_GROUP, MAX_PAGES, MAX_LEFT, MAX_PATCH = 40, 40, 300, 2_000_000
_IDENTIFIER = re.compile(r"[^\W\d]\w*")
_WITH_SIGN = re.compile(r"[$_a-zA-Z][\w$]*")
_RUBY = re.compile(r"[a-z_]\w*[?!=]?|[A-Z]\w*")
_RESERVED = {"python": frozenset(keyword.kwlist),
             "other": frozenset("break case catch class const continue default delete do else enum export extends false finally for function if import in instanceof interface new null package private protected public return "
                                "static struct super switch this throw true try typeof var void while with yield let await async".split())}
_IMPORT = re.compile(r"^\s*(?:import|from|export|use|using|require|include|const\s*\{|let\s*\{|var\s*\{|\}|[\w$]+,?(?:\s+as\s+[\w$]+)?,?\s*$)")
_LINKED = ("overrides", "implements")


def _word(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")


def _problem(s: Symbol, language: str, to: str) -> str:
    if s.kind in CONTAINER_KINDS - {"variable"} or not _WITH_SIGN.fullmatch(s.name) and not _IDENTIFIER.fullmatch(s.name) and not (language == "ruby" and _RUBY.fullmatch(s.name)):
        return "Only functions, types, methods and variables with a plain name can be renamed here."
    if s.kind == "constructor":
        return "A constructor has the name of its class. Rename the class instead."
    fits = _RUBY if language == "ruby" else _WITH_SIGN if language in JS_FAMILY or language in ("php", "java") else _IDENTIFIER
    if not fits.fullmatch(to):
        return f"“{to}” cannot be a name in {BY_ID[language].name if language in BY_ID else 'this language'}."
    if to in _RESERVED.get(language, _RESERVED["other"]):
        return f"“{to}” already has a meaning in the language itself."
    return "That is the name it has now." if to == s.name else ""


def _together(g: RepoGraph, s: Symbol) -> tuple[list[Symbol], bool]:
    """The definitions that must keep one name: a method, what it overrides and what overrides it."""
    known, todo = {s.id: s}, [s.id]
    while todo and len(known) < MAX_GROUP:
        rows = g.db.execute(select(Relationship.src_symbol_id, Relationship.dst_symbol_id).where(Relationship.version_id == g.v.id, Relationship.kind.in_(_LINKED), or_(
            Relationship.src_symbol_id.in_(todo), Relationship.dst_symbol_id.in_(todo))).limit(500)).all()
        fresh = {i for r in rows for i in r if i is not None and i not in known}
        found = {i: x for i, x in g.load(fresh).items() if i in fresh and x.name == s.name}
        known |= found
        todo = list(found)
    return list(known.values()), bool(todo)


class _Places:
    def __init__(self) -> None:
        self.edits: dict[str, dict[int, dict]] = defaultdict(dict)
        self.left: dict[str, dict[int, dict]] = defaultdict(dict)

    def edit(self, path: str, line: int, certainty: str, why: str) -> None:
        here = self.edits[path]
        if line not in here or here[line]["certainty"] == "inferred" and certainty == "verified":
            here[line] = {"line": line, "certainty": certainty, "why": why}

    def leave(self, path: str, line: int, why: str) -> None:
        self.left[path].setdefault(line, {"path": path, "line": line, "why": why})


def _collect(g: RepoGraph, group: list[Symbol], places: _Places) -> list[str]:
    limits: list[str] = []
    for s in group:
        home = g.file_by_id(s.file_id)
        places.edit(home.path, s.name_line or s.start_line, "verified", "the definition")
        importers = {p for (p,) in g.db.execute(select(File.path).join(Relationship, Relationship.src_file_id == File.id).where(
            Relationship.version_id == g.v.id, Relationship.kind == "imports", Relationship.dst_file_id == s.file_id).limit(5000))}
        page = pages = 1
        while page <= min(pages, MAX_PAGES):
            found = navigation.references(g, s.id, "", 0, "", page=page)
            pages = found["pages"]
            for f in found["files"]:
                sure = {x["line"] for x in f["links"] if x["certainty"] == "verified"}
                for x in f["links"]:
                    places.edit(f["path"], x["line"], x["certainty"], "uses it" if x["certainty"] == "verified" else x["provenance"] or "worked out from its name")
                for m in f["mentions"]:
                    brings = (f["path"] in importers or f["path"] == home.path) and _IMPORT.match(m["text"])
                    if brings and (sure or f["path"] in importers):
                        places.edit(f["path"], m["line"], "verified" if sure and re.match(r"\s*(import|from|export|use|using|require)\b", m["text"]) else "inferred", "brings it into the file")
                    else:
                        places.leave(f["path"], m["line"], "has this name, but nothing shows that it means this definition")
            limits += [x for x in found["limits"] if x not in limits]
            page += 1
        if pages > MAX_PAGES:
            limits.append(f"Only the first {MAX_PAGES * navigation.PAGE:,} files are included.")
    return limits


def _patch(path: str, before: list[str], after: list[str]) -> str:
    out = []
    for row in difflib.unified_diff(before, after, f"a/{path}", f"b/{path}", n=3):
        out.append(row if row.endswith("\n") else row + "\n\\ No newline at end of file\n")
    return "".join(out)


def preview(g: RepoGraph, symbol_id: int, to: str, everything: bool = False) -> dict:
    """The places that a rename touches. ``everything`` also puts the inferred ones into the patch."""
    s = g.symbol(symbol_id)
    home, to = g.file_by_id(s.file_id), to.strip()
    answer: dict = {"supported": False, "reason": _problem(s, home.language, to), "symbol": g.ref(s), "from": s.name, "to": to, "together": [], "files": [], "left": [], "left_total": 0, "conflicts": [],
                    "counts": {"verified": 0, "inferred": 0, "files": 0}, "patch": "", "limits": []}
    if answer["reason"]:
        return answer
    group, cut = _together(g, s)
    places = _Places()
    limits = _collect(g, group, places)
    if cut:
        limits.append("More definitions share this name through inheritance than can be followed here.")
    word, new, patches, size = _word(s.name), _word(to), [], 0
    limits.append("Names that are put together while the program runs, and names in other repositories, are not seen.")
    for path in sorted(places.edits, key=lambda p: (p != home.path, p)):
        f = g.file(path)
        raw = g.source(f)
        try:
            lines = raw.decode("utf-8").splitlines(keepends=True) if b"\x0b" not in raw and b"\x0c" not in raw else re.findall(r"[^\n]*\n|[^\n]+$", raw.decode("utf-8"))
        except UnicodeDecodeError:
            for n in places.edits[path]:
                places.leave(path, n, "the file is not stored as UTF-8 text, so it is left out of the patch")
            continue
        after, rows = list(lines), []
        for n, e in sorted(places.edits[path].items()):
            if not 0 < n <= len(lines) or not (times := len(word.findall(lines[n - 1]))):
                continue  # a use under another name, such as the alias of an import, or through a constructor
            certainty, why = (e["certainty"], e["why"]) if times == 1 or e["why"] == "the definition" and times == 1 else ("inferred", f"the name stands {times} times on this line")
            changed = word.sub(lambda _: to, lines[n - 1])
            taken = certainty == "verified" or everything
            if taken:
                after[n - 1] = changed
            rows.append({"line": n, "before": lines[n - 1].strip()[:240], "after": changed.strip()[:240], "certainty": certainty, "why": why, "in_patch": taken})
            answer["counts"][certainty] += 1
        if not rows:
            continue
        answer["files"].append({"path": path, "test": f.is_test, "language": f.language, "edits": rows})
        if clash := next((i for i, line in enumerate(lines, 1) if new.search(line)), 0):
            answer["conflicts"].append({"path": path, "line": clash, "text": lines[clash - 1].strip()[:240]})
        if after != lines and size < MAX_PATCH:
            patches.append(_patch(path, lines, after))
            size += len(patches[-1])
    if size >= MAX_PATCH:
        limits.append("The patch is too large and was cut after a whole file.")
    left = [x for path, rows in sorted(places.left.items()) for n, x in sorted(rows.items()) if n not in places.edits.get(path, {})]
    for x in left[:MAX_LEFT]:
        x["text"] = g.lines(g.file(x["path"]), x["line"], x["line"]).strip()[:240]
    answer["counts"]["files"] = len(answer["files"])
    return answer | {"supported": True, "together": [g.ref(x) for x in group if x.id != s.id], "left": left[:MAX_LEFT], "left_total": len(left), "patch": "".join(patches), "limits": limits}


__all__ = ["preview"]
