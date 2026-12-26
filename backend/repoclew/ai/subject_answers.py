"""Answers about one thing: what it is, where it is, who uses it, and how something works."""

from __future__ import annotations

import re

from sqlalchemy import select

from ..intel.model import FUNCTION_KINDS
from ..intel.naming import clause
from ..intel.overview import is_secondary
from ..models import File, Relationship, Symbol
from ..services.graph import BLIND, CONTAINER_KINDS, kind_of, plain
from . import absence, data_answers, repository, run_answers, runs, traverse
from .addresses import address, reason, reasons
from .compose import Answer, code, count, join, path_code, prose
from .kinds import wording
from .notes import sentences, written_about
from .retrieval import Hit, subject, terms, tokenize
from .task import TYPE_KINDS, Task, decline, lead_of, look, variants_of

_KIND = {"method": "method", "function": "function", "constructor": "constructor"}


def introduce(t: Task, s: Symbol, start: str = "") -> None:
    """The first paragraph: what it is, where, and what the author says it is for."""
    a, (said, source) = t.a, t.a.about(s)
    owner = t.g.load([s.parent_id]).get(s.parent_id) if s.parent_id else None
    kind = f"{_KIND.get(s.kind, s.kind)}{f' of {code(owner.name)}' if owner is not None and owner.kind in TYPE_KINDS else ''}"
    head = start or f"{a.sym(s)} is a {kind} in {path_code(t.path(s))}."
    if source == "author":
        text, first, last = written_about(t.g, s)
        more = sentences(text, 460, 3)
        lines = [said] if not more else more
        a.say(f"{head} {' '.join(prose(x) for x in lines)}")
    elif source == "name":
        does = clause(said)
        a.say(f"{head} The source does not describe it. Going by its name{f', it {prose(does)}.' if does else f' and structure: {prose(said)}'}")
    else:
        kids = [m for m in t.g.members([s.id], 300) if m.kind in FUNCTION_KINDS] if s.kind in TYPE_KINDS else []
        a.say(f"{head} The source does not describe it, so this is read from what it {f'contains: {count(len(kids), 'action')}' if kids else 'does'}.")


def carried_out(t: Task, s: Symbol) -> list[Symbol]:
    """The versions that do the work, when a method only declares what derived types have to provide."""
    if s.kind not in FUNCTION_KINDS:
        return []
    f = t.g.file_by_id(s.file_id)
    body = t.g.lines(f, s.start_line, min(s.end_line, s.start_line + 80))
    doc_end = written_about(t.g, s)[2] if s.doc else s.start_line
    rest = "\n".join(t.g.lines(f, max(doc_end, s.start_line + 1), s.end_line).splitlines())
    if not re.search(r"NotImplementedError|\babstract\b|must be (?:implemented|overridden)|^\s*(?:pass|\.\.\.)\s*$", f"{rest}\n{body.splitlines()[0] if body else ''}", re.M) or len([x for x in rest.splitlines() if x.strip()]) > 6:
        return []
    rows = [e for e in t.g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind == "overrides", limit=60) if e.src_symbol_id]
    found = t.g.load(e.src_symbol_id for e in rows).values()
    return sorted((x for x in found if not t.is_test(x)), key=lambda x: (is_secondary(t.path(x)), x.id))[:4]


def _value(t: Task, s: Symbol) -> None:
    """A variable: what it is set to, what the author wrote next to it, and which functions use it."""
    g, a, f = t.g, t.a, t.g.file_by_id(s.file_id)
    text = g.lines(f, s.start_line, min(s.end_line, s.start_line + 5)).strip()
    a.say(f"{a.sym(s)} is a value that {path_code(f.path)} defines on line {s.start_line}: {code(text, 160)}.")
    if said := sentences(written_about(g, s)[0], 400, 3):
        a.say(f"The author writes: “{' '.join(prose(x) for x in said)}”")
    uses: dict[int, traverse.Place] = {}
    for p in traverse.places(g, s.name, rf"(?<![\w.]){re.escape(s.name)}\b", 300)[0]:
        if p.symbol is not None and not p.test and not p.prose and p.symbol.kind in FUNCTION_KINDS and not data_answers.in_doc(t, p) and (len(s.name) > 3 or p.path == f.path or re.search(rf"\bimport\b.*\b{re.escape(s.name)}\b", g.source(g.file(p.path)).decode("utf-8", "replace"))):
            uses.setdefault(p.symbol.id, p)
    if uses:
        a.say(f"It is used in {join([f'{a.sym(p.symbol)}, line {p.line}' for p in list(uses.values())[:6]])}{f' and {len(uses) - 6} more places' if len(uses) > 6 else ''}. These places were found by its name.")


def explain_symbol(t: Task, s: Symbol, start: str = "", others: list[Symbol] | None = None, full: bool = True) -> None:
    a = t.a
    if s.kind == "variable":
        return _value(t, s)
    introduce(t, s, start)
    _same_name(t, s, others or [])
    if work := carried_out(t, s):
        owner = t.g.load([work[0].parent_id]).get(work[0].parent_id)
        a.say(f"This one only declares what has to happen. {'The work is done' if len(work) == 1 else f'{len(work)} derived types do the work, for example'} in {a.sym(work[0])}{f' of {code(owner.name)}' if owner is not None else ''}.")
        s = work[0]
    if s.kind in FUNCTION_KINDS:
        rows, flow = runs.steps_of(a, s, t.beginner)
        t.did(f"Read what {code(s.name)} does and what it calls")
        if len(rows) > 1:
            a.say("**What it does, in order**")
            a.rows(rows, True)
        elif rows:
            a.say(rows[0])
        if flow is not None and (end := runs.ending(a, flow)):
            a.say(end)
        if full:
            if not t.listed:
                where_used(t, s, brief=True)
            _worth(t, s)
        return
    _type(t, s)
    if full:
        where_used(t, s, brief=True)


def _same_name(t: Task, s: Symbol, others: list[Symbol]) -> None:
    same = [o for o in others if o.name == s.name and o.file_id != s.file_id][:3]
    if same:
        t.a.say(f"The same name is also defined in {join([path_code(t.path(o)) + ' ' + t.a.cite(t.path(o), o.start_line, o.end_line, o.name, '', o.id, o.name) for o in same])}. This describes the one in {path_code(t.path(s))}, the one that more of the program relies on.")


def _worth(t: Task, s: Symbol) -> None:
    """What a reader should be careful about."""
    from ..services import analysis_jobs

    ex = analysis_jobs.explain(t.g, t.g.file_by_id(s.file_id), s.start_line, s.end_line, "beginner" if t.beginner else "intermediate")
    if ex["limits"]:
        t.a.say(" ".join(prose(x) for x in ex["limits"]))
    if ex["edge_cases"]:
        t.a.say("**Worth knowing**")
        t.a.rows([f"Line {e['line']}: {prose(plain(e['text']))}" for e in ex["edge_cases"][:3]])


def _type(t: Task, s: Symbol) -> None:
    g, a = t.g, t.a
    kids = [m for m in g.members([s.id], 300) if m.kind in FUNCTION_KINDS or m.kind in TYPE_KINDS]
    if s.kind in ("struct", "enum", "trait") or not kids:  # methods in blocks of their own
        blocks = [i for i in g.find(s.name, 40) if i.kind == "impl"]
        blocks = [i for i in blocks if i.file_id == s.file_id] or [i for i in blocks if t.path(i).rpartition("/")[0] == t.path(s).rpartition("/")[0]]
        kids += [m for i in blocks for m in g.members([i.id], 100) if m.kind in FUNCTION_KINDS]
        if not kids:
            rows = g.db.scalars(select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind == "method", File.path.like(f"{t.path(s).rpartition('/')[0]}%")).order_by(Symbol.id).limit(3000))
            kids = [m for m in rows if (m.meta or {}).get("owner") == s.name]
    public = [m for m in kids if not m.name.startswith("_") and m.kind != "constructor"]
    told = [m for m in public if a.about(m)[1] == "author"] or public
    fields = (s.meta or {}).get("fields") or []
    eps = g.endpoints_of([m.id for m in kids]) if kids else []
    if eps:
        a.say(f"It answers {join([f'{address(e)} with {a.sym(g.symbol(e.symbol_id))}' for e in eps[:5]])}{f' and {len(eps) - 5} more' if len(eps) > 5 else ''}. {reasons(eps[:5])}".strip())
    if told:
        a.say(f"**Its main {'actions' if t.beginner else 'methods'}**" + (f" ({len(told[:8])} of {len(public)})" if len(public) > 8 else ""))
        a.rows([f"{a.sym(m)}{a.which(m) or ''}." for m in sorted(told[:40], key=lambda m: m.start_line)[:8]])
    if fields:
        a.say(f"It holds {join([code(f['name']) for f in fields[:10]])}{f' and {len(fields) - 10} more' if len(fields) > 10 else ''}.")
    up = [x for x in g.links([e for e in g.edges(Relationship.src_symbol_id == s.id, Relationship.kind.in_(("inherits", "implements")))], True) if x["symbol"]]
    down = traverse.derived(g, s, 60)
    if up:
        a.say(f"It builds on {join([a.sym(x['symbol']) for x in up[:4]])}.")
    if down:
        near = [g.symbol(e.src_symbol_id) for e, d in down if d == 1 and not t.is_test(g.symbol(e.src_symbol_id))]
        if near:
            a.say(f"{join([a.sym(x) for x in near[:4]])}{f' and {len(near) - 4} more' if len(near) > 4 else ''} build{'s' if len(near) == 1 else ''} on it.")


def _place_of(t: Task, x: dict) -> str:
    return "" if x["symbol"] and x["symbol"]["path"] == x["at"] else f" of {path_code(x['at'])}"


def used_by(t: Task, s: Symbol) -> list[dict]:
    """Rows that lead to a symbol, real use before mentions and tests last; one for each caller."""
    rows = [e for e in t.g.callers(s) if kind_of(e) not in ("imports", "tests", "configures", "guards")]
    if s.kind == "constructor" and s.parent_id:
        rows += [e for e in t.g.callers(t.g.symbol(s.parent_id)) if e.kind == "calls"]
    links = t.g.links(rows, False)
    rank = {"references": 1}
    links.sort(key=lambda x: ((x["symbol"] or x)["test"], is_secondary((x["symbol"] or {}).get("path") or x["file"]) if x["symbol"] else is_secondary(x["file"]), rank.get(x["kind"], 0), -x["confidence"]))
    out: dict[tuple, dict] = {}
    for x in links:
        out.setdefault((x["symbol"]["id"] if x["symbol"] else x["file"],), x)
    return list(out.values())


def where_used(t: Task, s: Symbol, brief: bool = False) -> None:
    """Who uses a symbol: one sentence, or a list."""
    g, a = t.g, t.a
    if s.kind == "variable":  # a value is not called, so its uses are found by its name
        return _value(t, s)
    eps = g.endpoints_of([s.id])
    links = used_by(t, s)
    real = [x for x in links if not (x["symbol"] or x)["test"]]
    tests = len(links) - len(real)
    if brief:
        if eps:
            e = eps[0]
            a.say(f"It runs when {address(e)} is requested{f' (and for {len(eps) - 1} more addresses)' if len(eps) > 1 else ''}.{reason(e)}")
        if real:
            a.say(f"It is used by {join([a.link(x) for x in real[:4]])}{f' and {len(real) - 4} more' if len(real) > 4 else ''}{f', and by {count(tests, 'test')}' if tests else ''}." + ("" if all(x["certainty"] == "verified" for x in real[:4]) else " Some of these links are inferred from names."))
        elif not eps and s.kind in FUNCTION_KINDS:
            a.say(f"No call to it was found{f' outside {count(tests, 'test')}' if tests else ''}. {g.blind(s)}")
        return
    if eps:
        a.say(f"{a.sym(s)} is not called like an ordinary function: the framework runs it when {join([address(e) for e in eps[:4]])} is requested. {reasons(eps[:4])}".strip())
    if not links:
        if not eps:
            a.say(f"No call to {a.sym(s)} was found. {g.blind(s)}")
        mentioned(a, g.mentions(s)["places"])
        return
    first = "" if not tests else ", all in tests" if tests == len(links) else f", {tests} of them in tests"
    a.say(f"{a.sym(s)} is used in {count(len(links), 'place')}{first}:")
    shown = (real or links)[:14]
    rows = []
    for x in shown:
        src = x["symbol"]
        w = wording(x["kind"], _label(t, x)).back
        told = "" if not src or len(shown) > 8 else a.which(g.symbol(src["id"]))
        rows.append(f"{a.link(x)} {w} on [line {x['line']}]".replace(f"[line {x['line']}]", f"line {x['line']}") + _place_of(t, x) + (f". It {told.removeprefix(', which ')}." if told.startswith(", which") else "") + ("" if x["certainty"] == "verified" else f" (inferred: {x['provenance']})"))
    a.rows(rows)
    if len(links) > len(shown):
        rest = len(real) - len(shown)
        a.say(f"{count(rest, 'more place')} and {count(tests, 'test')} are not listed here." if rest > 0 and tests else f"{count(rest, 'more place')} {'is' if rest == 1 else 'are'} not listed here." if rest > 0 else "")
    if not real:
        a.say(f"No call from outside the tests was found. {BLIND}")
        mentioned(a, [m for m in g.mentions(s)["places"] if not m["test"]])


def _label(t: Task, x: dict) -> str:
    """Whether a query reads or writes, also in versions that were indexed before that was stored."""
    if x["kind"] != "queries" or x["label"] in ("reads", "writes"):
        return x["label"]
    f = t.g.file(x["at"])
    rows = t.g.edges(Relationship.src_file_id == f.id, Relationship.line == x["line"], Relationship.kind == "queries", limit=1)
    return traverse.access(t.g, rows[0]) if rows else ""


def mentioned(a: Answer, found: list[dict], what: str = "Its name is mentioned in") -> None:
    """Places that contain the name. They are worth a look, but prove nothing."""
    if found:
        a.say(f"{what} {join([path_code(p['path']) + ' ' + a.at(p['path'], p['line']) for p in found[:6]])}. That is inferred from the text, not from a resolved call.")


def what(t: Task) -> None:
    if t.settings and t.target is None:
        return data_answers.setting(t)
    if t.folder and t.target is None:
        return folder(t)
    if t.files and t.target is None:
        return file(t)
    if t.target is None and re.search(r"\b(?:setting|option|flag)s?\b", t.c.text, re.I) and (key := _as_setting(t)):
        t.settings = [key]
        return data_answers.setting(t)
    if t.target is None:
        return topic(t)
    explain_symbol(t, t.target, "", t.found[0].others)


def where(t: Task) -> None:
    if t.settings and t.target is None:
        return data_answers.setting(t)
    if t.target is None:
        return topic(t, where=True)
    s, a = t.target, t.a
    a.say(f"{a.sym(s)} is defined in {path_code(t.path(s))}, line {s.name_line}.")
    said, source = a.about(s)
    if source == "author":
        a.say(prose(said))
    _same_name(t, s, t.found[0].others)


def callers(t: Task) -> None:
    if t.settings and t.target is None:
        return data_answers.setting(t)
    if t.target is not None:
        t.did(f"Read every link that leads to {code(t.target.name)}")
        return where_used(t, t.target)
    if t.files:
        return file(t)
    models = data_answers.models_in(t)
    if models:
        return data_answers.users(t, models, "")
    key = _as_setting(t)
    if key:
        t.settings = [key]
        return data_answers.setting(t)
    topic(t, where=True)


def _as_setting(t: Task) -> str:
    """ "the secret key" is written SECRET_KEY in the source: the words of a question as the name of a setting."""
    said = [w for w in terms(re.sub(r"\b(?:setting|option|variable|used|read|config\w*|environment|what|does|do|control\w*|mean|purpose|of)\b", " ", t.c.text, flags=re.I)).values()]
    said = [w for w in said if stemless(w)]
    if not 1 < len(said) <= 4:
        return ""
    large = (t.g.v.stats or {}).get("files", 0) > 8000  # there, each of these searches takes seconds
    for sep in ("_",) if large else ("_", " ", "."):
        form = sep.join(said)
        rows, _ = traverse.places(t.g, form, rf"\b{re.escape(form.upper())}\b|(?-i:[\"'\[.(]{re.escape(form)}[\"'\])])", 20, case=False)
        if found := [p for p in rows if not p.test and not p.prose]:
            return form.upper() if form.upper() in found[0].text else form
    return ""


def stemless(w: str) -> bool:
    return w not in ("where", "which", "code")


def callees(t: Task) -> None:
    s = t.target
    if s is None:
        return topic(t)
    a = t.a
    links = [x for x in t.g.links(t.g.callees(s), True) if x["kind"] not in ("imports", "references", "tests", "overrides", "inherits", "implements") and x["symbol"] and x["provenance"] != "passed as a value"]
    if not links:
        a.say(f"{a.sym(s)} calls nothing that is defined in this repository.")
        rows = runs.inner_steps(a, s, t.beginner)
        if rows:
            a.say("Its own steps are:")
            a.rows(rows, True)
        return
    seen: dict[int, dict] = {}
    for x in sorted(links, key=lambda x: x["line"]):
        seen.setdefault(x["symbol"]["id"], x)
    a.say(f"{a.sym(s)} uses {count(len(seen), 'function or type', 'functions and types')} of this repository, in this order:")
    a.rows([f"{a.sym(x['symbol'])}{a.which(t.g.symbol(x['symbol']['id']))}, on line {x['line']}" + ("" if x["certainty"] == "verified" else " (inferred)") for x in list(seen.values())[:14]], True)


def folder(t: Task) -> None:
    from .summaries import summarise

    g, a = t.g, t.a
    out = summarise(g, "module", t.folder, None, False)
    t.did(f"Read the summary of the folder {code(t.folder)}")
    first = next((c for c in out["children"] if c["level"] == "file"), None)
    mark = a.cite(first["key"], 1, 20, first["key"]) if first else a.cite(out["facts"][0]["path"], out["facts"][0]["line"], out["facts"][0]["line"], t.folder) if out["facts"] and out["facts"][0]["path"] else ""
    if t.c.intent == "why":
        said = _reason_in_text(t, t.folder.rsplit("/", 1)[-1])
        if not said:
            a.say(f"The source does not say why {path_code(t.folder)} is a folder of its own. What can be read is what it holds.")
    a.say(f"{path_code(t.folder)} {mark}: {prose(out['summary'])}")
    links = [f for f in out["facts"] if re.match(r"Relies on|Is used by", f["text"])]
    if links:
        a.rows([f"{prose(f['text'])} {a.at(f['path'], f['line'])}" for f in links])
    kids = [c for c in out["children"] if c["level"] == "file"][:8]
    if kids:
        a.say("**Its main files**")
        a.rows([f"{path_code(c['key'])} {a.cite(c['key'], 1, 20, c['key'])}: {prose(c['summary'])}" for c in kids])


def _reason_in_text(t: Task, word: str) -> bool:
    """A place where an author writes about a word in prose: documentation, comments or a changelog."""
    rows, _ = traverse.places(t.g, word, rf"(?<![\w/.]){re.escape(word)}(?![\w/])", 80, case=False)
    best = [p for p in rows if len(p.text) > 40 and (p.prose or re.match(r"(?:#|//|\*|\"\"\")", p.text)) and re.search(r"\b(?:because|so that|to |for |without|allows?|means|contains|split|separate|base)\b", p.text, re.I)]
    if best:
        p = best[0]
        t.a.say(f"The authors write in {path_code(p.path)}, line {p.line}: “{prose(p.text.lstrip('-*#/ ')[:220])}” {t.a.at(p.path, p.line)}")
    return bool(best)


def file(t: Task) -> None:
    g, a, f = t.g, t.a, t.files[0]
    ctx = g.context(f.path, 1, 1)
    a.say(f"{path_code(f.path)} {a.cite(f.path, 1, f.lines, f.path)}: {prose(plain(f.summary)) or 'the source does not describe this file.'}")
    tops = [s for s in g.symbols_in(f, Symbol.parent_id.is_(None), Symbol.kind.not_in(CONTAINER_KINDS), limit=200) if s.kind != "impl"]
    if tops:
        a.say("**It defines**")
        a.rows([f"{a.sym(s)}{a.which(s)}." for s in sorted(tops, key=lambda s: (not s.exported, s.start_line))[:10]])
    by = [x for x in ctx["imported_by"] if not x["test"]]
    a.say("**Used by**" if by else "No import of it was found in another file outside the tests.")
    if by:
        a.rows([a.link(x) for x in by[:12]])
    if ctx["imports"]:
        a.say(f"It relies on {join([a.link(x) for x in ctx['imports'][:8]])}.")
    if t.c.intent == "impact":
        im = g.impact_of_path(f.path)
        a.say(f"**Risk of a change: {im['risk']['level']}**")
        a.rows([prose(r) for r in im["risk"]["reasons"][:5]])


def _file_named(t: Task) -> File | None:
    """A file whose name is what the question is about: "the welcome page" is welcome.blade.php."""
    want = {x for x in subject(t.g, t.c.text)} - set(tokenize("page view template screen script"))
    if not want:
        return None
    rows = t.g.db.scalars(select(File).where(File.version_id == t.g.v.id, File.is_test.is_(False), File.path.ilike(f"%{subject(t.g, t.c.text)[max(want, key=len)]}%")).order_by(File.importance.desc()).limit(200))
    fit = [f for f in rows if want == set(tokenize(f.path.rsplit("/", 1)[-1].split(".")[0])) and not absence.beside(f.path)]
    return min(fit, key=lambda f: (is_secondary(f.path), len(f.path)), default=None)


def topic(t: Task, where: bool = False) -> None:
    g, a = t.g, t.a
    if t.settings:
        return data_answers.setting(t)
    if not where and run_answers.any_request(t) and not re.search(r"\bbefore\b|\bafter\b", t.c.text, re.I):
        return run_answers.request(t)
    if not where and run_answers.REQUEST.search(t.c.text) and len(subject(g, run_answers.REQUEST.sub(" ", t.c.text))) <= 1 and not re.search(r"\bbefore\b|\bafter\b", t.c.text, re.I):
        return run_answers.request(t)
    hits = look(t)
    if max((max(h.strong, h.whole) for h in hits), default=0.0) < 0.5 and (named := _file_named(t)):
        t.files = [named]
        return file(t)
    if decline(t, "", hits):
        return
    if re.match(r"\W*(?:is|are|does|do|can|could|will|would|has|have)\b", t.c.text, re.I) and t.c.intent == "what":
        a.say("This is not settled with a plain yes or no: it would take following every way through the program. What was found is the code closest to the question.")
    lead = lead_of(t, hits)
    family = variants_of(t, hits) if not where else None
    if family is not None:
        base, kids = family
        a.say(f"There are several ways to do this, which all build on {a.sym(base)}{a.which(base)}: {join([a.sym(k) for k in kids])}.")
        lead = next((h for h in hits if h.symbol.kind in FUNCTION_KINDS and h.score >= 0.4 * hits[0].score and a.about(h.symbol)[1] == "author"), Hit(base, "what the matches build on", lead.score, lead.tight, lead.strong, lead.whole))
    s, sure = lead.symbol, max(lead.strong, lead.whole) >= 0.6
    said = sure and lead.tight >= 0.9 and a.about(lead.symbol)[1] == "author"  # the author says so, it is not only a place with these words
    rest = [h for h in hits if h.symbol.id != s.id and h.score >= 0.35 * lead.score and max(h.strong, h.whole) >= 0.4]
    kind = "class" if s.kind == "class" else "type" if s.kind in TYPE_KINDS else ""
    if where:
        explain_symbol(t, s, f"{'This is' if sure else 'The closest match is'} in {a.sym(s)}, in {path_code(t.path(s))}, line {s.name_line}.", full=False)
    else:
        explain_symbol(t, s, f"{a.sym(s)} in {path_code(t.path(s))} {'does this' if said and not kind else f'is the {kind} for this' if said else 'is the best match for this' if sure else 'is the closest match; the source does not use the exact words of the question'}.", full=False)
    _spots(t, s)
    where_used(t, s, brief=True)
    shown = {e.symbol_id for e in a.items}
    rest = [h for h in rest if h.symbol.id not in shown]
    if rest:
        a.say("**Also part of it**")
        seen: set[str] = set()
        rows = []
        for h in rest:
            if h.symbol.name not in seen and len(rows) < 7:
                seen.add(h.symbol.name)
                rows.append(f"{a.sym(h.symbol, h.why)}{a.which(h.symbol)}, in {path_code(t.path(h.symbol))}.")
        a.rows(rows)
    if pages := repository.pages(g, t.c.text):
        a.say(f"It is also described in {join([path_code(p) + ' ' + a.cite(p, 1, 20, p) for p in pages])}.")


def _spots(t: Task, s: Symbol) -> None:
    """The lines of a function that hold the words of the question which its name and description do not."""
    g, a = t.g, t.a
    if s.kind not in FUNCTION_KINDS or s.end_line - s.start_line > 400:
        return
    f, first = g.file_by_id(s.file_id), max(s.start_line + 1, written_about(g, s)[2] if s.doc else 0)
    want = {x for x in subject(g, t.c.text) if x not in set(tokenize(s.name))}
    found = []
    for n, text in enumerate(g.lines(f, first, s.end_line).splitlines(), first):
        hit = want & set(tokenize(text))
        if hit and n not in {x for x, *_ in found} and not re.match(r"\s*(?:#|//|\*|/\*|\"\"\")", text) and len(text.strip()) > 6 and not data_answers.in_doc(t, traverse.Place(f.path, n, text.strip(), s, False, False)):
            found.append((n, text.strip(), hit))
            twice = {w for w in hit if sum(w in h for *_, h in found) >= 2}
            want -= twice
    if found:
        words_ = subject(g, t.c.text)
        a.say(" ".join(f"{'“' + words_[min(hit)] + '” comes in on' if i == 0 or min(hit) != min(found[i - 1][2]) else 'And on'} line {n}: {code(text, 100)} {a.at(f.path, n, s.name)}." for i, (n, text, hit) in enumerate(found[:4])))
