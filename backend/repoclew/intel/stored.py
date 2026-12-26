"""Which classes are stored in a database when that is only stated in another file.

A parser sees one file. ``class Article(TimestampedModel)`` is a table only when ``TimestampedModel`` is one, and an
entity of EF Core is an ordinary class that a ``DbSet<Article>`` elsewhere names. The parser therefore notes how such a
class would look as a table (``meta["stored"]``), and this decides, for every version anew, which of them are.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .model import Edge, ParsedFile

if TYPE_CHECKING:
    from .linking import Linker

KEYS = ("model", "table", "fields", "refs")


def settle(files: dict[str, ParsedFile]) -> None:
    waiting: list[tuple[str, object]] = []
    known: dict[str, set[str]] = {}
    for pf in files.values():
        if pf.aside:
            continue
        named = known.setdefault(pf.language, set())
        for w in pf.wires:
            if w["kind"] == "entity":
                named.update(w["names"])
        for s in pf.symbols:
            if "stored" in s.meta:
                for key in KEYS:
                    s.meta.pop(key, None)
                waiting.append((pf.language, s))
            elif pf.language == "python" and s.meta.get("model"):
                named.add(s.name)
    for _ in range(6):  # a base can itself have a base
        rest = []
        for lang, s in waiting:
            by_base = lang == "python" and any(b.rsplit(".", 1)[-1] in known[lang] for b in s.bases)
            if by_base or lang != "python" and s.name in known[lang]:
                s.meta.update(s.meta["stored"], model=True)
                known[lang].add(s.name)
            else:
                rest.append((lang, s))
        if len(rest) == len(waiting):
            return
        waiting = rest


def link(k: Linker) -> None:
    """``Order.belongsTo(User)`` of Sequelize, which often stands in a file of its own."""
    done = {(e.src_symbol, e.dst_symbol) for e in k.out.edges if e.kind == "relates"}
    for path, pf in k.code.items():
        for w in pf.wires:
            if w["kind"] != "together":
                continue
            a, b = k.models.get(w["a"].lower()), k.models.get(w["b"].lower())
            if a and b and a != b and (a, b) not in done:
                done.add((a, b))
                k.out.edges.append(Edge("relates", path, b[0], a if a[0] == path else None, b, w["line"], 0.95, f"{w['how']} between {w['a']} and {w['b']}"[:80], w["b"]))
                if a[0] != path:  # shown at the model as well, with the place where it is defined
                    k.out.edges.append(Edge("relates", a[0], b[0], a, b, k.sym(a).start_line, 0.95, f"{w['how']} in {path}"[:80], w["b"]))
