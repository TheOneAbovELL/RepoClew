"""The product had two names before. What people saved, set or signed into under those has to keep working."""

import io
import json
import tarfile

import pytest
from conftest import import_zip


@pytest.mark.parametrize("old", ["REPOWEAVE_", "CODESCOPE_"])
def test_settings_under_older_names(monkeypatch, tmp_path, old):
    from repoclew.config import Settings

    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv(old + "SESSION_DAYS", "3")
    assert Settings().session_days == 3
    monkeypatch.setenv("REPOCLEW_SESSION_DAYS", "5")
    assert Settings().session_days == 5
    file = tmp_path / "old.env"
    file.write_text(f"{old}MAX_PROJECTS=7\nOTHER_THING=1\n")
    monkeypatch.setitem(Settings.model_config, "env_file", (file,))
    assert Settings().max_projects == 7


def test_the_newer_of_two_older_names_counts(monkeypatch, tmp_path):
    from repoclew.config import Settings

    monkeypatch.setenv("CODESCOPE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CODESCOPE_SESSION_DAYS", "3")
    monkeypatch.setenv("REPOWEAVE_SESSION_DAYS", "4")
    assert Settings().session_days == 4


def test_an_existing_database_keeps_its_file(monkeypatch, tmp_path):
    from repoclew.config import Settings

    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path))
    assert Settings().database_url.endswith("/repoclew.db")
    (tmp_path / "codescope.db").touch()
    assert Settings().database_url.endswith("/codescope.db")
    (tmp_path / "repoclew.db").touch()
    assert Settings().database_url.endswith("/repoclew.db")


def test_a_session_and_pages_from_before_the_new_name(client, new_client):
    from repoclew.security import COOKIE, OLD_COOKIE

    old = new_client()
    old.cookies.set(OLD_COOKIE, client.cookies[COOKIE])
    assert old.get("/api/me").status_code == 200
    del old.headers["X-RepoClew"]
    assert old.post("/api/projects", json={"name": "x"}).status_code == 403
    for name in ("X-RepoWeave", "X-CodeScope"):
        assert old.post("/api/projects", json={"name": name}, headers={name: "1"}).status_code == 201
    left = old.post("/api/auth/logout", headers={"X-RepoClew": "1"})
    assert left.is_success and any(c.startswith(f'{OLD_COOKIE}=""') for c in left.headers.get_list("set-cookie"))
    assert client.get("/api/me").status_code == 401


def test_a_backup_from_before_the_new_name(new_client, tmp_path, monkeypatch):
    """Runs last: it moves the application to a new, empty installation."""
    from conftest import clear_caches

    from repoclew import backup

    c = new_client()
    assert c.post("/api/auth/register", json={"email": "kept@example.com", "password": "a-long-password-1", "name": "Kept"}).status_code == 201
    import_zip(c, {"a.py": "def a(): ...\n"}, "kept")
    new, old = tmp_path / "new.tar", tmp_path / "old.tar"
    backup.create(new)
    with tarfile.open(new) as source, tarfile.open(old, "w") as target:
        for m in source:
            data = source.extractfile(m).read()
            if m.name == "manifest.json":
                manifest = json.loads(data)
                manifest["codescope"] = manifest.pop("repoclew")
                data = json.dumps(manifest).encode()
                m.size = len(data)
            target.addfile(m, io.BytesIO(data))
    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path / "restored"))
    monkeypatch.setenv("REPOCLEW_DATABASE_URL", f"sqlite:///{(tmp_path / 'restored' / 'other.db').as_posix()}")
    clear_caches()
    assert "Restored" in backup.restore(old)
    clear_caches()
