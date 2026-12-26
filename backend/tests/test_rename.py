"""The preview of a new name: proven places go into the patch, the rest is listed, and nothing is changed."""

from __future__ import annotations

import subprocess

import pytest
from conftest import import_zip
from fastapi.testclient import TestClient

FILES = {
    "app/shop.py": "class Shop:\n    def total(self, items):\n        return sum(items)\n\n\ndef price(item):\n    \"\"\"The price of one item.\"\"\"\n    return item\n",
    "app/big.py": "from app.shop import Shop\n\n\nclass BigShop(Shop):\n    def total(self, items):\n        return super().total(items) + 1\n",
    "app/use.py": "from app.shop import price\n\n\ndef show(x):\n    # price in text\n    return price(x)\n\n\ndef twice(x):\n    return price(price(x))\n",
    "app/alias.py": "from app.shop import price as cost\n\n\ndef late(x):\n    return cost(x)",
    "app/other.py": "def price(x):\n    return 'price'\n\n\ndef own(x):\n    amount = 1\n    return price(x) + amount\n",
}


@pytest.fixture(scope="module")
def shop(client):
    return import_zip(client, FILES, "rename")["id"]


def ask(client, rid: str, path: str, name: str, to: str, status: int = 200, **more) -> dict:  # noqa: ANN003
    s = next(s for s in client.get(f"/api/repositories/{rid}/file", params={"path": path}).json()["symbols"] if s["name"] == name)
    r = client.post(f"/api/repositories/{rid}/rename", json={"symbol_id": s["id"], "name": to} | more)
    assert r.status_code == status, r.text
    return r.json()


def test_the_patch_applies_and_changes_only_what_is_proven(client, shop, tmp_path):
    d = ask(client, shop, "app/shop.py", "price", "cost_of")
    places = {(f["path"], e["line"]): e for f in d["files"] for e in f["edits"]}
    assert d["supported"] and places[("app/shop.py", 6)]["why"] == "the definition" and places[("app/use.py", 1)]["in_patch"] and places[("app/use.py", 6)]["in_patch"]
    assert not any(p == "app/other.py" for p, _ in places)  # another function with the same name
    assert places[("app/use.py", 10)]["certainty"] == "inferred" and not places[("app/use.py", 10)]["in_patch"]
    for path, text in FILES.items():
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).write_bytes(text.encode())
    done = subprocess.run(["git", "apply", "-"], input=d["patch"].encode(), cwd=tmp_path, capture_output=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "app/shop.py").read_text().count("cost_of") == 1 and (tmp_path / "app/other.py").read_text() == FILES["app/other.py"]
    assert (tmp_path / "app/alias.py").read_text() == FILES["app/alias.py"].replace("import price as", "import cost_of as")


def test_methods_that_override_each_other_keep_one_name(client, shop):
    d = ask(client, shop, "app/shop.py", "total", "sum_up")
    assert [x["path"] for x in d["together"]] == ["app/big.py"]
    assert {e["line"] for f in d["files"] if f["path"] == "app/big.py" for e in f["edits"]} >= {5, 6}


def test_names_that_cannot_be_are_refused_and_taken_ones_are_shown(client, shop):
    for to in ("1x", "a b", "class", "price"):
        d = ask(client, shop, "app/shop.py", "price", to)
        assert not d["supported"] and d["reason"] and not d["patch"]
    assert ask(client, shop, "app/shop.py", "price", "show")["conflicts"][0]["path"] == "app/use.py"


def test_a_stranger_learns_nothing(client, app, shop):
    with TestClient(app, headers={"X-RepoWeave": "1"}) as other:
        assert other.post("/api/auth/register", json={"email": "rename-stranger@example.com", "password": "a-long-password-1", "name": "S"}).status_code == 201
        assert other.post(f"/api/repositories/{shop}/rename", json={"symbol_id": 1, "name": "x"}).status_code == 404
