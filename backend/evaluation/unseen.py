"""Judge an engine on repositories that its authors have never seen: ``python -m evaluation.unseen <data folder> <tag> [repository ...]``.

The data folder holds zip/<name>.zip, truth/* and receives out/<tag>.json. It is kept outside the project on purpose:
a name or a case that is printed in the project stops being unseen. Truth comes from hand labels written before any
output was read, from compilers (TypeScript, javac, gcc) and from path rules. Nothing of a repository is executed.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from .measures import DECLINE, Tally, python_repo, reason, share
from .product import Edge, Product, Snapshot
from .repos import contents

LANG = {"ts": "TypeScript", "js": "JavaScript", "java": "Java", "go": "Go", "cs": "C#", "php": "PHP", "ruby": "Ruby", "rust": "Rust", "c": "C", "cpp": "C++", "mono": "Python"}
CTORS = {"__init__", "constructor", "__construct", "initialize", "new"}
CALLS = {"calls", "renders", "publishes"}
NOT_HERE = ("received as the parameter", "same event or queue", "may run instead", "passed as a value")


class Judge:
    """Collects single judgements. Everything else is counting."""

    def __init__(self, repo: str):
        self.repo, self.rows = repo, []

    def add(self, measure: str, kind: str, ok: bool, detail: str = "", edge: Edge | None = None, lang: str = "", certainty: str = "") -> None:
        self.rows.append({"repo": self.repo, "language": lang or LANG[self.repo], "measure": measure, "kind": kind, "ok": bool(ok), "detail": detail,
                          "certainty": edge.certainty if edge else certainty, "reason": reason(edge) if edge else ""})


def read(snap: Snapshot) -> dict:
    """The stored rows with labels, for either engine."""
    from sqlalchemy import select

    from codescope.db import session_scope
    from codescope.models import Endpoint, File, Relationship, Repository, Symbol

    rows = dict(snap.rows)
    with session_scope() as db:
        vid = db.get(Repository, snap.id).current_version_id
        rows["labels"] = [x.label for x in db.scalars(select(Relationship).where(Relationship.version_id == vid))]
        home = dict(db.execute(select(Symbol.id, File.path).join(File, File.id == Symbol.file_id).where(Symbol.version_id == vid)).all())
        rows["guarded"] = [(home.get(x.src_symbol_id, ""), home.get(x.dst_symbol_id, "")) for x in db.scalars(select(Relationship).where(Relationship.version_id == vid)) if x.kind == "guards"]
        rows["routes"] = [{"framework": x.framework, "handler": x.handler, "certainty": "verified" if x.confidence >= 0.95 else "inferred"} for x in db.scalars(select(Endpoint).where(Endpoint.version_id == vid))]
    if len(rows["labels"]) != len(rows["edges"]):
        raise RuntimeError("labels and edges differ")
    return rows


def labels(text: str) -> dict:
    out: dict = defaultdict(list)
    for line in text.splitlines():
        if not line.strip():
            continue
        k, rest = line[0], line[2:]
        if k == "F":
            m = re.fullmatch(r"(.+) (\d+) (\d+) (\S+)", rest)
            out["F"].append({"path": m[1], "start": int(m[2]), "end": int(m[3]), "name": m[4], "calls": [], "unclear": set()})
        elif k == "C":
            alts = [re.fullmatch(r"(.+):(\d+) (\S+)", a.strip()) for a in rest.split("|")]
            out["F"][-1]["calls"].append([(a[1], int(a[2]), a[3]) for a in alts])
        elif k == "U":
            out["F"][-1]["unclear"].add(rest)
        elif k == "E":
            method, tail = rest.split(" ", 1)
            path, file, handler = tail.rsplit(" ", 2) if tail.count(" ") == 2 else (tail.split(" ")[0], " ".join(tail.split(" ")[1:-1]), tail.split(" ")[-1])
            out["E"].append((method, path, file, handler))
        elif k in "KQP":
            out[k].append(re.fullmatch(r"(\S+) (.+) (\d+)", rest).groups() if k == "K" else re.fullmatch(r"(.+) (\d+) (.+)", rest).groups())
        else:
            out[k].append(rest)
    return out


def hits(e: Edge, target: tuple[str, int, str]) -> bool:
    path, line, name = target
    if e.dst_path != path:
        return False
    if e.dst_name == name:
        return not line or abs(e.dst_line - line) <= 2
    return name[:1].isupper() and e.dst_name in CTORS and line <= e.dst_line <= line + 400


def is_test(path: str) -> bool:
    return bool(re.search(r"(^|/)(tests?|spec)/|_test\.go$|\.test\.|Test\.java$|/src/test/", path))


def hand_calls(j: Judge, rows: dict, lab: dict) -> None:
    by_file = defaultdict(list)
    for e in rows["edges"]:
        by_file[e.src_path].append(e)
    symbols = {(p, s.name): s for p, s in rows["symbols"]}
    names = {(p, s.name, s.name_line) for p, s in rows["symbols"]}
    for f in lab["F"]:
        j.add("recall", "symbols", any((f["path"], f["name"], n) in names for n in range(f["start"] - 1, f["start"] + 8)) or (f["path"], f["name"]) in symbols, f"{f['path']}:{f['start']} {f['name']}")
        inside = [e for e in by_file[f["path"]] if e.kind in CALLS and f["start"] <= e.line <= f["end"]]
        loose = [e for e in by_file[f["path"]] if e.kind in CALLS and not e.src_name]  # from the file as a whole: one row at its first line
        creations = [e for e in by_file[f["path"]] if e.kind == "queries" and f["start"] <= e.line <= f["end"]]  # Model.new may be shown as data access
        for c in f["calls"]:
            hit = [e for e in [*inside, *creations, *loose] if any(hits(e, t) for t in c)]
            text = f"{f['path']}:{f['start']} {f['name']} -> {c[0][0]}:{c[0][1]} {c[0][2]}"
            j.add("recall", "calls", bool(hit), text)
            j.add("recall, verified only", "calls", any(e.certainty == "verified" for e in hit), text)
            if is_test(f["path"]) and not is_test(c[0][0]):
                j.add("recall", "tests", any(e.kind == "tests" and e.src_path == f["path"] and e.src_name == f["name"] and any(hits(e, t) for t in c) for e in rows["edges"]), text)
        for e in inside:
            if e.kind == "publishes":
                continue
            ok = any(hits(e, t) for c in f["calls"] for t in c)
            owner = Path(e.dst_path).stem.split(".")[0]
            if not ok and (e.provenance.startswith(NOT_HERE) or {e.dst_name, owner} & f["unclear"]):
                continue
            j.add("precision", "calls", ok, f"{e.src_path}:{e.line} {e.src_name} -> {e.dst_path}:{e.dst_line} {e.dst_name} [{e.provenance}]", e)


# ---- truth from compilers ----------------------------------------------------------------
def near(entries: list[dict], line: int, name: str, slack: int = 8) -> list[dict]:
    same = [x for x in entries if x["name"] == name]
    exact = [x for x in same if x["line"] == line]
    return exact or [x for x in same if 0 < x["line"] - line <= slack]


def compiler_calls(j: Judge, rows: dict, calls: list[dict], files: set[str], lang: str = "", prefix: str = "", implements: list[dict] | None = None) -> None:
    """``calls``: path, line, name, targets [(path, first line, last line, name)] | [] when outside | None when open; ``count`` false leaves recall alone."""
    at, mine = defaultdict(list), defaultdict(list)
    for c in calls:
        at[prefix + c["path"]].append(c)
    for e in rows["edges"]:
        if e.kind in {"calls", "renders"} and e.src_path in files:
            mine[e.src_path].append(e)

    family = {(i["path"], i["target"]) for i in implements or []}  # a call through an interface may be shown at the class behind it

    def match(e: Edge, c: dict) -> bool:
        for p, _, _, n in c["targets"] or []:
            if e.dst_path == prefix + p and e.dst_name == n and e.dst_kind in ("class", "struct", "record", "type", "enum"):
                return True  # the constructor is meant, the class is shown
            if e.dst_name == n and (e.dst_path, prefix + p) in family:
                return True
        return any(e.dst_path == prefix + p and (a - 1 <= e.dst_line <= b + 1 and (e.dst_name == n or n == "default" or n[:1].isupper() and e.dst_name in CTORS | {n})) for p, a, b, n in c["targets"] or [])

    spans = defaultdict(list)
    for p, s in rows["symbols"]:
        if s.kind in ("function", "method", "constructor"):
            spans[p].append((s.start_line, s.end_line))
    seen = set()  # one judgement per caller and target: the engine keeps one row for them, at the first line
    for path, cs in at.items():
        for c in cs:
            if c["targets"] and c.get("count", True):
                around = max(((a, b) for a, b in spans[path] if a <= c["line"] <= b), default=(0, 0))
                if (path, around, c["targets"][0]) in seen:
                    continue
                seen.add((path, around, c["targets"][0]))
                hit = [e for e in mine[path] if match(e, c) and (not e.src_name or e.src_range[0] <= c["line"] <= e.src_range[1])]
                text = f"{path}:{c['line']} {c['name']} -> {c['targets'][0][0]}:{c['targets'][0][1]}"
                kind = c.get("kind", "calls")
                j.add("recall", kind, bool(hit), text, lang=lang)
                j.add("recall, verified only", kind, any(e.certainty == "verified" for e in hit), text, lang=lang)
    for path, es in mine.items():
        for e in es:
            if e.provenance.startswith(NOT_HERE):
                continue
            here = near(at[path], e.line, e.dst_name)
            if not here and e.dst_name in CTORS:
                here = [c for c in at[path] if 0 <= c["line"] - e.line <= 8 and match(e, c)]
            if any(match(e, c) for c in here):
                ok = True
            elif not here or any(c["targets"] is None for c in here):
                continue
            else:
                ok = False
            j.add("precision", "renders" if e.kind == "renders" else "calls", ok, f"{path}:{e.line} {e.src_name} -> {e.dst_path}:{e.dst_line} {e.dst_name} [{e.provenance}]", e, lang=lang)


def typescript(j: Judge, rows: dict, t: dict, sources: dict[str, bytes], lang: str, prefix: str = "") -> None:
    files = {prefix + f for f in {c["path"] for c in t["calls"]} | {c["path"] for c in t["open"]} | {c["path"] for c in t["imports"]}}
    text = {f: sources[f].decode("utf-8", "replace").splitlines() for f in files | {prefix + x["path"] for c in t["calls"] for x in c["targets"]} if f in sources}
    plain = {(f["path"], f["line"]) for f in t["functions"]}

    def known(x: dict) -> bool:  # a function, class or top-level value; not a parameter or a local result
        if x["what"] in ("Parameter", "BindingElement", "PropertyAccessExpression"):
            return False
        line = text[prefix + x["path"]][x["line"] - 1]
        return (x["path"], x["line"]) in plain or x["what"] in ("FunctionDeclaration", "ClassDeclaration", "MethodDeclaration") or x["what"] == "VariableDeclaration" and bool(re.match(r"(export )?(const|let|var) ", line))

    calls = [{"path": c["path"], "line": c["line"], "name": c["name"], "kind": c["kind"], "targets": None if any(x["what"] == "PropertyAccessExpression" for x in c["targets"]) else [(x["path"], x["line"], x["line"], x["name"]) for x in c["targets"]], "count": all(known(x) for x in c["targets"])} for c in t["calls"]]
    calls += [{"path": c["path"], "line": c["line"], "name": c["name"], "targets": [] if c["external"] else None} for c in t["open"]]
    compiler_calls(j, rows, calls, files, lang, prefix)
    imports(j, rows, [{"path": prefix + i["path"], "targets": [prefix + i["target"]]} for i in t["imports"]], files, lang)
    bases(j, rows, [i | {"path": prefix + i["path"], "target": i["target"] and prefix + i["target"]} for i in t["inherits"]], lang)
    names = {(p, s.name, s.name_line) for p, s in rows["symbols"]}
    for f in t["functions"]:
        j.add("recall", "symbols", (prefix + f["path"], f["name"], f["line"]) in names or f["name"] == "default", f"{prefix}{f['path']}:{f['line']} {f['name']}", lang=lang)


def java(j: Judge, rows: dict, t: list[dict]) -> None:
    calls = []
    for x in t:
        if x["k"] == "call":
            g = x["target"]
            if g and not g["name"]:
                continue
            calls.append({"path": x["path"], "line": x["line"], "name": x["name"], "targets": [(g["path"], g["start"], g["end"], g["name"])] if g else [] if x["known"] else None})
    files = {x["path"] for x in t}
    parents = [{"path": x["path"], "target": x["target"]["path"]} for x in t if x["k"] == "inherit" and x["target"]]
    compiler_calls(j, rows, calls, files, implements=parents)
    imports(j, rows, [{"path": x["path"], "targets": [x["target"]["path"]]} for x in t if x["k"] == "import"], files)
    bases(j, rows, [{"path": x["path"], "type": x["name"].split(">")[0], "base": x["name"].split(">")[1], "target": x["target"]["path"] if x["target"] else ""} for x in t if x["k"] == "inherit" and x["name"][0] != ">" and x["known"]])
    names = {(p, s.name) for p, s in rows["symbols"]}
    for x in t:
        if x["k"] == "symbol" and x["name"] and x["name"] != "<init>":
            j.add("recall", "symbols", (x["path"], x["name"]) in names, f"{x['path']}:{x['line']} {x['name']}")


def gcc(j: Judge, rows: dict, folder: Path, key: str, sources: dict[str, bytes]) -> None:
    """Call graphs written by gcc -fcallgraph-info at -O0."""
    where: dict[str, set] = defaultdict(set)
    edges, mark = [], f"/src/{key}/"

    def place(label: str) -> tuple[str, int]:
        m = re.fullmatch(r"(.*):(\d+):\d+", label.split("\\n")[1] if "\\n" in label else label)
        return (m[1].split(mark, 1)[1] if mark in m[1] else "", int(m[2])) if m else ("", 0)

    def short(label: str) -> str:
        s = re.sub(r"\s*\[with .*", "", label.split("\\n")[0])
        while (n := re.sub(r"<[^<>]*>", "", s)) != s:
            s = n
        return re.split(r"::|\s|\*|&", s.split("(")[0].strip())[-1]

    label: dict[str, str] = {}
    for ci in sorted(folder.glob(("c_" if key == "c" else "p_") + "*.ci")):
        text = ci.read_text("utf-8", "replace")
        for title, lab in re.findall(r'node: \{ title: "([^"]*)" label: "([^"]*)"', text):
            label[title] = lab
            where[title].add(place(lab))
        edges += re.findall(r'edge: \{ sourcename: "([^"]*)" targetname: "([^"]*)" label: "([^"]*)"', text)
    lines = {f: d.decode("utf-8", "replace").splitlines() for f, d in sources.items() if f.endswith((".c", ".h", ".cc"))}
    seen, calls = set(), []
    for _, dst, lab in edges:
        path, line = place(lab)
        if not path or (path, line, dst) in seen or path not in lines:
            continue
        seen.add((path, line, dst))
        name = "" if dst == "__indirect_call" else short(label.get(dst, dst))
        code = lines[path][line - 1] if line <= len(lines[path]) else ""
        if not name:
            for n in re.findall(r"(\w+)\s*\(", code):
                calls.append({"path": path, "line": line, "name": n, "targets": None})
            continue
        spots = [(p, 1, 10**6, name) if key == "c" else (p, n - 1, n + 1, name) for p, n in where[dst] if p]  # in C a second variant in the same file is for another platform
        calls.append({"path": path, "line": line, "name": name, "targets": spots, "count": bool(re.search(rf"\b{re.escape(name)}\s*(<[^>]*>)?\s*\(", code))})
    compiler_calls(j, rows, calls, {c["path"] for c in calls})


def imports(j: Judge, rows: dict, truth: list[dict], files: set[str] | None = None, lang: str = "") -> None:
    want, got = defaultdict(set), defaultdict(list)
    for i in truth:
        want[i["path"]].update(i["targets"])
    for e in rows["edges"]:
        if e.kind == "imports":
            got[e.src_path].append(e)
    under = lambda e, x: e.dst_path == x or x.endswith("/") and e.dst_path.startswith(x)  # noqa: E731
    for p, xs in want.items():
        for x in xs:
            if x != p:
                j.add("recall", "imports", any(under(e, x) for e in got[p]), f"{p} -> {x}", lang=lang)
    for p in files if files is not None else want:
        for e in got[p]:
            if e.dst_path.endswith((".json", ".css", ".scss", ".svg", ".html", ".md", ".sql")):
                continue  # data files: the compilers and path rules used here do not list them
            if e.dst_path.endswith(".php") and e.provenance in ("relative path", "unique file name"):
                continue  # require with a computed path: outside the name rules
            j.add("precision", "imports", any(under(e, x) for x in want[p]), f"{p}:{e.line} -> {e.dst_path} [{e.provenance}]", e, lang=lang)


def bases(j: Judge, rows: dict, truth: list[dict], lang: str = "") -> None:
    got = defaultdict(list)
    for e in rows["edges"]:
        if e.kind in ("inherits", "implements"):
            got[(e.src_path, e.src_name)].append(e)
    kinds = {e.kind for e in rows["edges"]}
    for i in truth:
        es = [e for e in got[(i["path"], i["type"])] if e.dst_name == i["base"]]
        text = f"{i['path']} {i['type']} -> {i['target']} {i['base']}"
        if i["target"]:
            hit = [e for e in es if e.dst_path == i["target"]]
            j.add("recall", "inheritance", bool(hit), text, lang=lang)
            if hit and i.get("how") == "implements" and "implements" in kinds:
                j.add("right kind", "implements", any(e.kind == "implements" for e in hit), text, lang=lang)
        for e in es:
            j.add("precision", "inheritance", bool(i["target"]) and e.dst_path == i["target"], f"{text} got {e.dst_path} [{e.provenance}]", e, lang=lang)


# ---- routes, guards, data, events, settings -------------------------------------------------
def shape(path: str) -> str:
    p = re.sub(r"\(\.:format\)|\.\{format\}", "", path)
    p = re.sub(r"\[\.\.\.\w+\]|\[\w+\]|\{\w+\??(:[^}]*)?\}|<[^>]+>|:\w+|\*\w*", "{}", p)
    return "/" + p.strip("/")


def web(j: Judge, rows: dict, lab: dict, complete: bool) -> None:
    eps = [e | r for e, r in zip(rows["endpoints"], rows["routes"], strict=True)]
    code = [e for e in eps if not is_test(e["file"]) and not e["file"].endswith((".yml", ".yaml", ".json", ".md"))]
    fold = str.lower if j.repo == "cs" else str  # ASP.NET does not regard capitals in addresses
    same = lambda a, m, p: (a["method"] == m or "ANY" in (a["method"], m)) and fold(shape(a["path"])) == fold(shape(p))  # noqa: E731
    for m, p, file, handler in lab["E"]:
        hit = [e for e in code if same(e, m, p) and e["file"] == file]
        j.add("recall", "endpoints", bool(hit), f"{m} {p}")
        if hit and handler != "-":
            j.add("right handler", "endpoints", any(handler in (e["handler_name"], e["symbol"]) or handler in re.split(r"\W+", e["handler_name"] or "") for e in ({"handler_name": h["handler"], "symbol": s["handler"]} for h, s in zip(hit, hit, strict=True))), f"{m} {p}: {[e['handler'] for e in hit]}, not {handler}")
    if complete:
        allowed = [(m, p) for m, p, *_ in lab["E"]] + [tuple(x.split(" ", 1)) for x in lab["A"]]
        for e in code:
            if e["framework"] == "Next.js page":
                where = re.sub(r"(^|/)(page|index)$", "", re.sub(r"^(src/)?(app|pages)/|\([^)]*\)/|\.[jt]sx?$", "", e["file"])).replace("[[...", "[...").replace("]]", "]")
                j.add("precision", "endpoints", shape(e["path"]) == shape(where), f"{e['path']} for {e['file']}", certainty=e["certainty"])
                continue
            j.add("precision", "endpoints", any(same(e, m, p) for m, p in allowed), f"{e['method']} {e['path']} in {e['file']}:{e['line']} ({e['framework']})", certainty=e["certainty"])
    guards = {(e.src_name, e.dst_name) for e in rows["edges"] if e.kind == "guards"}
    guards |= {(a, Path(e.dst_path).stem) for e in rows["edges"] if e.kind == "guards" for a in (e.src_name,)} | {(Path(e.src_path).stem, b) for e in rows["edges"] if e.kind == "guards" for b in (e.dst_name, Path(e.dst_path).stem)}
    pairs_of = [e for e in rows["edges"] if e.kind == "guards"]
    for e, (a, b) in zip(pairs_of, rows["guarded"], strict=True):  # the row stands at the route; the handler may be a class in another file
        guards |= {(g, h) for g in (e.src_name, Path(a).stem) for h in (e.dst_name, Path(b).stem) if g and h}
    for x in lab["G"]:
        j.add("recall", "guards", tuple(x.split(" ")) in guards, x)
    whole = {x.split(" ")[0]: set(x.split(" ")[1:]) for x in lab["W"]}  # guards of which every handler is known
    for e in rows["edges"]:
        if e.kind == "guards" and e.src_name in whole and e.dst_name and not is_test(e.src_path):
            j.add("precision", "guards", e.dst_name in whole[e.src_name], f"{e.src_name} before {e.dst_path} {e.dst_name} [{e.provenance}]", e)
    for x in lab["N"]:
        j.add("not claimed wrongly", "guards", tuple(x.split(" ")) not in guards, x)
    pairs = list(zip(rows["edges"], rows["labels"], strict=True))
    for path, line, rest in lab["Q"]:
        model, how = rest.split(" ")
        hit = [(e, t) for e, t in pairs if e.kind == "queries" and e.src_path == path and abs(e.line - int(line)) <= 3 and e.dst_name == model]
        j.add("recall", "queries", bool(hit), f"{path}:{line} {model}")
        said = [(e, t) for e, t in hit if t in ("reads", "writes")]
        if said:
            j.add("right direction", "queries", how in [t for _, t in said], f"{path}:{line} {model}: said {[t for _, t in said]}, is {how}", said[0][0])
    for path, line, name in lab["P"]:
        hit = [e for e, t in pairs if (e.kind == "publishes" or e.provenance.startswith("same event or queue")) and e.src_path == path and abs(e.line - int(line)) <= 3 and (name in (e.dst_name, Path(e.dst_path).stem) or name in (t or ""))]
        j.add("recall", "publishes", bool(hit), f"{path}:{line} {name}")
    for x in lab["L"]:
        path, name, event = x.split(" ")
        j.add("recall", "handles", any(e.kind == "handles" and path in (e.src_path, e.dst_path) and (event in (e.dst_name, e.src_name, Path(e.dst_path).stem, Path(e.src_path).stem) or event in (t or "")) for e, t in pairs), x)
    for key, path, line in lab["K"]:
        j.add("recall", "configures", any(e.kind == "configures" and path in (e.src_path, e.dst_path) and (key in (t or "") or key in (e.src_name, e.dst_name)) for e, t in pairs), f"{key} {path}:{line}")
    for _ in lab["D"]:
        j.add("recall", "configures", any(e.kind == "configures" and "compose" in e.src_path and e.dst_path.startswith("backend/") for e in rows["edges"]), "service to its folder")


# ---- questions --------------------------------------------------------------------------------
def questions(j: Judge, snap: Snapshot, text: str, sources: dict[str, bytes]) -> None:
    for line in text.splitlines():
        parts = [x.strip() for x in line.split(" | ")]
        if line.startswith("#") or parts[0] != j.repo:
            continue
        a = snap.ask(parts[1])
        body = a.get("content", "")
        for c in a.get("citations", []):
            n = len(sources.get(c["path"], b"").splitlines())
            j.add("exists", "citations", c["path"] in sources and 1 <= c["start"] <= c["end"] <= max(n, 1), f"{parts[1]} => {c['path']}:{c['start']}-{c['end']} of {n}")
        ids = {c["id"]: c for c in a.get("citations", [])}
        for name, eid in re.findall(r"`([^`]+)`(?: \*\*)? \[(E\d+)\]", body):
            if name == "inline handler":
                continue  # a description, not a name from the source
            c = ids.get(eid)
            part = "\n".join(sources.get(c["path"], b"").decode("utf-8", "replace").splitlines()[c["start"] - 1:c["end"]]) if c else ""
            j.add("contains what it is cited for", "citations", bool(c) and (name in part or name in c["path"]), f"{parts[1]} => `{name}` {c and c['path']}:{c and c['start']}")
        if parts[2] == "!":
            j.add("declined", "unanswerable questions", bool(DECLINE.search(body)), f"{parts[1]} => {body[:200]!r}")
            continue
        want = [tuple(x.rsplit(":", 1)) for x in parts[2].split(";")]
        found = [(x["path"], x["name"]) for x in snap.get("search", q=parts[1][:200], mode="meaning")["symbols"]]
        multi = " (multi-hop)" if len(parts) > 3 else ""
        rank = next((i for i, x in enumerate(found, 1) if x in want), 0)
        for k in (5, 10):
            j.add(f"hit at {k}", "retrieval" + multi, 0 < rank <= k, f"{parts[1]} (rank {rank or 'none'})")
            for w in want:
                j.add(f"recall at {k}", "retrieval" + multi, w in found[:k], f"{parts[1]}: {w}")
            for x in found[:k]:
                j.add(f"precision at {k}", "retrieval" + multi, x in want)
        j.rows.append({"repo": j.repo, "language": LANG[j.repo], "measure": "reciprocal rank", "kind": "retrieval" + multi, "value": 1 / rank if rank else 0, "ok": bool(rank), "detail": parts[1], "certainty": "", "reason": ""})
        cited = {(c["path"], n) for c in a.get("citations", []) for n in (c["title"], c["title"].split(".")[-1])}
        j.add("cites the right code", "answers" + multi, any(w in cited for w in want), f"{parts[1]} => {body[:160]!r}")
        if len(parts) > 3:
            for step in parts[3].split(">"):
                j.add("steps of the chain named", "answers" + multi, step in body, f"{parts[1]}: {step}")


def explanations(j: Judge, snap: Snapshot, text: str, sources: dict[str, bytes]) -> None:
    from codescope.intel.explain import explain_selection

    language = {f.path: f.language for f in snap.rows["files"]}

    def flat(x: object) -> str:
        return x if isinstance(x, str) else " \n ".join(map(flat, x.values() if isinstance(x, dict) else x)) if isinstance(x, dict | list | tuple) else str(x) if isinstance(x, int) else ""

    for line in text.splitlines():
        parts = [x.strip() for x in line.split(" | ")]
        if len(parts) < 7 or parts[0] != j.repo:
            continue
        path, start, end = parts[1], int(parts[2]), int(parts[3])
        out = explain_selection(language.get(path) or "", sources[path], start, end, parts[4])
        said = flat({k: v for k, v in out.items() if k not in ("level", "title", "source", "code")})
        must, never = parts[5].split(";;"), parts[6].split(";;")
        for m in must:
            j.add("fact stated", "explanations", bool(re.search(m, said, re.I)), f"{path}:{start} lacks {m}")
        for m in never:
            hit = re.search(m, said, re.I)
            j.add("nothing false", "explanations", not hit, f"{path}:{start} says {said[max(0, hit.start() - 60):hit.end() + 40]!r}" if hit else "")


def deeper(j: Judge, snap: Snapshot, cases: dict, sources: dict[str, bytes]) -> None:
    """Trace, behaviour, impact, flow, start of the program and comparison, on cases worked out by hand."""

    def get(route: str, **params: object) -> dict | None:
        r = snap.p.client.get(f"/api/repositories/{snap.id}/{route}", params=params)
        return r.json() if r.status_code == 200 else None

    ids = defaultdict(list)
    for p, s in snap.rows["symbols"]:
        ids[(p, s.name)].append(s.id)
    here = lambda k: [c for c in cases[k] if c["repo"] == j.repo]  # noqa: E731
    seen = lambda nodes, p, n: any(x["path"] == p and (not n or abs(x["line"] - n) <= 1) for x in nodes)  # noqa: E731
    for c in here("trace"):
        r = get("trace", path=c["path"], line=c["line"], name=c["name"], direction=c["direction"])
        nodes, title = (r or {}).get("nodes", []), f"{c['path']}:{c['line']} {c['name']} {c['direction']}"
        for p, n in c["reach"]:
            j.add("place found", "trace", seen(nodes, p, n), f"{title} -> {p}:{n}; {(r or {}).get('reason')}")
        for p, n in c["not"]:
            sure = any(x["path"] == p and abs(x["line"] - n) <= 1 and x.get("certainty") == "verified" for x in nodes)
            j.add("nothing false", "trace", not seen(nodes, p, n), f"{title} -> {p}:{n}", certainty="verified" if sure else "")
    for c in here("behaviour"):
        i = ids[(c["path"], c["name"])]
        r = (get(f"behaviour/{i[0]}") if i else None) or {}
        kinds, title = {e["kind"] for e in r.get("effects", [])}, f"{c['path']} {c['name']}"
        for k in c["effects"]:
            j.add("effect found", "behaviour", k in kinds, f"{title}: {k}, got {sorted(kinds)}")
        for k in c["none"] if r else []:
            j.add("nothing false", "behaviour", k not in kinds, f"{title}: {[e['text'] for e in r['effects'] if e['kind'] == k][:3]}")
        for k in c["raises"]:
            j.add("error found", "behaviour", any(k in x["type"] for x in r.get("raises", [])), f"{title}: {k}")
    for c in here("impact"):
        i = ids[(c["path"], c["name"])]
        r = (get(f"impact/{i[0]}") if i else None) or {}
        items = [x for level in r.get("levels", []) if level["level"] == "direct" for x in level["items"]]
        names = {n for x in items for n in ((x.get("symbol") or {}).get("name"), Path(x.get("path") or "").stem)}
        for n in c["direct"]:
            j.add("dependent found", "impact", n in names, f"{c['name']} <- {n}")
        for n in c["not direct"] if r else []:
            sure = any(x.get("certainty") == "verified" for x in items if n in ((x.get("symbol") or {}).get("name"), Path(x.get("path") or "").stem))
            j.add("nothing false", "impact", n not in names, f"{c['name']} <- {n}", certainty="verified" if sure else "")
    for c in here("flow"):
        i = ids[(c["path"], c["name"])]
        text = json.dumps((get(f"flow/{i[0]}") if i else None) or {})
        for n in c["steps"]:
            j.add("step found", "flow", f'"{n}"' in text, f"{c['name']}: {n}")
    for c in here("lifecycle"):
        steps = [x["text"] for st in (get("lifecycle") or {}).get("starts", []) for x in st["steps"]]
        at = [next((k for k, t in enumerate(steps) if re.search(w, t, re.I)), None) for w in c["order"]]
        for w, k in zip(c["order"], at, strict=True):
            j.add("step found", "lifecycle", k is not None, f"{w} in {steps[:12]}")
        found = [k for k in at if k is not None]
        if len(found) > 1:
            j.add("right order", "lifecycle", found == sorted(found), f"{c['order']}: {at}")
    from .repos import pack

    for c in here("compare"):
        path, old, new = c["edit"]
        text = sources[path].replace(b"\r\n", b"\n")
        if old.encode() not in text:
            raise RuntimeError(f"label error: {path}")
        base = snap.p.load("cmp", pack(sources | {path: text}))
        after = snap.p.update(base.id, pack(sources | {path: text.replace(old.encode(), new.encode())}))
        reply = snap.p.client.get(f"/api/repositories/{after.id}/compare", params={"from": 1, "to": 2})
        r = reply.json() if reply.status_code == 200 else {}
        title = f"{c['change']} {c['symbol']}"
        said = [(x["change"], x["symbol"].get("name")) for x in r.get("symbols", [])]
        ok = any(c["symbol"] in x["path"] for x in r.get("endpoints", [])) if c["change"] == "endpoint" else (c["change"], c["symbol"]) in said
        j.add("change named", "compare", ok, f"{title}: {said[:5]}")
        j.add("only that file", "compare", [x["path"] for x in r.get("files", [])] == [path], f"{title}: {[x['path'] for x in r.get('files', [])][:4]}")
        for n in c["affected"]:
            j.add("affected caller named", "compare", n in json.dumps(r.get("affected", [])), f"{title}: {n}")


def judge(name: str, snap: Snapshot, data: Path, sources: dict[str, bytes], ask: bool) -> tuple[list[dict], dict]:
    j, truth = Judge(name), data / "truth"
    rows = read(snap)
    lab = labels((truth / f"{name}.txt").read_text("utf-8")) if (truth / f"{name}.txt").exists() else defaultdict(list)
    load = lambda f: json.loads((truth / f).read_text("utf-8"))  # noqa: E731
    spec = load("spec.json")  # what is special about this set: complete route lists, folders of Python code, further TypeScript parts
    hand_calls(j, rows, lab)
    web(j, rows, lab, complete=name in spec["complete"])
    if (truth / f"{name}.rules.json").exists():
        r = load(f"{name}.rules.json")
        if r["imports"]:
            ext = {"go": (".go",), "php": (".php",)}.get(name, (".c", ".h", ".cc"))
            imports(j, rows, r["imports"], {f for f in sources if f.endswith(ext)})
        bases(j, rows, r["inherits"])
    for x in lab["I"]:
        path, *targets = x.split(" ")
        for t in targets:
            j.add("recall", "imports", any(e.kind == "imports" and e.src_path == path and e.dst_path in t.split("|") for e in rows["edges"]), f"{path} -> {t}")
    if name in ("ts", "js"):
        typescript(j, rows, load(f"{name}.json"), sources, LANG[name])
    if name == "java":
        java(j, rows, load("java.json"))
    if name in ("c", "cpp"):
        gcc(j, rows, data / spec["call_graphs"], name, sources)
    if name in spec["typescript"]:
        file, prefix = spec["typescript"][name]
        typescript(j, rows, load(file), sources, "TypeScript", prefix)
    if name == "mono":
        import ast

        from .python_truth import Resolver

        def readable(f: str) -> bool:
            try:
                ast.parse(sources[f])
            except (SyntaxError, ValueError):
                return False  # newer than the Python that judges: no truth for this file
            return True

        bad = {f for f in sources if f.endswith(".py") and not readable(f)}
        snap.__dict__["rows"] = snap.rows | {"symbols": [x for x in snap.rows["symbols"] if x[0] not in bad], "edges": [e for e in snap.rows["edges"] if e.src_path not in bad]}
        t, pooled = Tally(), Tally()
        python_repo(snap, Resolver(sources, spec["python_roots"]).truth, t, pooled, name)
        for k, (good, of) in t.n.items():
            m = {"symbol recall": ("recall", "symbols"), "symbol precision": ("precision", "symbols"), "import recall": ("recall", "imports"), "call recall": ("recall", "calls"), "inheritance recall": ("recall", "inheritance")}.get(k)
            kind = re.fullmatch(r"(call|import) precision \((\w+)\)", k)
            wrong = [str(x) for x in t.wrong[k if m else f"{kind[1]} precision"]] if m or kind else []
            for i in range(of) if m or kind else []:
                j.add(m[0] if m else "precision", m[1] if m else kind[1] + "s", i >= of - good, wrong[i] if i < min(len(wrong), of - good) else "")
                if kind:
                    j.rows[-1]["certainty"] = kind[2]
    if (truth / "explain.txt").exists():
        explanations(j, snap, (truth / "explain.txt").read_text("utf-8"), sources)
    if (truth / "cases.json").exists():
        deeper(j, snap, load("cases.json"), sources)
    if ask and (truth / "questions.txt").exists():
        questions(j, snap, (truth / "questions.txt").read_text("utf-8"), sources)
    info = {"files": len(rows["files"]), "seconds": snap.info["version"]["stats"].get("seconds"), "frameworks": dict(sorted({r["framework"]: sum(x["framework"] == r["framework"] for x in rows["routes"]) for r in rows["routes"]}.items())),
            "edges": {k: sum(e.kind == k for e in rows["edges"]) for k in sorted({e.kind for e in rows["edges"]})}, "unparsed": sum(1 for f in rows["files"] if f.language and not f.parsed and f.pack)}
    return j.rows, info


CLAIMS = {"precision", "nothing false", "right direction", "not claimed wrongly", "contains what it is cited for", "exists"}


def certain_but_wrong(rows: list[dict]) -> list[str]:
    """Statements shown without a doubt mark that are false. For trust they weigh more than anything that is missing."""
    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        if r["measure"] in CLAIMS and (r["certainty"] == "verified" or r["kind"] in ("citations", "explanations", "guards") and not r["certainty"]):
            groups[(r["kind"], r["language"])].append(not r["ok"])
        if r["measure"] == "declined":
            groups[("answers to unanswerable questions", r["language"])].append(not r["ok"])
    out = ["", "SHOWN AS CERTAIN, BUT WRONG", "kind | language | wrong | of | share | low | high"]
    for s, (k, lang) in sorted(((share(sum(v), len(v)), k) for k, v in groups.items()), key=lambda x: (-x[0]["share"], -x[0]["of"])):
        out.append(f"{k} | {lang} | {s['good']} | {s['of']} | {s['share']:.1%} | {s['low']:.0%} | {s['high']:.0%}")
    return out


def summary(rows: list[dict]) -> list[str]:
    """Tables without names from the repositories, the worst first."""
    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[(r["measure"], r["kind"], r["certainty"], r["language"])].append(r["ok"])
    out = ["measure | kind | certainty | language | right | of | share | low | high"]
    table = [(share(sum(v), len(v)), k) for k, v in groups.items()]
    for s, (m, k, c, lang) in sorted(table, key=lambda x: (x[0]["share"], x[0]["high"])):
        out.append(f"{m} | {k} | {c} | {lang} | {s['good']} | {s['of']} | {s['share']:.1%} | {s['low']:.0%} | {s['high']:.0%}")
    return out


def main(folder: str, tag: str, only: list[str]) -> None:
    data = Path(folder)
    (data / "out").mkdir(exist_ok=True)
    out: dict = {"repositories": {}, "rows": []}
    ask = "--no-questions" not in only
    only = [x for x in only if not x.startswith("--")]
    with Product() as p:
        from codescope.intel import ENGINE_VERSION

        out["engine"] = ENGINE_VERSION
        for name in only or LANG:
            t0, raw = time.perf_counter(), (data / "zip" / f"{name}.zip").read_bytes()
            rows, info = judge(name, p.load("r", raw), data, contents(raw), ask)
            out["rows"] += rows
            out["repositories"][name] = info
            print(name, f"{time.perf_counter() - t0:.0f}s", info, flush=True)
            (data / "out" / f"{tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=0, default=str), "utf-8")
    (data / "out" / f"{tag}.txt").write_text("\n".join(summary(out["rows"]) + certain_but_wrong(out["rows"])), "utf-8")
    print("engine", out["engine"], len(out["rows"]), "judgements")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
