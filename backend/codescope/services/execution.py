"""What the source adds to an execution flow: under which conditions a step runs, what runs before a handler, what happens
later, which answers are possible, and what happens when the program starts. Nothing is executed, so nothing here is
confirmed by a run.
"""

from __future__ import annotations

import re

from sqlalchemy import select

from ..intel.flow_effects import effect_of
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import File, Symbol
from . import isolated
from .behaviour import Walk, guards_of, raises_of
from .graph import NotFound, RepoGraph, how_sure
from .reader import Fn, Reader

ESTABLISHED, POSSIBLE, FRAMEWORK = "established", "possible", "framework"
STATUS = re.compile(r"\b(?:status_code\s*=\s*|status\(|abort\(|HTTPException\((?!status_code)|HttpStatus\.|status=|sendStatus\(|AbortWithStatus\w*\(|http\.Status)(\w+)")
STOPS = re.compile(r"^(abort|halt|AbortWithStatus|AbortWithStatusJSON|AbortWithError)$")
BASIS = "Read from the source. Nothing was run, so this shows what can happen and not what did."


def enrich(g: RepoGraph, s: Symbol, flow: dict, seconds: float = 2.0) -> dict:
    """Add conditions, waiting, later work, guards, answers and errors to a flow."""
    flow |= {"guards": guards_of(g, s), "response": [], "raises": [], "limits": [BASIS]}
    reader = Reader(g, seconds, 50)
    nodes: list[dict] = []
    todo = [flow["root"]]
    while todo:
        n = todo.pop()
        nodes.append(n)
        n |= {"conditions": [], "repeats": False, "note": "", "waits": False, "later": n["via"] == "publishes", "state": _state(n)}
        todo += n["children"]
    parents = [n for n in nodes if n["children"] and n["symbol"]["kind"] in FUNCTION_KINDS]
    try:
        known = {n["symbol"]["id"]: g.symbol(n["symbol"]["id"]) for n in parents}
        reader.want(reader.place(x) for x in known.values())
        for n in parents:
            fn = reader.of(known[n["symbol"]["id"]])
            if fn is not None:
                _calls(reader, fn, n)
        if s.kind not in FUNCTION_KINDS:
            _methods(g, reader, s, flow["root"])
        root = reader.of(s) if s.kind in FUNCTION_KINDS else None
        if root is not None:
            if flow["root"]["endpoint"] or s.id in g.handlers():
                flow["response"] = answers(root)
            flow["raises"] = [r for r in raises_of(g, Walk(g, reader, [root], 3, 25))[0] if r["escapes"]][:20]
    except isolated.Busy:
        flow["limits"].append("The conditions on the way were not worked out, because the server is busy.")
    flow["limits"] += g.notes({n["symbol"]["path"] for n in nodes})
    for why in list(reader.why)[:2]:
        flow["limits"].append(why)
    if reader.full:
        flow["limits"].append("The conditions are worked out for the first functions only.")
    if any(n["state"] == FRAMEWORK for n in nodes) or flow["guards"]:
        flow["limits"].append("Steps marked “framework” are started by a framework or a queue. That they are connected can be seen; when and how often they run cannot.")
    return flow


def _methods(g: RepoGraph, reader: Reader, s: Symbol, n: dict) -> None:
    """The steps of a class are calls in its methods. Which method runs, and whether it does, is up to whoever uses the class."""
    methods = [m for m in g.members([s.id], 400) if m.kind in FUNCTION_KINDS]
    at = {c["line"]: next((m for m in methods if m.start_line <= c["line"] <= m.end_line), None) for c in n["children"]}
    reader.want(reader.place(m) for m in {m.id: m for m in at.values() if m is not None}.values())
    for child in n["children"]:
        m = at[child["line"]]
        if m is not None and (fn := reader.of(m)) is not None:
            _calls(reader, fn, {"children": [child]})
        if child["state"] == ESTABLISHED:
            child["state"] = POSSIBLE
        child["note"] = f"In the method {m.name}. It runs only when that method is called." if m is not None else "It runs only when the class is used."


def _state(n: dict) -> str:
    """How sure the step is: settled by the source, dependent on conditions or on a guess, or left to a framework."""
    if n["via"] in ("publishes", "handles", "guards", "requests") or "dependency injection" in f"{n['provenance']} {n['label']}" or n["provenance"].startswith("event handler"):
        return FRAMEWORK
    return ESTABLISHED if n["certainty"] == "verified" and n["provenance"] != "passed as a value" else POSSIBLE


def _calls(reader: Reader, fn: Fn, n: dict) -> None:
    """Carry over what the facts say about each call to the step that it leads to."""
    by_target: dict[int, list[dict]] = {}
    for i, found in reader.targets(fn).items():
        for _, d in found:
            by_target.setdefault(d.id, []).append(fn.calls[i])
    for child in n["children"]:
        calls = by_target.get(child["symbol"]["id"], [])
        if not calls:
            continue
        c = min(calls, key=lambda c: (not c["always"], len(c["if"])))  # one call without conditions is enough for the step to run
        child["conditions"] = [{"text": x["text"], "line": x["line"], "kind": x["kind"]} for x in c["if"] if x["kind"] != "loop"][-4:]
        child["repeats"] = any(x["kind"] == "loop" for x in c["if"])
        child["waits"], child["later"] = c["wait"], child["later"] or c["later"]
        if not child["conditions"] and not c["always"] and not child["later"]:
            child["note"] = "It is inside a function that is handed on, so whether it runs depends on who receives that." if c["nested"] else "Some ways through the function leave before this line or go around it."
        if child["state"] == ESTABLISHED and (child["conditions"] or not any(x["always"] for x in calls)):
            child["state"] = POSSIBLE


def answers(fn: Fn) -> list[dict]:
    """What a handler can answer: what it returns, sends, or stops with."""
    out = []
    returned = {r["line"] for r in fn.facts["returns"]} | {r["line"] for r in fn.facts["raises"]}
    for r in fn.facts["returns"]:
        if r["text"]:
            out.append({"text": f"Returns {r['text']}", "line": r["line"], "kind": "returned"} | _more(r["text"], r["if"]))
    for c in fn.calls:
        x = effect_of(fn.file.language, c["callee"], any(a["index"] >= 0 for a in c["args"]), c["lib"])
        if c["live"] and c["line"] not in returned and (STOPS.match(c["name"]) or x is not None and x.kind == "response" and c["name"] != "cookie"):
            out.append({"text": c["text"], "line": c["line"], "kind": "stopped" if STOPS.match(c["name"]) else "sent"} | _more(c["text"], c["if"]))
            if c["nested"]:  # conditions inside a callback are not worked out, so nothing is claimed about them
                out[-1] |= {"certainty": "inferred", "when": [*out[-1]["when"], {"text": "the function written around this line is called, and gets this far", "line": c["line"]}]}
    for r in fn.facts["raises"]:
        if not r["caught"]:
            out.append({"text": r["text"], "line": r["line"], "kind": "error"} | _more(r["text"], r["if"]))
    return sorted(out, key=lambda x: x["line"])[:20]


def _more(said: str, conditions: list[dict]) -> dict:
    m = STATUS.search(said)
    return {"path": "", "status": m[1] if m else "", "when": [{"text": c["text"], "line": c["line"]} for c in conditions if c["kind"] != "loop"][-3:], "certainty": "verified"}


# ---- the start of the program --------------------------------------------------------
STARTUP = re.compile(r"on_event\(\s*[\"'](startup|shutdown)|lifespan|@PostConstruct|@EventListener\(ApplicationReadyEvent|ApplicationRunner|CommandLineRunner|before_first_request|on_startup|AppConfig")
SETTING_UP = re.compile(r"^(include_router|register_blueprint|add_middleware|use|mount|route|add_url_rule|listen|run|serve|ListenAndServe\w*|Run|SetupRouter|init_app|createServer|createRoot|render|connect|migrate|create_all|configure|UseRouting|UseEndpoints|Map\w+|AddScoped|AddSingleton)$")


def lifecycle(g: RepoGraph) -> dict:
    """What happens when the application starts, from its entry points and the hooks that a framework calls."""
    ready = g.v.overview.get("lifecycle")
    limits = [BASIS]
    starts = []
    if ready:
        found = _targets(g, [y["target"] for x in ready for y in x["steps"] if y.get("target")])
        starts = [{"title": x["title"], "file": x.get("file", ""), "kind": x.get("kind", ""), "steps": [{"text": y["text"], "path": y["path"], "line": y["line"], "stage": y.get("stage", ""), "symbol": found.get(_place(y["target"]), {}) if y.get("target") else {}, "certainty": y["certainty"], "when": y.get("when", ""), "ordered": y.get("ordered", True)} for y in x["steps"]], "ordered": x.get("ordered", True)} for x in ready]
        starts = [x for x in starts if x["steps"]]
        if starts:
            limits.append("Conditions around a step are shown. A return before a step is not detected, so a step can be left out for that reason.")
        if any(not x["ordered"] or any(not y["ordered"] for y in x["steps"]) for x in starts):
            limits.append("The order of some steps cannot be read from the source.")
    if not starts:
        starts, more = _from_entries(g)
        limits += more
    if not starts:
        limits.append("No place where a program starts was recognised. That is usual for a library, which runs when other code calls it.")
    return {"starts": starts, "limits": limits}


def _place(target: dict) -> tuple[str, str, int]:
    return target["path"], target["name"], target["line"]


def _targets(g: RepoGraph, targets: list[dict]) -> dict[tuple[str, str, int], dict]:
    """Symbol references for the places that the overview names, which was built before symbols had ids."""
    want = {_place(t) for t in targets}
    out = {}
    for s in (s for found in g.named({name for _, name, _ in want}).values() for s in found):
        g.load_files([s.file_id])
        key = (g.file_by_id(s.file_id).path, s.name, s.name_line or s.start_line)
        if key in want:
            out[key] = g.ref(s)
    return out


def _from_entries(g: RepoGraph) -> tuple[list[dict], list[str]]:
    reader, out, more = Reader(g, 3.0, 40), [], []
    entries = [e for e in g.v.overview.get("entry_points", []) if not re.search(r"programs import|projects load|other code gets", e.get("why", ""))]
    entries = [e for e in entries if not is_secondary(e["file"])][:8] or entries[:4]
    for e in entries:
        try:
            f = g.file(e["file"])
        except NotFound:
            continue
        steps: list[dict] = []
        if e.get("why") and not e.get("symbol"):
            steps.append({"text": e["why"], "path": f.path, "line": e["line"], "symbol": {}, "certainty": "verified"})
        top = reader.at(f, 0)
        if top is not None and top.facts["module"]:
            steps = sorted([*steps, *_steps(g, reader, top)], key=lambda x: x["line"])
        if e.get("symbol"):
            s = next(iter(g.symbols_in(f, Symbol.name == e["symbol"], limit=1)), None)
            if s is not None and s.kind in FUNCTION_KINDS:
                steps.append({"text": f"{s.name} runs. {g.ref(s)['summary']}".strip(), "path": f.path, "line": s.start_line, "symbol": g.ref(s), "certainty": "verified"})
                fn = reader.of(s)
                if fn is not None:
                    steps += _steps(g, reader, fn)
        steps += _hooks(g, f)
        if steps:
            out.append({"title": e["file"] + (f": {e['why']}" if e.get("why") else ""), "steps": steps[:40]})
    if reader.full:
        more.append("Not every start was read.")
    return out, more


def _steps(g: RepoGraph, reader: Reader, fn: Fn) -> list[dict]:
    """The calls of a start-up function in the order of the source."""
    out = []
    targets = reader.targets(fn)
    for i, c in sorted(enumerate(fn.calls), key=lambda x: (x[1]["line"], x[0])):
        if c["nested"] or not c["live"] or any(o is not c and o["line"] == c["line"] and o["callee"] != c["callee"] and o["text"].startswith(c["text"]) for o in fn.calls):
            continue
        found = [(e, s) for e, s in targets.get(i, []) if e.kind in ("calls", "renders")]
        x = effect_of(fn.file.language, c["callee"], bool(c["args"]), c["lib"])
        if found:
            e, s = found[0]
            text = f"Creates {s.name}" if c["new"] or s.kind not in FUNCTION_KINDS else f"Calls {s.name}"
            ref = g.ref(s)
            text += f": {ref['summary']}" if ref["summary"] else ""
            sure = e.confidence
        elif SETTING_UP.match(c["name"]):
            text, ref, sure = f"Sets up: {c['text']}", {}, 0.95
        elif x is not None and x.kind in ("database", "network", "file", "process"):
            text, ref, sure = f"{x.text}: {c['text']}", {}, 0.95 if x.sure else 0.8
        else:
            continue
        when = [y["text"] for y in c["if"] if y["kind"] != "loop" and "__name__" not in y["text"]]
        out.append({"text": text + (f" (only if {' and '.join(when[-2:])})" if when else ""), "path": fn.file.path, "line": c["line"], "symbol": ref, "certainty": how_sure(sure)})
    return out[:30]


def _hooks(g: RepoGraph, f: File) -> list[dict]:
    """Functions that a framework calls when the application starts or stops."""
    out = []
    folder = f.path.rpartition("/")[0]
    rows = g.db.execute(select(Symbol.id, Symbol.meta).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind.in_(FUNCTION_KINDS), File.is_test.is_(False), File.path >= folder, File.path < (folder + "0" if folder else "\uffff")).limit(5000))
    ids = [(i, " ".join(map(str, meta.get("decorators", [])))) for i, meta in rows if meta and meta.get("decorators")]
    for i, said in ids:
        if m := STARTUP.search(said):
            s = g.symbol(i)
            when = "stops" if m[1] == "shutdown" else "starts"
            out.append({"text": f"The framework runs {s.name} when the application {when}. {g.ref(s)['summary']}".strip(), "path": g.file_by_id(s.file_id).path, "line": s.name_line or s.start_line, "symbol": g.ref(s), "certainty": "verified"})
    return out[:10]


__all__ = ["answers", "enrich", "lifecycle"]
