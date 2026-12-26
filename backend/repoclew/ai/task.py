"""What every kind of answer works with: the question, the graph, the text so far, and the search for what a question without names is about."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import File, Relationship, Symbol
from ..services.graph import RepoGraph
from . import absence, traverse
from .compose import Answer, code, join, path_code
from .notes import written_about
from .question import Clause, Question
from .resolve import Found, Resolver
from .retrieval import Hit, Retriever, _index, subject, terms, tokenize

TYPE_KINDS = {"class", "struct", "interface", "trait", "enum", "type", "record", "table", "union", "protocol", "module", "object"}


ENOUGH = 0.5  # share of the question's words that the best match has to cover


@dataclass
class Task:
    """Everything a handler needs, and what it reports back about how it worked."""

    g: RepoGraph
    a: Answer
    r: Retriever
    q: Question
    c: Clause
    resolver: Resolver
    found: list[Found] = field(default_factory=list)  # symbols named in the clause, in order
    before: Symbol | None = None  # what the conversation or the selection was about
    files: list[File] = field(default_factory=list)
    folder: str = ""
    settings: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    listed: bool = False  # another part of the question asks who uses it, so that is not said twice

    @property
    def target(self) -> Symbol | None:
        return self.found[0].symbol if self.found else None

    @property
    def beginner(self) -> bool:
        return self.q.beginner

    def did(self, step: str) -> None:
        self.steps.append(step)

    def lacks(self, what: str) -> None:
        self.missing.append(what)

    def ref(self, s: Symbol) -> dict:
        return self.g.ref(s)

    def path(self, s: Symbol) -> str:
        return self.g.file_by_id(s.file_id).path

    def is_test(self, s: Symbol) -> bool:
        return self.g.in_test(s)


# "How does a line get matched": a verb that only carries the sentence, not a function called "get"
_LOOSE = re.compile(r"(?<![.`'\"\w])\b(?:gets?|got|goes|comes?|takes?|happens?|until|till|step by step|end up)\b(?![\w(`'\"]|\.\w)(?! (?:method|function|command|request|route|endpoint|handler))", re.I)


def look(t: Task, words: str = "", k: int = 12, tests: bool = False) -> list[Hit]:
    """The best matches outside the tests, the most telling first."""
    text = words or _LOOSE.sub(" ", t.c.text)
    if not terms(text):
        text = t.c.text
    t.did(f"Searched names, documentation and source for {join([code(w) for w in list(terms(text).values())[:6]]) or 'the words of the question'}")
    hits = t.r.search(text, k * 2, t.q.filters)
    ix = _index(t.g.v.id)
    hits = [h for h in hits if (tests or t.q.filters or not t.is_test(h.symbol) and ix.prior.get(h.symbol.id, 1.0) > 0.35) and h.symbol.kind not in ("variable", "impl", "import")]
    main = [h for h in hits if not is_secondary(t.path(h.symbol))]
    if main and hits and main[0].score >= 0.5 * hits[0].score and max(main[0].strong, main[0].whole) >= ENOUGH:
        hits = main
    return hits[:k]


def decline(t: Task, words: str = "", hits: list[Hit] | None = None) -> bool:
    """Say what is missing when the program has nothing about the subject. True when that was the answer."""
    g, a, text = t.g, t.a, words or t.c.text
    best = max((max(h.strong, h.whole) for h in hits or []), default=0.0)
    cap = absence.capability_of(text)
    present = False
    if cap is not None and best < 0.75:
        tr = absence.traces(g, cap)
        present = bool(tr.code)
        t.did(f"Searched all source text and file names for traces of {cap.name}")
        if not tr.code and not tr.files and tr.complete:
            nothing(t, f"Nothing in this repository matches {cap.name.removeprefix('a ').removeprefix('an ')}: no sign of {cap.looked} was found.",
                     cap.name, f"The search covered the names of all files and all stored source text for {join([code(x) for x in cap.traces[:6]], 'or')}.", tr.elsewhere)
            return True
    lost, share = absence.gaps(g, text, present)
    if lost and (share >= 0.45 or best < ENOUGH and share >= 0.3 or any(len(terms(x.word)) > 1 for x in lost)):
        t.did("Searched all source text for the words that no name or documentation contains")
        names = join([f"“{x.word}”" for x in lost[:4]])
        if cap is not None and not present:
            t.lacks(cap.name)
            a.say(f"No code that deals with {cap.name} was found.")
        elif cap is not None:
            t.lacks(cap.name)
            a.say(f"Nothing that clearly deals with {cap.name} was found.")
        mentions = [m for x in lost for m in x.mentions]
        if mentions:
            nothing(t, f"The program itself has nothing about {names}: {'that word appears' if len(lost) == 1 else 'these words appear'} only in {'documentation and tests' if any(m.test for m in mentions) and any(m.prose for m in mentions) else 'tests' if all(m.test for m in mentions) else 'documentation'}.", names, "", mentions)
        else:
            nothing(t, f"Nothing in this repository matches {names}, so this question cannot be answered from its code.", names, "The search covered the names of files, functions and types, their documentation, and all stored source text.", [])
        return True
    own = subject(g, text)
    ix = _index(g.v.id)
    named = any({x for w in own for x, much in ix.variants(w).items() if much >= 0.7} & set(tokenize(h.symbol.name)) for h in (hits or [])[:3])
    if not hits or best < 0.3 and not lost and not present and not named:
        subject_ = join([f"“{w}”" for w in list(subject(g, text).values())[:4]])
        nothing(t, f"No function, type or file was found that deals with {subject_ or 'this'}.", subject_ or text, "", [])
        if hits and _in_text(t, own):
            t.missing.clear()  # there is an answer, only no function that carries it
        elif hits:
            a.say("The words are used here and there, but nothing brings them together. Naming a file, a function or an address such as `/api/orders` would help.")
        return True
    if lost:
        names = join([f"“{x.word}”" for x in lost])
        t.lacks(names.replace("“", "").replace("”", ""))
        a.say(f"{names} {'does' if len(lost) == 1 else 'do'} not appear in the program, so that part has no answer here.")
    return False


def _in_text(t: Task, own: dict[str, str]) -> bool:
    """Lines of the program where the words of the question come together, when no function is named or described that way."""
    ix = _index(t.g.v.id)
    rare = sorted(own, key=lambda w: -ix.weight(w))[:3]
    found: dict[tuple[str, int], tuple[int, traverse.Place]] = {}
    for w in rare:
        for p in traverse.places(t.g, own[w], rf"(?<![A-Za-z]){re.escape(own[w])}", 120, case=False)[0]:
            if p.test or p.prose or is_secondary(p.path) or absence.beside(p.path):
                continue
            f = t.g.file(p.path)
            near = set(tokenize(t.g.lines(f, max(1, p.line - 6), p.line + 2)))
            n = len(own.keys() & near)
            if n >= 2 and not any(q == p.path and abs(k - p.line) < 9 for q, k in found):
                found[(p.path, p.line)] = (n, p)
    best = sorted(found.values(), key=lambda x: -x[0])[:5]
    if best:
        t.a.say("These lines of the program use several of the words together, so they are a place to start:")
        t.a.rows([f"{path_code(p.path)}, line {p.line}{f', in {t.a.sym(p.symbol)}' if p.symbol is not None else ''}: {code(p.text, 100)} {t.a.at(p.path, p.line)}" for _, p in best])
    return bool(best)


def nothing(t: Task, said: str, what: str, how: str, mentions: list[traverse.Place]) -> None:
    t.lacks(re.sub("[“”]", "", what))
    t.a.say(said + (f" {how}" if how else ""))
    if t.c.intent == "why" and subject(t.g, t.c.text):
        t.a.say("The question takes something for granted that the source does not show.")
    seen: dict[str, traverse.Place] = {}
    for m in mentions:
        if not re.search(r"\.lock$|lock\.json$", m.path):
            seen.setdefault(m.path, m)
    if seen:
        t.a.say(f"The word is mentioned in {join([f'{path_code(m.path)}, line {m.line} {t.a.at(m.path, m.line)}' for m in list(seen.values())[:3]])}{f' and {len(seen) - 3} more places' if len(seen) > 3 else ''}, which is not the program itself.")


def _slight(t: Task, s: Symbol) -> bool:
    """A setter or a function that only passes on: true to the words, but not where the work is done."""
    if s.kind not in FUNCTION_KINDS:
        return False
    first = written_about(t.g, s)[2] if s.doc else s.start_line
    return s.end_line - max(s.start_line, first if first <= s.end_line else s.start_line) <= 4


def variants_of(t: Task, hits: list[Hit]) -> tuple[Symbol, list[Symbol]] | None:
    """(common base, types built on it) when most of the best matches are variants of one thing."""
    types = [h.symbol for h in hits[:6] if h.symbol.kind in TYPE_KINDS]
    if len(types) < 3:
        return None
    rows = t.g.edges(Relationship.src_symbol_id.in_([s.id for s in types]), Relationship.kind.in_(("inherits", "implements")), Relationship.dst_symbol_id.is_not(None), limit=100)
    by: dict[int, set[int]] = {}
    for e in rows:
        by.setdefault(e.dst_symbol_id, set()).add(e.src_symbol_id)
    base, kids = max(by.items(), key=lambda x: len(x[1]), default=(0, set()))
    return (t.g.symbol(base), [s for s in types if s.id in kids]) if len(kids) >= 3 else None


def lead_of(t: Task, hits: list[Hit]) -> Hit:
    """The match that answers best: of several that fit nearly as well, the one that uses the others."""
    one = len(subject(t.g, t.c.text)) <= 1  # "how does caching work": many things carry the word, the one with the most substance explains it
    top = [h for h in hits[: 12 if one else 6] if h.score >= (0.5 if one else 0.72) * hits[0].score and h.strong >= hits[0].strong - 0.1]
    if len(top) < 2:
        return hits[0]
    ids = {h.symbol.id for h in hits[:8]}
    used: dict[int, int] = {}
    for h in top:
        if h.symbol.kind in FUNCTION_KINDS:
            used[h.symbol.id] = len({e.dst_symbol_id for e in t.g.callees(h.symbol)} & ids)

    def weight(s: Symbol) -> float:  # a setter that calls nothing only stores the choice; the work is done elsewhere
        return 1.0 if not _slight(t, s) else 0.8 if t.g.callees(s) else 0.6

    return max(top, key=lambda h: h.score * (1 + 0.12 * min(3, used.get(h.symbol.id, 0))) * weight(h.symbol) * (1 + (0.3 if one else 0.05) * math.log10(1 + h.symbol.end_line - h.symbol.start_line)))
