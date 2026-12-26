"""Stand-ins for a parser that misbehaves. They live in their own module because parsing processes import them."""

from __future__ import annotations

import os
import re
import time

from codescope.services.parse_job import parse_file


def hang() -> None:
    """Never ends, and holds the interpreter lock while it runs: threads in this process stop too."""
    re.match(r"(a|aa)+$", "a" * 90 + "b")


def parse(language: str, data: bytes) -> bytes:
    if b"HANG" in data:
        hang()
    if b"CRASH" in data:
        os._exit(7)
    if b"RAISE" in data:
        raise ValueError("no")
    return parse_file(language, data)


def pid(_: str, __: bytes) -> int:
    return os.getpid()


def job_that_hangs(conn) -> None:
    conn.send("ready")
    conn.recv()
    hang()


def job_that_dies(conn) -> None:
    conn.send("ready")
    conn.recv()
    os._exit(3)


def job_that_never_starts(conn) -> None:
    os._exit(4)


def job_that_waits(conn) -> None:
    conn.send("ready")
    conn.recv()
    time.sleep(60)


def nap(seconds: float) -> None:
    time.sleep(seconds)


def job_that_starts_slowly(conn) -> None:
    time.sleep(1.5)
    conn.send("ready")
    conn.recv()
    conn.send("done")


def slow_at_first(language: str, data: bytes) -> bytes:
    """Hangs once for a file that names a marker, as a parser does on a machine that is overloaded for a while."""
    if m := re.search(rb"marker = '(.+?)'", data):
        try:
            open(m[1], "x").close()
        except FileExistsError:
            pass
        else:
            hang()
    return parse_file(language, data)
