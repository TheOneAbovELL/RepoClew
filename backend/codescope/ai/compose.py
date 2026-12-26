"""Sentences with numbered evidence, and the check that every number points at what it is cited for."""

from __future__ import annotations

import re

from ..intel.explain import code, join, sentence
from ..intel.model import FUNCTION_KINDS
from ..intel.naming import clause
from ..models import Symbol
from ..services.graph import NotFound, RepoGraph, plain
from .markdown import prose
from .notes import sentences, written_about
from .retrieval import Evidence


def path_code(p: str) -> str:
    return code(p, 240)  # a shortened path would not be a path


def count(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


KIND_WORDS = {"constructor": "constructor", "impl": "implementation", "struct": "struct", "record": "record", "module": "module"}


def without_name(name: str, said: str) -> str:
    """Go comments start with the name they describe: "Abort prevents …" is "Prevents …"."""
    said = re.sub(r"[,;]?\s*(?:for example|e\.g\.|such as|as follows|like this)?\s*:$", ".", said.strip())
    m = re.match(rf"(?:the\s+)?`?{re.escape(name)}`?(?:\(\))?\s+(?=[a-z])", said, re.I)
    if m is None or not re.match(r"[a-z]+s\b", said[m.end():]):
        return said
    return said[m.end()].upper() + said[m.end() + 1:]


class Answer:
    """Builds Markdown with numbered evidence markers."""

    def __init__(self, g: RepoGraph):
        self.g, self.parts, self.items = g, [], []
        self.proof: dict[str, str] = {}  # marker -> text that has to be in the cited lines

    def say(self, *text: str) -> None:
        self.parts += [t for t in text if t]

    def rows(self, rows: list[str], numbered: bool = False) -> None:
        self.say("\n".join(f"{i}. {r}" if numbered else f"- {r}" for i, r in enumerate(rows, 1)))

    def cite(self, path: str, start: int, end: int, title: str, why: str = "", symbol_id: int | None = None, proof: str = "") -> str:
        last = max(1, self.g.file(path).lines)
        start, end = max(1, min(start, last)), min(max(start, end), last)
        for e in self.items:
            if (e.path, e.start, e.end) == (path, start, end):
                return f"[{e.id}]"
        e = Evidence(path, start, end, title, "", why, symbol_id, f"E{len(self.items) + 1}")
        self.items.append(e)
        if proof:
            self.proof[e.id] = proof
        return f"[{e.id}]"

    def sym(self, s: dict | Symbol, why: str = "") -> str:
        s = self.g.ref(s) if isinstance(s, Symbol) else s
        proof = "" if " " in s["name"] else s["name"]  # a handler without a name is called after its address
        return f"{code(s['name'])} {self.cite(s['path'], s['start'], s['end'], s['name'], why, s['id'], proof)}"

    def link(self, x: dict) -> str:
        return self.sym(x["symbol"]) if x["symbol"] else f"{path_code(x['file'])} {self.cite(x['file'], x['line'] or 1, x['line'] or 1, x['file'])}"

    def at(self, path: str, line: int, title: str = "", proof: str = "") -> str:
        return self.cite(path, line, line, title or path.rsplit("/", 1)[-1], proof=proof)

    def text(self) -> str:
        return "\n\n".join(self.parts)

    def forget(self, mark: int) -> None:
        """Take back the evidence that was added since there were ``mark`` items."""
        for e in self.items[mark:]:
            self.proof.pop(e.id, None)
        del self.items[mark:]

    # -- what the source says about a symbol ------------------------------------------------------
    def about(self, s: Symbol) -> tuple[str, str]:
        """(what a symbol is for, where that comes from: ``author``, ``name`` or empty)."""
        ref = self.g.ref(s)
        if ref["summary_source"] != "documentation" and " " in s.name:
            return "", ""
        if re.search(r"\w", ref["summary"]) and ref["summary_source"] == "documentation":
            return without_name(s.name, ref["summary"]), "author"
        said = sentences(written_about(self.g, s)[0], 300, 1)
        if said and re.search(r"\w", said[0]):
            return without_name(s.name, said[0]), "author"
        return (ref["summary"], "name") if ref["summary"] else ("", "")

    def which(self, s: Symbol) -> str:
        """", which adds up a list of prices" - or a sentence of its own, or nothing when the source does not say."""
        said, source = self.about(s)
        if source != "author":
            return ""
        as_clause = clause(said)
        if as_clause and len(as_clause) < 170:
            return f", which {prose(as_clause)}"
        return f" ({prose(said.rstrip('.'))})" if len(said) < 170 else ""


# ---- checking -------------------------------------------------------------------------------
_MARK = re.compile(r"(?<!\\)\[(E\d+)\]")


def supported(g: RepoGraph, e: Evidence, proof: str) -> bool:
    """Whether the cited lines exist and contain what they are cited for."""
    try:
        f = g.file(e.path)
    except NotFound:
        return False
    if not f.pack:
        return True  # the file is known, but its text is not stored
    said = g.lines(f, e.start, e.end)
    if not proof:
        return bool(said.strip()) or e.start == 1
    if proof in said:
        return True
    words = re.findall(r"\w{2,}", proof)
    return any(w in said for w in words) if words else True


def finish(a: Answer) -> tuple[str, list[dict], int]:
    """(text, citations, how many places were taken out because the cited lines do not hold them)."""
    bad = {e.id for e in a.items if not supported(a.g, e, a.proof.get(e.id, ""))}
    text = a.text()
    if bad:
        kept = [ln for ln in text.split("\n") if not (re.match(r"(?:-|\d+\.) ", ln) and {*_MARK.findall(ln)} & bad)]
        text = _MARK.sub(lambda m: "" if m[1] in bad else m[0], "\n".join(kept))
    order = {x: f"E{i}" for i, x in enumerate(dict.fromkeys(_MARK.findall(text)), 1)}
    text = _MARK.sub(lambda m: f"[{order[m[1]]}]", text)
    cites = []
    for e in a.items:
        if e.id in order:
            cites.append(e.cite() | {"id": order[e.id]})
    return text, sorted(cites, key=lambda c: int(c["id"][1:])), len(bad)


__all__ = ["without_name", "Answer", "FUNCTION_KINDS", "code", "count", "finish", "join", "path_code", "plain", "prose", "sentence", "supported"]
