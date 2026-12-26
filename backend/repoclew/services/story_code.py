"""The story of a function or a type. For each level, the builders pick the facts that answer that reader's questions."""

from __future__ import annotations

import re

from ..intel import naming
from ..intel.explain import join, sentence, words
from ..intel.texts import say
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

ACCESS = {"reads": "reads", "writes": "writes", "reads and writes": say("story_code.reads-and-writes"), "": "uses"}
KIND_WORDS = {"database": "stored data", "network": "the network", "file": "files", "process": "other programs", "state": "shared state", "output": "output", "time": "the clock", "random": "chance"}
LAYER = {"API": say("story_code.answers-requests-from-outside"), "Interface": say("story_code.is-what-people-see-and-use"), "Logic": say("story_code.contains-the-rules-of-the-program"), "Data": say("story_code.looks-after-the-stored-data"), "Infrastructure": say("story_code.helps-to-build-and-run-the"), "Tests": say("story_code.checks-that-the-program-works")}
_GLOSS = re.compile(r"^([A-Z][\w ]{2,28}?) \([^)]*\): ")


def summary_of(k: dict) -> tuple[str, str, str]:
    """(what it does in one sentence, certainty, source)."""
    r = k["ref"]
    if r["summary"] and r["summary_source"] == "documentation":
        said = facts.tidy(r["summary"], 220)
        return (sentence(unnamed(said, r["name"])) if naming.clause(unnamed(said, r["name"])) else said), "verified", "documentation"
    if k["model"]:
        return say("story_code.one-kind-of-record-that-the", words(r['name'])), "verified", "code"
    read = naming.read(apart(r["name"])) if not k["is_type"] else ""
    if read:
        return say("story_code.going-by-its-name-it", low(read)), "inferred", "code"
    return "", "", ""


def _third(text: str) -> str:
    """A line of the explanation as a statement about the function: "Return `x`. It is y." -> "It returns `x`, y"."""
    text = re.sub(r"^Return (`[^`]*`)\. It is (?!needed)", r"It returns \1, ", text)
    for verb, said in (("Return ", "It returns "), ("Raise ", "It raises "), ("Iterate over ", say("story_code.it-iterates-over")), ("Loop ", "It loops "), ("Dispatch on ", say("story_code.it-chooses-by")), ("Handle ", "It handles ")):
        if text.startswith(verb):
            return said + text[len(verb):]
    return text


def _users_for(users: list[dict]) -> str:
    """Who relies on it, and what they want to get done, where their author says so."""
    u = users[0]
    told = naming.clause(unnamed(u["said"], u["name"])) if u["said"] else ""
    if told:
        return say("story_code.which-relies-on-it", code(u['name']), told) + (say("story_code.so-do", many(len(users) - 1, 'other user')) if len(users) > 2 else say("story_code.so-does", code(users[1]['name'])) if len(users) == 2 else "")
    return say("story_code.rel-on-it", names([x['name'] for x in users]), say("story_code.ies") if len(users) == 1 else say("story_code.y"))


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
    return say("story_code.only-if", join([asked(x) for x in said[-2:]])) if said else ""


def asked(cond: str) -> str:
    """A condition as it is written; a case of a switch as what it compares."""
    m = re.match(r"(?:switch|match|case|select|when)\s*\(?(.*?)\)?: (.+)$", cond)
    if not m:
        return code(cond, 90)
    case = re.split(r"\s*=>", m[2])[0].strip()
    return say("story_code.no-other-case-fits", code(m[1], 50)) if case in ("default", "_", "else") else say("story_code.matches", code(m[1], 50), code(case, 60))


def _handled(r: dict) -> str:
    h = r["handled_by"]
    return "" if not h else say("story_code.catches-it", code(h['name'])) + (say("story_code.on-line", h['line']) if h["line"] else "") if h["path"] else low(h["text"])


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
        st.short = say("story_code.this-piece-of-the-program", clause) if clause and not k["is_type"] else sentence(said) if said else (say("story_code.this-describes-one-kind-of-thing", words(r['name'])) if k["is_type"] else say("story_code.this-is-a-named-set-of", code(r['name'])))
        return
    if not said:
        said = say("story_code.is-a-without-a-description", code(r['name']), kind)
    if st.level == "learner":
        st.short = say("story_code.it-is-a", sentence(said), r['kind'] if k['is_type'] else 'method of ' + code(k['parent']['name']) if k['parent'] else say("story_code.function")) + (say("story_code.that-other-code-calls") if k["users"] and not k["is_type"] else say("story_code.from-which-objects-are-made") if k["is_type"] and r["kind"] == "class" else ".")
    elif st.level == "intermediate":
        st.short = f"{sentence(said)} {_contract(k)}".strip()
    elif st.level == "advanced":
        st.short = f"{sentence(said)} {_profile(k)}".strip()
    else:
        n, t = k["reach"], k["tests"]
        relies = say("story_code.rel-on-it-directly", many(n['direct'], 'function'), say("story_code.ies") if n['direct'] == 1 else say("story_code.y")) + (say("story_code.in-all", f"{n['all']:,}", say("story_code.or-more") if n['more'] else '') if n["all"] > n["direct"] else "") if n["direct"] else say("story_code.no-other-function-that-relies-on")
        direct = sum(x["how"] == "direct" for x in t)
        st.short = say("story_code.call-it-directly", sentence(said), relies, many(direct, 'test'), say("story_code.s") if direct == 1 else '') if direct else say("story_code.no-test-calls-it-directly", sentence(said), relies)


def _contract(k: dict) -> str:
    if k["is_type"]:
        b = k["behaviour"]
        return f"{many(len(b.get('members', [])), 'member')}" + (say("story_code.built-on", names([x['name'] for x in b['builds_on']])) if b.get("builds_on") else ".")
    gets = say("story_code.takes", join([code(p) for p in k['params'][:5]]), say("story_code.and-more") if len(k['params']) > 5 else '') if k["params"] else say("story_code.takes-no-arguments")
    last = [x for x in k["returns"] if x["text"]]
    return gets + (say("story_code.returns", code(last[-1]['text'], 50)) if last else say("story_code.hands-out-values-one-at-a") if k["yields"] else ", returns nothing.")


def _profile(k: dict) -> str:
    kinds = list(dict.fromkeys(KIND_WORDS[e["kind"]] for e in _effects(k)))
    errors = [r["type"] for r in _errors(k) if r["escapes"]]
    return (say("story_code.touches", join(kinds[:4])) if kinds else say("story_code.no-effect-outside-itself-was-recognised")) + (say("story_code.can-end-with", names(errors)) if errors else ".")


# ---- what ----------------------------------------------------------------------------
def what(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    if k["is_type"]:
        return _what_type(st, k)
    returns, params = [x for x in k["returns"] if x["text"]], k["params"]
    if st.easy:
        given = list(dict.fromkeys(x for p in params if (x := spoken(p, k["types"].get(p, "")))))
        if given:
            st.add("what", say("story_code.to-do-its-work-it-is", join(given[:4]), say("story_code.and-more") if len(given) > 4 else ''), path, line)
        if returns:
            value = returns[-1]["text"] if len({x["text"] for x in returns}) == 1 else ""
            if re.fullmatch(r"[$@]?[A-Za-z_]\w*", value) and value.lower() not in ("none", "null", "nil", "true", "false", "undefined", "self", "this", "res", "ret", "rv", "out", "err", "result", "value") and not value.lower().endswith("ed") and len(value) > 2:
                st.add("what", say("story_code.when-it-is-done-it-hands", spoken(value)), path, returns[-1]["line"])
            elif {x["text"].lower() for x in returns} <= {"true", "false"}:
                st.add("what", say("story_code.it-answers-a-question-with-yes"), path, returns[-1]["line"])
            else:
                st.add("what", say("story_code.when-it-is-done-it-hands-2"), path, returns[-1]["line"])
        elif k["read"] and not k["yields"]:
            st.add("what", say("story_code.it-hands-nothing-back-what-counts"), path, line)
        return None
    if st.level == "learner":
        for x in [x for x in re.split(r"(?<=[.])\s+(?=(?:In|Out|Ideas to look for): )", told["simple"]) if x.startswith(("In: ", "Out: "))]:
            st.add("what", x.replace("In: nothing.", "Nothing goes in.").replace("In: ", "What goes in: ").replace("Out: ", "What comes out: "), path, line)
        if k["parent"]:
            st.add("what", say("story_code.it-is-a-method-it-works", code(k['parent']['name'])) + (say("story_code.which-is-described-as", k['parent']['doc'][0].rstrip('.')) if k["parent"]["doc"] else ""), path, line)
        return None
    if st.level == "intermediate":
        for x in returns[:3] if len(returns) > 1 else []:
            st.add("what", say("story_code.returns-2", code(x['text'], 70), ' when ' + join([asked(w) for w in x['when'][-2:]]) if x['when'] else ''), path, x["line"])
        typed = [f"{code(p)}: {code(k['types'][p])}" for p in params if p in k["types"]]
        if typed:
            st.add("what", say("story_code.declared-types", join(typed[:5])), path, line)
        for x in [x for x in k["behaviour"]["requires"] if x.get("kind") == "check"][:2]:
            st.add("what", say("story_code.expects-that", code(x['text'].split(', otherwise')[0], 90), (', otherwise' + x['text'].split(', otherwise')[1]) if ', otherwise' in x['text'] else ''), path, x["line"])
        for r in [r for r in told["lines"] if r["text"].startswith("Return ") and " It " in r["text"]][:1]:
            st.add("what", _third(r["text"]), path, r["start"])
        if not st.points["what"]:
            st.add("what", say("story_code.the-signature-is", code(k['signature'], 120)), path, line)
        return None
    if st.level == "advanced":
        for name, x in list(_records(k, True).items())[:3]:
            st.add("what", say("story_code.the-stored", _does(x).capitalize(), code(name)), x["path"], x["line"], x["certainty"])
        for e in [e for e in _effects(k, True) if e["kind"] != "database"][:3]:
            st.add("what", e["text"].split(": ")[0] + (say("story_code.with", code(e['text'].split(': ', 1)[1], 70)) if ": " in e["text"] else ""), e["path"], e["line"], e["certainty"])
        if k["async"]:
            st.add("what", say("story_code.it-is-asynchronous-a-call-only"), path, line)
        if k["yields"]:
            st.add("what", say("story_code.it-is-a-generator-nothing-in"), path, line)
        if not st.points["what"] and k["read"]:
            far = _effects(k, False)
            st.add("what", say("story_code.it-has-no-effect-of-its", say("story_code.what-it-changes-happens-in-functions") if far else say("story_code.callers-see-only-its-result")), path, line, "inferred")
        return None
    return _what_deep(st, k, told)


def _what_deep(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    b = k["behaviour"]
    kinds = b.get("implementations", [])
    if kinds:
        st.add("what", say("story_code.which-code-runs-is-decided-while", names([_owner(x) for x in kinds]), say("story_code.replaces") if len(kinds) == 1 else say("story_code.replace")), kinds[0]["path"], kinds[0]["start"], kinds[0]["certainty"])
    for x in b.get("builds_on", [])[:1]:
        st.add("what", say("story_code.it-replaces-so-callers-that-know", code(_owner(x))), x["path"], x["start"], x["certainty"])
    for x in re.split(r"(?<=\.)\s+(?=[A-Z])", told["simple"]):
        if x.startswith(("It takes for granted", "Callers can get", "Callers have to tell", "When it stops with")):
            st.add("what", x, path, line)
    if x := k["race"]:
        st.add("what", say("story_code.a-possible-race-line-reads-line", x['read'], code(x['model']), x['check'], code(x['name']), x['write']), path, x["check"], "inferred")
    stored = next((e for e in _effects(k, True) if e["kind"] == "database" and e["text"].startswith("Changes")), None)
    if (x := k["after"]) and stored:
        st.add("what", say("story_code.it-changes-stored-data-before-the", code(x['user']), code(x['name']), x['line'], code(x['type'])), stored["path"], stored["line"], "inferred")
    outside = [c for c in b["changes"] if c["what"] in ("argument", "outside", "field")]
    if outside:
        st.add("what", say("story_code.it-leaves-changed-for-whoever-else", names([c['name'] for c in outside]), say("story_code.it") if len(outside) == 1 else say("story_code.them")), path, outside[0]["line"], outside[0]["certainty"])
    if not st.points["what"]:
        n = len([w for w in k["work"] if not w["test"]])
        st.add("what", say("story_code.it-rests-on-of-this-repository", many(n, 'other piece')) if n else say("story_code.it-uses-nothing-else-from-this"), path, line, "inferred")


def _owner(x: dict) -> str:
    return say("story_code.in", x['name'], x['path'].rsplit('/', 1)[-1])


def _what_type(st: Story, k: dict) -> None:
    path, line = _place(k)
    b, name = k["behaviour"], k["ref"]["name"]
    fields = [f for f in b.get("fields", []) if not f["name"].startswith("_")] or b.get("fields", [])
    methods = [m for m in b.get("members", []) if m["kind"] in ("function", "method") and not m["name"].startswith("_")]
    if st.easy:
        if fields:
            st.add("what", say("story_code.for-each-one-the-program-remembers", join([spoken(f['name']) for f in fields[:4]]), say("story_code.and-more") if len(fields) > 4 else ''), path, fields[0]["line"])
        if methods:
            told = [low(x) for m in methods[:8] if (x := naming.clause(m["summary"]) if m["summary"] else "")]
            st.add("what", say("story_code.it-can-do", many(len(methods), 'thing')) + (say("story_code.one-of-them-it", told[0]) if told else ""), path, methods[0]["line"])
        if k["model"]:
            st.add("what", say("story_code.it-is-stored-so-it-is"), path, line)
    elif st.level == "learner":
        if fields:
            st.add("what", say("story_code.its-attributes-are-the-data-that", names([f['name'] for f in fields], 6)), path, fields[0]["line"])
        if methods:
            st.add("what", say("story_code.its-methods-are-what-can-be", names([m['name'] for m in methods], 5)), path, methods[0]["line"])
        for x in b.get("builds_on", [])[:1]:
            st.add("what", say("story_code.it-inherits-from-what-is-not", code(x['name'])), x["path"], x["start"], x["certainty"])
    elif st.level == "intermediate":
        for m in [m for m in methods if m["summary"]][:4]:
            st.add("what", f"{code(m['name'])}: {low(facts.tidy(m['summary'], 140))}", path, m["line"], source="documentation")
        typed = [f"{code(f['name'])} ({code(f['type'], 30)})" for f in fields if f["type"]]
        if typed:
            st.add("what", say("story_code.fields-with-declared-types", join(typed[:6]), say("story_code.and-more") if len(typed) > 6 else ''), path, fields[0]["line"])
    elif st.level == "advanced":
        later = [c for c in b["changes"] if c["what"] == "field"]
        if later:
            st.add("what", say("story_code.its-objects-change-written-by-its", names([c['name'] for c in later], 4), say("story_code.is") if len({c['name'] for c in later}) == 1 else say("story_code.are")), path, later[0]["line"], later[0]["certainty"])
        elif fields and methods:
            st.add("what", say("story_code.no-method-was-seen-to-change"), path, line, "inferred")
        for x in b.get("composition", [])[:2]:
            st.add("what", x["text"], x["path"], x["line"], x["certainty"])
        for name_, x in list(_records(k).items())[:2]:
            if name_ != name:
                st.add("what", say("story_code.its-methods-the-stored", _does(x).replace('reads', 'read').replace('writes', 'write').replace('uses', 'use'), code(name_)), x["path"], x["line"], x["certainty"])
    else:
        kinds = b.get("implementations", [])
        if kinds:
            st.add("what", say("story_code.build-on-it-and-can-replace", names([x['name'] for x in kinds]), say("story_code.s") if len(kinds) == 1 else ''), kinds[0]["path"], kinds[0]["start"], kinds[0]["certainty"])
        if b.get("overrides"):
            o = b["overrides"][0]
            st.add("what", say("story_code.it-replaces-of-the-type-that", names([x['name'] for x in b['overrides']])), path, o["line"], o["certainty"])
        makers = [c for c in b.get("created_by", []) if not c["test"]]
        if makers:
            st.add("what", say("story_code.create-it-so-a-new-required", many(len(makers), 'place'), say("story_code.s") if len(makers) == 1 else ''), makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
    if not st.points["what"]:
        n = len(b.get("members", []))
        st.add("what", {"beginner": say("story_code.it-has-no-content-of-its"), "learner": say("story_code.it-adds-no-attributes-or-methods"), "intermediate": say("story_code.it-is-a-with", k['ref']['kind'], many(n, 'member')), "advanced": say("story_code.it-has-no-behaviour-of-its"), "deep": say("story_code.its-name-and-its-place-in")}[st.level] if n < 1 else say("story_code.it-is-a-with-2", k['ref']['kind'], many(n, 'member'), names([m['name'] for m in b['members']], 5)), path, line)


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
            st.add("why", say("story_code.it-is-one-step-of-something", told) if told else say("story_code.it-is-needed-for-this", low(goal)), at["path"], at["line"], at["certainty"], "documentation")
        for x in [x for x in reasons if len(x) < 150 and "`" not in x][:1]:
            st.add("why", say("story_code.the-author-says", x.rstrip('.')), path, line, source="documentation")
    elif st.level == "learner":
        for u in [u for u in k["users"] if u["said"] and u["kind"] not in ("references",)][:2]:
            told = naming.clause(unnamed(u["said"], u["name"]))
            st.add("why", say("story_code.needs-it-that-one", code(u['name']), told) if told else say("story_code.needs-it-described-as", code(u['name']), u['said'].rstrip('.')), u["path"], u["line"], u["certainty"], "documentation")
        for x in more[:1]:
            st.add("why", say("story_code.its-description-adds", x.rstrip('.')), path, line, source="documentation")
    elif st.level == "intermediate":
        for c in notes[:3]:
            st.add("why", say("story_code.a-comment-gives-a-reason", c['text'].rstrip('.')), path, c["line"], source="documentation")
        for t in stated[:2]:
            st.add("why", say("story_code.a-test-states-what-is-expected", words(t['name']).removeprefix('test ')), t["path"], t["line"], t["certainty"], "tests")
        for x in reasons[:2]:
            st.add("why", say("story_code.the-documentation-says", x.rstrip('.')), path, line, source="documentation")
        if not st.points["why"]:
            for x in more[1:3] or more[:1]:
                st.add("why", say("story_code.the-documentation-says", x.rstrip('.')), path, line, source="documentation")
    elif st.level == "advanced":
        folders = sorted({u["path"].rpartition("/")[0] for u in k["users"]})
        if len(k["users"]) > 1:
            st.add("why", say("story_code.users-share-it-so-what-it", len(k['users']), say("story_code.in-folders", len(folders)) if len(folders) > 1 else ''), k["users"][0]["path"], k["users"][0]["line"], "inferred")
        elif len(k["users"]) == 1:
            u = k["users"][0]
            st.add("why", say("story_code.it-has-a-single-user-it", code(u['name'])), u["path"], u["line"], "inferred")
        if k["file"]["summary"]:
            st.add("why", say("story_code.its-file-is-there-for-this", k['file']['summary'].rstrip('.')), path, 1, source="documentation")
    else:
        for c in [c for c in k["comments"] if facts.OPEN_WORK.search(c["text"])][:2]:
            st.add("why", say("story_code.the-author-left-open-work-here", c['text'].rstrip('.')), path, c["line"], source="documentation")
        row = (k["past"] or {}).get("file")
        if row:
            st.add("why", say("story_code.in-the-recorded-history-its-file", many(row['commits'], 'time'), row['last']) + (say("story_code.mostly-by-one-person") if row["single"] else ""), path, 1)
        if not explained and k["users"]:
            st.add("why", say("story_code.its-reason-has-to-be-read", names([u['name'] for u in k['users']])), k["users"][0]["path"], k["users"][0]["line"], "inferred")
        flows = k["way"]["count"]
        if flows > 1:
            st.add("why", say("story_code.main-flows-go-through-it-for", flows, k['way']['names'][-1]), path, line, "inferred")
    if not st.points["why"]:
        _role(st, k)
    if not st.points["why"]:
        st.missing(say("story_code.no-use-of-was-found-so", code(k['ref']['name'])))
    if not explained and not (k["ref"]["summary_source"] == "documentation" and facts.REASON.search(k["ref"]["summary"])):
        st.missing(say("story_code.the-source-does-not-say-why", code(k['ref']['name'])) if k["ref"]["summary_source"] == "documentation" else say("story_code.the-source-does-not-say-why-2", code(k['ref']['name'])))


def _role(st: Story, k: dict) -> None:
    """When nothing gives a reason: what the graph shows about its part."""
    path, line = _place(k)
    users = [u for u in k["users"] if u["kind"] != "references"] or k["users"]
    if k["endpoints"]:
        e = k["endpoints"][0]
        st.add("why", say("story_code.it-is-there-to-answer-people") if st.easy else say("story_code.it-is-there-to-answer", e['method'], code(e['path'])), e["file"], e["line"], e["certainty"])
    elif users:
        u = users[0]
        st.add("why", say("story_code.of-the-program-cannot-do-work", say("story_code.another-part") if len(users) == 1 else say("story_code.other-parts", len(users)), say("story_code.its") if len(users) == 1 else say("story_code.their")) if st.easy else _users_for(users), u["path"], u["line"], "inferred")
    elif k["way"]["flow"].get("kind") in ("command", "event", "start"):
        st.add("why", say("story_code.it-runs-when-so-it-is", trigger(k['way']['flow'], st.level)[1]), path, line, k["way"]["flow"]["certainty"])
    elif k["library"] and k["exported"] and not k["test"]:
        st.add("why", say("story_code.no-use-of-it-was-found"), path, line, "inferred")
    elif k["test"]:
        st.add("why", say("story_code.it-belongs-to-the-tests-it"), path, line)


# ---- how -----------------------------------------------------------------------------
def how(st: Story, k: dict, told: dict) -> None:
    path, _ = _place(k)
    if k["is_type"]:
        return _how_type(st, k)
    mine = [w for w in k["work"] if not w["test"]]
    if st.easy:
        return _how_easy(st, k, told, mine)
    if st.level == "learner":
        for r in _rows(told, ("Loop", "Condition", "Exception", say("story_code.error-handling"), say("story_code.choice-of-cases"), "Resource", "Update"))[:5]:
            st.add("how", r["text"].split(" (")[0] if len(r["text"]) > 320 else r["text"], path, r["start"])
        if not st.points["how"]:
            for r in _rows(told, (say("story_code.function-call"), "Variable", "Attribute", "Return"))[:4]:
                st.add("how", r["text"], path, r["start"])
    elif st.level == "intermediate":
        for w in [w for w in mine if w["kind"] != "queries" and not (w["creates"] and any(r["type"] == w["name"] for r in k["behaviour"]["raises"]))][:5]:
            text, sure, source = says(w)
            text = say("story_code.creates", code(w['name'])) if w["creates"] else text or say("story_code.calls", code(w['name']))
            st.add("how", f"{text}{_conditions(w['when'])}{say("story_code.once-for-each-round-of-a") if w['repeats'] else ''}{say("story_code.later-and-not-at-once") if w['later'] else ''}", path, w["line"], "inferred" if "inferred" in (sure, w["certainty"]) else sure, source)
        for name, x in list(_records(k, True).items())[:2]:
            st.add("how", say("story_code.in-the-stored-data", _does(x).capitalize(), code(name)), x["path"], x["line"], x["certainty"])
        for r in told["lines"]:
            if r["depth"] >= 1 and len(r["text"]) < 330 and len(st.points["how"]) < 5 and r["text"].startswith(("Branch on", "Iterate over", "Loop ", "Dispatch on", "Raise", "Handle")):
                text = re.sub(r"^Branch on `[^`]*`: ", "It decides by this question: ", re.sub(r", unwinding to the nearest matching handler", "", r["text"]))
                st.add("how", _third(text), path, r["start"])
        if not st.points["how"]:
            for x in [x for x in re.split(r"In \d+ steps?: ", told["simple"], maxsplit=1)[1:] if x]:
                st.add("how", say("story_code.step-by-step", x), path, k["ref"]["start"])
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
            st.add("how", say("story_code.through", chain, low(e['text'].split(': ')[0])), e["path"], e["line"], e["certainty"])
        for x in k["behaviour"].get("settings", [])[:2]:
            st.add("how", say("story_code.the-setting-changes-what-happens", code(x['name'])) + (say("story_code.read-in", code(x['through'][-1]['name'])) if x["through"] else ""), x["path"], x["line"], x["certainty"], "configuration")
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
            found.append((r["line"], say("story_code.it-stops-when", error_words(r['type'], k['errors'].get(r['type'], {}))), r["certainty"], "documentation" if k["errors"].get(r["type"], {}).get("said") else "code"))
            break
    records = _records(k, True)
    if records:
        x = next(iter(records.values()))
        said = {"reads": "looks up", "writes": "stores", "reads and writes": say("story_code.looks-up-and-changes"), "uses": "works with"}[_does(x)]
        found.append((x["line"], say("story_code.it-2", said, join([spoken(n).replace('the ', 'the stored ') for n in list(records)[:2]])), x["certainty"], "code"))
    for x in k["behaviour"].get("settings", []):
        if not x["through"]:
            found.append((k["ref"]["start"], say("story_code.it-looks-up-the-setting-which", code(x['name'])), x["certainty"], "configuration"))
            break
    else:
        for r in told["lines"]:
            if m := re.search(r"environ(?:\.get)?|getenv|process\.env|Getenv|env::var", r["text"]):
                name = re.search(r"[\"'.(]([A-Z][A-Z0-9_]{3,})\b", r["text"][m.start():])
                found.append((r["start"], say("story_code.it-looks-up-which-is-given", 'the setting ' + code(name[1]) if name else say("story_code.a-setting")), "verified", "code"))
                break
    for e in _effects(k, True):
        said = {"network": say("story_code.it-asks-another-computer-over-the"), "file": say("story_code.it-works-with-a-file"), "process": say("story_code.it-starts-another-program-or-hands"), "output": say("story_code.it-writes-out-a-message")}.get(e["kind"])
        if said and all(x[1] != said for x in found):
            found.append((e["line"], said, e["certainty"], "code"))
    if len(found) < 2:
        for r in told["lines"]:
            if r["depth"] == 1 and (m := re.match(r"Go through (.+?) one at a time", r["text"])):
                found.append((r["start"], say("story_code.it-goes-through-one-by-one", spoken(m[1]) if re.fullmatch(r'`[A-Za-z_]+`', m[1]) else say("story_code.a-list")), "verified", "code"))
            elif r["depth"] == 1 and (m := re.match(r"Check whether `(\w+)` is (missing|empty|false, empty or missing|true or not empty|not empty)\b", r["text"])) and (thing := spoken(m[1], k["types"].get(m[1], ""))):
                found.append((r["start"], say("story_code.it-checks-whether", thing, say("story_code.is-there") if m[2] in ('true or not empty', 'not empty') else say("story_code.is-missing")), "verified", "code"))
    chosen = sorted({x[1]: x for x in found[:6]}.values())[:3]
    for i, (line, text, sure, source) in enumerate(chosen):
        lead = "" if len(chosen) == 1 else "First, " if i == 0 else "Then " if i < len(chosen) - 1 or len(chosen) == 2 else say("story_code.at-the-end")
        st.add("how", lead + text, path, line, sure, source)
    if not st.points["how"] and k["read"]:
        given = [x for p in k["params"] if (x := spoken(p, k["types"].get(p, "")))]
        st.add("how", say("story_code.it-works-out-its-answer-from", join(given[:3]), many(len([r for r in told['lines'] if r['depth'] == 1]) or 1, 'small step')) if given else say("story_code.it-does-its-work-in-a") if not mine else say("story_code.it-leaves-most-of-the-work", many(len(mine), 'other part')), path, k["ref"]["start"], "inferred")


def _how_type(st: Story, k: dict) -> None:
    path, line = _place(k)
    b = k["behaviour"]
    cycle = b.get("lifecycle", [])
    makers = [c for c in b.get("created_by", []) if not c["test"]]
    if st.easy:
        if makers:
            st.add("how", say("story_code.the-program-makes-a-new-one", many(len({(c['path'], c['line']) for c in makers}), 'place')), makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
        elif k["model"]:
            st.add("how", say("story_code.the-database-keeps-one-row-for"), path, line, source="knowledge")
    elif st.level == "learner":
        for x in cycle[:2]:
            st.add("how", say("story_code.runs-at-the-of-an-objects", code(x['name']), x['stage']) + (f": {low(facts.tidy(x['text'], 120))}" if x["text"] else ""), path, x["line"])
        if makers:
            st.add("how", say("story_code.makes-an-object-of-it", code(makers[0]['symbol'].get('name') or makers[0]['path'])), makers[0]["path"], makers[0]["line"], makers[0]["certainty"])
        for n in k["beside"][:1]:
            if n["how"]:
                st.add("how", say("story_code.in-its-file-it-works-together", code(n['symbol']['name']), n['how'][0].replace('used by it', 'it uses').replace('uses it', 'uses it')), n["symbol"]["path"], n["symbol"]["start"])
    elif st.level == "intermediate":
        for x in b.get("composition", [])[:3]:
            st.add("how", x["text"], x["path"], x["line"], x["certainty"])
        methods = [m for m in b.get("members", []) if m["kind"] == "constructor"]
        if methods:
            st.add("how", say("story_code.it-is-constructed-with", code(facts.tidy(methods[0]['signature'], 110), 110)), path, methods[0]["line"])
        for r in _errors(k)[:2]:
            st.add("how", say("story_code.can-raise", code(r['raised_in'].get('name', '')), code(r['type'])) if r["raised_in"] else "", r["path"], r["line"], r["certainty"])
    elif st.level == "advanced":
        for e in [e for e in _effects(k, True) if e["kind"] != "state"][:4]:
            st.add("how", e["text"].split(": ")[0] + (say("story_code.with", code(e['text'].split(': ', 1)[1], 70)) if ": " in e["text"] else ""), e["path"], e["line"], e["certainty"])
        if any(x["stage"] == "end" for x in cycle):
            x = next(x for x in cycle if x["stage"] == "end")
            st.add("how", say("story_code.it-holds-something-that-has-to", code(x['name'])), path, x["line"], "inferred")
    else:
        for e in _effects(k, False)[:3]:
            st.add("how", say("story_code.through", ' → '.join(code(x['name']) for x in e['through'][:4]), low(e['text'].split(': ')[0])), e["path"], e["line"], e["certainty"])
        for x in b.get("settings", [])[:2]:
            st.add("how", say("story_code.the-setting-changes-what-it-does", code(x['name'])), x["path"], x["line"], x["certainty"], "configuration")
    if not st.points["how"]:
        members = [m for m in b.get("members", []) if m["kind"] not in ("variable", "key")]
        if users := [u for u in k["users"] if u["kind"] != "references"]:
            st.add("how", {"beginner": say("story_code.other-parts-of-the-program-use"), "learner": say("story_code.shows-it-in-use", code(users[0]['name'])), "intermediate": say("story_code.use-it-directly", names([u['name'] for u in users]), say("story_code.s") if len(users) == 1 else ''), "advanced": say("story_code.it-is-used-by-and-starts", many(len(users), 'place')), "deep": say("story_code.what-it-means-in-practice-is", many(len(users), 'user'))}[st.level], users[0]["path"], users[0]["line"], users[0]["certainty"])
        elif members:
            st.add("how", say("story_code.its-work-is-divided-over", names([m['name'] for m in members], 4)) if not st.easy else say("story_code.it-is-made-of", many(len(members), 'smaller piece')), path, members[0]["line"])


# ---- where ---------------------------------------------------------------------------
def where(st: Story, k: dict) -> None:
    path, line = _place(k)
    flow, m = k["way"]["flow"], k["module"]
    users = [u for u in k["users"] if u["kind"] != "references"] or k["users"]
    if st.easy:
        first = k["way"]["before"][0] if k["way"]["before"] else None
        if first:
            st.add("where", say("story_code.it-is-used-when-on-the", trigger({'kind': first['begins'], 'steps': [first], 'addresses': []}, 'beginner')[1]), first["path"], first["line"], "inferred")
        elif flow and flow["kind"] != "function":
            st.add("where", say("story_code.it-is-used-when", trigger(flow, 'beginner')[1]), flow["path"], flow["line"], flow["certainty"])
        if m and LAYER.get(m["layer"]):
            st.add("where", say("story_code.it-is-in-the-part-of", LAYER[m['layer']]), path, line, "inferred")
        return
    if st.level == "learner":
        near = [n for n in k["beside"] if n["how"]][:3]
        for n in near:
            rel = "uses it" if "uses it" in n["how"] else say("story_code.is-used-by-it")
            st.add("where", say("story_code.in-the-same-file", code(n['symbol']['name']), rel) + (f": {low(n['said'])}" if n["said"] and rel != "uses it" else ""), n["symbol"]["path"], n["symbol"]["start"])
        if k["file"]["summary"]:
            st.add("where", say("story_code.the-file-is-about-this", code(path.rsplit('/', 1)[-1]), low(k['file']['summary'])), path, 1, source="documentation")
        elif not near:
            st.add("where", say("story_code.it-is-in-beside", code(path), names([n['symbol']['name'] for n in k['beside']])) if k["beside"] else say("story_code.it-is-in-on-its-own", code(path)), path, line)
    elif st.level == "intermediate":
        for u in users[:4]:
            verb = {"requests": say("story_code.sends-the-request-that-reaches-it"), "renders": "shows it", "publishes": say("story_code.hands-it-work-for-later"), "handles": say("story_code.is-connected-to-it-by-an"), "queries": say("story_code.works-with-it-as-stored-data"), "inherits": say("story_code.builds-on-it"), "implements": "implements it", "references": say("story_code.names-it-as-a-type")}.get(u["kind"], "calls it")
            st.add("where", f"{code(u['name'])} {verb}", u["path"], u["line"], u["certainty"])
        for e in k["endpoints"][:3]:
            st.add("where", say("story_code.it-answers", e['method'], code(e['path'])) + (f"; {e['note']}" if e["note"] else ""), e["file"], e["line"], e["certainty"])
    elif st.level == "advanced":
        if m:
            others = sorted({w["symbol"]["path"].rpartition("/")[0] for w in k["work"] if w["symbol"]["path"].rpartition("/")[0] != path.rpartition("/")[0]})
            st.add("where", say("story_code.it-is-in-the-layer", m['layer']) + (say("story_code.and-reaches-into", names(others)) if others else say("story_code.and-depends-on-nothing-outside-its")), path, line, "inferred")
        for x in k["guards"][:3]:
            st.add("where", say("story_code.runs-before-the-handler-that-leads", code(x['name'])), x["path"], x["line"], x["certainty"])
        for x in k["behaviour"].get("settings", [])[:1]:
            st.add("where", say("story_code.it-depends-on-the-setting", code(x['name'])), x["path"], x["line"], x["certainty"], "configuration")
        if flow and not k["guards"] and flow["kind"] == "endpoint":
            st.add("where", say("story_code.no-check-in-front-of-the"), flow["path"], flow["line"], "inferred")
    else:
        if k["way"]["count"]:
            chain = [s for s in [*k["way"]["before"], *k["way"]["above"]]]
            if len(chain) > 2:
                st.add("where", say("story_code.it-is-steps-away-from-what", len(chain) - 1, ' → '.join(code(s['name']) for s in chain[:6])), chain[0]["path"], chain[0]["line"], "inferred" if any(s["certainty"] == "inferred" for s in chain) else "verified")
        doubtful = [u for u in k["users"] if u["certainty"] == "inferred"]
        if doubtful:
            st.add("where", say("story_code.to-it-inferred", many(len(doubtful), 'link'), say("story_code.is") if len(doubtful) == 1 else say("story_code.are"), doubtful[0]['how'] or say("story_code.the-name-fits")), doubtful[0]["path"], doubtful[0]["line"], "inferred")
        for x in (k["past"] or {}).get("together", [])[:2]:
            if not x["linked"]:
                st.add("where", say("story_code.its-file-often-changes-together-with", code(x['path'])), x["path"], 1, "inferred")
        for e in k["endpoints"][:1]:
            st.add("where", say("story_code.no-code-here-calls-it-the", e['method'], code(e['path'])) if not k["users"] else "", e["file"], e["line"], e["certainty"])
        files = k["reach"]["files"]
        if len(files) > 1:
            st.add("where", say("story_code.code-in-files-leads-to-it", len(files)), files[0] if files[0] != path else files[1], 1, "inferred")
    if not st.points["where"]:
        st.add("where", {"learner": say("story_code.it-is-in", code(path)), "intermediate": say("story_code.it-is-in-no-user-of", code(path)), "advanced": say("story_code.it-is-in", code(path)), "deep": say("story_code.nothing-in-this-repository-was-found", code(path))}[st.level], path, line, "verified" if st.level in ("learner", "advanced") else "inferred")


# ---- what if -------------------------------------------------------------------------
def whatif(st: Story, k: dict, told: dict) -> None:
    path, line = _place(k)
    errors, reach, tests = [r for r in _errors(k) if r["escapes"]], k["reach"], k["tests"]
    goal, _ = _goal(k)
    if st.easy:
        for r in [r for r in errors if _answer_for(k, r["type"]) or r["raised_in"].get("id") == k["ref"]["id"] or k["errors"].get(r["type"], {}).get("said")][:1]:
            answer = _answer_for(k, r["type"])
            then = say("story_code.the-visitor-gets-the-answer", STATUS[answer['status']]) if answer and answer["status"] in STATUS else say("story_code.the-work-stops-there-and-the")
            st.add("whatif", f"If {error_words(r['type'], k['errors'].get(r['type'], {}))}, {then}", answer["path"] if answer else r["path"], answer["line"] if answer else r["line"], r["certainty"], "documentation" if k["errors"].get(r["type"], {}).get("said") else "code")
        if goal or reach["direct"]:
            told_ = naming.clause(goal) if goal else ""
            st.add("whatif", say("story_code.if-this-did-not-work-nothing", told_.split(' ')[0]) if False else say("story_code.if-it-had-a-mistake-in", many(reach['direct'], 'other part')) if reach["direct"] else say("story_code.if-it-did-not-work-the"), path, line, "inferred")
        elif not errors:
            st.add("whatif", say("story_code.if-it-were-taken-away-nothing"), path, line, "inferred")
    elif st.level == "learner":
        for r in errors[:2]:
            known = _handled(r)
            st.add("whatif", say("story_code.it-can-raise-the-exception", code(r['type'])) + (f"; {known}" if known else "; no code that catches it was found"), r["path"], r["line"], r["certainty"])
        if k["params"] and k["users"] and not k["is_type"]:
            st.add("whatif", say("story_code.if-you-rename-or-add-an", code(k['ref']['name']), names([u['name'] for u in k['users']])), k["users"][0]["path"], k["users"][0]["line"], k["users"][0]["certainty"])
        elif k["is_type"] and k["users"]:
            st.add("whatif", say("story_code.if-you-rename-one-of-its", names([u['name'] for u in k['users']])), k["users"][0]["path"], k["users"][0]["line"], "inferred")
        for t in [t for t in tests if t["how"] == "direct"][:1]:
            st.add("whatif", say("story_code.the-test-would-show-a-mistake", code(t['name'] or t['path'])), t["path"], t["line"], t["certainty"], "tests")
    elif st.level == "intermediate":
        for r in errors[:3]:
            when = [w["text"] for w in r["when"] if not w["text"].startswith(("for ", "while "))]
            caught = re.match(r"(?:except|catch|rescue)\s*\(?\s*([\w.:]+)", when[-1]) if when else None
            if caught:  # it is raised inside a handler: another error is its cause
                when = []
            answer = _answer_for(k, r["type"])
            st.add("whatif", say("story_code.leaves-it", code(r['type'])) + (say("story_code.when", asked(when[-1])) if when else say("story_code.in-place-of-which-it-answers", code(caught[1])) if caught else "") + (say("story_code.the-request-is-then-answered-with", answer['status']) if answer and answer["status"] else f"; {_handled(r)}" if _handled(r) else ""), r["path"], r["line"], r["certainty"])
        for t in tests[:2]:
            st.add("whatif", say("story_code.after-a-change-run", code(t['path'])) + (say("story_code.calls-it", code(t['name'])) if t["how"] == "direct" and t["name"] else say("story_code.which-reaches-it-through-other-code")), t["path"], t["line"], t["certainty"], "tests")
    elif st.level == "advanced":
        for r in re.split(r"(?<=\.)\s+(?=[A-Z])", told["simple"]):
            if r.startswith("Changes objects") or "is not caught here" in r:
                st.add("whatif", r, path, line)
        if reach["direct"]:
            st.add("whatif", say("story_code.a-change-reaches-directly", many(reach['direct'], 'function')) + (say("story_code.and-more-through", f"{reach['all'] - reach['direct']:,}", say("story_code.it") if reach['direct'] == 1 else say("story_code.them")) if reach["all"] > reach["direct"] else "") + (say("story_code.up-to", names([e['method'] + ' ' + e['path'] for e in reach['endpoints']], 2)) if reach["endpoints"] else ""), k["users"][0]["path"] if k["users"] else path, k["users"][0]["line"] if k["users"] else line, "inferred")
        if k["model"]:
            st.add("whatif", say("story_code.a-changed-field-needs-a-change"), path, line, source="knowledge")
    else:
        direct = [t for t in tests if t["how"] == "direct"]
        if not tests:
            st.add("whatif", say("story_code.no-test-was-found-that-would"), path, line, "inferred", "tests")
        elif not direct:
            st.add("whatif", say("story_code.tests-reach-it-only-through-other", code(tests[0]['name'] or tests[0]['path'])), tests[0]["path"], tests[0]["line"], "inferred", "tests")
        elif errors and not any(re.search(rf"\b{re.escape(r['type'])}\b", " ".join(t["name"] for t in direct)) for r in errors):
            st.add("whatif", say("story_code.call-it-but-none-is-named", many(len(direct), 'test'), say("story_code.s") if len(direct) == 1 else '', code(errors[0]['type'])), direct[0]["path"], direct[0]["line"], "inferred", "tests")
        for r in [r for r in errors if not r["handled_by"]][:1]:
            st.add("whatif", say("story_code.no-handler-for-was-found-two", code(r['type'])), r["path"], r["line"], "inferred")
        if k["is_type"] and k["behaviour"].get("implementations"):
            st.add("whatif", say("story_code.a-new-abstract-method-breaks-that", many(len(k['behaviour']['implementations']), 'type'), say("story_code.s") if len(k['behaviour']['implementations']) == 1 else ''), k["behaviour"]["implementations"][0]["path"], k["behaviour"]["implementations"][0]["start"], "inferred")
        if k["blind"]:
            st.missing(k["blind"])
    if not st.points["whatif"]:
        n = reach["direct"]
        st.add("whatif", {"beginner": "", "learner": say("story_code.no-code-was-found-that-depends", code(path.rsplit('/', 1)[-1])) if not n else say("story_code.a-change-here-is-felt-by", many(n, 'other function')), "intermediate": say("story_code.no-error-that-leaves-it-was"), "advanced": say("story_code.no-other-code-in-this-repository"), "deep": say("story_code.what-a-change-breaks-can-only")}[st.level], path, line, "inferred")
    if not tests and st.level in ("learner", "intermediate", "advanced"):
        st.missing(say("story_code.no-test-that-covers-was-found", code(k['ref']['name'])))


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
        st.step(title, say("story_code.and-the-page-begins-with-this", text, words(s['name'])) if st.easy else say("story_code.and-runs", text, code(s['name'])), "trigger", s["path"], s["line"], _ref(s), s["certainty"])
        for s in before[1:][-1 if st.easy else -3:] if not st.easy else []:
            st.step(titled(s["name"]), step_line(st, s), "handler", s["path"], s["line"], _ref(s), s["certainty"])
        begun = True
    root = above[0]
    title, text = trigger(flow, st.level)
    if not (begun and st.easy):
        st.step(title, text, "trigger" if not begun else "outside", root["path"], flow["line"], _ref(root), flow["certainty"])
    for x in k["guards"][:1 if st.easy else 3]:
        note = facts.tidy(x["text"], 140) if x["symbol"].get("summary_source") == "documentation" else ""
        st.step(say("story_code.a-check-comes-first") if st.easy else say("story_code.check", x['name']), (naming.clause(note) and say("story_code.before-anything-else-the-program", naming.clause(note)) or note or say("story_code.runs-first", code(x['name']))) if st.easy else ((note if st.level in ("learner", "intermediate") else "") or say("story_code.runs-before-the-handler", code(x['name'])) + (f": {low(x['how'])}" if x["how"] else "")), "check", x["path"], x["line"], _small(x["symbol"]), x["certainty"])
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
            st.step(say("story_code.outside-the-program"), f"{e['text'].split(': ')[0]}" + (f", {code(e['text'].split(': ', 1)[1], 60)}" if ": " in e["text"] and st.level in ("advanced", "deep") else ""), "outside", e["path"], e["line"], None, e["certainty"])
    good = next((a for a in k["answers"] if a["kind"] in ("returned", "sent") and not a["when"]), None) or next((a for a in reversed(k["answers"]) if a["kind"] in ("returned", "sent")), None)
    if good:
        st.step(say("story_code.the-answer"), say("story_code.the-result-goes-back-to-whoever") if st.easy else f"{sentence(good['text']).rstrip('.') if good['kind'] == 'sent' else code(good['text'].removeprefix('Returns '), 70) + say("story_code.is-sent-back")}", "answer", good["path"], good["line"], None, good["certainty"])
    for r in [r for r in _errors(k) if r["escapes"]][:1 if st.easy else 2]:
        a = _answer_for(k, r["type"])
        if a:
            st.step(say("story_code.when-it-goes-wrong"), say("story_code.if-the-answer-is", error_words(r['type'], k['errors'].get(r['type'], {})), STATUS.get(a['status'], 'something went wrong')) if st.easy else say("story_code.is-turned-into", code(r['type']), 'status ' + a['status'] if a['status'] else code(a['text'], 70)), "error", a["path"], a["line"], None, a["certainty"])
        elif not st.easy and (h := r["handled_by"]) and h["path"]:
            st.step(say("story_code.when-it-goes-wrong"), say("story_code.is-caught-by", code(r['type']), code(h['name'])), "error", h["path"], h["line"], _small(h["symbol"]), r["certainty"])
    return None


def _steps_alone(st: Story, k: dict) -> None:
    """No flow of the catalogue passes through it: its nearest user, the subject, and what it does."""
    me = k["ref"]
    if not k["users"] and not k["work"]:
        return
    if k["users"]:
        u = k["users"][0]
        st.step(say("story_code.another-part-of-the-program-needs") if st.easy else say("story_code.calls-it-2", u['name']) if u["kind"] == "calls" else say("story_code.uses-it", u['name']), (low(u["said"]) if u["said"] and st.easy else say("story_code.is-where-it-begins", code(u['name'])) + (f": {low(u['said'])}" if u["said"] else "")), "trigger", u["path"], u["line"], u["symbol"], u["certainty"])
    st.step(say("story_code.this-step", titled(me['name'])), step_line(st, {"name": me["name"], "id": me["id"], "does": "call"}, k), "work", me["path"], me["start"], _small(me))
    failing = {r["type"] for r in k["behaviour"]["raises"]}
    for w in [w for w in k["work"] if w["name"] not in failing and not w["test"]][:{"beginner": 2, "learner": 3}.get(st.level, 6)]:
        text = says(w, st.easy)[0]
        st.step(titled(w["name"]), text or say("story_code.is-2", code(w['name']), say("story_code.created") if w['creates'] else say("story_code.used")), "data" if w["kind"] == "queries" else "outside" if w["kind"] in ("requests", "publishes") else "work", me["path"], w["line"], w["symbol"], w["certainty"])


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
            return f"{code(s['name'])} {join(touched[:3])}" + (say("story_code.and-goes-on-to", names(onward)) if onward else "")
        if s.get("step") and s["does"] != "data":
            return say("story_code.goes-on-to", code(s['name']), names(onward)) if onward else say("story_code.calls-nothing-further-that-matters-here", code(s['name']))
    if st.level == "deep" and s.get("by"):
        sure = s.get("reached", s["certainty"])
        return say("story_code.leads-here-on-line-of-the", code(s['by']), s['at_line'], code(s['at'].rsplit('/', 1)[-1]), sure) + (f" ({s['how']})" if s["how"] and s["how"] != "start" else "")
    if st.level == "intermediate" and k is None and s["does"] != "data" and s.get("by"):
        return f"{code(s['by'])} {say("story_code.sends-the-request-on-line") if s['does'] == 'request' else say("story_code.calls-it-on-line")} {s['at_line']}"
    if k is not None and s["does"] != "data":
        base = says({"name": s["name"], "said": facts.tidy(k["ref"]["summary"]) if k["ref"]["summary_source"] == "documentation" else ""}, st.easy)[0]
        return base or (say("story_code.this-is-where-the-steps-above") if st.easy else say("story_code.runs", code(s['name'])))
    if s["does"] == "data":
        act = {"reads": "is read", "writes": "is written", "reads and writes": say("story_code.is-read-and-written")}.get(s["label"], "is used")
        return say("story_code.the-stored-information-about", spoken(s['name']), act) if st.easy else say("story_code.in-the-stored-data", code(s['name']), act)
    return text or (say("story_code.the-program-goes-on-with", titled(s['name']).lower()) if st.easy else say("story_code.runs", code(s['name'])))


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
            st.ask(say("story_code.what-does-the-visitor-see-if", error_words(x['type'], k['errors'].get(x['type'], {}))) if k["answers"] else say("story_code.what-happens-if", error_words(x['type'], k['errors'].get(x['type'], {}))), "flow", sid)
        if users:
            st.ask(say("story_code.who-needs-and-what-for", name), "callers", sid)
        for w in mine[:2]:
            st.ask(say("story_code.what", say("story_code.is") if w['creates'] or w['kind'] == 'queries' else say("story_code.happens-in"), words(apart(w['name'])), code(w['name'])), "story", w["symbol"]["id"])
        st.ask(say("story_code.what-would-break-if-were-removed", name), "change", sid)
        st.ask(say("story_code.what-does-do-step-by-step", name), "flow", sid)
        st.ask(say("story_code.can-you-explain-with-an-example", name), "ask", sid)
    elif st.level == "learner":
        for p in k["params"][:1]:
            st.ask(say("story_code.where-does-the-value-of-come", code(p)), "values", sid, r["path"])
        for w in mine[:2]:
            st.ask(say("story_code.what-does-do-for", code(w['name']), name) if not w["creates"] and w["kind"] != "queries" else say("story_code.what-is-a", code(w['name'])), "story", w["symbol"]["id"])
        for x in errors[:1]:
            st.ask(say("story_code.which-code-deals-with", code(x['type'])), "flow", sid)
        st.ask(say("story_code.which-code-calls", name) if not k["is_type"] else say("story_code.where-are-objects-of-made-and", name), "callers", sid)
        st.ask(say("story_code.which-calls-have-to-change-if", name) if not k["is_type"] else say("story_code.what-has-to-change-if-gets", name), "change", sid)
        st.ask(say("story_code.which-programming-ideas-does-use", name), "ask", sid)
    elif st.level == "intermediate":
        for x in errors[:2]:
            st.ask(say("story_code.what-happens-after-raises", name, code(x['type'])), "flow", sid)
        for n in list(_records(k))[:1]:
            st.ask(say("story_code.which-other-code-reads-or-writes", code(n)), "callers", next((w["symbol"]["id"] for w in k["work"] if w["name"] == n), sid))
        st.ask(say("story_code.what-do-the-callers-of-do", name) if not k["is_type"] else say("story_code.which-code-depends-on", name), "callers", sid)
        for p in k["params"][:1]:
            st.ask(say("story_code.which-values-can-have-when-runs", code(p), name), "values", sid, r["path"])
        st.ask(say("story_code.which-tests-cover", name), "change", sid)
        st.ask(say("story_code.how-does-get-to", flow['name'], name) if flow and flow["symbol"].get("id") != sid else say("story_code.in-which-order-does-do-its", name), "flow", sid)
    elif st.level == "advanced":
        outside = _effects(k)
        if outside:
            st.ask(say("story_code.what-is-left-behind-when-stops", name), "ask", sid)
        if flow and flow["kind"] == "endpoint":
            st.ask(say("story_code.which-values-from-the-request-reach", name), "values", sid, r["path"])
            st.ask(say("story_code.which-checks-run-before-is-reached", name), "flow", sid)
        st.ask(say("story_code.what-does-a-change-of-reach", name), "change", sid)
        st.ask(say("story_code.what-happens-when-two-runs-of", name) if outside else say("story_code.what-does-cost-with-a-lot", name), "ask", sid)
        st.ask(say("story_code.which-callers-do-not-handle-the", name) if errors else say("story_code.who-relies-on", name), "callers", sid)
    else:
        st.ask(say("story_code.which-links-to-are-only-inferred", name), "callers", sid)
        if not [t for t in k["tests"] if t["how"] == "direct"]:
            st.ask(say("story_code.which-test-would-fail-if-were", name), "change", sid)
        for u in [u for u in users if u["name"] != r["name"]][-1:]:
            st.ask(say("story_code.what-does-take-for-granted-about", code(u['name']), name), "ask", u["symbol"]["id"])
        for p in k["params"][-1:]:
            st.ask(say("story_code.which-path-can-bring-an-unexpected", code(p), name), "values", sid, r["path"])
        for x in errors[:1]:
            st.ask(say("story_code.which-ways-lead-to-and-which", code(x['type'])), "flow", sid)
        st.ask(say("story_code.which-hidden-assumptions-break-when-changes", name), "change", sid)
        st.ask(say("story_code.what-does-change-several-calls-away", name), "ask", sid)


def enough(st: Story, k: dict) -> None:
    """At least four questions, also for something small that leads nowhere."""
    r = k["ref"]
    name = f"“{words(apart(r['name']))}” ({code(r['name'])})" if st.easy else code(r["name"])
    for text, kind in ((say("story_code.which-code-uses", name), "callers"), (say("story_code.what-does-a-typical-use-of", name), "ask"), (say("story_code.what-has-to-be-checked-after", name), "change"), (say("story_code.what-else-is-in", code(r['path'].rsplit('/', 1)[-1])), "story")):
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
        st.go(u["name"], say("story_code.it-shows-what-this-is-needed") if st.easy else say("story_code.it-is-the-main-user-so") if st.level == "intermediate" else say("story_code.it-relies-on-this-most-directly"), u["symbol"]["path"], u["symbol"])
    if st.level in ("beginner", "learner"):
        for w in sorted(helpers, key=lambda w: (not w["said"], w["line"]))[:2]:
            st.go(w["name"], say("story_code.this-step-uses-it", low(w['said'])) if w["said"] else say("story_code.this-step-uses-it-2"), w["symbol"]["path"], w["symbol"])
    if st.level == "learner" and users:
        st.go(users[0]["name"], say("story_code.it-calls-this-one-so-you"), users[0]["symbol"]["path"], users[0]["symbol"])
    if st.level in ("intermediate", "advanced"):
        for w in data[:1]:
            st.go(w["name"], say("story_code.the-stored-data-that-this-works"), w["symbol"]["path"], w["symbol"])
        for x in k["guards"][:1]:
            if x["symbol"].get("id"):
                st.go(x["name"], say("story_code.it-decides-who-gets-this-far"), x["symbol"]["path"], _small(x["symbol"]))
    if st.level in ("advanced", "deep"):
        for e in _effects(k, False)[:1]:
            x = e["through"][-1]
            st.go(x["name"], say("story_code.the-effect-that-is-furthest-from"), x["path"], _small(x))
        for t in k["tests"][:1]:
            st.go(t["name"] or t["path"], say("story_code.the-closest-test"), t["path"], t["symbol"])
    for w in helpers:
        if len(st.next) >= 2:
            break
        st.go(w["name"], say("story_code.it-does-a-part-of-the"), w["symbol"]["path"], w["symbol"])
    for n in [n for n in k["beside"] if n["how"] or n["said"]]:
        if len(st.next) >= 2:
            break
        st.go(n["symbol"]["name"], say("story_code.it-stands-in-the-same-file"), n["symbol"]["path"], n["symbol"])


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
        st.missing(k["why_not"] or say("story_code.the-inside-of-could-not-be", code(k['ref']['name'])))
    if st.level == "learner":
        st.terms = [{"term": c["name"], "text": c["text"]} for c in told["concepts"][:5]]


__all__ = ["step_line", "tell"]
