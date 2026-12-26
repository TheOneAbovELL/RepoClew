"""One thing explained in a fixed order: what it is, why it exists, how it works, where it belongs, and what if it fails or changes.

Everything comes from the index and from the syntax tree; no model is asked. The facts about a subject are gathered once
and kept for the version, so that switching between the levels costs almost nothing.
"""

from __future__ import annotations

import copy

from ..intel import ENGINE_VERSION
from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..intel.texts import say
from ..models import Symbol
from . import analysis_jobs, story_code, story_facts, story_place
from .analysis_jobs import Bounded
from .graph import NotFound, RepoGraph
from .story_text import LEVELS, Story

TITLES = {"what": say("story.what-it-does"), "why": say("story.why-it-exists"), "how": say("story.how-it-works"), "where": say("story.where-it-belongs"), "whatif": say("story.what-if-it-fails-or-changes")}
_facts, _stories = Bounded(64), Bounded(400)
_BRIEF = ("id", "name", "kind", "path", "start", "end")


def _subject(g: RepoGraph, s: Symbol) -> Symbol | None:
    """A function or a type. A key, a variable or a heading is told by what is around it."""
    for _ in range(20):
        if s.kind in FUNCTION_KINDS | TYPE_KINDS:
            return s
        if not s.parent_id:
            return None
        s = g.symbol(s.parent_id)
    return None


def _kept(key: tuple, make) -> dict:  # noqa: ANN001
    hit = _facts.get(key)
    if hit is None:
        hit = make()
        _facts.put(key, hit)
    return hit


def _said(k: dict, about: dict[int, str]) -> None:
    """Give each step of the flow the description that its author wrote."""
    for s in [*k["way"]["before"], *k["way"].get("above", []), *k["way"].get("below", []), *(k["way"]["flow"].get("steps", []) if k["way"]["flow"] else [])]:
        s["said"] = about.get(s["id"], "") if s["id"] else ""


def _descriptions(g: RepoGraph, k: dict) -> dict[int, str]:
    ids = {s["id"] for s in [*k["way"]["before"], *(k["way"]["flow"].get("steps", []) if k["way"]["flow"] else [])] if s["id"]}
    return {i: story_facts.tidy(s.summary, 150) for i, s in g.load(ids).items() if s.summary_source == "documentation"}


def _code_facts(g: RepoGraph, s: Symbol) -> dict:
    k = story_facts.gather(g, s)
    _said(k, _descriptions(g, k))
    return k


def _place_facts(g: RepoGraph, path: str) -> dict:
    k = story_place.gather(g, path)
    _said(k, _descriptions(g, k))
    return k


def tell(g: RepoGraph, level: str, symbol_id: int | None = None, path: str = "") -> dict:
    """The story of a function, a type, a file, a folder, or without both the whole repository."""
    level = level if level in LEVELS else "beginner"
    s = _subject(g, g.symbol(symbol_id)) if symbol_id is not None else None
    if symbol_id is not None and s is None:
        path = g.file_by_id(g.symbol(symbol_id).file_id).path
    path = path.strip("/")
    key = (g.v.id, ENGINE_VERSION, f"s{s.id}" if s is not None else f"p{path}")
    ready = _stories.get((*key, level))
    if ready is not None:
        return copy.deepcopy(ready)
    if s is not None:
        out = _of_symbol(g, s, level, key)
    elif path:
        if not g.files_under(path, 1):
            raise NotFound(f"There is no file or folder “{path}” in this version.")
        out = _of_path(g, path, level, key)
    else:
        k = _kept(key, lambda: story_place.gather_all(g))
        st = Story(level, {"title": k["ov"]["name"] or g.repo.name, "kind": "repository", "path": "", "start": 1, "end": 1, "symbol": {}})
        story_place.tell_repository(st, k)
        out = st.out(TITLES | {"what": say("story.what-it-is")})
    _stories.put((*key, level), out)
    return copy.deepcopy(out)


def _of_symbol(g: RepoGraph, s: Symbol, level: str, key: tuple) -> dict:
    k = _kept(key, lambda: _code_facts(g, s))
    r = k["ref"]
    st = Story(level, {"title": r["name"], "kind": "type" if k["is_type"] else "function", "path": r["path"], "start": r["start"], "end": r["end"], "symbol": {a: r[a] for a in _BRIEF}})
    told = analysis_jobs.explain(g, g.file_by_id(s.file_id), s.start_line, s.end_line, level)
    story_code.tell(st, k, told)
    return st.out(TITLES | ({"what": say("story.what-it-is")} if k["is_type"] else {}))


def _of_path(g: RepoGraph, path: str, level: str, key: tuple) -> dict:
    k = _kept(key, lambda: _place_facts(g, path))
    own = k["files"][0]
    st = Story(level, {"title": path.rsplit("/", 1)[-1], "kind": "file" if k["single"] else "folder", "path": path, "start": 1, "end": max(1, own["lines"]) if k["single"] else 1, "symbol": {}})
    story_place.tell_place(st, k)
    return st.out(TITLES | {"what": say("story.what-is-in-it")})


__all__ = ["LEVELS", "TITLES", "tell"]
