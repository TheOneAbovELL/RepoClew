"""The story of a file, a folder or the whole repository: what its parts are, how they work together, and what depends on them."""

from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import select

from ..intel import naming
from ..intel.explain import join, sentence, words
from ..intel.model import FUNCTION_KINDS
from ..intel.texts import say
from ..models import File, Relationship, Symbol
from . import flows
from . import story_facts as facts
from .graph import CONTAINER_KINDS, STEPS, RepoGraph, how_sure
from .impact import covering
from .story_code import LAYER, step_line
from .story_text import Story, code, low, many, names, spoken, titled, trigger, unnamed

MAX_FILES, MAX_SYMBOLS = 3000, 900
CODE_LAYERS = {"API", "Interface", "Logic", "Data", "Feature"}


def _ref(g: RepoGraph, s: Symbol) -> dict:
    r = g.ref(s)
    return {k: r[k] for k in ("id", "name", "kind", "path", "start", "end", "summary", "summary_source", "test")}


def _said(ref: dict) -> str:
    return facts.tidy(ref["summary"], 150) if ref["summary_source"] == "documentation" else ""


def _parts(g: RepoGraph, files: list[File]) -> list[dict]:
    """Functions and types at the top of these files, the most connected files first."""
    ids = [f.id for f in files[:40]]
    rows = list(g.db.scalars(select(Symbol).where(Symbol.file_id.in_(ids), Symbol.parent_id.is_(None), Symbol.kind.not_in(CONTAINER_KINDS)).order_by(Symbol.file_id, Symbol.start_line).limit(MAX_SYMBOLS))) if ids else []
    place = {i: n for n, i in enumerate(ids)}
    return [r | {"said": _said(r)} for r in (_ref(g, s) for s in sorted(rows, key=lambda s: (place[s.file_id], s.start_line)))]


def _inner(g: RepoGraph, file_ids: list[int]) -> list[dict]:
    """How the parts inside use each other: calls between functions, the most used target first."""
    rows = g.edges(Relationship.src_file_id.in_(file_ids[:200]), Relationship.dst_file_id.in_(file_ids[:200]), Relationship.kind.in_(STEPS), Relationship.src_symbol_id.is_not(None), Relationship.dst_symbol_id.is_not(None), Relationship.confidence >= 0.75, limit=1500)
    known = g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
    g.load_files(e.src_file_id for e in rows)
    used: Counter = Counter(e.dst_symbol_id for e in rows)
    out, seen = [], set()
    for e in sorted(rows, key=lambda e: (-used[e.dst_symbol_id], e.line)):
        a, b = known.get(e.src_symbol_id), known.get(e.dst_symbol_id)
        if a is None or b is None or a.id == b.id or b.id in seen or b.name.startswith("__"):
            continue
        seen.add(b.id)
        out.append({"from": _ref(g, a), "to": _ref(g, b), "uses": used[b.id], "path": g.file_by_id(e.src_file_id).path, "line": e.line, "certainty": how_sure(e.confidence)})
    return out[:12]


def _outside(g: RepoGraph, file_ids: list[int], arriving: bool) -> list[dict]:
    """Files on the other side of the imports and calls of these files, the most connected first."""
    if arriving:
        rows = g.arriving(file_ids, 800)[0]
    else:
        rows = g.leaving(file_ids, ("imports", *STEPS), 800)
    g.load_files([*file_ids[:20], *(i for e in rows for i in (e.src_file_id, e.dst_file_id))])
    own_aside = all(facts.aside(g.file_by_id(i).path) for i in file_ids[:20])
    count: Counter = Counter()
    first: dict[int, Relationship] = {}
    for e in rows:
        other = e.src_file_id if arriving else e.dst_file_id
        count[other] += 1
        first.setdefault(other, e)
    out = [{"path": g.file_by_id(i).path, "summary": facts.about(g.file_by_id(i)), "test": g.file_by_id(i).is_test or facts.aside(g.file_by_id(i).path) and not own_aside, "count": n, "at": g.file_by_id(first[i].src_file_id).path, "line": first[i].line, "certainty": how_sure(first[i].confidence)} for i, n in count.most_common(200)]
    return sorted(out, key=lambda x: x["test"])


def gather(g: RepoGraph, path: str) -> dict:
    """Facts about a file (or a folder), for all levels."""
    files = g.files_under(path, MAX_FILES)
    single = len(files) == 1 and files[0].path == path
    ranked = sorted(files, key=lambda f: (facts.aside(f.path), -f.importance, f.path))
    ids = [f.id for f in ranked]
    f = ranked[0]
    parts = _parts(g, ranked)
    symbols = g.symbols_of(ids[:60], MAX_SYMBOLS)
    top = [s for s in g.symbols_in(f, limit=1) if s.doc] if single else []
    head = facts.comments(g, f, 1, 25)[:1] if single and f.parsed else []
    module = next((m for m in g.v.overview.get("modules", []) if m["path"] == path), None) if not single else facts._module(g, path)
    tests = covering(g, symbols[:500], 12) if symbols else []
    return {"single": single, "path": path, "files": [{"path": x.path, "summary": facts.about(x), "lines": x.lines, "test": x.is_test, "language": x.language} for x in ranked[:60]], "count": len(files), "lines": sum(x.lines for x in files), "tests_inside": sum(x.is_test for x in files),
            "parts": parts, "inner": _inner(g, ids), "users": _outside(g, ids, True) if path else [], "needs": _outside(g, ids, False) if path else [], "endpoints": [g.endpoint_ref(e) for i in ids[:30] for e in g.endpoints_of(file_id=i)][:30], "head": head, "doc_line": top[0].start_line if top else 1,
            "module": module or {}, "tests": tests, "past": facts.past(g, path) if single else {}, "way": facts.way(g, symbols, facts.aside(f.path)), "parsed": any(x.parsed for x in files), "note": f.note if single else "", "reach": facts._reach(g, symbols) if symbols else {"direct": 0, "all": 0, "more": False, "files": [], "endpoints": [], "tests": []}}


# ---- file and folder ------------------------------------------------------------------
def tell_place(st: Story, k: dict) -> None:
    path, single = k["path"], k["single"]
    short_name = path.rsplit("/", 1)[-1]
    thing = "file" if single else "folder"
    own = k["files"][0]
    home = own["path"]
    said = own["summary"] if single else (k["module"].get("summary", "") if not re.match(r"\d+ files?\. Most connected", k["module"].get("summary", "")) else "")
    program = [p for p in k["parts"] if not p["test"]] or k["parts"]
    program = [p for p in program if not re.search(r"(Error|Exception)$", p["name"])] or program  # the errors belong to the parts that raise them
    failing = {p["id"] for p in k["parts"]} - {p["id"] for p in program}
    k = k | {"inner": [x for x in k["inner"] if x["to"]["id"] not in failing and not x["to"]["test"]] or []}
    functions = [p for p in program if p["kind"] in FUNCTION_KINDS]
    types = [p for p in program if p["kind"] not in FUNCTION_KINDS]
    users, needs = [u for u in k["users"] if not u["test"]], [n for n in k["needs"] if not n["test"]]
    layer = k["module"].get("layer", "")
    size = {"beginner": say("story_place.it-is-a-with", thing, many(len(program), 'part')) if program else say("story_place.it-is-a", thing), "learner": say("story_place.the-holds", thing, join([x for x in (many(len(functions), 'function') if functions else '', many(len(types), 'type') if types else '') if x]) or say("story_place.no-functions-or-types")),
            "intermediate": f"{many(k['lines'], 'line')}" + ("" if single else say("story_place.in", many(k['count'], 'file'))) + say("story_place.used-by-outside-it", many(len(users), 'file')), "advanced": say("story_place.layer-depends-on-and-depend-on", layer or 'not known', many(len(needs), 'file'), many(len(users), 'file'), say("story_place.s") if len(users) == 1 else ''),
            "deep": say("story_place.outside-can-reach-it-and-cover", many(k['reach']['all'], 'function'), many(len({t['path'] for t in k['tests']}), 'test file'), say("story_place.s") if len({t['path'] for t in k['tests']}) == 1 else '')}[st.level]
    st.short = f"{sentence(said) + ' ' if said else ''}{sentence(size)}"
    # what
    if st.easy:
        for p in [p for p in program if p["said"]][:2]:
            told = naming.clause(unnamed(p["said"], p["name"]))
            st.add("what", say("story_place.one-part", told) if told else say("story_place.one-part-is-described-like-this", low(p['said'])), p["path"], p["start"], source="documentation")
        if k["endpoints"]:
            st.add("what", say("story_place.it-answers-of-request-from-outside", many(len(k['endpoints']), 'kind')), k["endpoints"][0]["file"], k["endpoints"][0]["line"], k["endpoints"][0]["certainty"])
    elif st.level == "learner":
        for p in ([p for p in program if p["said"]] or program)[:4]:
            st.add("what", say("story_place.is-a", code(p['name']), p['kind']) + (f": {low(p['said'])}" if p["said"] else ""), p["path"], p["start"], source="documentation" if p["said"] else "code")
    elif st.level == "intermediate":
        for e in k["endpoints"][:4]:
            st.add("what", say("story_place.is-answered-by", e['method'], code(e['path']), code(e['handler'])) + (f"; {e['note']}" if e["note"] else ""), e["file"], e["line"], e["certainty"])
        public = [p for p in program if not p["name"].startswith("_")]
        if public:
            st.add("what", say("story_place.it-offers", names([p['name'] for p in public], 7)), public[0]["path"], public[0]["start"])
        for x in [] if single else k["files"][:3]:
            st.add("what", f"{code(x['path'].rsplit('/', 1)[-1])}: {low(x['summary'])}" if x["summary"] else "", x["path"], 1)
    elif st.level == "advanced":
        heavy = [p for p in k["parts"] if p["end"] - p["start"] >= 60]
        if heavy:
            big = max(heavy, key=lambda p: p["end"] - p["start"])
            st.add("what", say("story_place.its-largest-part-is-with-lines", code(big['name']), big['end'] - big['start'] + 1, many(len(heavy), 'part'), say("story_place.has") if len(heavy) == 1 else say("story_place.have")), big["path"], big["start"])
        hidden = [p for p in program if p["name"].startswith("_")]
        if hidden:
            st.add("what", say("story_place.marked-as-internal-the-other-can", names([p['name'] for p in hidden]), say("story_place.is") if len(hidden) == 1 else say("story_place.are"), len(program) - len(hidden)), hidden[0]["path"], hidden[0]["start"])
        waiting = [p for p in k["parts"] if p["id"] in failing]
        if waiting:
            st.add("what", say("story_place.its-own-of-error", say("story_place.type") if len(waiting) == 1 else say("story_place.types"), names([p['name'] for p in waiting])), waiting[0]["path"], waiting[0]["start"])
    else:
        if k["inner"]:
            x = k["inner"][0]
            st.add("what", say("story_place.its-centre-is-inside-use-it", code(x['to']['name']), many(x['uses'], 'place'), say("story_place.s") if x['uses'] == 1 else ''), x["to"]["path"], x["to"]["start"], x["certainty"])
        lonely = [p for p in functions if p["id"] not in {x["to"]["id"] for x in k["inner"]} | {x["from"]["id"] for x in k["inner"]}]
        if lonely and k["inner"]:
            st.add("what", say("story_place.no-link-to-the-rest-of", names([p['name'] for p in lonely]), say("story_place.has") if len(lonely) == 1 else say("story_place.have"), thing), lonely[0]["path"], lonely[0]["start"], "inferred")
    if not st.points["what"]:
        st.add("what", say("story_place.it-contains", names([p['name'] for p in program], 4)) if program else say("story_place.it-holds-text-or-settings-and"), home, program[0]["start"] if program else 1)
    # why
    if k["head"] and st.level in ("learner", "intermediate") and facts.REASON.search(k["head"][0]["text"]):
        st.add("why", say("story_place.it-begins-with-this-remark", k['head'][0]['text'].rstrip('.')), home, k["head"][0]["line"], source="documentation")
    if users:
        u = users[0]
        text = {"beginner": say("story_place.what-is-in-here", say("story_place.another-file-needs") if len(users) == 1 else say("story_place.other-files-need", len(users))) + (say("story_place.one-of-them-has-this-task", low(u['summary'])) if u["summary"] else ""), "learner": say("story_place.import-it-so-this-code-need", names([x['path'].rsplit('/', 1)[-1] for x in users]), say("story_place.s") if len(users) == 1 else ''), "intermediate": say("story_place.uses-it-most-in", code(u['path']), many(u['count'], 'place')) + (f": {low(u['summary'])}" if u["summary"] else ""),
                "advanced": say("story_place.it-serves", many(len({x['path'].rpartition('/')[0] for x in users}), 'other folder'), names(sorted({x['path'].rpartition('/')[0] or '(top level)' for x in users})), say("story_place.so-it-is-a-shared-base") if len({x['path'].rpartition('/')[0] for x in users}) > 2 else ''), "deep": say("story_place.its-reason-lies-with-its-users", many(sum(x['count'] for x in users), 'link'), many(len(users), 'file'))}[st.level]
        st.add("why", text, u["at"], u["line"], "inferred" if st.level in ("advanced", "deep") else u["certainty"])
    elif k["way"]["flow"]:
        fl = k["way"]["flow"]
        st.add("why", {"beginner": say("story_place.it-is-needed-when", trigger(fl, 'beginner')[1]), "learner": say("story_place.the-program-comes-here-when", trigger(fl, 'learner')[1]), "intermediate": say("story_place.it-takes-part-in", fl['name']), "advanced": say("story_place.go-through-it", many(k['way']['count'], 'main flow'), say("story_place.es") if k['way']['count'] == 1 else ''), "deep": say("story_place.it-is-reached-from-outside-through", join([f"“{n}”" for n in k['way']['names'][:2]]))}[st.level], fl["path"], fl["line"], "inferred")
    elif layer in LAYER:
        st.add("why", say("story_place.it-is-in-the-part-of", LAYER[layer]), home, 1, "inferred")
    if not said and not k["head"]:
        st.missing(say("story_place.the-source-does-not-say-what", thing, code(short_name or path)))
    # how
    for x in k["inner"][: {"beginner": 2, "learner": 4, "intermediate": 3}.get(st.level, 0)]:
        a, b = x["from"], x["to"]
        if st.easy:
            told = naming.clause(unnamed(_said(b), b["name"]))
            st.add("how", say("story_place.one-part-asks-another-one-for", told) if told else say("story_place.the-part-asks-for-help", code(a['name']), code(b['name'])), x["path"], x["line"], x["certainty"], "documentation" if told else "code")
        elif st.level == "learner":
            st.add("how", say("story_place.calls", code(a['name']), code(b['name'])) + (say("story_place.which", naming.clause(unnamed(_said(b), b["name"]))) if _said(b) and naming.clause(unnamed(_said(b), b["name"])) else ""), x["path"], x["line"], x["certainty"])
        else:
            st.add("how", say("story_place.is-shared-by-inside-for-example", code(b['name']), many(x['uses'], 'call'), code(a['name'])), x["path"], x["line"], x["certainty"])
    data = k["way"]["flow"].get("touches", {}).get("data", []) if k["way"]["flow"] else []
    if st.level in ("intermediate", "advanced") and data:
        fl = k["way"]["flow"]
        st.add("how", say("story_place.the-main-flow-through-it-works", names([d['name'] for d in data])), fl["path"], fl["line"], "inferred")
    if st.level == "advanced" and needs:
        st.add("how", say("story_place.it-leans-on", names([n['path'] for n in needs])), needs[0]["at"], needs[0]["line"], needs[0]["certainty"])
    if st.level == "deep":
        for u in [u for u in users if any(n["path"] == u["path"] for n in needs)][:2]:
            st.add("how", say("story_place.it-and-depend-on-each-other", code(u['path'])), u["at"], u["line"], u["certainty"])
        for x in k["past"].get("together", [])[:2] if k["past"] else []:
            if not x["linked"]:
                st.add("how", say("story_place.it-often-changes-together-with-although", code(x['path'])), x["path"], 1, "inferred")
        weak = [x for x in k["inner"] if x["certainty"] == "inferred"]
        if weak:
            st.add("how", say("story_place.the-link-from-to-is-inferred", code(weak[0]['from']['name']), code(weak[0]['to']['name'])), weak[0]["path"], weak[0]["line"], "inferred")
    if not st.points["how"]:
        if single:
            text = {"beginner": say("story_place.its-parts-do-not-need-each"), "learner": say("story_place.its-functions-and-types-do-not"), "intermediate": say("story_place.no-calls-between-its-parts-were"), "advanced": say("story_place.it-has-no-inner-structure-its"), "deep": say("story_place.because-nothing-inside-is-linked-only")}[st.level]
            st.add("how", text if len(program) > 1 else say("story_place.it-is-one-piece-read-from") if k["parsed"] else "", home, 1, "inferred")
        elif len(k["files"]) > 1:
            st.add("how", say("story_place.start-with-most-of-the-others", code(k['files'][0]['path'])), home, 1, "inferred")
    # where
    folder = path.rpartition("/")[0]
    if st.easy and layer in LAYER:
        st.add("where", say("story_place.it-is-in-the-part-of", LAYER[layer]), home, 1, "inferred")
    elif st.level == "learner":
        st.add("where", say("story_place.it-is-in-the-folder", code(folder)) if folder else say("story_place.it-is-at-the-top-of"), home, 1)
        if needs:
            st.add("where", say("story_place.it-brings-in-code-from", names([n['path'].rsplit('/', 1)[-1] for n in needs])), needs[0]["at"], needs[0]["line"], needs[0]["certainty"])
    elif st.level == "intermediate":
        for u in users[:3]:
            st.add("where", say("story_place.uses-it", code(u['path'])) + (f": {low(u['summary'])}" if u["summary"] else ""), u["at"], u["line"], u["certainty"])
    elif st.level == "advanced":
        st.add("where", say("story_place.in-the-layer-with-users-in", layer, names(sorted({u['path'].rpartition('/')[0] or '(top level)' for u in users}))) if layer and users else say("story_place.in-the-layer", layer) if layer else "", home, 1, "inferred")
    elif st.level == "deep" and k["reach"]["endpoints"]:
        st.add("where", say("story_place.depend-on-it-such-as", many(len(k['reach']['endpoints']), 'web address', 'web addresses'), say("story_place.s") if len(k['reach']['endpoints']) == 1 else '', code(k['reach']['endpoints'][0]['method'] + ' ' + k['reach']['endpoints'][0]['path'])), k["reach"]["endpoints"][0]["file"], k["reach"]["endpoints"][0]["line"], "inferred")
    if not st.points["where"]:
        st.add("where", say("story_place.it-is", 'in ' + code(folder) if folder else say("story_place.at-the-top-of-the-repository")) + ("" if users or st.easy else "; no other file was found that uses it"), home, 1, "inferred")
    # what if
    tests = list({t["path"]: t for t in k["tests"]}.values())
    if users:
        st.add("whatif", {"beginner": say("story_place.a-mistake-in-here-can-be", many(len(users), 'other file')), "learner": say("story_place.if-a-name-in-it-changes", code(users[0]['path'])), "intermediate": say("story_place.a-change-can-be-felt-in", names([u['path'] for u in users])), "advanced": say("story_place.a-change-reaches-directly-and-in", many(k['reach']['direct'], 'function'), f"{k['reach']['all']:,}", say("story_place.or-more") if k['reach']['more'] else ''), "deep": say("story_place.every-one-of-the-that-use", many(len(users), 'file'), say("story_place.s") if len(users) == 1 else '')}[st.level],
               users[0]["at"], users[0]["line"], "inferred" if st.level in ("beginner", "advanced", "deep") else users[0]["certainty"])
    else:
        st.add("whatif", say("story_place.no-other-code-was-found-that") if not st.easy else say("story_place.if-it-changed-no-other-part"), home, 1, "inferred")
    if tests and st.level in ("learner", "intermediate"):
        st.add("whatif", say("story_place.the-tests-in-would-show-a", names([t['path'] for t in tests])), tests[0]["path"], tests[0]["line"], tests[0]["certainty"], "tests")
    elif st.level == "deep" and program:
        direct = [t for t in k["tests"] if t["how"] == "direct"]
        st.add("whatif", say("story_place.only-call-it-directly", many(len(direct), 'test'), say("story_place.s") if len(direct) == 1 else '') if direct else say("story_place.no-test-calls-it-directly-so"), direct[0]["path"] if direct else home, direct[0]["line"] if direct else 1, "inferred", "tests")
    if not tests and program and not all(p["test"] for p in program):
        st.missing(say("story_place.no-test-that-covers-was-found", code(short_name or path)))
    if k["note"]:
        st.missing(k["note"])
    _road(st, k["way"], {p["id"] for p in k["parts"]})
    # questions and next
    centre = k["inner"][0]["to"] if k["inner"] else (program[0] if program else None)
    st.ask(say("story_place.where-should-i-begin-in", code(short_name)) if st.level in ("beginner", "learner") else say("story_place.what-does-offer-to-other-files", code(short_name)), "ask", None, path)
    if centre:
        st.ask(say("story_place.what-does-do", code(centre['name'])), "story", centre["id"], centre["path"])
    if k["inner"]:
        x = k["inner"][-1]
        st.ask(say("story_place.why-does-need", code(x['from']['name']), code(x['to']['name'])), "flow", x["from"]["id"], x["path"])
    st.ask(say("story_place.who-uses", code(short_name)) if st.level != "deep" else say("story_place.which-files-break-if-is-split", code(short_name)), "change", None, path)
    if k["endpoints"]:
        e = k["endpoints"][0]
        st.ask(say("story_place.what-happens-when-is-asked-for", e['method'], code(e['path'])), "flow", e["symbol_id"], e["file"])
    if users:
        st.ask(say("story_place.what-does-need-from-it", code(users[0]['path'].rsplit('/', 1)[-1])), "story", None, users[0]["path"])
    st.ask(say("story_place.which-parts-of-are-tested", code(short_name)) if st.level in ("intermediate", "advanced", "deep") else say("story_place.what-are-the-most-important-words", code(short_name)), "ask", None, path)
    if centre:
        st.go(centre["name"], say("story_place.most-of-the-rest-leads-to") if k["inner"] else say("story_place.it-is-the-first-part-of"), centre["path"], {a: centre[a] for a in ("id", "name", "kind", "path", "start", "end")})
    for x in (users if st.level in ("intermediate", "deep") else needs)[:2]:
        st.go(x["path"].rsplit("/", 1)[-1], (x["summary"] and say("story_place.connected-with-it", low(x['summary']))) or say("story_place.connected-with-it-2"), x["path"])
    for x in [] if single else k["files"][:3]:
        st.go(x["path"].rsplit("/", 1)[-1], x["summary"] or say("story_place.one-of-its-most-connected-files"), x["path"])


def _road(st: Story, road: dict, inside: set[int]) -> None:
    """The main flow that passes through a place: its beginning, what happens inside, and what it touches."""
    flow = road["flow"]
    if not flow:
        return
    title, text = trigger(flow, st.level)
    start = flow["steps"][0]
    st.step(title, say("story_place.and", text, say("story_place.the-program-begins-with-this") + words(start['name']) if st.easy else code(start['name']) + ' runs') if start["id"] and flow["kind"] == "action" else text, "trigger", flow["path"], flow["line"], _step_ref(start), flow["certainty"])
    rows = [s for s in flow["steps"][1:] if s["kind"] != "variable"]
    if st.easy:
        rows = [s for s in rows if s["id"] in inside or s["does"] in ("data", "request")][:4] or rows[:4]
    st.flow = flow["steps"]
    named = {s["step"]: s["name"] for s in flow["steps"]}
    for s in rows:
        st.step(titled(s["name"]), step_line(st, s | {"by": named.get(s["from"], "")}), {"data": "data", "request": "outside", "event": "outside"}.get(s["does"], "work"), s["at"], s["at_line"], _step_ref(s), s["certainty"])


def _step_ref(s: dict) -> dict:
    return {"id": s["id"], "name": s["name"], "kind": s["kind"], "path": s["path"], "start": s["line"], "end": s["line"]} if s.get("id") else {}


# ---- the whole repository --------------------------------------------------------------
def gather_all(g: RepoGraph) -> dict:
    ov = g.v.overview
    c = flows.catalogue(g)
    g.load_files(f.start.file for f in c.flows)
    paths = {f.start.file: g.file_by_id(f.start.file).path for f in c.flows}
    order = {"action": 0, "endpoint": 0, "command": 1, "event": 2, "function": 3, "start": 4}
    ranked = sorted((i for i, f in enumerate(c.flows) if not f.start.beside and f.steps and not facts.aside(paths[f.start.file])), key=lambda i: (order[c.flows[i].start.kind], i))
    shown = flows.show(g, c, ranked[:5])
    ids = {s["id"] for f in shown for s in f["steps"] if s["id"]}
    about = {i: g.ref(s) for i, s in g.load(ids).items()}
    for f in shown:
        for s in f["steps"]:
            s["said"] = _said(about[s["id"]]) if s["id"] in about else ""
    models = [m for m in (g.ref(s) for s in g.models()) if not facts.aside(m["path"])][:12]
    starts = [x for x in g.lifecycle()["starts"] if not facts.aside(x["steps"][0]["path"])]
    outside = [x | {"files": own} for x in ov.get("external") or [] if (own := [p for p in x["files"] if not facts.aside(p)])]
    examples = [x["name"] for x in ov.get("external") or [] if all(facts.aside(p) for p in x["files"])]
    where = [p for x in ov.get("external") or [] if x["name"] in examples for p in x["files"]]
    return {"ov": {k: ov.get(k) for k in ("name", "about", "about_source", "about_line", "structure", "modules", "module_links", "entry_points", "observations", "key_files", "frameworks", "languages")}, "flows": shown, "kinds": dict(Counter(f.start.kind for f in c.flows if not facts.aside(paths[f.start.file]))), "models": models, "starts": starts[:4], "external": outside, "examples": examples, "examples_at": where[:1], "library": flows._is_library(g)}


def tell_repository(st: Story, k: dict) -> None:
    ov = k["ov"]
    readme, line = ov["about_source"] or "", ov["about_line"] or 1
    about = facts.sentences(ov["about"] or "")
    modules = [m for m in ov["modules"] or [] if m["layer"] in CODE_LAYERS and not facts.aside(m["path"] + "/x")] or (ov["modules"] or [])
    entries = [e for e in ov["entry_points"] or [] if not facts.aside(e["file"])] or (ov["entry_points"] or [])
    first = next((m["key_files"][0] for m in modules if m["key_files"]), entries[0]["file"] if entries else readme)
    name = ov["name"] or say("story_place.this-repository")
    if about:
        st.short = about[0]
    else:
        st.short = say("story_place.has-no-description-that-could-be", name)
        st.missing(say("story_place.the-readme-does-not-say-what"))
    structure = facts.tidy(ov["structure"] or "", 300)
    if st.level not in ("beginner", "learner"):
        st.short = f"{st.short} {structure}".strip() if st.level == "intermediate" else say("story_place.with-code", st.short, many(len(modules), 'part'), many(len(k['models']), 'stored type'), many(sum(k['kinds'].values()), 'recognised flow'))
    services = k["external"]
    # what
    for x in about[1:3] if st.level in ("beginner", "learner") else []:
        st.add("what", x, readme, line, source="documentation")
    if st.easy:
        st.add("what", say("story_place.it-keeps-information-about", join([spoken(m['name']) for m in k['models'][:4]])) if k["models"] else say("story_place.it-is-made-for-other-programs") if k["library"] else "", k["models"][0]["path"] if k["models"] else first, k["models"][0]["start"] if k["models"] else 1, "verified" if k["models"] else "inferred")
    elif st.level == "learner":
        st.add("what", say("story_place.it-is-written-in", join([x['name'] for x in (ov['languages'] or [])[:3]])) + (say("story_place.and-builds-on", join((ov['frameworks'] or [])[:4])) if ov["frameworks"] else ""), first, 1)
    elif st.level == "intermediate":
        for f in k["flows"][:4]:
            st.add("what", say("story_place.one-of-its-main-behaviours", f['name']), f["path"], f["line"], f["certainty"])
    elif st.level == "advanced":
        for x in services[:3]:
            st.add("what", say("story_place.it-depends-on-the-outside-service", x['name'], x['category']), x["files"][0], 1, "inferred")
        if k["examples"]:
            st.add("what", say("story_place.only-its-examples-use-the-program", join(k['examples'][:4])), k["examples_at"][0], 1, "inferred")
        kinds = {"endpoint": "web request", "action": say("story_place.action-on-a-page"), "command": "command", "event": "event", "function": "public function", "start": "program start"}
        st.add("what", say("story_place.its-flows-begin-with", join([many(n, kinds[x], {'action on a page': say("story_place.actions-on-a-page")}.get(kinds[x], '')) for x, n in k['kinds'].items()])), k["flows"][0]["path"] if k["flows"] else first, k["flows"][0]["line"] if k["flows"] else 1, "inferred")
    else:
        big = max(modules, key=lambda m: m["lines"], default=None)
        if big:
            total = sum(m["lines"] for m in modules) or 1
            st.add("what", say("story_place.holds-of-the-code-lines-so", code(big['path'] or '(top level)'), big['lines'] * 100 // total), big["key_files"][0] if big["key_files"] else first, 1, "inferred")
    # why
    reason = next((x for x in about if facts.REASON.search(x) or re.search(r"(?i)\b(designed|helps?|makes?|for (people|developers|customers|teams|anyone)|goal|aims?)\b", x)), None)
    if reason:
        st.add("why", say("story_place.in-the-words-of-its-authors", reason.rstrip('.')), readme, line, source="documentation")
    if k["flows"] and not st.points["why"]:
        f = k["flows"][0]
        st.add("why", {"beginner": say("story_place.one-thing-that-people-do-with", low(f['name'].split(':')[0])), "learner": say("story_place.a-typical-use", trigger(f, 'learner')[1]), "intermediate": say("story_place.its-most-connected-behaviour-is", f['name']), "advanced": say("story_place.what-it-does-most-is-a", f['name'].split(':')[0], many(f['length'], 'step')), "deep": say("story_place.no-reason-is-written-down-its", f['name'].split(':')[0])}[st.level], f["path"], f["line"], "inferred")
        st.missing(say("story_place.the-readme-does-not-say-which"))
    # how
    if st.level in ("beginner", "learner"):
        for m in sorted(modules, key=lambda m: -m["lines"])[: 3 if st.easy else 4]:
            told = low(m["summary"]) if not re.match(r"\d+ files?\. Most connected", m["summary"]) else ""
            job = LAYER.get(m["layer"], "")
            st.add("how", say("story_place.one-part", job) if st.easy and job else f"{code(m['path'] or '(top level)')} {job}" if job else f"{code(m['path'] or '(top level)')}: {told}" if told else "", m["key_files"][0] if m["key_files"] else first, 1, "inferred")
    elif st.level == "intermediate":
        for x in [x for x in ov["module_links"] or [] if not facts.aside(x["source"] + "/x")][:4]:
            home = next((m["key_files"][0] for m in modules if m["path"] == x["source"] and m["key_files"]), first)
            st.add("how", say("story_place.in-2", code(x['source'] or '(top level)'), say("story_place.sends-requests-to") if x['kind'] == 'requests' else say("story_place.imports-from"), code(x['target'] or '(top level)'), many(x['count'], 'place')), home, 1, "inferred" if x["kind"] == "requests" else "verified")
    else:
        for o in [o for o in ov["observations"] or [] if (o["kind"] == "cycle") == (st.level == "deep")][:4]:
            e = o["evidence"][0] if o["evidence"] else {"path": first, "line": 1}
            st.add("how", facts.tidy(o["text"], 260), e["path"], e["line"], o["certainty"])
    # where
    for x in k["starts"][:1 if st.easy else 3]:
        s = x["steps"][0]
        st.add("where", {"beginner": say("story_place.it-begins-in-the-file", code(s['path'])), "learner": say("story_place.running-it-starts-in", code(s['path']), low(s['text'].split(':')[0])), "intermediate": say("story_place.start", x['title']), "advanced": say("story_place.goes-through-when-it-starts-the", code(s['path']), many(len(x['steps']), 'step'), low(facts.tidy(x['steps'][-1]['text'], 110))), "deep": say("story_place.what-sets-up-while-starting-is", code(s['path']))}[st.level], s["path"], s["line"], s["certainty"])
    if not k["starts"] and entries:
        e = entries[0]
        st.add("where", say("story_place.the-way-in-is", code(e['file']), low(facts.tidy(e['why'], 120))) if not st.easy else say("story_place.other-programs-come-in-through", code(e['file'])), e["file"], e["line"], "inferred")
    # what if
    key = (ov["key_files"] or [{}])[0]
    central = key.get("path") or key.get("file") if isinstance(key, dict) else key
    if central:
        st.add("whatif", {"beginner": say("story_place.a-mistake-in-would-be-felt", code(central)), "learner": say("story_place.be-careful-with-many-other-files", code(central)), "intermediate": say("story_place.changes-to-reach-furthest-because-it", code(central)), "advanced": say("story_place.is-the-most-connected-file-so", code(central)), "deep": say("story_place.read-the-users-of-before-any", code(central))}[st.level], central, 1, "inferred")
    tests = [m for m in ov["modules"] or [] if m["layer"] == "Tests"]
    if tests and st.level in ("intermediate", "advanced"):
        st.add("whatif", say("story_place.the-tests-are-in", names([m['path'] for m in tests])), tests[0]["key_files"][0] if tests[0]["key_files"] else first, 1, source="tests")
    for x in services[:1]:
        if st.level in ("beginner", "deep"):
            st.add("whatif", say("story_place.if-cannot-be-reached-everything-that", x['name']) if st.easy else say("story_place.is-outside-this-code-its-failures", x['name']), x["files"][0], 1, "inferred")
    if not tests:
        st.missing(say("story_place.no-folder-with-tests-was-recognised"))
    if k["flows"]:
        _road(st, {"flow": k["flows"][0]}, set())
    # questions and next
    for f in k["flows"][:2]:
        st.ask(say("story_place.what-happens-when", trigger(f, st.level)[1]) if f["kind"] != "function" else say("story_place.what-does-do", code(f['symbol'].get('name', ''))), "flow", f["symbol"].get("id"), f["path"])
    for m in k["models"][:1]:
        st.ask(say("story_place.what-does-the-program-remember-about", spoken(m['name'])) if st.level in ("beginner", "learner") else say("story_place.which-code-writes", code(m['name'])), "callers", m["id"], m["path"])
    st.ask({"beginner": say("story_place.where-do-i-begin-to-read"), "learner": say("story_place.in-which-order-should-i-read"), "intermediate": say("story_place.how-do-the-main-folders-depend"), "advanced": say("story_place.which-dependencies-between-folders-go-in"), "deep": say("story_place.which-parts-would-be-hardest-to")}[st.level], "ask")
    if central:
        st.ask(say("story_place.what-depends-on", code(central)), "change", None, central)
        st.ask(say("story_place.what-is-in", code(central)), "story", None, central)
    for f in k["flows"][:2]:
        if f["symbol"]:
            st.go(f["symbol"]["name"], say("story_place.here-begins", low(f['name'].split(':')[0])), f["path"], {a: f["symbol"][a] for a in ("id", "name", "kind", "path", "start", "end")})
    if central:
        st.go(central.rsplit("/", 1)[-1], say("story_place.the-most-connected-file"), central)
    for m in modules[:2]:
        if m["path"]:
            st.go(m["path"], say("story_place.this-folder", LAYER[m['layer']]) if m["layer"] in LAYER else say("story_place.one-of-the-main-folders"), m["path"])


__all__ = ["gather", "gather_all", "tell_place", "tell_repository"]
