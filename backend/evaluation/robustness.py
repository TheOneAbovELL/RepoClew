"""Does an update equal a fresh import, and does a killed job end in the same index?

``python -m evaluation.robustness <data folder> <seed> [repository ...]`` with the folder that evaluation.unseen uses.
Edits are random and made on real code. Indexes are compared by path, name, line and label, never by row id.
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path

from .product import Product, Snapshot
from .repos import contents, pack
from .unseen import read

CODE = (".py", ".js", ".ts", ".tsx", ".java", ".go", ".rs", ".rb", ".php", ".cs", ".c", ".h", ".cc")
DEFINES = re.compile(rb"\b(?:def|function|func|fn|class|const|interface|struct) +(?:self\.)?([A-Za-z_]\w{4,})")


def dump(s: Snapshot) -> dict[str, Counter]:
    r = read(s)
    return {"files": Counter((f.path, f.sha, f.language, f.lines, f.parsed, f.has_errors, f.is_test, f.summary, round(f.importance, 6), f.note) for f in r["files"]),
            "symbols": Counter((p, x.name, x.kind, x.start_line, x.end_line, x.name_line, x.signature, x.summary, x.exported) for p, x in r["symbols"]),
            "relationships": Counter(str((e, label)) for e, label in zip(r["edges"], r["labels"], strict=True)),
            "endpoints": Counter(str((e, x)) for e, x in zip(r["endpoints"], r["routes"], strict=True)),
            "overview": Counter([json.dumps({k: v for k, v in s.info["overview"].items() if k not in ("generated_at", "name", "title_words")}, sort_keys=True, default=str)])}


def edit(files: dict[str, bytes], rnd: random.Random) -> tuple[dict[str, bytes], list[str]]:
    """A few random changes of the kinds that people make."""
    new, done = dict(files), []
    for _ in range(rnd.randint(1, 4)):
        code = sorted(p for p in new if p.endswith(CODE) and new[p].strip())
        p = rnd.choice(code)
        what = rnd.choice(["line", "delete", "move", "rename", "rename everywhere", "copy", "break", "body"])
        names = DEFINES.findall(new[p])
        if what == "line":
            new[p] = b"\n\n" + new[p]
        elif what == "delete":
            del new[p]
        elif what == "move":
            folder, _, base = p.rpartition("/")
            new[f"{folder}/moved/{base}".lstrip("/")] = new.pop(p)
        elif what == "copy":
            stem, _, ext = p.rpartition(".")
            new[f"{stem}_copy.{ext}"] = new[p]
        elif what == "break":
            new[p] = new[p][: len(new[p]) // 2]
        elif what == "body":
            lines = new[p].split(b"\n")
            del lines[rnd.randrange(len(lines))]
            new[p] = b"\n".join(lines)
        elif names:
            n = rnd.choice(names)
            for q in [p] if what == "rename" else code:
                new[q] = re.sub(rb"\b" + n + rb"\b", n + b"_x", new[q])
        done.append(what)
    return new, done


def differences(a: dict, b: dict) -> dict[str, list]:
    return {k: [f"- {x}"[:400] for x in list((a[k] - b[k]).elements())[:4]] + [f"+ {x}"[:400] for x in list((b[k] - a[k]).elements())[:4]] for k in a if a[k] != b[k]}


STEP = "from codescope.worker import claim, execute\nwhile j := claim('victim'): execute(j)\n"


def killed(p: Product, name: str, data: bytes, rnd: random.Random, longest: float) -> tuple[Snapshot, int]:
    """Import in a process of its own that is killed at random moments, then let it finish."""
    from sqlalchemy import select

    from codescope.db import session_scope
    from codescope.models import Job, now

    pid = p.client.post("/api/projects", json={"name": name}).json()["id"]
    rid = p.client.post(f"/api/projects/{pid}/repositories/upload", files={"file": (f"{name}.zip", data)}, data={"name": name}).json()["id"]
    kills = 0
    for _ in range(2):  # a job is given up after three attempts
        child = subprocess.Popen([sys.executable, "-c", STEP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            child.wait(2 + rnd.random() * longest)
            break
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True, check=False)
            child.wait(20)
            kills += 1
        with session_scope() as db:
            for job in db.scalars(select(Job).where(Job.repository_id == rid, Job.status == "running")):
                job.heartbeat_at = now() - timedelta(hours=2)
    return p._finish(rid), kills


def main(folder: str, seed: int, names: list[str]) -> None:
    rnd, wrong, rounds = random.Random(seed), 0, 0
    with Product() as p:
        for name in names:
            files = contents((Path(folder) / "zip" / f"{name}.zip").read_bytes())
            repo = p.load("u", pack(files))
            for i in range(4):
                files, what = edit(files, rnd)
                t = time.perf_counter()
                updated = p.update(repo.id, pack(files))
                diff = differences(dump(updated), dump(p.load("f", pack(files))))
                rounds += 1
                wrong += bool(diff)
                print(name, f"edit {i}", what, "SAME" if not diff else f"DIFFERENT {json.dumps(diff, ensure_ascii=False)[:2500]}", f"{time.perf_counter() - t:.0f}s", flush=True)
            fresh = p.load("k", pack(files))
            seconds = fresh.info["version"]["stats"].get("seconds") or 5
            s, kills = killed(p, "k", pack(files), rnd, seconds)
            diff = differences(dump(s), dump(fresh))
            rounds += 1
            wrong += bool(diff)
            print(name, f"killed {kills} times", "SAME" if not diff else f"DIFFERENT {json.dumps(diff, ensure_ascii=False)[:2500]}", flush=True)
    print(f"{rounds - wrong} of {rounds} equal")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3:] or ["js", "rust", "java", "cs", "ruby", "c", "mono"])
