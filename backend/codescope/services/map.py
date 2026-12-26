"""The map: one canvas from the whole system down to a function, and how one part of it reaches another.

The relationships of a version are added up by pairs of files in the database and kept in memory, because versions never
change. Single rows are read only for the files that are opened into their functions and for the evidence of what is drawn.
"""

from __future__ import annotations

import heapq
import posixpath
import re
import threading
from array import array
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from sqlalchemy import and_, case, func, or_, select

from ..intel import hierarchy
from ..intel.frameworks import external_service
from ..intel.hierarchy import Node
from ..intel.languages import BY_ID
from ..intel.linking import TEST_PATH
from ..intel.overview import ASIDE, CODE_GROUPS, is_secondary, layer_of
from ..intel.units import MANIFESTS
from ..models import File, Relationship, Symbol
from .classify import NOTES, VENDOR_DIRS
from .graph import _OLD_LATER, CONTAINER_KINDS, NotFound, RepoGraph, how_sure, kind_of

BUDGET = 300  # boxes on one canvas
STUBS, SERVICES = 30, 12  # of the budget: neighbours outside the opened root, and outside services
EDGES, ALL_EDGES = 600, 2000
EVIDENCE = 5
MAX_PAIRS = 700_000  # rows of pairs of files read for one version
CACHE_ROWS, CACHE_VERSIONS = 1_200_000, 4
DETAIL_ROWS = 20_000  # single relationships read for the opened files
MAX_SYMBOLS = 5000  # of one file
MAX_FILES_OPENED = 30  # at once, into their functions

KINDS = ("imports", "calls", "references", "inherits", "implements", "overrides", "renders", "requests", "queries", "relates", "publishes", "handles", "guards", "configures")
# What one thing needs another for. A guard, a setting or an event points the other way or only later: no circle is made of those.
NEEDS = {"imports", "calls", "references", "inherits", "implements", "overrides", "renders", "requests", "queries", "relates"}
PLAIN = {"imports", "calls", "references"}  # a link of only these can be left out when a longer way says it
FLOW = ("calls", "imports", "requests", "queries", "publishes", "renders")
MAX_STEPS, MAX_SEARCHED, MAX_SEARCH_ROWS = 10, 6000, 60_000
_DOCS = re.compile(r"(^|/)(docs?|docs_src|documentation)(/|$)|\.(md|rst)$", re.I)


@dataclass
class Data:
    tree: hierarchy.Tree
    ids: dict[str, int]
    info: dict[int, tuple[str, str, bool]]  # file id -> (path, language, whether analysis found it to be a test)
    # one entry for each (from file, to file, kind, confidence)
    src: array
    dst: array
    kind: array
    conf: array
    count: array
    row: array  # one relationship of the group, for the evidence
    symbols: dict[int, int]  # file id -> functions and types at its top level
    tested: dict[int, str]  # file id -> direct | indirect
    cycle: set[int]  # files that need each other through verified links
    complete: bool = True
    layers: dict[int, str] = field(default_factory=dict)
    out: dict[int, list[int]] | None = None

    def layer(self, fid: int) -> str:
        if fid not in self.layers:
            path, language, _ = self.info[fid]
            self.layers[fid] = layer_of(path, language=language)
        return self.layers[fid]

    def outgoing(self) -> dict[int, list[int]]:
        if self.out is None:
            out: dict[int, list[int]] = defaultdict(list)
            for i, a in enumerate(self.src):
                out[a].append(i)
            self.out = dict(out)
        return self.out


_CACHE: OrderedDict[str, Data] = OrderedDict()
_LOCK = threading.Lock()


def data_of(g: RepoGraph) -> Data:
    with _LOCK:
        d = _CACHE.get(g.v.id)
        if d is None:
            d = _CACHE[g.v.id] = _read(g)
            while len(_CACHE) > 1 and (len(_CACHE) > CACHE_VERSIONS or sum(len(x.src) + len(x.info) for x in _CACHE.values()) > CACHE_ROWS):
                _CACHE.popitem(last=False)
        _CACHE.move_to_end(g.v.id)
        return d


def _role(path: str, test: bool, note: str) -> str:
    if note == NOTES["generated"]:
        return "generated"
    if note == NOTES["vendored"] or VENDOR_DIRS.search(path):
        return "vendored"
    if test or TEST_PATH.search(path):
        return "test"
    if _DOCS.search(path):
        return "docs"
    return "example" if is_secondary(path) else ""


def _read(g: RepoGraph) -> Data:
    info: dict[int, tuple[str, str, bool]] = {}
    files: list[tuple[int, str, int, str]] = []
    manifests: dict[str, str] = {}
    for fid, path, lines, language, test, note in g.db.execute(select(File.id, File.path, File.lines, File.language, File.is_test, File.note).where(File.version_id == g.v.id).order_by(File.path)).yield_per(5000):
        role = _role(path, test, note)
        info[fid] = path, language, test
        files.append((fid, path, lines, role))
        folder, base = posixpath.dirname(path), posixpath.basename(path)
        if folder and not role and (base in MANIFESTS or base.endswith(".csproj")):
            manifests.setdefault(folder, base)
    ov = g.v.overview or {}
    names = {u["path"]: u["name"] for u in ov.get("units", [])}
    packages = {folder: (names.get(folder) or posixpath.basename(folder), m) for folder, m in manifests.items()}

    kind = case((and_(Relationship.kind == "calls", Relationship.provenance.in_(_OLD_LATER)), "publishes"), (and_(Relationship.kind == "references", Relationship.provenance == "signal handler"), "handles"), else_=Relationship.kind)
    query = (select(Relationship.src_file_id, Relationship.dst_file_id, kind, Relationship.confidence, func.count(), func.min(Relationship.id))
             .where(Relationship.version_id == g.v.id, Relationship.src_file_id != Relationship.dst_file_id, Relationship.kind != "tests")
             .group_by(Relationship.src_file_id, Relationship.dst_file_id, kind, Relationship.confidence).limit(MAX_PAIRS + 1))
    src, dst, kinds, conf, count, row = array("q"), array("q"), array("b"), array("d"), array("q"), array("q")
    code = {k: i for i, k in enumerate(KINDS)}
    links: Counter = Counter()
    needs: dict[int, list[int]] = {}
    for a, b, k, c, n, rid in g.db.execute(query).yield_per(20_000):
        if k not in code or a not in info or b not in info:
            continue
        src.append(a)
        dst.append(b)
        kinds.append(code[k])
        conf.append(c)
        count.append(n)
        row.append(rid)
        if k in NEEDS:
            links[(a, b)] += n
            if c >= 0.95:
                needs.setdefault(a, []).append(b)
                needs.setdefault(b, [])

    tree = hierarchy.build(g.repo.name, files, packages, links)
    top = (select(Symbol.file_id, func.count()).where(Symbol.version_id == g.v.id, Symbol.parent_id.is_(None), Symbol.kind.not_in(CONTAINER_KINDS)).group_by(Symbol.file_id))
    tested: dict[int, str] = {}
    for fid, label in g.db.execute(select(Relationship.dst_file_id, Relationship.label).where(Relationship.version_id == g.v.id, Relationship.kind == "tests").group_by(Relationship.dst_file_id, Relationship.label)):
        if tested.get(fid) != "direct":
            tested[fid] = "indirect" if label == "indirect" else "direct"
    return Data(tree, {p: i for i, (p, _, _) in info.items()}, info, src, dst, kinds, conf, count, row, dict(g.db.execute(top).all()), tested, hierarchy.cyclic(needs), len(row) < MAX_PAIRS)


class Symbols:
    """The functions and types of the files that one request looks into, as nodes below their file."""

    def __init__(self, g: RepoGraph, d: Data):
        self.g, self.d = g, d
        self.files: dict[int, list[Node]] = {}
        self.by_id: dict[int, Node] = {}
        self.by_key: dict[str, Node] = {}

    def of(self, leaf: Node) -> list[Node]:
        fid = leaf.file
        if fid in self.files:
            return self.files[fid]
        if len(self.files) >= MAX_FILES_OPENED:
            return []
        cols = (Symbol.id, Symbol.parent_id, Symbol.name, Symbol.start_line, Symbol.end_line, Symbol.name_line)
        rows = self.g.db.execute(select(*cols).where(Symbol.file_id == fid, Symbol.kind.not_in(CONTAINER_KINDS)).order_by(Symbol.start_line, Symbol.id).limit(MAX_SYMBOLS)).all()
        top: list[Node] = []
        made: dict[int, tuple[Node, str]] = {}
        seen: Counter = Counter()
        waiting = list(rows)
        while waiting:  # a parent is nearly always read before what it holds
            later = []
            known = {r.id for r in waiting}
            for r in waiting:
                if r.parent_id in known and r.parent_id not in made and r.parent_id != r.id:
                    later.append(r)
                    continue
                parent, prefix = made.get(r.parent_id, (leaf, ""))
                name = prefix + r.name.replace(",", ";")  # keys are sent in a comma-separated list
                seen[name] += 1
                if seen[name] > 1:
                    name = f"{name}~{seen[name]}"
                n = Node(f"symbol:{leaf.path}#{name}", "symbol", r.name, leaf.path, parent=parent, role=leaf.role, lines=r.end_line - r.start_line + 1, line=r.name_line or r.start_line, symbol=r.id, file=fid)
                made[r.id] = n, name + "."
                (parent.children if parent is not leaf else top).append(n)
                self.by_id[r.id], self.by_key[n.key] = n, n
            if len(later) == len(waiting):
                break
            waiting = later
        self.files[fid] = top
        return top

    def find(self, key: str) -> Node | None:
        if not key.startswith("symbol:"):
            return self.d.tree.by_key.get(key)
        rest = key[len("symbol:"):]
        for m in re.finditer("#", rest):
            fid = self.d.ids.get(rest[:m.start()])
            if fid is not None:
                self.of(self.d.tree.leaf[fid])
                return self.by_key.get(key)
        return None

    def children(self, n: Node) -> list[Node]:
        return self.of(n) if n.kind == "file" else n.children


@dataclass
class Edge:
    kinds: Counter = field(default_factory=Counter)
    confidence: float = 0.0  # one proven link proves that the parts are connected, so the surest decides
    verified: int = 0
    best: list = field(default_factory=list)  # (confidence, row id or 0, file id, kind)
    sure: bool = False  # a verified link of a kind that can make a circle

    def add(self, kind: str, conf: float, n: int, row: int, fid: int) -> None:
        self.kinds[kind] += n
        self.confidence = max(self.confidence, conf)
        self.verified += n if conf >= 0.95 else 0
        self.sure = self.sure or (conf >= 0.95 and kind in NEEDS)
        item = (conf, row, fid, kind)
        if len(self.best) < EVIDENCE:
            heapq.heappush(self.best, item)
        elif item > self.best[0]:
            heapq.heapreplace(self.best, item)


def view(g: RepoGraph, opened: list[str], root_key: str = "", all_edges: bool = False) -> dict:
    d = data_of(g)
    symbols = Symbols(g, d)
    root = symbols.find(root_key)
    if root is None:
        raise NotFound("That part is not in this version.")
    above = set(root.chain())

    wanted: set[Node] = set()
    for key in opened[:100]:
        n = symbols.find(key)
        if n is not None and root in n.chain():
            wanted.update(x for x in n.chain() if x not in above)
    if len(root.children) == 1 and root.children[0].kind != "file":
        wanted.add(root.children[0])  # one box would say nothing

    room = BUDGET - SERVICES - (STUBS if root is not d.tree.root else 0)
    visible: dict[Node, bool] = {}  # node -> open
    hidden_nodes, truncated = 0, not d.complete

    def show(kids: list[Node]) -> None:
        nonlocal hidden_nodes, truncated
        fits = max(room - len(visible), 0)
        if len(kids) > fits:
            hidden_nodes += len(kids) - fits
            truncated = True
        for k in kids[:fits]:
            visible[k] = False

    show(symbols.children(root))
    for n in sorted(wanted, key=lambda x: (len(x.chain()), x.key)):
        if n not in visible:
            continue
        kids = symbols.children(n)
        if not kids:
            continue
        # half a folder would mislead, so it stays closed; the functions of a long file can be shown in part
        if len(kids) > room - len(visible) and n.kind not in ("file", "symbol"):
            hidden_nodes, truncated = hidden_nodes + len(kids), True
            continue
        visible[n] = True
        show(kids)

    inside = {root.file} if root.file is not None else {leaf.file for leaf in root.leaves()}
    owner: dict[int, Node] = {}
    detailed: set[int] = set()
    for n, is_open in visible.items():
        if n.kind == "symbol":
            continue
        if n.kind == "file":
            owner[n.file] = n
            if is_open:
                detailed.add(n.file)
        elif not is_open:
            for leaf in n.leaves():
                owner[leaf.file] = n
    if root.file is not None:
        detailed.add(root.file)

    chains: dict[int, tuple[Node, ...]] = {}  # the boxes drawn around a file, stubs included
    stubs: set[Node] = set()

    def place(fid: int) -> Node | None:
        if fid in inside:
            return owner.get(fid)
        n = d.tree.leaf[fid]
        while n.parent is not None and n.parent not in above:
            n = n.parent
        stubs.add(n)
        return n

    def around(fid: int) -> tuple[Node, ...]:
        if fid not in chains:
            chains[fid] = tuple(x for x in d.tree.leaf[fid].chain() if x in visible) if fid in inside else (place(fid),)
        return chains[fid]

    edges: dict[tuple[Node, Node], Edge] = defaultdict(Edge)

    def add(u: Node | None, v: Node | None, kind: str, conf: float, n: int, row: int, fid: int) -> None:
        if u is None or v is None or u is v or u in v.chain() or v in u.chain():
            return
        edges[(u, v)].add(kind, conf, n, row, fid)

    used_by: dict[Node, set] = defaultdict(set)
    uses: dict[Node, set] = defaultdict(set)
    whole = root is d.tree.root
    for a, b, k, c, n, rid in zip(d.src, d.dst, d.kind, d.conf, d.count, d.row, strict=True):
        if not whole and a not in inside and b not in inside:
            continue
        kind = KINDS[k]
        if kind in NEEDS:
            x, y = around(a), around(b)
            for box in y:
                if box not in x:
                    used_by[box].add(a)
            for box in x:
                if box not in y:
                    uses[box].add(b)
        if a not in detailed and b not in detailed:
            add(place(a), place(b), kind, c, n, rid, a)

    tested: dict[Node, str] = {}
    if detailed:
        ids = sorted(detailed)
        cols = (Relationship.id, Relationship.src_file_id, Relationship.dst_file_id, Relationship.src_symbol_id, Relationship.dst_symbol_id, Relationship.kind, Relationship.provenance, Relationship.label, Relationship.confidence)
        rows = g.db.execute(select(*cols).where(Relationship.version_id == g.v.id, or_(Relationship.src_file_id.in_(ids), Relationship.dst_file_id.in_(ids))).limit(DETAIL_ROWS + 1)).all()
        truncated = truncated or len(rows) > DETAIL_ROWS

        def end(fid: int, sid: int | None) -> Node | None:
            if fid not in detailed:
                return place(fid)
            n = symbols.by_id.get(sid) if sid else None
            while n is not None and n not in visible:
                n = n.parent
            return n or owner.get(fid)

        for r in rows[:DETAIL_ROWS]:
            kind = kind_of(r)
            if kind == "tests":
                box = end(r.dst_file_id, r.dst_symbol_id)
                if box is not None and box.kind == "symbol" and tested.get(box) != "direct":
                    tested[box] = "indirect" if r.label == "indirect" else "direct"
                continue
            if kind not in KINDS or not (whole or r.src_file_id in inside or r.dst_file_id in inside):
                continue
            u, v = end(r.src_file_id, r.src_symbol_id), end(r.dst_file_id, r.dst_symbol_id)
            add(u, v, kind, r.confidence, 1, r.id, r.src_file_id)
            if kind in NEEDS and u is not None and v is not None:  # a function counts the other functions, not files
                if v.kind == "symbol" and u is not v:
                    used_by[v].add(("s", r.src_symbol_id or -r.src_file_id))
                if u.kind == "symbol" and u is not v:
                    uses[u].add(("s", r.dst_symbol_id or -r.dst_file_id))

    services: set[Node] = set()
    if whole:
        for svc in sorted((g.v.overview or {}).get("external", []), key=lambda s: (-len(s["files"]), s["name"]))[:SERVICES]:
            box = Node(f"outside:{svc['name']}", "outside", svc["name"], reason=f"An outside service ({svc['category']}), recognised by what the code imports.")
            for path in svc["files"]:
                fid = d.ids.get(path)
                if fid is None or d.info[fid][2] or owner.get(fid) is None:
                    continue
                add(owner[fid], box, "imports", 1.0, 1, 0, fid)
                used_by[box].add(fid)
                services.add(box)

    if len(stubs) > STUBS:
        weight: Counter = Counter()
        for (u, v), e in edges.items():
            for n in (u, v):
                if n in stubs:
                    weight[n] += sum(e.kinds.values())
        keep = set(sorted(stubs, key=lambda n: (-weight[n], n.key))[:STUBS])
        hidden_nodes += len(stubs) - len(keep)
        stubs, truncated = keep, True
    dropped = len(edges)
    edges = {(u, v): e for (u, v), e in edges.items() if all(n in visible or n in stubs or n in services for n in (u, v))}
    dropped -= len(edges)

    circle: dict[Node, list[Node]] = defaultdict(list)
    for (u, v), e in edges.items():
        if e.sure:
            circle[u].append(v)
            circle.setdefault(v, [])
    part = hierarchy.components(circle)
    looped = hierarchy.cyclic(circle, part)
    needing = [pair for pair, e in edges.items() if NEEDS & e.kinds.keys()]
    by_any = hierarchy.implied(needing)
    by_sure = hierarchy.implied([p for p in needing if edges[p].confidence >= 0.95])
    spare = {p for p in needing if set(edges[p].kinds) <= PLAIN and p in (by_sure if edges[p].confidence >= 0.95 else by_any)}

    ordered = sorted(edges, key=lambda p: (-sum(edges[p].kinds.values()), p[0].key, p[1].key))
    drawn = ordered if all_edges else [p for p in ordered if p not in spare]
    drawn = drawn[:ALL_EDGES if all_edges else EDGES]
    dropped += len(edges) - len(drawn)

    held: dict[Node, list[int]] = defaultdict(list)
    for fid in inside:
        for box in around(fid):
            held[box].append(fid)
    modules = {m["path"]: m["layer"] for m in (g.v.overview or {}).get("modules", [])}

    def facts(n: Node, is_open: bool, outside: bool) -> dict:
        fids = [leaf.file for leaf in n.leaves()] if outside else held.get(n, [])
        layer, status, file_loop = "", tested.get(n, ""), False
        if n.kind == "symbol":
            layer = d.layer(n.file)
            status = "" if n.role else status or "none found"
        elif n in services:
            layer = "External"
        else:
            if n.kind == "file":
                layer, file_loop = d.layer(n.file), n.file in d.cycle
                fids = [n.file]
            elif n.path in modules:
                layer = modules[n.path]
            else:
                votes = Counter(x for x in (d.layer(f) for f in fids) if x not in ASIDE and x != "Other")
                layer = min(votes, key=lambda x: (-votes[x], x)) if votes else ""
            code = any((lang := d.info[f][1]) in BY_ID and BY_ID[lang].group in CODE_GROUPS for f in fids)
            found = {d.tested.get(f, "") for f in fids}
            status = "" if n.role or not code else "direct" if "direct" in found else "indirect" if "indirect" in found else "none found"
        parent = n.parent.key if not outside and n.parent is not None and n.parent in visible else ""
        return {"key": n.key, "parent": parent, "kind": "outside" if outside else n.kind, "label": n.label, "open": is_open,
                "children": d.symbols.get(n.file, 0) if n.kind == "file" else len(n.children), "files": 1 if n.kind == "symbol" else n.files, "lines": n.lines,
                "layer": layer, "role": n.role, "path": "" if n.kind == "group" else n.path, "line": n.line, "symbol_id": n.symbol, "tested": status,
                "cycle": n in looped or file_loop, "used_by": len(used_by.get(n, ())), "uses": len(uses.get(n, ())), "reason": n.reason} | ({"holds": [c.path for c in n.children if c.path][:500]} if n.kind == "group" else {})

    nodes = [facts(n, is_open, False) for n, is_open in visible.items()]
    nodes += [facts(n, False, True) for n in sorted(stubs, key=lambda n: n.key)]
    nodes += [facts(n, False, True) for n in services]

    proof = _evidence(g, d, [(edges[p], p[1].label if p[1] in services else "") for p in drawn])
    out = [{"source": u.key, "target": v.key, "kinds": dict(edges[(u, v)].kinds), "weight": sum(edges[(u, v)].kinds.values()), "verified": edges[(u, v)].verified, "certainty": how_sure(edges[(u, v)].confidence),
            "cycle": edges[(u, v)].sure and u in looped and part[u] == part.get(v), "implied": (u, v) in spare, "evidence": proof[i]} for i, (u, v) in enumerate(drawn)]
    return {"root": root.key, "crumbs": [{"key": n.key, "label": n.label} for n in reversed(root.chain())], "truncated": truncated,
            "hidden": {"nodes": hidden_nodes, "edges": dropped}, "nodes": nodes, "edges": out}


class Text:
    """Lines of source, each file read once."""

    def __init__(self, g: RepoGraph):
        self.g, self.files = g, {}

    def lines(self, fid: int) -> list[str]:
        if fid not in self.files:
            self.files[fid] = self.g.source(self.g.file_by_id(fid)).decode("utf-8", "replace").splitlines()
        return self.files[fid]

    def line(self, fid: int, n: int) -> str:
        rows = self.lines(fid)
        return rows[n - 1].strip()[:160] if 0 < n <= len(rows) else ""


def _rows(g: RepoGraph, ids: Iterable[int]) -> dict[int, tuple]:
    ids = sorted(set(ids) - {0})
    cols = (Relationship.id, Relationship.src_file_id, Relationship.line)
    return {r.id: r for i in range(0, len(ids), 500) for r in g.db.execute(select(*cols).where(Relationship.id.in_(ids[i:i + 500]), Relationship.version_id == g.v.id))}


def _evidence(g: RepoGraph, d: Data, edges: list[tuple[Edge, str]]) -> list[list[dict]]:
    """For each edge, with the outside service it leads to if it does, at most five places, the most certain first."""
    rows = _rows(g, (row for e, _ in edges for _, row, _, _ in e.best))
    g.load_files(x[2] for e, _ in edges for x in e.best)
    text = Text(g)
    named: dict[tuple[int, str], int] = {}

    def naming(fid: int, service: str) -> int:
        """The line that imports an outside service: the index has no row for it."""
        if (fid, service) not in named:
            named[(fid, service)] = next((i for i, line in enumerate(text.lines(fid)[:400], 1) if re.search(r"\b(import|require|use|using|from)\b", line)
                                          and any((s := external_service(w)) and s[0] == service for w in re.findall(r"[\w@][\w@./-]*", line))), 1)
        return named[(fid, service)]

    out = []
    for e, service in edges:
        shown = []
        for _, row, fid, kind in sorted(e.best, key=lambda x: (-x[0], x[1], x[2])):
            if row and row not in rows:
                continue
            line = (rows[row].line if row else naming(fid, service)) or 1
            shown.append({"path": d.info[fid][0], "line": line, "text": text.line(fid, line), "kind": kind})
        out.append(shown)
    return out


# ---- how A reaches B -----------------------------------------------------------------------------------------------------


def _search(neighbours: Callable[[int], list], starts: set[int], goals: set[int], banned: set, barred: set) -> tuple[list, bool]:
    """(the surest short way as [(from, to, confidence, kind, row)], whether the search saw everything it could)."""
    best = dict.fromkeys(starts, (0.0, 0))
    came: dict[int, tuple] = {}
    queue = [(0.0, 0, s) for s in sorted(starts)]
    done: set[int] = set()
    complete = True
    while queue:
        cost, depth, at = heapq.heappop(queue)
        if at in done:
            continue
        done.add(at)
        if at in goals:
            path = []
            while at in came:
                path.append(came[at])
                at = came[at][0]
            return path[::-1], complete
        if len(done) >= MAX_SEARCHED or depth >= MAX_STEPS:
            complete = False
            continue
        for dst, conf, kind, row in neighbours(at):
            if dst in done or dst in banned or (at, dst) in barred:
                continue
            new = cost + (1.6 if kind == "imports" else 1.0) + (0 if conf >= 0.95 else 1.5)
            if dst not in best or new < best[dst][0]:
                best[dst], came[dst] = (new, depth + 1), (at, dst, conf, kind, row)
                heapq.heappush(queue, (new, depth + 1, dst))
    return [], complete


def _three(neighbours: Callable[[int], list], starts: set[int], goals: set[int]) -> tuple[list[list], bool]:
    """At most three ways that do not pass through the same places."""
    banned: set[int] = set()
    barred: set[tuple[int, int]] = set()
    paths: list[list] = []
    complete = True
    for _ in range(3):
        path, whole = _search(neighbours, starts, goals, banned, barred)
        complete = complete and whole
        if not path or paths and len(path) > len(paths[0]) + 3:
            break
        paths.append(path)
        if len(path) == 1:
            barred.add((path[0][0], path[0][1]))
        else:
            banned.update(step[1] for step in path[:-1])
    return paths, complete


def _symbol_links(g: RepoGraph, starts: set[int], goals: set[int]) -> tuple[dict[int, list], dict[tuple[int, int], tuple], bool]:
    """The calls and other steps that can be reached from the start, level by level."""
    adj: dict[int, list] = defaultdict(list)
    rows_of: dict[int, tuple] = {}
    seen, frontier, read, complete, extra = set(starts), sorted(starts), 0, True, 0
    cols = (Relationship.id, Relationship.src_symbol_id, Relationship.dst_symbol_id, Relationship.src_file_id, Relationship.line, Relationship.kind, Relationship.provenance, Relationship.confidence)
    for _ in range(MAX_STEPS):
        found: list[int] = []
        for i in range(0, len(frontier), 500):
            rows = g.db.execute(select(*cols).where(Relationship.version_id == g.v.id, Relationship.src_symbol_id.in_(frontier[i:i + 500]), Relationship.dst_symbol_id.is_not(None),
                                                    Relationship.kind.in_(FLOW)).order_by(Relationship.id).limit(MAX_SEARCH_ROWS - read)).all()
            read += len(rows)
            for r in rows:
                adj[r.src_symbol_id].append((r.dst_symbol_id, r.confidence, kind_of(r), r.id))
                rows_of[r.id] = r
                if r.dst_symbol_id not in seen:
                    seen.add(r.dst_symbol_id)
                    found.append(r.dst_symbol_id)
            if read >= MAX_SEARCH_ROWS:
                return adj, rows_of, False
        frontier = sorted(found)
        extra += bool(goals & seen)
        if not frontier or extra > 2:  # two levels past the goal leave room for other ways
            break
        if len(seen) > MAX_SEARCHED:
            return adj, rows_of, False
    return adj, rows_of, complete


def connection(g: RepoGraph, source: str, target: str) -> dict:
    d = data_of(g)
    symbols = Symbols(g, d)
    services = {f"outside:{s['name']}": s for s in (g.v.overview or {}).get("external", [])}

    def resolve(key: str) -> tuple[set[int], Node | None]:
        """(files, the symbol when the key names one)."""
        if key in services:
            return {d.ids[p] for p in services[key]["files"] if p in d.ids}, None
        n = symbols.find(key)
        if n is None or n is d.tree.root:
            raise NotFound(f"“{key}” is not a part of this version.")
        if n.kind == "symbol":
            return {n.file}, n
        return {n.file} if n.kind == "file" else {leaf.file for leaf in n.leaves()}, None

    (a_files, a), (b_files, b) = resolve(source), resolve(target)
    functions = a is not None or b is not None
    if functions:
        def ids(files: set[int], n: Node | None) -> set[int]:
            if n is None:
                return set(g.symbols_of(files, MAX_SYMBOLS))
            todo, out = [n], set()
            while todo:
                x = todo.pop()
                out.add(x.symbol)
                todo += x.children
            return out

        starts, goals = ids(a_files, a), ids(b_files, b)
    else:
        starts, goals = a_files, b_files
    what = "calls, requests, queries, renders and published events between functions" if functions else "imports, calls, requests, queries, renders and published events between files"
    searched = f"Looked for a way from {source} to {target} through {what}, in that direction, up to {MAX_STEPS} steps."
    if starts & goals:
        return {"found": False, "paths": [], "searched": "One of the two contains the other, so there is no way to show between them.", "truncated": False}

    if functions:
        adj, rows, complete = _symbol_links(g, starts, goals)
        paths, whole = _three(lambda n: adj.get(n, []), starts, goals)
        found = g.load(x for p in paths for step in p for x in step[:2])
        g.load_files(rows[step[4]].src_file_id for p in paths for step in p)

        def ref(sid: int) -> dict:
            s = found[sid]
            symbols.of(d.tree.leaf[s.file_id])
            n = symbols.by_id.get(sid)
            return {"key": n.key if n else d.info[s.file_id][0], "label": s.name, "kind": "symbol", "path": d.info[s.file_id][0], "line": s.name_line or s.start_line, "symbol_id": sid}

        def where(step: tuple) -> tuple[int, int]:
            r = rows[step[4]]
            return r.src_file_id, r.line
    else:
        out = d.outgoing()
        complete = d.complete

        def neighbours(fid: int) -> list:
            return [(d.dst[i], d.conf[i], KINDS[d.kind[i]], d.row[i]) for i in out.get(fid, ()) if KINDS[d.kind[i]] in FLOW]

        paths, whole = _three(neighbours, starts, goals)
        rows = _rows(g, (step[4] for p in paths for step in p))
        g.load_files(x for p in paths for step in p for x in step[:2])

        def ref(fid: int) -> dict:
            n = d.tree.leaf[fid]
            return {"key": n.key, "label": n.label, "kind": "file", "path": n.path, "line": 1, "symbol_id": None}

        def where(step: tuple) -> tuple[int, int]:
            return step[0], rows[step[4]].line

    result = []
    for p in paths:
        steps = [{"from": ref(s[0]), "to": ref(s[1]), "kind": s[3], "path": d.info[where(s)[0]][0], "line": where(s)[1] or 1, "certainty": how_sure(s[2])} for s in p]
        result.append({"steps": steps, "certainty": "verified" if all(s["certainty"] == "verified" for s in steps) else "inferred"})
    complete = complete and whole
    if not result:
        searched += " None was found." if complete else " None was found before the search reached its limit, so there may still be one."
        searched += " Calls through dynamic code or a framework can be missing from the index."
    return {"found": bool(result), "paths": result, "searched": searched, "truncated": not complete}
