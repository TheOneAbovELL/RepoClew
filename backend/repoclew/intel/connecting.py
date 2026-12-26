"""Relationships that frameworks and configuration make, from what ``wiring`` noted in each file.

Works on a ``Linker`` that has already connected imports, classes, calls and routes. Runs in full for every version:
there are few such facts, and most of them depend on several files.
"""

from __future__ import annotations

import re
from collections import defaultdict
from functools import cached_property
from typing import TYPE_CHECKING

from .events import _BUILT_IN
from .frameworks import join_path, norm_path
from .model import FUNCTION_KINDS, CallRef, Edge

if TYPE_CHECKING:
    from .linking import Linker

MANY = 8  # receivers listed for one sender
MANY_ROUTES = 60  # a guard in front of more handlers than this gets one row that says how many
_PROTECTS = re.compile(r"auth|login|permission|require|limit|throttl|csrf|role|admin|protect|verif|guard|session|token|secur|valid", re.I)
_NOT_IN_FRONT = re.compile(r"^(require|express\.static|express\.Router|Router|static|serveStatic|swaggerUi\.\w+|history)$")


def link_guards(k: Linker) -> None:
    _Guards(k).run()


class _Guards:
    """Which middleware, dependencies and filters run before each handler, outermost first."""

    def __init__(self, k: Linker):
        self.k = k
        self.app: list[tuple[str, dict]] = []
        self.by_router: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.by_symbol: dict[tuple[str, int], list[dict]] = defaultdict(list)
        self.by_class: dict[str, list[tuple[str, dict]]] = defaultdict(list)
        self.by_line: dict[tuple[str, int], list[dict]] = defaultdict(list)
        self.ranges: dict[str, list[dict]] = defaultdict(list)
        self.alias = {w["name"]: w["target"] for pf in k.code.values() for w in pf.wires if w["kind"] == "alias"}
        self.parents: dict[tuple[str, str], list[tuple[str, str, int]]] = defaultdict(list)
        for p, pf in k.code.items():
            for w in pf.wires:
                if w["kind"] == "group":
                    self.parents[(p, w["on"])].append((p, w["parent"], w["line"]))
        self.routers = {(p, e.router) for p, pf in k.code.items() for e in pf.endpoints if e.router} | {(p, m["on"]) for p, pf in k.code.items() for m in pf.mounts if m["on"]}
        self.groups: dict[str, list[tuple[str, dict]]] = defaultdict(list)
        self.known: dict[tuple[str, int, str], tuple | None] = {}
        self.annotated = {(p, w["name"]): w["target"] for p, pf in k.code.items() for w in pf.wires if w["kind"] == "annotated"}
        for path, pf in k.code.items():
            for w in pf.wires:
                if w["kind"] == "guard":
                    self._file(path, w)

    def _file(self, path: str, w: dict) -> None:
        scope, symbol = w["scope"], w.get("symbol")
        if scope == "group":
            self.groups[w["on"]].append((path, w))
        elif scope == "app":
            self.app.append((path, w))
        elif scope == "router":
            self.by_router[(path, w.get("on", ""))].append(w)
        elif scope in ("route", "mount"):
            self.by_line[(path, w.get("at", w["line"]))].append(w)
        elif scope == "lines":
            self.ranges[path].append(w)
        elif symbol is not None:
            symbols = self.k.files[path].symbols
            if scope == "class" and symbols[symbol].kind in FUNCTION_KINDS and symbols[symbol].parent is not None:
                symbol = symbols[symbol].parent
            self.by_symbol[(path, symbol)].append(w)
        elif w.get("on"):
            self.by_class[w["on"]].append((path, w))

    def run(self) -> None:
        if not (self.app or self.by_router or self.by_symbol or self.by_class or self.by_line or self.ranges):
            return
        rows: dict[tuple, dict[tuple, Edge]] = defaultdict(dict)  # (file, line, name) -> handler -> row
        for ep, ref, path in self.k.routes:
            chain = self._in_front(ep, ref, path)
            for at, (home, w, name, near) in enumerate(chain, 1):
                target = self._resolve(home, w, name)
                src, conf = target if target else (None, 0.95)
                if src == ep.handler and src is not None:
                    continue
                conf = min(conf, near, 0.95 if w["how"] != "decorator" or _PROTECTS.search(name) else 0.8)
                handler = ep.handler or self._class_behind(path, ref)  # an action that a view set inherits from a library
                if (ep.file, ep.line, ep.handler) in self.k._registrars:
                    handler = None  # the function that registers the route is not the one that answers
                to = handler or (ep.file, ep.line)
                rows[(home, w["line"], name)].setdefault(to, Edge("guards", home, ep.file if ep.handler or not handler else handler[0], src, handler, w["line"], conf, f"{w['how']}, {at} of {len(chain)} before the handler"[:80], name))
        for (home, line, name), found in rows.items():
            if len(found) <= MANY_ROUTES:
                self.k.out.edges.extend(found.values())
            else:
                one = next(iter(found.values()))
                how = one.provenance.split(",")[0]
                self.k.out.edges.append(Edge("guards", home, home, one.src_symbol, None, line, one.confidence, f"{how}, runs before {len(found)} handlers", name))

    def _in_front(self, ep, ref, path: str) -> list[tuple[str, dict, str, float]]:  # noqa: ANN001
        """(file, what was noted, name, confidence) of everything that runs before a handler."""
        k, found = self.k, []
        for home, w in self.app:
            if k.fam[home] == k.fam[path] and k.same_program(home, path) and self._same_test(home, path, w, ep.line) and (not w.get("path") or ep.path.startswith(w["path"].rstrip("/"))) and (not w.get("match") or self._listed(ep, ref, w["match"])):
                found.append((home, w, 0.9))
        if ref is not None:
            found += self._from_routers(ep, path, ref.router, ref.line, ref.symbol, 0.95, frozenset())
        if ref is not None and ref.framework == "Laravel" and (group := re.search(r"routes/(\w+)\.php$", path)):
            found += [(home, w | {"how": f"middleware group {group[1]}"}, 0.9) for home, w in self.groups.get(group[1], ()) if k.same_program(home, path)]
        found += [(path, w, 0.95) for w in sorted(self.ranges.get(path, ()), key=lambda w: w["first"] - w["last"]) if w["first"] <= ep.line <= w["last"]]
        found += [(path, w, 0.95) for w in self.by_line.get((path, ep.line), ()) if ref is None or w.get("handler", ref.handler) == ref.handler]
        owner = ep.handler or self._class_behind(path, ref)
        if owner:
            found += self._on_handler(owner)
        out, skipped, seen = [], {n for _, w, _ in found if w["how"] == "skipped" for n in w["names"]}, set()
        listed: set[str] = set()
        for home, w, near in found:
            for name in w["names"] if w["how"] != "skipped" else ():
                if w["how"] == "MIDDLEWARE":  # several settings files can list the same one
                    if name in listed:
                        continue
                    listed.add(name)
                if w.get("annotated") and not (name := self._stands_for(home, w, name)):
                    continue
                if name not in skipped and not _NOT_IN_FRONT.match(name) and (home, w["line"], name) not in seen and not self._is_router(home, name):
                    seen.add((home, w["line"], name))
                    out.append((home, w, name, near))
        return out[:30]

    @staticmethod
    def _listed(ep, ref, match: list) -> bool:  # noqa: ANN001
        """Whether NestJS runs a middleware for this route. Its list leaves out the prefix that all addresses share."""
        if ref is None or ref.framework != "NestJS":
            return False
        for method, path in match:
            wanted = norm_path(path.rstrip("*"))
            if method in ("ALL", ep.method) and (ep.path == wanted or ep.path.endswith(wanted) and ep.path.count("/") - wanted.count("/") <= 1 or path.endswith("*") and (wanted == "/" or f"{ep.path}/".find(f"{wanted}/") in range(0, 12))):
                return True
        return False

    def _stands_for(self, path: str, w: dict, name: str) -> str:
        """The dependency behind a type such as ``CurrentUser``, which can be declared in another file. Empty for an ordinary type."""
        head, _, last = name.rpartition(".")
        file, orig = self.k.bindings.get(path, {}).get(head or last, (path, last)) if (path, name) not in self.annotated else (path, name)
        target = self.annotated.get((file, last if head else orig))
        if not target:
            return ""
        self.known[(path, w["line"], target)] = self._look_up(file, {"line": w["line"], "how": "", "scope": "handler"}, target)
        return target

    def _same_test(self, home: str, path: str, w: dict, line: int) -> bool:
        """Each test builds its own application."""
        return not self.k._aside(home)[0] or not w.get("first") or home == path and w["first"] <= line <= w["last"]

    def _class_behind(self, path: str, ref) -> tuple[str, int] | None:  # noqa: ANN001
        parts = ref.handler.split(".") if ref is not None else []
        hit = self.k._type_named(path, parts[-2]) if len(parts) > 1 else None
        return hit[0] if hit else None

    def _from_routers(self, ep, path: str, var: str, line: int, symbol: int | None, near: float, seen: frozenset) -> list:  # noqa: ANN001
        """Guards of the router a route stands on, after those of the routers it is mounted on."""
        if (path, var) in seen or len(seen) > 6:
            return []
        k, seen, out = self.k, seen | {(path, var)}, []
        if (path, var) in self.parents:
            made = self.parents[(path, var)]  # a name can be used for another group further down
            home, up, at = max((x for x in made if x[2] <= line), key=lambda x: x[2], default=made[0])
            out += self._from_routers(ep, home, up, at, symbol, near, seen)
        places = k.mounted.get((path, f"{symbol}:{var}"), []) if symbol is not None else []
        places = places or k.mounted.get((path, var), []) or (k.mounted.get((path, ""), []) if var else [])
        for home, on, _, _, at, _ in places[:1]:
            out += self._from_routers(ep, home, on, at, None, min(near, 0.9), seen)
            out += [(home, w, near) for w in self.by_line.get((home, at), ()) if w["scope"] == "mount"]
        ordered = k.fam[path] in ("js", "go")  # elsewhere it does not matter which line comes first
        for w in self.by_router.get((path, var), ()):
            if ordered and w["line"] > line or w.get("scope") != "lines" and w.get("first") and not w["first"] <= line <= w["last"]:
                continue
            if w.get("path") and not any(ep.path.startswith(join_path(pre, w["path"])) for pre in k._prefixes(path, var, k.mounted)):
                continue
            out.append((path, w, near))
        return out

    def _on_handler(self, handler: tuple[str, int]) -> list:
        """What stands on the class of a handler or on one of its bases, and then on the handler itself."""
        k, s = self.k, self.k.sym(handler)
        owner = handler if s.kind not in FUNCTION_KINDS else k.enclosing_type(*handler)
        out = []
        for ref in reversed(k._lineage(owner)) if owner else ():
            stated = [(ref[0], w) for w in self.by_symbol.get(ref, ())] + self.by_class.get(k.sym(ref).name, [])
            out += [(home, w, 0.95) for home, w in stated if (not w.get("only") or s.name in w["only"]) and s.name not in w.get("skip", ())]
        if owner != handler:
            out += [(handler[0], w, 0.95) for w in self.by_symbol.get(handler, ())]
        if k.files[handler[0]].language == "rust" and self.extractors:  # async fn me(user: User), where User can refuse the request
            for name in dict.fromkeys(re.findall(r":\s*(?:\w+::)*([A-Z]\w*)", s.signature)):
                hit = k._type_named(handler[0], name)
                if hit and hit[0] in self.extractors:
                    out.append((handler[0], {"line": s.start_line, "how": "extractor", "names": [name], "scope": "handler"}, 0.95))
        return out

    @cached_property
    def extractors(self) -> set[tuple[str, int]]:
        """Types of Rust that a framework makes from the request, and that can turn it down."""
        out = set()
        for path, pf in self.k.code.items():
            for s in pf.symbols if pf.language == "rust" else ():
                if s.kind == "impl" and any(re.search(r"(?:^|::)From(?:Request|RequestParts)$", b) for b in s.bases) and (hit := self.k.lookup(path, s.name)):
                    out.add(hit[0])
        return out

    def _is_router(self, path: str, name: str) -> bool:
        child = self.k._router(path, name)
        return child is not None and (child in self.routers or child[0] != path and child[1] == "" and any(p == child[0] for p, _ in self.routers))

    def _resolve(self, path: str, w: dict, name: str) -> tuple | None:
        key = path, w["line"], name
        if key not in self.known:
            self.known[key] = None if w.get("quoted") and not (w["scope"] == "app") else self._look_up(path, w, name)
        return self.known[key]

    def _look_up(self, path: str, w: dict, name: str) -> tuple | None:
        k = self.k
        if w.get("symbol") is not None and k.sym((path, w["symbol"])).name == name:
            return (path, w["symbol"]), 1.0
        if k.files[path].language == "rust":
            head, _, last = name.rpartition("::")
            hit = k._resolve_call(path, CallRef(last, w["line"], head, None, via="::" if head else "")) or k._type_named(path, last)
            return (hit[0], hit[1]) if hit else None
        around = k._around(path, w["line"])
        if w.get("symbol") is not None and w["how"] in ("before_action", "before_filter", "prepend_before_action", "around_action"):
            owner = (path, w["symbol"])
            hit = k.member(owner, name)
            return (hit[0], 0.95) if hit else None
        if hit := k._named(path, CallRef("", w["line"], "", around), name):
            return hit[0], hit[1]
        last = self.alias.get(name, name.rsplit(".", 1)[-1])
        if k.fam[path] == "python" and "." in name:
            module, _, last = name.rpartition(".")
            if (files := k.resolve_module(path, k.files[path], module, [])) and (ref := k._exported(files[-1][0], last)):
                return ref, files[-1][1]
        stated = k._type_of(path, around, name) if name.isidentifier() else None  # registry.addInterceptor(interceptor)
        hit = k._type_named(path, stated[0] if stated else last)
        return (hit[0], hit[1]) if hit else None


def link_events(k: Linker) -> None:
    """``publishes`` from a sender to each receiver, and ``handles`` from a receiver to what it waits for."""
    for path, pf in k.code.items():
        for ch in pf.channels:
            if ch.get("expr") and not ch["name"] and (said := k.text_behind(path, ch["line"], ch["expr"])):
                ch["name"] = said  # the name of the queue is a constant or a setting in another file
    queues = {(path, ch["on"]): ch["name"] for path, pf in k.code.items() for ch in pf.channels if ch["role"] == "queue" and ch.get("on")}
    receivers: dict[tuple, list[tuple]] = defaultdict(list)  # what identifies the event -> (file, handler, confidence)
    senders = []
    for path, pf in k.code.items():
        for ch in pf.channels:
            if ch["role"] == "queue":
                continue
            event = _event(k, path, ch, queues)
            if event is None:
                continue
            key, label, target, conf = event
            if ch["role"] == "send":
                senders.append((path, ch, key, label, target, conf))
                continue
            named = k._named(path, CallRef("", ch["line"], "", ch["caller"]), ch["handler"]) if ch["handler"] else None
            ref = named[0] if named else (path, ch["caller"]) if ch["caller"] is not None and not ch.get("inline") else None
            if ch["handler"] and not named and not ch.get("stated"):
                conf = min(conf, 0.7)  # who handles it is not known here
                ref = None
            receivers[key].append((path, ref, conf))
            about = k._type_named(path, ch["sender"].split(".")[-1]) if ch.get("sender") else None
            to = about[0] if about else target
            k.out.edges.append(Edge("handles", path, to[0] if to else path, ref, to, ch["line"], min(conf, about[1] if about else 1.0, 0.95 if ch.get("stated") or "signal" in ch else 0.8), "signal handler" if ch.get("signal") else "event of this type" if ch.get("type") else "event or queue of this name", label))
    for path, ch, key, label, target, conf in senders:
        src = (path, ch["caller"]) if ch["caller"] is not None else None
        found = [r for r in receivers.get(key, ()) if k._can_reach(path, r[0]) and (r[1] != src or src is None)]
        if ch.get("target"):
            k.out.edges.append(Edge("publishes", path, target[0], src, target, ch["line"], conf, "queued to run later in a worker", label))
        elif ch.get("type") and target and (run := k.member(target, "handle")) and k.fam[path] == "php":  # a Laravel job does its own work
            k.out.edges.append(Edge("publishes", path, run[0][0], src, run[0], ch["line"], min(conf, 0.95), "queued to run later in a worker", label))
        elif found and len(found) <= MANY:
            how = "same event or queue name" if key[0] == "name" else "command of this name" if key[0] == "command" else "same signal" if key[0] == "signal" else "same type of event"
            k.out.edges += [Edge("publishes", path, file, src, ref, ch["line"], min(conf, other, 0.7 if key[0] == "name" else 0.9), how, label) for file, ref, other in dict.fromkeys(found)]
        else:
            k.out.edges.append(Edge("publishes", path, target[0] if target else path, src, target, ch["line"], min(conf, 0.8), f"{len(found)} receivers use this name" if found else "no receiver was found here", label))


def _event(k: Linker, path: str, ch: dict, queues: dict) -> tuple | None:
    """(what identifies the event, its name, the symbol that stands for it, confidence). None when it turns out to be something else."""
    at = CallRef("", ch["line"], "", ch["caller"])
    if ch.get("target"):
        hit = k._named(path, at, ch["target"]) if not ch["name"] else None
        if not hit and ch["name"]:  # send_task("shop.tasks.mail")
            same = [r for r in k.names.get((k.fam[path], ch["target"]), ()) if k.sym(r).meta.get("task")]
            hit = (same[0], 0.8) if len(same) == 1 else None
        return (("task", hit[0]), k.sym(hit[0]).name, hit[0], min(hit[1], 0.95)) if hit else None
    if command := ch.get("command"):  # between the window of a desktop program and its other half
        return ("command", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", command).lower() if ch.get("tauri") else command), command, None, 0.95
    if signal := ch.get("signal"):
        var = k.receiver_type(path, ch["caller"], signal.rpartition(".")[0]) if "." in signal else None
        ref = k._in_module(var[1], signal.rsplit(".", 1)[-1]) if var and var[0] == "module" else (hit[0] if "." not in signal and (hit := k.lookup(path, signal, ch["caller"])) else None)
        if ref and re.search(r"=\s*(?:\w+\.)*\w*Signal\(|=\s*\w+\.signal\(", k.sym(ref).signature):
            name = k.sym(ref).name
            return ("signal", name if _BUILT_IN.search(name) else ref), name, ref, 0.95  # Django's own can be reached in several ways
        return (("signal", signal.rsplit(".", 1)[-1]), signal.rsplit(".", 1)[-1], None, 0.95) if not ref and _BUILT_IN.search(signal) else None
    if ch.get("type") or ch.get("value"):
        name = ch.get("type")
        if not name:
            stated = k._type_of(path, ch["caller"], ch["value"])
            name = stated[0] if stated else ""
        hit = k._type_named(path, name) if name else None
        if hit and k.fam[path] == "php" and ch["role"] == "send" and not k.member(hit[0], "handle") and not k.member(hit[0], "dispatch") and "Event" not in hit[0][0]:
            return None  # dispatch() is also a common name for ordinary methods
        return (("type", hit[0]), k.sym(hit[0]).name, hit[0], min(hit[1], 0.95)) if hit else None
    on, name = ch.get("on"), ch["name"]
    if on:
        home, var = k.bindings.get(path, {}).get(on, (path, on))
        queue = queues.get((path, on)) or queues.get((home, var))
        if queue:
            return ("name", queue), queue, None, 0.95
        if ch.get("only_queue"):
            return None
    return (("name", name), name, None, 0.95) if name else None
