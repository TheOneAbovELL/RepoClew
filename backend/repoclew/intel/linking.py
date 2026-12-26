"""Cross-file linking: turns per-file facts into a relationship graph.

Every edge states how it was found (``provenance``) and how sure we are
(``confidence``). 1.0 is reserved for exact resolution through scope or imports.
Names that match several unrelated definitions are left unresolved.
"""

from __future__ import annotations

import bisect
import json
import marshal
import posixpath
import re
import sys
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache

from . import components, operations, pages, stored
from .common_names import is_common
from .config_links import link_config
from .configuring import link_settings, link_tests
from .connecting import link_events, link_guards
from .frameworks import external_service, join_path, norm_path
from .frameworks_more import link_frameworks, play_handler, router_of
from .languages import BY_ID
from .linkstate import FileLinks, LinkState, digest, edges_digest, flatten, remembered, short_digest
from .model import FUNCTION_KINDS, GIVEN, PARENT, CallRef, Edge, EndpointRef, ParsedFile, Symbol
from .requesters import Requesters
from .styles import _from_roots as style_roots
from .styles import candidates as style_candidates
from .styles import link_styles

SymRef = tuple[str, int]
Target = tuple[str, float, str]  # file, confidence, how it was found
Found = tuple[SymRef, float, str]  # symbol, confidence, how it was found
Stated = tuple[str, float, str, str]  # type name, confidence, how, file that states it
Receiver = tuple[str, SymRef | str | None, float, str]  # "type" | "module" | "foreign", what, confidence, how
FAMILY = {"javascript": "js", "jsx": "js", "typescript": "js", "tsx": "js", "c": "c", "cpp": "c",
          "java": "jvm", "kotlin": "jvm", "scala": "jvm"}
_DATA = {"json", "yaml", "toml", "xml", "ini", "env", "markdown"}  # nothing in them is called or inherited
_SAME_DIR = {"go", "java", "kotlin", "scala", "swift", "csharp", "terraform"}
_FQN = {"java", "kotlin", "scala", "csharp", "php"}
_BARE_MEMBERS = {"java", "csharp", "kotlin", "scala", "swift", "cpp", "dart", "ruby", "solidity", "elixir"}  # a class member needs no self or this
_SELF_ROOTS = {"self", "this", "cls", "$this", "Self", "static"}
_STEP = re.compile(r"(@{0,2}\$?[\w$]+[!?]?)(\((?:[^()]|\([^()]*\))*\))?((?:\[[^\[\]]*\])*)\??(\?\.|->|::|\.|\\|:|$)")
_RETURNS = re.compile(r"\)\s*(?:->|:)\s*(?:Promise<|Awaitable\[|Optional\[|&(?:mut )?|Option<|Result<|Box<dyn |\*|(?:\w+::)+(?=[A-Z]))*[\"']?(?:\w+\.)*([A-Z]\w+)")
_SAVES = {"add", "add_all", "save", "create", "persist", "insert", "merge", "bulk_create", "Add", "Create", "Save"}
_STDLIB = sys.stdlib_module_names
_PY_ROOT_FILES = {"pyproject.toml", "setup.py", "setup.cfg", "manage.py", "requirements.txt"}
SECONDARY_PATH = re.compile(r"^(?:[^/]+/)?(examples?|docs?|samples?|demos?|benchmarks?|bench|benchsuite|playground|fixtures|testdata|tutorials?|_examples)(/|$)", re.I)


@lru_cache(maxsize=1 << 17)
def is_test_path(path: str) -> bool:
    """Asked for every link, so up to a million times; the paths are few."""
    return TEST_PATH.search(path) is not None


@lru_cache(maxsize=1 << 17)
def is_beside(path: str) -> bool:
    return SECONDARY_PATH.search(path) is not None


_APP_WIDE = {"Django", "Django REST framework", "Laravel", "Rails", "Spring", "JAX-RS", "ASP.NET", "ASP.NET minimal API", "NestJS", "Next.js"}  # routes belong to the one application, wherever they are written
_TYPE_FAMILY = {**dict.fromkeys(("int", "Integer", "Int", "Int32", "int32_t", "short", "Short", "byte", "Byte"), "int"), **dict.fromkeys(("long", "Long", "Int64", "int64_t", "size_t"), "long"), **dict.fromkeys(("double", "Double", "decimal", "Decimal"), "double"),
                **dict.fromkeys(("float", "Float"), "float"), **dict.fromkeys(("string", "String", "CharSequence", "string_view", "QString"), "string"), **dict.fromkeys(("bool", "Boolean", "boolean", "Bool"), "bool"), **dict.fromkeys(("char", "Character", "Char"), "char")}
_NUMBERS = {"int", "long", "double", "float", "char"}
MAX_CHAIN = 40  # classes followed upwards from one class
_ONLY_NAME = "only definition with this name"
_HOLDS_FUNCTION = re.compile(r"=\s*(?!(?:await\s+)?(?:require|import)\b|new\s)[\w$.]+\s*(?:<.*?>)?(?:\.\w+)*\s*(?:\(|`)")
MAX_EXAMPLES, MAX_UNKNOWN = 5, 5000  # places shown for one cause, and names kept, most frequent first
_NO_DOUBT = EndpointRef("", "", 0)
_NO_LINKS = FileLinks()
MAX_NOTES = 150_000  # answers kept for other files before starting afresh, so that memory stays bounded
_FROM_FRAMEWORK = {"req", "res", "request", "response", "ctx"}  # usual names of what a handler receives
_MANY_OF = re.compile(r"\[\]|^\[|\b(?:list|List|Vec|Set|set|Collection|Iterable|Sequence|Array|Map|dict|Dict|IEnumerable|ICollection|IList|tuple|HashMap|HashSet|Seq|MutableList|vector|map|DbSet|Mapped\[list)\b")
_PARENTS = {"super", "base", "parent"}
MANY = 8  # possible targets listed for one call before it is left alone
_COMMON = {"get", "set", "map", "filter", "push", "pop", "append", "join", "split", "add", "remove", "find", "update", "delete", "close",
           "open", "read", "write", "format", "keys", "values", "items", "length", "size", "next", "then", "catch", "log", "print", "all",
           "first", "last", "sort", "reduce", "forEach", "each", "includes", "contains", "replace", "trim", "strip", "send", "json", "text",
           "exec", "execute", "query", "commit", "flush", "refresh", "run", "start", "stop", "init", "new", "of", "from", "to", "equals",
           "toString", "clone", "copy", "insert", "count", "index", "slice", "concat", "emit", "on", "off", "use", "call", "apply", "bind",
           "error", "info", "warn", "debug", "load", "save", "create", "build", "list", "match", "test", "parse", "encode", "decode"}
_COMMON_LOW = {x.lower() for x in _COMMON} | {"destroy", "lookup", "asref", "tostring", "header", "status", "end", "path", "name", "type", "clear", "reset", "unwrap", "done", "exists", "handle", "register", "check"}
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|specs|e2e|fixtures)(/|$)|(^|/)test_[^/]+$|[._-](test|spec)\.\w+$|(Test|Tests|Spec)\.(java|kt|cs|swift|scala)$|_test\.go$", re.I)


def _project(path: str) -> str:
    """The example or document folder that a file belongs to: ``examples/shop``. Empty for the product itself."""
    m = SECONDARY_PATH.match(path)
    return "/".join(path[: m.end()].rstrip("/").split("/") + path[m.end():].split("/")[:1]) if m else ""


_WRITES = re.compile(r"^(?:bulk_?)?(?:add|save|create|insert|update|upsert|delete|destroy|remove|persist|merge|store|replace|increment|decrement|touch|push|attach|detach|sync|truncate|drop|set|write|put|soft_?delete|force_?delete|find(?:_or_create|OrCreate|One_?And)|first_?or_?create|get_or_create|update_or_create|execute_?update|execute_?delete)(?:$|_|[A-Z]|by|all|many|one)", re.I)
_READS = re.compile(r"^(?:all|get|find|filter|where|first|last|select|query|count|exists?|exclude|order_?by|values|values_list|aggregate|annotate|take|skip|include|with|load|fetch|list|read|single|any|pluck|paginate|scalars?|scalar_one|in_bulk|search|iterator|latest|earliest|only|defer|prefetch_related|select_related|distinct|join|joins|group_?by|to_?list|as_?no_?tracking|limit|includes|order|find_?each|findAll|max|min|sum|avg|contains|stream)(?:$|_|[A-Z]|by|all|many|one)", re.I)


_INSTANCE = dict.fromkeys(("save", "asave", "delete", "adelete", "destroy", "update", "update_attribute", "update_attributes", "update_columns", "touch", "increment", "toggle", "forceDelete", "saveOrFail", "saveQuietly", "restore", "remove"), "writes") | \
    dict.fromkeys(("refresh_from_db", "arefresh_from_db", "reload", "refresh", "fresh"), "reads")  # what an object does to its own row
_SESSION = re.compile(r"(?:session|db|em|entity_?manager|manager|repo|repository|dao|tx|context|ctx)$", re.I)


def access(method: str) -> str:
    """Whether a method of a stored type reads or writes, as far as its name says. A get_or_create does both and counts as writing."""
    return "writes" if _WRITES.match(method) else "reads" if _READS.match(method) else ""


def _plain_type(raw: str) -> str:
    """``const std::string&`` -> ``string``: the bare name, brought to one spelling."""
    text = re.sub(r"<.*>", "", raw).strip()
    name = re.split(r"::|\.", re.sub(r"[?!&*\s]+$", "", text))[-1].split(" ")[-1]
    return "string" if name == "char" and "*" in text else f"{name}[]" if text.endswith("[]") else _TYPE_FAMILY.get(name, name)


def _accepts(given: str, wanted: str, lang: str) -> bool | None:
    """Whether a parameter takes an argument of this type. None when the names alone cannot tell."""
    families = set(_TYPE_FAMILY.values())
    if not given or not wanted or wanted in ("Object", "object", "Any", "any", "auto", "var", "dynamic") or re.fullmatch(r"[A-Z]\d?", wanted):
        return None
    if given == wanted:
        return True
    if given == "null":
        return None
    if given in families and wanted in families:
        return None if given in _NUMBERS and wanted in _NUMBERS else False
    return False if lang != "cpp" and (given in families) != (wanted in families) else None  # two classes may be related


def _first_type(text: str) -> str:
    """The type at the start of a list of parameters or type arguments."""
    depth = 0
    for i, ch in enumerate(text):
        if ch == ">" and text[i - 1: i] in ("-", "="):
            continue
        depth += (ch in "<([") - (ch in ">)]")
        if depth < 0 or depth == 0 and ch == ",":
            return text[:i].strip()
    return text.strip()


def _unwrapped(text: str) -> str:
    """``&'a mut Box<dyn Item>`` -> ``Item``: references and owners that methods are called through."""
    while True:
        short = re.sub(r"^(?:&\s*(?:'\w+\s+)?(?:mut\s+)?|dyn\s+|impl\s+|const\s+|struct\s+)|\s*[*&]+$", "", text.strip())
        m = re.match(r"^(?:\w+::)*(?:Box|Rc|Arc|Ref|RefMut|MutexGuard|Cow|unique_ptr|shared_ptr|weak_ptr|optional|reference_wrapper)<(?:'\w+,\s*)?(.*)>$", short)
        short = m[1] if m else short
        if short == text:
            return text
        text = short


def _go_result(signature: str, name: str, at: int) -> str:
    """The type of one of several results: ``func Make(w W) (c *Context, r *Engine)``."""
    rest = signature[signature.find(name) + len(name):]
    depth = 0
    for i, ch in enumerate(rest):
        depth += (ch == "(") - (ch == ")")
        if ch == ")" and depth == 0:
            m = re.match(r"\s*\((.*)\)\s*$", rest[i + 1:])
            parts = [x.strip() for x in m[1].split(",")] if m else []
            t = re.match(r"^(?:\w+\s+)?\*?(?:\w+\.)?([A-Z]\w*)$", parts[at]) if at < len(parts) else None
            return t[1] if t else ""
    return ""


def _address(value: str) -> tuple[str, bool] | None:
    """The address in ``"/api"`` or ``os.getenv("BASE", "/api")``, and whether it is only a default."""
    if m := re.match(r"[\"'`](/?[\w/\-.{}]*)[\"'`]\s*(?:[,;}]|as const|$)", value):
        return m[1], False
    m = re.match(r"(?:os\.(?:getenv|environ\.get)\([^,]+,|(?:process|import\.meta)\.env\.\w+\s*(?:\|\||\?\?)|\w*[eE]nv\w*\([^,]+,(?:\s*default\s*=)?)\s*[\"'](/[\w/\-.]*)[\"']", value)
    return (m[1], True) if m else None


def _default_note(expr: str) -> str:
    return f"from the default of {expr}, which the environment can change"


def _stub(s: Symbol) -> bool:
    """A Python ``@overload`` signature: it only informs type checkers and never runs."""
    return any(re.search(r"\boverload$", d) for d in s.meta.get("decorators", []))


@dataclass
class Endpoint:
    method: str
    path: str
    file: str
    line: int
    framework: str
    handler_name: str
    handler: SymRef | None = None
    confidence: float = 1.0
    host: str = ""
    note: str = ""  # why the address is not certain


@dataclass
class EntryPoint:
    file: str
    line: int
    kind: str
    why: str
    symbol: SymRef | None = None
    rank: int = 5


@dataclass
class LinkedRepo:
    edges: list[Edge] = field(default_factory=list)
    endpoints: list[Endpoint] = field(default_factory=list)
    entry_points: list[EntryPoint] = field(default_factory=list)
    external: dict[str, dict] = field(default_factory=dict)      # service name -> {category, files}
    packages: Counter = field(default_factory=Counter)           # third-party packages -> import count
    unresolved_requests: list[dict] = field(default_factory=list)
    sent: dict[str, list] = field(default_factory=dict)  # requests of files in which helpers are involved, as they really leave
    unresolved_calls: list[dict] = field(default_factory=list)  # {"file", "line", "text", "why"}: targets only known while running
    importance: dict[str, float] = field(default_factory=dict)
    unknown: dict[str, dict[str, dict]] = field(default_factory=dict)  # name -> cause -> {"count", "examples": [{"path", "line"}]}: member calls without a target
    outside: dict[str, int] = field(default_factory=dict)              # name -> calls that go to code outside the repository; names defined here only
    state: LinkState = field(default_factory=LinkState)  # hand it to the next link() of the same repository
    changed: set[str] = field(default_factory=set)       # source files whose edges differ from the prior state
    full: bool = True
    reason: str = ""                                     # why every file was resolved again
    relinked: int = 0                                    # files whose calls were resolved in this run

    def by_file(self) -> dict[str, list[Edge]]:
        out: dict[str, list[Edge]] = defaultdict(list)
        for e in self.edges:
            out[e.src_file].append(e)
        return dict(out)
_OUTSIDE = {"std", "java", "javax", "System", "boost", "kotlin", "core", "alloc"}  # names of standard libraries before a type


class Linker:
    """Resolves names across files.

    Imports and inheritance are worked out for the whole repository every time. Calls take longer, so they are kept
    from one version to the next: while a file is resolved, every fact it relies on is noted in ``self._deps``, and
    it is resolved again only when one of those facts has changed. A method that reads what another file or the whole
    repository says has to note that. ``linkstate`` explains the facts.
    """

    def __init__(self, files: dict[str, ParsedFile], configs: dict[str, str] | None = None, prior: LinkState | None = None, digests: dict[str, str] | None = None, index: object | None = None):
        self.index = index  # what a compiler knows about this version, see run()
        self._merged: set[str] = set()
        self.files, self.configs, self.prior, self.digests = files, configs or {}, prior, digests or {}
        for path, pf in files.items():
            components.named(path, pf)
        self.out = LinkedRepo()
        self.paths = set(files)
        self.code = {p: pf for p, pf in files.items() if pf.language not in _DATA}  # reading the symbols of the others is slow and tells nothing
        self.dir = {p: posixpath.dirname(p) for p in files}
        self.fam = {p: FAMILY.get(pf.language, pf.language) for p, pf in files.items()}
        self._deps: set = set()
        self._memos: dict = {}  # answers that many files ask for
        self._near: dict = {}   # answers that only matter to the file at hand
        self._local_names: dict[str, set[str]] = {}
        self._facts: dict[str | tuple, int] = {}  # number of each fact that some file rests on
        self._values = b""  # their present values, eight bytes each, as far as they had numbers before
        self._include_sets: dict[str, set[str]] = {}
        self._busy: set[tuple] = set()  # what is being worked out right now, so that two values that name each other end
        self._given_prefix: dict[tuple[str, str], str] = {}  # router -> its prefix, when a constant or a setting holds it
        self._from_default: dict[tuple[str, str], str] = {}
        self.routes: list[tuple] = []  # (endpoint, what the parser noted about it, file)
        self.mounted: dict[tuple[str, str], list] = {}
        self._handed_to: dict[tuple[int | None, str], str] = {}  # stored types given to a function of the ORM: select(Order)
        self._later: set[tuple[int | None, str]] = set()  # functions given to a queue, which runs them at another time
        self._outer: dict[str, str] = {}
        self._python_imports: dict[tuple, list[Target]] = {}
        self._all_names: dict[str, set[str] | None] = {}
        self._class_of: dict[tuple[str, int | None], int | None] = {}  # function -> the class to look from
        self._tests: dict[str, tuple[bool, bool]] = {}
        self._params: dict[SymRef, set[str]] = {}
        self._handed: list[tuple[SymRef, SymRef, str]] = []
        self._unknown: list[dict] = []
        self._interfaces: dict[tuple[str, bool], str] = {}
        self._scoped_names: dict[tuple[str, str], dict[str, list[SymRef]]] = {}
        self.partial: dict[tuple[str, str, str], dict[str, SymRef]] = {}  # (family, folder, type) -> methods written outside their type
        self.by_base: dict[str, list[str]] = defaultdict(list)
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for p in files:
            self.by_base[posixpath.basename(p)].append(p)
            self.by_dir[self.dir[p]].append(p)
        self.top: dict[str, dict[str, int]] = {}            # path -> top-level name -> index
        self.members: dict[SymRef, dict[str, int]] = {}      # type -> member name -> index
        self.names: dict[tuple[str, str], list[SymRef]] = defaultdict(list)  # (family, name) -> symbols
        self.fqn: dict[str, list[SymRef]] = defaultdict(list)
        self.packages: dict[str, list[str]] = defaultdict(list)
        self.models: dict[str, SymRef] = {}
        self.bindings: dict[str, dict[str, tuple[str, str]]] = {}
        self.wildcards: dict[str, list[str]] = defaultdict(list)
        self.reexports: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
        self.base_types: dict[SymRef, list[SymRef]] = defaultdict(list)
        self.derived: dict[SymRef, list[SymRef]] = defaultdict(list)
        self.replaced_by: dict[SymRef, list[SymRef]] = defaultdict(list)
        self.same: dict[tuple[str, int | None, str], list[int]] = defaultdict(list)  # (file, holder, name) -> every definition
        self.object_members: dict[str, dict[str, int]] = defaultdict(dict)  # file -> functions of the object it exports
        self.foreign: dict[str, set[str]] = defaultdict(set)  # file -> names that come from outside the repository
        self.unsure: dict[str, set[str]] = defaultdict(set)  # file -> names imported from more than one place
        self.either: list[tuple[str, str, str, str]] = []
        self.ties: list[SymRef] = []  # other versions that fit the last resolved call equally well
        self.loose: dict[str, set[str]] = defaultdict(set)  # file -> names of modules loaded by a string while running
        self.container = {face: made for pf in files.values() for face, made in pf.bindings.items()}  # interface -> class a container creates
        self.stores = {name: kind for pf in self.code.values() for s in pf.symbols if s.kind == "class" and any("DbContext" in b for b in s.bases) for name, kind in s.meta.get("repos", {}).items()}
        self.has_stores = any("repos" in s.meta or "entity" in s.meta for pf in self.code.values() for s in pf.symbols)
        self.next_marks = {"next.config" for raw in self.configs.values() if '"next"' in raw}
        self._from = ""  # file of the call that is being resolved
        self._applications: dict[str, set[str]] = {}
        self._registrars: set[tuple[str, int, SymRef | None]] = set()  # routes whose handler is unknown: only the function that registers them is
        self.scoped: dict[SymRef, dict[str, tuple[str, str]]] = defaultdict(dict)  # function -> names imported inside it
        self._starts: dict[str, tuple[list[int], list[int]]] = {}
        self.crates: dict[str, str] = {}
        self._index()
        self._read_configs()

    # -- indexing ----------------------------------------------------------
    def _index(self) -> None:
        tables: list[tuple[str, SymRef]] = []  # a migration creates the table, but the code works with the model of the same name
        stored.settle(self.files)
        self.top = dict.fromkeys(self.files, {})
        for path, pf in self.code.items():
            fam = FAMILY.get(pf.language, pf.language)
            top: dict[str, int] = {}
            owners = {s.name: i for i, s in enumerate(pf.symbols) if s.kind not in FUNCTION_KINDS | {"variable", "impl"}}
            if fam == "js":  # functions can be hung on any object: app.use = function, View.prototype.lookup = function
                for i, s in enumerate(pf.symbols):
                    if s.parent is None and "owner" not in s.meta:
                        owners.setdefault(s.name, i)
            for i, s in enumerate(pf.symbols):
                if s.kind in ("key", "heading", "selector", "element", "stage", "section") or "callback" in s.meta:  # nothing can call it by name
                    continue
                parent = pf.symbols[s.parent] if s.parent is not None else None
                if parent is None and "owner" not in s.meta or parent is not None and parent.kind in ("namespace", "module"):
                    if s.kind != "impl" and not s.meta.get("route"):  # a function written inside a route has no name outside it
                        if pf.language == "python" and s.name in top and s.kind != "variable" and not _stub(s):
                            if s.meta.get("conditional"):  # which branch ran is decided while loading
                                self.unsure[path].add(s.name)
                                if pf.symbols[top[s.name]].kind == "variable":  # wrap = None, and a function in one branch
                                    top[s.name] = i
                            else:
                                top[s.name] = i  # a second definition replaces the first
                        top.setdefault(s.name, i)
                holder = s.parent
                if s.meta.get("owner") in owners and (holder is None or fam == "js"):
                    holder = owners[s.meta["owner"]]
                if fam == "js" and s.meta.get("owner") == "default":
                    self.object_members[path].setdefault(s.name, i)
                if s.kind in FUNCTION_KINDS and not any("overload" in d for d in s.meta.get("decorators", [])):
                    self.same[(path, holder, s.name)].append(i)
                if holder is not None:
                    h = pf.symbols[holder]
                    if h.kind == "impl":
                        holder = owners.get(h.name, holder)
                    if pf.language == "python" and s.kind in FUNCTION_KINDS and not _stub(s) and not any(re.search(r"\.(setter|deleter|getter)$", d) for d in s.meta.get("decorators", [])):
                        self.members.setdefault((path, holder), {})[s.name] = i
                    for name in s.meta.get("also") or [s.name]:
                        self.members.setdefault((path, holder), {}).setdefault(name, i)
                self.names[(fam, s.name)].append((path, i))
                if "owner" in s.meta:
                    self.partial.setdefault((fam, self.dir[path], s.meta["owner"]), {}).setdefault(s.name, (path, i))
                if s.meta.get("model"):
                    for name in (s.name.lower(), str(s.meta.get("table", "")).lower()):
                        if pf.language == "sql" or pf.language == "prisma" and "/migrations/" in path:  # an old copy of the schema
                            tables.append((name, (path, i)))
                        else:
                            self.models.setdefault(name, (path, i))
                if pf.language in _FQN and (s.parent is None or parent is not None and parent.kind == "namespace"):
                    sep = "\\" if pf.language == "php" else "."
                    self.fqn[f"{pf.package}{sep}{s.name}" if pf.package else s.name].append((path, i))
            self.top[path] = top
            if pf.package:
                self.packages[pf.package].append(path)
        for name, ref in tables:
            self.models.setdefault(name, ref)

    def _read_configs(self) -> None:
        self.go_modules: list[tuple[str, str]] = []
        self.ts_paths: list[tuple[str, str, str]] = []  # (config dir, alias prefix, target prefix)
        self.workspaces: dict[str, str] = {}
        for path, raw in self.configs.items():
            base, folder = posixpath.basename(path), posixpath.dirname(path)
            if base == "Cargo.toml" and (m := re.search(r"^\[package\]\s*$(?:\n(?!\[).*)*?\nname\s*=\s*\"([^\"\n]+)", raw, re.M)):
                self.crates[m[1].replace("-", "_")] = folder
            elif base == "go.mod" and (m := re.search(r"^module\s+(\S+)", raw, re.M)):
                self.go_modules.append((m[1], folder))
            elif base in ("tsconfig.json", "jsconfig.json") or re.match(r"tsconfig\..+\.json$", base):
                data = _loose_json(raw)
                opts = data.get("compilerOptions") or {}
                root = posixpath.normpath(posixpath.join(folder, opts.get("baseUrl") or "."))
                for alias, targets in (opts.get("paths") or {}).items():
                    if targets:
                        self.ts_paths.append((folder, alias.rstrip("*"), posixpath.normpath(posixpath.join(root, targets[0].rstrip("*")))))
            elif base == "package.json" and (name := _loose_json(raw).get("name")):
                self.workspaces[name] = folder

    # -- import resolution ---------------------------------------------------
    def _pick(self, base: str, exts: tuple[str, ...]) -> str | None:
        base = posixpath.normpath(base)
        if base == ".":
            return next((f"index{e}" for e in exts if f"index{e}" in self.paths), None)
        for cand in (base, *(base + e for e in exts), *(f"{base}/index{e}" for e in exts if e.startswith("."))):
            if cand in self.paths:
                return cand
        stem, ext = posixpath.splitext(base)
        if ext in (".js", ".jsx", ".mjs"):  # TypeScript sources imported by their output name
            for e in (".ts", ".tsx"):
                if stem + e in self.paths:
                    return stem + e
        return None

    def _suffix(self, tail: str, near: str) -> str | None:
        hits = [p for p in self.by_base.get(posixpath.basename(tail), []) if p == tail or p.endswith("/" + tail)]
        if len(hits) > 1:
            best = max(len(posixpath.commonpath([h, near])) if "/" in h and "/" in near else 0 for h in hits)
            hits = [h for h in hits if (len(posixpath.commonpath([h, near])) if "/" in h and "/" in near else 0) == best]
        return hits[0] if len(hits) == 1 else None

    def _package_parent(self, folder: str) -> str:
        """The folder that holds the outermost package this folder belongs to."""
        if folder not in self._outer:
            above = folder
            while above and f"{above}/__init__.py" in self.paths:
                above = above.rpartition("/")[0]
            self._outer[folder] = above
        return self._outer[folder]

    @cached_property
    def python_roots(self) -> dict[str, float]:
        """Folders that absolute imports start from, with how sure we are."""
        roots: dict[str, float] = {"": 1.0, "src": 1.0}
        for p in self.paths | set(self.configs):
            if posixpath.basename(p) in _PY_ROOT_FILES:
                folder = posixpath.dirname(p)
                roots[folder] = roots[posixpath.join(folder, "src")] = 1.0
        for p in self.by_base.get("__init__.py", []):
            roots.setdefault(self._package_parent(posixpath.dirname(p)), 0.8)
        return roots

    @cached_property
    def _python_homes(self) -> dict[str, set[str]]:
        """Name of a Python module or package -> the folders it stands in."""
        out: dict[str, set[str]] = defaultdict(set)
        done = set()
        for p in self.paths:
            stem, ext = posixpath.splitext(p)
            while ext in (".py", ".pyi") and stem and stem not in done:
                done.add(stem)
                folder, _, name = stem.rpartition("/")
                out[name].add(folder)
                stem = folder
        return out

    def _python(self, path: str, module: str, names: list[str]) -> list[Target]:
        folder = path.rpartition("/")[0]
        key = folder, module, tuple(names)
        if key not in self._python_imports:
            self._python_imports[key] = self._search_python(path, folder, module, names)
        return self._python_imports[key]

    def _search_python(self, path: str, folder: str, module: str, names: list[str]) -> list[Target]:
        """Follow Python's own search order. A file inside a package never sees its neighbours by a bare name."""
        dots, tail = len(module) - len(module.lstrip(".")), module.lstrip(".").replace(".", "/")

        def at(root: str) -> list[str]:
            base = f"{root}/{tail}".strip("/")
            inside = f"{base}/" if base else ""
            main = next((c for c in (f"{inside}__init__.py", f"{base}.py", f"{base}.pyi") if c in self.paths), None)
            subs = [c for n in names if n != "*" and (main is None or n not in self.top[main])
                    for c in (f"{inside}{n}.py", f"{inside}{n}/__init__.py") if c in self.paths]
            return list(dict.fromkeys([*subs, *([main] if main else [])]))

        if dots:
            for _ in range(dots - 1):
                folder = posixpath.dirname(folder)
            return [(f, 1.0, "module path") for f in at(folder)]
        head = tail.split("/")[0]
        if not head or head in sys.builtin_module_names:
            return []
        standard = head in _STDLIB
        in_package = posixpath.join(folder, "__init__.py") in self.paths
        homes = self._python_homes.get(head, ())
        if not in_package and (found := at(folder)):
            return [(f, 0.95 if standard else 1.0, "beside this script") for f in found]
        home, near = self._package_parent(folder), lambda root: len(posixpath.commonpath([root, folder])) if root and folder else 0
        roots = self.python_roots | ({home: 1.0} if in_package else {})
        hits = [(root, conf, found) for root, conf in roots.items() if root in homes and (conf == 1.0 or not standard) and (found := at(root))]
        if hits:
            root, conf, found = max(hits, key=lambda h: (h[0] == home, h[1], near(h[0]), -len(h[0])))
            if standard:
                return [(f, 0.7, "same name as a standard library module") for f in found]
            if root != home and any(h[2] != found and h[1] >= conf and near(h[0]) == near(root) for h in hits):
                conf = 0.7
            return [(f, conf, "module path from an import root" if conf == 1.0 else "module path from a likely import root") for f in found]
        while folder and not standard:  # no __init__.py anywhere: some folder above is where the program is started
            folder = posixpath.dirname(folder)
            if found := at(folder):
                return [(f, 0.85, "module path from a folder above") for f in found]
        hit = self._suffix(tail + ".py", path) if "/" in tail and not standard else None
        return [(hit, 0.8, "matching module suffix")] if hit else []

    def resolve_module(self, path: str, pf: ParsedFile, module: str, names: list[str]) -> list[tuple[str, float, str]]:
        """Return [(target file, confidence, how)]."""
        lang, folder = pf.language, posixpath.dirname(path)
        if lang == "python":
            return self._python(path, module, names)
        if FAMILY.get(lang) == "js" or lang in ("vue", "svelte", "astro"):
            exts = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro", ".json", ".d.ts", ".css")
            if module.startswith("."):
                hit = self._pick(posixpath.join(folder, module), exts)
                return [(hit, 1.0, "relative path")] if hit else []
            for cfg_dir, alias, target in sorted(self.ts_paths, key=lambda t: -len(t[1])):
                if alias and module.startswith(alias) and (not cfg_dir or path.startswith(cfg_dir + "/")) and \
                        (hit := self._pick(posixpath.join(target, module[len(alias):]), exts)):
                    return [(hit, 1.0, "tsconfig path alias")]
            for name, ws in self.workspaces.items():
                if module == name or module.startswith(name + "/"):
                    rest = module[len(name) + 1:]
                    for b in ([f"{ws}/{rest}", f"{ws}/src/{rest}"] if rest else [f"{ws}/src/index", f"{ws}/index"]):
                        if hit := self._pick(b.lstrip("/"), exts):
                            return [(hit, 0.95, "workspace package")]
            if module == "$lib" or module.startswith("$lib/"):  # SvelteKit
                root = path[: path.find("src/")] if path.startswith("src/") or "/src/" in path else ""
                hit = self._pick(posixpath.join(root, "src/lib", module[5:]), exts)
                return [(hit, 0.95, "SvelteKit $lib alias")] if hit else []
            if re.match(r"[a-zA-Z][\w-]*(?:/|$)", module):  # import { Button } from "components", with src as a root
                first, r = module.split("/")[0], folder
                while True:
                    base = f"{r}/src".lstrip("/")
                    if any(d == f"{base}/{first}" or d.startswith(f"{base}/{first}/") for d in self.by_dir) or self._pick(f"{base}/{first}", exts):
                        if hit := self._pick(f"{base}/{module}", exts):
                            return [(hit, 0.85, "folder in src")]
                        break
                    if not r:
                        break
                    r = posixpath.dirname(r)
            if module.startswith(("@/", "~/")):
                r = folder
                while True:
                    for b in (f"{r}/src/{module[2:]}", f"{r}/{module[2:]}"):
                        if hit := self._pick(b.lstrip("/"), exts):
                            return [(hit, 0.85, "conventional @/ alias")]
                    if not r:
                        return []
                    r = posixpath.dirname(r)
            return []
        if lang == "go":
            for mod, root in self.go_modules:
                if module == mod or module.startswith(mod + "/"):
                    d = posixpath.normpath(posixpath.join(root, module[len(mod):].strip("/")))
                    d = "" if d == "." else d
                    return [(p, 1.0, "Go module path") for p in self.by_dir.get(d, []) if p.endswith(".go") and not p.endswith("_test.go")]
            if not self.go_modules and "/" in module and "." not in module.split("/")[0]:  # a part of a project, without its go.mod
                tail = module.split("/", 1)[1]
                found = [d for d in self.by_dir if (d == tail or d.endswith("/" + tail)) and any(p.endswith(".go") for p in self.by_dir[d])]
                if len(found) == 1:
                    return [(p, 0.85, "folder of this name") for p in self.by_dir[found[0]] if p.endswith(".go") and not p.endswith("_test.go")]
            return []
        if lang in _FQN and not module.startswith("./"):
            sep = "\\" if lang == "php" else "."
            if names == ["*"]:
                return [(p, 0.9, "package import") for p in self.packages.get(module, []) if p != path][:40]
            hits = self.fqn.get(module) or [h for n in names for h in self.fqn.get(f"{module}{sep}{n}", [])] or \
                self.fqn.get(module.rpartition(sep)[0], [])
            return [(p, 1.0, "qualified name") for p in dict.fromkeys(h[0] for h in hits)]
        if lang == "rust":
            return self._rust(path, folder, module, names)
        if lang == "elixir":
            return [(p, 1.0, "name of the module") for p in self._elixir_modules.get(module, ()) if p != path][:1]
        if lang == "solidity":
            hit = self._pick(posixpath.join(folder, module), (".sol",)) if module.startswith(".") else self._pick(module, (".sol",))
            far = hit or self._suffix(re.sub(r"^@?[\w\-]+/", "", module) if module.startswith("@") else module, path) or self._suffix(module.split("/contracts/", 1)[-1], path)
            return [(far, 1.0 if hit else 0.85, "relative path" if hit else "unique file name")] if far else []
        if lang == "dart" and module.startswith("package:"):
            hit = self._suffix("lib/" + module.split("/", 1)[-1], path)
            return [(hit, 0.95, "package path")] if hit else []
        if module.startswith(("http:", "https:", "//", "dart:")):
            return []
        if lang == "scss":
            near = next((c for c in style_candidates(folder, module) if c in self.paths), None)
            far = near or next((c for c in style_roots(self, module) if c in self.paths), None)
            return [(near, 1.0, "relative path")] if near else [(far, 0.85, "path from a style folder")] if far else []
        exts = {"ruby": (".rb",), "lua": (".lua", "/init.lua"), "css": (".css", ".scss"), "powershell": (".ps1", ".psm1")}.get(lang, ())
        rel = self._pick(posixpath.join(folder, module), exts)
        if rel:
            return [(rel, 1.0, "relative path")]
        if lang in ("c", "cpp", "ruby", "lua", "proto", "php", "html"):
            tail = posixpath.normpath(module).lstrip("./")
            for e in ("", *exts):
                if tail and (hit := self._suffix(tail + e, path)):
                    return [(hit, 0.85, "unique file name")]
        return []

    @cached_property
    def _elixir_modules(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for p, pf in self.files.items():
            for s in pf.symbols if pf.language == "elixir" else ():
                if (name := s.meta.get("module")) and p not in out[name]:
                    out[name].append(p)
        return out

    def _rust(self, path: str, folder: str, module: str, names: list[str], level: int = 0) -> list[tuple[str, float, str]]:
        stem = posixpath.splitext(posixpath.basename(path))[0]
        own = folder if stem in ("main", "lib", "mod") else posixpath.join(folder, stem)
        parts = module.split("::")
        if parts[0] == "mod":
            for c in (f"{own}/{parts[1]}.rs", f"{own}/{parts[1]}/mod.rs"):
                if c.lstrip("/") in self.paths:
                    return [(c.lstrip("/"), 1.0, "mod declaration")]
            return []
        root = own
        if parts[0] == "crate":
            root = folder
            while root and not any(f"{root}/{r}.rs" in self.paths for r in ("main", "lib")):
                root = posixpath.dirname(root)
        elif parts[0] == "super":
            root = posixpath.dirname(own)
        elif parts[0] in self.crates:
            root = posixpath.join(self.crates[parts[0]], "src")
        elif parts[0] != "self":
            if not any(c.lstrip("/") in self.paths for c in (f"{own}/{parts[0]}.rs", f"{own}/{parts[0]}/mod.rs")):
                return []
            parts = ["self", *parts]  # use check::verify, beside "mod check"
        segs = parts[1:] + [n for n in names if n != "*"]
        for i in range(len(segs), 0, -1):
            base = "/".join(filter(None, [root, *segs[:i]]))
            for c in (base + ".rs", base + "/mod.rs"):
                if c in self.paths:
                    return [(c, 1.0, "crate path")]
        if parts[0] in self.crates and segs and level < 6 and (lib := posixpath.join(root, "lib.rs")) in self.paths:  # a crate that only passes other crates on
            behind = next((i.module for i in self.files[lib].imports for local, orig in i.aliases.items() if local == segs[0] and orig == "*" and i.module in self.crates), None)
            if behind and behind != parts[0]:
                return self._rust(path, folder, "::".join([behind, *parts[2:]]), names if len(parts) > 1 else [n for n in names if n != segs[0]], level + 1)
        entry = [posixpath.join(root, c) for c in ("lib.rs", "main.rs")] if parts[0] in self.crates or parts[0] == "crate" else []
        return next(([(c, 1.0, "crate path")] for c in entry if c in self.paths), [])  # an item of the crate itself

    def link_imports(self) -> None:
        self._link_imports()
        for path, local, main, orig in self.either:  # a package can offer a name that is also the name of one of its files
            if self._exported(main, orig):
                self.bindings[path][local] = (main, orig)

    def _link_imports(self) -> None:
        for path, pf in self.files.items():
            binds: dict[str, tuple[str, str]] = {}
            done: set[str] = set()
            for imp in pf.imports:
                targets = self.resolve_module(path, pf, imp.module, [n for n in imp.names if n not in ("*", "default")] if imp.names != ["*"] else ["*"])
                targets = [t for t in targets if t[0] != path]
                if imp.kind == "dynamic" and pf.language == "python":
                    targets = [(t, min(conf, 0.85), "module named in a string") for t, conf, _ in targets]
                    self.loose[path] |= set(imp.aliases)
                inside = self._around(path, imp.line) if pf.language in ("python", "rust") else None
                if not targets:
                    self._external(path, pf, imp.module)
                    for local in imp.aliases:
                        if pf.language == "rust" and local in self.top[path] and imp.module.startswith(("super", "self", "crate")):
                            continue  # mod tests { use super::Item; }: it is the one in this file
                        if inside is not None:
                            self.scoped[(path, inside)].setdefault(local, ("", ""))  # from outside, and only known here
                            continue
                        (self.unsure if local in binds else self.foreign)[path].add(local)
                    continue
                for t, conf, how in targets:
                    if t not in done:
                        done.add(t)
                        self.out.edges.append(Edge("imports", path, t, line=imp.line, confidence=conf, provenance=how, label=imp.module.removeprefix("./")))
                main = targets[-1][0]
                for local, orig in imp.aliases.items():
                    target = main
                    for t, _, _ in targets:
                        stem = posixpath.splitext(posixpath.basename(t))[0]
                        if stem == "__init__" and (t != main or imp.module.split(".")[-1] != orig):  # a package is called after its folder
                            stem = posixpath.basename(posixpath.dirname(t))
                        if pf.language == "python" and stem == orig and orig not in self.top[main]:
                            self.either.append((path, local, main, orig))
                            target, orig = t, "*"
                            break
                        if orig in self.top[t]:
                            target = t
                            break
                    if inside is not None:
                        self.scoped[(path, inside)][local] = target, orig
                        if pf.language == "python":
                            if orig == "*" and "." in local and (root := self._python(path, local.split(".")[0], [])):
                                self.scoped[(path, inside)].setdefault(local.split(".")[0], (root[-1][0], "*"))
                            continue  # the rest of the file does not see it
                    if local in self.foreign[path] or binds.get(local, (target, orig)) != (target, orig):
                        self.unsure[path].add(local)
                        self.foreign[path].discard(local)
                    binds.setdefault(local, (target, orig))
                    if pf.language == "python" and orig == "*" and "." in local:
                        root = self._python(path, local.split(".")[0], [])  # "import flask.views" makes the name flask available
                        if root:
                            binds.setdefault(local.split(".")[0], (root[-1][0], "*"))
                if imp.names == ["*"] or pf.language in ("ruby", "c", "cpp", "dart", "bash", "powershell", "r", "php") and not imp.aliases:
                    self.wildcards[path] += [t[0] for t in targets]
                if imp.kind == "reexport":
                    self.reexports[path].append((main, dict(imp.aliases)))
                elif imp.names == ["*"] and pf.language in ("python", "rust", "solidity"):
                    self.reexports[path].append((main, {}))
            self.bindings[path] = binds

    def _external(self, path: str, pf: ParsedFile, module: str) -> None:
        if module.startswith((".", "crate", "self", "super", "mod::", "@/", "~/")) or not module:
            return
        if svc := external_service(module):
            entry = self.out.external.setdefault(svc[0], {"category": svc[1], "files": []})
            if path not in entry["files"]:
                entry["files"].append(path)
        name = module
        if FAMILY.get(pf.language) == "js":
            name = "/".join(module.split("/")[: 2 if module.startswith("@") else 1])
        elif pf.language in ("python", "rust"):
            name = re.split(r"[.:]", module)[0]
        self.out.packages[name] += 1

    # -- name resolution -----------------------------------------------------
    def _fam(self, path: str) -> str:
        return self.fam[path]

    @remembered("_memos")
    def _exported(self, path: str, name: str) -> SymRef | None:
        """What a file offers under a name, followed through any number of re-exporting files."""
        return self._offers(path, name, frozenset())

    def _offers(self, path: str, name: str, seen: frozenset) -> SymRef | None:
        if (path, name) in seen or len(seen) > 12:
            return None
        pf, seen = self.files[path], seen | {(path, name)}
        self._deps.add(path)
        if name == "default":
            local = pf.exports.get("default") or pf.default_export
            if not local:
                self._deps.add(("reexports", path))
                return next((hit for t, aliases in self.reexports.get(path, []) if not aliases or "default" in aliases
                             if (hit := self._offers(t, aliases.get("default", "default"), seen))), None)
        else:
            if name in self.object_members[path]:
                return path, self.object_members[path][name]
            local = pf.exports.get(name, name)
        if local in self.top[path]:
            return path, self.top[path][local]
        hub = self.top[path].get(pf.exports.get("default", "")) if name != "default" else None
        if hub is not None and name in self.members.get((path, hub), {}):  # app.use = ...; module.exports = app
            return path, self.members[(path, hub)][name]
        self._deps.add(("name", path, local))
        if local in self.bindings.get(path, {}):
            target, orig = self.bindings[path][local]
            if orig == "*" and self._fam(path) != "js":
                return None
            return self._offers(target, "default" if orig == "*" else orig, seen)
        self._deps.add(("reexports", path))
        for target, aliases in reversed(self.reexports.get(path, [])):
            if (name in aliases or not aliases) and (hit := self._offers(target, aliases.get(name, name), seen)):
                return hit
        return None

    @remembered("_memos")
    def _module_behind(self, path: str, name: str) -> str | None:
        """The file that a name of a module stands for: ``exports.pets = require("./pets")``, ``export * as pets``, ``from . import pets``."""
        return self._passed_on(path, name, set())

    def _passed_on(self, path: str, name: str, seen: set) -> str | None:
        if (path, name) in seen or len(seen) > 40:
            return None
        seen.add((path, name))
        local = self.files[path].exports.get(name, name)
        self._deps |= {path, ("name", path, local), ("reexports", path)}
        found = self.bindings.get(path, {}).get(local)
        for target, aliases in reversed(self.reexports.get(path, [])) if not found else ():
            if name in aliases:
                found = target, aliases[name]
                break
            if not aliases and (deeper := self._passed_on(target, name, seen)):
                return deeper
        if not found or not found[0]:
            return None
        return found[0] if found[1] == "*" else self._passed_on(*found, seen)

    def lookup(self, path: str, name: str, near: int | None = None) -> Found | None:
        """Resolve a bare name as seen from ``path``."""
        if near is not None and self.fam[path] in ("python", "js") and name not in self._varying(path):
            near = None
        return self._looked_up(path, name, near)

    @remembered("_near")
    def _looked_up(self, path: str, name: str, near: int | None) -> Found | None:
        self._deps |= {path, ("name", path, name)}
        hit = self._lookup(path, name, near)
        if hit and name in self.unsure[path] and hit[2] in ("import", "same file"):
            return hit[0], 0.7, "imported in more than one place"
        if hit and self.fam[path] == "c" and "declaration" in self.sym(hit[0]).meta:
            return self._body_of(hit[0]), hit[1], hit[2]
        return hit

    def _through_includes(self, path: str, name: str) -> list[SymRef]:
        """C and C++ see every name of every file that is included, also through other headers."""
        seen = self._included(path)
        return [r for r in self.names.get(("c", name), ()) if r[0] in seen and self.top[r[0]].get(name) == r[1]]

    def _included(self, path: str) -> set[str]:
        if path not in self._include_sets:
            seen, todo = set(), [path]
            while todo and len(seen) < 3000:
                new = [t for t in self.wildcards.get(todo.pop(), ()) if t not in seen]
                seen.update(new)
                todo += new
            self._include_sets[path] = seen - {path}
        return self._include_sets[path]

    def _lookup(self, path: str, name: str, near: int | None) -> Found | None:
        pf, scope = self.files[path], near
        while scope is not None:
            kids = self.members.get((path, scope), {})
            if name in self.scoped.get((path, scope), ()):
                target, orig = self.scoped[(path, scope)][name]
                hit = self._exported(target, orig) if orig != "*" and target else None
                return (hit, 1.0, "imported in this function") if hit else None
            if name in kids and pf.symbols[scope].kind in FUNCTION_KINDS | {"module", "namespace"}:
                return (path, kids[name]), 1.0, "same scope"
            if name in kids and pf.language in _BARE_MEMBERS:
                return (path, kids[name]), 1.0, "same class"
            scope = pf.symbols[scope].parent
        if name in self.top[path] and not (name in self.bindings.get(path, {}) and pf.symbols[self.top[path][name]].kind == "variable"):  # const View = require("./view")
            idx = self.top[path][name]
            again = [i for i in self.same.get((path, None, name), []) if not pf.symbols[i].meta.get("declaration") and (pf.language != "python" or pf.symbols[i].meta.get("conditional"))]
            if len(again) > 1 and pf.symbols[idx].kind in FUNCTION_KINDS and "arity" not in pf.symbols[idx].meta:
                return (path, idx), 0.8, "defined more than once in this file"
            return (path, idx), 1.0, "same file"
        if name in self.foreign[path]:
            return None
        if name in self.bindings.get(path, {}):
            target, orig = self.bindings[path][name]
            if orig == "*" and self._fam(path) == "js":
                orig = "default"
            hit = self._exported(target, orig) if orig != "*" else None
            return (hit, 1.0, "import") if hit else None
        if self.fam[path] == "c":
            self._deps.add(("included", path, name))
            if found := self._through_includes(path, name):
                return found[0], 0.95 if len(found) == 1 else 0.7, "wildcard import"
            return None
        self._deps.add(("wildcards", path))
        found = list(dict.fromkeys(hit for t in self.wildcards.get(path, []) if (hit := self._exported(t, name))))
        if found:
            return found[0], 0.95 if len(found) == 1 else 0.7, "wildcard import"
        if pf.language == "php" and pf.package:
            key = ("peers", "php", pf.package, name)
            self._deps.add(key)
            if hits := [r for r in self._peers(*key[1:]) if r[0] != path]:
                return (hits[0], 0.95, "same namespace") if len(hits) == 1 else (hits[0], 0.7, "defined in several files of this package")
        if pf.language in _SAME_DIR:
            key = ("peers", self._fam(path), pf.package if pf.package and pf.language != "go" else "/" + self.dir[path], name)
            self._deps.add(key)
            hits = [r for r in self._peers(*key[1:]) if r[0] != path]
            if hits:
                return (hits[0], 0.95, "same package") if len(hits) == 1 else (hits[0], 0.7, "defined in several files of this package")
        return None

    def _peers(self, fam: str, scope: str, name: str) -> list[SymRef]:
        """A top-level name of one package, or of one folder when the scope starts with a slash."""
        if (fam, scope) not in self._scoped_names:
            out: dict[str, list[SymRef]] = defaultdict(list)
            for p in self.by_dir.get(scope[1:], []) if scope[:1] == "/" else self.packages.get(scope, []):
                for n, i in self.top[p].items() if self._fam(p) == fam else ():
                    out[n].append((p, i))
            self._scoped_names[(fam, scope)] = dict(out)
        return self._scoped_names[(fam, scope)].get(name, [])

    @remembered("_memos")
    def _lineage(self, owner: SymRef) -> tuple[SymRef, ...]:
        """A type and its known bases, in the order in which a method is looked for."""
        out: dict[SymRef, None] = {}
        if self.fam[owner[0]] == "python" and len(self.base_types.get(owner, ())) > 1 and (order := self._python_order(owner)):
            for ref in order:
                self._deps |= {ref[0], ("bases", ref), ("parts", "python", self.dir[ref[0]], self.files[ref[0]].symbols[ref[1]].name)}
            return tuple(order)

        def climb(ref: SymRef, depth: int) -> None:
            if ref in out or depth > MAX_CHAIN:
                return
            out[ref] = None
            self._deps |= {ref[0], ("bases", ref), ("parts", self.fam[ref[0]], self.dir[ref[0]], self.files[ref[0]].symbols[ref[1]].name)}
            bases = self.base_types.get(ref, ())
            for base in reversed(bases) if self.files[ref[0]].language == "scala" else bases:  # in Scala the last trait comes first
                climb(base, depth + 1)

        climb(owner, 0)
        return tuple(out)

    def _python_order(self, owner: SymRef, above: frozenset = frozenset()) -> list[SymRef] | None:
        """Python's method resolution order (C3). None when the classes contradict each other, which Python refuses to load."""
        if owner in above or len(above) > MAX_CHAIN:
            return None
        bases = self.base_types.get(owner, [])
        parts = [self._python_order(b, above | {owner}) for b in bases]
        if any(p is None for p in parts):
            return None
        rows, out = [list(p) for p in parts] + [list(bases)], [owner]
        while rows := [r for r in rows if r]:
            head = next((r[0] for r in rows if not any(r[0] in other[1:] for other in rows)), None)
            if head is None:
                return None
            out.append(head)
            for r in rows:
                if r[0] == head:
                    del r[0]
        return out

    @remembered("_memos")
    def member(self, owner: SymRef, name: str) -> tuple[SymRef, bool] | None:
        """Find a method on a type or its known bases. The flag says whether it was inherited."""
        for ref in self._lineage(owner):
            own = self.members.get(ref)
            if own and name in own:
                return (ref[0], own[name]), ref != owner
            if self.partial:  # Go methods and partial classes live in sibling files
                more = self.partial.get((self.fam[ref[0]], self.dir[ref[0]], self.files[ref[0]].symbols[ref[1]].name))
                if more and name in more:
                    return more[name], ref != owner
        return None

    def sym(self, ref: SymRef) -> Symbol:
        self._deps.add(ref[0])
        return self.files[ref[0]].symbols[ref[1]]

    @remembered("_near")
    def enclosing_type(self, path: str, idx: int | None) -> SymRef | None:
        pf = self.files[path]
        self._deps.add(path)
        while idx is not None:
            s = pf.symbols[idx]
            if s.kind == "impl":
                hit = self.lookup(path, s.name)
                return hit[0] if hit else (path, idx)
            if s.kind not in FUNCTION_KINDS and s.kind != "variable":
                return path, idx
            if "owner" in s.meta:
                hit = self.lookup(path, s.meta["owner"])
                return hit[0] if hit else None
            if pf.language in ("javascript", "jsx") and any(pf.symbols[i].meta.get("owner") == s.name for i in self.members.get((path, idx), {}).values()):
                return path, idx  # function View() {}; View.prototype.lookup = ...
            idx = s.parent
        return None

    def _scopes(self, path: str, idx: int | None):  # noqa: ANN202
        while idx is not None:
            yield idx, self.files[path].symbols[idx]
            idx = self.files[path].symbols[idx].parent

    # What a receiver is: its type, a module, or something from outside.
    @remembered("_memos")
    def _type_named(self, path: str, name: str) -> Found | None:
        """The type a name stands for. A name imported from outside the repository never matches one inside it."""
        self._deps.add(("name", path, name))
        if name in self.foreign[path]:
            return None
        hit = self.lookup(path, name)
        if not hit:  # written as module.Name
            self._deps.add(("bindings", path))
            found = {ref for target, orig in self.bindings.get(path, {}).values() if orig == "*" and (ref := self._in_module(target, name))}
            hit = (found.pop(), 0.95, "module member") if len(found) == 1 else self._unique(self._fam(path), name, path)
        plain = hit and self.sym(hit[0]).kind in FUNCTION_KINDS | {"variable"}
        return hit if hit and (not plain or self.members.get(hit[0])) else None

    def _stated(self, path: str, s: Symbol, var: str) -> Stated | None:
        typ = s.meta.get("types", {}).get(var)
        return (typ, 0.95 if var in s.meta.get("sure", []) else 0.8, f"declared type {typ}", path) if typ else None

    def _type_of(self, path: str, caller: int | None, var: str) -> Stated | None:
        hit, at = next(((hit, i) for i, s in self._scopes(path, caller) if s.kind in FUNCTION_KINDS and (hit := self._stated(path, s, var))), (None, None))
        return self._by_pattern(path, at, hit[0][1:]) if hit and hit[0][0] == "=" else hit

    def _by_pattern(self, path: str, caller: int | None, rhs: str) -> Stated | None:
        """The type of a name that a Rust pattern binds. ``parsing`` explains the short forms."""
        if rhs[0] == "!":
            return rhs[1:], 0.95, f"declared type {rhs[1:]}", path
        if "#" in rhs:
            kind, _, part = rhs.partition("#")
            owner, _, variant = kind.rpartition("::")
            found = (self.enclosing_type(path, caller),) if owner == "Self" else self._type_named(path, owner.rsplit("::", 1)[-1])
            raw = self.sym(found[0]).meta.get("variants", {}).get(variant, {}).get(part) if found and found[0] else None
            return self._bare_type(raw, found[0][0], f"held by {kind}") if raw else None
        many = rhs.endswith("[]")
        stated = self._declared_text(path, caller, rhs[:-2] if many else rhs[:-1])
        if not stated:
            return None
        text = _unwrapped(stated[0])
        m = re.match(r"^(?:std::)?(?:Vec|VecDeque|HashSet|BTreeSet|IndexSet|BinaryHeap|SmallVec|ArrayVec|vector|list|deque|set|unordered_set|array|span|initializer_list)<(.*)>$|^\[(.*?)(?:;[^\]]*)?\]$", text) if many else re.match(r"^(?:Option|Result|\w+::Result)<(.*)>$", text)
        return self._bare_type(_first_type(next(g for g in m.groups() if g)), stated[1], f"{'one item' if many else 'the content'} of {rhs.rstrip('[]?')}") if m else None

    def _stated_text(self, path: str, caller: int | None, name: str) -> tuple[str, str] | None:
        """The type that is known for a variable, or for a field of the class around it."""
        if stated := self._type_of(path, caller, name):
            return stated[0], stated[3]
        owner = self.enclosing_type(path, caller)
        for ref in self._lineage(owner) if owner else ():
            if raw := next((f["type"] for f in self.sym(ref).meta.get("attrs", ()) if f["name"] == name), ""):
                return raw, ref[0]
        return None

    def _item_of(self, path: str, caller: int | None, name: str) -> Receiver | None:
        """``pets[0]``, ``h.pets[i]``: one of many, when the type says of what."""
        if self.fam[path] not in ("c", "rust"):
            return None
        raw = self._declared_text(path, caller, name) or self._stated_text(path, caller, name)
        m = re.match(r"^(?:std::)?(?:Vec|VecDeque|vector|deque|array|span|SmallVec)<(.*)>$|^\[(.*?)(?:;[^\]]*)?\]$|^(?:std::)?(?:unordered_)?map<[^,]+,(.*)>$", _unwrapped(raw[0])) if raw else None
        return self._as_type(self._bare_type(_first_type(next(g for g in m.groups() if g)), raw[1], f"one item of {name}")) if m else None

    @staticmethod
    def _bare_type(raw: str, home: str, how: str) -> Stated | None:
        m = re.match(r"^(?:\w+::)*([A-Za-z_]\w*)(?:<.*>)?$", _unwrapped(raw))
        return (m[1], 0.9, how, home) if m else None

    def _declared_text(self, path: str, caller: int | None, name: str) -> tuple[str, str] | None:
        """The type of a parameter or a field as it is written, and the file that writes it."""
        head, *steps = name.split(".")
        if head in ("self", "this") or steps:
            owner, found = self.enclosing_type(path, caller), None
            if head not in ("self", "this"):
                start = self._declared_text(path, caller, head) or (stated if (stated := self._stated_text(path, caller, head)) else None)
                named = self._bare_type(start[0], start[1], "") if start else None
                hit = self._type_named(start[1], named[0]) if named else None
                owner = hit[0] if hit else None
            for step in steps:
                raw = next((f["type"] for f in self.sym(owner).meta.get("attrs", ()) if f["name"] == step), None) if owner else None
                if raw is None:
                    return None
                found = raw, owner[0]
                stated = self._bare_type(raw, owner[0], "")
                hit = self._type_named(owner[0], stated[0]) if stated else None
                owner = hit[0] if hit else None
            return found
        for _, s in self._scopes(path, caller):
            if head in s.meta.get("declared", ()):
                return s.meta["declared"][head], path
            if self.fam[path] == "c" and s.kind in FUNCTION_KINDS and (m := re.search(rf"[(,]\s*([^(),]*(?:<[^()]*>)?[^(),]*?[\s*&]){re.escape(head)}\s*[,)=]", s.signature)):
                return m[1].strip(), path
            if s.kind in FUNCTION_KINDS and (m := re.search(rf"[(,]\s*(?:mut\s+)?{re.escape(head)}\s*:\s*(.*)$", s.signature)):
                return _first_type(m[1]), path
        return None

    @remembered("_memos")
    def _field_type(self, owner: SymRef, var: str) -> Stated | None:
        """The type of a field, stated by the type itself, its constructor or one of its bases."""
        return self._field(owner, var, frozenset())

    def _field(self, owner: SymRef, var: str, seen: frozenset) -> Stated | None:
        if owner in seen or len(seen) > MAX_CHAIN:
            return None
        self._deps |= {owner[0], ("bases", owner)}
        home = self.files[owner[0]].symbols
        makers = [home[i] for i in self.members.get(owner, {}).values() if home[i].kind == "constructor"]
        if hit := self._stated(owner[0], home[owner[1]], var):
            return hit
        for s in makers:
            if hit := self._stated(owner[0], s, "." + var) or self._stated(owner[0], s, var):
                return hit
        for i in self.members.get(owner, {}).values():
            if home[i].kind == "method" and (hit := self._stated(owner[0], home[i], "." + var)):
                return hit[0], min(hit[1], 0.8), hit[2], hit[3]
        if self.fam[owner[0]] in ("c", "rust") and (raw := next((f["type"] for f in home[owner[1]].meta.get("attrs", ()) if f["name"] == var), "")) and (stated := self._bare_type(raw, owner[0], f"type of the field {var}")):
            return stated[0], 0.95, stated[2], stated[3]
        return next((hit for b in self.base_types.get(owner, []) if (hit := self._field(b, var, seen | {owner}))), None)

    @remembered("_memos")
    def _returned(self, ref: SymRef) -> Found | None:
        """The type a function gives back, when it is declared or every return creates the same one."""
        s, lang = self.sym(ref), self.files[ref[0]].language
        sig = s.signature
        m = _RETURNS.search(sig)
        if not m and lang in ("java", "csharp", "cpp", "dart"):
            m = re.search(rf"\b([A-Z]\w+)\??(?:<[^>]*>)?\s*[&*]?\s+(?:\w+::)*{re.escape(s.name)}\s*\(", sig)
        if not m and lang == "go":
            m = re.search(r"\)\s*\(?\s*\*?(?:\w+\.)?([A-Z]\w+)", sig[max(0, sig.find(s.name)):])
        if m and m[1] == "Self":
            owner = self.enclosing_type(*ref)
            return (owner, 0.95, "returns its own type") if owner else None
        if m:
            hit = self._type_named(ref[0], m[1])
            return (hit[0], min(hit[1], 0.8 if lang == "python" else 0.95), f"{s.name}() returns {m[1]}") if hit else None
        if (made := s.meta.get("makes")) and (hit := self._type_named(ref[0], made)):
            return hit[0], min(hit[1], 0.8), f"{s.name}() creates {made}"
        return None

    def _hidden(self, path: str, caller: int | None, name: str) -> int | None:
        """The function whose parameter or local variable hides this name, if there is one."""
        return next((i for i, s in self._scopes(path, caller) if name in s.meta.get("shadows", ())), None)

    def _maybe_hidden(self, path: str, caller: int | None, name: str) -> bool:
        return name in self.files[path].inner if caller is None else any(name in s.meta.get("maybe", ()) for _, s in self._scopes(path, caller))

    def receiver_type(self, path: str, caller: int | None, recv: str, depth: int = 0, via: str = ".") -> Receiver | None:
        """What the text before the last dot stands for.

        ``("type", ref, ...)`` for a type or a value of it, ``("module", file, ...)`` for a file or package, and
        ``("foreign", None, ...)`` when it is known to come from outside the repository. None when nothing is known.
        """
        return self._receiver(path, caller, recv, via, depth)

    @remembered("_near")
    def _receiver(self, path: str, caller: int | None, recv: str, via: str, depth: int) -> Receiver | None:
        if recv in _SELF_ROOTS:
            owner = self.enclosing_type(path, caller)
            return ("type", owner, 1.0, "same class") if owner else None
        recv = re.sub(r"^[(\s]*(?:(?:await|new)\s+|[&*!]\s*)*", "", recv).strip()
        steps, at = [], 0
        while at < len(recv):
            m = _STEP.match(recv, at)
            if not m or m.end() == at:
                return None
            steps.append((m[1], bool(m[2]), bool(m[3]), m[4]))
            at = m.end()
        if not steps or len(steps) > 6 or depth > 3:
            return None
        many = next((i for i, x in enumerate(steps) if x[2]), None)
        if many is not None and not any(x[1] for x in steps[: many + 1]) and (one := self._item_of(path, caller, ".".join(x[0] for x in steps[: many + 1]))):
            first = one  # the rest goes on from one item
            steps = [("", False, False, ""), *steps[many + 1:]]
        else:
            first = None
        name, called, indexed, joint = steps[0]
        if indexed:
            return None
        owner = self.enclosing_type(path, caller) if name in _SELF_ROOTS or name[:1] == "@" else None
        if first:
            now = first
        elif name in _SELF_ROOTS:
            now = ("type", owner, 1.0, "same class") if owner else None
        elif name[0] == "@":
            now = self._as_type(self._field_type(owner, name.strip("@"))) if owner else None
        else:
            now = self._first_step(path, caller, name.lstrip("$"), called, (joint or via) != "::", depth)
        for name, called, indexed, _ in steps[1:]:
            if now is None or now[0] == "foreign":
                return now
            if indexed:
                return None
            kind, base, conf, how = now
            self._deps.add(base if kind == "module" else base[0])
            if kind == "module":
                hit = self._in_module(base, name)
                if not hit and not called and (passed := self._module_behind(base, name)):
                    now = "module", passed, conf, how
                    continue
                self._deps |= {("name", base, name)}
                inner = self.bindings.get(base, {}).get(name, ("", "")) if not hit and not called else ("", "")
                if inner[1] == "*" and inner[0]:  # flask.json, where the package imports its own file
                    now = "module", inner[0], conf, how
                    continue
                if not hit and self.files[base].language == "python":
                    folder = posixpath.dirname(base)
                    options = posixpath.join(folder, f"{name}.py"), posixpath.join(folder, name, "__init__.py")
                    self._deps |= {("exists", c) for c in options}
                    near = [c for c in options if c in self.paths] if base.endswith("__init__.py") else []
                    now = ("module", near[0], min(conf, 0.85), "file of the package") if near else None
                    continue
                now = self._value_of(hit, called, conf, how) if hit else None
            elif (inner := self.members.get(base, {}).get(name)) is not None and self.files[base[0]].symbols[inner].kind not in FUNCTION_KINDS | {"variable"}:
                now = "type", (base[0], inner), conf, f"member of {name}"
            elif called:
                m = self.member(base, name)
                got = self._returned(m[0]) if m else None
                now = ("type", got[0], min(conf, got[1]), got[2]) if got else None
            else:
                now = self._as_type(self._field_type(base, name), conf)
        return now

    def _as_type(self, stated: Stated | None, cap: float = 1.0) -> Receiver | None:
        if stated is None:
            return None
        hit = self._type_named(stated[3], stated[0])
        return ("type", hit[0], min(hit[1], stated[1], cap), stated[2]) if hit else ("foreign", None, 1.0, f"{stated[0]} is defined outside the repository")

    def _value_of(self, ref: SymRef, called: bool, conf: float, how: str) -> Receiver | None:
        """A name that has been found: the type itself, what calling it gives, or what a variable holds."""
        s = self.sym(ref)
        if s.kind in FUNCTION_KINDS:
            if not called:
                return ("type", ref, conf, how) if self.members.get(ref) else None
            got = self._returned(ref)
            return ("type", got[0], min(conf, got[1]), got[2]) if got else None
        if s.kind != "variable":
            return "type", ref, conf, f"member of {s.name}"
        if self.members.get(ref):
            return "type", ref, min(conf, 0.95), f"member of {s.name}"
        if self.fam[ref[0]] == "python" and (m := re.match(r"\w+\s*:\s*[\"']?(?:\w+\.)*([A-Z]\w*[a-z]\w*)[\"']?\s*(?:=|$)", s.signature)):  # current_app: Flask = LocalProxy(...)
            return self._as_type((m[1], 0.8, f"declared type {m[1]}", ref[0]), conf)
        if m := re.search(r"=\s*(?:new\s+)?(?:\w+\.)?([A-Z]\w*[a-z]\w*)\s*[({]", s.signature):
            once = sum(x.name == s.name and x.parent is None for x in self.files[ref[0]].symbols) == 1
            return self._as_type((m[1], 0.95 if once else 0.8, f"created as {m[1]}", ref[0]), conf)
        return None

    def _in_module(self, target: str, name: str) -> SymRef | None:
        pf = self.files[target]
        if pf.language == "go":
            key = ("peers", "go", "/" + self.dir[target], name)
            self._deps.add(key)
            hits = [r for r in self._peers(*key[1:]) if not r[0].endswith("_test.go")]
            return hits[0] if len(hits) == 1 else None
        if hit := self._exported(target, name):
            return hit
        return next(((target, i) for i, s in enumerate(pf.symbols) if s.name == name), None) if pf.language == "lua" else None

    def _first_step(self, path: str, caller: int | None, name: str, called: bool, value: bool, depth: int) -> Receiver | None:
        lang = self.files[path].language
        if not called:
            if stated := self._type_of(path, caller, name):
                return self._as_type(stated)
            if self.fam[path] == "c" and (raw := self._declared_text(path, caller, name)) and (stated := self._bare_type(raw[0], raw[1], f"declared as {raw[0]}"[:80])):
                return self._as_type((stated[0], 0.95, *stated[2:]))
            if (alias := self._through_alias(path, caller, name, depth)) or self._hidden(path, caller, name) is not None:
                return alias
        elif self._hidden(path, caller, name) is not None:
            return None
        if name == "exports" and self._fam(path) == "js":
            return "module", path, 1.0, "exported from this file"
        if name in self.foreign[path] and name not in self.top[path]:
            return "foreign", None, 1.0, "imported from outside the repository"
        if lang == "rust" and not value and name in self.crates and name not in self.top[path] and name not in self.bindings.get(path, {}):
            lib = posixpath.join(self.crates[name], "src/lib.rs")
            return ("module", lib, 1.0, "crate path") if lib in self.paths else None
        cap = 0.85 if name in self.loose[path] else 0.8 if self._maybe_hidden(path, caller, name) or name in self.unsure[path] else 1.0
        modules = lang != "rust" or not value  # in Rust a dot always follows a value
        near = next((self.scoped[(path, i)][name] for i, _ in self._scopes(path, caller) if name in self.scoped.get((path, i), ())), None)
        if near and not near[0]:
            return "foreign", None, 1.0, "imported from outside the repository"
        cap = 1.0 if near and name not in self.loose[path] else cap
        target, orig = near or self.bindings.get(path, {}).get(name, ("", ""))
        if target:
            self._deps.add(target)
        if target and modules and not called and (orig == "*" or orig == "default" and self.object_members[target]):
            return "module", target, cap, "module member"
        if target and not called and orig not in ("*", "default") and lang != "rust" and ((there := self._exported(target, orig)) is None or self.sym(there).kind == "variable" and not self.members.get(there)) and (passed := self._module_behind(target, orig)):
            return "module", passed, cap, "module member"
        if target and lang == "rust" and modules and not called and orig != "*" and self._exported(target, orig) is None and target != path:  # use grep::printer;
            return "module", target, cap, "module member"
        hit = self.lookup(path, name, caller)
        if hit and (modules or self.sym(hit[0]).kind != "module") and (got := self._value_of(hit[0], called, min(cap, hit[1]), hit[2])):
            return got
        if not called and lang in _BARE_MEMBERS | {"go"} and (owner := self.enclosing_type(path, caller)) and (stated := self._field_type(owner, name)):
            return self._as_type(stated)
        if not hit and name[:1].isupper() and (found := self._type_named(path, name)):
            return "type", *found
        return None

    def _through_alias(self, path: str, caller: int | None, name: str, depth: int) -> Receiver | None:
        """``shape = make(); shape.area()``: use what the variable was set to."""
        for idx, s in self._scopes(path, caller):
            if rhs := s.meta.get("alias", {}).get(name):
                if "⟂" in rhs:  # c, _ := CreateTestContext(w)
                    call, _, at = rhs.partition("⟂")
                    if re.search(rf"\b{re.escape(name)}\b", call) or (path, idx, name) in self._busy:  # c, err := c.Next()
                        return None
                    self._busy.add((path, idx, name))
                    m = re.match(r"^((?:\w+\.)*)(\w+)\(", call)
                    hit = self._resolve_call(path, CallRef(m[2], 0, m[1].rstrip("."), idx, via="." if m[1] else "")) if m else None
                    self._busy.discard((path, idx, name))
                    raw = _go_result(self.sym(hit[0]).signature, self.sym(hit[0]).name, int(at)) if hit else ""
                    found = self._type_named(hit[0][0], raw) if raw else None
                    return ("type", found[0], min(found[1], 0.95), f"{m[2]}() returns {raw}") if found else None
                if re.match(rf"{re.escape(name)}\b", rhs) or "…" in rhs:
                    return None
                got = self.receiver_type(path, idx, rhs, depth + 1)
                return (got[0], got[1], min(got[2], 0.95), got[3]) if got else None
        return None

    # What a call reaches.
    def _body_of(self, ref: SymRef) -> SymRef:
        """C and C++: from a prototype to the one body that keeps it, otherwise the prototype itself."""
        s = self.sym(ref)
        if self.fam[ref[0]] != "c" or "declaration" not in s.meta:
            return ref
        owner = self.files[ref[0]].symbols[s.parent].name if s.parent is not None and s.kind != "function" else ""
        self._deps.add(("bodies", owner, s.name))
        found = self._bodies(owner, s.name)
        if len(found) > 1:  # overloads
            arity = s.meta.get("arity")
            found = [r for r in found if arity and self.sym(r).meta.get("arity") and self.sym(r).meta["arity"][1] == arity[1]] or found
        return found[0] if len(found) == 1 else ref

    def _bodies(self, owner: str, name: str) -> list[SymRef]:
        out = []
        for ref in self.names.get(("c", name), ()):
            s = self.files[ref[0]].symbols[ref[1]]
            home = s.meta.get("owner", "").split("::")[-1] or (self.files[ref[0]].symbols[s.parent].name if s.parent is not None and self.files[ref[0]].symbols[s.parent].kind not in ("namespace", "module") else "")
            if s.kind in FUNCTION_KINDS and "declaration" not in s.meta and home == owner and not re.match(r"\s*static\b", s.signature):
                out.append(ref)
        return out

    def resolve_call(self, path: str, c: CallRef) -> Found | None:
        self.ties, self._from = [], path
        res = self._resolve_call(path, c)
        if res and res[2] == _ONLY_NAME and any((path, i) == res[0] for i, _ in self._scopes(path, c.caller)):
            return None  # a call on another object, inside a function that happens to have the same name
        if res and (c.kind == "call" or c.kind == "new" and self.sym(res[0]).kind == "constructor"):
            res = self._overload(res, c)
        return (self._body_of(res[0]), *res[1:]) if res and self.fam[path] == "c" else res

    # -- argument types ---------------------------------------------------------
    def _parameters(self, s: Symbol, lang: str) -> list[tuple[str, str]]:
        """(name, type) of each parameter, as far as the signature states them."""
        at = s.signature.find(s.name)
        start = s.signature.find("(", max(0, at))
        if start < 0:
            return []
        depth, cur, parts = 0, "", []
        for ch in s.signature[start:]:
            depth += (ch in "([{<") - (ch in ")]}>")
            if depth == 0:
                break
            if ch == "," and depth == 1:
                parts.append(cur)
                cur = ""
            elif not (ch == "(" and depth == 1 and not cur):
                cur += ch
        out = []
        for p in filter(str.strip, [*parts, cur]):
            p = re.sub(r"@\w+(?:\([^()]*\))?\s*|\s*=.*$|\b(?:final|const|ref|out|in|params|this|vararg|val|var|inout)\s+", "", p).strip()
            name, _, typ = p.partition(":") if lang in ("kotlin", "swift", "scala") else (re.split(r"[\s*&]+", p)[-1], "", re.sub(r"[\w$]+$", "", p) or p)
            out.append((name.split()[-1] if name.split() else "", _plain_type(typ)))
        return out

    def _argument_type(self, path: str, c: CallRef, arg: str) -> str:
        """The type of an argument: a literal, a declared variable, or what a called method is declared to return."""
        if arg.startswith(("#new ", "#call ")):
            kind, _, what = arg.partition(" ")
            if kind == "#new":
                return _plain_type(what)
            recv, _, name = what.rpartition(".")
            hit = self._resolve_call(path, CallRef(name, c.line, recv, c.caller, via="." if recv else ""))
            if not hit:
                return ""
            s = self.sym(hit[0])
            after = self.files[hit[0][0]].language in ("kotlin", "swift", "scala")
            m = re.search(r"\)\s*(?::|->)\s*([\w.]+)" if after else rf"([\w.]+(?:<[^()]*>)?)\s+(?:\w+::)?{re.escape(name)}\s*\(", s.signature)
            return _plain_type(m[1]) if m else ""
        if arg.startswith("#"):
            return arg[1:]
        for _, s in self._scopes(path, c.caller) if re.fullmatch(r"\w+", arg) else ():
            if s.kind in FUNCTION_KINDS:
                stated = dict(self._parameters(s, self.files[path].language)).get(arg) or s.meta.get("types", {}).get(arg)
                if stated:
                    return _plain_type(stated)
        name = arg.removeprefix("this.")
        if name.isidentifier() and (owner := self.enclosing_type(path, c.caller)):
            for ref in self._lineage(owner):
                if found := next((f["type"] for f in self.files[ref[0]].symbols[ref[1]].meta.get("attrs", ()) if f["name"] == name), ""):
                    return _plain_type(found)
        return ""

    def _by_type(self, path: str, target: str, fits: list[int], c: CallRef) -> int | None:
        """The one version whose parameters accept the arguments, when their types are known."""
        symbols, lang = self.files[target].symbols, self.files[target].language
        given = [self._argument_type(path, c, a) if a else "" for a in c.args]
        verdicts = {i: [_accepts(g, t, lang) for g, (_, t) in zip(given, self._parameters(symbols[i], lang), strict=False)] for i in fits}
        left = [i for i in fits if False not in verdicts[i]]
        if len(left) > 1:
            left = [i for i in left if verdicts[i] and all(verdicts[i])] or left
        return left[0] if len(left) == 1 else None

    def _overload(self, res: Found, c: CallRef, level: int = 0) -> Found:
        """Several functions can share a name when their parameters differ. No type checker runs, so only the count can decide."""
        (path, idx), conf, how = res
        symbols = self.files[path].symbols
        s = symbols[idx]
        if "arity" not in s.meta:
            return res
        holder = next((h for h in self._holders.get((path, s.name), []) if idx in self.same[(path, h, s.name)]), None)
        rivals = self.same.get((path, holder, s.name)) or [idx]
        bodies = [i for i in rivals if not symbols[i].meta.get("declaration")]
        if self._fam(path) == "js" and bodies:  # overload signatures share one implementation
            return (path, bodies[-1]), conf, how
        if c.receiver and c.argc >= 0 and re.search(r"\(\s*this\s", s.signature) and self.files[path].language == "csharp":
            c = replace(c, argc=c.argc + 1)  # what stands before the dot is the first argument of an extension method
        if c.argc < 0:
            return res if len(rivals) == 1 else (res[0], min(conf, 0.5), f"one of {len(rivals)} versions")
        fits = [i for i in rivals if (a := symbols[i].meta["arity"])[0] <= c.argc and (a[1] < 0 or c.argc <= a[1])]
        if self._fam(path) == "c" and len(fits) > 1:  # a class that is declared and written in one file: the prototype and its body are one function
            kinds = {i: tuple(t for _, t in self._parameters(symbols[i], "cpp")) for i in fits}
            written = {kinds[i] for i in fits if "declaration" not in symbols[i].meta}
            if len(together := [i for i in fits if "declaration" not in symbols[i].meta or kinds[i] not in written]) == 1:
                return (path, together[0]), conf, how
            fits = together
        if len(fits) == 1:
            return (path, fits[0]), conf, how if len(rivals) == 1 else f"{how}, chosen by argument count"
        if fits:
            if (one := self._by_type(self._from, path, fits, c)) is not None:
                return (path, one), min(conf, 0.95), f"{how}, chosen by argument type"
            self.ties = [(path, i) for i in fits[1:MANY]]
            return (path, fits[0]), min(conf, 0.5), f"one of {len(fits)} versions"
        self._deps.add(("bases", (path, holder)))
        for base in self.base_types.get((path, holder), []) if holder is not None and level < MAX_CHAIN else []:
            if m := self.member(base, s.name):
                up = self._overload((m[0], min(conf, 0.95), "inherited method"), c, level + 1)
                if up[1] > 0.6:
                    return up
        return res[0], min(conf, 0.6), "the number of arguments differs"

    @cached_property
    def _holders(self) -> dict[tuple[str, str], list[int | None]]:
        out: dict[tuple[str, str], list[int | None]] = defaultdict(list)
        for p, h, n in self.same:
            out[(p, n)].append(h)
        return out

    def _varying(self, path: str) -> set[str]:
        """Names that can mean something else from one function of a file to the next."""
        if path not in self._local_names:
            pf = self.files[path]
            out = set(pf.inner)
            for i, s in enumerate(pf.symbols):
                if s.parent is not None:
                    out.add(s.name)
                    out.update(s.meta.get("also", ()))
                for kind in ("types", "alias", "each", "shadows", "maybe"):
                    out.update(s.meta.get(kind, ()))
                if (path, i) in self.scoped:
                    out.update(self.scoped[(path, i)])
            self._local_names[path] = out
        return self._local_names[path]

    def _seen_from(self, path: str, c: CallRef) -> int | None:
        """Which function has to be known to resolve a call: often none, or only the class around it. Fewer cases, fewer answers."""
        root = c.receiver.partition(".")[0] or c.name
        if c.caller is None or self.fam[path] not in ("python", "js") or not root.isidentifier() or root in _PARENTS:
            return c.caller
        if root in _FROM_FRAMEWORK and self.fam[path] == "js":
            return c.caller  # it matters whether it is a parameter
        if root in _SELF_ROOTS and c.receiver:
            if (path, c.caller) not in self._class_of:
                owner = self.enclosing_type(path, c.caller)
                self._class_of[(path, c.caller)] = owner[1] if owner and owner[0] == path and self.enclosing_type(*owner) == owner else c.caller
            return self._class_of[(path, c.caller)]
        return c.caller if root in self._varying(path) else None

    def _resolve_call(self, path: str, c: CallRef) -> Found | None:
        caller = self._seen_from(path, c)
        if caller is None and self.fam[path] in ("python", "js"):
            root, known = c.receiver.partition(".")[0] or c.name, self._known(path)
            if known is not None and root.isidentifier() and root not in known and not root[0].isupper() and root not in _PARENTS and root not in _SELF_ROOTS and root != "exports" and root not in _FROM_FRAMEWORK and root not in self._varying(path):
                return (self._by_name(path, self.fam[path], c.name) or self._by_key(path, self.fam[path], c.name)) if c.receiver else None
        return self._resolved(path, c.name, c.receiver, caller, c.via)

    @remembered("_near")
    def _resolved(self, path: str, name: str, receiver: str, caller: int | None, via: str) -> Found | None:
        c = CallRef(name, 0, receiver, caller, via=via)
        pf, recv = self.files[path], receiver.strip()
        fam, lang = self._fam(path), pf.language
        if lang == "php" and not recv and name in ("self", "static", "parent"):  # new self(...)
            owner = self.enclosing_type(path, caller)
            if name == "parent" and owner:
                self._deps.add(("bases", owner))
                owner = next(iter(self.base_types.get(owner, ())), None)
            return (owner, 1.0 if name != "static" else 0.95, "same class" if name != "parent" else "parent class") if owner else None
        if lang == "ruby" and name == "new" and recv:
            return self._type_named(path, recv.split("::")[-1])
        if not recv:
            return self._bare_call(path, c, fam)
        if recv == "…":  # the variable of a comprehension
            return None
        if PARENT.match(recv):
            owner = self.enclosing_type(path, c.caller)
            self._deps.add(("bases", owner))
            hits = [h[0] for b in self.base_types.get(owner, []) if (h := self.member(b, name))] if owner else []
            several = lang == "python" and len(self.sym(owner).bases) > 1 if owner else False
            return (hits[0], 0.8 if several else 0.95, "parent class") if hits else None
        if lang == "rust" and c.via == "::" and re.fullmatch(r"(crate|super|self)(::\w+){0,8}", recv):
            self._deps.add(("rust",))
            files = self._rust(path, posixpath.dirname(path), recv, [])
            hit = self._in_module(files[0][0], name) if files else None
            if files and not hit and (holder := self._in_module(files[0][0], recv.rsplit("::", 1)[-1])) and (m := self.member(holder, name)):
                hit = m[0]
            if hit:
                return hit, 1.0, "crate path"
        found = self.receiver_type(path, c.caller, recv, via=c.via) if "…" not in recv else None
        if fam == "js" and re.fullmatch(r"[\w$]+", recv) and (not found or found[0] == "type") and (hit := self._listed(path, recv, name, c.caller)):
            return hit
        if lang == "go" and not found and (m := re.match(r"^\(?\s*&?\s*(?:(\w+)\.)?([A-Za-z_]\w*)\{.*\}\s*\)?$", recv, re.S)):  # (&Pet{}).Run()
            made = self._qualified(path, m[1], m[2], c.caller) if m[1] else self._type_named(path, m[2])
            found = ("type", made[0], min(made[1], 0.95), f"a value of {m[2]}") if made else None
        if found and found[0] == "foreign":
            return None
        if found and found[0] == "module":
            hit = self._in_module(found[1], name)
            return (hit, found[2], "package member" if lang == "go" else "module member") if hit else None
        if found:
            _, target, conf, how = found
            if m := self.member(target, name):
                cap = 1.0 if not m[1] else 0.9 if lang == "python" else 0.95
                return m[0], min(conf, cap), ("inherited method" if m[1] else "same class") if recv in _SELF_ROOTS else how
            return self._extension(path, name, target, conf) if lang == "csharp" else None
        if fam == "js" and recv in _FROM_FRAMEWORK and self._is_parameter(path, c.caller, recv):  # what a framework hands to a handler, inside that framework
            self._deps.add(("object", recv))
            if (holder := self._object_called(recv)) and (m := self.member(holder, name)):
                return m[0], 0.6, f"the only object called {recv}"
        if c.via == "::" or lang in ("csharp", "java", "scala", "kotlin") and re.match(r"^[\w.]+$", recv):
            last = re.split(r"::|\.|\\", recv)[-1]
            if (hit := self.lookup(path, last, c.caller)) and self.sym(hit[0]).kind not in FUNCTION_KINDS | {"variable"} and (m := self.member(hit[0], name)):
                return m[0], hit[1], f"member of {last}"
            if lang == "cpp" and (hit := self.lookup(path, name)):
                return hit
        return self._by_name(path, fam, name) or self._by_key(path, fam, name)

    def _listed(self, path: str, recv: str, name: str, caller: int | None) -> Found | None:
        """``export const db = { find, save: store }`` elsewhere, and ``db.save()`` here: the function that the object lists."""
        at = self.lookup(path, recv, caller)
        if not at or self.sym(at[0]).kind != "variable" or self._hidden(path, caller, recv) is not None:
            return None
        home = at[0][0]
        self._deps.add(home)
        table = next((t for t in self.files[home].tables if t["name"] == self.sym(at[0]).name and t["owner"] is None), None)
        listed = table and table["items"].get(name)
        hit = self.lookup(home, listed) if listed and re.fullmatch(r"[\w$]+", listed) else None
        return (hit[0], min(at[1], hit[1], 0.95), f"listed in {recv}") if hit and self.sym(hit[0]).kind != "variable" else None

    def _extension(self, path: str, name: str, owner: SymRef, conf: float) -> Found | None:
        """C#: ``static int Age(this Pet pet)`` elsewhere is called as ``pet.Age()``."""
        self._deps.add(("only", True, "csharp", name))
        kinds = {self.sym(ref).name for ref in self._lineage(owner)}
        hits = [r for r in self.names.get((self._fam(path), name), ()) if (m := re.search(r"\(\s*this\s+(?:\w+\.)*(\w+)", self.sym(r).signature)) and m[1] in kinds]
        return (hits[0], min(conf, 0.95 if len(hits) == 1 else 0.6), "extension method") if hits else None

    def _by_key(self, path: str, fam: str, name: str) -> Found | None:
        """``registry.pay()``, where an object literal elsewhere stores one function under ``pay``."""
        if len(name) < 4 or is_common(fam, name) or name.lower().replace("_", "") in _COMMON_LOW:
            return None
        self._deps.add(("key", fam, name))
        found = self._stored_under(fam, name)
        if len(found) != 1:
            return None
        self._deps.add(found[0][0])
        return (found[0], 0.6, f"stored under the name {name}"[:80]) if self._can_reach(path, found[0][0]) else None

    @cached_property
    def _keys(self) -> dict[tuple[str, str], list[tuple[str, int | None, str]]]:
        out: dict[tuple[str, str], list] = defaultdict(list)
        for path, pf in self.code.items():
            for t in pf.tables:
                for key, value in t["items"].items():
                    if not key.isdigit():
                        out[(self.fam[path], key)].append((path, t["owner"], value))
        return out

    @remembered("_memos")
    def _stored_under(self, fam: str, name: str) -> list[SymRef]:
        out: list[SymRef] = []
        rows = self._keys.get((fam, name), ())
        for path, owner, value in rows if len(rows) <= 4 else ():
            head, _, last = value.rpartition(".")
            if (path, owner, value) in self._busy:
                continue
            self._busy.add((path, owner, value))
            found = self.receiver_type(path, owner, head) if head else None
            ref = (hit[0] if (hit := self.lookup(path, last, owner)) else None) if not head else self._in_module(found[1], last) if found and found[0] == "module" else (m[0] if (m := self.member(found[1], last)) else None) if found and found[0] == "type" else None
            self._busy.discard((path, owner, value))
            if ref and self.sym(ref).kind in FUNCTION_KINDS and ref not in out:
                out.append(ref)
        return out

    def _by_name(self, path: str, fam: str, name: str) -> Found | None:
        """Last resort: the only method in the repository with this name. Always a guess."""
        if len(name) < 4 or name.lower().replace("_", "") in _COMMON_LOW or is_common(fam, name):
            return None
        self._deps.add(("only", True, fam, name))
        ref = self._only(True, fam, name)
        return (ref, 0.6, _ONLY_NAME) if ref and self.sym(ref).kind != "function" and self._can_reach(path, ref[0]) else None

    def _object_called(self, name: str) -> SymRef | None:
        """The one variable of the product with this name that functions were hung on."""
        found = [r for r in self.names.get(("js", name), ()) if self.members.get(r) and self.files[r[0]].symbols[r[1]].kind == "variable" and not self._aside(r[0])[1]]
        return found[0] if len(found) == 1 else None

    def _bodies_any(self, name: str) -> bool:
        return any("declaration" not in self.files[p].symbols[i].meta for p, i in self.names.get(("c", name), ()))

    @remembered("_memos")
    def _only(self, function: bool, fam: str, name: str) -> SymRef | None:
        """The one function, or the one type, that has this name in the whole repository."""
        found = None
        for ref in self.names.get((fam, name), ()):
            kind = self.files[ref[0]].symbols[ref[1]].kind
            if fam == "c" and "declaration" in self.files[ref[0]].symbols[ref[1]].meta and self._bodies_any(name):
                continue
            if kind in FUNCTION_KINDS if function else kind not in FUNCTION_KINDS and kind not in ("variable", "impl"):
                if found:
                    return None
                found = ref
        return found

    def _aside(self, path: str) -> tuple[bool, bool]:
        """Whether a file is a test, and whether it is a test or an example."""
        if path not in self._tests:
            test = bool(is_test_path(path))
            self._tests[path] = test, test or bool(is_beside(path))
        return self._tests[path]

    def _can_reach(self, src: str, dst: str) -> bool:
        """Product code does not call into tests and examples."""
        return not self._aside(dst)[1] or self._aside(src)[1] and self.dir[dst].split("/")[0] == self.dir[src].split("/")[0]

    def _bare_call(self, path: str, c: CallRef, fam: str) -> Found | None:
        name, lang = c.name, self.files[path].language
        if self._hidden(path, c.caller, name) is not None or name not in self.top[path] and self._alias(path, c.caller, name):
            return self._stored_function(path, c.caller, name)
        hit = self.lookup(path, name, c.caller)
        if not hit and lang in _BARE_MEMBERS | {"php"} and (owner := self.enclosing_type(path, c.caller)) and (m := self.member(owner, name)):
            return m[0], 0.95, "inherited method" if m[1] else "same class"
        if not hit and name[:1].isupper() and name not in self.foreign[path]:
            hit = self._unique(fam, name, path)
        if not hit and lang == "php" and (hit := self._global_helper(name)):
            return hit
        if not hit and fam == "c" and not is_common("c", name) and len(name) > 2:  # the linker of C knows one name space
            self._deps.add(("bodies", "", name))
            if len(found := self._bodies("", name)) == 1:
                return found[0], 0.8, "only function with this name"
        if hit and self._maybe_hidden(path, c.caller, name):
            return hit[0], min(hit[1], 0.8), f"{hit[2]}, though an inner parameter shares its name"
        return hit

    def _alias(self, path: str, caller: int | None, name: str) -> tuple[int, str] | None:
        return next(((i, s.meta["alias"][name]) for i, s in self._scopes(path, caller) if name in s.meta.get("alias", ())), None)

    def _stored_function(self, path: str, caller: int | None, name: str) -> Found | None:
        """``send = client.send; send()``: the function a local variable stands for."""
        found = self._alias(path, caller, name)
        m = re.match(r"^(?:([\w$.:>\-]+?)(\.|->|::))?([\w$]+)$", found[1]) if found else None
        if not m or m[3] == name and not m[1]:
            return None
        res = self._resolve_call(path, CallRef(m[3], 0, m[1] or "", found[0], via=m[2] or "")) if m[1] or self._hidden(path, caller, m[3]) is None else None
        return (res[0], min(res[1], 0.8), f"through the variable {name}") if res and self.sym(res[0]).kind in FUNCTION_KINDS else None

    def _global_helper(self, name: str) -> Found | None:
        """PHP looks for a function in the global space when the namespace has none. Composer loads some files at every start."""
        self._deps.add(("helper", name))
        ref = self._helper(name)
        return (ref, 0.95 if ref[0] in self._always_loaded else 0.7, "loaded by Composer at every start" if ref[0] in self._always_loaded else "only global function with this name") if ref else None

    def _helper(self, name: str) -> SymRef | None:
        found = [r for r in self.names.get(("php", name), ()) if self.sym(r).kind == "function" and self.sym(r).parent is None and not self.files[r[0]].package]
        first = [r for r in found if r[0] in self._always_loaded]
        return first[0] if len(first) == 1 else found[0] if len(found) == 1 else None

    @cached_property
    def _always_loaded(self) -> set[str]:
        out = set()
        for path, raw in self.configs.items():
            if posixpath.basename(path) == "composer.json":
                for part in ("autoload", "autoload-dev"):
                    listed = (_loose_json(raw).get(part) or {}).get("files") or []
                    out |= {posixpath.normpath(posixpath.join(posixpath.dirname(path), f)) for f in listed if isinstance(f, str)}
        return out

    def _unique(self, fam: str, name: str, path: str = "") -> Found | None:
        if fam == "php" and path and self.files[path].package:
            return None  # a class name never means one of another namespace
        if fam not in ("ruby", "php", "swift", "c", "csharp", "jvm", "dart") or len(name) < 3:
            return None
        self._deps.add(("only", False, fam, name))
        ref = self._only(False, fam, name)
        return (ref, 0.7, "only type with this name") if ref else None

    # -- edges -----------------------------------------------------------------
    def link_inheritance(self) -> None:
        for path, pf in self.code.items():
            for i, s in enumerate(pf.symbols):
                for b in s.bases:
                    steps = re.split(r"\.|::|\\", b.lstrip("\\"))
                    root, bare = steps[0], steps[-1]
                    if root in self.foreign[path] or bare in self.foreign[path]:
                        continue  # imported from outside: a type here with the same name is a different one
                    hit = self.lookup(path, bare, s.parent) if root == bare or root not in self.bindings.get(path, {}) else None
                    if hit and hit[0] == (path, i):  # class Config(Config): the one outside
                        hit = self.lookup(path, bare)
                    if not hit and root != bare and root in self.bindings.get(path, {}) and (ref := self._in_module(self.bindings[path][root][0], bare)):
                        hit = ref, 1.0, "module member"
                    if pf.language == "php" and "\\" in b:
                        full = b.lstrip("\\")
                        refs = self.fqn.get(full) or ([] if b[0] == "\\" else self.fqn.get(f"{pf.package}\\{full}", []))
                        hit = (refs[0], 1.0, "qualified name") if len(refs) == 1 else None
                    hit = hit or self._unique(self._fam(path), bare, path)
                    if not hit or hit[0] == (path, i) or self.sym(hit[0]).kind in FUNCTION_KINDS:
                        continue
                    far = self.lookup(path, s.name) if s.kind == "impl" else None
                    src = far[0] if far else (path, i)
                    self.base_types[src].append(hit[0])
                    self.derived[hit[0]].append(src)
                    self.out.edges.append(Edge(self._kind_of_base(src, hit[0]), path, hit[0][0], src, hit[0], s.start_line, hit[1], hit[2], bare))
        self._go_interfaces()
        self._overrides()

    def _kind_of_base(self, src: SymRef, base: SymRef) -> str:
        """An interface that extends another inherits from it; anything else keeps its promise."""
        promise = lambda s: s.kind in ("interface", "trait", "protocol") or any(re.search(r"(^|\.)Protocol$", b) for b in s.bases)  # noqa: E731
        return "implements" if promise(self.sym(base)) and not promise(self.sym(src)) else "inherits"

    def _go_interfaces(self) -> None:
        """Go types satisfy an interface by having its methods; nothing in the source says so."""
        methods: dict[tuple[str, str], set[str]] = defaultdict(set)
        types: dict[tuple[str, str], SymRef] = {}
        wanted: list[tuple[SymRef, set[str]]] = []
        for path, pf in self.files.items():
            if pf.language != "go":
                continue
            folder = posixpath.dirname(path)
            for i, s in enumerate(pf.symbols):
                if "owner" in s.meta:
                    methods[(folder, s.meta["owner"])].add(s.name)
                elif s.kind in ("struct", "type"):
                    types[(folder, s.name)] = (path, i)
                elif s.kind == "interface" and (path, i) in self.members:
                    wanted.append(((path, i), set(self.members[(path, i)])))
        having: dict[str, dict[tuple[str, str], None]] = defaultdict(dict)  # method name -> types with it, in order
        for k, has in methods.items():
            for name in has if k in types else ():
                having[name][k] = None
        for face, needs in wanted:
            few = min((having.get(n, {}) for n in needs), key=len)
            fits = [types[k] for k in few if needs <= methods[k]]
            for t in fits if len(fits) <= MANY else ():
                self.derived[face].append(t)
                self.out.edges.append(Edge("implements", t[0], face[0], t, face, self.sym(t).start_line, 0.8, "has every method of the interface", self.sym(face).name))

    def _forwards(self, owner: SymRef) -> bool:
        """``impl<M: Matcher> Matcher for &M`` only hands each call on to M; it is not another way of doing it."""
        s = self.sym(owner)
        m = re.match(r"(?:unsafe\s+)?impl\s*<(.*?)>\s*[\w:]+.*?\bfor\s+(?:&\s*(?:'\w+\s+)?(?:mut\s+)?|(?:Box|Arc|Rc)<\s*(?:dyn\s+)?)*(\w+)", s.signature) if s.kind == "impl" else None
        return m is not None and re.search(rf"(?<!')\b{m[2]}\b\s*(?=[:,]|$)", m[1]) is not None

    def _overrides(self) -> None:
        """Pair a method with the one it replaces, and remember who may run in its place."""
        for base, kinds in list(self.derived.items()):
            for owner in kinds:
                go = self.files[owner[0]].language == "go"
                for name in list(self.members.get(base, {})) if go else list(self.members.get(owner, {})):
                    mine, theirs = self.member(owner, name), self.member(base, name)
                    if self._forwards(owner) or not mine or not theirs or mine[1] or mine[0] == theirs[0] or self.sym(mine[0]).kind != "method" or mine[0] in self.replaced_by[theirs[0]]:
                        continue
                    self.replaced_by[theirs[0]].append(mine[0])
                    same = not go and self.sym(mine[0]).meta.get("arity") == self.sym(theirs[0]).meta.get("arity")
                    self.out.edges.append(Edge("overrides", mine[0][0], theirs[0][0], mine[0], theirs[0], self.sym(mine[0]).start_line, 0.95 if same else 0.8, "same method on a derived type", name))

    def link_calls(self) -> None:
        """Resolve the calls of every file whose answer can have changed, and keep the rest."""
        state, prior = self.out.state, self.prior
        state.shared = digest((sorted(self.crates.items()), self.has_stores, bool(self.models), sorted(self._takes_router)))
        for path, pf in self.files.items():
            state.contents[path] = self.digests.get(path) or getattr(pf, "digest", "") or digest(pf.to_dict())
            state.imports[path] = digest(self._import_facts(path)) if path in self.code else ""
        todo, self.out.reason = self._outdated(state, prior)
        self.out.full, self.out.relinked = len(todo) == len(self.files), len(todo)
        given: dict[tuple[SymRef, SymRef], str] = {}
        if prior and not self.out.full:
            self._facts = dict(prior.facts)
        start = len(self.out.edges)
        for path, pf in self.files.items():
            links = state.links[path] = prior.links[path] if path not in todo else self._file_calls(path, pf) if path in self.code else _NO_LINKS
            self.out.edges.extend(links.edges)
            self.out.unresolved_calls.extend(links.unknown)
            for ref, value, param in links.handed:
                given.setdefault((ref, value), param)
        self._from_calls = start, len(self.out.edges)
        for path, pf in self.code.items():
            self._relations(path, pf)
        for (ref, value), param in given.items():
            self.out.edges.append(Edge("calls", ref[0], value[0], ref, value, self.sym(ref).start_line, 0.7, f"received as the parameter {param}", param))
        self._keep_facts(state)

    def _keep_facts(self, state: LinkState) -> None:
        """Number the facts that some file still rests on, and note their present values."""
        used, now, values = bytearray(len(self._facts)), self._values, bytearray()
        for links in state.links.values():
            for i in links.deps:
                used[i] = 1
        self._memos.clear()
        if all(used):
            state.facts = self._facts
            for key, i in self._facts.items():
                values += now[8 * i: 8 * i + 8] or short_digest(self.fact(key))
        else:
            renumber = array("I", bytes(4 * len(self._facts)))
            for key, i in self._facts.items():
                if used[i]:
                    renumber[i] = len(state.facts)
                    state.facts[key] = renumber[i]
                    values += now[8 * i: 8 * i + 8] or short_digest(self.fact(key))
            for path, links in state.links.items():
                state.links[path] = replace(links, deps=array("I", [renumber[i] for i in links.deps])) if links.deps else links
        state.values = bytes(values)

    def _outdated(self, state: LinkState, prior: LinkState | None) -> tuple[set[str], str]:
        """Files to resolve again, and why when it is all of them."""
        if prior is None or not prior.links:
            return set(self.files), "There is no earlier result to build on"
        if prior.shared != state.shared:
            return set(self.files), "Something that every file depends on has changed: the packages of the repository, or whether it has stored types"
        self._values = b"".join(short_digest(self.fact(key)) for key in prior.facts)
        moved = {i for i in range(len(prior.facts)) if self._values[8 * i: 8 * i + 8] != prior.values[8 * i: 8 * i + 8]}
        todo = {p for p in self.files if p not in prior.links or prior.contents[p] != state.contents[p] or prior.imports[p] != state.imports[p] or not moved.isdisjoint(prior.links[p].deps)}
        return todo, "The changes reach every file" if len(todo) == len(self.files) else ""

    def _import_facts(self, path: str) -> tuple:
        inside = {i: sorted(names.items()) for i in range(len(self.files[path].symbols)) if (names := self.scoped.get((path, i)))} if self.scoped else {}
        return (sorted(self.bindings[path].items()), self.wildcards.get(path), [(t, sorted(a.items())) for t, a in self.reexports.get(path, ())],
                sorted(self.foreign.get(path, ())), sorted(self.unsure.get(path, ())), sorted(self.loose.get(path, ())), inside)

    def fact(self, key: str | tuple) -> object:
        """The present value of something that a file relied on. ``linkstate`` lists the kinds."""
        if isinstance(key, str):
            return self._interface(key)
        kind, *at = key
        match kind:
            case "name":
                path, name = at
                return self.bindings.get(path, {}).get(name), name in self.foreign.get(path, ()), name in self.unsure.get(path, ()), name in self.loose.get(path, ())
            case "bindings":
                return sorted(self.bindings.get(at[0], {}).items())
            case "wildcards":
                return self.wildcards.get(at[0]) or None
            case "reexports":
                return [(t, sorted(a.items())) for t, a in self.reexports.get(at[0], ())]
            case "inside":
                return self._import_facts(at[0]) if at[0] in self.files else None, self._interface(at[0], True)
            case "peers":
                return self._peers(*at)
            case "parts":
                return self.partial.get(tuple(at))
            case "only":
                return self._only(*at)
            case "included":
                return self._through_includes(*at) if at[0] in self.files else None
            case "key":
                return self._stored_under(*at)
            case "helper":
                return self._helper(*at)
            case "bodies":
                return self._bodies(*at)
            case "object":
                return self._object_called(*at)
            case "bases":
                return self.base_types.get(at[0]) or None
            case "replaced":
                return self.replaced_by.get(at[0]) or None
            case "derived":
                return self.derived.get(at[0]) or None
            case "model":
                return self.models.get(at[0])
            case "store":
                return self.stores.get(at[0])
            case "bound":
                return self.container.get(at[0])
            case "exists":
                return at[0] in self.paths
            case "rust":
                return sorted(p for p in self.paths if p.endswith(".rs")), [[(i.module, sorted(i.aliases.items())) for i in self.files[p].imports] for p in self.by_base.get("lib.rs", [])]
        raise KeyError(key)

    def _interface(self, path: str, inside: bool = False) -> str | None:
        """What other files can see of a file: everything but line numbers, documentation and what only its functions use."""
        if path not in self.files:
            return None
        if (path, inside) not in self._interfaces:
            pf, rows = self.files[path], []
            for s in pf.symbols:
                meta = s.meta
                if not inside and s.kind in FUNCTION_KINDS:
                    meta = {k: v for k, v in meta.items() if k not in ("alias", "each", "shadows", "maybe", "made", "sure", "types")}
                    if s.kind == "constructor":
                        meta["types"], meta["sure"] = s.meta.get("types"), s.meta.get("sure")
                    elif types := {k: v for k, v in s.meta.get("types", {}).items() if k[0] == "."}:
                        meta["types"], meta["sure"] = types, [k for k in s.meta.get("sure", ()) if k[0] == "."]
                rows.append((s.name, s.kind, s.parent, s.signature, s.exported, s.bases, s.params, meta))
            self._interfaces[(path, inside)] = digest((pf.language, pf.package, pf.default_export, pf.exports, sorted(self.object_members.get(path, {}).items()), pf.tables if inside else (), pf.inner if inside else (), rows))
        return self._interfaces[(path, inside)]

    def _known(self, path: str) -> set[str] | None:
        """Every name that can stand for something in a file, or None when names can also come from elsewhere."""
        if path not in self._all_names:
            self._all_names[path] = self._names_in(path)
        return self._all_names[path]

    def _names_in(self, path: str) -> set[str] | None:
        pf = self.files[path]
        if pf.language in _SAME_DIR or self.wildcards.get(path):
            return None
        return {s.name for s in pf.symbols} | {n for s in pf.symbols for n in s.meta.get("also", ())} | self.bindings[path].keys() | {n for i in pf.imports for n in i.aliases}

    def _file_calls(self, path: str, pf: ParsedFile) -> FileLinks:
        for own in (self._near, self._all_names, self._class_of, self._local_names, self._params):
            own.clear()
        self._deps, self._handed, self._unknown = set(), [], []
        agg: dict[tuple, Edge] = {}
        calls, routed = pf.calls, []
        saves = {c.caller for c in calls if c.name in _SAVES}
        self._handed_to = {(c.caller, a): how for c in calls for a in c.args if a[:1].isupper() and (how := access(c.name))} if self.models else {}
        self._later = {(ch["caller"], ch["target"]) for ch in pf.channels if ch.get("target")}
        done, known = set(), self._known(path)
        nothing: dict[tuple, str] = {}  # calls without a target -> why
        lost: dict[tuple, str] = {}
        unsolved: dict[tuple[str, str], list] = {}
        callers: dict[int | None, SymRef | None] = {None: None}
        for c in calls:
            if c.args and c.name in self._takes_router and (res := self.resolve_call(path, c)) and res[0] in self._takes_router[c.name]:
                routed.append((res[0], tuple(c.args), c.line))
            if known is not None and not c.receiver and c.name not in known and c.kind in ("ref", "event", "type"):
                continue
            if c.kind not in ("sql", "event", "indirect"):
                same = c.kind, c.name, c.receiver, c.caller, c.via, c.argc, tuple(c.args)
                if same in done:
                    if same in lost:
                        self._lost(unsolved, c, lost[same])
                    continue  # the first line stands for all of them
                done.add(same)
            if c.caller not in callers:
                callers[c.caller] = path, c.caller
            src = callers[c.caller]
            if c.kind == "sql":
                self._deps.add(("model", c.name.lower()))
                if hit := self.models.get(c.name.lower()):
                    self._edge(agg, "queries", path, src, hit, c.line, 0.9, "table named in SQL" if pf.language != "elixir" else "schema given to Ecto", c.receiver)
            elif c.kind == "indirect":
                self._indirect(agg, path, src, c)
            elif c.kind in ("ref", "event", "type"):
                self._mention(agg, path, src, c)
            elif c.kind == "methodref":
                if hit := self.resolve_call(path, c):
                    self._edge(agg, "calls", path, src, hit[0], c.line, min(hit[1], 0.8), "passed as a value", c.name)
            elif c.kind in ("decorator", "depends"):
                if (res := self.resolve_call(path, c)) and self.sym(res[0]).kind != "variable" and res[0] != src:
                    wraps = c.kind == "decorator"
                    self._edge(agg, "references" if wraps else "calls", path, src, res[0], c.line, res[1] if wraps else min(res[1], 0.85), "decorator" if wraps else "passed as a value", "decorated by" if wraps else "supplied by dependency injection")
            elif self.has_stores or c.name.lower() in GIVEN or c.args and any("." in x for x in c.args):
                if not self._call(agg, path, src, c, c.caller in saves) and (cause := self._cause(path, c)):
                    lost[same] = cause
                    self._lost(unsolved, c, cause)
            elif (asked := (c.name, c.receiver, self._seen_from(path, c))) in nothing:
                if nothing[asked]:
                    lost[same] = nothing[asked]
                    self._lost(unsolved, c, nothing[asked])
            elif not self._call(agg, path, src, c, c.caller in saves):
                nothing[asked] = cause = self._cause(path, c)
                if cause:
                    lost[same] = cause
                    self._lost(unsolved, c, cause)
        self._parts(agg, path, pf)
        for key in [k for k in agg if k[0] == "queries" and not k[3] and any((*k[:3], how) in agg for how in ("reads", "writes"))]:
            del agg[key]  # another line says what is done
        self._deps.update(e.dst_file for e in agg.values())
        if len(self._memos) and sum(map(len, self._memos.values())) > MAX_NOTES:
            self._memos.clear()
        numbers = self._facts
        edges = list(agg.values())
        return FileLinks(edges, self._handed, self._unknown, routed, array("I", [numbers.setdefault(f, len(numbers)) for f in flatten(self._deps, path)]), edges_digest(edges), marshal.dumps([(n, cause, *row) for (n, cause), row in unsolved.items()]) if unsolved else b"")

    def _cause(self, path: str, c: CallRef) -> str:
        """Why a call found no target. Empty when nobody would look for it: a name without a receiver that nothing here defines."""
        if not c.receiver:
            return "a function that was handed in" if self._hidden(path, c.caller, c.name) is not None or self._is_parameter(path, c.caller, c.name) else ""
        if "…" in c.receiver:
            return "receiver type unknown"
        found = self.receiver_type(path, c.caller, c.receiver.strip(), via=c.via)
        return "receiver type unknown" if found is None else "outside" if found[0] in ("foreign", "module") else "not defined by the known type"

    @staticmethod
    def _lost(unsolved: dict[tuple[str, str], list], c: CallRef, cause: str) -> None:
        row = unsolved.setdefault((c.name, cause), [0, ()])
        row[0] += 1
        if len(row[1]) < MAX_EXAMPLES:
            row[1] += (c.line,)

    def _count_unknown(self) -> None:
        """Bring the calls without a target together, for names that something in the repository has."""
        defined = {n for (_, n), refs in self.names.items() if any(self.files[p].symbols[i].kind in FUNCTION_KINDS for p, i in refs[:20])}
        found: dict[str, dict[str, dict]] = defaultdict(dict)

        def add(name: str, cause: str, count: int, path: str, lines: tuple) -> None:
            row = found[name].setdefault(cause, {"count": 0, "examples": []})
            row["count"] += count
            row["examples"] += [{"path": path, "line": n} for n in lines[: MAX_EXAMPLES - len(row["examples"])]]

        for path, links in self.out.state.links.items():
            for name, cause, count, lines in marshal.loads(links.unsolved) if links.unsolved else ():
                if name in defined:
                    if cause == "outside":
                        self.out.outside[name] = self.out.outside.get(name, 0) + count
                    else:
                        add(name, cause, count, path, lines)
            for x in links.unknown:
                add("", "name chosen while running", 1, path, (x["line"],))
        kept = sorted(found, key=lambda n: (n != "", -sum(r["count"] for r in found[n].values()), n))[:MAX_UNKNOWN]
        self.out.unknown = {n: found[n] for n in kept}

    def _call(self, agg: dict, path: str, src: SymRef | None, c: CallRef, saves: bool) -> bool:
        """Record what a call reaches. False when nothing is known about it."""
        if self._data_access(agg, path, src, c) or self._queued(agg, path, src, c):
            return True
        for arg in c.args:  # map(self.clean), then(exports.done): methods handed over by name
            if "." in arg and (c.caller, arg) not in self._later and (given := self._named(path, c, arg)) and given[0] != src:
                self._edge(agg, "calls", path, src, given[0], c.line, min(given[1], 0.8), "passed as a value", arg)
        if c.name in ("bind", "call", "apply") and self._fam(path) == "js" and c.receiver and (given := self._named(path, c, c.receiver)):
            self._edge(agg, "calls", path, src, given[0], c.line, min(given[1], 0.8) if c.name == "bind" else given[1], "passed as a value" if c.name == "bind" else f"through .{c.name}()", "")
            return True
        res = self.resolve_call(path, c)
        if not res:
            return False
        ref, conf, how = res
        target = self.sym(ref)
        if c.kind == "render":
            self._edge(agg, "renders", path, src, ref, c.line, conf, how, c.name)
        elif target.meta.get("model") and target.kind not in FUNCTION_KINDS and src and saves:
            self._edge(agg, "queries", path, src, ref, c.line, min(conf, 0.9), "model used in code", "writes")
        elif target.kind == "variable" and not c.receiver and self.fam[ref[0]] in ("js", "python") and ref != src and _HOLDS_FUNCTION.search(target.signature):
            self._edge(agg, "calls", path, src, ref, c.line, conf, how, "")  # const variants = cva(...); variants({...})
        elif target.kind not in ("variable", "key", "heading"):
            label = "calls itself" if src == ref else "creates" if c.kind == "new" or target.kind not in FUNCTION_KINDS else ""
            self._edge(agg, "calls", path, src, ref, c.line, conf, how, label)
            for other in self.ties:
                self._edge(agg, "calls", path, src, other, c.line, conf, how, label)
            if c.receiver and target.kind == "method" and not PARENT.match(c.receiver):
                self._dispatch(agg, path, src, ref, c, conf)
            if target.meta.get("calls_params"):
                self._passed_in(path, ref, c)
        return True

    def _is_parameter(self, path: str, caller: int | None, name: str) -> bool:
        """A parameter hides the function with its name, also where it is only handed on."""
        for i, s in self._scopes(path, caller):
            if s.params:
                names = self._params.get((path, i))
                if names is None:
                    names = self._params[(path, i)] = {re.split(r"\W", p.lstrip("(*&$."), maxsplit=1)[0] for p in s.params}
                if name in names:
                    return True
        return False

    def _named(self, path: str, c: CallRef, name: str) -> Found | None:
        """The function that a name or a dotted name written as a value stands for."""
        if self._is_parameter(path, c.caller, name):
            return None
        if not re.match(r"^[\w$.]+$", name) or self._hidden(path, c.caller, name.split(".")[0]) is not None and "." not in name:
            return None
        head, _, last = name.rpartition(".")
        hit = self._resolve_call(path, CallRef(last, c.line, head, c.caller, via="." if head else ""))
        return hit if hit and self.sym(hit[0]).kind in FUNCTION_KINDS and hit[2] != _ONLY_NAME else None

    def _passed_in(self, path: str, ref: SymRef, c: CallRef) -> None:
        """``retry(send)``: the function that receives ``send`` is the one that calls it."""
        target = self.sym(ref)
        for param, arg in zip(target.params, c.args, strict=False):
            param = re.split(r"\W", param.lstrip("*&$."), maxsplit=1)[0]
            if not arg or param not in target.meta["calls_params"] or self._hidden(path, c.caller, re.split(r"\W", arg)[0]) is not None:
                continue
            given = self._named(path, c, arg)
            if given and given[0] != ref:
                self._handed.append((ref, given[0], param))

    @remembered("_memos")
    def _kinds_of(self, base: SymRef) -> set[SymRef]:
        """A type and everything derived from it."""
        seen, todo = {base}, [base]
        while todo and len(seen) < 2000:
            ref = todo.pop()
            self._deps.add(("derived", ref))
            new = [d for d in self.derived.get(ref, []) if d not in seen]
            seen.update(new)
            todo += new
        return seen

    def _made_here(self, path: str, c: CallRef) -> bool:
        """Whether the object was created as a known class in this function, so that no derived class can stand in for it."""
        recv = c.receiver.strip()
        if re.fullmatch(r"\(?(?:new\s+)?(?:\w+\.)*[A-Z]\w*(?:<[^<>]*>)?\([^()]*\)\)?", recv):
            return True
        for _, s in self._scopes(path, c.caller) if re.fullmatch(r"\$?\w+", recv) else ():
            if recv.lstrip("$") in s.meta.get("types", {}):
                return recv.lstrip("$") in s.meta.get("made", ())
        return False

    def _possible(self, path: str, src: SymRef | None, c: CallRef, others: list[SymRef]) -> list[SymRef]:
        """Leave out replacements that cannot run at this place."""
        recv = c.receiver.strip()
        own = recv in _SELF_ROOTS
        if own:
            static = self.enclosing_type(path, c.caller)
        else:
            found = self.receiver_type(path, c.caller, recv, via=c.via) if "…" not in recv else None
            static = found[1] if found and found[0] == "type" else None
        if static is None:
            return others
        shape = self.sym(static)  # an interface cannot be created: ResponseWriter(w) in Go only changes the view on w
        if not own and shape.kind not in ("interface", "trait", "protocol") and "interface" not in shape.signature and self._made_here(path, c):
            return []
        family, out = self._kinds_of(static), []
        for o in others:
            holder = self.enclosing_type(*o)
            if holder is None:
                out.append(o)
            elif holder in family:
                running = self.member(holder, self.sym(src).name) if own and src and self.sym(src).kind == "method" else None
                if running is None or running[0] == src or self.sym(running[0]).meta.get("passes_on"):
                    out.append(o)
        return out

    def _dispatch(self, agg: dict, path: str, src: SymRef | None, ref: SymRef, c: CallRef, conf: float) -> None:
        """The object decides at run time which version of a method runs, so its replacements are possible targets."""
        self._deps.add(("replaced", ref))
        others, line = [o for o in self.replaced_by.get(ref, []) if self._can_reach(path, o[0])], c.line
        single = len(others) == 1
        others = self._possible(path, src, c, others) if others else []
        if not others or len(others) > MANY:
            return
        target, holder = self.sym(ref), self.enclosing_type(*ref)
        empty = not target.meta.get("default") and (target.meta.get("abstract") or target.meta.get("declaration") or re.search(r"\babstract\b", target.signature)
                                                    or holder and self.sym(holder).kind in ("interface", "trait", "protocol"))
        only = single and empty
        if empty and holder:
            self._deps.add(("bound", self.sym(holder).name))
        if empty and holder and (made := self.container.get(self.sym(holder).name)):
            chosen = [o for o in others if (t := self.enclosing_type(*o)) and self.sym(t).name == made]
            if chosen:
                self._edge(agg, "calls", path, src, chosen[0], line, min(conf, 0.85), f"registered for {self.sym(holder).name} in the dependency container", "")
                return
        if not empty and (("calls", src, ref) in agg):
            edge = agg[("calls", src, ref)]
            edge.confidence, edge.provenance = min(edge.confidence, 0.85), f"{edge.provenance}, unless a derived type replaces it"
        for o in others if len(others) <= 4 else ():
            if o != src:
                self._edge(agg, "calls", path, src, o, line, min(conf, 0.8 if only else 0.6), "only implementation in this repository" if only else "may run instead, depending on the object", "")

    def _parts(self, agg: dict, path: str, pf: ParsedFile) -> None:
        """A field whose type is a class of this repository: the class has one of them, or many."""
        for i, s in enumerate(pf.symbols):
            for f in s.meta.get("attrs", ()) if s.kind != "interface" else ():
                many = _MANY_OF.search(f["type"]) is not None
                for before, name in dict.fromkeys(re.findall(r"((?:\b\w+(?:\.|::|\\))*)\b([A-Z]\w*)", f["type"])):
                    hit = self._qualified(path, before.rstrip(".:\\"), name) if before else self._type_named(path, name)
                    if not hit or hit[0] == (path, i) or self.sym(hit[0]).kind in ("type", "impl"):
                        continue
                    key = "references", (path, i), hit[0]
                    if key in agg and agg[key].label.startswith("has "):
                        continue
                    conf = min(hit[1], 0.8 if f.get("set_in") == "constructor" and pf.language in ("python", "ruby", "javascript") else 1.0)
                    agg[key] = Edge("references", path, hit[0][0], (path, i), hit[0], f["line"], conf, f"type of the field {f['name']}"[:80], "has many" if many else "has a")

    def _qualified(self, path: str, before: str, name: str, near: int | None = None) -> Found | None:
        """What ``before.name`` stands for. ``typing.Mapping`` is not the class ``Mapping`` of this file, and ``order.Customer`` is a field."""
        parts = re.split(r"\.|::|\\", before)
        self._deps.add(("bindings", path))
        if parts[0] in _OUTSIDE and parts[0] not in self.top[path]:
            return None
        came = self.receiver_type(path, near, before) if "\\" not in before else None
        if came and came[0] == "foreign":
            return None
        if came and came[0] == "module" and (ref := self._in_module(came[1], name)):
            return ref, min(came[2], 0.98), "module member"
        if not came and self.fam[path] == "python" and any(parts[0] in i.aliases or not i.names and not i.aliases and parts[0] == i.module.split(".")[0] for i in self.files[path].imports):
            return None
        hit = self._type_named(path, name)
        if not hit:
            return None
        holder = self.sym(hit[0]).parent
        places = {*re.split(r"[/.\-]", hit[0][0].lower()), *re.split(r"\W+", self.files[hit[0][0]].package.lower())}
        while holder is not None:
            around = self.files[hit[0][0]].symbols[holder]
            places.update(re.split(r"\W+", around.name.lower()))
            holder = around.parent
        if parts[0] in ("crate", "super", "self") and hit[0][0] and self.fam[path] == "rust" or parts[-1].lower() in places - {""}:
            return hit
        return None

    def _mention(self, agg: dict, path: str, src: SymRef | None, c: CallRef) -> None:
        if self._hidden(path, c.caller, c.name) is not None or c.caller is None and self.fam[path] == "python" and c.name in self.files[path].inner or (c.caller, c.name) in self._later or c.kind == "ref" and self._is_parameter(path, c.caller, c.name):
            return
        res = self._qualified(path, c.receiver, c.name, c.caller) if c.receiver else self.lookup(path, c.name, c.caller)
        if not res:
            return
        ref, conf, how = res
        target = self.sym(ref)
        self._deps.add(("bases", src))
        if src == ref or target.kind in ("key", "heading") or ref in self.base_types.get(src, []):
            return
        if c.kind == "event":
            self._edge(agg, "calls", path, src, ref, c.line, conf, f"event handler {c.arg0}", c.arg0)
        elif c.kind == "ref" and target.meta.get("model") and src and self.sym(src).kind in FUNCTION_KINDS | {"variable"}:
            self._edge(agg, "queries", path, src, ref, c.line, min(conf, 0.85), "model used in code", self._handed_to.get((c.caller, c.name), ""))
        elif target.kind in FUNCTION_KINDS:
            if target.kind != "method" and c.kind == "ref":
                self._edge(agg, "calls", path, src, ref, c.line, min(conf, 0.8), "passed as a value", c.name)
        elif target.kind != "variable":
            self._edge(agg, "references", path, src, ref, c.line, conf, how, c.name)

    def _queued(self, agg: dict, path: str, src: SymRef | None, c: CallRef) -> bool:
        """``send_mail.delay(...)``: a worker runs the task later."""
        if c.name in ("delay", "apply_async", "s", "si", "enqueue", "send") and c.receiver and self.files[path].language == "python":
            hit = self._named(path, c, c.receiver)
            if hit and self.sym(hit[0]).meta.get("task"):
                self._edge(agg, "publishes", path, src, hit[0], c.line, min(hit[1], 0.95), "queued to run later in a worker", self.sym(hit[0]).name)
                return True
        if c.name in ("perform_async", "perform_later", "perform_in") and (owner := self._type_named(path, c.receiver.split("::")[-1])) and (m := self.member(owner[0], "perform")):
            self._edge(agg, "publishes", path, src, m[0], c.line, min(owner[1], 0.95), "queued to run later in a worker", self.sym(owner[0]).name)
            return True
        return False

    def _stored_type(self, path: str, src: SymRef, c: CallRef, last: str) -> tuple[SymRef, str] | None:
        """The model behind ``this.orders`` or ``_db.Orders`` when a repository or set of rows is declared for it."""
        owner = self.enclosing_type(path, c.caller)
        for s in (self.sym(owner) if owner else None, self.sym(src)):
            if s and (kind := s.meta.get("repos", {}).get(last)) and (hit := self._type_named(path, kind)):
                return hit[0], f"stored through {last}"
        self._deps.add(("store", last))
        if (kind := self.stores.get(last)) and (hit := self._type_named(path, kind)):
            return hit[0], f"rows of {last}"
        found = self.receiver_type(path, c.caller, c.receiver, via=c.via) if "…" not in c.receiver else None
        if found and found[0] == "type" and (kind := self.sym(found[1]).meta.get("entity")) and (hit := self._type_named(found[1][0], kind)):
            return hit[0], f"stored through {self.sym(found[1]).name}"
        return None

    def _data_access(self, agg: dict, path: str, src: SymRef | None, c: CallRef) -> bool:
        """``Order.objects.filter()``, ``prisma.order.findMany()``: a call on a stored type is a query."""
        if not c.receiver or src is None or not self.models and not self.has_stores:
            return False
        if (done := self._on_instance(agg, path, src, c)) is not None:
            return done
        if not self.has_stores and c.receiver[0].islower() and (self._fam(path) != "js" or "." not in c.receiver):
            return False
        steps = [x for x in re.split(r"\.|::|->|\?\.", re.sub(r"\([^()]*\)", "", c.receiver)) if x]
        first = steps[0].lstrip("$@&*") if steps else ""
        self._deps.add(("model", first.lower()))
        if first[:1].isupper() and first.lower() in self.models and first not in self.foreign[path] and self._hidden(path, c.caller, first) is None:
            hit = self.lookup(path, first, c.caller) or self._unique(self._fam(path), first, path)
            if hit and self.sym(hit[0]).meta.get("model") and not self.member(hit[0], c.name):
                self._edge(agg, "queries", path, src, hit[0], c.line, min(hit[1], 0.95), f"{c.name}() on a stored type", access(c.name))
                return True
        if steps and self.has_stores and (stored := self._stored_type(path, src, c, steps[-1].lstrip("$@&*"))):
            self._edge(agg, "queries", path, src, stored[0], c.line, 0.85, stored[1], access(c.name))
            return self.resolve_call(path, c) is None
        if c.name in ("insert", "update", "delete", "from", "leftJoin", "innerJoin", "rightJoin", "fullJoin") and c.args and c.args[0] and self._fam(path) == "js":  # db.insert(users) of Drizzle
            hit = self.lookup(path, c.args[0], c.caller)
            if hit and self.sym(hit[0]).meta.get("model"):
                self._edge(agg, "queries", path, src, hit[0], c.line, min(hit[1], 0.95), f"Drizzle {c.name}()", "writes" if c.name in ("insert", "update", "delete") else "reads")
                return True
        if len(steps) > 1 and steps[-2] == "query" and self._fam(path) == "js" and (hit := self.models.get(steps[-1].lower())) and self._fam(hit[0]) == "js":
            self._deps.add(("model", steps[-1].lower()))
            self._edge(agg, "queries", path, src, hit, c.line, 0.95, f"Drizzle {c.name}()", access(c.name))
            return True
        if len(steps) > 1 and steps[-2] in ("models", "sequelize") and self._fam(path) == "js" and (ref := self.models.get(steps[-1].lower())) and self._fam(ref[0]) == "js":
            self._deps.add(("model", steps[-1].lower()))
            self._edge(agg, "queries", path, src, ref, c.line, 0.95, f"Sequelize {c.name}()", access(c.name))
            return True
        if len(steps) > 1 and self._fam(path) == "js" and re.search(r"(prisma|db|tx)$", steps[-2], re.I):
            self._deps.add(("model", steps[-1].lower()))
            ref = self.models.get(steps[-1].lower())
            if ref and self.files[ref[0]].language == "prisma":
                self._edge(agg, "queries", path, src, ref, c.line, 0.95, f"Prisma {c.name}()", access(c.name))
                return True
        return False

    def _on_instance(self, agg: dict, path: str, src: SymRef, c: CallRef) -> bool | None:
        """``order.save()`` and ``session.add(order)``: work on one stored object. None when it is something else."""
        how, found, itself = _INSTANCE.get(c.name.rstrip("!")), None, True
        if how:
            found = self._stored_object(path, c.caller, c.receiver, c.via)
        if not found and c.name.lower() in GIVEN and c.args and c.args[0] and _SESSION.search(c.receiver):
            how, found, itself = GIVEN[c.name.lower()], self._stored_object(path, c.caller, c.args[0], "."), False
        if not found:
            return None
        ref, conf, why = found
        self._edge(agg, "queries", path, src, ref, c.line, conf, f"{c.name}() on an object: {why}"[:80], how)
        return (self.member(ref, c.name) if itself else self.resolve_call(path, c)) is None

    def _stored_object(self, path: str, caller: int | None, name: str, via: str) -> Found | None:
        """The stored type of the object that a variable holds."""
        name = name.lstrip("$")
        if "…" in name[1:]:
            return None
        if one := next((s.meta["each"][name.lstrip("…")] for _, s in self._scopes(path, caller) if name.lstrip("…") in s.meta.get("each", ())), None):
            hit = self._named_in(path, caller, one)
            return (hit[0], hit[1], f"one of {self.sym(hit[0]).name}") if hit else None
        if name[:1] == "…":
            return None
        found = self.receiver_type(path, caller, name, via=via)
        if found and found[0] == "type" and self.sym(found[1]).meta.get("model"):
            return found[1], min(found[2], 0.95), found[3]
        alias = self._alias(path, caller, name.lstrip("$")) if found is None or found[0] == "foreign" else None
        hit = self._named_in(path, caller, alias[1]) if alias else None
        return (hit[0], hit[1], f"set from {self.sym(hit[0]).name}") if hit else None

    def _named_in(self, path: str, caller: int | None, text: str) -> tuple[SymRef, float] | None:
        """The stored type that a query is written on."""
        for m in re.finditer(r"\b([A-Z]\w+)\b", text):  # Order.objects.get(...), get_object_or_404(Order, ...), Order::find($id)
            self._deps.add(("model", m[1].lower()))
            if m[1].lower() in self.models and (hit := self._type_named(path, m[1])) and self.sym(hit[0]).meta.get("model"):
                return hit[0], min(hit[1], 0.8)
        if caller is not None and (m := re.match(r"^(?:await\s+)?\$?((?:\w+(?:\.|->))*\w+)(?:(?:\.|->)\w+\(|$)", text)):  # this.orders.find()
            stored = self._stored_type(path, (path, caller), CallRef("", 0, m[1], caller, via="."), re.split(r"\.|->", m[1])[-1]) if self.has_stores else None
            if stored:
                return stored[0], 0.8
        return None

    def _indirect(self, agg: dict, path: str, src: SymRef | None, c: CallRef) -> None:
        """Calls whose target is worked out while the program runs. Never verified; listed as unknown when nothing is known."""
        hits = [x for x in self._candidates(path, c.caller, c.receiver) if self.sym(x[0]).kind in FUNCTION_KINDS]
        for ref, conf, how in hits:
            self._edge(agg, "calls", path, src, ref, c.line, min(conf, 0.85), how, c.name)
        if not hits:
            self._unknown.append({"file": path, "line": c.line, "text": c.receiver, "why": "The target is chosen while the program runs"})

    def _candidates(self, path: str, caller: int | None, expr: str) -> list[Found]:
        if m := re.match(r"^getattr\(\s*([\w.]+)\s*,\s*([fF]?)[\"']([^\"'{]*)([\"']\s*[),])?", expr):
            found = self.receiver_type(path, caller, m[1])
            if not found or found[0] != "type" or len(m[3]) < 3:
                return []
            if m[4] and not m[2]:
                hit = self.member(found[1], m[3])
                return [(hit[0], 0.8, "looked up by name with getattr")] if hit else []
            self._deps.add(found[1][0])
            hits = [(found[1][0], i) for n, i in self.members.get(found[1], {}).items() if n.startswith(m[3])]
            return [(h, 0.5, f"name built while running: {m[3]}…") for h in hits] if len(hits) <= 2 * MANY else []
        m = re.match(r"^(?:self\.|this\.)?(\w+)(?:\[(.+)\]|\.get\((.+)\))$", expr)
        if not m:
            return []
        name, key, home = m[1], (m[2] or m[3]).split(",")[0].strip(), path
        table = self._table(path, name, caller)
        if table is None and name in self.bindings.get(path, {}):
            home, orig = self.bindings[path][name]
            self._deps.add(("inside", home))
            table = self._table(home, orig, None)
        if table is None:
            return []
        items, exact = table["items"], key[:1] in ("'", '"') and key.strip("\"'") in table["items"]
        out = []
        for value in [items[key.strip("\"'")]] if exact else list(items.values())[: 2 * MANY]:
            head, _, last = value.rpartition(".")
            if hit := self._resolve_call(home, CallRef(last, 0, head, table["owner"], via="." if head else "")):
                out.append((hit[0], 0.85 if exact else 0.6, f"stored in {name}" + ("" if exact else ", chosen while running")))
        return out

    def _table(self, path: str, name: str, caller: int | None) -> dict | None:
        tables = [t for t in self.files[path].tables if t["name"] == name]
        return next((t for t in tables if t["owner"] == caller), tables[0] if tables else None)

    def _relations(self, path: str, pf: ParsedFile) -> None:
        for i, s in enumerate(pf.symbols):
            related: set[SymRef] = set()
            for r in sorted(s.meta.get("refs", []), key=lambda r: "." not in r) if s.meta.get("model") else []:  # a key column says more than an object link
                local = self.top[path].get(r) if pf.language in ("sql", "prisma") else None
                hit = (path, local) if local is not None else self.models.get(r.lower()) or self.models.get(r.split(".")[0].lower()) or ("." in r and r.rsplit(".", 1)[-1][:1].isupper() and self.models.get(r.rsplit(".", 1)[-1].lower()) or None)
                if pf.language == "prisma" and hit and self.dir[hit[0]] != self.dir[path]:
                    continue  # another schema
                if hit and hit != (path, i) and hit not in related:
                    related.add(hit)
                    self.out.edges.append(Edge("relates", path, hit[0], (path, i), hit, s.start_line, 0.95, "foreign key or relation", r))

    @staticmethod
    def _edge(agg: dict, kind: str, path: str, src: SymRef | None, dst: SymRef, line: int, conf: float, how: str, label: str) -> None:
        key = (kind, src, dst, label) if kind == "queries" else (kind, src, dst)
        if key not in agg or agg[key].confidence < conf:
            agg[key] = Edge(kind, path, dst[0], src, dst, line, conf, how, label)

    # -- routers and requests ---------------------------------------------------
    @cached_property
    def _bound_inside(self) -> dict[str, dict[str, tuple[str, str]]]:
        """file -> names that are imported inside one of its functions, as in an application factory."""
        out: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
        for (path, _), names in self.scoped.items():
            for name, found in names.items():
                if found[0]:
                    out[path].setdefault(name, found)
        return out

    def _router(self, path: str, target: str) -> tuple[str, str] | None:
        """(file, variable) of a router that is mounted somewhere; the variable is empty when the whole file is meant."""
        pf, binds = self.files[path], self.bindings.get(path, {})
        if path in self._bound_inside:
            binds = self._bound_inside[path] | binds
        if target.startswith("require:"):
            spec, _, name = target[8:].partition("#")
            hits = self.resolve_module(path, pf, spec, [])
            if hits and name and name.endswith("Module"):  # an Angular module keeps its routes in itself or in a routing module that it imports
                near = [hits[0][0], *(t for t, _ in self.bindings.get(hits[0][0], {}).values() if t and "routing" in posixpath.basename(t))]
                return next(((p, "") for p in near if self.files[p].endpoints), None)
            return (hits[0][0], name or self.files[hits[0][0]].exports.get("default", "") or ("*default" if any(e.router == "*default" for e in self.files[hits[0][0]].endpoints) else "")) if hits else None
        if target.startswith(("type:", "own:", "fn:")):
            return router_of(self, path, target)
        head, _, var = target.rpartition(".")
        if head in binds:
            home, orig = binds[head]
            return home, var if orig == "*" else ""
        if target in binds:
            home, orig = binds[target]
            if orig in ("*", "default"):
                return home, self.files[home].exports.get("default") or self.files[home].default_export
            ref = self._exported(home, orig)
            return (ref[0], self.sym(ref).name) if ref else (home, orig)
        if pf.language == "rust":  # .service(show), .nest("/users", users::routes())
            head, _, last = target.rpartition("::")
            hit = self._resolve_call(path, CallRef(last, 0, head, None, via="::" if head else ""))
            return (hit[0][0], f"fn {self.sym(hit[0]).name}") if hit else None
        if head and pf.language == "python":  # include("shop.urls")
            hits = self.resolve_module(path, pf, target, [])
            return (hits[-1][0], "") if hits else None
        return (path, target) if target in self.top[path] or not head else None

    def _mounts(self) -> dict[tuple[str, str], list[tuple[str, str, str, bool, int, str]]]:
        """router -> where it is mounted: (file, router there, prefix, whether the prefix replaces the router's own, line, why the prefix is not certain)."""
        out: dict[tuple[str, str], list] = defaultdict(list)
        for path, pf in self.files.items():
            for m in pf.mounts:
                if (child := self._router(path, m["target"])) and child != (path, m["on"]):
                    at = m.get("symbol")  # function add(api) { api.route("/user", user) }: api is what the caller gives
                    on = f"{at}:{m['on']}" if at is not None and m["on"] in pf.symbols[at].params and m["on"] in {pf.symbols[at].params[i] for i in self._takes_router.get(pf.symbols[at].name, {}).get((path, at), ())} else m["on"]
                    out[child].append((path, on, m["prefix"], m["replaces"], m["line"], "the prefix is not known" if m.get("unsure") else ""))
                    if m.get("unsure") and not m["prefix"] and (known := self._written(path, m["line"], m.get("expr", ""))):
                        out[child][-1] = path, m["on"], known[0], m["replaces"], m["line"], _default_note(m["expr"]) if known[1] else ""
        for child, places in out.items():  # a test that mounts a router somewhere else does not give it a second address
            if not is_test_path(child[0]) and (real := [p for p in places if not is_test_path(p[0])]):
                places[:] = real
        for path, links in self.out.state.links.items() if self._takes_router else ():
            for ref, args, line in links.routed:
                for at in self._takes_router[self.sym(ref).name][ref]:
                    if at < len(args) and args[at] and (ref[0] == path or not is_test_path(path) or is_test_path(ref[0])):
                        out[(ref[0], f"{ref[1]}:{self.sym(ref).params[at]}")].append((path, args[at], "", False, line, ""))
        return out

    @cached_property
    def _takes_router(self) -> dict[str, dict[SymRef, list[int]]]:
        """``func Register(rg *gin.RouterGroup) { rg.GET(...) }``: name -> function -> which of its parameters is a router."""
        out: dict[str, dict[SymRef, list[int]]] = {}
        for path, pf in self.files.items():
            groups = {w["on"]: w["parent"] for w in pf.wires if w["kind"] == "group"}
            for e in pf.endpoints:
                var = e.router
                for _ in range(4):  # users := api.Group("/users") inside func Register(api *gin.RouterGroup)
                    if e.symbol is None or not var or var in pf.symbols[e.symbol].params:
                        break
                    var = groups.get(var, "")
                if var and e.symbol is not None and var in (params := pf.symbols[e.symbol].params):
                    places = out.setdefault(pf.symbols[e.symbol].name, {}).setdefault((path, e.symbol), [])
                    if (at := params.index(var)) not in places:
                        places.append(at)
            for m in pf.mounts:
                if (i := m.get("symbol")) is not None and m["on"] and m["on"] in (params := pf.symbols[i].params):
                    places = out.setdefault(pf.symbols[i].name, {}).setdefault((path, i), [])
                    if (at := params.index(m["on"])) not in places:
                        places.append(at)
        return out

    def _router_elsewhere(self, path: str, var: str) -> tuple[str, str] | None:
        """``from . import bp`` and then ``@bp.route(...)``: the router belongs to the file that makes it."""
        if not var or var in self.top[path] or var not in self.bindings.get(path, {}) or self.fam[path] != "python":
            return None
        home = self._router(path, var)
        return home if home and home[1] and home[0] != path else None

    def _prefixes(self, path: str, var: str, mounts: dict, symbol: int | None = None, seen: frozenset = frozenset()) -> list[str]:
        if (path, var) in seen or len(seen) > 6:
            return [""]
        if home := self._router_elsewhere(path, var):
            return self._prefixes(*home, mounts, None, seen | {(path, var)})
        own, seen = self._given_prefix.get((path, var)) or self.files[path].prefixes.get(var, ""), seen | {(path, var)}
        places = mounts.get((path, f"{symbol}:{var}"), []) if symbol is not None else []
        places = places or mounts.get((path, var), []) or (mounts.get((path, ""), []) if var else [])
        if not places and symbol is not None and (group := self._groups.get((path, var))) and group["parent"] != var:
            up = group["parent"]  # its own prefix has those of the groups around it in this file, but not that of a parameter
            for _ in range(4):
                if up in self.files[path].symbols[symbol].params or (path, up) not in self._groups:
                    break
                up = self._groups[(path, up)]["parent"]
            if mounts.get((path, f"{symbol}:{up}")):
                return list(dict.fromkeys(join_path(outer, own) for outer in self._prefixes(path, up, mounts, symbol, seen)))[:4]
        out = [join_path(outer, prefix, "" if replaces else own) for home, on, prefix, replaces, *_ in places[:4] for outer in self._prefixes(home, on, mounts, None, seen)]
        return list(dict.fromkeys(out))[:4] or [own]

    @cached_property
    def _loose_routers(self) -> dict[tuple[str, str], bool]:
        """Routers that have no address of their own -> whether their own prefix is not written as text."""
        out = {}
        for p, pf in self.code.items():
            for w in pf.wires:
                if w["kind"] == "router":
                    out[(p, w["on"])] = w["unsure"]
                    if w["unsure"] and (known := self._written(p, w["line"], w.get("expr", ""))):
                        self._given_prefix[(p, w["on"])] = known[0]
                        out[(p, w["on"])] = known[1]
                        self._from_default[(p, w["on"])] = _default_note(w["expr"])
        return out

    def _written(self, path: str, line: int, expr: str, level: int = 0) -> tuple[str, bool] | None:
        """(address, whether the surroundings can change it) that a name stands for: a constant, or the default of a setting."""
        if not expr or level > 3:
            return None
        head, _, last = expr.rpartition(".")
        around = self._around(path, line)
        if head:
            found = self.receiver_type(path, around, head)
            if found and found[0] == "type":
                for ref in self._lineage(found[1]):
                    if field_ := next((f for f in self.sym(ref).meta.get("attrs", ()) if f["name"] == last), None):
                        return (field_["value"], True) if field_.get("value") else None
                return None
            ref = self._in_module(found[1], last) if found and found[0] == "module" else None
            if ref is None and head == "settings" and self.fam[path] == "python":  # django.conf.settings
                homes = [(p, self.top[p][last]) for p in self.code if re.search(r"(^|/)settings(/|\w*\.py$)", p) and last in self.top[p] and not self._aside(p)[1]]
                ref = homes[0] if len(homes) == 1 else None
            if ref is None and (hit := self.lookup(path, head, around)):  # const config = { base: "/api" }
                m = re.search(rf"[{{,]\s*[\"']?{re.escape(last)}[\"']?\s*:\s*(.*)", self.sym(hit[0]).signature)
                return _address(m[1]) if m else None
        else:
            hit = self.lookup(path, last, around)
            ref = hit[0] if hit else None
        if ref is None or self.sym(ref).kind != "variable":
            return None
        value = self.sym(ref).signature.partition("=")[2].strip()
        return _address(value) or (self._written(ref[0], self.sym(ref).start_line, value, level + 1) if re.fullmatch(r"[\w.]+", value) else None)

    def text_behind(self, path: str, line: int, expr: str, level: int = 0) -> str:
        """The text that a name stands for: a constant, an entry of an object, or what a setting falls back to."""
        if level > 3 or not re.fullmatch(r"[\w$.]+", expr):
            return ""
        head, _, last = expr.rpartition(".")
        hit = self.lookup(path, head.split(".")[0] if head else last, self._around(path, line))
        if not hit and head and (home := self.bindings.get(path, {}).get(head)) and home[0]:  # import config from "./config"
            whole = self.configs.get(home[0]) or ""
            signatures = [whole, *(s.signature for s in self.files[home[0]].symbols)]
        elif hit:
            signatures = [self.sym(hit[0]).signature]
        else:
            return ""
        for said in signatures:
            m = re.search(rf"[{{,]\s*[\"']?{re.escape(last)}[\"']?\s*:\s*([^,}}\n]+)", said) if head else re.search(r"=\s*(.+)", said)
            if m and (t := re.search(r"(?:^|\|\||\?\?|,)\s*[\"'`]([\w.:\-]+)[\"'`]\s*\)?\s*;?$", m[1].strip())):
                return t[1]
            if m and re.fullmatch(r"[\w$.]+", m[1].strip().rstrip(";")):
                return self.text_behind(hit[0][0] if hit else path, 1, m[1].strip().rstrip(";"), level + 1)
        return ""

    def _doubt(self, path: str, e, var: str, symbol: int | None, seen: frozenset = frozenset()) -> str:  # noqa: ANN001
        """Why the address of a route may be incomplete. Empty when every part of it is known."""
        if e.unsure:
            return "a part of the address is not written as text"
        if (path, var) in seen or len(seen) > 6:
            return ""
        if home := self._router_elsewhere(path, var):
            return self._doubt(home[0], _NO_DOUBT, home[1], None, seen | {(path, var)})
        group = self._groups.get((path, var))
        if group and group.get("unsure") or self._loose_routers.get((path, var)):
            return self._from_default.get((path, var), "the prefix is not known")
        places = self.mounted.get((path, f"{symbol}:{var}"), []) if symbol is not None else []
        places = places or self.mounted.get((path, var), []) or (self.mounted.get((path, ""), []) if var else [])
        if not places:
            given = symbol is not None and var in self.files[path].symbols[symbol].params and self.files[path].symbols[symbol].name in self._takes_router
            loose = (path, var) in self._loose_routers or (e.needs_mount and not seen) or given and not group
            return "it is not known where this router is mounted, so the address may lack its beginning" if loose else ""
        if why := next((p[5] for p in places if p[5]), ""):
            return why
        return next((why for home, on, *_ in places[:4] if (why := self._doubt(home, _NO_DOUBT, on, None, seen | {(path, var)}))), "")

    @cached_property
    def _groups(self) -> dict[tuple[str, str], dict]:
        return {(p, w["on"]): w for p, pf in self.code.items() for w in pf.wires if w["kind"] == "group"}

    def link_endpoints(self) -> None:
        mounts = self.mounted = self._mounts()
        loose = self._loose_routers
        nest = next((p for p, pf in self.code.items() if "*nest" in pf.prefixes), "")
        everywhere = (self._given_prefix.get((nest, "*nest")) or self.files[nest].prefixes["*nest"]) if nest else ""
        nest_doubt = self._from_default.get((nest, "*nest"), "the prefix is not known") if loose.get((nest, "*nest")) else ""
        folders = pages.autoloads(self)
        for path, pf in self.files.items():
            autoloaded = pages.autoloaded(path, folders)
            for e in pf.endpoints:
                first = autoloaded if autoloaded and e.framework == "Express-style" else everywhere if e.framework == "NestJS" else "api" if e.framework == "Laravel" and path.endswith("routes/api.php") else ""
                own = e.symbol if e.handler and e.symbol is not None and pf.symbols[e.symbol].name == e.handler else None
                doubt = self._doubt(path, e, e.router, e.symbol) or (nest_doubt if e.framework == "NestJS" else "")
                for prefix in self._prefixes(path, e.router, mounts, e.symbol):
                    self._endpoint(path, pf, e.method, join_path(first, prefix, e.path), e.line, e.framework, e.handler, own, e.host)
                    if doubt:
                        self.out.endpoints[-1].confidence, self.out.endpoints[-1].note = min(self.out.endpoints[-1].confidence, 0.8 if doubt.startswith("from the default") else 0.6), doubt
                    self.routes.append((self.out.endpoints[-1], e, path))
            before = len(self.out.endpoints)
            self._file_routes(path, pf)
            self.routes += [(e, None, path) for e in self.out.endpoints[before:]]
        rows = operations.endpoints(self)
        for method, name, path, line, fw, handler, ref in rows:
            self.out.endpoints.append(Endpoint(method, name, path, line, fw, handler or "inline handler", ref, 0.95 if fw == "gRPC" and ref else 1.0))
            self.routes.append((self.out.endpoints[-1], None, path))
        for method, name, path, line, fw, handler, ref in operations.described(self):
            self.out.endpoints.append(Endpoint(method, name, path, line, fw, handler or "inline handler", ref, 0.85 if ref else 0.95, note="described in an API document; the code that answers was found by its name" if ref else "described in an API document; the code that answers was not found"))
            self.routes.append((self.out.endpoints[-1], None, path))
        asked = operations.requests(self, rows)
        helpers = Requesters(self)
        for path, pf in self.files.items():
            sent = helpers.of(path, pf) if path in self.code else pf.http_calls
            if path in asked:
                sent = sorted([*sent, *asked[path]], key=lambda h: h.line)
            if sent != pf.http_calls:
                self.out.sent[path] = sent
            for h in sent:
                self._match_request(path, h)

    def _endpoint(self, path: str, pf: ParsedFile, method: str, full: str, line: int, fw: str, handler: str, idx: int | None, host: str = "") -> None:
        ref, conf = ((path, idx), 1.0) if idx is not None else (None, 1.0)
        if ref is None and handler:
            handler, ref = self._shown_page(path, handler, line)
        if ref is None and handler:
            parts = re.split(r"[.\\:]+", handler)
            res = play_handler(self, handler) if fw == "Play" else self.resolve_call(path, CallRef(parts[-1], line, ("::" if pf.language == "rust" else ".").join(parts[:-1]), self._around(path, line), via="::" if pf.language == "rust" and len(parts) > 1 else ""))
            if res is None and len(parts) > 1:
                owner = self._type_named(path, parts[-2])
                m = self.member(owner[0], parts[-1]) if owner else None
                res = (m[0], owner[1], f"member of {parts[-2]}") if m else None
            if res:
                ref, conf = res[0], res[1]
        if ref is None:  # inline handler: attribute it to whatever symbol contains the route
            inner = self._around(path, line)
            ref = (path, inner) if inner is not None else None
            if ref and not self.sym(ref).meta.get("route"):
                self._registrars.add((path, line, ref))
        self.out.endpoints.append(Endpoint(method, full, path, line, fw, handler or "inline handler", ref, conf, host))

    def _shown_page(self, path: str, handler: str, line: int) -> tuple[str, SymRef | None]:
        """(name, component) for ``() => import("./Home")`` and for a variable that holds one."""
        if not handler.startswith("import:"):
            hit = self.lookup(path, handler, self._around(path, line)) if handler.isidentifier() and FAMILY.get(self.files[path].language) == "js" else None
            m = pages._IMPORT.search(self.sym(hit[0]).signature) if hit and self.sym(hit[0]).kind == "variable" else None
            if not m:
                return handler, None
            path, handler = hit[0][0], f"import:{m[1]}"
        spec, _, name = handler[7:].partition("#")
        hits = self.resolve_module(path, self.files[path], spec, [])
        if not hits:
            return name or posixpath.basename(spec), None
        home = hits[0][0]
        ref = self._exported(home, name or "default")
        if ref is None and not name and (one := self.files[home].default_export) in self.top[home]:
            ref = home, self.top[home][one]
        return (self.sym(ref).name if ref else name or posixpath.basename(spec)), ref

    def _around(self, path: str, line: int) -> int | None:
        """The innermost function that contains a line."""
        if path not in self._starts:
            order = sorted((s.start_line, i) for i, s in enumerate(self.files[path].symbols))
            self._starts[path] = [a for a, _ in order], [i for _, i in order]
        starts, order = self._starts[path]
        symbols, at = self.files[path].symbols, bisect.bisect_right(starts, line) - 1
        i = order[at] if at >= 0 else None
        for _ in range(300):
            if i is None or symbols[i].end_line >= line and symbols[i].kind in FUNCTION_KINDS:
                return i
            i = symbols[i].parent
        return None

    def _file_routes(self, path: str, pf: ParsedFile) -> None:
        m = re.search(r"(?:^|/)app/(.*?)/?route\.[jt]sx?$", path)
        if m and FAMILY.get(pf.language) == "js":
            route = norm_path(re.sub(r"\([^)]*\)/?", "", m[1]))
            for i, s in enumerate(pf.symbols):
                if s.name in ("GET", "POST", "PUT", "PATCH", "DELETE") and s.exported:
                    self.out.endpoints.append(Endpoint(s.name, route, path, s.start_line, "Next.js", s.name, (path, i)))
            for name in ("GET", "POST", "PUT", "PATCH", "DELETE"):  # export { handler as GET, handler as POST }
                if (local := pf.exports.get(name)) and local != name and local in self.top[path]:
                    i = self.top[path][local]
                    self.out.endpoints.append(Endpoint(name, route, path, pf.symbols[i].start_line, "Next.js", local, (path, i)))
        if FAMILY.get(pf.language) == "js" and pf.default_export in self.top[path] and (page := self._page_route(path)) is not None:
            i = self.top[path][pf.default_export]
            self.out.endpoints.append(Endpoint("GET", page, path, pf.symbols[i].start_line, "Next.js page", pf.default_export, (path, i)))
        if "component" in pf.flags and (shown := components.page(path, self.by_base)):
            i = self.top[path][pf.default_export]
            self.out.endpoints.append(Endpoint("GET", norm_path(shown[1]), path, 1, shown[0], pf.default_export, (path, i)))
        elif FAMILY.get(pf.language) == "js" and (address := components.answers(path)) is not None:
            for i, s in enumerate(pf.symbols):
                if s.name in ("GET", "POST", "PUT", "PATCH", "DELETE") and s.exported and s.parent is None:
                    self.out.endpoints.append(Endpoint(s.name, norm_path(address), path, s.start_line, "SvelteKit", s.name, (path, i)))
        for method, where, line, name, i, fw in pages.by_place(self, path, pf):
            self.out.endpoints.append(Endpoint(method, norm_path(where), path, line, fw, name or "inline handler", (path, i) if i is not None else None))
        m = re.search(r"(?:^|/)pages/(api/.*?)(?:/index)?\.[jt]sx?$", path)
        if m and pf.default_export in self.top[path]:
            i = self.top[path][pf.default_export]
            self.out.endpoints.append(Endpoint("ANY", norm_path(m[1]), path, pf.symbols[i].start_line, "Next.js", pf.default_export, (path, i)))

    def _page_route(self, path: str) -> str | None:
        """The address of a Next.js page, which comes from its place in the folders."""
        if "next.config" not in self.next_marks and not any(p.startswith("next.config.") for p in self.by_base):
            return None
        m = re.search(r"(?:^|/)app/(.*?)/?page\.[jt]sx?$", path)
        if m:
            steps = [x for x in m[1].split("/") if x and not re.match(r"^\(.*\)$|^@", x)]
            return None if any(x.startswith("_") for x in steps) else norm_path("/".join(steps))
        m = re.search(r"(?:^|/)pages/(?!api/)(.*?)\.[jt]sx?$", path)
        return norm_path(re.sub(r"(^|/)index$", "", m[1])) if m and not posixpath.basename(path).startswith("_") else None

    # -- which route answers a request --------------------------------------------
    @cached_property
    def _imported(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for e in self.out.edges:
            if e.kind == "imports":
                out[e.src_file].append(e.dst_file)
        return out

    def _application(self, path: str) -> set[str]:
        """Files behind the application that a test uses: what the test and its fixtures import, directly or not."""
        if path not in self._applications:
            folder, start = posixpath.dirname(path), [path]
            while self.files[path].language == "python":
                start += [p for p in (posixpath.join(folder, "conftest.py"),) if p in self.paths]
                if not folder:
                    break
                folder = posixpath.dirname(folder)
            if self.files[path].language == "go":
                start += self.by_dir[posixpath.dirname(path)]
            seen = set(start)
            while start:
                new = [t for t in self._imported.get(start.pop(), []) if t not in seen]
                seen.update(new)
                start += new
            self._applications[path] = seen
        return self._applications[path]

    def _outermost(self, path: str, line: int, skip: SymRef | None = None) -> int | None:
        """The function at the top level, or the method of a class, that contains a line."""
        found, idx = None, self._around(path, line)
        while idx is not None:
            if self.files[path].symbols[idx].kind in FUNCTION_KINDS and (path, idx) != skip:
                found = idx
            idx = self.files[path].symbols[idx].parent
        return found

    def same_program(self, a: str, b: str) -> bool:
        """Whether two files can belong to one running application: not an example and the product, nor a test and the product."""
        return _project(a) == _project(b) and self._aside(a)[0] == self._aside(b)[0]

    def _in_reach(self, path: str, line: int, e: Endpoint) -> int:
        """How near a route is to a request: 0 when it cannot be the one that answers."""
        if _project(e.file) not in ("", _project(path)) and e.file not in (self._application(path) if is_test_path(path) else ()):
            return 0  # an example or a document elsewhere is another program
        if not is_test_path(path) or self._fam(path) != self._fam(e.file):
            return 1  # an interface that talks to a server: only the address connects them
        if e.file != path:
            return int(e.framework in _APP_WIDE and not is_test_path(e.file) or e.file in self._application(path))
        maker = self._outermost(path, e.line, e.handler)
        if maker is None:
            return 1
        if maker == self._outermost(path, line):
            return 2
        return int(not re.match(r"(?i)test", self.files[path].symbols[maker].name))  # another test builds its own application

    @cached_property
    def _no_case(self) -> bool:
        return any(e.framework.startswith("ASP.NET") for e in self.out.endpoints)

    @cached_property
    def _answers(self) -> tuple[list[tuple[Endpoint, list[str]]], dict[str, list[int]]]:
        """Routes with the steps of their address, and which of them contain a word. "" stands for the start page."""
        out: list[tuple[Endpoint, list[str]]] = []
        by: dict[str, list[int]] = defaultdict(list)
        for e in self.out.endpoints:
            if e.path and not e.framework.endswith(" page"):
                steps = [s for s in e.path.strip("/").split("/") if s]
                for s in {x for x in steps if x[0] != "{"} or ({""} if not steps else ()):
                    by[s].append(len(out))
                out.append((e, steps))
        return out, dict(by)

    @remembered("_near")
    def _fitting(self, method: str, path: str, base: str, elsewhere: bool) -> list[tuple[float, Endpoint, str]]:
        """Routes whose method and address fit a request, with how well they fit."""
        segs = [s for s in re.sub(r"^https?://[^/]+", "", path).strip("/").split("/") if s]
        routes, by = self._answers  # a match needs one word in common, or the start page on both sides
        near = range(len(routes)) if self._no_case else sorted({i for x in segs or [""] for i in by.get(x, ())})
        out = []
        for e, es in (routes[i] for i in near):
            if e.method != method and (e.method not in ("ANY", "ALL") or method in operations.METHODS) or e.host and not elsewhere:  # a request that names no host cannot be meant for that one
                continue
            exact = len(es) == len(segs) and not base
            short, long = (segs, es) if len(segs) <= len(es) else (es, segs)
            if not exact and (not short or len(long) - len(short) > 3 or path.startswith("http")):
                continue
            tail = long[len(long) - len(short):]
            if e.framework.startswith("ASP.NET"):  # it does not tell upper from lower case
                short, tail = [x.lower() for x in short], [x.lower() for x in tail]
            if all(a == b or a[0] == "{" or b[0] == "{" for a, b in zip(short, tail, strict=True)):
                literal = sum(a == b and a[0] != "{" for a, b in zip(short, tail, strict=True))
                if literal or not short:
                    out.append(((0.9 if exact else 0.7) + 0.001 * literal + 0.0001 * (e.method == method), e, "method and path match" if exact else "path ending matches"))
        return out

    def _match_request(self, path: str, h) -> None:  # noqa: ANN001
        best: tuple[int, float] = (0, 0.0)
        found: list[tuple[Endpoint, str]] = []
        for fit, e, how in self._fitting(h.method, h.path, h.base, h.elsewhere):
            near = self._in_reach(path, h.line, e)
            if near and (near, fit) > best:
                best, found = (near, fit), []
            if near and (near, fit) == best:
                found.append((e, how))
        src = (path, h.caller) if h.caller is not None else None
        answers = {e.handler or (e.file, e.line) for e, _ in found}
        if len(answers) == 1:  # several that match equally well say nothing about which one answers
            e, how = found[0]
            handler = None if (e.file, e.line, e.handler) in self._registrars else e.handler
            self.out.edges.append(Edge("requests", path, handler[0] if handler else e.file, src, handler, h.line, round(best[1], 2), how, f"{e.method} {e.path}"))
        else:
            self.out.unresolved_requests.append({"file": path, "line": h.line, "method": h.method, "path": h.path})

    # -- where programs start ----------------------------------------------------
    def find_entry_points(self) -> None:
        def add(path: str, line: int, kind: str, why: str, rank: int, symbol: SymRef | None = None) -> None:
            if is_test_path(path) or path not in self.paths:
                return
            if is_beside(path):  # an example shows how the project is used; it is not where the project starts
                rank, why = rank + 5, f"{why} (an example or tool beside the main code)"
            self.out.entry_points.append(EntryPoint(path, line, kind, why, symbol, rank))

        for path, pf in self.code.items():
            base, at = posixpath.basename(path), pf.flag_lines
            for i, s in enumerate(pf.symbols):
                if s.name.lower() == "main" and s.kind in ("function", "method") and (
                        pf.language in ("c", "cpp", "java", "csharp", "kotlin", "scala", "dart") or pf.language == "go" and pf.package == "main"
                        or pf.language == "rust" and (base == "main.rs" or "/bin/" in f"/{path}")):
                    add(path, s.start_line, "program", f"{s.name}() is where a {BY_ID[pf.language].name} program starts", 1, (path, i))
            library = pf.language == "go" and pf.package != "main"
            if "app_instance" in pf.flags and not library:
                add(path, at.get("app_instance", 1), "server", "Creates the web application object", 1)
            elif "listens" in pf.flags and not library:
                add(path, at.get("listens", 1), "server", "Starts a network server", 2)
            if "desktop" in pf.flags and any(i.module.split("/")[0] in ("electron", "electron-better-ipc") for i in pf.imports):
                add(path, at.get("desktop", 1), "program", "Starts the desktop program (Electron's main process)", 1)
            if "native_root" in pf.flags:
                add(path, at.get("native_root", 1), "interface", "Gives the phone the first screen of the app", 1)
            if "react_root" in pf.flags:
                add(path, at.get("react_root", 1), "interface", "Mounts the user interface into the page", 1)
            if "main_guard" in pf.flags and "app_instance" not in pf.flags:
                add(path, at.get("main_guard", 1), "script", "Runs when executed directly (__main__ guard)", 2 if base in ("main.py", "manage.py", "app.py", "cli.py") else 4)
            if "runs_itself" in pf.flags and not {"main_guard", "app_instance", "listens"} & set(pf.flags):
                command = re.search(r"(^|/)bin/[^/]+$", path) is not None
                add(path, 1, "program" if command else "script", "A command: its first line names the program that runs it", 2 if command else 4)
            if re.search(r"(^|/)(src/)?app/(layout|page)\.[jt]sx$", path):
                add(path, 1, "interface", "Root route of a Next.js app", 1)
            if base in ("wsgi.py", "asgi.py") and "manage.py" in self.by_base:
                add(path, 1, "server", "Hands the Django application to the web server", 3)
        self._framework_entries(add)
        self._package_entries(add)
        unique: dict[str, EntryPoint] = {}
        for e in sorted(self.out.entry_points, key=lambda e: (e.rank, e.file.count("/"), e.file)):
            unique.setdefault(e.file, e)
        self.out.entry_points = list(unique.values())[:25]

    def _framework_entries(self, add) -> None:  # noqa: ANN001
        """Files that a framework or a web server starts by convention, without anything in the source saying so."""
        if "artisan" in self.by_base:
            for p in self.by_base["artisan"]:
                add(p, 1, "program", "The command line of a Laravel application", 2)
                add(posixpath.join(posixpath.dirname(p), "public/index.php"), 1, "server", "Every web request to a Laravel application enters here", 1)
        elif not any(e.rank < 5 for e in self.out.entry_points):
            for p in ("public/index.php", "index.php", "web/index.php"):
                add(p, 1, "server", "The page a web server opens first", 2)
        for p, pf in self.files.items():
            for w in pf.wires if pf.language == "xml" else ():
                if w["kind"] == "android" and (ref := next((r for r in self.names.get(("jvm", w["name"]), ()) if self.sym(r).kind == "class"), None)):
                    add(ref[0], self.sym(ref).start_line, "interface", f"Android starts this screen first: {p} says so", 1, ref)
        for p, raw in self.configs.items():  # python train.py --batch_size=32
            if posixpath.basename(p).lower().startswith("readme"):
                folder = posixpath.dirname(p)
                for m in re.finditer(r"(?:^|[\s`$>])(?:python3?|torchrun|streamlit run|gradio|node|deno run|bun|ruby|php|Rscript|bash|sh|elixir)[ \t]+(?:-{1,2}[\w=.\-]+[ \t]+)*(?:\./)?([\w./\-]+\.(?:py|js|mjs|ts|rb|php|R|sh|exs))\b", raw[:200_000], re.M):
                    at = posixpath.normpath(posixpath.join(folder, m[1]))
                    if at in self.paths and posixpath.basename(at) != "setup.py":
                        add(at, 1, "script", f"{p} says to run it: {m[0].strip(' `$>')}"[:160], 3)
        for p in self.by_base.get("config.ru", []):
            add(p, 1, "server", "Starts a Ruby web application", 1)
        for p in self.by_base.get("_config.yml", []):  # a Jekyll site
            folder = posixpath.dirname(p)
            for page in ("index.html", "index.md", "index.markdown"):
                add(posixpath.join(folder, page), 1, "interface", "Home page of the site", 3)

    def _package_entries(self, add) -> None:  # noqa: ANN001
        """What other code imports, and the commands a package installs. Stated in package files or fixed by the language."""
        js = (".js", ".ts", ".mjs", ".cjs", ".tsx", ".jsx")
        configs = {p: raw for p, raw in self.configs.items() if not is_test_path(p)}
        for path, raw in configs.items():
            base, folder = posixpath.basename(path), posixpath.dirname(path)
            near = lambda f, folder=folder: self._pick(posixpath.join(folder, f), js) if isinstance(f, str) else None  # noqa: E731
            if base == "package.json":
                data = _loose_json(raw)
                if "react-native" in (data.get("dependencies") or {}) and (hit := near("index") or near("App")):
                    add(hit, 1, "interface", "React Native loads this file first", 1)
                commands = data.get("bin")
                for f in commands.values() if isinstance(commands, dict) else [commands]:
                    if hit := near(f):
                        add(hit, 1, "program", f"A command installed by {path}", 1)
                scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
                for name in ("start", "dev"):
                    m = re.search(r"\b(?:node|nodemon|tsx|ts-node|bun)\s+(?:--?[\w=-]+\s+)*([\w./-]+)", str(scripts.get(name, "")))
                    if m and (hit := near(m[1])):
                        add(hit, 1, "program", f"Started by \"npm run {name}\"", 1)
                main = data.get("main") or data.get("module")
                exports = data.get("exports")
                first = exports if isinstance(exports, str) else exports.get(".") if isinstance(exports, dict) else None
                first = next((v for v in first.values() if isinstance(v, str)), None) if isinstance(first, dict) else first
                hit = near(main) or near(first)
                if hit:
                    add(hit, 1, "library", f"Named as \"main\" in {path}", 3)
                elif not main and not first and (hit := near("index") or near("src/index")) and not data.get("private"):
                    add(hit, 1, "library", "index.js is what other projects load, because package.json names no other file", 3)
            elif base == "pyproject.toml":
                block = re.search(r"^\[(?:project\.scripts|tool\.poetry\.scripts)\]\s*$((?:\n(?!\[).*)*)", raw, re.M)
                for name, module, func in re.findall(r"^\s*[\"']?([\w.-]+)[\"']?\s*=\s*[\"']([\w.]+):(\w+)", block[1], re.M) if block else []:
                    for t, _, _ in self._python(posixpath.join(folder, "x.py"), module, [])[-1:]:
                        idx = self.top[t].get(func)
                        add(t, self.files[t].symbols[idx].start_line if idx is not None else 1, "program", f"The command \"{name}\" starts {func}()", 2, (t, idx) if idx is not None else None)
            elif base == "go.mod":
                own = [p for p in self.by_dir.get(folder, []) if p.endswith(".go") and not p.endswith("_test.go") and self.files[p].package not in ("", "main")]
                if own:
                    name = self.files[own[0]].package
                    best = next((p for f in (f"{name}.go", "doc.go") for p in own if posixpath.basename(p) == f), max(own, key=lambda p: sum(s.exported for s in self.files[p].symbols)))
                    add(best, 1, "library", f"The package {name}, which other Go programs import", 3)
        for p in self.by_base.get("__init__.py", []):
            package = posixpath.dirname(p)
            home = posixpath.dirname(package)
            root = home.removesuffix("src").rstrip("/") if posixpath.basename(home) == "src" else home
            if package and posixpath.join(home, "__init__.py") not in self.paths and any(posixpath.join(root, f) in self.paths | set(self.configs) for f in ("pyproject.toml", "setup.py", "setup.cfg")):
                add(p, 1, "library", f"What other code gets from \"import {posixpath.basename(package)}\"", 3)
            if posixpath.join(package, "__main__.py") in self.paths:
                add(posixpath.join(package, "__main__.py"), 1, "program", f"Runs with \"python -m {posixpath.basename(package)}\"", 2)
        for p in self.by_base.get("lib.rs", []):
            add(p, 1, "library", "The library part of a Rust package", 3 if p.count("/") <= 1 else 4)

    def score(self) -> None:
        fan: Counter = Counter()
        for e in self.out.edges:
            if e.dst_file and e.dst_file != e.src_file and not self._aside(e.src_file)[0]:
                fan[e.dst_file] += 2 if e.kind == "imports" else 0.5
                fan[e.src_file] += 0.25
        for ep in self.out.endpoints:
            fan[ep.file] += 1
        for en in self.out.entry_points:
            fan[en.file] += max(0, 8 - en.rank)
        top = max(fan.values(), default=1) or 1
        self.out.importance = {p: round((v / top) * (0.2 if is_test_path(p) else 1), 4) for p, v in fan.items()}

    def run(self) -> LinkedRepo:
        self.link_imports()
        self._forget()  # names were still being bound
        self._include_sets.clear()
        self.link_inheritance()
        self._forget()  # classes were still being connected
        self.link_calls()
        self._apart()
        if self.index is not None:
            # merge(linker, index) -> source files whose rows it replaced or added. It works on linker.out.edges, puts new
            # Edge objects in place of old ones and never changes one: the old ones are kept for the next version as they are.
            from .scip_merge import merge
            self._merged = set(merge(self, self.index))
        self._after_calls = len(self.out.edges)
        link_events(self)
        self._near.clear()
        self.link_endpoints()
        link_guards(self)
        link_styles(self)
        link_settings(self)
        link_config(self)
        link_frameworks(self)
        pages.link(self)
        stored.link(self)
        self._events_of_contracts()
        link_tests(self)
        self.find_entry_points()
        self.score()
        self._count_unknown()
        self._compare()
        return self.out

    def _events_of_contracts(self) -> None:
        """``emit Transfer(...)`` in Solidity announces something. It does not call a function."""
        for n, e in enumerate(self.out.edges):
            if e.kind == "calls" and e.dst_symbol and self.sym(e.dst_symbol).kind == "event":
                failed = self.sym(e.dst_symbol).signature.startswith("error ")
                self.out.edges[n] = replace(e, kind="references" if failed else "publishes", label=self.sym(e.dst_symbol).name, provenance="reverts with this error" if failed else "event of the contract")
                self._merged.add(e.src_file)

    def _forget(self) -> None:
        self._memos.clear()
        self._near.clear()

    def _apart(self) -> None:
        """Keep the rows that did not come from resolving calls, by file: together with the marks of the calls they tell what has changed."""
        a, b = self._from_calls
        self._more: dict[str, list[Edge]] = defaultdict(list)
        for e in (*self.out.edges[:a], *self.out.edges[b:]):
            self._more[e.src_file].append(e)

    def _compare(self) -> None:
        """Which files have other edges than last time."""
        state, prior, more = self.out.state, self.prior, self._more
        for e in self.out.edges[self._after_calls:]:
            more[e.src_file].append(e)
        state.edges = {p: links.mark + edges_digest(more.get(p, [])) for p, links in state.links.items()}
        if self._merged:
            rows = self.out.by_file()
            state.edges |= {p: "merged " + edges_digest(rows.get(p, [])) for p in self._merged if p in state.links}
        self.out.changed = {p for p in {*self.files, *prior.edges} if state.edges.get(p, "") != prior.edges.get(p, "")} if prior else set(self.files)


def _loose_json(raw: str) -> dict:
    """tsconfig allows comments and trailing commas."""
    try:
        val = json.loads(raw)
    except ValueError:
        try:
            cleaned = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or "", raw, flags=re.S)
            val = json.loads(re.sub(r",(\s*[}\]])", r"\1", cleaned))
        except ValueError:
            return {}
    return val if isinstance(val, dict) else {}


def link(files: dict[str, ParsedFile], configs: dict[str, str] | None = None, prior: LinkState | None = None, digests: dict[str, str] | None = None, index: object | None = None) -> LinkedRepo:
    """Connect the files of one version.

    With the state of an earlier version, only files whose result can have changed are resolved again; the outcome is
    the same as without it. ``digests`` can give a hash of each file's content and language, which saves working one out.
    ``index`` is what a compiler says about the same version; ``scip_merge`` puts it in place of what was worked out here.
    """
    return Linker(files, configs, prior, digests, index).run()
