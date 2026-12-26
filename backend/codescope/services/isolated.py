"""Run functions on untrusted input in separate processes that can be killed.

A slow regular expression holds the interpreter lock, so no thread or timer inside
the same process can stop it. Each call therefore has a deadline that is enforced
twice: the parent kills the process, and a watchdog written in C (faulthandler)
ends it even when the parent has died. A crash or a kill costs one item, never the caller.

Processes are started with "spawn", so they share no database connection or lock with
the parent, and import only what the function needs.
"""

from __future__ import annotations

import faulthandler
import importlib
import logging
import multiprocessing as mp
import os
import threading
import time
from collections.abc import Callable, Hashable, Iterable, Iterator
from dataclasses import dataclass
from multiprocessing import connection
from typing import Any

log = logging.getLogger("codescope.isolated")
_ctx = mp.get_context("spawn")
START_SECONDS = 90
BUSY_FACTOR = 12
READY = "ready"


class TooSlow(Exception):
    """The function was stopped because it ran past its deadline."""


class Died(Exception):
    """The process ended by itself: a crash in native code, or no memory."""


class Busy(Exception):
    """Every process is working for someone else, and waiting took too long."""


class CannotStart(RuntimeError):
    """No process could be started, so nothing can be run safely."""


class Failed(Exception):
    """The function raised. The text is the original error."""


@dataclass
class Task:
    key: Hashable
    args: tuple
    tries: int = 0


def _import(module: str) -> None:
    importlib.import_module(module)


def _serve(conn: connection.Connection, module: str) -> None:
    import signal

    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is handled by the parent
    sink = open(os.devnull, "w")  # noqa: SIM115
    _import(module)  # before the first deadline starts to run
    conn.send((READY, None))
    while True:
        try:
            fn, args, seconds = conn.recv()
        except (EOFError, OSError):
            return
        faulthandler.dump_traceback_later(seconds + 2, exit=True, file=sink)
        try:
            out = ("ok", fn(*args))
        except Exception as exc:
            out = ("error", f"{type(exc).__name__}: {exc}"[:300])
        faulthandler.cancel_dump_traceback_later()
        try:
            conn.send(out)
        except OSError:
            return


class _Child:
    def __init__(self, module: str) -> None:
        self.modules = {module}
        self.conn, theirs = _ctx.Pipe()
        self.ready, self.task = False, None
        self.deadline = self.limit = time.monotonic() + START_SECONDS
        self.budget: float | None = None
        try:
            self.process = _ctx.Process(target=_serve, args=(theirs, module), daemon=True, name="codescope-isolated")
            self.process.start()
        except OSError as exc:
            self.conn.close()
            raise CannotStart(str(exc)) from exc
        finally:
            theirs.close()

    def send(self, fn: Callable, task: Task, seconds: float, cpu: float | None = None) -> None:
        """``seconds`` is the limit in real time. With ``cpu``, that much processor time ends the task first."""
        self.task, self.limit = task, time.monotonic() + seconds
        self.budget = None if cpu is None else self._used() + cpu
        self.deadline = self.limit if cpu is None else time.monotonic() + cpu
        self.conn.send((fn, task.args, seconds))

    def _used(self) -> float:
        import psutil  # not needed inside the processes themselves

        try:
            t = psutil.Process(self.process.pid).cpu_times()
        except psutil.Error:
            return 0.0  # it has ended, which the pipe reports
        return t.user + t.system

    def overdue(self) -> bool:
        """At ``deadline``, the earliest moment at which the budget can be used up, look at what was really used."""
        now = time.monotonic()
        if now < self.deadline:
            return False
        if self.task is None or self.budget is None or now >= self.limit:
            return True
        left = self.budget - self._used()
        if left <= 0:
            return True
        self.deadline = min(self.limit, now + max(left, 0.05))
        return False

    def receive(self) -> tuple[str, Any]:
        return self.conn.recv()

    def kill(self) -> None:
        self.process.kill()
        self.process.join(5)
        self.conn.close()


class Pool:
    """A few warm processes. ``map`` is for one long import, ``call`` for single requests from many threads."""

    def __init__(self, size: int = 1):
        self.size = size
        self._idle: list[_Child] = []
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(size)

    def _take(self, fn: Callable) -> _Child:
        with self._lock:
            while self._idle:
                child = self._idle.pop()
                if child.process.is_alive():
                    return child
                child.kill()
        return _Child(fn.__module__)

    def _give(self, child: _Child, keep: int) -> None:
        with self._lock:
            if child.ready and child.task is None and len(self._idle) < keep:
                self._idle.append(child)
                return
        child.kill()

    def warm(self, fn: Callable) -> None:
        """Start one process ahead of the first use of ``fn``."""
        child = self._take(fn)
        if not child.ready:
            self._start(child)
        self._give(child, self.size)

    def _start(self, child: _Child) -> None:
        try:
            if not child.conn.poll(START_SECONDS):
                raise CannotStart("An isolated process did not start in time.")
            child.receive()
        except (EOFError, OSError) as exc:
            child.kill()
            raise CannotStart("An isolated process ended while starting.") from exc
        child.ready = True

    def _refill(self, fn: Callable) -> None:
        try:
            self.warm(fn)
        except CannotStart:
            log.warning("An isolated process could not be started again", exc_info=True)

    def call(self, fn: Callable, *args: Any, seconds: float, wait: float = 2) -> Any:
        """Run ``fn(*args)`` elsewhere. Raises Busy, TooSlow, Died, Failed or CannotStart. ``fn`` must be importable.

        Starting a process and importing ``fn`` do not count towards ``seconds``.
        """
        if not self._slots.acquire(timeout=wait):
            raise Busy("All isolated processes are busy.")
        try:
            child = self._take(fn)
            if not child.ready:
                self._start(child)
            try:
                if fn.__module__ not in child.modules:
                    child.send(_import, Task(None, (fn.__module__,)), START_SECONDS)
                    if not child.conn.poll(START_SECONDS):
                        raise TooSlow("A module took too long to load.")
                    if (loaded := child.receive())[0] == "error":
                        child.task = None
                        raise Failed(loaded[1])
                    child.modules.add(fn.__module__)
                child.send(fn, Task(None, args), seconds)
                if not child.conn.poll(seconds):
                    raise TooSlow(f"Stopped after {seconds:g} seconds.")
                kind, value = child.receive()
                child.task = None
            except (EOFError, OSError) as exc:
                raise Died("The isolated process ended unexpectedly.") from exc
            finally:
                lost = child.task is not None
                self._give(child, self.size)
                if lost:  # do not let the next caller wait for a new process
                    threading.Thread(target=self._refill, args=(fn,), daemon=True).start()
        finally:
            self._slots.release()
        if kind == "error":
            raise Failed(value)
        return value

    def map(self, fn: Callable, tasks: Iterable[Task], limit: Callable[[], float], workers: int = 1, keep: int = 1) -> Iterator[tuple[Hashable, Any]]:
        """Yield (key, result) in completion order. A result is a value, or a TooSlow, Died or Failed instance.

        ``limit`` gives the seconds of processor time allowed for the next item, so that a busy
        machine does not change the result. BUSY_FACTOR times as much real time ends it in any case. At most one item per process
        is in flight, so ``tasks`` may be a generator that reads from disk.
        """
        todo, again = iter(tasks), []
        children: list[_Child] = []
        dead_starts, done = 0, False
        try:
            children = [self._take(fn) for _ in range(workers)]
            while True:
                for c in children:
                    if c.ready and c.task is None and not done:
                        task = again.pop() if again else next(todo, None)
                        if task is None:
                            done = all(x.task is None for x in children)
                            break
                        try:
                            allowed = limit()
                            c.send(fn, task, allowed * BUSY_FACTOR, cpu=allowed)
                        except OSError:
                            pass  # it died while idle: noticed below, and the item is tried again
                if done:
                    return
                wake = max(0.0, min(c.deadline for c in children if c.task or not c.ready) - time.monotonic())
                readable = connection.wait([c.conn for c in children], timeout=wake)
                for i, c in enumerate(children):
                    task, outcome = c.task, None
                    if c.conn in readable:
                        try:
                            kind, value = c.receive()
                        except (EOFError, OSError):
                            if task is not None and time.monotonic() >= c.limit:  # its own watchdog was faster
                                outcome = TooSlow("Stopped at the time limit.")
                            elif task is None:
                                dead_starts += 0 if c.ready else 1
                                if dead_starts > 3:
                                    raise CannotStart("Isolated processes keep ending while starting.") from None
                            else:
                                task.tries += 1
                                if task.tries < 2:
                                    again.append(task)  # it may have been killed for another reason, such as low memory
                                else:
                                    outcome = Died("The process ended unexpectedly.")
                        else:
                            if kind == READY:
                                c.ready = True
                                continue
                            c.task = None
                            yield task.key, Failed(value) if kind == "error" else value
                            continue
                    elif (task or not c.ready) and c.overdue():
                        if task is None:
                            raise CannotStart("An isolated process did not start in time.")
                        outcome = TooSlow("Stopped at the time limit.")
                    else:
                        continue
                    c.kill()
                    children[i] = _Child(fn.__module__)
                    if outcome is not None:
                        yield task.key, outcome
        finally:
            for c in children:
                self._give(c, keep)

    def close(self) -> None:
        with self._lock:
            for c in self._idle:
                c.kill()
            self._idle.clear()


_pools: dict[str, Pool] = {}
_pools_lock = threading.Lock()


def _named(name: str, size: int) -> Pool:
    with _pools_lock:
        return _pools.setdefault(name, Pool(size))


def get_pool() -> Pool:
    """The pool for imports. Its processes start on first use, and one stays warm."""
    return _named("import", 1)


def interactive(fn: Callable, *args: Any, seconds: float = 5) -> Any:
    """Run a module-level function for a request and return its result, in at most about ``seconds``.

    Raises Busy when no process becomes free within two seconds, TooSlow at the deadline, Died after
    a crash and Failed when ``fn`` raised. Arguments and result are pickled: pass bytes and plain
    data, not database rows. Keep the module of ``fn`` light, because every process imports it.
    """
    return _named("requests", 3).call(fn, *args, seconds=seconds)


def warm_interactive(fn: Callable) -> threading.Thread:
    """Start one process for requests in the background. A failure is only logged: the first request tries again."""
    t = threading.Thread(target=_named("requests", 3)._refill, args=(fn,), daemon=True, name="warm-isolated")
    t.start()
    return t


def close_all() -> None:
    with _pools_lock:
        for p in _pools.values():
            p.close()


__all__ = ["Busy", "CannotStart", "Died", "Failed", "Pool", "Task", "TooSlow", "close_all", "get_pool", "interactive", "warm_interactive"]
