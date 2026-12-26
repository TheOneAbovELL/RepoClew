"""Analysis of repository code during a request, always in a process that can be killed.

Everything a request wants parsed goes through ``explain``, ``explain_all``, ``control_flow``,
``data_flow`` or ``arguments``. A file that is too slow gives an answer in the usual shape that says
so, and is remembered, so asking again costs nothing. ``Busy`` is passed on: the API answers 429.

The functions in the first part run in the other process, which imports this module.
Keep its imports to ``codescope.intel`` and the standard library.
"""

from __future__ import annotations

import copy
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from typing import Any

from ..intel import ENGINE_VERSION, components, fields, flow, flow_facts, navigate
from ..intel.explain import explain_selection
from ..intel.parsing import parse_tree
from . import isolated

log = logging.getLogger("codescope.analysis")


# ---- run in the other process -------------------------------------------------------
def run_explain(items: list[tuple], sources: list[bytes]) -> list[dict]:
    """Explain several ranges. One that raises gives {"failed": why} and does not spoil the others."""
    out: list[dict] = []
    for language, source, start, end, level, purposes in items:
        try:
            out.append(explain_selection(language, sources[source], start, end, level, lambda name, p=purposes: p.get(name, "")))
        except Exception as exc:
            out.append({"failed": f"{type(exc).__name__}: {exc}"[:200]})
    return out


def run_control_flow(language: str, source: bytes, line: int) -> dict:
    return flow.control_flow(*components.unwrap(language, source), line)


def run_data_flow(language: str, source: bytes, line: int, name: str) -> dict:
    return flow.data_flow(*components.unwrap(language, source), line, name)


def run_arguments(calls: list[tuple], sources: list[bytes]) -> list[list[str]]:
    return [flow.arguments_at(*components.unwrap(language, sources[source]), line, names, index, parameter) for language, source, line, names, index, parameter in calls]


def run_name_at(language: str, source: bytes, line: int, name: str, column: int) -> dict:
    return navigate.name_at(*components.unwrap(language, source), line, name, column)


def run_uses(items: list[tuple], name: str, seconds: float) -> list[list[dict] | None]:
    return navigate.uses_of_name(items, name, seconds)


def run_facts(items: list[tuple], sources: list[bytes], seconds: float) -> list[dict | None]:
    """Facts about functions, given as (language, source, line). None for those that the time did not allow."""
    out: list[dict | None] = [None] * len(items)
    roots: dict[int, Any] = {}
    stop = time.monotonic() + seconds
    for i in sorted(range(len(items)), key=lambda i: items[i][1]):  # one syntax tree in memory at a time
        language, source, line = items[i]
        if time.monotonic() > stop:
            break
        if source not in roots:
            tree = parse_tree(language, sources[source])
            roots = {source: tree.root_node if tree is not None else None}
        try:
            out[i] = flow_facts.function_facts(*components.unwrap(language, sources[source]), line, roots[source])
        except Exception as exc:
            out[i] = {"reason": f"{type(exc).__name__}: {exc}"[:200], "failed": True}
    return out


def run_fields(items: list[tuple], sources: list[bytes]) -> list[dict | None]:
    """Fields of answers and requests: (what, language, source, line, whether what is returned is the answer; for a callback, its text; for a request, its method)."""
    out: list[dict | None] = [None] * len(items)
    roots: dict[int, Any] = {}
    for i in sorted(range(len(items)), key=lambda i: items[i][2]):
        what, language, source, line, returned = items[i]
        if source not in roots:
            tree = parse_tree(language, sources[source])
            roots = {source: tree.root_node if tree is not None else None}
        if roots[source] is None:
            continue
        language, text = components.unwrap(language, sources[source])
        try:
            if what == "answers":
                out[i] = fields.answers(language, text, line, returned, roots[source])
            elif what == "callback":
                out[i] = fields.callback(language, text, line, returned, roots[source])
            elif what == "received":
                out[i] = fields.received(language, text, line, roots[source])
            else:
                out[i] = fields.sent(language, text, line, returned, roots[source])
        except (RecursionError, AttributeError, IndexError, ValueError):
            out[i] = None
    return out


# ---- results and failures that are remembered -------------------------------------------
SECONDS = 5.0
BATCH_SECONDS = 8.0
FORGET_AFTER = 600  # a busy machine can make ordinary code look slow, so a verdict is not for ever
REST = 300  # seconds that a complete file is left alone, once several different parts of it have failed
STRIKES = 3
TOO_SLOW = "Analysing this file took too long and was stopped, so only what the index already holds is shown."
STOPPED = "The analysis of this file ended unexpectedly, so only what the index already holds is shown."
NOT_STARTED = "The analysis process could not be started, so only what the index already holds is shown."
NOT_READ = "This file was not analysed when the repository was imported, so only its text is available."


class Bounded:
    """A small thread-safe store that drops the oldest entries, and entries older than ``ttl`` seconds."""

    def __init__(self, size: int, ttl: float | None = None):
        self.size, self.ttl = size, ttl
        self._items: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> Any:
        with self._lock:
            hit = self._items.get(key)
            if hit is None:
                return None
            if self.ttl is not None and time.monotonic() - hit[0] > self.ttl:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return hit[1]

    def put(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self._items[key] = (time.monotonic(), value)
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


_results = Bounded(400)
_facts = Bounded(600)
_slow = Bounded(5000, FORGET_AFTER)  # one kind of analysis of one range, for one owner and version
_strikes = Bounded(2000, REST)  # (owner, version, file) -> the different parts that failed lately


def forget() -> None:
    """Drop everything that was remembered."""
    _results.clear()
    _facts.clear()
    _slow.clear()
    _strikes.clear()


def _mark(g, f, part: tuple) -> tuple:  # noqa: ANN001
    """What a failure is remembered against. The owner is part of it: nobody else is refused because of it."""
    return (g.repo.project.owner_id, g.v.id, f.path, *part, ENGINE_VERSION)


def refusal(g, f, part: tuple | None = None) -> str:  # noqa: ANN001
    """Why a file, or one part of it, must not be analysed now. An empty string when it may be."""
    if not f.analysable:
        return NOT_READ
    failed = _strikes.get(_mark(g, f, ())) or {}
    now = time.monotonic()
    if sum(now - at < REST for at in failed.values()) >= STRIKES:
        return TOO_SLOW
    return (_slow.get(_mark(g, f, part)) or "") if part else ""


def _failed(g, f, part: tuple, why: str) -> None:  # noqa: ANN001
    _slow.put(_mark(g, f, part), why)
    key = _mark(g, f, ())
    _strikes.put(key, {**(_strikes.get(key) or {}), part: time.monotonic()})


_working: dict[str, int] = {}
_turn = threading.Condition()
PER_PERSON = 2  # of the three processes, so that one account cannot hold all of them


@contextmanager
def _share(owner: str) -> Iterator[None]:
    """Wait shortly for a turn. A page that asks for several analyses at once gets them one after another."""
    with _turn:
        if not _turn.wait_for(lambda: _working.get(owner, 0) < PER_PERSON, timeout=SECONDS):
            raise isolated.Busy("Your earlier requests are still being worked on.")
        _working[owner] = _working.get(owner, 0) + 1
    try:
        yield
    finally:
        with _turn:
            _working[owner] -= 1
            if not _working[owner]:
                del _working[owner]
            _turn.notify_all()


def _run(g, files: list, part: tuple | None, fn: Callable, *args: Any, seconds: float) -> tuple[Any, str]:  # noqa: ANN001
    """(result, "") or (None, the reason).

    ``part`` names the analysis when it is a single one. A batch has none: it cannot be told which of its
    parts was at fault, so only the same batch is refused afterwards, and its parts are tried alone.
    """
    batch = (g.repo.project.owner_id, g.v.id, "batch", fn.__name__, hashlib.sha256(repr((args[0], [f.path for f in files])).encode()).hexdigest()) if part is None else None
    if batch and (known := _slow.get(batch)):
        return None, known
    try:
        with _share(g.repo.project.owner_id):
            return isolated.interactive(fn, *args, seconds=seconds), ""
    except isolated.TooSlow:
        why = TOO_SLOW
    except isolated.Died:
        why = STOPPED
    except isolated.Failed as exc:
        log.error("Analysis failed in %s for %s: %s", fn.__name__, files[0].language, exc)
        why = STOPPED
    except isolated.CannotStart:
        log.error("No analysis process could be started")
        return None, NOT_STARTED
    if part is None:
        _slow.put(batch, why)
    else:
        _failed(g, files[0], part, why)
    return None, why


def _remembered(g, f, part: tuple, fn: Callable, *args: Any) -> tuple[Any, str]:  # noqa: ANN001
    key = (g.v.id, f.path, *part, ENGINE_VERSION)
    hit = _results.get(key)
    if hit is not None:
        return copy.deepcopy(hit), ""
    if why := refusal(g, f, part):
        return None, why
    out, why = _run(g, [f], part, fn, *args, seconds=SECONDS)
    if out is not None:
        _results.put(key, out)
        out = copy.deepcopy(out)
    return out, why


# ---- what requests call --------------------------------------------------------------------
def explain_all(g, wanted: list[tuple], seconds: float = BATCH_SECONDS) -> list[dict]:  # noqa: ANN001
    """Explain (file, start, end, level) ranges with one call and one deadline. Every answer has the usual shape."""
    out: list[dict | None] = [None] * len(wanted)
    todo: list[int] = []
    for i, (f, start, end, level) in enumerate(wanted):
        hit = _results.get((g.v.id, f.path, start, end, level, ENGINE_VERSION))
        if hit is not None:
            out[i] = copy.deepcopy(hit)
        elif why := refusal(g, f, ("explain", start, end)):
            out[i] = from_index(g, f, start, end, level, why)
        else:
            todo.append(i)
    todo.sort(key=lambda i: wanted[i][0].path)  # halves then separate files before parts of one file
    if todo:
        _explain_group(g, wanted, todo, out, time.monotonic() + seconds, seconds if len(todo) == 1 else seconds * 0.4)
    return [x for x in out if x is not None]


def _explain_group(g, wanted: list[tuple], todo: list[int], out: list[dict | None], stop: float, seconds: float) -> None:  # noqa: ANN001
    """Explain these ranges with one call. If that fails, try halves in the time that is left, so that one bad part spoils only itself."""
    files = list({wanted[i][0].path: wanted[i][0] for i in todo}.values())
    single = ("explain", *wanted[todo[0]][1:3]) if len(todo) == 1 else None
    found, why = None, TOO_SLOW
    if time.monotonic() < stop:
        place = {f.path: n for n, f in enumerate(files)}
        items = [(f.language, place[f.path], start, end, level, g.purposes(f)) for f, start, end, level in (wanted[i] for i in todo)]
        found, why = _run(g, files, single, run_explain, items, [g.source(f) for f in files], seconds=seconds)
        if found is None and single is None and why != NOT_STARTED:
            for half in (todo[:len(todo) // 2], todo[len(todo) // 2:]):
                _explain_group(g, wanted, half, out, stop, max(0.3, (stop - time.monotonic()) * 0.4))
            return
    for n, i in enumerate(todo):
        f, start, end, level = wanted[i]
        one = found[n] if found is not None else None
        if one is not None and "failed" in one:
            log.error("Explaining %s lines failed: %s", f.language, one["failed"])
            one = None
        if one is None:
            out[i] = from_index(g, f, start, end, level, why or STOPPED)
        else:
            _results.put((g.v.id, f.path, start, end, level, ENGINE_VERSION), one)
            out[i] = copy.deepcopy(one)


def explain(g, f, start: int, end: int, level: str) -> dict:  # noqa: ANN001
    return explain_all(g, [(f, start, end, level)], SECONDS)[0]


def from_index(g, f, start: int, end: int, level: str, why: str) -> dict:  # noqa: ANN001
    """An explanation without parsing: the names and descriptions that were stored at import."""
    last = max(1, f.lines)
    start = max(1, min(start, last))
    end = max(start, min(end, last))
    around = g.enclosing(f, start, end)[:1] if f.parsed else []
    known = g.context(f.path, start, end)["inside"] if f.parsed else []
    inside = [g.symbol(x["id"]) for x in known if x["kind"] != "selector"][:14]
    s = next((x for x in [*inside, *around] if (x.start_line, x.end_line) == (start, end)), None) or (around[0] if around else None)
    text = f"{g.ref(s)['summary'] or f'This is part of {s.name}.'}" if s is not None else f.summary or "No description is available for these lines."
    where = f"Line {start}" if start == end else f"Lines {start}–{end}"
    return {"start": start, "end": end, "level": level, "title": f"{s.kind.capitalize()} {s.name}" if s is not None and (s.start_line, s.end_line) == (start, end) else where, "simple": text, "purpose": s.summary if s is not None else "", "lines": [],
            "concepts": [], "inputs": [{"name": p, "text": "Passed in by the caller"} for p in s.params] if s is not None and (s.start_line, s.end_line) == (start, end) else [], "outputs": [], "effects": [],
            "execution": [f"{x.name}: {x.summary}" for x in inside if x is not s and x.summary], "edge_cases": [], "example": "", "complexity": "", "limits": [why]}


def control_flow(g, f, line: int) -> dict:  # noqa: ANN001
    out, why = _remembered(g, f, ("control", line, line), run_control_flow, f.language, g.source(f), line)
    return out or {"supported": False, "reason": why, "complexity": 0, "truncated": False, "notes": [], "nodes": [], "edges": [], "function": None}


def data_flow(g, f, line: int, name: str) -> dict:  # noqa: ANN001
    out, why = _remembered(g, f, ("data", line, line, name), run_data_flow, f.language, g.source(f), line, name)
    return out or {"supported": False, "reason": why, "name": name, "notes": [], "definitions": [], "uses": [], "links": [], "names": [], "function": None, "arguments": [], "parameter": None}


def name_at(g, f, line: int, name: str, column: int = 0) -> dict:  # noqa: ANN001
    """What a name on a line stands for inside its own function. ``known`` is false when that could not be worked out."""
    unknown = {"known": False, "places": []}
    if f.language not in flow.SUPPORTED and f.language not in components.LANGUAGES:
        return unknown
    try:
        out, _ = _remembered(g, f, ("name", line, line, name, column), run_name_at, f.language, g.source(f), line, name, column)
    except isolated.Busy:  # the index still has an answer, only a less certain one
        return unknown
    return out or unknown


def uses_of_name(g, files: list, name: str, seconds: float) -> list[list[dict] | None]:  # noqa: ANN001
    """Lines of each file that contain a name in code. None for files that could not be looked at closely."""
    out: list[list[dict] | None] = []
    stop, i = time.monotonic() + seconds, 0
    while i < len(files):
        part, size = [], 0
        while i < len(files) and len(part) < 60 and size < 2_000_000:
            part.append(files[i])
            size += files[i].size
            i += 1
        left = stop - time.monotonic()
        found = None
        if left > 0.05:
            found, _ = _run(g, part, None, run_uses, [(f.language, g.source(f)) for f in part], name, left, seconds=left + 1.0)
        out += found if found is not None else [None] * len(part)
    return out


def facts(g, wanted: list[tuple], seconds: float = 2.0) -> list[dict]:  # noqa: ANN001
    """Facts about the functions around (file, line) places, with one call. The answers are shared: do not change them.

    One that cannot be had is ``{"reason": why}``. When a batch hangs, its files are tried in halves once.
    """
    out: list[dict | None] = [None] * len(wanted)
    todo: dict[tuple, list[int]] = {}
    for i, (f, line) in enumerate(wanted):
        key = (g.v.id, f.path, line, ENGINE_VERSION)
        if (hit := _facts.get(key)) is not None:
            out[i] = hit
        elif why := refusal(g, f, ("facts", line, line)):
            out[i] = {"reason": why}
        else:
            todo.setdefault(key, []).append(i)

    def ask(keys: list[tuple], limit: float, again: bool) -> None:
        places = {k: wanted[todo[k][0]] for k in keys}
        files = list({f.path: f for f, _ in places.values()}.values())
        at = {f.path: n for n, f in enumerate(files)}
        part = ("facts", keys[0][2], keys[0][2]) if len(keys) == 1 else None
        found, why = _run(g, files, part, run_facts, [(f.language, at[f.path], line) for f, line in places.values()], [g.source(f) for f in files], limit, seconds=limit + 1.5)
        if found is None and len(keys) > 1 and again and why != NOT_STARTED:
            for half in (keys[:len(keys) // 2], keys[len(keys) // 2:]):
                ask(half, limit / 2, False)
            return
        for n, k in enumerate(keys):
            one = found[n] if found is not None else {"reason": why}
            if one is None:
                one = {"reason": "There was no time left for this function.", "skipped": True}
            elif one.get("failed"):
                log.error("Facts about %s lines failed: %s", places[k][0].language, one["reason"])
                one = {"reason": STOPPED}
            if found is not None and "skipped" not in one:
                _facts.put(k, one)
            for i in todo[k]:
                out[i] = one

    if todo:
        ask(sorted(todo, key=lambda k: k[1]), seconds, True)
    return [x or {"reason": STOPPED} for x in out]


def field_shapes(g, wanted: list[tuple], seconds: float = 2.5) -> list[dict | None]:  # noqa: ANN001
    """What handlers answer and read, and what requests are sent with: (what, file, line, returned). None where it cannot be had."""
    out: list[dict | None] = [None] * len(wanted)
    todo = []
    for i, (what, f, line, returned) in enumerate(wanted):
        hit = _results.get((g.v.id, f.path, "fields", what, line, returned, ENGINE_VERSION))
        if hit is not None:
            out[i] = copy.deepcopy(hit)
        elif (f.language in fields.LANGUAGES or f.language in components.LANGUAGES) and not refusal(g, f):
            todo.append(i)
    if todo:
        files = list({wanted[i][1].path: wanted[i][1] for i in todo}.values())
        place = {f.path: n for n, f in enumerate(files)}
        found, _ = _run(g, files, None, run_fields, [(wanted[i][0], wanted[i][1].language, place[wanted[i][1].path], wanted[i][2], wanted[i][3]) for i in todo], [g.source(f) for f in files], seconds=seconds)
        for i, x in zip(todo, found or [], strict=False):
            out[i] = x
            if x is not None:
                what, f, line, returned = wanted[i]
                _results.put((g.v.id, f.path, "fields", what, line, returned, ENGINE_VERSION), copy.deepcopy(x))
    return out


def facts_of_text(g, wanted: list[tuple[str, bytes, int]], seconds: float = 2.0) -> list[dict]:  # noqa: ANN001
    """Facts about functions in text that is not stored, such as a file with a pasted change: (language, source, line).

    A failure is remembered against this text only. It says nothing about the stored file.
    """
    if not wanted:
        return []
    sources = list(dict.fromkeys(x[1] for x in wanted))
    place = {x: n for n, x in enumerate(sources)}
    items = [(language, place[source], line) for language, source, line in wanted]
    digest = hashlib.sha256(repr(items).encode())
    for x in sources:
        digest.update(hashlib.sha256(x).digest())
    key = (g.repo.project.owner_id, "text", digest.hexdigest())
    why = _slow.get(key) or ""
    found = None
    if not why:
        try:
            with _share(g.repo.project.owner_id):
                found = isolated.interactive(run_facts, items, sources, seconds, seconds=seconds + 1.5)
        except isolated.TooSlow:
            why = TOO_SLOW
        except (isolated.Died, isolated.Failed):
            why = STOPPED
        except isolated.CannotStart:
            return [{"reason": NOT_STARTED}] * len(wanted)
        if why:
            _slow.put(key, why)
    return [x or {"reason": "There was no time left for this function."} for x in found] if found is not None else [{"reason": why}] * len(wanted)


def arguments(g, calls: list[tuple]) -> tuple[list[list[str]], str]:  # noqa: ANN001
    """What (file, line, names, index, parameter) calls pass, for all callers in one go."""
    fit = [not refusal(g, c[0]) for c in calls]
    calls_ok = [c for c, ok in zip(calls, fit, strict=True) if ok]
    files = list({c[0].path: c[0] for c in calls_ok}.values())
    if not files:
        return [[] for _ in calls], ""
    place = {f.path: n for n, f in enumerate(files)}
    found, why = _run(g, files, None, run_arguments, [(f.language, place[f.path], line, names, index, parameter) for f, line, names, index, parameter in calls_ok], [g.source(f) for f in files], seconds=SECONDS)
    answers = iter(found or [[] for _ in calls_ok])
    return [next(answers) if ok else [] for ok in fit], why


__all__ = ["Bounded", "arguments", "control_flow", "data_flow", "explain", "explain_all", "facts", "facts_of_text", "field_shapes", "forget", "from_index", "name_at", "refusal", "uses_of_name"]
