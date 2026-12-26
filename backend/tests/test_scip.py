"""Indexes that compilers wrote: reading them, not trusting them blindly, and what they change."""

from __future__ import annotations

import io
import random

import pytest
from conftest import drain, zip_bytes
from scip_writer import document, index, named, number, occurrence, part, varint

from codescope.intel import scip
from codescope.intel.linking import link
from codescope.intel.parsing import parse_source
from codescope.intel.scip import Facts, ScipError, last_name, parts, path_of, read_document
from codescope.intel.scip_merge import Index, IndexedFile

P = "scip-test npm shop 1.0 "
A = """class Card {
  charge(x) { return x; }
}
class Cash {
  charge(x) { return x; }
}
class Base {}
"""
B = """import { Card, Cash } from './a';
function pay(way) {
  way.charge(1);
}
function both(p, q) {
  p.charge(1); q.charge(2);
}
function kinds() {
  return [Card, helper];
}
function helper() { return other.settle(); }
class Till { settle() {} }
"""
CARD, CASH, CC, SC = P + "`a.js`/Card#", P + "`a.js`/Cash#", P + "`a.js`/Card#charge().", P + "`a.js`/Cash#charge()."
DOC_A = document("a.js", named(A, [(1, "Card", CARD, 1), (2, "charge", CC, 1), (4, "Cash", CASH, 1), (5, "charge", SC, 1), (7, "Base", P + "`a.js`/Base#", 1)]), [(CARD, P + "`a.js`/Base#")])


def facts(data: bytes, source: str) -> Facts:
    doc = next(x for x in parts(io.BytesIO(index(data))) if isinstance(x, bytes))
    return Facts.unpack(read_document(doc, source.encode()))


def linked(sources: dict[str, str], *docs: bytes, prior=None):  # noqa: ANN001, ANN201
    files = {p: parse_source("javascript", s.encode()) for p, s in sources.items()}
    ix = Index()
    for d in (x for x in parts(io.BytesIO(index(*docs))) if isinstance(x, bytes)):
        ix.files[path_of(d)] = IndexedFile("scip-test 1.2.3", read_document(d, sources[path_of(d)].encode()))
    return link(files, prior=prior, index=ix if ix.files else None), ix


def rows(repo, path: str, line: int) -> set[tuple]:  # noqa: ANN001
    return {(e.kind, e.dst_symbol, e.confidence, e.provenance) for e in repo.edges if e.src_file == path and e.line == line and e.dst_symbol}


@pytest.mark.parametrize("symbol,expected", [
    (P + "src/`cart.ts`/Cart#total().", ("total", "method")), (P + "C#`<constructor>`(+1).", ("<constructor>", "method")), (P + "a/B#[T]", ("T", "type parameter")), (P + "f().(x)", ("x", "parameter")),
    ("rust-analyzer cargo a  b 1 m/mac!", ("mac", "macro")), ("local 12", ("12", "local")), (P + "`odd``name`.", ("odd`name", "term")), ("nonsense", ("", "")), (P + "`open", ("", "")), (P + "x", ("", ""))])
def test_names_in_symbols(symbol, expected):
    assert last_name(symbol) == expected


@pytest.mark.parametrize("typed", [False, True])
@pytest.mark.parametrize("encoding,number_", [("utf-8", 1), ("utf-16-le", 2), ("utf-32", 3)])
def test_columns_follow_the_encoding(typed, encoding, number_):
    source = 'const note = "𝒳é"; total(note);\nfunction total(x) {}\n'
    f = facts(document("a.js", named(source, [(1, "total", P + "total().", 0), (2, "total", P + "total().", 1)], typed, encoding), encoding=number_), source)
    assert (f.checked, f.matched) == (2, 2) and f.uses == [(P + "total().", 1, "total")] and f.definitions == [(P + "total().", 2, "total")]


def test_an_index_of_another_commit_is_refused():
    assert facts(DOC_A, A).trusted
    old = facts(DOC_A, "\n// moved\n" + A)
    assert not old.trusted and not old.definitions


def test_hostile_bytes_end_in_an_error_or_in_nothing():
    good = index(DOC_A)
    rng = random.Random(4)
    for _ in range(400):
        data = bytearray(good)
        for _ in range(rng.randint(1, 8)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        data = bytes(data[:rng.randint(1, len(data))])
        try:
            for x in parts(io.BytesIO(data)):
                if isinstance(x, bytes):
                    path_of(x)
                    read_document(x, A.encode())
        except ScipError:
            pass
    for bad in (b"PK\x03\x04 not an index", part(2, b"")[:1] + varint(1 << 40), b"\x0a" + b"\xff" * 30, b"\x13\x14"):
        with pytest.raises(ScipError):
            list(parts(io.BytesIO(bad)))


def test_limits(monkeypatch):
    monkeypatch.setattr(scip, "MAX_OCCURRENCES", 3)
    f = facts(document("a.js", b"".join(occurrence(0, 6, 10, CARD) for _ in range(9))), A)
    assert f.truncated and f.occurrences == 3
    assert facts(document("a.js", occurrence(0, 6, 10, P + "x" * 5000 + ".")), A).occurrences == 0
    assert facts(document("a.js", part(2, number(1, 1 << 40) + part(2, CARD))), A).occurrences == 0
    monkeypatch.setattr(scip, "MAX_DOCUMENTS", 2)
    with pytest.raises(ScipError):
        list(parts(io.BytesIO(index(DOC_A, DOC_A, DOC_A))))


def test_calls_references_and_what_stays():
    sources = {"a.js": A, "b.js": B}
    doc = document("b.js", named(B, [(1, "Card", CARD, 0), (3, "charge", CC, 0), (6, "charge", CC, 0), (9, "Card", CARD, 0), (11, "settle", "scip-test npm elsewhere 2 X#settle().", 0), (12, "settle", P + "`b.js`/Till#settle().", 1)])
                   + occurrence(5, 17, 23, SC))
    plain, _ = linked(sources)
    repo, ix = linked(sources, DOC_A, doc)
    how = "compiler index (scip-test 1.2.3)"
    assert not rows(plain, "b.js", 3) and rows(repo, "b.js", 3) == {("calls", ("a.js", 1), 0.97, how)}
    assert rows(repo, "b.js", 6) == rows(plain, "b.js", 6) and ix.result["unclear"] == 1  # two calls of one name, two targets
    assert rows(repo, "b.js", 9) == rows(plain, "b.js", 9) and not rows(repo, "b.js", 1)  # known already, and an import only binds the name
    assert rows(plain, "b.js", 11) and not rows(repo, "b.js", 11)  # ours was a guess, and the index says it is another package's
    assert ("inherits", ("a.js", 4), 0.97, how) in rows(repo, "a.js", 1)
    assert ix.result["comparison"]["calls"] == {"agreed": 0, "corrected": 0, "removed": 1, "added": 1}


def test_a_wrong_target_is_replaced_and_counted():
    sources = {"b.js": "function settle() {}\nfunction go() {\n  settle();\n}\n", "c.js": "function settle() {}\n"}
    right = P + "`c.js`/settle()."
    docs = [document("c.js", named(sources["c.js"], [(1, "settle", right, 1)])), document("b.js", named(sources["b.js"], [(3, "settle", right, 0)]))]
    assert {r[1][0] for r in rows(linked(sources)[0], "b.js", 3)} == {"b.js"}
    after, ix = linked(sources, *docs)
    assert {r[1][0] for r in rows(after, "b.js", 3)} == {"c.js"}
    assert ix.result["comparison"]["calls"]["corrected"] == 1 and ix.result["samples"][0]["ours"] == "b.js:1"


def test_an_update_keeps_nothing_of_an_earlier_index():
    sources = {"a.js": A, "b.js": B}
    doc = document("b.js", named(B, [(3, "charge", CC, 0)]))
    key = lambda r: sorted(map(repr, r.edges))  # noqa: E731
    with_index, _ = linked(sources, DOC_A, doc)
    plain, _ = linked(sources)
    again, _ = linked(sources, DOC_A, doc, prior=with_index.state)
    assert key(again) == key(with_index) and not again.changed
    without, _ = linked(sources, prior=with_index.state)
    assert key(without) == key(plain) and {"a.js", "b.js"} <= without.changed
    back, _ = linked(sources, DOC_A, doc, prior=plain.state)
    assert key(back) == key(with_index)


# ---- through the product ------------------------------------------------------------------
def upload(client, files: dict, scip_file: bytes | None = None, root: str = "", repo: str = ""):  # noqa: ANN001, ANN201
    parts_ = {"file": ("r.zip", zip_bytes(files))} | ({"scip": ("index.scip", scip_file)} if scip_file is not None else {})
    if not repo:
        project = client.post("/api/projects", json={"name": "scip"}).json()["id"]
        r = client.post(f"/api/projects/{project}/repositories/upload", files=parts_, data={"name": "r", "scip_root": root})
    else:
        r = client.post(f"/api/repositories/{repo}/update", files=parts_, data={"scip_root": root})
    if r.status_code not in (201, 202):
        return r
    drain()
    out = client.get(f"/api/repositories/{repo or r.json()['id']}").json()
    assert out["job"]["status"] == "done", out["job"]
    return out


def used_by(client, repo: str) -> list[tuple]:  # noqa: ANN001
    d = client.get(f"/api/repositories/{repo}/definition", params={"path": "web/b.js", "line": 3, "name": "charge"}).json()
    return d["certainty"], d["provenance"]


DOC_B = document("b.js", named(B, [(3, "charge", CC, 0)]))
FILES = {"web/a.js": A, "web/b.js": B}


def test_upload_update_and_archive(client):
    from codescope.storage import get_storage

    repo = upload(client, FILES, index(DOC_A, DOC_B, document("gone.js", b"")), "web")
    rid = repo["id"]
    about = repo["overview"]["compiler_index"]
    assert used_by(client, rid) == ("verified", "compiler index (scip-test 1.2.3)")
    assert about["files"] == 2 and about["of"] == 2 and about["comparison"]["calls"]["added"] == 1
    row = about["indexes"][0]
    assert (row["tool"], row["version"], row["documents"], row["used"], row["unknown"], row["problem"]) == ("scip-test", "1.2.3", 3, 2, 1, "")
    assert not [k for k, _ in get_storage().list() if k.endswith(".scip")]  # nothing is left behind
    repo = upload(client, FILES, repo=rid)
    assert "compiler_index" not in repo["overview"] and used_by(client, rid)[0] == "inferred"
    repo = upload(client, FILES | {"web/index.scip": index(DOC_A, DOC_B)}, repo=rid)
    assert repo["overview"]["compiler_index"]["indexes"][0]["from"] == "web/index.scip" and used_by(client, rid)[0] == "verified"
    assert "web/index.scip" not in [f["path"] for f in client.get(f"/api/repositories/{rid}/tree").json()["files"]]


def test_a_useless_index_does_not_stop_an_import(client):
    broken = upload(client, FILES, index(DOC_A, DOC_B)[:-20], "web")
    assert "damaged" in broken["overview"]["compiler_index"]["indexes"][0]["problem"] and used_by(client, broken["id"])[0] == "inferred"
    old = upload(client, {p: "\n// later\n" + s for p, s in FILES.items()}, index(DOC_A, DOC_B), "web")["overview"]["compiler_index"]
    assert old["files"] == 0 and old["indexes"][0]["rejected"] == 2 and "another version" in old["indexes"][0]["problem"]


def test_bad_uploads_are_refused(client):
    assert upload(client, FILES, b"PK\x03\x04").status_code == 415
    assert upload(client, FILES, index(DOC_A), "../../etc").status_code == 422
