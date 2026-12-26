"""Isolation of parsing, the job queue, storage failures, housekeeping, logs, and backup and restore."""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import timedelta

import hostile
import pytest
import slow_import
from conftest import SAMPLE, clear_caches, drain, folder, import_zip, zip_bytes
from sqlalchemy import func, select, text, update

from codescope import housekeeping, logs, worker
from codescope.config import get_settings
from codescope.db import get_engine, session_scope
from codescope.models import (
    NOT_ANALYSED,
    AuditLog,
    AuthSession,
    File,
    Job,
    RateCounter,
    Repository,
    RepositoryVersion,
    Symbol,
    User,
    new_id,
    now,
)
from codescope.services import indexer, isolated, semantic
from codescope.services.isolated import Busy, Died, Failed, Pool, Task, TooSlow
from codescope.storage import FULL, LocalStorage, Missing, S3Storage, StorageError, StorageFull, get_storage

on_sqlite = pytest.mark.skipif(bool(os.environ.get("REPOWEAVE_TEST_DATABASE_URL") or os.environ.get("CODESCOPE_TEST_DATABASE_URL")), reason="about SQLite's single writer")


@pytest.fixture
def settings(env, monkeypatch):
    def change(**values):
        for k, v in values.items():
            monkeypatch.setattr(get_settings(), k, v)

    return change


def upload(client, files, name="repo") -> str:
    pid = client.post("/api/projects", json={"name": name}).json()["id"]
    r = client.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", zip_bytes(files))})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def job_of(repo_id: str) -> Job:
    with session_scope() as db:
        return db.scalar(select(Job).where(Job.repository_id == repo_id).order_by(Job.created_at.desc()))


# ---- isolation ---------------------------------------------------------------------
def test_a_file_that_hangs_is_killed_and_the_rest_continues():
    pool = Pool()
    tasks = [Task(i, ("python", b"HANG" if i == 2 else b"def f(): pass")) for i in range(6)]
    t = time.perf_counter()
    out = dict(pool.map(hostile.parse, tasks, lambda: 1.0, workers=2))
    assert isinstance(out.pop(2), TooSlow) and len(out) == 5 and all(isinstance(v, bytes) for v in out.values())
    assert time.perf_counter() - t < 30
    assert pool.call(hostile.pid, "", b"", seconds=20) != os.getpid()
    pool.close()


def test_waiting_for_the_processor_does_not_count():
    """The limit is processor time: a process that is only kept waiting by a busy machine is not stopped."""
    pool = Pool()
    assert dict(pool.map(hostile.nap, [Task(1, (2.0,))], lambda: 0.4)) == {1: None}
    pool.close()


def test_the_same_contents_give_the_same_index(client, tmp_path, monkeypatch, settings):
    settings(parse_seconds=1.0)
    files = {f"m{i}.py": f"def f{i}():\n    return f{i - 1}()\n" for i in range(4)}
    files["late.py"] = f"marker = '{(tmp_path / 'marker').as_posix()}'\ndef late():\n    return 1\n"
    calm = import_zip(client, files, "calm")
    monkeypatch.setattr(indexer, "parse_file", hostile.slow_at_first)
    busy = import_zip(client, files, "busy")
    assert (tmp_path / "marker").exists(), "the parser did hang once"
    assert busy["overview"]["counts"] == calm["overview"]["counts"] and busy["version"]["content_hash"] == calm["version"]["content_hash"]


def test_a_skipped_file_is_tried_again_on_the_next_import(client, monkeypatch, settings):
    settings(parse_seconds=0.5)
    files = {"a.py": "def a():\n    pass\n", "b.py": "def HANG():\n    pass\n"}
    real = indexer.parse_file
    monkeypatch.setattr(indexer, "parse_file", hostile.parse)
    repo = import_zip(client, files, "again")
    b = f"/api/repositories/{repo['id']}"
    assert client.get(f"{b}/file", params={"path": "b.py"}).json()["note"].startswith(NOT_ANALYSED)
    monkeypatch.setattr(indexer, "parse_file", real)
    client.post(f"{b}/update", files={"file": ("x.zip", zip_bytes(files))})
    drain()
    got = client.get(f"{b}/file", params={"path": "b.py"}).json()
    assert got["note"] == "" and [s["name"] for s in got["symbols"]] == ["HANG"]
    assert client.get(b).json()["version"]["stats"]["reused"] == 1


def test_a_crash_or_an_error_costs_one_file():
    pool = Pool()
    out = dict(pool.map(hostile.parse, [Task(k, ("python", k.encode())) for k in ("CRASH", "RAISE", "x = 1")], lambda: 20.0))
    assert isinstance(out["CRASH"], Died) and isinstance(out["RAISE"], Failed) and isinstance(out["x = 1"], bytes)
    with pytest.raises(TooSlow):
        pool.call(hostile.parse, "python", b"HANG", seconds=1)
    with pytest.raises(Died):
        pool.call(hostile.parse, "python", b"CRASH", seconds=20)
    assert isinstance(pool.call(hostile.parse, "python", b"x = 1", seconds=20), bytes)
    pool.close()


def test_the_process_stays_warm():
    pool = Pool()
    first = [v for _, v in pool.map(hostile.pid, [Task(1, ("", b""))], lambda: 20.0)]
    assert first == [v for _, v in pool.map(hostile.pid, [Task(1, ("", b""))], lambda: 20.0)] == [pool.call(hostile.pid, "", b"", seconds=20)]
    pool.close()


def test_a_parsing_process_ends_itself_when_its_parent_is_gone():
    """The watchdog inside the process works without the parent and while the interpreter lock is held."""
    pool = Pool()
    pool.warm(hostile.parse)
    child = pool._idle.pop()
    child.send(hostile.parse, Task(1, ("python", b"HANG")), 0.5)
    child.process.join(15)
    assert child.process.exitcode not in (None, 0)
    child.kill()


def test_requests_run_with_a_deadline():
    assert isolated.interactive(hostile.pid, "", b"") != os.getpid()
    t = time.perf_counter()
    with pytest.raises(TooSlow):
        isolated.interactive(hostile.parse, "python", b"HANG", seconds=0.5)
    assert time.perf_counter() - t < 10
    with pytest.raises(Died):
        isolated.interactive(hostile.parse, "python", b"CRASH")
    with pytest.raises(Failed, match="ValueError: no"):
        isolated.interactive(hostile.parse, "python", b"RAISE")


def test_waiting_for_a_process_has_its_own_limit():
    pool = Pool(1)
    pool.warm(hostile.nap)
    t = threading.Thread(target=pool.call, args=(hostile.nap, 3), kwargs={"seconds": 20})
    t.start()
    time.sleep(0.5)
    with pytest.raises(Busy):
        pool.call(hostile.pid, "", b"", seconds=5, wait=0.2)
    t.join()
    pool.close()


def test_loading_a_module_does_not_count_as_running():
    pool = Pool(1)
    pool.warm(hostile.nap)
    assert pool.call(slow_import.answer, seconds=0.5) == 42, "importing this module takes a second"
    pool.close()


@pytest.mark.parametrize("mode,works", [("test", True), ("development", True), ("development", False)])
def test_the_api_warms_one_process(app, settings, monkeypatch, mode, works):
    from fastapi.testclient import TestClient

    settings(env=mode)
    isolated.close_all()
    started, real = [], isolated._Child

    def child(module: str):
        started.append(module)
        time.sleep(0.5)
        if not works:
            raise isolated.CannotStart("no")
        return real(module)

    monkeypatch.setattr(isolated, "_Child", child)
    t = time.perf_counter()
    with TestClient(app) as c:
        assert c.get("/healthz").status_code == 200 and time.perf_counter() - t < 0.45, "ready before the process is"
        for thread in [x for x in threading.enumerate() if x.name == "warm-isolated"]:
            thread.join(60)
        assert started == ([] if mode == "test" else ["codescope.services.analysis_jobs"])


def test_one_person_cannot_hold_all_requests():
    from fastapi import HTTPException

    from codescope.security import slot

    def stream():
        with slot(None, "u1", "explain", 2):
            yield 1
            yield 2

    left, stays = stream(), stream()
    next(left), next(stays)
    for user, name, allowed in (("u1", "explain", False), ("u2", "explain", True), ("u1", "ask", True)):
        if allowed:
            with slot(None, user, name, 2):
                pass
        else:
            with pytest.raises(HTTPException) as e, slot(None, user, name, 2):
                pass
            assert e.value.status_code == 429
    left.close()  # what happens when a client goes away in the middle of an answer
    with pytest.raises(ZeroDivisionError), slot(None, "u1", "explain", 2):
        1 / 0  # noqa: B018
    with slot(None, "u1", "explain", 2):
        pass
    stays.close()


def test_health_answers_while_every_thread_is_busy(env):
    import anyio
    import httpx

    from codescope.main import create_app

    app, release = create_app(), threading.Event()

    @app.get("/block")
    def block() -> dict:
        release.wait(20)
        return {}

    app.router.routes.insert(0, app.router.routes.pop())

    async def go() -> list[int]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c, anyio.create_task_group() as tg:
            for _ in range(60):
                tg.start_soon(c.get, "/block")
            await anyio.sleep(0.5)
            with anyio.fail_after(6):
                got = [(await c.get(p)).status_code for p in ("/healthz", "/readyz")]
            release.set()
            return got

    try:
        assert anyio.run(go) == [200, 200]
    finally:
        release.set()


@pytest.mark.parametrize("error,status", [(TooSlow(), 503), (Died(), 503), (Busy(), 429)])
def test_unhandled_limits_have_plain_answers(client, monkeypatch, error, status):
    monkeypatch.setattr("codescope.api.repositories.owned_project", lambda *_: (_ for _ in ()).throw(error))
    r = client.get("/api/projects/x")
    assert r.status_code == status and r.json()["detail"].endswith(".")


def test_small_imports_survive_hostile_files_too(client, monkeypatch, settings):
    settings(parse_seconds=1.0)
    monkeypatch.setattr(indexer, "parse_file", hostile.parse)
    files = {"slow.py": "HANG = 1\n", "crash.py": "CRASH = 1\n", "good.py": "def good():\n    return 1\n"}
    repo = import_zip(client, files, "hostile")
    b = f"/api/repositories/{repo['id']}"
    slow, crash, good = (client.get(f"{b}/file", params={"path": p}).json() for p in files)
    assert slow["note"] == f"{NOT_ANALYSED}: took too long" and slow["content"] == "HANG = 1\n" and slow["parsed"] is False
    assert crash["note"].startswith(NOT_ANALYSED) and good["parsed"] and [s["name"] for s in good["symbols"]] == ["good"]
    with session_scope() as db:
        rows = {f.path: f.analysable for f in db.scalars(select(File).where(File.version_id == repo["version"]["id"]))}
    assert rows == {"slow.py": False, "crash.py": False, "good.py": True}


def test_many_slow_files_get_less_time_each(client, monkeypatch, settings):
    settings(parse_seconds=2.0)
    monkeypatch.setattr(indexer, "SLOW_FILES", 1)
    monkeypatch.setattr(indexer, "SLOW_SECONDS", 0.2)
    limits = []

    class Spy:
        def map(self, fn, tasks, limit, workers=1):
            for t in tasks:
                limits.append(limit())
                yield t.key, TooSlow()

    monkeypatch.setattr(indexer, "get_pool", Spy)
    import_zip(client, {f"{i}.py": "x = 1\n" for i in range(3)}, "slow")
    assert limits == [2.0, 0.2, 0.2, 2.0], "the first one gets a second chance"


def test_parsing_processes_load_little():
    code = "import sys, codescope.services.isolated, codescope.services.parse_job; print([m for m in ('sqlalchemy', 'fastapi', 'pydantic', 'numpy', 'httpx', 'cryptography') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


def test_optional_libraries_are_loaded_on_first_use():
    code = "import sys, codescope.api.repositories, codescope.services.semantic, codescope.services.github, codescope.worker; print([m for m in ('numpy', 'httpx', 'anthropic', 'boto3', 'model2vec', 'fastapi.testclient') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


def test_number_of_processes_follows_the_amount_of_source(settings):
    settings(parse_workers=4)
    assert [indexer._pool_size(n, b) for n, b in ((1, 9_000_000), (200, 300_000), (200, 1_000_000), (5000, 40_000_000))] == [1, 1, 2, 4]


# ---- queue -------------------------------------------------------------------------
@pytest.fixture
def running(client):
    """A claimed job and a supervisor factory."""
    drain()
    repo = upload(client, {"a.py": "x = 1\n"}, "sup")
    job_id = worker.claim("sup")
    stop, made = threading.Event(), []

    def make(target):
        made.append(worker.Supervisor(stop, target))
        return made[-1]

    yield repo, worker.lease_of(job_id), stop, make
    for s in made:
        s.kill()


def test_the_worker_stays_alive_while_a_job_is_stuck(running, monkeypatch, settings):
    """The job process holds its interpreter lock for ever; heartbeats still arrive and the time limit still ends it."""
    repo, lease, _, make = running
    settings(job_minutes=4 / 60)
    monkeypatch.setattr(worker, "BEAT", 0.5)
    seen = []
    beat = worker._beat
    monkeypatch.setattr(worker, "_beat", lambda x: seen.append(beat(x)) or seen[-1])
    make(hostile.job_that_hangs).run(lease)
    job = job_of(repo)
    assert len(seen) >= 4 and all(seen)
    assert job.status == "failed" and "longer than" in job.error


def test_a_dead_job_process_gives_the_job_back(running):
    repo, lease, _, make = running
    make(hostile.job_that_dies).run(lease)
    job = job_of(repo)
    assert (job.status, job.attempts) == ("queued", 1)
    drain()
    assert job_of(repo).status == "done"


def test_a_job_process_that_cannot_start(running):
    repo, lease, _, make = running
    make(hostile.job_that_never_starts).run(lease)
    assert job_of(repo).status == "queued"
    drain()


def test_a_slow_start_is_reported(running, monkeypatch, caplog):
    repo, lease, _, make = running
    monkeypatch.setattr(worker, "START_WARNING", 0.5)
    make(hostile.job_that_starts_slowly).run(lease)
    assert "has not started after" in caplog.text and "still starting" in job_of(repo).message
    worker._close(lease, None)
    drain()


def test_stopping_the_worker_returns_the_job_at_once(running):
    repo, lease, stop, make = running
    threading.Timer(3, stop.set).start()
    make(hostile.job_that_waits).run(lease)
    job = job_of(repo)
    assert (job.status, job.attempts) == ("queued", 0)
    drain()


def test_a_real_worker_process_imports(client):
    stop = threading.Event()
    t = threading.Thread(target=worker.run, args=(stop, 0.1))
    t.start()
    try:
        repo = upload(client, folder(SAMPLE), "real")
        until = time.monotonic() + 90
        while job_of(repo).status not in ("done", "failed") and time.monotonic() < until:
            time.sleep(0.2)
        assert job_of(repo).status == "done", job_of(repo).error
        assert client.get("/readyz").json()["worker_seen_seconds_ago"] < 30
    finally:
        stop.set()
        t.join(30)
    assert not t.is_alive()


def test_accounts_take_turns(new_client, settings):
    drain()
    a, b = new_client("many@example.com"), new_client("few@example.com")
    many = [upload(a, {"a.py": f"x = {i}\n"}) for i in range(4)]
    few = upload(b, {"a.py": "x = 1\n"})
    first, second = worker.claim("w1"), worker.claim("w2")
    assert first == job_of(many[0]).id
    assert second == job_of(few).id, "the second account waits behind only one job of the first"
    settings(max_running_jobs_per_user=1)
    assert worker.claim("w3") is None, "both accounts are at their limit"
    settings(max_running_jobs_per_user=2)
    assert worker.claim("w3") == job_of(many[1]).id
    assert worker.claim("w4") is None
    for j in (first, second, job_of(many[1]).id):
        worker.execute(j)
    drain()


def test_a_worker_given_up_for_dead_cannot_write(client, monkeypatch):
    """It wakes up after another worker has taken the job: its rows must not mix with the other's."""
    drain()
    repo = upload(client, folder(SAMPLE), "zombie")
    job_id = worker.claim("first")
    zombie = worker.lease_of(job_id)
    real = indexer.build_overview

    def overtaken(*args):
        monkeypatch.setattr(indexer, "build_overview", real)
        with session_scope() as db:
            db.execute(update(Job).where(Job.id == job_id).values(heartbeat_at=now() - timedelta(minutes=5)))
        assert worker.claim("second") == job_id
        worker.execute(job_id)
        return real(*args)

    monkeypatch.setattr(indexer, "build_overview", overtaken)
    worker._run(zombie)
    job = job_of(repo)
    assert (job.status, job.worker) == ("done", "second")
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(File).where(File.version_id == job.version_id)) == len(folder(SAMPLE))
    assert client.get(f"/api/repositories/{repo}/file", params={"path": "README.md"}).status_code == 200


@pytest.mark.parametrize("action", ["cancel", "delete"])
def test_an_import_stops_when_it_is_no_longer_wanted(client, monkeypatch, action):
    repo = upload(client, folder(SAMPLE), action)
    real = indexer.build_overview

    def meanwhile(*args):
        r = client.post(f"/api/repositories/{repo}/cancel") if action == "cancel" else client.delete(f"/api/repositories/{repo}")
        assert r.status_code in (202, 204)
        return real(*args)

    monkeypatch.setattr(indexer, "build_overview", meanwhile)
    drain()
    with session_scope() as db:
        files = db.scalar(select(func.count()).select_from(File).join(RepositoryVersion).where(RepositoryVersion.repository_id == repo))
    assert files == 0
    got = client.get(f"/api/repositories/{repo}")
    if action == "delete":
        assert got.status_code == 404
    else:
        assert got.json()["job"]["error"] == "The import was cancelled."
        assert client.post(f"/api/repositories/{repo}/cancel").status_code == 409
        monkeypatch.setattr(indexer, "build_overview", real)
        assert client.post(f"/api/repositories/{repo}/retry").status_code == 202
        drain()
        assert client.get(f"/api/repositories/{repo}").json()["job"]["status"] == "done"


def test_failed_cleanup_does_not_fail_a_finished_import(client, monkeypatch):
    monkeypatch.setattr(LocalStorage, "delete", lambda *_: (_ for _ in ()).throw(PermissionError("in use")))
    assert import_zip(client, {"a.py": "x = 1\n"}, "cleanup")["job"]["status"] == "done"


def test_old_versions_and_failed_attempts_are_removed(client, settings):
    settings(keep_versions=1)
    repo = import_zip(client, {"a.py": "x = 1\n", "same.py": "y = 1\n"}, "prune")["id"]
    client.post(f"/api/repositories/{repo}/update", files={"file": ("x.zip", b"PK broken")})
    drain()
    client.post(f"/api/repositories/{repo}/update", files={"file": ("x.zip", zip_bytes({"a.py": "x = 2\n", "same.py": "y = 1\n"}))})
    drain()
    assert [v["number"] for v in client.get(f"/api/repositories/{repo}/versions").json()] == [3]
    assert client.get(f"/api/repositories/{repo}/file", params={"path": "same.py"}).json()["content"] == "y = 1\n", "a pack still in use was kept"


# ---- database ----------------------------------------------------------------------
@on_sqlite
@pytest.mark.parametrize("route", ["upload", "update", "sample"])
def test_others_can_write_while_an_upload_is_stored(client, monkeypatch, route):
    repo = import_zip(client, {"a.py": "x = 1\n"}, "lock")
    real, wrote = LocalStorage.put, []

    def put(self, key, data):
        import sqlite3

        c = sqlite3.connect(get_engine().url.database, timeout=0.2)
        c.execute("update jobs set stage = stage")
        c.commit()
        c.close()
        wrote.append(key)
        real(self, key, data)

    monkeypatch.setattr(LocalStorage, "put", put)
    files = {"file": ("x.zip", zip_bytes({"a.py": "x = 2\n"}))}
    p = f"/api/projects/{repo['project_id']}/repositories"
    r = client.post(f"{p}/upload", files=files) if route == "upload" else client.post(f"{p}/sample") if route == "sample" else client.post(f"/api/repositories/{repo['id']}/update", files=files)
    assert r.status_code < 300 and len(wrote) == 1
    monkeypatch.undo()
    drain()


def test_text_that_postgresql_refuses(client):
    name = "n" * 250
    repo = import_zip(client, {"a.py": f'{"#" * 8100}\ndef {name}():\n    """before\x00after"""\n'}, "nul")
    with session_scope() as db:
        s = db.scalar(select(Symbol).where(Symbol.version_id == repo["version"]["id"]))
    assert s.name == "n" * 200 and "\x00" not in s.doc


def test_errors_do_not_carry_values(env):
    from sqlalchemy.exc import SQLAlchemyError

    with pytest.raises(SQLAlchemyError), session_scope() as db:
        try:
            db.execute(text("insert into users (id) values (:secret)"), {"secret": "-".join(("source", "code", "here"))})
        except SQLAlchemyError:
            rec = logging.LogRecord("x", logging.ERROR, "", 1, "failed", (), sys.exc_info())
            for out in (logs.JsonFormatter().format(rec), logs.TextFormatter().format(rec)):
                assert "insert into users" in out and "source-code-here" not in out
            raise


# ---- storage failures ----------------------------------------------------------------
def test_full_disk_during_an_upload(client, monkeypatch):
    root = get_storage().root
    before = {p for p in root.rglob("*") if p.is_file()}
    pid = client.post("/api/projects", json={"name": "full"}).json()["id"]

    def replace(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("codescope.storage.os.replace", replace)
    r = client.post(f"/api/projects/{pid}/repositories/upload", files={"file": ("x.zip", zip_bytes({"a.py": "x"}))})
    assert r.status_code == 507 and "storage space" in r.json()["detail"]
    assert client.get(f"/api/projects/{pid}").json()["repositories"] == []
    assert {p for p in root.rglob("*") if p.is_file()} == before


def test_full_disk_during_an_import(client, monkeypatch):
    repo = upload(client, {"a.py": "x = 1\n"}, "full2")
    monkeypatch.setattr(LocalStorage, "put", lambda *_: (_ for _ in ()).throw(StorageFull(FULL)))
    drain()
    assert job_of(repo).status == "failed" and "storage space" in job_of(repo).error


@pytest.mark.parametrize("name,content,framework", [
    ("build.gradle", "dependencies {\n  implementation 'org.springframework.boot:spring-boot-starter-web:3.4.0'\n}\n", "Spring"),
    ("Shop.csproj", '<Project Sdk="Microsoft.NET.Sdk.Web">\n  <ItemGroup><PackageReference Include="Microsoft.AspNetCore.OpenApi" Version="9.0.0" /></ItemGroup>\n</Project>\n', "ASP.NET"),
    ("composer.json", '{"require": {"laravel/framework": "^12.0"}}', "Laravel"),
])
def test_manifests_reach_the_overview(client, name, content, framework):
    repo = import_zip(client, {name: content, "src/a.txt": "x"}, "manifest")
    assert any(framework in f for f in repo["overview"]["frameworks"]), repo["overview"]["frameworks"]


def test_missing_upload_is_explained(client):
    repo = upload(client, {"a.py": "x = 1\n"}, "gone")
    get_storage().delete(job_of(repo).payload["archive"])
    drain()
    assert "Upload it again" in job_of(repo).error


def test_s3_failures_are_storage_errors():
    import boto3
    from moto import mock_aws

    with mock_aws():
        s3 = S3Storage("missing-bucket", region="us-east-1", access_key="x", secret_key="x")
        for call in (lambda: s3.put("r/a", b"x"), lambda: s3.get("r/a"), lambda: list(s3.list())):
            with pytest.raises(StorageError):
                call()
        boto3.client("s3", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x").create_bucket(Bucket="missing-bucket")
        for call in (lambda: s3.get("r/a"), lambda: s3.open("r/a")):
            with pytest.raises(Missing):
                call()
        s3.put("r/a", b"x")
        [(key, written)] = s3.list()
        assert key == "r/a" and abs(written - time.time()) < 60


@pytest.mark.parametrize("lie", [False, True])
def test_too_many_entries_are_refused_before_they_are_loaded(monkeypatch, lie):
    import io
    import zipfile

    from codescope.services import archive

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in range(70_000):  # enough to need ZIP64
            z.writestr(f"r/{i}.py", "")
    data = bytearray(buf.getvalue())
    if lie:
        at = data.rfind(b"PK\x06\x06")
        data[at + 24: at + 40] = (5).to_bytes(8, "little") * 2
    monkeypatch.setattr(archive.zipfile, "ZipFile", lambda *_: pytest.fail("the entries were loaded"))
    with pytest.raises(archive.ArchiveError, match="more than 1,000 entries"):
        list(archive.read_archive(io.BytesIO(bytes(data)), get_settings().model_copy(update={"max_archive_entries": 1000}), archive.Skipped()))
    archive.check_directory(io.BytesIO(bytes(data) if not lie else buf.getvalue()), 70_000)


def test_damaged_compressed_data_is_called_damaged():
    import io
    import zipfile

    from codescope.services.archive import ArchiveError, Skipped, read_archive

    for method in (zipfile.ZIP_DEFLATED, zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", method) as z:
            z.writestr("r/a.py", "value = 1\n" * 500)
        data = bytearray(buf.getvalue())
        data[40:56] = b"\xff" * 16
        with pytest.raises(ArchiveError, match="damaged"):
            list(read_archive(io.BytesIO(bytes(data)), get_settings(), Skipped()))


def test_names_cannot_change_the_address_at_github(client, monkeypatch):
    import io

    import httpx

    from codescope.services import github

    seen = []

    def answer(r: httpx.Request) -> httpx.Response:
        seen.append(r.url.raw_path.decode())
        return httpx.Response(200, text="a" * 40)

    monkeypatch.setattr(github, "transport", httpx.MockTransport(answer))
    monkeypatch.setattr(github, "token_for", lambda _: "secret")
    for repo, ref in (("a/b", "../../../user"), ("a/b", "x/./y"), ("a/b", "x//y"), ("a/b", "x\ny"), ("a/..", "main"), ("a/b/c", "main"), ("a/b?x", "main"), ("ä/b", "main")):
        with pytest.raises(github.GithubError):
            github.download(repo, ref, "u", io.BytesIO(), 1000)
    assert seen == []
    github.download("a/b", "fix/ü#1?x=%2e", "u", io.BytesIO(), 1000)
    assert seen[0] == "/repos/a/b/commits/fix/%C3%BC%231%3Fx%3D%252e" and seen[1].startswith("/repos/a/b/zipball/aaaa")
    pid = client.post("/api/projects", json={"name": "gh"}).json()["id"]
    assert client.post(f"/api/projects/{pid}/repositories/github", json={"repository": "a/b", "branch": "../../../user"}).status_code == 422


# ---- housekeeping ----------------------------------------------------------------------
def make_files_old() -> None:
    for p in get_storage().root.rglob("*"):
        if p.is_file():
            os.utime(p, (time.time() - 3 * 86400,) * 2)


def test_housekeeping_removes_only_what_is_unused(client, new_client):
    make_files_old()
    housekeeping.files()  # what the tests above left behind
    keep = import_zip(client, {"a.py": "def f(): pass\n"}, "keep")["id"]
    failed = import_zip(client, {"logo.png": b"\x89PNG"}, "failed", expect="failed")["id"]
    waiting = upload(client, {"a.py": "x = 1\n"}, "waiting")
    storage, gone = get_storage(), new_id()
    orphans = [f"{gone}/uploads/a.zip", f"{keep}/uploads/orphan.zip", f"{keep}/{new_id()}/x-src-0.pack", f"{keep}/{new_id()}/vectors.npz"]
    for k in orphans:
        storage.put(k, b"x")
    new_client("expired@example.com")
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == "expired@example.com"))
        db.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(expires_at=now() - timedelta(days=1)))
        db.add(RateCounter(key="login:someone@example.com", window=int(time.time()) - 5, count=3))
        db.add(RateCounter(key="login:other@example.com", window=int(time.time()) + 500, count=3))
        db.add(AuditLog(action="old", created_at=now() - timedelta(days=900)))
        uid = user.id
    assert housekeeping.files() == 0, "new files may belong to an import in progress"
    before = {k for k, _ in storage.list()}
    make_files_old()
    housekeeping.run()
    assert before - {k for k, _ in storage.list()} == set(orphans)
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(AuthSession).where(AuthSession.user_id == uid)) == 0
        assert db.get(RateCounter, ("login:other@example.com", db.scalar(select(RateCounter.window).where(RateCounter.key == "login:other@example.com")))).count == 3
        assert db.scalar(select(func.count()).select_from(RateCounter).where(RateCounter.key == "login:someone@example.com")) == 0
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "old")) == 0
        db.execute(update(Job).where(Job.repository_id == failed).values(finished_at=now() - timedelta(days=8)))
    assert client.get("/api/me").status_code == 200
    drain()
    assert job_of(waiting).status == "done"
    assert housekeeping.files() >= 1, "the upload of an import that failed long ago"
    assert client.get(f"/api/repositories/{keep}/file", params={"path": "a.py"}).status_code == 200


# ---- accounts ----------------------------------------------------------------------------
def test_signing_in_replaces_the_session(new_client):
    c = new_client("fixation@example.com")
    before = c.cookies["codescope_session"]
    c.post("/api/auth/login", json={"email": "fixation@example.com", "password": "correct horse battery"})
    assert c.cookies["codescope_session"] != before
    assert new_client().get("/api/me", headers={"Cookie": f"codescope_session={before}"}).status_code == 401
    assert c.get("/api/me").status_code == 200


def test_forwarded_addresses(settings):
    from starlette.requests import Request

    from codescope.security import client_ip

    def ip(*values: str) -> str:
        return client_ip(Request({"type": "http", "client": ("10.0.0.1", 1), "headers": [(b"x-forwarded-for", v.encode()) for v in values]}))

    assert ip("1.1.1.1") == "10.0.0.1"
    settings(trust_proxy=True)
    assert ip("1.1.1.1, 2.2.2.2") == ip("1.1.1.1", "2.2.2.2") == "2.2.2.2" and ip() == "10.0.0.1"


@pytest.mark.parametrize("trusted", [False, True])
def test_the_server_is_told_whether_to_believe_a_proxy(settings, monkeypatch, trusted):
    import uvicorn

    from codescope import __main__ as cli

    settings(trust_proxy=trusted)
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda *_, **kw: seen.update(kw))
    monkeypatch.setattr(sys, "argv", ["codescope", "api"])
    cli.main()
    assert seen["proxy_headers"] is trusted


def test_reset_password(new_client, monkeypatch):
    from codescope import __main__ as cli

    c = new_client("forgot@example.com")

    def reset(*typed: str) -> None:
        answers = iter(typed)
        monkeypatch.setattr(cli.getpass, "getpass", lambda _: next(answers))
        cli._reset(" Forgot@example.com ")

    for typed, why in ((("short",), "10 characters"), (("aaaaaaaaaaaa",), "easy to guess"), (("a new password 1", "a new password 2"), "different")):
        with pytest.raises(SystemExit, match=why):
            reset(*typed)
    assert c.get("/api/me").status_code == 200
    reset("a new password 1", "a new password 1")
    assert c.get("/api/me").status_code == 401
    assert new_client().post("/api/auth/login", json={"email": "forgot@example.com", "password": "a new password 1"}).status_code == 200


def test_the_worker_is_started_again(tmp_path):
    from codescope.__main__ import _keep_worker

    stop, log = threading.Event(), tmp_path / "starts"
    t = threading.Thread(target=_keep_worker, args=(stop, ("-c", f"open({str(log)!r}, 'a').write('x')"), 0.1))
    t.start()
    until = time.monotonic() + 30
    while (not log.exists() or len(log.read_text()) < 2) and time.monotonic() < until:
        time.sleep(0.1)
    stop.set()
    t.join(15)
    assert len(log.read_text()) >= 2 and not t.is_alive()


def test_the_worker_stops_with_the_server(env):
    p = subprocess.Popen([sys.executable, "-m", "codescope", "worker", "--follow"], stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert any("ready" in line for line in p.stderr)
        p.stdin.close()  # what the system does when the server is killed
        assert p.wait(30) == 0
    finally:
        p.kill()


def descendants(pid: int) -> list:
    import psutil

    return psutil.Process(pid).children(recursive=True)


@pytest.mark.parametrize("how", ["killed", "asked"])
def test_the_real_server_imports_and_leaves_nothing_behind(tmp_path, how):
    """The complete command, as people start it: server, worker, job process and parsing process."""
    import signal
    import socket

    import httpx
    import psutil

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CODESCOPE_", "REPOWEAVE_"))} | {"CODESCOPE_DATA_DIR": str(tmp_path / "data"), "CODESCOPE_SECRET_KEY": "k" * 40}
    log = (tmp_path / "log").open("w+")
    new_group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {}
    p = subprocess.Popen([sys.executable, "-m", "codescope", "serve", "--port", str(port)], env=env, stdout=log, stderr=log, **new_group)
    family = []
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-RepoWeave": "1"}, timeout=20) as c:
            until, status = time.monotonic() + 120, ""
            while time.monotonic() < until:
                try:
                    if c.get("/healthz").status_code == 200:
                        break
                except httpx.TransportError:
                    time.sleep(0.3)
            assert c.post("/api/auth/register", json={"email": "serve@example.com", "password": "correct horse battery"}).status_code == 201
            pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
            repo = c.post(f"/api/projects/{pid}/repositories/sample").json()["id"]
            while status not in ("done", "failed") and time.monotonic() < until:
                time.sleep(0.3)
                status = c.get(f"/api/repositories/{repo}/status").json()["job"]["status"]
            log.seek(0)
            assert status == "done", log.read()[-3000:]
        family = descendants(p.pid)
        assert len(family) >= 3, "worker, job process and parsing process"
        if how == "asked":
            p.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        else:
            next(x for x in [*reversed(family), psutil.Process(p.pid)] if "serve" in x.cmdline()).kill()  # on Windows the first process is only a launcher
        _, alive = psutil.wait_procs([*family, psutil.Process(p.pid)] if p.poll() is None else family, timeout=30)
        assert not alive, [x.cmdline() for x in alive]
    finally:
        for x in family:
            if x.is_running():
                x.kill()
        p.kill()
        log.close()


# ---- logs ------------------------------------------------------------------------------------
def test_errors_are_recorded_with_the_request(client, env, monkeypatch):
    logs.setup("api")  # a worker ran in this process earlier and took the logs over
    monkeypatch.setattr("codescope.api.repositories.owned_project", lambda *_: 1 / 0)
    r = client.get("/api/projects/x")
    assert r.status_code == 500 and "ZeroDivision" not in r.text
    last = json.loads((env / "errors-api.jsonl").read_text("utf-8").splitlines()[-1])
    assert last["request_id"] == r.json()["request_id"] == r.headers["x-request-id"]
    assert last["path"] == "/api/projects/x" and "ZeroDivisionError" in last["error"]


def test_request_ids_from_a_proxy(client, settings):
    assert client.get("/api/config", headers={"X-Request-Id": "abcdef123456"}).headers["x-request-id"] != "abcdef123456"
    settings(trust_proxy=True)
    assert client.get("/api/config", headers={"X-Request-Id": "abcdef123456"}).headers["x-request-id"] == "abcdef123456"
    assert client.get("/api/config", headers={"X-Request-Id": "a b"}).headers["x-request-id"] != "a b"


def test_json_logs(env):
    from codescope.logs import JsonFormatter

    rec = logging.LogRecord("x", logging.INFO, "", 1, "connect to %s", ("postgresql://me:hunter2@db/x",), None)
    rec.status = 200
    out = json.loads(JsonFormatter().format(rec))
    assert out["status"] == 200 and out["level"] == "INFO" and "hunter2" not in out["message"]


def test_errors_reach_a_reporting_server_without_source_code(settings):
    import gzip
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import sentry_sdk

    got: list[bytes] = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["content-length"]))
            got.append(gzip.decompress(body) if self.headers.get("content-encoding") == "gzip" else body)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings(sentry_dsn=f"http://key@127.0.0.1:{server.server_port}/1")
    try:
        logs.setup("api")
        hidden = "-".join(("source", "code", "here"))
        try:
            raise ValueError(f"rejected\nDETAIL:  Failing row contains ({hidden})")
        except ValueError:
            logging.getLogger("codescope.test").exception("It broke")
        sentry_sdk.flush(10)
        sent = b"".join(got)
        assert b"ValueError" in sent and b"It broke" in sent
        assert hidden.encode() not in sent
    finally:
        sentry_sdk.init()
        server.shutdown()


def test_a_client_that_gives_up_is_not_an_error(app, caplog):
    import asyncio

    from fastapi.responses import StreamingResponse

    @app.get("/api/test-stream")
    def stream() -> StreamingResponse:
        return StreamingResponse(iter([b"a", b"b"]), media_type="text/event-stream")

    app.router.routes.insert(0, app.router.routes.pop())
    sent = []

    def request(*messages: dict) -> None:
        waiting = iter(messages)

        async def receive() -> dict:
            if m := next(waiting, None):
                return m
            await asyncio.sleep(30)
            return {"type": "http.disconnect"}

        async def send(m: dict) -> None:
            sent.append(m)

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "GET", "path": "/api/test-stream", "raw_path": b"/api/test-stream", "root_path": "",
                 "scheme": "http", "query_string": b"", "headers": [(b"host", b"t")], "client": ("1.1.1.1", 1), "server": ("t", 80)}
        asyncio.run(app(scope, receive, send))

    body = {"type": "http.request", "body": b"", "more_body": False}
    request(body, {"type": "http.disconnect"})
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR], caplog.text
    sent.clear()
    request(body)
    assert [m.get("body") for m in sent[1:]] == [b"a", b"b", b""] and dict(sent[0]["headers"])[b"x-request-id"]


# ---- search by meaning ---------------------------------------------------------------------------
def test_a_missing_model_degrades_cleanly(client, settings, monkeypatch):
    settings(embeddings="model2vec")
    tried = []

    def fail():
        tried.append(1)
        raise OSError("no such model")

    monkeypatch.setattr(semantic, "_load_model", fail)
    monkeypatch.setattr(semantic, "_unavailable_until", 0.0)
    repo = import_zip(client, {"a.py": "def charge_card():\n    pass\n"}, "nomodel")
    assert repo["version"]["stats"]["semantic"] == 0
    for _ in range(3):
        r = client.get(f"/api/repositories/{repo['id']}/search", params={"q": "charge the card", "mode": "meaning"})
        assert r.status_code == 200 and r.json()["symbols"][0]["name"] == "charge_card"
    assert len(tried) == 1, "each search must not wait for another download"
    assert client.get("/api/config").json()["semantic_search"] is False


# ---- settings, backup and restore ---------------------------------------------------------------
def test_every_setting_is_in_the_example_file():
    from codescope.config import ROOT, Settings

    listed = set(re.findall(r"^#?\s?REPOWEAVE_([A-Z0-9_]+)=", (ROOT / ".env.example").read_text("utf-8"), re.M))
    assert {n.upper() for n in Settings.model_fields} == listed


def test_backup_and_restore(client, tmp_path, monkeypatch):
    """Runs last: it moves the application to a new, empty installation."""
    from codescope import backup

    drain()
    repo = import_zip(client, folder(SAMPLE), "saved")["id"]
    client.post(f"/api/repositories/{repo}/notes", json={"path": "README.md", "start": 1, "end": 2, "text": "Überraschung"})
    paths = [f"/api/repositories/{repo}", f"/api/repositories/{repo}/tree", f"/api/repositories/{repo}/notes", f"/api/repositories/{repo}/flows", "/api/projects"]
    before = [client.get(p).json() for p in paths]
    file = tmp_path / "backup.tar"
    assert "Saved" in backup.create(file)
    with pytest.raises(backup.BackupError, match="already exists"):
        backup.create(file)
    with pytest.raises(backup.BackupError, match="not empty"):
        backup.restore(file)

    monkeypatch.setenv("CODESCOPE_DATA_DIR", str(tmp_path / "new"))
    monkeypatch.setenv("CODESCOPE_DATABASE_URL", f"sqlite:///{(tmp_path / 'new' / 'restored.db').as_posix()}")
    clear_caches()
    damaged = tmp_path / "damaged.tar"
    damaged.write_bytes(file.read_bytes()[: file.stat().st_size // 2])
    with pytest.raises(backup.BackupError):
        backup.restore(damaged)
    assert "Restored" in backup.restore(file)
    assert client.get("/api/me").status_code == 401, "sessions are not carried over"
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "correct horse battery"}).status_code == 200
    assert [client.get(p).json() for p in paths] == before
    assert client.get(f"/api/repositories/{repo}/file", params={"path": "README.md"}).status_code == 200
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Repository).where(Repository.current_version_id.is_not(None))) > 1
    import_zip(client, {"a.py": "x = 1\n"}, "after")  # new ids do not collide with restored ones


def test_a_stranger_cannot_lock_the_owner_out(app, new_client):
    from fastapi.testclient import TestClient

    new_client("owner-locked@example.com")
    stranger = TestClient(app, headers={"X-RepoWeave": "1"}, client=("203.0.113.9", 5000))
    guesses = [stranger.post("/api/auth/login", json={"email": "owner-locked@example.com", "password": f"wrong password {i}"}).status_code for i in range(12)]
    assert guesses[-1] == 429
    owner = TestClient(app, headers={"X-RepoWeave": "1"}, client=("198.51.100.7", 5000))
    assert owner.post("/api/auth/login", json={"email": "owner-locked@example.com", "password": "correct horse battery"}).status_code == 200


def test_each_page_allows_only_its_own_scripts(env, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from codescope.config import get_settings
    from codescope.main import create_app

    (tmp_path / "app").mkdir()
    (tmp_path / "index.html").write_text("<script>one()</script>")
    (tmp_path / "app" / "index.html").write_text("<script>two()</script>")
    (tmp_path / "404.html").write_text("<script>three()</script>")
    monkeypatch.setattr(get_settings(), "static_dir", tmp_path)
    c = TestClient(create_app())
    policy = lambda r: set(re.findall(r"'sha256-[^']+'", r.headers["content-security-policy"]))  # noqa: E731
    home, app_page, missing = c.get("/"), c.get("/app/"), c.get("/nothing")
    assert missing.status_code == 404
    assert [len(policy(r)) for r in (home, app_page, missing)] == [1, 1, 1] and len(policy(home) | policy(app_page) | policy(missing)) == 3
    assert policy(c.get("/", headers={"If-None-Match": home.headers["etag"]})) == policy(home)  # 304 keeps the page working
    assert policy(c.get("/healthz")) == set()
    (tmp_path / "index.html").write_text("<script>changed()</script>  ")
    assert policy(c.get("/")) != policy(home)  # a new build needs no restart


def test_a_synchronised_data_folder_is_pointed_out(tmp_path):
    from codescope.__main__ import synchronised_folder
    from codescope.config import Settings

    make = lambda folder, url="": Settings(env="test", secret_key="x" * 40, data_dir=tmp_path / folder, database_url=url)  # noqa: E731
    assert "REPOWEAVE_DATA_DIR" in synchronised_folder(make("OneDrive - Work/app"))
    assert synchronised_folder(make("plain")) == "" and synchronised_folder(make("OneDrive/app", "postgresql://x/y")) == ""
