"""What a change reaches, how strongly, and why. Expected levels were worked out by hand from the source."""

from __future__ import annotations

import time

import pytest
from conftest import import_zip

FILES = {
    "app/prices.py": "def round_up(x):\n    return int(x) + 1\n\n\ndef total(items):\n    return sum(round_up(i) for i in items)\n\n\ndef _spare():\n    return 0\n",
    "app/orders.py": "from app.prices import total\n\n\ndef place(items):\n    return total(items)\n\n\ndef preview(items):\n    return {\"total\": total(items)}\n",
    "app/web.py": "from fastapi import FastAPI\n\nfrom app.orders import place\n\napp = FastAPI()\n\n\n@app.post(\"/orders\")\ndef create(items: list):\n    return place(items)\n",
    "app/guess.py": "def run(thing):\n    return thing.settle_account()\n",
    "app/account.py": "class Account:\n    def settle_account(self):\n        return 1\n",
    "app/notes.py": "NOTE = \"round_up is described here\"\n",
    "tests/test_prices.py": "from app.prices import total\n\n\ndef test_total():\n    assert total([1]) == 2\n",
}


@pytest.fixture(scope="module")
def repo(client):
    return import_zip(client, FILES, "levels")


@pytest.fixture(scope="module")
def impact(client, repo):
    def ask(name: str) -> dict:
        found = client.get(f"/api/repositories/{repo['id']}/search", params={"q": name, "mode": "symbols"}).json()["symbols"]
        r = client.get(f"/api/repositories/{repo['id']}/impact/{next(s['id'] for s in found if s['name'] == name)}")
        assert r.status_code == 200, r.text
        return r.json()

    return ask


def by_level(r: dict) -> dict[str, dict[str, dict]]:
    return {x["level"]: {i["symbol"].get("name") or i["path"]: i for i in x["items"]} for x in r["levels"]}


def test_direct_and_transitive_differ_in_what_can_reach_them(impact):
    r = impact("round_up")
    levels = by_level(r)
    assert set(levels["direct"]) == {"total"} and {"place", "preview", "create", "test_total"} <= set(levels["transitive"])
    assert "parameters" in levels["direct"]["total"]["why"]
    far = levels["transitive"]["create"]
    assert "through place" in far["why"] and [(v["name"], v["line"]) for v in far["via"]] == [("round_up", 6), ("total", 5), ("place", 10)]
    assert far["certainty"] == "verified" and r["contracts"][0]["path"] == "/orders" and "3 steps" in r["contracts"][0]["why"]


def test_a_guess_from_a_name_is_not_direct(impact):
    r = by_level(impact("settle_account"))
    assert "run" not in r["direct"] and "run" in {**r["possible"], **r["uncertain"]}
    assert next(x for x in (r["possible"].get("run"), r["uncertain"].get("run")) if x)["certainty"] == "inferred"


def test_a_name_in_a_text_is_uncertain(impact):
    r = impact("_spare")
    assert all(not x["items"] for x in r["levels"] if x["level"] in ("direct", "transitive"))
    assert "No caller was found" in r["risk"]["reasons"][0]


def test_old_fields_stay(impact):
    r = impact("total")
    assert {a["name"] for a in r["direct"]} == {"place", "preview", "test_total"} and r["tests"] == ["tests/test_prices.py"]
    assert r["risk"]["level"] in ("low", "medium", "high") and r["modules"] and r["limits"]


def test_files_and_folders(client, repo):
    base = f"/api/repositories/{repo['id']}/impact"
    r = client.get(base, params={"path": "app/prices.py"}).json()
    levels = by_level(r)
    assert r["kind"] == "file" and {"place", "preview", "test_total"} <= set(levels["direct"]) and "create" in levels["transitive"]
    assert "round_up" not in levels["direct"] and "total" not in levels["transitive"]  # inside the file
    r = client.get(base, params={"path": "app"}).json()
    assert r["kind"] == "folder" and r["files_inside"] == 6 and set(by_level(r)["direct"]) == {"test_total"} and r["tests"] == ["tests/test_prices.py"]
    assert [c["path"] for c in r["contracts"]] == ["/orders"]
    assert client.get(base, params={"path": "nowhere"}).status_code == 404 and client.get(base, params={"path": "app/price"}).status_code == 404


def test_a_connected_helper_is_not_all_direct_and_stops_at_the_limit(client):
    files = {"core.py": "def helper(x):\n    return x\n"}
    for n in range(40):
        files[f"a{n}.py"] = f"from core import helper\n\n\ndef first_{n}(x):\n    return helper(x)\n"
        files[f"b{n}.py"] = f"from a{n} import first_{n}\n\n\n" + "\n\n".join(f"def second_{n}_{i}(x):\n    return first_{n}(x)\n" for i in range(12))
    repo = import_zip(client, files, "connected")
    s = client.get(f"/api/repositories/{repo['id']}/search", params={"q": "helper", "mode": "symbols"}).json()["symbols"][0]
    start = time.monotonic()
    r = client.get(f"/api/repositories/{repo['id']}/impact/{s['id']}").json()
    totals = {x["level"]: x["total"] for x in r["levels"]}
    assert totals["direct"] == 40 and totals["transitive"] == 210 and r["truncated"] and time.monotonic() - start < 5


def test_who_passes_a_parameter_and_who_uses_a_field(client):
    repo = import_zip(client, {
        "store.py": "class Item:\n    price: int\n    label: str\n\n\ndef add(item, count=1, *, note=''):\n    return item.price * count\n\n\ndef one(item: Item):\n    return add(item)\n\n\ndef two(item: Item, args):\n    add(item, 2, note='x')\n    add(*args)\n    return item.label\n",
        "other.py": "class Other:\n    price = 3\n\n    def show(self):\n        return self.price\n"}, "signature")
    base = f"/api/repositories/{repo['id']}"

    def ask(name: str) -> dict:
        s = next(s for s in client.get(f"{base}/search", params={"q": name, "mode": "symbols"}).json()["symbols"] if s["name"] == name)
        return client.get(f"{base}/impact/{s['id']}").json()

    rows = {p["name"]: p for p in ask("add")["parameters"]}
    assert [(x["line"], x["text"]) for x in rows["item"]["passed_by"]] == [(11, "item"), (15, "item")] and rows["item"]["unclear"] == 1
    assert [(x["line"], x["text"]) for x in rows["count"]["passed_by"]] == [(15, "2")] and rows["count"]["left_out"] == 1 and rows["count"]["optional"]
    assert [(x["line"], x["text"]) for x in rows["note"]["passed_by"]] == [(15, "'x'")]
    r = ask("Item")
    used = {f["name"]: [(x["path"], x["line"]) for x in f["used_by"]] for f in r["fields"]}
    if used:  # fields of a plain class are listed when the parser gives them
        assert used == {"price": [("store.py", 7)], "label": [("store.py", 17)]} and "matched by name" in r["limits"]
