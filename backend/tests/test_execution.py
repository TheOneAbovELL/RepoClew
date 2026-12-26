"""Conditions, guards, answers and later work in an execution flow, and the start of a program. Worked out by hand from the source."""

from __future__ import annotations

import pytest
from conftest import import_zip

from codescope.intel.flow_facts import function_facts

API = '''\
from celery import Celery
from fastapi import Depends, FastAPI, HTTPException

app = FastAPI()
queue = Celery("shop")


def signed_in(token: str = ""):
    if not token:
        raise HTTPException(status_code=401)
    return token


def check(order):
    return order


def discount(order):
    return order


@queue.task
def send_receipt(order):
    return order


@app.on_event("startup")
def prepare():
    """Create the tables."""
    check(1)


@app.post("/orders")
async def create(order: dict, user=Depends(signed_in)):
    if not order:
        raise HTTPException(status_code=422)
    check(order)
    if user == "vip":
        discount(order)
    for line in order:
        price(line)
    send_receipt.delay(order)
    return {"ok": True}


def price(line):
    return line
'''


@pytest.fixture(scope="module")
def base(client):
    return f"/api/repositories/{import_zip(client, {'app/main.py': API}, 'flows')['id']}"


@pytest.fixture(scope="module")
def flow(client, base):
    s = next(s for s in client.get(f"{base}/search", params={"q": "create", "mode": "symbols"}).json()["symbols"] if s["name"] == "create")
    return client.get(f"{base}/flow/{s['id']}").json()


def test_steps_say_when_they_run(flow):
    steps = {c["symbol"]["name"]: c for c in flow["root"]["children"]}
    assert [c["text"] for c in steps["check"]["conditions"]] == ["order"] and steps["check"]["state"] == "possible"
    assert [c["text"] for c in steps["discount"]["conditions"]] == ["order", 'user == "vip"']
    assert steps["price"]["repeats"] and not steps["check"]["repeats"]


def test_a_step_is_established_only_when_no_way_leads_around_it():
    source = b"def f(xs):\n    for x in xs:\n        if x:\n            break\n        if not x:\n            return 0\n    a()\n    try:\n        b()\n    except E:\n        pass\n    return c()\n"
    calls = {c["name"]: c["always"] for c in function_facts("python", source, 1)["calls"]}
    assert calls == {"a": False, "b": False, "c": False}
    calls = {c["name"]: c["always"] for c in function_facts("python", b"def f(x):\n    a()\n    if x:\n        b()\n    c()\n    g(lambda: d())\n", 1)["calls"]}
    assert calls == {"a": True, "b": False, "c": True, "g": True, "d": False}


def test_conditions_inside_an_expression_count():
    source = b"def f(x, y):\n    a() if x else b()\n    x and c()\n    y or d()\n    [g(i) for i in h(x)]\n    return k(l() if y else m())\n"
    calls = {c["name"]: ([i["text"] for i in c["if"]], c["always"]) for c in function_facts("python", source, 1)["calls"]}
    assert calls == {"a": (["x"], False), "b": (["not x"], False), "c": (["x"], False), "d": (["not y"], False), "g": (["for i in h(x)"], False), "h": ([], True), "k": ([], True), "l": (["y"], False), "m": (["not y"], False)}
    source = b"function f(x, y) { const v = x ? a() : b(); y && c(); x?.d(); return x ?? e(); }"
    calls = {c["name"]: ([i["text"] for i in c["if"]], c["always"]) for c in function_facts("javascript", source, 1)["calls"]}
    assert calls == {"a": (["x"], False), "b": (["not x"], False), "c": (["y"], False), "d": ([], False), "e": (["x is missing"], False)}
    deferred = {c["name"]: c["later"] for c in function_facts("go", b"package x\nfunc f() {\n\tdefer func() { last() }()\n\tfirst()\n}", 2)["calls"]}
    assert deferred["last"] and not deferred["first"]


def test_later_work_is_not_the_next_step(flow):
    later = [c for c in flow["root"]["children"] if c["later"]]
    assert [c["symbol"]["name"] for c in later] == ["send_receipt"] and later[0]["state"] == "framework"


def test_guards_answers_and_errors(flow):
    assert [x["name"] for x in flow["guards"]] == ["signed_in"]
    assert [(x["kind"], x["status"], [w["text"] for w in x["when"]]) for x in flow["response"]] == [("error", "422", ["not order"]), ("returned", "", ["order"])]
    assert any("Nothing was run" in x for x in flow["limits"])


def test_the_start_of_the_program(client, base):
    r = client.get(f"{base}/lifecycle").json()
    hook = next(s for x in r["starts"] for s in x["steps"] if s["symbol"].get("name") == "prepare")
    assert "when the application starts" in hook["text"] and hook["symbol"]["summary"] == "Create the tables." and all(s["path"] and s["line"] for x in r["starts"] for s in x["steps"])


def test_a_library_has_no_start_and_says_so(client):
    repo = import_zip(client, {"lib/text.py": "def shout(x):\n    return x.upper()\n"}, "library")
    r = client.get(f"/api/repositories/{repo['id']}/lifecycle").json()
    assert r["starts"] == [] and any("usual for a library" in x for x in r["limits"])


def test_another_persons_start_is_not_found(new_client, base):
    assert new_client("flow-other@example.com").get(f"{base}/lifecycle").status_code == 404


def test_calls_in_methods_of_a_class_are_never_established(client):
    source = "from django.views import View\n\n\ndef load():\n    return 1\n\n\ndef rare():\n    return 2\n\n\nclass Page(View):\n    def get(self, request):\n        load()\n        if request.GET:\n            rare()\n"
    base = f"/api/repositories/{import_zip(client, {'app/views.py': source}, 'classes')['id']}"
    s = next(s for s in client.get(f"{base}/search", params={"q": "Page", "mode": "symbols"}).json()["symbols"] if s["name"] == "Page")
    steps = {c["symbol"]["name"]: c for c in client.get(f"{base}/flow/{s['id']}").json()["root"]["children"]}
    assert steps["load"]["state"] == steps["rare"]["state"] == "possible" and "method get" in steps["load"]["note"]
    assert [c["text"] for c in steps["rare"]["conditions"]] == ["request.GET"]


def test_a_decorator_around_a_handler_is_a_guard(client):
    source = "import functools\n\nfrom flask import Flask\n\napp = Flask(__name__)\n\n\ndef login_required(view):\n    \"\"\"Send strangers away.\"\"\"\n    @functools.wraps(view)\n    def wrapped(**kw):\n        return view(**kw)\n    return wrapped\n\n\n@app.route(\"/secret\")\n@login_required\ndef secret():\n    return \"x\"\n"
    repo = import_zip(client, {"app.py": source}, "decorated")
    base = f"/api/repositories/{repo['id']}"
    s = next(s for s in client.get(f"{base}/search", params={"q": "secret", "mode": "symbols"}).json()["symbols"] if s["name"] == "secret")
    guards = client.get(f"{base}/flow/{s['id']}").json()["guards"]
    assert [(x["name"], x["certainty"]) for x in guards] == [("login_required", "verified")]  # it stands directly above the handler and is defined here


def test_abort_is_an_answer_and_callbacks_claim_nothing(client):
    repo = import_zip(client, {"app.py": "from flask import Flask, abort\n\napp = Flask(__name__)\n\n\n@app.get(\"/x/<int:n>\")\ndef show(n):\n    if n > 9:\n        abort(404)\n    return \"x\"\n",
                               "web.js": "const express = require('express');\nconst app = express();\napp.get('/f', send);\nfunction send(req, res) {\n  load(function (err) {\n    if (!err) return;\n    res.send('gone');\n  });\n}\n"}, "answers")
    base = f"/api/repositories/{repo['id']}"

    def flow(name: str) -> dict:
        s = next(s for s in client.get(f"{base}/search", params={"q": name, "mode": "symbols"}).json()["symbols"] if s["name"] == name)
        return client.get(f"{base}/flow/{s['id']}").json()

    r = flow("show")
    assert [(x["kind"], x["status"], [w["text"] for w in x["when"]]) for x in r["response"]] == [("error", "404", ["n > 9"]), ("returned", "", ["not (n > 9)"])]
    assert [x["type"] for x in r["raises"]] == ["HTTPException"]
    r = flow("send")["response"]
    assert [(x["line"], x["certainty"]) for x in r] == [(7, "inferred")] and "is called" in r[0]["when"][0]["text"]


def test_what_a_spring_controller_prepares_runs_first(client):
    source = "package x;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass PetController {\n  @ModelAttribute(\"owner\")\n  Owner findOwner(@PathVariable int id) { return null; }\n  Owner helper() { return null; }\n  @GetMapping(\"/pets/{id}\")\n  String show(Owner owner) { return \"x\"; }\n}\n"
    base = f"/api/repositories/{import_zip(client, {'src/PetController.java': source}, 'spring')['id']}"
    s = next(s for s in client.get(f"{base}/search", params={"q": "show", "mode": "symbols"}).json()["symbols"] if s["name"] == "show")
    assert [(x["name"], x["line"]) for x in client.get(f"{base}/flow/{s['id']}").json()["guards"]] == [("findOwner", 6)]
