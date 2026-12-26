"""GitHub (mocked transport), S3 (moto), retrieval quality and token encryption."""

from __future__ import annotations

import httpx
import pytest
from conftest import SAMPLE, drain, folder, zip_bytes

from codescope.services import github
from codescope.storage import LocalStorage, PackWriter, S3Storage, read_chunk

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
    from codescope.db import session_scope
    from codescope.models import GithubCredential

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
