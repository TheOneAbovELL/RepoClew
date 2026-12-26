"""Works out what the first lesson needs at the end of an import, so that nobody waits for it.

It runs after the version is published: people can already read the repository, and a failure here costs nothing,
because every part is worked out on its first request anyway.
"""

from __future__ import annotations

import logging
import time

from ..db import session_scope
from ..models import Repository
from . import architecture_lesson, learning_path, technologies
from .graph import NotFound, RepoGraph

log = logging.getLogger("repoclew.prepare")
PARTS = (technologies.facts, architecture_lesson.facts, learning_path.paths)


def prepare(repo_id: str) -> None:
    started = time.perf_counter()
    with session_scope() as db:
        try:
            g = RepoGraph.current(db, db.get(Repository, repo_id))
            for part in PARTS:
                part(g)
        except (NotFound, AttributeError):  # deleted meanwhile
            return
    log.info("Lessons of repository %s are ready after %.1f s", repo_id, time.perf_counter() - started)


def keys(repo_id: str, version_id: str) -> list[str]:
    """Where the prepared facts of a version are stored."""
    return [technologies.fact_key(repo_id, version_id, what, layout) for what, layout in (("technologies", technologies.LAYOUT), ("architecture", architecture_lesson.LAYOUT), ("learning-paths", learning_path.facts_layout()))]
