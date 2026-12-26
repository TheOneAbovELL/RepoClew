"""The parts that a repository is delivered in: packages with a manifest, and services that Compose builds from a folder.

A dependency between two of them always has evidence: a line in a manifest, imports, requests, or ``depends_on``.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import cache

from .linking import LinkedRepo, is_beside, is_test_path
from .model import ParsedFile

MANIFESTS = {"package.json", "pyproject.toml", "go.mod", "Cargo.toml", "pom.xml", "composer.json", "build.gradle", "build.gradle.kts"}
MAX_UNITS = 200


def _line(raw: str, name: str) -> int:
    m = re.search(rf"[\"'/:<\s]{re.escape(name)}[\"'\s@<>=~^,\]:]", raw + " ")
    return raw.count("\n", 0, m.start() + 1) + 1 if m else 1


def find_units(files: dict[str, ParsedFile], lines: dict[str, int], linked: LinkedRepo, texts: dict[str, str], declared: Callable[[str, str], tuple[list[str], str]]) -> list[dict]:
    """``[{"name", "path", "kind", "manifest", "files", "lines", "image", "ports", "depends_on": [{"name", "how", "path", "line", "count"}]}]``. Empty for a repository with one part."""
    units: dict[str, dict] = {}
    needs: dict[str, tuple[str, list[str]]] = {}
    for path, raw in sorted(texts.items()):
        base, folder = posixpath.basename(path), posixpath.dirname(path)
        if not (base in MANIFESTS or base.endswith(".csproj")) or is_test_path(path) or is_beside(path):
            continue
        deps, name = declared(path, raw)
        if base == "pom.xml" and (m := re.search(r"<artifactId>\s*([^<\s]+)", re.sub(r"<parent>.*?</parent>", "", raw, flags=re.S))):
            name, deps = m[1], re.findall(r"<artifactId>\s*([^<\s]+)", raw)
        if base.endswith(".csproj"):
            name, deps = base.removesuffix(".csproj"), deps + [re.split(r"[\\/]", x)[-1].removesuffix(".csproj") for x in re.findall(r"<ProjectReference\s+[^>]*Include=\"([^\"]+)", raw)]
        if base.startswith("build.gradle"):
            name, deps = posixpath.basename(folder), deps + [x.strip(":").split(":")[-1] for x in re.findall(r"project\(\s*(?:path:\s*)?[\"']([^\"']+)", raw)]
        if folder in units and not name:
            continue
        units[folder] = {"name": name or posixpath.basename(folder) or "(root)", "path": folder, "kind": "package", "manifest": path, "depends_on": []}
        needs[folder] = path, deps
    services: dict[tuple[str, str], str] = {}
    for path, pf in files.items():
        for w in pf.wires:
            if w["kind"] == "service" and w["build"] and "://" not in w["build"] and "$" not in w["build"] and not is_beside(path):
                folder = posixpath.normpath(posixpath.join(posixpath.dirname(path), w["build"])).removeprefix(".").lstrip("/")
                if w["dockerfile"] and posixpath.dirname(w["dockerfile"]) and not folder:
                    folder = posixpath.dirname(posixpath.normpath(w["dockerfile"]))
                if any(p.startswith(folder + "/") for p in files) or not folder:
                    unit = units.setdefault(folder, {"name": w["name"], "path": folder, "kind": "service", "manifest": "", "depends_on": []})
                    unit |= {"kind": "service", "service": w["name"], "ports": w["ports"][:4], "started_in": {"path": path, "line": w["line"]}}
                    services[(path, w["name"])] = folder
    if len(units) < 2 or len(units) > MAX_UNITS:
        return []
    order = sorted(units, key=len, reverse=True)
    home: dict[str, str | None] = {}

    @cache
    def unit_of(path: str) -> str | None:
        folder = posixpath.dirname(path)
        if folder not in home:
            home[folder] = next((u for u in order if not u or folder == u or folder.startswith(u + "/")), None)
        return home[folder]

    size, code = Counter(), Counter()
    for p in files:
        if (u := unit_of(p)) is not None:
            size[u] += 1
            code[u] += lines.get(p, 0)
    found: dict[tuple[str, str], dict] = {}

    def add(a: str, b: str, how: str, path: str, line: int, count: int = 1) -> None:
        old = found.get((a, b))
        if a == b:
            return
        if old is None:
            found[(a, b)] = {"name": units[b]["name"], "to": b, "how": [how], "path": path, "line": line, "count": count}
        else:
            old["count"] += count if how in ("imports", "requests") else 0
            if how not in old["how"]:
                old["how"].append(how)

    by_name = {u["name"]: f for f, u in units.items()}
    for folder, (path, deps) in needs.items():
        for d in deps:
            if d in by_name:
                add(folder, by_name[d], "declared", path, _line(texts[path], d))
    links: dict[tuple[str, str, str], list] = defaultdict(list)
    for e in linked.edges:
        if e.kind in ("imports", "requests", "publishes") and e.dst_file and not is_test_path(e.src_file):
            a, b = unit_of(e.src_file), unit_of(e.dst_file)
            if a is not None and b is not None and a != b:
                links[(a, b, e.kind)].append(e)
    for (a, b, kind), rows in links.items():
        add(a, b, kind, rows[0].src_file, rows[0].line, len(rows))
    for path, pf in files.items():
        for w in pf.wires:
            if w["kind"] == "service" and (path, w["name"]) in services:
                for other in w["needs"]:
                    if (path, other) in services:
                        add(services[(path, w["name"])], services[(path, other)], "starts after", path, w["line"])
    for (a, _), row in found.items():
        units[a]["depends_on"].append(row)
    return [u | {"files": size[f], "lines": code[f]} for f, u in sorted(units.items())]
