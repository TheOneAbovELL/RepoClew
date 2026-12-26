"""Where a name is defined, and every place that uses it.

Relationships of the index come first and keep their certainty. A place that only contains the same word is a
mention: it is listed apart and never counted as a use.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from sqlalchemy import case, func, or_, select

from ..intel.model import FUNCTION_KINDS
from ..models import File, Relationship, Symbol
from . import analysis_jobs, owners, textsearch
from .graph import CONTAINER_KINDS, JS_FAMILY, RepoGraph, how_sure, kind_of

PAGE = 50  # files
MAX_LINKS = 20_000
MAX_IN_FILE = 100
MAX_MENTION_FILES = 400
MENTION_SECONDS, CHECK_SECONDS = 2.5, 3.0
_mentions = analysis_jobs.Bounded(100)


# ---- definition -----------------------------------------------------------------------
def _own(g: RepoGraph, f: File, name: str, local: dict) -> dict:
    """A definition inside a function: the symbol of the index when there is one, otherwise a reference without an id."""
    s = next(iter(g.symbols_in(f, Symbol.name == name, Symbol.name_line == local["line"], Symbol.kind != "variable", limit=1)), None)
    if s is not None:
        return g.ref(s)
    return {"id": None, "name": name, "kind": local["kind"], "path": f.path, "start": local["line"], "end": local["line"], "summary": "", "summary_source": "none", "signature": local["text"], "test": f.is_test}


def _candidates(g: RepoGraph, found: list[Symbol]) -> dict:
    refs = [g.ref(s) for s in found]
    return {"candidates": refs} if len(refs) > 1 else {}


def _written_before(g: RepoGraph, f: File, line: int, name: str) -> set[str]:
    return {p["before"] for p in analysis_jobs.name_at(g, f, line, name)["places"] if not p["local"]}


def _repeated(g: RepoGraph, f: File, line: int, name: str, before: str) -> dict | None:
    """The relationship that stands for this line as well: the index keeps one row for the same call, written the same way, in the same function."""
    around = g.enclosing(f, line, line)
    here = [s.id for s in around if s.kind in FUNCTION_KINDS][:1]
    inside = Relationship.src_symbol_id == here[0] if here else Relationship.src_symbol_id.is_(None)
    named = select(Symbol.id).where(Symbol.version_id == g.v.id, Symbol.name == name)
    rows = [x for x in g.links(g.edges(Relationship.src_file_id == f.id, inside, Relationship.dst_symbol_id.in_(named), Relationship.kind != "tests", limit=20), True)]
    fits = [x for x in rows if before in _written_before(g, f, x["line"], name)]
    return fits[0] if len({x["symbol"]["id"] for x in fits}) == 1 else None


def definition(g: RepoGraph, path: str, line: int, name: str, column: int = 0) -> dict:
    """Where a name on a line is defined.

    Only what stands on that very line is verified: a relationship of the index, the definition itself, or the scope
    of the function around it. Everything else is a likely match, with the other candidates beside it.
    """
    f = g.file(path)
    place = analysis_jobs.name_at(g, f, line, name, column)
    plain = [p for p in place["places"] if not p["member"] and not p["label"]]
    local = next((p["local"] for p in plain if p["local"]), None)
    only_plain = bool(plain) and len(plain) == len(place["places"])

    links: dict[int, dict] = {}
    for x in g.links(g.edges(Relationship.src_file_id == f.id, Relationship.line == line, Relationship.dst_symbol_id.is_not(None), limit=200), True):
        if x["symbol"] and x["symbol"]["name"] == name:
            links.setdefault(x["symbol"]["id"], x)
    found = sorted(links.values(), key=lambda x: -x["confidence"])
    if local and local["kind"] != "import" and (only_plain or column or not found):
        # an index entry for a hidden name would be wrong, but one that follows what the variable holds is worth showing
        out = {"definition": _own(g, f, name, local), "certainty": "verified", "provenance": f"{local['kind']} of {local['function']['name'] or 'the function around it'}"}
        others = [x["symbol"] for x in found if x["symbol"]["id"] != out["definition"]["id"]]
        return out | ({"candidates": [out["definition"], *others]} if others else {})
    if found:
        best = found[0]
        rivals = [x for x in found[1:] if x["confidence"] == best["confidence"]]
        more = {"candidates": [x["symbol"] for x in found]} if len(found) > 1 else {}
        return {"definition": best["symbol"], "certainty": "inferred" if rivals else best["certainty"], "provenance": "several definitions are linked on this line" if rivals else best["provenance"]} | more

    here = [s for s in g.symbols_in(f, Symbol.name == name, limit=50) if s.kind not in CONTAINER_KINDS or s.kind == "variable"]
    exact = next((s for s in here if s.name_line == line), None)
    if exact is not None:
        return {"definition": g.ref(exact), "certainty": "verified", "provenance": "defined here"}
    if place["places"]:
        chosen = (plain or place["places"])[0]
        same = _repeated(g, f, line, name, chosen["before"])
        if same is not None:
            return {"definition": same["symbol"], "certainty": same["certainty"], "provenance": f"{same['provenance']}, as on line {same['line']}"}
    named = select(Symbol.id).where(Symbol.version_id == g.v.id, Symbol.name == name)
    ids = dict.fromkeys(e.dst_symbol_id for e in g.edges(Relationship.src_file_id == f.id, Relationship.dst_symbol_id.in_(named), limit=50))
    linked = [s for i, s in g.load(ids).items()]
    linked.sort(key=lambda s: list(ids).index(s.id))
    if linked:
        return {"definition": g.ref(linked[0]), "certainty": "inferred", "provenance": "linked elsewhere in this file"} | _candidates(g, linked[:8])
    if here:
        return {"definition": g.ref(here[0]), "certainty": "inferred", "provenance": "same file"} | _candidates(g, here[:8])
    if local:
        return {"definition": _own(g, f, name, local), "certainty": "verified", "provenance": "imported here"}
    others = g.find(name, 8)
    if not others:
        return {"definition": None}
    return {"definition": g.ref(others[0]), "certainty": "inferred", "provenance": "same name" if len(others) == 1 else "several definitions have this name"} | _candidates(g, others)


# ---- references -----------------------------------------------------------------------
def _targets(g: RepoGraph, s: Symbol) -> list:
    """Conditions for the rows that use a symbol. Creating an object is a use of the class and of its constructor."""
    if s.kind == "constructor" and s.parent_id:
        return [or_(Relationship.dst_symbol_id == s.id, (Relationship.dst_symbol_id == s.parent_id) & (Relationship.label == "creates"))]
    made = select(Symbol.id).where(Symbol.file_id == s.file_id, Symbol.parent_id == s.id, Symbol.kind == "constructor")
    return [or_(Relationship.dst_symbol_id == s.id, Relationship.dst_symbol_id.in_(made))]


def _links(g: RepoGraph, s: Symbol) -> tuple[dict[int, list], bool]:
    """(rows that use a symbol by file, whether some were left out), one per line, kind and source.

    A ``tests`` row repeats the call it stands for, and an indirect one names a place without the symbol.
    """
    cols = (Relationship.src_file_id, Relationship.src_symbol_id, Relationship.dst_symbol_id, Relationship.line, Relationship.kind, Relationship.label, Relationship.confidence, Relationship.provenance)
    rows = g.db.execute(select(*cols).where(Relationship.version_id == g.v.id, *_targets(g, s)).order_by(Relationship.confidence.desc(), Relationship.line).limit(MAX_LINKS)).all()
    said = {(r.src_file_id, r.line) for r in rows if r.kind != "tests"}
    pairs = {(r.src_symbol_id, r.dst_symbol_id) for r in rows if r.kind != "tests"}
    out: dict[int, list] = defaultdict(list)
    seen = set()
    for r in rows:
        if r.kind == "tests" and (r.label == "indirect" or (r.src_file_id, r.line) in said or (r.src_symbol_id, r.dst_symbol_id) in pairs):
            continue
        key = (r.src_file_id, r.line, r.kind, r.src_symbol_id)
        if key not in seen:
            seen.add(key)
            out[r.src_file_id].append(r)
    return out, len(rows) >= MAX_LINKS


def _distance(home: list[str], path: str) -> int:
    """Steps from one folder to another."""
    other = path.split("/")[:-1]
    shared = 0
    for a, b in zip(home, other, strict=False):
        if a != b:
            break
        shared += 1
    return len(home) + len(other) - 2 * shared


def _taken(g: RepoGraph, name: str, own: set[int]) -> set[tuple[int, int]]:
    """Lines where this name certainly means something else: other definitions of it, and verified uses of those."""
    others = {i: (fid, line) for i, fid, line in g.db.execute(select(Symbol.id, Symbol.file_id, Symbol.name_line).where(Symbol.version_id == g.v.id, Symbol.name == name).limit(MAX_LINKS)) if i not in own}
    out = set(others.values())
    ids = sorted(others)[:5000]
    for i in range(0, len(ids), 500):
        out.update((a, b) for a, b in g.db.execute(select(Relationship.src_file_id, Relationship.line).where(Relationship.dst_symbol_id.in_(ids[i:i + 500]), Relationship.confidence >= 0.95).limit(MAX_LINKS)))
    return out


def _mentioned(g: RepoGraph, name: str, language: str, home: list[str], own: set[int], key: object) -> dict:
    """{"files": {file id: [{line, column}]}, "rough": ids not checked for comments, "truncated"} for one name in files of its language."""
    if len(name) < 2 or not re.fullmatch(r"[\w$?!]+", name):
        return {"files": {}, "rough": set(), "truncated": False}
    mark = (g.v.id, name, key)
    if (hit := _mentions.get(mark)) is not None:
        return hit
    family = JS_FAMILY if language in JS_FAMILY else {"c", "cpp"} if language in ("c", "cpp") else {language}
    rows = g.db.execute(select(File.id, File.path, File.language, File.size, File.is_test, File.importance, File.pack, File.pack_offset, File.pack_length).where(File.version_id == g.v.id, File.pack != "", File.language.in_(family))).all()
    rows = sorted(rows, key=lambda f: (f.is_test, _distance(home, f.path), -f.importance, f.path))
    files, lines, cut = [], {}, False
    for found in textsearch.matches(rows, name, True, MENTION_SECONDS):
        if found is None or len(files) >= MAX_MENTION_FILES:
            cut = True
            break
        f, at = found
        if whole := [{"line": x["line"], "column": x["column"], "before": "?"} for x in at if x["whole"]]:
            files.append(f)
            lines[f.id] = whole
    taken = _taken(g, name, own)
    out: dict[int, list[dict]] = {}
    rough = set()
    for f, places in zip(files, analysis_jobs.uses_of_name(g, files, name, CHECK_SECONDS), strict=True):
        if places is None:
            rough.add(f.id)
            places = lines[f.id]
        if left := [p for p in places if (f.id, p["line"]) not in taken]:
            out[f.id] = left
    result = {"files": out, "rough": rough, "truncated": cut}
    _mentions.put(mark, result)
    return result


def _repeats(g: RepoGraph, found: dict[int, list], places: dict[int, list[dict]], known: set[tuple[int, int]]) -> dict[int, dict[int, object]]:
    """File -> line -> the row that stands for it: the same name, written the same way, in the same function as a stored use."""
    out: dict[int, dict[int, object]] = defaultdict(dict)
    spans = g.load(r.src_symbol_id for fid, rows in found.items() if fid in places for r in rows)
    for fid, rows in found.items():
        before = {p["line"]: p["before"] for p in places.get(fid, ())}
        for r in rows:
            if (written := before.get(r.line, "?")) == "?" or r.src_symbol_id not in spans or kind_of(r) not in ("calls", "references", "renders", "queries"):
                continue
            s = spans[r.src_symbol_id]
            for line, other in before.items():
                if s.start_line <= line <= s.end_line and other == written and (fid, line) not in known:
                    out[fid].setdefault(line, r)
    return out


def _variable(g: RepoGraph, path: str, line: int, name: str, d: dict) -> dict:
    """Uses of a parameter or local variable: they are all in one function, and the data flow has them."""
    f = g.file(path)
    r = analysis_jobs.data_flow(g, f, line, name)
    places: dict[int, dict] = {}
    for x, kind in [*((x, x["kind"]) for x in r["definitions"] if x["kind"] not in ("outer", "import")), *((x, "read" if x["kind"] == "update" else x["kind"]) for x in r["uses"])]:
        places.setdefault(x["line"], {"line": x["line"], "kind": kind, "label": "", "certainty": "verified", "confidence": 1.0, "provenance": "same function", "symbol": None, "text": x["text"]})
    links = sorted(places.values(), key=lambda x: x["line"])
    group = {"path": path, "language": f.language, "test": f.is_test, "owner": owners.owner_of(g, path), "total": len(links), "links": links, "mentions": [], "checked": True}
    return {"symbol": d, "name": name, "certainty": "verified", "provenance": "local variable", "candidates": [], "counts": dict(Counter(x["kind"] for x in links)), "links": len(links), "mentions": 0,
            "files": [group] if links else [], "file_count": int(bool(links)), "page": 1, "pages": 1, "truncated": False, "limits": [r["reason"]] if r["reason"] else []}


def references(g: RepoGraph, symbol_id: int | None, path: str, line: int, name: str, column: int = 0, inside: str = "", kind: str = "", page: int = 1) -> dict:
    """Every place that uses a symbol, by file, and apart from them the places that only contain its name."""
    d: dict = {}
    if symbol_id is None:
        d = definition(g, path, line, name, column)
        at = d["definition"]
        if at is not None and at["id"] is None:
            return _variable(g, path, line, name, at)
        symbol_id = at["id"] if at is not None else None
    s = g.symbol(symbol_id) if symbol_id is not None else None
    if s is not None:
        home_file, found, cut = g.file_by_id(s.file_id), *_links(g, s)
        owner = g.load([s.parent_id]).get(s.parent_id) if s.kind == "constructor" and s.parent_id else None
        name = (owner or s).name  # a constructor is used under the name of its class
        family = [s.id, *([owner.id] if owner is not None else g.db.scalars(select(Symbol.id).where(Symbol.file_id == s.file_id, Symbol.parent_id == s.id, Symbol.name == s.name)))]
    else:
        home_file, found, cut, family = g.file(path), {}, False, []
    home = home_file.path.split("/")[:-1]
    limits = []
    empty: dict = {"files": {}, "rough": set(), "truncated": False}
    said = _mentioned(g, name, home_file.language, home, set(family), s.id if s is not None else home_file.path) if kind != "tests" else empty
    known = {(fid, r.line) for fid, rows in found.items() for r in rows} | ({(s.file_id, s.name_line)} if s is not None else set())
    repeats = _repeats(g, found, said["files"], known)
    known |= {(fid, line) for fid, lines in repeats.items() for line in lines}
    mentions = {fid: left for fid, places in said["files"].items() if (left := [p for p in places if (fid, p["line"]) not in known])}
    if kind:
        found = {fid: left for fid, rows in found.items() if (left := [r for r in rows if kind_of(r) == kind])}
        repeats = {fid: left for fid, lines in repeats.items() if (left := {n: r for n, r in lines.items() if kind_of(r) == kind})}
        mentions = mentions if kind == "mention" else {}
    g.load_files([*found, *mentions])
    if inside:
        low = inside.lower()
        found, mentions = ({fid: x for fid, x in part.items() if low in g.file_by_id(fid).path.lower()} for part in (found, mentions))
    counts = Counter([*(kind_of(r) for rows in found.values() for r in rows), *(kind_of(r) for fid in found for r in repeats.get(fid, {}).values())])
    ordered = sorted({*found, *mentions}, key=lambda i: (i not in found, (f := g.file_by_id(i)).is_test, _distance(home, f.path), -f.importance, f.path))
    shown = ordered[(page - 1) * PAGE: page * PAGE]
    g.load(r.src_symbol_id for fid in shown for r in found.get(fid, [])[:MAX_IN_FILE])
    groups = []
    for fid in shown:
        f = g.file_by_id(fid)
        rows = sorted([*((r.line, r, "") for r in found.get(fid, [])), *((n, r, f", as on line {r.line}") for n, r in repeats.get(fid, {}).items())], key=lambda x: (x[0], -x[1].confidence))
        places = mentions.get(fid, [])
        text = g.source(f).decode("utf-8", "replace").splitlines()
        say = lambda n, text=text: text[n - 1].strip()[:220] if 0 < n <= len(text) else ""  # noqa: E731
        groups.append({"path": f.path, "language": f.language, "test": f.is_test, "owner": owners.owner_of(g, f.path), "total": len(rows),
                       "links": [{"line": n, "kind": kind_of(r), "label": r.label, "certainty": how_sure(r.confidence), "confidence": r.confidence, "provenance": r.provenance + more, "symbol": g.ref(g.symbol(r.src_symbol_id)) if r.src_symbol_id else None, "text": say(n)} for n, r, more in rows[:MAX_IN_FILE]],
                       "mentions": [{"line": p["line"], "column": p["column"], "text": say(p["line"])} for p in places], "checked": fid not in said["rough"]})
    if cut:
        limits.append(f"Only the first {MAX_LINKS:,} uses are counted.")
    if said["truncated"]:
        limits.append("The search for mentions stopped early, so there can be more of them.")
    if said["rough"]:
        limits.append(f"In {len(said['rough'])} files comments and texts could not be told from code, so some mentions there may be neither.")
    return {"symbol": g.ref(s) if s is not None else None, "name": name, "certainty": d.get("certainty", "verified") if s is not None else "inferred", "provenance": d.get("provenance", ""), "candidates": d.get("candidates", []),
            "counts": dict(counts), "links": sum(counts.values()), "mentions": sum(map(len, mentions.values())), "files": groups, "file_count": len(ordered), "page": page, "pages": max(1, -(-len(ordered) // PAGE)),
            "truncated": cut or said["truncated"], "limits": limits}


# ---- symbols by name ---------------------------------------------------------------------
_WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_A-Za-z]+")
MAX_FOUND = 5000


def rank_of(name: str, q: str) -> int | None:
    """How well a name answers a search: 0 exact, 1 but for case, 2 starts with it, 3 a word in it does, 4 initials of its words, 5 contains it."""
    if name == q:
        return 0
    low, want = name.lower(), q.lower()
    if low == want:
        return 1
    if low.startswith(want):
        return 2
    starts = [m.start() for m in _WORDS.finditer(name)]
    if want in low and any(low.startswith(want, i) for i in starts):
        return 3
    if len(want) > 1 and "".join(low[i] for i in starts).startswith(want):
        return 4
    return 5 if want in low else None


def ranked_symbols(g: RepoGraph, q: str, limit: int) -> list[dict]:
    q = q.strip()
    if not q:
        return []
    esc = re.sub(r"([%_\\])", r"\\\1", q)
    base = select(Symbol.id, Symbol.name, File.is_test, File.importance).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind.not_in({"key", "selector"}))
    near = case((Symbol.name == q, 0), (func.lower(Symbol.name) == q.lower(), 1), (Symbol.name.ilike(f"{esc}%", escape="\\"), 2), (Symbol.name.ilike(f"%\\_{esc}%", escape="\\"), 3), else_=4)
    rows = list(g.db.execute(base.where(Symbol.name.ilike(f"%{esc}%", escape="\\")).order_by(near, File.is_test, File.importance.desc()).limit(MAX_FOUND)))
    if 2 <= len(q) <= 8 and q.isalpha():
        rows += g.db.execute(base.where(Symbol.name.ilike("%".join(q) + "%")).order_by(File.is_test, File.importance.desc()).limit(MAX_FOUND))
    best = {}
    for i, name, test, weight in rows:
        rank = rank_of(name, q)
        if rank is not None and i not in best:
            best[i] = (rank, test, -weight, len(name), name, i)
    ids = sorted(best, key=best.__getitem__)[:limit]
    found = g.load(ids)
    return [g.ref(found[i]) for i in ids if i in found]


__all__ = ["definition", "rank_of", "ranked_symbols", "references"]
