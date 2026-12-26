"""Two parts of a repository beside each other: what each is, what each relies on, and what lies between them."""

from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import func, select

from ..intel.languages import BY_ID
from ..intel.model import FUNCTION_KINDS
from ..models import Endpoint, File, Relationship, Symbol
from . import history, technologies
from . import map as maps
from .graph import NotFound, RepoGraph, plain

MOST = 8


def _part(g: RepoGraph, d: maps.Data, key: str) -> tuple[maps.Node, set[int]]:
    n = maps.Symbols(g, d).find(key)
    if n is None or n is d.tree.root or n.kind == "symbol":
        raise NotFound(f"“{key}” is not a folder, a package or a file of this version.")
    return n, {n.file} if n.kind == "file" else {leaf.file for leaf in n.leaves()}


def _in(column, ids: set[int]):  # noqa: ANN001, ANN202
    return column.in_(sorted(ids)[:900])


def _facts(g: RepoGraph, d: maps.Data, key: str, n: maps.Node, files: set[int], used: dict[str, list[str]]) -> dict:
    rows = {f.id: f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, _in(File.id, files)))}
    program = {i for i in rows if not rows[i].is_test}
    lines = Counter()
    for f in rows.values():
        lines[BY_ID[f.language].name if f.language in BY_ID else f.language or "Text"] += f.lines
    kinds = dict(g.db.execute(select(Symbol.kind, func.count()).where(Symbol.version_id == g.v.id, _in(Symbol.file_id, program)).group_by(Symbol.kind)).all())
    out, into = Counter(), Counter()
    for i, a in enumerate(d.src):
        b, kind = d.dst[i], maps.KINDS[d.kind[i]]
        if kind not in maps.NEEDS:
            continue
        if a in files and b not in files:
            out[b] += d.count[i]
        elif b in files and a not in files:
            into[a] += d.count[i]
    paths = {f.path for f in rows.values()}
    data: dict[str, set[str]] = defaultdict(set)
    for name, label in g.db.execute(select(Symbol.name, Relationship.label).join(Symbol, Symbol.id == Relationship.dst_symbol_id).where(Relationship.version_id == g.v.id, Relationship.kind == "queries", _in(Relationship.src_file_id, program))):
        data[name].add(label or "uses")
    ends = g.db.execute(select(Endpoint.method, Endpoint.path).where(Endpoint.version_id == g.v.id, _in(Endpoint.file_id, program), Endpoint.framework.not_like("% page")).order_by(Endpoint.path)).all()
    top = max(rows.values(), key=lambda f: f.importance, default=None)
    h = history.answer(g, key if n.kind in ("folder", "file") else "") if n.kind in ("folder", "file") else {"available": False}
    here = next((x for x in [*h.get("files", ()), *h.get("folders", ())] if x["path"] == key), None) if h.get("available") else None
    mine = sorted((name for name, where in used.items() if any(p in paths for p in where)), key=str.lower)
    return {"key": key, "name": n.label, "kind": n.kind, "files": len(rows), "lines": sum(f.lines for f in rows.values()), "tests": sum(f.is_test for f in rows.values()), "languages": [{"name": k, "lines": v} for k, v in lines.most_common(3)],
            "layer": Counter(d.layer(i) for i in program).most_common(1)[0][0] if program else "", "functions": sum(v for k, v in kinds.items() if k in FUNCTION_KINDS), "types": sum(v for k, v in kinds.items() if k in ("class", "interface", "struct", "trait", "enum", "type", "record", "protocol")),
            "about": plain(top.summary)[:300] if top is not None and top.summary else "", "main_file": top.path if top is not None else "", "endpoints": [f"{m} {p}" for m, p in ends][:MOST], "endpoint_count": len(ends),
            "data": [{"name": k, "access": sorted(v)} for k, v in sorted(data.items())][:MOST], "technologies": mine[:16], "relies_on": len(out), "used_by": len(into),
            "tested": {k: sum(d.tested.get(i) == k for i in program) for k in ("direct", "indirect")} | {"files": len(program)},
            "history": {"commits": here["commits"], "people": [p["name"] for p in here["people"][:3]], "heat": here["heat"]} if here else None}


def _between(g: RepoGraph, d: maps.Data, a: set[int], b: set[int]) -> dict:
    kinds, sure, rows = Counter(), 0, []
    for i, s in enumerate(d.src):
        if s in a and d.dst[i] in b:
            kinds[maps.KINDS[d.kind[i]]] += d.count[i]
            sure += d.count[i] if d.conf[i] >= 0.95 else 0
            rows.append((-(d.conf[i]), d.row[i]))
    ids = [r for _, r in sorted(rows)[:5]]
    text = maps.Text(g)
    found = {e.id: e for e in g.db.scalars(select(Relationship).where(Relationship.id.in_(ids)))} if ids else {}
    return {"kinds": dict(kinds.most_common()), "total": sum(kinds.values()), "verified": sure, "evidence": [{"path": d.info[e.src_file_id][0], "line": e.line, "text": text.line(e.src_file_id, e.line), "kind": e.kind} for r in ids if (e := found.get(r))]}


def compare(g: RepoGraph, first: str, second: str) -> dict:
    """The answer of ``GET /repositories/{id}/side-by-side``."""
    d = maps.data_of(g)
    (na, a), (nb, b) = _part(g, d, first), _part(g, d, second)
    used = {t["name"]: t["paths"] for t in technologies.places(g) if t["kind"] != "language"}
    needs: dict[str, Counter] = {"a": Counter(), "b": Counter()}
    for i, s in enumerate(d.src):
        if maps.KINDS[d.kind[i]] in maps.NEEDS and d.dst[i] not in a and d.dst[i] not in b:
            if s in a:
                needs["a"][d.dst[i]] += d.count[i]
            if s in b:
                needs["b"][d.dst[i]] += d.count[i]
    both = sorted(needs["a"].keys() & needs["b"].keys(), key=lambda i: -min(needs["a"][i], needs["b"][i]))
    return {"a": _facts(g, d, first, na, a, used), "b": _facts(g, d, second, nb, b, used), "inside": bool(a & b), "a_to_b": _between(g, d, a - b, b - a), "b_to_a": _between(g, d, b - a, a - b),
            "shared": [d.info[i][0] for i in both[:MOST]], "shared_total": len(both), "limits": [] if d.complete and max(len(a), len(b)) <= 900 else ["One of the parts is very large, so some numbers cover only its first 900 files."]}


__all__ = ["compare"]
