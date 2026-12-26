"""Several repositories in one project: how they are connected, one search over all, and what a change reaches in the others."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Project, User
from ..security import current_user, owned_project, owned_repository
from ..services import system_lesson, workspace, workspace_search
from . import schemas as S
from .comprehension import MAX_ID, soon

router = APIRouter()


def project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Project:
    return owned_project(db, user, project_id, "reader")


@router.get("/projects/{project_id}/connections")
def connections(p: Project = Depends(project), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """What connects the repositories of a project, with both ends and how sure each link is."""
    with soon(user.id, "workspace", limit=2):
        return workspace.answer(db, p)


@router.get("/projects/{project_id}/lesson")
def lesson(level: S.Level = "beginner", p: Project = Depends(project), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """How the repositories of a project work together, as a lesson. Without at least two finished repositories it has no chapters."""
    with soon(user.id, "workspace", limit=2):
        return system_lesson.answer(db, p, level)


@router.get("/projects/{project_id}/search")
def search(q: str = Query(min_length=1, max_length=200), kind: str = Query("", pattern="^(|symbol|file|endpoint|data|event|setting|package|text)$"), repository: str = Query("", max_length=32), limit: int = Query(20, ge=1, le=100),
           p: Project = Depends(project), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """One search over all repositories of a project."""
    if repository:
        _inside(db, user, p, repository)
    with soon(user.id, "workspace-search"):
        return workspace_search.search(db, p, q, kind, repository, limit)


@router.get("/projects/{project_id}/impact")
def impact(repository: str = Query(min_length=1, max_length=32), symbol_id: int | None = Query(None, ge=1, le=MAX_ID), path: str = Query("", max_length=1000), p: Project = Depends(project), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """What a change to a symbol, a file or a folder of one repository reaches in the others."""
    r = _inside(db, user, p, repository)
    if symbol_id is None and not path.strip("/"):
        raise HTTPException(422, "Give a symbol_id or a path.")
    with soon(user.id, "workspace", limit=2):
        return workspace.reach(db, p, r, symbol_id, path)


def _inside(db: Session, user: User, p: Project, repo_id: str):  # noqa: ANN202
    """A repository of this project. One of another project looks like a missing one, also when it belongs to the same person."""
    r = owned_repository(db, user, repo_id, "reader")
    if r.project_id != p.id:
        raise HTTPException(404, "Repository not found.")
    return r
