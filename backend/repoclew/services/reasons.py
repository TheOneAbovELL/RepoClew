"""Why code is the way it is, in the words of a person of the project. Shown as written by them, never as a fact from the source.

A reason belongs to a path and a qualified name, so it follows a function when lines move and stays when the function is changed.
What was written is then marked, because it may describe the code of before.
"""

from __future__ import annotations

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Reason, Symbol, User, now
from .graph import NotFound, RepoGraph

MOST = 2000


class Full(ValueError):
    pass


def _name(g: RepoGraph, s: Symbol) -> str:
    parts = [s.name]
    while s.parent_id and len(parts) < 10:
        s = g.symbol(s.parent_id)
        parts.append(s.name)
    return ".".join(reversed(parts))[:400]


def _hash(g: RepoGraph, path: str, s: Symbol | None) -> str:
    if s is not None:
        text = g.lines(g.file_by_id(s.file_id), s.start_line, s.end_line)
        return hashlib.sha256("\n".join(line.strip() for line in text.splitlines() if line.strip()).encode()).hexdigest()
    if path:
        try:
            return g.file(path).sha[:64]
        except NotFound:  # a folder changes all the time
            return ""
    return ""


def _place(g: RepoGraph, symbol_id: int | None, path: str) -> tuple[str, str, Symbol | None]:
    if symbol_id is not None:
        s = g.symbol(symbol_id)
        return g.file_by_id(s.file_id).path, _name(g, s), s
    path = path.strip("/")
    if path and not g.files_under(path, 1):
        raise NotFound(f"There is no file or folder “{path}” in this version.")
    return path, "", None


def _find(g: RepoGraph, path: str, name: str) -> Reason | None:
    return g.db.scalar(select(Reason).where(Reason.repository_id == g.repo.id, Reason.path == path, Reason.name == name))


def out(r: Reason, code_hash: str) -> dict:
    return {"id": r.id, "path": r.path, "name": r.name, "text": r.text, "author": r.author or "Somebody", "at": r.updated_at, "changed": bool(r.code_hash and code_hash and r.code_hash != code_hash)}


def about(g: RepoGraph, symbol_id: int | None, path: str) -> dict | None:
    path, name, s = _place(g, symbol_id, path)
    r = _find(g, path, name)
    return out(r, _hash(g, path, s)) if r is not None else None


def write(g: RepoGraph, user: User, symbol_id: int | None, path: str, text: str) -> dict:
    path, name, s = _place(g, symbol_id, path)
    code = _hash(g, path, s)
    r = _find(g, path, name)
    if r is None:
        if g.db.scalar(select(func.count()).select_from(Reason).where(Reason.repository_id == g.repo.id)) >= MOST:
            raise Full(f"A repository can hold {MOST:,} reasons.")
        r = Reason(repository_id=g.repo.id, path=path, name=name)
    r.text, r.user_id, r.author, r.code_hash, r.updated_at = text, user.id, user.name or user.email.split("@")[0], code, now()
    g.db.add(r)
    g.db.commit()
    return out(r, r.code_hash)


def remove(db: Session, repo_id: str, reason_id: str) -> None:
    r = db.scalar(select(Reason).where(Reason.id == reason_id, Reason.repository_id == repo_id))
    if r is None:
        raise NotFound("Reason not found.")
    db.delete(r)
    db.commit()


def listing(g: RepoGraph) -> list[dict]:
    rows = g.db.scalars(select(Reason).where(Reason.repository_id == g.repo.id).order_by(Reason.path, Reason.name)).all()
    here = {p for p, *_ in g.file_table().items()} if rows else set()
    return [out(r, "") | {"gone": bool(r.path) and r.path not in here and not any(p.startswith(r.path + "/") for p in here)} for r in rows]


def into(story: dict, reason: dict | None) -> dict:
    """The reason stands first in "why it exists", marked as the words of a person."""
    story["reason"] = reason
    if reason is None:
        return story
    point = {"text": reason["text"], "path": "", "line": 1, "certainty": "", "source": "person", "author": reason["author"], "at": reason["at"], "changed": reason["changed"]}
    why = next((x for x in story["sections"] if x["key"] == "why"), None)
    if why is None:
        why = {"key": "why", "title": "Why it exists", "points": []}
        story["sections"].insert(min(1, len(story["sections"])), why)
    why["points"].insert(0, point)
    story["unknown"] = [x for x in story["unknown"] if not x.lower().startswith("why")]
    return story
