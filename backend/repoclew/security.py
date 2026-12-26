"""Passwords, sessions, encryption, rate limits and the single place where repository access is decided."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from functools import lru_cache
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuditLog, AuthSession, Project, ProjectMember, RateCounter, Repository, User, now

COOKIE, OLD_COOKIE = "repoclew_session", "codescope_session"  # the old one keeps people signed in after an upgrade
_hasher = PasswordHasher()


@lru_cache
def _dummy() -> str:
    return _hasher.hash("timing-equaliser")


def hash_password(p: str) -> str:
    return _hasher.hash(p)


def verify_password(p: str, stored: str | None) -> bool:
    try:
        ok = _hasher.verify(stored or _dummy(), p)
    except (VerificationError, InvalidHashError):
        return False
    return ok and stored is not None


def _derive(purpose: str) -> bytes:
    return hmac.new(get_settings().secret_key.encode(), purpose.encode(), hashlib.sha256).digest()


def encrypt(value: str) -> str:
    return Fernet(base64.urlsafe_b64encode(_derive("credentials"))).encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    try:
        return Fernet(base64.urlsafe_b64encode(_derive("credentials"))).decrypt(value.encode()).decode()
    except InvalidToken:  # the secret key was changed
        return None


def sign(value: str) -> str:
    return value + "." + hmac.new(_derive("state"), value.encode(), hashlib.sha256).hexdigest()[:32]


def unsign(signed: str) -> str | None:
    value, _, _ = signed.rpartition(".")
    return value if value and hmac.compare_digest(sign(value), signed) else None


def seal(purpose: str, about: str, data: bytes) -> bytes:
    """Put a signature in front of data that is kept in storage and must come from this installation. ``about`` says what
    the data belongs to, so that it cannot be exchanged for other sealed data."""
    return hmac.new(_derive(f"seal:{purpose}:{about}"), data, hashlib.sha256).digest() + data


def unseal(purpose: str, about: str, sealed: bytes) -> bytes | None:
    data = sealed[32:]
    return data if hmac.compare_digest(seal(purpose, about, data), sealed) else None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    """The caller's address. The last forwarded entry is the one our own proxy added; the rest is the caller's claim."""
    if get_settings().trust_proxy and (fwd := ",".join(request.headers.getlist("x-forwarded-for")).strip(", ")):
        return fwd.split(",")[-1].strip()[:64]
    return request.client.host if request.client else "unknown"


def session_token(request: Request) -> str | None:
    return request.cookies.get(COOKIE) or request.cookies.get(OLD_COOKIE)


def start_session(db: Session, user: User, request: Request) -> str:
    """Always a new token. The session this browser was using, if any, ends here."""
    token = secrets.token_urlsafe(32)
    if old := session_token(request):
        db.execute(delete(AuthSession).where(AuthSession.token_hash == _digest(old)))
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at < now()))
    db.add(AuthSession(user_id=user.id, token_hash=_digest(token), user_agent=request.headers.get("user-agent", "")[:300], expires_at=now() + timedelta(days=get_settings().session_days)))
    return token


def current_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    token = session_token(request)
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token))) if token else None
    if s is None or s.expires_at < now():
        raise HTTPException(401, "Please sign in to continue.")
    if now() - s.last_seen_at > timedelta(minutes=10):
        s.last_seen_at = now()
        db.commit()
    return s


def current_user(s: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> User:
    user = db.get(User, s.user_id)
    if user is None:
        raise HTTPException(401, "Please sign in to continue.")
    return user


Role = Literal["reader", "editor", "owner"]
ROLES: dict[str, int] = {"reader": 0, "editor": 1, "owner": 2}


def role_in(db: Session, user: User, project: Project) -> str | None:
    if project.owner_id == user.id:
        return "owner"
    role = db.scalar(select(ProjectMember.role).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user.id))
    return role if role in ("reader", "editor") else None


def _allowed(db: Session, user: User, project: Project | None, need: Role, missing: str) -> Project:
    """Strangers cannot tell a project of others from one that does not exist. Members are told what they may not do."""
    role = role_in(db, user, project) if project is not None else None
    if project is None or role is None:
        raise HTTPException(404, missing)
    if ROLES[role] < ROLES[need]:
        raise HTTPException(403, "Only the owner of this project can do that." if need == "owner" else "You can read this project but not change it. Ask its owner for the role of an editor.")
    return project


def owned_project(db: Session, user: User, project_id: str, need: Role = "owner") -> Project:
    """A project in which this person has at least the role ``need``. Without a word from the route, only the owner gets in."""
    return _allowed(db, user, db.get(Project, project_id), need, "Project not found.")


def owned_repository(db: Session, user: User, repo_id: str, need: Role = "owner") -> Repository:
    """The only way API code reaches a repository. Someone else's looks exactly like a missing one."""
    r = db.get(Repository, repo_id)
    _allowed(db, user, db.get(Project, r.project_id) if r is not None else None, need, "Repository not found.")
    return r


def visible_projects(user: User):  # noqa: ANN201
    """A condition for every project that this person may read."""
    return or_(Project.owner_id == user.id, Project.id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)))


def hit(db: Session, key: str, limit: int, seconds: int) -> None:
    """Count one use of ``key``; refuse with 429 above ``limit`` per window."""
    window = (int(time.time()) // seconds + 1) * seconds  # the moment it ends, so that housekeeping can tell what is old
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert  # loaded only when it is the database in use
    else:
        from sqlalchemy.dialects.sqlite import insert
    stmt = insert(RateCounter).values(key=key[:160], window=window, count=1)
    stmt = stmt.on_conflict_do_update(index_elements=["key", "window"], set_={"count": RateCounter.count + 1}).returning(RateCounter.count)
    count = db.scalar(stmt)
    if count == 1:
        db.execute(delete(RateCounter).where(RateCounter.key == key[:160], RateCounter.window < window))
    db.commit()
    if count > limit:
        wait = seconds - int(time.time()) % seconds
        raise HTTPException(429, f"Too many requests. Try again in {wait if wait < 90 else round(wait / 60)} {'seconds' if wait < 90 else 'minutes'}.", headers={"Retry-After": str(wait)})


_slots: dict[tuple[str, str], list[float]] = defaultdict(list)
_slots_lock = threading.Lock()
SLOT_SECONDS = 900.0  # an entry this old was leaked, not slow


@contextmanager
def slot(_: object, user_id: str, name: str, limit: int = 3) -> Iterator[None]:
    """Let one person run only ``limit`` heavy requests at once; refuse the next with 429.

    Counted per API process, in memory. In a streaming answer, use it inside the generator,
    so that it is released when the stream ends or the client goes away.
    """
    key, mine = (user_id, name), time.monotonic()
    with _slots_lock:
        _slots[key] = [t for t in _slots[key] if mine - t < SLOT_SECONDS]
        if len(_slots[key]) >= limit:
            raise HTTPException(429, "You have several requests of this kind running already. Wait for one to finish.", headers={"Retry-After": "2"})
        _slots[key].append(mine)
    try:
        yield
    finally:
        with _slots_lock:
            if mine in _slots[key]:
                _slots[key].remove(mine)
            if not _slots[key]:
                del _slots[key]


def audit(db: Session, action: str, request: Request | None = None, user_id: str | None = None, target: str = "") -> None:
    db.add(AuditLog(user_id=user_id, action=action, target=target[:200], ip=client_ip(request) if request else ""))
