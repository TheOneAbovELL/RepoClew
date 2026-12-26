"""Ways to go through a repository, and what a person did there.

A path is a list of steps, and each step opens a view that exists already: a story, the technologies, a chapter of the
architecture lesson, a lesson, a tour, a flow, or what a change reaches. The reason beside a step comes from this version.

What is done is kept beside the lessons, under a key made from the subject of the step and not from ids of one version. So a
step stays done in a later version as long as its subject exists. Bookmarks are the notes that a person makes on lines.
"""

from __future__ import annotations

import hashlib
import posixpath
import re

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from ..intel.technologies import TECHNOLOGIES
from ..models import File, LessonProgress, Note, ReadingPlaces, Symbol, now
from . import architecture_lesson, learning, technologies, tours
from .graph import NotFound, RepoGraph
from .technologies import beside, clean, many, names, remembered

LAYOUT = 2  # raise it when the paths change
MOST_RECENT, MOST_BOOKMARKS = 12, 200
KINDS = ("story", "technologies", "architecture", "lesson", "tour", "flow", "change")
_FILE_OF_STYLE = re.compile(r"(^|/)(\.editorconfig|\.eslintrc(\.\w+)?|eslint\.config\.\w+|\.prettierrc(\.\w+)?|\.?ruff\.toml|\.golangci\.ya?ml|rustfmt\.toml|\.rustfmt\.toml|\.pre-commit-config\.ya?ml|\.flake8|phpcs\.xml|pint\.json|checkstyle[\w-]*\.xml|\.rubocop\.yml|\.clang-format)$")


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()[:10]


class _Path:
    def __init__(self, key: str, title: str, who: str):
        self.head = {"key": key, "title": clean(title, 160), "for": who}
        self.steps: list[dict] = []

    def add(self, key: str, title: str, why: str, kind: str, target: dict, minutes: int) -> None:
        """The same step in two paths has the same key, so it is done in both."""
        if why and not any(s["key"] == key for s in self.steps):
            self.steps.append({"key": key, "title": clean(title, 160), "why": clean(why, 400), "kind": kind, "target": target, "minutes": max(1, minutes)})


class _Maker:
    """Turns the facts of the lessons into steps."""

    def __init__(self, g: RepoGraph):
        self.g = g
        self.x = architecture_lesson.facts(g)
        self.chapters = {c["key"]: c for c in self.x["chapters"]}
        self.lessons = {x["key"]: x for x in learning.outline(g)}
        self.tours = tours._generated(g)
        self.tech = technologies.facts(g)["technologies"]
        self.main = self.x["main"]
        self.name = self.x["name"]

    def said(self, chapter: str, level: str = "learner") -> str:
        """The first statement of a chapter that names something of this repository."""
        points = [p["text"][level] for p in self.chapters.get(chapter, {}).get("points", ()) if level in p["text"] and p["path"]]
        return points[0] if points else ""

    def chapter(self, p: _Path, key: str, title: str, why: str) -> None:
        if key in self.chapters:
            p.add(f"architecture-{key}", title, why, "architecture", {"chapter": key}, 3)

    def lesson(self, p: _Path, key: str, why: str) -> None:
        if key in self.lessons:
            x = self.lessons[key]
            p.add(f"lesson-{key}", x["title"], why, "lesson", {"key": key}, x["minutes"])

    def file(self, p: _Path, path: str, title: str, why: str, minutes: int = 3) -> None:
        p.add(f"story-{_hash(path)}", title, why, "story", {"path": path}, minutes)

    def symbol(self, p: _Path, kind: str, s: dict, title: str, why: str, minutes: int = 3, **more: str) -> None:
        p.add(f"{kind}-{_hash(s['path'] + '#' + s['name'])}", title, why, kind, {"symbol_id": s["id"], "path": s["path"], **more}, minutes)

    # -- the paths ----------------------------------------------------------------------------
    def start(self) -> _Path:
        p = _Path("start", f"Understand {self.name} from zero", "For you if you have never seen this repository. You do not have to know how to program.")
        purpose = self.chapters["purpose"]["points"]
        p.add("story-repository", f"What {self.name} is", purpose[0]["text"]["beginner"] if purpose else "", "story", {}, 3)
        main = [TECHNOLOGIES[x["id"]].name for x in self.tech if x["main"]]
        p.add("technologies", "What it is built with", f"The words {names(main, 5)} appear everywhere in it. Knowing what each is for makes the rest readable." if len(main) > 1 else f"It is written in {main[0]}. Knowing what that is makes the rest readable." if main else "", "technologies", {}, 5)
        parts = self.chapters.get("parts", {}).get("components", [])
        self.chapter(p, "parts", "Its major parts", f"There {'is' if len(parts) == 1 else 'are'} {many(len(parts), 'part')}: {names([x['name'] for x in parts], 4)}. See them on the map before you open any code.")
        ideas = self.lessons.get("concepts")
        if ideas:
            self.lesson(p, "concepts", f"A few ideas come back in every program. This lesson shows them with lines from {self.name} itself.")
        self.chapter(p, "jobs", "What each part does", self._job_of(parts))
        if self.main:
            self.chapter(p, "request", architecture_lesson.WAY[self.x["nature"]], f"One example says more than a list: “{self.main['title']}” passes through {many(self.main['files'], 'file')}.")
        if "start" in self.tours:
            t = self.tours["start"]
            p.add("tour-start", t["title"], f"{many(len(t['stops']), 'stop')} in the real code, from {_stop(t['stops'][0])} to {_stop(t['stops'][-1])}.", "tour", {"id": "start"}, max(2, len(t["stops"])))
        kept = self.chapters.get("data", {}).get("components", [])
        if kept:
            self.lesson(p, "data", f"The program remembers {names([x['name'] for x in kept], 4)}. Here you see what each of them holds.")
        self.chapter(p, "failure", "When something goes wrong", self.said("failure", "beginner"))
        return p

    def _job_of(self, parts: list[dict]) -> str:
        told = [x for x in self.chapters.get("jobs", {}).get("components", parts) if "not written down" not in x["simple"]]
        return f"For example {told[0]['name']}: {told[0]['simple']}" if told else ""

    def architecture(self) -> _Path:
        p = _Path("architecture", f"See how {self.name} is put together", "For you if you can program and want to see the structure behind the files.")
        self.chapter(p, "parts", "Its major parts", self.said("parts", "intermediate"))
        self.chapter(p, "talk", "How the parts talk to each other", next((f"{j['why']} What travels: {j['carries']}." for j in self.chapters.get("talk", {}).get("journey", ())), ""))
        top = self.chapters.get("important", {}).get("components", [])
        self.chapter(p, "important", "What matters most", self.said("important", "intermediate"))
        if top:
            self.file(p, top[0]["path"], f"Read {posixpath.basename(top[0]['path'])}", f"{top[0]['why']} {top[0]['said']}")
        self.chapter(p, "data", "Where data begins and ends", self.said("data", "intermediate"))
        self.chapter(p, "dependencies", "What it depends on", self.said("dependencies", "intermediate"))
        self.chapter(p, "failure", "When something goes wrong", self.said("failure", "intermediate"))
        if risky := self.x["risky"]:
            self.symbol(p, "change", risky, f"What a change to {risky['name']} reaches", f"It is the most used piece: {many(risky['users'], 'file')} use it, and a change reaches {many(risky['direct'] + risky['transitive'], 'place')}.")
        self.lesson(p, "changes", "The repository has more than one version here, so you can see what moved last and what it affects.")
        return p

    def feature(self) -> _Path | None:
        m = self.main
        if not m:
            return None
        p = _Path("feature", f"Follow one behaviour: {m['title']}", "For you if you learn best from one complete example, from what starts it to what it leaves behind.")
        self.symbol(p, "flow", m, f"What runs after {m['name']}", f"{m['name']} in {posixpath.basename(m['path'])}, line {m['line']}, leads to {many(m['steps'] - 1, 'more step')} in {many(m['files'], 'file')}.", 4, id=m["flow"])
        self.symbol(p, "story", m, f"Understand {m['name']}", f"Everything in this path begins on line {m['line']} of {m['path']}, so it is worth reading slowly.")
        t = self.tours.get(f"flow-{m['flow']}")
        if t:
            p.add(f"tour-{_hash(m['path'] + '#' + m['name'])}", "Walk through its steps in the code", f"{t['text']} The tour has {many(len(t['stops']), 'stop')}.", "tour", {"id": t["id"]}, max(2, len(t["stops"])))
        self.chapter(p, "request", architecture_lesson.WAY[self.x["nature"]], next((f"See what is handed over on the way, such as {j['carries']}." for j in self.chapters.get("request", {}).get("journey", ()) if not j["carries"].startswith("nothing")), ""))
        self.lesson(p, "value", "One value from a request is followed through every function that touches it.")
        self.lesson(p, "request", "The same kind of request, with the checks before it and every answer that is possible.")
        self.chapter(p, "failure", "What happens when it fails", self.said("failure", "intermediate"))
        self.symbol(p, "change", m, f"What a change to {m['name']} would reach", f"Now that you know {m['name']}, see who would notice if it behaved differently.")
        return p

    def contribute(self) -> _Path:
        g, x = self.g, self.x
        p = _Path("contribute", f"Make a first change to {self.name}", "For you if you want to change something and be sure that it still works.")
        guide = next((c["path"] for c in x["commands"] if "contributing" in c["path"].lower()), "") or next((f for f in g.db.scalars(select(File.path).where(File.version_id == g.v.id, func.lower(File.path).like("%contributing.%")).order_by(func.length(File.path)).limit(5)) if not beside(f) or f.startswith("docs/")), "")
        for path in dict.fromkeys([guide, *(c["path"] for c in x["commands"])]):
            mine = [c for c in x["commands"] if c["path"] == path]
            if path:
                self.file(p, path, f"Set it up with {posixpath.basename(path)}", f"It names {many(len(mine), 'command')} to type, such as “{mine[0]['command']}” on line {mine[0]['line']}." if mine else "It says what the project expects from people who want to change it.")
        tools = [t for t in self.tech if TECHNOLOGIES[t["id"]].group == "build" and t["where"]]
        if tools:
            t = max(tools, key=lambda t: (" names " in t["role"], len(t["role"])))
            p.add(f"technologies-{t['id']}", f"How it is built: {TECHNOLOGIES[t['id']].name}", t["role"], "technologies", {"id": t["id"]}, 2)
        style = sorted((f for f in g.db.scalars(select(File.path).where(File.version_id == g.v.id).order_by(func.length(File.path)).limit(4000)) if _FILE_OF_STYLE.search(f) and not beside(f)), key=lambda f: (f.count("/"), "editorconfig" in f, f))
        if style:
            self.file(p, style[0], "How code should look here", f"{names(style, 3)} {'settles' if len(style) == 1 else 'settle'} rules that a tool can check, so nobody has to remember them.", 2)
        test = next((t for t in self.tech if TECHNOLOGIES[t["id"]].group == "test" and t["where"]), None)
        if test:
            p.add(f"technologies-{test['id']}", f"How it is tested: {TECHNOLOGIES[test['id']].name}", test["role"], "technologies", {"id": test["id"]}, 2)
        self.chapter(p, "change", "How to change it safely", self.said("change", "learner"))
        safe = x["safe"]
        if safe:
            uses = f"{many(safe['direct'], 'place')} {'uses' if safe['direct'] == 1 else 'use'} it directly" if safe["direct"] else "nothing else uses it directly"
            self.symbol(p, "story", safe, f"Understand {safe['name']}, a small place to begin", f"It is small and {uses}." + (f" Its job: {safe['says']}" if safe["says"] else ""))
            if safe["tests"]:
                self.file(p, safe["tests"][0], f"Read its test in {posixpath.basename(safe['tests'][0])}", f"This test calls {safe['name']}. Run it before your change, change something small, and run it again.")
            self.symbol(p, "change", safe, f"See what a change to {safe['name']} reaches", f"The index sees {many(safe['direct'] + safe['transitive'], 'place')} that {'relies' if safe['direct'] + safe['transitive'] == 1 else 'rely'} on it. Look at them before you decide.")
        return p

    def frameworks(self) -> _Path | None:
        chosen = [t for t in self.tech if t["main"] and TECHNOLOGIES[t["id"]].group not in ("language", "database", "cache") and t["where"]][:5]
        if not chosen:
            return None
        called = [TECHNOLOGIES[t["id"]].name for t in chosen]
        p = _Path("frameworks", f"Learn {names(called, 3)} where they are used" if len(called) > 1 else f"Learn {called[0]} where it is used", "For you if you can program but do not know the frameworks of this project.")
        code = {f.path for f in self.g.db.scalars(select(File).where(File.version_id == self.g.v.id, File.path.in_({w["path"] for t in chosen for w in t["where"]}), File.parsed.is_(True)))}
        for t, name in zip(chosen, called, strict=True):
            p.add(f"technologies-{t['id']}", f"What {name} is", t["role"], "technologies", {"id": t["id"]}, 2)
            seen = {s["target"].get("path") for s in p.steps}
            at = next((w for w in t["where"] if w["path"] in code and w["path"] not in seen and not technologies.is_manifest(w["path"])), None)
            if at:
                self.file(p, at["path"], f"See {name} at work in {posixpath.basename(at['path'])}", f"Line {at['line']} brings it in: {at['text']}" if at["text"] else f"It is used from line {at['line']} on.")
        return p


def _stop(stop: dict) -> str:
    return posixpath.basename(stop["path"]) or stop["title"]


def _gather(g: RepoGraph) -> dict:
    m = _Maker(g)
    made = [m.start(), m.architecture(), m.feature(), m.contribute(), m.frameworks()]
    return {"paths": [p.head | {"steps": p.steps} for p in made if p is not None and len(p.steps) >= 2]}


def facts_layout() -> int:
    return LAYOUT * 1000 + architecture_lesson.LAYOUT * 100 + technologies.LAYOUT


def paths(g: RepoGraph) -> list[dict]:
    return remembered(g, "learning-paths", facts_layout(), _gather)["paths"]


# ---- what a person did --------------------------------------------------------------------------------
def _row(key: str) -> str:
    """The name under which a step is kept. A lesson has one already, so finishing it there finishes it here."""
    return key.removeprefix("lesson-") if key.startswith("lesson-") else f"step:{key}"


def _bookmark(n: Note) -> dict:
    return {"id": n.id, "title": (n.text.strip().splitlines() or [n.snippet or n.path])[0][:160], "path": n.path, "line": n.start_line, "end": n.end_line}


def answer(g: RepoGraph, user_id: str) -> dict:
    found = paths(g)
    rows = {_row(s["key"]) for p in found for s in p["steps"]}
    done = set(g.db.scalars(select(LessonProgress.lesson).where(LessonProgress.user_id == user_id, LessonProgress.repository_id == g.repo.id, LessonProgress.done.is_(True), LessonProgress.lesson.in_(rows))))
    marks = g.db.scalars(select(Note).where(Note.repository_id == g.repo.id, Note.user_id == user_id).order_by(Note.created_at.desc(), Note.id).limit(MOST_BOOKMARKS)).all()
    recent = _recent(g, user_id)
    return {"paths": [p | {"steps": [s | {"done": _row(s["key"]) in done} for s in p["steps"]]} for p in found], "bookmarks": [_bookmark(n) for n in marks], "recent": recent, "resume": recent[0] if recent else None}


def finish(g: RepoGraph, user_id: str, key: str, done: bool) -> dict:
    if not any(s["key"] == key for p in paths(g) for s in p["steps"]):
        raise NotFound("There is no such step for this version.")
    for again in (True, False):
        row = g.db.get(LessonProgress, (user_id, g.repo.id, _row(key)))
        if row is None:
            row = LessonProgress(user_id=user_id, repository_id=g.repo.id, lesson=_row(key), answers={}, done=done)
            g.db.add(row)
        row.done = done
        try:
            g.db.commit()
            break
        except IntegrityError:  # a second click arrived first
            g.db.rollback()
            if not again:
                raise
    return {"key": key, "done": done}


def add_bookmark(g: RepoGraph, user_id: str, title: str, path: str, line: int, end: int) -> dict:
    f = g.file(path)
    last = max(1, f.lines)
    line = min(line, last)
    n = Note(user_id=user_id, repository_id=g.repo.id, path=f.path, start_line=line, end_line=min(max(line, end), last), text=title, snippet=g.lines(f, line, line).strip()[:400])
    g.db.add(n)
    g.db.commit()
    return _bookmark(n)


def remove_bookmark(g: RepoGraph, user_id: str, bookmark: str) -> None:
    if not g.db.execute(delete(Note).where(Note.id == bookmark, Note.repository_id == g.repo.id, Note.user_id == user_id)).rowcount:
        raise NotFound("Bookmark not found.")
    g.db.commit()


# ---- where a person was ----------------------------------------------------------------------------------
def _symbol_of(target: dict) -> int | None:
    """The id of a function in a target: ids belong to one version."""
    if isinstance(target.get("symbol_id"), int):
        return target["symbol_id"]
    m = re.fullmatch(r"(?:flow-)?s(\d{1,18})", str(target.get("id", "")))
    return int(m[1]) if m else None


def visit(g: RepoGraph, user_id: str, title: str, kind: str, target: dict) -> dict:
    """Remember a place. The same place moves to the front instead of standing in the list twice."""
    place = {"title": title, "kind": kind, "target": target, "at": now().isoformat(), "version": g.v.id}
    sid = _symbol_of(target)
    if sid is not None:
        s = g.symbol(sid)
        place |= {"name": s.name, "in": g.file_by_id(s.file_id).path}
    for again in (True, False):
        row = g.db.get(ReadingPlaces, (user_id, g.repo.id))
        if row is None:
            row = ReadingPlaces(user_id=user_id, repository_id=g.repo.id, places=[])
            g.db.add(row)
        row.places = [place, *(p for p in row.places if (p["kind"], p["target"]) != (kind, target))][:MOST_RECENT]
        try:
            g.db.commit()
            break
        except IntegrityError:
            g.db.rollback()
            if not again:
                raise
    return {k: place[k] for k in ("title", "kind", "target", "at")}


def _recent(g: RepoGraph, user_id: str) -> list[dict]:
    """The places that still exist in this version, with the ids that they have now."""
    row = g.db.get(ReadingPlaces, (user_id, g.repo.id))
    if row is None:
        return []
    files = {p["target"]["path"] for p in row.places if isinstance(p["target"].get("path"), str) and p["target"]["path"]}
    here = set(g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.path.in_(files)))) if files else set()
    out = []
    for p in row.places:
        target = dict(p["target"])
        if target.get("path") and target["path"] not in here and not g.files_under(str(target["path"]).strip("/"), 1):
            continue
        old = _symbol_of(target)
        if old is not None and p["version"] != g.v.id:
            s = g.db.scalar(select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.name == p["name"], File.path == p["in"]).order_by(Symbol.id).limit(1))
            if s is None:
                continue
            target |= ({"symbol_id": s.id} if "symbol_id" in target else {}) | ({"id": re.sub(r"s\d+$", f"s{s.id}", str(target["id"]))} if re.fullmatch(r"(?:flow-)?s\d+", str(target.get("id", ""))) else {})
        out.append({"title": p["title"], "kind": p["kind"], "target": target, "at": p["at"]})
    return out


__all__ = ["KINDS", "add_bookmark", "answer", "finish", "paths", "remove_bookmark", "visit"]
