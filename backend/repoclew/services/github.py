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

    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "repoclew"}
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


_PULL = re.compile(r"(?a)^(?:(?:https?://(?:www\.)?github\.com/)?([\w.-]{1,100}/[\w.-]{1,100}))?(?:/pull/|#)?(\d{1,9})(?:/(?:files|commits|checks)?)?/?$")


def parse_pull(text: str, home: str) -> tuple[str, int]:
    """("owner/name", number) from an address, owner/name#12 or a number alone. ``home`` is the repository that was imported from GitHub, or empty."""
    m = _PULL.match(text.strip())
    if not m or not m[1] and not home or m[1] and not re.search(r"(/pull/|#)\d", text):
        raise GithubError("Paste the address of a pull request, such as https://github.com/owner/name/pull/12." if not home else "Enter the number of a pull request or paste its address.")
    repo = parse_repo(m[1])[0] if m[1] else home
    return repo, int(m[2])


def _pull(d: dict) -> dict:
    return {"number": d["number"], "title": str(d.get("title") or "")[:300], "author": str((d.get("user") or {}).get("login") or "")[:80], "state": "merged" if d.get("merged_at") else str(d.get("state") or ""), "draft": bool(d.get("draft")),
            "base": str((d.get("base") or {}).get("ref") or "")[:200], "base_sha": str((d.get("base") or {}).get("sha") or "")[:40], "head": str((d.get("head") or {}).get("ref") or "")[:200], "updated_at": d.get("updated_at")}


def list_pulls(repo: str, user_id: str) -> list[dict]:
    with connect(token_for(user_id)) as c:
        r = _check(c.get(_address(repo, "pulls"), params={"state": "open", "per_page": 30, "sort": "updated", "direction": "desc"}), repo)
    return [_pull(d) for d in r.json()]


def read_pull(repo: str, number: int, user_id: str, limit: int) -> tuple[dict, str]:
    """What a pull request says about itself, and its diff. Nothing is written to GitHub."""
    with connect(token_for(user_id)) as c:
        at = _address(repo, "pulls", str(number))
        r = c.get(at)
        if r.status_code == 404:
            raise GithubError(f"GitHub has no pull request {number} in “{repo}” that you can access. If the repository is private, connect GitHub in Settings first.")
        about = _pull(_check(r, repo).json())
        with c.stream("GET", at, headers={"Accept": "application/vnd.github.diff"}) as s:
            if s.status_code == 406:
                raise GithubError("GitHub does not give out the changes of this pull request, because there are too many. Paste a part of them instead.")
            if s.status_code != 200:
                s.read()
                _check(s, repo)
                raise GithubError("GitHub did not return the changes.")
            data = b""
            for part in s.iter_bytes():
                data += part
                if len(data) > limit:
                    raise GithubError(f"This pull request changes more than {limit // 1000:,} KB of text. Paste a part of it instead.")
    return about, data.decode("utf-8", "replace")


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
