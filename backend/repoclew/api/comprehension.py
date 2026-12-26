"""Everything that reads an indexed repository: files, explanations, graph, assistant, lessons and documents."""

from __future__ import annotations

import gzip
import json
import time
from collections import OrderedDict
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Annotated

import anyio
import anyio.to_thread
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session
from starlette.types import Receive, Scope, Send

from ..ai import assistant, comprehension
from ..db import get_db, session_scope
from ..intel.languages import BY_ID, CAPABILITIES, LANGUAGES
from ..models import (
    Conversation,
    Document,
    File,
    LessonProgress,
    Message,
    Note,
    Repository,
    User,
    now,
)
from ..security import current_user, hit, owned_repository, slot
from ..services import aspects, documents, isolated, learning, navigation, owners, semantic
from ..services.graph import NotFound, RepoGraph
from . import schemas as S

router = APIRouter()
MAX_ID, MAX_LINE = 2**63 - 1, 10_000_000  # larger numbers do not fit the columns, and would be an error in the database
Id = Annotated[int, Path(ge=1, le=MAX_ID)]


@contextmanager
def soon(user_id: str, name: str, limit: int = 3, seconds: float = 1.0) -> Iterator[None]:
    """A slot, waiting a moment for one. Someone who moves through lines quickly leaves requests behind that still finish."""
    stop = time.monotonic() + seconds
    while True:
        held = slot(None, user_id, name, limit)
        try:
            held.__enter__()
            break
        except HTTPException:
            if time.monotonic() >= stop:
                raise
            time.sleep(0.05)
    try:
        yield
    finally:
        held.__exit__(None, None, None)


class EventStream(StreamingResponse):
    """Server-sent events whose generator is closed as soon as the client is gone, so that what it holds is given back."""

    def __init__(self, events: Generator[str]):
        super().__init__(events, media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
        self.events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(self.events.close)


def graph(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Iterator[RepoGraph]:
    """The index of a repository the user owns. Every route that reads one comes through here, so the limit per person is here too.

    A browser sends at most six requests to one address at once, so ordinary use stays below eight.
    """
    with slot(db, user.id, "repository", limit=8):
        yield RepoGraph.current(db, owned_repository(db, user, repo_id, "reader"))


def readable(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Iterator[RepoGraph]:
    """Like ``graph``, but during a first import it already gives the version whose files are stored. For file contents only:
    relationships may be missing or half written until the version is ready."""
    with slot(db, user.id, "repository", limit=8):
        yield RepoGraph.readable(db, owned_repository(db, user, repo_id, "reader"))


@router.get("/languages")
def languages() -> dict:
    """The capability registry, exactly as the engine uses it."""
    return {"capabilities": CAPABILITIES, "languages": [{"id": x.id, "name": x.name, "group": x.group, "extensions": x.extensions, "capabilities": x.capabilities, "notes": x.notes} for x in LANGUAGES]}


# ---- files -----------------------------------------------------------------------
_trees: OrderedDict[str, bytes] = OrderedDict()  # version id -> compressed answer; a finished version never changes


@router.get("/repositories/{repo_id}/tree")
def tree(request: Request, g: RepoGraph = Depends(readable)) -> Response:
    """All files. For 30,000 files this is about 6 MB of JSON, so it is written directly, compressed once and kept."""
    complete = g.v.status == "ready"
    body = _trees.get(g.v.id)
    if body is None:
        rows = g.db.execute(select(File.path, File.language, File.lines, File.size, File.importance, File.is_test, File.summary, File.pack != "", File.note).where(File.version_id == g.v.id).order_by(File.path)).all()
        out = {"version": g.v.number, "version_id": g.v.id, "complete": complete,
               "files": [{"path": p, "language": lang, "lines": n, "size": s, "importance": i, "test": t, "summary": m, "stored": bool(k), "note": note or ""} for p, lang, n, s, i, t, m, k, note in rows]}
        body = gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), 4)
        if complete:
            _trees[g.v.id] = body
            while len(_trees) > 8:
                _trees.popitem(last=False)
    if "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(gzip.decompress(body), media_type="application/json")
    return Response(body, media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})


@router.get("/repositories/{repo_id}/file")
def read_file(path: str = Query(max_length=1000), g: RepoGraph = Depends(readable)) -> dict:
    f = g.file(path)
    raw = g.source(f)
    lang = BY_ID.get(f.language)
    complete = g.v.status == "ready"
    symbols, cut = g.outline(f) if complete else ([], False)
    return {"path": f.path, "language": f.language, "language_name": lang.name if lang else "Unknown", "monaco": lang.monaco if lang else "plaintext", "capabilities": lang.capabilities if lang else {}, "language_notes": lang.notes if lang else "",
            "size": f.size, "lines": f.lines, "summary": f.summary, "note": f.note, "parsed": f.parsed, "has_errors": f.has_errors, "test": f.is_test, "owner": owners.owner_of(g, f.path), "content": raw.decode("utf-8", "replace"), "exact": raw.decode("utf-8", "ignore").encode() == raw, "sha": f.sha,
            "symbols": [{"id": s.id, "name": s.name, "kind": s.kind, "start": s.start_line, "end": s.end_line, "line": s.name_line, "parent": s.parent_id, "summary": s.summary, "signature": s.signature} for s in symbols], "symbols_truncated": cut,
            "endpoints": [g.endpoint_ref(e) for e in g.endpoints_of(file_id=f.id)] if complete else [], "complete": complete}


@router.get("/repositories/{repo_id}/search")
def search(q: str = Query(min_length=1, max_length=200), mode: str = Query("all", pattern="^(all|text|symbols|files|meaning)$"), case: bool = False, g: RepoGraph = Depends(readable)) -> dict:
    out: dict = {"complete": g.v.status == "ready"}
    if not out["complete"] and mode not in ("text", "files"):
        raise NotFound("This repository has not finished indexing yet.")
    if mode in ("all", "files"):
        out["files"] = g.search_files(q, 40 if mode == "files" else 8)
    if mode in ("all", "symbols"):
        out["symbols"] = g.search_symbols(q, 60 if mode == "symbols" else 12)
    if mode == "text":
        out["text"] = g.search_text(q, case=case)
    if mode == "meaning":
        from ..ai.retrieval import Retriever

        out["symbols"] = [g.ref(s) | {"why": w} for s, w in Retriever(g).ranked(q, 20)]
        out["semantic"] = semantic.enabled()
    return out


@router.get("/repositories/{repo_id}/definition")
def definition(path: str = Query(max_length=1000), line: int = Query(ge=1, le=MAX_LINE), name: str = Query(min_length=1, max_length=200), column: int = Query(0, ge=0, le=MAX_LINE), g: RepoGraph = Depends(graph)) -> dict:
    """Where a name used on a line is defined. ``column``, counted from 1, tells two uses of a name on one line apart."""
    return navigation.definition(g, path, line, name, column)


@router.get("/repositories/{repo_id}/references")
def references(path: str = Query("", max_length=1000), line: int = Query(0, ge=0, le=MAX_LINE), name: str = Query("", max_length=200), column: int = Query(0, ge=0, le=MAX_LINE), symbol_id: int | None = Query(None, ge=1, le=MAX_ID),
               file: str = Query("", max_length=300), kind: str = Query("", pattern="^[a-z]{0,20}$"), page: int = Query(1, ge=1, le=100_000), g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Every place that uses a symbol, given by its id or by a place where its name stands."""
    if symbol_id is None and not (path and line and name):
        raise HTTPException(422, "Give a symbol_id, or a path with a line and a name.")
    with soon(user.id, "references", limit=2):
        return navigation.references(g, symbol_id, path, line, name, column, file, kind, page)


# ---- comprehension -----------------------------------------------------------------
@router.post("/repositories/{repo_id}/explain")
def explain(body: S.ExplainIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    hit(db, f"explain:{user.id}", 240, 60)
    with soon(user.id, "explain"):
        return comprehension.explain(db, user, g, body.path, body.start, max(body.start, body.end), body.level, body.whole_file, body.ai)


@router.get("/repositories/{repo_id}/context")
def context(path: str = Query(max_length=1000), start: int = Query(1, ge=1, le=MAX_LINE), end: int = Query(1, ge=1, le=MAX_LINE), g: RepoGraph = Depends(graph)) -> dict:
    return g.context(path, start, max(start, end))


@router.get("/repositories/{repo_id}/flows")
def flow_starts(g: RepoGraph = Depends(graph)) -> list[dict]:
    return g.flow_starts()


@router.get("/repositories/{repo_id}/flow/{symbol_id}")
def flow(symbol_id: Id, g: RepoGraph = Depends(graph)) -> dict:
    return g.flow(g.symbol(symbol_id))


@router.get("/repositories/{repo_id}/impact/{symbol_id}")
def impact(symbol_id: Id, g: RepoGraph = Depends(graph)) -> dict:
    return g.impact(g.symbol(symbol_id))


@router.get("/repositories/{repo_id}/architecture")
def architecture(view: str = Query("system", pattern="^(system|modules|calls|api|data|events|infrastructure)$"), focus: int | None = Query(None, ge=1, le=MAX_ID), g: RepoGraph = Depends(graph)) -> dict:
    if view in ("events", "infrastructure"):
        return aspects.events(g) if view == "events" else aspects.infrastructure(g)
    return g.architecture(view, focus)


@router.get("/repositories/{repo_id}/access")
def access(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    """Which routes ask who is there, which checks do it, and where accounts and sessions are handled."""
    with soon(user.id, "access"):
        return aspects.access(g)


# ---- assistant ---------------------------------------------------------------------
def _conversation(db: Session, user: User, repo_id: str, cid: str) -> Conversation:
    owned_repository(db, user, repo_id, "reader")
    c = db.scalar(select(Conversation).where(Conversation.id == cid, Conversation.repository_id == repo_id, Conversation.user_id == user.id))
    if c is None:
        raise HTTPException(404, "Conversation not found.")
    return c


def _message(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "citations": m.citations, "engine": m.engine, "created_at": m.created_at, "version_id": m.version_id}


@router.get("/repositories/{repo_id}/conversations")
def conversations(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    owned_repository(db, user, repo_id, "reader")
    rows = db.scalars(select(Conversation).where(Conversation.repository_id == repo_id, Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(50))
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in rows]


@router.get("/repositories/{repo_id}/conversations/{cid}")
def conversation(repo_id: str, cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    c = _conversation(db, user, repo_id, cid)
    return {"id": c.id, "title": c.title, "messages": [_message(m) for m in c.messages]}


@router.delete("/repositories/{repo_id}/conversations/{cid}", status_code=204)
def delete_conversation(repo_id: str, cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    db.delete(_conversation(db, user, repo_id, cid))
    db.commit()


@router.post("/repositories/{repo_id}/ask")
def ask(repo_id: str, body: S.AskIn, conversation_id: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)) -> StreamingResponse:
    """Answer as server-sent events. Without a conversation id a new conversation is created."""
    hit(db, f"ask:{user.id}", 40, 60)
    with slot(db, user.id, "ask"):
        pass  # refuse with 429 before anything is stored; the stream below takes the place for its whole length
    repo = owned_repository(db, user, repo_id, "reader")
    RepoGraph.current(db, repo)
    if conversation_id:
        c = _conversation(db, user, repo_id, conversation_id)
    else:
        c = Conversation(repository_id=repo.id, user_id=user.id, title=body.question[:80])
        db.add(c)
        db.flush()
    db.add(Message(conversation_id=c.id, role="user", content=body.question, version_id=repo.current_version_id))
    c.updated_at = now()
    db.commit()
    cid, uid = c.id, user.id

    def events() -> Generator[str]:
        try:
            with slot(None, uid, "ask"):
                yield from answer_events()
        except HTTPException as exc:  # the stream has begun, so its status can no longer change
            yield f"data: {json.dumps({'type': 'error', 'message': exc.detail})}\n\n"

    def answer_events() -> Iterator[str]:
        with session_scope() as s:  # the request's own session is closed once streaming starts
            g = RepoGraph.current(s, s.get(Repository, repo_id))
            history = list(s.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id)))[:-1]

            def save(text: str, cites: list[dict], engine: str) -> int:
                m = Message(conversation_id=cid, role="assistant", content=text, citations=cites, engine=engine, version_id=g.v.id)
                s.add(m)
                s.commit()
                return m.id

            yield f"data: {json.dumps({'type': 'start', 'conversation_id': cid})}\n\n"
            try:
                sel = body.selection.model_dump() if body.selection else None
                for ev in assistant.answer(s, s.get(User, uid), g, body.question, history, sel, body.ai, save):
                    yield f"data: {json.dumps(ev)}\n\n"
            except isolated.Busy:
                yield f"data: {json.dumps({'type': 'error', 'message': 'The server is busy right now. Try again in a moment.'})}\n\n"
            except Exception:
                import logging

                logging.getLogger("repoclew.api").exception("Assistant failed")
                yield f"data: {json.dumps({'type': 'error', 'message': 'The answer could not be completed. Please try again.'})}\n\n"

    return EventStream(events())


# ---- learning ------------------------------------------------------------------------
def _progress(db: Session, user: User, repo_id: str) -> dict[str, LessonProgress]:
    return {p.lesson: p for p in db.scalars(select(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.repository_id == repo_id))}


@router.get("/repositories/{repo_id}/lessons")
def lessons(g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> list[dict]:
    done = _progress(g.db, user, g.repo.id)
    with slot(g.db, user.id, "lesson"):
        return [x | {"done": bool(done.get(x["key"]) and done[x["key"]].done)} for x in learning.outline(g)]


@router.get("/repositories/{repo_id}/lessons/{key}")
def lesson(key: str, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    with slot(g.db, user.id, "lesson"):
        x = learning.lesson(g, key)
    p = g.db.get(LessonProgress, (user.id, g.repo.id, key))
    answers = p.answers if p and p.answers.get("version") == g.v.id else {}
    qs = []
    for q in x["questions"]:
        given = answers.get(q["id"])
        qs.append({"id": q["id"], "prompt": q["prompt"], "options": q["options"], "given": given, **({"answer": q["answer"], "why": q["why"]} if given is not None else {})})
    return x | {"questions": qs, "done": bool(p and p.done)}


def _own(g: RepoGraph, user: User, key: str) -> LessonProgress:
    p = g.db.get(LessonProgress, (user.id, g.repo.id, key))
    if p is None:
        p = LessonProgress(user_id=user.id, repository_id=g.repo.id, lesson=key, answers={}, done=False)
        g.db.add(p)
    return p


@router.post("/repositories/{repo_id}/lessons/{key}/answer")
def answer_question(key: str, body: S.AnswerIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    with slot(g.db, user.id, "lesson"):
        questions = learning.lesson(g, key)["questions"]
    q = next((q for q in questions if q["id"] == body.question), None)
    if q is None or body.choice >= len(q["options"]):
        raise HTTPException(404, "That question is not part of this lesson.")
    p = _own(g, user, key)
    base = p.answers if p.answers.get("version") == g.v.id else {"version": g.v.id}
    p.answers = {**base, q["id"]: body.choice}
    g.db.commit()
    return {"correct": body.choice == q["answer"], "answer": q["answer"], "why": q["why"]}


@router.put("/repositories/{repo_id}/lessons/{key}")
def finish_lesson(key: str, body: S.LessonDone, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    if not any(x["key"] == key for x in learning.outline(g)):
        raise HTTPException(404, "There is no such lesson for this version.")
    p = _own(g, user, key)
    p.done = body.done
    g.db.commit()
    return {"done": p.done}


# ---- notes ---------------------------------------------------------------------------
def _note(n: Note, user: User, author: str = "") -> dict:
    return {"shared": n.shared, "mine": n.user_id == user.id, "author": author or user.name or "Somebody", "id": n.id, "path": n.path, "start": n.start_line, "end": n.end_line, "snippet": n.snippet, "text": n.text, "created_at": n.created_at}


@router.get("/repositories/{repo_id}/notes")
def notes(repo_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    owned_repository(db, user, repo_id, "reader")
    rows = db.execute(select(Note, User.name).join(User, User.id == Note.user_id).where(Note.repository_id == repo_id, or_(Note.user_id == user.id, Note.shared.is_(True))).order_by(Note.created_at.desc()))
    return [_note(n, user, name) for n, name in rows]


@router.post("/repositories/{repo_id}/notes", status_code=201)
def add_note(body: S.NoteIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    f = g.file(body.path)
    n = Note(user_id=user.id, repository_id=g.repo.id, path=body.path, start_line=body.start, end_line=max(body.start, body.end), text=body.text, snippet=g.lines(f, body.start, body.start).strip()[:400])
    g.db.add(n)
    g.db.commit()
    return _note(n, user)


@router.patch("/repositories/{repo_id}/notes/{note_id}")
def edit_note(repo_id: str, note_id: str, body: S.NotePatch, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    owned_repository(db, user, repo_id, "editor" if body.shared else "reader")
    n = db.scalar(select(Note).where(Note.id == note_id, Note.repository_id == repo_id, Note.user_id == user.id))
    if n is None:
        raise HTTPException(404, "Note not found.")
    n.text = body.text if body.text is not None else n.text
    n.shared = body.shared if body.shared is not None else n.shared
    db.commit()
    return _note(n, user)


@router.delete("/repositories/{repo_id}/notes/{note_id}", status_code=204)
def delete_note(repo_id: str, note_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    owned_repository(db, user, repo_id, "reader")
    if not db.execute(delete(Note).where(Note.id == note_id, Note.repository_id == repo_id, Note.user_id == user.id)).rowcount:
        raise NotFound("Note not found.")
    db.commit()


# ---- documents -------------------------------------------------------------------------
def _doc(d: Document, number: int) -> dict:
    return {"kind": d.kind, "title": d.title, "content": d.content, "engine": d.engine, "created_at": d.created_at, "version": number}


@router.get("/repositories/{repo_id}/documents")
def list_documents(g: RepoGraph = Depends(graph)) -> list[dict]:
    have = {d.kind: d for d in g.db.scalars(select(Document).where(Document.version_id == g.v.id))}
    return [{"kind": k, "title": t, "about": a, "created_at": have[k].created_at if k in have else None, "engine": have[k].engine if k in have else None} for k, (t, a) in documents.KINDS.items()]


@router.post("/repositories/{repo_id}/documents")
def create_document(repo_id: str, body: S.DocumentIn, g: RepoGraph = Depends(graph), user: User = Depends(current_user)) -> dict:
    owned_repository(g.db, user, repo_id, "editor")  # everybody in the project reads the same documents
    hit(g.db, f"document:{user.id}", 40, 600)
    with slot(g.db, user.id, "document"):
        d, notice = documents.generate(g.db, user, g, body.kind, body.ai)
    return _doc(d, g.v.number) | {"notice": notice}


@router.get("/repositories/{repo_id}/documents/{kind}")
def read_document(kind: str, download: bool = False, g: RepoGraph = Depends(graph)):  # noqa: ANN201
    d = g.db.scalar(select(Document).where(Document.version_id == g.v.id, Document.kind == kind))
    if d is None:
        raise HTTPException(404, "This document has not been written for the current version yet.")
    if download:
        return Response(d.content, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{kind}.md"'})
    return _doc(d, g.v.number)
