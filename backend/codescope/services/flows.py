"""The main behaviours of a program: a ranked catalogue of flows, and for each symbol the flows that pass through it.

A flow begins where something outside sets the program in motion: a web request, a click, an event, a command, the start
of the program. A library has few of those, so there the public functions that do the most take their place. From a start
the walk follows relationships that rest on more than an equal name. A way ends where nothing more is called, where a
request is sent, where work is handed to a queue, and where stored data is read or written.

Everything is read from stored relationships and nothing is parsed. The result is the same for every reader of a version,
so it is made once and kept. The limits are numbers of rows and not seconds: a slow machine gets the same catalogue.
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import Text, cast, func, or_, select

from ..intel import ENGINE_VERSION
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import Endpoint, File, Relationship, Symbol
from .analysis_jobs import Bounded
from .graph import BLIND, STEPS, RepoGraph, how_sure

SURE_ENOUGH = 0.75  # below this a relationship rests on a name alone
MAX_STARTS, MAX_LOADED, MAX_CALLS, MAX_FUNCTIONS = 2000, 30_000, 40, 400
DEPTH, STEPS_SHOWN = 8, 40
FEW_STARTS = 3  # a program with fewer says too little about itself through them
SAME_WORK = 3  # library functions that mostly run the same helper: more of them would say nothing new
KINDS = ("start", "action", "endpoint", "event", "command", "function")
WEIGHT = {"start": 1, "action": 3, "endpoint": 5, "event": 3, "command": 3, "function": 4}  # how often a kind gets its turn in the list
SCRIPTS = {"bash", "powershell", "batch", "dockerfile", "makefile"}  # they build or start the program and are not what it does
ENDS = {"queries": "data", "requests": "request", "publishes": "event"}

_COMMAND = re.compile(r"(?i)\.(?:command|shell_command|cli_command)\(|@click\.command\b|\.cli\.command|(?-i:@Command|@ShellMethod|@AsCommand)\b|#\[command")
_EVENT = re.compile(r"(?i)@(?:\w+\.)*(?:task|shared_task|periodic_task|receiver|Scheduled|Async?EventListener|TransactionalEventListener|EventListener|KafkaListener|RabbitListener|JmsListener|SqsListener|KafkaHandler|Cron|Process|OnEvent|EventPattern|MessagePattern)\b")
_COMMAND_FILE = re.compile(r"(^|/)management/commands/(\w+)\.py$|(^|/)Console/Commands/(\w+)\.php$")
_GENERIC = {"index", "handle", "handler", "get", "post", "put", "patch", "delete", "main", "run", "call", "invoke", "execute", "process", "default", "action", "view", "callback", "listener", "__call__", "__invoke", "constructor", "init", "start", "list", "create", "update", "show", "store", "destroy", "retrieve", "add", "remove", "use", "set", "open", "close"}
_MAIN = re.compile(r"(?i)^(run|main|execute|handle|process|dispatch|start|serve|build|create|render|parse|load|save|send|import|export|generate|compile|install|deploy|sync|migrate|open|connect|register|publish|request|listen|submit|update|delete)")
_MINOR = re.compile(r"(?i)^(_|get_?|set_?|is_?|has_?|to_?|as_?|from_?|check_?|validate_?|format_?|equals|hash|compare|len|str|repr|copy|clone|assert|debug|log)(?=[A-Z_]|$)")
_PUBLIC = re.compile(r"^\s*(?:(?:var|let|const)\s+)?(?:module\.)?[\w$]+(?:\.prototype)?\.[\w$]+\s*=")  # app.use = function: public in fact, whatever the module says


@dataclass(slots=True)
class Row:
    """One relationship, without the parts that a walk does not need."""

    to: int
    kind: str
    confidence: float
    line: int
    how: str
    label: str
    file: int


@dataclass(slots=True)
class Step:
    to: int  # symbol id
    came: int  # number of the step before
    row: Row
    depth: int


@dataclass(slots=True)
class Start:
    root: int  # symbol id, a negative file id for code outside every function, or 0 for a handler that is not in the index
    kind: str
    said: str = ""  # address, event or command
    addresses: list[dict] = field(default_factory=list)
    sure: float = 1.0
    note: str = ""
    file: int = 0
    line: int = 1
    endpoint: int = 0  # for a handler that is not in the index
    beside: bool = False  # a tool around the program, such as a build script


@dataclass(slots=True)
class Flow:
    start: Start
    steps: list[Step]  # without the start itself, which is step 1
    cut: int = 0  # calls that lead on and are not listed
    score: float = 0.0
    name: str = ""
    services: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        s = self.start
        return f"s{s.root}" if s.root > 0 else f"f{-s.root}" if s.root else f"e{s.endpoint}"


@dataclass
class Catalogue:
    flows: list[Flow]
    through: dict[int, list[tuple[int, int]]]  # symbol -> (place in flows, number of the step)
    left_out: dict[str, int]
    limits: list[str]


# ---- where flows begin ---------------------------------------------------------------
def _files(g: RepoGraph) -> dict[int, tuple[str, bool, str]]:
    return {i: (p, bool(t), lang) for i, p, t, lang in g.db.execute(select(File.id, File.path, File.is_test, File.language).where(File.version_id == g.v.id))}


def _starts(g: RepoGraph, files: dict[int, tuple[str, bool, str]], left: Counter) -> list[Start]:
    """Everything that sets the program in motion from outside, one start for each function."""
    found: dict[int, Start] = {}

    def add(root: int | None, kind: str, said: str = "", sure: float = 1.0, note: str = "") -> Start | None:
        if not root:
            return None
        return found.setdefault(root, Start(root, kind, said, sure=sure, note=note))

    handlers = g.handlers()
    nameless: dict[tuple[int, int], Start] = {}
    q = select(Endpoint.id, Endpoint.symbol_id, Endpoint.method, Endpoint.path, Endpoint.confidence, Endpoint.note, Endpoint.file_id, Endpoint.line).where(Endpoint.version_id == g.v.id).order_by(Endpoint.path, Endpoint.method, Endpoint.id).limit(20_000)
    for eid, sid, method, path, sure, note, fid, line in g.db.execute(q):
        if files[fid][1]:
            continue
        doubt = "" if sure >= 0.95 else note or "the address is not certain"
        s = add(sid, "endpoint", sure=sure, note=doubt) if sid in handlers else nameless.setdefault((fid, line), Start(0, "endpoint", sure=sure, note=doubt, file=fid, line=line, endpoint=eid))
        if s is not None and s.kind == "endpoint":
            if len(s.addresses) < 20:
                s.addresses.append({"method": method, "path": path})
            s.sure = min(s.sure, sure)
    rel = (Relationship.version_id == g.v.id, Relationship.confidence >= SURE_ENOUGH)
    order = (Relationship.src_file_id, Relationship.line, Relationship.id)
    for sid, label, sure, fid in g.db.execute(select(Relationship.dst_symbol_id, Relationship.label, Relationship.confidence, Relationship.src_file_id).where(*rel, Relationship.kind.in_(("calls", "references")), Relationship.provenance.like("event handler%"), Relationship.dst_symbol_id.is_not(None)).order_by(*order).limit(10_000)):
        if not files[fid][1]:
            add(sid, "action", label, sure)
    for sid, label, sure, fid in g.db.execute(select(Relationship.src_symbol_id, Relationship.label, Relationship.confidence, Relationship.src_file_id).where(*rel, Relationship.kind == "handles", Relationship.src_symbol_id.is_not(None)).order_by(*order).limit(10_000)):
        if not files[fid][1]:
            add(sid, "event", label, sure)
    for sid, label, sure, fid in g.db.execute(select(Relationship.dst_symbol_id, Relationship.label, Relationship.confidence, Relationship.dst_file_id).where(*rel, Relationship.kind == "publishes", Relationship.dst_symbol_id.is_not(None)).order_by(*order).limit(10_000)):
        if not files[fid][1]:
            add(sid, "event", label, sure)
    _decorated(g, files, add)
    _program(g, files, add)
    out = [*found.values(), *nameless.values()]
    if len(out) > MAX_STARTS:  # the kinds share the room, so that a thousand addresses do not push out the start of the program
        turn: Counter = Counter()
        rank = {}
        for s in out:
            rank[id(s)] = turn[s.kind] / WEIGHT[s.kind]
            turn[s.kind] += 1
        out.sort(key=lambda s: (rank[id(s)], KINDS.index(s.kind), s.root, s.endpoint))
        left["starts"] += len(out) - MAX_STARTS
        out = out[:MAX_STARTS]
    return out


def _decorated(g: RepoGraph, files: dict[int, tuple[str, bool, str]], add) -> None:  # noqa: ANN001
    """Commands and tasks that are marked as such, also when nothing in the repository queues them."""
    said = cast(Symbol.meta, Text)
    words = ("command", "task", "eceiver", "cheduled", "istener", "ShellMethod", "@Cron", "@Process", "OnEvent", "Pattern")
    q = select(Symbol.id, Symbol.meta, Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind.in_(FUNCTION_KINDS), said.like("%decorators%"), or_(*(said.like(f"%{w}%") for w in words))).order_by(Symbol.id).limit(20_000)
    for sid, meta, fid in g.db.execute(q):
        if files[fid][1]:
            continue
        text = " ".join(map(str, (meta or {}).get("decorators", [])))
        if _COMMAND.search(text):
            named = re.search(r"command\(\s*(?:name\s*=\s*)?[\"']([\w:.-]+)", text)
            add(sid, "command", named[1] if named else "")
        elif hit := _EVENT.search(text):
            add(sid, "event", hit[0].lstrip("@").split(".")[-1])
    ids = [i for i, (p, test, _) in files.items() if not test and _COMMAND_FILE.search(p)]
    for i in range(0, len(ids), 500):
        for sid, fid in g.db.execute(select(Symbol.id, Symbol.file_id).where(Symbol.file_id.in_(ids[i:i + 500]), Symbol.name.in_(("handle", "handle_noargs")), Symbol.kind.in_(FUNCTION_KINDS)).order_by(Symbol.id)):
            m = _COMMAND_FILE.search(files[fid][0])
            add(sid, "command", (m[2] or m[4]) if m else "")


def _program(g: RepoGraph, files: dict[int, tuple[str, bool, str]], add) -> None:  # noqa: ANN001
    """Where the program starts, and what a framework runs when it starts or stops."""
    from . import execution

    by_path = {p: i for i, (p, *_) in files.items()}
    entries = [e for e in g.v.overview.get("entry_points", []) if e.get("kind") != "library" and e["file"] in by_path and not files[by_path[e["file"]]][1]][:100]
    named = g.named({e["symbol"] for e in entries if e.get("symbol")})
    for e in entries:
        fid = by_path[e["file"]]
        hit = next((s for s in named.get(e.get("symbol") or "", []) if s.file_id == fid), None)
        add(hit.id if hit is not None else -fid, "start", e.get("why", ""))
    hooks = [y for x in g.v.overview.get("lifecycle", []) for y in x["steps"] if y.get("target") and y.get("stage") in ("start", "stop")][:200]
    for (path, _, _), ref in execution._targets(g, [y["target"] for y in hooks]).items() if hooks else ():
        stage = next(y["stage"] for y in hooks if execution._place(y["target"])[:2] == (path, ref["name"]))
        if not ref["test"]:
            add(ref["id"], "start", "when the program starts" if stage == "start" else "when the program stops")


def _is_library(g: RepoGraph) -> bool:
    return any(e.get("kind") == "library" and not is_secondary(e["file"]) for e in g.v.overview.get("entry_points", [])) or "a library that other code imports" in g.v.overview.get("structure", "")


def _functions(g: RepoGraph, files: dict[int, tuple[str, bool, str]], have: set[int], left: Counter) -> list[Start]:
    """Public functions that do much and are called by few: the behaviours of a library."""
    usable = (Relationship.version_id == g.v.id, Relationship.kind.in_(("calls", "renders", "queries", "requests")), Relationship.confidence >= SURE_ENOUGH)
    out = dict(g.db.execute(select(Relationship.src_symbol_id, func.count(func.distinct(Relationship.dst_symbol_id))).where(*usable, Relationship.src_symbol_id.is_not(None)).group_by(Relationship.src_symbol_id)).all())
    used: Counter = Counter()
    for sid, fid, n in g.db.execute(select(Relationship.dst_symbol_id, Relationship.src_file_id, func.count()).where(*usable, Relationship.dst_symbol_id.is_not(None)).group_by(Relationship.dst_symbol_id, Relationship.src_file_id)):
        if not files[fid][1]:
            used[sid] += n
    q = select(Symbol.id, Symbol.name, Symbol.file_id, Symbol.summary_source, Symbol.exported, Symbol.signature).where(Symbol.version_id == g.v.id, Symbol.kind.in_(FUNCTION_KINDS), Symbol.name.not_like(r"\_%", escape="\\")).order_by(Symbol.id)
    found = []
    for sid, name, fid, source, exported, signature in g.db.execute(q):
        path, test, _ = files[fid]
        n = out.get(sid, 0)
        if test or sid in have or not n or is_secondary(path) or not (exported or _PUBLIC.match(signature or "")):
            continue
        score = 2 * math.log1p(min(n, 15)) - math.log1p(used[sid]) + (1.0 if _MAIN.match(name) else -1.5 if _MINOR.match(name) else 0) + (0.5 if source == "documentation" else 0)
        found.append((-score, path, sid))
    found.sort()
    turn: Counter = Counter()
    rounds = []
    for score, path, sid in found:  # each file gets its turn, so that one large file does not fill the list
        rounds.append((turn[path] // 4, score, path, sid))
        turn[path] += 1
    rounds.sort()
    left["functions"] += max(0, len(rounds) - MAX_FUNCTIONS)
    return [Start(sid, "function") for *_, sid in rounds[:MAX_FUNCTIONS]]


# ---- walking -------------------------------------------------------------------------------
class _Rows:
    """What each symbol leads to, loaded level by level for all flows together."""

    def __init__(self, g: RepoGraph, files: dict[int, tuple[str, bool, str]]):
        self.g, self.files = g, files
        self.after: dict[int, list[Row]] = {}
        self.cut: Counter = Counter()  # symbol -> rows beyond the limit
        self.full = False

    def load(self, roots: Iterable[int], depth: int) -> None:
        level = sorted(set(roots) - self.after.keys())
        for _ in range(depth):
            if not level:
                return
            if len(self.after) + len(level) > MAX_LOADED:
                self.full = True
                level = level[:max(0, MAX_LOADED - len(self.after))]
            self.after.update({i: [] for i in level})
            self._read([i for i in level if i > 0], Relationship.src_symbol_id)
            self._read([-i for i in level if i < 0], Relationship.src_file_id)
            level = sorted({r.to for i in level for r in self.after[i] if r.kind not in ENDS} - self.after.keys())

    def _read(self, ids: list[int], column) -> None:  # noqa: ANN001
        top = column is Relationship.src_file_id
        cols = (column, Relationship.dst_symbol_id, Relationship.kind, Relationship.confidence, Relationship.line, Relationship.provenance, Relationship.label, Relationship.src_file_id, Relationship.dst_file_id)
        for i in range(0, len(ids), 500):
            q = select(*cols).where(Relationship.version_id == self.g.v.id, column.in_(ids[i:i + 500]), Relationship.kind.in_(STEPS), Relationship.confidence >= SURE_ENOUGH, Relationship.dst_symbol_id.is_not(None))
            if top:
                q = q.where(Relationship.src_symbol_id.is_(None))
            seen: dict[tuple[int, int], Row] = {}
            for a, b, kind, sure, line, how, label, at, home in self.g.db.execute(q.order_by(Relationship.line, Relationship.confidence.desc(), Relationship.id)):
                if self.files[home][1] or how.startswith("event handler") and not top:
                    continue  # a click starts a flow of its own
                a = -a if top else a
                kind = "publishes" if kind == "calls" and how == "queued to run later in a worker" else kind
                have = seen.get((a, b))
                if have is not None:
                    if kind == "queries" and have.kind == "queries" and label != have.label:
                        have.label = "reads and writes" if label and have.label else ""
                    elif kind == "queries" and have.kind != "queries":  # Order(...) that is stored: the access says more than the call
                        have.kind, have.label, have.how, have.confidence = kind, label, how, sure
                    continue
                if len(self.after[a]) >= MAX_CALLS:
                    self.cut[a] += 1
                    continue
                seen[(a, b)] = row = Row(b, kind, sure, line, how, label, at)
                self.after[a].append(row)


def _walk(rows: _Rows, root: int) -> tuple[list[Step], int]:
    """(the steps in the order of the source, how many calls are not listed). Near steps are kept before far ones."""
    kept: dict[int, tuple[int, Row, int]] = {}
    level, cut = [root], rows.cut[root]
    for depth in range(1, DEPTH + 1):
        nxt = []
        for a in level:
            for r in rows.after.get(a, ()):
                if r.to == root or r.to in kept:
                    continue
                if len(kept) >= STEPS_SHOWN - 1:
                    cut += 1
                    continue
                kept[r.to] = (a, r, depth)
                if r.kind not in ENDS:
                    nxt.append(r.to)
                    cut += rows.cut[r.to]
        level = nxt
    cut += sum(1 for a in level for r in rows.after.get(a, ()) if r.to not in kept and r.to != root)
    below: dict[int, list[int]] = defaultdict(list)
    for to, (came, _, _) in kept.items():
        below[came].append(to)
    out: list[Step] = []
    stack = [(t, 1) for t in reversed(below[root])]
    while stack:
        to, came = stack.pop()
        out.append(Step(to, came, kept[to][1], kept[to][2]))
        number = len(out) + 1
        stack.extend((t, number) for t in reversed(below[to]))
    return out, cut


# ---- choosing and naming ------------------------------------------------------------------------
def words_of(name: str) -> str:
    """create_order and createOrder as words: Create order."""
    t = re.sub(r"[_\-.:]+", " ", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)).strip()
    t = " ".join(w if w.isupper() and len(w) > 1 else w.lower() for w in t.split())
    return t[:1].upper() + t[1:]


def _said(summary: str) -> str:
    """The first clause of a description, when it is short enough for a name."""
    t = re.split(r"(?<=[a-z0-9)`])[.;:](?=\s|$)|,\s|\s[–—-]\s|\s\(", summary.strip().replace("`", ""))[0].strip()
    return t[:1].upper() + t[1:] if 6 <= len(t) <= 70 and " " in t and not re.match(r"(?i)(see|alias|deprecated|todo|same as|override|returns? (?:true|false|none|self))\b", t) else ""


def _name(s: Start, about, owner: str, path: str) -> str:  # noqa: ANN001
    where = ""
    if s.kind == "endpoint" and s.addresses:
        first = s.addresses[0]
        methods = [a["method"] for a in s.addresses if a["path"] == first["path"]]
        others = len({a["path"] for a in s.addresses}) - 1
        where = f"{', '.join(dict.fromkeys(methods))} {first['path']}" + (f" and {others} more address{'es' if others > 1 else ''}" if others else "")
    if about is None:
        return where or (f"{path}: {s.said}" if s.said else path)
    title = _said(about.summary) if about.summary_source == "documentation" else ""
    plain = re.fullmatch(r"[\w$]+", about.name) is not None
    if not title and plain:
        title = words_of(about.name)
        if about.name.lower() in _GENERIC and s.kind != "command":
            title = f"{owner or path.rsplit('/', 1)[-1].rsplit('.', 1)[0]}: {title.lower()}"
    if s.kind == "endpoint":
        return f"{title}: {where}" if title else where
    title = title or about.name
    if s.kind == "command":
        command = s.said or about.name.replace("_", "-")
        return f"{words_of(command) if about.name == 'handle' and title == 'Handle' else title}: command {command}"
    if s.kind == "function":
        return f"{title}: {owner + '.' if owner else ''}{about.name}()" if plain else title
    return f"{title}: {s.said}" if s.said else title


def _heart(f: Flow) -> int:
    """The step directly below the start that most of the flow belongs to. 0 when no single one does."""
    tops: Counter = Counter()
    top_of: dict[int, int] = {1: 0}
    for i, s in enumerate(f.steps, 2):
        top_of[i] = s.to if s.came == 1 else top_of[s.came]
        tops[top_of[i]] += 1
    if not tops:
        return 0
    best, n = min(tops.items(), key=lambda x: (-x[1], x[0]))
    return best if n * 2 > len(f.steps) else 0


def _score(f: Flow) -> float:
    kinds = Counter(s.row.kind for s in f.steps)
    writes = any(s.row.kind == "queries" and "writes" in s.row.label for s in f.steps)
    sure = sum(s.row.confidence for s in f.steps) / len(f.steps) if f.steps else 1.0
    return round((math.log1p(len(f.steps)) + 0.6 * min(3, kinds["queries"]) + (0.8 if writes else 0) + 0.8 * min(2, kinds["requests"] + kinds["publishes"]) + (0.5 if f.services else 0)) * sure * (0.6 + 0.4 * f.start.sure), 4)


def _choose(flows: list[Flow], files: dict[int, tuple[str, bool, str]], left: Counter, library: bool) -> list[Flow]:
    """Drop what says nothing new, and put the rest in an order in which every kind, file and helper gets its turn."""
    through: dict[int, list[int]] = defaultdict(list)
    sets = [{f.start.root, *(s.to for s in f.steps)} for f in flows]
    for i, f in enumerate(flows):
        for s in f.steps:
            through[s.to].append(i)
    keep = []
    for i, f in enumerate(flows):
        if not f.steps and (f.start.kind in ("function", "start", "action") or library and f.start.kind == "event"):
            left["without steps"] += 1
        elif f.start.kind in ("function", "action", "start") and not f.cut and any(j != i and sets[i] <= sets[j] and (sets[i] != sets[j] or j < i) for j in through.get(f.start.root, ())[:200]):
            left["contained"] += 1
        else:
            keep.append(f)
    out: list[tuple[tuple, Flow]] = []
    for kind in KINDS:
        by_file: Counter = Counter()
        by_heart: Counter = Counter()
        rounds = []
        for f in sorted((f for f in keep if f.start.kind == kind), key=lambda f: (-f.score, files[f.start.file][0], f.start.line, f.start.root)):
            heart, path = _heart(f), files[f.start.file][0]
            if kind == "function" and heart and by_heart[heart] >= SAME_WORK:
                left["same work"] += 1
                continue
            rounds.append((f.start.beside, max(by_file[path] // 3, by_heart[heart] if heart else 0), -f.score, path, f.start.line, f.start.root, f))
            by_file[path] += 1
            by_heart[heart] += 1
        rounds.sort(key=lambda r: r[:6])
        place: Counter = Counter()
        for beside, *_, f in rounds:
            out.append(((beside, place[beside] / WEIGHT[kind], KINDS.index(kind)), f))
            place[beside] += 1
    out.sort(key=lambda x: x[0])
    return [f for _, f in out]


def build(g: RepoGraph) -> Catalogue:
    files, left = _files(g), Counter()
    starts = _starts(g, files, left)
    library = _is_library(g)
    judged = library or sum(s.kind != "start" for s in starts) < FEW_STARTS
    if judged:
        starts += _functions(g, files, {s.root for s in starts}, left)
    rows = _Rows(g, files)
    rows.load((s.root for s in starts if s.root), DEPTH + 1)
    cols = (Symbol.id, Symbol.name, Symbol.kind, Symbol.file_id, Symbol.start_line, Symbol.parent_id, Symbol.summary, Symbol.summary_source)
    about = {}
    roots = sorted(s.root for s in starts if s.root > 0)
    for i in range(0, len(roots), 500):
        about.update({r.id: r for r in g.db.execute(select(*cols).where(Symbol.id.in_(roots[i:i + 500])))})
    parents = sorted({r.parent_id for r in about.values() if r.parent_id})
    owners = {i: name for n in range(0, len(parents), 500) for i, name in g.db.execute(select(Symbol.id, Symbol.name).where(Symbol.id.in_(parents[n:n + 500])))}
    for s in starts:
        if s.root > 0:
            s.file, s.line = about[s.root].file_id, about[s.root].start_line
        elif s.root:
            s.file = -s.root
        s.beside = is_secondary(files[s.file][0]) or files[s.file][2] in SCRIPTS or files[s.file][0].endswith("-tpl")
    service: dict[str, list[str]] = defaultdict(list)
    for x in g.v.overview.get("external", []):
        for p in x["files"]:
            service[p].append(x["name"])
    flows = []
    for s in starts:
        steps, cut = _walk(rows, s.root) if s.root else ([], 0)
        path = files[s.file][0]
        used = {path, *(files[x.row.file][0] for x in steps)}
        f = Flow(s, steps, cut, services=tuple(sorted({n for p in used for n in service.get(p, ())})))
        f.score = _score(f)
        f.name = _name(s, about.get(s.root), owners.get(about[s.root].parent_id, "") if s.root > 0 else "", path)[:200]
        flows.append(f)
    flows = _choose(flows, files, left, library)
    through: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for i, f in enumerate(flows):
        if f.start.root > 0:
            through[f.start.root].append((i, 1))
        for n, x in enumerate(f.steps, 2):
            through[x.to].append((i, n))
    limits = [f"Calls that rest on an equal name only are not followed. {BLIND}"]
    if judged:
        limits.append("The source shows few places where something outside starts this code, so public functions that do much and are called by few stand beside the usual starts. That choice is a judgement.")
    if left["starts"]:
        limits.append(f"{left['starts']} more places where a flow starts were left out.")
    if rows.full:
        limits.append(f"The first {MAX_LOADED:,} functions were followed. Some flows are shorter than they really are.")
    return Catalogue(flows, dict(through), {k: v for k, v in sorted(left.items()) if v}, limits)


_ready = Bounded(4)
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def catalogue(g: RepoGraph) -> Catalogue:
    """The catalogue of this version, made at the first request."""
    key = (g.v.id, ENGINE_VERSION)
    if (hit := _ready.get(key)) is not None:
        return hit
    with _guard:
        lock = _locks.setdefault(g.v.id, threading.Lock())
    try:
        with lock:
            if (hit := _ready.get(key)) is None:
                hit = build(g)
                _ready.put(key, hit)
    finally:
        with _guard:
            _locks.pop(g.v.id, None)
    return hit


# ---- answers ---------------------------------------------------------------------------------------
def show(g: RepoGraph, c: Catalogue, chosen: list[int], detail: bool = True) -> list[dict]:
    """These flows, by place in the catalogue, as the interface receives them."""
    flows = [c.flows[i] for i in chosen]
    wanted = {i for f in flows for i in (f.start.root, *(s.to for s in f.steps)) if i > 0}
    known = g.load(wanted)
    g.load_files([*(f.start.file for f in flows), *(s.row.file for f in flows for s in f.steps)])
    begun = {f.start.root: f.id for f in c.flows if f.start.root} if flows else {}
    return [_flow(g, f, i + 1, known, begun, detail) for i, f in zip(chosen, flows, strict=True)]


def _flow(g: RepoGraph, f: Flow, rank: int, known: dict[int, Symbol], begun: dict[int, str], detail: bool) -> dict:
    root = known.get(f.start.root)
    path, line = g.file_by_id(f.start.file).path, f.start.line
    steps = [{"step": 1, "from": 0, "id": root.id if root is not None else None, "name": root.name if root is not None else path, "kind": root.kind if root is not None else "file", "path": path, "line": line, "at": path, "at_line": line,
              "how": "start", "does": "start", "label": f.start.said, "certainty": how_sure(f.start.sure), "continues": ""}]
    data: dict[str, dict] = {}
    events: dict[str, dict] = {}
    requests: dict[str, dict] = {}
    for n, s in enumerate(f.steps, 2):
        x, r = known[s.to], s.row
        does = ENDS.get(r.kind) or ("passed" if r.how == "passed as a value" and "dependency injection" not in r.label else "call")
        steps.append({"step": n, "from": s.came, "id": x.id, "name": x.name, "kind": x.kind, "path": g.file_by_id(x.file_id).path, "line": x.start_line, "at": g.file_by_id(r.file).path, "at_line": r.line, "how": r.how, "does": does, "label": r.label, "certainty": how_sure(r.confidence), "continues": begun.get(x.id, "") if does in ("request", "event") else ""})
        if does == "data":
            have = data.setdefault(x.name, {"name": x.name, "id": x.id, "access": r.label, "certainty": how_sure(r.confidence), "step": n})
            if have["access"] != r.label:
                have["access"] = "reads and writes" if have["access"] and r.label else ""
        elif does == "event":
            events.setdefault(r.label or x.name, {"name": r.label or x.name, "certainty": how_sure(r.confidence), "step": n})
        elif does == "request":
            requests.setdefault(r.label or x.name, {"name": r.label or x.name, "certainty": how_sure(r.confidence), "step": n})
    out = {"id": f.id, "rank": rank, "name": f.name, "kind": f.start.kind, "symbol": g.ref(root) if root is not None else {}, "path": path, "line": line, "addresses": f.start.addresses, "certainty": how_sure(f.start.sure), "note": f.start.note, "beside": f.start.beside, "length": len(steps), "more": f.cut,
           "touches": {"data": list(data.values()), "requests": list(requests.values()), "events": list(events.values()), "services": [{"name": s, "certainty": "inferred"} for s in f.services]}}
    return out | ({"steps": steps} if detail else {})


def listing(g: RepoGraph, symbol_id: int | None = None, kind: str = "", limit: int = 40, offset: int = 0) -> dict:
    """The main flows, or every flow that passes through a symbol with its place there."""
    c = catalogue(g)
    limits = list(c.limits)
    base = {"kinds": dict(Counter(f.start.kind for f in c.flows)), "left_out": c.left_out, "limits": limits}
    if symbol_id is None:
        chosen = [i for i, f in enumerate(c.flows) if not kind or f.start.kind == kind]
        return base | {"total": len(chosen), "offset": offset, "flows": show(g, c, chosen[offset:offset + limit])}
    s = g.symbol(symbol_id)
    at: dict[int, list[int]] = defaultdict(list)
    for i in dict.fromkeys(g._with_members(s)):
        for place, number in c.through.get(i, ()):
            at[place].append(number)
    chosen = sorted(i for i in at if not kind or c.flows[i].start.kind == kind)
    if not chosen:
        limits.insert(0, f"No flow in the catalogue passes through {s.name}. That does not show that it is unused: a flow lists at most {STEPS_SHOWN} steps, {DEPTH} calls deep.")
    flows = show(g, c, chosen[offset:offset + limit])
    for f, i in zip(flows, chosen[offset:offset + limit], strict=True):
        f["at"] = sorted(at[i])
    return base | {"symbol": g.ref(s), "total": len(chosen), "offset": offset, "flows": flows}


__all__ = ["Catalogue", "Flow", "build", "catalogue", "listing", "show", "words_of"]
