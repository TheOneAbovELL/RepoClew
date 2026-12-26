"""Measure real imports: uv run python scripts/benchmark.py repo.zip [more.zip ...]

For each archive: a first import, an update with identical contents, an update with one changed file,
and the time and size of the answers that the interface asks for. One JSON object per step.

Uses a throwaway data folder. Set CODESCOPE_DATABASE_URL to measure PostgreSQL instead of SQLite, KEEP=folder
to keep the data, and STEPS to choose from import,read,same,one,compare. Every request goes through the complete
application, including sign-in and ownership checks. Stops itself when less than MIN_FREE_MB (1000) stays free.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import statistics
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import psutil

STEPS = os.environ.get("STEPS", "import,read,same,one").split(",")
MIN_FREE = int(os.environ.get("MIN_FREE_MB", "1000")) << 20


class Watch:
    """Memory of this process and its children, for each stage that the job reports. Python cannot be trusted to stop itself in time, so the limit ends the process."""

    def __init__(self) -> None:
        self.stage, self.peak, self.at, self.begun = "upload", {}, {}, time.perf_counter()
        self.stop, self.private = threading.Event(), 0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        me = psutil.Process()
        while not self.stop.wait(0.25):
            total = private = 0
            for p in [me, *me.children(recursive=True)]:
                try:
                    m = p.memory_info()
                    total, private = total + m.rss, private + getattr(m, "private", m.rss)
                except psutil.Error:
                    continue
            self.peak[self.stage] = max(self.peak.get(self.stage, 0), total >> 20)
            self.private = max(self.private, private >> 20)  # Windows takes pages away from a process when memory is short; this counts them all the same
            if psutil.virtual_memory().available < MIN_FREE:
                print(json.dumps({"stopped": "too little free memory", "stage": self.stage, "seconds": round(time.perf_counter() - self.begun, 1), "peak_mb": self.peak, "private_mb": self.private}), flush=True)
                for c in me.children(recursive=True):
                    c.kill()
                os._exit(3)

    def enter(self, stage: str) -> None:
        self.stage = stage
        self.at.setdefault(stage, round(time.perf_counter() - self.begun, 1))


def one_changed(path: str) -> str:
    """A copy of the archive in which one source file, neither the smallest nor the largest, has one more function."""
    out = Path(tempfile.gettempdir()) / f"codescope-one-{Path(path).stem}.zip"
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as b:
        code = sorted((i for i in a.infolist() if re.search(r"\.(py|go|ts|js|rs|java)$", i.filename) and not re.search(r"test|vendor|\.d\.ts|zz_", i.filename)), key=lambda i: i.file_size)
        chosen = code[len(code) * 3 // 4]
        body = {"py": "\n\ndef added_by_benchmark(x):\n    return x\n", "go": "\nfunc addedByBenchmark(x int) int {\n\treturn x\n}\n", "rs": "\nfn added_by_benchmark(x: i32) -> i32 { x }\n"}.get(chosen.filename.rsplit(".", 1)[-1], "\nfunction addedByBenchmark(x) { return x; }\n")
        for i in a.infolist():
            if not i.is_dir():
                b.writestr(i.filename, a.read(i) + (body.encode() if i is chosen else b""))
    return str(out)


def main(paths: list[str]) -> None:
    data = os.environ.get("KEEP") or tempfile.mkdtemp(prefix="codescope-bench-")
    os.environ.update({"CODESCOPE_ENV": "test", "CODESCOPE_DATA_DIR": data, "CODESCOPE_SECRET_KEY": "benchmark-key-benchmark-key-benchmark"})
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from codescope import worker
    from codescope.__main__ import migrate
    from codescope.db import get_engine, session_scope
    from codescope.main import create_app

    migrate()
    logging.disable(logging.INFO)
    c = TestClient(create_app(), headers={"X-RepoWeave": "1"})
    c.post("/api/auth/register", json={"email": f"bench{time.time()}@example.com", "password": "benchmark password", "name": "b"})
    pid = c.post("/api/projects", json={"name": "bench"}).json()["id"]

    def size() -> int:
        if get_engine().dialect.name == "postgresql":
            with session_scope() as db:
                return db.scalar(text("select pg_database_size(current_database())")) >> 20
        with get_engine().connect() as db:
            db.exec_driver_sql("pragma wal_checkpoint(truncate)")
            free, page = db.exec_driver_sql("pragma freelist_count").scalar(), db.exec_driver_sql("pragma page_size").scalar()
        return (os.path.getsize(get_engine().url.database) - free * page) >> 20

    def stored() -> int:
        return sum(p.stat().st_size for p in (Path(data) / "storage").rglob("*") if p.is_file() and "uploads" not in p.parts) >> 20

    def timed(fn, n: int = 5) -> tuple[list[float], object]:  # noqa: ANN001
        """First time, then the median of the rest, and the kilobytes of the answer."""
        times, out = [], None
        for _ in range(n):
            t = time.perf_counter()
            out = fn()
            times.append((time.perf_counter() - t) * 1000)
            assert out.status_code < 400, out.text[:300]
        return [round(times[0]), round(statistics.median(times[1:])), round(len(out.content) / 1024)], out

    def index(rid: str) -> tuple[dict, dict]:
        watch, begun, cpu, usable, real = Watch(), time.perf_counter(), time.process_time(), [None], worker.run_index

        def run_index(lease, report):  # noqa: ANN001, ANN202
            def told(stage: str, progress: float, message: str) -> None:
                watch.enter(stage)
                report(stage, progress, message)
                if usable[0] is None and c.get(f"/api/repositories/{rid}/status").json().get("usable"):
                    usable[0] = round(time.perf_counter() - begun, 1)

            return real(lease, told)

        worker.run_index = run_index
        try:
            while job := worker.claim("bench"):
                worker.execute(job)
        finally:
            worker.run_index = real
            watch.stop.set()
        repo = c.get(f"/api/repositories/{rid}").json()
        st = (repo["version"] or {}).get("stats", {})
        return repo, {"seconds": round(time.perf_counter() - begun, 1), "cpu_s": round(time.process_time() - cpu, 1), "usable_s": usable[0], "status": repo["job"]["status"], "error": repo["job"]["error"], "stages": st.get("timings"), "reused": st.get("reused"), "workers": st.get("workers"), "peak_mb": watch.peak, "private_mb": watch.private}

    def say(step: str, **values: object) -> None:
        print(json.dumps({"repository": name, "step": step, **values}), flush=True)

    for path in paths:
        name = Path(path).stem
        before = size()
        with open(path, "rb") as f:
            r = c.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", f)}, data={"name": name})
        r.raise_for_status()
        rid = r.json()["id"]
        repo, took = index(rid)
        say("import", **took, database_mb=size() - before, storage_mb=stored())
        if repo["job"]["status"] != "done":
            continue
        st, ov, b = repo["version"]["stats"], repo["overview"], f"/api/repositories/{rid}"
        say("contents", files=st["files"], megabytes=round(st["bytes"] / 1e6, 1), counts=ov["counts"], skipped={k: len(v) if isinstance(v, list) else v for k, v in st["skipped"].items()})
        if "read" in STEPS:
            read(c, b, ov, timed, say)
        for step in ("same", "one"):
            if step in STEPS:
                before = size()
                with open(path if step == "same" else one_changed(path), "rb") as f:
                    c.post(f"{b}/update", files={"file": (f"{name}.zip", f)}).raise_for_status()
                again, took = index(rid)
                say(f"update, {'nothing' if step == 'same' else 'one file'} changed", **took, database_mb=size() - before, same_counts=again["overview"]["counts"] == ov["counts"])
    get_engine().dispose()
    if not os.environ.get("KEEP"):
        shutil.rmtree(data, ignore_errors=True)


def read(c, b: str, ov: dict, timed, say) -> None:  # noqa: ANN001
    ms: dict[str, list[float]] = {}
    ms["overview"], _ = timed(lambda: c.get(b))
    ms["tree"], tree = timed(lambda: c.get(f"{b}/tree"))
    files = [f for f in tree.json()["files"] if f["language"] in {x["id"] for x in ov["languages"][:3]}]
    big = max(files, key=lambda f: f["importance"])["path"]
    ms["file"], fr = timed(lambda: c.get(f"{b}/file", params={"path": big}))
    syms = [s for s in fr.json()["symbols"] if s["kind"] in ("function", "method", "class")] or [{"id": None, "start": 1, "end": 20}]
    s = syms[len(syms) // 2]
    ms["explain"], _ = timed(lambda: c.post(f"{b}/explain", json={"path": big, "start": s["start"], "end": s["end"]}))
    ms["context"], _ = timed(lambda: c.get(f"{b}/context", params={"path": big, "start": s["start"], "end": s["end"]}))
    for label, q, mode in (("search text", "request", "text"), ("search rare text", "xyzzy_nothing", "text"), ("search symbols", "handle", "symbols"), ("search files", "util", "files"), ("search all", "config", "all")):
        ms[label], _ = timed(lambda: c.get(f"{b}/search", params={"q": q, "mode": mode}), 3)  # noqa: B023
    for view in ("system", "modules", "calls", "api", "data"):
        ms[f"view {view}"], _ = timed(lambda: c.get(f"{b}/architecture", params={"view": view}), 3)  # noqa: B023
    ms["flows"], _ = timed(lambda: c.get(f"{b}/flows"), 3)
    if s["id"]:
        ms["flow"], _ = timed(lambda: c.get(f"{b}/flow/{s['id']}"), 3)
        ms["impact"], _ = timed(lambda: c.get(f"{b}/impact/{s['id']}"), 3)
    ms["ask"], _ = timed(lambda: c.post(f"{b}/ask", json={"question": "How does error handling work?"}), 3)
    ms["lessons"], _ = timed(lambda: c.get(f"{b}/lessons"), 3)
    say("read", first_then_median_ms_and_kb=ms)


if __name__ == "__main__":
    main(sys.argv[1:])
