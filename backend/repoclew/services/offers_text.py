"""What manifests, Compose files, pipelines and proxies say about other repositories.

Pure functions over the text of one file. Nothing here decides what belongs together: ``connections`` does that.
Names and passwords in front of a host are dropped while an address is read, so they are never stored.
"""

from __future__ import annotations

import posixpath
import re

from ..intel.configuring import yaml_items
from ..intel.overview import _json, _toml, declared

MAX_TEXT = 200_000
_URL = re.compile(r"\b(https?|wss?|grpcs?)://(?:[^\s/@\"'`]{0,200}@)?([A-Za-z0-9][\w.\-]{0,200})(?::(\d{1,5}))?(/[^\s\"'`;,)}\]<>|]{0,300})?")
_HOST_PORT = re.compile(r"(?:^|[\"'`=:\-\s])([A-Za-z][\w\-]*(?:\.[\w\-]+)*):(\d{2,5})(?=[\"'`}/\s]|$)")
_DATABASE = re.compile(r"\b(postgres(?:ql)?|mysql|mariadb|mongodb|sqlserver|mssql)(?:\+\w+)*://(?:[^\s@\"'`]{0,300}@)?([\w.\-]*)(?::\d{1,5})?(?:/|;databaseName=)([\w\-]{1,100})")
MADE_DATABASE = {"POSTGRES_DB": "postgres", "MYSQL_DATABASE": "mysql", "MARIADB_DATABASE": "mysql", "MONGO_INITDB_DATABASE": "mongodb"}
_SECRET = re.compile(r"(://)[^\s/@\"'`]{1,300}@")
LOCAL = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "host.docker.internal"}
_PLACEHOLDER = re.compile(r"\{\{|\$\{?\w")


def masked(line: str) -> str:
    """A line of source without the name and password of an address."""
    return _SECRET.sub(r"\1…@", line.strip())[:300]


def address(text: str, bare: bool = False) -> dict | None:
    """The first web address in a text: ``{"host", "port", "path"}``. ``bare`` also accepts ``orders:50051``."""
    if m := _URL.search(text):
        port = int(m[3]) if m[3] else {"https": 443, "wss": 443, "http": 80, "ws": 80}.get(m[1], 0)
        path = m[4] or ""
        if _PLACEHOLDER.search(path):
            path = re.split(r"\{\{|\$", path)[0]
        return {"host": m[2].lower().rstrip("."), "port": port, "path": path.split("?")[0].rstrip("/")}
    if bare and (m := _HOST_PORT.search(text)):
        return {"host": m[1].lower(), "port": int(m[2]), "path": ""}
    return None


def database(text: str) -> dict | None:
    if not (m := _DATABASE.search(text)):
        return None
    engine = {"postgresql": "postgres", "mariadb": "mysql", "mssql": "sqlserver"}.get(m[1], m[1])
    return {"engine": engine, "name": m[3], "host": m[2].lower()}


def line_with(raw: str, name: str) -> int:
    m = re.search(rf"(?<![\w.\-]){re.escape(name)}(?![\w\-])", raw)
    return raw.count("\n", 0, m.start()) + 1 if m else 1


def slug(url: str) -> str:
    """``owner/name`` of a repository address, in lower case."""
    m = re.search(r"(?:github\.com|gitlab\.com|bitbucket\.org)[/:]([\w.\-]+/[\w.\-]+)", url)
    return m[1].removesuffix(".git").lower() if m else ""


# ---- packages ---------------------------------------------------------------------------------------
def norm(eco: str, name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower() if eco == "python" else name.lower() if eco in ("nuget", "composer") else name


ECO = {"package.json": "npm", "composer.json": "composer", "pyproject.toml": "python", "requirements.txt": "python", "setup.py": "python", "setup.cfg": "python", "Cargo.toml": "cargo", "go.mod": "go", "Gemfile": "gem", "pom.xml": "maven", "build.gradle": "maven", "build.gradle.kts": "maven"}


def is_manifest(path: str) -> bool:
    base = posixpath.basename(path)
    return base in ECO or base.endswith((".csproj", ".gemspec")) or re.fullmatch(r"requirements[\w.\-]*\.txt", base) is not None


def manifest(path: str, raw: str) -> dict:
    """``{"eco", "name", "line", "private", "needs": [[name, line, how it is given]], "slugs": [...]}``."""
    base, folder = posixpath.basename(path), posixpath.dirname(path)
    eco = ECO.get(base) or ("nuget" if base.endswith(".csproj") else "gem" if base.endswith(".gemspec") else "python")
    needs, name, private, given, slugs = [], "", False, {}, []
    if base == "package.json":
        d = _json(raw)
        needs, name = declared(path, raw)
        private = d.get("private") is True
        for table in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
            if isinstance(d.get(table), dict):
                given |= {str(k): str(v)[:200] for k, v in d[table].items()}
        where = d.get("repository")
        slugs = [slug(str(where.get("url") if isinstance(where, dict) else where))] if where else []
        if isinstance(where, str) and re.fullmatch(r"(?:github:)?[\w.\-]+/[\w.\-]+", where):
            slugs = [where.removeprefix("github:").lower()]
    elif base == "pom.xml":
        body = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), raw, flags=re.S)
        for part in body.split("<dependency>")[1:2001]:
            g, a = (re.search(rf"<{t}>\s*([^<\s]+)", part.split("</dependency>", 1)[0]) for t in ("groupId", "artifactId"))
            if g and a:
                needs.append(f"{g[1]}:{a[1]}")
        top = body
        for tag in ("dependencyManagement", "profiles", "build", "dependencies", "modules"):
            top = "".join(x.split(f"</{tag}>", 1)[-1] if i else x for i, x in enumerate(top.split(f"<{tag}>")))
        parent = re.search(r"<parent>(.*?)</parent>", top, re.S)
        own = re.sub(r"<parent>.*?</parent>", "", top, flags=re.S)
        a, g = re.search(r"<artifactId>\s*([^<\s]+)", own), re.search(r"<groupId>\s*([^<\s]+)", own) or (re.search(r"<groupId>\s*([^<\s]+)", parent[1]) if parent else None)
        name = f"{g[1]}:{a[1]}" if a and g else ""
    elif base.startswith("build.gradle"):
        body = re.sub(r"(?m)^[ \t]*//.*$", "", raw)
        needs = [f"{m[1]}:{m[2]}" for m in re.finditer(r"[\"']([\w\-]+(?:\.[\w\-]+)+):([\w.\-]+)(?::[^\"']*)?[\"']", body)]
        g = re.search(r"(?m)^[ \t]*group[ \t]*=?[ \t]*[\"']([\w.\-]+)[\"']", body)
        name = f"{g[1]}:{posixpath.basename(folder)}" if g and folder else ""
    elif base.endswith(".csproj"):
        needs = re.findall(r"<PackageReference\s+[^>]*Include=\"([^\"]+)", raw)
        m = re.search(r"<PackageId>\s*([^<\s]+)", raw)
        name, private = m[1] if m else base.removesuffix(".csproj"), not m
    elif base.endswith(".gemspec"):
        m = re.search(r"\.name\s*=\s*[\"']([\w.\-]+)", raw)
        name = m[1] if m else ""
        needs = re.findall(r"\.add_(?:runtime_|development_)?dependency\(?\s*[\"']([\w.\-]+)", raw)
    elif base in ("setup.py", "setup.cfg"):
        m = re.search(r"\bname\s*=\s*[\"']([\w.\-]+)[\"']", raw) if base == "setup.py" else re.search(r"(?m)^name\s*=\s*([\w.\-]+)\s*$", raw)
        name = m[1] if m else ""
        m = re.search(r"install_requires\s*=\s*\[(.*?)\]", raw, re.S)
        needs = re.findall(r"[\"']([A-Za-z0-9][\w.\-]*)", m[1]) if m else []
        if base == "setup.cfg" and (m := re.search(r"(?m)^install_requires\s*=\s*\n((?:[ \t]+.+\n?)+)", raw)):
            needs = re.findall(r"(?m)^\s+([A-Za-z0-9][\w.\-]*)", m[1])
    else:
        needs, name = declared(path if base in ECO else posixpath.join(folder, "requirements.txt"), raw)
        if base == "Cargo.toml":
            private = (_toml(raw).get("package") or {}).get("publish") is False
        if base == "go.mod":
            slugs = [slug(name)]
        if eco == "python":  # orders @ git+https://github.com/acme/orders
            for m in re.finditer(r"([A-Za-z0-9][\w.\-]*)(?:\[[^\]]*\])?\s*@\s*((?:git\+|https?:|file:)[^\s\"',;]+)", raw):
                given[m[1]] = m[2][:200]
    if base in ("pyproject.toml", "Cargo.toml") and (m := re.search(r"(?m)^[ \t]*(?:repository|Repository|Source|source)[ \t]*=[ \t]*[\"']([^\"']+)", raw)):
        slugs = [slug(m[1])]
    at = {n: line_with(raw, n.split(":")[-1] if eco == "maven" else n) for n in dict.fromkeys(needs)}
    return {"eco": eco, "name": name[:200], "path": path, "line": line_with(raw, name.split(":")[-1]) if name else 1, "private": private,
            "needs": [[n[:200], at[n], _given(given.get(n, ""))] for n in list(at)[:2000]], "slugs": [s for s in slugs if s]}


def php_folders(raw: str) -> list[list[str]]:
    """``[["Acme\\Shared\\", "src/"]]``: which namespaces of a Composer package lie in which folder."""
    d, out = _json(raw), []
    for how in ("psr-4", "psr-0"):
        load = d.get("autoload") if isinstance(d.get("autoload"), dict) else {}
        for space, places in (load.get(how) or {}).items() if isinstance(load.get(how), dict) else ():
            for place in places if isinstance(places, list) else [places]:
                if isinstance(place, str) and space:
                    out.append([str(space), posixpath.join(place, *space.strip("\\").split("\\")) if how == "psr-0" else place])
    return out[:50]


# ---- gRPC ---------------------------------------------------------------------------------------------
_MADE_BY_PROTOC = re.compile(r"(_pb2(_grpc)?\.pyi?|\.pb\.go|_grpc\.pb\.go|_pb\.(js|d\.ts|ts)|Grpc\.(java|cs)|_pb\.rb|OuterClass\.java|GrpcKt\.kt)$")
_SERVES = {
    "python": r"\badd_(\w+?)Servicer_to_server\(|class\s+\w+\([\w.]*?(\w+)Servicer\b", "go": r"\bRegister(\w+?)Server\(", "java": r"\bextends\s+(?:\w+\.)*(\w+?)Grpc\.\w+ImplBase\b", "kotlin": r":\s*(?:\w+\.)*(\w+?)GrpcKt\.\w+CoroutineImplBase\b",
    "csharp": r":\s*(?:\w+\.)*(\w+)\.\1Base\b", "typescript": r"\baddService\(\s*(?:[\w.]*?\b(\w+)\.service\b|(\w+?)Service\b)", "ruby": r"<\s*(?:\w+::)*(\w+)::Service\b", "rust": r"\b(\w+?)Server::(?:new|with_interceptor)\(", "php": r"\bimplements\s+(?:\\?\w+\\)*(\w+)Interface\b"}
_ASKS = {
    "python": r"\b(\w+?)Stub\(", "go": r"\bNew(\w+?)Client\(", "java": r"\b(\w+?)Grpc\.new\w*Stub\(", "kotlin": r"\b(\w+?)GrpcKt\.\w+CoroutineStub\(", "csharp": r"\bnew\s+(?:\w+\.)*(\w+)\.\1Client\(",
    "typescript": r"\bnew\s+(?:[\w.]+\.)?(\w+?)(?:Service)?Client\(|\bnew\s+(?:[\w]+\.)+(\w+)\(", "ruby": r"\b(\w+)::Stub\.new\b", "rust": r"\b(\w+?)Client::(?:connect|new|with_interceptor)\(", "php": r"\bnew\s+(?:\\?\w+\\)*(\w+)Client\("}
_LIKE = {"javascript": "typescript", "tsx": "typescript", "jsx": "typescript"}


def rpc(path: str, language: str, text: str) -> list[tuple[str, str, int]]:
    """``(serves or asks, possible name of the service, line)``. Whether such a service exists is decided by its .proto file."""
    language = _LIKE.get(language, language)
    if language not in _SERVES or _MADE_BY_PROTOC.search(path) or not re.search(r"(?i)grpc|_pb2|connectrpc|tonic|/pb\b|proto", text):
        return []
    out = []
    for role, rx in (("serves", _SERVES[language]), ("asks", _ASKS[language])):
        for m in re.finditer(rx, text):
            line = text.count("\n", 0, m.start()) + 1
            if not re.match(r"\s*(//|#|\*)", text.splitlines()[line - 1]):
                out.append((role, next(g for g in m.groups() if g), line))
    return list(dict.fromkeys(out))[:100]


def _given(spec: str) -> str:
    """The part of a version that names a place: a folder or a repository. Plain versions say nothing about it."""
    return _SECRET.sub(r"\1", spec) if re.match(r"(?:file:|link:|portal:|git|github:|https?:|[\w.\-]+/[\w.\-]+$)", spec) else ""


# ---- images, services and pipelines -----------------------------------------------------------------
def image_name(raw: str) -> str:
    """``ghcr.io/acme/orders:1.2`` -> ``acme/orders``. Empty when a variable stands for a part of it."""
    name = re.sub(r"@sha256:.*$", "", raw.strip().strip("\"'"))
    name = re.sub(r":[^/]*$", "", name)
    if re.search(r"[${}\s]", name):
        return ""
    first, _, rest = name.partition("/")
    return (rest if rest and ("." in first or ":" in first or first == "localhost") else name).lower()


def compose(text: str) -> list[dict]:
    """Services with the values of their settings."""
    out: dict[str, dict] = {}
    for path, value, line in yaml_items(text):
        if path[0] != "services" or len(path) < 2:
            continue
        s = out.setdefault(path[1], {"name": path[1][:100], "line": line, "build": "", "build_line": line, "image": "", "ports": [], "env": []})
        what = path[2] if len(path) > 2 else ""
        if what == "image" and value:
            s["image"], s["image_line"] = value[:300], line
        elif what == "build" and value and (len(path) == 3 or path[3] == "context"):
            s["build"], s["build_line"] = value[:300], line
        elif what == "ports" and value and (m := re.match(r"(?:[\d.]+:)?(?:\$\{\w+:-)?(\d{2,5})\}?(?::(\d{2,5}))?(?:/\w+)?$", value)):
            s["ports"] += [int(p) for p in m.groups() if p]
        elif what == "environment" and len(path) >= 4:
            m = re.match(r"([A-Za-z_]\w*)\s*[=]\s*(.*)", value) if path[3] == "-" else re.match(r"()(.*)", value)
            if m:
                s["env"].append([(m[1] or path[3])[:100], m[2][:300], line])
    return [s | {"ports": sorted(set(s["ports"])), "env": s["env"][:200]} for s in list(out.values())[:200]]


def kubernetes(text: str) -> tuple[list[dict], list[dict]]:
    """(services like those of Compose, routes of an Ingress). The Service with the selector of a Deployment gives it its host name."""
    docs: list[dict] = [{}]
    for path, value, line in yaml_items(text):
        d = docs[-1]
        if path == ("---",):
            docs.append({})
        elif path == ("kind",):
            d["kind"] = value
        elif path == ("metadata", "name"):
            d["name"], d["line"] = value[:100], line
        elif path[-1] == "image" and "containers" in path and value:
            d["image"], d["image_line"] = value[:300], line
        elif path in (("spec", "selector", "app"), ("spec", "selector", "app.kubernetes.io/name")):
            d["selects"] = value
        elif len(path) > 2 and path[-2] == "labels" and path[-1] in ("app", "app.kubernetes.io/name") and "template" in path:
            d["label"] = value
        elif path[-1] in ("port", "targetPort", "containerPort") and value.isdecimal():
            d.setdefault("ports", []).append(int(value))
        elif len(path) > 2 and path[-3] == "env" and path[-1] == "name":
            d["last"] = value
        elif len(path) > 2 and path[-3] == "env" and path[-1] == "value" and d.get("last"):
            d.setdefault("env", []).append([d.pop("last")[:100], value[:300], line])
        elif "paths" in path and path[-1] == "path" and value.startswith("/"):
            d.setdefault("routes", []).append({"prefix": value[:200], "line": line})
        elif "paths" in path and path[-1] == "name" and "service" in path and d.get("routes"):
            d["routes"][-1].setdefault("host", value[:100])
    out, routes = [], []
    named = [d for d in docs if d.get("kind") == "Service" and d.get("name")]
    for d in docs:
        if d.get("image"):
            hosts = [s["name"] for s in named if s.get("selects") and s["selects"] == d.get("label")] or [d.get("name", "")]
            out += [{"name": h, "line": d.get("line", d["image_line"]), "build": "", "build_line": 0, "image": d["image"], "image_line": d["image_line"], "ports": sorted(set(d.get("ports", []))), "env": d.get("env", [])[:200]} for h in hosts if h]
        routes += [r for r in d.get("routes", []) if r.get("host")]
    return out[:200], [{"prefix": r["prefix"], "line": r["line"], "url": {"host": r["host"], "port": 0, "path": ""}} for r in routes[:200]]


def pipeline(text: str) -> tuple[list[str], list[list]]:
    """(images that a pipeline publishes, repositories that it uses as ``[owner/name, line]``)."""
    images = [m[1] for m in re.finditer(r"\bdocker\s+(?:buildx\s+)?build\b[^\n]{0,400}?\s(?:-t|--tag)[ =]\s*(\S+)", text)]
    images += re.findall(r"\bdocker\s+push\s+(\S+)", text) + re.findall(r"(?m)^[ \t]*(?:tags|images):\s*([\w.\-/:]+/[\w.\-/:]+)", text)
    uses = [[m[1].lower(), text.count("\n", 0, m.start(1)) + 1] for m in re.finditer(r"(?m)^[ \t]*(?:- +)?(?:uses|repository):\s*[\"']?([\w.\-]+/[\w.\-]+)(?=[/@\s\"']|$)", text)]
    return sorted({n for x in images[:200] if (n := image_name(x))}), uses[:200]


def submodules(text: str) -> list[list]:
    return [[s, text.count("\n", 0, m.start()) + 1] for m in re.finditer(r"(?m)^[ \t]*url[ \t]*=[ \t]*(\S+)", text) if (s := slug(m[1]))][:200]


# ---- proxies ----------------------------------------------------------------------------------------
def _block(text: str, start: int, most: int = 1500) -> str:
    """From an opening bracket to the one that closes it."""
    depth = 0
    for i in range(start, min(len(text), start + most)):
        depth += (text[i] in "{([") - (text[i] in "})]")
        if depth == 0:
            return text[start:i + 1]
    return text[start:start + most]


def _target(text: str) -> dict:
    """Where a proxy sends requests: an address, or the expression that holds it."""
    if url := address(text):
        return {"url": url}
    m = re.match(r"\s*[\"'`]?(?:\$\{)?([\w$.]+)", text)
    return {"expr": m[1]} if m and not m[1].isdecimal() else {}


def proxies(path: str, text: str) -> list[dict]:
    """``{"prefix", "line", "url" or "expr", "to"}``: requests below ``prefix`` go to another program. ``to`` replaces the prefix when that is written."""
    text, out = text[:MAX_TEXT], []
    if "proxy" not in text.lower() and "rewrites" not in text and "Path=" not in text:
        return out

    def add(prefix: str, at: int, target: dict, to: str | None = None) -> None:
        prefix = re.sub(r"[*^$].*$|/:\w+\*?$|/\(\.\*\).*$", "", prefix).rstrip("/")
        if target and len(out) < 200:
            out.append({"prefix": prefix, "line": text.count("\n", 0, at) + 1, "to": to} | target)

    base = posixpath.basename(path)
    if base.endswith((".conf", ".conf.template")) or base == "nginx":
        text = re.sub(r"(?m)^[ \t]*#.*$", "", text)
        upstream = {m[1]: address(f"http://{m[2]}") for m in re.finditer(r"\bupstream\s+([\w.\-]+)\s*\{[^}]{0,1000}?\bserver\s+([\w.\-:]+)", text)}
        for m in re.finditer(r"\blocation\s+(?:=\s*|~\*?\s*|\^~\s*)?(\S+)\s*\{", text):
            if p := re.search(r"(?m)(?:^|[;{])[ \t]*proxy_pass\s+(https?://([\w.\-]+)[^;]*);", _block(text, m.end() - 1)):
                url = address(p[1])
                named = upstream.get(p[2])
                if url and named:
                    url = named | {"path": url["path"]}
                add(m[1], m.start(), {"url": url | {"path": ""}} if url else {}, (url["path"] or "/") if url and re.search(r"://[^/]+/", p[1]) else None)
    elif base.endswith((".yml", ".yaml", ".properties")):
        uri: dict | None = None
        for i, ln in enumerate(text.splitlines(), 1):
            if m := re.search(r"\buri\s*[:=]\s*(\S+)", ln):
                uri = address(re.sub(r"^lb://", "http://", m[1]))
            elif (m := re.search(r"\bPath=(/[^,\s\"']*)", ln)) and uri:
                out.append({"prefix": re.sub(r"[*{].*$", "", m[1]).rstrip("/"), "line": i, "to": None, "url": uri})
    else:
        if base == "package.json":
            d = _json(text).get("proxy")
            if isinstance(d, str) and (url := address(d)):
                add("", text.find('"proxy"'), {"url": url})
            return out
        for m in re.finditer(r"\.use\(\s*[\"'`](/[^\"'`]*)[\"'`]\s*,[^;]{0,200}?\b(?:createProxyMiddleware|proxy|httpProxy|legacyCreateProxyMiddleware)\(", text):
            whole = _block(text, m.end() - 1)
            t = re.search(r"\btarget\s*:\s*([^,\n}]+)", whole)
            change = re.search(r"pathRewrite\s*:\s*\{\s*[\"'`]\^?([^\"'`]*)[\"'`]\s*:\s*[\"'`]([^\"'`]*)[\"'`]", whole)
            add(m[1], m.start(), _target(t[1] if t else whole[1:]), change[2] or "/" if change else None)
        if re.search(r"\bproxy\s*:\s*\{", text):  # Vite, webpack
            m = re.search(r"\bproxy\s*:\s*\{", text)
            whole, at = _block(text, m.end() - 1, 6000), m.end() - 1
            for e in re.finditer(r"[\"'`](\^?/[^\"'`]*)[\"'`]\s*:\s*(\{|[^,\n]+)", whole):
                if e[2] == "{":
                    inner = _block(whole, e.end() - 1)
                    t = re.search(r"\btarget\s*:\s*([^,\n}]+)", inner)
                    change = re.search(r"replace\(\s*/\^?\\?/?([\w\-]*)/?\s*,\s*[\"'`]([^\"'`]*)[\"'`]", inner)
                    add(e[1].lstrip("^"), at + e.start(), _target(t[1]) if t else {}, change[2] or "/" if change else None)
                elif "://" in e[2] or "env" in e[2]:
                    add(e[1].lstrip("^"), at + e.start(), _target(e[2]))
        for m in re.finditer(r"\bsource\s*:\s*[\"'`](/[^\"'`]*)[\"'`]\s*,\s*destination\s*:\s*([\"'`][^\"'`]*[\"'`])", text):  # Next.js
            url = address(m[2])
            expr = re.match(r"[\"'`]\$\{([\w$.]+)[^}]*\}(/[^\"'`:]*)?", m[2])
            if url:
                to = re.sub(r"/:\w+\*?.*$", "", url["path"])
                add(m[1], m.start(), {"url": url | {"path": ""}}, to or "/")
            elif expr:
                add(m[1], m.start(), {"expr": expr[1]}, (expr[2] or "/").rstrip("/") or "/")
    return out


def listens(text: str, language: str) -> list[int]:
    """Ports that a program or an image opens."""
    if language == "dockerfile":
        found = re.findall(r"(?mi)^[ \t]*EXPOSE[ \t]+(\d{2,5})", text) + re.findall(r"--port[ =\",]+(\d{2,5})", text)
    else:
        found = re.findall(r"\.listen\(\s*(?:\{\s*port:\s*)?(?:process\.env\.\w+\s*(?:\|\||\?\?)\s*)?(\d{2,5})\b", text) + re.findall(r"\b(?:run|serve)\([^)\n]{0,200}?\bport\s*=\s*(\d{2,5})", text) + re.findall(r"ListenAndServe\(\s*\"[^\"]*:(\d{2,5})\"", text)
        found += re.findall(r"\bserver\.port\s*=\s*(\d{2,5})", text)
    return [int(p) for p in found]


__all__ = ["LOCAL", "MADE_DATABASE", "MAX_TEXT", "address", "compose", "database", "image_name", "is_manifest", "kubernetes", "line_with", "listens", "manifest", "masked", "norm", "pipeline", "proxies", "slug", "submodules"]
