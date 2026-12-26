"""Keeps a repository up to date with a folder on this computer: python -m repoclew watch FOLDER --account EMAIL.

The folder is hostile input, like every repository. Nothing in it is run and no link in it is followed. The only program
that is started is Git, with one fixed command, found outside the folder, and with settings that take away every way in
which the configuration of a repository can start another program.

Files are compared by time and size every two seconds, which needs no other library and works on every file system. What
is imported goes through the same functions as an upload in the browser, with the same limits.
"""

from __future__ import annotations

import fnmatch
import hashlib
import logging
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException, UploadFile
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from . import logs, worker
from .config import Settings, get_settings
from .db import session_scope
from .intel import ENGINE_VERSION
from .models import Job, Project, Repository, RepositoryVersion, User, now
from .services import history
from .services.archive import (
    BINARY_EXT,
    SECRET_FILES,
    SKIP_DIRS,
    SKIP_FILES,
    ArchiveError,
    Skipped,
    output_folders,
    read_archive,
)
from .storage import StorageError, get_storage

log = logging.getLogger("repoclew.watch")
POLL, QUIET = 2.0, 1.5  # seconds
RESTLESS = 120.0  # after this long without a quiet moment, say so
WORKER_SILENT = 60.0  # a worker that has not reported for this long is not running
GIT_SECONDS = 120.0
MAX_RULES, MAX_IGNORE_BYTES = 2000, 256 << 10


class Stopped(Exception):
    """Watching cannot go on. The message is shown."""


# ---- .gitignore ---------------------------------------------------------------------
@dataclass(frozen=True)
class Rule:
    parts: tuple[re.Pattern[str] | None, ...]  # one for each folder of the pattern, None for **
    folders_only: bool
    keep: bool  # it began with "!"


def _segment(text: str) -> re.Pattern[str]:
    """One name with wildcards. ``fnmatch`` builds expressions that cannot take exponential time."""
    text = re.sub(r"\\(.)", lambda m: f"[{m[1]}]" if m[1] in "*?[" else m[1], text).replace("[^", "[!")
    return re.compile(fnmatch.translate(text), re.IGNORECASE if os.name == "nt" else 0)


def rule(line: str) -> Rule | None:
    """One line of a .gitignore file, or None when it says nothing."""
    line = line.rstrip("\r\n")
    if not line.endswith("\\ "):
        line = line.rstrip(" ")
    if not line or line.startswith("#") or len(line) > 1000:
        return None
    keep = line.startswith("!")
    line = line[1:] if keep else line
    folders_only = line.endswith("/")
    body = line.rstrip("/")
    tied = "/" in body
    parts = [p for p in body.split("/") if p]
    if not parts or parts.count("**") > 5:
        return None
    try:
        made = [None if p == "**" else _segment(p) for p in parts]
    except re.error:
        return None
    if not tied:
        made.insert(0, None)
    if made[-1] is None and len(made) > 1:  # a/** is everything inside a, not a itself
        made[-1:] = [None, _segment("*")]
    return Rule(tuple(made), folders_only, keep)


def _fits(parts: tuple[re.Pattern[str] | None, ...], names: list[str]) -> bool:
    """Whether the parts of a pattern cover all these names. ``reached`` holds how many parts can be used up so far."""
    def past(at: set[int]) -> set[int]:
        out = set(at)
        for i in at:
            while i < len(parts) and parts[i] is None:
                i += 1
                out.add(i)
        return out

    reached = past({0})
    for name in names:
        reached = past({i if parts[i] is None else i + 1 for i in reached if i < len(parts) and (parts[i] is None or parts[i].match(name))})
        if not reached:
            return False
    return len(parts) in reached


class Ignored:
    """What the .gitignore files of a folder leave out. Answers are kept until one of these files changes."""

    def __init__(self, root: Path):
        self.root = root
        self.rules: dict[str, tuple[tuple[int, int], list[Rule]]] = {}  # folder -> (time and size, rules)
        self.known: dict[tuple[str, bool], bool] = {}

    def read(self, folder: str, entry: os.DirEntry[str] | None) -> None:
        """Take the rules of a folder from its .gitignore, or forget them. A link is not read, as in Git."""
        about = None
        if entry is not None and not _is_link(entry) and entry.is_file(follow_symlinks=False):
            st = entry.stat(follow_symlinks=False)
            about = (st.st_mtime_ns, st.st_size)
        if about == (self.rules[folder][0] if folder in self.rules else None):
            return
        self.known.clear()
        if about is None:
            del self.rules[folder]
            return
        try:
            with open(entry.path, "rb") as f:  # type: ignore[union-attr]
                lines = f.read(MAX_IGNORE_BYTES).decode("utf-8-sig", "replace").split("\n")
        except OSError:
            lines = []
        self.rules[folder] = about, [r for r in map(rule, lines[:MAX_RULES]) if r is not None]

    def has(self, path: str, is_folder: bool) -> bool:
        """Folders are asked before what is in them: what lies in an ignored folder cannot be taken back."""
        hit = self.known.get((path, is_folder))
        if hit is None:
            hit = self.known[(path, is_folder)] = self._decide(path.split("/"), is_folder)
        return hit

    def _decide(self, names: list[str], is_folder: bool) -> bool:
        for depth in range(len(names) - 1, -1, -1):  # the closest file decides, and in it the last line that fits
            found = self.rules.get("/".join(names[:depth]))
            for r in reversed(found[1] if found else ()):
                if (is_folder or not r.folders_only) and _fits(r.parts, names[depth:]):
                    return not r.keep
        return False


# ---- reading the folder ---------------------------------------------------------------
def _is_link(entry: os.DirEntry[str]) -> bool:
    return entry.is_symlink() or entry.is_junction()


@dataclass
class Folder:
    """The files that would be imported, with time and size. Links are never followed."""

    root: Path
    cfg: Settings
    ignored: Ignored = field(init=False)
    left_out: int = 0  # files over the size limit, counted by the last look

    def __post_init__(self) -> None:
        self.ignored = Ignored(self.root)
        self.own = self.cfg.data_dir.resolve()  # our own database must never be imported

    def look(self) -> dict[str, tuple[int, int]]:
        found: dict[str, tuple[int, int]] = {}
        self.left_out = 0
        waiting = [""]
        while waiting:
            folder = waiting.pop()
            for e in self._entries(folder):
                path = f"{folder}/{e.name}" if folder else e.name
                if _is_link(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name not in SKIP_DIRS and not e.name.endswith(".egg-info") and Path(e.path) != self.own and not self.ignored.has(path, True):
                        waiting.append(path)
                elif e.is_file(follow_symlinks=False) and self._wanted(path, e.name):
                    st = e.stat(follow_symlinks=False)
                    if st.st_size > self._limit(e.name):
                        self.left_out += 1
                    else:
                        found[path] = (st.st_mtime_ns, st.st_size)
            if len(found) > self.cfg.max_archive_entries:
                raise Stopped(f"The folder has more than {self.cfg.max_archive_entries:,} files. Name a smaller folder, or leave parts out with .gitignore.")
        made = output_folders(found) if found else set()
        return {p: x for p, x in found.items() if not any(p.startswith(m + "/") for m in made)} if made else found

    def _entries(self, folder: str) -> list[os.DirEntry[str]]:
        try:
            with os.scandir(self.root / folder) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            if not folder:
                raise Stopped(f"{self.root} cannot be read any more.") from None
            return []  # removed meanwhile, or not ours to read
        self.ignored.read(folder, next((e for e in entries if e.name == ".gitignore"), None))
        return entries

    def _limit(self, name: str) -> int:
        return self.cfg.max_unpacked_mb << 20 if name.lower().endswith(".scip") else self.cfg.max_file_mb << 20

    def _wanted(self, path: str, name: str) -> bool:
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        return name not in SKIP_FILES and ext not in BINARY_EXT and not SECRET_FILES.search(path) and not self.ignored.has(path, False)

    def _open(self, path: str, safe: dict[str, bool]) -> BinaryIO | None:
        """The file, if it still is a file inside the folder. It can have been replaced by a link since it was seen."""
        full = self.root / path
        parent = str(full.parent)
        if parent not in safe:
            safe[parent] = Path(os.path.realpath(parent)).is_relative_to(self.root)
        try:
            if not safe[parent] or not stat.S_ISREG(os.lstat(full).st_mode):
                return None
            fd = os.open(full, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            if stat.S_ISREG(os.fstat(fd).st_mode):
                return os.fdopen(fd, "rb")
            os.close(fd)
        except OSError:
            pass
        return None

    def pack(self, files: dict[str, tuple[int, int]], out: BinaryIO) -> list[str]:
        """Write these files as a ZIP archive. Returns those that could not be read."""
        missing, total, safe = [], 0, {}
        most, limit = self.cfg.max_unpacked_mb << 20, self.cfg.max_upload_mb << 20
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for path in sorted(files):
                fh = self._open(path, safe)
                if fh is None or not _printable(path):
                    missing.append(path)
                    if fh is not None:
                        fh.close()
                    continue
                with fh:
                    info = zipfile.ZipInfo(f"folder/{path}")  # one folder around everything, which the import removes
                    info.compress_type = zipfile.ZIP_DEFLATED
                    data = fh.read(self._limit(path) + 1)
                total += len(data)
                if total > most:
                    raise Stopped(f"The folder holds more than {self.cfg.max_unpacked_mb} MB of files. Name a smaller folder, or leave parts out with .gitignore.")
                z.writestr(info, data)
                if out.tell() > limit:
                    raise Stopped(f"The folder is larger than the {self.cfg.max_upload_mb} MB limit for an import.")
        return missing


def _printable(path: str) -> bool:
    try:
        path.encode()
    except UnicodeEncodeError:  # a name that is not valid text
        return False
    return "\\" not in path


def contents(archive: BinaryIO, cfg: Settings) -> str:
    """The digest that an import of this archive gets, to see whether anything really changed. Compiler indexes are added to it."""
    indexes = []

    def index(path: str, entry: BinaryIO) -> int:
        data = entry.read()
        indexes.append(hashlib.sha256(data).hexdigest())
        return len(data)

    rows = sorted((path, hashlib.sha256(data).hexdigest() if data is not None else "") for path, data, _ in read_archive(archive, cfg, Skipped(), index))
    digest = hashlib.sha256()
    for path, sha in rows:
        digest.update(f"{path}\0{sha}\n".encode())
    archive.seek(0)
    return ":".join([digest.hexdigest(), *indexes])


# ---- Git ---------------------------------------------------------------------------------
# Settings of a repository that name a program, or that make this command use one. These here win over its own.
_HARMLESS = {"core.fsmonitor": "false", "core.sshCommand": "false", "core.pager": "cat", "core.hooksPath": os.devnull, "core.quotePath": "true", "log.showSignature": "false", "gpg.program": "false", "gpg.openpgp.program": "false",
             "gpg.ssh.program": "false", "gpg.x509.program": "false", "diff.external": "", "credential.helper": "", "protocol.allow": "never", "color.ui": "false", "log.follow": "false", "mailmap.file": "", "mailmap.blob": ""}


def git_environment(root: Path) -> dict[str, str]:
    """The environment without anything that steers Git, and with settings under which it starts no other program."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "CODESCOPE_", "REPOWEAVE_", "REPOCLEW_")) and k.upper() not in ("PAGER", "LESS", "SSH_ASKPASS")}
    env |= {"GIT_CONFIG_NOSYSTEM": "1", "GIT_OPTIONAL_LOCKS": "0", "GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", "GIT_CONFIG_COUNT": str(len(_HARMLESS)), "LC_ALL": "C"}
    env["GIT_CEILING_DIRECTORIES"] = str(root.parent)  # with a broken .git, Git would take a repository further up
    for i, (name, value) in enumerate(_HARMLESS.items()):
        env |= {f"GIT_CONFIG_KEY_{i}": name, f"GIT_CONFIG_VALUE_{i}": value}
    return env


def find_git(root: Path) -> str | None:
    """Git from the search path, but never from the folder: Windows would otherwise prefer a git.exe that lies there."""
    for place in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(place.strip('"'))
        if not place or not folder.is_absolute():
            continue
        program = folder / ("git.exe" if os.name == "nt" else "git")
        if program.is_file() and os.access(program, os.X_OK) and not Path(os.path.realpath(program)).is_relative_to(root) and not folder.is_relative_to(root):
            return str(program)
    return None


def _has_git(root: Path) -> bool:
    return (root / ".git").exists() and not (root / ".git").is_symlink()


def git_log(root: Path, out: BinaryIO) -> str:
    """Write the history of the folder to ``out``. Returns why there is none, or an empty text."""
    if not _has_git(root):
        return "The folder itself is not a Git repository, so no history is sent."
    program = find_git(root)
    if program is None:
        return "Git was not found, so no history is sent."
    done = subprocess.Popen([program, *history.GIT_LOG], cwd=root, env=git_environment(root), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False)
    late = threading.Event()

    def stop() -> None:
        late.set()  # before the end of Git, which the reader below can notice at once
        done.kill()

    timer = threading.Timer(GIT_SECONDS, stop)
    timer.start()
    size = 0
    try:
        while chunk := done.stdout.read(1 << 16):  # type: ignore[union-attr]
            size += len(chunk)
            if size > history.MAX_BYTES:
                break
            out.write(chunk)
    finally:
        timer.cancel()
        done.kill()  # nothing more is read; does nothing when it has ended
        done.stdout.close()  # type: ignore[union-attr]
        code = done.wait()
    if late.is_set():
        return f"Git took longer than {GIT_SECONDS:g} seconds, so no history is sent."
    if size > history.MAX_BYTES:
        out.truncate(_last_commit(out))
        out.seek(0)
        return ""
    if code or not size:
        return "Git gave no history. That is usual without a commit, or when the folder belongs to another user."
    out.seek(0)
    return ""


def _last_commit(out: BinaryIO) -> int:
    """Where the last commit begins, which is not complete when the text was cut."""
    end = out.tell()
    start = max(0, end - (4 << 20))
    out.seek(start)
    at = out.read(end - start).rfind(b"\n\x01")
    return start + at + 1 if at >= 0 else end


# ---- importing ----------------------------------------------------------------------------------
def _tell(text: str) -> None:
    """One plain line for each event. Names of files cannot move the cursor or start a line of their own."""
    print(time.strftime("%H:%M:%S ") + "".join(c if c.isprintable() else "?" for c in text), flush=True)


def _several(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _difference(before: dict, after: dict) -> str:
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    return f"{_several(len(changed), 'file')} changed: {', '.join(changed[:3])}" + (f" and {len(changed) - 3:,} more" if len(changed) > 3 else "")


@contextmanager
def _plain_errors() -> Iterator[None]:
    """What the web routes answer with a status becomes a sentence here."""
    try:
        yield
    except HTTPException as exc:
        raise Again(str(exc.detail), float((exc.headers or {}).get("Retry-After", 0))) if exc.status_code in (409, 429) else Refusal(str(exc.detail), exc.status_code) from exc
    except (StorageError, ArchiveError) as exc:
        raise Refusal(str(exc), 0) from exc


class Refusal(Exception):
    """This state of the folder cannot be imported. The next change is tried again."""

    def __init__(self, text: str, status: int):
        super().__init__(text)
        self.status = status


class Again(Exception):
    """Not now, but the same import can work later."""

    def __init__(self, text: str, wait: float):
        super().__init__(text)
        self.wait = max(5.0, wait)


class Watcher:
    def __init__(self, folder: Path, email: str, name: str = "", tell: Callable[[str], None] = _tell):
        self.root = Path(os.path.realpath(folder))
        if not self.root.is_dir():
            raise Stopped(f"{folder} is not a folder.")
        if self.root == Path(self.root.anchor) or self.root == Path.home():
            raise Stopped("Name the folder of one project, not a whole disk or a home folder.")
        self.cfg, self.tell = get_settings(), tell
        self.folder = Folder(self.root, self.cfg)
        if self.root.is_relative_to(self.folder.own):
            raise Stopped("This is the data folder of RepoClew itself.")
        self.email, self.name = email.strip().lower(), (name or self.root.name).strip()[:120]
        self.seen: dict[str, tuple[int, int]] = {}
        self.digest = ""
        self.last_beat = 0.0  # when an import in this process looked like a running worker
        self.repo_id = self._find(bool(name))

    # -- the account and the repository ------------------------------------------------
    def _user(self, db: Session) -> User:
        user = db.scalar(select(User).where(User.email == self.email))
        if user is None:
            raise Stopped("No account has that email address.")
        return user

    def _find(self, named: bool) -> str:
        """The id of the repository to update, or "" when the first import makes one."""
        try:
            with session_scope() as db:
                user = self._user(db)
                found = db.execute(select(Repository.id, Repository.source).join(Project).where(Project.owner_id == user.id, (Repository.name == self.name) | (Repository.id == self.name)).order_by(Repository.created_at)).all()
        except (OperationalError, ProgrammingError) as exc:
            raise Stopped("The database is not ready. Run “python -m repoclew migrate” first.") from exc
        if len(found) > 1:
            raise Stopped(f"There are {len(found)} repositories called {self.name}. Name one by its id with --repository: {', '.join(r.id for r in found)}.")
        if found and not named and found[0].source != "local":
            raise Stopped(f"There already is a repository called {self.name}, which did not come from a folder. Use --repository to update it, or to choose another name.")
        return found[0].id if found else ""

    def _up_to_date(self, digest: str) -> bool:
        """Whether the current version already holds these files, read by this engine, and has a history if there can be one."""
        with session_scope() as db:
            repo = db.get(Repository, self.repo_id) if self.repo_id else None
            v = db.get(RepositoryVersion, repo.current_version_id) if repo is not None and repo.current_version_id else None
            same = v is not None and v.content_hash == digest and v.engine_version == ENGINE_VERSION
            version = v.id if v is not None else ""
        if not same or not _has_git(self.root):
            return same
        try:
            get_storage().open(history.key(self.repo_id, version)).close()
        except StorageError:
            return False
        return True

    # -- one import -------------------------------------------------------------------
    def bring(self, files: dict[str, tuple[int, int]]) -> str:
        """Import this state of the folder. Returns the id of the job, or "" when nothing is different."""
        if not files:
            raise Refusal("The folder has no files to import.", 0)
        with tempfile.TemporaryFile() as archive, tempfile.TemporaryFile() as log_of_git, _plain_errors():
            missing = self.folder.pack(files, archive)
            if missing:
                self.tell(f"{_several(len(missing), 'file')} could not be read and {'is' if len(missing) == 1 else 'are'} left out, for example {missing[0]}")
            archive.seek(0)
            digest = contents(archive, self.cfg)
            if digest == self.digest or not self.digest and self._up_to_date(digest):
                self.digest = digest
                return ""
            why = git_log(self.root, log_of_git)
            if why and not self.digest:
                self.tell(why)
            job = self._send(archive, None if why else log_of_git)
            self.digest = digest
            return job

    def _send(self, archive: BinaryIO, log_of_git: BinaryIO | None) -> str:
        """Create the import with the functions of the web routes, so that the same limits hold."""
        from .api import repositories, schemas

        parts = {"file": UploadFile(archive, filename=f"{self.name}.zip"), "scip": None, "scip_root": "", "history": UploadFile(log_of_git, filename="history.txt") if log_of_git is not None else None}
        with session_scope() as db:
            user = self._user(db)
            if self.repo_id:
                return repositories.update_from_upload(self.repo_id, user=user, db=db, **parts)["id"]
            project = db.scalar(select(Project).where(Project.owner_id == user.id, Project.name == self.name).order_by(Project.created_at).limit(1))
            project_id = project.id if project is not None else repositories.create_project(schemas.ProjectIn(name=self.name), user=user, db=db)["id"]
            made = repositories.upload(project_id, None, name=self.name, source="local", user=user, db=db, **parts)
            self.repo_id = made["id"]
            return made["job"]["id"]

    # -- the job ------------------------------------------------------------------------
    def _worker_runs(self) -> bool:
        try:
            beat = logs.heartbeat_file().stat().st_mtime
        except OSError:
            return False
        return time.time() - beat < WORKER_SILENT and beat > self.last_beat

    def _take(self, job_id: str) -> bool:
        """Claim exactly this job, as a worker claims the next one: when it waits, or when its worker has gone."""
        with session_scope() as db:
            free = (Job.status == "queued") | (Job.status == "running") & (Job.heartbeat_at < now() - worker.STALE)
            mine = {"status": "running", "worker": f"watch:{os.getpid()}", "attempts": Job.attempts + 1, "heartbeat_at": now(), "started_at": now(), "error": ""}
            return db.execute(update(Job).where(Job.id == job_id, free).values(**mine)).rowcount == 1

    def _run_here(self, job_id: str) -> None:
        lease = worker.lease_of(job_id)
        try:
            worker.execute(job_id)
        except BaseException:
            if lease is not None:
                worker._close(lease, None, refund=True)  # back to the queue: the next worker does it
            raise
        finally:
            self.last_beat = time.time()

    def finish(self, job_id: str) -> None:
        """Wait until the job has ended. Without a running worker it is done in this process."""
        waited = False
        while True:
            with session_scope() as db:
                job = db.get(Job, job_id)
                state = (job.status, job.error, job.version_id) if job is not None else ("gone", "", "")
                number = db.scalar(select(RepositoryVersion.number).where(RepositoryVersion.id == state[2]))
            if state[0] == "done":
                self.tell(f"Version {number} of {self.name} is ready.")
                return
            if state[0] == "failed":
                raise Refusal(f"The import failed: {state[1]}", 0)
            if state[0] == "gone":
                raise Stopped(f"The repository {self.name} was removed. Watching has ended.")
            if not self._worker_runs() and self._take(job_id):
                self.tell("The server is not running, so the import runs here.")
                self._run_here(job_id)
                continue
            if not waited:
                waited = True
                self.tell("Waiting for the server to import it.")
            time.sleep(0.5)

    def _left_behind(self) -> str:
        """An import of this repository that nobody will do, because the server has stopped."""
        if not self.repo_id or self._worker_runs():
            return ""
        with session_scope() as db:
            return db.scalar(select(Job.id).where(Job.repository_id == self.repo_id, Job.status.in_(("queued", "running"))).limit(1)) or ""

    def _end(self, job_id: str) -> None:
        try:
            self.finish(job_id)
        except Refusal as exc:
            self.tell(str(exc))

    def once(self, files: dict[str, tuple[int, int]] | None = None) -> bool:
        """Import the folder as it is now, if it differs. False when that did not work."""
        files = files if files is not None else self.folder.look()
        try:
            job = self.bring(files)
            if job:
                self.tell(f"Importing {_several(len(files), 'file')}." + (f" {_several(self.folder.left_out, 'file')} over the size limit left out." if self.folder.left_out else ""))
                self.finish(job)
            elif not self.seen:
                self.tell(f"{self.name} is up to date.")
        except Refusal as exc:
            if exc.status == 404:
                raise Stopped(f"The repository {self.name} was removed. Watching has ended.") from exc
            self.tell(str(exc))
            self.digest = ""
            return False
        finally:
            self.seen = files
        return True

    # -- watching -------------------------------------------------------------------------
    def settled(self) -> dict[str, tuple[int, int]] | None:
        """The state of the folder once it is quiet, or None when nothing has changed."""
        state = self.folder.look()
        if state == self.seen:
            return None
        began, said = time.monotonic(), False
        while True:
            time.sleep(QUIET)
            after = self.folder.look()
            if after == state:
                return after if after != self.seen else None
            if not said and time.monotonic() - began > RESTLESS:
                said = True
                self.tell(f"Files keep changing, so there is no new version yet. {_difference(state, after)}")
            state = after

    def run(self, once: bool = False) -> bool:
        def patient(files: dict[str, tuple[int, int]] | None = None) -> bool:
            while True:
                before = self.seen
                try:
                    return self.once(files)
                except Again as exc:
                    if waiting := self._left_behind():
                        self.seen, files = before, None
                        self._end(waiting)
                        continue
                    if once:
                        self.tell(str(exc))
                        return False
                    self.seen = before
                    self.tell(f"{exc} Trying again in {exc.wait:.0f} seconds.")
                    time.sleep(exc.wait)
                    files = None

        done = patient()
        if once:
            return done
        self.tell(f"Watching {self.root}. Press Ctrl+C to stop.")
        while True:
            time.sleep(POLL)
            before = self.seen
            files = self.settled()
            if files is not None:
                self.tell(_difference(before, files))
                patient(files)


def main(folder: Path, email: str, name: str = "", once: bool = False) -> int:
    """The exit code: 0 when all went well or after Ctrl+C, 1 when it could not go on."""
    logging.basicConfig(level="WARNING", stream=sys.stderr)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an old console cannot show every name
    from .services import isolated

    try:
        return 0 if Watcher(folder, email, name).run(once) else 1
    except Stopped as exc:
        _tell(str(exc))
        return 1
    except KeyboardInterrupt:
        _tell("Stopped.")
        return 0
    finally:
        isolated.close_all()


__all__ = ["Folder", "Ignored", "Stopped", "Watcher", "main", "rule"]
