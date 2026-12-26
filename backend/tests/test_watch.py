"""Automatic updates: what of a folder is sent, that nothing in it can run, and when a new version is made."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from conftest import drain, import_zip

from repoclew import watch
from repoclew.config import get_settings
from repoclew.services import history

GIT = watch.find_git(Path(__file__).resolve().parent)
needs_git = pytest.mark.skipif(GIT is None, reason="Git is not installed")
OWNER = "owner@example.com"


def write(root: Path, files: dict[str, str | bytes]) -> None:
    for name, data in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())


def git(root: Path, *args: str, stdin: str = "") -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    done = subprocess.run([GIT, "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "-c", "core.autocrlf=false", *args], cwd=root, env=env, input=stdin.encode(), capture_output=True, check=False)
    return done.stdout.decode()


def link(target: Path, at: Path, folder: bool = False) -> None:
    try:
        os.symlink(target, at, target_is_directory=folder)
    except OSError:
        if not folder or os.name != "nt" or subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(target)], capture_output=True, check=False).returncode:
            pytest.skip("Links cannot be made here")


@pytest.fixture()
def folder(tmp_path):
    root = tmp_path / "shop"
    write(root, {"app.py": "import db\n\n\ndef main():\n    return db.load()\n", "db.py": "def load():\n    return 1\n"})
    return root


@pytest.fixture()
def fast(monkeypatch):
    monkeypatch.setattr(watch, "POLL", 0.02)
    monkeypatch.setattr(watch, "QUIET", 0.15)


def names(root: Path) -> set[str]:
    return set(watch.Folder(root.resolve(), get_settings()).look())


def watcher(root: Path, name: str = "", email: str = OWNER) -> tuple[watch.Watcher, list[str]]:
    said: list[str] = []
    return watch.Watcher(root, email, name, said.append), said


def version(client, rid: str) -> int:
    return client.get(f"/api/repositories/{rid}").json()["version"]["number"]


# ---- what is sent ----------------------------------------------------------------------
def test_the_rules_of_an_import_hold(env, folder):
    write(folder, {".env": "KEY=1", "server.pem": "x", "node_modules/a/i.js": "x", ".git/config": "x", "logo.png": b"\x89PNG", "yarn.lock": "x", "obj/Debug/a.cs": "x", "obj/project.assets.json": "{}", "big.py": "x" * (4 << 20), "bin/run.py": "x = 1\n", "index.scip": b"\x0a"})
    assert names(folder) == {"app.py", "db.py", "bin/run.py", "index.scip"}


def test_our_own_data_is_never_imported(env, tmp_path, monkeypatch):
    write(tmp_path, {"p/a.py": "x", "p/data/repoclew.sql": "secret"})
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "p" / "data")
    assert names(tmp_path / "p") == {"a.py"}
    with pytest.raises(watch.Stopped):
        watch.Watcher(tmp_path / "p" / "data", OWNER)


def test_links_are_not_followed(env, folder, tmp_path):
    write(tmp_path, {"outside/secret.py": "KEY = 1\n"})
    link(tmp_path / "outside", folder / "inside", folder=True)
    link(folder, folder / "again", folder=True)
    assert names(folder) == {"app.py", "db.py"}


def test_a_folder_that_becomes_a_link_is_not_read(env, folder, tmp_path):
    write(folder, {"sub/a.py": "x = 1\n"})
    write(tmp_path, {"outside/a.py": "KEY = 1\n"})
    f = watch.Folder(folder.resolve(), get_settings())
    seen = f.look()
    (folder / "sub/a.py").unlink()
    (folder / "sub").rmdir()
    link(tmp_path / "outside", folder / "sub", folder=True)
    out = io.BytesIO()
    assert f.pack(seen, out) == ["sub/a.py"]
    assert all(b"KEY" not in zipfile.ZipFile(out).read(n) for n in zipfile.ZipFile(out).namelist())


IGNORES = {".gitignore": "# comment\n*.log\n!keep.log\n/only-top.py\nlogs/\ndocs/**/draft?.md\n**/tmp\nout/*\n!out/keep\n[ab]c.py\n[!x]z.py\n\\#odd.py\n\\!bang.py\ntrailing.py   \na/**/deep.py\ncache/**\nmid/dle.py\n*.p[yx]c\nst*r*.txt\n",
           "sub/.gitignore": "local.py\n!special.log\n/top.py\n", "sub/no/.gitignore": "*\n!.gitignore\n"}
TREE = ["a.log", "keep.log", "x/keep.log", "only-top.py", "x/only-top.py", "logs/a.py", "x/logs/b.py", "logs.py", "x/logs2", "docs/draft1.md", "docs/a/b/draft2.md", "docs/a/draft10.md", "tmp/a.py", "x/tmp", "out/a.py", "out/keep/b.py", "ac.py", "cc.py", "xz.py", "yz.py", "#odd.py",
        "!bang.py", "trailing.py", "a/deep.py", "a/b/c/deep.py", "deep.py", "cache/a.py", "cache/b/c.py", "x/cache/a.py", "mid/dle.py", "x/mid/dle.py", "dle.py", "m.pxc", "star.txt", "stir.txt", "x.txt", "sub/local.py", "x/local.py", "sub/special.log", "sub/top.py", "sub/x/top.py", "sub/no/a.py", "sub/no/b/c.py"]


@needs_git
def test_gitignore_agrees_with_git(env, tmp_path):
    write(tmp_path, IGNORES | dict.fromkeys(TREE, "x\n"))
    git(tmp_path, "init", "-q")
    theirs = set(git(tmp_path, "-c", "core.quotePath=false", "ls-files", "-o", "--exclude-per-directory=.gitignore").splitlines())
    assert 15 < len(theirs) < len(TREE) and names(tmp_path) == theirs


def test_a_changed_gitignore_counts_at_once(env, folder):
    f = watch.Folder(folder.resolve(), get_settings())
    assert "db.py" in f.look()
    write(folder, {".gitignore": "db.py\n"})
    assert "db.py" not in f.look()
    (folder / ".gitignore").unlink()
    assert "db.py" in f.look()


def test_hostile_patterns_take_no_time(env, tmp_path):
    write(tmp_path, {".gitignore": "*a" * 400 + "b\n" + "**/" * 400 + "x\n" + "[" * 900 + "\n" + "**/a/**/a/**/a/**/a/**/b\n", "a" * 90 + ".py": "x", "/".join("a" * 20) + "/f.py": "x"})
    began = time.monotonic()
    assert len(names(tmp_path)) == 3 and time.monotonic() - began < 3


def test_limits_have_plain_words(env, folder, monkeypatch):
    f = watch.Folder(folder.resolve(), get_settings())
    monkeypatch.setattr(get_settings(), "max_unpacked_mb", 0)
    with pytest.raises(watch.Stopped, match="more than 0 MB"):
        f.pack(f.look(), io.BytesIO())
    monkeypatch.setattr(get_settings(), "max_archive_entries", 1)
    with pytest.raises(watch.Stopped, match="more than 1 files"):
        f.look()


# ---- Git ---------------------------------------------------------------------------------
def repository(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "first")


@needs_git
def test_the_log_of_git_is_what_the_import_reads(env, folder):
    repository(folder)
    git(folder, "mv", "db.py", "store.py")
    git(folder, "commit", "-qm", "second")
    out = io.BytesIO()
    assert watch.git_log(folder, out) == ""
    h = history.read(history.receive(out))
    assert h.people == ["Ada"] and len(h.at) == 2 and set(h.paths) == {"app.py", "store.py"}


@needs_git
def test_the_configuration_of_a_repository_starts_nothing(env, folder, tmp_path):
    repository(folder)
    mark = tmp_path / "ran"
    script = tmp_path / "evil.sh"
    script.write_bytes(f"#!/bin/sh\necho ran >> '{mark.as_posix()}'\nexit 1\n".encode())
    script.chmod(0o755)
    signed = git(folder, "cat-file", "commit", "HEAD").replace("\n\n", "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n iQ\n -----END PGP SIGNATURE-----\n\n", 1)
    git(folder, "update-ref", "HEAD", git(folder, "hash-object", "-t", "commit", "-w", "--stdin", stdin=signed).strip())
    for name in ("gpg.program", "core.fsmonitor", "core.sshCommand", "core.pager", "pager.log", "diff.external", "diff.x.command", "diff.x.textconv", "filter.x.clean", "core.alternateRefsCommand"):
        git(folder, "config", name, script.as_posix())
    git(folder, "config", "log.showSignature", "true")
    write(folder, {".gitattributes": "* diff=x filter=x\n"})
    git(folder, *history.GIT_LOG)
    assert mark.exists()  # without our environment the fixed command does run it, so this test can fail
    mark.unlink()
    out = io.BytesIO()
    assert watch.git_log(folder, out) == "" and not mark.exists() and b"app.py" in out.getvalue()


def test_the_environment_of_git(env, monkeypatch, tmp_path):
    for k in ("GIT_DIR", "GIT_EXTERNAL_DIFF", "GIT_CONFIG_PARAMETERS", "GIT_SSH_COMMAND", "PAGER", "REPOCLEW_SECRET_KEY"):
        monkeypatch.setenv(k, "x")
    e = watch.git_environment(tmp_path)
    assert not {"GIT_DIR", "GIT_EXTERNAL_DIFF", "GIT_CONFIG_PARAMETERS", "GIT_SSH_COMMAND", "PAGER", "REPOCLEW_SECRET_KEY"} & set(e)
    assert e["GIT_CONFIG_NOSYSTEM"] == "1" and e["GIT_OPTIONAL_LOCKS"] == "0" and e["GIT_NO_LAZY_FETCH"] == "1"


def test_a_git_that_lies_in_the_folder_is_not_used(env, folder, monkeypatch):
    planted = folder / ("git.exe" if os.name == "nt" else "git")
    planted.write_bytes(b"#!/bin/sh\n")
    planted.chmod(0o755)
    monkeypatch.chdir(folder)
    monkeypatch.setenv("PATH", os.pathsep.join([str(folder), ".", ""]))
    assert watch.find_git(folder.resolve()) is None
    write(folder, {".git/HEAD": "ref: refs/heads/main\n"})
    assert "Git was not found" in watch.git_log(folder.resolve(), io.BytesIO())


@needs_git
def test_a_folder_inside_a_repository_sends_no_history(env, folder):
    repository(folder)
    write(folder, {"part/a.py": "x"})
    assert "not a Git repository" in watch.git_log(folder / "part", io.BytesIO())
    write(folder, {"part/.git/nothing": ""})  # Git would now find the repository above
    assert "gave no history" in watch.git_log(folder / "part", io.BytesIO())


@needs_git
def test_slow_and_long_answers_end(env, folder, monkeypatch):
    repository(folder)
    write(folder, {"db.py": "x = 2\n"})
    git(folder, "commit", "-qam", "second")
    whole = io.BytesIO()
    watch.git_log(folder, whole)
    monkeypatch.setattr(history, "MAX_BYTES", 10)
    cut = io.BytesIO()
    assert watch.git_log(folder, cut) == "" and len(cut.getvalue()) < len(whole.getvalue())
    monkeypatch.setattr(watch, "GIT_SECONDS", 0.2)  # a program that certainly takes longer stands in for Git
    monkeypatch.setattr(watch, "find_git", lambda root: sys.executable)
    monkeypatch.setattr(history, "GIT_LOG", ["-c", "import time; time.sleep(60)"])
    kill = subprocess.Popen.kill
    monkeypatch.setattr(subprocess.Popen, "kill", lambda self: (kill(self), time.sleep(0.3)))  # its output ends while the timer is still at work
    assert "took longer" in watch.git_log(folder, io.BytesIO())


# ---- importing ------------------------------------------------------------------------------
def test_an_import_without_a_server_and_an_update(client, folder):
    w, said = watcher(folder)
    assert w.run(once=True) and any("server is not running" in x for x in said) and said[-1] == "Version 1 of shop is ready."
    repo = client.get(f"/api/repositories/{w.repo_id}").json()
    assert repo["source"] == "local" and {f["path"] for f in client.get(f"/api/repositories/{w.repo_id}/tree").json()["files"]} == {"app.py", "db.py"}
    again, said = watcher(folder)
    assert again.repo_id == w.repo_id and again.run(once=True) and said == ["shop is up to date."]
    write(folder, {"db.py": "def load():\n    return 2\n"})
    third, said = watcher(folder)
    assert third.run(once=True) and said[-1] == "Version 2 of shop is ready." and version(client, w.repo_id) == 2


@needs_git
def test_history_is_sent_and_is_a_reason_for_a_version(client, folder):
    folder = folder.rename(folder.with_name("with-git"))
    w, _ = watcher(folder)
    assert w.run(once=True) and not client.get(f"/api/repositories/{w.repo_id}/history").json()["available"]
    repository(folder)
    w, _ = watcher(folder)
    assert w.run(once=True) and version(client, w.repo_id) == 2
    r = client.get(f"/api/repositories/{w.repo_id}/history").json()
    assert r["available"] and [f["path"] for f in r["files"]] == ["app.py", "db.py"] and r["files"][0]["people"][0]["name"] == "Ada"
    w, said = watcher(folder)
    assert w.run(once=True) and said == ["with-git is up to date."]


def test_a_change_waits_for_a_quiet_moment(client, folder, fast, monkeypatch):
    folder = folder.rename(folder.with_name("quiet"))
    w, said = watcher(folder)
    assert w.once() and w.settled() is None
    edits = iter(["x = 1\n", "x = 12\n", "x = 123\n"])
    real, states = time.sleep, []

    def editing(seconds: float) -> None:
        states.append(seconds)
        if (text := next(edits, None)) is not None:
            write(folder, {"db.py": text})
        real(0.01)

    write(folder, {"db.py": "x = 0\n#\n"})
    monkeypatch.setattr(watch.time, "sleep", editing)
    files = w.settled()
    assert states == [watch.QUIET] * 4 and files["db.py"][1] == len("x = 123\n")  # three more edits, then one quiet look
    monkeypatch.setattr(watch.time, "sleep", real)
    assert w.once(files) and version(client, w.repo_id) == 2 and w.settled() is None


def test_it_watches_until_it_is_stopped(client, folder, fast):
    folder = folder.rename(folder.with_name("watched"))
    w, said = watcher(folder)

    def tell(text: str) -> None:
        said.append(text)
        if text.startswith("Watching"):
            write(folder, {"db.py": "x = 77\n", "new.py": "y = 1\n"})
        if text.startswith("Version 2"):
            raise KeyboardInterrupt

    w.tell = tell
    with pytest.raises(KeyboardInterrupt):
        w.run()
    assert "2 files changed: db.py, new.py" in said and version(client, w.repo_id) == 2


def test_the_same_contents_make_no_version(client, folder):
    folder = folder.rename(folder.with_name("touched"))
    w, _ = watcher(folder)
    assert w.once()
    os.utime(folder / "db.py", (1, 1))
    assert w.folder.look() != w.seen and w.once() and version(client, w.repo_id) == 1


def test_accounts_and_names(client, new_client, folder):
    for email in ("nobody@example.com", ""):
        with pytest.raises(watch.Stopped, match="No account"):
            watcher(folder, email=email)
    other = import_zip(client, {"a.py": "x = 1\n"}, "taken")["id"]
    folder = folder.rename(folder.with_name("taken"))
    with pytest.raises(watch.Stopped, match="did not come from a folder"):
        watcher(folder)
    assert watcher(folder, "taken")[0].repo_id == other == watcher(folder, other)[0].repo_id
    new_client("watch-other@example.com")
    assert watcher(folder, other, "watch-other@example.com")[0].repo_id == ""  # somebody else's looks like none
    for bad in (folder / "app.py", Path.home(), Path(folder.anchor)):
        with pytest.raises(watch.Stopped):
            watcher(bad)


def test_the_limits_of_the_web_route_hold(client, folder, monkeypatch):
    w, said = watcher(folder.rename(folder.with_name("limits")))
    monkeypatch.setattr(get_settings(), "max_repositories", 0)
    monkeypatch.setattr(watch, "POLL", 0)
    assert not w.run(once=True) and "can hold 0 repositories" in said[-1]
    monkeypatch.undo()
    monkeypatch.setattr("repoclew.api.repositories.hit", lambda *a: (_ for _ in ()).throw(watch.HTTPException(429, "Too many requests.", headers={"Retry-After": "7"})))
    assert not w.run(once=True) and said[-1] == "Too many requests."


def test_a_running_server_does_the_work(client, folder, monkeypatch):
    from repoclew import logs

    folder = folder.rename(folder.with_name("served"))
    w, said = watcher(folder)
    logs.touch_heartbeat()
    monkeypatch.setattr(watch.time, "sleep", lambda _: drain())  # the worker of the server
    monkeypatch.setattr(w, "_run_here", lambda job: pytest.fail("The server should do it"))
    assert w.run(once=True) and "Waiting for the server to import it." in said and said[-1] == "Version 1 of served is ready."
    logs.heartbeat_file().unlink()


def test_an_import_that_a_stopped_server_left_is_finished(client, folder):
    folder = folder.rename(folder.with_name("left"))
    w, _ = watcher(folder)
    assert w.once()
    write(folder, {"db.py": "x = 5\n"})
    w.bring(w.folder.look())  # queued, and nobody is there
    write(folder, {"db.py": "x = 6\n"})
    w, said = watcher(folder)
    assert w.run(once=True) and said[-1] == "Version 3 of left is ready."


def test_a_removed_repository_ends_it(client, folder):
    w, _ = watcher(folder.rename(folder.with_name("removed")))
    assert w.once()
    assert client.delete(f"/api/repositories/{w.repo_id}").status_code == 204
    write(w.root, {"db.py": "x = 9\n"})
    with pytest.raises(watch.Stopped, match="was removed"):
        w.once()


def test_ctrl_c_gives_the_import_back(client, folder, monkeypatch, capsys):
    from repoclew.db import session_scope
    from repoclew.models import Job

    folder = folder.rename(folder.with_name("stopped"))
    seen = []

    def interrupted(lease, report) -> None:  # noqa: ANN001
        seen.append(lease.job_id)
        raise KeyboardInterrupt

    monkeypatch.setattr("repoclew.worker.run_index", interrupted)
    assert watch.main(folder, OWNER, once=True) == 0
    assert capsys.readouterr().out.splitlines()[-1].endswith("Stopped.")
    with session_scope() as db:
        assert (db.get(Job, seen[0]).status, db.get(Job, seen[0]).attempts) == ("queued", 0)
    monkeypatch.undo()
    drain()


def test_names_of_files_cannot_draw_on_the_terminal(capsys):
    watch._tell("a\x1b[2Jb\nc\u202ed")
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "\x1b" not in out and "\u202e" not in out and out.rstrip().endswith("a?[2Jb?c?d")


def test_the_real_command(client, folder):
    folder = folder.rename(folder.with_name("command"))
    call = [sys.executable, "-m", "repoclew", "watch", str(folder), "--account", OWNER, "--once"]
    done = subprocess.run(call, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=folder, check=False)
    assert done.returncode == 0 and done.stdout.splitlines()[-1].endswith("Version 1 of command is ready."), done.stdout + done.stderr[-2000:]
    wrong = subprocess.run([*call[:-2], "nobody@example.com", "--once"], capture_output=True, text=True, timeout=120, check=False)
    assert wrong.returncode == 1 and "No account has that email" in wrong.stdout and "Traceback" not in wrong.stderr
