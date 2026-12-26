"""Hybrid retrieval: exact symbols, routes, file names, graph neighbours, keyword ranking and (optionally) embeddings."""

from __future__ import annotations

import re
import threading
from collections import OrderedDict, defaultdict
from dataclasses import dataclass

import numpy as np
from sqlalchemy import or_, select

from ..intel.explain import words
from ..intel.model import FUNCTION_KINDS
from ..models import File, Relationship, Symbol
from ..services import semantic
from ..services.graph import CONTAINER_KINDS, STEPS, NotFound, RepoGraph
from . import wordindex
from .addresses import plain_address
from .question import take_filters
from .vocabulary import spoken, stem
from .wordindex import FOR_TESTS, Index
from .words import EMPTY, GENERIC, NEVER_NAMES, PLAIN, terms, tokenize


@dataclass
class Evidence:
    path: str
    start: int
    end: int
    title: str
    text: str
    why: str
    symbol_id: int | None = None
    id: str = ""

    def cite(self) -> dict:
        return {"id": self.id, "path": self.path, "start": self.start, "end": self.end, "title": self.title, "why": self.why, "symbol_id": self.symbol_id}


MAX_INDEX_BYTES = 150_000_000  # for all versions together


class _Cache:
    """Indexes by version, which never change. Bounded by memory; the one used longest ago leaves first."""

    def __init__(self) -> None:
        self.items: OrderedDict[str, Index] = OrderedDict()
        self.size = 0
        self.lock = threading.Lock()
        self.building: dict[str, threading.Lock] = {}

    def get(self, version_id: str) -> Index:
        with self.lock:
            if version_id in self.items:
                self.items.move_to_end(version_id)
                return self.items[version_id]
            mine = self.building.setdefault(version_id, threading.Lock())
        with mine:  # one thread builds, the others with the same question wait, and other versions are not held up
            with self.lock:
                if version_id in self.items:
                    return self.items[version_id]
            try:
                ix = _build_index(version_id)
                with self.lock:
                    self.items[version_id] = ix
                    self.size += ix.size
                    while self.size > MAX_INDEX_BYTES and len(self.items) > 1:
                        self.size -= self.items.popitem(last=False)[1].size
            finally:
                with self.lock:
                    self.building.pop(version_id, None)
            return ix

    def clear(self) -> None:
        with self.lock:
            self.items.clear()
            self.size = 0


_cache = _Cache()


def _index(version_id: str) -> Index:
    return _cache.get(version_id)


_index.cache_clear = _cache.clear


def _build_index(version_id: str) -> Index:
    """The index that was made during the import, or a new one for versions from before that was done."""
    return wordindex.of_version(version_id)


_QUALIFIER = re.compile(r"\b(?:between|during|before|after|while|within|across|inside|under|without)\s+(?:the|an?|each|every|all|two)?\s*((?:[\w-]+)(?:\s+[\w-]+)?)", re.I)


def qualifiers(question: str) -> set[str]:
    """Words that only narrow the question: in "how are sessions stored between requests", it is not about requests."""
    said = {t for m in _QUALIFIER.finditer(question) for t in tokenize(m[1])} | {stem(w) for w in ("between", "during", "before", "after", "while", "within", "across", "inside", "under", "without")}
    return said if set(terms(question)) - said else set()


def joined(ix: Index, asked: dict[str, str]) -> dict[str, dict[str, float]]:
    """Two words of a question that the repository writes as one: "collect static files" is ``collectstatic``."""
    out: dict[str, dict[str, float]] = {}
    said = list(asked.items())[:8]
    for i, (a, x) in enumerate(said):
        for b, y in said[i + 1:]:
            for one in {x + y, y + x, a + b, b + a, x + b, y + a, a + y, b + x}:
                if (s := stem(one)) in ix.postings:
                    out.setdefault(a, {})[s] = out.setdefault(b, {})[s] = 1.0
    return out


def keyword_search(version_id: str, query: str, k: int = 12) -> list[tuple[int, float]]:
    """BM25, preferring symbols that cover more of the question and whose own name is made of its words."""
    ix = _index(version_id)
    asked = terms(query)
    aside = qualifiers(query)
    also = joined(ix, asked)
    groups = [ix.variants(t) | also.get(t, {}) for t in asked]
    little = 0.12 if sum(t not in GENERIC and t not in aside for t in asked) == 1 else 0.35  # in "CSRF protection" only one word is the subject
    share = [0.4 if t in aside else little if t in EMPTY else 0.35 if t in GENERIC else 1.0 for t in asked]
    if not ix.sids.size:
        return []
    scores = np.zeros(ix.sids.size, np.float32)
    covered = np.zeros(ix.sids.size, np.float32)
    for g, part in zip(groups, share, strict=True):
        best, much = np.zeros_like(scores), np.zeros_like(scores)
        for t, weight in g.items():
            at, s = ix.postings.rows(t)
            s = s * weight
            better = s > best[at]
            best[at[better]], much[at[better]] = s[better], weight
        scores += best * part
        covered += np.minimum(1.0, much * 1.1) * part
    scores *= ix.weights * (0.4 + 0.6 * covered / (sum(share) or 1))
    found = np.flatnonzero(scores)
    if found.size > 1500:  # a name can raise a score by half, so more are looked at than are asked for
        found = found[np.argpartition(-scores[found], 1500)[:1500]]
    close = {x: w * (0.3 if t in GENERIC else 1.0) for t, g in zip(asked, groups, strict=True) for x, w in g.items() if w >= 0.8}
    out = []
    for i in found:
        own = ix.names.row(i)
        named = sum(close.get(t, 0.0) for t in own) / len(own) if own else 0.0
        out.append((int(ix.sids[i]), float(scores[i]) * (1 + 0.5 * named)))
    return sorted(out, key=lambda x: (-x[1], x[0]))[:k]


def subject(g: RepoGraph, question: str) -> dict[str, str]:
    """The words a question is about: neither general words nor the name of the project."""
    ignore = {stem(w) for w in words(g.v.overview.get("name", "")).split()} | GENERIC
    return {t: w for t, w in terms(question).items() if t not in ignore}


_NOUN = r"(?:function|method|class|model|controller|service|middleware|type|struct|interface|variable|constant|symbol|component|hook|macro|trait|enum)"


def _asks_about(question: str, word: str) -> bool:
    """Whether the phrasing uses an ordinary word as the name of something in the code."""
    w = re.escape(word)
    return any(re.search(p, question, re.I) for p in (
        rf"\b(?:the|this)\s+{_NOUN}\s+{w}\b", rf"\b{_NOUN}\s+(?:called|named)\s+{w}\b", rf"\bthe\s+{w}\s+{_NOUN}\b", rf"\b(?:call|open|reach|run|before|after)\s+{w}\W*$", rf"\bwhat\s+does\s+{w}\s+(?:do|return|take|accept|call)\b", rf"\bwhere\s+is\s+{w}\s+(?:called|used|defined|declared|invoked)\b",
        rf"\bwhat\s+(?:is|are)\s+(?:a\s+|an\s+|the\s+)?{w}\W*$", rf"\b(?:who|what)\s+(?:calls|invokes|uses)\s+{w}\W*$", rf"\bcallers\s+of\s+{w}\b", rf"\b(?:calls?|usages?)\s+(?:to|of)\s+{w}\W*$", rf"\b(?:change|modify|edit|rename|delete|remove|refactor)\s+{w}\W*$"))


def find(g: RepoGraph, name: str, limit: int, loose: bool = True) -> list[Symbol]:
    """Symbols by name, the most important first. Exact spelling is answered by an index; any other spelling reads all names."""
    q = select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.name == name, Symbol.kind.not_in(CONTAINER_KINDS))
    rows = list(g.db.scalars(q.order_by(File.is_test, File.importance.desc()).limit(limit)))
    return rows if rows and not loose else g.find(name, limit)


ALIASES = {"js": "javascript", "ts": "typescript", "py": "python", "rs": "rust", "rb": "ruby", "cs": "csharp", "c#": "csharp", "c++": "cpp", "golang": "go", "kt": "kotlin", "sh": "bash", "yml": "yaml", "md": "markdown"}


def _like(t: str) -> str:
    return re.sub(r"([%_\\])", r"\\\1", t)


def _pairs_of(text: str) -> set[tuple[str, str]]:
    """Neighbouring words, as stems. Small words between them do not count, the end of a sentence does."""
    out = set()
    for part in re.split(r"[.!?;:\n]\s", text):
        ts = tokenize(part)
        out |= {(a, b) for a, b in zip(ts, ts[1:], strict=False) if a != b}
    return out


@dataclass
class Hit:
    symbol: Symbol
    why: str
    score: float
    tight: float  # share of the question that its name and the first sentence about it cover
    strong: float  # share of the question that its name, path and documentation cover
    whole: float  # and with its source


class Retriever:
    def __init__(self, graph: RepoGraph):
        self.g = graph

    def evidence_for(self, s: Symbol, why: str, max_lines: int = 60) -> Evidence:
        f = self.g.file_by_id(s.file_id)
        end = min(s.end_line, s.start_line + max_lines - 1)
        return Evidence(f.path, s.start_line, s.end_line, s.name, self.g.lines(f, s.start_line, end) + ("\n… (shortened)" if end < s.end_line else ""), why, s.id)

    def named_symbols(self, question: str) -> list[Symbol]:
        """Symbols the question mentions by their exact name."""
        out: list[Symbol] = []
        quoted = set(re.findall(r"[`'\"“‘]([\w$.]+)(?:\(\))?[`'\"”’]", question))
        first = re.match(r"\W*(\w+)", question)
        for m in re.finditer(r"[A-Za-z_$][\w$]*(?:(?:\.|::|#)[A-Za-z_]\w*)*", question):
            w = m[0]
            owner, _, name = re.sub(r"::|#", ".", w).rpartition(".")
            if len(name) < 2 or owner and _is_file(self.g, w):  # a file name
                continue
            marked = w in quoted or question[m.end():m.end() + 1] == "(" or "_" in name.strip("_") or bool(re.search(r"[a-z][A-Z]", name)) or bool(owner)
            itself = name.lower() == self.g.v.overview.get("name", "").lower()  # the project, not its class of the same name
            typed = name[0].isupper() and bool(re.search(rf"\bthe\s+{re.escape(w)}\s+{_NOUN}\b", question))  # "the User model"
            capital = not itself and name[0].isupper() and not name.isupper() and name.lower() not in PLAIN and len(name) > 3 and not (first and first[1] == w and m.start() == first.start(1))
            asked = name.lower() not in NEVER_NAMES and _asks_about(question, w)
            if not (marked or capital or asked or typed):
                continue
            hits = find(self.g, name, 12, asked and not marked)
            if asked and re.search(rf"\bwhat\s+(?:is|are)\b[\w\s]*\b{re.escape(w)}", question, re.I):  # "what is a blueprint" asks for the type
                hits = [h for h in hits if h.kind not in FUNCTION_KINDS and not self.g.file_by_id(h.file_id).is_test]
                hits.sort(key=lambda h: (h.summary_source != "documentation", -self.g.file_by_id(h.file_id).importance))
            else:
                hits = [h for h in hits if h.name == name] or (hits if marked else [])
            if owner and hits:
                parents = self.g.load(h.parent_id for h in hits)
                inside = [h for h in hits if h.parent_id in parents and parents[h.parent_id].name == owner.rpartition(".")[2] or h.meta.get("owner") == owner]
                hits = inside or hits
            out += hits[:2]
        return list({s.id: s for s in out}.values())

    def ranked(self, question: str, k: int = 10) -> list[tuple[Symbol, str]]:
        """The symbols that fit a question best, with the reason. Filters such as ``lang:go`` in the question are applied."""
        said, filters = take_filters(question)
        return [(h.symbol, h.why) for h in self.search(said or question, k, filters)]

    def search(self, question: str, k: int = 10, filters: dict[str, str] | None = None) -> list[Hit]:
        """Exact names, words, optional embeddings and neighbours give candidates. Their own source then decides the order."""
        question = spoken(question)
        ix, base, why = _index(self.g.v.id), {}, {}
        for rank, s in enumerate(self.named_symbols(question)):
            base[s.id], why[s.id] = 1.6 - 0.05 * rank, "named in the question"
        keyword = keyword_search(self.g.v.id, question, 400 if filters else 40)
        best = keyword[0][1] if keyword else 0
        for sid, score in keyword:
            if score >= 0.3 * best or filters:
                base[sid] = max(base.get(sid, 0), 0) + score / best
                why.setdefault(sid, "matching words")
        for rank, (sid, _) in enumerate(semantic.search(self.g.repo.id, self.g.v.id, question, 20)):
            base[sid] = base.get(sid, 0) + 0.6 * (1 - rank / 20)
            why[sid] = "matching words and meaning" if sid in why else "similar meaning"
        if filters:
            keep = self.passing(filters, list(base) or None)
            base = {i: base.get(i, 0.1) for i in keep}
            why |= {i: "fits the filter" for i in keep if i not in why}
        else:
            self._neighbours(ix, base, why, {x for t in terms(question) for x in ix.variants(t)})
        first = sorted(base, key=lambda i: -base[i])[:max(30, k)]
        rows = self.g.load(first)
        asked = self.weights(question)
        pairs, testing = _pairs_of(question), bool(re.search(r"\btest", question, re.I))
        hits = []
        for i in first:
            if i not in rows:
                continue
            s = rows[i]
            tight, strong, whole = self.cover(asked, s) if asked else (1.0, 1.0, 1.0)
            score = base[i] * (0.45 + 0.35 * whole + 0.35 * strong + 0.3 * tight)
            if pairs:  # "a Python file" in the documentation says more than "Python" and "file" somewhere in it
                score *= 1 + 0.35 * len(pairs & _pairs_of(f"{s.name} . {s.doc[:900]}")) / len(pairs)
            own = {*tokenize(s.name)}
            score *= 1 + 0.3 * sum(w for t, w in asked.items() if own & ix.variants(t).keys()) / (sum(asked.values()) or 1)
            if why[i] != "named in the question":
                score *= (1.08 if s.summary_source == "documentation" else 1.0) * (0.85 if s.name.startswith("_") else 1.0) * (0.7 if not testing and FOR_TESTS.search(self.g.file_by_id(s.file_id).path) else 1.0)
            hits.append(Hit(s, why[i], score, tight, strong, whole))
        hits.sort(key=lambda h: -h.score)
        seen: dict[str, int] = {}
        for h in hits:  # ten methods called validate are one answer, not ten
            n = seen[h.symbol.name] = seen.get(h.symbol.name, 0) + 1
            h.score *= 0.8 ** (n - 1) if h.why != "named in the question" else 1.0
        return sorted(hits, key=lambda h: -h.score)[:k]

    def _neighbours(self, ix: Index, base: dict[int, float], why: dict[int, str], asked: set[str]) -> None:
        """What the best hits call or are called by is often the rest of the answer."""
        seeds = sorted(base, key=lambda i: -base[i])[:6]
        if not seeds:
            return
        near: dict[int, float] = defaultdict(float)
        for e in self.g.edges(or_(Relationship.src_symbol_id.in_(seeds), Relationship.dst_symbol_id.in_(seeds)), Relationship.kind.in_(STEPS), Relationship.confidence >= 0.8, limit=200):
            a, b = (e.src_symbol_id, e.dst_symbol_id) if e.src_symbol_id in seeds else (e.dst_symbol_id, e.src_symbol_id)
            if b and b != a and e.provenance != "passed as a value":
                near[b] = max(near[b], base[a] * 0.35)
        for i, x in near.items():
            if i in base:
                if why[i] == "matching words" and not ix.names.get(i, frozenset()) & asked:
                    why[i] = "connected to a match"  # its own name says nothing about the question, its place does
                base[i] += x * 0.5
            elif ix.prior.get(i, 0) >= 0.8:
                base[i], why[i] = x, "connected to a match"

    def weights(self, question: str) -> dict[str, float]:
        """The words of a question with their weight: rare words count most, general ones little."""
        ix, aside = _index(self.g.v.id), qualifiers(question)
        own = {stem(w) for w in words(self.g.v.overview.get("name", "")).split()}
        asked = terms(question)
        little = 0.12 if sum(t not in GENERIC and t not in aside for t in asked) == 1 else 0.3
        return {t: ix.weight(t) * (0.3 if t in aside else little if t in EMPTY else 0.3 if t in GENERIC else 0.1 if t in own else 1.0) for t in asked}

    def cover(self, asked: dict[str, float], s: Symbol) -> tuple[float, float, float]:
        """Shares of the asked words: in the name and first sentence, in all documentation and the path as well, and with the source."""
        ix, f = _index(self.g.v.id), self.g.file_by_id(s.file_id)
        also = joined(ix, {t: t for t in asked})
        owner = self.g.load([s.parent_id]).get(s.parent_id) if s.parent_id else None
        said = {*tokenize(f"{s.name} {owner.name if owner else ''} {f.path} {s.doc[:1500]} {s.signature[:300]}")}
        body = set(tokenize(self.g.lines(f, s.start_line, min(s.end_line, s.start_line + 150)))) if s.kind in FUNCTION_KINDS or s.end_line - s.start_line < 60 else set()
        lead = {*tokenize(f"{s.name} {owner.name if owner else ''} {re.split(r'(?<=[.!?])\s', s.doc[:500])[0]}")}
        total = sum(asked.values()) or 1.0
        tight = strong = whole = 0.0
        for t, w in asked.items():
            best_said = max((x for v, x in (ix.variants(t) | also.get(t, {})).items() if v in said), default=0.0)
            tight += w * max((x for v, x in (ix.variants(t) | also.get(t, {})).items() if v in lead), default=0.0)
            best_body = max((x for v, x in ix.variants(t).items() if v in body), default=0.0)
            strong += w * best_said
            whole += w * max(best_said, 0.8 * best_body)
        return tight / total, strong / total, whole / total

    def passing(self, filters: dict[str, str], ids: list[int] | None = None, limit: int = 400) -> list[int]:
        """Symbols that satisfy all filters. When none of the given ones does, any symbol of the version may."""
        q = select(Symbol.id).join(File, File.id == Symbol.file_id).where(Symbol.version_id == self.g.v.id, Symbol.kind.not_in(CONTAINER_KINDS))
        if x := filters.get("lang"):
            q = q.where(File.language == ALIASES.get(x.lower(), x.lower()))
        if x := filters.get("path"):
            q = q.where(File.path.ilike(f"%{_like(x)}%", escape="\\"))
        if x := filters.get("name"):
            q = q.where(Symbol.name.ilike(f"%{_like(x)}%", escape="\\"))
        if x := filters.get("kind"):
            q = q.where(Symbol.kind.in_(FUNCTION_KINDS if x.lower() in ("function", "functions") else [x.lower()]))
        if x := filters.get("test"):
            q = q.where(File.is_test.is_(x.lower() in ("yes", "true", "only", "1")))
        for key, mine, other in (("calls", Relationship.src_symbol_id, Relationship.dst_symbol_id), ("calledby", Relationship.dst_symbol_id, Relationship.src_symbol_id)):
            if x := filters.get(key):
                named = select(Symbol.id).where(Symbol.version_id == self.g.v.id, Symbol.name == x)
                q = q.where(Symbol.id.in_(select(mine).where(Relationship.version_id == self.g.v.id, Relationship.kind.in_(STEPS), other.in_(named))))
        q = q.order_by(File.is_test, File.importance.desc(), Symbol.id).limit(limit)
        for start in range(0, len(ids or []), 500):
            if found := list(self.g.db.scalars(q.where(Symbol.id.in_(ids[start:start + 500])))):
                return found
        return list(self.g.db.scalars(q))

    def gather(self, question: str, selection: dict | None = None, budget: int = 26_000) -> list[Evidence]:
        """Collect evidence, strongest kind first, within a character budget."""
        out: list[Evidence] = []
        seen: set[tuple[str, int, int]] = set()
        used = 0

        def add(e: Evidence) -> None:
            nonlocal used
            if any(p == e.path and a <= e.start and b >= e.end for p, a, b in seen) or used + len(e.text) > budget or len(out) >= 18:
                return
            seen.add((e.path, e.start, e.end))
            used += len(e.text)
            e.id = f"E{len(out) + 1}"
            out.append(e)

        anchors: list[Symbol] = []
        if selection:
            try:
                f = self.g.file(selection["path"])
                a, b = selection["start"], selection["end"]
                add(Evidence(f.path, a, b, f"{f.path.rsplit('/', 1)[-1]} (your selection)", self.g.lines(f, a, min(b, a + 120)), "currently selected"))
                anchors += self.g.enclosing(f, a, b)[:1]
            except NotFound:
                pass
        for s in self.named_symbols(question):
            add(self.evidence_for(s, "named in the question"))
            anchors.append(s)
        for m in re.findall(r"(?:\b(GET|POST|PUT|PATCH|DELETE)\s+)?(/[\w/{}\-:.]+)", question):
            for ep in self.g.endpoints_of():
                if m[1].rstrip("/") in ep.path and (not m[0] or ep.method == m[0]) and ep.symbol_id:
                    s = self.g.symbol(ep.symbol_id)
                    add(self.evidence_for(s, f"handles {plain_address(ep)}"))
                    anchors.append(s)
        for name in re.findall(r"[\w./-]+\.\w{1,5}\b", question):
            for hit in self.g.search_files(name, 2):
                f = self.g.file(hit["path"])
                add(Evidence(f.path, 1, f.lines, f.path, self.g.lines(f, 1, 120), "file named in the question"))
        ranked = self.ranked(question)
        for s, why in ranked[:6]:
            add(self.evidence_for(s, why, 45))
        for s in (anchors or [s for s, _ in ranked[:2]])[:3]:
            near = [*self.g.callees(s)[:6], *self.g.callers(s)[:5]]
            _load(self.g, near)
            for e in near:
                other = e.dst_symbol_id if e.src_symbol_id == s.id else e.src_symbol_id
                if other and other != s.id:
                    o = self.g.symbol(other)
                    if not self.g.file_by_id(o.file_id).is_test:
                        add(self.evidence_for(o, f"{'used by' if e.src_symbol_id == s.id else 'uses'} {s.name}", 40))
        for s, why in ranked[6:]:
            add(self.evidence_for(s, why, 30))
        return out


def _is_file(g: RepoGraph, name: str) -> bool:
    """Whether something with a dot in it is the name of a file here, and not a member such as ``res.send``."""
    return any(f["path"].lower().endswith(name.lower()) for f in g.search_files(name, 3))


def _load(g: RepoGraph, edges: list[Relationship]) -> None:
    g.load(i for e in edges for i in (e.src_symbol_id, e.dst_symbol_id))


def request_links(g: RepoGraph) -> list[Relationship]:
    return g.edges(Relationship.kind == "requests")


__all__ = ["FUNCTION_KINDS", "Evidence", "Retriever", "keyword_search", "request_links", "stem", "subject", "terms", "tokenize"]
