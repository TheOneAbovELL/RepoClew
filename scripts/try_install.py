"""Use a fresh installation as its first person would: python scripts/try_install.py http://127.0.0.1:8000

Waits for the server, makes a throwaway account, opens the sample and asks for the first lesson. Needs httpx.
"""

import secrets
import sys
import time

import httpx

base = sys.argv[1]
c = httpx.Client(base_url=base, headers={"X-RepoClew": "1"}, timeout=60)


def wait(what: str, ready, seconds: float) -> object:  # noqa: ANN001
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if found := ready():
                return found
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    sys.exit(f"{what} did not happen within {seconds:.0f} seconds.")


def ok(r: httpx.Response) -> httpx.Response:
    if not r.is_success:
        sys.exit(f"{r.request.method} {r.request.url.path} answered {r.status_code}: {r.text[:300]}")
    return r


wait("Starting", lambda: c.get("/readyz").status_code == 200, 180)
assert "RepoClew" in ok(c.get("/")).text, "the interface is missing"
ok(c.post("/api/auth/register", json={"email": f"first-{secrets.token_hex(4)}@example.com", "password": secrets.token_urlsafe(16), "name": "First"}))
project = ok(c.post("/api/projects", json={"name": "First"})).json()["id"]
repo = ok(c.post(f"/api/projects/{project}/repositories/sample")).json()["id"]


def imported() -> bool:
    job = ok(c.get(f"/api/repositories/{repo}")).json()["job"]
    if job["status"] == "failed":
        sys.exit(f"The import failed: {job}")
    return job["status"] == "done"


wait("The import", imported, 120)
story = ok(c.get(f"/api/repositories/{repo}/story", params={"level": "beginner"})).json()
chapters = ok(c.get(f"/api/repositories/{repo}/architecture-lesson", params={"level": "beginner"})).json()["chapters"]
assert story["short"] and len(chapters) >= 5, (story["short"], len(chapters))
print(f"Works: {story['short']} The lesson has {len(chapters)} chapters.")
