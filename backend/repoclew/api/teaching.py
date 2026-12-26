"""Stories: one part of a repository explained as what, why, how, where and what if, for one of five levels."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..models import User
from ..security import current_user
from ..services import reasons
from ..services import story as stories
from ..services.graph import RepoGraph
from . import schemas as S
from .comprehension import MAX_ID, graph, soon

router = APIRouter()


@router.get("/repositories/{repo_id}/story")
def story(symbol_id: int | None = Query(None, ge=1, le=MAX_ID), path: str = Query("", max_length=1000), level: S.Level = "beginner", g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """The story of a function or type, of a file or folder, or without both of the whole repository."""
    with soon(user.id, "story"):
        return reasons.into(stories.tell(g, level, symbol_id, path), reasons.about(g, symbol_id, path))
