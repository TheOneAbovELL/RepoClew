"""What happens when each program of a repository starts, and what runs when it stops, in order and with the lines that say so.

Reads the calls at file level and in ``main``, follows them into functions of the repository, and names those that set
something up. Nothing is executed: the order is that of the source, ``when`` holds the conditions that a step stands
under, and ``ordered`` is false where the source does not say that a step comes after the one before it.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from functools import cached_property

from .linking import EntryPoint, LinkedRepo, is_beside, is_test_path
from .model import FUNCTION_KINDS, CallRef, ParsedFile, Symbol
from .stages import full_name, stage_of

MAX_STARTS, MAX_STEPS, MAX_DEPTH = 8, 40, 3
HOOKS: list[tuple[str, re.Pattern, str]] = [(stage, re.compile(rx), text) for stage, rx, text in (
    ("start", r"on_event\(\s*[\"']startup|@PostConstruct|ApplicationReadyEvent|ContextRefreshedEvent|before_first_request|before_serving", "The framework runs {} when the application starts"),
    ("stop", r"on_event\(\s*[\"']shutdown|@PreDestroy|ContextClosedEvent|after_serving", "The framework runs {} when the application stops"),
    ("both", r"asynccontextmanager", "{} runs around the life of the application: the part before yield at the start, the rest at the end"),
)]
_DJANGO = {"INSTALLED_APPS": ("settings", "Loads the installed applications"), "MIDDLEWARE": ("middleware", "Puts the middleware in order"), "DATABASES": ("database", "Reads which database to use"), "ROOT_URLCONF": ("routes", "Reads where the addresses are listed")}
def lifecycles(files: dict[str, ParsedFile], linked: LinkedRepo, entries: list[EntryPoint]) -> list[dict]:
    """``overview.lifecycle``: one entry for each program, server or interface of the repository itself."""
    chosen = [e for e in entries if e.kind in ("program", "server", "interface", "script") and not is_test_path(e.file)]
    chosen = [e for e in chosen if not is_beside(e.file)] or chosen[:2]  # a library is shown at work by its examples
    if not chosen:
        return []
    reader, out = _Reader(files, linked), []
    for e in chosen[:MAX_STARTS]:
        steps = reader.start(e)
        if len(steps) > 1 or steps and e.kind != "script":
            out.append({"title": f"{e.file}: {e.why}", "file": e.file, "kind": e.kind, "ordered": True, "steps": steps[:MAX_STEPS]})
    lines = [{(s["path"], s["line"]) for s in x["steps"]} for x in out]
    out = [x for i, x in enumerate(out) if not any(lines[i] < other or lines[i] == other and k < i for k, other in enumerate(lines))]
    for x in out[1:]:
        x["ordered"] = False  # programs of their own: nothing says which one is started first
    return out


class _Reader:
    def __init__(self, files: dict[str, ParsedFile], linked: LinkedRepo):
        self.files, self.linked = files, linked
        self.calls: dict[str, list[CallRef]] = {}
        self.targets: dict[tuple[str, int | None, str], tuple[tuple[str, int], float]] = {}  # (file, caller, name) -> (function, confidence)
        self.imports: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self.mounts = {(p, m["line"], m["target"]) for p, pf in files.items() for m in pf.mounts}
        for e in linked.edges:
            if e.src_file not in files or e.dst_file and e.dst_file not in files:
                continue  # generated and bundled code is linked, but it is not part of this reading
            if e.kind == "imports" and e.dst_file:
                self.imports[e.src_file].append((e.dst_file, e.line))
            elif e.kind == "calls" and e.dst_symbol and e.confidence >= 0.8 and e.provenance != "passed as a value":
                self.targets.setdefault((e.src_file, e.src_symbol[1] if e.src_symbol else None, self.symbol(e.dst_symbol).name), (e.dst_symbol, e.confidence))

    def symbol(self, ref: tuple[str, int]) -> Symbol:
        return self.files[ref[0]].symbols[ref[1]]

    def _calls(self, path: str) -> list[CallRef]:
        if path not in self.calls:
            self.calls[path] = [c for c in self.files[path].calls if c.kind in ("call", "new")]
        return self.calls[path]

    def step(self, text: str, path: str, line: int, stage: str, certainty: str = "verified", target: tuple[str, int] | None = None, when: str = "", ordered: bool = True) -> dict:
        s = self.symbol(target) if target else None
        return {"text": text, "path": path, "line": line, "stage": stage, "certainty": certainty, "when": when, "ordered": ordered, "symbol": {}, "target": {"path": target[0], "index": target[1], "name": s.name, "line": s.name_line or s.start_line} if s else {}}

    def start(self, e: EntryPoint) -> list[dict]:
        steps: list[dict] = []
        seen: set[tuple[str, int | None]] = set()
        pf = self.files[e.file]
        django = pf.language == "python" and posixpath.basename(e.file) in ("manage.py", "wsgi.py", "asgi.py")
        steps += self._django if django else []
        for path, _ in sorted(self.imports.get(e.file, ()), key=lambda x: x[1]):  # what is imported runs first
            if path != e.file and self.files[path].flags and not is_test_path(path):
                steps += self._walk(path, None, seen, 1)
        if pf.language == "php" and (made := next((p for p in self.files if p.endswith("bootstrap/app.php")), None)):  # Laravel
            steps += self._walk(made, None, seen, 1)
        steps += self._walk(e.file, None, seen, 0)
        steps += self._walk(*e.symbol, seen, 0) if e.symbol else []
        named = [m[1] for path in dict.fromkeys(s["path"] for s in steps) for c in self._calls(path) if c.name == "run" and (m := re.match(r"^([\w.]+):\w+$", c.arg0))]
        for name in named:  # uvicorn.run("shop.main:app")
            home = next((p for p in self.files if p == (tail := name.replace(".", "/") + ".py") or p.endswith("/" + tail)), None)
            steps = (self._walk(home, None, seen, 1) if home else []) + steps
        used = {e.file, *(s["path"] for s in steps)}
        used |= {p for home in used for p, _ in self.imports.get(home, ())}
        root = e.file.split("/src/")[0] if "/src/" in e.file else "" if e.file.startswith("src/") else posixpath.dirname(e.file)
        root = posixpath.dirname(root) if posixpath.basename(root) == "public" else root
        wide = django or pf.language in ("java", "kotlin", "csharp", "php", "ruby")  # the framework finds the parts of the application itself
        belongs = lambda p: p in used or wide and self.files[p].language == pf.language and (not root or p.startswith(root + "/"))  # noqa: E731
        hooks = [h for h in self._hooks if belongs(h["path"])]
        begun = any(s["stage"] in ("server", "application") for s in steps) or django
        routes = [x for x in self.linked.endpoints if belongs(x.file) and not is_test_path(x.file) and not is_beside(x.file)] if begun else []
        # The hooks of a framework run when the server starts, wherever they are written.
        at = next((i for i, s in enumerate(steps) if s["stage"] == "server"), len(steps))
        for stage in ("start", "stop"):
            for h in [h for h in hooks if h["stage"] == stage][1:]:
                h["ordered"] = False  # several hooks: their order is up to the framework
        steps[at:at] = [x for h in hooks if h["stage"] == "start" for x in (h, *self._walk(h["target"]["path"], h["target"]["index"], seen, 1))] + (self._everywhere(belongs, pf.language) if wide and begun else [])
        if waiting := [(p, i) for p, f in self.files.items() if f.language == "python" == pf.language and begun and (not root or p.startswith(root + "/")) and not is_test_path(p) and not is_beside(p) for i, s in enumerate(f.symbols) if s.meta.get("task")]:
            first = self.symbol(waiting[0])
            steps.append(self.step(f"{len(waiting)} task{'s' if len(waiting) > 1 else ''} can be handed to a worker, which is a program of its own", waiting[0][0], first.name_line or first.start_line, "tasks", "inferred", waiting[0]))
        if routes:
            homes = len({x.file for x in routes})
            steps.append(self.step(f"From here on it can be asked for {len(routes)} route{'s' if len(routes) > 1 else ''}, written in {homes} file{'s' if homes > 1 else ''}", routes[0].file, routes[0].line, "routes", "inferred"))
        steps += [h for h in hooks if h["stage"] == "stop"]
        return list({(s["path"], s["line"], s["text"]): s for s in reversed(steps)}.values())[::-1]

    def _when(self, path: str, caller: int | None, line: int) -> str:
        """The conditions around a line, as far as the function that it stands in."""
        s = self.symbol((path, caller)) if caller is not None else None
        first, last = (s.start_line, s.end_line) if s else (1, 1 << 30)
        return " and ".join(dict.fromkeys(w["text"] for w in self.files[path].wires if w["kind"] == "if" and first <= w["line"] <= line <= w["last"] <= last))

    def _walk(self, path: str, caller: int | None, seen: set, depth: int, given_when: str = "") -> list[dict]:
        """The steps that the calls of one function, or of a file as it loads, stand for."""
        if (path, caller) in seen or depth > MAX_DEPTH:
            return []
        seen.add((path, caller))
        out = []
        for c in self._calls(path):
            if c.caller != caller:
                continue
            found = stage_of(c)
            if c.name == "use" and c.receiver:
                found = ("routes", "Connects routes") if any((path, c.line, a) in self.mounts and self._routed(path, a) for a in c.args) or "require(" in str(c.args) else ("middleware", "Adds what runs before every request")
            hit = self.targets.get((path, caller, c.name))
            when = " and ".join(filter(None, (given_when, self._when(path, caller, c.line) if found or hit else "")))[:300]
            if found:
                noted = [n for w in self.files[path].wires if w["line"] == c.line and w["kind"] == "guard" for n in w["names"]] if found[0] == "middleware" else []
                given = ", ".join(noted) if noted else repr(c.arg0) if c.arg0 else ", ".join(a for a in c.args if a and a[0] != "#")[:60]
                out.append(self.step(f"{found[1]}: " + re.sub(r"\s+", " ", f"{full_name(c)}({given})"), path, c.line, found[0], when=when))
            elif hit and self.symbol(hit[0]).kind in FUNCTION_KINDS:
                ref, conf = hit
                if inner := self._walk(*ref, seen, depth + 1, when):
                    s = self.symbol(ref)
                    lead = re.split(r"(?<=\.)\s|\n\n", s.doc.strip())[0]
                    out += [self.step(f"Calls {s.name}" + (f": {' '.join(lead.split())[:160]}" if lead else ""), path, c.line, "call", "verified" if conf >= 0.95 else "inferred", ref, when), *inner]
        return out

    def _everywhere(self, belongs, language: str) -> list[dict]:  # noqa: ANN001
        """Filters and interceptors that the framework finds by itself."""
        found = [(p, w) for p, f in self.files.items() if belongs(p) and f.language == language != "python" for w in f.wires if w["kind"] == "guard" and w["scope"] == "app" and w["how"] in ("filter", "interceptor", "security filter chain")]
        return [self.step(f"Runs before every request: {', '.join(w['names'])} ({w['how']})", p, w["line"], "middleware", ordered=not i) for i, (p, w) in enumerate(found[:10])]

    def _routed(self, path: str, name: str) -> bool:
        lines = {i.line for i in self.files[path].imports if name.split(".")[0] in i.aliases}
        return any(self.files[t].endpoints for t, line in self.imports.get(path, ()) if line in lines) or any(x.router == name for x in self.files[path].endpoints)

    @cached_property
    def _hooks(self) -> list[dict]:
        """Functions that a framework calls when the application starts or stops."""
        out = []
        for path, pf in self.files.items():
            if pf.language not in ("python", "java", "kotlin", "typescript", "csharp") or is_test_path(path) or is_beside(path):
                continue
            for i, s in enumerate(pf.symbols):
                if s.kind not in FUNCTION_KINDS:
                    continue
                marks = " ".join(s.meta.get("decorators", ()))
                hit = next(((stage, text) for stage, rx, text in HOOKS if rx.search(marks)), None) if marks else None
                if hit and hit[0] == "both" and not re.search(r"\blifespan\b|\(\s*\w*app\b", s.signature):
                    hit = None
                hit = hit or (_by_class(s, pf.symbols[s.parent]) if s.parent is not None else None)
                if hit:
                    out.append(self.step(hit[1].format(s.name), path, s.name_line or s.start_line, "stop" if hit[0] == "stop" else "start", "verified", (path, i)))
        return out

    @cached_property
    def _django(self) -> list[dict]:
        for path, pf in self.files.items():
            if pf.language == "python" and re.search(r"(^|/)settings(/|\w*\.py$)", path) and not is_test_path(path) and not is_beside(path):
                found = {s.name: (i, s) for i, s in enumerate(pf.symbols) if s.kind == "variable" and s.name in _DJANGO}
                if found:
                    return [self.step(f"{text}: {name}", path, found[name][1].start_line, stage, "verified", (path, found[name][0]), ordered=name in ("INSTALLED_APPS", "MIDDLEWARE")) for name, (stage, text) in _DJANGO.items() if name in found]
        return []


def _by_class(s: Symbol, owner: Symbol) -> tuple[str, str] | None:
    bases = {b.split(".")[-1] for b in owner.bases}
    starts = s.name == "ready" and "AppConfig" in bases or s.name == "run" and bases & {"CommandLineRunner", "ApplicationRunner"} or s.name == "StartAsync" and "IHostedService" in bases \
        or s.name in ("onApplicationBootstrap", "onModuleInit") and bases & {"OnApplicationBootstrap", "OnModuleInit"}
    stops = s.name == "StopAsync" and "IHostedService" in bases or s.name in ("onApplicationShutdown", "onModuleDestroy", "beforeApplicationShutdown") and bases & {"OnApplicationShutdown", "OnModuleDestroy", "BeforeApplicationShutdown"}
    return ("stop" if stops else "start", f"The framework runs {owner.name}.{{}} when the application {'stops' if stops else 'starts'}") if starts or stops else None
