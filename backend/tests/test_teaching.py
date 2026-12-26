"""Lessons and documents that use the deeper analysis."""

from __future__ import annotations

import pytest
from conftest import drain, import_zip, zip_bytes
from test_compare import AFTER, BEFORE


def text(blocks: list[dict]) -> str:
    return " ".join([b.get("text", "") for b in blocks] + [str(i) for b in blocks for i in b.get("items", [])])


@pytest.fixture(scope="module")
def shop(client, bookshop):
    return f"/api/repositories/{bookshop['id']}"


def test_a_request_from_its_checks_to_its_answers(client, shop):
    r = client.get(f"{shop}/lessons/request").json()
    said = text(r["blocks"])
    assert "`create_order`" in said and "current_customer" in said and "`place_order` on line 38" in said and "with status 409" in said and "except OutOfStock" in said
    assert any("runs before" in q["prompt"] for q in r["questions"])


def test_one_value_is_followed_through_functions(client, shop):
    r = client.get(f"{shop}/lessons/value").json()
    steps = next(b for b in r["blocks"] if b["type"] == "steps")["items"]
    assert steps[0]["stage"] == "Comes in" and steps[-1]["stage"] == "Arrives" and len({s["path"] for s in steps}) > 1


def test_the_api_document_names_checks_and_answers(client, shop):
    r = client.post(f"{shop}/documents", json={"kind": "api", "ai": False})
    assert r.status_code == 200, r.text
    body = (r.json().get("content") or client.get(f"{shop}/documents/api").json()["content"])
    assert "Runs first: [current\\_customer]" in body or "Runs first: [current_customer]" in body
    assert "status `409`" in body


def test_what_changed_is_taught_and_written_down(client, shop):
    assert not any(x["key"] == "changes" for x in client.get(f"{shop}/lessons").json())  # one version
    repo = import_zip(client, BEFORE, "taught")
    client.post(f"/api/repositories/{repo['id']}/update", files={"file": ("taught.zip", zip_bytes(AFTER))})
    drain()
    base = f"/api/repositories/{repo['id']}"
    assert any(x["key"] == "changes" for x in client.get(f"{base}/lessons").json())
    lesson = client.get(f"{base}/lessons/changes").json()
    assert "`gone`" in text(lesson["blocks"]) and "does not pass c" in text(lesson["blocks"]) and lesson["questions"]
    client.post(f"{base}/documents", json={"kind": "changes", "ai": False})
    body = client.get(f"{base}/documents/changes").json()["content"]
    assert "## Likely problems" in body and "`def add(a, b)` became `def add(a, b, c)`" in body and "tests/test_tools.py" in body
