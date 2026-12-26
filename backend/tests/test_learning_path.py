"""Learning paths: steps open what exists, have a reason of their own, and stay done in a later version."""

from __future__ import annotations

import pytest
from conftest import SAMPLE, drain, folder, import_zip, zip_bytes

STEP = {"key", "title", "why", "kind", "target", "minutes", "done"}


def read(client, rid: str) -> dict:
    r = client.get(f"/api/repositories/{rid}/learning")
    assert r.status_code == 200, r.text
    return r.json()


def steps(client, rid: str) -> dict[str, dict]:
    return {s["key"]: s for p in read(client, rid)["paths"] for s in p["steps"]}


@pytest.fixture(scope="module")
def own(client):
    """A copy of the sample that these tests may change."""
    return import_zip(client, folder(SAMPLE), "learned")["id"]


def test_shape_and_reasons(client, bookshop):
    x = read(client, bookshop["id"])
    assert set(x) == {"paths", "bookmarks", "recent", "resume"} and x["resume"] is None and x["recent"] == []
    assert [p["key"] for p in x["paths"]] == ["start", "architecture", "feature", "contribute", "frameworks"]
    for p in x["paths"]:
        assert p["title"] and p["for"] and len(p["steps"]) >= 2 and all(set(s) == STEP and s["title"] and s["why"] and s["minutes"] >= 1 and not s["done"] and "/" not in s["key"] for s in p["steps"])
        assert len({s["key"] for s in p["steps"]}) == len(p["steps"])


def test_every_step_opens_something(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}"
    lessons = {x["key"] for x in client.get(f"{base}/lessons").json()}
    chapters = {c["key"] for c in client.get(f"{base}/architecture-lesson").json()["chapters"]}
    known = {x["id"] for x in client.get(f"{base}/technologies").json()["technologies"]}
    for s in steps(client, bookshop["id"]).values():
        t = s["target"]
        ok = {"lesson": lambda t=t: t["key"] in lessons, "architecture": lambda t=t: t["chapter"] in chapters, "technologies": lambda t=t: t.get("id", "python") in known, "tour": lambda t=t: client.get(f"{base}/tours/{t['id']}").status_code == 200,
              "flow": lambda t=t: client.get(f"{base}/flow/{t['symbol_id']}").status_code == 200, "change": lambda t=t: client.get(f"{base}/impact/{t['symbol_id']}").status_code == 200, "story": lambda t=t: client.get(f"{base}/story", params=t).status_code == 200}[s["kind"]]
        assert ok(), s


def test_a_lesson_finished_in_one_place_is_finished_in_the_other(client, own):
    base = f"/api/repositories/{own}"
    assert client.put(f"{base}/learning/steps/lesson-concepts", json={"done": True}).json()["done"] is True
    assert next(x for x in client.get(f"{base}/lessons").json() if x["key"] == "concepts")["done"]
    client.put(f"{base}/lessons/data", json={"done": True})
    assert steps(client, own)["lesson-data"]["done"]
    assert client.put(f"{base}/learning/steps/lesson-concepts", json={"done": False}).status_code == 200 and not steps(client, own)["lesson-concepts"]["done"]
    assert client.put(f"{base}/learning/steps/no-such-step", json={"done": True}).status_code == 404


def test_progress_and_places_survive_a_new_version(client, own):
    base = f"/api/repositories/{own}"
    before = steps(client, own)
    flow, story = next(s for s in before.values() if s["kind"] == "flow"), next(s for s in before.values() if s["kind"] == "story" and s["target"].get("symbol_id"))
    for s in (flow, story):
        client.put(f"{base}/learning/steps/{s['key']}", json={"done": True})
        assert client.put(f"{base}/learning/place", json={"title": s["title"], "kind": s["kind"], "target": s["target"]}).status_code == 200
    client.put(f"{base}/learning/place", json={"title": "Payments", "kind": "story", "target": {"path": "backend/app/services/payments.py"}})
    files = folder(SAMPLE)
    files["backend/app/routes/orders.py"] = b"# a new first line\n" + files["backend/app/routes/orders.py"]
    files["backend/app/services/charges.py"] = files.pop("backend/app/services/payments.py")
    files["backend/app/services/checkout.py"] = files["backend/app/services/checkout.py"].replace(b"services.payments", b"services.charges")
    assert client.post(f"{base}/update", files={"file": ("r.zip", zip_bytes(files))}).status_code == 202
    drain()
    after, x = steps(client, own), read(client, own)
    assert after[flow["key"]]["done"] and after[story["key"]]["done"] and after[flow["key"]]["target"]["symbol_id"] != flow["target"]["symbol_id"]
    assert [r["title"] for r in x["recent"]] == [story["title"], flow["title"]]  # payments.py is gone
    assert x["resume"] == x["recent"][0] and x["recent"][1]["target"] == after[flow["key"]]["target"]
    assert client.get(f"{base}/flow/{x['recent'][1]['target']['symbol_id']}").status_code == 200


def test_places_are_kept_once_and_at_most_twelve(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}"
    for i in [*range(14), 5]:
        assert client.put(f"{base}/learning/place", json={"title": f"Chapter {i}", "kind": "architecture", "target": {"chapter": f"c{i}"}}).status_code == 200
    recent = read(client, bookshop["id"])["recent"]
    assert len(recent) == 12 and recent[0]["title"] == "Chapter 5" and len({r["title"] for r in recent}) == 12 and set(recent[0]) == {"title", "kind", "target", "at"}
    for bad in ({"title": "x", "kind": "elsewhere"}, {"title": "", "kind": "map"}, {"title": "x", "kind": "map", "target": {"a": {"b": 1}}}, {"title": "x", "kind": "map", "target": {str(i): i for i in range(9)}}):
        assert client.put(f"{base}/learning/place", json=bad).status_code == 422, bad
    assert client.put(f"{base}/learning/place", json={"title": "x", "kind": "flow", "target": {"symbol_id": 999_999_999}}).status_code == 404


def test_bookmarks_are_notes(client, bookshop):
    base = f"/api/repositories/{bookshop['id']}"
    r = client.post(f"{base}/learning/bookmarks", json={"title": "Prices\u0000 <b>", "path": "backend/app/services/pricing.py", "line": 25, "end": 9999})
    assert r.status_code == 201 and set(r.json()) == {"id", "title", "path", "line", "end"} and r.json()["title"] == "Prices <b>" and r.json()["line"] == 25 and r.json()["end"] < 100
    note = client.post(f"{base}/notes", json={"path": "README.md", "start": 1, "end": 2, "text": "Read this first\nand slowly"}).json()
    marks = {m["id"]: m for m in read(client, bookshop["id"])["bookmarks"]}
    assert marks[note["id"]]["title"] == "Read this first" and r.json()["id"] in marks
    assert client.delete(f"{base}/learning/bookmarks/{r.json()['id']}").status_code == 204 and client.delete(f"{base}/learning/bookmarks/{r.json()['id']}").status_code == 404
    assert client.post(f"{base}/learning/bookmarks", json={"title": "x", "path": "../../etc/passwd"}).status_code == 404


def test_what_one_person_did_is_not_shown_to_another(client, new_client, bookshop):
    base = f"/api/repositories/{bookshop['id']}/learning"
    mark = client.post(f"{base}/bookmarks", json={"title": "Mine", "path": "README.md"}).json()["id"]
    other = new_client("other@example.com")
    assert other.get(base).status_code == 404 and other.put(f"{base}/steps/technologies", json={"done": True}).status_code == 404 and other.delete(f"{base}/bookmarks/{mark}").status_code == 404
    assert other.post(f"{base}/bookmarks", json={"title": "x", "path": "README.md"}).status_code == 404 and other.put(f"{base}/place", json={"title": "x", "kind": "map"}).status_code == 404


@pytest.mark.parametrize("files", [{"notes.txt": "only text\n"}, {"a.py": "x = 1\n"}])
def test_little_to_show(client, files):
    x = read(client, import_zip(client, files, "tiny")["id"])
    assert "feature" not in [p["key"] for p in x["paths"]] and "frameworks" not in [p["key"] for p in x["paths"]]


def test_the_table_for_places_can_be_added_and_removed(env, tmp_path):
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    from codescope import __main__ as cli

    scripts = ScriptDirectory(str(next(p for p in __import__("pathlib").Path(cli.__file__).parent.glob("migrations"))))
    assert len(scripts.get_heads()) == 1
    step = scripts.get_revision("0006").module
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as c, Operations.context(MigrationContext.configure(c)):
        step.upgrade()
        assert sa.inspect(c).has_table("reading_places")
        step.downgrade()
        assert not sa.inspect(c).has_table("reading_places")
    engine.dispose()
