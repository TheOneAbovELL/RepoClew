"""The repository as one tree (system, package, folder, group, file) and the graph work that drawing it needs.

The shaping of the tree and the community method follow CodeArchy (MIT), see THIRD_PARTY_NOTICES.md. Pure functions over plain
values: the caller says which files there are, which folders are packages and how strongly the files are linked.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

MAX_CHILDREN = 20
MAX_DEPTH = 40  # folders below this stay part of the file name


@dataclass(eq=False)
class Node:
    key: str
    kind: str  # system | package | folder | group | file | symbol
    label: str
    path: str = ""
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)
    file: int | None = None
    files: int = 0
    lines: int = 0
    role: str = ""
    reason: str = ""
    line: int = 1
    symbol: int | None = None

    def chain(self) -> list[Node]:
        """This node and everything around it, innermost first."""
        out, at = [], self
        while at is not None:
            out.append(at)
            at = at.parent
        return out

    def leaves(self) -> Iterable[Node]:
        todo = [self]
        while todo:
            n = todo.pop()
            if n.file is not None and n.kind == "file":
                yield n
            else:
                todo += n.children


@dataclass
class Tree:
    root: Node
    by_key: dict[str, Node]
    leaf: dict[int, Node]  # file id -> its node


def build(label: str, files: Iterable[tuple[int, str, int, str]], packages: Mapping[str, tuple[str, str]], links: Mapping[tuple[int, int], int], max_children: int = MAX_CHILDREN) -> Tree:
    """``files`` is (id, path, lines, role); ``packages`` maps a folder to (name, manifest); ``links`` weighs pairs of files."""
    trie: dict = {}  # folder -> (subfolders, files)
    top: tuple[dict, list] = (trie, [])
    for f in files:
        parts = f[1].split("/")
        if len(parts) > MAX_DEPTH:
            parts = [*parts[:MAX_DEPTH - 1], "/".join(parts[MAX_DEPTH - 1:])]
        at = top
        for seg in parts[:-1]:
            at = at[0].setdefault(seg, ({}, []))
        at[1].append((parts[-1], f))

    near: dict[int, dict[int, int]] = defaultdict(dict)
    for (a, b), w in links.items():
        if a != b:
            near[a][b] = near[a].get(b, 0) + w
            near[b][a] = near[b].get(a, 0) + w

    def items(folder: tuple[dict, list], path: str) -> list[Node]:
        out: list[Node] = []
        for name in sorted(folder[0]):
            sub, shown, at = folder[0][name], name, f"{path}/{name}" if path else name
            while at not in packages and not sub[1] and len(sub[0]) == 1:  # a folder that only holds one folder says nothing
                only = next(iter(sub[0]))
                sub, shown, at = sub[0][only], f"{shown}/{only}", f"{at}/{only}"
            spot = at
            while at in packages and not sub[1] and len(sub[0]) == 1 and f"{spot}/{next(iter(sub[0]))}" not in packages:
                only = next(iter(sub[0]))
                sub, spot = sub[0][only], f"{spot}/{only}"
            kids = items(sub, spot)
            count = sum(k.files for k in kids)
            if at in packages:
                title, manifest = packages[at]
                out.append(Node(f"package:{at}", "package", title or shown, at, children=kids, reason=f"Has its own manifest, {manifest}."))
            elif count < 2:  # a folder with one file is noise: the file moves up and keeps the folder in its name
                for k in kids:
                    if k.kind == "file":
                        k.label = f"{shown}/{k.label}"
                out += kids
                continue
            else:
                out.append(Node(at, "folder", shown, at, children=kids))
            _total(out[-1])
        for name, (fid, full, lines, role) in sorted(folder[1]):
            out.append(Node(full, "file", name, full, file=fid, files=1, lines=lines, role=role))
        return out

    root = Node("", "system", label, children=items(top, ""))
    _total(root)

    by_key: dict[str, Node] = {"": root}
    leaf: dict[int, Node] = {}
    todo = [root]
    while todo:
        n = todo.pop()
        if len(n.children) > max_children:
            n.children = _split(n.children, n.key, near, max_children)
        for c in n.children:
            c.parent = n
            by_key[c.key] = c
            if c.kind == "file":
                leaf[c.file] = c
            else:
                todo.append(c)
    return Tree(root, by_key, leaf)


def _total(n: Node) -> None:
    n.files, n.lines = sum(c.files for c in n.children), sum(c.lines for c in n.children)
    roles = {c.role for c in n.children}
    n.role = roles.pop() if len(roles) == 1 else ""


def _split(items: list[Node], key: str, near: Mapping[int, Mapping[int, int]], most: int) -> list[Node]:
    """Too many children: named folders stay as the authors made them, and loose files are grouped."""
    folders = [i for i in items if i.kind != "file"]
    loose = [i for i in items if i.kind == "file"]
    if loose and len(folders) < most:
        return folders + _group(loose, key, near, most, most - len(folders))
    return _group(items, key, near, most, most)


def _make(key: str, name: str, label: str, members: list[Node], reason: str) -> Node:
    g = Node(f"group:{key}:{name}", "group", label, children=members, reason=reason)
    _total(g)
    return g


def _group(items: list[Node], key: str, near: Mapping[int, Mapping[int, int]], most: int, slots: int) -> list[Node]:
    if len(items) <= max(slots, 1):
        return items
    owner = {leaf.file: i for i, item in enumerate(items) for leaf in item.leaves()}
    weights: dict[tuple[int, int], int] = defaultdict(int)
    for fid, i in owner.items():
        for other, w in near.get(fid, {}).items():
            j = owner.get(other)
            if j is not None and j > i:
                weights[(i, j)] += w
    degree = [0] * len(items)
    for (i, j), w in weights.items():
        degree[i] += w
        degree[j] += w
    found: dict[int, list[int]] = defaultdict(list)
    for i, c in enumerate(communities(len(items), [(i, j, w) for (i, j), w in sorted(weights.items())])):
        found[c].append(i)
    groups = sorted((g for g in found.values() if len(g) > 1), key=lambda g: (-len(g), g[0]))
    if not groups or len(groups[0]) == len(items):
        return _by_name(items, key, max(slots, 2), most)
    groups = groups[:max(slots - 1, 1)]
    taken = {i for g in groups for i in g}
    rest = [item for i, item in enumerate(items) if i not in taken]
    out = []
    for g in groups:
        hub = items[min(g, key=lambda i: (-degree[i], items[i].label))].label
        inner = _group([items[i] for i in g], f"group:{key}:{hub}", near, most, most)
        out.append(_make(key, hub, f"{hub} and {len(g) - 1} more", inner, "Grouped by how closely these files are connected. The group is inferred."))
    if len(out) + len(rest) <= slots:
        return out + rest
    inner = _group(rest, f"group:{key}:other", near, most, most)
    return [*out, _make(key, "other", f"{len(rest)} others", inner, "Files with few links among themselves. The group is inferred.")]


def _by_name(items: list[Node], key: str, slots: int, most: int) -> list[Node]:
    out = sorted(items, key=lambda n: (n.label.lower(), n.label))
    while len(out) > slots:  # as few boxes as possible: many groups of two would say less than the names themselves
        chunks = [out[i:i + most] for i in range(0, len(out), most)]
        out = []
        for c in chunks:
            if len(c) == 1:
                out.append(c[0])
                continue
            first, last = c[0].label.split(" … ")[0], c[-1].label.split(" … ")[-1]
            out.append(_make(key, first, f"{first} … {last}", c, "Grouped by name, because no links between these files settle a grouping."))
    return out


# ---- communities (Louvain with every community connected) -------------------------------------------------------------


def communities(n: int, edges: list[tuple[int, int, int]]) -> list[int]:
    """A community number for each of ``n`` nodes, the same for the same graph on every run."""
    member = list(range(n))
    adj: list[dict[int, float]] = [{} for _ in range(n)]
    for a, b, w in edges:
        if a != b and w > 0:
            adj[a][b] = adj[a].get(b, 0) + w
            adj[b][a] = adj[b].get(a, 0) + w
    for _ in range(10):
        local = _connected(adj, _move(adj))
        count = max(local, default=-1) + 1
        if count == len(adj):
            break
        member = [local[c] for c in member]
        merged: list[dict[int, float]] = [{} for _ in range(count)]
        for i, row in enumerate(adj):
            for j, w in row.items():
                if j < i:
                    continue
                a, b = local[i], local[j]
                merged[a][b] = merged[a].get(b, 0) + w
                if a != b:
                    merged[b][a] = merged[b].get(a, 0) + w
        adj = merged
    return _renumber(member)


def _move(adj: list[dict[int, float]]) -> list[int]:
    group = list(range(len(adj)))
    degree = [sum(2 * w if j == i else w for j, w in row.items()) for i, row in enumerate(adj)]
    total = sum(degree)
    if not total:
        return group
    held = list(degree)
    for _ in range(50):
        moved = False
        for i, row in enumerate(adj):
            own, k = group[i], degree[i]
            links: dict[int, float] = defaultdict(float)
            for j, w in row.items():
                if j != i:
                    links[group[j]] += w
            held[own] -= k
            best, gain = own, links.get(own, 0) - held[own] * k / total
            for c in sorted(links):
                value = links[c] - held[c] * k / total
                if value > gain + 1e-12:
                    best, gain = c, value
            held[best] += k
            if best != own:
                group[i], moved = best, True
        if not moved:
            break
    return _renumber(group)


def _connected(adj: list[dict[int, float]], group: list[int]) -> list[int]:
    out, found = [-1] * len(adj), 0
    for start in range(len(adj)):
        if out[start] >= 0:
            continue
        out[start], todo = found, [start]
        while todo:
            for u in adj[todo.pop()]:
                if out[u] < 0 and group[u] == group[start]:
                    out[u] = found
                    todo.append(u)
        found += 1
    return out


def _renumber(ids: list[int]) -> list[int]:
    seen: dict[int, int] = {}
    return [seen.setdefault(c, len(seen)) for c in ids]


# ---- cycles and implied links ------------------------------------------------------------------------------------------


def components[T](graph: Mapping[T, Iterable[T]]) -> dict[T, int]:
    """Strongly connected component of every node (Tarjan, without recursion). A component is numbered after all it reaches."""
    index: dict[T, int] = {}
    low: dict[T, int] = {}
    stack: list[T] = []
    out: dict[T, int] = {}
    found = 0
    for root in graph:
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        work = [(root, iter(graph[root]))]
        while work:
            v, rest = work[-1]
            w = next(rest, None)
            if w is not None:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    work.append((w, iter(graph.get(w, ()))))
                elif w not in out:
                    low[v] = min(low[v], index[w])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                while True:
                    x = stack.pop()
                    out[x] = found
                    if x == v:
                        break
                found += 1
    return out


def cyclic[T](graph: Mapping[T, Iterable[T]], member: Callable[[T], int] | Mapping[T, int] | None = None) -> set[T]:
    """Nodes that can reach themselves through another node."""
    of = member or components(graph)
    size: dict[int, int] = defaultdict(int)
    for c in of.values():
        size[c] += 1
    return {n for n, c in of.items() if size[c] > 1}


def implied[T](edges: Iterable[tuple[T, T]]) -> set[tuple[T, T]]:
    """Links that a longer way already says. Links inside a cycle are kept, so what reaches what stays the same."""
    graph: dict[T, list[T]] = defaultdict(list)
    links = list(edges)
    for a, b in links:
        graph[a].append(b)
        graph.setdefault(b, [])
    of = components(graph)
    after: dict[int, set[int]] = defaultdict(set)
    for a, b in links:
        if of[a] != of[b]:
            after[of[a]].add(of[b])
    reach: dict[int, int] = {}
    for c in range(max(of.values(), default=-1) + 1):  # everything a component reaches has a smaller number
        bits = 0
        for d in after[c]:
            bits |= reach[d] | 1 << d
        reach[c] = bits
    beyond: dict[int, int] = {}
    for c, ds in after.items():
        bits = 0
        for d in ds:
            bits |= reach[d]
        beyond[c] = bits
    return {(a, b) for a, b in links if of[a] != of[b] and beyond[of[a]] >> of[b] & 1}
