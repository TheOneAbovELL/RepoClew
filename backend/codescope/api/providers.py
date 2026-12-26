"""Model providers that people set up for themselves. A key goes in and never comes out again."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..ai import routing, vendors
from ..ai.comprehension import REMOVED
from ..ai.providers import AIUnavailable
from ..config import get_settings
from ..db import get_db
from ..models import AiProvider, Project, Repository, UsageRecord, User, now
from ..security import audit, current_user, encrypt, hit, slot
from . import schemas as S

router = APIRouter()
MOST = 10


def _out(db: Session, r: AiProvider) -> dict:
    v = vendors.VENDORS[r.vendor]
    return {"id": r.id, "vendor": r.vendor, "name": v.name, "base_url": r.base_url or v.base_url, "key_hint": r.key_hint, "has_key": bool(r.key_encrypted), "model": r.model, "fast_model": r.fast_model, "enabled": r.enabled,
            "fallback": r.fallback, "input_tokens": r.input_tokens, "usual_input_tokens": v.input_tokens, "daily_tokens": r.daily_tokens, "used_today": routing.used_today(db, r.id), "paused_seconds": routing.pause_seconds(r.id),
            "status": r.status, "status_text": r.status_text, "status_at": r.status_at, "local": vendors.is_near((r.base_url or v.base_url).split("//")[-1].split("/")[0].rsplit(":", 1)[0])}


def _all(db: Session, user: User) -> dict:
    """The list with everything that the settings page shows."""
    on = db.scalar(select(func.count()).select_from(Repository).join(Project, Project.id == Repository.project_id).where(Project.owner_id == user.id, Repository.ai_enabled.is_(True)))
    mode = get_settings().own_providers
    offered = [vendors.public(v) for v in vendors.VENDORS.values() if mode == "any" or mode == "known" and v.id not in ("ollama", "custom")]
    seen = routing.receivers(db, user.id)
    shared = bool(seen) and not routing.usable(db, user.id)
    return {"providers": [_out(db, r) for r in routing.own_rows(db, user.id)], "vendors": offered, "receivers": seen, "shared": shared, "repositories": on or 0}


def _mine(db: Session, user: User, pid: str) -> AiProvider:
    r = db.get(AiProvider, pid)
    if r is None or r.user_id != user.id or not routing.allowed(r):
        raise HTTPException(404, "Provider not found.")
    return r


@router.get("/ai/providers")
def providers(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Your model providers, what can be added, and who would receive code."""
    return _all(db, user)


@router.post("/ai/providers", status_code=201)
def add(body: S.ProviderIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Store a provider with its key. Nothing is sent to it before a model is chosen."""
    v = vendors.VENDORS.get(body.vendor)
    if v is None or not routing.allowed(AiProvider(vendor=body.vendor)):
        raise HTTPException(403, "This server does not allow this kind of provider.")
    own = v.id in ("ollama", "custom")
    url, key = body.base_url.strip().rstrip("/") if own else "", body.key.get_secret_value().strip()
    if own and (url or not v.base_url) and (why := vendors.address_problem(url)):
        raise HTTPException(422, why)
    if v.needs_key and not key:
        raise HTTPException(422, f"{v.name} needs a key.")
    if not key.isascii() or any(c.isspace() for c in key):
        raise HTTPException(422, "This does not look like a key: it contains spaces or unusual characters.")
    count, last = db.execute(select(func.count(), func.max(AiProvider.position)).where(AiProvider.user_id == user.id)).one()
    if count >= MOST:
        raise HTTPException(409, f"You can store {MOST} providers. Remove one first.")
    r = AiProvider(user_id=user.id, vendor=v.id, base_url=url, key_encrypted=encrypt(key) if key else "", key_hint=key[-4:] if len(key) >= 12 else "", position=(last or 0) + 1)
    db.add(r)
    audit(db, "ai_provider_added", request, user.id, v.id)
    db.commit()
    return _out(db, r)


@router.patch("/ai/providers/{provider_id}")
def change(provider_id: str, body: S.ProviderPatch, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Change the model, the order, the limits or the key."""
    r = _mine(db, user, provider_id)
    for name in ("model", "fast_model", "enabled", "fallback", "input_tokens", "daily_tokens"):
        if (value := getattr(body, name)) is not None:
            setattr(r, name, value.strip() if isinstance(value, str) else value)
    if body.key is not None:
        key = body.key.get_secret_value().strip()
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise HTTPException(422, "This does not look like a key: it contains spaces or unusual characters.")
        r.key_encrypted, r.key_hint, r.status, r.status_text = encrypt(key), key[-4:] if len(key) >= 12 else "", "", ""
        audit(db, "ai_provider_key_changed", request, user.id, r.vendor)
    if body.first:
        r.position = (db.scalar(select(func.min(AiProvider.position)).where(AiProvider.user_id == user.id)) or 0) - 1
    r.updated_at = now()
    db.commit()
    routing.forget(r.id)
    return _out(db, r)


@router.delete("/ai/providers/{provider_id}", status_code=204)
def remove(provider_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    """Forget a provider and its key."""
    r = _mine(db, user, provider_id)
    audit(db, "ai_provider_removed", request, user.id, r.vendor)
    db.execute(update(UsageRecord).where(UsageRecord.provider_id == r.id).values(engine=func.substr(UsageRecord.engine, 1, 70) + REMOVED))
    db.delete(r)
    db.commit()
    routing.forget(provider_id)


@router.post("/ai/providers/{provider_id}/check")
def check(provider_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Ask the provider which models the key can use. No code and no question is sent, so it costs nothing."""
    r = _mine(db, user, provider_id)
    hit(db, f"ai-check:{user.id}", 30, 300)
    db.commit()  # no transaction stays open while waiting
    db.expunge(r)
    names, kind, text = [], "ok", ""
    with slot(db, user.id, "ai-check", limit=2):
        try:
            names = routing.client_for(r, r.model or "none").models()
            if r.model and names and r.model not in names:
                kind, text = "model", f"The key works, but “{r.model}” is not in the provider's list of models."
        except AIUnavailable as exc:
            kind, text = exc.kind, str(exc)
    routing.note(r.id, kind, text)
    return {"ok": kind == "ok", "kind": kind, "text": text, "models": names}


__all__ = ["router"]
