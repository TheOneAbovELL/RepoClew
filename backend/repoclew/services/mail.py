"""E-mail through a server that the operator sets up. Without one, nothing here is offered and nothing is sent.

Links are built from the public address of the installation and never from what a request says about itself.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_scope
from ..models import MailToken, User, now

log = logging.getLogger("repoclew.mail")
LASTS = {"reset": timedelta(hours=1), "verify": timedelta(days=3)}


def enabled() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def send(to: str, subject: str, text: str) -> bool:
    """Give one message to the server. A failure is logged without the address and the text."""
    s = get_settings()
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = s.smtp_from, to, subject
    m["Auto-Submitted"] = "auto-generated"
    m.set_content(text)
    try:
        secure = ssl.create_default_context()
        with (smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=secure) if s.smtp_security == "tls" else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)) as c:
            if s.smtp_security == "starttls":
                c.starttls(context=secure)
            if s.smtp_user:
                c.login(s.smtp_user, s.smtp_password)
            c.send_message(m)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        log.error("A message could not be sent: %s", type(exc).__name__)
        return False


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new(db: Session, user_id: str, purpose: str) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(delete(MailToken).where(MailToken.user_id == user_id, MailToken.purpose == purpose))
    db.add(MailToken(user_id=user_id, purpose=purpose, token_hash=_digest(token), expires_at=now() + LASTS[purpose]))
    return token


def take(db: Session, token: str, purpose: str) -> User | None:
    """The person a link was sent to. It works once, also when two requests come at the same moment."""
    row = db.scalar(select(MailToken).where(MailToken.token_hash == _digest(token), MailToken.purpose == purpose))
    if row is None or not db.execute(delete(MailToken).where(MailToken.id == row.id)).rowcount or row.expires_at < now():
        return None
    return db.get(User, row.user_id)


def _link(page: str, token: str) -> str:
    return f"{get_settings().public_url.rstrip('/')}/{page}/#{token}"  # behind the #, so that it is in no log and no Referer


def send_reset(email: str) -> None:
    """For a request that must look the same whether there is an account or not, so this runs after its answer."""
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == email))
        token = _new(db, user.id, "reset") if user is not None else ""
    if token:
        send(email, "Set a new password for RepoClew", f"Somebody asked for a new password for this address.\n\nOpen this link within one hour to choose one:\n{_link('reset', token)}\n\nIf it was not you, do nothing. Your password stays as it is.\n")


def send_verification(email: str) -> None:
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == email, User.email_verified_at.is_(None)))
        token = _new(db, user.id, "verify") if user is not None else ""
    if token:
        send(email, "Confirm your address for RepoClew", f"Open this link within three days to confirm that this address is yours:\n{_link('verify', token)}\n\nIf you did not make an account, do nothing.\n")


def send_exists(email: str) -> None:
    send(email, "You already have an account at RepoClew", f"Somebody tried to make an account with this address, which has one already.\n\nSign in here: {get_settings().public_url.rstrip('/')}/login/\nForgot the password? The sign-in page can send you a link for a new one.\n\nIf it was not you, do nothing.\n")


def verified(db: Session, user: User) -> None:
    db.execute(update(User).where(User.id == user.id).values(email_verified_at=now()))
