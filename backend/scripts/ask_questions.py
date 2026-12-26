"""Ask the whole question set: uv run python scripts/ask_questions.py <folder with <name>.zip archives> [--show] [name ...]

Imports each repository into a throwaway data folder, asks its questions and checks the answers against the facts in
tests/questions.jsonl. The archives are those of evaluation/repos.json. Prints counts by type, and what was wrong.
"""

from __future__ import annotations

import argparse
import collections
import json
import logging
import os
import re
import statistics
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def problems_of(r: dict, text: str, cites: list[dict], plan: dict) -> list[str]:
    """What an answer lacks or should not contain."""
    out = [f"lacks {m}" for m in r.get("must", []) if not re.search(m, text)] + [f"contains {m}" for m in r.get("must_not", []) if re.search(m, text)]
    out += [f"does not cite {m}" for m in r.get("cite", []) if not any(re.search(m, c["path"]) for c in cites)]
    if r.get("lead") and not re.search(r["lead"], text.split("\n\n")[0]):
        out.append(f"does not begin with {r['lead']}")
    if r.get("declined") and (not plan["missing"] or len(cites) > 8):
        out.append("was not declined")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("names", nargs="*")
    ap.add_argument("--show", action="store_true", help="print every answer")
    a = ap.parse_args()
    questions = [json.loads(x) for x in (BACKEND / "tests" / "questions.jsonl").read_text("utf-8").splitlines() if x.strip()]
    for k in [k for k in os.environ if k.startswith("CODESCOPE_")]:
        del os.environ[k]
    os.environ.update({"CODESCOPE_ENV": "test", "CODESCOPE_DATA_DIR": tempfile.mkdtemp(prefix="codescope-questions-"), "CODESCOPE_SECRET_KEY": "questions-questions-questions-questions"})
    from fastapi.testclient import TestClient

    from codescope.__main__ import migrate
    from codescope.ai.pipeline import respond
    from codescope.db import session_scope
    from codescope.main import create_app
    from codescope.models import Repository
    from codescope.services.graph import RepoGraph
    from codescope.worker import claim, execute
    from evaluation.repos import SAMPLES, contents, pack

    migrate()
    logging.disable(logging.WARNING)
    c = TestClient(create_app(), headers={"X-RepoWeave": "1"})
    c.post("/api/auth/register", json={"email": "questions@example.com", "password": "a long enough password", "name": "q"})
    pid = c.post("/api/projects", json={"name": "questions"}).json()["id"]
    good, asked = collections.Counter(), collections.Counter()
    for name in dict.fromkeys(r["repo"] for r in questions):
        if a.names and name not in a.names:
            continue
        archive = a.folder / f"{name}.zip"
        if name == "bookshop":
            data = pack({p.relative_to(SAMPLES / name).as_posix(): p.read_bytes() for p in sorted((SAMPLES / name).rglob("*")) if p.is_file()})
        elif archive.is_file():
            data = pack(contents(archive.read_bytes()))
        else:
            print(f"{name}: no archive in {a.folder}, skipped")
            continue
        rid = c.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", data)}, data={"name": name}).json()["id"]
        while job := claim("questions"):
            execute(job)
        times = []
        with session_scope() as db:
            for r in [r for r in questions if r["repo"] == name]:
                g = RepoGraph.current(db, db.get(Repository, rid))
                earlier = respond(g, r["after"]) if r.get("after") else None
                start = time.perf_counter()
                x = respond(g, r["q"], None, earlier.citations if earlier else None, [r["after"]] if earlier else None)
                times.append((time.perf_counter() - start) * 1000)
                wrong = problems_of(r, x.text, x.citations, x.plan)
                asked[r["type"]] += 1
                good[r["type"]] += not wrong
                if wrong or a.show:
                    print(f"\n[{name}] {r['q']}: {'; '.join(wrong) or 'good'}")
                if a.show:
                    print(x.text)
        print(f"{name}: median {statistics.median(times):.0f} ms, first {times[0]:.0f} ms, slowest {max(times):.0f} ms", flush=True)
    print(f"\n{sum(good.values())} of {sum(asked.values())} answers hold all expected facts")
    print(", ".join(f"{k} {good[k]}/{asked[k]}" for k in sorted(asked)))


if __name__ == "__main__":
    main()
