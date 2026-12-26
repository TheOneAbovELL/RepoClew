"""What a change can break before it is imported: a pasted diff, read against the stored version.

The old side of the diff is laid over the stored files. The functions and types that its lines touch are the start of the
same walk that ``impact`` uses. What cannot be laid over the stored files is reported as not known, and then the whole is
never called a low risk. The text of the diff is only compared and parsed, never run, and no path in it is opened.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..models import File, Relationship, Symbol
from . import analysis_jobs, compare, flows, impact, isolated, patch, signature
from .graph import BLIND, CONTAINER_KINDS, NotFound, RepoGraph, how_sure
from .reader import Fn, Reader

MAX_CHECKED, MAX_SHOWN, MAX_PARSED = 40, 300, 2_000_000
NOT_KNOWN = "not known"
PROSE = {"markdown", "rst", "text", "asciidoc"}
_HASH = {"python", "ruby", "bash", "yaml", "toml", "r", "perl", "elixir", "julia", "powershell", "dockerfile", "makefile", "php"}
_IMPORT = re.compile(r"\s*(import\b|from\s+[\w.]+\s+import\b|using\s+[\w.:= ]+;|use\s+[\w\\:{},\s]+;|#include\b|require\w*[\s(]|(const|let|var)\s+[\w${},:\s]+=\s*require\()")


@dataclass
class Touched:
    symbol: Symbol
    lines: set[int] = field(default_factory=set)
    change: str = "body"  # body | signature | removed
    before: str = ""
    after: str = ""


@dataclass
class Laid:
    """One file of the diff on top of the stored file."""

    file: File
    stored: list[str]
    applied: patch.Applied | None
    lines: set[int] = field(default_factory=set)  # old lines that change or go, and the lines next to an insertion
    gone: set[int] = field(default_factory=set)  # old lines that change or go


def _comment(language: str, line: str) -> bool:
    t = line.strip()
    return not t or (t.startswith("#") if language in _HASH else t.startswith(("//", "/*", "*/", "* ")) or t == "*")


def _touch(f: File, symbols: list[Symbol], stored: list[str], x: patch.Group) -> tuple[list[tuple[Symbol, int]], list[int]]:
    """(symbols that a group of changed lines belongs to, old lines that belong to none)."""
    def owners(line: int) -> list[Symbol]:
        around = [s for s in symbols if s.start_line <= line <= s.end_line]
        functions = [s for s in around if s.kind in FUNCTION_KINDS]
        return functions or sorted((s for s in around if s.kind in TYPE_KINDS), key=lambda s: s.end_line - s.start_line)[:1]

    hit, outside = [], []
    if x.old:
        for n, said in enumerate(x.old):
            if _comment(f.language, said) and all(_comment(f.language, y) for y in x.new):
                continue
            mine = owners(x.at + n)
            hit += [(s, x.at + n) for s in mine]
            if not mine and said.strip():
                outside.append(x.at + n)
        return hit, outside
    first = next((y for y in x.new if not _comment(f.language, y)), None)
    if first is None:
        return [], []
    before, after = owners(x.at - 1), owners(x.at)
    mine = [s for s in before if s in after]
    indent = len(first) - len(first.lstrip())
    if f.language == "python":  # a line put after the last one of a function belongs to it when it is indented further than its head
        mine += [s for s in before if s not in mine and s.end_line == x.at - 1 and indent > len(y := stored[(s.name_line or s.start_line) - 1]) - len(y.lstrip())]
    if first.strip().startswith("@"):  # a decorator that is put on top
        mine += [s for s in after if s not in mine and s.start_line == x.at]
    functions = [s for s in mine if s.kind in FUNCTION_KINDS]
    hit = [(s, min(max(x.at, s.start_line), s.end_line)) for s in functions or mine]
    return hit, [] if hit else [x.at]


def _find(g: RepoGraph, path: str) -> File | None:
    for name in patch.candidates(path):
        try:
            return g.file(name)
        except NotFound:
            continue
    return None


def of_diff(g: RepoGraph, said: str) -> dict:
    empty = {"supported": False, "reason": "", "version": g.v.number, "files": [], "symbols": [], "outside": [], "flows": [], "endpoints": [], "tests": [], "calls": [], "levels": [], "unknown": [], "risk": {"level": NOT_KNOWN, "score": 0.0, "reasons": []}, "truncated": False, "limits": []}
    try:
        diffs, cut = patch.parse(said)
    except patch.NotADiff:
        return empty | {"reason": "This text is not a unified diff. Paste the output of “git diff”."}
    rows, unknown, outside = [], [], []
    touched: dict[int, Touched] = {}
    laid: dict[int, Laid] = {}
    left_behind: list[File] = []  # files that are renamed or removed: what imports them has to follow
    placer = patch.Placer()
    for d in diffs:
        path = d.old or d.new
        row = {"path": patch.candidates(path)[0], "change": d.change, "to_path": patch.candidates(d.new)[0] if d.change == "renamed" else "", "known": True, "reason": "", "moved": 0}
        rows.append(row)
        why = _lay(g, d, row, touched, laid, outside, unknown, left_behind, placer)
        if why:
            row |= {"known": False, "reason": why}
            unknown.append({"path": row["path"], "line": 0, "text": why})
    limits: dict[str, None] = {"The change was not run. What it does to the behaviour is worked out from the stored version and the changed lines.": None}
    calls = []
    try:
        calls = _calls(g, touched, laid, unknown, limits, "\n".join(y for d in diffs for h in d.hunks for x in h.groups for y in x.new))
    except isolated.Busy:
        limits["The calls of changed functions were not checked, because the server is busy."] = None
    for x in outside:
        if x["kind"] == "code":
            unknown.append({"path": x["path"], "line": x["line"], "text": "This line is outside every function. Which code depends on it is not known."})
    return _answer(g, rows, touched, laid, left_behind, outside, unknown, calls, limits, cut)


def _lay(g: RepoGraph, d: patch.FileDiff, row: dict, touched: dict[int, Touched], laid: dict[int, Laid], outside: list[dict], unknown: list[dict], left_behind: list[File], placer: patch.Placer) -> str:
    """Put one file of the diff on the stored file. Returns why that is not possible, or an empty string."""
    f = _find(g, d.old or d.new)
    if f is not None:
        row["path"] = f.path
    if d.change == "added":
        return d.problem or ("The diff adds this file, but the stored version already has it, so the diff was made from another state." if f is not None else "")
    if f is None:
        return "There is no such file in the stored version."
    if f.id in laid:
        return "The diff names this file twice."
    if d.problem:
        return d.problem
    if not f.pack:
        return "The contents of this file are not stored."
    stored = g.source(f).decode("utf-8", "replace").split("\n")
    stored = [x.rstrip("\r") for x in (stored[:-1] if stored and not stored[-1] else stored)]
    for h in d.hunks:
        moved = placer.place(stored, h)
        if moved is None:
            return "The lines that the diff expects are not in the stored file, so the diff was made from another state." if placer.left > 0 else "The diff is too large to compare with the stored files."
        if moved:
            row["moved"] += 1
            h.start += moved
            for x in h.groups:
                x.at += moved
    here = laid[f.id] = Laid(f, stored, patch.apply(stored, d.hunks))
    if here.applied is None:
        del laid[f.id]
        return "The changes in this file overlap, so they cannot be placed."
    if d.change in ("renamed", "removed"):
        left_behind.append(f)
    if f.language in PROSE:
        return ""
    if not f.parsed and d.hunks:
        return "This file is not analysed, so what depends on it is not known."
    symbols = g.symbols_in(f, Symbol.kind.not_in(CONTAINER_KINDS))
    lost: dict[str, int] = {}
    if d.change == "removed":
        here.gone = here.lines = set(range(1, len(stored) + 1))
        for s in symbols:
            touched[s.id] = Touched(s, {s.start_line}, "removed")
        return ""
    for h in d.hunks:
        for x in h.groups:
            here.gone |= set(range(x.at, x.at + len(x.old)))
            here.lines |= set(range(x.at, x.at + len(x.old))) or {x.at - 1, x.at}
            hit, free = _touch(f, symbols, stored, x)
            for s, line in hit:
                touched.setdefault(s.id, Touched(s)).lines.add(line)
            kinds = [_IMPORT.match(y) is not None for y in [*x.old, *x.new] if not _comment(f.language, y)]
            for line in free[:20]:
                text = (x.new[0] if not x.old else stored[line - 1]).strip()[:160]
                if x.old or not _defines(x.new, f.language):
                    imports = bool(kinds) and all(kinds)
                    outside.append({"path": f.path, "line": line, "text": text, "kind": "import" if imports else "code"})
                    if imports and x.old and line == free[0]:
                        lost |= {n: line for n in _imported(x.old) - _imported(x.new)}
    for name, line in lost.items():  # an import went: the name may still be used here
        rx = re.compile(rf"(?<![\w$.]){re.escape(name)}(?![\w$])")
        at = next((i for i, y in enumerate(here.applied.lines, 1) if not _comment(f.language, y) and rx.search(y)), 0)
        if at:
            unknown.append({"path": f.path, "line": line, "text": f"The import of {name} goes, and the name still stands in line {at} of the changed file."})
    return ""


def _imported(lines: list[str]) -> set[str]:
    """The names that import lines bring into a file, as far as their usual forms tell."""
    out = set()
    for y in lines:
        y = re.sub(r"\bfrom\s+[\w.]+(?=\s+import)|[\"'][^\"']*[\"']|\b(import|from|require|use|using|static|const|let|var|type)\b|[(){};=]|#.*", " ", y)
        for part in re.split(r"[,\s](?!\s*as\b)(?<!as\s)", y):
            word = re.split(r"\bas\b", part)[-1].strip()
            word = re.split(r"[.\\:]+", word)[-1]
            if re.fullmatch(r"[\w$]+", word) and word != "as":
                out.add(word)
    return out


def _word(name: str, said: str) -> bool:
    return re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", said) is not None


def _defines(new: list[str], language: str) -> bool:
    """Whether new lines outside every function only add functions or types, which nothing uses yet."""
    solid = [y for y in new if not _comment(language, y)]
    least = min((len(y) - len(y.lstrip()) for y in solid), default=0)
    heads = [y.strip() for y in solid if len(y) - len(y.lstrip()) == least and not re.match(r"[)}\]]", y.strip())]
    return bool(heads) and all(re.match(r"(@|(?:(?:export|default|public|private|protected|internal|static|final|abstract|async|pub|override|open|data|sealed)\s+)*(def|class|function\*?|func|fn|fun|interface|struct|enum|trait|type)\b)", y) for y in heads)


# ---- signatures ------------------------------------------------------------------------------
def _shape(fn: dict) -> list[tuple[str, bool]]:
    return [(p["text"], p["optional"]) for p in fn["params"]]


def _calls(g: RepoGraph, touched: dict[int, Touched], laid: dict[int, Laid], unknown: list[dict], limits: dict[str, None], added: str) -> list[dict]:
    """Say which touched functions have another signature or are gone, and which stored calls no longer fit."""
    near = [t for t in touched.values() if t.change == "body" and t.symbol.kind in FUNCTION_KINDS and min(t.lines) <= (t.symbol.name_line or t.symbol.start_line) + len(t.symbol.params or []) + 3]
    if len(near) > MAX_CHECKED:
        limits[f"The signatures of the first {MAX_CHECKED} changed functions were compared."] = None
        for t in near[MAX_CHECKED:]:
            unknown.append({"path": laid[t.symbol.file_id].file.path, "line": t.symbol.start_line, "text": f"Whether the calls of {t.symbol.name} still fit was not checked."})
        near = near[:MAX_CHECKED]
    reader = Reader(g, 3.0, 160)
    reader.want(reader.place(t.symbol) for t in near)
    texts: dict[int, bytes] = {}
    wanted, room = [], MAX_PARSED
    for t in near:
        here = laid[t.symbol.file_id]
        if here.file.id not in texts:
            body = "\n".join(here.applied.lines).encode() if here.applied else b""
            texts[here.file.id] = body if len(body) <= room else b""
            room -= len(texts[here.file.id])
        wanted.append((here.file.language, texts[here.file.id], _new_line(here, t.symbol)))
    found = analysis_jobs.facts_of_text(g, wanted)
    changed: list[tuple[Touched, Fn | None]] = []
    for t, facts in zip(near, found, strict=True):
        s, here = t.symbol, laid[t.symbol.file_id]
        old = reader.of(s)
        named = (facts.get("function") or {}).get("name", "").split("::")[-1]
        if not facts["reason"] and not facts["module"] and named == s.name:
            if old is None:
                unknown.append({"path": here.file.path, "line": s.start_line, "text": f"The parameters of {s.name} could not be read, so its calls were not checked."})
            elif _shape(old.facts) != _shape(facts):
                t.change = "signature"
                t.before, t.after = (f"{s.name}({', '.join(p['text'] for p in x['params'])})" for x in (old.facts, facts))
                changed.append((t, Fn(here.file, facts, s).join()))
        elif (s.name_line or s.start_line) in here.gone and not facts["reason"]:
            if _word(s.name, added):
                unknown.append({"path": here.file.path, "line": s.start_line, "text": f"{s.name} was rewritten or moved in a way that cannot be followed."})
            else:
                t.change = "removed"
        elif facts["reason"]:
            unknown.append({"path": here.file.path, "line": s.start_line, "text": f"The new form of {s.name} could not be read: {facts['reason']}"})
        elif t.lines & set(range(s.start_line, (s.name_line or s.start_line) + 1)):
            unknown.append({"path": here.file.path, "line": s.start_line, "text": f"The new form of {s.name} was not found, so its calls were not checked."})
    for t in touched.values():  # a type is gone when its head goes and its name does not come back
        s = t.symbol
        if t.change == "body" and s.kind in TYPE_KINDS and (s.name_line or s.start_line) in laid[s.file_id].gone and not _word(s.name, added):
            t.change = "removed"
    out = _unfit(g, reader, changed, laid, limits)
    return out + _orphans(g, [t for t in touched.values() if t.change == "removed"], laid) + _fields(g, touched, laid, added)


def _fields(g: RepoGraph, touched: dict[int, Touched], laid: dict[int, Laid], added: str) -> list[dict]:
    """Uses of fields whose line goes and whose name does not come back. Matched by name in files that mention the type."""
    out = []
    for t in [t for t in touched.values() if t.change == "body" and t.symbol.kind in TYPE_KINDS][:20]:
        here = laid[t.symbol.file_id]
        said = "\n".join(here.stored[n - 1] for n in sorted(t.lines & here.gone))
        lost = [f["name"] for f in [*(t.symbol.meta or {}).get("fields", []), *(t.symbol.meta or {}).get("attrs", [])] if f.get("name") and _word(f["name"], said) and not _word(f["name"], added)]
        for use in signature.uses(g, t.symbol, lost[:20])[0] if lost else []:
            for u in use["used_by"][:10]:
                f = g.file(u["path"])
                if f.id in laid and u["line"] in laid[f.id].lines:
                    continue
                out.append({"path": u["path"], "line": u["line"], "text": f"This seems to use the field {use['name']} of {t.symbol.name}, which the diff removes.", "code": u["text"], "symbol": g.ref(t.symbol), "caller": {}, "test": u["test"], "kind": "removed field", "certainty": u["certainty"]})
    return out


def _new_line(here: Laid, s: Symbol) -> int:
    """Where the head of a function stands after the change."""
    line = s.name_line or s.start_line
    if here.applied is None:
        return line
    at = here.applied.number[line]
    if line in here.gone:  # the head itself was rewritten: the new line with the name, close by
        rx = re.compile(rf"(?<![\w$]){re.escape(s.name)}(?![\w$])")
        span = range(max(1, at - 15), min(len(here.applied.lines), at + 15) + 1)
        at = min((n for n in span if rx.search(here.applied.lines[n - 1])), key=lambda n: abs(n - at), default=at)
    return max(1, at)


def _unfit(g: RepoGraph, reader: Reader, changed: list[tuple[Touched, Fn | None]], laid: dict[int, Laid], limits: dict[str, None]) -> list[dict]:
    rows = {t.symbol.id: [e for e in reader.callers(t.symbol, 25) if e.kind in compare.CALLS] + compare.calls_in_tests(g, t.symbol) for t, _ in changed}
    reader.want((g.file_by_id(e.src_file_id), e.line) for x in rows.values() for e in x)
    out = []
    for t, fn in changed:
        old = reader.of(t.symbol)
        for caller, c, e, why in compare.broken_calls(reader, fn, rows[t.symbol.id]):
            if old is not None and compare.misfit(old, c):
                continue  # it did not fit before either, so the link or the reading of it is wrong
            here = laid.get(caller.file.id)
            if here is not None and here.lines & set(range(c["line"], c["end"] + 1)):
                limits["Calls that the diff changes too were not compared with the new signature."] = None
                continue
            out.append({"path": caller.file.path, "line": c["line"], "text": f"This call {why}.", "code": c["text"], "symbol": g.ref(t.symbol), "caller": g.ref(caller.symbol) if caller.symbol is not None else {}, "test": caller.file.is_test, "kind": "does not fit", "certainty": how_sure(e.confidence)})
    if reader.full:
        limits["Not every call of a changed function was checked."] = None
    return out


def _orphans(g: RepoGraph, gone: list[Touched], laid: dict[int, Laid]) -> list[dict]:
    """Uses of functions and types that the diff takes away, on lines that it leaves alone."""
    ids = {t.symbol.id: t.symbol for t in gone}
    inside = {i for i in ids}
    rows = [e for i in range(0, len(ids), 500) for e in g.edges(Relationship.dst_symbol_id.in_(list(ids)[i:i + 500]), Relationship.kind.in_(("calls", "renders", "references", "inherits", "implements", "publishes")), limit=600)]
    g.load(e.src_symbol_id for e in rows)
    g.load_files(e.src_file_id for e in rows)
    out, said = [], set()
    for e in rows:
        s, f = ids[e.dst_symbol_id], g.file_by_id(e.src_file_id)
        here = laid.get(f.id)
        if here is not None and e.line in here.lines or e.src_symbol_id in inside or (s.id, f.id, e.line) in said:
            continue
        said.add((s.id, f.id, e.line))
        out.append({"path": f.path, "line": e.line, "text": f"This uses {s.name}, which the diff removes.", "code": g.lines(f, e.line, e.line).strip()[:160], "symbol": g.ref(s), "caller": g.ref(g.symbol(e.src_symbol_id)) if e.src_symbol_id else {}, "test": f.is_test, "kind": "removed", "certainty": how_sure(e.confidence)})
    return out


# ---- the answer --------------------------------------------------------------------------------
def _answer(g: RepoGraph, rows: list[dict], touched: dict[int, Touched], laid: dict[int, Laid], left_behind: list[File], outside: list[dict], unknown: list[dict], calls: list[dict], limits: dict[str, None], cut: bool) -> dict:
    start = sorted(touched)
    reach = impact.of_many(g, start)
    if left_behind:
        ids = {f.id for f in left_behind}
        gone = g.arriving(ids, 300)[0]
        g.load_files(e.src_file_id for e in gone)
        for e in gone:
            here = laid.get(e.src_file_id)
            if e.kind == "imports" and not (here is not None and e.line in here.lines):
                f, home = g.file_by_id(e.src_file_id), g.file_by_id(e.dst_file_id)
                calls.append({"path": f.path, "line": e.line, "text": f"This imports {home.path}, which the diff {'renames' if any(r['path'] == home.path and r['change'] == 'renamed' for r in rows) else 'removes'}.", "code": g.lines(f, e.line, e.line).strip()[:160], "symbol": {}, "caller": {}, "test": f.is_test, "kind": "import", "certainty": how_sure(e.confidence)})
    addressed = {e.id for f in laid.values() for e in g.endpoints_of(file_id=f.file.id) if e.line in f.gone}
    for e in reach["endpoints"]:
        e["address_changes"] = e["id"] in addressed
        if e["address_changes"]:
            e["why"] = "The line that states this address is part of the change."
    affected = _flows(g, start)
    order = {"removed": 0, "signature": 1, "body": 2}
    shown = sorted(touched.values(), key=lambda t: (order[t.change], laid[t.symbol.file_id].file.path, t.symbol.start_line))
    symbols = [{"symbol": g.ref(t.symbol), "change": t.change, "lines": sorted(t.lines)[:50], "before": t.before, "after": t.after} for t in shown[:MAX_SHOWN]]
    calls.sort(key=lambda c: (c["test"], c["certainty"] != "verified", c["path"], c["line"]))
    tests = _tests(g, start, reach["levels"], {f.file.path for f in laid.values() if f.file.is_test})
    if any(r["moved"] for r in rows):
        limits["Some changes did not stand at the stated line. They were placed where the same lines occur once."] = None
    for note in g.notes(f.file.path for f in laid.values()):
        limits[note] = None
    limits[BLIND] = None
    risk = _risk(g, touched, reach, tests, calls, unknown, rows, affected)
    return {"supported": True, "reason": "", "version": g.v.number, "files": rows, "symbols": symbols, "outside": outside[:MAX_SHOWN], "flows": affected["shown"], "flows_total": affected["total"], "endpoints": reach["endpoints"], "tests": tests, "calls": calls[:MAX_SHOWN], "levels": reach["levels"],
            "unknown": unknown[:MAX_SHOWN], "risk": risk, "truncated": cut or reach["truncated"] or len(touched) > MAX_SHOWN or len(calls) > MAX_SHOWN or len(unknown) > MAX_SHOWN, "limits": list(limits)}


def _flows(g: RepoGraph, start: list[int]) -> dict:
    """Flows of the catalogue that pass through what changes, those that begin with it first."""
    c = flows.catalogue(g)
    at: dict[int, list[int]] = defaultdict(list)
    for i in start:
        for place, number in c.through.get(i, ()):
            at[place].append(number)
    chosen = sorted(at, key=lambda i: (min(at[i]) > 1, i))
    shown = flows.show(g, c, chosen[:60], detail=False)
    for f, i in zip(shown, chosen, strict=False):
        f["at"] = sorted(at[i])
    return {"shown": shown, "total": len(chosen)}


def _tests(g: RepoGraph, start: list[int], levels: list[dict], own: set[str]) -> list[dict]:
    """Test files worth running: those that the diff changes, those that call what changes, then those that reach it."""
    out: dict[str, dict] = {p: {"path": p, "how": "changed", "why": "The diff changes it.", "names": []} for p in sorted(own)}
    for t in impact.covering(g, start, 200):
        row = out.setdefault(t["path"], {"path": t["path"], "how": t["how"], "why": t["why"], "names": []})
        name = t["symbol"].get("name", "")
        if name and name not in row["names"] and len(row["names"]) < 10:
            row["names"].append(name)
    for x in levels:
        for i in x["items"]:
            if i["test"] and x["level"] != "uncertain":
                out.setdefault(i["path"], {"path": i["path"], "how": "indirect", "why": "Reaches it through other functions.", "names": []})
    rank = {"changed": 0, "direct": 1, "request": 2, "indirect": 3}
    return sorted(out.values(), key=lambda t: (rank[t["how"]], t["path"]))[:100]


def _risk(g: RepoGraph, touched: dict[int, Touched], reach: dict, tests: list[dict], calls: list[dict], unknown: list[dict], rows: list[dict], affected: dict) -> dict:
    reasons: list[str] = []
    score = 0.0
    if touched:
        base = impact._path_risk(reach["levels"], reach["endpoints"], [t["path"] for t in tests], reach["truncated"])
        score, reasons = base["score"], [r.replace("place outside uses it", "place uses what changes").replace("places outside use it", "places use what changes").replace("No use from outside was found.", "Nothing that uses it was found.") for r in base["reasons"]]
        users = sum(x["total"] for x in reach["levels"])
        if not users and not affected["total"] and any(g.weakly_resolved(g.file_by_id(t.symbol.file_id)) for t in touched.values()):
            score = max(score, 0.3)  # not knowing who uses it is a reason for care
    else:
        reasons.append("No function or type of the stored version is changed.")
    program = [c for c in calls if not c["test"]]
    if program:
        sure = any(c["certainty"] == "verified" for c in program)
        score = max(score, 0.8 if sure else 0.5)
        reasons.insert(0, f"{len(program)} place{'s' if len(program) != 1 else ''} in the program would no longer fit{'' if sure else ', as far as names tell'}.")
    elif calls:
        score = max(score, 0.4)
        reasons.insert(0, f"{len(calls)} place{'s' if len(calls) != 1 else ''} in tests would no longer fit.")
    if any(e["address_changes"] for e in reach["endpoints"]):
        score = max(score, 0.5)
        reasons.insert(0, "The line that states a web address changes, so whoever asks for it may have to follow.")
    out = impact._grade(score, reasons)
    if unknown:
        n = len(unknown)
        reasons.insert(0, f"{n} part{'s' if n != 1 else ''} of the diff could not be judged.")
        if out["level"] == "low" or not touched and not calls:
            out["level"] = NOT_KNOWN
    return out


__all__ = ["of_diff"]
