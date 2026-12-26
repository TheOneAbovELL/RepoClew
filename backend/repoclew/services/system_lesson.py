"""A lesson about several repositories that form one system, to be read beside the drawing of the project.

It has the shape of the lesson about one repository, and every place also names its repository. The facts are the links that
``workspace`` proved, what each repository is, and one real request that is followed from repository to repository. A chapter
without facts is left out. Facts depend on the current versions only, so they are remembered under the key of the links.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from ..intel.technologies import LEVELS
from ..models import Project, Symbol
from . import flows, tours, workspace
from .analysis_jobs import Bounded
from .architecture_lesson import _check, _point
from .graph import RepoGraph, plain
from .technologies import clean, many, names

MOST = {"beginner": 6, "learner": 7, "intermediate": 8, "advanced": 9, "deep": 10}
HOPS, STEPS, MAX_JOURNEY = 3, 6, 12
_kept = Bounded(24)
ROLES = {
    "interface": ("what people see and click", "the interface", "It shows the pages and asks other parts for data."),
    "service": ("a program that waits for requests and answers them", "a service", "It answers requests and does the work behind them."),
    "library": ("a box of tools that other programs use", "a shared library", "It does nothing by itself; other repositories build on it."),
    "infrastructure": ("the instructions for starting the other parts", "infrastructure", "It starts and connects the other parts."),
    "other": ("a part whose role the code does not show", "a repository without a clear role", "Its role is not clear from its code."),
}
SAYS = {  # kind of link -> (for beginners, for programmers); {a} relies on {b}
    "api": ("{a} sends a message to {b} over the network and waits for the answer", "{a} calls the HTTP API of {b}"),
    "package": ("{a} uses ready-made code from {b}", "{a} imports a package that {b} provides"),
    "event": ("{b} leaves a note that something has happened, and {a} picks it up later", "{a} handles events that {b} publishes"),
    "data": ("{a} and {b} keep their information in the same place", "{a} and {b} use the same stored data"),
    "type": ("{a} and {b} agree on the same form for a message", "{a} and {b} share a message type"),
    "config": ("{a} has the address of {b} in its settings", "{a} is configured with the address of {b}"),
    "service": ("{a} starts {b}", "{a} runs {b} as a service"),
}
WAITS = {"api": True, "package": True, "event": False, "data": False, "type": False, "config": True, "service": False}
PLURAL = {"interface": "Interfaces", "service": "Services", "library": "Shared libraries", "infrastructure": "Infrastructure", "other": "Without a clear role"}
SURE = {"verified": "verified", "strong": "inferred", "possible": "inferred"}
TITLES = {"purpose": "What this system is made of", "talk": "Who needs whom", "request": "One request through the whole system", "dependencies": "What stands and falls together", "change": "Changing one part without breaking the others"}
QUESTIONS = {
    "purpose": ("Which programs work together here?", "Which repository has which job?", "What does each repository contribute?", "Is the system divided along sensible lines?", "Which repositories are the core, and which are at the edge?"),
    "talk": ("How do the programs reach each other?", "What connects one repository to another?", "Through which interfaces do the repositories meet?", "How tight is the coupling between them?", "Which connections are proven, and which are only likely?"),
    "request": ("What happens after one click, from program to program?", "Which repository does what for one request?", "Which path does one request take through the services?", "Where does a request leave one repository, and who answers for it?", "Where can one request get lost between repositories?"),
    "dependencies": ("What stops working when one program is off?", "Which repository do the others need?", "What has to run before the rest can work?", "Which failure spreads furthest?", "Which dependency would you remove first?"),
    "change": ("Which changes can surprise somebody else?", "What do you have to check in the other repositories?", "Which places are contracts between repositories?", "Which contracts have the most users?", "Which changes need a coordinated release?"),
}
ABOUT = {"beginner": "This project consists of several programs. No knowledge is needed to read how they work together.", "learner": "How several repositories form one system, with the lines of code that connect them.", "intermediate": "The interfaces between these repositories, with their evidence.", "advanced": "Coupling, failure and change across repository boundaries.", "deep": "What the sources prove about the system as a whole, and what stays open."}


class _System:
    def __init__(self, db: Session, all_: list[workspace.Member], made: dict):
        self.db, self.made = db, made
        self.repos = {r["id"]: r for r in made["repositories"] if r["ready"]}
        self.graphs = {m.repo.id: RepoGraph(db, m.repo, m.version) for m in all_ if m.version is not None}
        self.links = [x for x in made["links"] if x["from"] in self.repos and x["to"] in self.repos]
        self.pairs: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for x in self.links:
            self.pairs[x["from"], x["to"]].append(x)

    def name(self, rid: str) -> str:
        return self.repos[rid]["name"]

    def point(self, rid: str, text: str | dict[str, str], place: dict | None = None, certainty: str = "verified") -> dict:
        return _point(text, place["path"] if place else "", place["line"] if place else 1, certainty) | {"repository": rid if place else ""}

    def said(self, rid: str, sid: int | None) -> tuple[Symbol | None, str]:
        """A symbol and what somebody wrote about it."""
        s = self.graphs[rid].load([sid]).get(sid) if sid else None
        return s, clean(tours._sentences(plain(s.summary), 1), 220).rstrip(".") if s is not None and s.summary_source == "documentation" else ""


def _join(items: list[str], most: int = 6) -> str:
    return names(items, most)


def _purpose(w: _System) -> dict:
    by: dict[str, list[str]] = defaultdict(list)
    for r in w.repos.values():
        by[r["role"]].append(r["name"])
    points = [w.point("", {"b": f"This system is made of {many(len(w.repos), 'program')} that are kept apart, each in a repository of its own. A repository is a folder with the complete code of one program.", "l": f"The system consists of {len(w.repos)} repositories.", "iad": f"{len(w.repos)} repositories, {sum(r['files'] for r in w.repos.values()):,} files."})]
    for role in ROLES:
        if by[role]:
            simple, word, _ = ROLES[role]
            points.append(w.point("", {"bl": f"{_join(by[role])}: {simple}." if len(by[role]) == 1 else f"{_join(by[role])} are each {simple}.", "iad": f"{word[0].upper() + word[1:]}: {_join(by[role])}." if len(by[role]) == 1 else f"{PLURAL[role]}: {_join(by[role])}."}, certainty="inferred"))
    alone = [r["name"] for rid, r in w.repos.items() if not any(rid in p for p in w.pairs)]
    if alone:
        points.append(w.point("", {"bl": f"No connection to the others was found for {_join(alone)}. That does not prove that there is none.", "iad": f"Without a proven link: {_join(alone)}. A link that is decided at run time is not visible."}))
    parts = [{"key": rid, "name": r["name"], "simple": clean(r["summary"], 260) or ROLES[r["role"]][2], "said": clean(r["summary"], 260) or ROLES[r["role"]][2], "simple_why": ROLES[r["role"]][2], "why": f"{', '.join(r['languages'][:3])}, {many(r['files'], 'file')}, {many(r['endpoints'], 'address', 'addresses')} answered.", "path": "", "line": 1, "repository": rid} for rid, r in w.repos.items()]
    return {"key": "purpose", "points": points, "components": parts, "journey": [], "keys": list(w.repos), "check": None}


def _talk(w: _System) -> dict | None:
    if not w.pairs:
        return None
    points, journey = [], []
    for (a, b), links in sorted(w.pairs.items(), key=lambda p: (min(workspace.ORDER[x["level"]] for x in p[1]), -len(p[1]))):
        for kind, n in Counter(x["kind"] for x in links).most_common(3):
            x = next(x for x in links if x["kind"] == kind)
            simple, exact = (t.format(a=w.name(a), b=w.name(b)) for t in SAYS[kind])
            sure = SURE[x["level"]]
            points.append(w.point(a, {"b": f"{simple}." if kind not in ("config", "type") or len(w.pairs[a, b]) == n else "", "l": f"{simple}.", "ia": f"{exact}: {many(n, 'place')}, for example {clean(x['title'], 90)}.", "d": f"{exact}: {many(n, 'place')}, {sum(y['level'] == 'verified' for y in links if y['kind'] == kind)} proven. {x['why']}"}, x["source"], sure))
            journey.append({"from": a, "to": b, "carries": clean(x["title"].replace("{}", "{…}"), 160), "why": f"{exact}. {x['why']}", "path": x["source"]["path"], "line": x["source"]["line"], "certainty": sure, "repository": a})
    sure = [x for x in w.links if x["level"] == "verified"]
    check = None
    if sure:
        x = sure[0]
        wrong = [w.name(r) for r in w.repos if r not in (x["to"], x["from"]) and (x["from"], r) not in w.pairs]
        check = _check(w.made["id"] + ":talk", f"Which of these does {w.name(x['from'])} need?", w.name(x["to"]), wrong, x["why"], x["source"]["path"], x["source"]["line"]) | {"repository": x["from"]}
    return {"key": "talk", "points": points, "components": [], "journey": journey[:MAX_JOURNEY], "keys": [k for p in w.pairs for k in p], "check": check if check and "options" in check else None}


def _onward(w: _System, rid: str) -> dict[int, tuple[dict, str, dict]]:
    """symbol of this repository -> (link, the repository it leads to, the place there)"""
    out: dict[int, tuple[dict, str, dict]] = {}
    for x in w.links:
        if x["kind"] in ("api", "package") and x["from"] == rid and x["source"]["id"]:
            out.setdefault(x["source"]["id"], (x, x["to"], x["target"]))
        elif x["kind"] == "event" and x["to"] == rid and x["target"]["id"]:  # the sender is the target of an event link
            out.setdefault(x["target"]["id"], (x, x["from"], x["source"]))
    return out


def _request(w: _System) -> dict | None:
    """The longest way that one request can be followed, from repository to repository."""
    best: list[tuple] = []
    starts = sorted((x for x in w.links if x["kind"] == "api" and x["target"]["id"] and x["source"]["id"]), key=lambda x: (w.repos[x["from"]]["role"] != "interface", workspace.ORDER[x["level"]]))
    for x in starts[:12]:
        way = _follow(w, x, x["to"], x["target"], {x["from"]})
        if len([p for p in way if p[0] == "link"]) > len([p for p in best if p[0] == "link"]) or not best:
            best = way
    if not best:
        return None
    points, journey, keys, wrong = [], [], [], []
    first = best[0][1]
    s, doc = w.said(first["from"], first["source"]["id"])
    points.append(w.point(first["from"], {"bl": f"It begins in {w.name(first['from'])}, in the function {s.name if s else 'that sends the request'}." + (f" Its job: {tours._lower(doc)}." if doc else ""), "iad": f"{s.name if s else 'A function'} in {w.name(first['from'])} starts it." + (f" {doc}." if doc else "")}, first["source"]))
    for what, link, rid, place in best:
        if what == "link":
            a, b = (link["to"], link["from"]) if link["kind"] == "event" else (link["from"], link["to"])
            sure, title = SURE[link["level"]], clean(link["title"].replace("{}", "{…}"), 100)
            sender = link["target"] if link["kind"] == "event" else link["source"]
            text = {"api": (f"A message leaves {w.name(a)} and travels to {w.name(b)}. It asks for {title}.", f"{w.name(a)} requests {title} from {w.name(b)}."),
                    "event": (f"{w.name(a)} notes down that something has happened ({title}) and does not wait. {w.name(b)} picks it up later.", f"{w.name(a)} publishes {title}; {w.name(b)} handles it later, independent of the answer."),
                    "package": (f"For the next step, {w.name(a)} uses ready-made code from {w.name(b)} ({title}).", f"{w.name(a)} calls {title}, which {w.name(b)} provides.")}[link["kind"]]
            points.append(w.point(a, {"bl": text[0], "ia": text[1], "d": f"{text[1]} {link['why']}"}, sender, sure))
            journey.append({"from": a, "to": b, "carries": title, "why": link["why"], "path": sender["path"], "line": sender["line"], "certainty": sure, "repository": a})
            keys += [a, b]
        else:
            s, doc = w.said(rid, place["id"])
            if s is None:
                continue
            table = place.get("access", "")
            simple = f"In the stored data of {w.name(rid)}, a record is {'looked up' if table == 'reads' else 'saved' if table == 'writes' else 'used'} ({s.name})." if table else f"In {w.name(rid)}, {s.name} does its part" + (f": {tours._lower(doc)}." if doc else ". What it is for is not written down.")
            points.append(w.point(rid, {"bl": simple, "iad": f"{w.name(rid)}: {s.name}{f' ({table})' if table else ''}." + (f" {doc}." if doc else "")}, place, place["certainty"]))
    hop = next((p for p in reversed(best) if p[0] == "link" and p[1]["kind"] == "api" and p[1]["level"] == "verified"), None)
    check = None
    if hop:
        x = hop[1]
        wrong = [w.name(r) for r in w.repos if r != x["to"]]
        check = _check(w.made["id"] + ":request", f"Which program answers {clean(x['title'].replace('{}', '{…}'), 100)}?", w.name(x["to"]), wrong, x["why"], x["target"]["path"], x["target"]["line"]) | {"repository": x["to"]}
    return {"key": "request", "points": points, "components": [], "journey": journey, "keys": keys, "check": check if check and "options" in check else None}


def _follow(w: _System, link: dict, rid: str, place: dict, seen: set[str], hop: int = 1) -> list[tuple]:
    """``link`` leads to ``place`` in ``rid``. What happens there, and the best way on from it."""
    out: list[tuple] = [("link", link, rid, place), ("step", None, rid, place | {"certainty": SURE[link["level"]]})]
    g = w.graphs[rid]
    if not place["id"]:
        return out
    found = flows.listing(g, symbol_id=place["id"], limit=3)["flows"]
    flow = next((f for f in found if f["steps"] and f["steps"][0]["id"] == place["id"]), None)
    if flow is None:
        return out
    onward, steps, rest = _onward(w, rid), [], []
    for s in flow["steps"]:
        if s["does"] == "data" or s["step"] > 1 and s["does"] == "call":
            if len(steps) < STEPS:
                steps.append(("step", None, rid, {"id": s["id"], "path": s["at"] or s["path"], "line": s["at_line"] or s["line"], "certainty": s["certainty"], "access": s["label"] or "uses" if s["does"] == "data" else ""}))
        if s["id"] in onward and hop < HOPS:
            x, other, there = onward[s["id"]]
            if other not in seen and other != rid:
                way = _follow(w, x, other, there, seen | {rid}, hop + 1)
                rest = max(rest, way, key=len)
    return out + steps + rest


def _dependencies(w: _System) -> dict | None:
    needs: dict[str, set[str]] = defaultdict(set)  # repository -> those that need it to work
    for (a, b), links in w.pairs.items():
        if any(WAITS[x["kind"]] for x in links) and w.repos[a]["role"] != "infrastructure":
            needs[b].add(a)
    if not needs:
        return None
    points = []
    for rid, users in sorted(needs.items(), key=lambda x: -len(x[1])):
        reach, todo = set(users), list(users)
        while todo:
            for more in needs.get(todo.pop(), ()):
                if more not in reach and more != rid:
                    reach.add(more)
                    todo.append(more)
        x = next(x for a in users for x in w.pairs[a, rid] if WAITS[x["kind"]])
        built = all(y["kind"] == "package" for a in users for y in w.pairs[a, rid] if WAITS[y["kind"]])
        who, further = _join(sorted(map(w.name, users))), sorted(map(w.name, reach - users))
        points.append(w.point(x["from"], {
            "bl": (f"{who} cannot be built without {w.name(rid)}, because its code becomes a part of it." if built else f"When {w.name(rid)} is not running, a part of {who} does not work any more.") + (f" {_join(further)} can feel it too." if further else ""),
            "iad": f"{who} {'builds' if len(users) == 1 else 'build'} on {w.name(rid)}." + (f" Through them it reaches {_join(further)}." if further else "") + ("" if built else " How a failure is handled stands in the code that sends the request.")}, x["source"], SURE[x["level"]]))
    for x in w.links:
        if x["kind"] == "event":
            points.append(w.point(x["to"], {"bl": f"{w.name(x['to'])} goes on working when {w.name(x['from'])} is off, because it only leaves a note ({clean(x['title'], 60)}).", "iad": f"{clean(x['title'], 60)} separates {w.name(x['to'])} from {w.name(x['from'])} in time. What becomes of a message that nobody takes depends on the queue and is not in the code."}, x["target"], "inferred"))
            break
    both = sorted({tuple(sorted(p)) for p in w.pairs if (p[1], p[0]) in w.pairs and all(any(WAITS[x["kind"]] for x in w.pairs[q]) for q in (p, (p[1], p[0])))})
    for a, b in both[:2]:
        x = w.pairs[a, b][0]
        points.append(w.point(a, {"bl": f"{w.name(a)} and {w.name(b)} need each other, so neither works alone.", "iad": f"{w.name(a)} and {w.name(b)} depend on each other: neither can be released or tested alone."}, x["source"], SURE[x["level"]]))
    return {"key": "dependencies", "points": points, "components": [], "journey": [], "keys": [rid for rid, _ in sorted(needs.items(), key=lambda x: -len(x[1]))[:4]], "check": None}


def _change(w: _System) -> dict | None:
    by: dict[tuple[str, str, int], list[dict]] = defaultdict(list)
    for x in w.links:
        if x["kind"] in ("api", "package", "type", "event") and x["target"]["path"]:
            by[x["to"], x["target"]["path"], x["target"]["line"]].append(x)
    points = []
    for (rid, path, line), links in sorted(by.items(), key=lambda b: (-len({x["from"] for x in b[1]}), -len(b[1])))[:5]:
        users, x = sorted({w.name(y["from"]) for y in links}), links[0]
        what = clean(x["title"].replace("{}", "{…}"), 90)
        points.append(w.point(rid, {"bl": f"{what} in {w.name(rid)} is a promise to {_join(users)}. If you change it here, look there too.", "ia": f"{what} is used by {_join(users)} in {many(len(links), 'place')}. Changing its name, fields or meaning breaks them without an error in {w.name(rid)}.", "d": f"{what}: {many(len(links), 'use')} in {_join(users)}. Tests of {w.name(rid)} alone cannot notice a break, so add the new form first and remove the old one after {_join(users)} moved."}, {"path": path, "line": line}, SURE[x["level"]]))
    lost = w.made["unmatched"]
    if lost:
        u = next((u for u in lost if u["repository"] in w.repos), None)
        if u:
            points.append(w.point(u["repository"], {"bl": f"{many(len(lost), 'connection leads', 'connections lead')} out of these programs to something that is not in this project, for example “{clean(u['text'], 80)}”. Nobody can tell from here what a change does there.", "iad": f"{many(len(lost), 'outgoing connection')} without a partner in this project, for example “{clean(u['text'], 80)}” in {w.name(u['repository'])}."}, u))
    return {"key": "change", "points": points, "components": [], "journey": [], "keys": [k[0] for k in list(by)[:4]], "check": None} if points else None


def _gather(db: Session, all_: list[workspace.Member], made: dict) -> dict:
    w = _System(db, all_, made)
    if len(w.repos) < 2:
        return {"chapters": []}
    return {"chapters": [c for c in (_purpose(w), _talk(w), _request(w), _dependencies(w), _change(w)) if c]}


def answer(db: Session, project: Project, level: str) -> dict:
    """The answer of ``GET /projects/{id}/lesson``."""
    all_ = workspace.members(db, project)
    made = workspace.linked(db, project.id, all_)
    key = workspace._key(project.id, all_)
    if (x := _kept.get(key)) is None:
        x = _gather(db, all_, made | {"id": project.id})
        if workspace.known(project.id, all_) is not None:  # otherwise a repository is still being compared
            _kept.put(key, x)
    n, chapters, easy = LEVELS.index(level), [], level in ("beginner", "learner")
    for c in x["chapters"]:
        room = MOST[level] + (14 if c["key"] == "request" else 0)
        points = [{"text": p["text"][level], "path": p["path"], "line": p["line"], "certainty": p["certainty"], "repository": p["repository"]} for p in c["points"] if level in p["text"]][:room]
        parts = [{"key": p["key"], "name": p["name"], "job": p["simple"] if easy else p["said"], "why": p["simple_why"] if easy else p["why"], "path": "", "line": 1, "repository": p["repository"]} for p in c["components"]]
        words = sum(len(t.split()) for t in [*(p["text"] for p in points), *(p["job"] for p in parts), *(j["carries"] for j in c["journey"])])
        keys = list(dict.fromkeys(c["keys"]))
        chapters.append({"key": c["key"], "title": TITLES[c["key"]], "question": QUESTIONS[c["key"]][n], "minutes": max(1, round(words / 170)), "points": points, "focus": keys, "open": [], "components": parts, "journey": c["journey"], "check": c["check"]})
    return {"title": f"How {project.name} works as one system", "about": ABOUT[level], "chapters": chapters, "limits": made["limits"]}


__all__ = ["answer"]
