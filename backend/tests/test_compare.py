"""Two versions of one repository. The expected changes and risks follow from the two sources below."""

from __future__ import annotations

import pytest
from conftest import drain, import_zip, zip_bytes

COMMON = {
    "app/same.py": "def untouched():\n    return 1\n",
    "web/api.ts": "export async function load() {\n  return fetch(\"/items\");\n}\n\nexport async function drop() {\n  return fetch(\"/items/1\", { method: \"DELETE\" });\n}\n",
}
BEFORE = COMMON | {
    "app/tools.py": "def add(a, b):\n    return a + b\n\n\ndef old_name(values):\n    total = 0\n    for v in values:\n        total += v\n    return total\n\n\ndef gone(x):\n    return x\n\n\ndef traveller(x):\n    y = x * 2\n    z = y + 1\n    return z\n\n\ndef steady(x):\n    return x + 1\n",
    "app/use.py": "from app.tools import add, gone, steady\n\n\ndef run():\n    return add(1, 2)\n\n\ndef broken():\n    return gone(3)\n\n\ndef calm():\n    return steady(1)\n",
    "app/main.py": "from fastapi import FastAPI\n\nfrom app.use import run\n\napp = FastAPI()\n\n\n@app.get(\"/items\")\ndef items():\n    return run()\n\n\n@app.delete(\"/items/{item_id}\")\ndef remove(item_id: int):\n    return item_id\n",
    "app/models.py": "from sqlalchemy.orm import Mapped, mapped_column\n\nfrom app.db import Base\n\n\nclass Item(Base):\n    __tablename__ = \"items\"\n    id: Mapped[int] = mapped_column(primary_key=True)\n    label: Mapped[str]\n    price: Mapped[int]\n",
    "app/db.py": "from sqlalchemy.orm import DeclarativeBase\n\n\nclass Base(DeclarativeBase):\n    pass\n",
    "app/report.py": "from app.models import Item\n\n\ndef line(item: Item):\n    return item.label\n",
    "app/moved_file.py": "def in_moved_file():\n    return \"the same text as before\"\n",
    "app/edited.py": "def first():\n    return \"one\"\n\n\ndef second():\n    return \"two\"\n\n\ndef third():\n    return \"three\"\n",
    "tests/test_tools.py": "from app.tools import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
}
AFTER = COMMON | {
    "app/tools.py": "def add(a, b, c):\n    return a + b + c\n\n\ndef new_name(values):\n    total = 0\n    for v in values:\n        total += v\n    return total\n\n\ndef steady(x):\n    return x + 2\n\n\ndef fresh():\n    return 0\n",
    "app/other.py": "def traveller(x):\n    y = x * 2\n    z = y + 1\n    return z\n",
    "app/use.py": BEFORE["app/use.py"],
    "app/main.py": BEFORE["app/main.py"].split("\n\n\n@app.delete")[0] + "\n\n\n@app.post(\"/items\")\ndef create():\n    return 1\n",
    "app/models.py": BEFORE["app/models.py"].replace("    label: Mapped[str]\n", ""),
    "app/db.py": BEFORE["app/db.py"],
    "app/report.py": BEFORE["app/report.py"],
    "app/deeper/moved_file.py": BEFORE["app/moved_file.py"],
    "app/edited_and_moved.py": BEFORE["app/edited.py"].replace("three", "3"),
    "tests/test_tools.py": BEFORE["tests/test_tools.py"],
}


@pytest.fixture(scope="module")
def repo(client):
    r = import_zip(client, BEFORE, "twice")
    assert client.get(f"/api/repositories/{r['id']}/compare").status_code == 404  # one version only
    assert client.post(f"/api/repositories/{r['id']}/update", files={"file": ("twice.zip", zip_bytes(AFTER))}).status_code == 202
    drain()
    return r["id"]


@pytest.fixture(scope="module")
def result(client, repo):
    r = client.get(f"/api/repositories/{repo}/compare", params={"from": 1, "to": 2})
    assert r.status_code == 200, r.text
    return r.json()


def test_files_and_guessed_renames(result):
    assert {(f["path"], f["change"], f["from_path"]) for f in result["files"]} == {
        ("app/tools.py", "changed", ""), ("app/main.py", "changed", ""), ("app/models.py", "changed", ""), ("app/other.py", "added", ""), ("app/deeper/moved_file.py", "renamed", "app/moved_file.py"), ("app/edited_and_moved.py", "renamed", "app/edited.py")}
    sure = {f["path"]: f["certainty"] for f in result["files"] if f["change"] == "renamed"}
    assert sure == {"app/deeper/moved_file.py": "verified", "app/edited_and_moved.py": "inferred"}


def test_symbols(result):
    got = {(s["change"], s["symbol"]["name"]) for s in result["symbols"]}
    assert got >= {("signature", "add"), ("body", "steady"), ("body", "third"), ("added", "fresh"), ("removed", "gone"), ("moved", "traveller"), ("moved", "new_name"), ("removed", "remove"), ("added", "create"), ("body", "Item")}
    assert not {n for _, n in got} & {"untouched", "in_moved_file", "run", "items", "first", "second"}
    by = {s["symbol"]["name"]: s for s in result["symbols"]}
    assert (by["add"]["before"], by["add"]["after"]) == ("def add(a, b)", "def add(a, b, c)")
    assert by["traveller"]["before"] == "app/tools.py: traveller" and by["traveller"]["after"] == "app/other.py: traveller" and by["traveller"]["certainty"] == "verified"
    assert by["new_name"]["renamed"] and by["new_name"]["before"].endswith("old_name") and by["new_name"]["certainty"] == "inferred" and not by["traveller"]["renamed"]


def test_endpoints(result):
    assert {(e["change"], e["method"], e["path"]) for e in result["endpoints"]} == {("removed", "DELETE", "/items/{item_id}"), ("added", "POST", "/items")}


def test_likely_problems_have_reasons(result):
    risks = {(r["kind"], r["path"], r["line"]): r for r in result["risks"]}
    fit = risks[("call does not fit", "app/use.py", 5)]
    assert fit["level"] == "high" and "does not pass c" in fit["text"] and ("call does not fit", "tests/test_tools.py", 5) in risks
    gone = next(r for r in result["risks"] if r["kind"] == "removed symbol")
    assert gone["path"] == "app/use.py" and gone["level"] == "high" and gone["text"].startswith("gone was removed")
    assert risks[("removed field", "app/report.py", 5)]["text"].startswith("The field label was removed from Item, which is stored data")
    assert next(r for r in result["risks"] if r["kind"] == "removed endpoint")["path"] == "web/api.ts"
    assert not any("traveller" in r["text"] or "in_moved_file" in r["text"] for r in result["risks"])


def test_what_is_affected_and_which_tests_to_run(result):
    assert {(a["symbol"].get("name"), a["uses"]) for a in result["affected"]} >= {("run", "add"), ("calm", "steady")}
    assert result["tests"] == [{"path": "tests/test_tools.py", "uses": ["add"]}]
    assert result["counts"]["files"] == 6 and not result["truncated"] and result["limits"]


def test_the_other_way_round_and_wrong_numbers(client, repo, new_client):
    base = f"/api/repositories/{repo}/compare"
    r = client.get(base, params={"from": 2, "to": 1}).json()
    assert ("removed", "fresh") in {(s["change"], s["symbol"]["name"]) for s in r["symbols"]} and r["from"] == 2
    assert client.get(base).json()["to"] == 2
    assert client.get(base, params={"from": 1, "to": 9}).status_code == 404 and client.get(base, params={"from": 1, "to": 1}).status_code == 404
    assert new_client("compare-other@example.com").get(base).status_code == 404
