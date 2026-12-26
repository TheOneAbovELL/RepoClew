"""Projects that several people read: members, their roles, invitations, and reasons that a person writes down.

A role is decided in ``security.py`` and nowhere else. An invitation is a link that works once and for seven days; only its
hash is stored, and it reaches the server in the body of a request, so it is in no log.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Invitation, Project, ProjectMember, RuleSet, User, now
from ..security import audit, current_user, hit, owned_project, owned_repository, role_in
from ..services import reasons, rules
from ..services.graph import RepoGraph
from . import schemas as S
from .comprehension import MAX_ID, graph, soon

router = APIRouter()
MOST_MEMBERS, LASTS = 50, timedelta(days=7)
Id = Annotated[str, Path(max_length=40)]
Given = Literal["reader", "editor"]


class InvitationIn(BaseModel):
    role: Given = "reader"
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class RoleIn(BaseModel):
    role: Given


class CodeIn(BaseModel):
    code: str = Field(min_length=20, max_length=100)


class ReasonIn(BaseModel):
    symbol_id: int | None = Field(None, ge=1, le=MAX_ID)
    path: str = Field("", max_length=1000)
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


# ---- members ---------------------------------------------------------------------
@router.get("/projects/{project_id}/members")
def members(project_id: Id, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Who may see a project. Addresses and invitations are for the owner only."""
    p = owned_project(db, user, project_id, "reader")
    mine = p.owner_id == user.id
    rows = db.execute(select(User, ProjectMember).join(ProjectMember, ProjectMember.user_id == User.id).where(ProjectMember.project_id == p.id).order_by(ProjectMember.created_at)).all()
    owner = db.get(User, p.owner_id)
    who = lambda u: {"id": u.id, "name": u.name or "No name given", "you": u.id == user.id} | ({"email": u.email} if mine or u.id == user.id else {})  # noqa: E731
    waiting = db.scalars(select(Invitation).where(Invitation.project_id == p.id, Invitation.expires_at > now()).order_by(Invitation.created_at)) if mine else ()
    return {"role": role_in(db, user, p), "members": [who(owner) | {"role": "owner"}, *(who(u) | {"role": m.role, "since": m.created_at} for u, m in rows)],
            "invitations": [{"id": i.id, "role": i.role, "label": i.label, "expires_at": i.expires_at} for i in waiting]}


@router.patch("/projects/{project_id}/members/{user_id}")
def change_role(project_id: Id, user_id: Id, body: RoleIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    owned_project(db, user, project_id)
    m = db.get(ProjectMember, (project_id, user_id))
    if m is None:
        raise HTTPException(404, "This person is not a member.")
    m.role = body.role
    audit(db, "member_role", request, user.id, f"{project_id}:{user_id}:{body.role}")
    db.commit()
    return {"id": user_id, "role": m.role}


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204)
def remove_member(project_id: Id, user_id: Id, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    """The owner removes anybody; everybody can leave."""
    owned_project(db, user, project_id, "reader" if user_id == user.id else "owner")
    if not db.execute(delete(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)).rowcount:
        raise HTTPException(404, "This person is not a member.")
    audit(db, "member_removed", request, user.id, f"{project_id}:{user_id}")
    db.commit()


# ---- invitations -------------------------------------------------------------------
@router.post("/projects/{project_id}/invitations", status_code=201)
def invite(project_id: Id, body: InvitationIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Make a link for one person. It is shown once, because only its hash is kept."""
    p = owned_project(db, user, project_id)
    hit(db, f"invite:{user.id}", 60, 3600)
    db.execute(delete(Invitation).where(Invitation.project_id == p.id, Invitation.expires_at <= now()))
    if db.scalar(select(func.count()).select_from(Invitation).where(Invitation.project_id == p.id)) >= MOST_MEMBERS:
        raise HTTPException(409, "There are too many open invitations. Take one back first.")
    code = secrets.token_urlsafe(32)
    i = Invitation(project_id=p.id, role=body.role, label=body.label, token_hash=_digest(code), expires_at=now() + LASTS)
    db.add(i)
    audit(db, "invitation_made", request, user.id, f"{p.id}:{body.role}")
    db.commit()
    return {"id": i.id, "role": i.role, "label": i.label, "expires_at": i.expires_at, "link": f"{get_settings().public_url.rstrip('/')}/join/#{code}"}


@router.delete("/projects/{project_id}/invitations/{invitation_id}", status_code=204)
def take_back(project_id: Id, invitation_id: Id, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    owned_project(db, user, project_id)
    if not db.execute(delete(Invitation).where(Invitation.id == invitation_id, Invitation.project_id == project_id)).rowcount:
        raise HTTPException(404, "Invitation not found.")
    db.commit()


def _invitation(db: Session, user: User, code: str) -> tuple[Invitation, Project]:
    hit(db, f"join:{user.id}", 30, 3600)
    i = db.scalar(select(Invitation).where(Invitation.token_hash == _digest(code), Invitation.expires_at > now()))
    p = db.get(Project, i.project_id) if i is not None else None
    if p is None:
        raise HTTPException(404, "This invitation does not work any more. Ask for a new one.")
    return i, p


@router.post("/invitations/look")
def look(body: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """What an invitation leads to, before a person accepts it."""
    i, p = _invitation(db, user, body.code)
    return {"project": p.name, "owner": db.scalar(select(User.name).where(User.id == p.owner_id)) or "Somebody", "role": i.role, "already": role_in(db, user, p)}


@router.post("/invitations/accept")
def accept(body: CodeIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    i, p = _invitation(db, user, body.code)
    if role_in(db, user, p) is not None:
        return {"project_id": p.id}  # the invitation stays for the one it was meant for
    if db.scalar(select(func.count()).select_from(ProjectMember).where(ProjectMember.project_id == p.id)) >= MOST_MEMBERS:
        raise HTTPException(409, f"A project can have {MOST_MEMBERS} members.")
    if not db.execute(delete(Invitation).where(Invitation.id == i.id)).rowcount:  # somebody else was faster
        raise HTTPException(404, "This invitation does not work any more. Ask for a new one.")
    db.add(ProjectMember(project_id=p.id, user_id=user.id, role=i.role))
    audit(db, "member_joined", request, user.id, f"{p.id}:{i.role}")
    try:
        db.commit()
    except IntegrityError:  # two requests of the same person
        db.rollback()
    return {"project_id": p.id}


# ---- rules for dependencies ------------------------------------------------------------
@router.get("/repositories/{repo_id}/rules")
def read_rules(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """The rules of the repository, each with the places that break it in the current version."""
    with soon(user.id, "rules"):
        return rules.answer(g)


@router.post("/repositories/{repo_id}/rules/try")
def try_rules(body: S.RulesIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Check rules without keeping them."""
    with soon(user.id, "rules"):
        return {"rules": rules.check(g, [r.model_dump(by_alias=True) for r in body.rules]), "limits": rules.LIMITS}


@router.put("/repositories/{repo_id}/rules")
def write_rules(repo_id: str, body: S.RulesIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Replace the rules of the repository."""
    owned_repository(g.db, user, repo_id, "editor")
    g.db.merge(RuleSet(repository_id=g.repo.id, rules=[r.model_dump(by_alias=True) for r in body.rules], author=user.name or "Somebody", updated_at=now()))
    g.db.commit()
    with soon(user.id, "rules"):
        return rules.answer(g)


# ---- reasons -------------------------------------------------------------------------
@router.get("/repositories/{repo_id}/reasons")
def list_reasons(g: RepoGraph = Depends(graph)) -> list[dict]:
    return reasons.listing(g)


@router.put("/repositories/{repo_id}/reasons")
def write_reason(repo_id: str, body: ReasonIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Write down why a function, a file, a folder or the whole repository is the way it is. Replaces what was there."""
    owned_repository(g.db, user, repo_id, "editor")
    try:
        return reasons.write(g, user, body.symbol_id, body.path, body.text)
    except reasons.Full as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/repositories/{repo_id}/reasons/{reason_id}", status_code=204)
def delete_reason(repo_id: str, reason_id: Id, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    owned_repository(db, user, repo_id, "editor")
    reasons.remove(db, repo_id, reason_id)
