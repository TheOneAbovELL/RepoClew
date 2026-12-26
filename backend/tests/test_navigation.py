"""Definitions, references, symbol search and owners."""

from __future__ import annotations

import pytest
from conftest import import_zip

FILES = {
    "app/tax.py": '"""Tax."""\n\n\ndef total(prices):\n    return sum(prices)\n\n\nclass Cart:\n    def __init__(self, items):\n        self.items = items\n\n    def total(self):\n        return total(self.items)\n',
    "app/shop.py": "from app.tax import Cart, total\n\n\ndef direct(prices):\n    return total(prices)\n\n\ndef hidden(total):\n    return total([1])\n\n\ndef looped(xs):\n    for total in xs:\n        print(total)\n\n\ndef made():\n    # total is explained here\n    text = 'total'\n    return Cart([1]), text\n",
    "app/twice.py": "from app.tax import Cart, total\n\n\ndef twice(a, b):\n    first = total(a)\n    second = total(b)\n    return first + second + b.total()\n",
    "app/plain.py": "def describe(x):\n    return x.total\n",
    "lib/far.py": "from app.tax import total\n\n\ndef far(p):\n    return total(p)\n",
    "tests/test_tax.py": "from app.tax import total\n\n\ndef test_total():\n    assert total([1]) == 1\n",
    "web/save.js": "export function save(x) { return x; }\n\nexport function direct() {\n  return save(1);\n}\n\nexport function hidden(save) {\n  return save(2);\n}\n\nexport function local(cart) {\n  const save = cart.pick();\n  save(3);\n  return () => save(4);\n}\n",
    "java/Box.java": "class Box {\n  void save() { }\n  void direct() {\n    save();\n  }\n  void hidden(Runnable save) {\n    save.run();\n  }\n  void local() {\n    Runnable save = null;\n    save.run();\n  }\n}\n",
    "go/box.go": "package box\n\nfunc save() {}\n\nfunc direct() {\n\tsave()\n}\n\nfunc hidden(save func()) {\n\tsave()\n}\n\nfunc local() {\n\tsave := func() {}\n\tsave()\n}\n",
    "names.py": "def handle_user_exception():\n    pass\n\n\ndef user():\n    pass\n\n\ndef User():\n    pass\n\n\ndef user_name():\n    pass\n\n\ndef load_user():\n    pass\n\n\ndef loadUserData():\n    pass\n\n\ndef superuser():\n    pass\n",
    "words.txt": "subtotals\n",
    ".github/CODEOWNERS": "# who\n*  @org/all\n/app/  @anna ben@example.com\ntests/  @qa\n/app/plain.py\n",
}


@pytest.fixture(scope="module")
def repo(client):
    return import_zip(client, FILES, "nav")


@pytest.fixture(scope="module")
def ask(client, repo):
    def get(route: str, **params):
        r = client.get(f"/api/repositories/{repo['id']}/{route}", params=params)
        assert r.status_code == 200, r.text
        return r.json()
    return get


@pytest.mark.parametrize("path,line,name,expect", [
    ("app/shop.py", 5, "total", ("app/tax.py", 4, "function", "verified")),
    ("app/shop.py", 9, "total", ("app/shop.py", 8, "parameter", "verified")),
    ("app/shop.py", 14, "total", ("app/shop.py", 13, "variable", "verified")),
    ("web/save.js", 4, "save", ("web/save.js", 1, "function", "verified")),
    ("web/save.js", 8, "save", ("web/save.js", 7, "parameter", "verified")),
    ("web/save.js", 13, "save", ("web/save.js", 12, "variable", "verified")),
    ("web/save.js", 14, "save", ("web/save.js", 12, "variable", "verified")),
    ("java/Box.java", 4, "save", ("java/Box.java", 2, "method", "verified")),
    ("java/Box.java", 7, "save", ("java/Box.java", 6, "parameter", "verified")),
    ("java/Box.java", 11, "save", ("java/Box.java", 10, "variable", "verified")),
    ("go/box.go", 6, "save", ("go/box.go", 3, "function", "verified")),
    ("go/box.go", 10, "save", ("go/box.go", 9, "parameter", "verified")),
    ("go/box.go", 15, "save", ("go/box.go", 14, "variable", "verified")),
])
def test_a_local_name_hides_a_function(ask, path, line, name, expect):
    r = ask("definition", path=path, line=line, name=name)
    d = r["definition"]
    assert (d["path"], d["start"], d["kind"], r["certainty"]) == expect
    assert (d["id"] is None) == (d["kind"] in ("parameter", "variable"))


def test_only_the_line_itself_proves_a_definition(ask):
    elsewhere = ask("definition", path="app/shop.py", line=18, name="total")  # a comment
    assert elsewhere["definition"]["path"] == "app/tax.py" and elsewhere["certainty"] == "inferred"
    member = ask("definition", path="app/plain.py", line=2, name="total")
    assert member["certainty"] == "inferred" and len(member["candidates"]) == 2
    assert ask("definition", path="app/tax.py", line=12, name="total")["provenance"] == "defined here"
    assert ask("definition", path="app/plain.py", line=2, name="nothing") == {"definition": None}


def test_references_keep_uses_and_mentions_apart(ask):
    r = ask("references", path="app/tax.py", line=4, name="total")
    assert r["symbol"]["path"] == "app/tax.py" and r["symbol"]["kind"] == "function"
    by = {f["path"]: f for f in r["files"]}
    assert [f["path"] for f in r["files"] if f["links"]] == ["app/tax.py", "app/shop.py", "app/twice.py", "lib/far.py", "tests/test_tax.py"]  # near first, tests last
    assert [(x["line"], x["kind"], x["certainty"], x["text"]) for x in by["app/shop.py"]["links"] if x["certainty"] == "verified"] == [(5, "calls", "verified", "return total(prices)")]
    assert [x["kind"] for x in by["tests/test_tax.py"]["links"]] == ["calls"]  # the tests row repeats it
    assert set(r["counts"]) == {"calls"} and r["links"] == sum(len(f["links"]) for f in r["files"])
    mentioned = {(f["path"], m["line"]) for f in r["files"] for m in f["mentions"]}
    assert ("app/plain.py", 2) in mentioned
    assert not mentioned & {("app/shop.py", 18), ("app/shop.py", 19), ("app/shop.py", 5), ("app/tax.py", 12)}  # comment, text, a use, another definition
    assert by["app/shop.py"]["owner"] == {"owners": ["@anna", "ben@example.com"], "path": ".github/CODEOWNERS", "line": 3}


def test_one_row_stands_for_the_same_call_further_down(ask):
    d = ask("definition", path="app/twice.py", line=6, name="total")
    assert d["definition"]["kind"] == "function" and d["certainty"] == "verified"
    assert ask("definition", path="app/twice.py", line=7, name="total")["certainty"] == "inferred"  # taken from a value: something else
    f = next(f for f in ask("references", path="app/tax.py", line=4, name="total")["files"] if f["path"] == "app/twice.py")
    assert [x["line"] for x in f["links"]] == [5, 6] and f["total"] == 2 and [m["line"] for m in f["mentions"]] == [1, 7]


def test_references_can_be_narrowed(ask):
    sid = ask("search", q="total", mode="symbols")["symbols"]
    sid = next(s["id"] for s in sid if s["kind"] == "function")
    assert [f["path"] for f in ask("references", symbol_id=sid, file="LIB/")["files"]] == ["lib/far.py"]
    only = ask("references", symbol_id=sid, kind="mention")
    assert only["links"] == 0 and only["mentions"] and all(not f["links"] for f in only["files"])
    assert ask("references", symbol_id=sid, kind="calls")["mentions"] == 0
    assert ask("references", symbol_id=sid, page=2)["files"] == []
    made = ask("references", path="app/tax.py", line=8, name="Cart")
    assert ("app/shop.py", 20) in {(f["path"], x["line"]) for f in made["files"] for x in f["links"]}


def test_references_of_a_local_variable_stay_in_its_function(ask):
    r = ask("references", path="web/save.js", line=13, name="save")
    assert r["symbol"]["id"] is None and [f["path"] for f in r["files"]] == ["web/save.js"]
    assert {x["line"] for x in r["files"][0]["links"]} == {12, 13, 14} and r["mentions"] == 0


def test_references_need_a_place(client, repo):
    assert client.get(f"/api/repositories/{repo['id']}/references").status_code == 422
    assert client.get(f"/api/repositories/{repo['id']}/references", params={"symbol_id": 2**62}).status_code == 404


def test_references_belong_to_their_owner(new_client, repo):
    assert new_client("stranger-nav@example.com").get(f"/api/repositories/{repo['id']}/references", params={"symbol_id": 1}).status_code == 404


def test_symbols_are_found_by_name_word_and_initials(ask):
    names = [s["name"] for s in ask("search", q="user", mode="symbols")["symbols"]]
    assert names[:3] == ["user", "User", "user_name"] and names[-1] == "superuser"
    assert set(names[3:-1]) == {"load_user", "loadUserData", "handle_user_exception"}
    assert ask("search", q="hue", mode="symbols")["symbols"][0]["name"] == "handle_user_exception"
    assert ask("search", q="lUD", mode="symbols")["symbols"][0]["name"] == "loadUserData"


def test_text_search_puts_whole_words_first(ask):
    files = ask("search", q="total", mode="text")["text"]["files"]
    assert files[-1]["path"] == "words.txt" and not files[-1]["matches"][0]["whole"]
    assert all(any(m["whole"] for m in f["matches"]) for f in files[:-1])


def test_owners_of_a_file_and_of_a_change(ask):
    assert ask("file", path="app/tax.py")["owner"]["owners"] == ["@anna", "ben@example.com"]
    assert ask("file", path="app/plain.py")["owner"] is None  # the last rule names nobody
    assert ask("file", path="lib/far.py")["owner"] == {"owners": ["@org/all"], "path": ".github/CODEOWNERS", "line": 2}
    sid = next(s["id"] for s in ask("search", q="total", mode="symbols")["symbols"] if s["kind"] == "function")
    im = ask(f"impact/{sid}")
    assert im["owner"]["line"] == 3 and {(tuple(o["owners"]), o["line"]) for o in im["owners"]} >= {(("@org/all",), 2), (("@qa",), 4)}


def test_owner_rules():
    from codescope.intel.ownership import read_owners

    def owners(rules: str, path: str) -> list[str]:
        return (read_owners("CODEOWNERS", rules.encode()).of(path) or {"owners": []})["owners"]

    assert owners("docs/* @a", "docs/x.md") == ["@a"] and owners("docs/* @a", "docs/in/x.md") == []
    assert owners("/build/ @a", "src/build/x") == [] and owners("build/ @a", "src/build/x") == ["@a"]
    assert owners("/src/**/x.py @a", "src/a/b/x.py") == ["@a"] and owners("*.js @a", "a/b.js.py") == []
    assert owners("a\\ b/ @a", "a b/x") == ["@a"]
    gitlab = "* @all\n[Docs][2] @writers\ndocs/\n!docs/private.md\n^[Code]\n*.py @dev\n"
    assert owners(gitlab, "docs/x.py") == ["@all", "@writers", "@dev"] and owners(gitlab, "docs/private.md") == ["@all"]
    assert owners("*a" * 200 + " @a", "a" * 800 + "b") == []  # hostile patterns cost little
