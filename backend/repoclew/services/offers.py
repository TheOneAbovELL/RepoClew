"""What one version of a repository offers to others and what it needs from them.

The summary is made once for a version, at the end of the import, and stored beside it: addresses that it answers and
asks for, packages, events, stored data, settings, containers and schema files. ``connections`` compares summaries, so
connecting repositories never reads a whole index again. Versions that were imported before there were summaries get
theirs in the background on the first request.
"""

from __future__ import annotations

import json
import logging
import posixpath
import re
import threading
import time
import zlib
from collections import defaultdict
from collections.abc import Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as NotYet

from sqlalchemy import select

from ..db import session_scope
from ..intel import operations
from ..intel.configuring import yaml_items
from ..intel.model import ParsedFile
from ..intel.overview import is_secondary
from ..models import Endpoint, File, Relationship, Repository, RepositoryVersion
from ..storage import Missing, StorageError, get_storage
from . import offers_text as T
from . import rows
from .analysis_jobs import Bounded
from .classify import KIND_OF
from .parsed import load

log = logging.getLogger("repoclew.offers")
LAYOUT = 2  # raise it when a summary is made differently
MOST = 5000  # of each kind
MAX_READ = 4000  # files whose text is read
MAX_PLACES = 60  # uses of one imported module
_JS = {"javascript", "jsx", "typescript", "tsx", "vue", "svelte"}
_NAMED = re.compile(r"(?i)url|uri|host|endpoint|addr|base|api|server|service|database|dsn|broker|proxy|target|origin|backend|^db")
_PLAIN = {"axios", "requests", "httpx", "http", "$http", "$", "ky", "got", "superagent", "httpclient", "fetch", "window", "jquery", "request", "client", "session"}
BROKERS = [(re.compile(rx, re.I), kind) for rx, kind in (
    (r"kafka|sarama", "Kafka"), (r"^(pika|aio_pika|amqp|amqplib|amqp-connection-manager|kombu|bunny)\b|\bamqp|rabbitmq", "RabbitMQ"), (r"^(bull|bullmq|@nestjs/bull(mq)?)$", "Bull queue"), (r"^celery\b", "Celery"), (r"\bnats\b|nats-py|nats\.go", "NATS"),
    (r"client-sqs|client-sns|cloud\.aws|sqs", "Amazon queues"), (r"^socket\.io|socketio", "Socket.IO"), (r"google.*pubsub", "Google Pub/Sub"), (r"mqtt", "MQTT"), (r"pulsar", "Pulsar"), (r"^(redis|ioredis)\b|go-redis|data\.redis", "Redis"))]
_ENV = re.compile(r"(?:process\.env|import\.meta\.env)\.([A-Za-z_]\w*)|(?:getenv|Getenv|LookupEnv|env::var|environ\.get|\benv)\(\s*[\"']([A-Za-z_]\w*)|environ\[\s*[\"']([A-Za-z_]\w*)")
_GRAPHQL_KEY = re.compile(r"(?m)^(extend[ \t]+)?type[ \t]+(\w+)[^{\n]{0,300}@key\b")


# ---- making it --------------------------------------------------------------------------------------
class _Maker:
    def __init__(self, repo_id: str, version_id: str, files: dict[str, object], ids: dict[int, tuple[int, int]] | None):
        self.repo_id, self.version_id, self.files, self.ids = repo_id, version_id, files, ids
        self.read_files = 0
        self.texts: dict[str, str] = {}
        self.holders: dict[str, list[tuple[str, int, int]]] = defaultdict(list)  # variable that can hold an address -> its places
        self.imports: dict[tuple[str, int], bool] = {}  # places that lead to a file of this repository
        self.out: dict = {"endpoints": [], "requests": [], "packages": [], "imports": {}, "events": [], "tables": [], "databases": [], "settings": [], "services": [], "proxies": [], "types": [], "schemas": [],
                          "images": [], "uses": [], "slugs": [], "ports": [], "brokers": [], "java": [], "rpcs": [], "cut": []}

    def text(self, path: str) -> str:
        """The source of a file, without what is beyond the limit."""
        if path not in self.texts:
            f = self.files.get(path)
            if f is None or not f.pack or self.read_files >= MAX_READ:
                return ""
            self.read_files += 1
            try:
                raw = zlib.decompress(get_storage().get(f.pack, f.pack_offset, f.pack_length))
            except (StorageError, zlib.error):
                raw = b""
            if len(self.texts) > 200:
                self.texts.clear()
            self.texts[path] = raw[:T.MAX_TEXT].decode("utf-8", "replace").replace("\x00", "")
        return self.texts[path]

    def sid(self, path: str, index: int | None) -> int | None:
        if index is None or self.ids is None:
            return None
        first, count = self.ids.get(self.files[path].id, (0, 0))
        return first + index if 0 <= index < count else None

    def put(self, kind: str, row: dict | list) -> None:
        if len(self.out[kind]) < MOST:
            self.out[kind].append(row)
        elif kind not in self.out["cut"]:
            self.out["cut"].append(kind)

    # -- one file -------------------------------------------------------------------
    def look(self, path: str, pf: ParsedFile, sent: list | None = None) -> dict | None:
        """Take what one file states. Returns what has to wait until all files are known."""
        f, lang, base = self.files[path], pf.language, posixpath.basename(path)
        aside = f.is_test or is_secondary(path)
        if T.is_manifest(path) and not aside:
            self.out["packages"].append(T.manifest(path, self.text(path)) | ({"folders": T.php_folders(self.text(path))} if posixpath.basename(path) == "composer.json" else {})) if len(self.out["packages"]) < 500 else None
        self._describing(path, pf, base, lang, aside)
        if aside:
            return None
        for i, s in enumerate(pf.symbols):
            if s.kind == "variable" and s.parent is None and lang not in ("dockerfile",) and re.search(r"://|env|create\(|extend\(|Client\(|Session\(", s.signature):
                if len(self.holders[s.name]) < 5:
                    self.holders[s.name].append((path, s.start_line, min(s.end_line, s.start_line + 30)))
            if s.meta.get("table") and s.meta.get("model") and len(s.meta["table"]) < 200:
                self.put("tables", {"name": s.meta["table"], "path": path, "line": s.start_line, "id": self.sid(path, i), "made": s.kind == "table" or "migration" in path.lower()})
            if s.meta.get("task"):
                stated = next((m[1] for d in s.meta.get("decorators", ()) if (m := re.search(r"\bname\s*=\s*[\"']([\w.\-]+)", d))), "")
                name = stated or ".".join([*re.sub(r"^src/", "", posixpath.splitext(path)[0]).removesuffix("/__init__").split("/"), s.name])
                self.put("events", {"role": "receive", "name": name, "path": path, "line": s.start_line, "id": self.sid(path, i), "broker": ["Celery"], "task": True, "stated": bool(stated)})
        self._schema(path, pf, lang, f)
        if lang in operations.SERVES or lang in operations.LIKE:
            if any("grpc" in i.module.lower() or "pb" in i.module.lower() or "proto" in i.module.lower() or "tonic" in i.module or "connectrpc" in i.module for i in pf.imports) or any(re.search(r"(Client|Stub|Server|Service|Grpc)$", c.name) for c in pf.calls) or lang in ("csharp", "ruby", "php") and any("Base" in b or "Service" in b for s in pf.symbols for b in s.bases):
                for role, name, line in operations.rpc(path, lang, self.text(path)):
                    inner = min(((s.end_line - s.start_line, i) for i, s in enumerate(pf.symbols) if s.start_line <= line <= s.end_line), default=(0, None))[1]
                    self.put("rpcs", {"role": role, "name": name[:100], "path": path, "line": line, "id": self.sid(path, inner)})
        if lang in ("java", "kotlin", "csharp", "php") and pf.package:
            self.out["java"].append([pf.package, path]) if len(self.out["java"]) < 20_000 else None
        if any(w["kind"] in ("env", "property") for w in pf.wires):
            self._settings_in_code(path, pf)
        if pf.flags and "listens" in pf.flags or "app_instance" in pf.flags:
            self.out["ports"] += T.listens(self.text(path), lang)[:5]
        if lang in _JS and (re.match(r"(vite|next|vue|webpack|rsbuild)\.config\.", base) or base == "setupProxy.js" or any("prox" in i.module for i in pf.imports)):
            for p in T.proxies(path, self.text(path)):
                self.put("proxies", p | {"path": path})
        brokers = sorted({kind for i in pf.imports for rx, kind in BROKERS if rx.search(i.module)})
        self.out["brokers"] = sorted({*self.out["brokers"], *brokers})
        queues = {ch["on"]: ch["name"] for ch in pf.channels if ch["role"] == "queue" and ch.get("on")}
        for ch in pf.channels:
            name = queues.get(ch.get("on") or "") or ("" if ch.get("only_queue") else ch.get("name", ""))
            if ch["role"] != "queue" and name and not ch.get("type") and not ch.get("signal"):
                self.put("events", {"role": ch["role"], "name": name[:200], "path": path, "line": ch["line"], "id": self.sid(path, ch["caller"]), "broker": brokers, "task": bool(ch.get("target"))})
        for i in pf.imports:
            if i.module and not i.module.startswith((".", "/", "@/", "~/", "node:")) and (path, i.line) not in self.imports and len(i.module) < 300:
                places = self.out["imports"].get(i.module)
                if places is None and len(self.out["imports"]) < MOST:
                    places = self.out["imports"][i.module] = []
                if places is not None and len(places) < MAX_PLACES:
                    places.append([path, i.line, [n[:100] for n in i.names[:30]]])
        sent = [h for h in (pf.http_calls if sent is None else sent) if h.method != "RPC"]  # those are compared by their service
        return {"path": path, "calls": [(h, self._receiver(pf, h)) for h in sent]} if sent else None

    @staticmethod
    def _receiver(pf: ParsedFile, h: object) -> str:
        """What a request without an address of its own is sent through: ``api`` in ``api.get("/orders")``."""
        if h.base or h.path.startswith("http"):
            return ""
        return next((c.receiver for c in pf.calls if c.line == h.line and c.receiver and c.arg0 and c.name.lower() in ("get", "post", "put", "patch", "delete", "head", "options", "request")), "")

    def _describing(self, path: str, pf: ParsedFile, base: str, lang: str, aside: bool) -> None:
        kinds = {w["kind"] for w in pf.wires}
        if lang == "yaml" and "service" in kinds:
            if not aside:
                for s in T.compose(self.text(path)):
                    self.put("services", s | {"path": path, "how": "Compose"})
        elif lang == "yaml" and ("deploys" in kinds or {"apiVersion", "kind"} <= {s.name for s in pf.symbols if s.parent is None}):
            if not aside:
                services, routes = T.kubernetes(self.text(path))
                for s in services:
                    self.put("services", s | {"path": path, "how": "Kubernetes"})
                for r in routes:
                    self.put("proxies", r | {"path": path, "to": None})
        elif lang == "yaml" and (".github/" in path or base in (".gitlab-ci.yml", "azure-pipelines.yml") or ".circleci/" in path):
            images, uses = T.pipeline(self.text(path))
            self.out["images"] = sorted({*self.out["images"], *images})[:500]
            for name, line in uses:
                self.put("uses", {"slug": name, "path": path, "line": line, "how": "pipeline"})
        elif base == ".gitmodules":
            for name, line in T.submodules(self.text(path)):
                self.put("uses", {"slug": name, "path": path, "line": line, "how": "submodule"})
        elif lang == "dockerfile":
            self.out["ports"] += T.listens(self.text(path), lang)[:5]
        elif not aside and (base.endswith((".conf", ".conf.template")) or re.match(r"(application|bootstrap)[\w\-]*\.(ya?ml|properties)$", base) or base.startswith(".env") or lang == "env"):
            text = self.text(path)
            for p in T.proxies(path, text):
                self.put("proxies", p | {"path": path})
            if lang == "yaml":
                pairs: Iterable[tuple] = ((".".join(k), v, line) for k, v, line in yaml_items(text) if "-" not in k)
            else:
                pairs = ((m[1], m[2], i) for i, ln in enumerate(text.splitlines(), 1) if (m := re.match(r"[ \t]*(?:export )?([A-Za-z_][\w.\-]*)[ \t]*[=:][ \t]*(.*)", ln)))
            for name, value, line in pairs if not base.endswith((".conf", ".conf.template")) else ():
                self._setting(name, value, path, line, "file")
                if name == "server.port" and str(value).isdecimal():
                    self.out["ports"].append(int(value))
        elif base == "package.json" and not aside:
            for p in T.proxies(path, self.text(path)):
                self.put("proxies", p | {"path": path})
        elif lang == "python" and base in ("settings.py", "base.py", "config.py") and "DATABASES" in (text := self.text(path)):
            m = re.search(r"django\.db\.backends\.(postgresql|mysql)[\s\S]{0,600}", text)
            if m and (n := re.search(r"[\"']NAME[\"']\s*:\s*(?:[^\"',\n]{0,60}[\"']\w+[\"']\s*,\s*)?[\"']([\w\-]+)[\"']", m[0])):
                self.put("databases", {"engine": "postgres" if m[1] == "postgresql" else "mysql", "name": n[1], "host": "", "path": path, "line": T.line_with(text, "NAME")})

    def _setting(self, name: str, value: str, path: str, line: int, how: str, sid: int | None = None) -> None:
        if db := T.database(value):
            self.put("databases", db | {"path": path, "line": line})
        elif _NAMED.search(name) and (url := T.address(value, bare=True)):
            self.put("settings", {"name": name[:200], "url": url, "path": path, "line": line, "how": how, "id": sid})

    def _settings_in_code(self, path: str, pf: ParsedFile) -> None:
        wires = [w for w in pf.wires if w["kind"] in ("env", "property") and _NAMED.search(w["name"])][:200]
        if not wires:
            return
        lines = self.text(path).splitlines()
        for w in wires:
            at = w["line"] - 1
            here = " ".join(lines[at:at + 2]) if at < len(lines) and lines[at].rstrip().endswith(("(", ",", "||", "??")) else lines[at] if at < len(lines) else ""
            inner = min(((s.end_line - s.start_line, i) for i, s in enumerate(pf.symbols) if s.start_line <= w["line"] <= s.end_line), default=(0, None))[1]
            sid = self.sid(path, inner)
            before = len(self.out["settings"]) + len(self.out["databases"])
            self._setting(w["name"], here[here.find(w["name"]) if w["name"] in here else 0:], path, w["line"], "default", sid)
            if len(self.out["settings"]) + len(self.out["databases"]) == before:
                self.put("settings", {"name": w["name"][:200], "url": None, "path": path, "line": w["line"], "how": "read", "id": sid})

    def _schema(self, path: str, pf: ParsedFile, lang: str, f: object) -> None:
        if lang == "proto":
            package = next((w.get("package", "") for w in pf.wires if w["kind"] == "mentions"), "")
            for i, s in enumerate(pf.symbols):
                if s.kind in ("message", "service", "enum") and s.parent is None and package:
                    self.put("types", {"sort": "message" if s.kind == "message" else s.kind, "package": package, "name": s.name, "path": path, "line": s.start_line, "id": self.sid(path, i)})
        elif lang == "graphql":
            text = self.text(path)
            for m in _GRAPHQL_KEY.finditer(text) if "@key" in text else ():
                self.put("types", {"sort": "entity", "package": "", "name": m[2], "path": path, "line": text.count("\n", 0, m.start()) + 1, "id": None, "extends": bool(m[1])})
        elif not (lang in ("json", "yaml") and re.search(r"(openapi|swagger|asyncapi|\.schema\.json$)", path, re.I)):
            return
        if f.sha and f.size > 80:
            self.put("schemas", {"sha": f.sha, "path": path, "language": lang})

    # -- when all files are known -------------------------------------------------------
    def holder(self, name: str, path: str, depth: int = 0) -> dict | None:
        """What a variable that stands for an address holds: the setting it reads and its default."""
        last = re.split(r"[.:]+", name)[-1]
        places = self.holders.get(last, [])
        own = [p for p in places if p[0] == path]
        chosen = own or places
        if len({p[0] for p in chosen}) != 1:
            named = [s for s in self.out["settings"] if s["name"].split(".")[-1].lower() == last.lower()] if len(last) > 3 else []
            known = next((s for s in named if s["url"]), named[0] if named else None)
            return {"env": known["name"], "url": known["url"], "path": known["path"], "line": known["line"]} if known else None
        where, first, end = chosen[0]
        text = "\n".join(self.text(where).splitlines()[first - 1:end])
        env, url = _ENV.search(text), T.address(text)
        if env or url:
            return {"env": next((g for g in env.groups() if g), "") if env else "", "url": url, "path": where, "line": first}
        inner = re.search(r"\b(?:base_?url|prefixUrl|baseUrl)\s*[:=]\s*([A-Za-z_$][\w$.]*)", text, re.I) or re.search(r"=\s*([A-Za-z_$][\w$.]*)\s*;?\s*$", text)
        return self.holder(inner[1], where, depth + 1) if inner and depth < 3 and inner[1] != name else None

    def requests(self, waiting: list[dict], own: dict[tuple[str, int], list]) -> None:
        for w in waiting:
            path, seen = w["path"], set()
            for h, receiver in w["calls"]:
                url, base, unknown = None, None, False
                route = h.path
                if route.startswith("http"):
                    url = T.address(route)
                    route = re.sub(r"^https?://[^/]*", "", route).split("?")[0] or "/"
                    if url:
                        url = url | {"path": ""}
                elif h.base or receiver and receiver.split(".")[-1].strip("()").lower() not in _PLAIN:
                    base = self.holder(h.base or receiver, path)
                    unknown = base is None
                elif receiver:
                    base = self.holder(receiver, path) if receiver.split(".")[-1] in self.holders else None
                elif h.elsewhere:
                    unknown = True
                if (h.method, route, h.line) in seen:
                    continue
                seen.add((h.method, route, h.line))
                answered = [a for a in own.get((path, h.line), ()) if a[1] is None or a[1] != self.sid(path, h.caller)]
                self.put("requests", {"method": h.method, "route": route[:400], "path": path, "line": h.line, "id": self.sid(path, h.caller), "url": url, "base": base, "unknown": unknown, "own": bool(answered)})
        for p in self.out["proxies"]:
            if "expr" in p:
                p["base"] = self.holder(p.pop("expr"), p["path"])

    def finish(self) -> dict:
        out = self.out
        out["ports"] = sorted(set(out["ports"]) - {80, 443})[:20]
        for s in out["services"]:
            for name, value, line in s.pop("env"):
                if name in T.MADE_DATABASE and re.fullmatch(r"[\w\-]+", value):
                    out["databases"].append({"engine": T.MADE_DATABASE[name], "name": value, "host": s["name"].lower(), "path": s["path"], "line": line})
                elif db := T.database(value):
                    out["databases"].append(db | {"path": s["path"], "line": line, "of": s["name"]})
                elif url := T.address(value, bare=True):
                    s.setdefault("gives", []).append([name, url, line])
        folders = {posixpath.dirname(p) for p in self.files}
        every = {""} | {"/".join(x.split("/")[:i]) for x in folders for i in range(1, x.count("/") + 2)}
        for s in out["services"]:
            if s["build"] and "$" not in s["build"] and "://" not in s["build"] and not s["build"].startswith("git@"):
                folder = posixpath.normpath(posixpath.join(posixpath.dirname(s["path"]), s["build"]))
                s["folder"] = "" if folder == "." else folder
                s["inside"] = s["folder"] in every
            elif s["build"]:
                s["slug"] = T.slug(s["build"])
        for p in out["packages"]:
            home = posixpath.dirname(p["path"])
            if p["name"] and p["eco"] == "python":
                p["roots"] = sorted(_python_roots(home, self.files))[:50]
            out["slugs"] += p["slugs"]
        out["slugs"] = sorted(set(out["slugs"]))
        front = ("Dockerfile", "docker-compose.yml", "package.json", "pyproject.toml", "go.mod", "pom.xml", "build.gradle", "Cargo.toml", "composer.json", "requirements.txt", "README.md")
        out["front"] = min((p for p in self.files if posixpath.basename(p) in front), key=lambda p: (p.count("/"), front.index(posixpath.basename(p))), default=min(self.files, default=""))
        out["layout"] = LAYOUT
        return out


def _python_roots(home: str, files: Iterable[str]) -> set[str]:
    """Names under which the packages of a Python project are imported."""
    out = set()
    for base in (home, posixpath.join(home, "src")):
        head = base + "/" if base else ""
        for p in files:
            if p.startswith(head) and p.endswith(".py"):
                parts = p[len(head):].split("/")
                if len(parts) == 2 and parts[1] == "__init__.py" and parts[0] not in ("tests", "test", "docs", "src"):
                    out.add(parts[0])
                elif len(parts) == 1 and parts[0] not in ("setup.py", "conftest.py", "__init__.py", "noxfile.py", "manage.py"):
                    out.add(parts[0][:-3])
    return out


_COLUMNS = (File.id, File.path, File.language, File.size, File.sha, File.is_test, File.note, File.pack, File.pack_offset, File.pack_length, File.parse_pack, File.parse_offset, File.parse_length)


def _stored(files: dict[str, object]) -> Iterator[tuple[str, ParsedFile]]:
    """Parse results of a finished version, one after the other."""
    storage, pack, at = get_storage(), b"", ""
    for path, f in sorted(files.items(), key=lambda kv: (kv[1].parse_pack, kv[1].parse_offset)):
        if not f.parse_pack:
            yield path, ParsedFile(language=f.language)
            continue
        if f.parse_pack != at:
            pack, at = storage.get(f.parse_pack), f.parse_pack
        try:
            yield path, load(pack[f.parse_offset:f.parse_offset + f.parse_length])
        except (zlib.error, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            yield path, ParsedFile(language=f.language)


def build(repo_id: str, version_id: str, parsed: dict[str, ParsedFile] | None = None, sent: dict[str, list] | None = None) -> dict:
    """Work the summary out. ``parsed`` saves reading the parse results again during an import, and ``sent`` has the requests
    that go through helpers, which only linking knows."""
    with session_scope() as db:
        files = {f.path: f for f in db.execute(select(*_COLUMNS).where(File.version_id == version_id).order_by(File.path))}
        ids = rows.symbol_blocks(db, version_id)
        paths = {f.id: p for p, f in files.items()}
        own: dict[tuple[str, int], list] = defaultdict(list)
        for fid, line, src, dst in db.execute(select(Relationship.src_file_id, Relationship.line, Relationship.src_symbol_id, Relationship.dst_symbol_id).where(Relationship.version_id == version_id, Relationship.kind == "requests")):
            own[(paths.get(fid, ""), line)].append((src, dst))
        inside = {(paths.get(fid, ""), line): True for fid, line in db.execute(select(Relationship.src_file_id, Relationship.line).where(Relationship.version_id == version_id, Relationship.kind == "imports"))}
        answers = db.execute(select(Endpoint).where(Endpoint.version_id == version_id).order_by(Endpoint.path, Endpoint.method, Endpoint.id)).scalars().all()
        endpoints = [(e.method, e.path, paths.get(e.file_id, ""), e.line, e.symbol_id, e.framework, e.confidence, e.doubt) for e in answers]
    k = _Maker(repo_id, version_id, files, ids)
    k.imports = inside
    for method, route, path, line, sid, framework, confidence, doubt in endpoints:
        if path and framework != "gRPC" and not files[path].is_test and not is_secondary(path) and not re.search(r"\{[^}]*[.(\[]", route):  # {self.prefix} can be anything
            k.put("endpoints", {"method": method, "route": route, "path": path, "line": line, "id": sid, "page": framework.endswith(" page"), "confidence": confidence, "doubt": doubt, "nocase": framework.startswith("ASP.NET")})
    waiting = []
    for path, pf in parsed.items() if parsed is not None else _stored(files):
        if path in files and not KIND_OF.get(files[path].note) and (more := k.look(path, pf, (sent or {}).get(path))):
            waiting.append(more)
    k.requests(waiting, own)
    return k.finish()


# ---- keeping it -------------------------------------------------------------------------------------
_known = Bounded(200)
_pool: ThreadPoolExecutor | None = None
_running: dict[str, Future] = {}
_lock = threading.Lock()


def key(repo_id: str, version_id: str) -> str:
    return f"{repo_id}/{version_id}/offers-{LAYOUT}.json.z"


def keep(repo_id: str, version_id: str, parsed: dict[str, ParsedFile] | None = None, sent: dict[str, list] | None = None) -> dict:
    out = build(repo_id, version_id, parsed, sent)
    get_storage().put(key(repo_id, version_id), zlib.compress(json.dumps(out, separators=(",", ":")).encode(), 6))
    return out


def _make(repo_id: str, version_id: str) -> dict:
    try:
        return keep(repo_id, version_id)
    finally:
        with _lock:
            _running.pop(version_id, None)


def of(repo_id: str, version_id: str, until: float) -> dict | None:
    """The summary of a finished version. None when it is still being made at ``until`` (monotonic seconds), or cannot be made."""
    global _pool
    if (known := _known.get(version_id)) is not None:
        return known
    try:
        out = json.loads(zlib.decompress(get_storage().get(key(repo_id, version_id))))
        if out.get("layout") != LAYOUT:
            raise ValueError
    except (Missing, zlib.error, ValueError, AttributeError):
        with _lock:
            _pool = _pool or ThreadPoolExecutor(1, "offers")  # one at a time: a large repository needs memory
            job = _running.get(version_id) or _running.setdefault(version_id, _pool.submit(_make, repo_id, version_id))
        try:
            out = job.result(max(0.0, until - time.monotonic()))
        except NotYet:
            return None
        except Exception:
            log.exception("What version %s offers could not be worked out", version_id)
            return None
    except StorageError:
        return None
    _known.put(version_id, out)
    return out


def current(db: object, repo: Repository) -> RepositoryVersion | None:
    v = db.get(RepositoryVersion, repo.current_version_id) if repo.current_version_id else None
    return v if v is not None and v.status == "ready" else None



__all__ = ["LAYOUT", "build", "current", "keep", "key", "of"]
