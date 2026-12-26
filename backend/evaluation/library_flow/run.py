"""How often RepoWeave finds the flows that the tests of CodeQL expect.

    python -m evaluation.library_flow.run                   # the half for tuning
    python -m evaluation.library_flow.run --held-out        # the other half: figures only, no lines
    python -m evaluation.library_flow.run --without-library # names of calls only, as before ``intel/library.py``
    python -m evaluation.library_flow.run --prepare codeql-main.zip

Two sets. In ``tracing`` a value called SOURCE must reach the calls of SINK that are marked with ``flow=`` and no other.
In the other set a line marked ``Alert`` must be a sink that a value from outside reaches, and is not called safe; a line
without a mark must not be said to take the value as part of its text. Lines that CodeQL itself is said to get wrong
(``MISSING``, ``SPURIOUS``) are counted in neither way. Files are divided by a hash of their name.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
CASES = HERE / "cases.zip"
WANTED = {
    "tracing": [("python", f"python/ql/test/library-tests/dataflow/{x}/") for x in ("basic", "coverage", "fieldflow", "match", "summaries")],
    "python": [(k, f"python/ql/test/query-tests/Security/{x}/") for k, x in (("022", "CWE-022-PathInjection"), ("078", "CWE-078-CommandInjection"), ("079", "CWE-079-ReflectedXss"), ("089", "CWE-089-SqlInjection"), ("918", "CWE-918-ServerSideRequestForgery"))],
    "javascript": [(k, f"javascript/ql/test/query-tests/Security/{x}/") for k, x in (("022", "CWE-022/TaintedPath"), ("078", "CWE-078/CommandInjection"), ("079", "CWE-079/ReflectedXss"), ("089", "CWE-089"), ("918", "CWE-918"))],
    "java": [(k, f"java/ql/test/query-tests/security/CWE-{k}/") for k in ("022", "078", "079", "089", "918")],
    "go": [(k, f"go/ql/test/query-tests/Security/CWE-{k}/") for k in ("022", "078", "079", "089", "918")],
    "csharp": [(k, f"csharp/ql/test/query-tests/Security Features/{x}/") for k, x in (("022", "CWE-022/TaintedPath"), ("078", "CWE-078"), ("079", "CWE-079/XSS"), ("089", "CWE-089"))],
    "ruby": [(k, f"ruby/ql/test/query-tests/security/{x}/") for k, x in (("022", "cwe-022"), ("078", "cwe-078/CommandInjection"), ("079", "cwe-079"), ("089", "cwe-089"), ("918", "cwe-918"))],
}
KINDS = {"022": {"file"}, "078": {"process"}, "079": {"page", "response"}, "089": {"database"}, "918": {"network"}}
OTHER = re.compile(r"(^|/)(vendor|stubs|node_modules|CONSISTENCY|Generated|org|io|jquery)(/|$)|\.min\.js$|jquery", re.I)
OTHER_QUERY = re.compile(r"concatenated|relative-path|zipslip|android|additional-sources|client-side")


def prepare(archive: Path) -> None:
    kept: Counter = Counter()
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(CASES, "w", zipfile.ZIP_DEFLATED) as out:
        def put(name: str, data: bytes) -> None:
            out.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)

        put("COMMIT", z.comment)
        put("LICENSE", next(z.read(i) for i in z.infolist() if i.filename.count("/") == 1 and i.filename.endswith("/LICENSE")))
        for i in sorted(z.infolist(), key=lambda i: i.filename):
            path = i.filename.split("/", 1)[-1]
            hit = next(((s, k, d) for s, dirs in WANTED.items() for k, d in dirs if path.startswith(d)), None)
            if hit is None or not re.search(r"\.(py|js|jsx|ts|tsx|java|go|cs|rb)$", path) or i.file_size > 150_000:
                continue
            group, kind, folder = hit
            inside, data = path[len(folder):], z.read(i)
            if OTHER.search(inside) or re.search(rb"(?i)copyright|licen[cs]ed under|@license", data):
                continue
            put(f"{group}/{kind if group != 'tracing' else folder.split('/')[-2]}/{inside}", data)
            kept[group] += 1
    print(dict(kept), f"{CASES.stat().st_size:,} bytes")


def held_out(path: str) -> bool:
    return hashlib.sha256(path.encode()).digest()[0] % 2 == 1


def marks(source: str) -> tuple[set[int], set[int]]:
    """(lines that must be found, lines that are not counted)."""
    expected, ignored = set(), set()
    for at, line in enumerate(source.splitlines(), 1):
        m = re.search(r"(?://|#|/\*|<!--)\s*\$(.*)", line)
        if not m or not re.search(r"Alert|has(?:Taint|Value)Flow", m[1]):
            continue
        said = re.split(r"\b(?:MISSING|SPURIOUS)\b", m[1])
        named = re.findall(r"(?:Alert|has(?:Taint|Value)Flow)(?:\[([^\]]*)\])?", said[0])
        if any(not OTHER_QUERY.search(x) for x in named):
            expected.add(at)
        else:
            ignored.add(at)
    return expected, ignored


def functions(language: str, source: bytes) -> list[int]:
    """One line inside each function of a file, and one outside all of them."""
    from codescope.intel.flow import find_function
    from codescope.intel.parsing import parse_tree

    tree, seen = parse_tree(language, source), {}
    for line in range(1, source.count(b"\n") + 2):
        fn = find_function(tree.root_node, language, line) if tree is not None else None
        seen.setdefault((fn.node.start_byte, fn.node.end_byte) if fn is not None else None, line)
    return list(seen.values())


def from_outside(g, f, kinds: set[str]) -> dict[int, bool]:  # noqa: ANN001
    """Lines of a file where a value from outside arrives in a sink -> whether it is said to become part of the text there."""
    from codescope.services.trace import reaches
    from codescope.services.verdict import TEXT

    found: dict[int, bool] = {}
    for line in functions(f.language, g.source(f)):
        for p in reaches(g, f.path, line)["paths"]:
            if p["sink"]["path"] == f.path and p["sink"]["kind"] in kinds and not p["safe"]:
                found[p["sink"]["line"]] = found.get(p["sink"]["line"], False) or p["verdict"] == TEXT
    return found


def traced(g, f) -> dict[int, bool]:  # noqa: ANN001
    """Lines with a call of SINK in this file -> whether a use of SOURCE reaches it."""
    from codescope.services.reader import Reader
    from codescope.services.trace import Tracer

    reader = Reader(g, seconds=600, functions=5000)
    out: dict[int, bool] = {}
    fns = {fn.key: fn for line in functions(f.language, g.source(f)) if (fn := reader.at(f, line)) is not None}
    for fn in fns.values():
        for c in fn.calls:
            if c["name"] in ("SINK", "SINK_F"):
                out.setdefault(c["line"], False)
    for fn in fns.values():
        for i, n in enumerate(fn.nodes):
            if n["k"] == "use" and n["n"] == "SOURCE":
                t = Tracer(g, False, reader)
                t.run([(fn, i, "")])
                for key, at in t.out:
                    owner = t.fns[key]
                    if owner.nodes[at]["k"] == "arg" and owner.calls[owner.nodes[at]["call"]]["name"] in ("SINK", "SINK_F") and owner.file.path == f.path:
                        out[owner.calls[owner.nodes[at]["call"]]["line"]] = True
    return out


def measure(held: bool, show: bool, only: str = "") -> dict:
    from codescope.db import session_scope
    from codescope.models import File, Repository
    from codescope.services.graph import RepoGraph

    from ..product import Product

    with zipfile.ZipFile(CASES) as z:
        files = {i: z.read(i) for i in z.namelist() if "/" in i}
    out: dict = {}
    with Product() as product:
        for group in WANTED:
            if only and group != only:
                continue
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for name, data in files.items():
                    if name.startswith(group + "/"):
                        z.writestr("cases/" + name.split("/", 1)[1], data)
            shot, total = product.load(group, buf.getvalue()), Counter()
            with session_scope() as db:
                repo = db.get(Repository, shot.id)
                g = RepoGraph.current(db, repo)
                for f in db.query(File).filter(File.version_id == g.v.id).order_by(File.path).all():
                    if held_out(f"{group}/{f.path}") != held or not f.parsed:
                        continue
                    source = g.source(f).decode("utf-8", "replace")
                    lines = source.splitlines()
                    total["files"] += 1
                    if group == "tracing":
                        for line, reached in traced(g, f).items():
                            said = lines[line - 1].partition("# $")[2]
                            if re.search(r"MISSING|SPURIOUS", said):
                                continue
                            must = "flow=" in said
                            total["expected" if must else "clean"] += 1
                            total["found" if must else "false"] += reached
                            if show and reached != must:
                                print(f"  {'missed' if must else 'false '} {f.path}:{line} {lines[line - 1].strip()[:110]}")
                        continue
                    expected, ignored = marks(source)
                    got = from_outside(g, f, KINDS[f.path.split("/")[0]])
                    near = {at: next((x for x in (at, at - 1, at + 1, at + 2) if x in got), None) for at in expected}
                    hits = {x for x in near.values() if x is not None}
                    wrong = {x for x, sure in got.items() if sure and x not in hits | expected | ignored}
                    total["expected"] += len(expected)
                    total["found"] += len(hits and [1 for x in near.values() if x is not None])
                    total["as text"] += sum(got[x] for x in near.values() if x is not None)
                    total["false"] += len(wrong)
                    if show:
                        for x in sorted(a for a, b in near.items() if b is None):
                            print(f"  missed {f.path}:{x} {lines[x - 1].strip()[:120]}")
                        for x in sorted(wrong):
                            print(f"  false  {f.path}:{x} {lines[x - 1].strip()[:120]}")
            out[group] = dict(total)
            print(group, dict(total), flush=True)
    return out


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--prepare", type=Path)
    a.add_argument("--held-out", action="store_true")
    a.add_argument("--without-library", action="store_true")
    a.add_argument("--show", action="store_true", help="print the lines that went wrong; not for the half that is held out")
    a.add_argument("--only", default="")
    a.add_argument("--json", type=Path)
    o = a.parse_args()
    if o.prepare:
        prepare(o.prepare)
        return
    if o.show and o.held_out:
        a.error("the held-out half is not for looking at")
    if o.without_library:
        from codescope.services import analysis_jobs

        with_library = analysis_jobs.facts  # the facts are made in another process, so what the library said is taken out here

        def facts(*args, **more):  # noqa: ANN002, ANN003, ANN202
            return [x if x.get("reason") or "calls" not in x else x | {"calls": [c | {"lib": None} for c in x["calls"]], "nodes": [{k: v for k, v in n.items() if k not in ("outer", "sink")} for n in x["nodes"]]} for x in with_library(*args, **more)]

        analysis_jobs.facts = facts
    out = measure(o.held_out, o.show, o.only)
    if o.json:
        o.json.write_text(json.dumps(out, indent=1) + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main()
