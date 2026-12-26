"""Which code a phrase of a question means: ranked candidates, each with the reason, and whether the choice was clear."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import File, Symbol
from ..services.graph import CONTAINER_KINDS, RepoGraph
from .question import NAME, quoted
from .retrieval import Hit, Retriever, _index, find, tokenize

_NOUN = r"(?:functions?|methods?|class(?:es)?|types?|structs?|interfaces?|traits?|enums?|components?|hooks?|models?|modules?|macros?|constants?|variables?|commands?|calls?|handlers?|middlewares?|protocols?)"
KIND_OF_NOUN = {"class": {"class"}, "struct": {"struct"}, "interface": {"interface"}, "trait": {"trait"}, "enum": {"enum"}, "function": FUNCTION_KINDS, "method": FUNCTION_KINDS, "type": {"class", "struct", "interface", "trait", "enum", "type", "record"}, "model": {"class", "struct", "table"}}


@dataclass
class Found:
    """What a phrase was resolved to. ``others`` are definitions that fit as well."""

    phrase: str
    symbol: Symbol | None = None
    others: list[Symbol] = field(default_factory=list)
    exact: bool = False  # named, not guessed from its words
    hint: str = ""  # the place that the phrase itself mentions, as in "make_response in helpers"


class Resolver:
    def __init__(self, g: RepoGraph, r: Retriever):
        self.g, self.r = g, r

    def order(self, s: Symbol, name: str, owner: str = "", hint: str = "", noun: str = "") -> tuple:
        """Smaller is better."""
        f = self.g.file_by_id(s.file_id)
        parent = self.g.load([s.parent_id]).get(s.parent_id) if s.parent_id else None
        stem_ = f.path.rsplit("/", 1)[-1].split(".")[0].lower()
        at_home = bool(owner) and (parent is not None and parent.name.lower() == owner.lower() or (s.meta or {}).get("owner", "").lower() == owner.lower() or stem_ == owner.lower())
        hinted = bool(hint) and (hint.lower() in f.path.lower() or parent is not None and parent.name.lower() == hint.lower())
        fits = bool(noun) and s.kind in KIND_OF_NOUN.get(noun, ())
        return (bool(hint) and not hinted, bool(owner) and not at_home, f.is_test, is_secondary(f.path), bool(noun) and not fits, s.name != name, s.kind in ("impl", "import"), s.end_line - s.start_line < 1, -f.importance, s.id)

    def named(self, name: str, hint: str = "", noun: str = "") -> Found:
        """By name: ``Owner.method``, ``function()`` or a plain word that is known to be a name."""
        found = Found(name, hint=hint)
        bare = re.sub(r"::|#|->|\\", ".", name.strip("`'\"“”‘’() ")).strip("@$.")
        owner, _, last = bare.rpartition(".")
        owner = owner.rpartition(".")[2]
        if not re.fullmatch(r"[A-Za-z_$][\w$]*", last or ""):
            return found
        hits = find(self.g, last, 40, last.islower() and "_" not in last)
        if not hits and not owner:
            hits = self._exported(last) or self.variable(last)
        if not hits:
            return found
        self.g.load(h.parent_id for h in hits)
        hits.sort(key=lambda s: self.order(s, last, owner, hint, noun))
        best = hits[0]
        if best.kind == "impl":
            best = next((h for h in hits if h.kind != "impl"), best)
        home = self.g.file_by_id(best.file_id)
        found.symbol, found.exact = best, True
        found.others = [h for h in hits if h.id != best.id and h.name == best.name and h.name == last and h.kind != "impl" and not self.g.file_by_id(h.file_id).is_test and (is_secondary(self.g.file_by_id(h.file_id).path) <= is_secondary(home.path)) and not self._declares(h)][:6]
        return found

    def variable(self, name: str) -> list[Symbol]:
        """A value that a file defines at its top level, such as the ``g`` of a web framework."""
        q = select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == self.g.v.id, Symbol.name == name, Symbol.kind == "variable", Symbol.parent_id.is_(None), File.is_test.is_(False))
        rows = list(self.g.db.scalars(q.order_by(File.importance.desc()).limit(20)))
        return [s for s in rows if not is_secondary(self.g.file_by_id(s.file_id).path)]

    def _exported(self, name: str) -> list[Symbol]:
        """What ``name()`` runs when a file of that name exports a function under another one: express() is createApplication."""
        rows = [f for f in self.g.db.scalars(select(File).where(File.version_id == self.g.v.id, File.is_test.is_(False), File.path.ilike(f"%{name}.%")).limit(50)) if f.path.rsplit("/", 1)[-1].split(".")[0].lower() == name.lower() and f.language in ("javascript", "typescript", "jsx", "tsx")]
        for f in sorted(rows, key=lambda f: (is_secondary(f.path), -f.importance)):
            m = re.search(r"module\.exports\s*=\s*([A-Za-z_$][\w$]*)\s*;?|export\s+default\s+(?:async\s+)?(?:function\s+|class\s+)?([A-Za-z_$][\w$]*)", self.g.source(f).decode("utf-8", "replace"))
            if m:
                hits = [s for s in self.g.find(m[1] or m[2], 10) if s.file_id == f.id]
                if hits:
                    return hits
        return []

    def _declares(self, s: Symbol) -> bool:
        """An overload or a stub without a body is not another meaning of the name."""
        return s.kind in FUNCTION_KINDS and s.end_line - s.start_line < 1 and "..." in s.signature

    def phrase(self, text: str, noun: str = "") -> Found:
        """A phrase in the place of a name: "the Cart component", "res.render", "search parallel", "stock check"."""
        hint = ""
        if m := re.fullmatch(r"(.+?)\s+(?:in|of|from|inside)\s+(?:the\s+)?`?([\w./]+)`?(?:\s+(?:file|module|class|folder))?", text.strip(), re.I):
            text, hint = m[1], m[2]
        elif m := re.fullmatch(r"(?:the\s+)?(?:one\s+)?(?:in|of|from)\s+(?:the\s+)?`?([\w./]+)`?", text.strip(), re.I):
            text, hint = "", m[1]
        noun = next((n for n in KIND_OF_NOUN if re.search(rf"\b{n}(?:es|s)?\b", text, re.I)), noun)
        core = re.sub(rf"\b{_NOUN}\b", " ", text, flags=re.I).strip() or text.strip()
        core = re.sub(r"^(?:the|a|an|my|our)\s+", "", re.sub(r"\s+", " ", core), flags=re.I).strip(" ?.,")
        for q in quoted(text):
            if (f := self.named(q, hint, noun)).symbol is not None:
                return f
        if re.fullmatch(rf"{NAME}(?:\(\))?", core):
            f = self.named(core.removesuffix("()"), hint, noun)
            if f.symbol is not None:
                return f
        if not core:
            return Found(text, hint=hint)
        same = self._spelled(core, hint, noun)
        if same.symbol is not None:
            return same
        hits = self.r.search(core, 5)
        if hits and hits[0].strong >= 0.6:
            return Found(core, hits[0].symbol, [h.symbol for h in hits[1:4] if h.score > 0.85 * hits[0].score], False, hint)
        return Found(core, hint=hint)

    def _spelled(self, words: str, hint: str, noun: str) -> Found:
        """The symbol whose name consists of exactly these words: "search parallel" is ``search_parallel``."""
        want = set(tokenize(words))
        if len(want) < 2:
            return Found(words)
        ix = _index(self.g.v.id)
        ids = [int(ix.sids[i]) for i in ix.names.made_of(want, ix.postings.number)[:20]]
        hits = sorted(self.g.load(ids).values(), key=lambda s: self.order(s, words, "", hint, noun))
        return Found(words, hits[0], hits[1:4], True, hint) if hits else Found(words)

    # -- places -----------------------------------------------------------------------------
    def files(self, text: str) -> list[File]:
        """Files that a question names, with a folder or an extension."""
        out = []
        for n in re.findall(r"[\w./\-]+\.[A-Za-z]{1,10}\b", text):
            for h in self.g.search_files(n, 3):
                if h["path"].lower() == n.lower() or h["path"].lower().endswith("/" + n.lower().lstrip("./")):
                    out.append(self.g.file(h["path"]))
                    break
        return out

    def folder(self, text: str) -> str:
        """A folder that a question names: "the sansio folder", "crates/ignore"."""
        words = [w.strip("/") for w in re.findall(r"[\w.\-]+(?:/[\w.\-]+)+/?", text)]
        if m := re.search(r"\b([\w.\-]+)/?\s+(?:folder|directory|package|module|crate)\b", text, re.I):
            words.append(m[1])
        if m := re.search(r"\b(?:folder|directory|package|module|crate)\s+(?:called\s+|named\s+)?[`\"']?([\w.\-/]+)", text, re.I):
            words.append(m[1].strip("/"))
        if not words:
            return ""
        folders: dict[str, None] = {}
        for p in self.g.db.scalars(select(File.path).where(File.version_id == self.g.v.id).order_by(File.path).limit(60_000)):
            head = p.rpartition("/")[0]
            while head and head not in folders:
                folders[head] = None
                head = head.rpartition("/")[0]
        for w in words:
            fit = [f for f in folders if f.lower() == w.lower() or f.lower().endswith("/" + w.lower())]
            if fit:
                return min(fit, key=lambda f: (is_secondary(f), f.count("/"), f))
        return ""


def is_code(s: Symbol) -> bool:
    return s.kind not in CONTAINER_KINDS


__all__ = ["Found", "Hit", "Resolver", "is_code"]
