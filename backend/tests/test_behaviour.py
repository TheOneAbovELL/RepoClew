"""What functions and classes do. Expected effects, errors and guarantees were worked out by hand from the source."""

from __future__ import annotations

import pytest
from conftest import import_zip

from codescope.intel.flow_effects import cleaned_by, effect_of, source_of
from codescope.intel.flow_facts import function_facts

SOURCE = '''\
import subprocess
import time


class Problem(Exception):
    pass


class SmallProblem(Problem):
    pass


class Engine:
    def __init__(self, power):
        self.power = power

    def close(self):
        self.power = 0


class Car:
    """Something that drives."""

    def __init__(self):
        self.engine = Engine(5)
        self.speed = 0

    def drive(self, by=1):
        self.speed += by
        return self.speed


class FastCar(Car):
    def drive(self, by=1):
        return 200


def build():
    return Car()


def write(path, text):
    if not text:
        raise SmallProblem("nothing to write")
    with open(path, "w") as f:
        f.write(text)


def save(path, text, quiet=False):
    if quiet:
        write(path, text)
    return time.time()


def careful(path):
    try:
        save(path, "x", True)
    except Problem:
        return None


def careless(path):
    save(path, "x")


def swallow():
    try:
        raise Problem("inside")
    except Problem:
        return 1


def launch(name):
    subprocess.run(["ls", name])


def plain(a, b):
    total = a + b
    return total


def broken():
    raise Problem("nobody catches this")
'''


@pytest.fixture(scope="module")
def ask(client):
    repo = import_zip(client, {"garage.py": SOURCE}, "garage")

    def get(name: str) -> dict:
        found = client.get(f"/api/repositories/{repo['id']}/search", params={"q": name, "mode": "symbols"}).json()["symbols"]
        r = client.get(f"/api/repositories/{repo['id']}/behaviour/{next(s['id'] for s in found if s['name'] == name)}")
        assert r.status_code == 200, r.text
        return r.json()

    get.repo = repo["id"]
    return get


def at(text: str, nth: int = 1) -> int:
    return [i for i, ln in enumerate(SOURCE.splitlines(), 1) if text in ln][nth - 1]


def test_effects_come_with_the_calls_that_lead_to_them(ask):
    r = ask("careful")
    effects = {(e["kind"], e["line"]): e for e in r["effects"]}
    file = effects[("file", at("with open"))]
    assert [t["name"] for t in file["through"]] == ["save", "write"] and file["certainty"] == "verified" and file["text"].startswith("Uses files: open(")
    assert ("time", at("return time.time()")) in effects
    direct = next(e for e in ask("save")["effects"] if e["kind"] == "file")
    assert [t["name"] for t in direct["through"]] == ["write"] and [w["text"] for w in direct["when"]] == ["quiet"]


def test_errors_are_matched_with_their_handlers(ask):
    caught = next(x for x in ask("careful")["raises"] if x["type"] == "SmallProblem")
    assert caught["handled_by"]["line"] == at("except Problem", 1) and not caught["escapes"]  # through its base class
    inside = ask("swallow")["raises"][0]
    assert inside["handled_by"]["name"] == "swallow" and not inside["escapes"]
    r = ask("write")["raises"][0]
    assert r["escapes"] and r["handled_by"]["name"] == "careful" and "Other callers" in r["handled_by"]["note"] and [w["text"] for w in r["when"]] == ["not text"]


def test_a_missing_handler_is_said_with_its_limit(ask):
    r = ask("broken")
    assert r["raises"][0]["handled_by"] is None and any("No handler found" in x for x in r["limits"])


def test_a_function_without_effects_has_none(ask):
    r = ask("plain")
    assert r["effects"] == [] and r["raises"] == [] and r["changes"] == []
    assert [x["text"] for x in r["requires"]] == ["a must be given", "b must be given"] and [x["text"] for x in r["ensures"]] == ["Returns total"]
    assert any("not known" in x for x in r["limits"])


def test_checks_are_preconditions(ask):
    assert "text, otherwise it raises SmallProblem" in [x["text"] for x in ask("write")["requires"]]


def test_a_class_with_its_parts(ask):
    r = ask("Car")
    assert {m["name"] for m in r["members"]} >= {"__init__", "drive"} and {f["name"] for f in r["fields"]} == {"engine", "speed"}
    assert [(p["field"], p["symbol"]["name"]) for p in r["composition"]] == [("engine", "Engine")]
    assert [x["name"] for x in r["implementations"]] == ["FastCar"] and [x["symbol"]["name"] for x in r["created_by"]] == ["build"]
    assert [x["name"] for x in ask("Engine")["lifecycle"]] == ["__init__", "close"] and [x["stage"] for x in ask("Engine")["lifecycle"]] == ["start", "end"]
    assert [(x["name"], x["symbol"]["name"]) for x in ask("FastCar")["overrides"]] == [("drive", "drive")]


def test_another_persons_repository_is_not_found(new_client, ask):
    assert new_client("behaviour-other@example.com").get(f"/api/repositories/{ask.repo}/behaviour/1").status_code == 404


def test_a_change_to_a_copy_is_not_a_change():
    source = "package x\nfunc (r Reader) A() { r.n = 1 }\nfunc (r *Reader) B() { r.n = 1 }\nfunc (r Reader) C() { r.seen[\"a\"] = 1 }\nfunc D() bool { return atomic.LoadInt32(&mode) == 1 }\n"
    assert [[c["name"] for c in function_facts("go", source.encode(), line)["changes"]] for line in (2, 3, 4, 5)] == [[], ["r.n"], ["r.seen"], []]


@pytest.mark.parametrize(("language", "callee", "kind"), [
    ("python", "subprocess.run", "process"), ("python", "self.db.execute", "database"), ("python", "requests.post", "network"), ("python", "run", None), ("python", "items.get", None), ("javascript", "res.status(200).json", "response"), ("javascript", "fetch", "network"),
    ("go", "os.ReadFile", "file"), ("go", "c.JSON", "response"), ("java", "ownerRepository.save", "database"), ("java", "list.add", None), ("csharp", "File.ReadAllText", "file"), ("php", "$pdo->query", "database"), ("ruby", "User.find_by", "database"), ("rust", "std::fs::read", "file"), ("c", "system", "process")])
def test_effects_by_name(language, callee, kind):
    x = effect_of(language, callee)
    assert (x.kind if x else None) == kind


def test_reading_an_answer_is_not_sending_one():
    assert effect_of("typescript", "response.json", given=False) is None and effect_of("typescript", "response.json").kind == "response"
    assert source_of("python", 'request.args["q"]') == "request" and source_of("python", "requests.args") == "" and source_of("go", "os.Getenv") == "environment"
    assert "process" in cleaned_by("python", "shlex.quote")[0] and "database" not in cleaned_by("python", "shlex.quote")[0]


def _express(count: int) -> dict[str, str]:
    routes = "\n".join(f"router.get('/r{i}', function h{i}(req, res) {{ res.json({i}); }});" for i in range(count))
    return {"server.js": "const express = require('express');\nconst helmet = require('helmet');\nconst cors = require('cors');\nconst orders = require('./orders');\nconst app = express();\napp.use(helmet());\napp.use(cors());\napp.use('/orders', orders);\napp.listen(3000);\n",
            "orders.js": f"const express = require('express');\nconst router = express.Router();\nfunction signedIn(req, res, next) {{ next(); }}\nfunction getOrder(req, res) {{ res.json(1); }}\nrouter.get('/:id', signedIn, getOrder);\n{routes}\nmodule.exports = router;\n"}


@pytest.mark.parametrize("others", [1, 80])  # above sixty handlers, a check for the whole application is stored once
def test_every_check_before_a_handler_is_listed_in_order(client, others):
    repo = import_zip(client, _express(others), f"guards{others}")
    base = f"/api/repositories/{repo['id']}"
    hit = next(s for s in client.get(f"{base}/search", params={"q": "getOrder", "mode": "symbols"}).json()["symbols"])
    names = [x["name"] for x in client.get(f"{base}/behaviour/{hit['id']}").json()["guards"]]
    assert names == ["helmet", "cors", "signedIn"], names
