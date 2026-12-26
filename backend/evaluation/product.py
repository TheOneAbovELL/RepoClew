"""Runs the real application in a throwaway folder and reads back what it stored."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from functools import cached_property


@dataclass(frozen=True)
class Edge:
    kind: str
    src_path: str
    src_name: str
    src_range: tuple[int, int]
    dst_path: str
    dst_name: str
    dst_kind: str
    dst_line: int
    line: int
    certainty: str
    provenance: str
    confidence: float = 1.0


class Snapshot:
    """One indexed version, read through the same query layer the API uses."""

    def __init__(self, product: Product, repo_id: str):
        self.p, self.id = product, repo_id
        self.info = product.client.get(f"/api/repositories/{repo_id}").json()

    def get(self, path: str, **params):  # noqa: ANN003, ANN201
        r = self.p.client.get(f"/api/repositories/{self.id}/{path}", params=params)
        assert r.status_code == 200, (path, params, r.status_code, r.text[:300])
        return r.json()

    @cached_property
    def rows(self) -> dict:
        from sqlalchemy import select

        from codescope.db import session_scope
        from codescope.models import Endpoint, File, Relationship, Repository, Symbol
        from codescope.services.graph import how_sure

        with session_scope() as db:
            vid = db.get(Repository, self.id).current_version_id
            files = {f.id: f for f in db.scalars(select(File).where(File.version_id == vid))}
            syms = {s.id: s for s in db.scalars(select(Symbol).where(Symbol.version_id == vid))}
            edges = []
            for e in db.scalars(select(Relationship).where(Relationship.version_id == vid)):
                a, b = syms.get(e.src_symbol_id), syms.get(e.dst_symbol_id)
                edges.append(Edge(e.kind, files[e.src_file_id].path, a.name if a else "", (a.start_line, a.end_line) if a else (0, 0), files[e.dst_file_id].path, b.name if b else "", b.kind if b else "",
                                  b.name_line if b else 0, e.line, how_sure(e.confidence), e.provenance, round(e.confidence, 2)))
            eps = [{"method": x.method, "path": x.path, "file": files[x.file_id].path, "line": x.line, "handler": syms[x.symbol_id].name if x.symbol_id in syms else None} for x in db.scalars(select(Endpoint).where(Endpoint.version_id == vid))]
            db.expunge_all()
        return {"files": list(files.values()), "symbols": [(files[s.file_id].path, s) for s in syms.values()], "edges": edges, "endpoints": eps}

    def ask(self, question: str) -> dict:
        r = self.p.client.post(f"/api/repositories/{self.id}/ask", json={"question": question, "ai": False})
        while r.status_code == 429:
            time.sleep(int(r.headers.get("retry-after", "5")) + 1)
            r = self.p.client.post(f"/api/repositories/{self.id}/ask", json={"question": question, "ai": False})
        events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
        return next(e for e in reversed(events) if e["type"] in ("done", "error"))


class Product:
    def __enter__(self) -> Product:
        self.data = tempfile.mkdtemp(prefix="codescope-eval-")
        for k in [k for k in os.environ if k.startswith("CODESCOPE_")]:
            del os.environ[k]
        os.environ.update({"CODESCOPE_ENV": "test", "CODESCOPE_DATA_DIR": self.data, "CODESCOPE_SECRET_KEY": "evaluation-key-evaluation-key-evaluation", "CODESCOPE_STATIC_DIR": os.path.join(self.data, "none"),
                           "CODESCOPE_MAX_PROJECTS": "1000", "CODESCOPE_MAX_REPOSITORIES": "1000"})
        from fastapi.testclient import TestClient

        from codescope.__main__ import migrate
        from codescope.main import create_app

        migrate()
        logging.disable(logging.WARNING)
        self.client = TestClient(create_app(), headers={"X-RepoWeave": "1"})
        r = self.client.post("/api/auth/register", json={"email": "evaluation@example.com", "password": "evaluation password", "name": "Evaluation"})
        assert r.status_code == 201, r.text
        return self

    def __exit__(self, *_: object) -> None:
        from codescope.db import get_engine

        get_engine().dispose()
        shutil.rmtree(self.data, ignore_errors=True)

    def _finish(self, repo_id: str) -> Snapshot:
        from codescope.db import session_scope
        from codescope.models import RateCounter
        from codescope.worker import claim, execute

        while job := claim("evaluation"):
            execute(job)
        with session_scope() as db:  # many small imports in a row are expected here, not abuse
            db.query(RateCounter).filter(RateCounter.key.like("import:%")).delete()
        s = Snapshot(self, repo_id)
        assert s.info["job"]["status"] == "done", s.info["job"]
        return s

    def load(self, name: str, data: bytes) -> Snapshot:
        pid = self.client.post("/api/projects", json={"name": name}).json()["id"]
        r = self.client.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", data)}, data={"name": name})
        assert r.status_code == 201, r.text
        return self._finish(r.json()["id"])

    def update(self, repo_id: str, data: bytes) -> Snapshot:
        r = self.client.post(f"/api/repositories/{repo_id}/update", files={"file": ("new.zip", data)})
        assert r.status_code == 202, r.text
        return self._finish(repo_id)
