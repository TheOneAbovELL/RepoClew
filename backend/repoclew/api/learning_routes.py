"""What helps a person to learn a repository: its technologies, a lesson about its architecture, and ways to go through it."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from ..models import User
from ..security import current_user
from ..services import architecture_lesson, learning_path, technologies
from ..services.graph import RepoGraph
from . import schemas as S
from .comprehension import MAX_LINE, graph, soon

router = APIRouter()
Short = Annotated[str, StringConstraints(max_length=1000)]


def _small(v: dict) -> dict:
    if len(v) > 8:
        raise ValueError("A place has at most eight values.")
    return v


class BookmarkIn(BaseModel):
    title: S.TourTitle
    path: str = Field(min_length=1, max_length=1000)
    line: int = Field(1, ge=1, le=MAX_LINE)
    end: int = Field(1, ge=1, le=MAX_LINE)


class PlaceIn(BaseModel):
    title: S.TourTitle
    kind: Literal["story", "technologies", "architecture", "lesson", "tour", "flow", "change", "file", "map"]
    target: Annotated[dict[Annotated[str, StringConstraints(max_length=40)], Annotated[int, Field(ge=0, le=2**53)] | Short | None], AfterValidator(_small)] = Field(default_factory=dict)


@router.get("/repositories/{repo_id}/technologies")
def list_technologies(level: S.Level = "beginner", g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """What the project is built with, only what its files prove."""
    with soon(user.id, "learning"):
        return technologies.answer(g, level)


@router.get("/repositories/{repo_id}/technologies/places")
def technology_places(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> list[dict]:
    """Every technology with the files that show it, so that the map can point them out."""
    with soon(user.id, "learning"):
        return technologies.places(g)


@router.get("/repositories/{repo_id}/architecture-lesson")
def read_architecture_lesson(level: S.Level = "beginner", g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """A lesson to be read beside the map. Chapters without facts are left out."""
    with soon(user.id, "learning"):
        return architecture_lesson.answer(g, level)


@router.get("/repositories/{repo_id}/learning")
def read_learning(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Ways to go through the repository, with what this person did, marked and visited."""
    with soon(user.id, "learning"):
        return learning_path.answer(g, user.id)


@router.put("/repositories/{repo_id}/learning/steps/{key}")
def finish_step(body: S.LessonDone, key: str = Path(max_length=80), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    with soon(user.id, "learning"):
        return learning_path.finish(g, user.id, key, body.done)


@router.post("/repositories/{repo_id}/learning/bookmarks", status_code=201)
def add_bookmark(body: BookmarkIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    return learning_path.add_bookmark(g, user.id, body.title, body.path, body.line, max(body.line, body.end))


@router.delete("/repositories/{repo_id}/learning/bookmarks/{bookmark_id}", status_code=204)
def delete_bookmark(bookmark_id: str = Path(max_length=40), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> None:
    learning_path.remove_bookmark(g, user.id, bookmark_id)


@router.put("/repositories/{repo_id}/learning/place")
def remember_place(body: PlaceIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Where this person is now, so that they can go on there later."""
    return learning_path.visit(g, user.id, body.title, body.kind, body.target)
