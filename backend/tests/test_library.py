"""What libraries do with values: recognised by import and type, used in the trace and in the verdict."""

from __future__ import annotations

import pytest
from conftest import import_zip

from codescope.intel import library
from codescope.intel.flow_effects import effect_of
from codescope.intel.flow_facts import function_facts
from codescope.services.verdict import compared, inside


def calls(language: str, source: str, line: int) -> dict[str, dict | None]:
    return {c["name"]: c["lib"] for c in function_facts(language, source.encode(), line)["calls"]}


JAVA = "import java.sql.Statement;\nclass A { private Statement st;\n void f(String q) { st.executeQuery(q); } }"


@pytest.mark.parametrize(("language", "source", "line", "name", "sinks"), [
    ("java", JAVA, 3, "executeQuery", {"0": "database"}),
    ("java", "import java.sql.*;\nclass A { void f(Connection c, String q) { var s = c.createStatement(); s.executeQuery(q); } }", 2, "executeQuery", {"0": "database"}),
    ("csharp", "using System.Data.SqlClient;\nclass A { void F(string q) { var c = new SqlCommand(q); } }", 2, "SqlCommand", {"0": "database"}),
    ("csharp", "using System.Data.SqlClient;\nusing Dapper;\nclass A { void F(SqlConnection c, string q) { c.Query<int>(q); } }", 3, "Query", {"0": "database"}),
    ("go", 'package a\nimport "database/sql"\ntype S struct { db *sql.DB }\nfunc (s *S) f(q string) { s.db.Query(q) }', 4, "Query", {"0": "database"}),
    ("go", 'package a\nimport "gorm.io/gorm"\nfunc f(d *gorm.DB, q string) { d.Where("a").Raw(q) }', 3, "Raw", {"0": "database"}),
    ("go", 'package a\nimport ("fmt"; "net/http")\nfunc f(w http.ResponseWriter, q string) { fmt.Fprint(w, q) }', 3, "Fprint", {"1": "response"}),
    ("rust", 'use std::fs;\nfn f(a: &str) { fs::read(a); }', 2, "read", {"0": "file"}),
    ("python", "import sqlite3\ndef f(q):\n    with sqlite3.connect('a').cursor() as c:\n        c.execute(q)\n", 2, "execute", {"0": "database"}),
    ("python", "from pathlib import Path\ndef f(q):\n    Path(q).read_text()\n", 2, "read_text", {"-1": "file"}),
    ("typescript", 'import { Pool } from "pg";\nclass A { constructor(private db: Pool) {}\n f(q) { this.db.query(q); } }', 3, "query", {"0": "database"}),
    ("javascript", 'const k = require("knex")({});\nfunction f(q) { k("t").where(1).orderByRaw(q); }', 2, "orderByRaw", {"0": "database"}),
    ("javascript", 'const app = require("express")();\napp.get("/", (a, b) => {\n b.status(1).send(a.query.q);\n});', 3, "send", {"0": "response"})])
def test_a_call_is_known_by_import_and_type(language, source, line, name, sinks):
    lib = calls(language, source, line)[name]
    assert lib is not None and lib["sure"] and sinks.items() <= lib["sinks"].items()


def test_a_type_without_its_import_is_a_guess_and_a_name_alone_is_nothing():
    assert calls("java", JAVA.split("\n", 1)[1], 2)["executeQuery"]["sure"] is False
    assert calls("java", "class A { void f(Object st, String q) { st.executeQuery(q); } }", 1)["executeQuery"] is None
    assert calls("java", JAVA + "\nclass Statement { void executeQuery(String q) {} }", 3)["executeQuery"] is None  # defined here
    assert calls("go", "package a\nfunc f(d *DB, q string) { d.Query(q) }", 2)["Query"] is None


def test_a_library_adds_an_effect_and_never_removes_one():
    known = {"sure": True, "sinks": {"0": "network"}, "source": "", "steps": {}, "weak": []}
    assert effect_of("java", "statement.executeQuery") is None and effect_of("java", "x.y", lib=known).kind == "network"
    assert effect_of("python", "session.get").kind == "database" and effect_of("python", "session.get", lib=known).kind == "network"
    assert effect_of("python", "session.get", lib=known | {"sure": False}).kind == "database"
    assert effect_of("python", "subprocess.run", lib=known).kind == "process"
    assert effect_of("python", "db.execute", lib={"sure": True, "sinks": {}, "source": "", "steps": {"0": ["result"]}, "weak": []}).kind == "database"


def test_the_data_names_its_source_and_every_entry_can_be_read():
    data = library._stored()
    assert "MIT" in data["notice"] and "GitHub" in data["notice"] and len(data["commit"]) == 40
    for family in (*library.FAMILY.values(),):
        for owner, names in library._table(family)[0].items():
            for name, marks in names.items():
                assert "generated" not in marks
                library._read(marks, f"{owner}.{name}", True)


@pytest.mark.parametrize(("condition", "name", "holds"), [
    ("q in ALLOWED", "q", True), ("not (q not in ALLOWED)", "q", True), ("q not in ALLOWED", "q", False), ("q in names", "q", False), ('q in ("a", "b")', "q", True), ("x and q == 'a'", "q", True),
    ("x or q == 'a'", "q", False), ("not (x and q != 'a')", "q", False), ("ALLOWED.includes(q)", "q", True), ('"a".equals(q)', "q", True), ("q2 in ALLOWED", "q", False)])
def test_a_comparison_with_fixed_values(condition, name, holds):
    assert compared(condition, name) is holds


def test_a_path_that_is_checked():
    assert inside("not (not p.startswith(BASE))", "p") and not inside("not p.startswith(BASE)", "p") and not inside('p.startswith("")', "p")


SHOP = '''\
import os
import sqlite3
import requests
from flask import Flask, abort
from flask import request as asked

app = Flask(__name__)
ALLOWED = {"name", "price"}
BASE = "/srv/files"


@app.get("/rows")
def rows():
    order = asked.args["order"]
    word = asked.args["word"]
    c = sqlite3.connect("a.db")
    c.execute("select * from items where word = ? order by name", (word,))
    c.execute("select * from items order by " + order)
    if order not in ALLOWED:
        abort(400)
    c.execute("select name from items order by " + order)
    return "ok"


@app.get("/again")
def again():
    order = asked.args["order"]
    c = sqlite3.connect("a.db")
    if order in ALLOWED:
        order = asked.args["other"]
        c.execute("select 1 order by " + order)
    return "ok"


@app.get("/file")
def file():
    path = os.path.normpath(os.path.join(BASE, asked.args["path"]))
    open(path)
    if not path.startswith(BASE):
        abort(404)
    os.remove(path)
    return "ok"


@app.get("/unchecked")
def unchecked():
    path = BASE + asked.args["path"]
    if path.startswith(BASE):
        os.remove(path)
    return "ok"


@app.get("/fetch")
def fetch():
    q = asked.args["q"]
    requests.get("https://example.com/" + q)
    requests.get(q)
    return "ok"
'''


@pytest.fixture(scope="module")
def shop(client):
    return import_zip(client, {"shop.py": SHOP}, "library")["id"]


def at(text: str, nth: int = 1) -> int:
    return [i for i, x in enumerate(SHOP.splitlines(), 1) if text in x][nth - 1]


@pytest.fixture(scope="module")
def reached(client, shop):
    def ask(name: str) -> dict[int, dict]:
        r = client.get(f"/api/repositories/{shop}/reach", params={"path": "shop.py", "line": at(f"def {name}(") + 1}).json()
        return {p["sink"]["line"]: p for p in r["paths"]}
    return ask


def test_values_are_judged_by_the_argument_that_the_library_reads(reached):
    r = reached("rows")
    assert r[at("where word")]["verdict"] == "kept apart" and r[at("items order by")]["verdict"] == "part of the text"
    assert r[at("select name")]["safe"] and "compared" in r[at("select name")]["cleaned"]


def test_a_check_does_not_cover_a_later_value(reached):
    assert reached("again")[at("select 1")]["verdict"] == "part of the text"


def test_a_path_is_safe_only_when_made_plain_and_then_checked(reached):
    r = reached("file")
    assert not r[at("open(path)")]["safe"] and r[at("os.remove")]["safe"]
    assert not reached("unchecked")[at("os.remove", 2)]["safe"]


def test_a_fixed_host_is_not_called_an_address_of_the_sender(reached):
    r = reached("fetch")
    assert r[at("example.com")]["verdict"] == "not known" and r[at("requests.get(q)")]["verdict"] == "part of the text"


def test_the_trace_says_what_is_known_about_the_value(client, shop):
    r = client.get(f"/api/repositories/{shop}/trace", params={"path": "shop.py", "line": at("path = os.path"), "name": "path", "direction": "forward"}).json()
    assert {n["line"]: n["label"] for n in r["nodes"]}[at("path = os.path")] == "raw"
    r = client.get(f"/api/repositories/{shop}/trace", params={"path": "shop.py", "line": at('order = asked.args["order"]'), "name": "order", "direction": "forward"}).json()
    label = {n["line"]: n["label"] for n in r["nodes"] if n["sink"]}
    assert label == {at("items order by"): "joined into text", at("select name"): "compared"}
