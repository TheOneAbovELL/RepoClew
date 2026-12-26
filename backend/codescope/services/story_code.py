"""The story of a function or a type. For each level, the builders pick the facts that answer that reader's questions."""

from __future__ import annotations

import re

from ..intel import naming
from ..intel.explain import join, sentence, words
from . import story_facts as facts
from .story_text import (
    STATUS,
    Story,
    apart,
    code,
    error_words,
    low,
    many,
    names,
    says,
    spoken,
    titled,
    trigger,
    unnamed,
)

ACCESS = {"reads": "reads", "writes": "writes", "reads and writes": "reads and writes", "": "uses"}
KIND_WORDS = {"database": "stored data", "network": "the network", "file": "files", "process": "other programs", "state": "shared state", "output": "output", "time": "the clock", "random": "chance"}
LAYER = {"API": "answers requests from outside", "Interface": "is what people see and use", "Logic": "contains the rules of the program", "Data": "looks after the stored data", "Infrastructure": "helps to build and run the program", "Tests": "checks that the program works"}
_GLOSS = re.compile(r"^([A-Z][\w ]{2,28}?) \([^)]*\): ")


def summary_of(k: dict) -> tuple[str, str, str]:
    """(what it does in one sentence, certainty, source)."""
    r = k["ref"]
    if r["summary"] and r["summary_source"] == "documentation":
        said = facts.tidy(r["summary"], 220)
        return (sentence(unnamed(said, r["name"])) if naming.clause(unnamed(said, r["name"])) else said), "verified", "documentation"
    if k["model"]:
        return f"One kind of record that the program stores: {words(r['name'])}", "verified", "code"
    read = naming.read(apart(r["name"])) if not k["is_type"] else ""
    if read:
        return f"Going by its name, it {low(read)}", "inferred", "code"
    return "", "", ""


def _third(text: str) -> str:
    """A line of the explanation as a statement about the function: "Return `x`. It is y." -> "It returns `x`, y"."""
    text = re.sub(r"^Return (`[^`]*`)\. It is (?!needed)", r"It returns \1, ", text)
    for verb, said in (("Return ", "It returns "), ("Raise ", "It raises "), ("Iterate over ", "It iterates over "), ("Loop ", "It loops "), ("Dispatch on ", "It chooses by "), ("Handle ", "It handles ")):
        if text.startswith(verb):
            return said + text[len(verb):]
    return text


def _users_for(users: list[dict]) -> str:
    """Who relies on it, and what they want to get done, where their author says so."""
    u = users[0]
    told = naming.clause(unnamed(u["said"], u["name"])) if u["said"] else ""
    if told:
        return f"{code(u['name'])}, which {told}, relies on it" + (f"; so do {many(len(users) - 1, 'other user')}" if len(users) > 2 else f"; so does {code(users[1]['name'])}" if len(users) == 2 else "")
    return f"{names([x['name'] for x in users])} rel{'ies' if len(users) == 1 else 'y'} on it"


def _place(k: dict) -> tuple[str, int]:
    return k["ref"]["path"], k["ref"]["start"]


def _rows(told: dict, lead: tuple[str, ...]) -> list[dict]:
    """Lines of the explanation whose idea is one of these, without the meaning in brackets, which stands under the terms."""
    out = []
    for r in told["lines"]:
        text = _GLOSS.sub(r"\1: ", r["text"])
        if text.startswith(lead):
            out.append(r | {"text": re.sub(r" \([A-Z][\w ]+: [^`]*\)\.?$", "", text)})
    return out


def _conditions(rows: list[dict]) -> str:
    said = [x["text"] for x in rows if x["kind"] in ("if", "case")] if rows and "kind" in rows[0] else [x["text"] for x in rows]
    return f", only if {join([asked(x) for x in said[-2:]])}" if said else ""


def asked(cond: str) -> str:
    """A condition as it is written; a case of a switch as what it compares."""
    m = re.match(r"(?:switch|match|case|select|when)\s*\(?(.*?)\)?: (.+)$", cond)
    if not m:
        return code(cond, 90)
    case = re.split(r"\s*=>", m[2])[0].strip()
    return f"no other case fits {code(m[1], 50)}" if case in ("default", "_", "else") else f"{code(m[1], 50)} matches {code(case, 60)}"


def _handled(r: dict) -> str:
    h = r["handled_by"]
    return "" if not h else f"{code(h['name'])} catches it" + (f" on line {h['line']}" if h["line"] else "") if h["path"] else low(h["text"])


def _answer_for(k: dict, kind: str) -> dict | None:
    """What the web request is answered with when this error happens."""
    return next((a for a in k["answers"] if a["kind"] in ("error", "stopped", "returned", "sent") and any(re.search(rf"\b{re.escape(kind.split('.')[-1])}\b", w) for w in a["when"])), None) if kind else None


def _errors(k: dict) -> list[dict]:
    """Errors that can leave the subject, one for each type, its own first."""
    seen: dict[str, dict] = {}
    for r in sorted(k["behaviour"]["raises"], key=lambda r: (not r["escapes"], (r["raised_in"] or {}).get("id") != k["ref"]["id"])):
        if r["type"] and " " not in r["type"]:
            seen.setdefault(r["type"], r)
    return list(seen.values())


def _effects(k: dict, near: bool | None = None) -> list[dict]:
    rows = [e for e in k["behaviour"]["effects"] if near is None or (not e["through"]) == near]
    return [e for e in rows if e["kind"] not in ("time", "random")]


def _records(k: dict, near: bool | None = None) -> dict[str, dict]:
    """Stored data by name: what is done with it, and where."""
    out: dict[str, dict] = {}
    for e in _effects(k, near):
        if e["kind"] == "database" and (m := re.match(r"(Reads or changes|Reads|Changes) (\w+)(?::|$)", e["text"]) or re.match(r"(Changes) [\w.]+, a field of a stored (\w+)", e["text"])):
            have = out.setdefault(m[2], e | {"does": set()})
            have["does"].add({"Reads": "reads", "Changes": "writes"}.get(m[1], "uses"))
    for w in k["work"]:
        if w["kind"] == "queries" and near is not False:
            out.setdefault(w["name"], {"path": k["ref"]["path"], "line": w["line"], "certainty": w["certainty"], "through": [], "does": {ACCESS.get(w["label"], "uses")}})
    return out


def _does(x: dict) -> str:
    return " and ".join(v for v in ("reads", "writes", "uses") if v in x["does"] and (v != "uses" or len(x["does"]) == 1))


def _goal(k: dict) -> tuple[str, dict]:
    """The larger thing that the subject is a part of, in the words of its author, with the step it comes from."""
    above = [s for s in [*k["way"]["before"], *k["way"]["above"]] if s["id"] != k["ref"]["id"]]
    for row in k["users"]:
        if row["said"] and row["kind"] not in ("references", "inherits", "implements"):
            return row["said"], row
    flow = k["way"]["flow"]
    if above and flow and flow["symbol"].get("summary_source") == "documentation":
        return flow["symbol"]["summary"], {"path": flow["path"], "line": flow["line"], "certainty": flow["certainty"], "name": flow["symbol"]["name"]}
    return "", {}


# ---- short ---------------------------------------------------------------------------
def short(st: Story, k: dict) -> None:
    r, (said, _, _) = k["ref"], summary_of(k)
    kind = "type" if k["is_type"] else "function"
    if st.easy:
        clause = naming.clause(said) if said else ""
        st.short = f"This piece of the program {clause}." if clause and not k["is_type"] else sentence(said) if said else (f"This describes one kind of thing that the program works with: {words(r['name'])}." if k["is_type"] else f"This is a named set of instructions called {code(r['name'])}. The source does not describe it.")
        return
    if not said:
        said = f"{code(r['name'])} is a {kind} without a description"
    if st.level == "learner":
        st.short = f"{sentence(said)} It is a {r['kind'] if k['is_type'] else 'method of ' + code(k['parent']['name']) if k['parent'] else 'function'}" + (" that other code calls." if k["users"] and not k["is_type"] else " from which objects are made." if k["is_type"] and r["kind"] == "class" else ".")
    elif st.level == "intermediate":
        st.short = f"{sentence(said)} {_contract(k)}".strip()
    elif st.level == "advanced":
        st.short = f"{sentence(said)} {_profile(k)}".strip()
    else:
        n, t = k["reach"], k["tests"]
        relies = f"{many(n['direct'], 'function')} rel{'ies' if n['direct'] == 1 else 'y'} on it directly" + (f", {n['all']:,}{' or more' if n['more'] else ''} in all" if n["all"] > n["direct"] else "") if n["direct"] else "No other function that relies on it was found"
        direct = sum(x["how"] == "direct" for x in t)
        st.short = f"{sentence(said)} {relies}; {many(direct, 'test')} call{'s' if direct == 1 else ''} it directly." if direct else f"{sentence(said)} {relies}; no test calls it directly."


def _contract(k: dict) -> str:
    if k["is_type"]:
        b = k["behaviour"]
        return f"{many(len(b.get('members', [])), 'member')}" + (f", built on {names([x['name'] for x in b['builds_on']])}." if b.get("builds_on") else ".")
    gets = f"Takes {join([code(p) for p in k['params'][:5]])}{' and more' if len(k['params']) > 5 else ''}" if k["params"] else "Takes no arguments"
    last = [x for x in k["returns"] if x["text"]]
    return gets + (f", returns {code(last[-1]['text'], 50)}." if last else ", hands out values one at a time." if k["yields"] else ", returns nothing.")


def _profile(k: dict) -> str:
    kinds = list(dict.fromkeys(KIND_WORDS[e["kind"]] for e in _effects(k)))
    errors = [r["type"] for r in _errors(k) if r["escapes"]]
    return (f"Touches {join(kinds[:4])}" if kinds else "No effect outside itself was recognised") + (f"; can end with {names(errors)}." if errors else ".")


# ---- what ----------------------------------------------------------------------------
def what(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    if k["is_type"]:
        return _what_type(st, k)
    returns, params = [x for x in k["returns"] if x["text"]], k["params"]
    if st.easy:
        given = list(dict.fromkeys(x for p in params if (x := spoken(p, k["types"].get(p, "")))))
        if given:
            st.add("what", f"To do its work it is given {join(given[:4])}{' and more' if len(given) > 4 else ''}", path, line)
        if returns:
            value = returns[-1]["text"] if len({x["text"] for x in returns}) == 1 else ""
            if re.fullmatch(r"[$@]?[A-Za-z_]\w*", value) and value.lower() not in ("none", "null", "nil", "true", "false", "undefined", "self", "this", "res", "ret", "rv", "out", "err", "result", "value") and not value.lower().endswith("ed") and len(value) > 2:
                st.add("what", f"When it is done, it hands back {spoken(value)}", path, returns[-1]["line"])
            elif {x["text"].lower() for x in returns} <= {"true", "false"}:
                st.add("what", "It answers a question with yes or no", path, returns[-1]["line"])
            else:
                st.add("what", "When it is done, it hands a result back to the code that asked for it", path, returns[-1]["line"])
        elif k["read"] and not k["yields"]:
            st.add("what", "It hands nothing back. What counts is what it changes or does on the way", path, line)
        return None
    if st.level == "learner":
        for x in [x for x in re.split(r"(?<=[.])\s+(?=(?:In|Out|Ideas to look for): )", told["simple"]) if x.startswith(("In: ", "Out: "))]:
            st.add("what", x.replace("In: nothing.", "Nothing goes in.").replace("In: ", "What goes in: ").replace("Out: ", "What comes out: "), path, line)
        if k["parent"]:
            st.add("what", f"It is a method: it works on one {code(k['parent']['name'])}" + (f", which is described as “{k['parent']['doc'][0].rstrip('.')}”" if k["parent"]["doc"] else ""), path, line)
        return None
    if st.level == "intermediate":
        for x in returns[:3] if len(returns) > 1 else []:
            st.add("what", f"Returns {code(x['text'], 70)}{' when ' + join([asked(w) for w in x['when'][-2:]]) if x['when'] else ''}", path, x["line"])
        typed = [f"{code(p)}: {code(k['types'][p])}" for p in params if p in k["types"]]
        if typed:
            st.add("what", f"Declared types: {join(typed[:5])}", path, line)
        for x in [x for x in k["behaviour"]["requires"] if x.get("kind") == "check"][:2]:
            st.add("what", f"Expects that {code(x['text'].split(', otherwise')[0], 90)}{(', otherwise' + x['text'].split(', otherwise')[1]) if ', otherwise' in x['text'] else ''}", path, x["line"])
        for r in [r for r in told["lines"] if r["text"].startswith("Return ") and " It " in r["text"]][:1]:
            st.add("what", _third(r["text"]), path, r["start"])
        if not st.points["what"]:
            st.add("what", f"The signature is {code(k['signature'], 120)}", path, line)
        return None
    if st.level == "advanced":
        for name, x in list(_records(k, True).items())[:3]:
            st.add("what", f"{_does(x).capitalize()} the stored {code(name)}", x["path"], x["line"], x["certainty"])
        for e in [e for e in _effects(k, True) if e["kind"] != "database"][:3]:
            st.add("what", e["text"].split(": ")[0] + (f" with {code(e['text'].split(': ', 1)[1], 70)}" if ": " in e["text"] else ""), e["path"], e["line"], e["certainty"])
        if k["async"]:
            st.add("what", "It is asynchronous: a call only gives something to wait for", path, line)
        if k["yields"]:
            st.add("what", "It is a generator: nothing in it runs before the first value is asked for", path, line)
        if not st.points["what"] and k["read"]:
            far = _effects(k, False)
            st.add("what", f"It has no effect of its own that was recognised; {'what it changes happens in functions that it calls' if far else 'callers see only its result'}", path, line, "inferred")
        return None
    return _what_deep(st, k, told)


def _what_deep(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    b = k["behaviour"]
    kinds = b.get("implementations", [])
    if kinds:
        st.add("what", f"Which code runs is decided while the program runs: {names([_owner(x) for x in kinds])} {'replaces' if len(kinds) == 1 else 'replace'} it", kinds[0]["path"], kinds[0]["start"], kinds[0]["certainty"])
    for x in b.get("builds_on", [])[:1]:
        st.add("what", f"It replaces {code(_owner(x))}, so callers that know only that one can end up here", x["path"], x["start"], x["certainty"])
    for x in re.split(r"(?<=\.)\s+(?=[A-Z])", told["simple"]):
        if x.startswith(("It takes for granted", "Callers can get", "Callers have to tell", "When it stops with")):
            st.add("what", x, path, line)
    if x := k["race"]:
        st.add("what", f"A possible race: line {x['read']} reads {code(x['model'])}, line {x['check']} checks {code(x['name'])} and line {x['write']} changes it, with no lock and no condition in the update to be seen. Two runs at the same time can both pass the check", path, x["check"], "inferred")
    stored = next((e for e in _effects(k, True) if e["kind"] == "database" and e["text"].startswith("Changes")), None)
    if (x := k["after"]) and stored:
        st.add("what", f"It changes stored data before the whole task is known to succeed: afterwards {code(x['user'])} runs {code(x['name'])} (line {x['line']}), which can fail with {code(x['type'])}. Nothing that undoes the change was seen there", stored["path"], stored["line"], "inferred")
    outside = [c for c in b["changes"] if c["what"] in ("argument", "outside", "field")]
    if outside:
        st.add("what", f"It leaves {names([c['name'] for c in outside])} changed for whoever else holds {'it' if len(outside) == 1 else 'them'}", path, outside[0]["line"], outside[0]["certainty"])
    if not st.points["what"]:
        n = len([w for w in k["work"] if not w["test"]])
        st.add("what", f"It rests on {many(n, 'other piece')} of this repository, and no change that it leaves behind was recognised" if n else "It uses nothing else from this repository, and no change that it leaves behind was recognised", path, line, "inferred")


def _owner(x: dict) -> str:
    return f"{x['name']} in {x['path'].rsplit('/', 1)[-1]}"


def _what_type(st: Story, k: dict) -> None:
    path, line = _place(k)
    b, name = k["behaviour"], k["ref"]["name"]
    fields = [f for f in b.get("fields", []) if not f["name"].startswith("_")] or b.get("fields", [])
    methods = [m for m in b.get("members", []) if m["kind"] in ("function", "method") and not m["name"].startswith("_")]
    if st.easy:
        if fields:
            st.add("what", f"For each one, the program remembers {join([spoken(f['name']) for f in fields[:4]])}{' and more' if len(fields) > 4 else ''}", path, fields[0]["line"])
        if methods:
            told = [low(x) for m in methods[:8] if (x := naming.clause(m["summary"]) if m["summary"] else "")]
            st.add("what", f"It can do {many(len(methods), 'thing')}" + (f". One of them: it {told[0]}" if told else ""), path, methods[0]["line"])
        if k["model"]:
            st.add("what", "It is stored, so it is still there after the program was stopped", path, line)
    elif st.level == "learner":
        if fields:
            st.add("what", f"Its attributes are {names([f['name'] for f in fields], 6)}: the data that each object keeps", path, fields[0]["line"])
        if methods:
            st.add("what", f"Its methods are {names([m['name'] for m in methods], 5)}: what can be done with an object", path, methods[0]["line"])
        for x in b.get("builds_on", [])[:1]:
            st.add("what", f"It inherits from {code(x['name'])}: what is not written here is looked up there", x["path"], x["start"], x["certainty"])
    elif st.level == "intermediate":
        for m in [m for m in methods if m["summary"]][:4]:
            st.add("what", f"{code(m['name'])}: {low(facts.tidy(m['summary'], 140))}", path, m["line"], source="documentation")
        typed = [f"{code(f['name'])} ({code(f['type'], 30)})" for f in fields if f["type"]]
        if typed:
            st.add("what", f"Fields with declared types: {join(typed[:6])}{' and more' if len(typed) > 6 else ''}", path, fields[0]["line"])
    elif st.level == "advanced":
        later = [c for c in b["changes"] if c["what"] == "field"]
        if later:
            st.add("what", f"Its objects change: {names([c['name'] for c in later], 4)} {'is' if len({c['name'] for c in later}) == 1 else 'are'} written by its methods", path, later[0]["line"], later[0]["certainty"])
        elif fields and methods:
            st.add("what", "No method was seen to change a field, so its objects can be shared between users", path, line, "inferred")
        for x in b.get("composition", [])[:2]:
            st.add("what", x["text"], x["path"], x["line"], x["certainty"])
        for name_, x in list(_records(k).items())[:2]:
            if name_ != name:
                st.add("what", f"Its methods {_does(x).replace('reads', 'read').replace('writes', 'write').replace('uses', 'use')} the stored {code(name_)}", x["path"], x["line"], x["certainty"])
    else:
        kinds = b.get("implementations", [])
        if kinds:
            st.add("what", f"{names([x['name'] for x in kinds])} build{'s' if len(kinds) == 1 else ''} on it and can replace what its methods do", kinds[0]["path"], kinds[0]["start"], kinds[0]["certainty"])
        if b.get("overrides"):
            o = b["overrides"][0]
            st.add("what", f"It replaces {names([x['name'] for x in b['overrides']])} of the type that it builds on; code that knows only that type runs these versions", path, o["line"], o["certainty"])
        makers = [c for c in b.get("created_by", []) if not c["test"]]
        if makers:
            st.add("what", f"{many(len(makers), 'place')} create{'s' if len(makers) == 1 else ''} it, so a new required value has to be added there", makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
    if not st.points["what"]:
        n = len(b.get("members", []))
        st.add("what", {"beginner": "It has no content of its own that could be read here", "learner": "It adds no attributes or methods of its own", "intermediate": f"It is a {k['ref']['kind']} with {many(n, 'member')}", "advanced": "It has no behaviour of its own that was recognised", "deep": "Its name and its place in the hierarchy are all that others can rely on"}[st.level] if n < 1 else f"It is a {k['ref']['kind']} with {many(n, 'member')}: {names([m['name'] for m in b['members']], 5)}", path, line)


# ---- why -----------------------------------------------------------------------------
def why(st: Story, k: dict) -> None:
    path, line = _place(k)
    more = [x for x in k["doc"][1:] if x.rstrip(".") != k["ref"]["summary"].rstrip(".")]
    reasons = [x for x in more if facts.REASON.search(x)]
    notes = [c for c in k["comments"] if facts.REASON.search(c["text"]) and not facts.OPEN_WORK.search(c["text"])]
    stated = [t for t in k["tests"] if t["how"] == "direct" and len(words(t["name"]).split()) >= 5 and t["name"].lower().startswith(("test", "it ", "should"))]
    goal, at = _goal(k)
    explained = bool(more or notes or reasons)
    if st.easy:
        if goal:
            told = naming.clause(goal)
            st.add("why", f"It is one step of something larger, which {told}" if told else f"It is needed for this: {low(goal)}", at["path"], at["line"], at["certainty"], "documentation")
        for x in [x for x in reasons if len(x) < 150 and "`" not in x][:1]:
            st.add("why", f"The author says: “{x.rstrip('.')}”", path, line, source="documentation")
    elif st.level == "learner":
        for u in [u for u in k["users"] if u["said"] and u["kind"] not in ("references",)][:2]:
            told = naming.clause(unnamed(u["said"], u["name"]))
            st.add("why", f"{code(u['name'])} needs it. That one {told}" if told else f"{code(u['name'])} needs it, described as “{u['said'].rstrip('.')}”", u["path"], u["line"], u["certainty"], "documentation")
        for x in more[:1]:
            st.add("why", f"Its description adds: “{x.rstrip('.')}”", path, line, source="documentation")
    elif st.level == "intermediate":
        for c in notes[:3]:
            st.add("why", f"A comment gives a reason: “{c['text'].rstrip('.')}”", path, c["line"], source="documentation")
        for t in stated[:2]:
            st.add("why", f"A test states what is expected: “{words(t['name']).removeprefix('test ')}”", t["path"], t["line"], t["certainty"], "tests")
        for x in reasons[:2]:
            st.add("why", f"The documentation says: “{x.rstrip('.')}”", path, line, source="documentation")
        if not st.points["why"]:
            for x in more[1:3] or more[:1]:
                st.add("why", f"The documentation says: “{x.rstrip('.')}”", path, line, source="documentation")
    elif st.level == "advanced":
        folders = sorted({u["path"].rpartition("/")[0] for u in k["users"]})
        if len(k["users"]) > 1:
            st.add("why", f"{len(k['users'])} users{f' in {len(folders)} folders' if len(folders) > 1 else ''} share it, so what it decides is decided in one place", k["users"][0]["path"], k["users"][0]["line"], "inferred")
        elif len(k["users"]) == 1:
            u = k["users"][0]
            st.add("why", f"It has a single user, {code(u['name'])}; it separates one concern and is not shared", u["path"], u["line"], "inferred")
        if k["file"]["summary"]:
            st.add("why", f"Its file is there for this: “{k['file']['summary'].rstrip('.')}”", path, 1, source="documentation")
    else:
        for c in [c for c in k["comments"] if facts.OPEN_WORK.search(c["text"])][:2]:
            st.add("why", f"The author left open work here: “{c['text'].rstrip('.')}”", path, c["line"], source="documentation")
        row = (k["past"] or {}).get("file")
        if row:
            st.add("why", f"In the recorded history its file was changed {many(row['commits'], 'time')}, last on {row['last']}" + (", mostly by one person" if row["single"] else ""), path, 1)
        if not explained and k["users"]:
            st.add("why", f"Its reason has to be read from its users: {names([u['name'] for u in k['users']])}", k["users"][0]["path"], k["users"][0]["line"], "inferred")
        flows = k["way"]["count"]
        if flows > 1:
            st.add("why", f"{flows} main flows go through it, for example “{k['way']['names'][-1]}”, so it serves more than one purpose", path, line, "inferred")
    if not st.points["why"]:
        _role(st, k)
    if not st.points["why"]:
        st.missing(f"No use of {code(k['ref']['name'])} was found, so what it is needed for cannot be seen here")
    if not explained and not (k["ref"]["summary_source"] == "documentation" and facts.REASON.search(k["ref"]["summary"])):
        st.missing(f"The source does not say why {code(k['ref']['name'])} was written this way" if k["ref"]["summary_source"] == "documentation" else f"The source does not say why {code(k['ref']['name'])} exists")


def _role(st: Story, k: dict) -> None:
    """When nothing gives a reason: what the graph shows about its part."""
    path, line = _place(k)
    users = [u for u in k["users"] if u["kind"] != "references"] or k["users"]
    if k["endpoints"]:
        e = k["endpoints"][0]
        st.add("why", "It is there to answer people who use the program over the web" if st.easy else f"It is there to answer {e['method']} {code(e['path'])}", e["file"], e["line"], e["certainty"])
    elif users:
        u = users[0]
        st.add("why", f"{'Another part' if len(users) == 1 else f'{len(users)} other parts'} of the program cannot do {'its' if len(users) == 1 else 'their'} work without it" if st.easy else _users_for(users), u["path"], u["line"], "inferred")
    elif k["way"]["flow"].get("kind") in ("command", "event", "start"):
        st.add("why", f"It runs when {trigger(k['way']['flow'], st.level)[1]}, so it is a beginning and not a helper", path, line, k["way"]["flow"]["certainty"])
    elif k["library"] and k["exported"] and not k["test"]:
        st.add("why", "No use of it was found in here, so it seems to be meant for programs that use this one", path, line, "inferred")
    elif k["test"]:
        st.add("why", "It belongs to the tests: it checks the program and is not part of it", path, line)


# ---- how -----------------------------------------------------------------------------
def how(st: Story, k: dict, told: dict) -> None:
    path, _ = _place(k)
    if k["is_type"]:
        return _how_type(st, k)
    mine = [w for w in k["work"] if not w["test"]]
    if st.easy:
        return _how_easy(st, k, told, mine)
    if st.level == "learner":
        for r in _rows(told, ("Loop", "Condition", "Exception", "Error handling", "Choice of cases", "Resource", "Update"))[:5]:
            st.add("how", r["text"].split(" (")[0] if len(r["text"]) > 320 else r["text"], path, r["start"])
        if not st.points["how"]:
            for r in _rows(told, ("Function call", "Variable", "Attribute", "Return"))[:4]:
                st.add("how", r["text"], path, r["start"])
    elif st.level == "intermediate":
        for w in [w for w in mine if w["kind"] != "queries" and not (w["creates"] and any(r["type"] == w["name"] for r in k["behaviour"]["raises"]))][:5]:
            text, sure, source = says(w)
            text = f"Creates {code(w['name'])}" if w["creates"] else text or f"Calls {code(w['name'])}"
            st.add("how", f"{text}{_conditions(w['when'])}{', once for each round of a loop' if w['repeats'] else ''}{', later and not at once' if w['later'] else ''}", path, w["line"], "inferred" if "inferred" in (sure, w["certainty"]) else sure, source)
        for name, x in list(_records(k, True).items())[:2]:
            st.add("how", f"{_does(x).capitalize()} {code(name)} in the stored data", x["path"], x["line"], x["certainty"])
        for r in told["lines"]:
            if r["depth"] >= 1 and len(r["text"]) < 330 and len(st.points["how"]) < 5 and r["text"].startswith(("Branch on", "Iterate over", "Loop ", "Dispatch on", "Raise", "Handle")):
                text = re.sub(r"^Branch on `[^`]*`: ", "It decides by this question: ", re.sub(r", unwinding to the nearest matching handler", "", r["text"]))
                st.add("how", _third(text), path, r["start"])
        if not st.points["how"]:
            for x in [x for x in re.split(r"In \d+ steps?: ", told["simple"], maxsplit=1)[1:] if x]:
                st.add("how", f"Step by step: {x}", path, k["ref"]["start"])
    elif st.level == "advanced":
        _remarks(st, k, told, r"stays? done|runs again in every round|two steps, so two runs|Nothing on this line waits|not seen by anyone|ignored here|order matters|failure ends here|is not told which|earlier rounds changed|runs? once per round")
        for e in told["edge_cases"]:
            if re.search(r"SQL injection|cross-site|program code|waits for the previous|caught here|created only once|thrown away|catches every kind", e["text"]) or "itself, so whoever passed" in e["text"] and not re.search(r"`(session|db|conn|tx)\.", e["text"]):
                st.add("how", e["text"], path, e["line"])
        if told["complexity"] and not told["complexity"].startswith("No loops"):
            st.add("how", told["complexity"], path, k["ref"]["start"])
        for r in told["lines"] if not st.points["how"] else []:
            if m := re.search(r"If `[^`]+` fails, (?:the function ends here|control goes to)[^.]*\.", r["text"]):
                st.add("how", m[0], path, r["start"])
                break
        if not st.points["how"]:
            st.add("how", re.split(r"(?<=\.)\s", told["simple"])[0], path, k["ref"]["start"])
    else:
        for e in _effects(k, False)[:4]:
            chain = " → ".join(code(x["name"]) for x in e["through"][:4])
            st.add("how", f"Through {chain}: {low(e['text'].split(': ')[0])}", e["path"], e["line"], e["certainty"])
        for x in k["behaviour"].get("settings", [])[:2]:
            st.add("how", f"The setting {code(x['name'])} changes what happens" + (f", read in {code(x['through'][-1]['name'])}" if x["through"] else ""), x["path"], x["line"], x["certainty"], "configuration")
        _remarks(st, k, told, r"not repeatable|may rely on this|while the loop goes through|sees this change|having run first|still be using|Assumed of")
        if not st.points["how"]:
            st.add("how", re.split(r"(?<=\.)\s", told["simple"])[0], path, k["ref"]["start"])
    return None


def _remarks(st: Story, k: dict, told: dict, wanted: str) -> None:
    """What the explanation of the lines remarks at this level, without the description of the line."""
    rx = re.compile(wanted)
    for r in told["lines"]:
        for x in re.split(r"(?<=[.])\s+(?=[A-Z`])", r["text"])[1:]:
            if rx.search(x) and len(x) < 260:
                st.add("how", x, k["ref"]["path"], r["start"])


def _how_easy(st: Story, k: dict, told: dict, mine: list[dict]) -> None:
    path, _ = _place(k)
    found: list[tuple[int, str, str, str]] = []
    errors = {r["type"]: r for r in k["behaviour"]["raises"]}
    for w in mine:
        if w["name"] in errors or w["kind"] == "queries":
            continue
        text, sure, source = says(w, plain=True)
        if text and source == "documentation" and not w["creates"] and "`" not in text:
            found.append((w["line"], text, "inferred" if w["certainty"] == "inferred" else sure, source))
    for r in k["behaviour"]["raises"]:
        if r["raised_in"].get("id") == k["ref"]["id"] and r["type"] and not r["again"]:
            found.append((r["line"], f"it stops when {error_words(r['type'], k['errors'].get(r['type'], {}))}", r["certainty"], "documentation" if k["errors"].get(r["type"], {}).get("said") else "code"))
            break
    records = _records(k, True)
    if records:
        x = next(iter(records.values()))
        said = {"reads": "looks up", "writes": "stores", "reads and writes": "looks up and changes", "uses": "works with"}[_does(x)]
        found.append((x["line"], f"it {said} {join([spoken(n).replace('the ', 'the stored ') for n in list(records)[:2]])}", x["certainty"], "code"))
    for x in k["behaviour"].get("settings", []):
        if not x["through"]:
            found.append((k["ref"]["start"], f"it looks up the setting {code(x['name'])}, which is given from outside", x["certainty"], "configuration"))
            break
    else:
        for r in told["lines"]:
            if m := re.search(r"environ(?:\.get)?|getenv|process\.env|Getenv|env::var", r["text"]):
                name = re.search(r"[\"'.(]([A-Z][A-Z0-9_]{3,})\b", r["text"][m.start():])
                found.append((r["start"], f"it looks up {'the setting ' + code(name[1]) if name else 'a setting'}, which is given from outside", "verified", "code"))
                break
    for e in _effects(k, True):
        said = {"network": "it asks another computer over the network", "file": "it works with a file", "process": "it starts another program or hands work on", "output": "it writes out a message"}.get(e["kind"])
        if said and all(x[1] != said for x in found):
            found.append((e["line"], said, e["certainty"], "code"))
    if len(found) < 2:
        for r in told["lines"]:
            if r["depth"] == 1 and (m := re.match(r"Go through (.+?) one at a time", r["text"])):
                found.append((r["start"], f"it goes through {spoken(m[1]) if re.fullmatch(r'`[A-Za-z_]+`', m[1]) else 'a list'} one by one", "verified", "code"))
            elif r["depth"] == 1 and (m := re.match(r"Check whether `(\w+)` is (missing|empty|false, empty or missing|true or not empty|not empty)\b", r["text"])) and (thing := spoken(m[1], k["types"].get(m[1], ""))):
                found.append((r["start"], f"it checks whether {thing} {'is there' if m[2] in ('true or not empty', 'not empty') else 'is missing'}", "verified", "code"))
    chosen = sorted({x[1]: x for x in found[:6]}.values())[:3]
    for i, (line, text, sure, source) in enumerate(chosen):
        lead = "" if len(chosen) == 1 else "First, " if i == 0 else "Then " if i < len(chosen) - 1 or len(chosen) == 2 else "At the end, "
        st.add("how", lead + text, path, line, sure, source)
    if not st.points["how"] and k["read"]:
        given = [x for p in k["params"] if (x := spoken(p, k["types"].get(p, "")))]
        st.add("how", f"It works out its answer from {join(given[:3])}, in {many(len([r for r in told['lines'] if r['depth'] == 1]) or 1, 'small step')}" if given else "It does its work in a few small steps that need nothing from outside" if not mine else f"It leaves most of the work to {many(len(mine), 'other part')} of the program", path, k["ref"]["start"], "inferred")


def _how_type(st: Story, k: dict) -> None:
    path, line = _place(k)
    b = k["behaviour"]
    cycle = b.get("lifecycle", [])
    makers = [c for c in b.get("created_by", []) if not c["test"]]
    if st.easy:
        if makers:
            st.add("how", f"The program makes a new one in {many(len({(c['path'], c['line']) for c in makers}), 'place')}", makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
        elif k["model"]:
            st.add("how", "The database keeps one row for each of them, a bit like a line in a table", path, line, source="knowledge")
    elif st.level == "learner":
        for x in cycle[:2]:
            st.add("how", f"{code(x['name'])} runs at the {x['stage']} of an object's life" + (f": {low(facts.tidy(x['text'], 120))}" if x["text"] else ""), path, x["line"])
        if makers:
            st.add("how", f"{code(makers[0]['symbol'].get('name') or makers[0]['path'])} makes an object of it", makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
        for n in k["beside"][:1]:
            if n["how"]:
                st.add("how", f"In its file it works together with {code(n['symbol']['name'])}, which {n['how'][0].replace('used by it', 'it uses').replace('uses it', 'uses it')}", n["symbol"]["path"], n["symbol"]["start"])
    elif st.level == "intermediate":
        for x in b.get("composition", [])[:3]:
            st.add("how", x["text"], x["path"], x["line"], x["certainty"])
        methods = [m for m in b.get("members", []) if m["kind"] == "constructor"]
        if methods:
            st.add("how", f"It is constructed with {code(facts.tidy(methods[0]['signature'], 110), 110)}", path, methods[0]["line"])
        for r in _errors(k)[:2]:
            st.add("how", f"{code(r['raised_in'].get('name', ''))} can raise {code(r['type'])}" if r["raised_in"] else "", r["path"], r["line"], r["certainty"])
    elif st.level == "advanced":
        for e in [e for e in _effects(k, True) if e["kind"] != "state"][:4]:
            st.add("how", e["text"].split(": ")[0] + (f" with {code(e['text'].split(': ', 1)[1], 70)}" if ": " in e["text"] else ""), e["path"], e["line"], e["certainty"])
        if any(x["stage"] == "end" for x in cycle):
            x = next(x for x in cycle if x["stage"] == "end")
            st.add("how", f"It holds something that has to be given back: {code(x['name'])} does that", path, x["line"], "inferred")
    else:
        for e in _effects(k, False)[:3]:
            st.add("how", f"Through {' → '.join(code(x['name']) for x in e['through'][:4])}: {low(e['text'].split(': ')[0])}", e["path"], e["line"], e["certainty"])
        for x in b.get("settings", [])[:2]:
            st.add("how", f"The setting {code(x['name'])} changes what it does", x["path"], x["line"], x["certainty"], "configuration")
    if not st.points["how"]:
        members = [m for m in b.get("members", []) if m["kind"] not in ("variable", "key")]
        if users := [u for u in k["users"] if u["kind"] != "references"]:
            st.add("how", {"beginner": "Other parts of the program use it to pass this information around", "learner": f"{code(users[0]['name'])} shows it in use", "intermediate": f"{names([u['name'] for u in users])} use{'s' if len(users) == 1 else ''} it directly", "advanced": f"It is used by {many(len(users), 'place')} and starts nothing on its own", "deep": f"What it means in practice is decided by its {many(len(users), 'user')}"}[st.level], users[0]["path"], users[0]["line"], users[0]["certainty"])
        elif members:
            st.add("how", f"Its work is divided over {names([m['name'] for m in members], 4)}" if not st.easy else f"It is made of {many(len(members), 'smaller piece')}", path, members[0]["line"])


# ---- where ---------------------------------------------------------------------------
def where(st: Story, k: dict) -> None:
    path, line = _place(k)
    flow, m = k["way"]["flow"], k["module"]
    users = [u for u in k["users"] if u["kind"] != "references"] or k["users"]
    if st.easy:
        first = k["way"]["before"][0] if k["way"]["before"] else None
        if first:
            st.add("where", f"It is used when {trigger({'kind': first['begins'], 'steps': [first], 'addresses': []}, 'beginner')[1]} on the page", first["path"], first["line"], "inferred")
        elif flow and flow["kind"] != "function":
            st.add("where", f"It is used when {trigger(flow, 'beginner')[1]}", flow["path"], flow["line"], flow["certainty"])
        if m and LAYER.get(m["layer"]):
            st.add("where", f"It is in the part of the program that {LAYER[m['layer']]}", path, line, "inferred")
        return
    if st.level == "learner":
        near = [n for n in k["beside"] if n["how"]][:3]
        for n in near:
            rel = "uses it" if "uses it" in n["how"] else "is used by it"
            st.add("where", f"In the same file, {code(n['symbol']['name'])} {rel}" + (f": {low(n['said'])}" if n["said"] and rel != "uses it" else ""), n["symbol"]["path"], n["symbol"]["start"])
        if k["file"]["summary"]:
            st.add("where", f"The file {code(path.rsplit('/', 1)[-1])} is about this: {low(k['file']['summary'])}", path, 1, source="documentation")
        elif not near:
            st.add("where", f"It is in {code(path)}, beside {names([n['symbol']['name'] for n in k['beside']])}" if k["beside"] else f"It is in {code(path)} on its own", path, line)
    elif st.level == "intermediate":
        for u in users[:4]:
            verb = {"requests": "sends the request that reaches it", "renders": "shows it", "publishes": "hands it work for later", "handles": "is connected to it by an event", "queries": "works with it as stored data", "inherits": "builds on it", "implements": "implements it", "references": "names it as a type"}.get(u["kind"], "calls it")
            st.add("where", f"{code(u['name'])} {verb}", u["path"], u["line"], u["certainty"])
        for e in k["endpoints"][:3]:
            st.add("where", f"It answers {e['method']} {code(e['path'])}" + (f"; {e['note']}" if e["note"] else ""), e["file"], e["line"], e["certainty"])
    elif st.level == "advanced":
        if m:
            others = sorted({w["symbol"]["path"].rpartition("/")[0] for w in k["work"] if w["symbol"]["path"].rpartition("/")[0] != path.rpartition("/")[0]})
            st.add("where", f"It is in the layer “{m['layer']}”" + (f" and reaches into {names(others)}" if others else " and depends on nothing outside its folder that was found"), path, line, "inferred")
        for x in k["guards"][:3]:
            st.add("where", f"{code(x['name'])} runs before the handler that leads here", x["path"], x["line"], x["certainty"])
        for x in k["behaviour"].get("settings", [])[:1]:
            st.add("where", f"It depends on the setting {code(x['name'])}", x["path"], x["line"], x["certainty"], "configuration")
        if flow and not k["guards"] and flow["kind"] == "endpoint":
            st.add("where", "No check in front of the request that leads here was found", flow["path"], flow["line"], "inferred")
    else:
        if k["way"]["count"]:
            chain = [s for s in [*k["way"]["before"], *k["way"]["above"]]]
            if len(chain) > 2:
                st.add("where", f"It is {len(chain) - 1} steps away from what starts it: {' → '.join(code(s['name']) for s in chain[:6])}", chain[0]["path"], chain[0]["line"], "inferred" if any(s["certainty"] == "inferred" for s in chain) else "verified")
        doubtful = [u for u in k["users"] if u["certainty"] == "inferred"]
        if doubtful:
            st.add("where", f"{many(len(doubtful), 'link')} to it {'is' if len(doubtful) == 1 else 'are'} inferred: {doubtful[0]['how'] or 'the name fits'}", doubtful[0]["path"], doubtful[0]["line"], "inferred")
        for x in (k["past"] or {}).get("together", [])[:2]:
            if not x["linked"]:
                st.add("where", f"Its file often changes together with {code(x['path'])}, although no link between them is visible", x["path"], 1, "inferred")
        for e in k["endpoints"][:1]:
            st.add("where", f"No code here calls it: the framework does, for {e['method']} {code(e['path'])}. That address is its only link" if not k["users"] else "", e["file"], e["line"], e["certainty"])
        files = k["reach"]["files"]
        if len(files) > 1:
            st.add("where", f"Code in {len(files)} files leads to it", files[0] if files[0] != path else files[1], 1, "inferred")
    if not st.points["where"]:
        st.add("where", {"learner": f"It is in {code(path)}", "intermediate": f"It is in {code(path)}; no user of it was found in this repository", "advanced": f"It is in {code(path)}", "deep": f"Nothing in this repository was found to lead to it, so {code(path)} is the only place that shows it"}[st.level], path, line, "verified" if st.level in ("learner", "advanced") else "inferred")


# ---- what if -------------------------------------------------------------------------
def whatif(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    errors, reach, tests = [r for r in _errors(k) if r["escapes"]], k["reach"], k["tests"]
    goal, _ = _goal(k)
    if st.easy:
        for r in [r for r in errors if _answer_for(k, r["type"]) or r["raised_in"].get("id") == k["ref"]["id"] or k["errors"].get(r["type"], {}).get("said")][:1]:
            answer = _answer_for(k, r["type"])
            then = f"the visitor gets the answer “{STATUS[answer['status']]}”" if answer and answer["status"] in STATUS else "the work stops there, and the code that asked for it is told"
            st.add("whatif", f"If {error_words(r['type'], k['errors'].get(r['type'], {}))}, {then}", answer["path"] if answer else r["path"], answer["line"] if answer else r["line"], r["certainty"], "documentation" if k["errors"].get(r["type"], {}).get("said") else "code")
        if goal or reach["direct"]:
            told_ = naming.clause(goal) if goal else ""
            st.add("whatif", f"If this did not work, nothing that {told_.split(' ')[0]} … would work either" if False else f"If it had a mistake in it, {many(reach['direct'], 'other part')} of the program would be affected first" if reach["direct"] else "If it did not work, the larger task would fail as well", path, line, "inferred")
        elif not errors:
            st.add("whatif", "If it were taken away, nothing else in this program was found that would notice at once", path, line, "inferred")
    elif st.level == "learner":
        for r in errors[:2]:
            known = _handled(r)
            st.add("whatif", f"It can raise the exception {code(r['type'])}" + (f"; {known}" if known else "; no code that catches it was found"), r["path"], r["line"], r["certainty"])
        if k["params"] and k["users"] and not k["is_type"]:
            st.add("whatif", f"If you rename {code(k['ref']['name'])} or add an input, the calls in {names([u['name'] for u in k['users']])} have to change as well", k["users"][0]["path"], k["users"][0]["line"], k["users"][0]["certainty"])
        elif k["is_type"] and k["users"]:
            st.add("whatif", f"If you rename one of its attributes, {names([u['name'] for u in k['users']])} can stop working", k["users"][0]["path"], k["users"][0]["line"], "inferred")
        for t in [t for t in tests if t["how"] == "direct"][:1]:
            st.add("whatif", f"The test {code(t['name'] or t['path'])} would show a mistake", t["path"], t["line"], t["certainty"], "tests")
    elif st.level == "intermediate":
        for r in errors[:3]:
            when = [w["text"] for w in r["when"] if not w["text"].startswith(("for ", "while "))]
            caught = re.match(r"(?:except|catch|rescue)\s*\(?\s*([\w.:]+)", when[-1]) if when else None
            if caught:  # it is raised inside a handler: another error is its cause
                when = []
            answer = _answer_for(k, r["type"])
            st.add("whatif", f"{code(r['type'])} leaves it" + (f" when {asked(when[-1])}" if when else f" in place of {code(caught[1])}, which it answers" if caught else "") + (f"; the request is then answered with {answer['status']}" if answer and answer["status"] else f"; {_handled(r)}" if _handled(r) else ""), r["path"], r["line"], r["certainty"])
        for t in tests[:2]:
            st.add("whatif", f"After a change, run {code(t['path'])}" + (f": {code(t['name'])} calls it" if t["how"] == "direct" and t["name"] else ", which reaches it through other code"), t["path"], t["line"], t["certainty"], "tests")
    elif st.level == "advanced":
        for r in re.split(r"(?<=\.)\s+(?=[A-Z])", told["simple"]):
            if r.startswith("Changes objects") or "is not caught here" in r:
                st.add("whatif", r, path, line)
        if reach["direct"]:
            st.add("whatif", f"A change reaches {many(reach['direct'], 'function')} directly" + (f" and {reach['all'] - reach['direct']:,} more through {'it' if reach['direct'] == 1 else 'them'}" if reach["all"] > reach["direct"] else "") + (f", up to {names([e['method'] + ' ' + e['path'] for e in reach['endpoints']], 2)}" if reach["endpoints"] else ""), k["users"][0]["path"] if k["users"] else path, k["users"][0]["line"] if k["users"] else line, "inferred")
        if k["model"]:
            st.add("whatif", "A changed field needs a change of the stored table as well; rows that exist keep their old form", path, line, source="knowledge")
    else:
        direct = [t for t in tests if t["how"] == "direct"]
        if not tests:
            st.add("whatif", "No test was found that would notice a change here", path, line, "inferred", "tests")
        elif not direct:
            st.add("whatif", f"Tests reach it only through other code, for example {code(tests[0]['name'] or tests[0]['path'])}, so a wrong detail can pass unnoticed", tests[0]["path"], tests[0]["line"], "inferred", "tests")
        elif errors and not any(re.search(rf"\b{re.escape(r['type'])}\b", " ".join(t["name"] for t in direct)) for r in errors):
            st.add("whatif", f"{many(len(direct), 'test')} call{'s' if len(direct) == 1 else ''} it, but none is named after {code(errors[0]['type'])}; check whether the failure is tested", direct[0]["path"], direct[0]["line"], "inferred", "tests")
        for r in [r for r in errors if not r["handled_by"]][:1]:
            st.add("whatif", f"No handler for {code(r['type'])} was found two levels up", r["path"], r["line"], "inferred")
        if k["is_type"] and k["behaviour"].get("implementations"):
            st.add("whatif", f"A new abstract method breaks {many(len(k['behaviour']['implementations']), 'type')} that build{'s' if len(k['behaviour']['implementations']) == 1 else ''} on it", k["behaviour"]["implementations"][0]["path"], k["behaviour"]["implementations"][0]["start"], "inferred")
        if k["blind"]:
            st.missing(k["blind"])
    if not st.points["whatif"]:
        n = reach["direct"]
        st.add("whatif", {"beginner": "", "learner": f"No code was found that depends on it, so a change stays inside {code(path.rsplit('/', 1)[-1])}" if not n else f"A change here is felt by {many(n, 'other function')}", "intermediate": "No error that leaves it was recognised, and no test was found that covers it", "advanced": "No other code in this repository was found that a change would reach", "deep": "What a change breaks can only be judged by its tests"}[st.level], path, line, "inferred")
    if not tests and st.level in ("learner", "intermediate", "advanced"):
        st.missing(f"No test that covers {code(k['ref']['name'])} was found")


# ---- the way through the program ---------------------------------------------------------
def steps(st: Story, k: dict) -> None:
    """From the trigger to the answer, for the main flow that the subject takes part in."""
    road, me = k["way"], k["ref"]
    flow = road["flow"]
    if not flow:
        return _steps_alone(st, k)
    before, above = road["before"], road["above"]
    st.flow = flow["steps"]
    begun = False
    if before:
        s = before[0]
        title, text = trigger({"kind": s["begins"], "steps": [s], "addresses": []}, st.level)
        st.step(title, f"{text}, and the page begins with this: {words(s['name'])}" if st.easy else f"{text}, and {code(s['name'])} runs", "trigger", s["path"], s["line"], _ref(s), s["certainty"])
        for s in before[1:][-1 if st.easy else -3:] if not st.easy else []:
            st.step(titled(s["name"]), step_line(st, s), "handler", s["path"], s["line"], _ref(s), s["certainty"])
        begun = True
    root = above[0]
    title, text = trigger(flow, st.level)
    if not (begun and st.easy):
        st.step(title, text, "trigger" if not begun else "outside", root["path"], flow["line"], _ref(root), flow["certainty"])
    for x in k["guards"][:1 if st.easy else 3]:
        note = facts.tidy(x["text"], 140) if x["symbol"].get("summary_source") == "documentation" else ""
        st.step("A check comes first" if st.easy else f"Check: {x['name']}", (naming.clause(note) and f"Before anything else, the program {naming.clause(note)}" or note or f"{code(x['name'])} runs first") if st.easy else ((note if st.level in ("learner", "intermediate") else "") or f"{code(x['name'])} runs before the handler" + (f": {low(x['how'])}" if x["how"] else "")), "check", x["path"], x["line"], _small(x["symbol"]), x["certainty"])
    chain = above if len(above) <= 5 else [*above[:2], *above[-2:]]
    for s in chain:
        here = s["id"] == me["id"]
        if s is root and not here and st.easy:
            continue
        st.step(("This step: " if here else "") + titled(s["name"]), step_line(st, s, k if here else None), "handler" if s is root else "data" if s["does"] == "data" else "work", s["path"], s["line"], _ref(s), s["certainty"])
    inner = road["below"]
    room = {"beginner": 1, "learner": 3, "intermediate": 6, "advanced": 6, "deep": 7}[st.level]
    failing = {r["type"] for r in k["behaviour"]["raises"]}
    for s in [s for s in inner if s["name"] not in failing and s["kind"] != "variable"][:room]:
        st.step(titled(s["name"]), step_line(st, s), {"data": "data", "request": "outside", "event": "outside"}.get(s["does"], "work"), s["at"], s["at_line"], _ref(s), s["certainty"])
    if not st.easy:
        for e in [e for e in _effects(k) if e["kind"] in ("network", "process", "file")][:2]:
            st.step("Outside the program", f"{e['text'].split(': ')[0]}" + (f", {code(e['text'].split(': ', 1)[1], 60)}" if ": " in e["text"] and st.level in ("advanced", "deep") else ""), "outside", e["path"], e["line"], None, e["certainty"])
    good = next((a for a in k["answers"] if a["kind"] in ("returned", "sent") and not a["when"]), None) or next((a for a in reversed(k["answers"]) if a["kind"] in ("returned", "sent")), None)
    if good:
        st.step("The answer", "The result goes back to whoever asked" if st.easy else f"{sentence(good['text']).rstrip('.') if good['kind'] == 'sent' else code(good['text'].removeprefix('Returns '), 70) + ' is sent back'}", "answer", good["path"], good["line"], None, good["certainty"])
    for r in [r for r in _errors(k) if r["escapes"]][:1 if st.easy else 2]:
        a = _answer_for(k, r["type"])
        if a:
            st.step("When it goes wrong", f"If {error_words(r['type'], k['errors'].get(r['type'], {}))}, the answer is “{STATUS.get(a['status'], 'something went wrong')}”" if st.easy else f"{code(r['type'])} is turned into {'status ' + a['status'] if a['status'] else code(a['text'], 70)}", "error", a["path"], a["line"], None, a["certainty"])
        elif not st.easy and (h := r["handled_by"]) and h["path"]:
            st.step("When it goes wrong", f"{code(r['type'])} is caught by {code(h['name'])}", "error", h["path"], h["line"], _small(h["symbol"]), r["certainty"])
    return None


def _steps_alone(st: Story, k: dict) -> None:
    """No flow of the catalogue passes through it: its nearest user, the subject, and what it does."""
    me = k["ref"]
    if not k["users"] and not k["work"]:
        return
    if k["users"]:
        u = k["users"][0]
        st.step("Another part of the program needs it" if st.easy else f"{u['name']} calls it" if u["kind"] == "calls" else f"{u['name']} uses it", (low(u["said"]) if u["said"] and st.easy else f"{code(u['name'])} is where it begins" + (f": {low(u['said'])}" if u["said"] else "")), "trigger", u["path"], u["line"], u["symbol"], u["certainty"])
    st.step(f"This step: {titled(me['name'])}", step_line(st, {"name": me["name"], "id": me["id"], "does": "call"}, k), "work", me["path"], me["start"], _small(me))
    failing = {r["type"] for r in k["behaviour"]["raises"]}
    for w in [w for w in k["work"] if w["name"] not in failing and not w["test"]][:{"beginner": 2, "learner": 3}.get(st.level, 6)]:
        text = says(w, st.easy)[0]
        st.step(titled(w["name"]), text or f"{code(w['name'])} is {'created' if w['creates'] else 'used'}", "data" if w["kind"] == "queries" else "outside" if w["kind"] in ("requests", "publishes") else "work", me["path"], w["line"], w["symbol"], w["certainty"])


def _ref(s: dict) -> dict:
    return {"id": s["id"], "name": s["name"], "kind": s["kind"], "path": s["path"], "start": s["line"], "end": s["line"]} if s.get("id") else {}


def _small(x: dict) -> dict:
    return {a: x[a] for a in ("id", "name", "kind", "path", "start", "end") if a in x} if x.get("id") else {}


def step_line(st: Story, s: dict, k: dict | None = None) -> str:
    """One step for this reader."""
    said = s.get("said", "")
    text, _, _ = says({"name": s["name"], "said": said}, st.easy)
    if st.level == "advanced" and (k is None or not k["is_type"]):
        onward = [x["name"] for x in st.flow if x["from"] == s.get("step") and x["does"] != "data" and x["kind"] != "variable"]
        touched = [f"{ACCESS.get(x['label'], 'uses')} {code(x['name'])}" for x in st.flow if x["from"] == s.get("step") and x["does"] == "data"]
        if touched:
            return f"{code(s['name'])} {join(touched[:3])}" + (f", and goes on to {names(onward)}" if onward else "")
        if s.get("step") and s["does"] != "data":
            return f"{code(s['name'])} goes on to {names(onward)}" if onward else f"{code(s['name'])} calls nothing further that matters here"
    if st.level == "deep" and s.get("by"):
        sure = s.get("reached", s["certainty"])
        return f"{code(s['by'])} leads here, on line {s['at_line']} of {code(s['at'].rsplit('/', 1)[-1])}; the link is {sure}" + (f" ({s['how']})" if s["how"] and s["how"] != "start" else "")
    if st.level == "intermediate" and k is None and s["does"] != "data" and s.get("by"):
        return f"{code(s['by'])} {'sends the request on line' if s['does'] == 'request' else 'calls it on line'} {s['at_line']}"
    if k is not None and s["does"] != "data":
        base = says({"name": s["name"], "said": facts.tidy(k["ref"]["summary"]) if k["ref"]["summary_source"] == "documentation" else ""}, st.easy)[0]
        return base or ("this is where the steps above are done" if st.easy else f"{code(s['name'])} runs")
    if s["does"] == "data":
        act = {"reads": "is read", "writes": "is written", "reads and writes": "is read and written"}.get(s["label"], "is used")
        return f"the stored information about {spoken(s['name'])} {act}" if st.easy else f"{code(s['name'])} {act} in the stored data"
    return text or (f"the program goes on with “{titled(s['name']).lower()}”" if st.easy else f"{code(s['name'])} runs")


# ---- questions and where to go next ---------------------------------------------------------
def questions(st: Story, k: dict) -> None:
    r = k["ref"]
    name, sid = code(r["name"]), r["id"]
    errors = [x for x in _errors(k) if x["escapes"] and x["type"]]
    users, mine = [u for u in k["users"] if u["symbol"]], [w for w in k["work"] if not w["test"] and w["name"] not in {x["type"] for x in errors}]
    flow = k["way"]["flow"]
    if st.easy:
        name = f"“{words(apart(r['name']))}” ({name})"
        for x in errors[:1]:
            st.ask(f"What does the visitor see if {error_words(x['type'], k['errors'].get(x['type'], {}))}?" if k["answers"] else f"What happens if {error_words(x['type'], k['errors'].get(x['type'], {}))}?", "flow", sid)
        if users:
            st.ask(f"Who needs {name}, and what for?", "callers", sid)
        for w in mine[:2]:
            st.ask(f"What {'is' if w['creates'] or w['kind'] == 'queries' else 'happens in'} “{words(apart(w['name']))}” ({code(w['name'])})?", "story", w["symbol"]["id"])
        st.ask(f"What would break if {name} were removed?", "change", sid)
        st.ask(f"What does {name} do, step by step?", "flow", sid)
        st.ask(f"Can you explain {name} with an example?", "ask", sid)
    elif st.level == "learner":
        for p in k["params"][:1]:
            st.ask(f"Where does the value of {code(p)} come from?", "values", sid, r["path"])
        for w in mine[:2]:
            st.ask(f"What does {code(w['name'])} do for {name}?" if not w["creates"] and w["kind"] != "queries" else f"What is a {code(w['name'])}?", "story", w["symbol"]["id"])
        for x in errors[:1]:
            st.ask(f"Which code deals with {code(x['type'])}?", "flow", sid)
        st.ask(f"Which code calls {name}?" if not k["is_type"] else f"Where are objects of {name} made and used?", "callers", sid)
        st.ask(f"Which calls have to change if {name} gets one more input?" if not k["is_type"] else f"What has to change if {name} gets one more attribute?", "change", sid)
        st.ask(f"Which programming ideas does {name} use?", "ask", sid)
    elif st.level == "intermediate":
        for x in errors[:2]:
            st.ask(f"What happens after {name} raises {code(x['type'])}?", "flow", sid)
        for n in list(_records(k))[:1]:
            st.ask(f"Which other code reads or writes {code(n)}?", "callers", next((w["symbol"]["id"] for w in k["work"] if w["name"] == n), sid))
        st.ask(f"What do the callers of {name} do with its result?" if not k["is_type"] else f"Which code depends on {name}?", "callers", sid)
        for p in k["params"][:1]:
            st.ask(f"Which values can {code(p)} have when {name} runs?", "values", sid, r["path"])
        st.ask(f"Which tests cover {name}?", "change", sid)
        st.ask(f"How does “{flow['name']}” get to {name}?" if flow and flow["symbol"].get("id") != sid else f"In which order does {name} do its work?", "flow", sid)
    elif st.level == "advanced":
        outside = _effects(k)
        if outside:
            st.ask(f"What is left behind when {name} stops half way?", "ask", sid)
        if flow and flow["kind"] == "endpoint":
            st.ask(f"Which values from the request reach {name}?", "values", sid, r["path"])
            st.ask(f"Which checks run before {name} is reached?", "flow", sid)
        st.ask(f"What does a change of {name} reach?", "change", sid)
        st.ask(f"What happens when two runs of {name} overlap?" if outside else f"What does {name} cost with a lot of data?", "ask", sid)
        st.ask(f"Which callers do not handle the errors of {name}?" if errors else f"Who relies on {name}?", "callers", sid)
    else:
        st.ask(f"Which links to {name} are only inferred?", "callers", sid)
        if not [t for t in k["tests"] if t["how"] == "direct"]:
            st.ask(f"Which test would fail if {name} were wrong?", "change", sid)
        for u in [u for u in users if u["name"] != r["name"]][-1:]:
            st.ask(f"What does {code(u['name'])} take for granted about {name}?", "ask", u["symbol"]["id"])
        for p in k["params"][-1:]:
            st.ask(f"Which path can bring an unexpected {code(p)} into {name}?", "values", sid, r["path"])
        for x in errors[:1]:
            st.ask(f"Which ways lead to {code(x['type'])}, and which of them are tested?", "flow", sid)
        st.ask(f"Which hidden assumptions break when {name} changes?", "change", sid)
        st.ask(f"What does {name} change several calls away?", "ask", sid)


def enough(st: Story, k: dict) -> None:
    """At least four questions, also for something small that leads nowhere."""
    r = k["ref"]
    name = f"“{words(apart(r['name']))}” ({code(r['name'])})" if st.easy else code(r["name"])
    for text, kind in ((f"Which code uses {name}?", "callers"), (f"What does a typical use of {name} look like?", "ask"), (f"What has to be checked after a change of {name}?", "change"), (f"What else is in {code(r['path'].rsplit('/', 1)[-1])}?", "story")):
        if len(st.questions) < 4:
            st.ask(text, kind, r["id"] if kind != "story" else None, "" if kind != "story" else r["path"])


def follow(st: Story, k: dict) -> None:
    users = [u for u in k["users"] if u["symbol"]]
    mine = [w for w in k["work"] if not w["test"]]
    failing = {r["type"] for r in k["behaviour"]["raises"]}
    helpers = [w for w in mine if w["name"] not in failing]
    data = [w for w in mine if w["kind"] == "queries"]
    if st.level in ("beginner", "intermediate", "deep") and users:
        u = users[0]
        st.go(u["name"], "It shows what this is needed for" if st.easy else "It is the main user, so it shows how the result is used" if st.level == "intermediate" else "It relies on this most directly", u["symbol"]["path"], u["symbol"])
    if st.level in ("beginner", "learner"):
        for w in sorted(helpers, key=lambda w: (not w["said"], w["line"]))[:2]:
            st.go(w["name"], f"This step uses it: {low(w['said'])}" if w["said"] else "This step uses it", w["symbol"]["path"], w["symbol"])
    if st.level == "learner" and users:
        st.go(users[0]["name"], "It calls this one, so you can see where the inputs come from", users[0]["symbol"]["path"], users[0]["symbol"])
    if st.level in ("intermediate", "advanced"):
        for w in data[:1]:
            st.go(w["name"], "The stored data that this works with", w["symbol"]["path"], w["symbol"])
        for x in k["guards"][:1]:
            if x["symbol"].get("id"):
                st.go(x["name"], "It decides who gets this far", x["symbol"]["path"], _small(x["symbol"]))
    if st.level in ("advanced", "deep"):
        for e in _effects(k, False)[:1]:
            x = e["through"][-1]
            st.go(x["name"], "The effect that is furthest from sight happens there", x["path"], _small(x))
        for t in k["tests"][:1]:
            st.go(t["name"] or t["path"], "The closest test", t["path"], t["symbol"])
    for w in helpers:
        if len(st.next) >= 2:
            break
        st.go(w["name"], "It does a part of the work", w["symbol"]["path"], w["symbol"])
    for n in [n for n in k["beside"] if n["how"] or n["said"]]:
        if len(st.next) >= 2:
            break
        st.go(n["symbol"]["name"], "It stands in the same file", n["symbol"]["path"], n["symbol"])


def tell(st: Story, k: dict, told: dict) -> None:
    short(st, k)
    what(st, k, told)
    why(st, k)
    how(st, k, told)
    where(st, k)
    whatif(st, k, told)
    steps(st, k)
    questions(st, k)
    enough(st, k)
    follow(st, k)
    if not k["read"]:
        st.missing(k["why_not"] or f"The inside of {code(k['ref']['name'])} could not be read, so only its connections are told")
    if st.level == "learner":
        st.terms = [{"term": c["name"], "text": c["text"]} for c in told["concepts"][:5]]


__all__ = ["step_line", "tell"]
