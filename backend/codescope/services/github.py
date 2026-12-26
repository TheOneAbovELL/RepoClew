"""GitHub access. Only the configured API host and GitHub's own download host are ever contacted."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, BinaryIO
from urllib.parse import quote, urljoin, urlparse

from ..config import get_settings
from ..db import session_scope
from ..models import GithubCredential
from ..security import decrypt

if TYPE_CHECKING:
    import httpx  # loaded on first use: it takes a noticeable part of the start-up time

transport: httpx.BaseTransport | None = None  # replaced in tests
_REPO = re.compile(r"(?a)^(?:https?://(?:www\.)?github\.com/|git@github\.com:)?([\w.-]{1,100})/([\w.-]{1,100}?)(?:\.git)?(?:/tree/([\w./-]{1,200}))?/?$")


class GithubError(Exception):
    pass


def _segments(path: str) -> bool:
    return all(s not in ("", ".", "..") for s in path.split("/")) and not re.search(r"[\x00-\x20\x7f\\]", path)


def valid_ref(ref: str) -> bool:
    """Whether a branch, tag or commit may become part of an address. Empty stands for the default branch."""
    return ref == "" or len(ref) <= 200 and ".." not in ref and _segments(ref)


def _address(repo: str, *rest: str) -> str:
    """An address below one repository. Nothing in ``repo`` or ``rest`` can lead out of it."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", repo) or not _segments(repo) or not all(map(_segments, rest)):
        raise GithubError("That is not a valid repository or branch name.")
    return "/".join([get_settings().github_api, "repos", repo, *(quote(r, safe="/") for r in rest)])


def parse_repo(text: str) -> tuple[str, str]:
    """Return ("owner/name", branch or "")."""
    m = _REPO.match(text.strip())
    if not m or m[1] in (".", "..") or m[2] in (".", ".."):
        raise GithubError("Enter a repository as owner/name or paste its GitHub address.")
    return f"{m[1]}/{m[2]}", m[3] or ""


@contextmanager
def connect(token: str | None, timeout: float = 30) -> Iterator[httpx.Client]:
    """A client for GitHub. Network failures inside the block become a GithubError."""
    import httpx

    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "codescope"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(headers=headers, timeout=timeout, transport=transport, follow_redirects=False) as c:
            yield c
    except httpx.HTTPError as exc:
        raise GithubError("GitHub could not be reached.") from exc


def token_for(user_id: str) -> str | None:
    with session_scope() as db:
        cred = db.get(GithubCredential, user_id)
        return decrypt(cred.token_encrypted) if cred else None


def _check(r: httpx.Response, repo: str = "") -> httpx.Response:
    if r.status_code == 404:
        raise GithubError(f"GitHub has no repository “{repo}” that you can access. If it is private, connect GitHub in Settings first.")
    if r.status_code == 401:
        raise GithubError("GitHub rejected the saved token. Reconnect GitHub in Settings.")
    if r.status_code in (403, 429):
        raise GithubError("GitHub is limiting requests right now. Connecting GitHub in Settings raises the limit.")
    if r.status_code >= 400:
        raise GithubError(f"GitHub answered with an error ({r.status_code}).")
    return r


def describe(repo: str, user_id: str) -> dict:
    with connect(token_for(user_id)) as c:
        d = _check(c.get(_address(repo)), repo).json()
    return {"full_name": d["full_name"], "default_branch": d["default_branch"], "private": d["private"], "size_kb": d["size"], "description": d.get("description") or ""}


def list_repos(user_id: str) -> list[dict]:
    token = token_for(user_id)
    if not token:
        return []
    with connect(token) as c:
        r = _check(c.get(f"{get_settings().github_api}/user/repos", params={"per_page": 100, "sort": "pushed"}))
    return [{"full_name": d["full_name"], "private": d["private"], "default_branch": d["default_branch"], "description": d.get("description") or "", "pushed_at": d.get("pushed_at")} for d in r.json()]


def whoami(token: str) -> str:
    with connect(token) as c:
        return _check(c.get(f"{get_settings().github_api}/user")).json()["login"]


def exchange_code(code: str) -> str:
    """Trade a sign-in code for a token. Returns "" when GitHub refuses it."""
    cfg = get_settings()
    try:
        with connect(None, 20) as c:
            r = c.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"}, data={"client_id": cfg.github_client_id, "client_secret": cfg.github_client_secret, "code": code})
            return r.json().get("access_token", "")
    except (GithubError, ValueError):
        return ""


def download(repo: str, ref: str, user_id: str, out: BinaryIO, limit: int) -> str:
    """Stream a snapshot into ``out`` and return the commit it was taken from."""
    api = get_settings().github_api
    if not valid_ref(ref):
        raise GithubError("That is not a valid branch name.")
    token = token_for(user_id)
    with connect(token) as c:
        sha = _check(c.get(_address(repo, "commits", ref or "HEAD"), headers={"Accept": "application/vnd.github.sha"}), repo).text.strip()
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise GithubError("GitHub did not return a commit for that branch.")
        url = _address(repo, "zipball", sha)
        for _ in range(3):
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    host = urlparse(url)
                    if host.scheme != "https" or host.hostname not in ("codeload.github.com", urlparse(api).hostname):
                        raise GithubError("GitHub sent the download to an unexpected address.")
                    if host.hostname == "codeload.github.com":
                        c.headers.pop("Authorization", None)  # the link carries its own short-lived token
                    continue
                _check(r, repo)
                size = 0
                for chunk in r.iter_bytes(1 << 20):
                    size += len(chunk)
                    if size > limit:
                        raise GithubError(f"The repository is larger than the {limit >> 20} MB limit.")
                    out.write(chunk)
                return sha
    raise GithubError("GitHub redirected too many times.")
