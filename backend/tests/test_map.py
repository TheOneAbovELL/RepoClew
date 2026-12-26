"""The map and the ways between its parts. The expected boxes, links and numbers were worked out by hand from the source."""

from __future__ import annotations

import pytest
from conftest import import_zip

from codescope.intel import hierarchy
from codescope.services import map as maps

FILES = {
    "app/main.py": "from app.orders import place\nfrom app.store import save\n\n\ndef run():\n    place()\n    save()\n",
    "app/orders.py": "from app.store import save\n\n\ndef place():\n    save()\n",
    "app/store.py": "def save():\n    pass\n\n\ndef load():\n    pass\n",
    "app/util.py": "def spare():\n    pass\n",
    "web/a.py": "from web.b import pong\n\n\ndef ping():\n    pong()\n",
    "web/b.py": "from web.a import ping\n\n\ndef pong():\n    ping()\n",
    "tests/test_orders.py": "from app.orders import place\n\n\ndef test_place():\n    place()\n",
    "tests/helpers.py": "def helper():\n    pass\n",
}


@pytest.fixture(scope="module")
def base(client):
    return f"/api/repositories/{import_zip(client, FILES, 'mapped')['id']}"


def read(client, base: str, path: str = "map", **params: str) -> dict:
    r = client.get(f"{base}/{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def boxes(m: dict) -> dict[str, dict]:
    return {n["key"]: n for n in m["nodes"]}


def lines(m: dict) -> dict[tuple[str, str], dict]:
    return {(e["source"], e["target"]): e for e in m["edges"]}


# ---- the tree -------------------------------------------------------------------------------------------------------------
def files(*paths: str) -> list[tuple[int, str, int, str]]:
    return [(i, p, 10, "") for i, p in enumerate(paths, 1)]


def test_chains_are_shortened_single_files_move_up_and_manifests_make_packages():
    t = hierarchy.build("r", files("src/main/java/a.java", "src/main/java/b.java", "lib/only/x.py", "lib/y.py", "pkg/package.json", "pkg/src/i.js"), {"pkg": ("shop", "package.json")}, {})
    assert {(c.key, c.kind, c.label) for c in t.root.children} == {("src/main/java", "folder", "src/main/java"), ("lib", "folder", "lib"), ("package:pkg", "package", "shop")}
    assert [c.label for c in t.by_key["lib"].children] == ["only/x.py", "y.py"]  # "only" held one file
    assert t.by_key["lib/only/x.py"].parent.key == "lib" and t.by_key["package:pkg"].lines == 20


def clusters(extra: int = 0) -> tuple[list, dict]:
    paths = [f"big/a{i:02}.py" for i in range(15 + extra)] + [f"big/b{i:02}.py" for i in range(15)]
    made = files(*paths)
    of = {p: i for i, p, _, _ in made}
    links = {(of[f"big/{g}{i:02}.py"], of[f"big/{g}00.py"]): 1 for g in "ab" for i in range(1, 15)}
    if extra:
        links[(of["big/a15.py"], of["big/a00.py"])] = 1
    return made, links


def test_a_wide_folder_is_split_by_links_and_its_keys_survive_a_new_file():
    made, links = clusters()
    groups = hierarchy.build("r", made, {}, links).by_key["big"].children
    assert [(g.key, g.files) for g in groups] == [("group:big:a00.py", 15), ("group:big:b00.py", 15)]
    assert "inferred" in groups[0].reason
    again = hierarchy.build("r", list(reversed(made)), {}, links).by_key["big"].children
    assert sorted(g.key for g in again) == sorted(g.key for g in groups)
    more, more_links = clusters(extra=1)
    assert [(g.key, g.files) for g in hierarchy.build("r", more, {}, more_links).by_key["big"].children] == [("group:big:a00.py", 16), ("group:big:b00.py", 15)]


def test_files_without_links_are_grouped_by_name_and_no_box_holds_too_many():
    t = hierarchy.build("r", files(*(f"d/f{i:03}.txt" for i in range(900))), {}, {})
    assert all(len(n.children) <= hierarchy.MAX_CHILDREN for n in t.by_key.values())
    assert len(t.leaf) == 900 and len(t.by_key["d"].children) > 1


def test_communities_are_connected_and_the_same_on_every_run():
    edges = [(0, 1, 5), (1, 2, 5), (0, 2, 5), (3, 4, 5), (4, 5, 5), (3, 5, 5), (2, 3, 1)]
    assert hierarchy.communities(7, edges) == [0, 0, 0, 1, 1, 1, 2]


def test_only_links_that_a_longer_way_says_are_implied_and_circles_stay():
    links = [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d"), ("d", "c"), ("b", "d")]
    # a→c follows from a→b→c. Both links of the circle stay, and so do both links into it: which of them says the other is not settled.
    assert hierarchy.implied(links) == {("a", "c")}
    assert hierarchy.cyclic({"c": ["d"], "d": ["c"], "a": ["c"]}) == {"c", "d"}


def test_one_proven_link_proves_the_connection_and_five_places_are_kept():
    e = maps.Edge()
    for row, conf in enumerate((0.99, 0.6, 0.99, 0.99, 0.99, 0.99, 0.99), 1):
        e.add("calls", conf, 1, row, 1)
    assert e.confidence == 0.99 and e.kinds["calls"] == 7 and len(e.best) == 5 and min(c for c, *_ in e.best) == 0.99


# ---- the canvas -------------------------------------------------------------------------------------------------------------
def test_the_first_view_adds_up_the_links_between_folders(client, base):
    m = read(client, base)
    assert set(boxes(m)) == {"app", "web", "tests"} and not any(n["open"] for n in m["nodes"])
    assert boxes(m)["tests"]["role"] == "test" and boxes(m)["tests"]["tested"] == "" and boxes(m)["app"]["files"] == 4
    # one import and one call; the "tests" row of the same place is not a third
    assert set(lines(m)) == {("tests", "app")}
    e = lines(m)[("tests", "app")]
    assert e["kinds"] == {"imports": 1, "calls": 1} and e["weight"] == 2 and e["certainty"] == "verified"
    assert [(x["path"], x["line"]) for x in e["evidence"]] == [("tests/test_orders.py", 1), ("tests/test_orders.py", 5)]
    assert e["evidence"][1]["text"] == "place()"


def test_an_opened_folder_leaves_out_implied_links_and_counts_them(client, base):
    m = read(client, base, open="app")
    got = boxes(m)
    assert got["app"]["open"] and got["app/store.py"]["parent"] == "app"
    assert ("app/main.py", "app/store.py") not in lines(m) and m["hidden"]["edges"] == 1
    everything = read(client, base, open="app", edges="all")
    assert lines(everything)[("app/main.py", "app/store.py")]["implied"] and everything["hidden"]["edges"] == 0
    assert (got["app/store.py"]["used_by"], got["app/main.py"]["uses"], got["app/util.py"]["used_by"]) == (2, 2, 0)
    assert (got["app/orders.py"]["tested"], got["app/util.py"]["tested"]) == ("direct", "none found")
    assert got["app/main.py"]["children"] == 1 and got["app/store.py"]["children"] == 2


def test_files_that_need_each_other_are_a_circle(client, base):
    m = read(client, base, open="web")
    assert boxes(m)["web/a.py"]["cycle"] and lines(m)[("web/a.py", "web/b.py")]["cycle"] and lines(m)[("web/b.py", "web/a.py")]["cycle"]
    assert not lines(read(client, base))[("tests", "app")]["cycle"]


def test_an_opened_file_shows_its_functions_and_their_links(client, base):
    m = read(client, base, open="app/orders.py")  # the folder around it opens too
    got = boxes(m)
    place = got["symbol:app/orders.py#place"]
    assert got["app"]["open"] and place["parent"] == "app/orders.py" and place["symbol_id"] and place["line"] == 4
    assert lines(m)[("symbol:app/orders.py#place", "app/store.py")]["kinds"] == {"calls": 1}
    assert lines(m)[("app/orders.py", "app/store.py")]["kinds"] == {"imports": 1}
    assert lines(m)[("tests", "symbol:app/orders.py#place")]["kinds"] == {"calls": 1}
    assert place["used_by"] == 2 and place["uses"] == 1  # run and test_place; save


def test_a_root_shows_what_lies_around_it(client, base):
    m = read(client, base, root="app")
    got = boxes(m)
    assert m["root"] == "app" and [c["key"] for c in m["crumbs"]] == ["", "app"]
    assert got["tests"]["kind"] == "outside" and got["app/orders.py"]["parent"] == ""
    assert ("tests", "app/orders.py") in lines(m) and "web" not in got
    assert client.get(f"{base}/map", params={"root": "nowhere"}).status_code == 404


def test_a_canvas_that_is_full_says_what_it_left_out(client, base, monkeypatch):
    monkeypatch.setattr(maps, "BUDGET", maps.SERVICES + 5)
    m = read(client, base, open="app")
    assert set(boxes(m)) == {"app", "web", "tests"} and m["truncated"] and m["hidden"]["nodes"] == 4


# ---- how one part reaches another -------------------------------------------------------------------------------------------
def test_the_ways_between_two_functions_and_between_two_files(client, base):
    r = read(client, base, "connection", **{"from": "symbol:app/main.py#run", "to": "symbol:app/store.py#save"})
    assert r["found"] and [[(s["from"]["label"], s["to"]["label"], s["line"]) for s in p["steps"]] for p in r["paths"]] == [
        [("run", "save", 7)], [("run", "place", 6), ("place", "save", 5)]]
    assert r["paths"][0]["certainty"] == "verified" and not r["truncated"]
    f = read(client, base, "connection", **{"from": "app/main.py", "to": "app/store.py"})
    assert [[s["to"]["key"] for s in p["steps"]] for p in f["paths"]] == [["app/store.py"], ["app/orders.py", "app/store.py"]]
    assert f["paths"][0]["steps"][0]["kind"] == "calls"


def test_no_way_says_what_was_searched(client, base):
    r = read(client, base, "connection", **{"from": "app", "to": "web"})
    assert not r["found"] and r["paths"] == [] and "from app to web" in r["searched"] and "None was found" in r["searched"]
    assert client.get(f"{base}/connection", params={"from": "app", "to": "gone.py"}).status_code == 404
