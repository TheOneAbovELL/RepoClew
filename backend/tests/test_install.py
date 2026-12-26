"""What differs when RepoClew is installed as a package or runs in a container instead of from its source."""

import re
import subprocess
import sys
import threading
import time
from argparse import Namespace

import pytest

from repoclew import __main__ as cli
from repoclew import config


def test_the_first_reader_makes_the_secret_and_all_get_the_same(tmp_path):
    file, got = tmp_path / "deep" / "key", []
    threads = [threading.Thread(target=lambda: got.append(config.kept_secret(file))) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 12 and len(set(got)) == 1 and len(got[0]) >= 48
    assert [p.name for p in file.parent.iterdir()] == ["key"]


def test_production_takes_a_key_from_a_file_but_never_goes_without(monkeypatch, tmp_path):
    monkeypatch.setenv("REPOCLEW_ENV", "production")
    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="REPOCLEW_SECRET_KEY"):
        config.Settings()
    monkeypatch.setenv("REPOCLEW_SECRET_KEY_FILE", str(tmp_path / "secret.key"))
    first = config.Settings().secret_key
    assert len(first) >= 48 and config.Settings().secret_key == first
    monkeypatch.setenv("REPOCLEW_SECRET_KEY", "x" * 40)
    assert config.Settings().secret_key == "x" * 40


def test_a_database_password_from_a_file(monkeypatch, tmp_path):
    (tmp_path / "pw").write_text("p@ss/word:%\n")
    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("REPOCLEW_DATABASE_URL", "postgresql://me@db:5432/repoclew")
    monkeypatch.setenv("REPOCLEW_DATABASE_PASSWORD_FILE", str(tmp_path / "pw"))
    from sqlalchemy import make_url

    url = make_url(config.Settings().database_url)
    assert (url.drivername, url.username, url.password, url.host) == ("postgresql+psycopg", "me", "p@ss/word:%", "db")


@pytest.mark.parametrize(("system", "variable", "tail"), [("win32", "LOCALAPPDATA", "RepoClew"), ("linux", "XDG_DATA_HOME", "repoclew"), ("darwin", "", "Library/Application Support/RepoClew")])
def test_folder_of_the_person(monkeypatch, tmp_path, system, variable, tail):
    monkeypatch.setattr(sys, "platform", system)
    if variable:
        monkeypatch.setenv(variable, str(tmp_path))
    folder = config.user_folder()
    assert folder.as_posix().endswith(tail) and (not variable or folder.parent == tmp_path)


def test_ports(monkeypatch):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        taken = s.getsockname()[1]
        with pytest.raises(SystemExit, match="used by another program"):
            cli._port(Namespace(host="127.0.0.1", port=taken, cmd="serve"))
    monkeypatch.setattr(cli, "_free", lambda host, port: port > 8002)
    assert cli._port(Namespace(host="127.0.0.1", port=None, cmd="serve")) == 8003
    with pytest.raises(SystemExit):
        cli._port(Namespace(host="127.0.0.1", port=None, cmd="api"))


def test_commands(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, "-m", "repoclew", *a], capture_output=True, text=True)  # noqa: E731
    from repoclew import __version__

    assert run("--version").stdout.strip() == f"RepoClew {__version__}"
    assert "serve" in run("--help").stdout
    a, b = tmp_path / "a", tmp_path / "b"
    assert run("make-secret", str(a), str(b)).returncode == 0
    before = a.read_text()
    assert before != b.read_text() and run("make-secret", str(a)).returncode == 0 and a.read_text() == before


def test_the_package_version_is_the_version_of_the_program():
    from repoclew import __version__

    assert re.search(r'^version = "(.+)"', (config.ROOT / "backend" / "pyproject.toml").read_text("utf-8"), re.M)[1] == __version__


def test_the_browser_opens_once_the_server_answers(monkeypatch):
    import webbrowser

    asked, opened = [], []
    monkeypatch.setattr(cli, "_healthy", lambda part, port: asked.append(port) or len(asked) > 1)
    monkeypatch.setattr(webbrowser, "open", opened.append)
    started = time.time()
    cli._open_when_ready("http://localhost:8003", 8003, threading.Event())
    assert opened == ["http://localhost:8003"] and len(asked) == 2 and time.time() - started < 5
