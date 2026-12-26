"""What changed between two stored versions, and what that can break. Works on the index and the stored source; only
the calls of functions whose signature changed are parsed.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..models import Relationship, Symbol
from . import contracts, isolated, signature
from .graph import NotFound, RepoGraph, how_sure, kind_of
from .reader import Fn, Reader

SECONDS, MAX_FILES, MAX_SYMBOLS, SHOWN = 6.0, 3000, 60_000, 400
CALLS = ("calls", "renders", "publishes")


@dataclass
class Item:
    """A function or type in one version, with what is needed to recognise it in the other."""

    id: int
    path: str
    name: str
    kind: str
    scope: str  # names of what is around it
    start: int
    end: int
    signature: str
    params: list[str]
    body: str = ""  # digest of its lines without its own name and without its members
    size: int = 0
    words: frozenset[int] = frozenset()

    @property
    def key(self) -> tuple[str, str, str]:
        return self.scope, self.name, "function" if self.kind in FUNCTION_KINDS else self.kind


@dataclass
class Side:
    g: RepoGraph
    files: dict[str, tuple] = field(default_factory=dict)  # path -> (id, sha, language, is_test)
    items: dict[str, list[Item]] = field(default_factory=lambda: defaultdict(list))


def _items(side: Side, paths: list[str], stop: float) -> bool:
    """Read the functions and types of these files. False when the limits were reached."""
    g, total = side.g, 0
    by_id = {side.files[p][0]: p for p in paths}
    ids = list(by_id)
    for i in range(0, len(ids), 500):
        if total > MAX_SYMBOLS or time.monotonic() > stop:
            return False
        rows = g.shapes(ids[i:i + 500], MAX_SYMBOLS - total + 1)
        total += len(rows)
        grouped: dict[int, list] = defaultdict(list)
        for r in rows:
            grouped[r.file_id].append(r)
        for fid, members in grouped.items():
            names = {r.id: r for r in members}
            lines = g.source(g.file_by_id(fid)).decode("utf-8", "replace").splitlines()
            inner: dict[int, list] = defaultdict(list)
            for r in members:
                if r.parent_id in names:
                    inner[r.parent_id].append(r)
            for r in members:
                scope, up = [], names.get(r.parent_id)
                while up is not None and len(scope) < 8:
                    scope.append(up.name)
                    up = names.get(up.parent_id)
                covered = {n for c in inner[r.id] if c.kind in FUNCTION_KINDS | TYPE_KINDS for n in range(c.start_line, c.end_line + 1)}
                own = [x.strip() for n, x in enumerate(lines[r.start_line - 1:r.end_line], r.start_line) if n not in covered and x.strip()]
                plain = re.sub(rf"(?<!\w){re.escape(r.name)}(?!\w)", "\0", "\n".join(own))
                side.items[by_id[fid]].append(Item(r.id, by_id[fid], r.name, r.kind, ".".join(reversed(scope)), r.start_line, r.end_line, re.sub(r"\s+", " ", r.signature or "").strip(), list(r.params or []), hashlib.sha256(plain.encode()).hexdigest(), len(own), frozenset(hash(x) for x in own)))
    return True


def _alike(a: Item, b: Item) -> float:
    both = len(a.words | b.words)
    return len(a.words & b.words) / both if both else 0.0


def _renamed(old: Side, new: Side, gone: set[str], came: set[str], stop: float) -> dict[str, str]:
    """new path -> old path for files that were moved, by equal contents and then by similar contents."""
    out: dict[str, str] = {}
    by_sha: dict[str, list[str]] = defaultdict(list)
    for p in gone:
        by_sha[old.files[p][1]].append(p)
    for p in sorted(came):
        same = by_sha.get(new.files[p][1])
        if same and new.files[p][1]:
            same.sort(key=lambda x: (x.rsplit("/", 1)[-1] != p.rsplit("/", 1)[-1], x))
            out[p] = same.pop(0)
    left_old, left_new = sorted(gone - set(out.values())), sorted(came - set(out))
    if left_old and left_new and len(left_old) * len(left_new) <= 10_000:
        def words(side: Side, p: str) -> set[str]:
            return {x.strip() for x in side.g.source(side.g.file_by_id(side.files[p][0])).decode("utf-8", "replace").splitlines() if len(x.strip()) > 3}

        old_words = {p: words(old, p) for p in left_old if time.monotonic() < stop}
        pairs = []
        for p in left_new:
            if time.monotonic() > stop:
                break
            mine = words(new, p)
            pairs += [(len(mine & w) / len(mine | w), q, p) for q, w in old_words.items() if w and mine and old.files[q][2] == new.files[p][2]]
        used: set[str] = set()
        for score, q, p in sorted(pairs, reverse=True):
            if score < 0.6:
                break
            if q not in used and p not in out:
                out[p] = q
                used.add(q)
    return out


def _match(old: Side, new: Side, renamed: dict[str, str], touched_old: list[str], touched_new: list[str]) -> list[tuple[str, Item | None, Item | None]]:
    """(change, before, after) for each function and type that is not the same as before."""
    out: list[tuple[str, Item | None, Item | None]] = []
    gone: list[Item] = []
    came: list[Item] = []
    matched_old: set[str] = set()
    for p in touched_new:
        q = renamed.get(p, p)
        before, after = old.items.get(q, []) if q in old.files else [], new.items.get(p, [])
        matched_old.add(q)
        waiting: dict[tuple, list[Item]] = defaultdict(list)
        for a in before:
            waiting[a.key].append(a)
        for b in after:
            options = waiting.get(b.key)
            if not options:
                came.append(b)
                continue
            a = next((x for x in options if x.signature == b.signature), options[0])  # overloads share a name
            options.remove(a)
            if a.signature != b.signature and b.kind in FUNCTION_KINDS:
                out.append(("signature", a, b))
            elif a.body != b.body:
                out.append(("body", a, b))
        gone += [a for x in waiting.values() for a in x]
    gone += [a for q in touched_old if q not in matched_old for a in old.items.get(q, [])]
    by_body: dict[tuple, list[Item]] = defaultdict(list)
    by_name: dict[tuple, list[Item]] = defaultdict(list)
    for a in gone:
        by_body[(a.body, a.key[2])].append(a)
        by_name[(a.name, a.key[2])].append(a)
    taken: set[int] = set()
    for b in came:
        same = [a for a in by_body.get((b.body, b.key[2]), []) if a.id not in taken and (b.size > 2 or a.name == b.name)]
        same = same or [a for a in by_name.get((b.name, b.key[2]), []) if a.id not in taken and (_alike(a, b) >= 0.5)]
        if same:
            a = max(same, key=lambda a: (a.name == b.name, a.path == b.path))
            taken.add(a.id)
            out.append(("moved", a, b))
        else:
            out.append(("added", None, b))
    return out + [("removed", a, None) for a in gone if a.id not in taken]


def compare(g_old: RepoGraph, g_new: RepoGraph) -> dict:
    stop = time.monotonic() + SECONDS
    old, new = Side(g_old, g_old.file_table()), Side(g_new, g_new.file_table())
    limits: dict[str, None] = {}
    gone, came = set(old.files) - set(new.files), set(new.files) - set(old.files)
    renamed = _renamed(old, new, gone, came, stop - 3)
    changed = sorted(p for p in set(old.files) & set(new.files) if old.files[p][1] != new.files[p][1])
    files = [{"path": p, "change": "changed", "from_path": ""} for p in changed] + [
        {"path": p, "change": "renamed", "from_path": q, "certainty": how_sure(1.0 if old.files[q][1] == new.files[p][1] else 0.7), "text": "The contents are the same." if old.files[q][1] == new.files[p][1] else "Taken for the same file because most of the lines are the same."} for p, q in sorted(renamed.items())]
    files += [{"path": p, "change": "added", "from_path": ""} for p in sorted(came - set(renamed))] + [{"path": p, "change": "removed", "from_path": ""} for p in sorted(gone - set(renamed.values()))]
    touched_new = [*changed, *renamed, *sorted(came - set(renamed))][:MAX_FILES]
    touched_old = [*changed, *renamed.values(), *sorted(gone - set(renamed.values()))][:MAX_FILES]
    whole = _items(old, touched_old, stop - 2) and _items(new, touched_new, stop - 1.5)
    cut = not whole or len(files) > MAX_FILES
    if cut:
        limits["So much has changed that not every file was compared."] = None
    found = _match(old, new, renamed, touched_old, touched_new)
    if not whole:  # what was not read would look as if it had been removed or added
        found = [x for x in found if x[0] not in ("added", "removed")]
    order = {"removed": 0, "signature": 1, "moved": 2, "body": 3, "added": 4}
    found.sort(key=lambda x: (order[x[0]], (x[2] or x[1]).path, (x[2] or x[1]).start))  # type: ignore[union-attr]
    endpoints, lost = _endpoints(g_old, g_new)
    risks: list[dict] = []
    try:
        risks += _still_used(old, new, [a for how, a, _ in found if how == "removed" and a is not None], renamed)
        risks += _calls_that_no_longer_fit(g_new, [(a, b) for how, a, b in found if how in ("signature", "moved") and a and b and a.params != b.params], limits)
        risks += _fields_that_are_gone(g_old, g_new, [(a, b) for _, a, b in found if a and b and b.kind in TYPE_KINDS])
        risks += _answers_that_changed(g_old, g_new, {b.id for how, _, b in found if b is not None and how in ("signature", "body", "moved")}, limits)
    except isolated.Busy:
        limits["The calls of changed functions were not checked, because the server is busy."] = None
    risks += _requests_without_answer(g_new, lost)
    affected, tests, untested = _affected(g_new, [(how, b) for how, _, b in found if b is not None and how in ("signature", "body", "moved")], limits)
    risks += untested
    rank = {"high": 0, "medium": 1, "low": 2}
    risks.sort(key=lambda r: (rank[r["level"]], r["path"], r["line"]))
    if len(found) > SHOWN:
        cut = True
        limits[f"{len(found)} functions and types differ. The first {SHOWN} are listed."] = None
    g_old.load(a.id for how, a, _ in found[:SHOWN] if how == "removed" and a)
    g_new.load(b.id for _, _, b in found[:SHOWN] if b)
    limits["Likely problems are worked out from the source of both versions. Nothing was run, and a change in behaviour that the structure does not show is not found."] = None
    for note in g_new.notes(touched_new):
        limits[note] = None
    counts = defaultdict(int)
    for how, _, _ in found:
        counts[how] += 1
    return {"from": g_old.v.number, "to": g_new.v.number, "files": files[:2000], "symbols": [_shown(g_old, g_new, *x) for x in found[:SHOWN]], "dependencies": _dependencies(old, new, renamed, touched_old, touched_new), "endpoints": endpoints,
            "affected": affected, "tests": tests, "risks": risks[:100], "truncated": cut, "counts": {"files": len(files), **counts}, "limits": list(limits)}


def _shown(g_old: RepoGraph, g_new: RepoGraph, how: str, a: Item | None, b: Item | None) -> dict:
    said, sure = "", True
    if how == "moved" and a and b:
        sure = a.name == b.name and a.body == b.body
        said = "The code is the same." if sure else "Taken for the same because the code is the same apart from the name." if a.body == b.body else "Taken for the same because the name is the same and the code is similar."
    ref = g_new.ref(g_new.symbol(b.id)) if b is not None else g_old.ref(g_old.symbol(a.id))  # type: ignore[union-attr]
    before, after = a.signature if a else "", b.signature if b else ""
    if how == "moved" and a and b:
        before, after = f"{a.path}: {'.'.join(filter(None, (a.scope, a.name)))}", f"{b.path}: {'.'.join(filter(None, (b.scope, b.name)))}"
    return {"change": how, "symbol": ref, "before": before, "after": after, "renamed": bool(a and b and a.name != b.name), "from_path": a.path if a and b and a.path != b.path else "", "certainty": how_sure(1.0 if sure else 0.7), "text": said}


def _dependencies(old: Side, new: Side, renamed: dict[str, str], touched_old: list[str], touched_new: list[str]) -> list[dict]:
    """Imports between files, and outside packages, that came or went."""
    now = {q: p for p, q in renamed.items()}

    def links(side: Side, touched: list[str], names: dict[str, str]) -> dict[tuple[str, str], int]:
        by_id = {x[0]: p for p, x in side.files.items()}
        ids = [side.files[p][0] for p in touched if p in side.files]
        out = {}
        for i in range(0, len(ids), 500):
            for column in (Relationship.src_file_id, Relationship.dst_file_id):
                for e in side.g.edges(column.in_(ids[i:i + 500]), Relationship.kind == "imports", limit=5000):
                    a, b = by_id.get(e.src_file_id, ""), by_id.get(e.dst_file_id, "")
                    out.setdefault((names.get(a, a), names.get(b, b)), e.line)
        return out

    before, after = links(old, touched_old, now), links(new, touched_new, {})
    out = [{"change": "removed", "kind": "import", "from": a, "to": b, "line": 0} for a, b in sorted(set(before) - set(after))] + [{"change": "added", "kind": "import", "from": a, "to": b, "line": after[(a, b)]} for a, b in sorted(set(after) - set(before))]
    packs = [{p["name"] for p in s.g.v.overview.get("packages", []) if p.get("name")} for s in (old, new)]
    if max(len(x) for x in packs) < 60:  # the list is cut in the overview, and then a missing name says nothing
        out = [{"change": c, "kind": "package", "from": "", "to": n, "line": 0} for c, names in (("removed", packs[0] - packs[1]), ("added", packs[1] - packs[0])) for n in sorted(names)] + out
    return out[:300]


def _address(path: str) -> str:
    return re.sub(r"\{[^{}]*\}", "{}", path)


def _endpoints(g_old: RepoGraph, g_new: RepoGraph) -> tuple[list[dict], list]:
    """(changes of the web interface, endpoints that are gone)."""
    before, after = ({(e.method, _address(e.path)): e for e in g.endpoints_of()} for g in (g_old, g_new))
    g_old.load(e.symbol_id for e in before.values())
    g_new.load(e.symbol_id for e in after.values())
    out, lost = [], []
    for key in sorted(set(before) | set(after)):
        a, b = before.get(key), after.get(key)
        e, g = (b, g_new) if b is not None else (a, g_old)
        row = {"method": e.method, "path": e.path, "file": g.file_by_id(e.file_id).path, "line": e.line, "symbol_id": e.symbol_id if b is not None else None, "certainty": how_sure(e.confidence), "note": e.doubt}  # type: ignore[union-attr]
        if a is None:
            out.append(row | {"change": "added", "text": f"New, answered by {e.handler or 'an unnamed function'}."})  # type: ignore[union-attr]
        elif b is None:
            lost.append(a)
            out.append(row | {"change": "removed", "text": f"No longer answered. It was handled by {a.handler or 'an unnamed function'}."})
        else:
            said = []
            if a.path != b.path:
                said.append(f"The name of a part of the address changed: {a.path} is now {b.path}.")
            if a.symbol_id and b.symbol_id:
                x, y = g_old.symbol(a.symbol_id), g_new.symbol(b.symbol_id)
                if re.sub(r"\s+", " ", x.signature) != re.sub(r"\s+", " ", y.signature):
                    said.append(f"What the handler receives changed from {x.signature} to {y.signature}.")
            if said:
                out.append(row | {"change": "changed", "text": " ".join(said)})
    return out[:300], lost


_QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'")


def _still_used(old: Side, new: Side, removed: list[Item], renamed: dict[str, str]) -> list[dict]:
    """Functions that are gone although code that used them still contains the name."""
    gone = {a.id: a for a in removed if a.kind in FUNCTION_KINDS | TYPE_KINDS}
    rows = [e for i in range(0, min(len(gone), 2000), 500) for e in old.g.edges(Relationship.dst_symbol_id.in_(list(gone)[i:i + 500]), Relationship.kind.not_in(("imports", "tests", "requests")), limit=1000)]
    old.g.load_files(e.src_file_id for e in rows)
    now, texts, said = {q: p for p, q in renamed.items()}, {}, set()
    out: dict[int, dict] = {}
    elsewhere = new.g.named({gone[e.dst_symbol_id].name for e in rows})
    for e in rows:
        a = gone[e.dst_symbol_id]
        p = old.g.file_by_id(e.src_file_id).path
        p = now.get(p, p)
        if p not in new.files or (a.id, p) in said:
            continue
        said.add((a.id, p))
        if p not in texts:
            texts[p] = new.g.source(new.g.file_by_id(new.files[p][0])).decode("utf-8", "replace").splitlines()
        if a.name.startswith("__"):
            continue
        rx = re.compile(rf"{'(?:[.]|->|::)' if a.scope else '(?<![a-zA-Z0-9_$])'}{re.escape(a.name)}(?![\w$])")  # a member is used through its object
        own = re.compile(rf"\b(?:def|function|func|fn|fun|class|interface|struct)\s+{re.escape(a.name)}\b")
        line = next((i for i, x in enumerate(texts[p], 1) if rx.search(_QUOTED.sub("", x)) and not own.search(x) and not re.match(r"\s*(#|//|\*|/\*)", x)), 0)
        if not line:
            continue
        defined = any(b.name == a.name for b in new.items.get(p, []))
        other = [s for s in elsewhere.get(a.name, []) if s.kind in FUNCTION_KINDS | TYPE_KINDS][:20]
        if defined or other and any(True for _ in new.g.edges(Relationship.src_file_id == new.files[p][0], Relationship.dst_symbol_id.in_([s.id for s in other]), limit=1)):
            continue  # the name leads to something else now
        test = new.files[p][3]
        sure = e.confidence >= 0.95 and not other
        row = {"level": "medium" if test or not sure else "high", "text": "", "path": p, "line": line, "kind": "removed symbol", "certainty": "verified" if sure else "inferred", "places": []}
        have = out.setdefault(a.id, row)
        if have["level"] == "medium" and row["level"] == "high":
            have |= {k: row[k] for k in ("level", "path", "line", "certainty")}
        have["places"].append({"path": p, "line": line})
    types = {(a.path, a.name) for i, a in gone.items() if i in out and a.kind in TYPE_KINDS}
    out = {i: r for i, r in out.items() if (gone[i].path, gone[i].scope.split(".")[0]) not in types}  # the type says it for its members
    for ident, r in out.items():
        n, a = len(r["places"]), gone[ident]
        r["text"] = f"{a.name} was removed from {a.path}, but {r['path']}{f' and {n - 1} other file' + ('s' if n > 2 else '') if n > 1 else ''} still contain{'s' if n == 1 else ''} it."
        r["places"] = r["places"][:30]
    return list(out.values())


def misfit(fn: Fn, c: dict) -> str:
    """Why the arguments of a call do not fit a function, or an empty string. Silent when anything is unclear."""
    from .trace import Tracer

    if any(a["spread"] for a in c["args"]) or c["component"]:
        return ""
    params = fn.facts["params"]
    open_ended = any(p["text"].startswith(("*", "...", "params ", "vararg ")) or "..." in p["text"] for p in params)
    given = [a for a in c["args"] if a["index"] >= 0]
    slots = {p["slot"] for p in params}
    if not open_ended and sum(not a["kw"] for a in given) > len(slots):
        return f"passes {len(given)} arguments, and {fn.facts['function']['name']} takes {len(slots)}"
    names = {p["name"].lstrip("$@*&") for p in params}
    if not open_ended and (odd := next((a["kw"] for a in given if a["kw"] and a["kw"] not in names), "")) and fn.file.language in ("python", "kotlin", "csharp", "php"):
        return f"passes {odd}, which {fn.facts['function']['name']} does not take"
    for p in params:
        if p["optional"] or p["part"] or p["text"].startswith("*"):
            continue
        n = next((x for x in fn.nodes if x["k"] == "param" and x["n"] == p["name"]), None)
        if n is not None and not any(Tracer.fits(fn, n, a, c, "")[0] for a in given):
            return f"does not pass {p['name']}, which {fn.facts['function']['name']} needs"
    return ""


def broken_calls(reader: Reader, fn: Fn, rows: list[Relationship]) -> Iterator[tuple[Fn, dict, Relationship, str]]:
    """(caller, its call, the relationship, why it does not fit) for the calls behind these rows."""
    seen = set()
    for e in rows:
        caller = reader.at(reader.g.file_by_id(e.src_file_id), e.line)
        if caller is None:
            continue
        for i, found in reader.targets(caller).items():
            c = caller.calls[i]
            if (caller.file.path, c["line"]) in seen or not any(x.id == e.id for x, _ in found) or len(found) > 1:
                continue
            seen.add((caller.file.path, c["line"]))
            if why := misfit(fn, c):
                yield caller, c, e, why


def _calls_that_no_longer_fit(g: RepoGraph, pairs: list[tuple[Item, Item]], limits: dict[str, None]) -> list[dict]:
    out = []
    reader = Reader(g, 2.5, 120)
    pairs = [(a, b) for a, b in pairs if b.kind in FUNCTION_KINDS]
    if len(pairs) > 40:
        limits["The calls of the first 40 functions with changed parameters were checked."] = None
    known = g.load(b.id for _, b in pairs[:40])
    rows = {b.id: [e for e in reader.callers(known[b.id], 12) if e.kind in CALLS] + calls_in_tests(g, known[b.id]) for _, b in pairs[:40] if b.id in known}
    reader.want([*(reader.place(s) for s in known.values()), *((g.file_by_id(e.src_file_id), e.line) for x in rows.values() for e in x)])
    for a, b in pairs[:40]:
        fn = reader.of(known[b.id]) if b.id in known else None
        if fn is None:
            continue
        for caller, c, e, why in broken_calls(reader, fn, rows[b.id]):
            out.append({"level": "high" if e.confidence >= 0.95 else "medium", "text": f"The parameters of {b.name} changed from ({', '.join(a.params)}) to ({', '.join(b.params)}). This call {why}.", "path": caller.file.path, "line": c["line"], "kind": "call does not fit", "certainty": how_sure(e.confidence)})
    if reader.full:
        limits["Not every call of a changed function was checked."] = None
    return out


def calls_in_tests(g: RepoGraph, s: Symbol) -> list[Relationship]:
    rows = [e for e in g.edges(Relationship.dst_symbol_id == s.id, Relationship.kind.in_(CALLS), limit=60) if e.provenance != "passed as a value"]
    g.load_files(e.src_file_id for e in rows)
    return [e for e in rows if g.file_by_id(e.src_file_id).is_test][:6]


def _fields_that_are_gone(g_old: RepoGraph, g_new: RepoGraph, pairs: list[tuple[Item, Item]]) -> list[dict]:
    out = []
    before, after = g_old.load(a.id for a, _ in pairs), g_new.load(b.id for _, b in pairs)
    for a, b in pairs[:200]:
        x, y = before.get(a.id), after.get(b.id)
        if x is None or y is None:
            continue
        lost = {f["name"] for f in (x.meta or {}).get("fields", [])} - {f["name"] for f in (y.meta or {}).get("fields", [])}
        if not lost:
            continue
        stored = bool((x.meta or {}).get("model"))
        for use in signature.uses(g_new, y, sorted(lost)[:20])[0]:
            first = use["used_by"][0]
            out.append({"level": "high" if first["certainty"] == "verified" else "medium", "text": f"The field {use['name']} was removed from {b.name}{', which is stored data' if stored else ''}, but {use['total']} place{'s' if use['total'] != 1 else ''} still seem{'s' if use['total'] == 1 else ''} to use it.", "path": first["path"], "line": first["line"], "kind": "removed field", "certainty": first["certainty"]})
        if stored:
            out.append({"level": "medium", "text": f"The stored fields {', '.join(sorted(lost)[:5])} of {b.name} are gone. Data that is stored already needs a matching change.", "path": b.path, "line": b.start, "kind": "stored data", "certainty": "verified"})
    return out


def _answers_that_changed(g_old: RepoGraph, g_new: RepoGraph, changed: set[int], limits: dict[str, None]) -> list[dict]:
    """Fields of answers that are gone and still read, for the endpoints whose handler, or a type that it uses, changed."""
    before = {(e.method, _address(e.path)): e for e in g_old.endpoints_of() if e.symbol_id}
    pairs = [(before[k], e) for e in g_new.endpoints_of() if e.symbol_id and (k := (e.method, _address(e.path))) in before]
    types = [i for i, s in g_new.load(changed).items() if s.kind in TYPE_KINDS] if pairs else []
    using = {e.src_symbol_id for i in range(0, len(types), 500) for e in g_new.edges(Relationship.dst_symbol_id.in_(types[i:i + 500]), Relationship.kind.in_(("references", "calls", "queries")), limit=2000)}
    pairs = [(a, b) for a, b in pairs if b.symbol_id in changed or b.symbol_id in using]
    if len(pairs) > 20:
        limits["The fields of the first 20 changed web addresses were compared."] = None
    return contracts.lost(g_old, g_new, pairs[:20]) if pairs else []


def _requests_without_answer(g: RepoGraph, lost: list) -> list[dict]:
    gone = {(e.method, _address(e.path)): e for e in lost}
    out = []
    for r in g.v.overview.get("unresolved_requests", []) if gone else []:
        path = _address(r["path"])
        hit = next((e for (method, address), e in gone.items() if method == r["method"] and (path == address or path.endswith(address) or re.fullmatch(re.escape(address).replace(r"\{\}", "[^/]+"), path))), None)
        if hit is not None:
            test = g.file(r["file"]).is_test
            out.append({"level": "medium" if test else "high", "text": f"{hit.method} {hit.path} was removed, but this code still sends a request to it.", "path": r["file"], "line": r["line"], "kind": "removed endpoint", "certainty": "inferred"})
    return out


def _affected(g: RepoGraph, changed: list[tuple[str, Item]], limits: dict[str, None]) -> tuple[list[dict], list[dict], list[dict]]:
    """(places that use what changed, tests worth running, changed functions that are used but have no test)."""
    if len(changed) > 500:
        limits["The effects of the first 500 changes are listed."] = None
    by_id = {b.id: (how, b) for how, b in changed[:500]}
    rows = [e for i in range(0, len(by_id), 250) for e in g.edges(Relationship.dst_symbol_id.in_(list(by_id)[i:i + 250]), Relationship.kind.not_in(("imports", "guards", "configures")), limit=2000)]
    g.load(e.src_symbol_id for e in rows)
    g.load_files(e.src_file_id for e in rows)
    affected, tests, users, tested = {}, {}, defaultdict(int), set()
    why = {"signature": "What it takes or gives back changed.", "body": "Its code changed, so its behaviour can differ.", "moved": "It moved or has another name."}
    for e in rows:
        how, b = by_id[e.dst_symbol_id]
        f = g.file_by_id(e.src_file_id)
        if f.is_test:
            tested.add(b.id)
            t = tests.setdefault(f.path, {"path": f.path, "uses": []})
            if b.name not in t["uses"] and len(t["uses"]) < 8:
                t["uses"].append(b.name)
            continue
        if e.src_symbol_id in by_id and e.src_symbol_id == e.dst_symbol_id or e.kind == "tests":
            continue
        users[b.id] += 1
        s = g.symbol(e.src_symbol_id) if e.src_symbol_id else None
        affected.setdefault((e.src_symbol_id or f.path, b.id), {"symbol": g.ref(s) if s is not None else {}, "path": f.path, "line": e.line, "uses": b.name, "kind": kind_of(e), "why": f"Uses {b.name}. {why[how]}", "certainty": how_sure(e.confidence), "change": how})
    order = {"signature": 0, "moved": 1, "body": 2}
    out = sorted(affected.values(), key=lambda x: (order[x["change"]], x["path"], x["line"]))
    untested = sorted((i for i, n in users.items() if i not in tested and by_id[i][1].kind in FUNCTION_KINDS and by_id[i][0] != "moved"), key=lambda i: -users[i])[:10]
    risks = [{"level": "low", "text": f"{by_id[i][1].name} changed and is used in {users[i]} place{'s' if users[i] != 1 else ''}, and no test that calls it was found.", "path": by_id[i][1].path, "line": by_id[i][1].start, "kind": "no test found", "certainty": "inferred"} for i in untested]
    if len(out) > 300:
        limits[f"{len(out)} places use something that changed. The first 300 are listed."] = None
    return out[:300], sorted(tests.values(), key=lambda t: t["path"])[:100], risks


def between(g: RepoGraph, first: int | None, second: int | None) -> dict:
    """Compare two versions by number. Without numbers, the current one with the one before it."""
    numbers = g.versions()
    if len(numbers) < 2 and first is None:
        raise NotFound("There is only one version of this repository, so there is nothing to compare it with.")
    b = second if second is not None else g.v.number
    a = first if first is not None else max((n for n in numbers if n < b), default=None)
    if a is None:
        raise NotFound("There is no earlier version to compare with.")
    for n in (a, b):
        if n not in numbers:
            raise NotFound(f"Version {n} is not stored. Older versions are removed after a while.")
    if a == b:
        raise NotFound("Choose two different versions.")
    return compare(g.at_version(a), g.at_version(b))


__all__ = ["between", "broken_calls", "calls_in_tests", "compare", "misfit"]
