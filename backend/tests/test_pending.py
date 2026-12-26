"""The impact of a pasted diff. The diffs are made from the sources below, and the expected results were worked out by hand."""

from __future__ import annotations

import difflib
import time

import pytest
from conftest import import_zip

from codescope.services import patch

FILES = {
    "app/prices.py": "RATE = 3\n\n\ndef total(items, rate):\n    amount = sum(items)\n    return amount * rate\n\n\ndef label(text):\n    return text.strip()\n\n\ndef spare(x):\n    return x\n",
    "app/orders.py": "from app.prices import label, total\n\n\ndef place(items):\n    return total(items, 2)\n\n\ndef name(text):\n    return label(text)\n",
    "app/main.py": "from fastapi import FastAPI\n\nfrom app.orders import name, place\n\napp = FastAPI()\n\n\n@app.post(\"/orders\")\ndef create(items: list):\n    \"\"\"Place an order.\"\"\"\n    return place(items)\n\n\n@app.get(\"/name\")\ndef read_name(text: str):\n    return name(text)\n",
    "tests/test_prices.py": "from app.prices import total\n\n\ndef test_total():\n    assert total([1], 1) == 1\n",
    "settings.yaml": "rate: 3\n",
    "README.md": "# Shop\n\nText.\n",
}


def diff(path: str, *swaps: tuple[str, str], base: str | None = None) -> str:
    old = base if base is not None else FILES[path]
    new = old
    for a, b in swaps:
        assert a in new
        new = new.replace(a, b, 1)
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{path}", f"b/{path}"))


@pytest.fixture(scope="module")
def ask(client):
    repo = import_zip(client, FILES, "pending")["id"]

    def post(text: str) -> dict:
        r = client.post(f"/api/repositories/{repo}/impact/diff", json={"diff": text})
        assert r.status_code == 200, r.text
        return r.json()

    post.url = f"/api/repositories/{repo}/impact/diff"
    return post


def test_a_changed_body_leads_to_its_flow_its_address_and_its_test(ask):
    r = ask(diff("app/prices.py", ("sum(items)", "sum(items) + 1")))
    assert [(s["symbol"]["name"], s["change"], s["lines"]) for s in r["symbols"]] == [("total", "body", [5])]
    assert [(f["name"], f["at"]) for f in r["flows"]] == [("Place an order: POST /orders", [3])]
    assert [e["path"] for e in r["endpoints"]] == ["/orders"] and not r["endpoints"][0]["address_changes"]
    assert [(t["path"], t["how"], t["names"]) for t in r["tests"]] == [("tests/test_prices.py", "direct", ["test_total"])]
    assert r["calls"] == [] and r["unknown"] == [] and r["risk"]["level"] in ("low", "medium")


def test_a_new_parameter_shows_the_calls_that_no_longer_fit(ask):
    r = ask(diff("app/prices.py", ("total(items, rate)", "total(items, rate, tax)")))
    s = r["symbols"][0]
    assert (s["change"], s["before"], s["after"]) == ("signature", "total(items, rate)", "total(items, rate, tax)")
    assert [(c["path"], c["line"], c["test"]) for c in r["calls"]] == [("app/orders.py", 5, False), ("tests/test_prices.py", 5, True)] and "does not pass tax" in r["calls"][0]["text"]
    assert r["risk"]["level"] == "high"
    assert ask(diff("app/prices.py", ("total(items, rate)", "total(items, rate, tax=0)")))["calls"] == []


def test_a_call_that_the_diff_changes_too_is_no_alarm(ask):
    r = ask(diff("app/prices.py", ("total(items, rate)", "total(items, rate, tax)")) + diff("app/orders.py", ("total(items, 2)", "total(items, 2, 0)")) + diff("tests/test_prices.py", ("total([1], 1)", "total([1], 1, 0)")))
    assert r["calls"] == [] and {s["symbol"]["name"] for s in r["symbols"]} == {"total", "place", "test_total"} and r["tests"][0]["how"] == "changed"


def test_a_removed_function_that_is_still_used(ask):
    gone = "def label(text):\n    return text.strip()\n\n\n"
    r = ask(diff("app/prices.py", (gone, "")))
    assert [(s["symbol"]["name"], s["change"]) for s in r["symbols"]] == [("label", "removed")]
    assert ("app/orders.py", 9, "removed") in {(c["path"], c["line"], c["kind"]) for c in r["calls"]} and r["risk"]["level"] == "high"


def test_new_functions_and_prose_touch_nothing(ask):
    r = ask(diff("app/prices.py", ("def label", "def fresh(x):\n    return x\n\n\ndef label")) + diff("README.md", ("Text.", "More text.")))
    assert r["symbols"] == [] and r["outside"] == [] and r["unknown"] == [] and all(f["known"] for f in r["files"])


def test_a_line_added_at_the_end_of_a_function_belongs_to_it(ask):
    r = ask(diff("app/orders.py", ("    return label(text)\n", "    return label(text)\n    # done\n    print(text)\n")))
    assert [s["symbol"]["name"] for s in r["symbols"]] == ["name"]


def test_what_cannot_be_placed_is_not_known_and_never_low(ask):
    for text in (diff("app/prices.py", ("return amount", "return -amount"), base=FILES["app/prices.py"].replace("sum(items)", "add_up(items)")), diff("app/other.py", ("a", "b"), base="a\nc\n"), diff("app/prices.py", ("RATE = 3", "RATE = 4")), diff("settings.yaml", ("3", "4"))):
        r = ask(text)
        assert r["unknown"] and r["risk"]["level"] == "not known" and "could not be judged" in r["risk"]["reasons"][0], text
    assert [f["known"] for f in ask(diff("app/other.py", ("a", "b"), base="a\nc\n"))["files"]] == [False]


def test_a_hunk_whose_line_numbers_are_off_is_placed_by_its_lines(ask):
    text = diff("app/prices.py", ("return amount * rate", "return amount")).replace("@@ -3,7 +3,7 @@", "@@ -30,7 +30,7 @@")
    r = ask(text)
    assert "@@ -30,7" in text and r["files"][0]["moved"] == 1 and [s["symbol"]["name"] for s in r["symbols"]] == ["total"]


def test_a_changed_address_and_a_renamed_file(ask):
    r = ask(diff("app/main.py", ('"/name"', '"/names"')))
    assert [(e["path"], e["address_changes"]) for e in r["endpoints"]] == [("/name", True)] and r["risk"]["level"] != "low"
    r = ask("diff --git a/app/prices.py b/app/costs.py\nsimilarity index 100%\nrename from app/prices.py\nrename to app/costs.py\n")
    assert r["files"][0]["to_path"] == "app/costs.py" and {(c["path"], c["kind"]) for c in r["calls"]} == {("app/orders.py", "import"), ("tests/test_prices.py", "import")}


def test_the_text_is_untrusted(ask, client, new_client):
    r = ask("--- a/../../../../etc/passwd\n+++ b/../../../../etc/passwd\n@@ -1 +1 @@\n-root\n+toor\n")
    assert r["files"][0]["known"] is False and r["risk"]["level"] == "not known"
    assert ask("hello")["supported"] is False
    assert client.post(ask.url, json={"diff": "x" * 600_001}).status_code == 422 and new_client("diff-stranger@example.com").post(ask.url, json={"diff": "x"}).status_code == 404
    began = time.monotonic()
    ask("--- a/app/prices.py\n+++ b/app/prices.py\n" + "@@ -1,3 +1,3 @@\n-x\n-x\n-x\n+y\n+y\n+y\n" * 15_000)
    ask("--- a/app/prices.py\n+++ b/app/prices.py\n@@ -1,99999999 +1,99999999 @@\n" + " \n" * 250_000)
    assert time.monotonic() - began < 5


def test_reading_a_diff():
    removed_dashes = "--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1,1 @@\n--- a comment\n keep\n"
    files, cut = patch.parse(removed_dashes)
    assert not cut and len(files) == 1 and files[0].hunks[0].groups[0].old == ["-- a comment"]
    files, _ = patch.parse('diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"\nBinary files differ\n')
    assert files[0].old == "a/café.py" and "binary" in files[0].problem
    done = patch.apply(["a", "b", "c"], [patch.Hunk(2, ["b"], [patch.Group(2, ["b"], ["x", "y"])])])
    assert done.lines == ["a", "x", "y", "c"] and done.number[1:4] == [1, 2, 4]


def test_an_import_that_goes_while_its_name_stays_is_not_known(ask):
    r = ask(diff("app/orders.py", ("import label, total", "import label")))
    assert [u["text"] for u in r["unknown"]] == ["The import of total goes, and the name still stands in line 5 of the changed file."] and r["risk"]["level"] == "not known"
    r = ask(diff("app/orders.py", ("import label, total", "import label, spare, total")))
    assert r["unknown"] == [] and r["outside"][0]["kind"] == "import"
