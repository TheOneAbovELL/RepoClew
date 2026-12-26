"""Answers about running code: what happens when, how one thing leads to another, what runs first, and the start of the program."""

from __future__ import annotations

import re
from itertools import pairwise

from sqlalchemy import select

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import Endpoint, File, Relationship, Symbol
from ..services.behaviour import behaviour, guards_of
from ..services.graph import BLIND, kind_of, plain
from . import absence, list_answers, runs, subject_answers, traverse
from .addresses import address, reason, reasons, requested
from .compose import code, count, join, path_code, prose
from .kinds import wording
from .question import quoted, routes_in
from .retrieval import GENERIC, _index, subject, tokenize
from .task import TYPE_KINDS, Task, decline, lead_of, look
from .words import FRAME

REQUEST = re.compile(r"\b(?:http |web |incoming )?(?:requests?|page)\b.*\b(?:arriv\w*|com(?:es?|ing)(?: in)?|receiv\w*|reach\w*|hits?|handled?|handles|is made|opened|loads?|opens)\b|\bhandles? (?:an? |the )?(?:http |web |incoming )?requests?\b", re.I)


_UI = re.compile(r"\b(?:click\w*|press\w*|tap\w*|submit\w*|button|form|typ(?:es?|ing)|select\w*|choos\w*|scroll\w*|link|menu)\b", re.I)


_SERVE = (("wsgi_app", 6), ("servehttp", 6), ("handlehttprequest", 4), ("get_response", 5), ("handle_request", 5), ("handlerequest", 5), ("handle", 4), ("dispatch", 3), ("dispatchrequest", 3), ("doget", 3), ("service", 2), ("__call__", 2))


def flow(t: Task) -> None:
    """Follow execution from where it begins."""
    a, text = t.a, t.c.text
    s = t.target
    route = _route(t)
    if route is not None:
        a.say(f"{address(route)} is handled by {a.sym(t.g.symbol(route.symbol_id))}.{_matched(t, route)}{reason(route)}")
        return follow(t, t.g.symbol(route.symbol_id), False)
    if s is None and (cmd := next((q for q in quoted(text) if " " in q), "")):
        last = cmd.split()[-1]
        s = next((f.symbol for n in (f"{last}_command", f"{last}Command", f"cmd_{last}", f"{last}Cmd") if (f := t.resolver.named(n)).symbol is not None), None)
        if s is not None:
            a.say(f"The command `{cmd.replace('`', '')}` runs {a.sym(s)}.")
            return follow(t, s)
    if s is None and re.search(r"\bfrom (?:the|a) form\b.*\bto\b", text, re.I) and (e := _by_verb(t)) is not None:
        a.say(f"The closest match is {address(e)}, handled by {a.sym(t.g.symbol(e.symbol_id))}.{reason(e)}")
        return follow(t, t.g.symbol(e.symbol_id), False)
    if s is None and _UI.search(text) and (found := _action(t)) is not None:
        title, s = found
        ep = next((e for e in t.g.endpoints_of([s.id]) if f"{e.method} {e.path}" == title), None)
        a.say(f"The closest match is {address(ep)}.{reason(ep)}" if ep is not None else f"The closest match is **{prose(title)}**.")
        return follow(t, s)
    if s is None and (any_request(t) or REQUEST.search(text) and len(subject(t.g, REQUEST.sub(" ", text))) <= 1):
        return request(t)
    if s is None and (e := _by_verb(t)) is not None:
        a.say(f"The closest match is {address(e)}, handled by {a.sym(t.g.symbol(e.symbol_id))}.{reason(e)}")
        return follow(t, t.g.symbol(e.symbol_id), False)
    if s is not None:
        return follow(t, s)
    hits = look(t, _core(t))
    starts = [h for h in hits if h.symbol.id in t.g.handlers() and h.score >= 0.4 * hits[0].score]
    if decline(t, "", hits):
        return
    best = lead_of(t, starts or [h for h in hits if h.symbol.kind in FUNCTION_KINDS] or hits)
    if best.symbol.kind in FUNCTION_KINDS and (max(best.tight, best.strong) >= 0.6 or _WHOLE.search(t.c.text) and t.g.callers(best.symbol)):
        follow(t, best.symbol)
    else:
        subject_answers.topic(t)


_WHOLE = re.compile(r"\buntil\b|\btill\b|\bfrom\b.+\bto\b|\ball the way\b|\b(?:path|way|route|steps?|journey) (?:of|that|does|do)\b|\bend[- ]to[- ]end\b|\bfrom start to\b|\bwhole (?:way|path|flow|chain)\b", re.I)


def _beginning(t: Task, s: Symbol) -> Symbol:
    """Where to begin when the whole way is asked for: at the handler of the request, or one step up from a function at the end of the way.

    Never at the start of the program: "how does a pet get from the form to the table" is not about ``main``.
    """
    g = t.g
    if not _WHOLE.search(t.c.text) or t.target is not None or g.endpoints_of([s.id]):
        return s
    up = [x["symbol"] for x in g.flow(s, detail=False)["upstream"] if x.get("symbol")]
    handlers = g.handlers()
    if near := next((x for x in reversed(up) if x["id"] in handlers), None):
        return g.symbol(near["id"])
    return g.symbol(up[-1]["id"]) if up and not g.callees(s) and up[-1]["name"] not in ("main", "Main") else s


def follow(t: Task, s: Symbol, intro: bool = True) -> None:
    if work := subject_answers.carried_out(t, s):  # the declaration says what happens, a derived type says how
        s = work[0]
    a = t.a
    s = _beginning(t, s)
    fl = runs.follow(a, s, 6, 60)
    t.did(f"Followed the calls from {code(s.name)} to what they reach")
    lead = runs.before(a, fl)
    if intro:
        said, source = a.about(s)
        a.say(f"{a.sym(s)} is where this happens{': ' + prose(said[:1].lower() + said[1:]) if source == 'author' else '.'}")
    head = bool(lead)
    rows = [*lead, *runs.guards(a, fl)] if lead or fl["guards"] else []
    steps = runs.walk(a, fl, 3, runs.MAX_STEPS - len(rows))
    if steps and head:
        steps[0] = re.sub(r"^It ", f"{code(s.name)} ", steps[0])
    rows += steps
    told_ = [c for c in fl["root"]["children"] if c["provenance"] != "passed as a value"]
    flat = all(not c["children"] for c in told_)
    thin = flat and len(steps) <= 2 or len(told_) <= 1 and len(steps) < 6 and not any(" database" in r or "sends **" in r for r in steps)
    if thin and (inner := runs.inner_steps(a, s, t.beginner)) and len(inner) > max(1, len(steps)):
        if lead:
            a.rows(lead)
        a.say(f"Inside {code(s.name)}, in order:")
        a.rows(inner, True)
    elif len(rows) > 1:
        a.say("Reading the code, this is what happens, in order:")
        a.rows(rows, True)
        if n := fl.get("untold"):
            a.say(f"{count(n, 'more call')} further down {'is' if n == 1 else 'are'} not listed here. The flow view shows them.")
    else:
        inner = runs.inner_steps(a, s, t.beginner)
        a.say(*rows)
        if inner:
            a.say("In order:")
            a.rows(inner, True)
    a.say(runs.ending(a, fl))
    for x in fl["guards"][:4]:
        if x["symbol"].get("id") and _CHECKS.search(f"{x['name']} {x['text']}") and not _PLUMBING.search(x["name"]):
            _stops(t, t.g.symbol(x["symbol"]["id"]))
    a.say(runs.LAST)


def request(t: Task) -> None:
    """ "What happens when a request arrives?": the one function that all requests go through, or the endpoints when a framework does that part."""
    g, a = t.g, t.a
    names = [n for n, _ in _SERVE]
    from sqlalchemy import func

    rows = list(g.db.scalars(select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, func.lower(Symbol.name).in_(names), Symbol.kind.in_(FUNCTION_KINDS), File.is_test.is_(False)).order_by(File.importance.desc()).limit(200)))
    points = dict(_SERVE)

    def fit(s: Symbol) -> float:
        f = g.file_by_id(s.file_id)
        said = f"{s.name} {' '.join(map(str, s.params))} {s.signature} {s.doc[:300]} {f.path}".lower()
        hint = 3 if re.search(r"environ|scope|\breq(?:uest)?\b|http", said) else 0
        hint += 2 if re.search(r"wsgi|asgi|(^|/)(server|handlers?|application|app)/?\w*\.\w+$", f.path, re.I) else 0
        hint -= 3 if re.search(r"static|contrib|debug|(^|/)dev", f.path, re.I) else 0
        return points[s.name.lower()] + hint + 3 * f.importance + min(4, len(g.callees(s))) * 0.4 - (6 if is_secondary(f.path) else 0) - (3 if s.end_line - s.start_line < 3 else 0)

    t.did("Looked for the function that all requests go through")
    best = max(rows, key=fit, default=None)
    if best is not None and fit(best) >= 7:
        return follow(t, best)
    eps = [e for e in g.endpoints_of() if e.symbol_id and not is_secondary(g.file_by_id(e.file_id).path)]
    entries = [e for e in g.v.overview["entry_points"] if re.search(r"request|server|web", e["why"], re.I)]
    if entries:
        e = entries[0]
        a.say(f"A request enters through {path_code(e['file'])} {a.cite(e['file'], e['line'], e['line'] + 12, e['file'])}. {prose(e['why'])}.")
    if eps:
        a.say(f"The framework ({prose(eps[0].framework)}) matches the address to one of {count(len(eps), 'endpoint')} and runs its handler. The matching itself is in the framework, not in this repository. For example, {address(eps[0])}:" if len(eps) > 1 or eps[0].symbol_id else "")
        pick = max(eps[:40], key=lambda e: len(g.callees(g.symbol(e.symbol_id))))
        if pick is not eps[0]:
            a.parts[-1] = a.parts[-1].replace(f"{address(eps[0])}", f"{address(pick)}")
        return follow(t, g.symbol(pick.symbol_id), False)
    routes = [e for e in g.endpoints_of()][:3]
    if routes:
        a.say(f"The framework then looks up the address. {join([f'{address(e)} is defined in {path_code(g.file_by_id(e.file_id).path)} {a.at(g.file_by_id(e.file_id).path, e.line)}' for e in routes])}.")
    if not a.parts:
        subject_answers.topic(t)


def _action(t: Task) -> tuple[str, Symbol] | None:
    """The user action whose element, handler or address uses the words of the question."""
    g = t.g
    said = re.findall(r"[a-z]+", t.c.text.lower())
    want = {*tokenize(t.c.text), *(a + b for a, b in zip(said, said[1:], strict=False))} - {"click", "press", "button", "us", "user", "someon", "happen", "submit", "form", "tap"}
    t.did("Compared the user actions and endpoints with the words of the question")
    best: tuple[float, str, Symbol] | None = None
    rows = g.edges(Relationship.provenance.like("event handler%"), Relationship.dst_symbol_id.is_not(None), limit=200)
    g.load([*(e.dst_symbol_id for e in rows), *(e.src_symbol_id for e in rows)])
    cands: list[tuple[str, int, str, float]] = []
    for e in rows:
        f = g.file_by_id(e.src_file_id)
        if not f.is_test:
            cands.append((f"{e.label} → {g.symbol(e.dst_symbol_id).name}", e.dst_symbol_id, g.lines(f, e.line, e.line + 3), 0.5))
    for e in g.endpoints_of()[:300]:
        if e.symbol_id:
            cands.append((f"{e.method} {e.path}", e.symbol_id, "", 0.4 if e.method != "GET" and re.search(r"submit|creat|add|new|save|sign", t.c.text, re.I) else 0.0))
    for title, sid, near, extra in cands:
        s = g.symbol(sid)
        words_ = {*tokenize(f"{title} {s.name} {s.doc[:300]} {t.path(s)} {near}"), *(x.lower() for x in re.findall(r"[A-Za-z]+", near))}
        flat = re.sub(r"[^a-z]", "", f"{title}{s.name}".lower())
        hit = {w for w in want if w in words_ or len(w) > 6 and w in flat}
        ix = _index(g.v.id)
        score = sum(max(0.3, ix.weight(w)) if w not in GENERIC else 0.3 for w in hit) + (extra if hit else 0)
        if hit and (best is None or score > best[0]):
            best = (score, title, s)
    return (best[1], best[2]) if best is not None and best[0] >= 0.6 else None


def _route(t: Task) -> Endpoint | None:
    """The endpoint whose address appears in the question, preferring an exact address."""
    if t.files:
        return None
    said = routes_in(t.c.text)
    if not said:
        return None
    paths = [p for _, p in said if p]
    method = next((m for m, _ in said if m), "")
    known = [e for e in t.g.endpoints_of() if e.symbol_id and (not method or e.method == method)]
    found = [e for e in known if any(p in e.path for p in paths)]
    if not found:  # an address whose beginning the source does not tell can only be compared by its end
        found = [e for e in known if e.doubt and len(e.path) > 1 and any(p.endswith(e.path) for p in paths)]
    return min(found, key=lambda e: (e.path not in paths, bool(e.doubt), is_secondary(t.g.file_by_id(e.file_id).path), len(e.path) if e.path not in paths and any(p in e.path for p in paths) else -len(e.path)), default=None)


def _matched(t: Task, e: Endpoint) -> str:
    """How an address was matched, when it is not the one in the question."""
    said = [p for _, p in routes_in(t.c.text)]
    if not said or e.path in said:
        return ""
    if any(p.endswith(e.path) for p in said):
        return f" Only the end of {code(said[0])} could be compared, so it can be another address that ends the same way."
    return f" No address is exactly {code(said[0])}; this is the closest one that contains it."


_IN_GENERAL = re.compile(r"\b(?:https?|web|incoming|requests?|handlers?|routes?|routed|views?|controllers?|endpoints?|actions?|functions?|methods?|responses?|sent|calls?|called|runs?|execut\w*|dispatch\w*|process\w*|handled?|handles|handling|match\w*"
                         r"|arriv\w*|com(?:es?|ing)|enter\w*|travels?|reach\w*|right|correct|its|own|server|application|app|framework|code|in|get|gets|user|client|browser|page)\b", re.I)


def any_request(t: Task) -> bool:
    """ "How does a request reach its handler?" is about all requests: nothing else is named."""
    text = t.c.text
    return bool(re.search(r"\brequests?\b", text, re.I) and re.search(r"\b(?:dispatch|rout|reach|arriv|com(?:es?|ing) in|enter|travel|handled|handler|process)", text, re.I)
                and not re.search(r"\b(?:who|which|where|what is|what are|how many|list|validat|authenti|log|cache|limit)\w*\b", text, re.I) and not subject(t.g, _IN_GENERAL.sub(" ", text)).keys() - FRAME and not routes_in(text))


_WRITES = (("DELETE", r"delet\w*|remov\w*|cancel\w*"), ("POST", r"creat\w*|add(?:ed|s|ing)?|sav(?:e|es|ed|ing)|submit\w*|regist\w*|plac(?:e|es|ed|ing)|post(?:ed|s|ing)?|upload\w*|from (?:the|a) form\b.*\bto"),
           ("PUT", r"updat\w*|edit\w*|chang(?:e|es|ed|ing)|renam\w*|modif\w*"))


_ENDS = re.compile(r"\b(?:from|over|through|via|by)\s+(?:the\s+|an?\s+)?(?:web|https?|api|browser|form|user interface|interface|request)(?:\s+(?:request|form|page|call|interface))?\b"
                   r"|\b(?:in|to|into|and)\s+(?:the\s+|an?\s+)?(?:data ?base|db|table|response)\b|\b(?:how|does|do|what|happens|when|ends? up)\b", re.I)


def _core(t: Task) -> str:
    """ "How does saving a pet get from the web request to the database?" is about saving pets: what stands at both ends of the way would only
    find code about requests and databases. Empty when too little would be left to search for."""
    if not re.search(r"\bfrom\b.+\bto\b|\bends? up\b", t.c.text, re.I):
        return ""
    left = _ENDS.sub(" ", t.c.text)
    things = subject(t.g, left).keys() - FRAME
    acts = any(re.search(rf"\b(?:{how})\b", left, re.I) for _, how in _WRITES)
    return left if len(things) >= 2 or things and acts else ""


def _by_verb(t: Task) -> Endpoint | None:
    """ "What happens when a new pet is saved?": the address that saves pets, by its method and its last word."""
    text = t.c.text
    kind = next((m for m, how in _WRITES if re.search(rf"\b(?:{how})\b", text, re.I)), "")
    if not kind or not re.search(r"\b(?:when|after|once|until|from|if|over|through|via|ends? up|gets? (?:to|into|in)|reach(?:es)?)\b", text, re.I):
        return None
    verbs = {x for _, how in _WRITES for w in re.findall(r"\w+", text) if re.fullmatch(how, w, re.I) for x in tokenize(w)}
    things = [x for x in subject(t.g, text) if x not in verbs | FRAME | set(tokenize("new form database table data store page web http api request browser over up end via through"))]
    if not things:
        return None
    best: tuple[float, Endpoint] | None = None
    for e in t.g.endpoints_of():
        if not e.symbol_id or is_secondary(t.g.file_by_id(e.file_id).path) or t.is_test(t.g.symbol(e.symbol_id)) or e.method not in ((kind,) if kind == "DELETE" else ("POST", "PUT", "PATCH")):
            continue
        parts = [tokenize(p) for p in e.path.split("/") if p and "{" not in p]
        at = [i for i, p in enumerate(parts) if set(p) & set(things)]
        name = set(tokenize(t.g.symbol(e.symbol_id).name))
        if set(things) - {x for p in parts for x in p} - name:
            continue  # it says something that this address knows nothing about
        score = (2.0 if e.method == kind or kind == "PUT" and e.method == "PATCH" else 0.0) + (1.5 if at and not any(set(p) - set(tokenize("new create add edit update save delete remove")) for p in parts[at[-1] + 1:]) else 0.0) + 1.0 * bool(name & set(things)) + 0.5 * bool(name & verbs)
        if at and set(parts[at[-1]]) - set(things):  # /donation_sites is about something else than donations
            score -= 1.5
        if kind == "POST" and re.search(r"\bedit\b|\bupdate\b", e.path + " " + t.g.symbol(e.symbol_id).name, re.I):
            score -= 1.0
        if score >= 3 and (best is None or score > best[0]):
            best = score, e
    return best[1] if best else None


def path(t: Task) -> None:
    """How one thing leads to another."""
    if any_request(t):
        return request(t)
    if re.search(r"\b(?:web|https?|requests?|browser|form|api)\b", t.c.text, re.I) and (e := _by_verb(t)) is not None:  # "how does changing a dial over the web end up in the database"
        t.a.say(f"The closest match is {address(e)}, handled by {t.a.sym(t.g.symbol(e.symbol_id))}.{reason(e)}")
        return follow(t, t.g.symbol(e.symbol_id), False)
    g, a = t.g, t.a
    ends = [t.resolver.phrase(p) for p in t.c.about[:2]]
    lost = [e.phrase for e in ends if e.symbol is None]
    if lost or len(ends) < 2:
        for p in lost:
            t.lacks(p)
        a.say(f"Nothing called {join([f'“{prose(p)}”' for p in lost])} was found in this repository, so a connection cannot be looked for.")
        for e in ends:
            if e.symbol is not None:
                a.say(f"The other end exists: {a.sym(e.symbol)}{a.which(e.symbol)}.")
        return
    s, d = ends[0].symbol, ends[1].symbol
    t.found = ends
    goal = [d.id] if d.kind in FUNCTION_KINDS else [d.id, *(m.id for m in g.members([d.id], 200) if m.kind in FUNCTION_KINDS)]
    way = traverse.path_between(g, traverse.inside(g, s), goal)
    guess = None if way.hops else traverse.by_name(g, traverse.inside(g, s), goal)
    if not way.hops and guess is None and "." not in t.c.about[0]:  # the name may stand for another definition
        for x, y in [(x, y) for x in [s, *ends[0].others[:2]] for y in [d, *ends[1].others[:2]] if (x.id, y.id) != (s.id, d.id)]:
            other = traverse.path_between(g, traverse.inside(g, x), [y.id])
            if other.hops:
                way, s, d = other, x, y
                a.say(f"Several definitions have {'these names' if x.id != ends[0].symbol.id and y.id != ends[1].symbol.id else 'one of these names'}. This is about {a.sym(s)} in {path_code(t.path(s))} and {a.sym(d)} in {path_code(t.path(d))}, because a way was found between those.")
                break
    t.did(f"Searched along calls, requests, queries and shown components from {code(s.name)} to {code(d.name)} ({count(way.visited, 'function')} visited)")
    back = False
    if not way.hops:
        other = traverse.path_between(g, traverse.inside(g, d), [s.id])
        if other.hops:
            way, back = other, True
            s, d = d, s
    if way.hops:
        steps = [h for h in way.hops if h.edge is not None]
        direct = len(steps) == 1
        if back:
            a.say(f"Not in that direction, but the other way round: {a.sym(s)} leads to {a.sym(d)}{' directly' if direct else f' in {len(steps)} steps'}.")
        else:
            a.say(f"{a.sym(s)} reaches {a.sym(d)} {'directly' if direct else f'in {len(steps)} steps'}.")
        before = [] if back else _leads_to(t, s)
        rows = [*before, *(_hop(t, h) for h in way.hops)]
        a.rows(rows, True)
        guessed = [h for h in steps if h.certainty != "verified"]
        if guessed:
            a.say(f"{count(len(guessed), 'step')} of this {'is' if len(guessed) == 1 else 'are'} inferred, as marked. This is the surest way that was found; there can be others.")
        else:
            a.say("Every step is settled by the source. There can be other ways as well.")
        return
    if guess:
        i, line, j, rest_ = guess
        who, hit = g.symbol(i), g.symbol(j)
        a.say(f"{a.sym(s)} probably reaches {a.sym(d)}, but one link is only inferred: a call on line {line} has the name of {a.sym(hit)}, and nothing in the source settles which object it is made on.")
        a.rows([*([f"{a.sym(s)} leads to {a.sym(who)}."] if who.id != s.id else []), f"{a.sym(who)} calls something named {code(hit.name)}: {code(g.lines(g.file_by_id(who.file_id), line, line).strip(), 90)} {a.at(t.path(who), line, who.name)} (inferred: same name)", *[_hop(t, h) for h in rest_]], True)
        return
    a.say(f"No path from {a.sym(s)} to {a.sym(d)} was found, in either direction. " + (f"All calls, requests and queries that lead away from them were followed. {BLIND}" if way.complete else "The search stopped at its limit, so a longer way may exist."))
    t.lacks(f"a path between {s.name} and {d.name}")
    both = traverse.common_callers(g, traverse.inside(g, s), traverse.inside(g, d))
    if both:
        a.say(f"What they share is a caller: {join([a.sym(g.symbol(i)) for i in both[:3]])} {'uses' if len(both) == 1 else 'use'} both.")
    for x in (s, d):
        if said := a.which(x):
            a.say(f"{a.sym(x)}{said}." if not said.startswith(", which ") else f"{a.sym(x)} {said.removeprefix(', which ')}.")


def _leads_to(t: Task, s: Symbol) -> list[str]:
    """How the program comes to ``s``: the address or program start, and the functions between. A way begins there, not in the middle."""
    g, a = t.g, t.a
    up = g.flow(s, detail=False)["upstream"]
    first = g.symbol(up[0]["symbol"]["id"]) if up and up[0].get("symbol") else s
    out = [f"{address(e)} is requested, and the framework runs {a.sym(first)}." for e in g.endpoints_of([first.id])[:1]]
    names = [x["symbol"] for x in up if x.get("symbol")]
    for x, y in pairwise([*names, g.ref(s)]):
        out.append(f"{a.sym(x)} leads to {a.sym(y)}.")
    return out[:8]


def _hop(t: Task, h: traverse.Hop) -> str:
    g, a = t.g, t.a
    s, d = g.symbol(h.src), g.symbol(h.dst)
    if h.edge is None:
        return f"{a.sym(s)} contains {a.sym(d)}{a.which(d)}."
    e = h.edge
    at = g.file_by_id(e.src_file_id).path
    kind = kind_of(e)
    mark = a.at(at, e.line, f"{s.name}, line {e.line}")
    if e.provenance.startswith("event handler"):
        verb = f"runs, on {code(e.label or 'an event')},"
    elif kind == "requests":
        verb = f"sends {requested(g, e.label, h.dst)} to"
    else:
        verb = wording(kind, e.label if kind != "queries" else traverse.access(g, e)).out
    sure = "" if h.certainty == "verified" else f" (inferred: {'method and address match' if kind == 'requests' else prose(e.provenance)})"
    return f"{a.sym(s)} {verb} {a.sym(d)} on line {e.line} {mark}{a.which(d)}{sure}."


def containers(t: Task) -> bool:
    """What Compose, a Dockerfile or a pipeline starts, and what has to be there first."""
    g, a = t.g, t.a
    rows = g.edges(Relationship.kind == "configures", (Relationship.label.in_(("needs", "builds"))) | Relationship.provenance.like("command of%") | Relationship.provenance.like("started by%"), limit=200)
    g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
    g.load_files(i for e in rows for i in (e.src_file_id, e.dst_file_id))
    if not rows:
        return False
    t.did("Read what the container files and pipelines start, build and wait for")
    said = []
    needs = [e for e in rows if e.label == "needs" and e.src_symbol_id and e.dst_symbol_id]
    waiting = {e.src_symbol_id for e in needs}
    first = [i for i in dict.fromkeys(e.dst_symbol_id for e in needs) if i not in waiting]
    if first:
        said.append(f"{join([a.sym(g.symbol(i)) for i in first])} {'comes' if len(first) == 1 else 'come'} first: {'it waits' if len(first) == 1 else 'they wait'} for no other service.")
    said += [f"{a.sym(g.symbol(e.src_symbol_id))} starts after {a.sym(g.symbol(e.dst_symbol_id))} {a.at(g.file_by_id(e.src_file_id).path, e.line)}." for e in needs]
    for e in rows:
        src, dst = g.file_by_id(e.src_file_id).path, g.file_by_id(e.dst_file_id).path
        who = code(g.symbol(e.src_symbol_id).name) if e.src_symbol_id else path_code(src)
        if e.label == "builds":
            said.append(f"{who} is built from {path_code(dst)} {a.at(src, e.line)}.")
        elif e.label != "needs":
            said.append(f"{who} runs {code(e.label, 90)}, which starts {path_code(dst)} {a.at(src, e.line)}" + ("." if e.confidence >= 0.95 else " (inferred)."))
    a.say("**What the container files and pipelines start**")
    a.rows(list(dict.fromkeys(said))[:16], bool(first))
    return True


def start(t: Task) -> None:
    """The start of the program."""
    g, a = t.g, t.a
    eps = g.v.overview["entry_points"]
    if re.search(r"\b(?:services|containers|docker|compose)\b", t.c.text, re.I):
        if not containers(t):
            t.lacks("a container file with services")
            a.say("No service, build or start command was recognised in a Compose file, a Dockerfile or a pipeline of this repository.")
        return
    if not eps:
        a.say("No program entry point was found. That is normal for a library, which only runs when other code imports it.")
        t.lacks("a program entry point")
        return
    own = [e for e in eps if not re.search(r"library part|other code gets|other projects load", e["why"])] or eps
    main = [e for e in own if not is_secondary(e["file"]) and not e["file"].startswith("scripts/")] or own
    t.did("Read the entry points and what runs when the program starts")
    if re.search(r"\bwhere\b|entry", t.c.text, re.I):
        a.say(f"Execution starts in {'one place' if len(main) == 1 else count(len(main), 'place')}:")
        a.rows([f"{path_code(e['file'])} {a.cite(e['file'], e['line'], e['line'] + 12, e['file'])}: {prose(e['why'])}." for e in main[:8]], True)
    life = [x for x in g.lifecycle()["starts"] if x["steps"]]
    life = [x for x in life if x["steps"][0]["path"] in {e["file"] for e in main}] or life
    server = re.search(r"\b(?:server|service|api|backend)\b", t.c.text, re.I)
    if server:
        life.sort(key=lambda x: not re.search(r"server|web application|api|wsgi|request", x["title"], re.I))
    busy = [x for x in life if len(x["steps"]) > 1][:1 if server else 2]
    for x in busy:
        a.say(f"**{prose(x['title'])}**")
        a.rows([f"{_life(t, y)} {a.cite(y['path'], y['line'], y['line'], y['path'].rsplit('/', 1)[-1])}" + ("" if y["certainty"] == "verified" else " (inferred)") for y in x["steps"][:10]], True)
        s = next((g.symbol(y["symbol"]["id"]) for y in reversed(x["steps"]) if y["symbol"].get("id") and y["text"].startswith("The framework runs")), None)
        if s is not None:
            rows, _ = runs.steps_of(a, s, t.beginner)
            if rows:
                a.say(f"In {code(s.name)}: {' '.join(rows[:3])}")
    if not a.parts:
        a.say(f"Execution starts in {path_code(main[0]['file'])} {a.cite(main[0]['file'], main[0]['line'], main[0]['line'] + 12, main[0]['file'])}. {prose(main[0]['why'])}.")
    containers(t)
    a.say("This is read from the source; nothing was run.")


def _life(t: Task, y: dict) -> str:
    said = re.sub(r"^(Sets up|Uses files|Uses the network): (.+)$", lambda m: f"{m[1]}: {code(m[2], 90)}", plain(y["text"]), flags=re.S)
    if said == y["text"] and y["symbol"].get("name"):
        said = re.sub(rf"\b{re.escape(y['symbol']['name'])}\b", f"`{y['symbol']['name']}`", said, count=1)
    return prose(said)


_CHECKS = re.compile(r"(?i)auth|login|logged|signed|token|permission|role|guard|protect|current_?user|current_?customer|principal|credential|session_?user|require|csrf|admin|access")


_PLUMBING = re.compile(r"(?i)session$|^get_(?:db|session)|^db$|logger|cors|static|body|parser")


def protected(t: Task) -> None:
    """Which handlers have a check in front of them."""
    g, a = t.g, t.a
    eps = [e for e in g.endpoints_of() if e.symbol_id]
    if not eps:
        return list_answers.endpoints(t)
    main = [e for e in eps if not is_secondary(g.file_by_id(e.file_id).path)] or eps
    yes, no, checks = [], [], {}
    for e in main[:120]:
        found = []
        for x in guards_of(g, g.symbol(e.symbol_id)):
            about = f"{x['name']} {x['text']}"
            if _CHECKS.search(about) and not _PLUMBING.search(x["name"]):
                found.append(x)
        (yes if found else no).append((e, found))
        for x in found:
            checks.setdefault(x["name"], x)
    t.did(f"Read what runs before each of {count(len(main), 'handler')}")
    if not yes:
        a.say(f"No check that runs before a handler was recognised on any of the {count(len(main), 'endpoint')}. A check inside a handler, or one that a framework adds by configuration, would not show here.")
        t.lacks("a check before a handler")
        tr = absence.traces(g, absence.capability_of("login"))
        if not [p for p in tr.code if not absence.beside(p.path)]:
            a.say("Nothing else in the source points to a sign-in either: no login or sign-in function, no password check and no security library was found.")
        return
    a.say(f"{len(yes)} of {count(len(main), 'endpoint')} {'has' if len(yes) == 1 else 'have'} a check in front of the handler:")
    a.rows([f"{address(e)} {a.cite(g.file_by_id(e.file_id).path, e.line, e.line + 6, e.path, '', e.symbol_id)}: {join([code(x['name']) for x in f])} runs first" for e, f in yes[:20]])
    for x in list(checks.values())[:3]:
        if x["symbol"]:
            s = g.symbol(x["symbol"]["id"])
            a.say(f"{a.sym(s)}{a.which(s)}.")
            _stops(t, s)
    a.say(reasons([e for e, _ in [*yes[:20], *no[:12]]]))
    if no:
        a.say(f"No such check was found for {join([address(e) for e, _ in no[:12]])}{f' and {len(no) - 12} more' if len(no) > 12 else ''}. That does not prove that they are open: a check inside the handler would not show here.")


def before(t: Task) -> None:
    """What runs in front of one handler: middleware, filters, dependencies and decorators, in their order."""
    g, a = t.g, t.a
    route = _route(t)
    s = t.target or (g.symbol(route.symbol_id) if route is not None else None)
    if s is None:
        if REQUEST.search(t.c.text):
            return request(t)
        if g.handlers():
            return protected(t)
        hits = look(t)
        if not decline(t, "", hits):
            a.say("The question names no function or address. The closest match is below.")
            subject_answers.topic(t)
        return
    if s.kind in TYPE_KINDS:  # a controller: its handlers one by one
        kids = [m for m in g.members([s.id], 200) if m.id in g.handlers()]
        if kids:
            s = kids[0]
    found = guards_of(g, s)
    t.did(f"Read what is registered to run before {code(s.name)}: middleware, filters, dependencies and decorators")
    allowed = bool(re.search(r"\b(?:who|allowed|protected|guarded|secured|public|login|log.?in|sign.?in|token|auth\w*|permission|role)\b", t.c.text, re.I))
    checks = [x for x in found if _CHECKS.search(f"{x['name']} {x['text']}") and not _PLUMBING.search(x["name"])]
    ep = next(iter(g.endpoints_of([s.id])), None)
    of = f"{a.sym(s)}{f', which answers {address(ep)},' if ep is not None else ''}"
    if ep is not None and (doubt := reason(ep)):
        a.say(doubt.strip())
    if not found:
        t.lacks(f"anything that runs before {s.name}")
        a.say(f"No check or other step that runs before {of.rstrip(',')} was found. The search covered middleware, filters, injected dependencies and decorators that the source ties to it. Something that a framework or its configuration adds, or a check in the middle of the function, would not show here.")
        callers_ = [x for x in subject_answers.used_by(t, s) if not (x["symbol"] or x)["test"]]
        if callers_:
            a.say(f"It is reached from {join([a.link(x) for x in callers_[:4]])}, so whatever those do first happens before it.")
        return
    if allowed and not checks:
        a.say(f"No check of who is asking was found among the {count(len(found), 'step')} before {of.rstrip(',')}. That covers middleware, filters, injected dependencies and decorators that the source ties to it, not checks inside the function.")
    elif allowed:
        a.say(f"Before {of} {count(len(checks), 'check has', 'checks have')} to pass:")
    else:
        a.say(f"{count(len(found), 'step runs', 'steps run')} before {of.rstrip(',')}, in this order:")
    a.rows([_guard(t, x) for x in (checks if allowed and checks else found)[:14]], True)
    for x in (checks or found)[:3]:
        if x["symbol"].get("id"):
            _stops(t, g.symbol(x["symbol"]["id"]))
    if any(x["certainty"] != "verified" for x in found):
        a.say("Steps marked as inferred follow from how the framework is known to work, not from a call in the source.")


def _guard(t: Task, x: dict) -> str:
    a = t.a
    s = t.g.symbol(x["symbol"]["id"]) if x["symbol"].get("id") else None
    who = f"{a.sym(s)}{a.which(s)}" if s is not None else f"{code(x['name'])}, which comes from a library"
    return f"{who}, set up in {path_code(x['path'])}, line {x['line']} {a.at(x['path'], x['line'], x['name'])}" + ("" if x["certainty"] == "verified" else " (inferred)")


def _stops(t: Task, s: Symbol) -> None:
    """How a check refuses a request, when the source shows it."""
    if s.kind not in FUNCTION_KINDS:
        return
    stops = [r for r in runs.follow(t.a, s, 2, 12)["response"] if r["kind"] in ("error", "stopped")]
    if not stops:
        stops = [r | {"status": (re.search(r"(?:status_code\s*=\s*|abort\(|HttpStatus\.)(\w+)", r["text"]) or ["", ""])[1]} for r in behaviour(t.g, s)["raises"] if r["escapes"] and r["path"] == t.path(s)]
    if stops:
        r = stops[0]
        t.a.say(f"{code(s.name)} refuses the request with {('status ' + code(r['status'])) if r['status'] else code(r['text'], 80)}{runs.when([w | {'kind': ''} for w in r['when']])} {t.a.at(t.path(s), r['line'], s.name)}.")
