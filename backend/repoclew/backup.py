"""One archive with the database and every stored file.

The format is the same for SQLite and PostgreSQL and needs no database tools, so an
archive made on one can be restored on the other. The secret key is deliberately not
included: without the same REPOCLEW_SECRET_KEY, saved GitHub tokens cannot be read
and people have to connect GitHub again.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import Connection, Table, func, insert, select, text, update

from . import __version__
from .db import get_engine
from .models import Base, File, Repository, UTCDateTime
from .storage import Missing, get_storage

FORMAT = 1
BATCH = 1000
VOLATILE = {"rate_counters", "auth_sessions"}  # not worth keeping; signing in again is safer than reviving sessions


class BackupError(Exception):
    pass


def _tables() -> list[Table]:
    return [t for t in Base.metadata.sorted_tables if t.name not in VOLATILE]


def _revision(c: Connection) -> str:
    try:
        return c.execute(text("select version_num from alembic_version")).scalar_one()
    except Exception as exc:
        raise BackupError("The database has no RepoClew tables. Run “python -m repoclew migrate” first.") from exc


def _add(tar: tarfile.TarFile, name: str, fh: BinaryIO, size: int) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mtime = size, int(datetime.now(UTC).timestamp())
    tar.addfile(info, fh)


def create(target: Path) -> str:
    """Write a consistent archive while the application keeps running."""
    if target.exists():
        raise BackupError(f"{target} already exists.")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    storage, rows, needed = get_storage(), {}, set()
    try:
        with open(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as raw, tarfile.open(fileobj=raw, mode="w") as tar:
            engine = get_engine()
            with engine.connect() as c:
                if engine.dialect.name == "postgresql":
                    c = c.execution_options(isolation_level="REPEATABLE READ")
                else:
                    c.exec_driver_sql("BEGIN")  # one snapshot for all tables
                revision = _revision(c)
                for table in _tables():
                    with tempfile.TemporaryFile() as tmp:
                        n = 0
                        with gzip.GzipFile(fileobj=tmp, mode="wb", compresslevel=5, mtime=0) as z:
                            for row in c.execution_options(yield_per=BATCH).execute(select(table)):
                                z.write(json.dumps([v.isoformat() if isinstance(v, datetime) else v for v in row]).encode() + b"\n")
                                n += 1
                                if table.name == File.__tablename__:
                                    needed |= {row.pack, row.parse_pack} - {""}
                        size = tmp.tell()
                        tmp.seek(0)
                        _add(tar, f"tables/{table.name}.jsonl.gz", tmp, size)
                        rows[table.name] = n
                c.rollback()
            files = 0
            for key, _ in storage.list():
                try:
                    with storage.open(key) as f:
                        size = f.seek(0, io.SEEK_END)
                        f.seek(0)
                        _add(tar, f"files/{key}", f, size)
                except Missing:  # deleted since it was listed
                    continue
                files += 1
                needed.discard(key)
            if needed:
                raise BackupError(f"{len(needed)} stored files are missing, for example {sorted(needed)[0]}. If repositories were being updated or deleted, run the backup again.")
            manifest = json.dumps({"format": FORMAT, "repoclew": __version__, "revision": revision, "created": datetime.now(UTC).isoformat(), "rows": rows, "files": files,
                                   "columns": {t.name: [col.name for col in t.columns] for t in _tables()}}, indent=1).encode()
            _add(tar, "manifest.json", io.BytesIO(manifest), len(manifest))
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return f"Saved {sum(rows.values()):,} rows and {files:,} files to {target}. Keep REPOCLEW_SECRET_KEY somewhere safe as well: it is not in the archive."


def _rows(tar: tarfile.TarFile, table: Table, columns: list[str]) -> Iterator[list[dict]]:
    dates = {c.name for c in table.columns if isinstance(c.type, UTCDateTime)}
    batch: list[dict] = []
    with gzip.open(tar.extractfile(f"tables/{table.name}.jsonl.gz")) as lines:
        for line in lines:
            batch.append({k: datetime.fromisoformat(v) if k in dates and v else v for k, v in zip(columns, json.loads(line), strict=True)})
            if len(batch) == BATCH:
                yield batch
                batch = []
    if batch:
        yield batch


def restore(source: Path) -> str:
    """Load an archive. Refuses to touch a database that already has accounts in it."""
    if not source.is_file():
        raise BackupError(f"{source} does not exist.")
    from .__main__ import migrate

    migrate()
    storage, engine = get_storage(), get_engine()
    written: list[str] = []
    try:
        with tarfile.open(source, "r:") as tar, engine.begin() as c:
            try:
                manifest = json.load(tar.extractfile("manifest.json"))
            except KeyError as exc:
                raise BackupError("This archive is incomplete: it has no manifest.") from exc
            if manifest["format"] != FORMAT or manifest["revision"] != _revision(c):
                raise BackupError(f"The archive belongs to RepoClew {manifest.get('repoclew') or manifest.get('codescope')} (database {manifest['revision']}). Restore it with that version, then upgrade.")
            if any(c.scalar(select(func.count()).select_from(t)) for t in _tables()) or next(iter(storage.list()), None):
                raise BackupError("The database or the storage is not empty. Restore only into a new installation.")
            for member in tar:
                if member.name.startswith("files/") and member.isfile():
                    written.append(member.name.removeprefix("files/"))
                    storage.put(written[-1], tar.extractfile(member))
            current: list[dict] = []
            for table in _tables():
                n = 0
                for batch in _rows(tar, table, manifest["columns"][table.name]):
                    if table.name == Repository.__tablename__:  # refers to versions, which refer back to repositories
                        current += [{"b_id": r["id"], "b_version": r["current_version_id"]} for r in batch if r["current_version_id"]]
                        batch = [r | {"current_version_id": None} for r in batch]
                    c.execute(insert(table), batch)
                    n += len(batch)
                if n != manifest["rows"][table.name]:
                    raise BackupError(f"The archive is damaged: {table.name} has {n} rows instead of {manifest['rows'][table.name]}.")
                if engine.dialect.name == "postgresql" and "id" in table.c and table.c.id.autoincrement and table.c.id.type.python_type is int:
                    c.execute(text(f"select setval(pg_get_serial_sequence('{table.name}', 'id'), coalesce(max(id), 1), max(id) is not null) from {table.name}"))
            repos = Repository.__table__
            for r in current:
                c.execute(update(repos).where(repos.c.id == r["b_id"]).values(current_version_id=r["b_version"]))
            if len(written) != manifest["files"]:
                raise BackupError(f"The archive is damaged: it has {len(written)} files instead of {manifest['files']}.")
    except BaseException as exc:
        for key in written:  # the database is rolled back; leave nothing behind, so that restoring can be tried again
            storage.delete(key)
        if isinstance(exc, tarfile.TarError | EOFError | gzip.BadGzipFile):
            raise BackupError("This is not a readable RepoClew backup.") from exc
        raise
    return f"Restored {sum(manifest['rows'].values()):,} rows and {len(written):,} files. Everyone has to sign in again."


def piped(what: str) -> str:
    """Use standard input or output, for containers. The archive is completed first, so a failure never looks like a short backup."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "repoclew.tar"
        if what == "backup":
            done = create(file)
            with file.open("rb") as f:
                shutil.copyfileobj(f, sys.stdout.buffer, 1 << 20)
            sys.stdout.buffer.flush()
            return done.replace(str(file), "standard output")
        with file.open("wb") as f:
            shutil.copyfileobj(sys.stdin.buffer, f, 1 << 20)
        return restore(file)
