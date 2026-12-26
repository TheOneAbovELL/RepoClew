"""Background worker. Any number may run at once; jobs are claimed from the database.

A worker is a small tree of processes, because imported code is hostile input:

* the supervisor claims jobs, reports that it is alive and enforces time limits;
* one job process does the import and never parses anything itself;
* parsing processes read the source, one file at a time, and are killed when a file takes too long.

While a large import runs, a second lane with a job process of its own takes small ones, so nobody
waits an hour for a repository that needs two seconds.

Nothing that a repository contains runs in the supervisor, so a job counts as
abandoned only when its worker has really gone. Jobs whose worker went away are
given back to the queue, so a crash or a restart costs time but not the import.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import os
import signal
import socket
import threading
import time
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import case, func, or_, select, text, update
from sqlalchemy.orm import Session, aliased

from . import housekeeping, logs
from .config import get_settings
from .db import get_engine, session_scope
from .models import Job, RepositoryVersion, now
from .services import github
from .services.indexer import ArchiveError, IndexingError, Lease, LeaseLost, run_index
from .services.isolated import CannotStart, get_pool
from .services.parse_job import parse_file
from .storage import FULL, StorageError, is_full

log = logging.getLogger("codescope.worker")
STALE = timedelta(seconds=90)
BEAT = 10.0
MAX_ATTEMPTS = 3
START_WARNING = 10.0
START_LIMIT = 60.0
GRACE = 15.0  # how long a job process may take to notice that its job was cancelled
CLEAN_EVERY = 6 * 3600.0
SMALL = 10 << 20  # bytes of an archive. Django has 15 MB and takes a minute; most repositories have less than 2 MB
SMALL_LANE_IDLE = 60.0  # seconds after which the second job process ends, to give its memory back
SMALL_LANE_MEMORY = 500 << 20
_ctx = mp.get_context("spawn")


def _lock_queue(db: Session) -> None:
    """One claim at a time, so that the limit per account holds with any number of workers."""
    if get_engine().dialect.name == "postgresql":
        db.execute(text("select pg_advisory_xact_lock(7203001)"))
    else:
        db.execute(update(Job).where(Job.id == "").values(status="queued"))  # changes nothing, but takes SQLite's write lock


def claim(name: str, largest: int | None = None) -> str | None:
    """Take the next job, if ``largest`` is given only one whose archive is known to be no larger. Accounts take turns: whoever has the fewest running jobs, then whoever waited longest, goes first."""
    with session_scope() as db:
        stale = (Job.status == "running") & (Job.heartbeat_at < now() - STALE)
        waiting = or_(Job.status == "queued", stale)
        if largest is not None:
            waiting &= Job.size.between(1, largest)
        if db.scalar(select(Job.id).where(waiting).limit(1)) is None:
            return None
        db.rollback()
        _lock_queue(db)
        other = aliased(Job)
        load = select(other.user_id, func.count(case((((other.status == "running") & (other.heartbeat_at >= now() - STALE)), 1))).label("running"), func.max(other.started_at).label("last")).group_by(other.user_id).subquery()
        q = (select(Job.id, Job.attempts).join(load, load.c.user_id == Job.user_id).where(waiting, load.c.running < get_settings().max_running_jobs_per_user)
             .order_by(load.c.running, load.c.last.asc().nulls_first(), Job.priority, Job.created_at).limit(1))
        row = db.execute(q).first()
        if row is None:
            return None
        if row.attempts >= MAX_ATTEMPTS:
            _fail(db, row.id, "Indexing stopped unexpectedly several times. The repository may be too large for this server.")
            return None
        db.execute(update(Job).where(Job.id == row.id).values(status="running", worker=name[:80], attempts=Job.attempts + 1, heartbeat_at=now(), started_at=now(), error=""))
        return row.id


def _fail(db: Session, job_id: str, message: str) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    job.status, job.error, job.finished_at = "failed", message[:600], now()
    if job.version_id and (v := db.get(RepositoryVersion, job.version_id)):
        v.status = "failed"


def lease_of(job_id: str) -> Lease | None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        return Lease(job.id, job.worker, job.attempts) if job and job.status == "running" else None


def _close(lease: Lease, message: str | None, refund: bool = False) -> None:
    """End an attempt: with a message it has failed, without one it goes back to the queue. Does nothing when the job is no longer ours."""
    try:
        with session_scope() as db:
            lease.hold(db)
            if message is None:
                db.execute(update(Job).where(Job.id == lease.job_id).values(status="queued", stage="queued", progress=0, message="Waiting for a worker", attempts=Job.attempts - int(refund)))
            else:
                _fail(db, lease.job_id, message)
    except LeaseLost:
        pass


def _run(lease: Lease) -> None:
    """Do the job in this process and record how it ended."""
    last = [0.0]

    def report(stage: str, progress: float, message: str) -> None:
        if time.monotonic() - last[0] < 0.25 and progress < 0.9 and message.startswith("Parsed"):
            return
        last[0] = time.monotonic()
        with session_scope() as db:
            lease.hold(db, stage=stage, progress=progress, message=message[:300])

    started = time.perf_counter()
    tag = {"job": lease.job_id}
    try:
        run_index(lease, report)
        log.info("Job finished in %.1fs", time.perf_counter() - started, extra=tag)
    except LeaseLost:
        log.info("Job stopped: it was cancelled, deleted or taken over", extra=tag)
    except (ArchiveError, IndexingError, github.GithubError, StorageError) as exc:
        log.info("Job refused: %s", exc, extra=tag)
        _close(lease, str(exc))
    except CannotStart:
        log.exception("Parsing processes could not be started", extra=tag)
        _close(lease, None)
    except Exception as exc:
        log.exception("Job crashed", extra=tag)
        _close(lease, FULL if is_full(exc) else "Indexing failed because of an internal error. It has been logged; you can try again.")


def execute(job_id: str) -> None:
    """Run a claimed job in this process, with a heartbeat thread. For tests and tools; workers use ``Supervisor``."""
    lease = lease_of(job_id)
    if lease is None:
        return
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(BEAT):
            _beat(lease)

    threading.Thread(target=beat, daemon=True).start()
    try:
        _run(lease)
    finally:
        stop.set()


def _beat(lease: Lease) -> bool:
    """Report that the worker is alive. False when the job is no longer ours."""
    logs.touch_heartbeat()
    try:
        with session_scope() as db:
            lease.hold(db)
    except LeaseLost:
        return False
    except Exception:
        log.warning("Heartbeat failed", exc_info=True)
    return True


# ---- processes ---------------------------------------------------------------------
def _job_process(conn) -> None:  # noqa: ANN001
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = mp.parent_process()

    def follow() -> None:
        parent.join()
        os._exit(1)

    threading.Thread(target=follow, daemon=True).start()
    logs.setup("worker")
    try:
        get_pool().warm(parse_file)
    except CannotStart:
        log.exception("Parsing processes could not be started")
    conn.send("ready")
    while True:
        try:
            lease = conn.recv()
        except (EOFError, OSError):
            break
        _run(lease)
        conn.send("done")
    get_pool().close()


class Supervisor:
    """Owns one job process, restarts it when needed and keeps the job's lease alive meanwhile."""

    def __init__(self, stop: threading.Event, target: Callable = _job_process):
        self.stop, self.target = stop, target
        self.process = self.conn = None

    def start(self) -> None:
        if self.process is not None and self.process.is_alive():
            return
        self.kill()
        self.conn, theirs = _ctx.Pipe()
        # Not a daemon: it has children of its own. It ends itself when this process goes away.
        self.process = _ctx.Process(target=self.target, args=(theirs,), name="codescope-job")
        self.process.start()
        theirs.close()

    def kill(self) -> None:
        """Parsing processes end by themselves: their pipe closes, or their own watchdog stops them."""
        if self.process is not None:
            self.process.kill()
            self.process.join(10)
            self.conn.close()
        self.process = self.conn = None

    def _receive(self, seconds: float) -> str | None:
        try:
            return self.conn.recv() if self.conn.poll(seconds) else None
        except (EOFError, OSError):
            return "died"

    def _starting(self, lease: Lease) -> bool:
        """Wait for the job process, which imports the application first."""
        for _ in range(3):
            self.start()
            got = None
            began, beat, warned = time.monotonic(), 0.0, False
            until = began + START_LIMIT
            while time.monotonic() < until and not self.stop.is_set():
                if time.monotonic() > beat:
                    beat = time.monotonic() + BEAT
                    if not _beat(lease):
                        return False
                if not warned and time.monotonic() - began > START_WARNING:
                    warned = True
                    log.warning("The job process has not started after %g s", START_WARNING, extra={"job": lease.job_id})
                    self._tell(lease, "The server is still starting its import process")
                if (got := self._receive(0.25)) == "ready":
                    self.ready = True
                    return True
                if got == "died":
                    break
            log.warning("The job process %s", "ended while starting" if got == "died" else "was stopped because it did not start", extra={"job": lease.job_id})
            self.kill()
            if self.stop.is_set():
                return False
        log.error("The job process does not start", extra={"job": lease.job_id})
        return False

    def _tell(self, lease: Lease, message: str) -> None:
        try:
            with session_scope() as db:
                lease.hold(db, message=message)
        except Exception:
            log.warning("The job's message could not be updated", exc_info=True)

    ready = False

    def run(self, lease: Lease) -> None:
        if self.process is None or not self.process.is_alive():
            self.ready = False
        if not self.ready and not self._starting(lease):
            _close(lease, None, refund=self.stop.is_set())
            return
        limit = get_settings().job_minutes * 60
        started, beat, lost = time.monotonic(), time.monotonic() + BEAT, 0.0
        try:
            self.conn.send(lease)
        except OSError:
            self.kill()
            _close(lease, None)
            return
        while True:
            got = self._receive(0.25)
            clock = time.monotonic()
            if got == "done":
                return
            if got == "died":
                log.error("The job process ended unexpectedly", extra={"job": lease.job_id})
                self.kill()
                _close(lease, None)
                return
            if self.stop.is_set():
                self.kill()
                _close(lease, None, refund=True)  # stopping the worker is not the job's fault
                return
            if clock - started > limit:
                log.error("Job stopped after %g minutes", limit / 60, extra={"job": lease.job_id})
                self.kill()
                _close(lease, f"The import was stopped because it took longer than {limit / 60:g} minutes.")
                return
            if lost and clock - lost > GRACE:
                self.kill()
                return
            if clock > beat:
                beat = clock + BEAT
                if not _beat(lease) and not lost:
                    lost = clock


def run(stop: threading.Event | None = None, idle: float = 0.5) -> None:
    logs.setup("worker")
    stop = stop or threading.Event()
    name = f"{socket.gethostname()[:50]}:{os.getpid()}"
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
    log.info("Worker %s ready", name)
    supervisor = Supervisor(stop)
    supervisor.start()
    busy = threading.Event()  # the first lane has a job
    lane = threading.Thread(target=_small_lane, args=(stop, busy, name, idle), name="small-imports")
    lane.start()
    beat = clean = 0.0
    try:
        while not stop.is_set():
            if time.monotonic() > beat:
                beat = time.monotonic() + BEAT
                logs.touch_heartbeat()
            try:
                job_id = claim(name)
                lease = lease_of(job_id) if job_id else None
            except Exception:
                log.exception("Could not reach the queue")
                stop.wait(3)
                continue
            if lease:
                busy.set()
                try:
                    supervisor.run(lease)
                finally:
                    busy.clear()
                continue
            if time.monotonic() > clean:
                clean = time.monotonic() + CLEAN_EVERY
                housekeeping.run_safely()
            stop.wait(idle)
    finally:
        stop.set()
        supervisor.kill()
        lane.join()


def _small_lane(stop: threading.Event, busy: threading.Event, name: str, idle: float) -> None:
    """Take small jobs while the first lane is occupied. Its job process exists only when it is needed."""
    import psutil

    supervisor, used = Supervisor(stop), 0.0
    try:
        while not stop.wait(idle):
            lease = None
            if busy.is_set() and (supervisor.process is not None or psutil.virtual_memory().available > SMALL_LANE_MEMORY):
                try:
                    job_id = claim(f"{name[:70]}:small", SMALL)
                    lease = lease_of(job_id) if job_id else None
                except Exception:
                    log.exception("Could not reach the queue")
            if lease:
                supervisor.run(lease)
                used = time.monotonic()
            elif supervisor.process is not None and time.monotonic() - used > SMALL_LANE_IDLE:
                supervisor.kill()
    finally:
        supervisor.kill()


if __name__ == "__main__":
    run()
