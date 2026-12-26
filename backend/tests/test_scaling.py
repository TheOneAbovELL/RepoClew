"""Large repositories: updates that write only what changed, imports that continue after a crash, and early reading."""

from __future__ import annotations

import random
import threading
import time
from collections import Counter

import pytest
from conftest import SAMPLE, drain, folder, import_zip, zip_bytes
from sqlalchemy import event, func, select
from sqlalchemy import update as change

from codescope import worker
from codescope.config import get_settings
from codescope.db import get_engine, session_scope
from codescope.intel.linking import LinkState
from codescope.intel.model import CallRef, ParsedFile
from codescope.intel.parsing import parse_source
from codescope.models import (
    NOT_ANALYSED,
    Endpoint,
    File,
    Job,
    Relationship,
    RepositoryVersion,
    Symbol,
)
from codescope.services import indexer, parsed, rows
from codescope.services.classify import classify, coverage
from codescope.storage import get_storage


@pytest.fixture(autouse=True)
def no_limits(env, monkeypatch):
    monkeypatch.setattr("codescope.api.repositories.hit", lambda *_: None)
    monkeypatch.setattr(get_settings(), "max_projects", 1000)
    monkeypatch.setattr(get_settings(), "max_repositories", 1000)


def contents(version_id: str) -> dict[str, Counter]:
    """Everything the index says, with names instead of ids, so that two versions can be compared."""
    with session_scope() as db:
        files = {f.id: f for f in db.scalars(select(File).where(File.version_id == version_id))}
        symbols = {s.id: s for s in db.scalars(select(Symbol).where(Symbol.version_id == version_id))}
        place = {}
        for f in files.values():
            mine = sorted(s.id for s in symbols.values() if s.file_id == f.id)
            place |= {sid: (f.path, i) for i, sid in enumerate(mine)}
        plain = lambda x, *drop: repr({c.name: getattr(x, c.name) for c in x.__table__.columns if c.name not in ("id", "version_id", *drop)})  # noqa: E731
        packs = ("pack", "pack_offset", "pack_length", "parse_pack", "parse_offset", "parse_length")
        version = db.get(RepositoryVersion, version_id)
        return {
            "files": Counter(plain(f, *packs) + str(bool(f.pack)) + str(bool(f.parse_pack)) for f in files.values()),
            "symbols": Counter((place[s.id], place.get(s.parent_id), plain(s, "file_id", "parent_id")) for s in symbols.values()),
            "relationships": Counter((files[r.src_file_id].path, files[r.dst_file_id].path, place.get(r.src_symbol_id), place.get(r.dst_symbol_id), r.src_symbol_id is None, r.dst_symbol_id is None, plain(r, "src_file_id", "dst_file_id", "src_symbol_id", "dst_symbol_id"))
                                     for r in db.scalars(select(Relationship).where(Relationship.version_id == version_id))),
            "endpoints": Counter((files[e.file_id].path, place.get(e.symbol_id), plain(e, "file_id", "symbol_id")) for e in db.scalars(select(Endpoint).where(Endpoint.version_id == version_id))),
            "overview": Counter([repr(sorted(version.overview.items()))]), "hash": Counter([version.content_hash]),
        }


def update(client, repo: str, files: dict) -> dict:
    assert client.post(f"/api/repositories/{repo}/update", files={"file": ("x.zip", zip_bytes(files))}).status_code == 202
    drain()
    out = client.get(f"/api/repositories/{repo}").json()
    assert out["job"]["status"] == "done", out["job"]
    return out


def same_index(a: str, b: str) -> None:
    one, two = contents(a), contents(b)
    for part in one:
        assert one[part] == two[part], (part, list((one[part] - two[part]).items())[:3], list((two[part] - one[part]).items())[:3])


# ---- updates -------------------------------------------------------------------------
plain_link = indexer._link


def telling_changes(monkeypatch) -> None:
    """Linking that names the files whose relationships differ from those of the import before, found by comparison."""
    real, last = indexer._link, {}

    def link(parsed_files, texts, prior, index=None):
        linked = real(parsed_files, texts, None, index)
        now: dict[str, list] = {p: [] for p in parsed_files}
        for e in linked.edges:
            now[e.src_file].append(e)
        linked.changed = {p for p in now.keys() | last.keys() if now.get(p) != last.get(p)}
        last.clear()
        last.update(now)
        return linked

    monkeypatch.setattr(indexer, "_link", link)


@pytest.mark.parametrize("told", [False, True])
def test_an_update_gives_the_same_index_as_a_fresh_import(client, monkeypatch, told):
    files = {k: v for k, v in folder(SAMPLE).items()}
    if told:
        telling_changes(monkeypatch)
    repo = import_zip(client, files, "shop")["id"]
    python = [p for p in files if p.endswith(".py") and files[p].strip()]
    dice = random.Random(7)
    for step in range(9):
        path = dice.choice(python)
        if step % 4 == 0:  # every symbol after the new one gets another position, and others refer to them
            files[path] = b"def added_%d():\n    return 1\n\n\n" % step + files[path]
        elif step % 4 == 1:
            files[f"extra/new_{step}.py"] = b"from backend.app import models\n\n\ndef fresh():\n    return models\n"
        elif step % 4 == 2:
            files.pop(path)
            python.remove(path)
        else:
            files[path + ".moved.py"] = files.pop(path)
            python.remove(path)
        now = update(client, repo, files)
        stats = now["version"]["stats"]
        assert stats["symbols_copied"] > 0, "nothing was reused"
        if told:
            assert stats["relationships_written"] < stats["relationships"]
        with monkeypatch.context() as m:
            m.setattr(indexer, "_link", plain_link)
            fresh = import_zip(client, files, "shop")["version"]["id"]
        same_index(now["version"]["id"], fresh)


def test_a_changed_export_reaches_its_importers(client):
    files = {"a.py": "def helper():\n    return 1\n", "b.py": "from a import helper\n\n\ndef use():\n    return helper()\n", **{f"other{i}.py": f"def o{i}():\n    return {i}\n" for i in range(4)}}
    repo = import_zip(client, files, "exports")["id"]
    targets = lambda v: {x for x in contents(v)["relationships"] if x[0] == "b.py" and "calls" in x[-1]}  # noqa: E731
    first = client.get(f"/api/repositories/{repo}").json()["version"]["id"]
    assert [x[3] for x in targets(first)] == [("a.py", 0)]
    moved = update(client, repo, files | {"a.py": "def before():\n    return 0\n\n\ndef helper():\n    return 1\n"})["version"]["id"]
    assert [x[3] for x in targets(moved)] == [("a.py", 1)]
    assert not targets(update(client, repo, files | {"a.py": "def other():\n    return 1\n"})["version"]["id"])


def test_unchanged_files_are_not_parsed_or_written_again(client, monkeypatch):
    files = {f"m{i}.py": f"import m{i - 1}\n\n\ndef f{i}():\n    return m{i - 1}.f{i - 1}()\n" if i else "def f0():\n    return 0\n" for i in range(30)}
    repo = import_zip(client, files, "few")["id"]
    seen, real = [], indexer.get_pool

    class Spy:
        def map(self, fn, tasks, *a, **kw):
            tasks = list(tasks)
            seen.extend(t.args[1] for t in tasks)
            return real().map(fn, iter(tasks), *a, **kw)

    monkeypatch.setattr(indexer, "get_pool", Spy)
    inserted = Counter()

    def count(_conn, _cur, statement, parameters, _ctx, many) -> None:
        if statement.lower().startswith("insert into ") and "select" not in statement.lower():
            inserted[statement.split()[2]] += len(parameters) if many else 1

    event.listen(get_engine(), "before_cursor_execute", count)
    try:
        now = update(client, repo, files | {"m29.py": files["m29.py"] + "\n\ndef last():\n    return 1\n"})
    finally:
        event.remove(get_engine(), "before_cursor_execute", count)
    assert len(seen) == 1 and b"def last" in seen[0]
    assert now["version"]["stats"]["symbols_copied"] == 29 and inserted["symbols"] <= 2


def test_equal_contents_in_different_places(client, caplog):
    """The same bytes are settings here and test data there. Each place keeps its own answer over updates."""
    text = '{"name": "x", "version": 1}\n'
    files = {"a/config.json": text, "tests/fixtures/config.json": text, "b/config.json": text, "vendor/x/m.py": "def f():\n    return g()\n", "m.py": "def f():\n    return g()\n"}
    repo = import_zip(client, files, "twins")
    for n in range(2):
        files[f"new{n}.py"] = "x = 1\n"
        now = update(client, repo["id"], files)["version"]
        assert now["stats"]["symbols_copied"] > 0
        same_index(now["id"], import_zip(client, files, "twins")["version"]["id"])
    files["fixtures/config.json"] = files.pop("b/config.json")
    files["config.json"] = files.pop("tests/fixtures/config.json")
    same_index(update(client, repo["id"], files)["version"]["id"], import_zip(client, files, "twins")["version"]["id"])
    assert "do not fit" not in caplog.text


def test_ids_do_not_grow_without_end(client):
    files = {f"m{i}.py": f"def f{i}():\n    return 0\n" for i in range(6)}
    repo = import_zip(client, files, "gaps")["id"]
    for i in range(24):
        files[f"m{i % 6}.py"] = f"def f{i}():\n    return {i}\n"
        version = update(client, repo, files)["version"]["id"]
    with session_scope() as db:
        assert rows.span(db, File, version)[1] <= 4 * len(files) + 1
    same_index(version, import_zip(client, files, "gaps")["version"]["id"])


def test_two_imports_never_get_the_same_ids(env):
    with session_scope() as db:
        a = rows.reserve(db, Symbol, 100)
    with session_scope() as db:
        assert rows.reserve(db, Symbol, 1) >= a + 100


def stored_state(repo: str, version: str):
    return get_storage().root / repo / version / "links.state"


@pytest.mark.parametrize("damage", ["changed", "swapped", "truncated", "missing", "none"])
def test_saved_links_are_used_only_when_this_installation_wrote_them(client, monkeypatch, caplog, damage):
    """They are unmarshalled, and crafted bytes could crash Python."""
    files = {f"m{i}.py": f"import m{i - 1}\n\n\ndef f{i}():\n    return m{i - 1}.f{i - 1}()\n" if i else "def f0():\n    return 0\n" for i in range(8)}
    repo = import_zip(client, files, "sealed")
    state = stored_state(repo["id"], repo["version"]["id"])
    good = state.read_bytes()
    if damage == "changed":
        state.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
    elif damage == "swapped":  # written by this installation, but for another version
        twin = import_zip(client, files, "sealed")
        state.write_bytes(stored_state(twin["id"], twin["version"]["id"]).read_bytes())
    elif damage == "truncated":
        state.write_bytes(good[:20])
    elif damage == "missing":
        state.unlink()
    given, real = [], LinkState.load
    monkeypatch.setattr(LinkState, "load", lambda blob: given.append(blob) or real(blob))
    files["m7.py"] += "\n\ndef more():\n    return f7()\n"
    now = update(client, repo["id"], files)
    assert len(given) == (damage == "none")
    assert ("linked again" in caplog.text) == (damage in ("changed", "swapped", "truncated"))
    assert (now["version"]["stats"]["relationships_written"] < now["version"]["stats"]["relationships"]) == (damage == "none")
    assert not state.exists(), "only the newest version needs one"
    monkeypatch.undo()
    same_index(now["version"]["id"], import_zip(client, files, "sealed")["version"]["id"])


def test_a_damaged_parse_result_costs_one_file(client, monkeypatch):
    chunks, real = [], indexer.load

    def first_is_damaged(chunk: bytes):
        chunks.append(chunk)
        return real(chunk[:-5] if len(chunks) == 1 else chunk)

    monkeypatch.setattr(indexer, "load", first_is_damaged)
    repo = import_zip(client, {"a.py": "def a():\n    return b()\n", "b.py": "def b():\n    return 1\n"}, "damaged")
    tree = client.get(f"/api/repositories/{repo['id']}/tree").json()["files"]
    assert sorted(bool(f["note"].startswith(NOT_ANALYSED)) for f in tree) == [False, True]


# ---- checkpoints -----------------------------------------------------------------------
def start(client, files: dict, name: str) -> str:
    pid = client.post("/api/projects", json={"name": name}).json()["id"]
    return client.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", zip_bytes(files))}).json()["id"]


def give_back(job_id: str) -> None:
    worker._close(worker.lease_of(job_id), None)


@pytest.mark.parametrize("step", ["parse", "link", "store", "publish"])
def test_a_job_that_died_continues(client, monkeypatch, step):
    """The process ends in the middle of a step. The next attempt repeats nothing that was saved, and the result is the same."""
    files = folder(SAMPLE)
    repo = start(client, files, f"died-{step}")
    job_id = worker.claim("first")
    real, parsed_files = getattr(indexer._Import, step), []

    class Killed(BaseException):
        pass

    def dies(self) -> None:
        if step == "parse":
            monkeypatch.setattr(indexer, "CHECKPOINT_FILES", 5)
            handled = self.report

            def report(stage, progress, message):
                handled(stage, progress, message)
                if message.startswith("Parsed"):
                    raise Killed

            self.report = report
        real(self)
        raise Killed

    monkeypatch.setattr(indexer._Import, step, dies)
    with pytest.raises(Killed):
        worker._run(worker.lease_of(job_id))
    monkeypatch.setattr(indexer._Import, step, real)
    monkeypatch.setattr(indexer, "read_archive", lambda *_: pytest.fail("the archive was read again"))
    real_pool = indexer.get_pool

    class Spy:
        def map(self, fn, tasks, *a, **kw):
            for key, out in real_pool().map(fn, tasks, *a, **kw):
                parsed_files.append(key)
                yield key, out

    monkeypatch.setattr(indexer, "get_pool", Spy)
    if step == "publish":  # it was published, so there is nothing left to do
        assert client.get(f"/api/repositories/{repo}").json()["job"]["status"] == "done"
        return
    give_back(job_id)
    drain()
    monkeypatch.undo()
    got = client.get(f"/api/repositories/{repo}").json()
    assert got["job"]["status"] == "done", got["job"]
    assert len(parsed_files) < len(files) - 4 if step == "parse" else not parsed_files
    same_index(got["version"]["id"], import_zip(client, files, f"died-{step}")["version"]["id"])


def test_a_cancelled_import_starts_from_the_beginning(client, monkeypatch):
    files = folder(SAMPLE)
    repo = start(client, files, "stopped")
    real = indexer._Import.link

    def cancelled(self) -> None:
        assert client.post(f"/api/repositories/{repo}/cancel").status_code == 202
        real(self)
        self.store()

    monkeypatch.setattr(indexer._Import, "link", cancelled)
    drain()
    monkeypatch.undo()
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(File).join(RepositoryVersion).where(RepositoryVersion.repository_id == repo)) == 0
    assert client.get(f"/api/repositories/{repo}/status").json()["usable"] is False
    assert client.post(f"/api/repositories/{repo}/retry").status_code == 202
    drain()
    got = client.get(f"/api/repositories/{repo}").json()
    same_index(got["version"]["id"], import_zip(client, files, "stopped")["version"]["id"])


# ---- small imports beside large ones -------------------------------------------------------
class HoldsLarge(worker.Supervisor):
    """Runs jobs in this process. A large one lasts until it is told to end."""

    release, running, most = threading.Event(), [], 0

    def start(self) -> None:
        self.process = self

    def kill(self) -> None:
        self.process = None

    def run(self, lease) -> None:
        self.start()
        with session_scope() as db:
            size = db.get(Job, lease.job_id).size
        self.running.append(lease.job_id)
        HoldsLarge.most = max(self.most, len(self.running))
        if size > worker.SMALL:
            self.release.wait(60)
        worker.execute(lease.job_id)
        self.running.remove(lease.job_id)


def state(client, repo: str) -> str:
    return client.get(f"/api/repositories/{repo}/status").json()["job"]["status"]


def eventually(done, seconds: float = 30) -> bool:
    until = time.monotonic() + seconds
    while not done() and time.monotonic() < until:
        time.sleep(0.05)
    return done()


def test_a_small_import_does_not_wait_for_a_large_one(client, monkeypatch):
    drain()
    large, other = (start(client, {"a.py": "x = 1\n"}, "large") for _ in range(2))
    with session_scope() as db:
        db.execute(change(Job).where(Job.repository_id.in_([large, other])).values(size=worker.SMALL + 1))
    HoldsLarge.release.clear()
    monkeypatch.setattr(worker, "Supervisor", HoldsLarge)
    monkeypatch.setattr(worker, "SMALL_LANE_MEMORY", 0)
    monkeypatch.setattr(worker.housekeeping, "run_safely", lambda: None)
    stop = threading.Event()
    t = threading.Thread(target=worker.run, args=(stop, 0.05))
    t.start()
    try:
        assert eventually(lambda: state(client, large) == "running")
        small = start(client, {"a.py": "x = 1\n"}, "small")
        assert eventually(lambda: state(client, small) == "done")
        assert (state(client, large), state(client, other)) == ("running", "queued"), "never two large ones at once"
        HoldsLarge.release.set()
        assert eventually(lambda: state(client, other) == "done")
    finally:
        HoldsLarge.release.set()
        stop.set()
        t.join(30)
    assert not t.is_alive() and HoldsLarge.most == 2


def test_an_archive_of_unknown_size_counts_as_large(client):
    drain()
    repo = start(client, {"a.py": "x = 1\n"}, "unknown")
    with session_scope() as db:
        assert db.scalar(select(Job.size).where(Job.repository_id == repo)) > 100, "the size was recorded"
        db.execute(change(Job).where(Job.repository_id == repo).values(size=0))
    assert worker.claim("small", worker.SMALL) is None
    drain()
    assert state(client, repo) == "done"


# ---- early reading ------------------------------------------------------------------------
def test_status_says_when_files_can_be_read(client, monkeypatch):
    repo = start(client, folder(SAMPLE), "early")
    status = lambda: client.get(f"/api/repositories/{repo}/status").json()  # noqa: E731
    assert status()["usable"] is False
    seen = {}
    for step in ("read", "parse", "link", "store"):
        def wrapped(self, step=step, real=getattr(indexer._Import, step)) -> None:
            seen[step] = (status()["usable"], status()["ready"])
            real(self)

        monkeypatch.setattr(indexer._Import, step, wrapped)
    drain()
    assert seen == {"read": (False, False), "parse": (True, False), "link": (True, False), "store": (True, False)}
    assert (status()["usable"], status()["ready"]) == (True, True)


def test_only_files_can_be_read_before_the_links_are_ready(client, new_client, monkeypatch):
    files = folder(SAMPLE)
    repo, stranger = start(client, files, "reading"), new_client("early-stranger@example.com")
    b, path = f"/api/repositories/{repo}", "backend/app/main.py"
    assert path in files
    get = lambda p, c=client, **q: c.get(f"{b}{p}", params=q)  # noqa: E731
    reads = [("/tree", {}), ("/file", {"path": path}), ("/search", {"q": "import", "mode": "text"}), ("/search", {"q": "main", "mode": "files"})]
    prefix = "/api/repositories/{repo_id}"
    routes = [p.removeprefix(prefix) for p, methods in client.app.openapi()["paths"].items() if p.startswith(prefix + "/") and "get" in methods]
    own = {"/tree", "/file", "/search", "/status", "/versions", "/notes", "/conversations", "/conversations/{conversation_id}"}  # not about relationships
    real, ran = indexer._Import.publish, []

    def before(self) -> None:  # everything is written, but the version is not published
        for p, q in reads:
            r = get(p, **q)
            assert r.status_code == 200 and r.json()["complete"] is False, (p, r.text)
            assert get(p, stranger, **q).status_code == 404
        assert len(get("/tree").json()["files"]) == len(files)
        got = get("/file", path=path).json()
        assert got["content"].encode() == files[path] and got["symbols"] == [] and got["endpoints"] == []
        assert get("/search", q="import", mode="text").json()["text"]["files"]
        for mode in ("all", "symbols", "meaning"):
            assert get("/search", q="main", mode=mode).status_code == 404
        for p in routes:
            if p not in own:
                url = p.replace("{symbol_id}", "1").replace("{kind}", "overview").replace("{lesson_id}", "x")
                assert get(url, path=path, line=1, name="x", key=path, level="file", start=1, end=2, q="x", **{"from": 1, "to": 1}).status_code == 404, p
        ran.append(1)
        real(self)

    monkeypatch.setattr(indexer._Import, "publish", before)
    drain()
    assert ran and len(routes) > 12
    assert all(get(p, **q).json()["complete"] is True for p, q in reads)


@pytest.mark.parametrize("end", ["cancelled", "failed"])
def test_an_unfinished_version_does_not_linger(client, monkeypatch, end):
    repo = start(client, {"a.py": "x = 1\n"}, "linger")
    b = f"/api/repositories/{repo}"

    def stop(self) -> None:
        assert client.get(f"{b}/tree").status_code == 200
        if end == "failed":
            raise RuntimeError("no")
        client.post(f"{b}/cancel")
        self.store()

    monkeypatch.setattr(indexer._Import, "link", stop)
    drain()
    assert client.get(f"{b}/status").json()["usable"] is False
    assert client.get(f"{b}/tree").status_code == 404 and client.get(f"{b}/file", params={"path": "a.py"}).status_code == 404


# ---- database -------------------------------------------------------------------------------
def test_upgrading_a_database_with_data(client):
    """A database of the first release: same contents afterwards, and new imports do not reuse its ids."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    import codescope
    from codescope.__main__ import migrate

    files = folder(SAMPLE)
    repo = import_zip(client, files, "upgrade")
    version = repo["version"]["id"]
    before = contents(version)
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(codescope.__file__).parent / "migrations"))
    command.downgrade(cfg, "0001")
    with get_engine().connect() as c:
        assert not c.dialect.has_table(c, "id_blocks")
    migrate()
    assert contents(version) == before
    files["new.py"] = b"def new():\n    return 1\n"
    now = update(client, repo["id"], files)["version"]["id"]
    assert contents(version) == before, "the old version was not touched"
    same_index(now, import_zip(client, files, "upgrade")["version"]["id"])


def test_queries_about_one_symbol_do_not_read_the_whole_version(client):
    version = import_zip(client, folder(SAMPLE), "plans")["version"]["id"]
    ids = [1, 2, 3]
    wanted = {
        "ix_relationships_dst_symbol_id": select(Relationship).where(Relationship.version_id == version, Relationship.dst_symbol_id.in_(ids)).order_by(Relationship.confidence.desc()),
        "ix_relationships_src_symbol_id": select(Relationship).where(Relationship.version_id == version, Relationship.src_symbol_id.in_(ids), Relationship.kind.in_(("calls", "requests"))),
        "ix_symbols_parent_id": select(Symbol.id).where(Symbol.version_id == version, Symbol.parent_id.in_(ids)),
        "ix_symbols_version_name": select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == version, func.lower(Symbol.name) == "x"),
    }
    with get_engine().connect() as c:
        if c.dialect.name != "sqlite":
            pytest.skip("about SQLite's planner")
        for index, q in wanted.items():
            sql = str(q.compile(get_engine(), compile_kwargs={"literal_binds": True}))
            plan = " ".join(r[3] for r in c.exec_driver_sql("explain query plan " + sql))
            assert index in plan, (index, plan)


def test_the_tree_is_the_same_from_memory_and_without_compression(client, new_client):
    repo = import_zip(client, {"a.py": "x = 1\n", "ü.md": "# Größe\n"}, "tree")
    b = f"/api/repositories/{repo['id']}/tree"
    first, second, plain = client.get(b), client.get(b), client.get(b, headers={"Accept-Encoding": "identity"})
    assert first.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers
    assert first.json() == second.json() == plain.json() and [f["path"] for f in first.json()["files"]] == ["a.py", "ü.md"]
    assert new_client("tree-stranger@example.com").get(b).status_code == 404, "ownership comes before what is kept"
    client.post(f"/api/repositories/{repo['id']}/update", files={"file": ("x.zip", zip_bytes({"b.py": "x = 1\n"}))})
    drain()
    assert [f["path"] for f in client.get(b).json()["files"]] == ["b.py"]


# ---- archives ---------------------------------------------------------------------------------
def test_one_very_regular_file_is_not_a_bomb(client):
    """Visual Studio Code has such a file, and was refused."""
    dull = "0123456789" * 200_000
    repo = import_zip(client, {"table.txt": dull, "noise.txt": random.Random(1).randbytes(300_000).hex(), "a.py": "x = 1\n"}, "regular")
    assert client.get(f"/api/repositories/{repo['id']}/file", params={"path": "table.txt"}).json()["size"] == len(dull)
    refused = import_zip(client, {f"{i}.txt": dull for i in range(4)} | {"a.py": random.Random(1).randbytes(20_000).hex()}, "bomb", expect="failed")
    assert "bomb" in refused["job"]["error"]


# ---- memory ---------------------------------------------------------------------------------
def test_stored_parse_results_are_complete():
    for path, data in folder(SAMPLE).items():
        lang = {"py": "python", "tsx": "tsx", "ts": "typescript", "sql": "sql", "md": "markdown", "json": "json", "toml": "toml", "yml": "yaml"}.get(path.rsplit(".", 1)[-1])
        if lang:
            pf = parse_source(lang, data)
            back = parsed.load(parsed.dump(pf))
            assert back.to_dict() == pf.to_dict() and back.calls == pf.calls and back.symbols == pf.symbols
    back = parsed.StoredFile("python")
    assert back.calls == [] and isinstance(back, ParsedFile)
    back.calls = [CallRef("f", 3, args=["a"]), CallRef("g", 4, caller=0)]
    assert back.calls == [CallRef("f", 3, args=["a"]), CallRef("g", 4, caller=0)]


def test_fewer_processes_when_memory_is_short(env, monkeypatch):
    import psutil

    free = [16 << 30]
    monkeypatch.setattr(psutil, "virtual_memory", lambda: type("M", (), {"available": free[0]}))
    monkeypatch.setattr(indexer.os, "cpu_count", lambda: 12)
    assert get_settings().parse_workers == 0 and indexer._pool_size(5000, 40_000_000) == 6
    free[0] = (1 << 30) + (400 << 20)
    assert indexer._pool_size(5000, 40_000_000) == 2
    free[0] = 100 << 20
    assert indexer._pool_size(5000, 40_000_000) == 1, "always one"


# ---- kinds of files --------------------------------------------------------------------------
@pytest.mark.parametrize("path,language,data,kind", [
    ("api/v1/types.pb.go", "go", b"package v1\n", "generated"),
    ("client/lister.go", "go", b"// Copyright\n\n// Code generated by lister-gen. DO NOT EDIT.\n\npackage v1\n", "generated"),
    ("a_pb2.py", "python", b"", "generated"),
    ("Form1.cs", "csharp", b"// <auto-generated />\n", "generated"),
    ("tool.py", "python", b"HEADER = '# Code generated by tool. DO NOT EDIT.'\n", ""),
    ("notes.py", "python", b'"""Tests for values that are auto-generated by the database."""\n', ""),
    ("vendor/github.com/x/y.go", "go", b"package y\n", "vendored"),
    ("src/vendor_api.py", "python", b"x = 1\n", ""),
    ("go.sum", "", b"x\n", "lock"), ("poetry.lock", "toml", b"x\n", "lock"), ("src/block.ts", "typescript", b"", ""), ("src/lock.py", "python", b"", ""),
    ("lib.js", "javascript", b"var a=1;" * 2000, "minified"), ("app.js", "javascript", b"var a = 1;\n" * 2000, ""),
    ("data/all.json", "json", b"[1]\n" * 300_000, "data"), ("app/translations/de.json", "json", b"{}", "data"), ("tests/fixtures/answer.json", "json", b"{}", "data"), ("light/strings.json", "json", b"{}", "data"),
    ("light/manifest.json", "json", b"{}", ""), ("tests/config.yaml", "yaml", b"a: 1\n", ""), (".github/workflows/ci.yml", "yaml", b"on: push\n", ""), ("i18n/load.py", "python", b"", ""), ("package.json", "json", b"{}", ""), ("model.py", "python", b"x = 1\n" * 300_000, ""),
])
def test_kinds_of_files(path, language, data, kind):
    assert classify(path, language, data).kind == kind


def test_generated_and_vendored_code_is_listed_but_not_followed(client):
    body = "package shop\n\nfunc Marshal() int { return size() }\n\nfunc size() int { return 1 }\n"
    files = {"go.mod": "module shop\n", "gen.go": "// Code generated by x. DO NOT EDIT.\n\n" + body, "main.go": "package shop\n\nfunc Run() int { return Marshal() }\n", "bundle.js": "var a=1;" * 2000,
             "vendor/web/app.py": "from flask import Flask\napp = Flask(__name__)\n\n\n@app.get('/internal')\ndef internal():\n    return other()\n\n\ndef other():\n    return 1\n"}
    repo = import_zip(client, files, "gen")
    b = f"/api/repositories/{repo['id']}"
    got = client.get(f"{b}/file", params={"path": "gen.go"}).json()
    assert [s["name"] for s in got["symbols"]] == ["Marshal", "size"] and got["content"].startswith("// Code generated") and got["note"].startswith("Generated code")
    calls = [x for x in contents(repo["version"]["id"])["relationships"] if "'calls'" in x[-1]]
    assert [(x[0], x[1]) for x in calls] == [("main.go", "gen.go")], "calls into generated code are kept, calls inside it are not"
    assert client.get(f"{b}/file", params={"path": "bundle.js"}).json()["symbols"] == []
    assert repo["overview"]["counts"]["endpoints"] == 0
    cover = repo["overview"]["coverage"]
    assert {g["kind"]: [e["path"] for e in g["examples"]] for g in cover["groups"]} == {"generated": ["gen.go"], "vendored": ["vendor/web/app.py"], "minified": ["bundle.js"]}
    assert cover["analysed"] == 2 and cover["files"] == 5 and all(g["reason"] for g in cover["groups"])


def test_coverage_names_every_reason():
    got = coverage([("a.py", 1, "python", ""), ("b.py", 2, "python", f"{NOT_ANALYSED}: took too long"), ("c.sql", 0, "sql", "Larger than 3 MB: listed but not stored"), ("d.xyz", 4, "", "")], NOT_ANALYSED, over_limit=3)
    assert got["analysed"] == 1 and {g["kind"]: g["files"] for g in got["groups"]} == {"failed": 1, "too_large": 1, "unknown": 1, "over_limit": 3}


def test_code_is_kept_when_there_are_too_many_files(client, monkeypatch):
    """The limit takes the least useful files away, not those at the end of the alphabet, and the overview says so."""
    monkeypatch.setattr(get_settings(), "max_files", 4)
    files = {"a/fixtures/1.json": "{}", "a/fixtures/2.json": "{}", "docs/a.md": "# A\n", "lib/z.py": "x = 1\n", "src/third_party/q.py": "x = 1\n", "tests/test_z.py": "x = 1\n", "package.json": "{}"}
    repo = import_zip(client, files, "limit")
    got = {f["path"] for f in client.get(f"/api/repositories/{repo['id']}/tree").json()["files"]}
    assert got == {"lib/z.py", "tests/test_z.py", "package.json", "docs/a.md"}
    assert {g["kind"]: g["files"] for g in repo["overview"]["coverage"]["groups"]}["over_limit"] == 3


def test_code_of_others_never_describes_this_program(client):
    """A bundled library brings no routes, stored data or start of the program into the overview."""
    vendored = "const express = require('express');\nconst app = express();\nconst Thing = mongoose.model('Thing', new Schema({ a: String }));\napp.get('/theirs', function theirs(req, res) { res.json(1); });\napp.listen(1);\n"
    own = vendored.replace("Thing", "Order").replace("theirs", "ours")
    repo = import_zip(client, {"server.js": own, "public/vendor/lib/index.js": vendored}, "bundled")
    base = f"/api/repositories/{repo['id']}"
    ids = {n["label"] for n in client.get(f"{base}/architecture", params={"view": "data"}).json()["nodes"]}
    routes = {n["label"] for n in client.get(f"{base}/architecture", params={"view": "api"}).json()["nodes"] if n["type"] == "endpoint"}
    assert ids == {"Order"} and routes == {"GET /ours"} and repo["overview"]["counts"]["models"] == 1
    assert {e["file"] for e in repo["overview"]["entry_points"]} == {"server.js"}
    assert client.get(f"{base}/file", params={"path": "public/vendor/lib/index.js"}).json()["content"] == vendored


@pytest.mark.parametrize("folder,inside,skipped", [
    ("bin", ["bin/tool.js", "package.json"], False), ("bin", ["bin/console", "composer.json"], False), ("bin", ["App.csproj", "bin/App.cs"], True), ("bin", ["bin/Debug/net8.0/a.cs"], True),
    ("target", ["target/debug/build/x.rs"], True), ("target", ["src/target/mod.rs", "Cargo.toml"], False), ("build", ["build/webpack.config.js", "build/tasks/lint.js", "package.json"], False),
    ("build", ["build/tool.exe", *(f"build/lib/step{i}.ts" for i in range(20))], False), ("build", ["build/static/js/main.3f2a9c1b.js", "build/index.html"], True), ("dist", ["dist/index.js", "dist/util.js", "src/index.ts", "src/util.ts"], True), ("dist", ["dist/app.js", "dist/app.js.map"], True),
    ("out", ["src/out/writer.py"], False), ("env", ["src/env/server.ts"], False), ("env", ["env/pyvenv.cfg", "env/lib/python3.12/x.py"], True), ("coverage", ["coverage/lcov.info", "coverage/a.html"], True),
    ("coverage", ["pkg/coverage/report.go"], False), ("vendor", ["vendor/modules.txt", "vendor/github.com/a/b.go"], True), ("vendor", ["vendor/autoload.php", "vendor/acme/x.php"], True), ("vendor", ["static/vendor/chart.js"], False)])
def test_only_folders_that_a_build_has_filled_are_left_out(folder, inside, skipped):
    from codescope.services.archive import output_folders

    for root in ("", "repo/"):  # an archive with and without its own top folder
        found = output_folders([root + x for x in inside])
        assert any(f.rsplit("/", 1)[-1] == folder for f in found) is skipped, (root, found)


def test_commands_in_bin_are_analysed(client):
    repo = import_zip(client, {"package.json": '{"name":"t","bin":{"t":"bin/tool.js"}}', "bin/tool.js": "#!/usr/bin/env node\nconst { run } = require('../lib/run');\nfunction main() { run(); }\nmain();\n", "lib/run.js": "exports.run = function run() { return 1; };\n"}, "commands")
    names = {s["name"] for s in client.get(f"/api/repositories/{repo['id']}/file", params={"path": "bin/tool.js"}).json()["symbols"]}
    assert "main" in names


def test_a_call_into_generated_code_does_not_break_the_import(client):
    """A generated API client is linked but left out of the overview; every reader has to cope with that."""
    files = {"client/sdk.gen.ts": "// This file is auto-generated\nexport class PetService { static readPets(x: object) { return fetch('/pets'); } }\n",
             "src/App.tsx": "import { PetService } from '../client/sdk.gen';\nexport function App() { PetService.readPets({}); return <p>hi</p>; }\n",
             "src/main.tsx": "import { createRoot } from 'react-dom/client';\nimport { App } from './App';\nimport { PetService } from '../client/sdk.gen';\nPetService.readPets({});\ncreateRoot(document.body).render(<App />);\n", "package.json": '{"name":"x"}'}
    repo = import_zip(client, files, "generated")
    base = f"/api/repositories/{repo['id']}"
    for path in ("", "/architecture", "/flows", "/lifecycle", "/lessons", "/map", "/catalogue"):
        assert client.get(base + path).status_code == 200, path
    uses = client.get(f"{base}/context", params={"path": "src/App.tsx", "start": 2, "end": 2}).json()["uses"]
    assert "readPets" in {(x["symbol"] or {}).get("name") for x in uses}


def test_a_fault_in_an_extra_reading_costs_only_that_part(client, monkeypatch):
    from codescope.intel import overview

    monkeypatch.setattr(overview, "lifecycles", lambda *_: 1 / 0)
    repo = import_zip(client, {"main.py": "def main():\n    return 1\n"}, "fault")
    assert repo["overview"]["lifecycle"] == [] and repo["overview"]["counts"]["functions"] == 1


def test_a_list_of_callers_says_what_it_cannot_contain(client):
    files = {"a.py": "class Store:\n    def persist(self):\n        return 1\n\n\nclass Cache:\n    def persist(self):\n        return 2\n\n\ndef known():\n    return Store().persist()\n", "b.py": "def unknown(thing, other):\n    thing.persist()\n    return other.persist()\n"}
    repo = import_zip(client, files, "unresolved")
    base = f"/api/repositories/{repo['id']}"
    s = next(x for x in client.get(f"{base}/search", params={"q": "persist", "mode": "symbols"}).json()["symbols"])
    im = client.get(f"{base}/impact/{s['id']}").json()
    assert im["unresolved"]["count"] == 2 and im["unresolved"]["examples"][0]["path"] == "b.py" and "2 more calls to something named persist" in im["limits"] and "minimum" in im["limits"]


def test_the_search_index_of_an_update_equals_a_fresh_one(client):
    """Unchanged symbols are carried over. Not a single number may differ from an index made from nothing."""
    import numpy as np

    from codescope.ai import wordindex

    files = folder(SAMPLE) | {f"m{i}.py": f"class Box{i}:\n    \"\"\"Holds shoes. Number {i}.\"\"\"\n    def open_lid(self, key{i}):\n        return key{i}\n\ndef pack_{i}(box):\n    return box\n".encode() for i in range(12)}
    repo = import_zip(client, files, "words")
    steps = [{"m3.py": b"def renamed_thing(a):\n    '''Counts parcels.'''\n    return a\n"}, {"m4.py": None, "new/deep.py": b"class Fresh:\n    def smell(self): ...\n"}, {}, {f"m{i}.py": None for i in range(9)}]
    for step in steps:
        files = {p: c for p, c in (files | step).items() if c is not None}
        version = update(client, repo["id"], files)["version"]["id"]
        made, fresh = wordindex._stored(version), wordindex.build(version)
        assert made is not None and made.keys() == fresh.keys()
        for k in fresh:
            assert np.array_equal(made[k], fresh[k]), (list(step), k)


def test_an_update_reads_only_new_symbols_for_the_search_index(client, monkeypatch):
    from codescope.ai import wordindex

    files = folder(SAMPLE)
    repo = import_zip(client, files, "words-few")
    seen, real = [], wordindex._counted
    monkeypatch.setattr(wordindex, "_counted", lambda db, v, wanted, copied: seen.append(len(wanted)) or real(db, v, wanted, copied))
    update(client, repo["id"], files | {"one.py": b"def one():\n    return 1\n"})
    assert seen == [1]
