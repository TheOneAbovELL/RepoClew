"""Answers that are lists: endpoints, types that build on another, and things of one kind."""

from __future__ import annotations

import re

from sqlalchemy import select

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import File, Symbol
from ..services.graph import BLIND, how_sure
from . import absence, subject_answers, traverse
from .addresses import address, reasons
from .compose import code, count, join, path_code, prose
from .resolve import Found
from .retrieval import GENERIC, _index, subject, tokenize
from .task import TYPE_KINDS, Task, decline, look


def endpoints(t: Task) -> None:
    g, a = t.g, t.a
    eps = g.endpoints_of()
    t.did("Read all recognised endpoints")
    if not eps:
        a.say("No HTTP endpoint was recognised in this repository. A route that is put together while the program runs would not show here.")
        t.lacks("an HTTP endpoint (API)")
        return
    about = {x: w for x, w in subject(g, t.c.text).items() if x not in {"endpoint", "rout", "url", "api", "http", "rest", "exist", "address", "list", "web"} and x not in GENERIC}
    fit = [e for e in eps if about and set(about) & {*tokenize(f"{e.path} {e.handler} {g.file_by_id(e.file_id).path.rsplit('/', 1)[-1]}")}]
    scope = f" about {join([f'“{w}”' for w in about.values()])}" if fit else ""
    if fit:
        eps = fit
    elif about and re.search(r"\bfor\b|\babout\b|\bto\b", t.c.text):
        a.say(f"No endpoint mentions {join([f'“{w}”' for w in about.values()])} in its address or handler. These are all of them.")
    main = [e for e in eps if not is_secondary(g.file_by_id(e.file_id).path)]
    aside = len(eps) - len(main)
    n = len(eps)
    where_ = " All of them are in examples or documentation, not in the program itself." if not main else f" {count(aside, 'of them is', 'of them are')} in examples." if aside else ""
    a.say(f"There {'is' if n == 1 else 'are'} {count(n, 'endpoint')}{scope}{', the first 30 are' if n > 30 else ''}:{'' if not where_ else where_}")
    a.rows([f"{address(e)}, handled by {code(e.handler)} {a.cite(g.file_by_id(e.file_id).path, e.line, e.line + 8, e.path, '', e.symbol_id)}{a.which(g.symbol(e.symbol_id)) if e.symbol_id and n <= 20 else ''}" for e in eps[:30]])
    a.say(reasons(eps[:30]))


def listing(t: Task) -> None:
    """Types that build on, or implement, a type."""
    g, a = t.g, t.a
    base = t.resolver.phrase(t.c.about[0]) if t.c.about else Found("")
    if base.symbol is None or base.symbol.kind in FUNCTION_KINDS:
        rows = _bases_outside(t, base.phrase)
        if not rows and base.phrase[:1].islower():  # "which files implement discounts" asks where something is done
            return subject_answers.topic(t, where=True)
        if not rows:
            t.lacks(base.phrase)
            a.say(f"No type called “{prose(base.phrase)}” was found in this repository, and nothing that builds on one.")
        return
    s = base.symbol
    t.found = [base]
    down = traverse.derived(g, s)
    t.did(f"Read all types that build on {code(s.name)}, directly and through others")
    rows = [(g.symbol(e.src_symbol_id), d, e) for e, d in down]
    names: dict[str, tuple] = {}
    for x, d, e in sorted(rows, key=lambda r: (r[1], t.is_test(r[0]), is_secondary(t.path(r[0])), t.path(r[0]))):
        names.setdefault((x.name, x.file_id), (x, d, e))
    main = [r for r in names.values() if not t.is_test(r[0])]
    tests = len(names) - len(main)
    verb = "implement" if t.c.relation == "implements" else "build on"
    if not main:
        a.say(f"No type that {verb}s {a.sym(s)} was found{f' outside {count(tests, 'test type')}' if tests else ''}. {BLIND}")
        return
    near = [r for r in main if r[1] == 1]
    a.say(f"{count(len(near), 'type')} {verb}{'s' if len(near) == 1 else ''} {a.sym(s)} directly{f', and {len(main) - len(near)} more through {'it' if len(near) == 1 else 'them'}' if len(main) > len(near) else ''}:")
    a.rows([f"{a.sym(x if x.kind != 'impl' else (t.resolver.named(x.name).symbol or x))}{a.which(x)}, in {path_code(t.path(x))}" + (f" (through {code(g.symbol(e.dst_symbol_id).name)})" if d > 1 else "") + ("" if how_sure(e.confidence) == "verified" else " (inferred)") for x, d, e in main[:20]])
    if tests:
        a.say(f"{tests} more {'is' if tests == 1 else 'are'} in tests.")


def _bases_outside(t: Task, name: str) -> bool:
    """Types that name a base which is defined outside this repository."""
    g, a = t.g, t.a
    last = re.split(r"[.\s:]", name.strip())[-1]
    if len(last) < 3:
        return False
    rows = g.db.execute(select(Symbol.id, Symbol.bases).where(Symbol.version_id == g.v.id, Symbol.kind.in_(TYPE_KINDS)).limit(60_000))
    ids = [i for i, bases in rows if any(re.sub(r"[<\[(].*", "", str(b)).rsplit(".", 1)[-1].lower() == last.lower() for b in bases or [])]
    found = sorted((s for s in g.load(ids[:400]).values() if not t.is_test(s)), key=lambda s: (is_secondary(t.path(s)), t.path(s)))
    if not found:
        return False
    a.say(f"{code(last)} is not defined in this repository, but {count(len(found), 'type')} build{'s' if len(found) == 1 else ''} on it:")
    a.rows([f"{a.sym(s)}{a.which(s)}, in {path_code(t.path(s))}" for s in found[:20]])
    return True


_LIST_WORDS = {"which", "what", "list", "there", "defin", "hav", "exist", "offer", "provid", "support", "us", "availabl", "kind", "typ", "render", "renderer", "can", "it", "command", "lin"}


def stem_of(folder_: str) -> str:
    return next(iter(tokenize(folder_.rsplit("/", 1)[-1])), "")


def list_things(t: Task) -> None:
    """ "Which signals does it define?": things of one kind, found by what their names, bases, decorators and files have in common."""
    g, a = t.g, t.a
    m = re.search(r"\b(?:which|list|show|what)\b(?:\s+(?:me|all|the|of|are|kinds?|types?|sorts?|different))*\s+((?:[\w\-]+\s+){0,3}?[\w\-]+?)\s*(?:\b(?:does|do|are|is|can|has|have|exist|that|in|for|will|could|did|get|gets)\b|\W*$)", t.c.text, re.I)
    phrase = m[1] if m else t.c.text
    want = list(dict.fromkeys(tokenize(phrase)))
    want = [w for w in want if w not in GENERIC] or want
    t.did(f"Looked for things that have {code(phrase)} in their name, base type, decorator or file")
    if not want:
        return subject_answers.topic(t)
    ix = _index(g.v.id)
    near = [{x for x, much in ix.variants(w).items() if much >= 0.8} for w in want]
    rows = g.db.execute(select(Symbol.id, Symbol.name, Symbol.kind, Symbol.bases, Symbol.meta, Symbol.signature, File.path).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, File.is_test.is_(False), Symbol.kind.not_in(("key", "heading", "selector", "element", "section", "stage", "import", "impl"))).order_by(File.importance.desc(), Symbol.id).limit(80_000))
    groups: dict[tuple[str, str], list[int]] = {}
    for sid, name, kind, bases, meta, sig, path in rows:
        if kind == "variable" and not re.search(r"\w\s*\(", sig or ""):
            continue
        if kind == "variable" and re.match(r"\w+\s*=\s*\w+\s*$", sig or ""):
            continue
        folder_, _, file_ = path.rpartition("/")
        marks = {"base": " ".join(map(str, bases or [])), "decorator": " ".join(map(str, (meta or {}).get("decorators", []))), "name": name, "made": re.sub(r"^[^=]*=", "", sig or "")[:80] if kind == "variable" else "", "file": file_, "folder": folder_.rsplit("/", 1)[-1] + " " + folder_.rsplit("/", 2)[-2] if folder_.count("/") else folder_}
        for how, said in marks.items():
            have = set(tokenize(said)) if said else set()
            if have and all(n & have for n in near):
                groups.setdefault((how, kind if how in ("name", "file", "folder") else ""), []).append(sid)
    order = {"decorator": 5, "base": 5, "made": 5, "folder": 3, "file": 3, "name": 2}

    def worth(item: tuple[tuple[str, str], list[int]]) -> float:
        (how, kind), ids = item
        n = len(set(ids))
        few = 1.0 if 2 <= n <= 60 else 0.4
        return order[how] * few * (1.2 if kind in TYPE_KINDS else 1.0 if kind != "variable" else 0.9)

    if max((len(set(x)) for x in groups.values()), default=0) < 2 and _assigned(t, phrase, want):
        return
    if not groups:  # the kind is not named that way, but the action may be: "which formats can it render" are the types in render/
        for w in [x for x in subject(g, t.c.text) if x not in want]:
            kids = [s for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.is_test.is_(False), File.parsed.is_(True), File.path.op("LIKE")(f"%{w}%/%")).order_by(File.path).limit(60)) if stem_of(f.path.rpartition("/")[0]) == w and not is_secondary(f.path) for s in g.symbols_in(f, Symbol.parent_id.is_(None), Symbol.kind.in_(TYPE_KINDS), limit=20) if s.exported or not s.name.startswith("_")]
            if len(kids) >= 4:
                a.say(f"Nothing is called “{prose(phrase)}”, but the folder {path_code(t.path(kids[0]).rpartition('/')[0])} holds {count(len(kids), 'type')} that fit “{subject(g, t.c.text)[w]}”:")
                a.rows([f"{a.sym(s)}{a.which(s)}, in {path_code(t.path(s))}" for s in kids[:25]])
                a.say("That these are what is meant is inferred from the name of the folder.")
                return
    if not groups:
        hits = look(t)
        if decline(t, "", hits):
            return
        return subject_answers.topic(t)
    known = {k: [g_ for g_ in dict.fromkeys(v)] for k, v in groups.items()}
    (how, _), ids = max(known.items(), key=worth)
    found = list(g.load(ids[:200]).values())
    found = [s for s in found if not is_secondary(t.path(s))] or found
    if how in ("file", "folder"):
        found = [s for s in found if s.parent_id is None and (s.exported or not s.name.startswith("_"))] or found
    if len(found) < 2:
        return subject_answers.topic(t)
    if absence.capability_of(t.c.text) and decline(t, "", look(t)):
        return
    found.sort(key=lambda s: (t.path(s), s.start_line))
    reason = {"base": "by the type they build on", "decorator": "by their decorator", "name": "by their names", "made": "by what creates them", "file": "by the file they are in", "folder": "by the folder they are in"}[how]
    a.say(f"{count(len(found), 'thing').replace('thing', 'match').replace('matchs', 'matches')} for “{prose(phrase)}”, recognised {reason}:")
    a.rows([f"{a.sym(s)}{a.which(s)}, in {path_code(t.path(s))}" for s in found[:20]])
    if len(found) > 20:
        a.say(f"{len(found) - 20} more are not listed here.")
    if how not in ("base", "decorator", "made"):
        a.say("The list was put together from names, so it can hold something that does not belong or miss something with another name.")


_ASSIGNED = re.compile(r"^(?:export\s+)?(?:(?:const|let|var|final|static|val|public)\s+)*([A-Za-z_]\w*)\s*(?::[^=]+)?=(?!=)\s*(.*)$")


def _assigned(t: Task, phrase: str, want: list[str]) -> bool:
    """Values that a file with the asked name defines at its top level: signals in signals.py."""
    g, a = t.g, t.a
    rows = [f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.is_test.is_(False), File.parsed.is_(True), File.path.ilike(f"%{want[0]}%")).limit(200)) if set(tokenize(f.path.rsplit("/", 1)[-1].rsplit(".", 1)[0])) == set(want)]
    rows.sort(key=lambda f: (is_secondary(f.path), -f.importance))
    for f in rows[:3]:
        found = [(n, m[1], m[2]) for n, x in enumerate(g.source(f).decode("utf-8", "replace").splitlines(), 1) if (m := _ASSIGNED.match(x)) and not m[1].startswith("_")]
        if found:
            a.say(f"{path_code(f.path)} {a.cite(f.path, 1, f.lines, f.path)} defines {count(len(found), 'value')} at its top level, which is where “{prose(phrase)}” would be:")
            a.rows([f"{code(name)} {a.at(f.path, n, name, name)} = {code(value, 70)}" if value else f"{code(name)} {a.at(f.path, n, name, name)}" for n, name, value in found[:25]])
            return True
    return False
