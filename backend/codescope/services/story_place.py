"""The story of a file, a folder or the whole repository: what its parts are, how they work together, and what depends on them."""

from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import select

from ..intel import naming
from ..intel.explain import join, sentence, words
from ..intel.model import FUNCTION_KINDS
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
    size = {"beginner": f"It is a {thing} with {many(len(program), 'part')}" if program else f"It is a {thing}", "learner": f"The {thing} holds {join([x for x in (many(len(functions), 'function') if functions else '', many(len(types), 'type') if types else '') if x]) or 'no functions or types'}",
            "intermediate": f"{many(k['lines'], 'line')}" + ("" if single else f" in {many(k['count'], 'file')}") + f", used by {many(len(users), 'file')} outside it", "advanced": f"Layer “{layer or 'not known'}”; depends on {many(len(needs), 'file')}, and {many(len(users), 'file')} depend{'s' if len(users) == 1 else ''} on it",
            "deep": f"{many(k['reach']['all'], 'function')} outside can reach it, and {many(len({t['path'] for t in k['tests']}), 'test file')} cover{'s' if len({t['path'] for t in k['tests']}) == 1 else ''} it"}[st.level]
    st.short = f"{sentence(said) + ' ' if said else ''}{sentence(size)}"
    # what
    if st.easy:
        for p in [p for p in program if p["said"]][:2]:
            told = naming.clause(unnamed(p["said"], p["name"]))
            st.add("what", f"One part {told}" if told else f"One part is described like this: {low(p['said'])}", p["path"], p["start"], source="documentation")
        if k["endpoints"]:
            st.add("what", f"It answers {many(len(k['endpoints']), 'kind')} of request from outside", k["endpoints"][0]["file"], k["endpoints"][0]["line"], k["endpoints"][0]["certainty"])
    elif st.level == "learner":
        for p in ([p for p in program if p["said"]] or program)[:4]:
            st.add("what", f"{code(p['name'])} is a {p['kind']}" + (f": {low(p['said'])}" if p["said"] else ""), p["path"], p["start"], source="documentation" if p["said"] else "code")
    elif st.level == "intermediate":
        for e in k["endpoints"][:4]:
            st.add("what", f"{e['method']} {code(e['path'])} is answered by {code(e['handler'])}" + (f"; {e['note']}" if e["note"] else ""), e["file"], e["line"], e["certainty"])
        public = [p for p in program if not p["name"].startswith("_")]
        if public:
            st.add("what", f"It offers {names([p['name'] for p in public], 7)}", public[0]["path"], public[0]["start"])
        for x in [] if single else k["files"][:3]:
            st.add("what", f"{code(x['path'].rsplit('/', 1)[-1])}: {low(x['summary'])}" if x["summary"] else "", x["path"], 1)
    elif st.level == "advanced":
        heavy = [p for p in k["parts"] if p["end"] - p["start"] >= 60]
        if heavy:
            big = max(heavy, key=lambda p: p["end"] - p["start"])
            st.add("what", f"Its largest part is {code(big['name'])} with {big['end'] - big['start'] + 1} lines; {many(len(heavy), 'part')} {'has' if len(heavy) == 1 else 'have'} more than 60", big["path"], big["start"])
        hidden = [p for p in program if p["name"].startswith("_")]
        if hidden:
            st.add("what", f"{names([p['name'] for p in hidden])} {'is' if len(hidden) == 1 else 'are'} marked as internal; the other {len(program) - len(hidden)} can be used from outside", hidden[0]["path"], hidden[0]["start"])
        waiting = [p for p in k["parts"] if p["id"] in failing]
        if waiting:
            st.add("what", f"Its own {'type' if len(waiting) == 1 else 'types'} of error: {names([p['name'] for p in waiting])}", waiting[0]["path"], waiting[0]["start"])
    else:
        if k["inner"]:
            x = k["inner"][0]
            st.add("what", f"Its centre is {code(x['to']['name'])}: {many(x['uses'], 'place')} inside use{'s' if x['uses'] == 1 else ''} it, so mistakes there spread furthest", x["to"]["path"], x["to"]["start"], x["certainty"])
        lonely = [p for p in functions if p["id"] not in {x["to"]["id"] for x in k["inner"]} | {x["from"]["id"] for x in k["inner"]}]
        if lonely and k["inner"]:
            st.add("what", f"{names([p['name'] for p in lonely])} {'has' if len(lonely) == 1 else 'have'} no link to the rest of it, which can mean that two purposes share this {thing}", lonely[0]["path"], lonely[0]["start"], "inferred")
    if not st.points["what"]:
        st.add("what", f"It contains {names([p['name'] for p in program], 4)}" if program else "It holds text or settings and no functions that could be read", home, program[0]["start"] if program else 1)
    # why
    if k["head"] and st.level in ("learner", "intermediate") and facts.REASON.search(k["head"][0]["text"]):
        st.add("why", f"It begins with this remark: “{k['head'][0]['text'].rstrip('.')}”", home, k["head"][0]["line"], source="documentation")
    if users:
        u = users[0]
        text = {"beginner": f"{'Another file needs' if len(users) == 1 else f'{len(users)} other files need'} what is in here" + (f". One of them has this task: {low(u['summary'])}" if u["summary"] else ""), "learner": f"{names([x['path'].rsplit('/', 1)[-1] for x in users])} import{'s' if len(users) == 1 else ''} it, so this code need not be written twice", "intermediate": f"{code(u['path'])} uses it most, in {many(u['count'], 'place')}" + (f": {low(u['summary'])}" if u["summary"] else ""),
                "advanced": f"It serves {many(len({x['path'].rpartition('/')[0] for x in users}), 'other folder')}, {names(sorted({x['path'].rpartition('/')[0] or '(top level)' for x in users}))}{', so it is a shared base' if len({x['path'].rpartition('/')[0] for x in users}) > 2 else ''}", "deep": f"Its reason lies with its users: {many(sum(x['count'] for x in users), 'link')} from {many(len(users), 'file')} end here"}[st.level]
        st.add("why", text, u["at"], u["line"], "inferred" if st.level in ("advanced", "deep") else u["certainty"])
    elif k["way"]["flow"]:
        fl = k["way"]["flow"]
        st.add("why", {"beginner": f"It is needed when {trigger(fl, 'beginner')[1]}", "learner": f"The program comes here when {trigger(fl, 'learner')[1]}", "intermediate": f"It takes part in “{fl['name']}”", "advanced": f"{many(k['way']['count'], 'main flow')} go{'es' if k['way']['count'] == 1 else ''} through it", "deep": f"It is reached from outside through {join([f"“{n}”" for n in k['way']['names'][:2]])}"}[st.level], fl["path"], fl["line"], "inferred")
    elif layer in LAYER:
        st.add("why", f"It is in the part of the program that {LAYER[layer]}", home, 1, "inferred")
    if not said and not k["head"]:
        st.missing(f"The source does not say what the {thing} {code(short_name or path)} is for; this is read from its contents")
    # how
    for x in k["inner"][: {"beginner": 2, "learner": 4, "intermediate": 3}.get(st.level, 0)]:
        a, b = x["from"], x["to"]
        if st.easy:
            told = naming.clause(unnamed(_said(b), b["name"]))
            st.add("how", f"One part asks another one for help, which {told}" if told else f"The part {code(a['name'])} asks {code(b['name'])} for help", x["path"], x["line"], x["certainty"], "documentation" if told else "code")
        elif st.level == "learner":
            st.add("how", f"{code(a['name'])} calls {code(b['name'])}" + (f", which {naming.clause(unnamed(_said(b), b["name"]))}" if _said(b) and naming.clause(unnamed(_said(b), b["name"])) else ""), x["path"], x["line"], x["certainty"])
        else:
            st.add("how", f"{code(b['name'])} is shared by {many(x['uses'], 'call')} inside, for example from {code(a['name'])}", x["path"], x["line"], x["certainty"])
    data = k["way"]["flow"].get("touches", {}).get("data", []) if k["way"]["flow"] else []
    if st.level in ("intermediate", "advanced") and data:
        fl = k["way"]["flow"]
        st.add("how", f"The main flow through it works with {names([d['name'] for d in data])}", fl["path"], fl["line"], "inferred")
    if st.level == "advanced" and needs:
        st.add("how", f"It leans on {names([n['path'] for n in needs])}", needs[0]["at"], needs[0]["line"], needs[0]["certainty"])
    if st.level == "deep":
        for u in [u for u in users if any(n["path"] == u["path"] for n in needs)][:2]:
            st.add("how", f"It and {code(u['path'])} depend on each other, so neither can be changed or tested alone", u["at"], u["line"], u["certainty"])
        for x in k["past"].get("together", [])[:2] if k["past"] else []:
            if not x["linked"]:
                st.add("how", f"It often changes together with {code(x['path'])}, although no link is visible", x["path"], 1, "inferred")
        weak = [x for x in k["inner"] if x["certainty"] == "inferred"]
        if weak:
            st.add("how", f"The link from {code(weak[0]['from']['name'])} to {code(weak[0]['to']['name'])} is inferred, so the picture of the inside can be incomplete", weak[0]["path"], weak[0]["line"], "inferred")
    if not st.points["how"]:
        if single:
            text = {"beginner": "Its parts do not need each other; each one is used on its own", "learner": "Its functions and types do not call each other; other files use them one by one", "intermediate": "No calls between its parts were found", "advanced": "It has no inner structure: its parts can be moved without each other", "deep": "Because nothing inside is linked, only its users show in which order things happen"}[st.level]
            st.add("how", text if len(program) > 1 else "It is one piece, read from top to bottom" if k["parsed"] else "", home, 1, "inferred")
        elif len(k["files"]) > 1:
            st.add("how", f"Start with {code(k['files'][0]['path'])}: most of the others are connected to it", home, 1, "inferred")
    # where
    folder = path.rpartition("/")[0]
    if st.easy and layer in LAYER:
        st.add("where", f"It is in the part of the program that {LAYER[layer]}", home, 1, "inferred")
    elif st.level == "learner":
        st.add("where", f"It is in the folder {code(folder)}" if folder else "It is at the top of the repository", home, 1)
        if needs:
            st.add("where", f"It brings in code from {names([n['path'].rsplit('/', 1)[-1] for n in needs])}", needs[0]["at"], needs[0]["line"], needs[0]["certainty"])
    elif st.level == "intermediate":
        for u in users[:3]:
            st.add("where", f"{code(u['path'])} uses it" + (f": {low(u['summary'])}" if u["summary"] else ""), u["at"], u["line"], u["certainty"])
    elif st.level == "advanced":
        st.add("where", f"In the layer “{layer}”, with users in {names(sorted({u['path'].rpartition('/')[0] or '(top level)' for u in users}))}" if layer and users else f"In the layer “{layer}”" if layer else "", home, 1, "inferred")
    elif st.level == "deep" and k["reach"]["endpoints"]:
        st.add("where", f"{many(len(k['reach']['endpoints']), 'web address', 'web addresses')} depend{'s' if len(k['reach']['endpoints']) == 1 else ''} on it, such as {code(k['reach']['endpoints'][0]['method'] + ' ' + k['reach']['endpoints'][0]['path'])}", k["reach"]["endpoints"][0]["file"], k["reach"]["endpoints"][0]["line"], "inferred")
    if not st.points["where"]:
        st.add("where", f"It is {'in ' + code(folder) if folder else 'at the top of the repository'}" + ("" if users or st.easy else "; no other file was found that uses it"), home, 1, "inferred")
    # what if
    tests = list({t["path"]: t for t in k["tests"]}.values())
    if users:
        st.add("whatif", {"beginner": f"A mistake in here can be felt in {many(len(users), 'other file')}", "learner": f"If a name in it changes, the import in {code(users[0]['path'])} has to change too", "intermediate": f"A change can be felt in {names([u['path'] for u in users])}", "advanced": f"A change reaches {many(k['reach']['direct'], 'function')} directly and {k['reach']['all']:,}{' or more' if k['reach']['more'] else ''} in all", "deep": f"Every one of the {many(len(users), 'file')} that use{'s' if len(users) == 1 else ''} it takes its present behaviour for granted"}[st.level],
               users[0]["at"], users[0]["line"], "inferred" if st.level in ("beginner", "advanced", "deep") else users[0]["certainty"])
    else:
        st.add("whatif", "No other code was found that would notice a change here" if not st.easy else "If it changed, no other part was found that would notice at once", home, 1, "inferred")
    if tests and st.level in ("learner", "intermediate"):
        st.add("whatif", f"The tests in {names([t['path'] for t in tests])} would show a mistake", tests[0]["path"], tests[0]["line"], tests[0]["certainty"], "tests")
    elif st.level == "deep" and program:
        direct = [t for t in k["tests"] if t["how"] == "direct"]
        st.add("whatif", f"Only {many(len(direct), 'test')} call{'s' if len(direct) == 1 else ''} it directly" if direct else "No test calls it directly, so a change can pass every test", direct[0]["path"] if direct else home, direct[0]["line"] if direct else 1, "inferred", "tests")
    if not tests and program and not all(p["test"] for p in program):
        st.missing(f"No test that covers {code(short_name or path)} was found")
    if k["note"]:
        st.missing(k["note"])
    _road(st, k["way"], {p["id"] for p in k["parts"]})
    # questions and next
    centre = k["inner"][0]["to"] if k["inner"] else (program[0] if program else None)
    st.ask(f"Where should I begin in {code(short_name)}?" if st.level in ("beginner", "learner") else f"What does {code(short_name)} offer to other files?", "ask", None, path)
    if centre:
        st.ask(f"What does {code(centre['name'])} do?", "story", centre["id"], centre["path"])
    if k["inner"]:
        x = k["inner"][-1]
        st.ask(f"Why does {code(x['from']['name'])} need {code(x['to']['name'])}?", "flow", x["from"]["id"], x["path"])
    st.ask(f"Who uses {code(short_name)}?" if st.level != "deep" else f"Which files break if {code(short_name)} is split?", "change", None, path)
    if k["endpoints"]:
        e = k["endpoints"][0]
        st.ask(f"What happens when {e['method']} {code(e['path'])} is asked for?", "flow", e["symbol_id"], e["file"])
    if users:
        st.ask(f"What does {code(users[0]['path'].rsplit('/', 1)[-1])} need from it?", "story", None, users[0]["path"])
    st.ask(f"Which parts of {code(short_name)} are tested?" if st.level in ("intermediate", "advanced", "deep") else f"What are the most important words in {code(short_name)}?", "ask", None, path)
    if centre:
        st.go(centre["name"], "Most of the rest leads to it" if k["inner"] else "It is the first part of it", centre["path"], {a: centre[a] for a in ("id", "name", "kind", "path", "start", "end")})
    for x in (users if st.level in ("intermediate", "deep") else needs)[:2]:
        st.go(x["path"].rsplit("/", 1)[-1], (x["summary"] and f"Connected with it: {low(x['summary'])}") or "Connected with it", x["path"])
    for x in [] if single else k["files"][:3]:
        st.go(x["path"].rsplit("/", 1)[-1], x["summary"] or "One of its most connected files", x["path"])


def _road(st: Story, road: dict, inside: set[int]) -> None:
    """The main flow that passes through a place: its beginning, what happens inside, and what it touches."""
    flow = road["flow"]
    if not flow:
        return
    title, text = trigger(flow, st.level)
    start = flow["steps"][0]
    st.step(title, f"{text}, and {'the program begins with this: ' + words(start['name']) if st.easy else code(start['name']) + ' runs'}" if start["id"] and flow["kind"] == "action" else text, "trigger", flow["path"], flow["line"], _step_ref(start), flow["certainty"])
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
    name = ov["name"] or "This repository"
    if about:
        st.short = about[0]
    else:
        st.short = f"{name} has no description that could be read; its contents show what it is."
        st.missing("The README does not say what this repository is for")
    structure = facts.tidy(ov["structure"] or "", 300)
    if st.level not in ("beginner", "learner"):
        st.short = f"{st.short} {structure}".strip() if st.level == "intermediate" else f"{st.short} {many(len(modules), 'part')} with code, {many(len(k['models']), 'stored type')}, {many(sum(k['kinds'].values()), 'recognised flow')}."
    services = k["external"]
    # what
    for x in about[1:3] if st.level in ("beginner", "learner") else []:
        st.add("what", x, readme, line, source="documentation")
    if st.easy:
        st.add("what", f"It keeps information about {join([spoken(m['name']) for m in k['models'][:4]])}" if k["models"] else "It is made for other programs to use" if k["library"] else "", k["models"][0]["path"] if k["models"] else first, k["models"][0]["start"] if k["models"] else 1, "verified" if k["models"] else "inferred")
    elif st.level == "learner":
        st.add("what", f"It is written in {join([x['name'] for x in (ov['languages'] or [])[:3]])}" + (f" and builds on {join((ov['frameworks'] or [])[:4])}" if ov["frameworks"] else ""), first, 1)
    elif st.level == "intermediate":
        for f in k["flows"][:4]:
            st.add("what", f"One of its main behaviours: “{f['name']}”", f["path"], f["line"], f["certainty"])
    elif st.level == "advanced":
        for x in services[:3]:
            st.add("what", f"It depends on the outside service {x['name']} ({x['category']})", x["files"][0], 1, "inferred")
        if k["examples"]:
            st.add("what", f"Only its examples use {join(k['examples'][:4])}; the program itself does not", k["examples_at"][0], 1, "inferred")
        kinds = {"endpoint": "web request", "action": "action on a page", "command": "command", "event": "event", "function": "public function", "start": "program start"}
        st.add("what", f"Its flows begin with {join([many(n, kinds[x], {'action on a page': 'actions on a page'}.get(kinds[x], '')) for x, n in k['kinds'].items()])}", k["flows"][0]["path"] if k["flows"] else first, k["flows"][0]["line"] if k["flows"] else 1, "inferred")
    else:
        big = max(modules, key=lambda m: m["lines"], default=None)
        if big:
            total = sum(m["lines"] for m in modules) or 1
            st.add("what", f"{code(big['path'] or '(top level)')} holds {big['lines'] * 100 // total}% of the code lines, so most risk sits there", big["key_files"][0] if big["key_files"] else first, 1, "inferred")
    # why
    reason = next((x for x in about if facts.REASON.search(x) or re.search(r"(?i)\b(designed|helps?|makes?|for (people|developers|customers|teams|anyone)|goal|aims?)\b", x)), None)
    if reason:
        st.add("why", f"In the words of its authors: “{reason.rstrip('.')}”", readme, line, source="documentation")
    if k["flows"] and not st.points["why"]:
        f = k["flows"][0]
        st.add("why", {"beginner": f"One thing that people do with it: {low(f['name'].split(':')[0])}", "learner": f"A typical use: {trigger(f, 'learner')[1]}", "intermediate": f"Its most connected behaviour is “{f['name']}”", "advanced": f"What it does most is “{f['name'].split(':')[0]}”, a flow of {many(f['length'], 'step')}", "deep": f"No reason is written down; its longest main flow, “{f['name'].split(':')[0]}”, shows best what it is for"}[st.level], f["path"], f["line"], "inferred")
        st.missing("The README does not say which problem made the authors write it")
    # how
    if st.level in ("beginner", "learner"):
        for m in sorted(modules, key=lambda m: -m["lines"])[: 3 if st.easy else 4]:
            told = low(m["summary"]) if not re.match(r"\d+ files?\. Most connected", m["summary"]) else ""
            job = LAYER.get(m["layer"], "")
            st.add("how", f"One part {job}" if st.easy and job else f"{code(m['path'] or '(top level)')} {job}" if job else f"{code(m['path'] or '(top level)')}: {told}" if told else "", m["key_files"][0] if m["key_files"] else first, 1, "inferred")
    elif st.level == "intermediate":
        for x in [x for x in ov["module_links"] or [] if not facts.aside(x["source"] + "/x")][:4]:
            home = next((m["key_files"][0] for m in modules if m["path"] == x["source"] and m["key_files"]), first)
            st.add("how", f"{code(x['source'] or '(top level)')} {'sends requests to' if x['kind'] == 'requests' else 'imports from'} {code(x['target'] or '(top level)')} in {many(x['count'], 'place')}", home, 1, "inferred" if x["kind"] == "requests" else "verified")
    else:
        for o in [o for o in ov["observations"] or [] if (o["kind"] == "cycle") == (st.level == "deep")][:4]:
            e = o["evidence"][0] if o["evidence"] else {"path": first, "line": 1}
            st.add("how", facts.tidy(o["text"], 260), e["path"], e["line"], o["certainty"])
    # where
    for x in k["starts"][:1 if st.easy else 3]:
        s = x["steps"][0]
        st.add("where", {"beginner": f"It begins in the file {code(s['path'])}", "learner": f"Running it starts in {code(s['path'])}: {low(s['text'].split(':')[0])}", "intermediate": f"Start: {x['title']}", "advanced": f"{code(s['path'])} goes through {many(len(x['steps']), 'step')} when it starts, the last being: {low(facts.tidy(x['steps'][-1]['text'], 110))}", "deep": f"What {code(s['path'])} sets up while starting is taken for granted everywhere else"}[st.level], s["path"], s["line"], s["certainty"])
    if not k["starts"] and entries:
        e = entries[0]
        st.add("where", f"The way in is {code(e['file'])}: {low(facts.tidy(e['why'], 120))}" if not st.easy else f"Other programs come in through {code(e['file'])}", e["file"], e["line"], "inferred")
    # what if
    key = (ov["key_files"] or [{}])[0]
    central = key.get("path") or key.get("file") if isinstance(key, dict) else key
    if central:
        st.add("whatif", {"beginner": f"A mistake in {code(central)} would be felt in many places", "learner": f"Be careful with {code(central)}: many other files import it", "intermediate": f"Changes to {code(central)} reach furthest, because it is the most connected file", "advanced": f"{code(central)} is the most connected file, so it limits how independently the parts can change", "deep": f"Read the users of {code(central)} before any change of it; it is the most connected file"}[st.level], central, 1, "inferred")
    tests = [m for m in ov["modules"] or [] if m["layer"] == "Tests"]
    if tests and st.level in ("intermediate", "advanced"):
        st.add("whatif", f"The tests are in {names([m['path'] for m in tests])}", tests[0]["key_files"][0] if tests[0]["key_files"] else first, 1, source="tests")
    for x in services[:1]:
        if st.level in ("beginner", "deep"):
            st.add("whatif", f"If {x['name']} cannot be reached, everything that needs it stops" if st.easy else f"{x['name']} is outside this code: its failures and its limits cannot be read here", x["files"][0], 1, "inferred")
    if not tests:
        st.missing("No folder with tests was recognised")
    if k["flows"]:
        _road(st, {"flow": k["flows"][0]}, set())
    # questions and next
    for f in k["flows"][:2]:
        st.ask(f"What happens when {trigger(f, st.level)[1]}?" if f["kind"] != "function" else f"What does {code(f['symbol'].get('name', ''))} do?", "flow", f["symbol"].get("id"), f["path"])
    for m in k["models"][:1]:
        st.ask(f"What does the program remember about {spoken(m['name'])}?" if st.level in ("beginner", "learner") else f"Which code writes {code(m['name'])}?", "callers", m["id"], m["path"])
    st.ask({"beginner": "Where do I begin to read?", "learner": "In which order should I read the files?", "intermediate": "How do the main folders depend on each other?", "advanced": "Which dependencies between folders go in the wrong direction?", "deep": "Which parts would be hardest to replace?"}[st.level], "ask")
    if central:
        st.ask(f"What depends on {code(central)}?", "change", None, central)
        st.ask(f"What is in {code(central)}?", "story", None, central)
    for f in k["flows"][:2]:
        if f["symbol"]:
            st.go(f["symbol"]["name"], f"Here begins: {low(f['name'].split(':')[0])}", f["path"], {a: f["symbol"][a] for a in ("id", "name", "kind", "path", "start", "end")})
    if central:
        st.go(central.rsplit("/", 1)[-1], "The most connected file", central)
    for m in modules[:2]:
        if m["path"]:
            st.go(m["path"], f"This folder {LAYER[m['layer']]}" if m["layer"] in LAYER else "One of the main folders", m["path"])


__all__ = ["gather", "gather_all", "tell_place", "tell_repository"]
