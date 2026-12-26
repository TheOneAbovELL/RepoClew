"""Makes a throwaway installation with one account and the sample in it: python prepare.py FOLDER. Run in backend/."""

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ.update({"REPOCLEW_ENV": "test", "REPOCLEW_DATA_DIR": sys.argv[1], "REPOCLEW_SECRET_KEY": "only-for-this-test-only-for-this-test"})
from fastapi.testclient import TestClient  # noqa: E402

from repoclew.__main__ import migrate  # noqa: E402
from repoclew.main import create_app  # noqa: E402
from repoclew.worker import claim, execute  # noqa: E402

if __name__ == "__main__":
    migrate()
    c = TestClient(create_app(), headers={"X-RepoClew": "1"})
    assert c.post("/api/auth/register", json={"email": "editor@example.com", "password": "only-for-this-test", "name": "Editor"}).status_code == 201
    project = c.post("/api/projects", json={"name": "p"}).json()["id"]
    sample, data = Path(__file__).resolve().parents[3] / "samples" / "bookshop", io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for f in sorted(p for p in sample.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            z.write(f, f"bookshop/{f.relative_to(sample).as_posix()}")
    assert c.post(f"/api/projects/{project}/repositories/upload", files={"file": ("bookshop.zip", data.getvalue())}, data={"name": "bookshop"}).status_code == 201
    while job := claim("prepare"):
        execute(job)
