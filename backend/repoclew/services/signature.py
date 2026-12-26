"""Who passes each parameter of a function, and who uses each field of a type. This is what a changed signature touches."""

from __future__ import annotations

import re
import time

from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..models import Relationship, Symbol
from . import isolated
from .graph import RepoGraph, how_sure
from .reader import Reader
from .trace import Tracer

MAX_CALLS, MAX_FILES, MAX_BYTES, PER_FIELD, MAX_FIELDS = 30, 60, 4_000_000, 20, 40


def parameters(g: RepoGraph, s: Symbol) -> tuple[list[dict], str]:
    """(for each parameter the calls that pass it, and how many do not; what is missing)."""
    if s.kind not in FUNCTION_KINDS or not s.params:
        return [], ""
    reader = Reader(g, 1.5, MAX_CALLS + 5)
    try:
        fn = reader.of(s)
        rows = [e for e in reader.callers(s, MAX_CALLS + 1) if e.kind in ("calls", "renders", "publishes")]
        reader.want((g.file_by_id(e.src_file_id), e.line) for e in rows[:MAX_CALLS])
    except isolated.Busy:
        return [], "The parameters were not compared with the calls, because the server is busy."
    if fn is None:
        return [], ""
    slots: dict[tuple[int, str], dict] = {}
    for p in fn.facts["params"]:
        slots[(p["slot"], p["part"])] = {"name": p["name"], "optional": p["optional"], "passed_by": [], "left_out": 0, "unclear": 0}
    seen = 0
    for e in rows[:MAX_CALLS]:
        caller = reader.at(g.file_by_id(e.src_file_id), e.line)
        if caller is None:
            continue
        for i, found in reader.targets(caller).items():
            if not any(x.id == e.id for x, _ in found):
                continue
            seen += 1
            c = caller.calls[i]
            spread = any(a["spread"] for a in c["args"])
            for n in (n for n in fn.nodes if n["k"] == "param"):
                row = slots.get((n.get("slot", -1), n.get("p", "")))
                if row is None:
                    continue
                hit = next((a for a in c["args"] if a["index"] >= 0 and Tracer.fits(fn, n, a, c, "")[0]), None)
                if hit is not None:
                    row["passed_by"].append({"symbol": g.ref(caller.symbol) if caller.symbol is not None else {}, "path": caller.file.path, "line": c["line"], "text": caller.nodes[hit["node"]]["t"], "certainty": how_sure(e.confidence)})
                elif spread:
                    row["unclear"] += 1
                else:
                    row["left_out"] += 1
    more = f"Only the first {MAX_CALLS} calls were compared with the parameters." if len(rows) > MAX_CALLS or reader.full else ""
    return (list(slots.values()) if seen else []), more


def fields(g: RepoGraph, s: Symbol) -> tuple[list[dict], str]:
    """(for each field of a type the places that seem to use it; what is missing). Matched by name in files that mention the type."""
    if s.kind not in TYPE_KINDS:
        return [], ""
    names = [f["name"] for f in (s.meta or {}).get("fields", []) if f.get("name")]
    if not names:
        names = [m.name for m in g.members([s.id], 200) if m.kind in ("field", "property", "variable", "constant")]
    return uses(g, s, names)


def uses(g: RepoGraph, s: Symbol, names: list[str]) -> tuple[list[dict], str]:
    """Places that seem to use these fields of a type."""
    names = [n for n in dict.fromkeys(names) if re.fullmatch(r"[\w$]{2,}", n)][:MAX_FIELDS]
    if not names:
        return [], ""
    ids = g._with_members(s)[:400]
    rows = g.edges(Relationship.dst_symbol_id.in_(ids), Relationship.kind.not_in(("tests", "imports")), limit=1500)
    home = g.file_by_id(s.file_id)
    g.load_files(e.src_file_id for e in rows)
    files = {f.id: f for f in [home, *sorted((g.file_by_id(i) for i in {e.src_file_id for e in rows}), key=lambda f: (f.is_test, -f.importance, f.path))]}
    out = {n: {"name": n, "used_by": [], "total": 0} for n in names}
    rx = re.compile(rf"(?:(?<![\w$])(self|this|\$this))?(?:\.|->|\?\.)({'|'.join(map(re.escape, names))})(?![\w$(])")
    read, stop, cut = 0, time.monotonic() + 1.0, len(files) > MAX_FILES
    for f in list(files.values())[:MAX_FILES]:
        if read > MAX_BYTES or time.monotonic() > stop:
            cut = True
            break
        data = g.source(f)
        read += len(data)
        for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if len(line) > 1000:
                continue
            for own, name in dict.fromkeys(rx.findall(line)):
                inside = f.id == home.id and s.start_line <= i <= s.end_line
                if own and not inside:
                    continue  # the field of another type
                out[name]["total"] += 1
                if len(out[name]["used_by"]) < PER_FIELD:
                    out[name]["used_by"].append({"path": f.path, "line": i, "text": line.strip()[:160], "test": f.is_test, "certainty": "verified" if own else "inferred"})
    note = "Fields are matched by name in files that mention the type, so another type with a field of the same name can be among them."
    return [x for x in out.values() if x["total"]], note + (" Not every file was read." if cut else "")


__all__ = ["fields", "parameters", "uses"]
