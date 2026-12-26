"""Linking again after a change must give exactly what linking from nothing gives."""

from __future__ import annotations

import posixpath
import random
import re

import pytest
from conftest import FIXTURES, folder

from codescope.intel.languages import detect
from codescope.intel.linking import link
from codescope.intel.linkstate import LinkState
from codescope.intel.parsing import parse_source

SAMPLE = FIXTURES.parents[3] / "samples" / "bookshop"
CONFIG = {"go.mod", "package.json", "tsconfig.json", "Cargo.toml", "pyproject.toml"}
CODE = (".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".rs", ".php", ".rb", ".cs", ".kt", ".cpp", ".hpp", ".c", ".h", ".sql", ".swift", ".scala", ".dart")


def parse(path: str, data: bytes):  # noqa: ANN201
    lang = detect(path, data[:4000])
    return parse_source(lang.id if lang else None, data)


def result(linked) -> dict:  # noqa: ANN001
    return {"edges": sorted(map(repr, linked.edges)), "endpoints": linked.endpoints, "entries": linked.entry_points, "external": linked.external, "packages": linked.packages,
            "requests": linked.unresolved_requests, "calls": linked.unresolved_calls, "importance": linked.importance}


def configs(files: dict[str, bytes]) -> dict[str, str]:
    return {p: d.decode() for p, d in files.items() if posixpath.basename(p) in CONFIG}


class Project:
    def __init__(self, files: dict[str, bytes]):
        self.files, self.parsed = dict(files), {p: parse(p, d) for p, d in files.items()}

    def put(self, path: str, text: str | None) -> None:
        self.files.pop(path, None)
        self.parsed.pop(path, None)
        if text is not None:
            self.files[path] = text.encode()
            self.parsed[path] = parse(path, self.files[path])

    def link(self, prior: LinkState | None = None):  # noqa: ANN201
        return link(dict(sorted(self.parsed.items())), configs(self.files), prior)


def edit(rnd: random.Random, project: Project) -> str:
    """One change of the kind people make: remove, rename or copy a file, rename a thing, move or delete lines."""
    paths = sorted(p for p in project.files if p.endswith(CODE))
    path, kind = rnd.choice(paths), rnd.randrange(9)
    text = project.files[path].decode()
    lines, stem, ext = text.split("\n"), *posixpath.splitext(path)
    if kind == 0:
        project.put(path, None)
    elif kind in (1, 2):
        project.put(f"{stem}_x{ext}", text)
        if kind == 1:
            project.put(path, None)
    else:
        if kind == 3:
            at = rnd.randrange(len(lines))
            del lines[at: at + rnd.randrange(1, 12)]
        elif kind in (4, 5):
            every = sorted({s.name for f in project.parsed.values() for s in f.symbols if re.fullmatch(r"[A-Za-z_]\w{2,}", s.name)})
            words = sorted(set(re.findall(r"\b[A-Za-z_]\w{3,}\b", text))) or ["none"]
            lines = re.sub(rf"\b{rnd.choice(words)}\b", rnd.choice(every), text).split("\n")
        elif kind == 6:
            lines[rnd.randrange(len(lines)):0] = [""] * 3
        elif kind == 7:
            other = project.files[rnd.choice(paths)].decode().split("\n")
            at = rnd.randrange(len(other))
            lines += other[at: at + 30]
        else:
            a, b = rnd.randrange(len(lines)), rnd.randrange(len(lines))
            lines[a], lines[b] = lines[b], lines[a]
        project.put(path, "\n".join(lines))
    return f"{kind} {path}"


@pytest.mark.parametrize("seed", range(6))
def test_random_edits_give_the_same_as_a_full_run(seed):
    rnd = random.Random(seed)
    start = folder(SAMPLE) | {f"langs/{p}": d for p, d in folder(FIXTURES).items()}
    project = Project(start)
    before = project.link()
    state, kept = before.state, 0
    for i in range(15):
        edits = [edit(rnd, project) for _ in range(rnd.choice((1, 1, 2, 4)))]
        full = project.link()
        again = project.link(LinkState.load(state.dump()) if i % 2 else state)
        assert result(again) == result(full), edits
        rows, old = full.by_file(), before.by_file()
        assert again.changed == {p for p in rows.keys() | old.keys() if rows.get(p) != old.get(p)}, edits
        kept += len(project.files) - again.relinked
        state, before = again.state, full
    assert kept > 15 * len(start) / 2  # most files were left alone


FILES = {"shop/__init__.py": "", "shop/prices.py": "class Price:\n    def total(self):\n        return self.net()\n\n    def net(self):\n        return 1\n",
         "shop/cart.py": "from shop.prices import Price\n\n\ndef pay():\n    return Price().total()\n", "shop/other.py": "def unrelated():\n    return len([])\n"}


def test_only_files_that_can_have_changed_are_resolved_again():
    project = Project({p: s.encode() for p, s in FILES.items()})
    first = project.link()
    assert first.full and first.relinked == 4 and first.reason
    same = project.link(first.state)
    assert not same.full and same.relinked == 0 and same.changed == set()
    project.put("shop/prices.py", "# a comment\n\n" + FILES["shop/prices.py"].replace("return 1", "return 2"))
    moved = project.link(first.state)
    assert moved.relinked == 1 and moved.changed == {"shop/prices.py"}  # lines moved, but nothing that others can see
    project.put("shop/prices.py", FILES["shop/prices.py"].replace("def total", "def sum_up"))
    renamed = project.link(first.state)
    assert renamed.relinked == 2 and renamed.changed == {"shop/cart.py"}


def test_a_name_that_appears_elsewhere_reaches_its_users():
    files = {"a.rb": "def go(x)\n  x.settle_invoice\nend\n", "b.rb": "class Bill\n  def settle_invoice\n  end\nend\n"}
    project = Project({p: s.encode() for p, s in files.items()})
    first = project.link()
    assert [e.provenance for e in first.edges if e.kind == "calls"] == ["only definition with this name"]
    project.put("c.rb", "class Tax\n  def settle_invoice\n  end\nend\n")
    second = project.link(first.state)
    assert "a.rb" in second.changed and not [e for e in second.edges if e.kind == "calls"]


def test_a_new_subclass_reaches_callers_of_the_base():
    files = {"base.py": "class Store:\n    def save(self):\n        pass\n", "use.py": "from base import Store\n\n\ndef keep(store: Store):\n    store.save()\n", "far.py": "def nothing():\n    pass\n"}
    project = Project({p: s.encode() for p, s in files.items()})
    first = project.link()
    project.put("disk.py", "from base import Store\n\n\nclass Disk(Store):\n    def save(self):\n        pass\n")
    second = project.link(first.state)
    assert result(second) == result(project.link())
    assert "use.py" in second.changed and second.relinked == 2


def test_a_damaged_or_foreign_state_is_refused(monkeypatch):
    state = Project({p: s.encode() for p, s in FILES.items()}).link().state
    blob = state.dump()
    assert LinkState.load(blob) == state
    assert LinkState.load(b"") is None and LinkState.load(blob[:-3]) is None and LinkState.load(blob[:40] + b"x" + blob[41:]) is None
    monkeypatch.setattr("codescope.intel.ENGINE_VERSION", "other")
    assert LinkState.load(blob) is None
