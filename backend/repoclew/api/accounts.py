"""Accounts, sessions, GitHub connection and usage."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import Integer, cast, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..ai.comprehension import tokens_today
from ..ai.providers import get_provider
from ..config import get_settings
from ..db import get_db
from ..models import AuthSession, GithubCredential, Project, Repository, UsageRecord, User, now
from ..security import (
    COOKIE,
    OLD_COOKIE,
    audit,
    client_ip,
    current_session,
    current_user,
    encrypt,
    hash_password,
    hit,
    sign,
    start_session,
    unsign,
    verify_password,
)
from ..services import github, mail, semantic
from . import schemas as S
from .repositories import delete_files, erase

router = APIRouter()


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "plan": u.plan, "preferences": u.preferences, "email_verified": u.email_verified_at is not None, "created_at": u.created_at}


def _set_cookie(res: Response, token: str) -> None:
    s = get_settings()
    res.set_cookie(COOKIE, token, max_age=s.session_days * 86400, httponly=True, samesite="lax", secure=s.secure_cookies, path="/")


@router.get("/config")
def public_config() -> dict:
    """What the interface needs to know before anyone signs in."""
    s, p = get_settings(), get_provider()
    return {"registration_open": s.registration_open, "ai": {"configured": p is not None, "label": p.label if p else "", "model": p.model if p else ""}, "semantic_search": semantic.enabled(),
            "mail": mail.enabled(), "github_oauth": bool(s.github_client_id and s.github_client_secret), "support_email": s.support_email,
            "limits": {"upload_mb": s.max_upload_mb, "files": s.max_files, "file_mb": s.max_file_mb, "unpacked_mb": s.max_unpacked_mb}}


@router.post("/auth/register", status_code=201)
def register(body: S.Register, request: Request, response: Response, later: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    if not get_settings().registration_open:
        raise HTTPException(403, "New accounts are not being accepted on this server.")
    hit(db, f"register:{client_ip(request)}", 10, 3600)
    user = User(email=body.email, name=body.name, password_hash=hash_password(body.password), preferences={})
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if get_settings().require_verified_email:  # the same answer as for a new address, so that nobody learns who has an account
            if mail_allowed(db, body.email):
                later.add_task(mail.send_exists, body.email)
            return {"confirm": True}
        raise HTTPException(409, "An account with this email already exists. Try signing in.") from exc
    if mail.enabled():
        later.add_task(mail.send_verification, body.email)
    if get_settings().require_verified_email:
        audit(db, "register", request, user.id)
        db.commit()
        return {"confirm": True}
    token = start_session(db, user, request)
    audit(db, "register", request, user.id)
    db.commit()
    _set_cookie(response, token)
    return user_out(user)


@router.post("/auth/login")
def login(body: S.Login, request: Request, response: Response, later: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    ip = client_ip(request)
    hit(db, f"login-ip:{ip}", 30, 900)
    hit(db, f"login:{ip}:{body.email}", 10, 900)
    hit(db, f"login-all:{body.email}", 100, 900)  # high: a stranger must not be able to lock the owner out cheaply
    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(body.password, user.password_hash if user else None):
        audit(db, "login_failed", request, user.id if user else None)
        db.commit()
        raise HTTPException(401, "The email or password is not correct.")
    if get_settings().require_verified_email and user.email_verified_at is None:  # only somebody who knows the password gets here
        if mail_allowed(db, body.email):
            later.add_task(mail.send_verification, body.email)
        return JSONResponse({"detail": "Confirm your address first. We have sent you the link again."}, 403, background=later)
    token = start_session(db, user, request)
    audit(db, "login", request, user.id)
    db.commit()
    _set_cookie(response, token)
    return user_out(user)


def mail_allowed(db: Session, email: str) -> bool:
    """At most three messages an hour to one address, whoever asks. Beyond that nothing is sent, and nobody is told."""
    try:
        hit(db, f"mail:{email}", 3, 3600)
    except HTTPException:
        return False
    return True


@router.post("/auth/forgot", status_code=202)
def forgot(body: S.Forgot, request: Request, later: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    """Send a link for a new password. The answer is the same whether there is such an account or not, and the message leaves after it."""
    if not mail.enabled():
        raise HTTPException(404, "This server cannot send e-mail. Ask the person who runs it for a new password.")
    hit(db, f"forgot:{client_ip(request)}", 20, 3600)
    if mail_allowed(db, body.email):
        later.add_task(mail.send_reset, body.email)
    return {"sent": True}


@router.post("/auth/reset", status_code=204)
def reset(body: S.Reset, request: Request, db: Session = Depends(get_db)) -> None:
    """Set a new password with a link from an e-mail. Everybody who was signed in to this account is signed out."""
    hit(db, f"reset:{client_ip(request)}", 20, 3600)
    user = mail.take(db, body.token, "reset")
    if user is None:
        db.commit()
        raise HTTPException(400, "This link does not work any more. Ask for a new one.")
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or now()  # the link arrived there
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    audit(db, "password_reset", request, user.id)
    db.commit()


@router.post("/auth/verify", status_code=204)
def verify(body: S.Verify, request: Request, db: Session = Depends(get_db)) -> None:
    hit(db, f"verify:{client_ip(request)}", 30, 3600)
    user = mail.take(db, body.token, "verify")
    if user is not None:
        mail.verified(db, user)
        audit(db, "email_verified", request, user.id)
    db.commit()
    if user is None:
        raise HTTPException(400, "This link does not work any more. Sign in to get a new one.")


@router.post("/me/verification", status_code=202)
def send_verification(later: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if not mail.enabled():
        raise HTTPException(404, "This server cannot send e-mail.")
    if user.email_verified_at is None and mail_allowed(db, user.email):
        later.add_task(mail.send_verification, user.email)
    return {"sent": True}


@router.post("/auth/logout", status_code=204)
def logout(response: Response, s: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> None:
    db.delete(s)
    db.commit()
    for name in (COOKIE, OLD_COOKIE):
        response.delete_cookie(name, path="/")


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return user_out(user)


@router.patch("/me")
def update_me(body: S.ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if body.name is not None:
        user.name = body.name
    if body.preferences is not None:
        merged = {**user.preferences, **body.preferences}
        if len(merged) > 60 or any(isinstance(v, str) and len(v) > 400 for v in merged.values()):
            raise HTTPException(422, "Too many preferences.")
        user.preferences = merged
    db.commit()
    return user_out(user)


@router.post("/me/password", status_code=204)
def change_password(body: S.PasswordChange, request: Request, s: AuthSession = Depends(current_session), user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    hit(db, f"password:{user.id}", 10, 900)
    if not verify_password(body.current, user.password_hash):
        raise HTTPException(403, "The current password is not correct.")
    user.password_hash = hash_password(body.new)
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != s.id))
    audit(db, "password_changed", request, user.id)
    db.commit()


@router.get("/me/sessions")
def sessions(s: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == s.user_id, AuthSession.expires_at > now()).order_by(AuthSession.last_seen_at.desc()))
    return [{"id": r.id, "current": r.id == s.id, "user_agent": r.user_agent, "created_at": r.created_at, "last_seen_at": r.last_seen_at} for r in rows]


@router.delete("/me/sessions/{session_id}", status_code=204)
def end_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    db.execute(delete(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user.id))
    db.commit()


@router.post("/me/delete", status_code=204)
def delete_account(body: S.AccountDelete, request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    """Delete the account with everything in it: projects, stored source, conversations and notes."""
    hit(db, f"password:{user.id}", 10, 900)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "The password is not correct.")
    repos = list(db.scalars(select(Repository.id).join(Project).where(Project.owner_id == user.id)))
    erase(db, repos)
    db.execute(delete(User).where(User.id == user.id))
    audit(db, "account_deleted", request, None)
    db.commit()
    delete_files(repos)
    for name in (COOKIE, OLD_COOKIE):
        response.delete_cookie(name, path="/")


@router.get("/usage")
def usage(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    since = now() - timedelta(days=30)
    rows = db.execute(select(UsageRecord.feature, UsageRecord.engine, func.count(), func.sum(UsageRecord.input_tokens), func.sum(UsageRecord.output_tokens), func.sum(cast(UsageRecord.cached, Integer)))
                      .where(UsageRecord.user_id == user.id, UsageRecord.created_at > since).group_by(UsageRecord.feature, UsageRecord.engine)).all()
    return {"days": 30, "rows": [{"feature": f, "engine": e, "requests": n, "input_tokens": int(i or 0), "output_tokens": int(o or 0), "cached": int(c or 0)} for f, e, n, i, o, c in rows],
            "today_tokens": tokens_today(db, user.id), "daily_limit": get_settings().ai_daily_tokens_per_user}


# ---- GitHub ---------------------------------------------------------------------
@router.get("/github")
def github_status(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    c = db.get(GithubCredential, user.id)
    return {"connected": c is not None, "login": c.login if c else "", "kind": c.kind if c else ""}


def _save_token(db: Session, user_id: str, token: str, kind: str) -> str:
    try:
        login = github.whoami(token)
    except github.GithubError as exc:
        raise HTTPException(400, "GitHub did not accept this token." if "rejected" in str(exc) else str(exc)) from exc
    db.merge(GithubCredential(user_id=user_id, login=login, kind=kind, token_encrypted=encrypt(token), created_at=now()))
    return login


@router.put("/github/token")
def github_token(body: S.TokenIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    hit(db, f"github-token:{user.id}", 10, 900)
    login = _save_token(db, user.id, body.token, "token")
    audit(db, "github_connected", request, user.id, login)
    db.commit()
    return {"connected": True, "login": login, "kind": "token"}


@router.delete("/github", status_code=204)
def github_disconnect(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    db.execute(delete(GithubCredential).where(GithubCredential.user_id == user.id))
    audit(db, "github_disconnected", request, user.id)
    db.commit()


@router.get("/github/repositories")
def github_repositories(user: User = Depends(current_user)) -> list[dict]:
    try:
        return github.list_repos(user.id)
    except github.GithubError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/github/oauth/start")
def oauth_start(s: AuthSession = Depends(current_session)) -> RedirectResponse:
    cfg = get_settings()
    if not (cfg.github_client_id and cfg.github_client_secret):
        raise HTTPException(404, "GitHub sign-in is not configured on this server.")
    q = urlencode({"client_id": cfg.github_client_id, "scope": "repo", "state": sign(f"{s.id}:{int(now().timestamp())}"), "redirect_uri": f"{cfg.public_url}/api/github/oauth/callback"})
    return RedirectResponse(f"https://github.com/login/oauth/authorize?{q}")


@router.get("/github/oauth/callback")
def oauth_callback(state: str, request: Request, code: str = "", s: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> RedirectResponse:
    value = unsign(state)
    sid, _, at = (value or "").partition(":")
    if sid != s.id or not at.isdigit() or now().timestamp() - int(at) > 600:
        raise HTTPException(400, "This GitHub sign-in link has expired. Start again from Settings.")
    if not code:
        return RedirectResponse("/app/settings?github=declined")
    token = github.exchange_code(code)
    if not token:
        return RedirectResponse("/app/settings?github=failed")
    login = _save_token(db, s.user_id, token, "oauth")
    audit(db, "github_connected", request, s.user_id, login)
    db.commit()
    return RedirectResponse("/app/settings?github=connected")
