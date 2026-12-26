"""A lesson about the architecture of one version, to be read beside the map.

First the facts are gathered: parts, links, one behaviour from end to end, stored data, errors, tests. That is slow, happens once
and is stored beside the version. Then a level chooses from them and says them in its own words. A chapter without facts is left
out, and what the source does not show is said to be unknown.
"""

from __future__ import annotations

import posixpath
import random
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterable

from sqlalchemy import func, or_, select

from ..intel.hierarchy import Node
from ..intel.languages import BY_ID
from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..intel.overview import ASIDE, CODE_GROUPS
from ..intel.technologies import LEVELS, TECHNOLOGIES
from ..models import Endpoint, File, Relationship, Symbol
from . import flows, isolated, technologies, tours
from . import history as histories
from . import map as maps
from .graph import RepoGraph, how_sure, plain
from .technologies import beside, clean, many, names, remembered

LAYOUT = 3  # raise it when the stored facts change
MAX_PARTS, MAX_JOURNEY, MOST_FOCUS = 8, 12, 5
FAIL_SECONDS = 6.0
KIND_RANK = {"requests": 0, "publishes": 1, "queries": 2, "calls": 3, "renders": 4, "inherits": 5, "implements": 5, "handles": 5, "references": 6, "imports": 7}
SCREEN = {"tsx", "jsx", "vue", "svelte", "html"}
EVENTS = {"onclick": "a click", "click": "a click", "onsubmit": "a form that is sent", "submit": "a form that is sent", "onchange": "a change in a field", "change": "a change in a field", "oninput": "typing", "input": "typing", "onkeydown": "a key", "onkeyup": "a key", "onpress": "a tap"}
PROGRAM = CODE_GROUPS - {"Scripting"}
_MADE = re.compile(r"^(Defines |Answers web requests|Automated tests|Part of the automated|Configuration values|Documentation|Styles for|A web page|Marks this folder|Names the |Lists the |Settings |Instructions for|Describes the containers|Named shortcuts|The terms|Files that git|The environment)")
_STOPS = re.compile(r"\b(raise|throw|abort|sendStatus|halt)\b|\b(status|code)\D{0,12}(401|403|4\d\d)\b|\.Abort")
_GENERAL = {"new", "build", "default", "create", "get", "set", "run", "from", "push", "pop", "call", "__init__", "__call__", "__construct", "constructor", "init", "add", "load", "save", "open", "close", "start", "stop", "handle", "execute", "render", "parse", "write", "read", "find", "update", "delete", "stats", "name", "path"}
_RECEIVES = re.compile(r"^(wsgi_app|asgi_app|ServeHTTP|get_response|get_response_async)$")
_HANDLES = re.compile(r"^(handle|dispatch|handle_request)$")
SOLD = {"payments", "AI", "cloud", "email", "monitoring"}  # kinds of outside services that a company offers
_COMMAND = re.compile(r"^(?:\$|>|PS>|%)?\s*((?:sudo |\./|\.\\)?(?:npm|npx|pnpm|yarn|pip3?|python3?|uv|poetry|pipenv|tox|pytest|cargo|rustup|go|make|mvn|mvnw|gradle|gradlew|docker|docker-compose|composer|php|bundle|gem|rails|rake|dotnet|flutter|dart|swift|cmake|git clone|kubectl|terraform)(?:\.cmd|\.bat)?\s+\S.*)$")


# ---- facts ------------------------------------------------------------------------------------------
def documented(summary: str) -> str:
    """The description of a file when somebody wrote it, and nothing when it was put together from names."""
    summary = re.sub(r"\s*[~=*#^\-]{4,}\s*", ". ", summary or "").strip(". ")  # a line that only underlines a title
    return "" if not summary or _MADE.match(summary) else tours._sentences(plain(summary), 1)


def filled_pages(g: RepoGraph) -> bool:
    """Whether the program itself keeps pages with gaps that its server fills in."""
    rows = g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(False), File.language.in_(("html", "vue", "svelte")), or_(File.path.like("%views/%"), File.path.like("%templates/%"))).limit(500))
    return any(not beside(p) for p in rows)


def nature(g: RepoGraph) -> str:
    """What kind of thing the repository is: web | service | interface | library | command | infrastructure | texts."""
    ov, tech = g.v.overview, technologies.facts(g)
    entries = [e for e in ov.get("entry_points", []) if not beside(e["file"])]
    kinds = {e["kind"] for e in entries}
    counts = ov.get("counts", {})
    own = counts.get("endpoints", 0) - counts.get("example_endpoints", 0)
    if set(tech["itself"]) - {"docker"}:
        return "library"
    if own:
        return "web" if "interface" in kinds or filled_pages(g) or any(x["id"] in ("react", "vue", "angular", "svelte", "nextjs", "nuxt") and x["files"] for x in tech["technologies"]) else "service"
    if any(x["id"] in ("flutter", "react-native") and x["main"] for x in tech["technologies"]) or "interface" in kinds:
        return "interface"
    said = ov.get("structure", "")
    if "a program you run directly" in said:
        return "command"
    if "a library that other code imports" in said:
        return "library"
    roles = ov.get("roles", {})
    return "infrastructure" if roles.get("infrastructure") else "texts" if not counts.get("functions") else "library"


class _World:
    """What several chapters need."""

    def __init__(self, g: RepoGraph):
        self.g, self.ov = g, g.v.overview
        self.d = maps.data_of(g)
        self.tree = self.d.tree
        self.nature = nature(g)
        self.files = {r.id: r for r in g.db.execute(select(File.id, File.path, File.language, File.lines, File.is_test, File.importance, File.summary, File.note).where(File.version_id == g.v.id))}
        self.program = {i for i, f in self.files.items() if f.lines and not f.is_test and not beside(f.path) and f.note not in technologies.SET_ASIDE and f.language in BY_ID and BY_ID[f.language].group in PROGRAM and self.d.layer(i) not in ASIDE}
        self.endpoints: dict[int, list] = defaultdict(list)
        for e in () if self.nature == "library" else g.db.execute(select(Endpoint.id, Endpoint.method, Endpoint.path, Endpoint.file_id, Endpoint.line, Endpoint.symbol_id, Endpoint.confidence).where(Endpoint.version_id == g.v.id).order_by(Endpoint.line).limit(20_000)):
            if e.file_id in self.program:
                self.endpoints[e.file_id].append(e)
        self.models: dict[int, list[Symbol]] = defaultdict(list)
        every = [m for m in g.models() if m.file_id in self.program]
        for m in [m for m in every if m.kind != "table"] or every:
            self.models[m.file_id].append(m)
        self._behaviour: dict[int, dict | None] = {}
        self._spent = 0.0
        self.tables: dict[int, list[Symbol]] = defaultdict(list)  # SQL that repeats what the code describes
        for m in every:
            if m.kind == "table" and m.file_id not in self.models:
                self.tables[m.file_id].append(m)
        self.services: dict[int, list[str]] = defaultdict(list)
        proven = {TECHNOLOGIES[x["id"]].name: x["imported"] or x["set_up"] for x in technologies.facts(g)["technologies"]}
        for x in self.ov.get("external", []):
            for p in x["files"] if proven.get(x["name"], True) else ():  # the driver of a database can be there for a format only
                if self.d.ids.get(p) in self.program:
                    self.services[self.d.ids[p]].append(x["name"])
        rows = g.db.execute(select(Relationship.dst_symbol_id, Relationship.src_file_id, func.count()).where(Relationship.version_id == g.v.id, Relationship.dst_symbol_id.is_not(None), Relationship.kind.in_(("calls", "references", "renders", "inherits", "implements", "queries", "requests")), Relationship.confidence >= flows.SURE_ENOUGH)
                            .group_by(Relationship.dst_symbol_id, Relationship.src_file_id))
        self.users: dict[int, set[int]] = defaultdict(set)  # symbol -> files of the program that use it
        for sid, fid, _ in rows:
            if fid in self.program:
                self.users[sid].add(fid)
        self.used: dict[int, set[int]] = defaultdict(set)  # file -> other files of the program that need it
        for a, b, k in zip(self.d.src, self.d.dst, self.d.kind, strict=True):
            if a in self.program and b in self.program and maps.KINDS[k] in maps.NEEDS:
                self.used[b].add(a)
        self.catalogue = flows.catalogue(g)
        self.main = self._main_flow()
        self._told: dict[int, list[Symbol]] | None = None
        guessed = g.db.execute(select(Symbol.file_id, Symbol.summary).where(Symbol.version_id == g.v.id, Symbol.parent_id.is_(None), Symbol.summary_source != "documentation", Symbol.summary != "").limit(100_000))
        self.guessed = {(i, text) for i, text in guessed}  # a file with one function takes over its description, also when that was read from the name

    def _main_flow(self) -> dict | None:
        """The behaviour that the lesson follows. For a library, one that begins with a call from another program."""
        c = self.catalogue
        if self.nature == "library":
            near = [i for i, f in enumerate(c.flows) if not f.start.beside and f.start.kind == "function" and len(f.steps) >= 3]
            if near:
                known = self.g.load(c.flows[i].start.root for i in near[:200])
                first = next((i for rx in (_RECEIVES, _HANDLES) for i in near[:200] if (s := known.get(c.flows[i].start.root)) is not None and rx.match(s.name) and "command" not in self.g.file_by_id(s.file_id).path and "management" not in self.g.file_by_id(s.file_id).path), near[0])
                return flows.show(self.g, c, [first])[0]
        if self.nature == "command":
            begin = next((i for i, f in enumerate(c.flows) if not f.start.beside and f.start.kind in ("start", "command") and len(f.steps) >= 3), None)
            if begin is not None:
                return flows.show(self.g, c, [begin])[0]
        return tours._main_flow(self.g, c)

    # -- what functions do -----------------------------------------------------------
    def roots(self) -> list[int]:
        """Where the main behaviours start, the one that the lesson follows first."""
        first = [self.main["steps"][0]["id"]] if self.main and self.main["steps"][0]["id"] else []
        return list(dict.fromkeys([*first, *(f.start.root for f in self.catalogue.flows if f.start.root > 0 and not f.start.beside)]))[:8]

    def behaviour(self, sid: int) -> dict | None:
        """Effects and errors of one function. None when the time for all of them is used up."""
        from . import behaviour

        if sid not in self._behaviour:
            began = time.monotonic()
            try:
                self._behaviour[sid] = behaviour.behaviour(self.g, self.g.symbol(sid)) if self._spent < FAIL_SECONDS else None
            except isolated.Busy:
                self._behaviour[sid] = None
            self._spent += time.monotonic() - began
        return self._behaviour[sid]

    # -- the map ---------------------------------------------------------------------
    def leaf(self, path: str) -> str:
        fid = self.d.ids.get(path)
        return self.tree.leaf[fid].key if fid in self.tree.leaf else ""

    def box(self, paths: Iterable[str]) -> Node | None:
        """The smallest box that holds all of these files."""
        chains = [self.tree.leaf[self.d.ids[p]].chain()[::-1] for p in paths if self.d.ids.get(p) in self.tree.leaf]
        if not chains:
            return None
        best = None
        for level in zip(*chains, strict=False):
            if any(n is not level[0] for n in level):
                break
            best = level[0]
        return best if best is not self.tree.root else None

    def visible(self, opened: Iterable[str]) -> set[str]:
        """The keys that the map shows when these boxes are open. The same rules as ``map.view``, without its relationships."""
        root, room = self.tree.root, maps.BUDGET - maps.SERVICES
        wanted = {n for k in opened if (at := self.tree.by_key.get(k)) is not None for n in at.chain() if n is not root}
        if len(root.children) == 1 and root.children[0].kind != "file":
            wanted.add(root.children[0])
        shown: dict[Node, None] = dict.fromkeys(root.children[:room])
        for n in sorted(wanted, key=lambda n: (len(n.chain()), n.key)):
            if n in shown and n.kind != "file" and len(n.children) <= room - len(shown):
                shown.update(dict.fromkeys(n.children))
        return {n.key for n in shown} | {f"outside:{x['name']}" for x in sorted(self.ov.get("external", []), key=lambda s: (-len(s["files"]), s["name"]))[:maps.SERVICES] if any(self.d.ids.get(p) in self.program for p in x["files"])}

    def view(self, keys: Iterable[str]) -> tuple[list[str], list[str]]:
        """(focus, open): the boxes to look at, and what has to be open so that the map shows them."""
        keys = [k for k in dict.fromkeys(keys) if k]
        above = [n for k in keys if (at := self.tree.by_key.get(k)) is not None for n in at.chain()[1:] if n is not self.tree.root]
        opened = [n.key for n in sorted(dict.fromkeys(above), key=lambda n: (len(n.chain()), n.key))]
        shown = self.visible(opened)
        return [k for k in keys if k in shown], opened

    # -- words -----------------------------------------------------------------------
    def about(self, i: int) -> str:
        """What somebody wrote about a file. Empty when nobody did."""
        said = self.files[i].summary
        return "" if (i, said) in self.guessed else clean(documented(said), 220)

    def declared(self, folder: str) -> tuple[str, str, int]:
        """(description, file, line) from the manifest of a package."""
        for base in ("package.json", "Cargo.toml", "pyproject.toml", "composer.json", "pubspec.yaml", "pom.xml"):
            fid = self.d.ids.get(f"{folder}/{base}" if folder else base)
            if fid is None or self.files[fid].lines > 5000:
                continue
            for n, line in enumerate(self.g.source(self.g.file_by_id(fid)).decode("utf-8", "replace").splitlines(), 1):
                if m := re.match(r"""\s*(?:"description"\s*:|description\s*[=:]|<description>)\s*["']*([^"<]{12,400})""", line):
                    return clean(tours._sentences(m[1], 1), 240), self.path(fid), n
        return "", "", 0

    def called(self, s: Symbol) -> str:
        """The name of a function, with its type where the name alone says nothing."""
        if s.parent_id and s.name.lower() in _GENERAL and (owner := self.g.load([s.parent_id]).get(s.parent_id)) is not None:
            return owner.name if s.kind == "constructor" or s.name in ("__init__", "__construct") else f"{owner.name}.{s.name}"
        return s.name

    def described(self, ids: Iterable[int]) -> list[Symbol]:
        """Functions and types of these files that somebody described, those that most files use first."""
        if self._told is None:
            self._told = defaultdict(list)
            q = select(Symbol).where(Symbol.version_id == self.g.v.id, Symbol.summary_source == "documentation", Symbol.kind.in_(FUNCTION_KINDS | TYPE_KINDS), Symbol.name.not_like(r"\_%", escape="\\")).order_by(Symbol.file_id, Symbol.start_line).limit(20_000)
            for s in self.g.db.scalars(q):
                if s.file_id in self.program and len(self._told[s.file_id]) < 60 and tours._says({"summary": plain(s.summary), "summary_source": "documentation"}):
                    self._told[s.file_id].append(s)
        found = [s for i in ids for s in self._told.get(i, ())]
        return sorted(found, key=lambda s: (-len(self.users.get(s.id, ())), s.kind not in FUNCTION_KINDS, s.file_id, s.start_line))

    def says(self, s: Symbol) -> str:
        if s.summary_source != "documentation":
            return ""
        text = clean(tours._sentences(plain(s.summary), 1), 220)
        m = re.match(rf"(?:(?:A|An|The) )?{re.escape(s.name)}(?:\(\))? (?:(?:is|are) (?=an? |the ))?(\S.{{8,}})$", text, re.I)  # Go descriptions begin with the name itself
        return m[1][:1].upper() + m[1][1:] if m else text

    def path(self, i: int) -> str:
        return self.files[i].path


def _point(text: str | dict[str, str], path: str = "", line: int = 1, certainty: str = "verified") -> dict:
    """``text`` for every level, or by the first letters of the levels: {"bl": "...", "iad": "..."}."""
    said = {level: text for level in LEVELS} if isinstance(text, str) else {level: t for letters, t in text.items() for level in LEVELS if level[0] in letters and t}
    return {"text": {k: clean(v, 900) for k, v in said.items()}, "path": path, "line": max(1, line), "certainty": certainty}


def _check(seed: str, question: str, right: str, wrong: Iterable[str], because: str, path: str, line: int = 1) -> dict:
    """One question. Every wrong option has to be wrong for certain, so the caller chooses them from the index."""
    wrong = [w for w in dict.fromkeys(clean(w, 120) for w in wrong) if w and w != clean(right, 120)]
    if not wrong or not right:
        return {}
    rng = random.Random(seed)  # noqa: S311 - only shuffles the options
    options = [clean(right, 120), *rng.sample(wrong[:12], min(3, len(wrong[:12])))]
    rng.shuffle(options)
    return {"question": clean(question, 300), "options": options, "answer": options.index(clean(right, 120)), "because": clean(because, 400), "path": path, "line": max(1, line)}


# ---- the parts ---------------------------------------------------------------------------------------
def _inside(w: _World, n: Node) -> list[int]:
    return sorted((leaf.file for leaf in n.leaves() if leaf.file in w.program), key=lambda i: (-w.files[i].importance, w.path(i)))


def _parts(w: _World) -> list[Node]:
    """The few boxes that hold the program. Where one holds nearly everything, what is inside it."""
    now = [n for n in w.tree.root.children if _inside(w, n)]
    for _ in range(20):
        size = {n: len(_inside(w, n)) for n in now}
        total = sum(size.values()) or 1
        big = max(now, key=lambda n: size[n], default=None)
        if big is None or len(now) >= 3 and size[big] < 0.8 * total or big.kind == "file":
            break
        kids = [k for k in big.children if _inside(w, k)]
        if not kids or len(now) >= 2 and size[big] < 0.6 * total:
            break
        at = now.index(big)
        now = [*now[:at], *kids, *now[at + 1:]]
    weight = {n: sum(w.files[i].importance for i in _inside(w, n)) for n in now}
    chosen = sorted(now, key=lambda n: -weight[n])[:MAX_PARTS]
    order = {"Interface": 0, "API": 1, "Feature": 2, "Logic": 3, "Other": 4, "Data": 5, "Infrastructure": 6}
    return sorted(chosen, key=lambda n: (order.get(_layer(w, n), 4), -weight[n]))


def _layer(w: _World, n: Node) -> str:
    votes: Counter = Counter()
    for i in _inside(w, n):
        votes["API" if w.endpoints.get(i) else "Data" if w.models.get(i) else w.d.layer(i)] += 1
    return min(votes, key=lambda x: (-votes[x], x)) if votes else ""


def _label(w: _World, n: Node) -> str:
    deep = n.path.split("/")
    return n.label if n.kind in ("package", "group") else "/".join(deep[-2:]) if len(deep) > 4 else n.path or n.label


def _job(w: _World, n: Node) -> dict:
    """What a part does, said from what its files contain, with the line that shows it."""
    ids = _inside(w, n)
    first = w.path(ids[0])
    found = {"key": n.key, "name": clean(_label(w, n), 100), "files": len(ids), "lines": sum(w.files[i].lines for i in ids if w.files[i].language not in ("css", "scss")), "layer": _layer(w, n), "path": first, "line": 1, "said": "", "simple": ""}
    eps = [e for i in ids for e in w.endpoints.get(i, ())]
    models = [m for i in ids for m in w.models.get(i, ())]
    services = list(dict.fromkeys(s for i in ids for s in w.services.get(i, ())))
    own = next((d for i in ids if posixpath.basename(w.path(i)) in ("__init__.py", "mod.rs", "lib.rs", "doc.go", "package-info.java", "index.ts") and posixpath.dirname(w.path(i)) in (n.path, f"{n.path}/src") and (d := w.about(i))), "") if n.kind != "file" else w.about(ids[0])
    parts, simple = [], []
    declared, at, line = w.declared(n.path) if n.kind == "package" else ("", "", 0)
    if declared:
        own = declared
        found |= {"path": at, "line": line}
    if own:
        parts.append(own)
        simple.append(own)
    if eps:
        addresses = list(dict.fromkeys(f"{e.method} {clean(e.path, 70)}" for e in eps))
        parts.append(f"It answers {many(len(addresses), 'address', 'addresses')}, such as {addresses[0]}." if len(addresses) > 1 else f"It answers {addresses[0]}.")
        simple.append(f"It receives requests from outside and answers them. One of them is {addresses[0]}.")
        found |= {"path": w.path(eps[0].file_id), "line": eps[0].line}
    asks = _asks(w, set(ids))
    if asks:
        parts.append(f"It sends requests to other parts, such as {clean(asks[0][0], 80)}.")
        simple.append("It asks another part for data and passes data on to it.")
        found |= {} if eps else {"path": asks[0][1], "line": asks[0][2]}
    if models:
        said = names([m.name for m in models], 4)
        parts.append(f"It describes {many(len({m.name for m in models}), 'kind')} of stored data: {said}.")
        simple.append(f"It says what is remembered after the program stops: {said}.")
        found |= {} if eps else {"path": w.path(models[0].file_id), "line": models[0].start_line}
    if tables := [m for i in ids for m in w.tables.get(i, ())]:
        said = names([m.name for m in tables], 4)
        parts.append(f"It creates {many(len(tables), 'table')} in the database: {said}.")
        simple.append(f"It lists the tables in which data is kept: {said}.")
        found |= {} if eps or models else {"path": w.path(tables[0].file_id), "line": tables[0].start_line}
    if all(w.files[i].language in ("css", "scss") for i in ids):
        simple.append("It says how the pages look: colours, sizes and distances.")
        parts.append("Styles for the pages.")
    elif any(w.files[i].language in SCREEN for i in ids):
        simple.insert(1 if own else 0, "It draws what people see on the screen.")
        if len(parts) < 2:
            parts.insert(0, "It draws what people see on the screen.")
    if services:
        parts.append(f"It talks to {names(services)}, outside this repository.")
        simple.append(f"It talks to {names(services)}, outside this program.")
    if not own and len(parts) < 2:
        about = [f"{posixpath.basename(w.path(i))}: {d[:1].lower() + d[1:] if d[1:2].islower() else d}" for i in (ids[:3] if w.about(ids[0]) else ()) if (d := w.about(i))][:2] if n.kind != "file" else []
        told = [s for s in w.described(ids) if s.file_id not in w.endpoints and s not in models][:2]
        if about:
            parts.append(" ".join(about))
            simple.append(about[0])
        elif told:
            parts.append(" ".join(f"{w.called(s)}: {w.says(s)}" for s in told))
            simple.append(f"One piece of it: {_job_first(w, told[0])}.")
            found |= {} if len(parts) > 1 else {"path": w.path(told[0].file_id), "line": told[0].start_line}
    if not parts and any(e["kind"] == "library" and e["file"] in {w.path(i) for i in ids} for e in w.ov.get("entry_points", [])):
        parts.append("Other programs load this file, and it passes on the names that they may use.")
        simple.append(parts[-1])
    begin = next((e for e in w.ov.get("entry_points", []) if e["file"] in {w.path(i) for i in ids}), None)
    if not parts and begin:
        parts.append(f"A start of the program is here, in {posixpath.basename(begin['file'])}: {tours._lower(tours._sentences(begin['why'], 1))}")
        simple.append(f"The program is started from here ({posixpath.basename(begin['file'])}).")
        found |= {"path": begin["file"], "line": begin["line"]}
    if not parts:
        tops = w.g.symbols_in(w.g.file_by_id(ids[0]), Symbol.parent_id.is_(None), Symbol.kind.in_(FUNCTION_KINDS | TYPE_KINDS), limit=4)
        parts.append(f"No description was found. {posixpath.basename(first)} defines {names([s.name for s in tops])}." if tops else "What it is for is not written down, and it defines no functions or types.")
        simple.append(parts[-1])
    found |= {"first": clean(simple[0], 300), "said": clean(" ".join(parts), 420), "simple": clean(" ".join(simple[:2]), 380)}
    return found


def _asks(w: _World, ids: set[int]) -> list[tuple[str, str, int]]:
    if not hasattr(w, "_requests"):
        w._requests = w.g.db.execute(select(Relationship.src_file_id, Relationship.dst_file_id, Relationship.label, Relationship.line, Relationship.dst_symbol_id, Relationship.confidence).where(Relationship.version_id == w.g.v.id, Relationship.kind == "requests").order_by(Relationship.confidence.desc(), Relationship.id).limit(3000)).all()
    return [(r.label, w.path(r.src_file_id), r.line) for r in w._requests if r.src_file_id in ids and r.dst_file_id not in ids]


def _links(w: _World, parts: list[Node]) -> list[dict]:
    """For each pair of parts, the relationship that says most about why one needs the other."""
    home = {i: n for n in parts for i in _inside(w, n)}
    total: Counter = Counter()
    sure: Counter = Counter()
    best: dict[tuple[Node, Node], list[tuple]] = defaultdict(list)
    for a, b, k, conf, n, row in zip(w.d.src, w.d.dst, w.d.kind, w.d.conf, w.d.count, w.d.row, strict=True):
        u, v = home.get(a), home.get(b)
        kind = maps.KINDS[k]
        if u is None or v is None or u is v or kind not in KIND_RANK:
            continue
        total[(u, v)] += n
        sure[(u, v)] += n if conf >= 0.95 else 0
        best[(u, v)].append((KIND_RANK[kind], conf < flows.SURE_ENOUGH, -w.files[b].importance, row))
    chosen = {pair: [x[-1] for x in sorted(rows)[:12]] for pair, rows in best.items()}
    rows = {r.id: r for r in w.g.db.scalars(select(Relationship).where(Relationship.version_id == w.g.v.id, Relationship.id.in_([i for x in chosen.values() for i in x])))} if chosen else {}
    known = w.g.load(i for r in rows.values() for i in (r.src_symbol_id, r.dst_symbol_id))
    out = []
    for (u, v), ids in chosen.items():
        r = min((rows[i] for i in ids if i in rows), key=lambda r: (KIND_RANK.get(r.kind, 9), known.get(r.dst_symbol_id) is None, known[r.dst_symbol_id].name.startswith("_") if r.dst_symbol_id in known else True, known[r.dst_symbol_id].summary_source != "documentation" if r.dst_symbol_id in known else True, -len(w.users.get(r.dst_symbol_id, ())), r.id), default=None)
        if r is not None:
            out.append({"from": u, "to": v, "row": r, "target": known.get(r.dst_symbol_id), "source": known.get(r.src_symbol_id), "total": total[(u, v)], "sure": sure[(u, v)]})
    return sorted(out, key=lambda x: (KIND_RANK.get(x["row"].kind, 9), -x["total"], x["from"].key, x["to"].key))


# ---- what travels ---------------------------------------------------------------------------------------
def _params(s: Symbol) -> list[str]:
    flat = [x for p in s.params or [] for x in (re.findall(r"[\w$]+(?=\s*[,}:=]|\s*$)", str(p)) if str(p).startswith("{") else [str(p)])]  # ({ lines, onOrdered }) names two values
    return [p for p in (re.sub(r"^[*&$@.]+", "", p) for p in flat) if p and p not in ("self", "cls", "this", "_", "receiver", "&self", "&mut self", "mut self")]


def _given(s: Symbol) -> str:
    """What a call hands over, by the names that the function gives to it."""
    got = _params(s)
    return f"the values {names(got, 5)}" if len(got) > 1 else f"the value {got[0]}" if got else ""


def _back(g: RepoGraph, s: Symbol) -> str:
    """What a function without parameters gives back, when its declaration or its last words show it."""
    if s.kind not in FUNCTION_KINDS:
        return ""
    typed = re.search(r"(?:->|\)\s*:)\s*([\w.\[\]<>|:&, ]{2,80})", s.signature or "")
    if typed and not re.match(r"(?i)\s*(none|void|unit|never|promise<void>|[a-z])\s*$", typed[1].strip(" :,")):
        return f"nothing goes in; back comes {typed[1].strip(' :,')}"
    if s.end_line - s.start_line > 80:
        return ""
    found = re.findall(r"^\s*(?:yield|return)\s+([A-Za-z_][\w.]*)\s*;?\s*$", g.lines(g.file_by_id(s.file_id), s.start_line, s.end_line), re.M)
    found = [x for x in found if x.lower() not in ("none", "null", "nil", "true", "false", "undefined")]
    return f"nothing goes in; back comes {found[-1]}" if found else ""


def _job_first(w: _World, s: Symbol) -> str:
    """For people who do not know the names yet: what it does, then what it is called."""
    says = tours._lower(w.says(s)).rstrip(".")
    return f"{says} ({w.called(s)})" if says else f"{w.called(s)}, which the source does not describe"


def _by(w: _World, s: Symbol) -> str:
    return f"the code with this job: {_job_first(w, s)}" if w.says(s) else f"{w.called(s)} in {posixpath.basename(w.path(s.file_id))}"


def _shown_or_given(g: RepoGraph, kind: str, s: Symbol) -> str:
    got = _params(s)
    return (f"what {s.name} should show" + (f": {names(got, 5)}" if got else "")) if kind == "renders" else _given(s) or _back(g, s)


def _record(s: Symbol) -> str:
    fields = [str(x.get("name", "")) for x in (s.meta or {}).get("fields", [])]
    return f"a record of {s.name}" + (f" with {names(fields, 5)}" if fields else "")


def _fields(w: _World, endpoint_id: int | None) -> tuple[list[dict], list[dict]]:
    """(fields that a request to this address holds, fields of a normal answer)."""
    from . import contracts

    rows = [e for e in w.g.endpoints_of() if e.id == endpoint_id][:1] if endpoint_id else []
    try:
        x = contracts.of_endpoints(w.g, rows).get(endpoint_id) if rows else None
    except isolated.Busy:
        x = None
    if not x:
        return [], []
    return x["request"]["fields"], [f for f in x["answer"]["fields"] if f["when"] != "error" and f["source"] != "framework"]


def _carries(w: _World, r: Relationship, s: Symbol | None) -> str:
    if r.kind == "requests":
        e = next((e for e in w.endpoints.get(r.dst_file_id, ()) if e.symbol_id == r.dst_symbol_id and f"{e.method} {e.path}" == r.label), None)
        sent, back = _fields(w, e.id if e else None)
        out = f"a request to {clean(r.label, 80)}" + (f" with {names([f['name'] for f in sent], 5)}" if sent else "")
        return out + (f"; back comes {names([f['name'] for f in back], 5)}" if back else "")
    if r.kind == "publishes":
        return f"the message {clean(r.label, 80)}" if r.label else f"a task for {s.name}" if s is not None else "a message whose name is not known"
    if r.kind == "queries" and s is not None:
        return _record(s)
    if r.kind in ("renders", "calls") and s is not None:
        return _shown_or_given(w.g, r.kind, s)
    if r.kind == "imports" or s is None:
        return "nothing yet: importing only makes the code of the other part usable"
    return f"no value: {s.name} is used as a description of data or abilities" if s.kind in TYPE_KINDS else ""


def _why_link(w: _World, x: dict) -> str:
    r, s, who = x["row"], x["target"], x["source"]
    here = f"{posixpath.basename(w.path(r.src_file_id))}, line {r.line or 1}"
    does = w.says(s) if s is not None else ""
    name = w.called(who) if who is not None else posixpath.basename(w.path(r.src_file_id))
    if r.kind == "requests":
        return f"{name} asks for {clean(r.label, 80)} over the network ({here})." + (f" {s.name} answers: {does}" if does else "")
    if r.kind == "queries" and s is not None:
        return f"{name} {({'reads': 'reads', 'writes': 'saves'}).get(r.label, 'uses')} {s.name} ({here})." + (f" {s.name}: {does}" if does else "")
    if r.kind == "imports" or s is None:
        return f"The import stands in {here}. No single call was found that says more."
    verb = {"calls": "calls", "renders": "shows", "publishes": "hands work to", "inherits": "builds on", "implements": "implements"}.get(r.kind, "uses")
    return f"{name} {verb} {w.called(s)} ({here})." + (f" {w.called(s)}: {does}" if does else " The source does not describe it, so the reason is not known.")


# ---- chapters ---------------------------------------------------------------------------------------------
def _purpose(w: _World) -> dict:
    ov, g = w.ov, w.g
    name, counts = ov.get("name", ""), ov.get("counts", {})
    points = []
    if ov.get("about") and ov.get("about_source"):
        about = clean(tours._sentences(ov["about"]), 320)
        points.append(_point(about, ov["about_source"], ov.get("about_line", 1)))
    entry = next((e for e in ov.get("entry_points", []) if not beside(e["file"]) and (e["kind"] == "library") == (w.nature == "library")), None) or next(iter(ov.get("entry_points", [])), None)
    eps = [e for x in w.endpoints.values() for e in x]
    screen = "pages that the server fills in and sends" if filled_pages(g) and not any(e["kind"] == "interface" for e in ov.get("entry_points", [])) else "an interface that runs in the browser"
    use = {"web": "People use it through pages in a browser. " + ("A program on a server prepares each page and sends it." if filled_pages(g) and not any(e["kind"] == "interface" for e in ov.get("entry_points", [])) else "The pages ask a program on a server, and the server answers."), "service": "Other programs use it by sending requests to its addresses. It waits, answers, and waits again.",
           "interface": "People use it through what it shows on a screen.", "library": "It is not used by itself. Another program loads it and calls its functions.",
           "command": "A person starts it by typing its name in a terminal. It does its work and ends.", "infrastructure": "It is not a program that people use. It describes how other programs are built, started or connected.", "texts": "It holds text or settings and no program."}[w.nature]
    exact = {"web": f"A server with {many(len(eps), 'address', 'addresses')} and {screen}.", "service": f"A server program with {many(len(eps), 'address', 'addresses')} and no interface of its own.", "interface": "An interface program. No web address that it answers itself was found.",
             "library": "A library: its public functions and types are its interface, so their names and parameters are a promise to others.", "command": "A command line program with a start of its own.", "infrastructure": "Infrastructure and configuration: what counts are the files and not a running process.", "texts": "No functions were found."}[w.nature]
    place = (w.path(eps[0].file_id), eps[0].line) if eps and w.nature in ("web", "service") else (entry["file"], entry["line"]) if entry else (ov.get("about_source", ""), ov.get("about_line", 1))
    points.append(_point({"bl": use, "iad": exact}, *place))
    kept = sorted((m for x in w.models.values() for m in x), key=lambda m: m.id)
    if len({m.name for m in kept}) > 1:  # a README often tells how to build a program and not what it is about
        said = names(list(dict.fromkeys(m.name for m in kept)), 7)
        points.append(_point({"b": f"What a program remembers shows what it is about. This one remembers {said}.", "li": f"Its subject shows in what it stores: {said}."}, w.path(kept[0].file_id), kept[0].start_line, "inferred"))
    if entry:
        why = tours._lower(tours._sentences(entry["why"], 1))
        points.append(_point({"b": f"Other programs reach it through one file, {entry['file']}." if entry["kind"] == "library" else f"A program has to begin somewhere. This one begins in {entry['file']}.", "liad": f"{'The way in' if entry['kind'] == 'library' else 'The start'} is {entry['file']}, line {entry['line']}: {why}"}, entry["file"], entry["line"]))
    program, tests = len(w.program), counts.get("tests", 0)
    tech = [x for x in technologies.facts(g)["technologies"] if x["main"]]
    if tech:
        first = tech[0]["where"][0] if tech[0]["where"] else {"path": "", "line": 1}
        built = names([TECHNOLOGIES[x["id"]].name for x in tech], 6)
        points.append(_point({"b": f"It is built with {built}. The page about technologies explains each of them in plain words.", "li": f"It is built mainly with {built}."}, first["path"], first["line"]))
    points.append(_point({"b": f"You do not have to read all {many(counts.get('files', 0), 'file')}. The program itself is in {program:,} of them; the rest are {'tests, ' if tests else ''}settings, texts and helpers.", "li": f"{program:,} of {many(counts.get('files', 0), 'file')} hold the program itself, and {many(tests, 'test file')} {'checks' if tests == 1 else 'check'} it." if tests else f"{program:,} of {many(counts.get('files', 0), 'file')} hold the program itself. No tests were found."}))
    for o in ov.get("observations", []):
        if o["kind"] in ("pattern", "layering") and o["evidence"]:
            points.append(_point({"ad": o["text"]}, o["evidence"][0]["path"], o["evidence"][0]["line"], o["certainty"]))
    coverage = ov.get("coverage", {})
    left = coverage.get("files", 0) - coverage.get("analysed", 0)
    bad = counts.get("parse_errors", 0)
    points.append(_point({"d": f"What this lesson rests on: {counts.get('relationships', 0):,} relationships read from the source, without running it." + (f" {many(left, 'file')} {'was' if left == 1 else 'were'} not analysed." if left else " Every file was analysed.") + (f" {many(bad, 'file')} {'has' if bad == 1 else 'have'} places that the parser did not understand." if bad else "") + " The reason why something was decided is known only where a text says so."}))
    answers = {"web": "Through pages in a browser", "service": "By sending requests to its addresses", "interface": "Through what it shows on a screen", "library": "By loading it into another program and calling it", "command": "By typing a command in a terminal", "infrastructure": "Not directly: it describes how other programs run", "texts": "By reading it"}
    wrong = [v for k, v in answers.items() if k not in (w.nature, "texts") and not {k, w.nature} <= {"web", "service", "interface"} and not {k, w.nature} <= {"library", "command"}]
    check = _check(f"{name}:purpose", f"How is {name} used?", answers[w.nature], wrong, f"{exact} The place that shows it is {place[0]}, line {place[1]}." if place[0] else exact, *place)
    return {"key": "purpose", "points": points, "keys": [w.leaf(ov["about_source"]) if ov.get("about_source") else "", w.leaf(entry["file"]) if entry else ""], "check": check}


def _component(j: dict, simple_why: str, why: str, path: str = "", line: int = 0) -> dict:
    return {"key": j["key"], "name": j["name"], "simple": j["simple"], "said": j["said"], "simple_why": clean(simple_why, 300), "why": clean(why, 300), "path": path or j["path"], "line": line or j["line"]}


def _whole(w: _World, parts: list[Node], jobs: list[dict], links: list[dict]) -> dict:
    total = sum(j["lines"] for j in jobs) or 1
    seen = {i for n in parts for i in _inside(w, n)}
    rest = len(w.program - seen)
    big = max(jobs, key=lambda j: j["lines"])
    around = next(({"key": n.key, "name": _label(w, n)} for n in parts[0].chain()[1:] if n is not w.tree.root), None) if len(parts) > 1 and len({n.parent for n in parts}) == 1 else None
    points = [_point({"b": f"Think of the program as {many(len(parts), 'part')} that work together. Each part is a folder or a file with a job of its own. For now it is enough to know their names.", "l": f"The program has {many(len(parts), 'main part')}: {names([j['name'] for j in jobs], 8)}.", "iad": f"{many(len(parts), 'part')} hold the program" + (f", all below {around['name']}" if around else "") + f". The largest is {big['name']} with {big['lines']:,} of {total:,} lines."}, big["path"])]
    if rest:
        points.append(_point({"liad": f"{many(rest, 'more file')} of the program {'lies' if rest == 1 else 'lie'} outside these parts. They are left out here because fewer other files depend on them."}))
    into = Counter(x["to"].key for x in links)
    out = Counter(x["from"].key for x in links)
    base = [j["name"] for j in jobs if into[j["key"]] and not out[j["key"]]]
    top = [j["name"] for j in jobs if out[j["key"]] and not into[j["key"]]]
    if base:
        points.append(_point({"bl": f"A good place to begin is {base[0]}: other parts need it, and it needs none of them.", "iad": f"{names(base)} {'needs' if len(base) == 1 else 'need'} no other part and can be read alone."}, next(j["path"] for j in jobs if j["name"] == base[0])))
    if top:
        points.append(_point({"iad": f"No other part needs {names(top)}, so a change there stays there as far as the index can see."}, next(j["path"] for j in jobs if j["name"] == top[0])))
    for o in w.ov.get("observations", []):
        if o["kind"] in ("cycle", "violation"):
            points.append(_point({"ad": o["text"]}, o["evidence"][0]["path"], o["evidence"][0]["line"], o["certainty"]))
    parts_of = [_component(j | {"simple": j["first"]}, f"It holds {max(1, round(100 * j['lines'] / total))} of every 100 lines of the program.", f"{many(j['files'], 'file')}, {many(j['lines'], 'line')}.") for j in jobs]
    small = min(jobs, key=lambda j: j["lines"])
    check = _check(f"{w.g.v.id}:parts", "Which of these parts holds the most lines of code?", big["name"], [j["name"] for j in jobs if j["lines"] < big["lines"]], f"{big['name']} has {big['lines']:,} lines; {small['name']}, the smallest, has {small['lines']:,}.", big["path"]) if len(jobs) > 1 else {}
    return {"key": "parts", "points": points, "components": parts_of, "keys": [j["key"] for j in jobs], "check": check}


def _jobs(w: _World, parts: list[Node], jobs: list[dict], links: list[dict]) -> dict:
    """One level below the parts, where the work is done."""
    chosen = parts
    if len(parts) < 6:
        empty = {i for i in w.program if not w.d.symbols.get(i) and not w.endpoints.get(i) and not any(e["file"] == w.path(i) for e in w.ov.get("entry_points", []))}
        inner = list(parts)
        for _ in range(12):  # open the largest box until there is enough to tell apart
            room = [n for n in inner if n.kind != "file" and len([c for c in n.children if _inside(w, c)]) >= 1 and len(_inside(w, n)) > 3]
            big = max(room, key=lambda n: (len(_inside(w, n)), n.key), default=None)
            if big is None or len(inner) >= 6 and len(_inside(w, big)) < 0.4 * len(w.program):
                break
            at = inner.index(big)
            inner[at:at + 1] = [c for c in big.children if set(_inside(w, c)) - empty]
        weight = {n: sum(w.files[i].importance for i in _inside(w, n)) for n in inner}
        keep = set(sorted(inner, key=lambda n: -weight[n])[:MAX_PARTS])
        if len(keep) > len(parts):
            chosen = [n for n in inner if n in keep]
            jobs, links = [_job(w, n) for n in chosen], _links(w, chosen)
    needs: dict[str, dict] = {}
    for x in links:
        old = needs.get(x["to"].key)
        if old is None or (KIND_RANK.get(x["row"].kind, 9), -x["total"]) < (KIND_RANK.get(old["row"].kind, 9), -old["total"]):
            needs[x["to"].key] = x
    entries = {e["file"] for e in w.ov.get("entry_points", [])}
    parts_of = []
    for n, j in zip(chosen, jobs, strict=True):
        x = needs.get(n.key)
        if x is not None:
            who = clean(_label(w, x["from"]), 80)
            others = len({y["from"].key for y in links if y["to"] is n}) - 1
            more = f" and {many(others, 'other part')}" if others > 0 else ""
            parts_of.append(_component(j, f"{who}{more} could not work without {j['name']}.", f"{who}{more} {'need' if more else 'needs'} it. {_why_link(w, x)}", w.path(x["row"].src_file_id), x["row"].line))
        elif any(w.path(i) in entries for i in _inside(w, n)):
            parts_of.append(_component(j, "The program begins here.", "It holds a start of the program, so nothing else has to call it."))
        elif any(w.endpoints.get(i) for i in _inside(w, n)):
            parts_of.append(_component(j, "It is reached from outside.", "It is reached by requests from outside, so no other part has to call it."))
        else:
            parts_of.append(_component(j, "What uses it could not be seen.", "No other part was found that uses it. A framework or a tool may load it by its name, or it may be unused."))
    lead = max(jobs, key=lambda j: len(j["said"]))
    points = [_point({"b": "Read each job as an answer to one question: what would be missing if this part were gone?", "l": "Each part below has a job and a reason to exist. The reason is the strongest use of it that was found.", "iad": f"Jobs are taken from descriptions, addresses, stored data and calls. The reason names the relationship that says most, for example for {lead['name']}."}, lead["path"], lead["line"])]
    known = Counter(j["layer"] for j in jobs)
    layers = [x for x in ("Interface", "API", "Feature", "Logic", "Data", "Infrastructure") if known[x]]
    if len(layers) > 1:
        points.append(_point({"iad": f"By what they contain they belong to {len(layers)} layers: {names(layers, 6)}. Layers are recognised from content and folder names."}, certainty="inferred"))
    ids = {n.key: _inside(w, n) for n in chosen}
    ask, taken = {}, Counter(s.name for n in chosen for s in w.described(ids[n.key]))
    for n, j in zip(chosen, jobs, strict=True):
        s = next((s for s in w.described(ids[n.key]) if s.kind in FUNCTION_KINDS and taken[s.name] == 1 and 20 < len(w.says(s)) < 160 and w.says(s)[:-1] not in j["said"]), None)
        if s is not None and (not ask or len(w.users.get(s.id, ())) > ask["n"]):
            ask = {"n": len(w.users.get(s.id, ())), "s": s, "j": j}
    check = _check(f"{w.g.v.id}:jobs", f"In which part would you look for the code that does this? “{w.says(ask['s'])}”", ask["j"]["name"], [j["name"] for j in jobs if j is not ask["j"]], f"That is how {ask['s'].name} is described in {w.path(ask['s'].file_id)}, line {ask['s'].start_line}.", w.path(ask["s"].file_id), ask["s"].start_line) if ask else {}
    return {"key": "jobs", "points": points, "components": parts_of, "keys": [j["key"] for j in jobs], "check": check, "links": links, "chosen": chosen, "jobs": jobs}


def _talk(w: _World, chosen: list[Node], jobs: list[dict], links: list[dict]) -> dict | None:
    telling = [x for x in links if x["row"].kind != "imports" or x["target"] is not None]
    links = telling if len(telling) >= 3 else links  # that a file is loaded says little beside real uses
    if not links:
        return None
    journey = [{"from": x["from"].key, "to": x["to"].key, "carries": clean(_carries(w, x["row"], x["target"]), 260), "why": clean(_why_link(w, x), 320), "path": w.path(x["row"].src_file_id), "line": x["row"].line or 1, "certainty": how_sure(x["row"].confidence)} for x in links]
    said = {j["carries"] for j in journey} - {""}
    real = [j for j in journey if j["carries"] and not j["carries"].startswith(("nothing yet", "no value"))]
    journey = (real if len(real) >= 2 or not said else [j for j in journey if j["carries"]])[:MAX_JOURNEY]
    kinds = Counter(x["row"].kind for x in links)
    asked = next((x for x in links if x["row"].kind == "requests"), None)
    points = []
    if asked is not None:
        points.append(_point({"b": f"{_label(w, asked['from'])} and {_label(w, asked['to'])} run on different computers, or at least as different programs. They talk by request and answer, like two people writing letters.", "l": "Parts that run separately talk over the network: one sends a request to an address, the other answers.", "iad": f"{many(kinds['requests'], 'pair')} of parts {'talks' if kinds['requests'] == 1 else 'talk'} over HTTP. Requests are matched to addresses by method and path, so these links are inferred."}, w.path(asked["row"].src_file_id), asked["row"].line, how_sure(asked["row"].confidence)))
    called = next((x for x in links if x["row"].kind == "calls" and x["target"] is not None and x["target"].kind in FUNCTION_KINDS and w.says(x["target"])), None) or next((x for x in links if x["row"].kind in ("calls", "renders", "queries") and x["target"] is not None), None)
    if called is not None:
        points.append(_point({"b": "Inside one program it is simpler: one part asks another to do something and gets the result back. " + ("" if called["row"].kind != "queries" and not w.says(called["target"]) else f"An example: {_job_first(w, called['target'])}." if called["row"].kind != "queries" else f"An example is looking up or saving a record ({called['target'].name})." if called["target"] is not None else ""), "l": f"Inside one program, parts call each other's functions directly. {_why_link(w, called)}", "iad": f"Inside one process the parts use direct calls. {_why_link(w, called)}"}, w.path(called["row"].src_file_id), called["row"].line, how_sure(called["row"].confidence)))
    later = next((x for x in links if x["row"].kind == "publishes"), None)
    if later is not None:
        points.append(_point({"bl": "Some work is only put aside and done later, so nobody waits for it.", "iad": f"Work is handed over by message: {_carries(w, later['row'], later['target'])}. The sender does not see the result."}, w.path(later["row"].src_file_id), later["row"].line, how_sure(later["row"].confidence)))
    both = [(x, y) for x in links for y in links if x["from"] is y["to"] and x["to"] is y["from"] and x["from"].key < x["to"].key]
    if both:
        x, y = both[0]
        points.append(_point({"iad": f"{_label(w, x['from'])} and {_label(w, x['to'])} need each other. Neither can be changed or tested without looking at the other." + (f" {many(len(both) - 1, 'more pair')} of parts {'does' if len(both) == 2 else 'do'} the same." if len(both) > 1 else "")}, w.path(y["row"].src_file_id), y["row"].line, "verified" if x["sure"] and y["sure"] else "inferred"))
    total, sure = sum(x["total"] for x in links), sum(x["sure"] for x in links)
    points.append(_point({"ad": f"{total:,} relationships connect these parts, and {sure:,} of them are proven. The others rest on reasoning such as a matching name or address, and calls through dynamic code can be missing."}))
    strong = [x for x in links if x["sure"] or x["row"].kind == "requests"]
    check = {}
    for x in strong:
        mine = {y["to"].key for y in links if y["from"] is x["from"]}
        wrong = [_label(w, n) for n in chosen if n.key not in mine and n is not x["from"]]
        if wrong:
            check = _check(f"{w.g.v.id}:talk", f"Which of these parts does {_label(w, x['from'])} need?", _label(w, x["to"]), wrong, _why_link(w, x), w.path(x["row"].src_file_id), x["row"].line)
            break
    return {"key": "talk", "points": points, "journey": journey, "keys": [k for j in journey for k in (j["from"], j["to"])], "check": check}


def _request(w: _World) -> dict | None:
    """One behaviour from what starts it to its answer."""
    f, g = w.main, w.g
    if f is None or not f["steps"][0]["id"]:
        return None
    root = g.symbol(f["steps"][0]["id"])
    flow = g.flow(root, depth=3, limit=25)
    steps = _telling(w, f, {x["symbol"].get("id") for x in flow["guards"]})
    known = g.load(s["id"] for s in f["steps"])
    by_number = {s["step"]: s for s in f["steps"]}
    ends = {"web": "request", "service": "request"}.get(w.nature, "call")
    said, keys, journey = [], [], []
    address = f["addresses"][0] if f["addresses"] else None
    e = next((e for e in w.endpoints.get(root.file_id, ()) if e.symbol_id == root.id), None)
    sent, back = _fields(w, e.id) if e else ([], [])

    def way(a: str, b: str, carries: str, why: str, path: str, line: int, certainty: str) -> None:
        keys.extend((w.leaf(a), w.leaf(b)))
        if a != b and carries:
            journey.append({"from": w.leaf(a), "to": w.leaf(b), "carries": clean(carries, 260), "why": clean(why, 320), "path": path, "line": max(1, line), "certainty": certainty})

    before = [u for u in flow["upstream"] if u["symbol"]]
    for a, b in zip(before, before[1:], strict=False):
        way(a["symbol"]["path"], b["symbol"]["path"], _shown_or_given(g, a["kind"], g.symbol(b["symbol"]["id"])), f"{a['symbol']['name']} leads to {b['symbol']['name']}.", a["at"], a["line"], a["certainty"])
    if before:
        first, last = before[0], before[-1]
        click = next((u for u in before if u["provenance"].startswith("event handler")), None)
        if click is not None:
            said.append(_point({"bl": f"It begins with a person. A part of the page waits for {EVENTS.get(click['label'].lower(), click['label'] or 'an action')} ({click['symbol']['name']}).", "iad": f"{click['label'] or 'An event'} in {click['symbol']['name']} starts it, {click['at']}, line {click['line']}."}, click["at"], click["line"], click["certainty"]))
        if last["kind"] == "requests":
            way(last["at"], w.path(root.file_id), (f"JSON with {names([x['name'] for x in sent], 6)}" if sent else f"a request to {last['label']}"), f"The page cannot reach stored data itself, so {last['symbol']['name']} asks the server: {clean(last['label'], 80)}.", last["at"], last["line"], last["certainty"])
            said.append(_point({"bl": "The page then sends a message to the server" + (f". Inside are {names([x['name'] for x in sent], 5)}" if sent else "") + f" (sent by {last['symbol']['name']} to {clean(last['label'], 80)}).", "iad": f"{last['symbol']['name']} sends {clean(last['label'], 80)}" + (f" with {names([x['name'] for x in sent], 6)}." if sent else ".")}, last["at"], last["line"], last["certainty"]))
        elif first is last or last["kind"] != "requests":
            way(last["at"], w.path(root.file_id), _shown_or_given(g, last["kind"], root), f"{last['symbol']['name']} calls {root.name}.", last["at"], last["line"], last["certainty"])
    elif address:
        said.append(_point({"bl": f"It begins outside: a browser or another program sends a message to the address {address['path']}" + (f", with {names([x['name'] for x in sent], 5)} inside." if sent else "."), "iad": f"{address['method']} {address['path']} arrives" + (f" with {names([x['name'] for x in sent], 6)}." if sent else ".")}, f["path"], f["line"], f["certainty"]))
    else:
        begin = {"command": "It begins when a person types the name of the program in a terminal and presses the Enter key.", "library": "It begins in another program, which calls a function of this one."}.get(w.nature, "")
        said.append(_point({"bl": begin or tours._arrives(f), "iad": tours._arrives(f)}, f["path"], f["line"], f["certainty"]))
    for x in flow["guards"][:3]:
        said.append(_point({"bl": (f"Before the real work, this happens: {tours._lower(tours._sentences(x['text'], 1)).rstrip('.')} ({x['name']})." if x["symbol"].get("summary") else f"Before the real work, a check or preparation runs ({x['name']}).") + (" It can stop the request here." if x["symbol"].get("id") and _STOPS.search(g.lines(g.file(x["symbol"]["path"]), x["symbol"]["start"], x["symbol"]["end"])) else " This happens for every such request."), "iad": f"{x['name']} runs before the handler ({x['how']})."}, x["path"], x["line"], x["certainty"]))
    says = w.says(root)
    said.append(_point({"bl": f"Now the function that is responsible takes over. Its job: {_job_first(w, root)}." if says else f"Now the function that is responsible takes over ({w.called(root)}). The source does not describe its job.", "iad": f"{root.name} handles it." + (f" {says}" if says else "")}, w.path(root.file_id), root.start_line))
    where = root.file_id
    guards = {x["symbol"].get("id") for x in flow["guards"]}
    for s in steps:
        if s["step"] == 1:
            continue
        before_it, to = by_number[s["from"]], known.get(s["id"])
        if to is None or to.id in guards and s["does"] != "data":
            continue
        why = w.says(to)
        if _is_error(to):
            said.append(_point({"bl": f"Here it can go wrong. {why or 'Something is not as expected.'} Then the work stops at this step (reported as {to.name}).", "iad": f"Here it can go wrong: {before_it['name']} can stop and raise {to.name}." + (f" {why}" if why else "")}, s["at"], s["at_line"], s["certainty"]))
            continue
        if s["does"] == "data":
            verb = {"reads": "looks up", "writes": "saves"}.get(s["label"], "uses")
            passive = {"reads": "looked up", "writes": "saved"}.get(s["label"], "used")
            said.append(_point({"bl": f"In the stored data, a record is {passive}" + (f": {tours._lower(why).rstrip('.')} ({to.name})." if why else f" ({to.name})."), "iad": f"{before_it['name']} {s['label'] or 'uses'} {to.name} ({s['how']})."}, s["at"], s["at_line"], s["certainty"]))
            way(s["at"], w.path(to.file_id), _record(to), f"{before_it['name']} {verb} {to.name} here." + (f" {to.name}: {why}" if why else ""), s["at"], s["at_line"], s["certainty"])
        else:
            outside = w.services.get(to.file_id, [])
            said.append(_point({"bl": (f"Next step: {_job_first(w, to)}." if why else f"Next, another function helps ({to.name}). What it is for is not written down.") + (f" For that the program talks to {names(outside)}." if outside else ""), "iad": f"{before_it['name']} calls {to.name}." + (f" {why}" if why else "") + (f" It leaves the system here, towards {names(outside)}." if outside else "")}, s["at"], s["at_line"], s["certainty"]))
            way(s["at"], w.path(to.file_id), _shown_or_given(g, "calls", to) if s["does"] != "request" else f"a request to {s['label']}", why or f"{before_it['name']} needs its result. Why it is a function of its own is not written down.", s["at"], s["at_line"], s["certainty"])
        where = to.file_id
    normal = next((x for x in flow["response"] if x["kind"] == "returned" or x["kind"] == "sent" and not x["when"]), None)
    if normal is not None:
        inside = names([x["name"] for x in back], 5) if back else ""
        said.append(_point({"bl": "At the end an answer goes back the same way" + (f". It holds {inside}." if inside else "."), "iad": f"The answer is {clean(re.sub(r'^Returns ', '', normal['text']), 140)}" + (f", status {normal['status']}." if normal["status"] else ".")}, w.path(root.file_id), normal["line"], normal["certainty"]))
        if before and before[-1]["kind"] == "requests":
            way(w.path(root.file_id), before[-1]["at"], f"JSON with {inside}" if inside else "the answer; its fields are not known", f"{before[-1]['symbol']['name']} waits for it.", w.path(root.file_id), normal["line"], normal["certainty"])
    order = _order_of_effects(w, f, known)
    if order:
        said.append(_point({"ad": order[0]}, order[1], order[2]))
    else:
        more = f", and {many(f['more'], 'more call')} {'is' if f['more'] == 1 else 'are'} not listed" if f["more"] else ""
        said.append(_point({"d": f"{many(f['length'], 'step')} were found{more}. Conditions can skip steps: the order is that of the source and not of a run."}, f["path"], f["line"]))
    middle = [s for s in f["steps"] if s["from"] == 1 and s["does"] == "call" and s["id"] not in guards and s["how"] != "passed as a value"]
    check = {}
    text = g.lines(g.file_by_id(root.file_id), root.start_line, root.end_line)
    others = [x.name for x in g.load(f2.start.root for f2 in w.catalogue.flows[:60] if f2.start.root > 0).values() if x.name != root.name and not re.search(rf"\b{re.escape(x.name)}\b", text)] + [s["name"] for s in f["steps"] if s["from"] > 1 and s["does"] == "call" and not re.search(rf"\b{re.escape(s['name'])}\b", text)]
    if flow["guards"] and flow["guards"][0]["certainty"] == "verified":
        x = flow["guards"][0]
        check = _check(f"{g.v.id}:request", f"What runs before {root.name}?", x["name"], [n for n in others if n not in {y["name"] for y in flow["guards"]}], f"{x['name']} is asked for on line {x['line']} of {x['path']}, and the framework runs it first.", x["path"], x["line"])
    if not check and middle:
        s = middle[0]
        check = _check(f"{g.v.id}:request", f"Which of these does {root.name} call itself?", s["name"], others, f"The call stands on line {s['at_line']} of {s['at']}.", s["at"], s["at_line"])
    del where
    return {"key": "request", "points": said, "journey": journey[:MAX_JOURNEY], "keys": keys, "check": check, "ends": ends, "name": f["name"]}


def _is_error(s: Symbol) -> bool:
    return s.kind in TYPE_KINDS and bool(re.search(r"(Error|Exception|Throwable)\b", " ".join(map(str, [s.name, *(s.bases or [])]))))


def _telling(w: _World, f: dict, guards: set) -> list[dict]:
    """The steps that carry the story: what is saved, what leaves the system, and the work directly below the start."""
    aside, below = set(), Counter(s["from"] for s in f["steps"])
    known = w.g.load(s["id"] for s in f["steps"])
    for s in f["steps"]:
        if s["id"] in guards or s["from"] in aside:
            aside.add(s["step"])
    rest = [s for s in f["steps"][1:] if s["step"] not in aside and s["id"] in known]
    telling = [s for s in rest if s["does"] not in ("call", "passed") or _is_error(known[s["id"]]) or w.services.get(known[s["id"]].file_id) or not tours._small(s, known[s["id"]])]
    rest = telling if len(telling) >= 3 else rest  # getters and the like say little
    work = max((s for s in rest if s["does"] == "call"), key=lambda s: (below[s["step"]], -s["step"]), default=None)

    def rank(s: dict) -> tuple:
        leaves = bool(w.services.get(known[s["id"]].file_id)) and s["does"] != "data"
        described = known[s["id"]].summary_source == "documentation"
        first = 0 if s["does"] in ("request", "event") or s["does"] == "data" and "writes" in s["label"] or leaves else 1 if s is work else 2 if s["from"] == 1 else 3 if work and s["from"] == work["step"] else 4
        return first, not described, s["step"]

    errors = [s for s in rest if _is_error(known[s["id"]])]
    chosen = sorted((s for s in rest if s not in errors), key=rank)[:9]
    chosen += [s for s in errors if s["from"] in {x["step"] for x in chosen}][:2]
    return sorted(chosen, key=lambda s: s["step"])


def _order_of_effects(w: _World, f: dict, known: dict[int, Symbol]) -> tuple[str, str, int] | None:
    """Something outside that happens before data is saved in the same function: a database cannot take that back."""
    for a in f["steps"]:
        s = known.get(a["id"])
        if a["does"] != "call" or s is None or not w.services.get(s.file_id):
            continue
        saved = max((b for b in f["steps"] if b["from"] == a["from"] and b["does"] == "data" and "writes" in b["label"] and b["at_line"] > a["at_line"]), key=lambda b: (b["certainty"] == "verified", b["at_line"]), default=None)
        if saved is not None:
            text = f"The order matters here: {a['name']} reaches {names(w.services[s.file_id])} on line {a['at_line']} of {a['at']}, and {saved['name']} is saved only on line {saved['at_line']}. If saving fails, what happened outside is not taken back by the database. Whether other code repairs that was not looked for."
            return text, a["at"], a["at_line"]
    return None


def _data(w: _World) -> dict | None:
    """Where data comes in, where it is kept, and where it leaves."""
    g = w.g
    models = [m for x in w.models.values() for m in x]
    points, parts, keys, check = [], [], [], {}
    eps = [e for i in sorted(w.endpoints, key=lambda i: -w.files[i].importance) for e in w.endpoints[i]]
    post = next((e for e in eps if w.main and w.main["steps"][0]["id"] == e.symbol_id), None) or next((e for e in eps if e.method in ("POST", "PUT", "PATCH")), None)
    if post is not None:
        sent, back = _fields(w, post.id)
        where = clean(f"{post.method} {post.path}", 90)
        if sent:
            x = sent[0]
            points.append(_point({"bl": f"Data is born outside. With {where}, someone sends {names([y['name'] for y in sent], 6)}.", "iad": f"{where} takes {names([y['name'] + (' (optional)' if not y['required'] else '') for y in sent], 6)}. None of these values can be trusted before a check."}, x["path"] or w.path(post.file_id), x["line"] or post.line))
        else:
            points.append(_point({"bliad": f"Data comes in through requests such as {where}. Which fields it holds could not be read from the source."}, w.path(post.file_id), post.line, "inferred"))
        if back:
            points.append(_point({"bl": f"This goes back to whoever asked: {names([y['name'] for y in back], 6)}.", "iad": f"Its answer exposes {names([y['name'] for y in back], 6)}."}, back[0]["path"] or w.path(post.file_id), back[0]["line"] or post.line, back[0]["certainty"]))
    if models:
        ids = {m.id: m for m in models}
        rows = g.db.execute(select(Relationship.src_symbol_id, Relationship.dst_symbol_id, Relationship.label, Relationship.line, Relationship.src_file_id, Relationship.confidence).where(Relationship.version_id == g.v.id, Relationship.kind == "queries", Relationship.dst_symbol_id.in_(list(ids)[:900])).order_by(Relationship.confidence.desc(), Relationship.id).limit(5000)).all()
        rows = [r for r in rows if r.src_file_id in w.program and r.src_symbol_id]
        who = g.load(r.src_symbol_id for r in rows)
        rank = Counter(r.dst_symbol_id for r in rows)
        g.load_files(m.file_id for m in models)
        touched: dict[str, dict] = {}  # a field that is set on a loaded record is a change as well, and no relationship says so
        for b in filter(None, map(w.behaviour, w.roots())):
            for x in b["effects"]:
                if x["kind"] == "database" and (hit := re.match(r"Changes (?:[\w.]+, a field of a stored )?(\w+)", x["text"])) and x["path"]:
                    touched.setdefault(hit[1], x)
        for m in sorted(models, key=lambda m: (-rank[m.id], m.id))[:6]:
            writes = [r for r in rows if r.dst_symbol_id == m.id and r.label == "writes" and r.src_symbol_id in who]
            reads = [r for r in rows if r.dst_symbol_id == m.id and r.label == "reads" and r.src_symbol_id in who]
            fields = [str(x["name"]) for x in (m.meta or {}).get("fields", [])]
            told, also = w.says(m), touched.get(m.name)
            changed = f"{posixpath.basename(also['path'])}, line {also['line']}, changes {m.name}" if also and not writes else ""
            simple = f"{told} " if told else ""
            parts.append({"key": w.leaf(w.path(m.file_id)), "name": m.name, "simple": clean(simple + (f"It remembers {names(fields, 4)}." if fields else "It names no fields of its own."), 300), "said": clean(simple + (f"Fields: {names(fields, 8)}." if fields else "It names no fields of its own."), 400),
                          "simple_why": f"{m.name} is saved by {_by(w, who[writes[0].src_symbol_id])}." if writes else f"{changed}." if changed else f"{m.name} is looked up by {_by(w, who[reads[0].src_symbol_id])}." if reads else f"Nothing was found that saves {m.name} or looks it up.",
                          "why": clean((f"Written by {names([who[r.src_symbol_id].name for r in writes], 3)}" if writes else f"{changed[:1].upper() + changed[1:]}" if changed else f"No code was found that writes {m.name}") + (f", read by {names([who[r.src_symbol_id].name for r in reads], 3)}." if reads else ", and none that reads it." if not writes and not changed else f", and no code was found that reads {m.name}."), 300), "path": w.path(m.file_id), "line": m.start_line})
        points.append(_point({"b": f"Everything the program should still know tomorrow has to be stored. Here that is {names([m.name for m in models], 6)}.", "l": f"{many(len({m.name for m in models}), 'kind')} of data outlive the program: {names([m.name for m in models], 6)}. Each is described by a class or a table.", "iad": f"{many(len({m.name for m in models}), 'stored type')}: {names([m.name for m in models], 8)}."}, w.path(models[0].file_id), models[0].start_line))
        silent = [m for m in models if m.name not in touched and not any(r.dst_symbol_id == m.id and r.label != "reads" for r in rows)]
        if silent and len(silent) < len(models):
            points.append(_point({"iad": f"No code was found that writes {names([m.name for m in silent], 5)}. The data may be filled in from elsewhere, or saved together with a related record."}, w.path(silent[0].file_id), silent[0].start_line, "inferred"))
        sure = next((r for r in rows if r.label == "writes" and r.confidence >= 0.95 and r.src_symbol_id in who), None)
        if sure is not None:
            m = ids[sure.dst_symbol_id]
            touching = {who[r.src_symbol_id].name for r in rows if r.dst_symbol_id == m.id and r.src_symbol_id in who}
            pool = [s.name for s in w.described(w.program) if s.kind in FUNCTION_KINDS and s.name not in touching and not re.search(rf"\b{re.escape(m.name)}\b", g.lines(g.file_by_id(s.file_id), s.start_line, s.end_line))][:8] if len(w.program) < 3000 else []
            check = _check(f"{g.v.id}:data", f"Which function saves {m.name}?", who[sure.src_symbol_id].name, pool, f"Line {sure.line} of {w.path(sure.src_file_id)} writes it.", w.path(sure.src_file_id), sure.line)
        keys += [p["key"] for p in parts]
    for x in w.ov.get("external", [])[:8]:
        p = next((p for p in x["files"] if x["name"] in w.services.get(w.d.ids.get(p), ())), "")
        if p:
            points.append(_point({"bl": f"Some data leaves the program and goes to {x['name']}, {'a service of another company' if x['category'] in SOLD else 'a program of its own'} ({posixpath.basename(p)}).", "iad": f"{p} exchanges data with {x['name']} ({x['category']})."}, p, 1))
            keys += [w.leaf(p), f"outside:{x['name']}"]
    if not models and post is None and w.main and w.main["steps"][0]["id"]:
        more = _effects(w)
        points += more if len(more) + len(points) > 1 else []
        keys += [w.leaf(p["path"]) for p in more]
    return {"key": "data", "points": points, "components": parts, "keys": keys, "check": check} if points else None


def _effects(w: _World) -> list[dict]:
    """For a program without stored data: what the followed behaviour takes in and what it changes outside."""
    s = w.g.symbol(w.main["steps"][0]["id"])
    got = _params(s)
    points = [_point({"bl": f"Data comes in as {names(got, 5)}, which whoever calls {s.name} hands over.", "iad": f"{s.name} takes {names(got, 6)}."}, w.path(s.file_id), s.start_line)] if got else []
    found = w.behaviour(s.id)
    if found is None:
        return points
    words = {"file": "Files are read or written", "network": "The network is used", "process": "Another program is started", "output": "Text is shown to a person", "database": "A database is used"}
    back = re.search(r"(?:->|\)\s*:)\s*([\w.\[\]<>|:&, ]{2,80})", s.signature or "")
    if back and not re.match(r"(?i)\s*(none|void|unit|never)\b", back[1]):
        points.append(_point({"bl": f"When it is done, it gives something back. The code calls it {back[1].strip(' :,')}.", "iad": f"It gives back {back[1].strip(' :,')}."}, w.path(s.file_id), s.start_line))
    for kind in ("file", "network", "database", "process", "output"):
        x = next((x for x in found["effects"] if x["kind"] == kind), None)
        if x is not None:
            points.append(_point({"bl": f"{words[kind]}, in {posixpath.basename(x['path'])}, line {x['line']}.", "iad": f"{clean(x['text'], 160)}."}, x["path"], x["line"], x["certainty"]))
    return points


def _important(w: _World) -> dict | None:
    """What most of the program leans on, by the number of files that need it."""
    g = w.g
    ranked = sorted((i for i in w.used if len(w.used[i]) >= 2 and w.files[i].language not in technologies.LAYOUTS), key=lambda i: (-len(w.used[i]), w.path(i)))[:6]
    if not ranked:
        return None
    parts = []
    for i in ranked:
        f, about = w.files[i], w.about(i)
        top = max((s for s in g.symbols_in(g.file_by_id(i), Symbol.kind.in_(FUNCTION_KINDS | TYPE_KINDS), limit=400)), key=lambda s: (not s.name.startswith("_"), len(w.users.get(s.id, ())), -s.start_line), default=None)
        n = len(w.used[i])
        most = f"{top.name} is {'what most of them use' if len(w.users[top.id]) * 2 > n else 'the part used most'}, in {many(len(w.users[top.id]), 'file')}." if top is not None and len(w.users.get(top.id, ())) > 1 else ""
        says = w.says(top) if top is not None and most else ""
        parts.append({"key": w.leaf(f.path), "name": f.path, "simple": clean(about or (f"{top.name}: {says}" if says else f"It is not described. {most}"), 300), "said": clean(" ".join(x for x in (about, most, says) if x) or "It is not described in the source.", 400), "simple_why": f"{many(n, 'other file')} of the program {'needs' if n == 1 else 'need'} it.",
                      "why": f"{many(n, 'other file')} of the program {'needs' if n == 1 else 'need'} it, for example {names(sorted(map(w.path, w.used[i]), key=lambda p: (p.count('/'), p)), 2)}.", "path": f.path, "line": top.start_line if top is not None and most else 1})
    first, n = w.path(ranked[0]), len(w.used[ranked[0]])
    points = [_point({"b": f"Some files matter more than others, because many others lean on them. Here one file carries the most: {many(n, 'other file')} need it ({posixpath.basename(first)}).", "l": f"The more files need a file, the more a mistake in it can break. {first} is needed by {n}.", "iad": f"{first} is needed by {n} of {len(w.program)} files of the program. Its interface is the most expensive one to change."}, first)]
    for o in w.ov.get("observations", []):
        if o["kind"] == "coupling":
            points.append(_point({"ad": o["text"]}, o["evidence"][0]["path"], o["evidence"][0]["line"], o["certainty"]))
    v = histories.view(g)
    if v is not None:
        hot = next((x for x in sorted(v.files, key=lambda x: -x["heat"]) if w.d.ids.get(x["path"]) in w.program and x["heat"] > 0), None)
        if hot:
            points.append(_point({"liad": f"In the recorded history, {hot['path']} stands out: {clean(tours._lower(hot['why']), 240)}"}, hot["path"]))
        alone = [x["path"] for x in v.files if x.get("single") and x["path"] in {p["path"] for p in parts}]
        if alone:
            points.append(_point({"ad": f"More than 80% of the changes to {names(alone, 3)} came from one person. The history says who changed a file, not who understands it today."}, alone[0]))
    check = _check(f"{g.v.id}:important", "Which of these files do most other files of the program need?", first, [w.path(i) for i in w.used if len(w.used[i]) < n and w.files[i].language not in technologies.LAYOUTS] or [w.path(i) for i in w.program if i not in w.used], f"{n} other files need it. That was counted from imports, calls and other uses, without tests.", first)
    return {"key": "important", "points": points, "components": parts, "keys": [p["key"] for p in parts], "check": check}


def _dependencies(w: _World) -> dict | None:
    """What the program needs from others: libraries, services and settings."""
    g, tech = w.g, technologies.facts(w.g)["technologies"]
    chosen = [x for x in tech if TECHNOLOGIES[x["id"]].group not in ("language", "test", "build", "quality", "ci", "helper") and x["where"] and not x["tests_only"] and (x["imported"] or TECHNOLOGIES[x["id"]].kind not in ("database", "service", "platform") or x["set_up"])]
    chosen.sort(key=lambda x: (not x["main"], TECHNOLOGIES[x["id"]].kind not in ("database", "service"), -x["files"]))
    points, parts, keys = [], [], []
    outside = {x["name"]: x for x in w.ov.get("external", [])}
    for x in chosen[:7]:
        t, at = TECHNOLOGIES[x["id"]], next((y for y in x["where"] if w.d.ids.get(y["path"]) in w.program), x["where"][0])
        key = f"outside:{t.name}" if t.name in outside else w.leaf(at["path"])
        parts.append({"key": key, "name": t.name, "simple": t.plain, "said": clean(f"{t.exact} {x['role']}", 420), "simple_why": clean(f"Without it: {tours._lower(t.without)}", 300), "why": clean(f"How it usually fails: {tours._lower(t.fails)}", 300), "path": at["path"], "line": at["line"]})
        keys.append(key)
        if key != w.leaf(at["path"]):
            keys.append(w.leaf(at["path"]))
    services = [x for x in chosen if (x["imported"] or x["set_up"]) and TECHNOLOGIES[x["id"]].kind in ("database", "service", "platform") and TECHNOLOGIES[x["id"]].group != "container"]
    stores = [x for x in services if TECHNOLOGIES[x["id"]].group == "database"]
    if len(stores) > 1:  # they stand in for each other
        said = names([TECHNOLOGIES[x["id"]].name for x in stores], 5)
        points.append(_point({"bl": f"Data can be kept in more than one kind of database here: {said}. Which one is used is decided when the program is set up.", "iad": f"The files name several databases: {said}. Which one is used is a matter of settings and is not decided in the code that was read."}, stores[0]["where"][0]["path"], stores[0]["where"][0]["line"]))
        services = [x for x in services if x not in stores]
    if services:
        s = services[0]
        points.append(_point({"b": f"Not everything is made here. The program also needs {names([TECHNOLOGIES[x['id']].name for x in services], 5)}. {'If it' if len(services) == 1 else 'If one of them'} does not answer, the part that needs it cannot work.", "l": f"Outside the program, and so possibly out of reach: {names([TECHNOLOGIES[x['id']].name for x in services], 5)}.", "iad": f"Outside the process: {names([TECHNOLOGIES[x['id']].name for x in services], 6)}. {'A call to it' if len(services) == 1 else 'A call to each of them'} can be slow, fail or be repeated."}, s["where"][0]["path"], s["where"][0]["line"]))
    elif chosen and len(stores) < 2:
        s = chosen[0]
        points.append(_point({"bl": f"The program is not written from nothing. It builds on ready-made code, above all {names([TECHNOLOGIES[x['id']].name for x in chosen], 4)}.", "iad": f"It builds on {names([TECHNOLOGIES[x['id']].name for x in chosen], 6)}. No database or outside service was found in its files."}, s["where"][0]["path"], s["where"][0]["line"]))
    rows = [e for e in g.edges(Relationship.kind == "configures", limit=600) if e.dst_file_id in w.program and not beside(w.path(e.src_file_id)) and not w.files[e.src_file_id].is_test]
    g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
    seen: dict[str, tuple] = {}
    for e in rows:
        name = g.symbol(e.src_symbol_id).name if e.src_symbol_id else e.label
        if name and re.fullmatch(r"[\w.:\-]{2,60}", name) and name not in seen:
            own = not e.src_symbol_id and e.src_file_id == e.dst_file_id
            seen[name] = (w.path(e.src_file_id), e.line, w.path(e.dst_file_id), own, e.confidence)
    if seen:
        name, (at, line, reader, own, conf) = next(iter(sorted(seen.items(), key=lambda kv: (not re.search(r"(?i)key|url|secret|host|database|password", kv[0]), kv[0]))))
        points.append(_point({"bl": f"Some things are not written in the code, because they differ from place to place. They are set from outside when the program starts, for example {name} (read in {posixpath.basename(reader)}).", "iad": f"{many(len(seen), 'setting')} from outside {'steers' if len(seen) == 1 else 'steer'} it: {names(sorted(seen), 5)}. {name + ' is' if len(seen) > 1 else 'It is'} read in {reader}" + (", and no file of the repository describes it." if own else f" and described in {at}, line {line}.")}, at, line, how_sure(conf)))
    unknown = technologies.facts(g)["unknown"]
    if unknown:
        points.append(_point({"ad": f"{many(len(unknown) + technologies.facts(g)['more'], 'more library', 'more libraries')} {'is' if len(unknown) == 1 else 'are'} used that this lesson does not explain, such as {names([u['name'] for u in unknown], 4)}."}, unknown[0]["path"], unknown[0]["line"]))
    if not points:
        return None
    check = {}
    for x in chosen:
        t = TECHNOLOGIES[x["id"]]
        mine = {y["path"] for y in x["where"]}
        if x["files"] == 1 and len(mine) == 1 and (p := next(iter(mine))) and w.d.ids.get(p) in w.program:
            check = _check(f"{g.v.id}:dependencies", f"Which file uses {t.name}?", p, [w.path(i) for i in sorted(w.program, key=lambda i: -w.files[i].importance) if w.path(i) != p], f"It is the only file of the program in which {t.name} was found, line {x['where'][0]['line']}.", p, x["where"][0]["line"])
            break
    return {"key": "dependencies", "points": points, "components": parts, "keys": keys, "check": check}


def _failure(w: _World) -> dict | None:
    """Errors that can arise in the main behaviours, and what becomes of them."""
    from . import execution

    g, roots = w.g, w.roots()
    first = roots[:1] if w.main and w.main["steps"][0]["id"] else []
    found: dict[tuple, dict] = {}
    for sid in roots:
        s, b = g.symbol(sid), w.behaviour(sid)
        if b is None:
            break
        try:
            answers = execution.enrich(g, s, {"root": {"symbol": g.ref(s), "children": [], "via": "start", "provenance": "", "label": "", "certainty": "verified", "endpoint": None}, "upstream": []})["response"] if s.id in g.handlers() else []
        except isolated.Busy:
            break
        for r in b["raises"]:
            if not r["path"] or w.d.ids.get(r["path"]) not in w.program:
                continue
            by = r["handled_by"]
            status = ""
            if by and by["path"]:  # what the handler answers once it has caught it
                status = next((x["status"] for x in answers if x["status"] and any(c["line"] == by["line"] for c in x["when"])), "")
            elif by:
                status = next((x["status"] for x in answers if x["line"] == r["line"]), "")
            found.setdefault((r["path"], r["line"]), r | {"root": s.name, "status": status, "first": sid in first})
    found = {(r["type"], r["raised_in"].get("id") or r["path"]): r for r in reversed(found.values())}  # one place for each kind of error of a function
    rows = [r for r in found.values() if re.fullmatch(r"[\w.:\\]{2,80}", r["type"])]
    quiet = _silent(w)
    if not rows or quiet and all(r["type"] == "panic" for r in rows):
        return quiet
    caught = {(r["handled_by"]["path"], r["handled_by"]["line"]) for r in rows if r["handled_by"] and r["handled_by"]["path"]}
    rows = [r for r in rows if not any((r["path"], c["line"]) in caught for c in r["when"])]  # it only translates an error that is in the list already
    rows.sort(key=lambda r: (not r["first"], bool(r["handled_by"]) and not r["handled_by"]["path"], r["path"], r["line"]))
    points, keys = [], []
    for r in rows[:6]:
        when = next((clean(c["text"], 90) for c in reversed(r["when"]) if c["text"] and not c["text"].startswith("for ")), "")
        who, by = r["raised_in"].get("name") or posixpath.basename(r["path"]), r["handled_by"]
        keys.append(w.leaf(r["path"]))
        when = re.sub(r"^(except|catch)\b\s*\(?\s*(.*?)\)?(\s+as\s+\w+)?$", r"catching \2", when)
        begins = f"If {when}, {who} raises {r['type']}" if when and not when.startswith("catching") else f"{who} raises {r['type']}" + (f" after {when}" if when else "")
        kind = next((s for s in g.named([r["type"]], 3)[r["type"]] if s.kind in TYPE_KINDS), None)
        about = w.says(kind) if kind is not None else ""
        doing = tours._sentences(r["raised_in"].get("summary", ""), 1) if r["raised_in"].get("summary_source") == "documentation" else ""
        simple = f"This can happen: {tours._lower(about)} Then the work stops ({r['type']}, reported by {who})." if about else f"One step can fail: {tours._lower(doing).rstrip('.')} ({who}). Then it stops and reports {r['type']}." if doing else f"One step can fail and stop ({who} reports {r['type']})."
        if by and by["path"]:
            keys.append(w.leaf(by["path"]))
            end = f"{by['name']} catches it on line {by['line']} of {posixpath.basename(by['path'])}" + (f" and answers with status {r['status']}." if r["status"] else ".")
            points.append(_point({"bl": f"{simple} The program is prepared for that (in {by['name']})" + (f", and whoever asked gets the code {r['status']}." if r["status"] else "."), "iad": f"{begins}, line {r['line']}. {end}"}, r["path"], r["line"], r["certainty"]))
        elif by:
            points.append(_point({"bl": (f"One step refuses to go on when something is not right: {tours._lower(doing).rstrip('.')} ({who})" if doing else f"One step refuses to go on when something is not right ({who})") + (f". Whoever asked gets the code {r['status']}." if r["status"] else ". The framework turns that into an answer."), "iad": f"{begins}, line {r['line']}. The framework turns it into an answer" + (f" with status {r['status']}." if r["status"] else ".")}, r["path"], r["line"], r["certainty"]))
        elif w.nature == "library":
            points.append(_point({"bl": f"{simple} The program that called it is told, and has to deal with it.", "iad": f"{begins}, line {r['line']}. It reaches the calling program, as is usual for a library: this error is part of what callers rely on."}, r["path"], r["line"], r["certainty"]))
        else:
            points.append(_point({"bl": f"{simple} Nothing was found that is prepared for it, so the person would probably see a general error.", "iad": f"{begins}, line {r['line']}. No code was found that catches it on the way up from there, within two levels of callers."}, r["path"], r["line"], "inferred"))
    loose = [r for r in rows if not r["handled_by"]]
    points.append(_point({"ad": f"{len(rows)} places that raise an error were read along {many(min(len(roots), 8), 'behaviour')}; for {len(loose)} of them no handler was found in this repository. Errors that libraries raise by themselves are not in this list."}))
    check = {}
    caught = next((r for r in rows if r["handled_by"] and r["handled_by"]["path"]), None)
    if caught is not None:
        by = caught["handled_by"]
        text = {s.name for s in g.load(roots).values()} | {r["raised_in"].get("name", "") for r in rows}
        check = _check(f"{g.v.id}:failure", f"Which function catches {caught['type']}, raised on line {caught['line']} of {posixpath.basename(caught['path'])}?", by["name"], [n for n in sorted(text) if n and n != by["name"]], f"Line {by['line']} of {by['path']}: {by['text']}.", by["path"], by["line"])
    elif (coded := next((r for r in rows if r["status"]), None)) is not None:
        check = _check(f"{g.v.id}:failure", f"With which code does {coded['raised_in'].get('name') or coded['root']} answer on line {coded['line']}?", coded["status"], [x for x in ("200", "302", "401", "403", "404", "409", "422", "500") if x != coded["status"]], f"Line {coded['line']} of {coded['path']}: {clean(coded['text'], 120)}", coded["path"], coded["line"])
    return {"key": "failure", "points": points, "keys": keys, "check": check}


def _silent(w: _World) -> dict | None:
    """Languages without exceptions, or code that raises nothing: what is known is said, and no more."""
    main = Counter(w.files[i].language for i in w.program).most_common(1)
    said = {"go": "Go has no exceptions. A function that can fail gives back an error beside its result, and the caller has to look at it.", "rust": "Rust has no exceptions. A function that can fail gives back a Result, and the sign ? hands a failure on to the caller."}.get(main[0][0] if main else "", "")
    if not said or not w.main or not w.main["steps"][0]["id"]:
        return None
    fails = re.compile(r"\berror\b" if main[0][0] == "go" else r"->.*\bResult\b")
    s, gives, known = w.g.symbol(w.main["steps"][0]["id"]), [], {}
    ways = [w.main, *flows.show(w.g, w.catalogue, [i for i, f in enumerate(w.catalogue.flows) if not f.start.beside and f.start.root > 0][:12])]
    for f in ways:  # the first behaviour in which something can fail
        known = w.g.load(x["id"] for x in f["steps"])
        gives = [x for x in known.values() if x.kind in FUNCTION_KINDS and fails.search(x.signature or "")]
        if gives:
            s = w.g.symbol(f["steps"][0]["id"])
            break
    points = [_point({"bl": f"{said} That way nobody can overlook by accident that something may go wrong.", "iad": f"{said}"}, w.path(s.file_id), s.start_line)]
    if gives:
        points.append(_point({"bl": f"On the way that starts with {s.name}, {many(len(gives), 'function')} can report a failure like this. One is {gives[0].name}.", "iad": f"Along {s.name}, {len(gives)} of {len(known)} functions can report a failure: {names([x.name for x in gives], 5)}."}, w.path(gives[0].file_id), gives[0].start_line))
    points.append(_point({"iad": "What each caller does with such a value was not followed here. The views for behaviour and control flow show it for one function."}))
    others = [x.name for x in known.values() if x.kind in FUNCTION_KINDS and x not in gives]
    check = _check(f"{w.g.v.id}:failure", "Which of these functions can report a failure to its caller?", gives[0].name, others, f"Its declaration says so: {clean(gives[0].signature, 160)}", w.path(gives[0].file_id), gives[0].start_line) if gives else {}
    return {"key": "failure", "points": points, "keys": [w.leaf(w.path(s.file_id)), *(w.leaf(w.path(x.file_id)) for x in gives[:4])], "check": check}


# ---- changing it -------------------------------------------------------------------------------------------
def setup(g: RepoGraph) -> list[dict]:
    """Commands that the README, a guide for contributors and package.json name, with their lines."""
    rows = g.db.scalars(select(File).where(File.version_id == g.v.id, File.size < 200_000, func.lower(File.path).in_(("readme.md", "readme.rst", "readme", "readme.txt", "contributing.md", "contributing.rst", ".github/contributing.md", "docs/contributing.md", "docs/contributing.rst", "development.md")))).all()
    out = []
    for f in sorted(rows, key=lambda f: ("contributing" not in f.path.lower(), f.path)):
        for n, line in enumerate(g.source(f).decode("utf-8", "replace").splitlines(), 1):
            m = _COMMAND.match(line.strip().strip("`")) if len(line) < 300 else None
            if m and not re.search(r"[.:]$|\b(is|are|the)\b", m[1]):
                out.append({"command": clean(m[1], 160), "path": f.path, "line": n})
    return list({x["command"]: x for x in reversed(out)}.values())[::-1][:12]


def candidates(w: _World) -> tuple[dict | None, dict | None]:
    """(a function that is tested and used by few, the one that most depends on). Both with their impact."""
    g = w.g
    rows = g.db.execute(select(Relationship.dst_symbol_id, Relationship.src_file_id).join(Symbol, Symbol.id == Relationship.dst_symbol_id).where(Relationship.version_id == g.v.id, Relationship.kind == "tests", Relationship.label == "direct", Symbol.kind.in_(FUNCTION_KINDS), Relationship.confidence >= flows.SURE_ENOUGH).group_by(Relationship.dst_symbol_id, Relationship.src_file_id).limit(10_000))
    tested = {sid for sid, fid in rows if fid in w.files and not beside(w.path(fid))}
    known = {i: s for i, s in g.load(tested).items() if s.file_id in w.program and 3 <= s.end_line - s.start_line <= 60 and not s.name.startswith("__")}
    order = sorted(known, key=lambda i: (len(w.users.get(i, ())), known[i].summary_source != "documentation", known[i].end_line - known[i].start_line > 25, i))
    safe = known[order[0]] if order else None
    heavy = g.load(sorted((i for i in w.users if len(w.users[i]) >= 2), key=lambda i: (-len(w.users[i]), i))[:20])
    risky = max((s for s in heavy.values() if not _is_error(s)), key=lambda s: (len(w.users[s.id]), -s.id), default=None)

    def about(s: Symbol) -> dict:
        x = g.impact(s, depth=5)
        level = {r["level"]: r["total"] for r in x["levels"]}
        x["tests"] = [t for t in x["tests"] if not beside(t)]
        return {"id": s.id, "name": s.name, "path": w.path(s.file_id), "line": s.start_line, "says": w.says(s), "risk": x["risk"], "direct": level["direct"], "transitive": level["transitive"], "endpoints": len(x["endpoints"]), "tests": x["tests"][:4], "test_count": len(x["tests"]), "users": len(w.users.get(s.id, ()))}

    return about(safe) if safe is not None else None, about(risky) if risky is not None and (safe is None or risky.id != safe.id) else None


def _change(w: _World) -> dict | None:
    g, points, keys = w.g, [], []
    safe, risky = candidates(w)
    commands = setup(g)
    test = next((c for c in commands if re.search(r"\b(test|pytest|tox|check)\b", c["command"])), None)
    if risky:
        reach = f"{many(risky['direct'], 'place')} directly and {risky['transitive']:,} more through others"
        points.append(_point({"b": "Be careful with the code that many others rely on" + (f". Its job: {tours._lower(risky['says']).rstrip('.')}" if risky["says"] else "") + f" ({risky['name']}). A small mistake there shows up in many places.", "l": f"{risky['name']} is used in {many(risky['users'], 'file')}. Change it only together with those who use it.", "iad": f"{risky['name']} is the most used piece: {reach}" + (f", and {many(risky['endpoints'], 'web address', 'web addresses')}" if risky["endpoints"] else "") + f". Risk by the index: {risky['risk']['level']}."}, risky["path"], risky["line"]))
        keys.append(w.leaf(risky["path"]))
    if safe:
        points.append(_point({"b": "For a first try, take something small" + (f". This one has the job: {tours._lower(safe['says']).rstrip('.')}" if safe["says"] else "") + f" ({safe['name']}). Little depends on it, and a test tells you when it breaks.", "l": f"To practise, change {safe['name']}: {many(safe['direct'], 'place')} {'uses' if safe['direct'] == 1 else 'use'} it directly, and {posixpath.basename(safe['tests'][0]) if safe['tests'] else 'a test'} checks it.", "iad": f"{safe['name']} has a direct test and {many(safe['direct'], 'direct use')}, so it is a contained place to begin."}, safe["path"], safe["line"], "inferred"))
        keys += [w.leaf(safe["path"]), *(w.leaf(p) for p in safe["tests"][:1])]
    counts = w.ov.get("counts", {})
    if counts.get("tests"):
        covered = {i for i, how in w.d.tested.items() if i in w.program and how == "direct"}
        bare = [i for i in w.used if w.files[i].language not in technologies.LAYOUTS and i not in w.d.tested and len(w.used[i]) >= 2]
        path = safe["tests"][0] if safe and safe["tests"] else next((f.path for f in sorted(w.files.values(), key=lambda f: -f.lines) if f.is_test), "")
        points.append(_point({"b": f"Tests are small programs that check the big one. Run them before and after every change: {many(counts['tests'], 'test file')} {'is' if counts['tests'] == 1 else 'are'} waiting.", "li": f"{many(counts['tests'], 'test file')} {'checks' if counts['tests'] == 1 else 'check'} the program, and they call into {len(covered):,} of its {len(w.program):,} files directly.", "ad": f"Tests call into {len(covered):,} of {len(w.program):,} files directly."}, path))
        if bare:
            worst = max(bare, key=lambda i: (len(w.used[i]), w.path(i)))
            points.append(_point({"liad": f"No test was found that reaches {w.path(worst)}, although {many(len(w.used[worst]), 'file')} need it. A mistake there would not be noticed by the tests, as far as the index can see."}, w.path(worst), 1, "inferred"))
            keys.append(w.leaf(w.path(worst)))
    else:
        points.append(_point({"b": "No tests were found. After a change you have to try the program yourself.", "liad": "No tests were found, so a change has to be tried by hand. A test for the part you are about to change is a good first step."}))
    if test:
        points.append(_point({"bliad": f"{test['path']} names the command that runs the checks: {test['command']}"}, test["path"], test["line"]))
    v = histories.view(g)
    if v is not None:
        pairs = [p for p in histories._shown(g, v.pairs[:40]) if not p["linked"] and all(w.d.ids.get(p[k]) in w.program for k in ("a", "b"))]
        if pairs:
            p = pairs[0]
            points.append(_point({"iad": f"{p['a']} and {p['b']} changed together {p['times']} times, although no relationship in the code connects them. Look at both."}, p["a"]))
    check = {}
    if risky and safe and risky["users"] > safe["users"]:
        check = _check(f"{g.v.id}:change", "A change to which of these reaches the most files directly?", risky["name"], [s.name for s in w.described(w.program) if len(w.users.get(s.id, ())) < risky["users"]][-8:] + [safe["name"]], f"{risky['name']} is used in {many(risky['users'], 'file')} of the program, more than anything else.", risky["path"], risky["line"])
    elif safe and safe["tests"]:
        check = _check(f"{g.v.id}:change", f"Which file would tell you first that {safe['name']} is broken?", safe["tests"][0], [w.path(i) for i in sorted(w.program, key=lambda i: -w.files[i].importance)[:8]], f"{safe['tests'][0]} calls {safe['name']}.", safe["tests"][0])
    return {"key": "change", "points": points, "keys": keys, "check": check, "safe": safe, "risky": risky}


# ---- all of it -------------------------------------------------------------------------------------------------
def _gather(g: RepoGraph) -> dict:
    w = _World(g)
    chapters: list[dict | None] = [_purpose(w)]
    parts = _parts(w)
    if parts:
        jobs, links = [_job(w, n) for n in parts], _links(w, parts)
        inner = _jobs(w, parts, jobs, links)
        chapters += [_whole(w, parts, jobs, links), inner, _talk(w, inner.pop("chosen"), inner.pop("jobs"), inner.pop("links")), _request(w), _data(w), _important(w)]
    chapters += [_dependencies(w), _failure(w) if parts else None, _change(w) if parts else None]
    out = []
    for c in chapters:
        if c is None:
            continue
        ends = {j["from"] for j in c.get("journey", ())} | {j["to"] for j in c.get("journey", ())}
        focus, opened = w.view([*(keys := c.pop("keys")), *ends, *(x["key"] for x in c.get("components", ()))])
        shown = set(focus)
        often = Counter(keys)
        focus = sorted(sorted(focus, key=lambda k: -often[k])[:MOST_FOCUS], key=focus.index)  # the map moves until all of these can be seen
        c["journey"] = [j for j in c.get("journey", ()) if j["from"] in shown and j["to"] in shown]
        c["components"] = [x for x in c.get("components", ()) if x["key"] in shown]
        out.append(c | {"focus": focus, "open": opened})
    f, main = w.main, {}
    if f is not None and f["steps"][0]["id"]:
        s = g.symbol(f["steps"][0]["id"])
        main = {"id": s.id, "name": s.name, "path": f["path"], "line": f["line"], "flow": f["id"], "title": clean(f["name"], 200), "files": len({x["path"] for x in f["steps"]}), "steps": f["length"]}
    change = next((c for c in out if c["key"] == "change"), {})
    return {"nature": w.nature, "name": clean(w.ov.get("name", ""), 160), "chapters": out, "main": main, "safe": change.pop("safe", None), "risky": change.pop("risky", None), "commands": setup(g)}


def facts(g: RepoGraph) -> dict:
    return remembered(g, "architecture", LAYOUT, _gather)


TITLES = {"purpose": "What this is", "parts": "Its major parts", "jobs": "What each part does", "talk": "How the parts talk to each other", "data": "Where data begins and ends", "important": "What matters most", "dependencies": "What it depends on", "failure": "When something goes wrong", "change": "How to change it safely"}
WAY = {"web": "How a typical request travels", "service": "How a typical request travels", "interface": "What happens after an action", "library": "How a call from another program travels", "command": "How a command travels", "infrastructure": "How one task runs", "texts": "How one task runs"}
QUESTIONS = {
    "purpose": ("What is this, and who uses it?", "What is this, and how is it used?", "What kind of system is this?", "What kind of system is this, and which style does it follow?", "What is this, and how much of it can be known from its source?"),
    "parts": ("Which big pieces is it made of?", "Which main folders are there?", "How is the code divided?", "Do the boundaries hold?", "Which boundaries would break first?"),
    "jobs": ("What is each piece for?", "What is each part responsible for?", "Where does which work belong?", "Is each responsibility in one place?", "What would be lost if a part were removed?"),
    "talk": ("How do the pieces help each other?", "How does one part reach another?", "Through which interfaces do the parts meet?", "How tight is the coupling, and in which direction?", "Which connections are proven, and which only likely?"),
    "request": ("What happens, step by step?", "Which functions run, and in which order?", "Which path does one operation take through the layers?", "Where are the checks, the work and the effects?", "In which order do the effects happen, and what if one fails?"),
    "data": ("What does it remember, and from where?", "Where is data taken in, kept and given out?", "What are the stored types, and who writes them?", "Who owns each piece of data?", "Which data could end up inconsistent or exposed?"),
    "important": ("Which pieces carry the others?", "Which files should you read first?", "What do most files rely on?", "Where are the points of strain?", "Which file limits every larger change?"),
    "dependencies": ("What does it need from others?", "Which libraries and services does it use?", "What has to be there for it to run?", "Which dependencies are critical, and how do they fail?", "Which failure outside would hurt most?"),
    "failure": ("What happens when something goes wrong?", "Who notices an error, and what follows?", "Where are errors raised and caught?", "Which errors have no handler?", "Which failure would surprise its users?"),
    "change": ("How can you try a change without breaking much?", "Where can you begin, and what tells you that it works?", "What does a change reach, and what covers it?", "Where is the risk, and where is the safety net thin?", "What has to be true before the riskiest part is touched?"),
}
MOST = {"beginner": 5, "learner": 6, "intermediate": 7, "advanced": 8, "deep": 8}
ABOUT = {"beginner": "No knowledge is needed. Each chapter answers one question and points at the place in the code that shows it.", "learner": "Each chapter answers one question with real code from this repository.", "intermediate": "How the system is built, with the places that prove it.", "advanced": "Boundaries, coupling, failure and risk, with the evidence.", "deep": "What the source proves, what it only suggests, and what it leaves open."}


def answer(g: RepoGraph, level: str) -> dict:
    """The lesson for one level. Choosing and wording is cheap, so only the facts are remembered."""
    x, n = facts(g), LEVELS.index(level)
    easy = level in ("beginner", "learner")
    chapters = []
    for c in x["chapters"]:
        room = MOST[level] + (14 if c["key"] == "request" else 0)  # its points are the steps of one story
        points = [{"text": p["text"][level], "path": p["path"], "line": p["line"], "certainty": p["certainty"]} for p in c["points"] if level in p["text"]]
        points = points if len(points) <= room else [*points[:room - 1], points[-1]]
        components = [{"key": p["key"], "name": p["name"], "job": p["simple"] if easy else p["said"], "why": p["simple_why"] if easy else p["why"], "path": p["path"], "line": p["line"]} for p in c["components"]][:6 if level == "beginner" else 8]
        if not points and not components:
            continue
        words = sum(len(t.split()) for t in [*(p["text"] for p in points), *(p["job"] + " " + p["why"] for p in components), *(j["carries"] + " " + j["why"] for j in c["journey"])])
        chapters.append({"key": c["key"], "title": WAY[x["nature"]] if c["key"] == "request" else TITLES[c["key"]], "question": QUESTIONS[c["key"]][n], "minutes": max(1, round(words / 170)), "points": points, "focus": c["focus"], "open": c["open"], "components": components, "journey": c["journey"], "check": c["check"] or None})
    return {"title": f"How {x['name']} is built", "about": ABOUT[level], "chapters": chapters}


__all__ = ["answer", "candidates", "documented", "facts", "nature", "setup"]
