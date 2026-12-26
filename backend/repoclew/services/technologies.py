"""What a project is built with: only what its manifests, imports, configuration and container files prove, with the lines.

General knowledge comes from ``intel.technologies``. What a technology does here is counted in this version. Reading the imports
of all files takes seconds in a large repository, so the facts are worked out once and stored beside the version.
"""

from __future__ import annotations

import json
import logging
import posixpath
import re
import threading
import time
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable

from sqlalchemy import select

from ..intel import ENGINE_VERSION, texts
from ..intel.explain import join
from ..intel.linking import is_beside
from ..intel.overview import _built_in, declared, is_secondary
from ..intel.technologies import (
    ECOSYSTEM,
    OF_LANGUAGE,
    TECHNOLOGIES,
    Technology,
    by_file,
    by_image,
    by_package,
    in_address,
    told,
)
from ..models import Endpoint, File, Relationship
from ..storage import Missing, StorageError, get_storage
from .analysis_jobs import Bounded
from .classify import NOTES
from .graph import RepoGraph
from .textsearch import _Reader

log = logging.getLogger("repoclew.technologies")
SET_ASIDE = {NOTES[k] for k in ("generated", "vendored", "minified")}  # not written for this project
LAYOUT = 6  # raise it when the stored facts change
MAX_PATHS = 2000  # files of one technology, for the map
MAX_FILES, MAX_SECONDS = 20_000, 15.0  # whose imports are read
MAX_SHOWN, MAX_PLACES, MAX_UNKNOWN = 70, 5, 25
MANIFESTS = {"package.json": "js", "composer.json": "php", "pyproject.toml": "py", "Cargo.toml": "rs", "go.mod": "go", "Gemfile": "rb", "pom.xml": "jvm", "build.gradle": "jvm", "build.gradle.kts": "jvm", "pubspec.yaml": "dart", "mix.exs": "hex"}
LANGUAGE_IMAGES = {"python": "python", "node": "javascript", "golang": "go", "openjdk": "java", "eclipse-temurin": "java", "amazoncorretto": "java", "ruby": "ruby", "php": "php", "rust": "rust", "swift": "swift", "dart": "dart"}
LAYOUTS = {"html", "css", "scss", "sql", "bash", "powershell"}
GROUPS = ("language", "server", "interface", "database", "orm", "cache", "queue", "search", "template", "api", "auth", "payment", "cloud", "language model", "mail", "message", "client", "validation", "cli", "machine learning", "numbers", "format",
          "runtime", "helper", "runner", "migration", "monitoring", "container", "infrastructure", "web server", "test", "quality", "ci", "build")
CENTRAL = {"server", "interface", "database", "orm", "cache", "queue", "search"}
_ODD = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")  # control characters, also those that turn the direction of text


# ---- shared with the lessons ------------------------------------------------------------
def clean(text: str, most: int = 200) -> str:
    """Text from the repository on one line, without characters that hide or turn text."""
    text = " ".join(_ODD.sub("", text[:4000]).split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def many(n: int, word: str, plural: str = "") -> str:
    return f"{n:,} {word if n == 1 else plural or word + 's'}"


def names(items: Iterable[str], most: int = 4) -> str:
    items = list(dict.fromkeys(items))
    return join(items) if len(items) <= most else f"{', '.join(items[:most])} and {len(items) - most} more"


def beside(path: str) -> bool:
    """Examples and documentation. Below src/test a folder named samples is part of the name of a package."""
    return is_secondary(path.split("src/test/", 1)[0] if "src/test/" in path else path) or is_beside(path)


_kept = Bounded(24)  # (version, what) -> facts; a finished version never changes
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


def places(g: RepoGraph) -> list[dict]:
    """Every technology with the files that show it, for the map."""
    return [{"id": r["id"], "name": TECHNOLOGIES[r["id"]].name, "kind": TECHNOLOGIES[r["id"]].kind, "main": r["main"], "paths": r["paths"]} for r in facts(g)["technologies"]]


def fact_key(repo_id: str, version_id: str, what: str, layout: int) -> str:
    own = "" if texts.language() == "en" else f"-{texts.language()}"  # facts contain words
    return f"{repo_id}/{version_id}/{what}-{ENGINE_VERSION}-{layout}{own}.json"


def remembered(g: RepoGraph, what: str, layout: int, make: Callable[[RepoGraph], dict]) -> dict:
    """Facts about a finished version: from memory, from storage, or worked out once and stored beside the version."""
    key = (g.v.id, what, ENGINE_VERSION, layout)
    if (hit := _kept.get(key)) is not None:
        return hit
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    try:
        with lock:
            if (hit := _kept.get(key)) is not None:
                return hit
            name = fact_key(g.repo.id, g.v.id, what, layout)
            try:
                hit = json.loads(zlib.decompress(get_storage().get(name)))
            except (Missing, StorageError, zlib.error, ValueError):
                hit = make(g)
                try:
                    get_storage().put(name, zlib.compress(json.dumps(hit, ensure_ascii=False, separators=(",", ":")).encode(), 6))
                except StorageError:  # it is worked out again next time
                    log.warning("The %s of version %s could not be stored", what, g.v.id)
            _kept.put(key, hit)
            return hit
    finally:
        with _guard:
            _locks.pop(key, None)


# ---- evidence ------------------------------------------------------------------------------
def _line_of(raw: str, name: str) -> int:
    m = re.search(rf"(?i)(?<![\w./@-]){re.escape(name)}(?![\w/-])", raw)
    return raw.count("\n", 0, m.start()) + 1 if m else 1


def manifest(path: str, raw: str) -> tuple[str, list[tuple[str, int]], str]:
    """(ecosystem, [(package, line)], the name the project gives itself)."""
    base = posixpath.basename(path)
    if base == "pom.xml":
        body = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), raw, flags=re.S)
        found = []
        for m in re.finditer(r"<(dependency|parent|plugin)>(.{0,3000}?)</\1>", body, re.S):
            group, artifact = (re.search(rf"<{x}>\s*([^<\s]+)", m[2]) for x in ("groupId", "artifactId"))
            if artifact:
                found.append((f"{group[1] if group else 'org.apache.maven.plugins'}:{artifact[1]}", body.count("\n", 0, m.start(2) + artifact.start()) + 1))
        return "jvm", found, ""
    if base.startswith("build.gradle"):
        found = [(m[1], raw.count("\n", 0, m.start()) + 1) for m in re.finditer(r"[\"']([A-Za-z][\w\-]*\.[\w.\-]+(?::[\w.\-]+)?)(?::[^\"'\n]*)?[\"']", raw) if not re.search(r"\d$|\.(gradle|kts|java|kt|css|scss|xml|txt|jar)$|^https?", m[1]) and not raw[raw.rfind("\n", 0, m.start()) + 1: m.start()].lstrip().startswith("//")]
        return "jvm", found, ""
    if base == "mix.exs":
        return "hex", [(m[1], raw.count("\n", 0, m.start()) + 1) for m in re.finditer(r"(?m)^\s*\[?\s*\{:(\w+),", raw)], (re.search(r"\bapp:\s*:(\w+)", raw) or ["", ""])[1]
    if base == "pubspec.yaml":
        part = re.search(r"(?ms)^(?:dev_)?dependencies:\s*$.*?(?=^\w|\Z)", raw)
        return "dart", [(m[1], raw.count("\n", 0, part.start() + m.start()) + 1) for m in re.finditer(r"(?m)^  (\w+):", part[0])] if part else [], ""
    if base.endswith(".csproj"):
        eco, (deps, own) = "net", declared(path, raw)
    elif re.fullmatch(r"(?i)[\w.-]*requirements[\w.-]*\.(txt|in)", base) or re.search(r"(^|/)requirements/[^/]+\.(txt|in)$", path):
        eco, (deps, own) = "py", declared("requirements.txt", raw)
    elif base in MANIFESTS:
        eco, (deps, own) = MANIFESTS[base], declared(path, raw)
    else:
        return "", [], ""
    return eco, [(d, _line_of(raw, d)) for d in dict.fromkeys(deps)], own


def is_manifest(path: str) -> bool:
    base = posixpath.basename(path)
    return base in MANIFESTS or base.endswith(".csproj") or bool(re.search(r"(?i)(^|/)([\w.-]*requirements[\w.-]*|requirements/[^/]+)\.(txt|in)$", path))


def _root(eco: str, module: str) -> str:
    """The package that an import belongs to, as people name it."""
    if eco == "js":
        return "/".join(module.split("/")[:2 if module.startswith("@") else 1])
    if eco == "go":
        return "/".join(module.split("/")[:3])
    if eco == "jvm":
        return ".".join(module.split(".")[:3])
    if eco == "php":
        return "\\".join(module.split("\\")[:2])
    if eco == "hex":
        return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", module.split(".")[0]).lower()
    return re.split(r"[./:]", module)[0]


class _Facts:
    """Collects where each technology was seen."""

    def __init__(self, g: RepoGraph):
        self.g = g
        self.files = {r.id: r for r in g.db.execute(select(File.id, File.path, File.language, File.lines, File.is_test, File.importance, File.size, File.note, File.pack, File.pack_offset, File.pack_length, File.parse_pack, File.parse_offset, File.parse_length)
                                                     .where(File.version_id == g.v.id))}
        self.aside = {i for i, f in self.files.items() if beside(f.path) or f.note in SET_ASIDE}
        self.used: dict[str, dict[int, int]] = defaultdict(dict)  # technology -> {file: line of the import}
        self.bound: dict[tuple[str, int], set[str]] = defaultdict(set)  # (technology, file) -> names that its import gives to the code
        self.named: dict[str, list[dict]] = defaultdict(list)  # technology -> places outside code: manifests, images, commands
        self.unknown: dict[tuple[str, str], dict] = {}
        self.own: set[str] = set()  # what this repository is itself
        self.own_names: set[str] = set()
        self.commands: list[dict] = []
        self.images: list[dict] = []
        self.addresses: list[dict] = []
        self.scripts: dict[str, list[str]] = {}
        self.libraries: dict[str, int] = {}  # manifest -> how many it names
        self.limits: list[str] = []
        self.reader = _Reader(get_storage())

    def text(self, f) -> str:  # noqa: ANN001
        return self.reader.read(f).decode("utf-8", "replace") if f.pack else ""

    def note(self, t: Technology, path: str, line: int, how: str) -> None:
        if not any(x["path"] == path and x["how"] == how for x in self.named[t.id]):
            self.named[t.id].append({"path": path, "line": line, "how": how})

    def manifests(self) -> None:
        for i, f in sorted(self.files.items(), key=lambda x: (x[1].path.count("/"), x[1].path)):
            if not is_manifest(f.path) or i in self.aside or f.is_test or f.size > 1_000_000:
                continue
            raw = self.text(f)
            eco, found, own = manifest(f.path, raw)
            if own:
                self.own_names.add(own.lower().replace("_", "-"))
                self.own |= {t.id for t in [by_package(eco, own)] if t and (eco, own.lower()) in t.names}
            self.libraries[f.path] = len(found)
            for name, line in found:
                if t := by_package(eco, name):
                    self.note(t, f.path, line, "manifest")
                elif not (eco == "php" and (name == "php" or name.startswith("ext-")) or eco == "js" and name.startswith("@types/") or eco == "py" and name == "python"):
                    self.unknown.setdefault((eco, name), {"name": clean(name, 80), "path": f.path, "line": line, "files": 0, "declared": True})
            if posixpath.basename(f.path) == "package.json":
                self._scripts(f.path, raw)

    def _scripts(self, path: str, raw: str) -> None:
        try:
            scripts = json.loads(raw).get("scripts")
        except (ValueError, RecursionError, AttributeError):
            return
        if not isinstance(scripts, dict):
            return
        self.scripts[path] = [clean(str(k), 40) for k in scripts][:20]
        for key, value in list(scripts.items())[:60]:
            for word in re.findall(r"(?:^|&&|\|\||;|npx |cross-env [\w=]+ )\s*([@\w./-]+)", value[:500]) if isinstance(value, str) else ():
                if t := by_package("js", word):
                    m = re.search(rf"\"{re.escape(key)}\"\s*:", raw)
                    self.note(t, path, raw.count("\n", 0, m.start()) + 1 if m else 1, "command")

    def code(self) -> None:
        """Imports of all files, and what Compose, Dockerfiles and pipelines start."""
        known = {(a, line) for a, line in self.g.db.execute(select(Relationship.src_file_id, Relationship.line).where(Relationship.version_id == self.g.v.id, Relationship.kind == "imports"))}
        languages = {x["id"] for x in self.g.v.overview.get("languages", [])}
        want = [i for i, f in self.files.items() if f.parse_pack and i not in self.aside and (f.language in ECOSYSTEM or f.language in ("yaml", "dockerfile"))]
        want.sort(key=lambda i: (self.files[i].is_test, -self.files[i].importance))
        kept, stop, read = sorted(want[:MAX_FILES], key=lambda i: (self.files[i].parse_pack, self.files[i].parse_offset)), time.monotonic() + MAX_SECONDS, 0
        for i in kept:
            if time.monotonic() > stop:
                break
            read += 1
            f = self.files[i]
            head = _head(self.reader, f)
            eco = ECOSYSTEM.get(f.language)
            for x in head.get("imports", ()) if eco else ():
                module, line = x.get("module", ""), x.get("line", 0) or 1
                if not module or module[0] in "./" or (i, line) in known:
                    continue
                if t := by_package(eco, module):
                    self.used[t.id].setdefault(i, line)
                    self.used[t.id][i] = min(line, self.used[t.id][i])
                    last = re.split(r"[./:\\\\]", module)[-1]
                    self.bound[(t.id, i)] |= {n for n in [*x.get("aliases", {}), *x.get("names", []), last if last[:1].isalpha() else ""] if re.fullmatch(r"[\w$]{2,60}", n)}
                elif not f.is_test and not _built_in(module, languages) and x.get("kind") != "mod" and module not in ("mod", "_typeshed", "typing_extensions"):
                    row = self.unknown.setdefault((eco, _root(eco, module)), {"name": clean(_root(eco, module), 80), "path": f.path, "line": line, "files": 0, "declared": False})
                    row["files"] += 1
            for w in head.get("wires", ()):
                if w["kind"] == "deploys":
                    self.note(TECHNOLOGIES["kubernetes"], f.path, w["line"], "file")
                if w["kind"] in ("service", "deploys") and w.get("image"):
                    self.images.append({"image": clean(w["image"], 120), "name": clean(w["name"], 60), "path": f.path, "line": w["line"], "kind": w["kind"]})
                if w["kind"] == "starts" or w["kind"] == "service" and w.get("command"):
                    self.commands.append({"command": clean(w["command"], 160), "path": f.path, "line": w["line"], "of": clean(w.get("of") or w.get("name", ""), 60)})
        if read < len(want):
            self.limits.append(f"The imports of {len(want) - read:,} of {len(want):,} files were not read, so the numbers of files can be too low.")

    def configuration(self) -> None:
        for i, f in self.files.items():
            if f.is_test or i in self.aside:
                continue
            for t in by_file(f.path):
                self.note(t, f.path, 1, "file")
            if f.language == "dockerfile" and f.size < 200_000:
                for n, line in enumerate(self.text(f).splitlines(), 1):
                    if (m := re.match(r"(?i)\s*FROM\s+(?:--\S+\s+)?([^\s$]+)", line)) and "scratch" != m[1]:
                        self.images.append({"image": clean(m[1], 120), "name": "", "path": f.path, "line": n, "kind": "base"})
        for x in self.images:
            if t := by_image(x["image"]):
                self.note(t, x["path"], x["line"], "image")
        for x in self.commands:
            for word in re.findall(r"(?:^|\s|&&)(uvicorn|gunicorn|celery|pytest|nginx|alembic|flask|npm|yarn|pnpm|mvn|cargo|make|tox|ruff|mypy)(?=\s|$)", x["command"]):
                t = TECHNOLOGIES.get({"mvn": "maven", "yarn": "npm", "pnpm": "npm"}.get(word, word))
                if t:
                    self.note(t, x["path"], x["line"], "command")

    def connections(self) -> None:
        """Addresses of databases in settings, and in the code that opens a connection."""
        openers = {i for t in ("sqlalchemy", "postgresql", "mysql", "mongodb", "redis", "gorm", "sqlx", "mongoose", "sequelize", "typeorm", "celery") for i in self.used.get(t, ())}
        settings = [i for i, f in self.files.items() if f.language in ("env", "ini", "yaml", "toml", "properties", "prisma") or re.search(r"(?i)(^|/)(settings|config|database|db|conf)[\w.-]*\.\w+$|(^|/)\.env|\.properties$|appsettings", f.path)]
        chosen = [i for i in dict.fromkeys([*sorted(openers, key=lambda i: -self.files[i].importance)[:150], *settings[:400]]) if i not in self.aside and not self.files[i].is_test and self.files[i].size < 300_000]
        for i in chosen:
            f = self.files[i]
            for n, line in enumerate(self.text(f).splitlines(), 1):
                if ":" not in line or re.match(r"\s*(#|//|;|\*|--|<!--)", line) or not (found := in_address(line[:1000])):
                    continue
                self.addresses.append({"id": found, "path": f.path, "line": n})
                self.note(TECHNOLOGIES[found], f.path, n, "address")
                break
            if f.language == "env" and (m := re.search(r"(?m)^\s*DB_CONNECTION\s*=\s*[\"']?(\w+)", raw := self.text(f))) and (found := {"pgsql": "postgresql", "sqlsrv": "sqlserver"}.get(m[1], m[1])) in ("postgresql", "mysql", "mariadb", "sqlite", "sqlserver"):
                line = raw.count("\n", 0, m.start(1)) + 1
                self.addresses.append({"id": found, "path": f.path, "line": line})
                self.note(TECHNOLOGIES[found], f.path, line, "address")


def _head(reader: _Reader, f) -> dict:  # noqa: ANN001
    """The stored parse result of a file without its calls."""
    from ..storage import LocalStorage

    try:
        if isinstance(reader.storage, LocalStorage):
            if f.parse_pack not in reader.open:
                if len(reader.open) >= 16:
                    reader.open.popitem(last=False)[1].close()
                reader.open[f.parse_pack] = reader.storage.open(f.parse_pack)
            reader.open[f.parse_pack].seek(f.parse_offset)
            chunk = reader.open[f.parse_pack].read(f.parse_length)
        else:
            chunk = reader.storage.get(f.parse_pack, f.parse_offset, f.parse_length)
        return json.loads(zlib.decompress(chunk[4:int.from_bytes(chunk[:4], "little") + 4]))
    except (StorageError, zlib.error, ValueError, OSError):  # one unreadable file costs its imports and nothing else
        return {}


# ---- what each one does here ---------------------------------------------------------------------
def _folder(paths: Iterable[str]) -> str:
    """The folder that holds most of these files."""
    top = Counter(posixpath.dirname(p) for p in paths).most_common(1)
    return top[0][0] if top else ""


def _inside(folder: str) -> str:
    return f"in {folder}" if folder else "at the top level"


def _base(path: str) -> str:
    return posixpath.basename(path)


class _Roles:
    """One or two sentences about what a technology does in this repository, and with what it works together."""

    def __init__(self, g: RepoGraph, x: _Facts):
        self.g, self.x, self.ov = g, x, g.v.overview
        self.program = {t: [i for i in found if not x.files[i].is_test] for t, found in x.used.items()}
        self.endpoints: dict[str, list] = defaultdict(list)
        for e in g.db.execute(select(Endpoint.framework, Endpoint.method, Endpoint.path, Endpoint.file_id, Endpoint.line, Endpoint.confidence).where(Endpoint.version_id == g.v.id).order_by(Endpoint.id).limit(20_000)):
            if e.file_id in x.files and not x.files[e.file_id].is_test and e.file_id not in x.aside:
                self.endpoints[e.framework].append(e)
        self.models = [m for m in g.models() if m.file_id not in x.aside]

    def path(self, i: int) -> str:
        return self.x.files[i].path

    def serves(self, t: Technology) -> list:
        """The addresses that a framework answers here."""
        want = {"spring-boot": ("Spring",), "spring": ("Spring",), "nextjs": ("Next.js",), "aspnet": ("ASP.NET", "ASP.NET Core"), "nestjs": ("NestJS",), "actix": ("Actix",), "rails": ("Rails",)}.get(t.id, (t.name,))
        if t.id == "spring" and "spring-boot" in self.x.named:
            return []
        return [e for name in want for e in self.endpoints.get(name, ())]

    def caller(self, t: Technology, i: int) -> tuple[str, int]:
        """(the function that uses the names of an import, the line). Found by the word on the line, below the import."""
        words, f = self.x.bound.get((t.id, i)), self.x.files[i]
        if not words or f.size > 400_000:
            return "", 0
        rx = re.compile(rf"(?<![\w$.])(?:{'|'.join(map(re.escape, sorted(words)))})(?![\w$])")
        for n, line in enumerate(self.x.text(f).splitlines(), 1):
            if n > self.x.used[t.id][i] and rx.search(line) and not re.match(r"\s*(#|//|\*|/\*|import\b|from\b|use\b|using\b|\"\"\"|')", line):
                around = [s for s in self.g.enclosing(self.g.file_by_id(i), n, n) if s.kind in ("function", "method", "constructor", "class", "struct", "interface")]
                if around:
                    return around[-1].name, n  # the outermost has a name that people know
        return "", 0

    def role(self, t: Technology) -> str:
        own = {"language": self._language, "server": self._server, "orm": self._orm, "database": self._database, "test": self._test, "container": self._container, "build": self._build, "runner": self._runner, "ci": self._pipeline}.get(t.group)
        said = own(t) if own else ""
        return said or self._used(t)

    def _used(self, t: Technology) -> str:
        files = sorted(self.program.get(t.id, []), key=lambda i: -self.x.files[i].importance)
        tests = len(self.x.used.get(t.id, {})) - len(files)
        if not files and tests:
            return f"Only tests import it: {many(tests, 'file')}, for example {self.path(next(iter(self.x.used[t.id])))}."
        if not files:
            seen = self.x.named[t.id][0]
            how = {"manifest": f"{seen['path']} names it, line {seen['line']}. No import of it was found, so a command, another tool or a setting may use it.", "command": f"A command in {seen['path']} runs it, line {seen['line']}.",
                   "image": f"{seen['path']} starts it from a ready-made image, line {seen['line']}.", "file": f"{seen['path']} is a file that this tool reads.", "address": f"{seen['path']} holds an address that leads to it, line {seen['line']}."}
            return how[seen["how"]]
        first = files[0]
        folder = _folder(map(self.path, files))
        text = f"{self.path(first)} imports it, and no other file of the program does." if len(files) == 1 else f"{many(len(files), 'file')} of the program import it, most of them {_inside(folder)}." if len(files) > 2 else f"Two files of the program import it: {names(map(self.path, files))}."
        for i in files[:3]:
            name, line = self.caller(t, i)
            if name:
                text += f" {clean(name, 60)} uses it there, line {line}." if len(files) == 1 else f" One example is {clean(name, 60)} in {self.path(i)}, line {line}."
                break
        return text

    def _language(self, t: Technology) -> str:
        files = [f for i, f in self.x.files.items() if OF_LANGUAGE.get(f.language) == t.id and i not in self.x.aside]
        lines = sum(f.lines for f in files)
        total = sum(f.lines for i, f in self.x.files.items() if OF_LANGUAGE.get(f.language) and i not in self.x.aside) or 1
        program = [f.path for f in files if not f.is_test]
        tests = len(files) - len(program)
        share = round(100 * lines / total)
        part = f"{share}% of all lines of code" if share else "less than 1% of all lines of code"
        return f"{many(len(files), 'file')} with {many(lines, 'line')} are written in it, {part}." .replace("1 file with", "One file with").replace(" are written", " is written" if len(files) == 1 else " are written") + (f" Most of them are {_inside(_folder(program))}." if len(program) > 2 else f" It is {names(program)}." if len(program) == 1 else "") + (f" {many(tests, 'of them is a test', 'of them are tests')}." if tests and program else "")

    def _server(self, t: Technology) -> str:
        found = self.serves(t)
        if not found:
            return ""
        addresses = list(dict.fromkeys(f"{e.method} {clean(e.path, 80)}" for e in found))
        folder = _folder(self.path(e.file_id) for e in found)
        unsure = sum(e.confidence < 0.95 for e in found)
        if len(addresses) == 1:
            return f"It answers one web address, {addresses[0]}, written in {self.path(found[0].file_id)}, line {found[0].line}." + (" That address is not certain." if unsure else "")
        return f"It answers {many(len(addresses), 'web address', 'web addresses')}, most of them written {_inside(folder)}: {names(addresses, 3)}." + (f" {unsure} of them {'is' if unsure == 1 else 'are'} not certain." if unsure else "")

    def _orm(self, t: Technology) -> str:
        files = set(self.x.used.get(t.id, ()))
        mine = list(dict.fromkeys(m.name for m in self.models if m.kind != "table" and m.file_id in files)) or ([m.name for m in self.models if self.path(m.file_id).endswith(".prisma")] if t.id == "prisma" else [])
        if not mine:
            return ""
        where = list(dict.fromkeys(self.path(m.file_id) for m in self.models if m.name in mine and m.kind != "table"))
        reads = len(self.program.get(t.id, []))
        return f"It connects {many(len(mine), 'kind')} of stored data with the code: {names(mine, 5)}, described in {names(where, 2)}." + (f" {many(reads, 'file')} of the program import it." if reads > 1 else "")

    def _database(self, t: Technology) -> str:
        said = next((x for x in self.x.addresses if x["id"] == t.id), None)
        image = next((x for x in self.x.images if (b := by_image(x["image"])) and b.id == t.id), None)
        only = len({x["id"] for x in self.x.addresses if TECHNOLOGIES[x["id"]].group == "database"}) == 1
        parts = []
        if said:
            parts.append(f"{said['path']} names it as the place where data is kept, line {said['line']}.")
        if image:
            parts.append(f"{image['path']} starts it from the image {image['image']}, line {image['line']}.")
        if not parts:
            return ""
        kept = list(dict.fromkeys(m.name for m in self.models if m.kind != "table")) or list(dict.fromkeys(m.name for m in self.models))
        if said and only and kept:
            parts.append(f"The code describes {many(len(kept), 'kind')} of data to keep there: {names(kept, 5)}.")
        return " ".join(parts)

    def _test(self, t: Technology) -> str:
        files = [i for i in self.x.used.get(t.id, ()) if self.x.files[i].is_test]
        if not files:
            return ""
        total = sum(f.is_test and bool(f.parse_pack) and f.language in ECOSYSTEM for f in self.x.files.values())
        if len(files) == 1:
            return f"One of {many(total, 'test file')} imports it: {self.path(files[0])}."
        return f"{len(files):,} of {many(total, 'test file')} import it, most of them {_inside(_folder(map(self.path, files)))}."

    def _container(self, t: Technology) -> str:
        if t.id == "docker":
            base = [x for x in self.x.images if x["kind"] == "base"]
            starts = next((c for c in self.x.commands if base and c["path"] == base[-1]["path"] and c["of"] in ("CMD", "ENTRYPOINT")), None)
            return f"{base[0]['path']} packs the program, starting from the image {base[0]['image']}, line {base[0]['line']}." + (f" It then runs {starts['command']}, line {starts['line']}." if starts else "") if base else ""
        if t.id == "docker-compose":
            found = [x["name"] for x in self.x.images if x["kind"] == "service"]
            path = self.x.named[t.id][0]["path"]
            return f"{path} starts {names(found, 5)} from ready-made images." if found else ""
        return ""

    def _build(self, t: Technology) -> str:
        path = next((x["path"] for x in self.x.named.get(t.id, ()) if x["how"] == "file"), "")
        n, scripts = self.x.libraries.get(path, 0), self.x.scripts.get(path, [])
        parts = [f"{path} names {many(n, 'library', 'libraries')} that the project needs"] if n else []
        if scripts and t.id == "npm":
            parts.append(f"{'' if parts else path + ' names '}the commands {names(scripts, 4)}" if len(scripts) > 1 else f"{'' if parts else path + ' names '}the command {scripts[0]}")
        return " and ".join(parts) + "." if parts else ""

    def _runner(self, t: Technology) -> str:
        c = next((c for c in self.x.commands if re.search(rf"(^|\s|/){t.id}(\s|$)", c["command"])), None)
        return f"{c['path']} starts the program with it: {c['command']}, line {c['line']}." if c else ""

    def _pipeline(self, t: Technology) -> str:
        files = [f.path for f in self.x.files.values() if t in by_file(f.path)]
        runs = [c["command"] for c in self.x.commands if c["path"] in files]
        return f"{many(len(files), 'file')} {'says' if len(files) == 1 else 'say'} what runs after a change: {names(files, 3)}." + (f" One of the steps is: {clean(runs[-1], 90)}" + ("" if clean(runs[-1], 90).endswith("…") else ".") if runs else "")

    # -- together ------------------------------------------------------------------------------
    def together(self, chosen: list[Technology]) -> dict[str, list[dict]]:
        here = {t.id: t for t in chosen}
        out: dict[str, list[dict]] = defaultdict(list)

        def tie(a: str, b: str, how: str, back: str = "") -> None:
            for x, y, said in ((a, b, how), (b, a, back or how)):
                if x in here and y in here and x != y and not any(z["id"] == y for z in out[x]) and len(out[x]) < 5:
                    out[x].append({"id": y, "how": said})

        self._requests(here, tie)
        for x in self.x.addresses:
            for t in chosen:
                if t.group in ("orm", "queue", "cache") and self.x.used.get(t.id) and any(self.path(i) == x["path"] for i in self.x.used[t.id]):
                    tie(t.id, x["id"], f"{x['path']} gives {t.name} the address of {TECHNOLOGIES[x['id']].name}, line {x['line']}.")
        for c in self.x.commands:
            for t in chosen:
                if t.group == "runner" and re.search(rf"(^|\s|/){t.id}(\s|$)", c["command"]):
                    target = re.search(r"\s([\w.]+):\w+", c["command"])
                    path = next((self.path(i) for i in self.x.files if target and self.path(i).endswith(target[1].replace(".", "/") + ".py") and i not in self.x.aside), "")
                    for s in chosen:
                        if s.group == "server" and path and any(self.path(i) == path for i in self.x.used.get(s.id, ())):
                            tie(t.id, s.id, f"{t.name} receives the traffic and hands it to the {s.name} application in {path}.")
                    if by_file(c["path"]) and by_file(c["path"])[0].id == "docker":
                        tie(t.id, "docker", f"{c['path']} starts {t.name} inside the container, line {c['line']}.")
        for x in self.x.images:
            language = LANGUAGE_IMAGES.get(re.split(r"[:@]", x["image"].rsplit("/", 1)[-1])[0])
            if x["kind"] == "base" and language:
                tie("docker", language, f"The image starts from {x['image']}, which brings what {TECHNOLOGIES[language].name} programs need, {x['path']}, line {x['line']}.")
            elif x["kind"] == "service" and (t := by_image(x["image"])):
                tie("docker-compose", t.id, f"{x['path']} starts {t.name} as the service {x['name']}, line {x['line']}.")
        pairs: Counter = Counter()
        example: dict[tuple[str, str], int] = {}
        users: dict[int, list[str]] = defaultdict(list)
        for t in chosen:
            if t.group not in ("language", "test", "build", "quality"):
                for i in self.program.get(t.id, ()):
                    users[i].append(t.id)
        for i, ids in users.items():
            for k, a in enumerate(ids):
                for b in ids[k + 1:]:
                    pairs[(a, b)] += 1
                    if (a, b) not in example or self.x.files[i].importance > self.x.files[example[(a, b)]].importance:
                        example[(a, b)] = i
        for (a, b), n in pairs.most_common(60):
            tie(a, b, f"{many(n, 'file')} {'uses' if n == 1 else 'use'} both, for example {self.path(example[(a, b)])}." if n > 1 else f"{self.path(example[(a, b)])} uses both.")
        for t in chosen:
            if t.group not in ("language", "build", "container") and self.x.used.get(t.id):
                lang, n = Counter(OF_LANGUAGE.get(self.x.files[i].language, "") for i in self.x.used[t.id]).most_common(1)[0]
                if lang and lang != t.id and lang in here and len(out[t.id]) < 5:
                    out[t.id].append({"id": lang, "how": f"{many(n, 'file')} written in {TECHNOLOGIES[lang].name} {'uses' if n == 1 else 'use'} it."})
        return out

    def _requests(self, here: dict[str, Technology], tie: Callable) -> None:
        """What sends requests to what answers them."""
        rows = self.g.db.execute(select(Relationship.src_file_id, Relationship.dst_file_id, Relationship.label, Relationship.line).where(Relationship.version_id == self.g.v.id, Relationship.kind == "requests").order_by(Relationship.confidence.desc(), Relationship.id).limit(3000)).all()
        rows = [r for r in rows if r.src_file_id in self.x.files and not self.x.files[r.src_file_id].is_test and r.src_file_id not in self.x.aside]
        shown = {i for t in here.values() if t.group == "interface" for i in self.x.used.get(t.id, ())}
        above = {b: a for a, b in self.g.db.execute(select(Relationship.src_file_id, Relationship.dst_file_id).where(Relationship.version_id == self.g.v.id, Relationship.kind == "imports", Relationship.dst_file_id.in_({r.src_file_id for r in rows}))) if a in shown} if rows else {}
        for s in here.values():
            if s.group != "server":
                continue
            homes = {e.file_id for e in self.serves(s)}
            mine = [r for r in rows if r.dst_file_id in homes]
            if not mine:
                continue
            r = mine[0]
            n = len({x.label for x in mine})
            said = f"{self.path(r.src_file_id)} sends {clean(r.label, 80)}, line {r.line}, and {s.name} answers it." + (f" {n - 1} more such {'request was' if n == 2 else 'requests were'} matched." if n > 1 else "")
            for t in here.values():
                if t.group == "interface" and t.kind != "tool" and (r.src_file_id in self.x.used.get(t.id, ()) or above.get(r.src_file_id) in self.x.used.get(t.id, ())):
                    tie(t.id, s.id, said if r.src_file_id in self.x.used.get(t.id, ()) else f"{self.path(above[r.src_file_id])} is built with {t.name} and relies on {said.replace(' sends ', ', which sends ', 1)}")
            lang = OF_LANGUAGE.get(self.x.files[r.src_file_id].language, "")
            tie(lang, s.id, said)


# ---- the facts of one version -------------------------------------------------------------------------
def _gather(g: RepoGraph) -> dict:
    x = _Facts(g)
    try:
        for step in (x.manifests, x.code, x.configuration, x.connections):
            step()
        return _assemble(g, x)
    finally:
        x.reader.close()


def _assemble(g: RepoGraph, x: _Facts) -> dict:
    ov, roles = g.v.overview, _Roles(g, x)
    languages = Counter()
    for i, f in x.files.items():
        if (t := OF_LANGUAGE.get(f.language)) in TECHNOLOGIES and i not in x.aside:
            languages[t] += f.lines
            if TECHNOLOGIES[t].group != "language":  # schema.prisma or main.tf: the file itself is the proof, also when nothing imports or names the tool
                x.note(TECHNOLOGIES[t], f.path, 1, "file")
    ids = [t for t, _ in languages.most_common()] + [t for t in dict.fromkeys([*x.used, *x.named]) if t not in languages]
    chosen = [TECHNOLOGIES[t] for t in ids if t not in x.own]
    if "spring-boot" in ids:  # Boot brings it along; two entries would say the same twice
        x.used["spring-boot"] = {**x.used.get("spring", {}), **x.used.get("spring-boot", {})}
        for (t, i), words in list(x.bound.items()):
            if t == "spring":
                x.bound[("spring-boot", i)] |= words
        x.used.pop("spring", None)
        chosen = [t for t in chosen if t.id != "spring"]
        roles = _Roles(g, x)
    spoken = Counter({t: n for t, n in languages.items() if t not in LAYOUTS}) or languages  # a large style sheet is not what a program is written in
    total = sum(spoken.values()) or 1
    g.load_files(i for found in x.used.values() for i in sorted(found, key=lambda i: -x.files[i].importance)[:MAX_PLACES])

    def weight(t: Technology) -> int:
        return len(roles.program.get(t.id, ())) if t.group != "language" else languages[t.id] + (10**9 if t.id in spoken else 0)

    main = {t.id for t in chosen if t.group == "language" and spoken[t.id] / total >= 0.25 or t.group in CENTRAL and (roles.program.get(t.id) or t.group in ("database", "cache", "queue") and any(p["how"] != "manifest" for p in x.named.get(t.id, ())))}
    if len(main) < 4:
        near = sorted((t for t in chosen if t.id not in main and t.group not in ("language", "test", "quality", "build", "ci") and roles.program.get(t.id)), key=lambda t: -weight(t))
        main |= {t.id for t in near[:4 - len(main)]}
    chosen.sort(key=lambda t: (t.id not in main, GROUPS.index(t.group), -weight(t), t.name))
    chosen = chosen[:MAX_SHOWN]
    together = roles.together(chosen)
    out = []
    for t in chosen:
        where = [{"path": p["path"], "line": p["line"]} for p in sorted(x.named.get(t.id, ()), key=lambda p: ("manifest", "address", "image", "command", "file").index(p["how"]))[:2]]
        files = sorted(x.used.get(t.id, ()), key=lambda i: (x.files[i].is_test, -x.files[i].importance))
        if t.group == "language":
            files = sorted((i for i, f in x.files.items() if OF_LANGUAGE.get(f.language) == t.id and i not in x.aside), key=lambda i: (x.files[i].is_test, -x.files[i].importance, x.files[i].path))
        where += [{"path": x.files[i].path, "line": x.used.get(t.id, {}).get(i, 1)} for i in files[:MAX_PLACES - len(where)]]
        by_path = {f.path: f for f in x.files.values()} if where else {}
        for w in where:
            f = by_path[w["path"]]
            lines = x.text(f).splitlines() if f.size < 1_000_000 else []
            w["text"] = clean(lines[w["line"] - 1], 160) if 0 < w["line"] <= len(lines) else ""
        out.append({"id": t.id, "role": roles.role(t), "files": len(files) or len({p["path"] for p in x.named.get(t.id, ())}), "main": t.id in main, "imported": len(roles.program.get(t.id, ())), "set_up": any(p["how"] != "manifest" for p in x.named.get(t.id, ())), "tests_only": bool(x.used.get(t.id)) and not roles.program.get(t.id) and not x.named.get(t.id), "where": where, "paths": sorted({x.files[i].path for i in files} | {p["path"] for p in x.named.get(t.id, ())})[:MAX_PATHS], "works_with": together.get(t.id, []), "certainty": "verified"})
    unknown = [u for (eco, _), u in x.unknown.items() if not _ours(u["name"], x, eco)]
    unknown.sort(key=lambda u: (-u["files"], not u["declared"], u["name"]))
    return {"technologies": out, "unknown": [{"name": u["name"], "path": u["path"], "line": u["line"], "files": u["files"]} for u in unknown[:MAX_UNKNOWN]], "more": max(0, len(unknown) - MAX_UNKNOWN), "limits": x.limits, "itself": sorted(x.own), "name": ov.get("name", "")}


def _ours(name: str, x: _Facts, eco: str) -> bool:
    """A package of this repository itself, imported by its own name."""
    low = name.lower().replace("_", "-")
    if low in x.own_names or any(low.startswith((o + "/", o + ".")) for o in x.own_names if len(o) > 2):
        return True
    if by_package(eco, name) is not None:
        return True
    head = re.split(r"[./\\]", name)[0]
    return eco in ("py", "jvm", "php") and any(re.search(rf"(^|/){re.escape(name.replace('.', '/').replace(chr(92), '/'))}(/|\.py$|\.\w+$)", f.path) for f in x.files.values() if head.lower() in f.path.lower())


def facts(g: RepoGraph) -> dict:
    """The part that does not depend on the level."""
    return remembered(g, "technologies", LAYOUT, _gather)


def answer(g: RepoGraph, level: str) -> dict:
    x = facts(g)
    out = []
    for row in x["technologies"]:
        t = TECHNOLOGIES[row["id"]]
        out.append({"id": t.id, "name": t.name, "kind": t.kind, "docs": t.docs} | told(t, level) | {k: row[k] for k in ("role", "files", "main", "where", "works_with", "certainty")})
    unknown = [f"{u['name']}: seen in {u['path']}, line {u['line']}" + (f", and imported by {many(u['files'], 'file')}" if u["files"] > 1 else "") + ". RepoClew has no entry for it, so nothing is said about what it does." for u in x["unknown"]]
    if x["more"]:
        unknown.append(f"{many(x['more'], 'more library', 'more libraries')} without an entry of {'its' if x['more'] == 1 else 'their'} own {'was' if x['more'] == 1 else 'were'} found.")
    return {"technologies": out, "unknown": [*unknown, *x["limits"]]}


__all__ = ["answer", "clean", "facts", "many", "names", "remembered"]
