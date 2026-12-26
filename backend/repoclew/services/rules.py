"""Rules for allowed dependencies: which part may rely on which. People write them, the index checks them.

A place is a path as in the tree: a folder stands for everything below it, ``*`` for a part of one name and ``**`` for any number of
folders. A link that is only inferred is reported as such, because the rule is then only likely to be broken.
"""

from __future__ import annotations

import re
from collections import defaultdict
from functools import lru_cache

from sqlalchemy import select

from ..intel import hierarchy
from ..models import Relationship, RuleSet
from . import map as maps
from .graph import RepoGraph, how_sure

SHOWN = 50  # broken places of one rule


@lru_cache(maxsize=512)
def _matcher(place: str) -> re.Pattern[str]:
    out = ""
    for part in re.split(r"(\*\*/?|\*)", place.strip().strip("/")):
        out += "(?:.*/)?" if part == "**/" else ".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part)
    return re.compile(out + r"(?:/.*)?")


def _files(d: maps.Data, places: list[str], tests: bool) -> set[int]:
    found = [_matcher(p) for p in places]
    return {i for i, (path, _, test) in d.info.items() if (tests or not test) and any(m.fullmatch(path) for m in found)}


def check(g: RepoGraph, rules: list[dict]) -> list[dict]:
    """Every rule with what breaks it, the proven places first."""
    d = maps.data_of(g)
    out, wanted = [], {}
    needs = {maps.KINDS.index(k) for k in maps.NEEDS}
    for r in rules:
        froms = _files(d, [r["from"]], r.get("tests", False))
        tos = _files(d, r.get("to") or [], True) if r["kind"] != "no-circles" else froms
        bad: list[tuple[float, int]] = []
        total = proven = 0
        if r["kind"] == "no-circles":
            near: dict[int, list[int]] = defaultdict(list)
            for i, a in enumerate(d.src):
                if d.kind[i] in needs and d.conf[i] >= 0.95 and a in froms and d.dst[i] in froms:
                    near[a].append(d.dst[i])
                    near.setdefault(d.dst[i], [])
            ring = hierarchy.cyclic(near)
            test = lambda a, b, ring=ring: a in ring and b in ring  # noqa: E731
        elif r["kind"] == "never":
            test = lambda a, b, froms=froms, tos=tos: a in froms and b in tos and not (a in tos and b in froms)  # noqa: E731
        else:
            test = lambda a, b, froms=froms, tos=tos: a in froms and b not in tos and b not in froms  # noqa: E731
        for i, a in enumerate(d.src):
            if d.kind[i] in needs and test(a, d.dst[i]) and (r["kind"] != "no-circles" or d.conf[i] >= 0.95):
                total += d.count[i]
                proven += d.count[i] if d.conf[i] >= 0.95 else 0
                bad.append((-d.conf[i], d.row[i]))
        bad.sort()
        rows = [row for _, row in bad[:SHOWN]]
        wanted |= dict.fromkeys(rows)
        state = "no files" if not froms or r["kind"] != "no-circles" and r.get("to") and not tos else "broken" if proven else "maybe broken" if total else "kept"
        out.append(r | {"state": state, "files": len(froms), "total": total, "verified": proven, "rows": rows})
    ids = sorted(wanted)
    found = {}
    for i in range(0, len(ids), 500):
        found |= {e.id: e for e in g.db.scalars(select(Relationship).where(Relationship.id.in_(ids[i:i + 500])))}
    text = maps.Text(g)
    for r in out:
        r["places"] = [{"path": d.info[e.src_file_id][0], "line": e.line, "text": text.line(e.src_file_id, e.line).strip()[:200], "to": d.info[e.dst_file_id][0], "kind": e.kind, "certainty": how_sure(e.confidence)} for row in r.pop("rows") if (e := found.get(row)) and e.dst_file_id in d.info]
    return out


def answer(g: RepoGraph) -> dict:
    s = g.db.get(RuleSet, g.repo.id)
    rules = check(g, s.rules) if s is not None else []
    return {"rules": rules, "author": s.author if s else "", "updated_at": s.updated_at if s else None, "broken": sum(r["state"] == "broken" for r in rules), "limits": LIMITS}


LIMITS = ["Checked against imports, calls, types, requests and stored data that the index knows. A dependency that is made while the program runs is not seen."]

__all__ = ["LIMITS", "answer", "check"]
