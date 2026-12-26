"""Removes what is no longer needed: old sessions and counters, and stored files that nothing refers to.

Any worker may run this at any time, also several at once.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from sqlalchemy import delete, select

from .config import get_settings
from .db import session_scope
from .models import (
    AuditLog,
    AuthSession,
    File,
    Invitation,
    Job,
    MailToken,
    Project,
    RateCounter,
    Repository,
    RepositoryVersion,
    now,
)
from .storage import get_storage

log = logging.getLogger("repoclew.housekeeping")
KEEP_FAILED_UPLOADS = timedelta(days=7)  # so that a failed import can be tried again
MIN_AGE = 24 * 3600.0  # younger files may belong to an import that is still being written


def tables() -> dict[str, int]:
    done = {}
    for name, stmt in {"sessions": delete(AuthSession).where(AuthSession.expires_at < now()),
                       "links": delete(MailToken).where(MailToken.expires_at < now()), "invitations": delete(Invitation).where(Invitation.expires_at < now()),
                       "counters": delete(RateCounter).where(RateCounter.window < int(time.time())),
                       "audit": delete(AuditLog).where(AuditLog.created_at < now() - timedelta(days=get_settings().audit_days))}.items():
        with session_scope() as db:  # one short transaction each
            done[name] = db.execute(stmt).rowcount
    return done


def files() -> int:
    """Delete uploads and packs left behind by crashes, deleted repositories and abandoned attempts."""
    storage = get_storage()
    old = [key for key, written in storage.list() if time.time() - written > MIN_AGE]
    if not old:
        return 0
    with session_scope() as db:
        repos = set(db.scalars(select(Repository.id)))
        projects = set(db.scalars(select(Project.id)))
        versions = set(db.scalars(select(RepositoryVersion.id)))
        packs = {p for col in (File.pack, File.parse_pack) for p in db.scalars(select(col).where(col != "").distinct())}
        jobs = db.execute(select(Job.repository_id, Job.status, Job.finished_at, Job.payload).where(Job.status != "done")).all()
    busy = {j.repository_id for j in jobs if j.status in ("queued", "running")}
    uploads = {j.payload.get(part) for part in ("archive", "scip", "history") for j in jobs if j.status != "failed" or j.finished_at and j.finished_at > now() - KEEP_FAILED_UPLOADS}
    n = 0
    for key in old:
        parts = key.split("/")
        if parts[0] in repos:
            if parts[0] in busy and "uploads" not in parts:
                continue
            wanted = key in uploads if "uploads" in parts else key in packs if key.endswith(".pack") else len(parts) > 2 and parts[1] in versions and not parts[-1].startswith(".partial-")
            if wanted:
                continue
        elif parts[0] in projects and not parts[-1].startswith(".partial-"):  # the links between its repositories, replaced when one of them changes
            continue
        elif len(parts) < 2 or len(parts[0]) != 32:  # not something RepoClew wrote
            continue
        storage.delete(key)
        n += 1
    return n


def run() -> dict[str, int]:
    done = tables() | {"files": files()}
    if any(done.values()):
        log.info("Removed old data: %s", done)
    return done


def run_safely() -> None:
    try:
        run()
    except Exception:
        log.exception("Housekeeping failed")
