"""Configuration: which file states a setting, which code reads it, and what containers and pipelines start.

``finish`` notes facts in ``ParsedFile.wires`` while one file is parsed:

| ``kind`` | Other keys |
| --- | --- |
| ``env`` | ``name`` of an environment variable that code reads |
| ``setting`` | ``name`` of a Django setting that code reads |
| ``property`` | ``name`` of a Spring property that code reads, ``whole`` when a class takes everything below it |
| ``keys`` | ``keys``: dotted name -> line, for application.yml and application.properties |
| ``gives`` | ``names``: environment variable -> line, set by Compose, a Dockerfile or a manifest |
| ``service`` | a Compose service: ``name``, ``build``, ``dockerfile``, ``image``, ``ports``, ``needs``, ``command`` |
| ``starts`` | ``command`` of a Dockerfile or of a job in a pipeline, ``of``: which one |
| ``deploys`` | ``image`` that a Kubernetes manifest runs, ``name`` |

``link_settings`` turns them into ``configures`` relationships.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from typing import TYPE_CHECKING

from . import config_links
from .model import Edge, ParsedFile

if TYPE_CHECKING:
    from .linking import Linker

_N = r"([A-Za-z_][A-Za-z0-9_]*)"
_READS = {
    "python": rf"\bos\.(?:environ(?:\.get\(|\.setdefault\(|\.pop\(|\[)|getenv\()\s*[\"']{_N}[\"']|\benviron(?:\.get\(|\[)\s*[\"']{_N}[\"']",
    "js": rf"\bprocess\.env\.{_N}|\bprocess\.env\[\s*[\"'`]{_N}[\"'`]\s*\]|\bimport\.meta\.env\.{_N}|\bDeno\.env\.get\(\s*[\"']{_N}",
    "java": rf"\bSystem\.getenv\(\s*\"{_N}\"", "kotlin": rf"\bSystem\.getenv\(\s*\"{_N}\"", "scala": rf"\bsys\.env(?:\.get)?\(\s*\"{_N}\"",
    "go": rf"\bos\.(?:Getenv|LookupEnv)\(\s*\"{_N}\"", "rust": rf"\benv::var(?:_os)?\(\s*\"{_N}\"|\b(?:option_)?env!\(\s*\"{_N}\"",
    "ruby": rf"\bENV(?:\.fetch\(|\[)\s*[\"']{_N}[\"']", "php": rf"\b(?:env|getenv)\(\s*[\"']{_N}[\"']|\$_ENV\[\s*[\"']{_N}[\"']",
    "csharp": rf"\bGetEnvironmentVariable\(\s*\"{_N}\"", "c": rf"\bgetenv\(\s*\"{_N}\"", "cpp": rf"\bgetenv\(\s*\"{_N}\"",
}
READS = {k: re.compile(v) for k, v in _READS.items()} | dict.fromkeys(("javascript", "jsx", "typescript", "tsx"), re.compile(_READS["js"]))
_SPREAD = re.compile(r"\{([^{}]{1,600})\}\s*=\s*process\.env\b")
_COMMENT = re.compile(r"\s*(?:#|//|\*|/\*|--)")
_SPRING = {"spring", "server", "app", "application", "management", "logging", "quarkus", "micronaut", "datasource"}
_SKIPPED = {"NODE_ENV", "PATH", "HOME", "USER", "PWD", "SHELL", "TERM", "LANG", "TMPDIR", "CI"}
MAX_KEYS = 400


def yaml_items(text: str) -> list[tuple[tuple[str, ...], str, int]]:
    """(keys from the top, value, line) of every entry of a block-style YAML file. Items of a list have the key "-"."""
    out, stack = [], []  # stack: (indent, key)
    skip = -1  # indent of a multi-line text that is being passed over
    for line, raw in enumerate(text.splitlines()[:20_000], 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if skip >= 0:
            if indent > skip:
                if out and len(out[-1][1]) < 4000:
                    out[-1] = (out[-1][0], out[-1][1] + raw.strip() + "\n", out[-1][2])
                continue
            skip = -1
        rest = raw.strip()
        if rest in ("---", "..."):
            stack = []
            out.append((("---",), "", line))
            continue
        while rest.startswith("- ") or rest == "-":
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, "-"))
            rest = rest[1:].lstrip()
            indent = len(raw) - len(rest) if rest else indent + 1
        m = re.match(r"^[\"']?([\w./\-$ ]+?)[\"']?\s*:(?:\s+(.*))?$", rest)
        if m and not rest.startswith(("{", "[")):
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, m[1]))
            value = (m[2] or "").strip()
            if value[:1] in ("|", ">"):
                skip, value = indent, ""
        elif rest and stack:  # a value alone at the top, such as a line of a template, belongs to nothing
            value = rest
        else:
            continue
        value = value if value[:1] in ("'", '"', "[", "{") else re.sub(r"\s+#.*$", "", value)
        out.append((tuple(k for _, k in stack), value.strip("\"'"), line))
    return out


def finish(out: ParsedFile, src: bytes, decoded: str) -> None:
    lang = out.language
    if rx := READS.get(lang):
        _code(out, rx, decoded)
    elif lang == "yaml":
        head = {m[1] for m in re.finditer(r"^([\w-]+):", decoded, re.M)}
        text = src[:400_000].decode("utf-8", "replace")
        if "services" in head and re.search(r"^\s+(?:image|build)\s*:", decoded, re.M):
            _compose(out, yaml_items(text))
        elif "jobs" in head and re.search(r"^\s+(?:- )?(?:run|uses|script)\s*:", decoded, re.M):
            _pipeline(out, yaml_items(text))
        elif {"kind", "apiVersion"} <= head:
            _manifest(out, yaml_items(text))
        elif head & _SPRING:
            keys = {".".join(path): line for path, value, line in yaml_items(text) if value and "-" not in path}
            out.wires.append({"kind": "keys", "line": 1, "keys": dict(list(keys.items())[:MAX_KEYS])})
    elif lang == "json" and len(src) < 100_000 and re.search(r"^\s*\"(?:ConnectionStrings|Logging|AllowedHosts|Serilog|Kestrel|AppSettings)\"\s*:", decoded, re.M):
        out.wires.append({"kind": "keys", "line": 1, "keys": dict(list(_json_keys(src.decode("utf-8", "replace")).items())[:MAX_KEYS])})
    elif lang == "dockerfile":
        _dockerfile(out, src[:200_000].decode("utf-8", "replace"))


def properties(out: ParsedFile, text: str) -> None:
    """Keys of an INI or .properties file, and what application.properties of a Spring project gives."""
    config_links.ini(out, text)
    keys = {m[1]: text.count("\n", 0, m.start()) + 1 for m in re.finditer(r"^([\w-]+(?:\.[\w-]+)+)\s*[=:]", text[:200_000], re.M)}
    if any(key.split(".")[0] in _SPRING for key in keys):
        out.wires.append({"kind": "keys", "line": 1, "keys": dict(list(keys.items())[:MAX_KEYS])})


def _code(out: ParsedFile, rx: re.Pattern, decoded: str) -> None:
    note = lambda kind, line, name, **more: out.wires.append({"kind": kind, "line": line, "name": name} | more)  # noqa: E731
    django = out.language == "python" and any(i.module == "django.conf" for i in out.imports)
    if out.language == "csharp":
        _dotnet(out, decoded, note)
    looks = any(x in decoded for x in ("env", "ENV", "Environment", "BaseSettings", "@Value", "@ConfigurationProperties", "getProperty"))
    if not looks and not django:
        return
    seen = set()
    bare = any(i.module == "os" and "environ" in i.names for i in out.imports)  # in a web framework, environ is the request
    for i, ln in enumerate(decoded.split("\n"), 1):
        if _COMMENT.match(ln):
            continue
        for m in rx.finditer(ln) if "env" in ln or "ENV" in ln or "Environment" in ln else ():
            name = next(g for g in m.groups() if g)
            if name not in _SKIPPED and not re.match(r"[\"'\])\s]*=(?!=)", ln[m.end():]) and (m[0][:7] != "environ" or bare):  # setting it is not reading it
                note("env", i, name)
        if django:
            for m in re.finditer(r"\bsettings\.([A-Z][A-Z0-9_]+)\b", ln):
                if (m[1], i) not in seen:
                    seen.add((m[1], i))
                    note("setting", i, m[1])
        if out.language in ("java", "kotlin"):
            for m in re.finditer(r"@Value\(\s*\"\\?[$#]\{([\w.\-]+)|\bgetProperty\(\s*\"([\w.\-]+)\"", ln):
                note("property", i, m[1] or m[2])
            if m := re.search(r"@ConfigurationProperties\(\s*(?:(?:prefix|value)\s*=\s*)?\"([\w.\-]+)\"", ln):
                note("property", i, m[1], whole=True)
    for m in _SPREAD.finditer(decoded) if rx is READS["javascript"] else ():
        for name in re.findall(r"(?:^|,)\s*([A-Z][A-Z0-9_]+)", m[1]):
            note("env", decoded.count("\n", 0, m.start()) + 1, name)
    for s in out.symbols if out.language == "python" else ():
        if s.kind == "class" and any(b.split(".")[-1] == "BaseSettings" for b in s.bases):
            body = decoded.split("\n")[s.start_line: s.end_line]
            prefix = re.search(r"\benv_prefix\s*=\s*[\"'](\w*)", "\n".join(body))
            for at, ln in enumerate(body, s.start_line + 1):
                if m := re.match(r"(?: {4}|\t)([a-z]\w*)\s*:\s*\S", ln):
                    note("env", at, ((prefix[1] if prefix else "") + m[1]).upper(), field=True)


_DOTNET = re.compile(r"(?:\b\w*[cC]onfig(?:uration)?)\s*(?:\[\s*\"([\w:.\-]+)\"\s*\]|\.(?:GetValue(?:<[^>]*>)?|GetRequiredSection|GetSection)\(\s*\"([\w:.\-]+)\"|\.GetConnectionString\(\s*\"([\w:.\-]+)\")")


def _dotnet(out: ParsedFile, decoded: str, note) -> None:  # noqa: ANN001
    """``Configuration["Mail:Host"]``, ``Configure<MailOptions>(…GetSection("Mail"))``."""
    for i, ln in enumerate(decoded.split("\n"), 1):
        if "onfig" not in ln or _COMMENT.match(ln):
            continue
        bound = re.search(r"\b(?:Configure|AddOptions|Get|Bind)<\s*(\w+)\s*>", ln)
        for m in _DOTNET.finditer(ln):
            name = m[1] or m[2] or f"ConnectionStrings:{m[3]}"
            if bound and "GetSection" in m[0]:
                note("property", i, name, whole=True, into=bound[1])
            else:
                note("property", i, name, whole="GetSection" in m[0] or "GetRequiredSection" in m[0])


def _json_keys(text: str) -> dict[str, int]:
    """Dotted names of the settings in a JSON file and their lines."""
    out, stack = {}, []
    for i, ln in enumerate(text.splitlines()[:5000], 1):
        for m in re.finditer(r"\"((?:\\.|[^\"\\])*)\"\s*:\s*(\{)?|\"(?:\\.|[^\"\\])*\"|([{}])", ln):
            if m[1] is not None:
                out.setdefault(".".join([*filter(None, stack), m[1]]), i)
                if m[2]:
                    stack.append(m[1])
            elif m[3] == "{":
                stack.append("")
            elif m[3] == "}" and stack:
                stack.pop()
    return out


def _list(value: str) -> list[str]:
    return [x.strip().strip("\"'") for x in value.strip("[]").split(",") if x.strip()] if value.startswith("[") else []


def _compose(out: ParsedFile, items: list) -> None:
    services: dict[str, dict] = {}
    gives: dict[str, int] = {}
    for path, value, line in items:
        if path[0] != "services" or len(path) < 2:
            continue
        s = services.setdefault(path[1], {"kind": "service", "line": line, "name": path[1], "build": "", "dockerfile": "", "image": "", "ports": [], "needs": [], "command": ""})
        what = path[2] if len(path) > 2 else ""
        if what in ("image", "command", "entrypoint") and value:
            s["image" if what == "image" else "command"] = " ".join(_list(value)) or value
        elif what == "build":
            key = path[3] if len(path) > 3 else "context"
            if key in ("context", "dockerfile") and value:
                s["build" if key == "context" else "dockerfile"] = value
        elif what == "ports" and value and len(path) in (3, 4):
            s["ports"] += _list(value) or [value]
        elif what in ("depends_on", "links"):
            s["needs"] += _list(value) or ([path[3]] if len(path) == 4 and path[3] != "-" else [value.split(":")[0]] if len(path) == 4 and value else [])
        elif what == "environment" and len(path) >= 4:
            name = re.match(r"[A-Za-z_]\w*", path[3] if path[3] != "-" else value)
            if name:
                gives.setdefault(name[0], line)
    if services:
        out.wires += list(services.values())[:200]
        _gives(out, gives)


def _gives(out: ParsedFile, names: dict[str, int]) -> None:
    if names:
        out.wires.append({"kind": "gives", "line": min(names.values()), "names": dict(list(names.items())[:MAX_KEYS])})


def _pipeline(out: ParsedFile, items: list) -> None:
    folder = ""
    for path, value, line in items:
        if path[0] == "jobs" and len(path) > 2 and value:
            if path[-1] == "working-directory":
                folder = value
            elif path[-1] in ("run", "script") or path[-2:] == ("script", "-"):
                out.wires.append({"kind": "starts", "line": line, "command": value[:3000], "of": f"job {path[1]}", "folder": folder if path[-1] == "run" else ""})


def _manifest(out: ParsedFile, items: list) -> None:
    kind = name = ""
    gives: dict[str, int] = {}
    for path, value, line in items:
        if path == ("---",):
            kind = name = ""
        elif path == ("kind",):
            kind = value
        elif path == ("metadata", "name"):
            name = value
        elif path[-1] == "image" and "containers" in path and value:
            out.wires.append({"kind": "deploys", "line": line, "image": value, "name": f"{kind} {name}".strip()})
        elif path[-1] == "name" and len(path) > 2 and path[-3] == "env" and re.fullmatch(r"[A-Z]\w*", value):
            gives.setdefault(value, line)
    _gives(out, gives)


def _dockerfile(out: ParsedFile, text: str) -> None:
    gives: dict[str, int] = {}
    joined, start = "", 1
    for i, raw in enumerate(text.splitlines(), 1):
        if not joined:
            start = i
        joined += raw.rstrip().removesuffix("\\") + " "
        if raw.rstrip().endswith("\\"):
            continue
        ln, joined = joined.strip(), ""
        if m := re.match(r"(?i)(CMD|ENTRYPOINT)\s+(.*)", ln):
            out.wires.append({"kind": "starts", "line": start, "command": " ".join(_list(m[2])) or m[2], "of": m[1].upper(), "folder": ""})
        elif m := re.match(r"(?i)ENV\s+(.*)", ln):
            for name in re.findall(r"([A-Za-z_]\w*)=", m[1]) or re.findall(r"^([A-Za-z_]\w*)\s", m[1]):
                gives.setdefault(name, start)
    _gives(out, gives)


# -- connecting ---------------------------------------------------------------------------------
def link_settings(k: Linker) -> None:
    _Settings(k).run()


class _Settings:
    def __init__(self, k: Linker):
        self.k = k
        self.wires: dict[str, list[tuple[str, dict]]] = defaultdict(list)
        for path, pf in k.files.items():
            for w in pf.wires:
                self.wires[w["kind"]].append((path, w))
        self.docker = {p for p in k.paths if re.match(r"(?:.*[./])?dockerfile(?:\.[\w.-]+)?$", posixpath.basename(p), re.I)}

    def _row(self, path: str, src: tuple[str, int] | None, to: str, dst: tuple[str, int] | None, line: int, conf: float, how: str, label: str) -> None:
        self.k.out.edges.append(Edge("configures", path, to, src, dst, line, conf, how, label[:300]))

    def _place(self, path: str, line: int) -> tuple[str, int] | None:
        """The function, or the class, that a line stands in."""
        k = self.k
        inner = k._around(path, line)
        if inner is not None:
            return path, inner
        symbols = k.files[path].symbols
        around = [i for i, s in enumerate(symbols) if s.start_line <= line <= s.end_line]
        return (path, max(around, key=lambda i: symbols[i].start_line)) if around else None

    def run(self) -> None:
        self._environment()
        self._django()
        self._properties()
        self._services()
        for path, w in self.wires["starts"]:
            self._starts(path, w)
        for path, w in self.wires["deploys"]:
            self._deploys(path, w)

    def _readers(self, kind: str) -> dict[str, list[tuple[str, dict, tuple[str, int] | None]]]:
        out: dict[str, list] = defaultdict(list)
        seen = set()
        for path, w in self.wires[kind]:
            at = self._place(path, w["line"])
            if (w["name"], path, at) not in seen:  # once for each function
                seen.add((w["name"], path, at))
                out[w["name"]].append((path, w, at))
        return out

    def _environment(self) -> None:
        stated: dict[str, list[tuple[str, tuple[str, int] | None, int, str]]] = defaultdict(list)
        readers = self._readers("env")
        for path, pf in self.k.files.items() if readers else ():
            if pf.language == "env":
                for i, s in enumerate(pf.symbols):
                    stated[s.name].append((path, (path, i), s.start_line, "named in this file"))
        for path, w in self.wires["gives"]:
            for name, line in w["names"].items():
                stated[name].append((path, None, line, "set here"))
        for name, places in readers.items():
            for path, w, at in places:
                sure = 0.8 if w.get("field") else 0.95
                found = [x for x in stated.get(name, ()) if self.k.same_program(x[0], path)][:4]
                for home, src, line, how in found:
                    self._row(home, src, path, at, line, sure, f"environment variable {how}, read in line {w['line']}", name)
                if not found and not w.get("field"):
                    self._row(path, None, path, at, w["line"], 0.95, "environment variable, not described in this repository", name)

    def _django(self) -> None:
        k, readers = self.k, self._readers("setting")
        homes = [p for p in k.code if k.files[p].language == "python" and re.search(r"(^|/)settings(/|\w*\.py$)|_settings\.py$", p) and not k._aside(p)[1]] if readers else []
        for name, places in readers.items():
            stated = [(p, k.top[p][name]) for p in homes if name in k.top[p] and k.files[p].symbols[k.top[p][name]].kind == "variable"]
            for ref in stated[:3]:
                for path, w, at in places:
                    self._row(ref[0], ref, path, at, k.sym(ref).start_line, 0.95 if len(stated) == 1 else 0.7, f"setting, read in line {w['line']}" + ("" if len(stated) == 1 else "; several files set it"), name)

    def _properties(self) -> None:
        readers = self._readers("property")
        keys = [(p, w["keys"]) for p, w in self.wires["keys"] if re.search(r"(^|/)(?:(application|bootstrap)[\w-]*\.(ya?ml|properties)|appsettings[\w.\-]*\.json)$", p)] if readers else []
        plain = lambda s: s.lower().replace("-", "").replace("_", "").replace(":", ".")  # noqa: E731
        for places in list(readers.values()):  # Configure<MailOptions>: whoever asks for IOptions<MailOptions> reads the section
            for path, w, _ in list(places):
                if not w.get("into"):
                    continue
                places[:] = [x for x in places if x[1] is not w]
                if hit := self.k._type_named(path, w["into"]):
                    places.append((hit[0][0], w, hit[0]))
                for p, pf in self.k.code.items():
                    if pf.language == "csharp":
                        places += [(p, w, (p, i)) for i, s in enumerate(pf.symbols) if s.kind in ("constructor", "method") and re.search(rf"\bIOptions(?:Snapshot|Monitor)?<\s*{re.escape(w['into'])}\s*>", s.signature)]
        for name, places in readers.items():
            for path, w, at in places:
                for home, known in keys:
                    line = next((n for key, n in known.items() if plain(key) == plain(name) or w.get("whole") and plain(key).startswith(plain(name) + ".")), None)
                    if line:
                        self._row(home, None, path, at, line, 0.95, f"property, read in line {w['line']}", name)

    # containers
    def _symbol(self, path: str, name: str, line: int) -> tuple[str, int] | None:
        return next(((path, i) for i, s in enumerate(self.k.files[path].symbols) if s.name == name and s.start_line == line), None)

    def _services(self) -> None:
        by_file: dict[str, dict[str, tuple]] = defaultdict(dict)
        for path, w in self.wires["service"]:
            by_file[path][w["name"]] = (w, self._symbol(path, w["name"], w["line"]))
        self.images: dict[str, str] = {}
        for path, services in by_file.items():
            folder = posixpath.dirname(path)
            for name, (w, src) in services.items():
                ports = f", ports {', '.join(w['ports'][:3])}" if w["ports"] else ""
                context = ""
                if w["build"] and "://" not in w["build"] and "$" not in w["build"]:
                    context = posixpath.normpath(posixpath.join(folder, w["build"]))
                    file = posixpath.normpath(posixpath.join(context, w["dockerfile"] or "Dockerfile"))
                    if file in self.k.paths:
                        self._row(path, src, file, None, w["line"], 1.0, f"service {name} is built from this file{ports}"[:80], "builds")
                        if w["image"]:
                            self.images[_image(w["image"])] = file
                for other in dict.fromkeys(w["needs"]):
                    if other in services and other != name:
                        self._row(path, src, path, services[other][1], w["line"], 1.0, f"service {name} starts after {other}", "needs")
                if w["command"] and context:
                    self._run(path, src, w["line"], w["command"], "" if context == "." else context, f"command of the service {name}")

    def _starts(self, path: str, w: dict) -> None:
        folder = posixpath.dirname(path) if path in self.docker else posixpath.normpath(w["folder"]).strip("./") if w["folder"] else ""
        self._run(path, None, w["line"], w["command"], folder, f"started by {w['of']}")

    def _run(self, path: str, src: tuple[str, int] | None, line: int, command: str, folder: str, how: str) -> None:
        for file, conf, label in self._files_of(command, folder):
            if file != path:
                self._row(path, src, file, None, line, conf, how[:80], label)

    def _files_of(self, command: str, folder: str) -> list[tuple[str, float, str]]:
        """Files of the repository that a command line names."""
        k, out = self.k, {}

        def find(tail: str) -> tuple[str, float] | None:
            tail = posixpath.normpath(tail.lstrip("/"))
            for base, conf in ((folder, 0.95), ("", 0.9)):
                if (p := posixpath.normpath(posixpath.join(base, tail))) in k.paths:
                    return p, conf
            hits = [p for p in k.by_base.get(posixpath.basename(tail), ()) if p.endswith("/" + tail) and p.startswith(f"{folder}/" if folder else "")]
            inside = re.sub(r"^(?:app|src|code|usr/src/app|srv|opt/\w+)/", "", tail)  # where a Dockerfile usually copies the project
            if not hits and inside != tail:
                return (got[0], min(got[1], 0.8)) if (got := find(inside)) else None
            return (hits[0], 0.8) if len(hits) == 1 else None

        for part in re.split(r"&&|\|\||[;\n|]", command)[:40]:
            words = [x.strip("\"'") for x in part.split()][:40]
            label = " ".join(words)[:120]
            for i, x in enumerate(words):
                hit = None
                if re.search(r"\w\.(?:py|js|mjs|cjs|ts|sh|rb|php|pl|ps1|jar|go)$", x) and "*" not in x and "://" not in x and "$" not in x:
                    hit = find(x)
                elif i and words[i - 1] == "-m" and re.fullmatch(r"[\w.]+", x):
                    hit = find(x.replace(".", "/") + ".py") or find(x.replace(".", "/") + "/__main__.py")
                elif m := re.fullmatch(r"([A-Za-z_][\w.]*):[A-Za-z_]\w*(?:\(\))?", x):  # uvicorn app.main:app
                    hit = find(m[1].replace(".", "/") + ".py") or find(m[1].replace(".", "/") + "/__init__.py")
                elif x in ("run", "start") and i and words[i - 1] in ("npm", "yarn", "pnpm", "bun") or x == "ci" and i and words[i - 1] == "npm":
                    hit = find("package.json") if posixpath.normpath(posixpath.join(folder, "package.json")) in k.paths else None
                elif x.startswith("./") and find(x):
                    hit = find(x)
                elif x == "make" and i == 0:
                    hit = find("Makefile")
                if hit:
                    out.setdefault(hit[0], (*hit, label))
        return list(out.values())[:8]

    def _deploys(self, path: str, w: dict) -> None:
        name = _image(w["image"])
        file = self.images.get(name)
        near = [p for p in self.docker if posixpath.basename(posixpath.dirname(p)) == name.rsplit("/", 1)[-1]]
        if file or len(near) == 1:
            self._row(path, None, file or near[0], None, w["line"], 0.8 if file else 0.7, f"{w['name']} runs an image that is {'built from this file in Compose' if file else 'named like this folder'}"[:80], w["image"])


def _image(raw: str) -> str:
    return re.sub(r"(?::[\w.\-]+)?(?:@sha256:\w+)?$", "", raw)


def link_tests(k: Linker) -> None:
    """``tests`` from a test to what it checks: what it calls itself first, then what it reaches through a request or a helper."""
    from .model import FUNCTION_KINDS
    out: dict[tuple, Edge] = {}
    calls: dict[tuple, list[Edge]] = defaultdict(list)
    rust = {p for p in k.code if k.files[p].language == "rust"}

    def beside(ref: tuple | None) -> bool:
        """Rust keeps tests in a module at the end of the file that they check."""
        return ref is not None and ref[1] is not None and ref[0] in rust and any(s.kind == "module" and s.name in ("test", "tests") for _, s in k._scopes(*ref))

    for e in k.out.edges:
        if e.dst_symbol and e.kind in ("calls", "requests", "renders") and (k._aside(e.src_file)[0] or beside(e.src_symbol)):
            calls[e.src_symbol or (e.src_file, None)].append(e)  # it("adds", () => add(1)) has no name of its own
    product = lambda ref: not k._aside(ref[0])[1] and not beside(ref) and k.files[ref[0]].symbols[ref[1]].kind not in ("variable", "key", "heading")  # noqa: E731

    def add(src: tuple, e: Edge, line: int, conf: float, how: str, label: str) -> None:
        old = out.get((src, e.dst_symbol))
        if not old or old.confidence < conf and old.label == label:
            out[(src, e.dst_symbol)] = Edge("tests", src[0], e.dst_file, src if src[1] is not None else None, e.dst_symbol, line, conf, how, label)

    for src, made in calls.items():
        s = k.files[src[0]].symbols[src[1]] if src[1] is not None else None
        if s and (s.kind not in FUNCTION_KINDS or not is_test(s) and src[0] not in rust) or not s and k.fam[src[0]] != "js":
            continue
        direct = [e for e in made if product(e.dst_symbol)]
        for e in sorted(direct, key=lambda e: (e.kind == "requests", -e.confidence))[:MANY_TESTED if s else 5 * MANY_TESTED]:
            through = e.kind == "requests"
            add(src, e, e.line, e.confidence, "the test sends it a request" if through else "the test renders it" if e.kind == "renders" else "the test calls it", "request" if through else "direct")
        for e in made:
            if not product(e.dst_symbol) and (k._aside(e.dst_file)[0] or beside(e.dst_symbol)):
                for f in [x for x in calls.get(e.dst_symbol, ()) if product(x.dst_symbol)][:4]:
                    if (src, f.dst_symbol) not in out:
                        add(src, f, e.line, min(e.confidence, f.confidence, 0.8), f"through the helper {k.files[e.dst_file].symbols[e.dst_symbol[1]].name}"[:80], "indirect")
    k.out.edges += out.values()


MANY_TESTED = 12
_TEST_NAME = re.compile(r"^(?:test|should|it[A-Z_]|spec|check|bench|example)|test$|(?:Test|Tests|Spec|Should\w*)$|_(?:test|spec)$", re.I)


def is_test(s) -> bool:  # noqa: ANN001
    return s.meta.get("callback") == "test" or bool(_TEST_NAME.search(s.name)) or any(re.search(r"@(?:\w+\.)*(?:Test|ParameterizedTest|Fact|Theory|TestMethod|RepeatedTest)\b|\[(?:Test|Fact|Theory|TestMethod|TestCase)\b|#\[(?:\w+::)*test\b", d) for d in s.meta.get("decorators", ()))
