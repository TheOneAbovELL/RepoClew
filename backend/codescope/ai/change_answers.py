"""Answers about change and reasons: what a change affects, why something is there, what can go wrong, and how two things differ."""

from __future__ import annotations

import re

from sqlalchemy import select

from ..intel.model import FUNCTION_KINDS
from ..models import File, Relationship, Symbol
from ..services.behaviour import behaviour
from ..services.graph import BLIND, NotFound, how_sure
from . import repository, runs, subject_answers, traverse
from .addresses import address
from .compose import code, count, join, path_code, prose
from .notes import comments, sentences, written_about
from .resolve import Found
from .retrieval import GENERIC, subject, terms, tokenize
from .task import Task, decline, lead_of, look


def impact(t: Task) -> None:
    g, a = t.g, t.a
    if t.target is None:
        if t.files:
            return subject_answers.file(t)
        found = look(t, re.sub(r"\b(?:what|breaks?|affect\w*|impact|if|i|change|before|safe|can|could|remove|delete|modify)\b", " ", t.c.text, flags=re.I))
        if decline(t, "", found):
            return
        t.found = [Found("", found[0].symbol)]
        a.say(f"The question names no function, so this is about the closest match, {a.sym(found[0].symbol)}.")
    s = t.target
    im = g.impact(s)
    t.did(f"Followed everything that relies on {code(s.name)}")
    gone = bool(re.search(r"\b(?:remov|delet|drop|get rid)\w*", t.c.text, re.I))
    direct = [x for x in im["direct"] if not x["test"]]
    loads = [x for x in im["loads"] if x["depth"] == 1 and not g.file(x["path"]).is_test]
    n = len(direct) + len(loads)
    if n:
        a.say(f"{'Removing' if gone else 'Changing'} {a.sym(im['symbol'])} directly affects {count(n, 'place')}" + (f" and, through them, {count(len([x for x in im['indirect'] if not x['test']]), 'more function')}" if [x for x in im["indirect"] if not x["test"]] else "") + (". Those calls would fail." if gone else "."))
        a.say(f"**Directly affected ({n})**")
        why = {i["symbol"]["id"]: i["why"] for lv in im["levels"] for i in lv["items"] if i["symbol"]}
        a.rows([f"{a.sym(x)}{a.which(g.symbol(x['id']))}" + ("" if x["via"] in ("calls",) else f". {prose(why.get(x['id'], ''))}" if why.get(x["id"]) else "") + ("" if x["certainty"] == "verified" else " (inferred)") for x in direct[:10]]
               + [f"{path_code(x['path'])} {a.cite(x['path'], 1, 12, x['path'])}, when the file is loaded" for x in loads[: max(0, 10 - len(direct))]])
    elif im["direct"]:
        a.say(f"Only tests use {a.sym(im['symbol'])}: no call from the program itself was found. {BLIND}")
    else:
        a.say(f"No direct caller of {a.sym(im['symbol'])} was found. {t.g.blind(t.g.symbol(im['symbol']['id']))}")
        subject_answers.mentioned(a, [m for m in im["mentions"] if not m["test"]])
    far = [x for x in im["indirect"] if not x["test"]]
    if far:
        a.say(f"**Further away ({len(far)})**")
        a.rows([f"{a.sym(x)}, {x['depth']} steps away" for x in far[:6]])
    if im["endpoints"]:
        a.say("**API endpoints that could behave differently**")
        a.rows([f"{address(e)} {a.at(e['file'], e['line'], e['path'])}" for e in im["endpoints"][:8]])
    if im["tests"]:
        a.say(f"**Tests to run**: {join([path_code(x) for x in im['tests'][:6]])}{f' and {len(im['tests']) - 6} more' if len(im['tests']) > 6 else ''}.")
    else:
        a.say("No test that calls it was found." + ("" if BLIND in a.text() else f" {BLIND}"))
        subject_answers.mentioned(a, [m for m in im["mentions"] if m["test"]], "In the tests, its name is mentioned in")
    risk = im["risk"]
    a.say(f"**Risk of a change: {risk['level']}**")
    a.rows([prose(r) for r in risk["reasons"][:5]])


HOW_TESTED = {"direct": "These tests call it themselves", "request": "These tests reach it through a web request", "indirect": "These tests reach it through a helper of the tests"}


def tested(t: Task) -> None:
    """Which tests check something: called directly, reached by a request, or through a helper."""
    g, a = t.g, t.a
    s = t.target
    if s is None:
        words_ = re.sub(r"\b(?:which|what|tests?|tested|cover\w*|check\w*|should|i|run|if|when|change\w*|for|is|are|there|any)\b", " ", t.c.text, flags=re.I)
        if not subject(g, words_):
            return repository.tests(a, t.c.text)
        hits = look(t, words_)
        if decline(t, words_, hits):
            return
        s = lead_of(t, hits).symbol
        t.found = [Found("", s)]
        a.say(f"The question names no function, so this is about the closest match, {a.sym(s)}.")
    ids = g._with_members(s)
    rows = [e for i in range(0, len(ids[:2000]), 500) for e in g.edges(Relationship.dst_symbol_id.in_(ids[i:i + 500]), Relationship.kind == "tests", limit=600)]
    t.did(f"Read which tests lead to {code(s.name)}")
    if not rows:  # an index made before tests were linked still has their calls
        rows = [e for e in g.callers(s) if e.src_symbol_id and e.kind in ("calls", "requests", "renders") and g.file_by_id(e.src_file_id).is_test]
    g.load(e.src_symbol_id for e in rows)
    g.load_files(e.src_file_id for e in rows)
    if not rows:
        t.lacks(f"a test of {s.name}")
        a.say(f"No test that calls {a.sym(s)}, sends it a request or reaches it through a helper was found. That does not show that it is untested: a test that starts the whole program, or finds it by name, would not show here.")
        subject_answers.mentioned(a, [m for m in g.mentions(s)["places"] if m["test"]], "In the tests, its name is mentioned in")
        im = g.impact(s)
        if im["tests"]:
            a.say(f"Tests that reach it from further away: {join([path_code(x) for x in im['tests'][:6]])}.")
        return
    groups: dict[str, dict[tuple, Relationship]] = {}
    for e in rows:
        how = e.label if e.label in HOW_TESTED else "request" if e.kind == "requests" else "direct"
        groups.setdefault(how, {}).setdefault((e.src_symbol_id, e.src_file_id), e)
    files = list(dict.fromkeys(g.file_by_id(e.src_file_id).path for k in HOW_TESTED for e in groups.get(k, {}).values()))
    n = sum(len(x) for x in groups.values())
    a.say(f"{a.sym(s)} is reached by {count(n, 'test')} in {join([path_code(x) for x in files[:4]])}{f' and {len(files) - 4} more files' if len(files) > 4 else ''}." + (" Those are the ones to run." if re.search(r"\brun\b|\bchang", t.c.text, re.I) else ""))
    for how, words_ in HOW_TESTED.items():
        if how in groups:
            a.say(f"**{words_}**")
            found = list(groups[how].values())
            a.rows([f"{a.sym(g.symbol(e.src_symbol_id)) if e.src_symbol_id else path_code(g.file_by_id(e.src_file_id).path)}, line {e.line} of {path_code(g.file_by_id(e.src_file_id).path)} {a.at(g.file_by_id(e.src_file_id).path, e.line)}" + ("" if how_sure(e.confidence) == "verified" else " (inferred)") for e in found[:10]])
            if len(found) > 10:
                a.say(f"{len(found) - 10} more are not listed here.")
    a.say("What they check, and whether they pass, is only known by running them.")


def why(t: Task) -> None:
    """A reason is only given when an author wrote one. What the code does is offered next to it, as what it is."""
    g, a = t.g, t.a
    if t.folder and t.target is None:
        return subject_answers.folder(t)
    s = t.target
    named = {x for x in tokenize(s.name)} if s is not None else set()
    marks = [m for m in re.findall(r"\b\d[\d_]{2,}\b|\b[A-Z][A-Za-z\-]+\b", t.c.text) if m.lower() not in ("why",) and (s is None or m != s.name)]
    if s is None and (spot := _value(t, marks)) is not None:
        return _explain_value(t, spot)
    if s is None:
        hits = look(t)
        if decline(t, "", hits):
            return
        s = lead_of(t, hits).symbol
    asked = {x for x in terms(t.c.text) if x not in named and x not in GENERIC and x not in ("exist", "there", "need")}
    if not _line_with(t, s, marks) and (work := subject_answers.carried_out(t, s)):
        s = work[0]
    t.did(f"Read the comments and documentation of {code(s.name)}, and the conditions in it")
    notes = [(txt, x, y) for txt, x, y in comments(g, s)]
    about = [n for n in notes if asked & set(tokenize(n[0]))]
    if not about:  # with the general words as well, when the telling ones lead nowhere
        asked |= {x for x in terms(t.c.text) if x not in named}
        about = [n for n in notes if len(asked & set(tokenize(n[0]))) >= (1 if len(tokenize(n[0])) <= 14 else 2)]
    line = _line_with(t, s, marks or [w for k, w in terms(t.c.text).items() if k in asked])
    if line and (reason := _condition(t, s, line)):
        a.say(reason)
    text, first, last = written_about(g, s)
    if about:
        n = max(about, key=lambda n: (len(asked & set(tokenize(n[0]))), -len(tokenize(n[0]))))
        a.say(f"The author's comment on line {n[1]} says: “{prose(n[0][:400])}” {a.cite(t.path(s), n[1], n[2], s.name)}")
    said = sentences(text, 520, 4)
    if said:
        a.say(f"The documentation of {a.sym(s)} says: “{' '.join(prose(x) for x in said)}”")
    elif not a.parts:
        a.say(f"The source does not say why {a.sym(s)} exists: it has no documentation, and no comment gives a reason.")
    if not (line or about):
        if not said:
            rows, _ = runs.steps_of(a, s, t.beginner)
            if rows:
                a.say("What it does can be read from its steps:")
                a.rows(rows[:8], True)
        subject_answers.where_used(t, s, brief=True)
    elif not about and not said:
        a.say("No comment gives a reason beyond that.")


def _line_with(t: Task, s: Symbol, words_: list[str]) -> int:
    f = t.g.file_by_id(s.file_id)
    skip = written_about(t.g, s)[2]
    for w in words_:
        for n, text in enumerate(t.g.lines(f, s.start_line, s.end_line).splitlines(), s.start_line):
            if n > min(skip, s.end_line) and re.search(rf"(?<![A-Za-z0-9]){re.escape(w)}", text, re.I):
                return n
    return 0


def _condition(t: Task, s: Symbol, line: int) -> str:
    """Under which condition a line runs, and for an error that is caught there, where it comes from."""
    g, a, f = t.g, t.a, t.g.file_by_id(s.file_id)
    text = g.lines(f, line, line).strip()
    if s.kind not in FUNCTION_KINDS:
        return ""
    if re.match(r"(?:#|//|\*|/\*|\"\"\")", text):
        return ""
    b = behaviour(g, s)
    raised = next((r for r in b["raises"] if r["line"] <= line <= r["line"] + r["text"].count("\n") and r["path"] == f.path), None)
    out = f"Line {line} of {a.sym(s)} is {code(text, 110)} {a.at(f.path, line, s.name)}."
    held = raised["when"] if raised else []
    if held:
        out += f" It runs{runs.when([x | {'kind': 'exception' if x['text'].startswith(('except', 'catch', 'rescue')) else ''} for x in held]).replace(' (only', ' only').rstrip(')')}."
        caught = re.search(r"(?:except|catch|rescue)\s*\(?\s*([\w.]+)", held[-1]["text"])
        if caught:
            name = caught[1].rsplit(".", 1)[-1]
            err = t.resolver.named(name).symbol
            if err is not None:
                source = [r for r in b["raises"] if r["type"].endswith(name)]
                out += f" {a.sym(err)}{a.which(err).replace(', which', ' means that it', 1) if a.which(err).startswith(', which') else a.which(err)}."
                rows, _ = traverse.places(g, name, rf"\b(?:raise|throw(?:\s+new)?)\s+(?:\w+\.)*{re.escape(name)}\b", 40)
                rows = [p for p in rows if not p.test and p.symbol is not None]
                if rows:
                    p = rows[0]
                    out += f" It is raised in {a.sym(p.symbol)}: {code(p.text, 110)} {a.at(p.path, p.line, p.symbol.name)}."
                elif source:
                    out += f" It is raised in {code(source[0]['raised_in']['name'])}."
    return out


def _value(t: Task, marks: list[str]) -> traverse.Place | None:
    """Where a number that the question mentions is written, whatever separators either of them uses."""
    for m in marks:
        if not m[0].isdigit():
            continue
        digits = m.replace("_", "")
        forms = dict.fromkeys([m, digits, f"{int(digits):_}", f"{int(digits):,}"])
        for x in forms:
            rows = [p for p in traverse.places(t.g, x, rf"(?<!\d){re.escape(x)}(?!\d)", 40)[0] if not p.test and not p.prose]
            if rows:
                return rows[0]
    return None


def _explain_value(t: Task, p: traverse.Place) -> None:
    g, a = t.g, t.a
    f = g.file(p.path)
    near = g.lines(f, p.line - 2, p.line - 1).splitlines()
    note = " ".join(x.strip("#/* ") for x in near if re.match(r"\s*(?:#|//|\*)", x))
    after = re.search(r"\s(?:#|//)\s*(.+)$", g.lines(f, p.line, p.line))
    note = f"{note} {after[1] if after else ''}".strip()
    a.say(f"The value is set in {path_code(p.path)}, line {p.line}: {code(p.text, 100)} {a.at(p.path, p.line)}.")
    a.say(f"The author's comment there says: “{prose(note[:300])}”" if note else "The source gives no reason for the number: there is no comment next to it.")
    name = re.match(r"(?:const|let|var|final|static|public|private|\s)*\s*([A-Za-z_]\w*)\s*[:=]", p.text)
    if name:
        rows = [q for q in traverse.places(g, name[1], rf"\b{re.escape(name[1])}\b", 60)[0] if (q.path, q.line) != (p.path, p.line) and not q.test and q.symbol is not None]
        seen = {q.symbol.id: q for q in rows}
        if seen:
            a.say(f"What can be read is where it is used: {join([f'in {a.sym(q.symbol)}{a.which(q.symbol)}, on line {q.line}' for q in list(seen.values())[:4]])}.")


FAILS = re.compile(r"\b(?:fail\w*|wrong|errors?|invalid|missing|declin\w*|empty|crash\w*|exceptions?|reject\w*|expir\w*|not found|unavailable|down|timeouts?|times out|refus\w*|raises?|throws?|thrown|raised)\b", re.I)


def failure(t: Task) -> None:
    """What can go wrong, and who deals with it."""
    g, a = t.g, t.a
    roots = [t.target] if t.target is not None else []
    if not roots:
        rest = FAILS.sub(" ", re.sub(r"\b(?:something|goes|what|if|happens)\b", " ", t.c.text))
        if t.before is not None:
            roots = [t.before]
        else:
            hits = look(t, rest if subject(g, rest) else t.c.text)
            if decline(t, rest, hits):
                return
            roots = [h.symbol for h in hits if h.symbol.kind in FUNCTION_KINDS and h.score >= 0.3 * hits[0].score][:6] or [hits[0].symbol]
    rows, seen, limits, names = [], set(), {}, []
    word = {x for x in tokenize(t.c.text)}
    for s in roots:
        if len(rows) >= 8:
            break
        b = behaviour(g, s)
        found = [r for r in b["raises"] if (r["path"], r["line"]) not in seen]
        if found:
            names.append(s)
        limits |= dict.fromkeys(b["limits"])
        for r in found[:8]:
            seen.add((r["path"], r["line"]))
            err = t.resolver.named(r["type"].rsplit(".", 1)[-1]).symbol if re.fullmatch(r"[\w.:]+", r["type"]) else None
            what_ = f"{a.sym(err)}{a.which(err)}" if err is not None and not t.is_test(err) else code(r["type"]) if re.fullmatch(r"[\w.:]+", r["type"]) else r["type"].capitalize()
            by = r["handled_by"]
            dealt = f" It is caught in {code(by['name'])}{' ' + a.at(by['path'], by['line']) if by['path'] else ''} ({prose(by['text'][:1].lower() + by['text'][1:])})." if by else " No handler for it was found in the functions that lead here." if r["escapes"] else ""
            in_ = r["raised_in"] or {}
            rows.append((-len(word & set(tokenize(f"{r['type']} {r['text']} {a.about(err)[0] if err is not None else ''}"))), f"{what_}, raised in {code(in_.get('name', s.name))} {a.at(r['path'], r['line'], r['type'])}{runs.when([w | {'kind': 'exception' if w['text'].startswith(('except', 'catch', 'rescue')) else ''} for w in r['when']])}.{dealt}"))
    t.did("Read which errors are raised, under which condition, and where they are caught")
    if rows:
        rows.sort(key=lambda x: x[0])
        a.say(f"{join([a.sym(s) for s in names[:3]])} can end in {count(len(rows), 'error')} that the source shows:")
        a.rows([r for _, r in rows[:8]])
    else:
        a.say(f"No error raised on purpose was found in {join([a.sym(s) for s in roots[:3]])} or in what {'it calls' if len(roots) == 1 else 'they call'}. Errors that are handed back as values, or shown as messages, are not in that search.")
        if t.target is None and t.before is None:
            a.say("This is the code closest to the question:")
            return subject_answers.topic(t)
    if x := next((x for x in limits if "libraries raise" in x), ""):
        a.say(x)


def compare(t: Task) -> None:
    g, a = t.g, t.a
    left, right = (t.resolver.phrase(p, "type" if re.search(rf"\b(?:a|an)\s+{re.escape(p)}\b", t.c.text, re.I) else "") for p in t.c.about[:2])
    if right.symbol is None and right.hint and left.symbol is not None:  # "make_response in helpers and in app"
        right = t.resolver.named(left.symbol.name, right.hint)
    if left.symbol is None or right.symbol is None or left.symbol.id == right.symbol.id:
        lost = [f.phrase for f in (left, right) if f.symbol is None]
        if lost:
            for p in lost:
                t.lacks(p)
            a.say(f"Nothing called {join([f'“{prose(p)}”' for p in lost])} was found in this repository, so there is nothing to compare.")
        else:
            a.say(f"Both names lead to the same definition, {a.sym(left.symbol)}.")
        return
    t.found = [left, right]
    x, y = left.symbol, right.symbol
    t.did(f"Read {code(x.name)} and {code(y.name)}, what they call and how they are linked")
    label = (lambda s: f"{a.sym(s)} in {path_code(t.path(s))}") if x.name == y.name else a.sym
    way = [e for e in g.edges(Relationship.src_symbol_id.in_([x.id, y.id]), Relationship.dst_symbol_id.in_([x.id, y.id]), Relationship.kind.in_(traverse.STEPS)) if e.src_symbol_id != e.dst_symbol_id]
    if way:
        e = way[0]
        s, d = g.symbol(e.src_symbol_id), g.symbol(e.dst_symbol_id)
        a.say(f"{label(s)} builds on the other: it calls {label(d)} on line {e.line} {a.at(g.file_by_id(e.src_file_id).path, e.line, s.name)}{'' if how_sure(e.confidence) == 'verified' else ' (inferred)'}.")
    for s in (x, y):
        text = sentences(written_about(g, s)[0], 420, 3)
        said = " ".join(prose(z) for z in text) or "The source does not describe it."
        a.say(f"**{prose(s.name)}** ({path_code(t.path(s))}) {a.cite(t.path(s), s.start_line, s.end_line, s.name, '', s.id, s.name)}: {said}")
    if x.kind in FUNCTION_KINDS and y.kind in FUNCTION_KINDS:
        calls = [{e.dst_symbol_id for e in g.callees(s) if e.kind in traverse.STEPS and e.dst_symbol_id and e.provenance != "passed as a value"} - {x.id, y.id} for s in (x, y)]
        g.load(calls[0] | calls[1])
        both, only = calls[0] & calls[1], [calls[0] - calls[1], calls[1] - calls[0]]
        if both:
            a.say(f"Both use {join([a.sym(g.symbol(i)) for i in sorted(both)[:4]])}.")
        for s, ids in zip((x, y), only, strict=True):
            if ids:
                a.say(f"Only {code(s.name)}{'' if x.name != y.name else f' in {path_code(t.path(s))}'} uses {join([a.sym(g.symbol(i)) for i in sorted(ids)[:5]])}.")
        if not calls[0] and not calls[1] or not a.about(x)[0]:
            for s in (x, y):
                rows, _ = runs.steps_of(a, s, t.beginner)
                if rows:
                    a.say(f"Steps of {code(s.name)}{'' if x.name != y.name else f' in {path_code(t.path(s))}'}:")
                    a.rows(rows[:6], True)


def versions(t: Task) -> None:
    from ..services import compare as compare_

    g, a = t.g, t.a
    numbers = [int(n) for n in re.findall(r"\bversions?\s+(\d+)|\b(?:and|to|with)\s+(\d+)\b", t.c.text) for n in n if n]
    try:
        out = compare_.between(g, numbers[0] if numbers else None, numbers[1] if len(numbers) > 1 else None)
    except NotFound as exc:
        a.say(f"{exc} Import a newer state of the repository to compare the two.")
        t.lacks("a second version")
        return
    t.did(f"Compared version {out['from']} with version {out['to']}")
    n = out["counts"]["files"]
    a.say(f"From version {out['from']} to version {out['to']}, {count(n, 'file')} and {count(len(out['symbols']), 'function or type', 'functions and types')} changed.")
    known = {p for p in g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.path.in_([f["path"] for f in out["files"][:200]])))}
    rows = [f"{path_code(f['path'])} was {f['change']}{' ' + a.cite(f['path'], 1, 20, f['path']) if f['path'] in known else ''}" for f in out["files"][:8]]
    if rows:
        a.say("**Files**")
        a.rows(rows)
    words_ = {"added": "is new", "removed": "was removed", "signature": "takes other parameters", "body": "works differently inside", "moved": "was moved"}
    rows = []
    for x in out["symbols"][:12]:
        s = x["symbol"]
        rows.append(f"{a.sym(s) if s.get('id') and s.get('path') in known and x['change'] != 'removed' else code(s['name'])} {words_.get(x['change'], x['change'])}")
    if rows:
        a.say("**Functions and types**")
        a.rows(rows)
    if out["endpoints"]:
        a.say("**Endpoints**")
        a.rows([f"**{e['method']} {prose(e['path'])}**: {prose(e['text'] or e['change'])}" for e in out["endpoints"][:8]])
    if out["risks"]:
        a.say("**Look at these first**")
        a.rows([prose(r["text"]) for r in out["risks"][:6]])
