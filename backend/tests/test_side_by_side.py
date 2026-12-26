"""Two parts compared, and the files of each technology. Numbers were counted in the sample by hand."""

import pytest


@pytest.fixture(scope="module")
def base(bookshop):
    return f"/api/repositories/{bookshop['id']}"


def ask(client, base, a, b):
    r = client.get(f"{base}/side-by-side", params={"a": a, "b": b})
    assert r.status_code == 200, r.text
    return r.json()


def test_two_folders(client, base):
    d = ask(client, base, "backend/app/routes", "backend/app/services")
    a, b = d["a"], d["b"]
    assert (a["name"], b["name"]) == ("routes", "services") and a["files"] == 4 and b["files"] == 4
    assert a["endpoint_count"] > 0 and b["endpoint_count"] == 0, "routes answer, services do not"
    assert d["a_to_b"]["total"] > 0 and d["b_to_a"]["total"] == 0, "routes use services and not the other way"
    assert all(e["path"].startswith("backend/app/routes/") and e["text"] for e in d["a_to_b"]["evidence"])
    assert "backend/app/models.py" in d["shared"] and d["inside"] is False
    assert "FastAPI" in a["technologies"] and "FastAPI" not in b["technologies"]
    back = ask(client, base, "backend/app/services", "backend/app/routes")
    assert (back["a"], back["b"], back["a_to_b"], back["b_to_a"]) == (b, a, d["b_to_a"], d["a_to_b"])


def test_a_part_and_what_lies_inside_it(client, base):
    d = ask(client, base, "backend/app", "backend/app/services/checkout.py")
    assert d["inside"] is True and d["b"]["kind"] == "file" and d["b"]["files"] == 1


@pytest.mark.parametrize("key", ["nowhere", "outside:Stripe", "symbol:backend/app/main.py#app"])
def test_what_cannot_be_compared(client, base, key):
    assert client.get(f"{base}/side-by-side", params={"a": "backend/app", "b": key}).status_code == 404


def test_files_of_a_technology(client, base):
    rows = {t["id"]: t for t in client.get(f"{base}/technologies/places").json()}
    assert "backend/app/main.py" in rows["fastapi"]["paths"] and not any(p.startswith("web/") for p in rows["fastapi"]["paths"])
    assert "web/src/components/Cart.tsx" in rows["react"]["paths"] and rows["react"]["main"] is True
    there = {f["path"] for f in client.get(f"{base}/tree").json()["files"]}
    assert all(set(t["paths"]) <= there for t in rows.values())
