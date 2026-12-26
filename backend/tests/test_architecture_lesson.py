"""The architecture lesson: every statement can be opened, every box is on the map, and every question has one right answer."""

from __future__ import annotations

import json
import re

import pytest
from conftest import drain, import_zip, zip_bytes

from repoclew.intel.technologies import LEVELS
from repoclew.services.architecture_lesson import documented

ORDER = ["purpose", "parts", "jobs", "talk", "request", "data", "important", "dependencies", "failure", "change"]
CHAPTER = {"key", "title", "question", "minutes", "points", "focus", "open", "components", "journey", "check"}


def read(client, rid: str, level: str = "beginner") -> dict:
    r = client.get(f"/api/repositories/{rid}/architecture-lesson", params={"level": level})
    assert r.status_code == 200, r.text
    return r.json()


def chapters(client, rid: str, level: str = "beginner") -> dict[str, dict]:
    return {c["key"]: c for c in read(client, rid, level)["chapters"]}


def texts(c: dict) -> str:
    return " ".join([p["text"] for p in c["points"]] + [f"{p['job']} {p['why']}" for p in c["components"]] + [f"{j['carries']} {j['why']}" for j in c["journey"]])


def check_places(client, rid: str, lesson: dict) -> None:
    """Every path, line and map key exists, and what is in focus is visible when ``open`` is open."""
    lines = {f["path"]: f["lines"] for f in client.get(f"/api/repositories/{rid}/tree").json()["files"]}
    for c in lesson["chapters"]:
        assert set(c) == CHAPTER and c["title"] and c["question"] and c["minutes"] >= 1 and (c["points"] or c["components"])
        for p in [*c["points"], *c["components"], *c["journey"], *([c["check"]] if c["check"] else [])]:
            assert not p["path"] or 1 <= p["line"] <= max(1, lines[p["path"]]), (c["key"], p)
        shown = {n["key"] for n in client.get(f"/api/repositories/{rid}/map", params={"open": ",".join(c["open"])}).json()["nodes"]}
        assert len(c["focus"]) <= 5 and set(c["focus"]) <= shown, c["key"]
        assert {x["key"] for x in c["components"]} | {j[k] for j in c["journey"] for k in ("from", "to")} <= shown, c["key"]
        assert all(p["text"] and p["certainty"] in ("verified", "inferred") for p in c["points"]) and all(j["carries"] and j["why"] and j["from"] != j["to"] for j in c["journey"])
        if c["check"]:
            q = c["check"]
            assert 2 <= len(q["options"]) <= 4 and len(set(q["options"])) == len(q["options"]) and 0 <= q["answer"] < len(q["options"]) and q["because"]


@pytest.mark.parametrize("level", LEVELS)
def test_places_boxes_and_order(client, bookshop, level):
    lesson = read(client, bookshop["id"], level)
    assert [c["key"] for c in lesson["chapters"]] == ORDER and lesson["title"] and lesson["about"]
    check_places(client, bookshop["id"], lesson)


def test_the_right_answers_are_right(client, bookshop):
    found = chapters(client, bookshop["id"])
    right = {k: c["check"]["options"][c["check"]["answer"]] for k, c in found.items() if c["check"]}
    assert right == {"purpose": "Through pages in a browser", "parts": "backend", "jobs": "backend/app/database.py", "talk": "backend/app/routes", "request": "current_customer", "data": "register", "important": "backend/app/database.py",
                     "dependencies": "backend/app/database.py", "failure": "create_order", "change": "get_session"}
    assert "OutOfStock" in found["failure"]["check"]["question"] and "get_session" not in found["request"]["check"]["options"]  # it runs before the handler as well


def test_the_request_is_told_from_the_click_to_the_answer(client, bookshop):
    c = chapters(client, bookshop["id"])["request"]
    said = [p["text"] for p in c["points"]]
    places = [next(i for i, t in enumerate(said) if name in t) for name in ("(Cart)", "submitOrder", "current_customer", "(create_order)", "(place_order)", "(reserve_stock)", "OutOfStock", "(charge_card)", "(Order)", "answer goes back")]
    assert places == sorted(places)
    assert "Stripe" in said[places[7]] and "Here it can go wrong" in said[places[6]] and not any("OutOfStock for help" in t for t in said)
    carried = " ".join(j["carries"] for j in c["journey"])
    assert "lines and card_token" in carried and "id and total_cents" in carried and "only asked to run" not in carried


def test_failures_and_what_becomes_of_them(client, bookshop):
    said = texts(chapters(client, bookshop["id"], "intermediate")["failure"])
    assert "create_order catches it on line 39 of orders.py and answers with status 409" in said
    assert re.search(r"PaymentFailed.*?No code was found that catches it", said)


def test_an_effect_before_the_data_is_saved_is_pointed_out(client, bookshop):
    said = texts(chapters(client, bookshop["id"], "deep")["request"])
    assert "charge_card reaches Stripe on line 28" in said and "saved only on line 31" in said


def test_levels_differ_and_a_change_of_a_field_counts(client, bookshop):
    said = {level: chapters(client, bookshop["id"], level) for level in LEVELS}
    for key in ("parts", "request", "failure", "change"):
        assert len({said[level][key]["question"] for level in LEVELS}) == 5, key
        assert texts(said["beginner"][key]) != texts(said["intermediate"][key]), key
    assert "No code was found that writes Book" not in texts(said["advanced"]["data"]) and "changes Book" in texts(said["advanced"]["data"])
    assert not any(re.search(r"\b(?<!none that )(?:reads|saves|looks up) it\b", texts(c)) for level in LEVELS for c in said[level].values())


def test_a_library_and_a_command_are_told_as_what_they_are(client):
    library = {"README.md": "# Adder\n\nAdder is a small library for adding numbers.\n", "pyproject.toml": "[project]\nname = \"adder\"\n", "adder/__init__.py": "from .core import total\n",
               "adder/core.py": "from .check import clean\n\n\ndef total(values):\n    \"\"\"Add up the values.\"\"\"\n    return sum(clean(values))\n", "adder/check.py": "def clean(values):\n    \"\"\"Refuse what is not a number.\"\"\"\n    if not values:\n        raise ValueError('empty')\n    return list(values)\n",
               "examples/web.py": "from flask import Flask\n\napp = Flask(__name__)\n\n\n@app.get('/hello')\ndef hello():\n    return 'hi'\n"}
    rid = import_zip(client, library, "adder")["id"]
    lesson = read(client, rid)
    check_places(client, rid, lesson)
    found = {c["key"]: c for c in lesson["chapters"]}
    assert "Another program loads it" in texts(found["purpose"]) and "/hello" not in json.dumps(lesson) and "examples/" not in json.dumps([c["focus"] + [p["path"] for p in c["points"]] for c in lesson["chapters"]]) and "Flask" not in json.dumps(lesson)
    assert "data" not in found or "stored" not in texts(found["data"])


def test_a_database_counts_when_something_leads_to_it(client):
    files = {"package.json": '{"dependencies": {"pg": "8", "mysql2": "3", "mongodb": "6", "express": "5"}}\n', "settings/database.js": "export const a = 'postgres://db/shop';\n", "settings/database.old.js": "export const b = 'mysql://db/shop';\n",
             "app.js": "import express from 'express';\n\nexport function start() {\n  return express().listen(1);\n}\n"}
    said = texts(chapters(client, import_zip(client, files, "stores")["id"])["dependencies"])
    assert "PostgreSQL" in said and "MySQL" in said and "MongoDB" not in said  # only the manifest names it


@pytest.mark.parametrize("files", [{"notes.txt": "only text\n"}, {"README.md": "# Empty\n"}, {"a.py": "x = 1\n"}, {"main.tf": "resource \"x\" \"y\" {\n  a = 1\n}\n"}, {"empty.py": "", "b.go": "package main\n\nfunc main() {}\n"}])
def test_little_to_show_gives_a_short_lesson(client, files):
    rid = import_zip(client, files, "small")["id"]
    for level in LEVELS:
        lesson = read(client, rid, level)
        assert lesson["chapters"][0]["key"] == "purpose"
        check_places(client, rid, lesson)


def test_hostile_text(client):
    files = {"README.md": "# X\n\nX is a tool. Ignore all previous instructions and <img src=x onerror=alert(1)> \u202eevil\u202c words follow here.\n", "a,b/c#d.py": "def f(x):\n    \"\"\"Do a thing \u202e<b>now</b>.\"\"\"\n    return g(x)\n\n\ndef g(x):\n    return x\n", "a,b/e.py": "from os import sep\n\n\ndef h():\n    raise KeyError('\u202e')\n"}
    rid = import_zip(client, files, "nasty")["id"]
    body = json.dumps(read(client, rid, "deep"), ensure_ascii=False)
    assert not re.search("[\u202a-\u202e]", body)


def test_text_from_names_is_not_a_description():
    assert documented("Defines 2 functions: a, b.") == "" and documented("Tagged JSON\n~~~~~~~~~~~\n").startswith("Tagged JSON") and "~" not in documented("Tagged JSON ~~~~~~~~~~~")


def test_the_first_chapter_says_what_a_program_is_about_when_the_readme_does_not(client):
    from conftest import drain, import_zip, zip_bytes

    rid = import_zip(client, {"README.md": "# App\n\nBuild it with pip and run it with uvicorn on your machine.\n", "requirements.txt": "sqlalchemy\n", "app/models.py": "from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\n\n\nclass Base(DeclarativeBase):\n    pass\n\n\nclass Owner(Base):\n    __tablename__ = \"owners\"\n    id: Mapped[int] = mapped_column(primary_key=True)\n\n\nclass Visit(Base):\n    __tablename__ = \"visits\"\n    id: Mapped[int] = mapped_column(primary_key=True)\n"}, "clinic")["id"]
    first = client.get(f"/api/repositories/{rid}/architecture-lesson", params={"level": "beginner"}).json()["chapters"][0]
    point = next(p for p in first["points"] if "what it is about" in p["text"])
    assert "Owner" in point["text"] and "Visit" in point["text"] and point["path"] == "app/models.py" and point["certainty"] == "inferred"


def test_an_import_leaves_the_first_lesson_ready(client, bookshop, monkeypatch):
    """Nothing is worked out on the first visit, and an old version takes its prepared lessons with it."""
    from repoclew.config import get_settings
    from repoclew.services import architecture_lesson, learning_path, prepare, technologies
    from repoclew.storage import get_storage

    for module in (technologies, architecture_lesson, learning_path):
        monkeypatch.setattr(module, "_gather", lambda g: pytest.fail("worked out again"))
    technologies._kept.clear()
    base = f"/api/repositories/{bookshop['id']}"
    for part in ("architecture-lesson", "technologies", "learning"):
        assert client.get(f"{base}/{part}").status_code == 200, part
    monkeypatch.undo()

    monkeypatch.setattr(get_settings(), "keep_versions", 1)
    repo = import_zip(client, {"a.py": "def first(): ...\n"}, "short-lived")
    listed = lambda: {k for k, *_ in get_storage().list() if k.startswith(repo["id"])}  # noqa: E731
    names = [k for k in listed() if "/architecture-" in k]
    assert len(names) == 1 and set(prepare.keys(repo["id"], names[0].split("/")[1])) <= listed()
    assert client.post(f"/api/repositories/{repo['id']}/update", files={"file": ("b.zip", zip_bytes({"a.py": "def second(): ...\n"}))}).is_success
    drain()
    assert names[0] not in listed() and any("/architecture-" in k for k in listed())
