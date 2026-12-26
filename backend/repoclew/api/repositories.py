"""Projects, repositories, imports and versions."""

from __future__ import annotations

import io
import logging
import re
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import (
    Endpoint,
    Job,
    Project,
    Relationship,
    Repository,
    RepositoryVersion,
    Symbol,
    User,
    new_id,
    now,
)
from ..models import File as SourceFile
from ..security import audit, current_user, hit, owned_project, owned_repository, role_in, visible_projects
from ..services import github
from ..services import history as histories
from ..services.archive import safe_name
from ..storage import get_storage
from . import schemas as S

router = APIRouter()
log = logging.getLogger("repoclew.api")


def job_out(j: Job | None) -> dict | None:
    return j and {"id": j.id, "status": j.status, "stage": j.stage, "progress": j.progress, "message": j.message, "error": j.error, "created_at": j.created_at, "finished_at": j.finished_at, "version_id": j.version_id}


def _latest_job(db: Session, repo_id: str) -> Job | None:
    return db.scalar(select(Job).where(Job.repository_id == repo_id).order_by(Job.created_at.desc()).limit(1))


def repo_out(db: Session, r: Repository, full: bool = False) -> dict:
    v = db.get(RepositoryVersion, r.current_version_id) if r.current_version_id else None
    ov = v.overview if v else {}
    out = {"id": r.id, "project_id": r.project_id, "name": r.name, "source": r.source, "source_ref": r.source_ref, "branch": r.branch, "ai_enabled": r.ai_enabled, "created_at": r.created_at, "last_opened_at": r.last_opened_at,
           "job": job_out(_latest_job(db, r.id)), "version": v and {"id": v.id, "number": v.number, "commit_sha": v.commit_sha, "content_hash": v.content_hash, "indexed_at": v.indexed_at, "engine_version": v.engine_version, "stats": v.stats},
           "languages": ov.get("languages", [])[:5], "counts": ov.get("counts", {}), "structure": ov.get("structure", "")}
    if full:
        out["overview"] = ov
    return out


def _new_repo(db: Session, user: User, project: Project, name: str, source: str, ref: str, branch: str = "", repo_id: str | None = None) -> Repository:
    n = db.scalar(select(func.count()).select_from(Repository).join(Project).where(Project.owner_id == project.owner_id))
    if n >= get_settings().max_repositories:
        raise HTTPException(409, f"An account can hold {get_settings().max_repositories} repositories. Remove one to add another.")
    r = Repository(id=repo_id or new_id(), project_id=project.id, name=name[:160], source=source, source_ref=ref[:300], branch=branch)
    db.add(r)
    project.updated_at = now()
    db.flush()
    return r


def _enqueue(db: Session, user: User, repo: Repository, payload: dict, priority: int = 5, size: int = 0) -> Job:
    """``size`` is that of the archive in bytes, 0 when it is not known. Small jobs do not wait for large ones."""
    busy = db.scalar(select(Job.id).where(Job.repository_id == repo.id, Job.status.in_(("queued", "running"))))
    if busy:
        raise HTTPException(409, "This repository is already being indexed.")
    number = (db.scalar(select(func.max(RepositoryVersion.number)).where(RepositoryVersion.repository_id == repo.id)) or 0) + 1
    v = RepositoryVersion(repository_id=repo.id, number=number, branch=repo.branch)
    db.add(v)
    try:
        db.flush()
    except IntegrityError as exc:  # another request took the same version number a moment ago
        db.rollback()
        raise HTTPException(409, "This repository is already being indexed.") from exc
    j = Job(kind="index", repository_id=repo.id, version_id=v.id, user_id=user.id, payload=payload, priority=priority, size=size, message="Waiting for a worker")
    db.add(j)
    return j


def erase(db: Session, repo_ids: list[str]) -> None:
    """Delete the rows of repositories. The large tables go first, in short transactions, so that others can write meanwhile.

    Jobs go before everything else: a worker locks its job before it writes, so this
    order cannot deadlock with it, and it stops at its next write.
    """
    for rid in repo_ids:
        db.execute(delete(Job).where(Job.repository_id == rid))
        db.commit()
        db.execute(update(Repository).where(Repository.id == rid).values(current_version_id=None))
        db.commit()
        for v in db.scalars(select(RepositoryVersion.id).where(RepositoryVersion.repository_id == rid)).all():
            for table in (Relationship, Endpoint, Symbol, SourceFile):
                db.execute(delete(table).where(table.version_id == v))
                db.commit()
        db.execute(delete(Repository).where(Repository.id == rid))
        db.commit()


def delete_files(repo_ids: list[str]) -> None:
    """The rows are gone already, so a failure here is not the caller's problem: housekeeping removes the rest."""
    for rid in repo_ids:
        try:
            get_storage().delete_prefix(rid)
        except Exception:
            log.exception("Stored files of a deleted repository could not be removed yet")


@contextmanager
def _stored(key: str, data: bytes | BinaryIO) -> Iterator[None]:
    """Store an upload before the database transaction opens, and remove it again when that fails."""
    get_storage().put(key, data)
    try:
        yield
    except BaseException:
        try:
            get_storage().delete(key)
        except Exception:
            log.warning("An unused upload could not be removed yet", exc_info=True)
        raise


def _receive(file: UploadFile) -> int:
    """Check size and signature before anything is stored. Returns the size."""
    limit = get_settings().max_upload_mb << 20
    file.file.seek(0, io.SEEK_END)
    size = file.file.tell()
    file.file.seek(0)
    if size > limit:
        raise HTTPException(413, f"The archive is larger than the {limit >> 20} MB limit.")
    if file.file.read(4)[:2] != b"PK":
        raise HTTPException(415, "Upload a ZIP archive.")
    file.file.seek(0)
    return size


def _receive_index(file: UploadFile | None, root: str) -> str:
    """Check an index that a compiler wrote. Returns the folder it was made in, or "" for the top. What is inside is checked by the import."""
    if file is None:
        return ""
    limit = get_settings().max_upload_mb << 20
    file.file.seek(0, io.SEEK_END)
    size = file.file.tell()
    file.file.seek(0)
    if size > limit:
        raise HTTPException(413, f"The index is larger than the {limit >> 20} MB limit.")
    if file.file.read(1) != b"\x0a":  # its first field is the metadata
        raise HTTPException(415, "Upload a SCIP index (index.scip).")
    file.file.seek(0)
    folder = root.strip().strip("/")
    if folder in ("", "."):
        return ""
    if (clean := safe_name(folder)) is None:
        raise HTTPException(422, "The folder of the index is not a valid path.")
    return clean


@contextmanager
def _stored_index(repo_id: str, file: UploadFile | None, root: str) -> Iterator[dict]:
    """What the job has to know about an uploaded index."""
    if file is None:
        yield {}
        return
    with _stored(key := f"{repo_id}/uploads/{new_id()}.scip", file.file):
        yield {"scip": key, "scip_root": root}


@contextmanager
def _stored_history(repo_id: str, file: UploadFile | None) -> Iterator[dict]:
    """What the job has to know about an uploaded Git history. Only lines of the expected shape are stored, and no e-mail address."""
    if file is None:
        yield {}
        return
    file.file.seek(0, io.SEEK_END)
    if file.file.tell() > histories.MAX_BYTES:
        raise HTTPException(413, f"The history is larger than the {histories.MAX_BYTES >> 20} MB limit.")
    file.file.seek(0)
    try:
        clean = histories.receive(file.file)
    except histories.NotAHistory as exc:
        raise HTTPException(415, str(exc)) from exc
    with clean, _stored(key := f"{repo_id}/uploads/{new_id()}.log", clean):
        yield {"history": key}


# ---- projects ------------------------------------------------------------------
def project_out(db: Session, p: Project, user: User) -> dict:
    role = role_in(db, user, p)
    return {"role": role, "owner": "" if role == "owner" else db.scalar(select(User.name).where(User.id == p.owner_id)) or "Somebody", "id": p.id, "name": p.name, "description": p.description, "created_at": p.created_at, "updated_at": p.updated_at, "repositories": [repo_out(db, r) for r in p.repositories]}


@router.get("/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Project).where(visible_projects(user)).options(selectinload(Project.repositories)).order_by(Project.updated_at.desc()))
    return [project_out(db, p, user) for p in rows]


@router.post("/projects", status_code=201)
def create_project(body: S.ProjectIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(func.count()).select_from(Project).where(Project.owner_id == user.id)) >= get_settings().max_projects:
        raise HTTPException(409, f"An account can hold {get_settings().max_projects} projects.")
    p = Project(owner_id=user.id, name=body.name, description=body.description)
    db.add(p)
    db.commit()
    return project_out(db, p, user)


@router.get("/projects/{project_id}")
def get_project(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return project_out(db, owned_project(db, user, project_id, "reader"), user)


@router.patch("/projects/{project_id}")
def update_project(project_id: str, body: S.ProjectPatch, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    p = owned_project(db, user, project_id)
    if body.name is not None:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    db.commit()
    return project_out(db, p, user)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    p = owned_project(db, user, project_id)
    ids = [r.id for r in p.repositories]
    name = p.name
    erase(db, ids)
    db.execute(delete(Project).where(Project.id == project_id))
    audit(db, "project_deleted", request, user.id, name)
    db.commit()
    delete_files([*ids, project_id])  # what connects them is stored beside the project


# ---- imports ---------------------------------------------------------------------
@router.post("/projects/{project_id}/repositories/upload", status_code=201)
def upload(project_id: str, request: Request, file: UploadFile = File(...), name: str = Form("", max_length=160), source: str = Form("zip", pattern="^(zip|local)$"), scip: UploadFile | None = File(None), scip_root: str = Form("", max_length=900), history: UploadFile | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    hit(db, f"import:{user.id}", 40, 3600)
    p = owned_project(db, user, project_id, "editor")
    size, root = _receive(file), _receive_index(scip, scip_root)
    label = re.sub(r"\.zip$", "", (name or file.filename or "Repository").replace("\\", "/").rsplit("/", 1)[-1], flags=re.I).strip() or "Repository"
    rid = new_id()
    with _stored(key := f"{rid}/uploads/{new_id()}.zip", file.file), _stored_index(rid, scip, root) as index, _stored_history(rid, history) as log_of_git:
        repo = _new_repo(db, user, p, label, source, label, repo_id=rid)
        _enqueue(db, user, repo, {"archive": key} | index | log_of_git, size=size)
        audit(db, "repository_imported", request, user.id, f"{source}:{label}")
        db.commit()
    return repo_out(db, repo)


@router.post("/projects/{project_id}/repositories/github", status_code=201)
def import_github(project_id: str, body: S.GithubImport, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    hit(db, f"import:{user.id}", 40, 3600)
    p = owned_project(db, user, project_id, "editor")
    try:
        full, branch = github.parse_repo(body.repository)
        info = github.describe(full, user.id)
    except github.GithubError as exc:
        raise HTTPException(400, str(exc)) from exc
    branch = body.branch or branch or info["default_branch"]
    repo = _new_repo(db, user, p, info["full_name"].split("/")[1], "github", info["full_name"], branch)
    _enqueue(db, user, repo, {"github": info["full_name"], "ref": branch}, size=info["size_kb"] << 10)  # with its history, so rather too large than too small
    audit(db, "repository_imported", request, user.id, f"github:{info['full_name']}")
    db.commit()
    return repo_out(db, repo)


@router.post("/projects/{project_id}/repositories/sample", status_code=201)
def import_sample(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Import the bundled Bookshop example through the normal pipeline."""
    hit(db, f"import:{user.id}", 40, 3600)
    p = owned_project(db, user, project_id, "editor")
    root = get_settings().samples_dir / "bookshop"
    if not root.is_dir():
        raise HTTPException(404, "The sample repository is not installed on this server.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f"bookshop/{f.relative_to(root).as_posix()}")
    rid = new_id()
    with _stored(key := f"{rid}/uploads/{new_id()}.zip", buf.getvalue()):
        repo = _new_repo(db, user, p, "bookshop", "sample", "Sample repository", repo_id=rid)
        _enqueue(db, user, repo, {"archive": key}, priority=3, size=len(buf.getvalue()))
        db.commit()
    return repo_out(db, repo)


# ---- repositories ------------------------------------------------------------------
@router.get("/repositories/{repo_id}")
def get_repository(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    r = owned_repository(db, user, repo_id, "reader")
    if r.last_opened_at is None or (now() - r.last_opened_at).total_seconds() > 60:
        r.last_opened_at = now()
        db.commit()
    return repo_out(db, r, full=True)


@router.get("/repositories/{repo_id}/status")
def repository_status(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    r = owned_repository(db, user, repo_id, "reader")
    job = _latest_job(db, r.id)
    readable = r.current_version_id is None and job is not None and job.status in ("queued", "running") and db.scalar(select(RepositoryVersion.id).where(RepositoryVersion.id == job.version_id, RepositoryVersion.status == "readable"))
    return {"job": job_out(job), "ready": r.current_version_id is not None, "version_id": r.current_version_id, "usable": bool(r.current_version_id or readable)}


@router.patch("/repositories/{repo_id}")
def update_repository(repo_id: str, body: S.RepositoryPatch, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    r = owned_repository(db, user, repo_id)
    if body.name is not None:
        r.name = body.name
    if body.ai_enabled is not None and body.ai_enabled != r.ai_enabled:
        r.ai_enabled = body.ai_enabled
        audit(db, "ai_enabled" if body.ai_enabled else "ai_disabled", request, user.id, r.id)
    db.commit()
    return repo_out(db, r)


@router.delete("/repositories/{repo_id}", status_code=204)
def delete_repository(repo_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    r = owned_repository(db, user, repo_id)
    name, project_id = r.name, r.project_id
    erase(db, [repo_id])
    audit(db, "repository_deleted", request, user.id, name)
    db.commit()
    delete_files([repo_id, project_id])  # its links to others are stored beside the project


@router.get("/repositories/{repo_id}/versions")
def versions(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    r = owned_repository(db, user, repo_id, "reader")
    rows = db.scalars(select(RepositoryVersion).where(RepositoryVersion.repository_id == r.id).order_by(RepositoryVersion.number.desc()))
    return [{"id": v.id, "number": v.number, "status": v.status, "commit_sha": v.commit_sha, "content_hash": v.content_hash, "created_at": v.created_at, "indexed_at": v.indexed_at, "stats": v.stats, "current": v.id == r.current_version_id} for v in rows]


@router.post("/repositories/{repo_id}/update", status_code=202)
def update_from_upload(repo_id: str, file: UploadFile = File(...), scip: UploadFile | None = File(None), scip_root: str = Form("", max_length=900), history: UploadFile | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Index a newer copy. Unchanged files are not parsed again."""
    hit(db, f"import:{user.id}", 40, 3600)
    r = owned_repository(db, user, repo_id, "editor")
    size, root = _receive(file), _receive_index(scip, scip_root)
    with _stored(key := f"{r.id}/uploads/{new_id()}.zip", file.file), _stored_index(r.id, scip, root) as index, _stored_history(r.id, history) as log_of_git:
        j = _enqueue(db, user, r, {"archive": key} | index | log_of_git, size=size)
        db.commit()
    return job_out(j)


@router.post("/repositories/{repo_id}/sync", status_code=202)
def sync(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    hit(db, f"import:{user.id}", 40, 3600)
    r = owned_repository(db, user, repo_id, "editor")
    if r.source != "github":
        raise HTTPException(400, "Only repositories imported from GitHub can be synced. Upload a newer copy instead.")
    before = _latest_job(db, r.id)
    j = _enqueue(db, user, r, {"github": r.source_ref, "ref": r.branch}, size=before.size if before else 0)
    db.commit()
    return job_out(j)


@router.post("/repositories/{repo_id}/cancel", status_code=202)
def cancel(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Stop an import. The worker notices at its next write; an earlier version stays in use."""
    r = owned_repository(db, user, repo_id, "editor")
    j = _latest_job(db, r.id)
    if j is None or not db.execute(update(Job).where(Job.id == j.id, Job.status.in_(("queued", "running"))).values(status="failed", error="The import was cancelled.", finished_at=now())).rowcount:
        raise HTTPException(409, "There is no import to cancel.")
    db.execute(update(RepositoryVersion).where(RepositoryVersion.id == j.version_id).values(status="failed", stats={}))  # without stats, another try starts from the beginning
    last = {t: db.scalar(select(func.max(t.id)).where(t.version_id == j.version_id)) for t in (Relationship, Endpoint, Symbol, SourceFile)}
    db.commit()
    for table, at in last.items():  # only what is there now: another try may already be writing
        if at is not None:
            db.execute(delete(table).where(table.version_id == j.version_id, table.id <= at))
            db.commit()
    db.refresh(j)
    return job_out(j)


@router.post("/repositories/{repo_id}/retry", status_code=202)
def retry(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    r = owned_repository(db, user, repo_id, "editor")
    j = _latest_job(db, r.id)
    if j is None or j.status != "failed":
        raise HTTPException(409, "There is no failed import to retry.")
    hit(db, f"import:{user.id}", 40, 3600)
    j.status, j.attempts, j.progress, j.stage, j.error, j.message = "queued", 0, 0, "queued", "", "Waiting for a worker"
    j.finished_at = None
    db.commit()
    return job_out(j)
