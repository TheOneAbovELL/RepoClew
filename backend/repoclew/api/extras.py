"""Git history, guided tours and the preview of a new name."""

from __future__ import annotations

import gzip
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response

from ..models import User
from ..security import current_user, owned_repository
from ..services import history as histories
from ..services import rename as renaming
from ..services import tours
from ..services.graph import RepoGraph
from . import schemas as S
from .comprehension import graph, soon

router = APIRouter()


@router.get("/repositories/{repo_id}/history")
def history(request: Request, path: str = Query("", max_length=1000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)):  # noqa: ANN201
    """Who changed what and how often, from the Git history that came with this version or an earlier one."""
    with soon(user.id, "history"):
        if path.strip("/"):
            return histories.answer(g, path)
        body = histories.everything(g)
    if "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(gzip.decompress(body), media_type="application/json")
    return Response(body, media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})


@router.post("/repositories/{repo_id}/rename")
def rename(body: S.RenameIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What a new name would change. Nothing is changed or stored."""
    with soon(user.id, "rename", limit=1):
        return renaming.preview(g, body.symbol_id, body.name, body.everything)


# ---- tours -----------------------------------------------------------------------
TourId = Annotated[str, Path(max_length=60)]


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except tours.Refused as exc:
        raise HTTPException(409 if isinstance(exc, tours.Full) else 422, str(exc)) from exc


@router.get("/repositories/{repo_id}/tours")
def list_tours(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Tours made from the analysis, and those that the person wrote."""
    with soon(user.id, "tours"):
        return tours.listing(g, user.id)


@router.get("/repositories/{repo_id}/tours/{tour_id}")
def read_tour(tour_id: TourId, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    with soon(user.id, "tours"):
        return tours.tour(g, user.id, tour_id)


@router.post("/repositories/{repo_id}/tours", status_code=201)
def add_tour(body: S.TourIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    with soon(user.id, "tours"), _refusals():
        return tours.create(g, user.id, body.title, body.text, [s.model_dump() for s in body.stops])


@router.patch("/repositories/{repo_id}/tours/{tour_id}")
def edit_tour(repo_id: str, tour_id: TourId, body: S.TourPatch, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    if body.shared:
        owned_repository(g.db, user, repo_id, "editor")
    with soon(user.id, "tours"), _refusals():
        return tours.change(g, user.id, tour_id, body.title, body.text, [s.model_dump() for s in body.stops] if body.stops is not None else None, body.shared)


@router.delete("/repositories/{repo_id}/tours/{tour_id}", status_code=204)
def delete_tour(tour_id: TourId, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> None:
    tours.remove(g, user.id, tour_id)
