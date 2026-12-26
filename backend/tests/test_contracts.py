"""The fields of answers and requests on both sides. What is expected was read off the sources below by hand."""

from __future__ import annotations

import pytest
from conftest import drain, import_zip, zip_bytes

from codescope.intel import fields

FILES = {
    "api/main.py": """from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI()


class Buy(BaseModel):
    book: int
    amount: int = Field(ge=1)
    note: str = ""


class Receipt(BaseModel):
    number: int
    total: int


@app.get("/one")
def one():
    result = {"id": 1, "title": "x"}
    result["price"] = 3
    return result


@app.get("/many")
def many(page: int = 1):
    return [{"id": x, "label": "y"} for x in range(3)]


@app.post("/buy", response_model=Receipt)
def buy(order: Buy):
    if order.amount < 1:
        raise HTTPException(status_code=400, detail="no")
    return {"number": 1, "total": 2}


def build():
    return {"id": 1}


@app.get("/open")
def opened():
    return build()
""",
    "web/use.ts": """import axios from "axios";

interface Item {
  id: number;
  label: string;
  colour: string;
  size?: string;
}

export async function load() {
  const response = await fetch("/one");
  const { id, title: name, weight } = await response.json();
  return id + name + weight;
}

export async function loadMany(): Promise<Item[]> {
  const response = await fetch("/many?page=2&sort=up");
  return response.json();
}

export async function show() {
  const items = await loadMany();
  return items.map((item) => item.id + item.missing);
}

export async function purchase() {
  const { data } = await axios.post("/buy", { book: 1, coupon: "x" });
  const again = await axios.post("/buy", { book: 1, amount: 2 });
  return data.number + data.sum + again.data.total + again.data.tax;
}

export function chained() {
  fetch("/one").then((r) => r.json()).then((d) => console.log(d.price, d.cost, d.message));
}

export async function free() {
  const response = await fetch("/open");
  const body = await response.json();
  return body.anything;
}
""",
    "tests/test_one.py": """from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_one():
    response = client.get("/one")
    assert response.json()["title"] == "x"
    assert response.json().get("gone") is None
""",
}
AFTER = FILES | {
    "api/main.py": FILES["api/main.py"].replace('"title": "x"', '"name": "x"').replace("    total: int\n", "    amount: int\n").replace("return {\"number\": 1, \"total\": 2}", "return {\"number\": 1, \"amount\": 2}").replace("    note: str = \"\"\n", "    note: str\n"),
}


@pytest.fixture(scope="module")
def repo(client):
    return import_zip(client, FILES, "fields")["id"]


@pytest.fixture(scope="module")
def sides(client, repo):
    def ask(handler: str) -> dict:
        s = next(s for s in client.get(f"/api/repositories/{repo}/search", params={"q": handler, "mode": "symbols"}).json()["symbols"] if s["name"] == handler)
        r = client.get(f"/api/repositories/{repo}/impact/{s['id']}")
        assert r.status_code == 200, r.text
        return r.json()["contracts"][0]["fields"]

    return ask


def read_by(x: dict) -> dict[str, list[tuple]]:
    return {f["name"]: [(p["path"].rsplit("/", 1)[-1], p["line"]) for p in f["read_by"]] for f in x["answer"]["fields"]}


def test_reads_through_destructuring_callbacks_and_tests(sides):
    x = sides("one")
    assert x["answer"]["complete"] and read_by(x) == {"id": [("use.ts", 12)], "title": [("use.ts", 12), ("test_one.py", 10)], "price": [("use.ts", 33)], "detail": []}
    assert [(u["name"], u["line"]) for u in x["answer"]["unmatched"]] == [("weight", 12), ("cost", 33)]  # message is common, .get("gone") allows for a missing field
    assert all(u["certainty"] == "inferred" for u in x["answer"]["unmatched"])


def test_reads_after_a_return_and_the_type_that_the_caller_expects(sides):
    x = sides("many")
    assert [(u["name"], u["declared"]) for u in x["answer"]["unmatched"]] == [("missing", False), ("colour", True)]  # size is optional
    assert [(u["name"], u["kind"], u["where"]) for u in x["request"]["unmatched"]] == [("sort", "sent, not read", "query")]


def test_a_typed_answer_and_a_typed_request(sides):
    x = sides("buy")
    assert {f["name"]: f["source"] for f in x["answer"]["fields"]} == {"number": "type", "total": "type", "detail": "framework"} and [u["name"] for u in x["answer"]["unmatched"]] == ["sum", "tax"]
    assert {(f["name"], f["required"]) for f in x["request"]["fields"]} == {("book", True), ("amount", True), ("note", False)}
    assert [(u["name"], u["kind"], u["line"]) for u in x["request"]["unmatched"]] == [("coupon", "sent, not read", 27), ("amount", "read, not sent", 27)]


def test_an_answer_that_is_built_elsewhere_gives_no_alarm(sides):
    x = sides("opened")
    assert not x["answer"]["complete"] and x["answer"]["unmatched"] == [] and "elsewhere" in x["limits"][0]


def test_a_field_that_went_and_is_still_read_is_a_risk(client, repo):
    assert client.post(f"/api/repositories/{repo}/update", files={"file": ("fields.zip", zip_bytes(AFTER))}).status_code == 202
    drain()
    risks = client.get(f"/api/repositories/{repo}/compare", params={"from": 1, "to": 2}).json()["risks"]
    gone = {(r["path"], r["line"]): r for r in risks if r["kind"] == "removed answer field"}
    assert set(gone) == {("web/use.ts", 12), ("web/use.ts", 29)}
    assert gone[("web/use.ts", 12)]["text"].startswith("GET /one no longer answers with title (new: name), but 2 places") and gone[("web/use.ts", 12)]["certainty"] == "inferred"
    assert [(r["line"], r["text"]) for r in risks if r["kind"] == "missing request field"] == [(27, "POST /buy needs note, and this request does not send it."), (28, "POST /buy needs note, and this request does not send it.")]


@pytest.mark.parametrize(("language", "source", "keys", "whole"), [
    ("python", "def h():\n    out = {'a': 1}\n    out['b'] = 2\n    return jsonify(out), 201\n", ["a", "b"], True),
    ("python", "def h():\n    out = {'a': 1}\n    fill(out)\n    return out\n", ["a"], False),
    ("python", "def h():\n    return {**base, 'a': 1}\n", ["a"], False),
    ("python", "def h():\n    return {name: 1, 'a': 1}\n", ["a"], False),
    ("javascript", "function h(req, res) {\n  const out = { a: 1, b };\n  res.status(200).json(out);\n}\n", ["a", "b"], True),
    ("javascript", "function h(req, res) {\n  res.json({ a: 1, ...rest });\n}\n", ["a"], False),
    ("go", "package m\nfunc H(c *gin.Context) {\n\tc.JSON(http.StatusOK, gin.H{\"a\": 1, \"b\": x})\n}\n", ["a", "b"], True),
    ("php", "<?php\nfunction h() {\n  return response()->json(['a' => 1, 'b' => $x], 200);\n}\n", ["a", "b"], True),
])
def test_keys_of_an_answer(language, source, keys, whole):
    line = 2 if language in ("go", "php") else 1
    [a] = fields.answers(language, source.encode(), line, True)["answers"]
    assert ([k["name"] for k in a["keys"]], not a["open"], a["outcome"]) == (keys, whole, "success")


def test_what_a_handler_reads_from_the_request():
    source = b"function h(req, res) {\n  const { a, b = 1, c: d } = req.body;\n  use(req.query.page || 1);\n}\n"
    r = fields.received("javascript", source, 1)
    assert [(k["name"], k["optional"]) for k in r["body"]["keys"]] == [("a", False), ("b", True), ("c", False)] and not r["body"]["open"] and [(k["name"], k["optional"]) for k in r["query"]["keys"]] == [("page", True)]
    assert fields.received("javascript", b"function h(req, res) {\n  save(req.body);\n}\n", 1)["body"]["open"]
