"""Repository-, folder- and file-level understanding, computed from the linked graph."""

from __future__ import annotations

import json
import logging
import posixpath
import re
import sys
import tomllib
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import lru_cache

from .explain import sentence, symbol_summary, words
from .frameworks import external_service
from .languages import BY_ID
from .lifecycle import lifecycles
from .linking import LinkedRepo, is_test_path
from .model import FUNCTION_KINDS, ParsedFile
from .units import find_units

log = logging.getLogger("repoclew.overview")
CODE_GROUPS = {"Web", "Backend", "Systems", "Mobile", "Scripting", "Data"}
# package name, or the start of one -> framework
FRAMEWORKS = {"laravel/framework": "Laravel", "symfony/framework-bundle": "Symfony", "org.springframework.boot": "Spring Boot", "org.springframework": "Spring", "microsoft.net.sdk.web": "ASP.NET Core", "microsoft.aspnetcore": "ASP.NET Core",
              "microsoft.entityframeworkcore": "Entity Framework", "fastapi": "FastAPI", "flask": "Flask", "django": "Django", "express": "Express", "fastify": "Fastify", "koa": "Koa", "react": "React", "next": "Next.js", "vue": "Vue",
              "svelte": "Svelte", "@angular/core": "Angular", "@nestjs/core": "NestJS", "sqlalchemy": "SQLAlchemy", "prisma": "Prisma", "@prisma/client": "Prisma",
              "typeorm": "TypeORM", "mongoose": "Mongoose", "pytest": "pytest", "jest": "Jest", "vitest": "Vitest", "phpunit/phpunit": "PHPUnit", "org.junit.jupiter": "JUnit", "torch": "PyTorch", "tensorflow": "TensorFlow",
              "numpy": "NumPy", "pandas": "pandas", "sklearn": "scikit-learn", "scikit-learn": "scikit-learn", "click": "Click", "typer": "Typer", "pydantic": "Pydantic", "celery": "Celery",
              "electron": "Electron", "react-native": "React Native", "github.com/gin-gonic/gin": "Gin", "github.com/labstack/echo": "Echo", "github.com/gofiber/fiber": "Fiber", "gorm.io/gorm": "GORM", "tokio": "Tokio",
              "axum": "Axum", "actix-web": "Actix", "actix_web": "Actix", "rails": "Rails", "sinatra": "Sinatra", "jekyll": "Jekyll", "tailwindcss": "Tailwind CSS", "zustand": "Zustand",
              "@tanstack/react-query": "TanStack Query", "graphql": "GraphQL", "werkzeug": "Werkzeug", "jinja2": "Jinja", "vite": "Vite",
              "nuxt": "Nuxt", "@sveltejs/kit": "SvelteKit", "@remix-run/react": "Remix", "astro": "Astro", "hono": "Hono", "@trpc/server": "tRPC", "apollo-server": "GraphQL", "@apollo/server": "GraphQL", "sequelize": "Sequelize", "drizzle-orm": "Drizzle",
              "bullmq": "BullMQ", "socket.io": "Socket.IO", "@tauri-apps/api": "Tauri", "tauri": "Tauri", "phoenix": "Phoenix", "phoenix_live_view": "Phoenix", "ecto": "Ecto", "ecto_sql": "Ecto", "phoenix_ecto": "Ecto", "androidx.compose": "Jetpack Compose", "androidx.room": "Room"}
TEST_TOOLS = {"pytest", "Jest", "Vitest", "PHPUnit", "JUnit"}
MANIFESTS = {"package.json", "composer.json", "requirements.txt", "pyproject.toml", "Cargo.toml", "go.mod", "Gemfile", "pom.xml", "build.gradle", "build.gradle.kts", "mix.exs"}
SECONDARY = re.compile(r"(^|/)(examples?|samples?|docs?|docs_src|documentation|demos?|tutorials?|bench(es|marks?|suite)?|fuzz|playgrounds?)(/|$)", re.I)
_FOLDERS = [("Infrastructure", re.compile(r"^(infra\w*|deploy\w*|docker|k8s|kubernetes|helm|terraform|\.github|\.circleci|\.devcontainer|scripts?|ci|config|configs|tools?|build|gradle)$", re.I)),
            ("API", re.compile(r"^(routes?|routers?|controllers?|api|apis|handlers?|endpoints?|resolvers?|graphql|rest)$", re.I)),
            ("Data", re.compile(r"^(models?|entity|entities|db|database|migrations?|schemas?|repositor(y|ies)|dao|prisma|persistence|storage)$", re.I)),
            ("Interface", re.compile(r"^(components?|pages?|views?|ui|web|client|frontend|screens?|templates|public|static|widgets|layouts?|_layouts|_includes|_sass|assets|styles|css)$", re.I)),
            ("Logic", re.compile(r"^(services?|domain|core|use_?cases?|lib|logic|engine|business|internal|pkg|crates)$", re.I))]
_FILES = [("API", re.compile(r"(^|[_.\-])(routes?|router|controller|endpoints?|urls)\.\w+$|Controller\.\w+$", re.I)), ("Data", re.compile(r"(^|[_.\-])(models?|entities|database|db|schema|repository|migrations?)\.\w+$|(Repository|Dao|Entity)\.\w+$")),
          ("Infrastructure", re.compile(r"^(Dockerfile|Makefile|.*\.tf)$"))]
ASIDE = {"Tests", "Documentation", "Supporting"}  # not part of the program itself
ORDER = {"Interface": 0, "API": 1, "Feature": 1, "Logic": 2, "Data": 3}  # a layer may use those with a higher number


@lru_cache(maxsize=1 << 16)
def is_secondary(path: str) -> bool:
    """Examples, documentation and benchmarks: worth showing, but after the program itself."""
    head = path.split("src/main/", 1)[0] if "src/main/" in path else path  # below src/main, "samples" is part of a package name
    return bool(SECONDARY.search(head))


def plural(n: int, word: str) -> str:
    irregular = {"class": "classes", "dependency": "dependencies", "entry": "entries"}
    return f"{n:,} {word if n == 1 else irregular.get(word, word + 's')}"


_NOTICE = re.compile(r"^\W*(disclaimer|note\b|warning|important|caution|attention|tip\b|see\b|please\b|check out|we('re| are| have)? (excited|happy|proud|pleased|thrilled|releas|announc)|announc|new[:!]|news\b|deprecat|sponsor|dual.?licen|licen[cs]ed|copyright|thanks|"
                     r"table of contents|this (repo\w*|project|branch|package) (is|has|was) (no longer|been|moved|deprecated|archived|under active))|\b(excited|pleased|happy|proud) to announce\b|\bis now available\b|\brelease announcement\b|\bannouncing\b", re.I)
_KIND = r"(?:\.js)?(?:\s+(?:framework|library|project|package|app|application|theme|tool|sample|server|engine|language|cli|\([^)]*\)))*"
_VERBS = r"(?:is|are|provides|lets|helps|allows|offers|implements|gives|makes)"


def _paragraphs(raw: str) -> list[tuple[int, str]]:
    """(line, text) of the prose in a README, without code, headings, lists, quotes, badges or HTML."""
    raw = raw[:30_000]  # the lead is near the top, and a hostile file must not make these expressions slow
    raw = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), raw, flags=re.S)
    raw = re.sub(r"</(?:p|div|h\d|li|td|tr|center)>|(?:<br\s*/?>\s*){2,}", lambda m: "\0" + "\n" * m[0].count("\n"), raw, flags=re.I)
    raw = re.sub(r"</?[a-zA-Z][^<>]*>", lambda m: "\n" * m[0].count("\n"), raw)
    out: list[tuple[int, str]] = []
    now: list[str] = []
    first, fenced = 1, False

    def close() -> None:
        lines = list(now)
        now.clear()
        at = first
        if len(lines) > 1 and re.fullmatch(r"\s*[=\-~*#]{3,}\s*", lines[0]) and len(lines) > 2:  # an overlined heading
            lines, at = lines[3:], at + 3
        elif len(lines) > 1 and re.fullmatch(r"\s*[=\-~]{3,}\s*", lines[1]):
            lines, at = lines[2:], at + 2
        while lines and (not lines[0].strip() or re.match(r"\s*#{1,6}\s", lines[0])):
            lines, at = lines[1:], at + 1
        p = "\n".join(lines).strip()
        if not p or re.match(r"(\||[-*+] |>|\d+[.)] |\.\. |\[[^\]]+\]:\s)", p) or re.fullmatch(r"[=\-\s*_]+", p):
            return
        p = p[:3000]
        p = re.sub(r"\[!\[.*?\]\s*[(\[].*?[)\]]\]\s*[(\[].*?[)\]]|!\[[^\]]*\]\s*[(\[][^)\]]*[)\]]", "", p, flags=re.S)
        p = re.sub(r"\[([^\]]+)\]\([^)]*\)|\[([^\]]+)\]\[[^\]]*\]|\[([^\]\n!][^\]]*)\]", lambda m: m[1] or m[2] or m[3], p)
        p = re.sub(r"`([^`<]+?)\s*<[^>`]+>`_+", r"\1", p)
        p = re.sub(r"``([^`]+)``", r"\1", p)
        p = re.sub(r"(\*\*|__|`)(\S(?:.*?\S)?)\1", r"\2", p, flags=re.S)
        p = re.sub(r"(?<![\w*])([*_])(\S(?:[^*_\n]*\S)?)\1(?![\w*])", r"\2", p)
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) > 30 and " " in p:
            out.append((at, p))

    for i, line in enumerate(raw.split("\n"), 1):
        if re.match(r"\s*(```|~~~)", line):
            close()
            fenced = not fenced
            continue
        if fenced:
            continue
        for k, part in enumerate(line.split("\0")):
            if k:
                close()
            if not part.strip():
                if now and not k:
                    close()
                continue
            if re.match(r"\s*#{1,6}\s", part):
                close()
                continue
            if not now:
                first = i
            now.append(part)
    close()
    return out


def _lead(raw: str, name: str = "") -> tuple[str, int]:
    """The paragraph that says what the project is, and its line."""
    paras = [(i, p) for i, p in _paragraphs(raw)[:60] if not _NOTICE.search(p[:160])]
    title = re.search(r"(?m)^\s*#\s+(.+)$|^(\w[^\n]*)\n[=\-]{3,}\s*$", "\n".join(raw.split("\n")[:20]))
    known = [words(x) for x in (name, re.sub(r"[!\[(].*", "", (title[1] or title[2]) if title else "")) if words(x)]
    called = "|".join(re.sub(r"\\?\s+", r"[\\s\\-_]*", re.escape(k)) for k in known)
    tests = [rf"^(?:the\s+)?(?:{called}){_KIND}\s+(?:is|are)\s+(?:a|an|the)\b", rf"^(?:the\s+)?(?:{called}){_KIND}\s+{_VERBS}\b"] if known else []
    tests += [r"^(?!This|It |There|Here)[A-Z][\w.\-]*(?: [A-Z][\w.\-]*){0,3} is (?:a|an|the)\b", r"^(?:This|It)(?:'s| is| (?:repository|project|package|library|app\w*) (?:is|contains|provides))\b"]
    for k, rx in enumerate(tests):
        hit = next(((i, p) for i, p in (paras if k < len(tests) - 2 else paras[:8]) if re.match(rx, p, re.I if k < len(tests) - 2 else 0)), None)
        if hit and not (k == len(tests) - 1 and hit != paras[0]):
            break
    else:
        hit = paras[0] if paras else None
    if hit is None:
        return "", 0
    text = hit[1]
    if text.endswith(":"):  # the sentence that introduces a list says nothing without it
        whole = re.split(r"(?<=[.!?])\s+", text)
        text = " ".join(whole[:-1]) if len(whole) > 1 else "" if len(text) < 60 else text.rstrip(":") + "."
    return (text if len(text) <= 600 else text[:600].rsplit(" ", 1)[0] + "…"), hit[0]


def readme_lead(raw: str, name: str = "") -> str:
    """First paragraph of a README that says what the project is, without badges, headings, notices or HTML."""
    return _lead(raw, name)[0]


def is_page(e) -> bool:  # noqa: ANN001
    """An address that shows a part of the interface, in the browser. It does not answer other programs."""
    return e.framework.endswith(" page")


def file_summary(path: str, pf: ParsedFile, endpoints: list | None = None) -> str:
    name = posixpath.basename(path)
    if pf.doc and pf.language not in ("markdown", "html", "json", "yaml") and not re.search(r"copyright|license|eslint|generated by", pf.doc[:200], re.I):
        first = re.split(r"(?<=[.!?])\s|\n\s*\n", pf.doc.strip())[0]
        if len(first) > 8:
            return sentence(re.sub(r"\s+", " ", first))[:240]
    if is_test_path(path) and pf.language in BY_ID and BY_ID[pf.language].group in CODE_GROUPS:
        n = sum(s.kind in FUNCTION_KINDS for s in pf.symbols)
        return f"Automated tests: {plural(n, 'function')}." if n else "Part of the automated tests."
    pages = [e for e in endpoints or () if is_page(e)]
    if pages and len(pages) == len(endpoints or ()):
        names = list(dict.fromkeys(e.path for e in pages))
        return f"Shows {'the page' if len(names) == 1 else 'the pages'} {', '.join(names[:3])}{' and more' if len(names) > 3 else ''}."
    if endpoints:
        endpoints = [e for e in endpoints if not is_page(e)]
        return f"Answers web requests: {', '.join(f'{e.method} {e.path}' + ('' if e.confidence >= 0.95 else ' (address not certain)') for e in endpoints[:3])}{' and more' if len(endpoints) > 3 else ''}."
    models = [s.name for s in pf.symbols if s.meta.get("model")]
    if models:
        return f"Defines stored data: {', '.join(models[:5])}{' and more' if len(models) > 5 else ''}."
    if name == "__init__.py" and not pf.symbols:
        return "Marks this folder as a Python package."
    known = {"package.json": "Names the JavaScript project, its commands and the libraries it needs.", "requirements.txt": "Lists the Python libraries the project needs.",
             "pyproject.toml": "Settings and dependencies of the Python project.", "Dockerfile": "Instructions for packing the program into a container.",
             "docker-compose.yml": "Describes the containers that run together.", "compose.yaml": "Describes the containers that run together.",
             "tsconfig.json": "Settings for the TypeScript compiler.", "go.mod": "Names the Go module and its dependencies.", "Cargo.toml": "Settings and dependencies of the Rust project.",
             "Makefile": "Named shortcuts for common commands.", "LICENSE": "The terms under which the code may be used.", ".gitignore": "Files that git should ignore.",
             "pom.xml": "Settings and dependencies of the Maven project.", ".env.example": "The environment settings the program expects."}
    if name in known:
        return known[name]
    if pf.language == "markdown":
        head = next((s.name for s in pf.symbols if s.kind == "heading"), "")
        return f"Documentation: {head}." if head else "Documentation."
    tops = [s for s in pf.symbols if s.parent is None and s.kind not in ("variable", "key", "heading", "selector", "element", "impl")]
    main = next((s for s in tops if s.exported), tops[0] if tops else None)
    if main:
        text, how = symbol_summary(main, pf.language)
        if len(tops) == 1 and text:
            return text
        kinds = Counter("function" if s.kind in FUNCTION_KINDS else "type" for s in tops)
        parts = [plural(n, k) for k, n in kinds.most_common()]
        return f"Defines {' and '.join(parts)}: {', '.join(s.name for s in tops[:4])}{' and more' if len(tops) > 4 else ''}."
    if pf.language == "css":
        return f"Styles for {plural(sum(s.kind == 'selector' for s in pf.symbols), 'selector')}."
    if pf.language in ("json", "yaml", "toml", "env", "ini", "xml"):
        return "Configuration values."
    if pf.language == "html":
        return "A web page."
    return ""


def layer_of(path: str, has_endpoints: bool = False, has_models: bool = False, language: str = "") -> str:
    """The layer of one file. What the code does counts before names, and the closest folder before distant ones."""
    if is_test_path(path):
        return "Tests"
    if path.lower().endswith((".md", ".rst")) or re.search(r"(^|/)(docs?|documentation)(/|$)", path, re.I):
        return "Documentation"
    if is_secondary(path):
        return "Supporting"  # examples, benchmarks, fuzzing
    code_file = language not in BY_ID or BY_ID[language].group in CODE_GROUPS
    if code_file and has_endpoints:
        return "API"
    if code_file and has_models:
        return "Data"
    folder, _, base = path.rpartition("/")
    if code_file and (hit := next((n for n, rx in _FILES if rx.search(base)), None)):
        return hit
    for part in reversed(folder.split("/")):
        if hit := next((n for n, rx in _FOLDERS if rx.search(part)), None):
            return hit
    if not code_file or base in ("Dockerfile", "Makefile"):
        return "Infrastructure"
    return "Other"


def file_role(path: str, pf: ParsedFile) -> str:
    """What a file is for: test, documentation, generated, configuration, infrastructure or program."""
    if pf.aside:
        return "copied or generated"
    if is_test_path(path):
        return "test"
    layer = layer_of(path, language=pf.language)
    if layer == "Documentation" or pf.language == "markdown":
        return "documentation"
    kinds = {w["kind"] for w in pf.wires}
    if kinds & {"service", "starts", "deploys"} or pf.language in ("dockerfile", "terraform", "hcl") or posixpath.basename(path) == "Makefile" or re.search(r"(^|/)(\.github|\.circleci|k8s|kubernetes|helm|terraform|ansible)/", path):
        return "infrastructure"
    if pf.language in ("json", "yaml", "toml", "ini", "env", "xml") or re.search(r"(^|/)(settings|config|conf)(\.\w+$|/)|\.config\.[cm]?[jt]s$", path):
        return "configuration"
    return "program" if pf.symbols or pf.language in BY_ID and BY_ID[pf.language].group in CODE_GROUPS else "other"


def _running_parts(files: dict[str, ParsedFile], linked: LinkedRepo, units: list[dict]) -> list[dict]:
    """Findings about how the parts run together and how strongly they hold on to each other. Each names its evidence."""
    out = []

    def note(kind: str, title: str, text: str, certainty: str, evidence: list[tuple[str, int]]) -> None:
        out.append({"kind": kind, "title": title, "text": text, "certainty": certainty, "evidence": _proof(evidence)})

    served = [u for u in units if u["kind"] == "service"]
    if len(served) >= 2:
        talk = [(u, d) for u in served for d in u["depends_on"] if {"requests", "publishes"} & set(d["how"])]
        note("pattern", "Several services", f"{len(served)} services are built from their own folders: {', '.join(u['service'] for u in served[:6])}." + (f" {plural(len(talk), 'connection')} between them by request or message {'was' if len(talk) == 1 else 'were'} found." if talk else " No request or message from one to another was found in the code."),
             "verified", [(u["started_in"]["path"], u["started_in"]["line"]) for u in served] + [(d["path"], d["line"]) for _, d in talk])
    brokers = [(name, own) for name, x in linked.external.items() if x["category"] in ("messaging", "queue") and (own := [p for p in x["files"] if p in files and not is_test_path(p) and not is_secondary(p)])]
    images = [(p, w) for p, pf in files.items() for w in pf.wires if w["kind"] == "service" and re.search(r"\b(kafka|rabbitmq|nats|activemq|redpanda|pulsar|mosquitto)\b", w["image"])]
    if brokers or images:
        names = list(dict.fromkeys([n for n, _ in brokers] + [w["image"].split(":")[0].rsplit("/", 1)[-1] for _, w in images]))
        note("pattern", "Work handed over by messages", f"{', '.join(names[:4])} {'carry' if len(names) > 1 else 'carries'} messages or tasks between parts of the program, so a sender does not wait for the receiver.", "verified", [(p, _import_line(files, p)) for _, ps in brokers for p in ps[:3]] + [(p, w["line"]) for p, w in images])
    # files that many others hold on to, and that hold on to many themselves
    into, away = defaultdict(set), defaultdict(set)
    for e in linked.edges:
        if e.dst_file and e.dst_file != e.src_file and e.kind != "tests" and not is_test_path(e.src_file) and not is_secondary(e.src_file) and e.src_file in files and e.dst_file in files:
            into[e.dst_file].add(e.src_file)
            away[e.src_file].add(e.dst_file)
    busy = sorted((p for p in into if len(into[p]) >= 8 and len(away[p]) >= 8), key=lambda p: -min(len(into[p]), len(away[p])))
    for p in busy[:3]:
        note("coupling", f"{posixpath.basename(p)} is tied to many files", f"{p} is used by {len(into[p])} files and uses {len(away[p])} itself. A change here can reach far, and changes elsewhere reach it.", "verified", [(p, 1)])
    return out


def _import_line(files: dict[str, ParsedFile], path: str) -> int:
    return next((i.line for i in files[path].imports if (svc := external_service(i.module)) and svc[1] in ("messaging", "queue")), 1)


def module_layer(paths: list[str], files: dict[str, ParsedFile], with_endpoints: set[str], with_models: set[str], with_pages: set[str] = frozenset()) -> str:
    """The layer of a folder: decided by its own code, not by tests or settings that happen to be next to it."""
    first = [p for p in paths if not is_test_path(p)]
    if not first:
        return "Tests"
    first = [p for p in first if not is_secondary(p)] or first
    group = {p: BY_ID[files[p].language].group if files[p].language in BY_ID else "" for p in first}
    program = [p for p in first if group[p] in CODE_GROUPS - {"Scripting"}] or [p for p in first if group[p] in CODE_GROUPS] or first
    eps, mds = [p for p in program if p in with_endpoints], [p for p in program if p in with_models]
    if eps and mds and not set(eps) & set(mds) and not is_secondary(program[0]) and len(program) > 2:
        return "Feature"  # requests, rules and data of one subject together
    votes = Counter("Interface" if p in with_pages and p not in with_endpoints else layer_of(p, p in with_endpoints, p in with_models, files[p].language) for p in program)
    if len(votes) > 1:
        votes.pop("Other", None) if votes["Other"] * 2 <= len(program) else None
    layer = votes.most_common(1)[0][0]
    if layer == "Other" and any(s.kind in FUNCTION_KINDS for p in program for s in files[p].symbols):
        return "Logic"
    return layer


def group_modules(paths: list[str], limit: int = 28) -> dict[str, str]:
    """Map each file to a module (a folder). Folders are merged upward until the count is readable.

    Tests, examples and documentation are merged first: they must not use up the places of the program itself.
    """
    mod = {p: posixpath.dirname(p) for p in paths}
    if len(set(mod.values())) > limit:
        for p, m in mod.items():
            parts = m.split("/")
            mod[p] = next((head for head in ("/".join(parts[:n]) for n in range(1, len(parts) + 1)) if m and (is_test_path(f"{head}/x") or is_secondary(f"{head}/x"))), m)
    while len(groups := Counter(mod.values())) > limit:
        depth = max(m.count("/") + bool(m) for m in groups)
        if depth <= 1:
            break
        deepest = sorted((m for m in groups if m.count("/") + 1 == depth), key=lambda m: (groups[m], m))
        kept = set(groups) - set(deepest) | {posixpath.dirname(m) for m in deepest}
        if len(kept) < 8:  # a complete level would leave too little to see: only its smallest folders go
            deepest = deepest[:len(groups) - limit + 1]
        merged = set(deepest)
        for p, m in mod.items():
            if m in merged:
                mod[p] = posixpath.dirname(m)
    return mod


def _optional(what: str, work: Callable[[], list]) -> list:
    """An extra reading of the whole repository. A fault in it costs this part and never the import."""
    try:
        return work()
    except Exception:
        log.exception("The %s could not be worked out", what)
        return []


def build_overview(name: str, files: dict[str, ParsedFile], lines: dict[str, int], linked: LinkedRepo, texts: dict[str, str]) -> dict:
    lang_lines: Counter = Counter()
    everything, files = files, {p: pf for p, pf in files.items() if not pf.aside}  # code of other projects is not what this one consists of
    for p, pf in files.items():
        if pf.language in BY_ID and BY_ID[pf.language].group in CODE_GROUPS:
            lang_lines[pf.language] += lines.get(p, 0)
    total = sum(lang_lines.values()) or 1
    languages = [{"id": n, "name": BY_ID[n].name, "lines": c, "share": round(c / total, 4)} for n, c in lang_lines.most_common(12) if c]
    by_file = defaultdict(list)
    for e in linked.endpoints:
        by_file[e.file].append(e)
    models = [(p, s) for p, pf in files.items() for s in pf.symbols if s.meta.get("model") and not is_test_path(p)]
    model_files = {p for p, _ in models}
    code_paths = [p for p, pf in files.items() if pf.language in BY_ID and BY_ID[pf.language].group in CODE_GROUPS | {"Configuration"} and (pf.symbols or pf.calls)]
    mod_of = group_modules(code_paths)
    deps: Counter = Counter()
    for e in linked.edges:
        a, b = mod_of.get(e.src_file), mod_of.get(e.dst_file or "")
        if a is not None and b is not None and a != b and e.kind in ("imports", "requests"):
            deps[(a, b, e.kind)] += 1
    grouped = defaultdict(list)
    for p, m in mod_of.items():
        grouped[m].append(p)
    modules = []
    for m, ps in sorted(grouped.items()):
        ps.sort(key=lambda p: (bool(is_test_path(p)), -linked.importance.get(p, 0)))
        eps, mds = sum(not is_page(e) for p in ps if not is_test_path(p) for e in by_file[p]), sum(p in model_files for p in ps)
        layer = module_layer(ps, files, {p for p in ps if any(not is_page(e) for e in by_file[p])}, model_files, {p for p in ps if by_file[p]})
        lead = files[ps[0]]
        text = ""
        init = next((files[p] for p in ps if posixpath.basename(p) in ("__init__.py", "mod.rs", "doc.go", "index.ts") and files[p].doc), None)
        if init:
            text = file_summary("", init)
        if not text:
            best = file_summary(ps[0], lead, by_file[ps[0]])
            text = best if len(ps) == 1 else f"{plural(len(ps), 'file')}. Most connected: {posixpath.basename(ps[0])}" + (f", which {best[0].lower() + best[1:]}" if best and best.split(' ')[0] in ("Defines", "Answers") else ".")
        modules.append({"path": m, "name": m or "(top level)", "files": len(ps), "lines": sum(lines.get(p, 0) for p in ps), "layer": layer, "endpoints": eps,
                        "models": mds, "summary": text, "key_files": ps[:5]})
    key_files = [{"path": p, "score": s, "summary": file_summary(p, files[p], by_file[p])} for p, s in
                 sorted(linked.importance.items(), key=lambda kv: (is_secondary(kv[0]), -kv[1])) if p in files and not is_test_path(p)][:12]
    readmes = sorted((p for p in texts if posixpath.basename(p).lower().startswith("readme")), key=lambda p: p.count("/"))
    lead_text, lead_line = _lead(texts[readmes[0]], name) if readmes else ("", 0)
    packages = linked.packages
    first_party = {i.module.removeprefix("node:") for p, pf in files.items() if not is_test_path(p) and not is_secondary(p) for i in pf.imports}
    heads = {re.split(r"[./:]", m)[0] for m in first_party}

    def used(n: str) -> bool:
        """Imported by the program itself, and not only by its tests or examples."""
        return n in first_party or n in heads or any(m.startswith(n) for m in first_party)

    found, itself = find_frameworks(files, texts, set(packages))
    funcs = sum(s.kind in FUNCTION_KINDS for pf in files.values() for s in pf.symbols)
    types = sum(s.kind not in FUNCTION_KINDS | {"variable", "key", "heading", "selector", "element", "stage", "section", "block", "impl", "namespace", "module"} for pf in files.values() for s in pf.symbols)
    shape, verb = [], "It contains"
    # A web framework builds application objects as its product; that is not where a program starts.
    entries = sorted((e for e in linked.entry_points if not (itself and e.kind == "server" and not is_secondary(e.file))), key=lambda e: is_secondary(e.file))
    kinds = {e.kind for e in entries if not is_secondary(e.file)}
    shown = [e for e in linked.endpoints if not is_test_path(e.file)]
    pages, shown = [e for e in shown if is_page(e)], [e for e in shown if not is_page(e)]
    own = [e for e in shown if not is_secondary(e.file)]
    pages = {e.path for e in pages if not is_secondary(e.file)}
    if "interface" in kinds or pages or any("(" not in e.path and e.framework == "Next.js" for e in own):
        shape.append("a browser interface" + (f" with {plural(len(pages), 'page')}" if pages else ""))
    if own:
        shape.append(f"a web API with {plural(len({(e.method, e.path) for e in own}), 'endpoint')}")
    kept = [(p, s) for p, s in models if not is_secondary(p)]
    kept = [(p, s) for p, s in kept if s.kind != "table"] or kept  # tables in SQL usually mirror the models in code
    stored = len({s.meta.get("table") or s.name for _, s in kept})
    if kept:
        shape.append(f"{plural(stored, 'stored data type')}")
    packaged = any(p in texts or p in files for p in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "composer.json"))
    if not shape and ("program" in kinds or "script" in kinds and not packaged):  # a published library often has a script as well
        verb = "It is"
        shape.append("a program you run directly")
    if not shape:
        verb = "It is" if funcs else "It holds"
        shape.append("a library that other code imports" if funcs else "configuration or documentation")
    langs = [x["name"] for x in languages if x["share"] > 0.08][:3]
    built = f"{verb} {' and '.join([', '.join(shape[:-1]), shape[-1]] if len(shape) > 1 else shape)}" + (f", written mainly in {' and '.join(langs)}" if langs else "") + (f", using {', '.join(found[:5])}" if found else "") + "."
    units = find_units(files, lines, linked, texts, declared)
    observations = _optional("observations", lambda: _running_parts(files, linked, units) + observe(files, linked, mod_of, {m["path"]: m["layer"] for m in modules}, texts, entries))
    return {
        "name": name, "about": lead_text, "about_source": readmes[0] if lead_text else "", "about_line": lead_line or 1, "observations": observations, "lifecycle": _optional("lifecycle", lambda: lifecycles(files, linked, entries)), "units": units, "roles": dict(Counter(file_role(p, pf) for p, pf in everything.items()).most_common()), "structure": built, "languages": languages,
        "frameworks": found[:14], "modules": modules, "module_links": [{"source": a, "target": b, "kind": k, "count": c} for (a, b, k), c in deps.most_common(120)],
        "key_files": key_files, "entry_points": [{"file": e.file, "line": files[e.file].symbols[e.symbol[1]].start_line if e.symbol else e.line, "kind": e.kind, "why": e.why,
                                                   "symbol": files[e.file].symbols[e.symbol[1]].name if e.symbol else ""} for e in entries],
        "external": [{"name": k, **v} for k, v in linked.external.items()], "packages": [{"name": n, "count": c} for n, c in sorted(packages.most_common(200), key=lambda x: not used(x[0])) if not _built_in(n, {x["id"] for x in languages}) and n.lower() != name.lower()][:40],
        "unresolved_requests": linked.unresolved_requests[:40],
        "counts": {"files": len(everything), "lines": sum(lines.values()), "functions": funcs, "types": types, "endpoints": len(shown), "example_endpoints": len(shown) - len(own), "pages": len(pages), "models": stored,
                   "relationships": len(linked.edges), "tests": sum(bool(is_test_path(p)) for p in files), "parse_errors": sum(pf.has_errors for pf in files.values())},
        "title_words": words(name),
    }


_NODE = set("assert async_hooks buffer child_process cluster console crypto dns events fs http http2 https module net os path perf_hooks process querystring readline stream string_decoder test timers tls tty url util v8 vm worker_threads zlib".split())


def _built_in(package: str, languages: set[str]) -> bool:
    """Part of the language itself rather than a package that has to be installed."""
    head = re.split(r"[./:]", package.removeprefix("node:"))[0]
    return ("python" in languages and head in sys.stdlib_module_names or bool(languages & {"javascript", "typescript", "jsx", "tsx"}) and (package.startswith("node:") or head in _NODE)
            or "go" in languages and "." not in package.split("/")[0] or "rust" in languages and head in ("std", "core", "alloc", "crate", "self", "super") or head in ("java", "javax") and bool(languages & {"java", "kotlin"}) or head == "System" and "csharp" in languages)


# ---- dependencies ------------------------------------------------------------------
def _toml(raw: str) -> dict:
    try:
        return tomllib.loads(raw)
    except (tomllib.TOMLDecodeError, RecursionError):
        return {}


def _json(raw: str) -> dict:
    try:
        val = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return val if isinstance(val, dict) else {}


def _keys(*tables: object) -> list[str]:
    return [str(k) for t in tables if isinstance(t, dict) for k in t]


def _requirement(line: object) -> str:
    m = re.match(r"\s*([A-Za-z0-9][\w.\-]*)", line) if isinstance(line, str) else None
    return m[1] if m else ""


def declared(path: str, raw: str) -> tuple[list[str], str]:
    """(packages a manifest really depends on, the name it gives itself). Keywords and descriptions do not count."""
    base = posixpath.basename(path)
    if base == "package.json":
        d = _json(raw)
        return _keys(d.get("dependencies"), d.get("devDependencies"), d.get("peerDependencies"), d.get("optionalDependencies")), str(d.get("name") or "")
    if base == "composer.json":
        d = _json(raw)
        return _keys(d.get("require"), d.get("require-dev")), str(d.get("name") or "")
    if base == "pyproject.toml":
        d = _toml(raw)
        project, poetry = d.get("project") or {}, (d.get("tool") or {}).get("poetry") or {}
        listed = [*(project.get("dependencies") or []), *(x for v in (project.get("optional-dependencies") or {}).values() for x in v), *(x for v in (d.get("dependency-groups") or {}).values() for x in v)]
        return [x for x in map(_requirement, listed) if x] + _keys(poetry.get("dependencies"), *((g or {}).get("dependencies") for g in (poetry.get("group") or {}).values())), str(project.get("name") or poetry.get("name") or "")
    if base == "Cargo.toml":
        d = _toml(raw)
        tables = [d, *(d.get("target") or {}).values(), d.get("workspace") or {}]
        return _keys(*(t.get(k) for t in tables if isinstance(t, dict) for k in ("dependencies", "dev-dependencies", "build-dependencies"))), str((d.get("package") or {}).get("name") or "")
    if base == "go.mod":
        m = re.search(r"(?m)^module\s+(\S+)", raw)
        return [x[1] for x in re.finditer(r"(?m)^\s*(?:require\s+)?([\w.\-]+\.[\w\-]+/\S+)\s+v\S+(?!.*//\s*indirect)", raw)], m[1] if m else ""
    if base == "Gemfile":
        return re.findall(r"(?m)^\s*gem\s+[\"']([^\"']+)", raw), ""
    if base == "pom.xml":
        body = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
        return [x for m in re.finditer(r"<(?:dependency|parent|plugin)>(.*?)</(?:dependency|parent|plugin)>", body, re.S) if (g := re.search(r"<groupId>\s*([^<\s]+)", m[1])) for x in [g[1]]], ""
    if base.startswith("build.gradle"):
        return [x[1] for x in re.finditer(r"[\"']([\w.\-]+\.[\w.\-]+)(?::[\w.\-]+)?(?::[^\"']*)?[\"']", re.sub(r"(?m)^\s*//.*$", "", raw))], ""
    if base.endswith(".csproj"):
        return re.findall(r"<PackageReference\s+[^>]*Include=\"([^\"]+)", raw) + re.findall(r"<(?:Project|FrameworkReference)\s+[^>]*(?:Sdk|Include)=\"([^\"]+)", raw), ""
    if base == "mix.exs":
        return re.findall(r"(?m)^\s*\[?\s*\{:(\w+),", raw), ""
    if base == "requirements.txt":
        return [x for ln in raw.splitlines() if not ln.lstrip().startswith(("#", "-")) and (x := _requirement(ln))], ""
    return [], ""


def _from_outline(path: str, pf: ParsedFile) -> list[str]:
    """Dependencies of a manifest whose text was not kept, from its parsed outline."""
    base = posixpath.basename(path)
    if base == "composer.json":
        return [s.name for s in pf.symbols if s.parent is not None and pf.symbols[s.parent].name in ("require", "require-dev")]
    if base == "build.gradle.kts":
        return [c.arg0.split(":")[0] for c in pf.calls if "." in c.arg0]
    return []


def find_frameworks(files: dict[str, ParsedFile], texts: dict[str, str], external: set[str]) -> tuple[list[str], bool]:
    """Frameworks the program depends on: from manifests and from imports of its own code, never from examples.

    Also says whether the repository is itself one of these frameworks.
    """
    names: set[str] = set()
    selves: set[str] = set()
    tools: set[str] = set()
    for p, pf in files.items():
        if is_secondary(p):
            continue
        test, base = bool(is_test_path(p)), posixpath.basename(p)
        if base in MANIFESTS or base.endswith(".csproj"):
            deps, own = declared(p, texts[p]) if p in texts else (_from_outline(p, pf), "")
            if not test:
                names |= {d.lower() for d in deps}
                selves |= {own.lower()} - {""}
        for imp in pf.imports:
            root = imp.module.lstrip(".").lower()
            if root and not imp.module.startswith("."):
                (tools if test else names).update({root} if any(root == e.lower() or root.startswith(e.lower()) for e in ({imp.module.split(".")[0], imp.module.split("/")[0], imp.module} & external)) else ())
    fits = lambda key, have: any(n == key or n.startswith((key + ".", key + "/", key + "-spring", key + ":")) for n in have)  # noqa: E731
    found = [v for k, v in FRAMEWORKS.items() if not fits(k, selves) and (fits(k, names) or v in TEST_TOOLS and fits(k, tools))]
    if "Spring Boot" in found and "Spring" in found:
        found.remove("Spring")
    found = list(dict.fromkeys(found))
    return sorted(found, key=lambda v: v in TEST_TOOLS), any(fits(k, selves) for k in FRAMEWORKS)


# ---- observations -------------------------------------------------------------------
def _proof(items: list[tuple[str, int]], limit: int = 6) -> list[dict]:
    return [{"path": p, "line": max(1, n)} for p, n in dict.fromkeys(items)][:limit]


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Groups of folders that can each reach the others (Tarjan, without recursion)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out = []
    for root in sorted(graph):
        if root in index:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        while work:
            v, rest = work[-1]
            w = next(rest, None)
            if w is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    group = []
                    while True:
                        x = stack.pop()
                        on.discard(x)
                        group.append(x)
                        if x == v:
                            break
                    if len(group) > 1:
                        out.append(sorted(group))
            elif w not in index:
                index[w] = low[w] = len(index)
                stack.append(w)
                on.add(w)
                work.append((w, iter(sorted(graph.get(w, ())))))
            elif w in on:
                low[v] = min(low[v], index[w])
    return sorted(out, key=lambda g: (-len(g), g))


def observe(files: dict[str, ParsedFile], linked: LinkedRepo, mod_of: dict[str, str], layers: dict[str, str], texts: dict[str, str], entries: list) -> list[dict]:
    """What the structure suggests about the architecture. Each statement names the files it rests on."""
    out: list[dict] = []

    def note(kind: str, title: str, text: str, certainty: str, evidence: list[tuple[str, int]]) -> None:
        if evidence:
            out.append({"kind": kind, "title": title, "text": text, "certainty": certainty, "evidence": _proof(evidence)})

    label = lambda m: m or "(top level)"  # noqa: E731
    first = {p for p in files if not is_test_path(p) and not is_secondary(p)}
    links: dict[tuple[str, str], list] = defaultdict(list)
    for e in linked.edges:
        a, b = mod_of.get(e.src_file), mod_of.get(e.dst_file or "")
        if e.kind == "imports" and a is not None and b is not None and a != b and e.src_file in first and e.dst_file in first:
            links[(a, b)].append(e)

    # layers
    ranked = {m: ORDER[x] for m, x in layers.items() if x in ORDER}
    down = [(k, es) for k, es in links.items() if k[0] in ranked and k[1] in ranked and ranked[k[0]] < ranked[k[1]]]
    up = [(k, es) for k, es in links.items() if k[0] in ranked and k[1] in ranked and ranked[k[0]] > ranked[k[1]]]
    n_down, n_up = sum(len(es) for _, es in down), sum(len(es) for _, es in up)
    used = [x for x in ("Interface", "API", "Feature", "Logic", "Data") if any(layers[m] == x for k, _ in down for m in k)]
    if len(used) >= 2 and n_down >= 2 and n_down >= 4 * n_up:
        note("layering", "Layered structure", f"Imports run in one direction, from {' to '.join(used)}{f', with {n_up} going the other way' if n_up else ''}. Layers are recognised by folder names and by what the code defines.", "inferred", [(es[0].src_file, es[0].line) for _, es in down])
        for (a, b), es in sorted(up, key=lambda x: -len(x[1]))[:5]:
            note("violation", f"{label(a)} depends on {label(b)}", f"{label(a)} is part of the {layers[a]} layer but imports from {label(b)}, which is part of the {layers[b]} layer above it.", "inferred", [(e.src_file, e.line) for e in es])

    # circles
    graph: dict[str, set[str]] = defaultdict(set)
    for a, b in links:
        graph[a].add(b)
        graph[b]  # noqa: B018 - every folder needs an entry
    for group in _cycles(graph)[:5]:
        inside = [(k, es) for k, es in links.items() if k[0] in group and k[1] in group]
        entered, left = {e.dst_file for _, es in inside for e in es}, {e.src_file for _, es in inside for e in es}  # files that the circle runs through say more than others beside them
        sure = all(any(e.confidence >= 0.95 for e in es) for _, es in inside)
        names = ", ".join(label(m) for m in group[:5]) + (f" and {len(group) - 5} more" if len(group) > 5 else "")
        note("cycle", "Folders that depend on each other", f"{names} import from each other, so none of them can be understood, tested or moved without the others.", "verified" if sure else "inferred", [(e.src_file, e.line) for e in (next((x for x in es if x.src_file in entered and x.dst_file in left), es[0]) for _, es in inside)])

    types = [(p, s) for p in sorted(first) for s in files[p].symbols if s.kind in ("class", "interface", "struct", "trait", "protocol", "record", "object")]
    # model, view, controller
    controllers = [(p, s.start_line) for p, s in types if s.name.endswith("Controller")] + [(p, 1) for p in sorted(first) if re.search(r"(^|/)controllers?/", p, re.I) and files[p].symbols]
    views = [(p, 1) for p in sorted(first) if re.search(r"(^|/)(views?|templates)/", p, re.I)]
    models = [(p, s.start_line) for p in sorted(first) for s in files[p].symbols if s.meta.get("model")] or [(p, 1) for p in sorted(first) if re.search(r"(^|/)(models?|entities)/", p, re.I) and files[p].symbols]
    if controllers and views and models:
        note("pattern", "Model, view, controller", "Requests arrive in controllers, stored data is described by models, and pages come from templates. The parts were recognised by their names and folders.", "inferred", [controllers[0], models[0], views[0], *controllers[1:3], *models[1:2]])
    # repositories
    repos = [(p, s.start_line) for p, s in types if re.search(r"(Repository|Repo|Dao|DAO)$", s.name) and s.name not in ("Repository", "Repo")]
    if len(repos) >= 2:
        note("pattern", "Repository pattern", f"{len(repos)} types named as repositories stand between the rules and the stored data.", "inferred", repos)
    # events
    fired, heard = [], []
    for p in sorted(first):
        for c in files[p].calls:
            if c.kind == "call" and c.receiver and c.name in ("emit", "publish", "dispatch", "dispatchEvent", "publishEvent", "send_robust"):
                fired.append((p, c.line))
            elif c.kind == "call" and c.receiver and (c.name in ("on", "subscribe", "addEventListener", "addListener", "once") and c.arg0 or c.name == "connect" and re.search(r"signal|_(save|delete|init|migrate)$", c.receiver)):
                heard.append((p, c.line))
        heard += [(p, s.start_line) for s in files[p].symbols if any(re.search(r"@(EventListener|KafkaListener|RabbitListener|receiver|Subscribe)\b", d) for d in s.meta.get("decorators", []))]
    if len(fired) >= 2 and len(heard) >= 2:
        note("pattern", "Events", f"Parts of the code announce events in {len(fired)} places and react to them in {len(heard)}, so what happens next is not always visible at the call.", "inferred", [*fired[:3], *heard[:3]])
    # several packages in one repository
    homes: dict[str, list[str]] = defaultdict(list)
    for p in sorted(first):
        if posixpath.basename(p) in ("package.json", "Cargo.toml", "go.mod", "pyproject.toml", "composer.json", "pom.xml") and "/" in p:
            homes[posixpath.dirname(p)].append(p)
    if len(homes) >= 3:
        root = [p for p in ("Cargo.toml", "package.json", "pnpm-workspace.yaml", "go.work", "pom.xml") if p in files and (p not in texts or re.search(r"\[workspace\]|\"workspaces\"|<modules>", texts[p]))]
        note("pattern", "Several packages in one repository", f"{len(homes)} folders have their own manifest, such as {', '.join(list(homes)[:3])}. Each can be built and versioned separately.", "verified", [(p, 1) for p in [*root, *(ps[0] for ps in homes.values())]])
    # interface and server
    asks = [e for e in linked.edges if e.kind == "requests" and e.src_file in first and e.dst_file in first]
    if asks:
        note("pattern", "Interface and server", f"The interface and the server are separate programs that talk over HTTP. {len(asks)} requests could be matched to an endpoint by method and address.", "inferred", [x for e in asks[:3] for x in ((e.src_file, e.line),)])
    # a library
    starts = [e for e in entries if e.file in first and e.kind in ("program", "server", "interface")]
    served = [e for e in linked.endpoints if e.file in first]
    public = [(p, s.start_line) for p in sorted(first, key=lambda p: -linked.importance.get(p, 0)) if files[p].language not in ("bash", "powershell") for s in files[p].symbols if s.exported and s.parent is None and s.kind in FUNCTION_KINDS | {"class", "interface", "struct", "trait"}]
    if not starts and not served and len(public) >= 3:
        note("pattern", "Library", "No program start and no web address was found, and the code offers public functions or types, so it is meant to be used by other programs.", "inferred", public)
    return out
