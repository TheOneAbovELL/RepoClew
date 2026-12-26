"""GitHub (mocked transport), S3 (moto), retrieval quality and token encryption."""

from __future__ import annotations

import httpx
import pytest
from conftest import SAMPLE, drain, folder, zip_bytes

from repoclew.services import github
from repoclew.storage import LocalStorage, PackWriter, S3Storage, read_chunk

SHA = "a" * 40


@pytest.fixture
def hub(monkeypatch):
    seen = []
    state = {"redirect": "https://codeload.github.com/acme/shop/zip/x"}

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        auth, path = req.headers.get("authorization"), req.url.path
        if path == "/user":
            return httpx.Response(200 if auth == "Bearer " + "t" * 30 else 401, json={"login": "octo"})
        if path == "/user/repos":
            return httpx.Response(200, json=[{"full_name": "acme/shop", "private": True, "default_branch": "main", "description": None, "pushed_at": None}])
        if path == "/repos/acme/shop":
            return httpx.Response(200, json={"full_name": "acme/shop", "default_branch": "main", "private": True, "size": 10, "description": None}) if auth else httpx.Response(404)
        if path.startswith("/repos/acme/shop/commits/"):
            return httpx.Response(200, text=SHA)
        if path.startswith("/repos/acme/shop/zipball/"):
            return httpx.Response(302, headers={"location": state["redirect"]})
        if req.url.host == "codeload.github.com":
            assert auth is None
            return httpx.Response(200, content=zip_bytes(folder(SAMPLE), "acme-shop-aaaa"))
        return httpx.Response(404)

    monkeypatch.setattr(github, "transport", httpx.MockTransport(handle))
    return seen, state


def test_private_github_import(client, hub, env):
    pid = client.post("/api/projects", json={"name": "gh"}).json()["id"]
    url = f"/api/projects/{pid}/repositories/github"
    r = client.post(url, json={"repository": "https://github.com/acme/shop"})
    assert r.status_code == 400 and "connect GitHub" in r.json()["detail"]
    assert client.put("/api/github/token", json={"token": "b" * 30}).status_code == 400
    assert client.put("/api/github/token", json={"token": "t" * 30}).json()["login"] == "octo"
    assert client.get("/api/github/repositories").json()[0]["full_name"] == "acme/shop"
    repo = client.post(url, json={"repository": "acme/shop"}).json()
    drain()
    got = client.get(f"/api/repositories/{repo['id']}").json()
    assert got["version"]["commit_sha"] == SHA and got["branch"] == "main" and got["job"]["status"] == "done"
    client.post(f"/api/repositories/{repo['id']}/sync")
    drain()
    assert client.get(f"/api/repositories/{repo['id']}").json()["version"]["stats"]["reused"] == len(folder(SAMPLE))
    from repoclew.db import session_scope
    from repoclew.models import GithubCredential

    with session_scope() as db:
        cred = db.query(GithubCredential).one()
        assert "t" * 30 not in cred.token_encrypted
    assert client.delete("/api/github").status_code == 204 and client.get("/api/github").json()["connected"] is False


def test_redirect_to_another_host_is_refused(client, hub):
    hub[1]["redirect"] = "https://evil.example/steal"
    client.put("/api/github/token", json={"token": "t" * 30})
    pid = client.post("/api/projects", json={"name": "gh2"}).json()["id"]
    repo = client.post(f"/api/projects/{pid}/repositories/github", json={"repository": "acme/shop"}).json()
    drain()
    assert "unexpected address" in client.get(f"/api/repositories/{repo['id']}").json()["job"]["error"]
    assert all(r.url.host != "evil.example" for r in hub[0])


@pytest.mark.parametrize("text,want", [("acme/shop", ("acme/shop", "")), ("https://github.com/acme/shop.git", ("acme/shop", "")), ("git@github.com:acme/shop.git", ("acme/shop", "")), ("https://github.com/acme/shop/tree/dev/x", ("acme/shop", "dev/x"))])
def test_repository_addresses(text, want):
    assert github.parse_repo(text) == want


@pytest.mark.parametrize("text", ["", "shop", "https://evil.com/a/b", "a/b/c", "../..", "http://169.254.169.254/x/y"])
def test_bad_addresses(text):
    with pytest.raises(github.GithubError):
        github.parse_repo(text)


def _exercise(store):
    w = PackWriter(store, "repo1/v1/src")
    refs = [w.add(f"file {i}".encode() * 50) for i in range(20)]
    w.flush()
    assert read_chunk(store, *refs[7]) == b"file 7" * 50
    store.put("repo2/x", b"other")
    with store.open("repo2/x") as f:
        assert f.read() == b"other"
    store.delete_prefix("repo1")
    with pytest.raises(Exception):  # noqa: B017
        store.get(refs[0][0])
    assert store.get("repo2/x", 1, 2) == b"th"


def test_local_storage(tmp_path):
    s = LocalStorage(tmp_path)
    _exercise(s)
    for key in ("../x", "/etc/passwd", "a/../../x", "."):
        with pytest.raises(ValueError):
            s.put(key, b"x")


def test_s3_storage():
    import boto3
    from moto import mock_aws

    with mock_aws():
        boto3.client("s3", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x").create_bucket(Bucket="code-bucket")
        _exercise(S3Storage("code-bucket", region="us-east-1", access_key="x", secret_key="x"))


# question -> symbols of which at least one must be in the first five results
RETRIEVAL = {"how is the shipping cost added": {"order_total"}, "check that a password is right": {"verify_password"}, "create a sign-in token": {"issue_token"}, "take copies out of stock": {"reserve_stock"}, "charge the customer's card": {"charge_card"},
             "search books by title": {"list_books", "fetchBooks"}, "show the shopping cart": {"Cart"}, "discount for many copies": {"bulk_discount"}, "open a database session": {"get_session"}, "place an order": {"place_order", "create_order", "submitOrder"}}


def test_retrieval_finds_the_right_code(client, bookshop):
    found = 0
    for q, want in RETRIEVAL.items():
        got = [s["name"] for s in client.get(f"/api/repositories/{bookshop['id']}/search", params={"q": q, "mode": "meaning"}).json()["symbols"][:5]]
        found += bool(want & set(got))
    assert found == len(RETRIEVAL)


# ---- pull requests ------------------------------------------------------------------------------
PULL = {"number": 12, "title": "Charge later", "user": {"login": "ada"}, "state": "open", "base": {"ref": "main", "sha": SHA}, "head": {"ref": "later"}, "updated_at": "2026-12-01T00:00:00Z"}
CHANGE = """diff --git a/backend/app/services/pricing.py b/backend/app/services/pricing.py
--- a/backend/app/services/pricing.py
+++ b/backend/app/services/pricing.py
@@ -{line},1 +{line},1 @@
-{old}
+{new}
"""


@pytest.fixture
def pulls(monkeypatch):
    source = (SAMPLE / "backend/app/services/pricing.py").read_text("utf-8").splitlines()
    line = next(i for i, x in enumerate(source, 1) if x.startswith("def "))
    diff = CHANGE.format(line=line, old=source[line - 1], new=source[line - 1].replace("(", "(region, ", 1))
    seen, answer = [], {"diff": diff}

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        path = req.url.path
        if path == "/repos/acme/shop":
            return httpx.Response(200, json={"full_name": "acme/shop", "default_branch": "main", "private": False, "size": 10, "description": None})
        if path.startswith("/repos/acme/shop/commits/"):
            return httpx.Response(200, text=SHA)
        if path.startswith("/repos/acme/shop/zipball/"):
            return httpx.Response(302, headers={"location": "https://codeload.github.com/acme/shop/zip/x"})
        if req.url.host == "codeload.github.com":
            return httpx.Response(200, content=zip_bytes(folder(SAMPLE), "acme-shop-aaaa"))
        if path == "/repos/acme/shop/pulls":
            return httpx.Response(200, json=[PULL])
        if path in ("/repos/acme/shop/pulls/12", "/repos/other/fork/pulls/3"):
            if "diff" in req.headers["accept"]:
                return httpx.Response(406) if answer["diff"] is None else httpx.Response(200, text=answer["diff"])
            return httpx.Response(200, json=PULL | ({"base": {"ref": "main", "sha": "b" * 40}} if "other" in path else {}))
        return httpx.Response(404)

    monkeypatch.setattr(github, "transport", httpx.MockTransport(handle))
    return seen, answer


def test_the_impact_of_a_pull_request(client, new_client, pulls):
    seen, answer = pulls
    pid = client.post("/api/projects", json={"name": "pulls"}).json()["id"]
    repo = client.post(f"/api/projects/{pid}/repositories/github", json={"repository": "acme/shop"}).json()["id"]
    drain()
    base = f"/api/repositories/{repo}"
    assert [p["title"] for p in client.get(f"{base}/pulls").json()["pulls"]] == ["Charge later"]
    for text in ("12", "#12", "acme/shop#12", "https://github.com/acme/shop/pull/12", "https://github.com/acme/shop/pull/12/files"):
        d = client.post(f"{base}/impact/pull", json={"pull": text}).json()
        assert (d["pull"]["number"], d["pull"]["author"], d["pull"]["same_base"], d["pull"]["own"]) == (12, "ada", True, True), text
    assert d["symbols"][0]["change"] == "signature" and d["calls"], "callers that no longer fit are listed"
    pasted = client.post(f"{base}/impact/diff", json={"diff": answer["diff"]}).json()
    assert {k: v for k, v in d.items() if k != "pull"} == pasted, "the same as the same change pasted by hand"
    assert all(r.method == "GET" for r in seen), "nothing is ever written to GitHub"
    fork = client.post(f"{base}/impact/pull", json={"pull": "https://github.com/other/fork/pull/3"}).json()["pull"]
    assert (fork["same_base"], fork["own"]) == (False, False)
    assert new_client("pull-stranger@example.com").post(f"{base}/impact/pull", json={"pull": "12"}).status_code == 404


@pytest.mark.parametrize("text", ["", "twelve", "https://gitlab.com/a/b/pull/1", "https://github.com/a/b", "a/b/../c#1", "https://github.com@evil.example/a/b/pull/1", "12; rm"])
def test_other_addresses_are_refused(text):
    with pytest.raises(github.GithubError):
        repo, n = github.parse_pull(text, "acme/shop")
        github._address(repo, "pulls", str(n))


def test_a_pull_request_that_is_too_large_says_so(client, bookshop, pulls, monkeypatch):
    _, answer = pulls
    base = f"/api/repositories/{bookshop['id']}"
    assert client.get(f"{base}/pulls").json() == {"repository": "", "pulls": []}, "not imported from GitHub"
    assert "Paste the address" in client.post(f"{base}/impact/pull", json={"pull": "12"}).json()["detail"]
    answer["diff"] = None
    assert "too many" in client.post(f"{base}/impact/pull", json={"pull": "acme/shop#12"}).json()["detail"]
    answer["diff"] = "x" * 700_000
    assert "more than 600 KB" in client.post(f"{base}/impact/pull", json={"pull": "acme/shop#12"}).json()["detail"]
