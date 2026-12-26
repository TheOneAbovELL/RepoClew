"""Who looks after a file, from the repository's own CODEOWNERS."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select

from ..intel.ownership import MAX_BYTES, PLACES, Owners, read_owners
from ..models import File
from .analysis_jobs import Bounded

_rules = Bounded(16)  # version id -> rules; a finished version never changes


def rules(g) -> Owners | None:  # noqa: ANN001
    """The first CODEOWNERS file in the order in which the hosts look for one, or None."""
    hit = _rules.get(g.v.id)
    if hit is None:
        found = {f.path: f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.path.in_(PLACES), File.pack != "", File.size <= MAX_BYTES))}
        f = next((found[p] for p in PLACES if p in found), None)
        hit = (read_owners(f.path, g.source(f)) if f is not None else None,)
        if g.v.status == "ready":
            _rules.put(g.v.id, hit)
    return hit[0]


def owner_of(g, path: str) -> dict | None:  # noqa: ANN001
    """{"owners": [name], "path": the CODEOWNERS file, "line": the rule}, or None."""
    known = rules(g)
    return known.of(path) if known is not None else None


def grouped(g, paths: Iterable[str], most: int = 500) -> list[dict]:  # noqa: ANN001
    """The rules that these files fall under, with the number of files, largest first. ``owner_of`` for many files at once."""
    known = rules(g)
    if known is None:
        return []
    out: dict[tuple, dict] = {}
    for p in sorted(set(paths))[:most]:
        x = known.of(p)
        if x is not None:
            out.setdefault((x["line"], *x["owners"]), x | {"files": 0})["files"] += 1
    return sorted(out.values(), key=lambda x: -x["files"])


__all__ = ["grouped", "owner_of", "rules"]
