"""From a question to a checked answer, without any language model.

understand (question.py) → resolve (resolve.py) → walk the graph (traverse.py, runs.py) → compose (answers.py) → check (compose.py)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from ..intel.languages import detect
from ..models import Symbol
from ..services.graph import NotFound, RepoGraph
from . import data_answers
from .answers import HANDLERS
from .change_answers import FAILS
from .compose import Answer, code, finish, join, path_code
from .question import HEADER, Clause, Question, read_clause, settings_in, understand
from .resolve import Found, Resolver
from .retrieval import Retriever, subject, terms, tokenize
from .task import Task

WHOLE = {"overview", "architecture", "history", "judgement", "license", "dependencies", "languages", "tests", "instructions", "connect"}


@dataclass
class Reply:
    text: str
    citations: list[dict]
    plan: dict


def _remembered(g: RepoGraph, selection: dict | None, previous: list[dict]) -> Symbol | None:
    """What "it" can mean: the selected code first, then the first symbol of the answer before."""
    if selection:
        try:
            around = g.enclosing(g.file(selection["path"]), selection["start"], selection["end"])
        except NotFound:
            around = []
        if around:
            return around[0]
    sid = next((c.get("symbol_id") for c in previous if c.get("symbol_id")), None)
    return g.load([sid]).get(sid)


def _continued(q: Question, asked: list[str]) -> Question:
    """ "And from_object?" asks the question before again, about something else."""
    first = q.clauses[0]
    if not asked or not re.match(r"\W*(?:and|what about|how about|or)\b", first.text, re.I) or first.intent not in ("topic", "what", "how"):
        return q
    rest = re.sub(r"^\W*(?:and|or)?\s*(?:what about|how about)?\s*", "", first.text, flags=re.I)
    if len(rest.split()) > 4:
        return q
    return replace(q, clauses=(replace(first, intent=understand(asked[-1]).clauses[0].intent, text=rest, about=()), *q.clauses[1:]))


def _named(r: Retriever, text: str) -> list[Found]:
    """Symbols that the text names, each with other definitions of the same name."""
    out: dict[str, Found] = {}
    for s in r.named_symbols(text):
        if s.name in out:
            out[s.name].others.append(s)
        else:
            out[s.name] = Found(s.name, s, [], True)
    for f in out.values():
        _by_owner(r, f, text)
    return list(out.values())


def _by_owner(r: Retriever, f: Found, text: str) -> None:
    """ "save() on a model" means the save of Model, although other types have one that more code uses."""
    g, rest = r.g, set(terms(text)) - set(tokenize(f.symbol.name))
    if not rest or not f.others:
        return
    same = [s for s in g.find(f.symbol.name, 40) if s.name == f.symbol.name and s.parent_id and not g.file_by_id(s.file_id).is_test]
    owners = g.load(s.parent_id for s in same)

    def fit(s: Symbol) -> float:
        own = set(tokenize(owners[s.parent_id].name)) if s.parent_id in owners else set()
        return len(own & rest) / len(own) if own else 0.0

    best = max(same, key=fit, default=None)
    if best is not None and fit(best) > fit(f.symbol) and fit(best) >= 0.5:
        f.others = [f.symbol, *(s for s in f.others if s.id != best.id)]
        f.symbol = best


def absent_files(q: str) -> list[str]:
    """Names in the question that can only be files: with a folder or a known extension."""
    names = [n.strip("./") for n in re.findall(r"[\w./-]+\.[A-Za-z]{1,5}\b", q)]
    return [n for n in names if n.lower() not in ("node.js", "next.js", "vue.js", "react.js", "express.js", "asp.net") and ("/" in n and not n.startswith("http") or n[:1].islower() and detect(n, b"") is not None)][:3]


def _no_file(t: Task, absent: list[str]) -> None:
    a, g = t.a, t.g
    a.say(f"There is no file called {join([code(n) for n in absent])} in this repository.")
    t.missing += absent
    near = [h["path"] for n in absent for h in g.search_files(re.split(r"[/.]", n.rsplit("/", 1)[-1])[0], 3)]
    if near:
        a.say("These have a similar name:")
        a.rows([f"{path_code(p)} {a.cite(p, 1, 20, p)}" for p in dict.fromkeys(near[:5])])


def _prepare(g: RepoGraph, a: Answer, r: Retriever, q: Question, c: Clause, before: Symbol | None) -> Task:
    t = Task(g, a, r, q, c, Resolver(g, r), before=before)
    t.settings = settings_in(c.text)
    t.files = t.resolver.files(c.text)
    if c.intent not in ("path", "compare", "listing"):
        t.found = _named(r, c.text)
        if t.settings and any(f.symbol.name in t.settings and f.symbol.kind in ("variable", "key") for f in t.found):
            t.found = [f for f in t.found if f.symbol.name not in t.settings]
        t.found = [f for f in t.found if f.symbol.name.upper() not in t.settings or f.symbol.name in c.text]  # DATABASE_URL is not the function database_url
        if not t.found and (called := re.findall(r"\b([A-Za-z_]\w+)\(\)", c.text)):
            t.found = [f for f in map(t.resolver.named, called) if f.symbol is not None][:2]
        if not t.found and not t.settings and (said := re.findall(r"`([A-Za-z_]\w*)`|\bthe\s+([A-Za-z_]\w*)\s+(?:object|variable|global|constant)\b|\b([A-Za-z]\w*_\w+)\b", c.text)):
            t.found = [Found(n, rows[0], rows[1:3], True) for n in (x or y or z for x, y, z in said) if (rows := t.resolver.variable(n))][:1]
        if not t.found and not t.files and c.intent in ("what", "why", "where", "how", "callers"):
            t.folder = t.resolver.folder(c.text)
    if not t.found and not t.files and not t.folder and not t.settings and before is not None and _means_before(g, c):
        t.found = [Found(before.name, before, [], True)]
    return t


def _means_before(g: RepoGraph, c: Clause) -> bool:
    """Whether "it" is what the conversation was about, and not the project."""
    if not c.refers or c.intent in WHOLE | {"start", "settings", "stored", "endpoints", "list", "versions"}:
        return False
    own = {t for t in subject(g, c.text)}
    return len(own) <= 1 or c.intent in ("callers", "callees", "impact")


def respond(g: RepoGraph, question: str, selection: dict | None = None, previous: list[dict] | None = None, asked: list[str] | None = None) -> Reply:
    """Answer a question from the graph. ``asked`` are the earlier questions of the conversation."""
    a, r = Answer(g), Retriever(g)
    q = _continued(understand(question), asked or [])
    before = _remembered(g, selection, previous or [])
    tasks: list[Task] = []
    for c in q.clauses[:3]:
        if c.intent in ("what", "flow", "topic", "list", "how", "where") and re.search(r"\bwhat if\b|\bwhat happens\b.*\b(?:if|when|after)\b|\b(?:which|what) (?:errors?|exceptions?)\b|\bhow (?:can|does|could)\b.*\bfail\b", c.text, re.I) and FAILS.search(c.text):
            c = replace(c, intent="failure")
        t = _prepare(g, a, r, q, c, before)
        t.listed = c.intent != "callers" and any(x.intent == "callers" for x in q.clauses)
        if t.found and c.intent in WHOLE - {"license", "history", "judgement"} and not re.search(r"\b(?:project|repo\w*|app|codebase|architecture)\b", c.text, re.I):
            c = t.c = replace(c, intent="what")
        if (header := HEADER.search(c.text)) and not t.found and not t.files and c.intent in ("where", "callers", "changes", "how", "what", "topic"):
            data_answers.literal(t, header[0])
            tasks.append(t)
            continue
        if (status := re.search(r"\b[1-5]\d\d\b", c.text)) and not t.found and not t.files and not subject(g, re.sub(r"\b(?:status|code|error|page|response|return\w*|answer\w*|sent|send)\b", " ", c.text)):
            data_answers.literal(t, status[0])
            tasks.append(t)
            continue
        if (inner := re.search(r"\b(?:app|application|req|request|res|response|ctx|context|config|settings|self|this|session|window|process)\.([a-z]\w{3,})\b", c.text)) and c.intent in ("what", "where", "how", "topic", "callers", "changes", "stored", "why") and not t.found and not t.files and not t.settings:
            data_answers.literal(t, f".{inner[1]}")
            tasks.append(t)
            continue
        if t.files and not t.found and c.intent in ("stored", "list", "topic", "how", "where", "endpoints", "tests", "settings", "changes"):
            c = t.c = replace(c, intent="what")  # "what does models.py contain" is about that file
        absent = [] if t.files or t.found or t.settings or c.intent in ("path", "compare", "listing") else [n for n in absent_files(c.text) if t.resolver.named(n).symbol is None or "/" in n]
        if absent:
            _no_file(t, absent)
        else:
            HANDLERS[c.intent](t)
        tasks.append(t)
        before = t.target or before
    text, cites, dropped = finish(a)
    return Reply(text, cites, _plan(g, tasks, cites, dropped))


def _plan(g: RepoGraph, tasks: list[Task], cites: list[dict], dropped: int) -> dict:
    """What was understood, what it was taken to be about, how it was looked for and what was not found."""
    about: dict[int, dict] = {}
    for t in tasks:
        for f in t.found:
            if f.symbol is not None:
                about.setdefault(f.symbol.id, g.ref(f.symbol))
    if not about and not any(t.missing for t in tasks):
        sid = next((c["symbol_id"] for c in cites if c.get("symbol_id")), None)
        if sid:
            about[sid] = g.ref(g.symbol(sid))
    steps = [s for t in tasks for s in t.steps]
    if dropped:
        steps.append(f"Took out {dropped} statement{'s' if dropped != 1 else ''} whose cited lines do not contain what they were cited for")
    return {"intent": " and ".join(dict.fromkeys(t.c.intent for t in tasks)), "about": list(about.values())[:6], "steps": list(dict.fromkeys(steps)), "missing": list(dict.fromkeys(m for t in tasks for m in t.missing))}


__all__ = ["Reply", "absent_files", "read_clause", "respond", "terms"]
