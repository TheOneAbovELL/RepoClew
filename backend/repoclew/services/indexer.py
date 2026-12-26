"""The indexing job: archive -> stored files -> parsed facts -> relationship graph -> summaries.

Re-importing a repository creates a new version. Files whose content is unchanged keep their stored
bytes, parse results and rows; linking always yields the relationships of the whole snapshot, so none
can ever point at an older version.

The job is a row of steps, and each leaves its result in the database or the storage. A job that is
started again continues after the last one: files that were read are not read again, and files that
were parsed are not parsed again. Memory holds one batch while reading and parsing; only linking
needs the definitions of the whole repository at once.
"""

from __future__ import annotations

import gc
import hashlib
import logging
import math
import os
import posixpath
import tempfile
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import BinaryIO

from sqlalchemy import bindparam, delete, func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_scope
from ..intel import ENGINE_VERSION, linking
from ..intel.explain import symbol_summary
from ..intel.languages import detect
from ..intel.linking import TEST_PATH
from ..intel.overview import build_overview, file_summary
from ..models import (
    NOT_ANALYSED,
    Endpoint,
    File,
    Job,
    Relationship,
    Repository,
    RepositoryVersion,
    Symbol,
    new_id,
    now,
)
from ..security import seal, unseal
from ..storage import Missing, PackWriter, Storage, get_storage
from . import compiler_index, github, history, offers, rows, semantic, unresolved
from .archive import ArchiveError, Skipped, read_archive
from .classify import KIND_OF, Kind, classify, coverage
from .graph import RepoGraph
from .isolated import Died, Task, TooSlow, get_pool
from .parse_job import parse_file
from .parsed import StoredFile, load

log = logging.getLogger("repoclew.indexer")

CONFIG_FILES = {"package.json", "tsconfig.json", "jsconfig.json", "go.mod", "requirements.txt", "pyproject.toml", "Cargo.toml", "pom.xml", "Gemfile", "composer.json", "build.gradle", "build.gradle.kts", "mix.exs"}
LAYOUT = 1  # raise it when rows of an older version can no longer be copied into a new one
Report = Callable[[str, float, str], None]


class IndexingError(Exception):
    """Failure with a message that is safe and useful to show."""


class LeaseLost(Exception):
    """The job was cancelled, its repository was deleted, or another worker took it over."""


@dataclass(frozen=True)
class Lease:
    """Proof that this attempt still owns its job."""

    job_id: str
    worker: str
    attempt: int

    def hold(self, db: Session, **values: object) -> None:
        """Lock the job row until this transaction ends, or stop. Every write of a job starts with this,

        so a worker that was given up for dead can never mix its rows with those of its successor.
        """
        mine = (Job.id == self.job_id) & (Job.worker == self.worker) & (Job.attempts == self.attempt) & (Job.status == "running")
        if db.execute(update(Job).where(mine).values(heartbeat_at=now(), **values)).rowcount != 1:
            raise LeaseLost(self.job_id)


# One process parses about 0.4 MB of source a second and takes about 0.6 s to start,
# so another one pays for itself from roughly this much source onwards.
BYTES_PER_PROCESS = 600_000
SPARE_MEMORY = 1 << 30  # what other programs keep
MEMORY_PER_PROCESS = 150 << 20
SLOW_FILES = 20  # after this many, the rest of the import gets SLOW_SECONDS per file
SLOW_SECONDS = 3.0
CHECKPOINT_FILES, CHECKPOINT_SECONDS = 2000, 20.0  # parse results are saved this often


def _pool_size(todo: int, total_bytes: int) -> int:
    most = get_settings().parse_workers
    if not most:
        import psutil

        most = min(6, (os.cpu_count() or 2) // 2, (psutil.virtual_memory().available - SPARE_MEMORY) // MEMORY_PER_PROCESS)
    return max(1, min(most, todo, math.ceil(total_bytes / BYTES_PER_PROCESS)))


class _Packs:
    """Reads many slices of packs. Each pack is opened once, which for S3 means that it is downloaded once."""

    def __init__(self, storage: Storage, most: int = 40):
        self.storage, self.most = storage, most
        self.open: OrderedDict[str, BinaryIO] = OrderedDict()

    def read(self, pack: str, offset: int, length: int) -> bytes:
        if pack not in self.open:
            while len(self.open) >= self.most:
                self.open.popitem(last=False)[1].close()
            self.open[pack] = self.storage.open(pack)
        self.open.move_to_end(pack)
        self.open[pack].seek(offset)
        return self.open[pack].read(length)

    def __enter__(self) -> _Packs:
        return self

    def __exit__(self, *_: object) -> None:
        for f in self.open.values():
            f.close()
        self.open.clear()


@dataclass
class _Previous:
    """The version that is in use, when its results fit this engine."""

    id: str = ""
    same_engine: bool = False
    files: dict[str, tuple] = field(default_factory=dict)  # path -> row
    contents: dict[tuple[str, str], tuple] = field(default_factory=dict)  # (sha, language) -> row


_COLUMNS = (File.id, File.path, File.language, File.lines, File.size, File.sha, File.pack, File.pack_offset, File.pack_length, File.parse_pack, File.parse_offset, File.parse_length, File.parsed, File.has_errors, File.note, File.summary, File.importance)


class _Import:
    def __init__(self, lease: Lease, report: Report):
        self.lease, self.report, self.storage, self.cfg = lease, report, get_storage(), get_settings()
        self.started, self.timings = time.perf_counter(), {}
        self.workers = 1
        with session_scope() as db:
            job = db.get(Job, lease.job_id)
            repo, version = (db.get(Repository, job.repository_id), db.get(RepositoryVersion, job.version_id)) if job else (None, None)
            if repo is None or version is None:
                raise LeaseLost(lease.job_id)
            self.repo_id, self.version_id, self.repo_name, self.payload, self.user_id = repo.id, version.id, repo.name, dict(job.payload), job.user_id
            self.current = repo.current_version_id
            self.saved: dict = dict(version.stats or {})
        self.prefix = f"{self.repo_id}/{self.version_id}/{new_id()[:8]}"  # a retry never overwrites packs that an earlier attempt may still be writing

    def lap(self, name: str) -> None:
        self.timings[name] = round(time.perf_counter() - self.started - sum(self.timings.values()), 3)

    def _clear(self, *tables: type) -> None:
        with session_scope() as db:
            for table in tables:
                self.lease.hold(db)
                db.execute(delete(table).where(table.version_id == self.version_id))
                db.commit()

    # -- 1. read -----------------------------------------------------------------
    def previous(self) -> _Previous:
        if not self.current:
            return _Previous()
        with session_scope() as db:
            engine, stats = db.execute(select(RepositoryVersion.engine_version, RepositoryVersion.stats).where(RepositoryVersion.id == self.current)).one()
            found = db.execute(select(*_COLUMNS).where(File.version_id == self.current, File.pack != "")).all()
        return _Previous(self.current, engine == ENGINE_VERSION and stats.get("layout") == LAYOUT, {f.path: f for f in found}, {(f.sha, f.language): f for f in found})

    def read(self) -> None:
        """Store every file and its row. From here on the version can be read, while the analysis goes on."""
        if self.saved.get("engine") == ENGINE_VERSION and self.saved.get("layout") == LAYOUT and "read" in self.saved:
            log.info("The import continues after reading: job %s", self.lease.job_id)
            return
        with session_scope() as db:
            self.lease.hold(db)
            db.execute(update(RepositoryVersion).where(RepositoryVersion.id == self.version_id).values(status="indexing", stats={}))
        self._clear(Relationship, Endpoint, Symbol, File)  # a retried job starts clean
        commit = ""
        with tempfile.TemporaryFile() as tmp:
            if self.payload.get("github"):
                self.report("download", 0.02, f"Downloading {self.payload['github']} from GitHub")
                commit = github.download(self.payload["github"], self.payload.get("ref", ""), self.user_id, tmp, self.cfg.max_upload_mb << 20)
            else:
                try:
                    with self.storage.open(self.payload["archive"]) as src:
                        while chunk := src.read(1 << 20):
                            tmp.write(chunk)
                except Missing as exc:
                    raise IndexingError("The uploaded archive is no longer stored. Upload it again.") from exc
            tmp.seek(0)
            self.lap("fetch")
            self.report("read", 0.08, "Reading files")
            old, skipped, packs = self.previous(), Skipped(), PackWriter(self.storage, f"{self.prefix}-src")
            new: list[dict] = []
            same = reused = 0
            self.indexes = [{"key": self.payload["scip"], "root": self.payload.get("scip_root", ""), "from": "uploaded"}] if self.payload.get("scip") else []
            for path, data, size in read_archive(tmp, self.cfg, skipped, self._keep_index):
                row = self._file(path, data, size)
                here = old.files.get(path)
                if here is not None and (data is None or (here.sha, here.language) != (row["sha"], row["language"])):
                    here = None
                before = here or (old.contents.get((row["sha"], row["language"])) if data is not None else None)
                if before is not None:
                    row.update(pack=before.pack, pack_offset=before.pack_offset, pack_length=before.pack_length)
                    if old.same_engine and not before.note.startswith(NOT_ANALYSED):
                        reused += 1
                        if row["note"] == "" or Kind(KIND_OF.get(row["note"], "")).light:  # the same contents can be settings in one place and data in another
                            row.update(parse_pack=before.parse_pack, parse_offset=before.parse_offset, parse_length=before.parse_length)
                        if here is not None:
                            same += 1
                            row.update(id=here.id, parsed=here.parsed, has_errors=here.has_errors, summary=here.summary, importance=here.importance, note=here.note)
                elif data is not None:
                    row["pack"], row["pack_offset"], row["pack_length"] = packs.add(data)
                new.append(row)
            packs.flush()
        if not new:
            raise IndexingError("No source files were found. Dependencies, build output and binary files are left out on purpose.")
        new.sort(key=lambda r: r["path"])
        digest = hashlib.sha256()
        for r in new:
            digest.update(f"{r['path']}\0{r['sha']}\n".encode())
        copy = same * 2 >= len(new)
        with session_scope() as db:
            self.lease.hold(db)
            low, count = rows.span(db, File, old.id) if copy else (0, 0)
            if count > 4 * len(new):  # after many updates the ids have large gaps: write everything once
                copy, count = False, 0
            first = rows.reserve(db, File, count + len(new))
        shift, at = first - low, first + count
        for r in new:
            if copy and "id" in r:
                r["id"] += shift
            else:
                r["id"], at = at, at + 1
        with session_scope() as db:
            rows.write(db, self.lease.hold, File, new)
            self.saved = {"engine": ENGINE_VERSION, "layout": LAYOUT, "files": len(new), "reused": reused, "bytes": sum(r["size"] for r in new), "commit": commit or self.payload.get("commit", ""), "hash": digest.hexdigest(),
                          "copy": {"from": old.id, "files": shift} if copy else None,
                          "skipped": {"dependencies": skipped.dependencies, "binary": skipped.binary, "too_large": skipped.too_large[:50], "secrets": skipped.secrets[:50], "unsafe": skipped.unsafe, "over_limit": skipped.over_limit},
                          "scip": self.indexes, "read": True}
            self.lease.hold(db)
            db.execute(update(RepositoryVersion).where(RepositoryVersion.id == self.version_id).values(status="readable", stats=self.saved))
        self.lap("read")

    def _keep_index(self, path: str, entry: BinaryIO) -> int:
        """Put an index that came with the source aside until the files are parsed. Returns the bytes that were read."""
        if len(self.indexes) >= compiler_index.MOST:
            return 0
        key, limit, size = f"{self.prefix}-{len(self.indexes)}.scip", compiler_index.LIMIT, 0
        with tempfile.TemporaryFile() as tmp:
            while size <= limit and (chunk := entry.read(1 << 20)):
                size += len(chunk)
                tmp.write(chunk)
            if size <= limit:
                tmp.seek(0)
                self.storage.put(key, tmp)
                self.indexes.append({"key": key, "root": posixpath.dirname(path), "from": path})
        return size

    def _file(self, path: str, data: bytes | None, size: int) -> dict:
        lang = detect(path, (data or b"")[:4000])
        lid = lang.id if lang else ""
        kind = classify(path, lid, data) if data is not None else Kind("", f"Larger than {self.cfg.max_file_mb} MB: listed but not stored")
        return {"version_id": self.version_id, "path": path, "language": lid, "size": size, "sha": hashlib.sha256(data).hexdigest() if data is not None else "", "is_test": bool(TEST_PATH.search(path)),
                "lines": data.count(b"\n") + (not data.endswith(b"\n")) if data else 0, "note": kind.note, "pack": "", "pack_offset": 0, "pack_length": 0, "parse_pack": "", "parse_offset": 0, "parse_length": 0,
                "parsed": False, "has_errors": False, "summary": "", "importance": 0.0}

    # -- 2. parse ----------------------------------------------------------------
    def parse(self) -> None:
        light = [note for note, kind in KIND_OF.items() if Kind(kind).light]
        with session_scope() as db:
            todo = db.execute(select(File.id, File.language, File.size, File.pack, File.pack_offset, File.pack_length).where(
                File.version_id == self.version_id, File.parse_pack == "", File.pack != "", File.language != "", File.note.in_(["", *light])).order_by(File.size.desc(), File.path)).all()
            total = db.scalar(select(func.count()).select_from(File).where(File.version_id == self.version_id))
        ready = total - len(todo)
        self.report("parse", 0.2, f"Parsing {len(todo):,} files" + (f", {ready:,} ready" if ready else ""))
        self.workers = _pool_size(len(todo), sum(t.size for t in todo))
        if todo:
            self._parse(todo)
        self.lap("parse")

    def _parse(self, todo: list) -> None:
        by_id = {t.id: t for t in todo}
        parses, waiting, saved = PackWriter(self.storage, f"{self.prefix}-ast"), [], time.monotonic()
        slow = 0

        def allowed() -> float:
            return self.cfg.parse_seconds if slow < SLOW_FILES else min(SLOW_SECONDS, self.cfg.parse_seconds)

        def save() -> None:
            nonlocal saved
            parses.flush()  # first the pack, then the rows that refer to it
            with session_scope() as db:
                self.lease.hold(db)
                db.execute(update(File), waiting)
            waiting.clear()
            saved = time.monotonic()

        with _Packs(self.storage) as packs:
            def tasks(items: list) -> Iterator[Task]:
                for t in items:
                    yield Task(t.id, (t.language, zlib.decompress(packs.read(t.pack, t.pack_offset, t.pack_length))))

            def results() -> Iterator[tuple[int, object]]:
                """Files that took too long get a second chance, alone, once the rest is done."""
                nonlocal slow
                again = set()
                for key, out in get_pool().map(parse_file, tasks(todo), allowed, self.workers):
                    slow += isinstance(out, TooSlow)
                    if isinstance(out, TooSlow) and slow <= SLOW_FILES:
                        again.add(key)
                    else:
                        yield key, out
                if again:
                    yield from get_pool().map(parse_file, tasks([t for t in todo if t.id in again]), lambda: self.cfg.parse_seconds)

            for i, (key, out) in enumerate(results(), 1):
                if isinstance(out, bytes):
                    pack, offset, length = parses.add_compressed(out)
                    waiting.append({"id": key, "parse_pack": pack, "parse_offset": offset, "parse_length": length})
                else:  # the text stays readable; the next import tries again
                    why = "took too long" if isinstance(out, TooSlow) else "the parser stopped unexpectedly" if isinstance(out, Died) else "the parser failed"
                    log.warning("A file was not analysed (%s): job %s, %s, %s bytes", why, self.lease.job_id, by_id[key].language, by_id[key].size)
                    waiting.append({"id": key, "parse_pack": "", "parse_offset": 0, "parse_length": 0, "note": f"{NOT_ANALYSED}: {why}"})
                if len(waiting) >= CHECKPOINT_FILES or time.monotonic() - saved > CHECKPOINT_SECONDS:
                    save()
                if i % 25 == 0 or i == len(todo):
                    self.report("parse", 0.2 + 0.4 * i / len(todo), f"Parsed {i:,} of {len(todo):,} files")
            if waiting:
                save()

    # -- 3. link -----------------------------------------------------------------
    def link(self) -> None:
        self.report("link", 0.62, "Connecting files, functions and requests")
        with session_scope() as db:
            self.files = {f.path: f for f in db.execute(select(*_COLUMNS).where(File.version_id == self.version_id).order_by(File.path))}
        parsed: dict[str, StoredFile] = {}
        with _Packs(self.storage) as packs:
            for f in sorted(self.files.values(), key=lambda f: (f.parse_pack, f.parse_offset)):
                parsed[f.path] = self._facts(f, packs)
            self.parsed = {p: parsed[p] for p in self.files}
            self.index, self.about_index = compiler_index.read(self.storage, self.saved.get("scip") or [], self.files, self.parsed, lambda f: zlib.decompress(packs.read(f.pack, f.pack_offset, f.pack_length)), self.cfg.parse_seconds, self.workers)
            texts = {p: zlib.decompress(packs.read(f.pack, f.pack_offset, f.pack_length)).decode("utf-8", "replace")[:200_000] for p, f in self.files.items() if f.pack and _config(p)}
        self.lap("load")
        self._clear(Relationship, Endpoint, Symbol)  # left by an attempt that ended here
        with ThreadPoolExecutor(1, "copy-rows") as pool:  # the database works while Python links
            copying = pool.submit(self._copy)
            self._link(texts)
            self.lap("overview")
            self.first, self.kept = copying.result()
        self.lap("copy")  # what was left of it

    def _link(self, texts: dict[str, str]) -> None:
        self.linked = _link(self.parsed, texts, self._prior(), self.index)
        self.storage.put(_state_key(self.repo_id, self.version_id), seal("links", self.version_id, self.linked.state.dump()))
        self.linked.state = None  # it is as large as the relationships themselves
        unresolved.store(self.repo_id, self.version_id, getattr(self.linked, "unknown", {}))
        self.lap("link")
        self.overview = build_overview(self.repo_name, self.parsed, {p: f.lines for p, f in self.files.items()}, self.linked, texts)
        self.overview["coverage"] = coverage([(p, f.lines, f.language, f.note) for p, f in self.files.items()], NOT_ANALYSED, self.saved["skipped"]["over_limit"])
        if self.about_index:
            self.overview["compiler_index"] = compiler_index.about(self.about_index, self.index, {p: f.language for p, f in self.files.items()})

    def _facts(self, f, packs: _Packs) -> StoredFile:  # noqa: ANN001
        if not f.parse_pack:
            return StoredFile(language=f.language or ("unknown" if f.pack else ""), note=f.note or ("" if f.language or not f.pack else "Unrecognised file type"))
        try:
            pf = load(packs.read(f.parse_pack, f.parse_offset, f.parse_length))
        except (zlib.error, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:  # plain JSON, so damage can do no more than this
            log.warning("A stored parse result is damaged (%s): job %s, file %s", type(exc).__name__, self.lease.job_id, f.id)
            return StoredFile(language=f.language, note=f"{NOT_ANALYSED}: the stored result is damaged")
        pf.digest = f"{f.sha}:{f.language}:{ENGINE_VERSION}:{KIND_OF.get(f.note, '')}"
        if KIND_OF.get(f.note):
            pf.set_aside()  # another project's routes, stored data and programs are not those of this one
        return pf

    def _prior(self) -> object | None:
        """What linking the previous version left behind, when its rows can be reused."""
        if not self.saved.get("copy"):
            return None
        before = self.saved["copy"]["from"]
        try:
            blob = unseal("links", before, self.storage.get(_state_key(self.repo_id, before)))
        except Missing:
            return None
        if blob is None:  # it is unmarshalled, which is only safe for bytes that this installation wrote
            log.warning("The saved links of version %s were damaged or changed; everything is linked again: job %s", before, self.lease.job_id)
            return None
        return linking.LinkState.load(blob)

    # -- 4. store ----------------------------------------------------------------
    def store(self) -> None:
        self.report("store", 0.74, "Saving the index")
        with session_scope() as db:
            self._store(db)
        first = self.first
        self.lap("store")
        self.report("search", 0.92, "Preparing search")
        self.semantic = 0
        if semantic.enabled():
            self.semantic = semantic.build(self.storage, self.repo_id, self.version_id, [(first[p] + i, semantic.symbol_text(p, s)) for p, pf in self.parsed.items() for i, s in enumerate(pf.symbols) if s.kind not in ("key", "selector", "variable")])
        from ..ai import (
            wordindex,  # what the assistant searches, made here so that the first question does not wait for it
        )

        before = None
        if self.kept:  # their rows were copied in one piece, before those of new files
            was, at = next(iter(self.kept.values()))[0], next(iter(self.kept))
            before = wordindex.Before(self.saved["copy"]["from"], first[at] - was, min((first[p] for p in self.files if p not in self.kept), default=1 << 62))
        wordindex.store(self.repo_id, self.version_id, before)
        self.lap("search")

    def _unchanged(self, db: Session) -> dict[str, tuple[int, int]]:
        """Path -> (old id of the first symbol, how many), for files whose rows can be copied."""
        plan = self.saved.get("copy")
        if not plan or db.get(RepositoryVersion, plan["from"]) is None or (blocks := rows.symbol_blocks(db, plan["from"])) is None:
            return {}
        low, count = rows.span(db, File, plan["from"])
        out = {p: blocks.get(f.id - plan["files"], (0, 0)) for p, f in self.files.items() if low <= f.id - plan["files"] < low + count}
        if any(n != len(self.parsed[p].symbols) for p, (_, n) in out.items()):
            log.warning("The rows of version %s do not fit its files, so all are written again: job %s", plan["from"], self.lease.job_id)
            return {}
        return out

    def _copy(self) -> tuple[dict[str, int], dict[str, tuple[int, int]]]:
        """Take ids for all symbols, and copy the rows of unchanged files. Which of their relationships are outdated is known only
        after linking; those few are deleted again. Returns the first symbol id of each file and the copied files."""
        hold = self.lease.hold
        with session_scope() as db:
            kept = self._unchanged(db)
            before, shift = (self.saved["copy"]["from"], self.saved["copy"]["files"]) if kept else ("", 0)
            old_symbols, old_edges = (rows.span(db, Symbol, before), rows.span(db, Relationship, before)) if kept else ((0, 0), (0, 0))
            fresh = [p for p in self.files if p not in kept]
            hold(db)
            symbol_at = rows.reserve(db, Symbol, old_symbols[1] + sum(len(self.parsed[p].symbols) for p in fresh))
            edge_at = rows.reserve(db, Relationship, old_edges[1])
            db.commit()
            up = symbol_at - old_symbols[0]
            first, at = {p: at + up for p, (at, _) in kept.items()}, symbol_at + old_symbols[1]
            for p in fresh:
                first[p], at = at, at + len(self.parsed[p].symbols)
            if old_symbols[1]:
                rows.copy_symbols(db, hold, before, self.version_id, old_symbols, shift, up)
            if old_edges[1]:
                rows.copy_relationships(db, hold, before, self.version_id, old_edges, shift, up, edge_at - old_edges[0])
        return first, kept

    def _store(self, db: Session) -> None:
        """Nothing reads these rows until the version is marked ready."""
        hold, first, kept, edges = self.lease.hold, self.first, self.kept, [e for e in self.linked.edges if e.dst_file]
        redo = {p for p in self.files if p not in kept or p in self.linked.changed}
        redo |= {e.src_file for e in edges if e.dst_file not in kept or e.src_symbol and e.src_symbol[0] not in kept or e.dst_symbol and e.dst_symbol[0] not in kept}  # that end has new ids
        written = [e for e in edges if e.src_file in redo]
        hold(db)
        edge_at, endpoint_at = rows.reserve(db, Relationship, len(written)), rows.reserve(db, Endpoint, len(self.linked.endpoints))
        db.commit()
        self._update_files(db)
        rows.write(db, hold, Symbol, (self._symbol(p, i, s, first[p]) for p in self.files if p not in kept for i, s in enumerate(self.parsed[p].symbols)))
        rows.forget_relationships(db, hold, [self.files[p].id for p in redo if p in kept])
        rows.write(db, hold, Relationship, (self._edge(edge_at + i, e, first) for i, e in enumerate(written)))
        rows.write(db, hold, Endpoint, ({"id": endpoint_at + i, "version_id": self.version_id, "method": e.method[:10], "path": _text(e.path, 600), "file_id": self.files[e.file].id, "line": e.line, "framework": e.framework[:40],
                                         "handler": _text(e.handler_name, 200), "symbol_id": first[e.handler[0]] + e.handler[1] if e.handler else None, "note": _text(getattr(e, "note", ""), 200), "confidence": e.confidence} for i, e in enumerate(self.linked.endpoints)))
        self.stored = {"symbols_copied": sum(n for _, n in kept.values()), "relationships_written": len(written), "relationships": len(edges)}

    def _update_files(self, db: Session) -> None:
        by_file: dict[str, list] = {}
        for e in self.linked.endpoints:
            by_file.setdefault(e.file, []).append(e)
        new = []
        for p, f in self.files.items():
            pf = self.parsed[p]
            now_ = (pf.parsed, pf.has_errors, _text(f.note or pf.note, 240), _text(file_summary(p, pf, by_file.get(p))), self.linked.importance.get(p, 0.0))
            if now_ != (f.parsed, f.has_errors, f.note, f.summary, f.importance):
                new.append(dict(zip(("parsed", "has_errors", "note", "summary", "importance"), now_, strict=True)) | {"row": f.id})
        table = File.__table__
        stmt = update(table).where(table.c.id == bindparam("row"))
        for i in range(0, len(new), rows.BATCH):
            self.lease.hold(db)
            db.connection().execute(stmt, new[i:i + rows.BATCH])
            db.commit()

    def _symbol(self, path: str, i: int, s, first: int) -> dict:  # noqa: ANN001
        summary, how = symbol_summary(s, self.parsed[path].language)
        return {"id": first + i, "version_id": self.version_id, "file_id": self.files[path].id, "parent_id": first + s.parent if s.parent is not None else None, "name": _text(s.name, 200), "kind": s.kind, "start_line": s.start_line,
                "end_line": s.end_line, "name_line": s.name_line or s.start_line, "signature": _text(s.signature), "doc": _text(s.doc), "summary": _text(summary), "summary_source": how, "exported": s.exported,
                "params": s.params, "bases": s.bases, "meta": s.meta}

    def _edge(self, i: int, e, first: dict[str, int]) -> dict:  # noqa: ANN001
        return {"id": i, "version_id": self.version_id, "kind": e.kind, "src_file_id": self.files[e.src_file].id, "dst_file_id": self.files[e.dst_file].id,
                "src_symbol_id": first[e.src_symbol[0]] + e.src_symbol[1] if e.src_symbol else None, "dst_symbol_id": first[e.dst_symbol[0]] + e.dst_symbol[1] if e.dst_symbol else None,
                "line": e.line, "confidence": e.confidence, "provenance": e.provenance[:80], "label": _text(e.label, 300)}

    def keep_history(self) -> None:
        """Git history belongs to the version, but nothing in the index depends on it: a problem leaves the version without one."""
        try:
            if history.keep(self.repo_id, self.version_id, self.payload.get("history", ""), self.current):
                with session_scope() as db:
                    history.prepare(RepoGraph(db, db.get(Repository, self.repo_id), db.get(RepositoryVersion, self.version_id)))
        except Exception:
            log.exception("The history was not stored: job %s", self.lease.job_id)
        self.lap("history")

    def keep_offers(self) -> None:
        """What this version offers to the other repositories of its project. Without it, the first request makes it."""
        try:
            offers.keep(self.repo_id, self.version_id, self.parsed, self.linked.sent)
        except Exception:
            log.exception("What the repository offers to others was not stored: job %s", self.lease.job_id)
        self.lap("offers")

    # -- 5. publish --------------------------------------------------------------
    def publish(self) -> None:
        with session_scope() as db:
            # Finishing the job and publishing the version are one step: a finished version is never indexed again.
            self.lease.hold(db, status="done", stage="done", progress=1, message="Ready", finished_at=now())
            version = db.get(RepositoryVersion, self.version_id)
            version.status, version.indexed_at, version.engine_version = "ready", now(), ENGINE_VERSION
            version.commit_sha, version.content_hash = self.saved["commit"], self.saved["hash"]
            version.overview = self.overview
            version.stats = {k: self.saved[k] for k in ("files", "reused", "bytes", "skipped", "layout")} | {"semantic": self.semantic, "seconds": round(time.perf_counter() - self.started, 2), "timings": self.timings, "workers": self.workers, **self.stored}
            db.execute(update(Repository).where(Repository.id == self.repo_id).values(current_version_id=self.version_id))


def _config(path: str) -> bool:
    base = posixpath.basename(path)
    return base in CONFIG_FILES or base.endswith(".csproj") or base.lower().startswith(("readme", "tsconfig."))


def _state_key(repo_id: str, version_id: str) -> str:
    return f"{repo_id}/{version_id}/links.state"


@contextmanager
def _no_collector() -> Iterator[None]:
    """Loading and linking make millions of objects that stay, and no reference cycles worth finding: the collector would only read them again and again."""
    gc.collect()
    gc.disable()
    try:
        yield
    finally:
        gc.enable()


def _link(parsed: dict, texts: dict[str, str], prior: object | None, index: object | None = None):  # noqa: ANN202
    return linking.link(parsed, texts, prior=prior, index=index) if index is not None else linking.link(parsed, texts, prior=prior)


def run_index(lease: Lease, report: Report) -> None:
    job = _Import(lease, report)
    job.read()
    job.parse()
    with _no_collector():
        job.link()
    job.store()
    job.keep_history()
    job.keep_offers()
    job.publish()
    job.parsed = job.linked = None  # a large repository needs the memory for its lessons
    try:
        from .prepare import prepare  # not needed by the processes that only read files

        prepare(job.repo_id)
    except Exception:
        log.exception("Preparing the lessons after job %s failed", lease.job_id)
    try:  # the import has succeeded; housekeeping repeats whatever fails here
        if job.payload.get("archive"):
            job.storage.delete(job.payload["archive"])
        if job.payload.get("history"):
            job.storage.delete(job.payload["history"])
        for x in job.saved.get("scip") or []:
            job.storage.delete(x["key"])
        if job.current:
            job.storage.delete(_state_key(job.repo_id, job.current))  # only the newest version is ever updated
        prune(job.repo_id)
    except Exception:
        log.exception("Cleaning up after job %s failed", lease.job_id)


def _text(value: str, limit: int | None = None) -> str:
    """PostgreSQL refuses NUL characters and values longer than the column; SQLite accepts both."""
    return value.replace("\x00", "")[:limit]


def prune(repo_id: str) -> None:
    """Keep the newest versions and delete packs that nothing refers to any more."""
    from .prepare import keys as prepared

    storage = get_storage()
    with session_scope() as db:
        rows = db.execute(select(RepositoryVersion.id, RepositoryVersion.status).where(RepositoryVersion.repository_id == repo_id).order_by(RepositoryVersion.number.desc())).all()
        busy = set(db.scalars(select(Job.version_id).where(Job.repository_id == repo_id, Job.status.in_(("queued", "running")))))
    ready = [v for v, status in rows if status == "ready"]
    newest = next((i for i, (_, status) in enumerate(rows) if status == "ready"), len(rows))
    old = [*ready[get_settings().keep_versions:], *(v for v, status in rows[newest:] if status != "ready" and v not in busy)]
    for v in old:  # one short transaction each, and no storage call while it is open
        with session_scope() as db:
            packs = {p for col in (File.pack, File.parse_pack) for p in db.scalars(select(col).where(File.version_id == v, col != "").distinct())}
            for table in (Relationship, Endpoint, Symbol, File):
                db.execute(delete(table).where(table.version_id == v))
                db.commit()
            db.execute(delete(RepositoryVersion).where(RepositoryVersion.id == v))
        with session_scope() as db:
            family = select(RepositoryVersion.id).where(RepositoryVersion.repository_id == repo_id)
            used = {p for p in packs if db.scalar(select(File.id).where(File.version_id.in_(family), (File.pack == p) | (File.parse_pack == p)).limit(1))}
        for key in [*(packs - used), f"{repo_id}/{v}/vectors.npz", f"{repo_id}/{v}/words.npz", unresolved.key(repo_id, v), offers.key(repo_id, v), *history.keys(repo_id, v), *prepared(repo_id, v), _state_key(repo_id, v)]:
            storage.delete(key)


__all__ = ["ArchiveError", "IndexingError", "Lease", "LeaseLost", "run_index"]
