"""Several repositories of one project: what each one is, how they are connected, and what a change in one reaches in the others.

The links are made from summaries (``offers``, ``connections``) and stored beside the project. The key contains the current
version ids and the names, so an answer that is out of date is never found again.
"""

from __future__ import annotations

import hashlib
import json
import logging
import posixpath
import time
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from ..intel.model import FUNCTION_KINDS
from ..models import File, Project, Repository, RepositoryVersion, Symbol
from ..storage import StorageError, get_storage
from . import connections, impact, offers
from .analysis_jobs import Bounded
from .connections import ORDER
from .graph import CONTAINER_KINDS, NotFound, RepoGraph
from .offers_text import masked
from .parsed import load

log = logging.getLogger("codescope.workspace")
LAYOUT = 1  # raise it when links are worked out differently
SHOWN = 1000  # links in one answer
WAIT = 20.0  # seconds for summaries that have to be made first
HOPS, MAX_ITEMS, MAX_PLACES, IMPACT_SECONDS = 4, 100, 600, 6.0
_made = Bounded(60)


@dataclass
class Member:
    """A repository of the project with the version that is in use. ``version`` is None while there is no finished one."""

    repo: Repository
    version: RepositoryVersion | None

    @property
    def ref(self) -> dict:
        return {"id": self.repo.id, "name": self.repo.name}


def members(db: Session, project: Project) -> list[Member]:
    repos = list(db.scalars(select(Repository).where(Repository.project_id == project.id).order_by(Repository.created_at, Repository.id)))
    ids = [r.current_version_id for r in repos if r.current_version_id]
    ready = {v.id: v for v in db.scalars(select(RepositoryVersion).where(RepositoryVersion.id.in_(ids), RepositoryVersion.status == "ready").options(defer(RepositoryVersion.overview), defer(RepositoryVersion.stats)))}
    return [Member(r, ready.get(r.current_version_id or "")) for r in repos]


def graph_of(db: Session, m: Member) -> RepoGraph:
    if m.version is None:
        raise NotFound("This repository has not finished indexing yet.")
    return RepoGraph(db, m.repo, m.version)


# ---- one repository in a few words ------------------------------------------------------------------
def _role(ov: dict, offer: dict | None, languages: list[str]) -> str:
    counts = ov.get("counts") or {}
    structure, frameworks = ov.get("structure") or "", set(ov.get("frameworks") or ())
    answers = len([e for e in offer["endpoints"] if not e["page"]]) if offer else counts.get("endpoints", 0) - counts.get("example_endpoints", 0)
    if not counts.get("functions") and offer and not any(p["name"] for p in offer["packages"]) and (offer["services"] or offer["proxies"] or offer["uses"]) or languages and set(languages) <= {"YAML", "Terraform", "HCL", "Dockerfile", "Shell", "Bash", "Makefile", "INI", "JSON", "Markdown", "Nginx"} and offer and offer["services"]:
        return "infrastructure"
    if "browser interface" in structure and not answers:
        return "interface"
    if answers or offer and offer["proxies"] and "browser interface" not in structure:
        return "service"
    if frameworks & {"React", "Vue", "Svelte", "Angular", "Next.js", "React Native"} and offer and offer["requests"]:
        return "interface"
    if offer and any(e["role"] == "receive" and e["broker"] for e in offer["events"]):
        return "service"
    if "a library that other code imports" in structure or offer and any(p["name"] and not p["private"] for p in offer["packages"]) and counts.get("functions"):
        return "library"
    return "other"


def _about(m: Member, offer: dict | None) -> dict:
    if m.version is None:
        return m.ref | {"ready": False, "files": 0, "lines": 0, "languages": [], "role": "other", "summary": "It has not finished indexing yet.", "endpoints": 0, "requests": 0, "version": 0}
    ov = m.version.overview or {}
    counts, languages = ov.get("counts") or {}, [x["name"] for x in (ov.get("languages") or [])[:4]]
    return m.ref | {"ready": True, "files": counts.get("files", 0), "lines": counts.get("lines", 0), "languages": languages, "role": _role(ov, offer, languages), "summary": (ov.get("about") or ov.get("structure") or "")[:600],
                    "endpoints": len([e for e in offer["endpoints"] if not e["page"]]) if offer else 0, "requests": len(offer["requests"]) if offer else 0, "version": m.version.number}


# ---- links ------------------------------------------------------------------------------------------
def _find_exports(db: Session, all_: dict[str, Member], links: list[dict]) -> None:
    """Replace the manifest as the target of an imported name by the definition, where only one fits."""
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for x in links:
        if x.get("want"):
            by_repo[x["to"]].append(x)
    for rid, rows in by_repo.items():
        found: dict[str, list] = defaultdict(list)
        want = sorted({x["want"] for x in rows})
        for i in range(0, len(want), 500):
            q = select(Symbol.name, Symbol.id, Symbol.start_line, Symbol.exported, Symbol.parent_id, File.path).join(File, File.id == Symbol.file_id).where(
                Symbol.version_id == all_[rid].version.id, Symbol.name.in_(want[i:i + 500]), Symbol.kind.not_in(CONTAINER_KINDS - {"variable"}), File.is_test.is_(False)).order_by(Symbol.id).limit(20_000)
            for name, sid, line, exported, parent, path in db.execute(q):
                if parent is None and (exported or path.endswith((".py", ".java", ".kt", ".js", ".cjs"))):
                    found[name].append((path, line, sid, exported))
        for x in rows:
            folder = (x.get("folder") or "").strip("/")
            fits = [s for s in found[x["want"]] if (s[0] == x["exact"] if x.get("exact") else not folder or s[0].startswith(folder + "/"))]
            fits = [s for s in fits if s[3]] or fits
            hint = (x.get("hint") or "").strip("/")
            if hint and len(fits) > 1:
                fits = [s for s in fits if posixpath.splitext(s[0])[0].endswith((hint, f"{hint}/index", f"{hint}/__init__")) or posixpath.dirname(s[0]).endswith(hint)] or fits
            if len(fits) == 1:
                x["target"] = {"path": fits[0][0], "line": fits[0][1], "id": fits[0][2]}
            else:
                x["why"] += " Several definitions in the package have this name." if fits else " This name was not found in the package, so it can belong to another version of it."
                x["level"] = max(x["level"], "strong", key=ORDER.__getitem__)


def _key(project_id: str, all_: list[Member]) -> str:
    said = json.dumps([LAYOUT, offers.LAYOUT, [[m.repo.id, m.repo.name, m.repo.source, m.repo.source_ref, m.version.id if m.version else ""] for m in all_]])
    return f"{project_id}/connections/{hashlib.sha256(said.encode()).hexdigest()[:32]}.json.z"


def linked(db: Session, project_id: str, all_: list[Member]) -> dict:
    """``{"repositories", "links", "unmatched", "limits", "truncated"}``. A link here also has ``both`` and ids of symbols."""
    key = _key(project_id, all_)
    if (ready := known(project_id, all_)) is not None:
        return ready
    until, found, late = time.monotonic() + WAIT, {}, []
    for m in all_:
        if m.version is not None:
            offer = offers.of(m.repo.id, m.version.id, until)
            if offer is None:
                late.append(m.repo.name)
            else:
                found[m.repo.id] = offer
    out = connections.connect([connections.Repo(m.repo.id, m.repo.name, found[m.repo.id], m.repo.source_ref if m.repo.source == "github" else "") for m in all_ if m.repo.id in found])
    _find_exports(db, {m.repo.id: m for m in all_}, out["links"])
    out["links"].sort(key=lambda x: ORDER[x["level"]])
    out["repositories"] = [_about(m, found.get(m.repo.id)) for m in all_]
    waiting = [m.repo.name for m in all_ if m.version is None]
    if waiting:
        out["limits"].insert(0, f"Not finished yet, so not compared: {', '.join(waiting[:10])}.")
    if late:
        out["limits"].insert(0, f"Still being prepared for comparison: {', '.join(late[:10])}. Ask again in a moment.")
        return out
    try:
        get_storage().delete_prefix(f"{project_id}/connections")  # those of earlier versions
        get_storage().put(key, zlib.compress(json.dumps(out, separators=(",", ":")).encode(), 6))
    except (StorageError, OSError):
        log.warning("The links of project %s could not be stored", project_id)
    _made.put(key, out)
    return out


def known(project_id: str, all_: list[Member]) -> dict | None:
    """The links when they are there already. Search does not wait for them."""
    key = _key(project_id, all_)
    if (out := _made.get(key)) is None:
        try:
            out = json.loads(zlib.decompress(get_storage().get(key)))
        except (StorageError, zlib.error, ValueError):
            return None
        _made.put(key, out)
    return out


class Places:
    """Places in any repository of the project with their line of source and the function around them."""

    def __init__(self, db: Session, all_: list[Member]):
        self.graphs = {m.repo.id: RepoGraph(db, m.repo, m.version) for m in all_ if m.version is not None}
        self.members = {m.repo.id: m for m in all_}
        self.files: dict[tuple[str, str], File | None] = {}
        self.lines: dict[tuple[str, str], list[str]] = {}

    def prepare(self, wanted: list[tuple[str, dict]]) -> None:
        by: dict[str, list[dict]] = defaultdict(list)
        for rid, p in wanted:
            if rid in self.graphs:
                by[rid].append(p)
        for rid, rows in by.items():
            g = self.graphs[rid]
            g.load(p["id"] for p in rows)
            paths = sorted({p["path"] for p in rows if (rid, p["path"]) not in self.files})
            for i in range(0, len(paths), 500):
                part = paths[i:i + 500]
                got = {f.path: f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.path.in_(part)))}
                self.files |= {(rid, p): got.get(p) for p in part}

    def text(self, rid: str, path: str, line: int) -> str:
        key = rid, path
        if key not in self.lines:
            if key not in self.files:
                self.prepare([(rid, {"id": None, "path": path})])
            f = self.files.get(key)
            try:
                self.lines[key] = self.graphs[rid].source(f).decode("utf-8", "replace").splitlines() if f is not None else []
            except (StorageError, zlib.error):
                self.lines[key] = []
        lines = self.lines[key]
        return masked(lines[line - 1]) if 0 < line <= len(lines) else ""

    def symbol(self, rid: str, sid: int | None) -> dict:
        g = self.graphs.get(rid)
        found = g.load([sid]).get(sid) if g is not None and sid else None
        return g.ref(found) if found is not None else {}

    def show(self, rid: str, p: dict) -> dict:
        return {"path": p["path"], "line": p["line"], "text": self.text(rid, p["path"], p["line"]), "symbol": self.symbol(rid, p["id"])}


def answer(db: Session, project: Project) -> dict:
    """The answer of ``GET /projects/{id}/connections``."""
    all_ = members(db, project)
    made = linked(db, project.id, all_)
    links, places = made["links"][:SHOWN], Places(db, all_)
    places.prepare([(x[side], x[end]) for x in links for side, end in (("from", "source"), ("to", "target"))])
    shown = [{k: x[k] for k in ("id", "from", "to", "kind", "title", "level", "why")} | {"source": places.show(x["from"], x["source"]), "target": places.show(x["to"], x["target"])} for x in links]
    limits = list(made["limits"])
    if len(made["links"]) > SHOWN:
        limits.append(f"The first {SHOWN:,} of {len(made['links']):,} links are listed, the surest first.")
    return {"repositories": made["repositories"], "links": shown, "counts": dict(Counter(x["kind"] for x in made["links"])), "unmatched": made["unmatched"], "limits": limits, "truncated": made["truncated"] or len(made["links"]) > SHOWN}


# ---- what a change reaches ----------------------------------------------------------------------------
def _level(confidence: float) -> str:
    return "verified" if confidence >= 0.95 else "strong" if confidence >= 0.75 else "possible"


def _worst(*levels: str) -> str:
    return max(levels, key=ORDER.__getitem__)


_HOW = {"api": "sends a request to it", "package": "imports it", "event": "waits for what it sends", "data": "stores the same data", "type": "has the same type", "config": "has its address in a setting", "service": "starts it"}
_BACK = {"event": "sends what it waits for", "data": "stores the same data", "type": "has the same type"}


def users_in_file(g: RepoGraph, path: str, name: str) -> list[tuple[int, int]]:
    """(symbol, line) of the functions in a file that use an imported name."""
    f = g.db.scalar(select(File).where(File.version_id == g.v.id, File.path == path))
    if f is None or not f.parse_pack:
        return []
    try:
        pf = load(_chunk(f))
    except (StorageError, zlib.error, ValueError, KeyError, TypeError):
        return []
    local = {k for i in pf.imports for k, orig in i.aliases.items() if orig == name} or {name}
    first, count = g.db.execute(select(func.min(Symbol.id), func.count()).where(Symbol.file_id == f.id)).one()
    out: dict[int, int] = {}
    for c in pf.calls:
        if c.caller is not None and c.caller < count and (c.name in local and not c.receiver or c.receiver.split(".")[0] in local or c.kind == "ref" and c.name in local):
            out.setdefault(first + c.caller, c.line)
    return sorted(out.items())[:50]


def _chunk(f: File) -> bytes:
    return get_storage().get(f.parse_pack, f.parse_offset, f.parse_length)


class _Walk:
    def __init__(self, db: Session, all_: list[Member], made: dict):
        self.places, self.made = Places(db, all_), made
        self.names = {m.repo.id: m.repo.name for m in all_}
        self.arrive: dict[str, list[tuple[dict, dict, str, dict, str]]] = defaultdict(list)  # repository -> (link, place here, other repository, place there, how)
        for x in made["links"]:
            self.arrive[x["to"]].append((x, x["target"], x["from"], x["source"], _HOW[x["kind"]]))
            if x["both"]:
                self.arrive[x["from"]].append((x, x["source"], x["to"], x["target"], _BACK[x["kind"]]))
        self.items: dict[str, dict[tuple, dict]] = defaultdict(dict)
        self.whole: Counter = Counter()
        self.stop, self.cut = time.monotonic() + IMPACT_SECONDS, False

    def add(self, rid: str, key: tuple, item: dict) -> bool:
        old = self.items[rid].get(key)
        if old is None and sum(map(len, self.items.values())) >= MAX_PLACES:
            self.cut = True
            return False
        if old is None or ORDER[item["level"]] < ORDER[old["level"]]:
            self.items[rid][key] = item
        return old is None

    def spread(self, rid: str, reached: dict[int, tuple[str, list[dict]]], files: dict[str, tuple[str, list[dict]]], seen: set[str], hop: int = 1) -> None:
        """From places that a change reaches in one repository into the others. ``seen`` holds the repositories on the way."""
        nxt: dict[str, dict[int, tuple[str, list[dict]]]] = defaultdict(dict)
        for link, here, other, there, how in self.arrive[rid]:
            if other in seen or time.monotonic() > self.stop:
                self.cut |= other not in seen
                continue
            hit = reached.get(here["id"]) if here["id"] else files.get(here["path"])
            if hit is None:
                continue
            level = _worst(link["level"], hit[0], "strong" if how == _BACK.get(link["kind"]) and link["kind"] == "event" else "verified")
            chain = [*hit[1], {"repository": other, "name": link["title"], "path": there["path"], "line": there["line"], "how": how}]
            ends = [(there["id"], there["line"])] if there["id"] else users_in_file(self.places.graphs[other], there["path"], link["want"]) if link.get("want") else []
            why = f"{self.names[other]} {how}: {link['title']}. {link['why']}"
            for sid, line in ends:
                if self.add(other, ("symbol", sid), {"path": there["path"], "line": line, "id": sid, "why": why, "level": level, "through": chain}):
                    nxt[other][sid] = level, chain
            if not ends:
                self.add(other, ("file", there["path"], there["line"]), {"path": there["path"], "line": there["line"], "id": None, "why": why, "level": level, "through": chain})
        for other, starts in nxt.items():
            inner = self.inside(other, starts)
            if hop < HOPS:
                self.spread(other, starts | inner, {}, seen | {other}, hop + 1)

    def inside(self, rid: str, starts: dict[int, tuple[str, list[dict]]]) -> dict[int, tuple[str, list[dict]]]:
        """What uses these places in their own repository."""
        g, out = self.places.graphs[rid], {}
        for sid, (level, chain) in list(starts.items())[:40]:
            if time.monotonic() > self.stop:
                self.cut = True
                break
            for group in impact.of_many(g, [sid], depth=4, limit=120)["levels"]:
                for i in group["items"]:
                    here = i["symbol"].get("id")
                    if i["test"] or here in starts or i["confidence"] < 0.5:
                        continue
                    now = _worst(level, _level(i["confidence"]))
                    way = [*chain, *({"repository": rid, "name": v["name"], "path": v["path"], "line": v["line"], "how": v["kind"]} for v in i["via"])]
                    last = i["via"][-1] if i["via"] else {"line": 1}
                    new = self.add(rid, ("symbol", here) if here else ("file", i["path"], 0), {"path": i["path"], "line": i["symbol"].get("start") or last["line"], "id": here, "why": i["why"], "level": now, "through": way})
                    if here and new:
                        out[here] = now, way
        return out


def reach(db: Session, project: Project, repo: Repository, symbol_id: int | None, path: str) -> dict:
    """The answer of ``GET /projects/{id}/impact``."""
    all_ = members(db, project)
    mine = next(m for m in all_ if m.repo.id == repo.id)
    g = graph_of(db, mine)
    made = linked(db, project.id, all_)
    walk = _Walk(db, all_, made)
    path = path.strip("/")
    if symbol_id is not None:
        s = g.symbol(symbol_id)
        start = g._with_members(s)
        own = impact.of_many(g, start)
        endpoints, ref, files, home = own["endpoints"], g.ref(s), {}, g.file_by_id(s.file_id).path
        public = s.exported or s.kind not in FUNCTION_KINDS
    else:
        own = impact.of_path(g, path)
        inside = g.files_under(path, impact.MAX_FILES)
        start = g.symbols_of([f.id for f in inside], 5000)
        files = {f.path: ("verified", []) for f in inside}
        endpoints, ref, home, public = own["contracts"], {}, path, True
    reached: dict[int, tuple[str, list[dict]]] = {i: ("verified", []) for i in start}
    count = {x["level"]: sum(not i["test"] for i in x["items"]) for x in own["levels"]}
    for x in own["levels"]:
        for i in x["items"]:
            if (sid := i["symbol"].get("id")) and not i["test"] and i["confidence"] >= 0.5:
                reached.setdefault(sid, (_level(i["confidence"]), [{"repository": repo.id, "name": v["name"], "path": v["path"], "line": v["line"], "how": v["kind"]} for v in i["via"]]))
    walk.spread(repo.id, reached, files, {repo.id})
    walk.places.prepare([(rid, i) for rid, rows in walk.items.items() for i in rows.values()])
    groups = []
    for rid, rows in walk.items.items():
        ordered = sorted(rows.values(), key=lambda i: (ORDER[i["level"]], len(i["through"]), i["path"], i["line"]))
        groups.append({"repository": walk.places.members[rid].ref, "level": ordered[0]["level"], "total": len(ordered), "items": [walk.places.show(rid, i) | {"why": i["why"], "level": i["level"], "through": i["through"]} for i in ordered[:MAX_ITEMS]]})
    groups.sort(key=lambda x: (ORDER[x["level"]], -x["total"], x["repository"]["name"]))
    return {"subject": {"repository": mine.ref, "symbol": ref, "path": home}, "inside": {"direct": count.get("direct", 0), "transitive": count.get("transitive", 0), "endpoints": len({(e["method"], e["path"]) for e in endpoints})},
            "repositories": groups, "unknown": _unknown(all_, made, repo, home, public, symbol_id is not None), "limits": _limits(made, walk, own)}


def _unknown(all_: list[Member], made: dict, repo: Repository, home: str, public: bool, one: bool) -> list[str]:
    out = []
    waiting = [m.repo.name for m in all_ if m.version is None]
    if waiting:
        out.append(f"{', '.join(waiting[:10])}: not finished indexing, so nothing is known about {'it' if len(waiting) == 1 else 'them'}.")
    names = {m.repo.id: m.repo.name for m in all_}
    whole: Counter = Counter()
    for x in made["links"]:
        folder = posixpath.dirname(x["target"]["path"])
        if one and public and x["to"] == repo.id and x["kind"] == "package" and x.get("hint") is not None and not x["target"]["id"] and (not folder or home.startswith(folder + "/")):
            whole[(x["from"], x["package"])] += 1
    out += [f"{names[a]} imports {p} in {n} place{'s' if n > 1 else ''} without showing which part it uses, so it can be affected as well." for (a, p), n in whole.most_common(5)]
    lost = Counter(u["repository"] for u in made["unmatched"] if u["kind"] == "api" and u["repository"] != repo.id)
    out += [f"{names[a]} sends {n} request{'s' if n > 1 else ''} that could not be tied to any repository here." for a, n in lost.most_common(5) if a in names]
    return out


def _limits(made: dict, walk: _Walk, own: dict) -> list[str]:
    out = [x for x in made["limits"] if not x.startswith("Not finished")]
    if own.get("truncated"):
        out.append("The change reaches so much inside its own repository that not everything was followed.")
    if walk.cut:
        out.append("The search was stopped early, so there can be more places.")
    return out


__all__ = ["LAYOUT", "Member", "Places", "answer", "graph_of", "known", "linked", "masked", "members", "reach"]
