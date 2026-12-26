"""Measure how accurate RepoWeave is: ``uv run python -m evaluation.run [repository ...]``.

Writes evaluation/results.json (every number and every miss) and evaluation/RESULTS.md.
Repositories come from the folder in EVALUATION_REPOS, or are downloaded at pinned commits.
"""

from __future__ import annotations

import ast
import json
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from . import measures as M
from .product import Product
from .python_truth import Resolver
from .report import write
from .repos import REPOS, archive, contents

HERE = Path(__file__).parent


def main(only: list[str]) -> None:
    started = time.perf_counter()
    names = [n for n in REPOS if not only or n in only]
    out: dict = {"date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"), "python": platform.python_version(), "system": f"{platform.system()} {platform.release()}", "repositories": {}}
    pooled, held, general = M.Tally(), M.Tally(), M.Tally()
    with Product() as p:
        from codescope.intel import ENGINE_VERSION

        out["engine"] = ENGINE_VERSION
        snaps, sources = {}, {}
        for n in names:
            t0, spec, t = time.perf_counter(), REPOS[n], M.Tally()
            data = archive(n)
            files = contents(data)
            snap = p.load(n, data)
            snaps[n], sources[n] = snap, files
            extra: dict = {}
            code = [f for f in snap.rows["files"] if f.language and f.pack and f.language not in ("text", "ini", "env", "scss", "markdown")]
            for f in code:
                t.add("files parsed", f.parsed, f"{f.path}: {f.note}")
                valid = True
                if f.language == "python":
                    try:
                        ast.parse(files[f.path])
                    except (SyntaxError, ValueError):
                        valid = False
                if f.parsed and valid:
                    t.add("parsed without an unknown part", not f.has_errors, f.path)
            if (M.TRUTH / f"{n}.json").exists():
                M.labelled(snap, M.load(n), spec, t, pooled)
            if "python_roots" in spec and n != "bookshop":
                extra = M.python_repo(snap, Resolver(files, spec["python_roots"]).truth, t, held if spec.get("held_out") else pooled, n)
                M.judged_sample(extra["open cases"], t, n)
            out["repositories"][n] = {"commit": spec["commit"], "files": len(snap.rows["files"]), "index seconds": snap.info["version"]["stats"]["seconds"], "measures": t.out(), **extra}
            print(f"{n}: {time.perf_counter() - t0:.1f}s", flush=True)
        out["reasons"] = M.judged_reasons(snaps)
        out["answers"] = M.questions(snaps, sources, general)
        M.explanations(general)
        M.languages(general)
        out["hard constructs"] = M.edge_cases(p, general)
        updates = []
        if "bookshop" in names:
            f = sources["bookshop"]
            pr = "backend/app/services/pricing.py"
            updates.append(M.incremental(p, f, "bookshop", {pr: f[pr].replace(b"subtotal", b"sum_up"), "backend/app/services/payments.py": None, "backend/app/services/refunds.py": b"from app.models import Order\n\n\ndef refund(order: Order):\n    return order.id\n",
                                                            "web/src/api.ts": f["web/src/api.ts"].replace(b"/orders", b"/orders/new")}, general))
        if "flask" in names:
            f = sources["flask"]
            h = "src/flask/helpers.py"
            updates.append(M.incremental(p, f, "flask", {h: b"# moved down one line\n" + f[h], "src/flask/signals.py": None, "src/flask/extra.py": f["src/flask/signals.py"], "tests/test_new.py": b"import flask\n\n\ndef test_a():\n    flask.Flask('a')\n"}, general))
        out["updates"] = updates
    out["overall"], out["certainty"], out["held out"], out["seconds"] = general.out(), pooled.out(), held.out(), round(time.perf_counter() - started, 1)
    suffix = "" if not only else "-partial"
    (HERE / f"results{suffix}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), "utf-8")
    (HERE / f"RESULTS{suffix}.md").write_text(write(out), "utf-8")
    print(f"done in {out['seconds']}s, engine {out['engine']}")


if __name__ == "__main__":
    main(sys.argv[1:])
