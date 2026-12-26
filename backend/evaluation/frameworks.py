"""Real open-source projects against statements that were written down from their source before the engine read them.

    uv run python -m evaluation.frameworks [--from FOLDER] [name ...]

Each file in ``frameworks/`` names a project at one commit and what has to be found there, one statement in a line:

    route GET /api/articles -> findAll        an address and the function that answers (the name may be left out)
    routes 20                                 how many addresses the program has, pages included
    model Article                             a stored data type
    relates Article User                      two stored types that belong together
    calls createArticle -> prisma.article     a function that runs another (or uses a stored type: ``uses f -> Model``)
    renders Home -> ArticleList               a part of the screen that shows another (file names work in place of names)
    requests loadTags -> GET /tags            a function that sends a request (``-> name`` when the answer is in the same project)
    guard POST /articles <- AuthMiddleware    a check in front of an address
    folder: at the top of a file means that only this folder is imported, so paths count from there
    sends f -> name    handles name -> f      an event, a queue or a command between processes
    symbol class ArticleService  in path      a definition; ``in`` is optional and works for every statement
    entry src/main.ts                         a place where the program starts
    not route GET /x                          something that must not be found

The first name of a statement can also be the function or class that the place is written in. A project is downloaded from GitHub at that commit, or read from FOLDER (``owner__name.zip``). Nothing in it is ever run.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

from repoclew.intel import linking, notebooks
from repoclew.intel.languages import detect
from repoclew.intel.model import FUNCTION_KINDS
from repoclew.intel.overview import is_secondary
from repoclew.intel.parsing import parse_source

HERE = Path(__file__).parent / "frameworks"
SKIP = re.compile(r"(^|/)(node_modules|vendor|dist|build|\.git)/|\.min\.(js|css)$")


class Project:
    def __init__(self, data: bytes, only: str = ""):
        self.sources: dict[str, str] = {}
        self.parsed = {}
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                path = i.filename.split("/", 1)[-1]
                if i.is_dir() or not path or i.file_size > 1_500_000 or SKIP.search(path) or only and not path.startswith(only):
                    continue
                raw = z.read(i)
                if notebooks.is_notebook(path):
                    raw = notebooks.readable(raw) or raw
                path = path.removeprefix(only)  # as if only this folder had been imported
                lang = detect(path, raw[:2000])
                if lang is None or b"\0" in raw[:1000]:
                    continue
                self.sources[path] = raw.decode("utf-8", "replace")
                self.parsed[path] = parse_source(lang.id, raw)
        self.out = linking.link(self.parsed, self.sources)
        self.names: dict[str, list] = {}
        for p, pf in self.parsed.items():
            for n, s in enumerate(pf.symbols):
                self.names.setdefault(s.name, []).append((p, n))
        self.routes = [e for e in self.out.endpoints if not linking.is_test_path(e.file) and not is_secondary(e.file)]

    def called(self, ref) -> str:  # noqa: ANN001
        return self.parsed[ref[0]].symbols[ref[1]].name if ref else ""

    def owner(self, ref) -> str:  # noqa: ANN001
        s = self.parsed[ref[0]].symbols[ref[1]] if ref else None
        return self.parsed[ref[0]].symbols[s.parent].name if s and s.parent is not None else str(s.meta.get("owner", "")) if s else ""

    def around(self, ref) -> set[str]:  # noqa: ANN001
        """What a function is written in: a handler inside a component belongs to the component, ``render`` to its class."""
        if not ref:
            return set()
        symbols = self.parsed[ref[0]].symbols
        s = symbols[ref[1]]
        return {o.name for o in symbols if o.start_line <= s.start_line and s.end_line <= o.end_line and o.kind in (*FUNCTION_KINDS, "class", "interface", "struct")}

    def edges(self, kinds: set[str], a: str, b: str) -> bool:
        def fits(ref, path: str, want: str, first: bool = False) -> bool:  # noqa: ANN001
            name = self.called(ref)
            return want in (name, f"{self.owner(ref)}.{name}") or first and want in self.around(ref) or bool(re.search(r"(?:^|/)" + re.escape(want) + "$", path)) and ("." in want or not ref)
        return any(e.kind in kinds and fits(e.src_symbol, e.src_file or "", a, True) and (fits(e.dst_symbol, e.dst_file or "", b) or b in (e.label or "").split("|")) for e in self.out.edges)

    def holds(self, line: str) -> bool:
        line, _, place = line.partition("  in ")
        verb, _, rest = line.partition(" ")
        left, _, right = (x.strip() for x in rest.partition(" -> "))
        place = place.strip()
        if verb == "not":
            return not self.holds(rest)
        if verb == "routes":
            return len({(e.method, _shape(e.path)) for e in self.routes}) == int(rest)
        if verb == "route":
            method, path = left.split(" ", 1)
            found = [e for e in self.routes if e.method in (method, "ANY", "ALL") and _shape(e.path) == _shape(path) and (not place or e.file.endswith(place))]
            return bool(found) and (not right or any(right in (self.called(e.handler), f"{self.owner(e.handler)}.{self.called(e.handler)}", e.handler_name) for e in found))
        if verb == "model":
            return any((s := self.parsed[p].symbols[n]).meta.get("model") or s.kind == "table" for p, n in self.names.get(rest, ()) if not place or p.endswith(place))
        if verb == "symbol":
            kind, name = rest.split(" ", 1)
            owner, _, bare = name.rpartition(".")
            return any((s := self.parsed[p].symbols[n]).kind == kind or kind == "function" and s.kind in FUNCTION_KINDS for p, n in self.names.get(bare, ()) if (not place or p.endswith(place)) and (not owner or self.owner((p, n)) == owner))
        if verb == "guard":
            to, by = (x.strip() for x in rest.split(" <- "))
            method, path = to.split(" ", 1)
            handlers = {e.handler for e in self.routes if e.method in (method, "ANY") and _shape(e.path) == _shape(path)}
            return any(e.kind == "guards" and (e.dst_symbol in handlers or e.dst_symbol is None and (None in handlers or "runs before" in e.provenance)) and by in (self.called(e.src_symbol), self.owner(e.src_symbol), e.label, re.split(r"[(]", e.label)[0].rsplit(".", 1)[-1]) for e in self.out.edges)
        if verb == "entry":
            return any(e.file == rest for e in self.out.entry_points)
        kinds = {"calls": {"calls", "renders", "publishes"}, "uses": {"queries", "calls", "references"}, "relates": {"relates"}, "renders": {"renders", "calls"}, "sends": {"publishes"}, "handles": {"handles", "publishes"}, "requests": {"requests"}, "imports": {"imports"}, "refers": {"references", "imports", "configures", "relates", "inherits", "implements"}}
        if verb == "relates" and not right:
            left, right = rest.split(" ")
            return self.edges(kinds[verb], left, right) or self.edges(kinds[verb], right, left)
        if verb == "requests" and re.match(r"[A-Z]+ ", right):
            method, path = right.split(" ", 1)
            sent = [(p, h) for p, pf in self.parsed.items() for h in self.out.sent.get(p, pf.http_calls)]
            return any(h.method == method and _shape(h.path) == _shape(path) and (h.caller is not None and left in {self.called((p, h.caller)), *self.around((p, h.caller))} or p.endswith(left)) for p, h in sent)
        if verb == "handles":
            return self.edges({"handles"}, right, left) or self.edges({"publishes"}, left, right) or any(e.kind == "publishes" and e.label == left and self.called(e.dst_symbol) == right for e in self.out.edges)
        if verb not in kinds:
            raise SystemExit(f"Not a statement: {line}")
        return self.edges(kinds[verb], left, right)


def _shape(path: str) -> str:
    return re.sub(r"\{[^}]*\}|:\w+|<[^>]*>", "{}", path.split("?")[0]).strip("/") or "/"


def read(name: str) -> tuple[dict[str, str], list[str]]:
    head, lines = {}, []
    for ln in (HERE / f"{name}.txt").read_text("utf-8").splitlines():
        ln = ln.split("  # ")[0].rstrip()
        if m := re.match(r"(project|covers|folder|licence):\s*(.*)", ln):
            head[m[1]] = m[2]
        elif ln and not ln.startswith("#"):
            lines.append(ln)
    return head, lines


def fetch(project: str, folder: Path | None) -> bytes:
    repo, sha = project.split("@")
    if folder and (f := folder / f"{repo.replace('/', '__')}.zip").is_file():
        return f.read_bytes()
    import httpx

    r = httpx.get(f"https://codeload.github.com/{repo}/zip/{sha}", timeout=120, follow_redirects=True)
    r.raise_for_status()
    return r.content


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--from", dest="folder", type=Path)
    p.add_argument("--all", action="store_true", help="also print what was found")
    p.add_argument("names", nargs="*")
    a = p.parse_args()
    total = Counter()
    for f in sorted(HERE.glob("*.txt")):
        if a.names and f.stem not in a.names:
            continue
        head, lines = read(f.stem)
        project = Project(fetch(head["project"], a.folder), head.get("folder", ""))
        kept = {ln: project.holds(ln) for ln in lines}
        total["right"] += sum(kept.values())
        total["all"] += len(kept)
        print(f"{f.stem}: {sum(kept.values())} of {len(kept)}  ({head['covers']})")
        for ln, ok in kept.items():
            if not ok or a.all:
                print(f"    {'found  ' if ok else 'MISSING'} {ln}")
        if a.all or any(not ok for ln, ok in kept.items() if ln.startswith("routes ")):
            print("    addresses:", ", ".join(sorted({f"{e.method} {e.path}" for e in project.routes}))[:1500])
        sys.stdout.flush()
    print(f"{total['right']} of {total['all']} statements hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
