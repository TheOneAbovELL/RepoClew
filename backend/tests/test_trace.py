"""Values followed between functions, and values from outside that reach a sink. Expected paths were worked out by hand from the source."""

from __future__ import annotations

import time

import pytest
from conftest import import_zip

from codescope.intel.flow_facts import function_facts, negate
from codescope.services import trace as tracing

SHOP = '''\
import os
import shlex
import subprocess
from flask import Flask, jsonify, render_template, request
from unknown_library import mystery

app = Flask(__name__)
LIMIT = 3
_seen = {}


def clean(text):
    word = text.strip()
    return word


def store(db, word, other):
    db.execute("insert into words values (?)", (word,))
    return other


@app.get("/safe")
def safe():
    q = request.args["q"]
    return jsonify(store(connect(), clean(q), 1))


@app.get("/mixed")
def mixed():
    q = request.args["q"]
    db = connect()
    db.execute("select * from words where word = '" + q + "'")
    db.execute(f"select * from words where word = {int(q)}")
    return render_template("page.html", q=q)


@app.get("/run")
def run():
    name = request.args["name"]
    subprocess.run(["ls", name])
    os.system("ls " + name)
    os.system("ls " + shlex.quote(name))
    return "<b>" + name + "</b>"


def connect():
    return None


def scopes(value):
    result = value
    def inner(value):
        value = 5
        return value
    return result


def countdown(n):
    if n == 0:
        return n
    return countdown(n - 1)


def collect(first, second):
    pair = {"a": first, "b": second}
    items = []
    items.append(pair["a"])
    return items


def use_collect(x, y):
    got = collect(x, y)
    return got


def unknown(x):
    y = mystery(x)
    return y


def remember(key, value):
    _seen[key] = value


def recall(key):
    return _seen.get(key)


class Box:
    def __init__(self, size):
        self.size = size

    def area(self):
        return self.size * 2


class Crate:
    def __init__(self):
        self.size = 9

    def weight(self):
        return self.size
'''


@pytest.fixture(scope="module")
def shop(client):
    return import_zip(client, {"shop.py": SHOP}, "shop")


def at(text: str, nth: int = 1, source: str = SHOP) -> int:
    """The line of the nth place that contains a text."""
    return [i for i, ln in enumerate(source.splitlines(), 1) if text in ln][nth - 1]


@pytest.fixture(scope="module")
def follow(client, shop):
    def ask(line: int, name: str, direction: str = "forward") -> dict:
        r = client.get(f"/api/repositories/{shop['id']}/trace", params={"path": "shop.py", "line": line, "name": name, "direction": direction})
        assert r.status_code == 200, r.text
        return r.json()

    return ask


def places(r: dict) -> set[tuple]:
    return {(n["line"], n["role"]) for n in r["nodes"]}


# ---- facts about one function ------------------------------------------------------
def test_conditions_checks_and_guarantees():
    f = function_facts("python", b"""\
def f(self, a, b=1):
    if a is None:
        raise ValueError("a")
    self.last = a
    for x in a:
        if not x:
            continue
        send(x)
    return b
""", 1)
    send = next(c for c in f["calls"] if c["name"] == "send")
    assert [(c["text"], c["kind"]) for c in send["if"]] == [("a is not None", "if"), ("for x in a", "loop"), ("x", "if")]
    assert f["requires"] == [{"text": "a is not None, otherwise it raises ValueError", "line": 2}]
    assert [(e["text"], e["line"]) for e in f["ensures"]] == [("Returns b when a is not None", 9), ("self.last has been set", 4)]
    assert [(p["name"], p["slot"], p["optional"]) for p in f["params"]] == [("a", 0, False), ("b", 1, True)]


def test_an_error_caught_in_the_same_function_is_known():
    f = function_facts("python", b"def f(a):\n    try:\n        raise KeyError(a)\n    except KeyError:\n        return 1\n", 1)
    assert [(r["type"], r["caught"][0]["types"]) for r in f["raises"]] == [("KeyError", ["KeyError"])] and f["requires"] == []


def test_a_rethrown_error_has_the_type_of_its_handler():
    f = function_facts("java", b"class A { void f() { try { g(); } catch (IOException ex) { throw ex; } } }", 1)
    assert [(r["type"], r["again"]) for r in f["raises"]] == [("IOException", True)] and f["calls"][0]["caught"][0]["types"] == ["IOException"]


@pytest.mark.parametrize(("cond", "opposite"), [("x is None", "x is not None"), ("not ready", "ready"), ("!ok", "ok"), ("a and b", "not (a and b)"), ("err != nil", "err == nil"), ("a is None or b is None", "not (a is None or b is None)")])
def test_opposite_of_a_condition(cond, opposite):
    assert negate(cond) == opposite


@pytest.mark.parametrize(("language", "source"), [
    ("java", "class A { int f(int a) { int b = a; return g(b); } }"), ("go", "package x\nfunc f(a int) int { b := a; return g(b) }"), ("typescript", "function f(a: number) { const b = a; return g(b); }"),
    ("csharp", "class A { int F(int a) { var b = a; return g(b); } }"), ("kotlin", "fun f(a: Int): Int { val b = a\n return g(b) }"), ("rust", "fn f(a: i32) -> i32 { let b = a; g(b) }"),
    ("ruby", "def f(a)\n  b = a\n  g(b)\nend"), ("php", "<?php function f($a) { $b = $a; return g($b); }"), ("c", "int f(int a) { int b = a; return g(b); }"), ("cpp", "int f(int a) { int b = a; return g(b); }")])
def test_parameter_to_argument_to_return_in_every_language(language, source):
    f = function_facts(language, source.encode(), source.count("\n") and 2 if language == "go" else 1)
    kinds = [n["k"] for n in f["nodes"]]
    reach, todo = set(), [kinds.index("param")]
    while todo:
        i = todo.pop()
        if i not in reach:
            reach.add(i)
            todo += [b for a, b, *_ in f["edges"] if a == i] + [u for d, u, _ in f["same"] if d == i]
    assert "arg" in {kinds[i] for i in reach}
    result = next(c["result"] for c in f["calls"] if c["name"] == "g")
    assert any(a == result and kinds[b] == "ret" for a, b, *_ in f["edges"])


# ---- between functions ----------------------------------------------------------------
def test_a_value_goes_into_a_function_and_comes_back(follow):
    r = follow(at("def clean"), "text")
    assert {(at("word = text.strip()"), "assignment"), (at("return word"), "returned"), (at("jsonify(store"), "argument"), (at("def store"), "parameter"), (at("insert into"), "sink")} <= places(r)
    sink = next(n for n in r["nodes"] if n["line"] == at("insert into"))
    assert sink["sink"] == "database" and all(e["source"] != e["target"] for e in r["edges"])


def test_a_value_leaves_only_through_the_part_that_carries_it(follow):
    r = follow(at("def use_collect"), "y")
    assert not any(n["line"] in (at("items.append"), at("return items"), at("return got")) for n in r["nodes"])  # only "a" is taken out
    r = follow(at("def use_collect"), "x")
    assert (at("return got"), "returned") in places(r)
    assert next(n for n in r["nodes"] if n["line"] == at("return got"))["certainty"] == "inferred"  # append is judged by its name


def test_a_name_in_another_scope_is_another_variable(follow):
    r = follow(at("def scopes"), "value")
    assert places(r) == {(at("def scopes"), "origin"), (at("result = value"), "assignment"), (at("return result"), "returned")}


def test_recursion_ends_and_is_said(follow):
    for direction in ("forward", "backward"):
        r = follow(at("if n == 0"), "n", direction)
        assert r["supported"] and not r["truncated"] and len(r["nodes"]) < 12
    assert any("calls itself" in x for x in follow(at("def countdown"), "n")["limits"])


def test_a_call_with_unknown_target_is_inferred_and_said(follow):
    r = follow(at("def unknown"), "x")
    y = next(n for n in r["nodes"] if n["line"] == at("y = mystery(x)") and n["role"] == "assignment")
    assert y["certainty"] == "inferred" and y["change"] == "mystery()" and any("not part of this repository" in x for x in r["limits"])


def test_fields_are_matched_by_class_and_inferred(follow):
    r = follow(at("def __init__(self, size)"), "size")
    lines = {n["line"]: n for n in r["nodes"]}
    assert at("return self.size * 2") in lines and lines[at("return self.size * 2")]["certainty"] == "inferred"
    assert at("return self.size", 2) not in lines  # Crate has a field of the same name
    assert any("same object" in x for x in r["limits"])


def test_a_variable_of_the_file_joins_its_functions(follow):
    r = follow(at("def remember"), "value")
    back = next(n for n in r["nodes"] if n["line"] == at("return _seen.get(key)") and n["role"] == "returned")
    assert back["certainty"] == "inferred"


def test_backwards_to_where_a_value_comes_from(follow):
    r = follow(at("insert into"), "word", "backward")
    assert any(n["line"] == at('q = request.args["q"]') and n["role"] == "origin" and n["source"] == "request" for n in r["nodes"])


def test_what_cannot_be_answered_says_why(client, shop, follow):
    assert follow(at("def clean"), "")["reason"] == "Choose a variable." and follow(at("def clean"), "")["names"] == ["text", "word"]
    assert "not a variable" in follow(at("def clean"), "nothing")["reason"]
    r = follow(at("def recall"), "key", "backward")
    assert any("No caller of recall was found" in x for x in r["limits"])


# ---- values that reach ------------------------------------------------------------------
@pytest.fixture(scope="module")
def found(client, shop):
    r = client.get(f"/api/repositories/{shop['id']}/reach").json()
    assert r["supported"] and "not proof" in r["notice"]
    return {(p["sink"]["kind"], p["sink"]["line"]): p for p in r["paths"]}


def test_a_separate_parameter_is_not_a_part_of_the_statement(found):
    p = found[("database", at("insert into"))]
    assert p["verdict"] == "kept apart" and p["safe"] and "separately" in p["cleaned"] and [s["line"] for s in p["steps"]][0] == at('q = request.args["q"]')


def test_concatenation_is_told_from_conversion_and_quoting(found):
    bad = found[("database", at("where word = '"))]
    assert bad["verdict"] == "part of the text" and not bad["safe"] and bad["cleaned"] == ""
    number = found[("database", at("{int(q)}"))]
    assert number["safe"] and "becomes a number" in number["cleaned"]
    assert found[("process", at('os.system("ls " + name)'))]["verdict"] == "part of the text"
    assert found[("process", at("shlex.quote"))]["safe"] and found[("process", at("subprocess.run"))]["safe"]


def test_what_a_template_does_is_not_claimed(found):
    p = found[("response", at("render_template(\"page"))]
    assert p["verdict"] == "not known" and not p["safe"] and "cannot be read" in p["note"]
    assert found[("response", at('return "<b>"'))]["verdict"] == "part of the text"


# ---- limits and privacy -------------------------------------------------------------------
def test_another_persons_repository_is_not_found(new_client, shop):
    other = new_client("trace-other@example.com")
    for route in ("trace?path=shop.py&line=12&name=text", "reach", "impact?path=shop.py"):
        assert other.get(f"/api/repositories/{shop['id']}/{route}").status_code == 404


def test_a_very_connected_value_stops_at_the_bounds(client):
    files = {"hub.py": "def hub(x):\n    return x\n"}
    for n in range(60):
        files[f"m{n}.py"] = "from hub import hub\n\n" + "\n\n".join(f"def f{n}_{i}(a):\n    b = hub(a)\n    return hub(b)" for i in range(20)) + "\n"
    repo = import_zip(client, files, "hub")
    start = time.monotonic()
    r = client.get(f"/api/repositories/{repo['id']}/trace", params={"path": "hub.py", "line": 1, "name": "x"}).json()
    assert time.monotonic() - start < 8 and len(r["nodes"]) <= tracing.MAX_NODES and r["truncated"]
    assert any("more callers" in x for x in r["limits"])
