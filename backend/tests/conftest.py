"""Every test module gets its own database and storage folder. Set REPOCLEW_TEST_DATABASE_URL to run on PostgreSQL."""

from __future__ import annotations

import io
import os
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "langs"
SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "bookshop"
for key in [k for k in os.environ if k.startswith(("REPOCLEW_", "REPOWEAVE_", "CODESCOPE_")) and not k.startswith("REPOCLEW_TEST")]:
    del os.environ[key]


def clear_caches() -> None:
    from repoclew import config, db, storage
    from repoclew.ai import providers, retrieval
    from repoclew.services import graph, semantic

    if db.get_engine.cache_info().currsize:
        db.get_engine().dispose()
    for fn in (config.get_settings, db.get_engine, db._factory, storage.get_storage, providers.get_provider, retrieval._index, graph._blob, semantic._load):
        fn.cache_clear()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """Configure the application for this module and create its schema."""
    data = tmp_path_factory.mktemp("data")
    os.environ.update({"REPOCLEW_ENV": "test", "REPOCLEW_DATA_DIR": str(data), "REPOCLEW_SECRET_KEY": "test-secret-key-that-is-long-enough", "REPOCLEW_STATIC_DIR": str(data / "none")})
    if url := os.environ.get("REPOCLEW_TEST_DATABASE_URL"):
        os.environ["REPOCLEW_DATABASE_URL"] = url
    clear_caches()
    from repoclew.__main__ import migrate
    from repoclew.db import get_engine
    from repoclew.models import Base

    if url:
        from sqlalchemy import text

        with get_engine().begin() as c:
            c.execute(text("drop schema public cascade; create schema public"))
    migrate()
    assert Base.metadata.tables
    yield data
    clear_caches()
    for k in [k for k in os.environ if k.startswith("REPOCLEW_") and not k.startswith("REPOCLEW_TEST")]:
        del os.environ[k]


@pytest.fixture(scope="module")
def app(env):
    from repoclew.main import create_app

    return create_app()


@pytest.fixture(scope="module")
def new_client(app):
    from fastapi.testclient import TestClient

    def make(email: str | None = None, password: str = "correct horse battery"):
        c = TestClient(app, headers={"X-RepoClew": "1"})
        if email:
            r = c.post("/api/auth/register", json={"email": email, "password": password, "name": "Test"})
            assert r.status_code == 201, r.text
        return c

    return make


@pytest.fixture(scope="module")
def client(new_client):
    return new_client("owner@example.com")


@pytest.fixture
def still_clock(monkeypatch):
    """Holds the clock of the request limits still. They count in fixed periods of wall-clock time, so a test that
    counts attempts would start again from zero if a slow run crossed into the next period."""
    from repoclew import security

    moment = time.time()
    monkeypatch.setattr(security, "time", SimpleNamespace(time=lambda: moment, monotonic=time.monotonic))


def zip_bytes(files: dict[str, str | bytes], root: str = "repo") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(f"{root}/{name}" if root else name, data)
    return buf.getvalue()


def folder(path: Path) -> dict[str, bytes]:
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def drain() -> None:
    """Run queued jobs in this process, exactly as a worker would."""
    from repoclew.worker import claim, execute

    while job := claim("test-worker"):
        execute(job)


def import_zip(client, files: dict[str, str | bytes], name: str = "repo", expect: str = "done") -> dict:
    project = client.post("/api/projects", json={"name": name}).json()
    r = client.post(f"/api/projects/{project['id']}/repositories/upload", files={"file": (f"{name}.zip", zip_bytes(files))}, data={"name": name})
    assert r.status_code == 201, r.text
    drain()
    repo = client.get(f"/api/repositories/{r.json()['id']}").json()
    assert repo["job"]["status"] == expect, repo["job"]
    return repo


@pytest.fixture(scope="module")
def bookshop(client):
    return import_zip(client, folder(SAMPLE), "bookshop")
