"""Git history: what is kept of the text, how paths and people are followed, and what a version answers."""

from __future__ import annotations

import io
import json
import time

import pytest
from conftest import drain, zip_bytes

from codescope.services import history as H

DAY = 86_400
NOW = 1_700_000_000
ADA, BOB = ("Ada Lovelace", "ada@example.com"), ("Bob", "bob@example.com")
FILES = {"src/app.py": "from src.db import load\n\n\ndef main():\n    return load()\n", "src/db.py": "def load():\n    return 1\n", "src/notes.txt": "a\n", "docs/guide.md": "# Guide\n", "ä ö.py": "x = 1\n"}


def commit(n: int, who: tuple[str, str], days: float, *files: str) -> str:
    """One commit as Git writes it. ``files`` are paths, or complete lines with tabs."""
    lines = "".join((f if "\t" in f else f"3\t1\t{f}") + "\n" for f in files)
    return f"\x01{n:040x}\x1f{int(NOW - days * DAY)}\x1f{who[0]}\x1f{who[1]}\n\n{lines}"


def parsed(*commits: str) -> H.History:
    return H.read(H.receive(io.BytesIO("".join(commits).encode())))


def touched(h: H.History) -> list[tuple[int, str, int]]:
    return [(c, h.paths[p], n) for c, p, n in zip(h.commit.tolist(), h.path.tolist(), h.changed.tolist(), strict=True)]


def send(client, files: dict, log: str | bytes | None, repo: str = "") -> dict:
    parts = {"file": ("r.zip", zip_bytes(files))} | ({"history": ("history.txt", log if isinstance(log, bytes) else log.encode())} if log is not None else {})
    if repo:
        r = client.post(f"/api/repositories/{repo}/update", files=parts)
    else:
        project = client.post("/api/projects", json={"name": "history"}).json()["id"]
        r = client.post(f"/api/projects/{project}/repositories/upload", files=parts, data={"name": "r"})
    assert r.status_code in (201, 202), r.text
    drain()
    return client.get(f"/api/repositories/{repo or r.json()['id']}").json()


def ask(client, rid: str, path: str = "") -> dict:
    r = client.get(f"/api/repositories/{rid}/history", params={"path": path})
    assert r.status_code == 200, r.text
    return r.json()


# ---- text ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw,expected", [
    ("a/b.py", ("a/b.py", "a/b.py")), ("a/{b => c}/d.py", ("a/b/d.py", "a/c/d.py")), ("a/{ => b}/c.py", ("a/c.py", "a/b/c.py")), ("a/{b => }/c.py", ("a/b/c.py", "a/c.py")),
    ("{old => new}/x.py", ("old/x.py", "new/x.py")), ("src/{a.py => b.py}", ("src/a.py", "src/b.py")), ("a.py => lib/b.py", ("a.py", "lib/b.py")),
    ('"\\303\\244 \\303\\266.py"', ("ä ö.py", "ä ö.py")), ('"\\303\\274.py" => plain.py', ("ü.py", "plain.py")), ('plain.py => "\\303\\274.py"', ("plain.py", "ü.py")), ('"a\\"b\\\\c\\t.py" => "d\\n.py"', ('a"b\\c\t.py', "d\n.py")),
    ("odd } => { name", ("odd }", "{ name")), ('"never closed => x', ('"never closed => x', '"never closed => x'))])
def test_paths_and_renames(raw, expected):
    assert H.names(raw) == expected


def test_a_rename_is_followed_back_to_the_path_of_today():
    h = parsed(commit(1, ADA, 0, "0\t0\tlib/{b.py => c.py}"), commit(2, ADA, 1, "2\t0\tlib/b.py"), commit(3, ADA, 2, "0\t0\ta.py => lib/b.py"), commit(4, ADA, 3, "5\t1\ta.py"),
               commit(5, ADA, 4, "7\t0\tlib/c.py"))  # an older file that only had the same path
    assert touched(h) == [(0, "lib/c.py", 0), (1, "lib/c.py", 2), (2, "lib/c.py", 0), (3, "lib/c.py", 6)]


def test_two_files_can_swap_their_names():
    h = parsed(commit(1, ADA, 0, "0\t0\ta.py => b.py", "0\t0\tb.py => a.py"), commit(2, ADA, 1, "1\t0\ta.py", "2\t0\tb.py"))
    assert touched(h)[2:] == [(1, "b.py", 1), (1, "a.py", 2)]


def test_binary_files_have_no_lines_and_people_are_their_address():
    h = parsed(commit(1, ("A. Lovelace", "ADA@example.com"), 0, "-\t-\tlogo.png"), commit(2, ADA, 1, "x.py"), commit(3, ADA, 2, "x.py"), commit(4, BOB, 3, "x.py"))
    assert touched(h)[0] == (0, "logo.png", 0) and h.people == ["Ada Lovelace", "Bob"] and h.person.tolist() == [0, 0, 0, 1]


def test_addresses_are_not_kept_and_names_are_plain_text():
    raw = commit(1, ("eve@example.com", "eve@example.com"), 0, "x.py") + commit(2, ("A\u202eb\x07  c", "s@example.com"), 1, "x.py") + commit(3, ("", "n@example.com"), 1, "x.py")
    kept = H.receive(io.BytesIO(raw.encode())).read().decode()
    assert "@" not in kept and "example.com" not in kept
    assert parsed(raw).people == ["eve", "A b c", "Unknown name"]


def test_only_lines_of_the_command_are_kept():
    kept = H.receive(io.BytesIO(("password=1\n" + commit(1, ADA, 0, "x.py") + "gpg: signature\n1 2 x\n" + "9" * 20 + "\t1\ty.py\n" + "1\t1\t" + "z" * 20_000 + "\n4\t0\tlast.py\n").encode())).read().decode()
    assert kept.splitlines()[1:] == ["3\t1\tx.py", "4\t0\tlast.py"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig"])
def test_what_powershell_writes_is_read(encoding):
    h = H.read(H.receive(io.BytesIO(commit(1, ("Zoë", "z@example.com"), 0, "x.py").replace("\n", "\r\n").encode(encoding))))
    assert h.people == ["Zoë"] and touched(h) == [(0, "x.py", 4)]


@pytest.mark.parametrize("text", [b"", b"hello\n", b"\x01nothing\n", b"3\t1\tx.py\n", bytes(range(256)) * 50])
def test_other_text_is_refused(text):
    with pytest.raises(H.NotAHistory):
        H.receive(io.BytesIO(text))


def test_limits_are_kept_and_said(monkeypatch):
    many = parsed(commit(1, ADA, 0, *(f"f{i}.py" for i in range(700)), "0\t0\told.py => new.py"), commit(2, ADA, 1, "old.py"))
    assert len(many.commit) == H.MAX_PER_COMMIT + 1 and many.size.tolist() == [701, 1] and any("more than 500 files" in x for x in many.limits)
    assert touched(many)[-1][1] == "new.py"  # a rename beyond the limit is still followed
    monkeypatch.setattr(H, "MAX_COMMITS", 2)
    h = parsed(*(commit(i, ADA, i, "x.py") for i in range(5)))
    assert len(h.at) == 2 and any("newest 2 commits" in x for x in h.limits)


def test_hostile_text_does_not_take_long():
    lines = ["1\t1\t" + "/{" * 3900 + " => x", '1\t1\t"' + "\\" * 7000, "1\t1\t" + " => " * 1900, "\x01" + "a" * 40 + "\x1f1\x1f" + "a" * 7000 + "@\x1fx"]
    began = time.monotonic()
    H.read(H.receive(io.BytesIO((commit(1, ADA, 0) + "\n".join(lines * 500)).encode())))
    assert time.monotonic() - began < 8  # squares of these lengths would take minutes


def test_a_wrong_clock_does_not_make_everything_old():
    h = parsed(commit(1, ADA, -40_000, "x.py"), commit(2, ADA, 5, "x.py"))
    assert h.at.tolist() == [NOW - 5 * DAY] * 2 and any("in the future" in x for x in h.limits)


def test_a_stored_history_comes_back_the_same():
    h = parsed(commit(1, ADA, 0, "x.py"), commit(2, BOB, 1, "0\t0\tw.py => x.py"))
    again = H.History.unpack(h.pack())
    assert touched(again) == touched(h) and (again.people, again.limits, again.paths) == (h.people, h.limits, h.paths)


# ---- answers ------------------------------------------------------------------------
LOG = "".join([
    *(commit(10 + i, ADA, i, "src/app.py", "src/db.py") for i in range(5)), commit(20, BOB, 6, "src/app.py", "40\t0\tdocs/guide.md"), commit(21, ADA, 7, "gone.py", "src/app.py"),
    *(commit(30 + i, ADA, 300 + i, "src/notes.txt", "docs/guide.md") for i in range(4)), commit(40, BOB, 400, '1\t0\t"\\303\\244 \\303\\266.py"')])


@pytest.fixture(scope="module")
def repo(client):
    return send(client, FILES, LOG)["id"]


def test_the_answer_has_the_shape_of_the_contract(client, repo):
    r = ask(client, repo)
    assert (r["available"], r["commits"], r["people"], r["from"], r["to"]) == (True, 12, 2, H.day(NOW - 400 * DAY), H.day(NOW))
    files = {f["path"]: f for f in r["files"]}
    assert set(files) == {"src/app.py", "src/db.py", "src/notes.txt", "docs/guide.md", "ä ö.py"}  # gone.py is not in this version
    app = files["src/app.py"]
    assert (app["commits"], app["recent"], app["changed"], app["last"], app["single"]) == (7, 7, 28, H.day(NOW), True)
    assert app["people"] == [{"name": "Ada Lovelace", "share": round(24 / 28, 4), "commits": 6, "last": H.day(NOW)}, {"name": "Bob", "share": round(4 / 28, 4), "commits": 1, "last": H.day(NOW - 6 * DAY)}]
    assert not files["docs/guide.md"]["single"] and files["docs/guide.md"]["people"][0]["name"] == "Bob"
    folders = {f["path"]: f for f in r["folders"]}
    assert set(folders) == {"src", "docs"} and folders["src"]["commits"] == 11 and folders["src"]["single"] and set(folders["src"]["people"][0]) == {"name", "share"}
    assert any("not who wrote the lines that exist today" in x for x in r["limits"]) and "example.com" not in json.dumps(r)


def test_heat_follows_recent_work_and_says_why(client, repo):
    files = {f["path"]: f for f in ask(client, repo)["files"]}
    assert 0 < files["src/notes.txt"]["heat"] < files["src/db.py"]["heat"] < files["src/app.py"]["heat"] <= 1
    assert files["src/notes.txt"]["recent"] == 0 and files["src/notes.txt"]["why"].startswith(f"No change in the 180 days before {H.day(NOW)}")
    assert files["src/app.py"]["why"].startswith("7 of its 7 commits are from the 180 days before")
    assert H._heat(3, 900) > H._heat(3, 10) and H._heat(1e9, 10**9) <= 1  # NOW is years ago: recent is counted from the newest commit


def test_files_that_change_together(client, repo):
    pairs = {(p["a"], p["b"]): p for p in ask(client, repo)["together"]}
    assert pairs[("src/app.py", "src/db.py")] == {"a": "src/app.py", "b": "src/db.py", "times": 5, "share": 1.0, "linked": True}
    assert pairs[("docs/guide.md", "src/notes.txt")]["linked"] is False and len(pairs) == 2


def test_too_few_or_too_wide_commits_say_nothing_about_a_pair():
    def found(*commits: str) -> list:
        h = parsed(*commits)
        file, number, _ = H._touches(h, {p: i for i, p in enumerate(sorted(h.paths))})
        return H._together(h, file, number)[0]

    wide = [f"w{i}.py" for i in range(200)]
    assert len(found(*(commit(i, ADA, i, "a.py", "b.py") for i in range(4)))) == 1 and not found(*(commit(i, ADA, i, "a.py", "b.py") for i in range(3)))
    assert not found(*(commit(i, ADA, i, "a.py", "b.py", *wide) for i in range(6)))  # 202 files
    assert not found(*(commit(i, ADA, i, "a.py", "b.py") for i in range(4)), *(commit(50 + i, ADA, i, f) for i in range(5) for f in ("a.py", "b.py")))  # 4 of 9


def test_a_path_limits_the_answer(client, repo):
    r = ask(client, repo, "src")
    assert {f["path"] for f in r["files"]} == {"src/app.py", "src/db.py", "src/notes.txt"} and [f["path"] for f in r["folders"]] == ["src"] and r["commits"] == 12
    assert [f["path"] for f in ask(client, repo, "src/db.py")["files"]] == ["src/db.py"] and ask(client, repo, "src/d")["files"] == [] and ask(client, repo, "../..")["files"] == []


def test_a_change_on_another_branch_after_the_rename_counts(client):
    log = commit(1, ADA, 0, "old.py") + commit(2, ADA, 1, "0\t0\told.py => new.py") + commit(3, ADA, 2, "old.py")
    r = ask(client, send(client, {"new.py": "x = 1\n"}, log)["id"])
    assert [(f["path"], f["commits"]) for f in r["files"]] == [("new.py", 3)]


def test_a_version_keeps_the_history_of_the_one_before(client):
    rid = send(client, FILES, LOG)["id"]
    before = ask(client, rid)
    assert send(client, FILES | {"src/db.py": "def load():\n    return 2\n"}, None, rid)["version"]["number"] == 2
    assert ask(client, rid) == before
    send(client, FILES, commit(1, BOB, 0, "src/db.py"), rid)
    assert [f["path"] for f in ask(client, rid)["files"]] == ["src/db.py"]


def test_answers_are_made_during_the_import(client, monkeypatch):
    from codescope.db import session_scope
    from codescope.models import Repository
    from codescope.storage import get_storage

    rid = send(client, FILES, LOG)["id"]
    real, built = H._build, []
    monkeypatch.setattr(H, "_build", lambda g: built.append(1) or real(g))
    whole, part = ask(client, rid), ask(client, rid, "src")
    assert whole["files"] and part["files"] and not built
    with session_scope() as db:
        version = db.get(Repository, rid).current_version_id
    for k in H.keys(rid, version)[1:]:  # as after a change of the layout
        get_storage().delete(k)
    H._views._items.clear()
    assert (ask(client, rid), ask(client, rid, "src")) == (whole, part) and len(built) == 1


def test_without_a_history(client, new_client, repo):
    rid = send(client, {"a.py": "x = 1\n"}, None)["id"]
    r = ask(client, rid)
    assert r["available"] is False and r["files"] == [] and r["limits"]
    stranger = new_client("history-stranger@example.com")
    assert [stranger.get(f"/api/repositories/{x}/history").status_code for x in (repo, "0" * 32)] == [404, 404]
    assert new_client().get(f"/api/repositories/{repo}/history").status_code == 401


def test_a_history_of_another_repository_is_pointed_out(client):
    r = ask(client, send(client, {"a.py": "x = 1\n"}, commit(1, ADA, 0, "somewhere/else.py"))["id"])
    assert r["available"] and not r["files"] and any("may belong to another repository" in x for x in r["limits"])


def test_uploads_are_checked_and_leave_nothing_behind(client, monkeypatch):
    from codescope.storage import get_storage

    project = client.post("/api/projects", json={"name": "bad"}).json()["id"]

    def post(data: bytes) -> int:
        return client.post(f"/api/projects/{project}/repositories/upload", files={"file": ("r.zip", zip_bytes(FILES)), "history": ("h.txt", data)}).status_code

    before = {k for k, _ in get_storage().list()}
    assert post(b"PK not a history") == 415
    monkeypatch.setattr(H, "MAX_BYTES", 100)
    assert post(LOG.encode()) == 413
    assert {k for k, _ in get_storage().list()} == before and client.get(f"/api/projects/{project}").json()["repositories"] == []
    monkeypatch.undo()
    assert post(LOG.encode()) == 201
    waiting = next(k for k, _ in get_storage().list() if k.endswith(".log"))
    assert b"example.com" not in get_storage().get(waiting)  # not even while it waits for the worker
    drain()
    assert not [k for k, _ in get_storage().list() if k.endswith(".log")]


def test_a_damaged_history_does_not_stop_anything(client, repo, monkeypatch):
    from codescope.db import session_scope
    from codescope.models import Repository
    from codescope.storage import get_storage

    rid = send(client, FILES, LOG)["id"]
    with session_scope() as db:
        version = db.get(Repository, rid).current_version_id
    for data in (b"nonsense", b"PK\x03\x04broken", b""):
        for k in H.keys(rid, version):
            get_storage().put(k, data)
        H._views._items.clear()
        assert ask(client, rid)["available"] is False
    get_storage().delete(H.keys(rid, version)[1])
    monkeypatch.setattr(H, "read", lambda fh: 1 / 0)
    assert send(client, FILES, LOG, rid)["job"]["status"] == "done"


def test_old_versions_take_their_history_with_them(client):
    from codescope.storage import get_storage

    rid = send(client, FILES, LOG)["id"]
    for i in range(4):
        send(client, FILES | {"src/db.py": f"x = {i}\n"}, None, rid)
    assert len([k for k, _ in get_storage().list() if k.startswith(rid) and k.endswith("history.npz")]) == 3  # keep_versions


def test_a_large_repository_answers_quickly():
    files = [f"src/c{i // 12}/f{i % 12}.py" for i in range(30_000)]
    text = "".join(commit(i, (f"P{i % 900}", f"p{i % 900}@example.com"), i / 10, *(files[(i * 7 + k * k) % 30_000] for k in range(10))) for i in range(12_000))
    h = parsed(text)
    table = [(i, p, 300) for i, p in enumerate(sorted(files))]
    began = time.monotonic()
    at = H._touches(h, {p: i for i, p, _ in table})
    rows = H._file_rows(h, table, *at)
    folders = H._folder_rows(h, table, rows, *at)
    H._together(h, at[0], at[1])
    assert len(rows) > 25_000 and len(folders) > 2000 and time.monotonic() - began < 6  # about one second on a quiet machine


def test_the_command_in_the_code_is_the_one_in_the_contract():
    from pathlib import Path

    assert "git " + " ".join(H.GIT_LOG) in (Path(__file__).resolve().parents[2] / "AGENTS.md").read_text("utf-8")
