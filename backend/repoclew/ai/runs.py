"""How code runs, told as steps: from the functions a piece of code calls, the conditions on the way, and how it ends."""

from __future__ import annotations

import re

from ..intel.model import FUNCTION_KINDS
from ..models import Symbol
from ..services import analysis_jobs
from ..services.isolated import Busy
from . import statements
from .addresses import address, requested
from .compose import Answer, code, join, plain, prose
from .traverse import access

LAST = "This order is read from the source; nothing was run. Conditions can make it skip steps."
MAX_STEPS = 14
_CAUGHT = re.compile(r"^(?:except|catch|rescue)\s*\(?\s*(?:final\s+)?([\w.:\\]+(?:\s*[|,]\s*[\w.:\\]+)*)")


def follow(a: Answer, s: Symbol, depth: int, limit: int) -> dict:
    """The execution flow from a symbol. When the server was too busy to read the conditions, the question has to be asked again:
    a poorer answer that looks complete would be worse than none."""
    flow = a.g.flow(s, depth=depth, limit=limit)
    if any("server is busy" in x for x in flow["limits"]):
        raise Busy("The conditions could not be worked out.")
    return flow


def when(conditions: list[dict]) -> str:
    """" (only if …)" for the conditions of a step, or nothing."""
    said = []
    for c in [c for c in conditions if not re.match(r"\s*(?:for|while|foreach|loop)\b", c["text"])][-2:]:
        t = re.sub(r"\s+", " ", c["text"]).strip()
        m = _CAUGHT.match(t)
        if c.get("kind") == "exception" or m:
            said.append(f"{code(m[1].rstrip(':'))} occurs" if m and m[1] not in ("Exception", "error", "e", "err") else "an error occurs")
        elif len(t) <= 70:
            said.append(code(t, 80))
        else:
            said.append(f"the condition on line {c['line']} holds")
    return f" (only if {join(list(dict.fromkeys(said)))})" if said else ""


def _worth_telling(n: dict) -> bool:
    if n["via"] == "queries":
        return True
    if n["symbol"]["kind"] == "variable":
        return False
    return n["provenance"] != "passed as a value" or bool(n["label"]) and "injection" in n["label"]


def step(a: Answer, n: dict, by: dict | None = None, root: str = "") -> str:
    """One step of a flow as a sentence. ``by`` is the function that takes it, when that is not the one asked about."""
    who = f"{code(by['name'])} " if by else f"{code(root)} " if root else "It "
    s = a.g.symbol(n["symbol"]["id"])
    said = a.sym(n["symbol"])
    if "injection" in n["label"] or "injection" in n["provenance"]:
        return f"Before {code(by['name']) if by else 'it'} runs, the framework runs {said}{a.which(s)}."
    guess = "" if n["certainty"] == "verified" or n["via"] in ("queries", "requests", "publishes") else ", as far as the source shows"
    if n["via"] == "queries":
        how = who + {"reads": "reads", "writes": "writes"}.get(_access(a, n), "works with")
        return f"{how} {said} in the database."
    if n["via"] == "requests":
        ep = n["endpoint"]
        what = f"{address(ep)}" if ep else "a web request"
        return f"{who}sends {what}, which {said} answers{_told(a, s)}."
    if n["via"] == "publishes":
        return f"Later, not at this moment: {said}{a.which(s)}."
    if n["via"] == "renders":
        return f"{who}shows {said}{a.which(s)}{when(n['conditions'])}."
    if s.kind not in FUNCTION_KINDS:
        return f"{who}creates {said}{a.which(s)}{when(n['conditions'])}{guess}."
    each = ", once for each item" if n["repeats"] else ""
    return f"{who}calls {said}{a.which(s)}{each}{when(n['conditions'])}{guess}."


def _access(a: Answer, n: dict) -> str:
    from ..models import Relationship

    f = a.g.file(n["at"])
    rows = a.g.edges(Relationship.src_file_id == f.id, Relationship.line == n["line"], Relationship.kind == "queries", Relationship.dst_symbol_id == n["symbol"]["id"], limit=1)
    return access(a.g, rows[0]) if rows else ""


def _told(a: Answer, s: Symbol) -> str:
    return a.which(s).replace(", which ", ": it ", 1)


def walk(a: Answer, flow: dict, depth: int, most: int = MAX_STEPS, told: set[int] | None = None) -> list[str]:
    """The steps of a flow in the order of the source, each function once.

    When there are more than fit, the calls of the function itself come first, then those one level further down:
    the inside of the first call must not push out what happens after it. ``flow["untold"]`` says how many were left out.
    """
    seen = {flow["root"]["symbol"]["id"]} | (told or set())
    levels: list[list[dict]] = []
    chosen: set[int] = set()  # by identity: the same function can stand at several places

    def gather(n: dict, level: int) -> None:
        for c in n["children"]:
            sid = c["symbol"]["id"]
            if (sid in seen and c["via"] != "queries") or not _worth_telling(c):
                continue
            seen.add(sid)
            while len(levels) < level:
                levels.append([])
            levels[level - 1].append(c)
            if level < depth and not _utility(c):
                gather(c, level if c["via"] == "requests" else level + 1)

    gather(flow["root"], 1)
    left = most
    for at, row in enumerate(levels):
        if at and len(row) > left:  # what touches the outside or goes on says more than a small helper
            row = sorted(row, key=lambda c: (c["via"] not in ("queries", "requests", "publishes"), not c["children"], not c["symbol"].get("summary")))
        chosen |= {id(c) for c in row[:max(0, left)]}
        left -= len(row)
    flow["untold"] = max(0, -left)
    rows: list[str] = []
    nested = [False]

    def visit(n: dict, level: int) -> None:
        for c in n["children"]:
            if id(c) not in chosen:
                continue
            again = flow["root"]["symbol"]["name"] if level == 1 and nested[0] else ""
            rows.append(step(a, c, n["symbol"] if level > 1 else None, again))
            nested[0] = level > 1
            if level < depth and not _utility(c):
                visit(c, level if c["via"] == "requests" else level + 1)

    visit(flow["root"], 1)
    return rows


def _utility(n: dict) -> bool:
    return n["provenance"] == "passed as a value" and not n["children"]


def before(a: Answer, flow: dict) -> list[str]:
    """What leads to the start of a flow, from the user's action or the program's start."""
    rows = []
    up = flow["upstream"]
    shown = [u for u in up if u["symbol"]]
    first = next((i for i, u in enumerate(shown) if u["provenance"].startswith("event handler")), 0)
    names = [*(u["symbol"] for u in shown[1:]), flow["root"]["symbol"]]
    for u, target in list(zip(shown, names, strict=False))[first:]:
        who, whom = a.sym(u["symbol"]), a.sym(target)
        if u["provenance"].startswith("event handler"):
            rows.append(f"In {who}, the {code(u['label'] or 'event')} event runs {whom}.")
        elif u["kind"] == "requests":
            rows.append(f"{who} sends {requested(a.g, u['label'], target['id'])}, which {whom} answers.")
        elif u["kind"] == "renders":
            rows.append(f"{who} shows {whom}.")
        elif u["kind"] == "publishes":
            rows.append(f"{who} hands the work to {whom}, to run later.")
        else:
            rows.append(f"{who} calls {whom}{a.which(a.g.symbol(target['id']))}.")
    return rows


def ending(a: Answer, flow: dict) -> str:
    """How a handler can answer, and which errors can leave it."""
    root = flow["root"]["symbol"]
    out = []
    good = [r for r in flow["response"] if r["kind"] in ("returned", "sent")]
    bad = [r for r in flow["response"] if r["kind"] in ("error", "stopped")]
    if good:
        t = re.sub(r"^Returns ", "", good[-1]["text"])
        out.append(f"It answers with {code(t, 90)} {a.at(root['path'], good[-1]['line'], root['name'])}.")
    for r in bad[:3]:
        what = f"status {code(r['status'])}" if r["status"] else code(r["text"], 80)
        out.append(f"It stops with {what}{when([w | {'kind': ''} for w in r['when']]) or ' in one case'} {a.at(root['path'], r['line'], root['name'])}.")
    return " ".join(out)


def guards(a: Answer, flow: dict) -> list[str]:
    rows = []
    for x in flow["guards"]:
        if any(x["symbol"] and x["symbol"].get("id") == c["symbol"]["id"] for c in flow["root"]["children"] if "injection" in f"{c['label']} {c['provenance']}"):
            continue  # told where the handler asks for it
        who = a.sym(x["symbol"]) if x["symbol"] else f"{code(x['name'])} {a.at(x['path'], x['line'])}"
        if "asked for as a parameter" in x["how"].lower():
            continue  # told where the handler asks for it
        doc = a.which(a.g.symbol(x["symbol"]["id"])) if x["symbol"] else ""
        rows.append((who, doc))
    if len(rows) <= 3:
        return [f"Before it, the framework runs {who}{doc}." for who, doc in rows]
    names = list(dict.fromkeys(who for who, _ in rows))
    shown = names if len(names) <= 7 else [*names[:3], *names[-3:]]  # the ones next to the handler are the most particular
    said = join(shown) if len(shown) == len(names) else f"{', '.join(shown[:3])}, {len(names) - 6} more, {join(shown[3:])}"
    return [f"Before it, the framework runs {len(names)} functions, in this order: {said}."]


def inner_steps(a: Answer, s: Symbol, beginner: bool, most: int = 7) -> list[str]:
    """The statements of one function in words, for code that does its work itself instead of calling others."""
    f = a.g.file_by_id(s.file_id)
    ex = analysis_jobs.explain(a.g, f, s.start_line, s.end_line, "beginner" if beginner else "intermediate")
    if beginner:
        rows = [prose(plain(x)) for x in ex["execution"]]
        rows = [x if len(x) < 260 else x[:255].rsplit(" ", 1)[0] + " …" for x in rows]
        return rows if len(rows) <= most else [*rows[: most - 1], f"And {len(rows) - most + 1} more steps, up to line {s.end_line}."]
    told = statements.sentences(ex["lines"], most)
    rows = [prose(plain(x)) for x, _ in told]
    left = len(statements.tree(ex["lines"])) - len(rows)
    return [*rows, f"And {left} more step{'s' if left > 1 else ''}, up to line {s.end_line}."] if left > 0 else rows


def steps_of(a: Answer, s: Symbol, beginner: bool = False, depth: int = 1) -> tuple[list[str], dict | None]:
    """The best available account of what a function does in order: its calls when they are documented, else its statements."""
    if s.kind not in FUNCTION_KINDS:
        return [], None
    flow = follow(a, s, depth + 1, 40)
    mark = len(a.items)
    rows = walk(a, flow, depth)
    telling = sum(1 for r in rows if ", which " in r or ": it " in r or " (" in r and "only if" not in r or "database" in r)
    if len(rows) >= 2 and telling * 2 >= len(rows):
        return rows, flow
    a.forget(mark)
    inner = inner_steps(a, s, beginner)
    return inner if len(inner) > 1 or not rows else walk(a, flow, depth), flow


__all__ = ["LAST", "before", "ending", "follow", "guards", "inner_steps", "step", "steps_of", "walk", "when"]
