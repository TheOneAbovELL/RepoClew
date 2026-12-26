"""What a change can reach: who relies on it, how strongly, and why.

The walk goes from the changed code to whatever uses it. Confidence is multiplied along the path. Not
every place that is reached is affected alike, so each one is put on one of four levels, with its path.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..intel.overview import is_secondary
from ..models import Relationship, Symbol
from . import isolated, owners, unresolved
from .graph import BLIND, REVERSED, NotFound, RepoGraph, how_sure, kind_of

LEVELS = ("direct", "transitive", "possible", "uncertain")
LOOSE = {"publishes", "handles", "guards", "configures", "overrides"}  # connected through a queue, a framework or a base type
MAX_EDGES, MAX_ITEMS, MAX_FILES = 2000, 200, 3000


@dataclass
class Hit:
    """A place that a change can reach. ``parent`` is the hit it was reached through, or None for the change itself."""

    depth: int
    confidence: float
    kind: str
    edge: Relationship | None
    parent: tuple[str, int] | None
    kinds: frozenset[str] = frozenset()
    access: str = ""  # for stored data: reads, writes, both or empty when unknown


@dataclass
class Reach:
    symbols: dict[int, Hit] = field(default_factory=dict)
    files: dict[int, Hit] = field(default_factory=dict)  # code outside any function, and files that only import it
    truncated: bool = False


def _incoming(g: RepoGraph, ids: list[int], first: bool) -> tuple[list[tuple[Relationship, int, int | None]], bool]:
    """(row, the symbol it was reached from, the symbol that is affected)."""
    out, cut = [], False
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        rows = g.edges(Relationship.dst_symbol_id.in_(part), Relationship.kind.not_in(("imports", "tests", *REVERSED)), limit=MAX_EDGES)
        cut |= len(rows) >= MAX_EDGES
        out += [(e, e.dst_symbol_id, e.src_symbol_id) for e in rows]
        onwards = (*REVERSED, "overrides") if first else REVERSED  # a caller of the base method can arrive at an overriding one
        for e in g.edges(Relationship.src_symbol_id.in_(part), Relationship.kind.in_(onwards), limit=MAX_EDGES):
            if e.dst_symbol_id:
                out.append((e, e.src_symbol_id, e.dst_symbol_id))
    return out, cut


RANK = {k: i for i, k in enumerate(("queries", "calls", "renders", "requests", "publishes", "implements", "inherits", "overrides", "handles", "guards", "configures", "relates", "references", "imports"))}


def _strongest(rows: list[tuple[Relationship, int, int | None]]) -> tuple[list[tuple[Relationship, int, int | None]], dict[tuple[int, int | None], str]]:
    """(rows with the one that says most about each pair first, how each pair uses stored data)."""
    access: dict[tuple[int, int | None], set[str]] = {}
    for e, came, sid in rows:
        if e.kind == "queries":
            access.setdefault((came, sid or -e.src_file_id), set()).add(e.label if e.label in ("reads", "writes") else "")
    said = {k: "both" if {"reads", "writes"} <= v else "writes" if "writes" in v else "reads" if v == {"reads"} else "" for k, v in access.items()}
    return sorted(rows, key=lambda r: (RANK.get(kind_of(r[0]), 9), -r[0].confidence, r[0].line)), said


def _walk(g: RepoGraph, reach: Reach, frontier: list[int], depth: int, limit: int, level: int = 1, inside: frozenset[int] = frozenset()) -> None:
    """Follow uses outwards from ``frontier``, whose hits are already in ``reach``."""
    start = {i for i, h in reach.symbols.items() if h.depth == 0}
    while frontier and level <= depth:
        rows, cut = _incoming(g, frontier, level == 1)
        reach.truncated |= cut
        nxt: list[int] = []
        rows, access = _strongest(rows)
        for e, came, sid in rows:
            before = reach.symbols[came]
            upwards = e.kind == "overrides" and came == e.src_symbol_id
            hit = Hit(level, round(before.confidence * e.confidence * (0.8 if upwards else 1), 3), kind_of(e), e, ("symbol", came), before.kinds | {kind_of(e)}, access.get((came, sid or -e.src_file_id), ""))
            if sid is None:
                if e.src_file_id not in inside and len(reach.files) < limit:
                    reach.files.setdefault(e.src_file_id, hit)
            elif sid not in reach.symbols:
                if len(reach.symbols) >= limit + len(start):
                    reach.truncated = True
                    continue
                reach.symbols[sid] = hit
                nxt.append(sid)
        frontier, level = nxt, level + 1


def _level(h: Hit) -> str:
    if h.confidence < 0.5:
        return "uncertain"
    if h.confidence < 0.75 or h.kinds & LOOSE:
        return "possible"
    return "direct" if h.depth == 1 else "transitive"


_WHY = {"calls": "Calls it, so a change to its name, parameters, result or errors shows here first.", "creates": "Creates it, so a change to what is needed to create it shows here first.",
        "renders": "Shows it on the page, so a change to its inputs or its look is visible here.", "requests": "Sends a request to it, so the address, the fields it accepts and the fields it answers with must stay as they are.",
        "queries": "Reads or writes this stored data. Which of the two is not known. A renamed or removed field breaks it.", "inherits": "Builds on it and takes over its members, so it changes with it.", "implements": "Implements it, so every method it asks for must exist there.",
        "references": "Mentions the type. It is affected when members that it uses change.", "relates": "Stores a link to it, so stored data has to stay consistent.", "publishes": "Hands work to it that runs later. The data it sends must fit what this code expects.",
        "handles": "Runs when this happens, chosen by an event and not by a direct call.", "guards": "Runs after it, so a stricter or looser check changes who gets through.", "configures": "Reads this setting, so another value changes what it does.",
        "overrides": "Is connected to it through a base type. Which of the methods runs is decided while the program runs.", "imports": "Imports it. No use of a particular function was found, so only a rename or removal is sure to matter."}


_ACCESS = {"reads": "Reads this stored data, so a renamed or removed field breaks it, and records that lack a new field reach it.", "writes": "Writes this stored data, so it must supply every field that a changed model asks for.",
           "both": "Reads and writes this stored data, so a changed field has to be followed in both."}


def _why(g: RepoGraph, h: Hit, start: str) -> str:
    if h.confidence < 0.5:
        return f"The link rests on names that match, so it may not use {start} at all." if h.depth == 1 else f"Several links on the way are inferred, so it may not reach {start} at all."
    if h.depth == 1 and h.edge is not None and h.edge.label in ("has a", "has many"):
        return f"Holds {'several of these' if h.edge.label == 'has many' else 'one of these'} as part of itself. That is structure, not a call: it is affected when the members that it uses change."
    direct = _WHY["creates"] if h.kind == "calls" and h.edge is not None and h.edge.label == "creates" else _ACCESS.get(h.access) or _WHY.get(h.kind, "Uses it.") if h.kind == "queries" else _WHY.get(h.kind, "Uses it.")
    if h.depth == 1:
        return direct if h.confidence >= 0.95 or h.edge is None or not h.edge.provenance else f"{direct} The link itself is inferred ({h.edge.provenance})."
    kind, ident = h.parent or ("", 0)
    through = g.symbol(ident).name if kind == "symbol" else g.file_by_id(ident).path if kind == "file" else start
    return f"Relies on it through {through}. A changed result or behaviour can arrive here. A changed parameter cannot, unless {through} passes it on."


def _via(g: RepoGraph, reach: Reach, h: Hit) -> list[dict]:
    """The path from the change to a hit. Each step names what was reached and the line that shows it."""
    out, cur = [], h
    names: list[str] = []
    while cur is not None and cur.edge is not None and len(out) < 12:
        e = cur.edge
        out.append({"name": "", "path": g.file_by_id(e.src_file_id).path, "line": e.line, "kind": cur.kind})
        if cur.parent is None:
            break
        kind, ident = cur.parent
        names.append(g.symbol(ident).name if kind == "symbol" else g.file_by_id(ident).path)
        cur = (reach.symbols if kind == "symbol" else reach.files).get(ident)
    for step, name in zip(out, names, strict=False):
        step["name"] = name
    return out[::-1]


def _items(g: RepoGraph, reach: Reach, start: str, mentions: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {x: [] for x in LEVELS}
    for sid, h in reach.symbols.items():
        if h.depth:
            ref = g.ref(g.symbol(sid))
            why = f"This test{'' if h.depth == 1 else ', through other code,'} checks it, so it shows whether a change still works." if ref.get("callback") == "test" and h.confidence >= 0.5 else _why(g, h, start)
            groups[_level(h)].append({"symbol": ref, "path": ref["path"], "why": why, "via": _via(g, reach, h), "certainty": how_sure(h.confidence), "confidence": h.confidence, "depth": h.depth, "test": ref["test"]})
    for fid, h in reach.files.items():
        f = g.file_by_id(fid)
        groups[_level(h)].append({"symbol": {}, "path": f.path, "why": _why(g, h, start), "via": _via(g, reach, h), "certainty": how_sure(h.confidence), "confidence": h.confidence, "depth": h.depth, "test": f.is_test})
    for m in mentions:
        groups["uncertain"].append({"symbol": {}, "path": m["path"], "why": f"Contains the name {start}. No link was found, so this is only a place to look at.", "via": [{"name": start, "path": m["path"], "line": m["line"], "kind": "mention"}],
                                    "certainty": "inferred", "confidence": 0.2, "depth": 1, "test": m["test"]})
    return [{"level": x, "total": len(groups[x]), "items": sorted(groups[x], key=lambda i: (i["test"], is_secondary(i["path"]), i["depth"], -i["confidence"], i["path"]))[:MAX_ITEMS]} for x in LEVELS]


def _contracts(g: RepoGraph, reach: Reach, file_ids: Iterable[int] = ()) -> list[dict]:
    """Web addresses whose answer can change, with the distance to the code that is changed."""
    rows = g.endpoints_of(list(reach.symbols)[:5000]) if reach.symbols else []
    rows += [e for fid in list(file_ids)[:200] for e in g.endpoints_of(file_id=fid) if e.symbol_id not in reach.symbols]
    out = []
    for e in rows:
        if g.file_by_id(e.file_id).is_test:
            continue
        h = reach.symbols.get(e.symbol_id) if e.symbol_id else None
        own = h is None or not h.depth
        why = "Its handler is part of the change, so what it accepts and answers can change." if own else f"Its handler relies on the change, {h.depth} step{'s' if h.depth > 1 else ''} away. The answer can change; the address does not."
        out.append(g.endpoint_ref(e) | {"why": why, "depth": 0 if own else h.depth, "certainty": "verified" if own else how_sure(h.confidence)})
    return sorted(out, key=lambda x: x["depth"])


def _with_fields(g: RepoGraph, contracts: list[dict]) -> None:
    """Add the fields of the answer and of the request to the first addresses that the changed code handles itself."""
    from . import contracts as fields  # it needs this module's neighbours, which import the graph

    own = {c["id"]: c for c in contracts if not c["depth"] and c["symbol_id"]}
    rows = [e for e in g.endpoints_of(sorted({c["symbol_id"] for c in own.values()})) if e.id in own][:5] if own else []
    try:
        for i, x in fields.of_endpoints(g, rows).items():
            own[i]["fields"] = x
    except isolated.Busy:
        for e in rows:
            own[e.id]["fields"] = {"answer": {"complete": False, "fields": [], "unmatched": []}, "request": {"complete": False, "fields": [], "unmatched": []}, "requests": 0, "limits": ["The fields were not worked out, because the server is busy."]}


def _connected(g: RepoGraph, start: list[int], reach: Reach) -> tuple[list[dict], list[dict]]:
    """(settings that steer the changed code or what relies on it, stored data that the changed code uses)."""
    near = [*start, *(i for i, h in reach.symbols.items() if h.depth == 1)]
    settings, data, have, told = [], [], set(), set()
    for i in range(0, min(len(near), 2000), 500):
        for e in g.edges(Relationship.dst_symbol_id.in_(near[i:i + 500]), Relationship.kind == "configures", limit=200):
            x = g.link(e, False)
            name = x["symbol"]["name"] if x["symbol"] else e.label or x["file"]
            if (name, x["at"], e.dst_symbol_id) in told:
                continue
            told.add((name, x["at"], e.dst_symbol_id))
            settings.append({"name": name, "path": x["at"], "line": e.line, "symbol": x["symbol"] or {}, "used_by": g.symbol(e.dst_symbol_id).name, "certainty": how_sure(e.confidence),
                             "why": "Steers the changed code directly." if e.dst_symbol_id in start else "Steers code that relies on the change."})
    for i in range(0, min(len(start), 2000), 500):
        rows = g.edges(Relationship.src_symbol_id.in_(start[i:i + 500]), Relationship.kind == "queries", limit=200)
        g.load(e.dst_symbol_id for e in rows)
        for e in rows:
            if e.dst_symbol_id and (e.dst_symbol_id, e.label) not in have:
                have.add((e.dst_symbol_id, e.label))
                m = g.symbol(e.dst_symbol_id)
                verb = {"reads": "Reads", "writes": "Writes"}.get(e.label, "Reads or writes")
                data.append({"name": m.name, "symbol": g.ref(m), "path": g.file_by_id(e.src_file_id).path, "line": e.line, "certainty": how_sure(e.confidence), "access": e.label if e.label in ("reads", "writes") else "",
                             "why": f"{verb} it. " + ("Rows that are stored already keep their old form after a change." if e.label == "writes" else "The stored rows themselves do not change.") if e.label in ("reads", "writes") else f"{verb} it. Which of the two is not known from the source."})
    for sid in start[:50]:
        s = g.symbol(sid)
        if s.meta.get("model"):
            data.insert(0, {"name": s.name, "symbol": g.ref(s), "path": g.file_by_id(s.file_id).path, "line": s.start_line, "certainty": "verified", "access": "defines", "why": "Defines stored data. A changed field needs a matching change of the data that is stored already."})
    return settings, data


def _modules(g: RepoGraph, levels: list[dict]) -> list[dict]:
    """How many places each part of the repository has, by level."""
    known = sorted((m for m in g.v.overview.get("modules", [])), key=lambda m: -len(m["path"]))
    out: dict[str, dict] = {}
    for x in levels:
        for i in x["items"]:
            m = next((m for m in known if not m["path"] or i["path"].startswith(m["path"] + "/")), None)
            path = m["path"] if m else i["path"].rpartition("/")[0]
            row = out.setdefault(path, {"path": path, "name": m["name"] if m else path or "(top level)", **dict.fromkeys(LEVELS, 0)})
            row[x["level"]] += 1
    return sorted(out.values(), key=lambda r: (-r["direct"], -r["transitive"], -r["possible"], r["path"]))


HOW = {"direct": 0, "request": 1, "indirect": 2}
COVERS = {"direct": "Calls it.", "request": "Sends a request to it.", "indirect": "Reaches it through other functions."}


def covering(g: RepoGraph, ids: list[int], most: int = 40) -> list[dict]:
    """Tests that the index ties to these symbols: those that call it first, then by web request, then through other code."""
    rows = [e for i in range(0, min(len(ids), 1000), 500) for e in g.edges(Relationship.dst_symbol_id.in_(ids[i:i + 500]), Relationship.kind == "tests", limit=400)]
    rows.sort(key=lambda e: (HOW.get(e.label, 2), -e.confidence, e.line))
    g.load(e.src_symbol_id for e in rows)
    g.load_files(e.src_file_id for e in rows)
    out: dict[tuple, dict] = {}
    for e in rows:
        how = e.label if e.label in HOW else "indirect"
        out.setdefault((e.src_file_id, e.src_symbol_id), {"symbol": g.ref(g.symbol(e.src_symbol_id)) if e.src_symbol_id else {}, "path": g.file_by_id(e.src_file_id).path, "line": e.line, "how": how, "why": COVERS[how], "certainty": how_sure(e.confidence)})
    return list(out.values())[:most]


def _tests(g: RepoGraph, ids: list[int]) -> set[str]:
    """Test files that the index ties to these symbols."""
    rows = [e for i in range(0, min(len(ids), 5000), 500) for e in g.edges(Relationship.dst_symbol_id.in_(ids[i:i + 500]), Relationship.kind == "tests", limit=500)]
    g.load_files(e.src_file_id for e in rows)
    return {g.file_by_id(e.src_file_id).path for e in rows}


def _prepare(g: RepoGraph, reach: Reach) -> None:
    g.load(reach.symbols)
    g.load_files([*reach.files, *(h.edge.src_file_id for h in [*reach.symbols.values(), *reach.files.values()] if h.edge is not None)])


def of_symbol(g: RepoGraph, s: Symbol, depth: int = 7, limit: int = 250) -> dict:
    start = g._with_members(s)
    reach = Reach({i: Hit(0, 1.0, "", None, None) for i in start})
    _walk(g, reach, start, depth, limit)
    _prepare(g, reach)
    affected = [g.ref(g.symbol(sid)) | {"depth": h.depth, "confidence": h.confidence, "certainty": how_sure(h.confidence), "via": h.kind} for sid, h in reach.symbols.items() if h.depth]
    home = g.file_by_id(s.file_id)
    loads = [(g.file_by_id(i), h) for i, h in reach.files.items()]
    files = {a["path"] for a in affected} | {f.path for f, _ in loads}
    importers = g.links(g.edges(Relationship.dst_file_id == home.id, Relationship.kind == "imports"), False)
    contracts = _contracts(g, reach)
    _with_fields(g, contracts)
    calling = {a["path"] for a in affected if a["test"]} | {f.path for f, _ in loads if f.is_test} | _tests(g, list(reach.symbols))
    own_tests = covering(g, start)
    first = {t["path"]: HOW[t["how"]] for t in reversed(own_tests)}
    tests = sorted(calling | {(i["symbol"] or {}).get("path") or i["file"] for i in importers if (i["symbol"] or i)["test"]}, key=lambda p: (first.get(p, 3), p))
    ends = ("why", "depth", "certainty", "fields")
    out = {"symbol": g.ref(s), "direct": [a for a in affected if a["depth"] == 1], "indirect": sorted((a for a in affected if a["depth"] > 1), key=lambda a: a["depth"]),
           "loads": [{"path": f.path, "depth": h.depth, "confidence": h.confidence, "certainty": how_sure(h.confidence), "via": h.kind} for f, h in loads],
           "files": sorted(files - {home.path}), "endpoints": [{k: v for k, v in c.items() if k not in ends} for c in contracts], "tests": tests, "test_links": own_tests, "importers": importers, "truncated": reach.truncated}
    used = any(not a["test"] for a in affected) or any(not f.is_test for f, _ in loads)
    named = g.mentions(s)["places"] if not calling or not used else []
    out["mentions"] = [m for m in named if m["path"] not in files]
    out["limits"], out["unresolved"] = g.blind(s), unresolved.of_symbol(g.repo.id, g.v.id, s)
    levels = _items(g, reach, s.name, out["mentions"])
    settings, data = _connected(g, start, reach)
    out |= {"levels": levels, "contracts": contracts, "configuration": settings, "data": data, "modules": _modules(g, levels)}
    from . import signature  # it needs this module's neighbours, which import the graph

    out["parameters"], missing = signature.parameters(g, s)
    out["fields"], note = signature.fields(g, s)
    out["limits"] = " ".join(x for x in (g.blind(s), missing, note, *g.notes([home.path, *out["files"]])) if x)
    return out | {"risk": _risk(g, s, out, calling), "owner": owners.owner_of(g, home.path), "owners": owners.grouped(g, out["files"])}


def of_many(g: RepoGraph, start: list[int], depth: int = 5, limit: int = 300) -> dict:
    """What a change to all of these symbols together can reach. What changes itself is not listed as affected."""
    g.load(start)
    reach = Reach({i: Hit(0, 1.0, "", None, None) for i in start})
    _walk(g, reach, start, depth, limit)
    _prepare(g, reach)
    return {"levels": _items(g, reach, "the change", []), "endpoints": _contracts(g, reach), "truncated": reach.truncated}


def of_path(g: RepoGraph, path: str, depth: int = 5, limit: int = 300) -> dict:
    """The same for a file or a folder: everything outside it that uses something inside it."""
    path = path.strip("/")
    files = g.files_under(path, MAX_FILES)
    if not files:
        raise NotFound(f"There is no file or folder “{path}” in this version.")
    single = files[0].path == path
    inside = frozenset(f.id for f in files)
    rows, cut = g.arriving(inside, MAX_EDGES)
    reach = Reach(truncated=cut or len(files) >= MAX_FILES)
    frontier: list[int] = []
    pairs, access = _strongest([(e, e.dst_symbol_id or 0, e.src_symbol_id) for e in rows])
    for e, came, sid in pairs:  # a use of a function says more than the import that made it possible
        if e.kind == "tests":
            continue
        hit = Hit(1, e.confidence, kind_of(e), e, None, frozenset({kind_of(e)}), access.get((came, sid or -e.src_file_id), ""))
        if e.kind in REVERSED:
            continue
        if e.src_symbol_id is None:
            if e.kind != "imports" or not any(h.edge.src_file_id == e.src_file_id for h in reach.symbols.values()):
                reach.files.setdefault(e.src_file_id, hit)
        elif e.src_symbol_id not in reach.symbols:
            if len(reach.symbols) >= limit:
                reach.truncated = True
                continue
            reach.symbols[e.src_symbol_id] = hit
            frontier.append(e.src_symbol_id)
    for e in g.leaving(inside, REVERSED, 500):  # settings and checks act on code outside these files
        hit = Hit(1, e.confidence, kind_of(e), e, None, frozenset({kind_of(e)}))
        if e.dst_symbol_id is None:
            reach.files.setdefault(e.dst_file_id, hit)
        elif e.dst_symbol_id not in reach.symbols:
            reach.symbols[e.dst_symbol_id] = hit
            frontier.append(e.dst_symbol_id)
    _walk(g, reach, frontier, depth, limit * 2, 2, inside)
    for sid in [i for i, s in g.load(reach.symbols).items() if s.file_id in inside]:
        reach.symbols.pop(sid)
    _prepare(g, reach)
    name = path.rsplit("/", 1)[-1] if single else (path or "the repository") + "/"
    levels = _items(g, reach, name, [])
    own = g.symbols_of(inside, 2000)
    settings, data = _connected(g, own, Reach())
    contracts = _contracts(g, reach, inside)
    hit = [i for x in levels for i in x["items"]]
    tests = sorted({i["path"] for i in hit if i["test"]} | _tests(g, own))
    return {"path": path, "kind": "file" if single else "folder", "files_inside": len(files), "levels": levels, "contracts": contracts, "configuration": settings, "data": data, "modules": _modules(g, levels), "files": sorted({i["path"] for i in hit}),
            "tests": tests, "truncated": reach.truncated, "limits": " ".join([BLIND, *g.notes(f.path for f in files)]), "risk": _path_risk(levels, contracts, tests, reach.truncated),
            "owner": owners.owner_of(g, path) if single else None, "owners": owners.grouped(g, (i["path"] for i in hit))}


def _places(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _grade(score: float, reasons: list[str]) -> dict:
    score = round(min(score, 1.0), 2)
    return {"level": "high" if score >= 0.6 else "medium" if score >= 0.3 else "low", "score": score, "reasons": reasons}


def _path_risk(levels: list[dict], contracts: list[dict], tests: list[str], truncated: bool) -> dict:
    count = {x["level"]: sum(not i["test"] for i in x["items"]) for x in levels}
    score, reasons = 0.0, []
    if count["direct"]:
        score += 0.35 * min(1.0, math.log1p(count["direct"]) / math.log1p(30))
        reasons.append(f"{_places(count['direct'], 'place outside uses', 'places outside use')} it directly{', at least' if truncated else ''}.")
    if count["transitive"]:
        score += 0.15 * min(1.0, math.log1p(count["transitive"]) / math.log1p(60))
        reasons.append(f"{_places(count['transitive'], 'more place relies', 'more places rely')} on it through others.")
    if unsure := count["possible"] + count["uncertain"]:
        score += 0.1
        reasons.append(f"{_places(unsure, 'connection is', 'connections are')} not settled by the source.")
    if contracts:
        score += 0.2
        reasons.append(f"{_places(len(contracts), 'web address depends', 'web addresses depend')} on it.")
    if tests:
        reasons.append(f"{_places(len(tests), 'test file reaches', 'test files reach')} it, which helps to catch mistakes.")
    else:
        score += 0.15
        reasons.append("No test that uses it was found. " + BLIND)
    if not any(count.values()):
        reasons.insert(0, "No use from outside was found. " + BLIND)
    return _grade(score, reasons)


def _risk(g: RepoGraph, s: Symbol, im: dict, calling_tests: set[str]) -> dict:
    """How careful to be with a change. Each reason adds to the score, and says why in words."""
    likely = lambda x: x["confidence"] >= 0.5  # noqa: E731 - less than that is a place to look at, not a user to count
    direct = [x for x in im["direct"] if not x["test"] and likely(x)]
    far = [x for x in im["indirect"] if not x["test"] and likely(x)]
    plain = [x for x in im["loads"] if not g.file(x["path"]).is_test and likely(x)]
    near = len(direct) + sum(x["depth"] == 1 for x in plain)
    users = direct + far + plain
    score, reasons = 0.0, []

    def add(points: float, reason: str) -> None:
        nonlocal score
        score += points
        reasons.append(reason)

    if near:
        add(0.3 * min(1.0, math.log1p(near) / math.log1p(15)), f"{_places(near, 'place uses', 'places use')} it directly.")
    if far:
        add(0.15 * min(1.0, math.log1p(len(far)) / math.log1p(40)), f"{_places(len(far), 'more function relies', 'more functions rely')} on it through others{', at least' if im['truncated'] else ''}.")
    folders = {(x.get("path") or "").rpartition("/")[0] for x in users} - {g.file_by_id(s.file_id).path.rpartition("/")[0]}
    if len(folders) > 1:
        add(0.1, f"The effect reaches {len(folders)} other folders.")
    if im["endpoints"]:
        add(0.2 * min(1.0, 0.5 + len(im["endpoints"]) / 6), f"{_places(len(im['endpoints']), 'web address depends', 'web addresses depend')} on it, so people using the service could notice.")
    public = s.exported and not is_secondary(g.file_by_id(s.file_id).path) and "a library that other code imports" in g.v.overview.get("structure", "")
    if public:
        add(0.15, "It is public in a library, so code outside this repository may use it.")
    if im["configuration"]:
        n = len({c["name"] for c in im["configuration"]})
        add(0.05, f"{_places(n, 'setting steers', 'settings steer')} it, so it can behave differently in another environment.")
    if calling_tests and all(t["how"] == "indirect" for t in im["test_links"]):
        add(0.05, "Tests reach it only through other functions, so a mistake in it may not be noticed there.")
    elif calling_tests:
        reasons.append(f"{_places(len(calling_tests), 'test file reaches', 'test files reach')} it, which helps to catch mistakes.")
    else:
        hinted = [m["path"] for m in im["mentions"] if m["test"]]
        add(0.1 if hinted else 0.2, "No test that calls it was found. " + (f"{_places(len(hinted), 'test file mentions', 'test files mention')} its name, so it may still be tested." if hinted else BLIND))
        if (users or im["endpoints"]) and g.weakly_resolved(g.file_by_id(s.file_id)):
            score = max(score, 0.3)  # an unknown, so not a low risk
    unsure = [x for x in users if x["certainty"] != "verified"]
    if unsure:
        add(0.1 * len(unsure) / len(users), f"{len(unsure)} of the {len(users)} connections are inferred, so the real effect may differ.")
    if not users and not im["endpoints"]:
        hinted = [m["path"] for m in im["mentions"] if not m["test"]]
        weak = g.weakly_resolved(g.file_by_id(s.file_id))
        reasons.insert(0, "No caller was found. " + (f"{_places(len(hinted), 'other file mentions', 'other files mention')} its name, so it is probably used." if hinted else BLIND))
        if hinted or weak:  # not knowing who uses it is a reason for care, not for confidence
            score = max(score + 0.1, 0.3)
    return _grade(score, reasons)


__all__ = ["covering", "of_many", "of_path", "of_symbol"]
