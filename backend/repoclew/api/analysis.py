"""Analysis inside a function, and summaries at every level."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ..ai import summaries
from ..models import User
from ..security import current_user, hit, slot
from ..services import behaviour as behaviours
from ..services import compare, flows, github, pending, trace
from ..services import map as maps
from ..services import side_by_side as beside
from ..services.graph import RepoGraph
from ..services.patch import MAX_TEXT
from . import schemas as S
from .comprehension import MAX_ID, MAX_LINE, Id, graph

router = APIRouter()


@router.get("/repositories/{repo_id}/control-flow")
def control_flow(path: str = Query(max_length=1000), line: int = Query(ge=1, le=MAX_LINE), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """The control-flow graph of the function around a line."""
    with slot(g.db, user.id, "control-flow"):
        return g.control_flow(path, line)


@router.get("/repositories/{repo_id}/data-flow")
def data_flow(path: str = Query(max_length=1000), line: int = Query(ge=1, le=MAX_LINE), name: str = Query("", max_length=200), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Where a variable gets its values and where they go. Without a name, only the variables are listed."""
    with slot(g.db, user.id, "data-flow"):
        return g.data_flow(path, line, name)


@router.get("/repositories/{repo_id}/trace")
def trace_value(path: str = Query(max_length=1000), line: int = Query(ge=1, le=MAX_LINE), name: str = Query("", max_length=200), direction: str = Query("forward", pattern="^(forward|backward)$"), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Where a value goes, or where it comes from, across functions."""
    with slot(g.db, user.id, "trace"):
        return g.trace(path, line, name, direction)


@router.get("/repositories/{repo_id}/reach")
def reach(path: str = Query("", max_length=1000), line: int = Query(0, ge=0, le=MAX_LINE), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Values from outside that reach a database, a file, another program, the network, an answer or a page. Without a path, from the endpoints."""
    with slot(g.db, user.id, "trace"):
        return trace.reaches(g, path, line)


@router.get("/repositories/{repo_id}/behaviour/{symbol_id}")
def behaviour(symbol_id: Id, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What a function or class does: effects, errors, what it needs and what it guarantees."""
    with slot(g.db, user.id, "behaviour"):
        return behaviours.behaviour(g, g.symbol(symbol_id))


@router.get("/repositories/{repo_id}/compare")
def compare_versions(first: int | None = Query(None, alias="from", ge=1, le=MAX_LINE), second: int | None = Query(None, alias="to", ge=1, le=MAX_LINE), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What changed between two stored versions, and what that can break. Without numbers, the last two."""
    with slot(g.db, user.id, "compare", limit=1):
        return compare.between(g, first, second)


@router.get("/repositories/{repo_id}/lifecycle")
def lifecycle(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What happens when the application starts."""
    with slot(g.db, user.id, "lifecycle"):
        return g.lifecycle()


@router.get("/repositories/{repo_id}/impact")
def impact_of_path(path: str = Query("", max_length=1000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What relies on a file or a folder from outside it."""
    with slot(g.db, user.id, "impact"):
        return g.impact_of_path(path)


@router.get("/repositories/{repo_id}/summary")
def summary(level: str = Query("repository", pattern="^(repository|module|file|symbol)$"), key: str = Query("", max_length=1000), ai: bool = True, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """One step of the hierarchy. Wording comes from a model only where the owner allowed it."""
    if ai and g.repo.ai_enabled:
        hit(g.db, f"summary:{user.id}", 120, 60)
    with slot(g.db, user.id, "summary"):
        return summaries.summarise(g, level, key, user, ai)


@router.get("/repositories/{repo_id}/map")
def repository_map(opened: str = Query("", alias="open", max_length=8000), root: str = Query("", max_length=2000), edges: str = Query("", pattern="^(|all)$"), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """The system as one canvas: the parts that are opened, and how they are linked."""
    with slot(g.db, user.id, "map"):
        return maps.view(g, [k for k in opened.split(",") if k], root, edges == "all")


@router.get("/repositories/{repo_id}/connection")
def connection(source: str = Query(alias="from", min_length=1, max_length=2000), target: str = Query(alias="to", min_length=1, max_length=2000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """How one part reaches another, with the line of every step."""
    with slot(g.db, user.id, "connection"):
        return maps.connection(g, source, target)


@router.get("/repositories/{repo_id}/side-by-side")
def side_by_side(a: str = Query(min_length=1, max_length=2000), b: str = Query(min_length=1, max_length=2000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Two folders, packages or files compared: size, purpose, what they rely on, and what connects them."""
    with slot(g.db, user.id, "side-by-side"):
        return beside.compare(g, a, b)


@router.get("/repositories/{repo_id}/catalogue")
def catalogue(symbol_id: int | None = Query(None, ge=1, le=MAX_ID), kind: str = Query("", pattern="^(|start|action|endpoint|event|command|function)$"), limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0, le=100_000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """The main behaviours of the program, best first. With a symbol: every flow that passes through it, and the step it has there."""
    with slot(g.db, user.id, "catalogue"):
        return flows.listing(g, symbol_id, kind, limit, offset)


@router.post("/repositories/{repo_id}/impact/diff")
def impact_of_diff(body: S.DiffIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What a change that is not imported yet can break. The diff is read against the current version and is not kept."""
    with slot(g.db, user.id, "impact"):
        return pending.of_diff(g, body.diff)


def _home(g: RepoGraph) -> str:
    return g.repo.source_ref if g.repo.source == "github" else ""


@router.get("/repositories/{repo_id}/pulls")
def open_pulls(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Open pull requests of a repository that was imported from GitHub."""
    if not (home := _home(g)):
        return {"repository": "", "pulls": []}
    hit(g.db, f"github-read:{user.id}", 60, 600)
    try:
        return {"repository": home, "pulls": github.list_pulls(home, user.id)}
    except github.GithubError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/repositories/{repo_id}/impact/pull")
def impact_of_pull(body: S.PullIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What a pull request on GitHub can break. It is read once with the rights of this person; nothing is stored or written there."""
    hit(g.db, f"github-read:{user.id}", 60, 600)
    try:
        repo, number = github.parse_pull(body.pull, _home(g))
        about, diff = github.read_pull(repo, number, user.id, MAX_TEXT)
    except github.GithubError as exc:
        raise HTTPException(400, str(exc)) from exc
    with slot(g.db, user.id, "impact"):
        out = pending.of_diff(g, diff)
    here = g.v.commit_sha or ""
    same = bool(here) and here == about["base_sha"]
    return out | {"pull": about | {"repository": repo, "address": f"https://github.com/{repo}/pull/{number}", "same_base": same, "own": repo == _home(g)}}

