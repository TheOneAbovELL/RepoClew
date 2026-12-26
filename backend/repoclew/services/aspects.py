"""Three ways to look at a repository that cut across its folders: who may do what, what is announced and picked up, and what it runs on.

All of it is read from the index. A route for which no check was found is listed as exactly that: a check can also stand in a
gateway, in a configuration or in code that is put together while the program runs.
"""

from __future__ import annotations

import posixpath
import re
import zlib
from collections import defaultdict

from sqlalchemy import or_, select

from ..intel.configuring import yaml_items
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import Endpoint, File, Relationship, Symbol
from ..storage import StorageError
from . import offers_text as T
from .behaviour import guards_of
from .graph import RepoGraph, how_sure, plain
from .offers import _COLUMNS, _stored
from .technologies import clean, many

MAX_ROUTES, MAX_FILES, MAX_NODES = 400, 400, 160
_PERMISSION = re.compile(r"(?i)permission|(?<![a-z])roles?(?![a-z])|require_?role|has_?role|admin|scopes?(?![a-z])|owner|owned|polic(y|ies)|authoriz|authoris|(?<![a-z])can_?[a-z]|abilit|staff|superuser|gate(?![a-z])")
_SIGNED_IN = re.compile(r"(?i)authenticat|(?<![a-z])auth(?!or)|login|log_in|sign(ed)?_?in|jwt|bearer|(?<![a-z])tokens?|session|current_?user|get_?user|user_required|require_?user|api_?key|passport|credential|protected?|identity|principal")
_NOT = re.compile(r"(?i)csrf|cors|rate|limit|logg|parser|static|compress|helmet|session_?maker|get_?session|db_?session|create_?session")
_WAYS = [("Signs people in or out", re.compile(r"(?i)^(log_?(in|out)|sign_?(in|out|on)|authenticate|do_?login|handle_?login|post_?login)")), ("Makes accounts", re.compile(r"(?i)^(register|sign_?up|create_?(user|account))")),
         ("Handles passwords", re.compile(r"(?i)(hash|verify|check|compare|reset|change|forgot)_?\w*password|password_?(hash|matches|reset)")), ("Makes or reads tokens and sessions", re.compile(r"(?i)(create|issue|make|sign|generate|refresh|verify|decode|parse|revoke|validate|start|end)_?\w*(token|jwt|session)(?!maker)")),
         ("Finds out who is asking", re.compile(r"(?i)^(get_?)?current_?(user|session|account)|^require_?(user|auth|login|sign)"))]


def kind_of_check(*words: str) -> str:
    """sign-in, permission, or empty when the words speak about something else, such as logging."""
    said = " ".join(w for w in words if w)
    name = words[0] if words else ""
    if _NOT.search(name):
        return ""
    return "permission" if _PERMISSION.search(name) else "sign-in" if _SIGNED_IN.search(name) else "permission" if _PERMISSION.search(said) else "sign-in" if _SIGNED_IN.search(said) and not _NOT.search(said) else ""


def _place(g: RepoGraph, s: Symbol) -> dict:
    return {"name": s.name, "path": g.file_by_id(s.file_id).path, "line": s.start_line, "symbol": g.ref(s), "text": plain(s.summary)[:240] if s.summary_source == "documentation" else ""}


def access(g: RepoGraph) -> dict:
    """The answer of ``GET /repositories/{id}/access``."""
    q = select(Endpoint).join(File, File.id == Endpoint.file_id).where(Endpoint.version_id == g.v.id, File.is_test.is_(False), Endpoint.framework.not_like("% page")).order_by(Endpoint.path, Endpoint.method, Endpoint.id)
    ends = [e for e in g.db.scalars(q.limit(3000)) if not is_secondary(g.file_by_id(e.file_id).path)]
    shown = ends[:MAX_ROUTES]
    g.load(e.symbol_id for e in shown)
    guards = {i: guards_of(g, g.symbol(i)) for i in {e.symbol_id for e in shown if e.symbol_id}}
    inside: dict[int, list[dict]] = defaultdict(list)
    step = {i: i for i in guards}  # function -> the handler that it works for
    for _ in range(2):
        rows = g.edges(Relationship.src_symbol_id.in_(list(step)[:900]), Relationship.kind == "calls", Relationship.dst_symbol_id.is_not(None), limit=8000)
        g.load(e.dst_symbol_id for e in rows)
        nxt: dict[int, int] = {}
        for e in rows:
            to, handler = g.symbol(e.dst_symbol_id), step[e.src_symbol_id]
            if to.kind not in FUNCTION_KINDS:
                continue
            if kind := kind_of_check(to.name):
                if len(inside[handler]) < 5 and not any(x["name"] == to.name for x in inside[handler]):
                    inside[handler].append({"name": to.name, "kind": kind, "path": g.file_by_id(e.src_file_id).path, "line": e.line, "symbol": g.ref(to), "certainty": "inferred", "how": "Called while the request is answered; what it decides is not known"})
            elif to.id not in step:
                nxt[to.id] = handler
        step = nxt
    routes, checks = [], {}
    for e in shown:
        found = []
        for x in guards.get(e.symbol_id, ()):
            if kind := kind_of_check(x["name"], x["text"], x["how"]):
                found.append({"name": x["name"], "kind": kind, "path": x["path"], "line": x["line"], "symbol": x["symbol"], "certainty": x["certainty"], "how": x["how"]})
        state = "checked" if found else "inside" if inside.get(e.symbol_id) else "none found"
        found = found or inside.get(e.symbol_id, [])
        for x in found:
            c = checks.setdefault((x["symbol"].get("id") or x["name"]), {k: x[k] for k in ("name", "kind", "path", "line", "symbol")} | {"text": plain(x["symbol"].get("summary") or "")[:240], "routes": 0, "before": 0})
            c["routes"] += 1
            c["before"] += state == "checked"
        routes.append({"method": e.method, "path": e.path, "at": {"path": g.file_by_id(e.file_id).path, "line": e.line}, "symbol": g.ref(g.symbol(e.symbol_id)) if e.symbol_id else {}, "certainty": how_sure(e.confidence), "note": e.doubt, "state": state, "checks": found})
    counts = {s: sum(r["state"] == s for r in routes) for s in ("checked", "inside", "none found")}
    limits = ["A check in a gateway, a server configuration or a condition inside a handler is not seen. “No check found” does not mean that a route is open to everyone."]
    if len(ends) > len(shown):
        limits.append(f"The first {len(shown)} of {many(len(ends), 'route')} are shown.")
    return {"routes": routes, "checks": sorted(checks.values(), key=lambda c: (-c["routes"], c["name"])), "ways": _ways(g), "counts": counts, "limits": limits}


def _ways(g: RepoGraph) -> list[dict]:
    """Functions whose names say that they deal with accounts, passwords, tokens and sessions."""
    likely = [Symbol.name.ilike(f"%{w}%") for w in ("login", "logout", "signin", "sign_in", "signout", "sign_out", "signup", "sign_up", "register", "authenticate", "password", "token", "jwt", "session", "current_user", "currentuser", "create_user", "createuser", "require")]
    q = select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == g.v.id, Symbol.kind.in_(FUNCTION_KINDS), File.is_test.is_(False), or_(*likely)).order_by(Symbol.file_id, Symbol.start_line).limit(2000)
    by: dict[str, list[dict]] = {}
    for s in g.db.scalars(q):
        what = next((w for w, rx in _WAYS if rx.search(s.name)), "")
        if what and not is_secondary(g.file_by_id(s.file_id).path) and len(by.setdefault(what, [])) < 12:
            by[what].append(_place(g, s))
    return [{"what": w, "places": by[w]} for w, _ in _WAYS if by.get(w)]


# ---- events ---------------------------------------------------------------------------------------------------
def events(g: RepoGraph) -> dict:
    """Events, queues and tasks with who sends and who handles them, as a drawing."""
    rows = [e for e in g.edges(Relationship.kind.in_(("publishes", "handles")), limit=3000) if not g.file_by_id(e.src_file_id).is_test and not is_secondary(g.file_by_id(e.src_file_id).path)]
    g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
    nodes: dict[str, dict] = {}
    edges: dict[tuple, dict] = {}
    sides: dict[str, set[str]] = defaultdict(set)

    def code(e: Relationship, sid: int | None) -> str:
        s = g.symbol(sid) if sid else None
        f = g.file_by_id(s.file_id if s else e.src_file_id)
        key = f"s:{sid}" if sid else f"f:{f.id}"
        nodes.setdefault(key, {"id": key, "label": s.name if s else posixpath.basename(f.path), "type": "function" if s else "file", "layer": "Logic", "detail": plain(s.summary) if s else "", "meta": f.path, "path": f.path, "line": s.start_line if s else 1, "end": s.end_line if s else 1, "symbol_id": sid})
        return key

    def draw(a: str, b: str, kind: str, e: Relationship) -> None:
        edges.setdefault((a, b, kind), {"source": a, "target": b, "label": "sends" if kind == "publishes" else "is picked up by", "kind": kind, "certainty": how_sure(e.confidence), "provenance": e.provenance})

    for e in rows:
        name = clean(e.label or (g.symbol(e.dst_symbol_id).name if e.dst_symbol_id else ""), 120)
        if not name:
            continue
        key = f"e:{name}"
        f = g.file_by_id(e.src_file_id)
        task = "queued" in e.provenance or "later" in e.provenance
        nodes.setdefault(key, {"id": key, "label": name, "type": "event", "layer": "API", "detail": "", "meta": "Task for a worker" if task else "Event or queue", "path": f.path, "line": e.line, "end": e.line, "symbol_id": None})
        if e.kind == "publishes":
            draw(code(e, e.src_symbol_id), key, "publishes", e)
            sides[key].add("sent")
            if e.dst_symbol_id:
                draw(key, code(e, e.dst_symbol_id), "handles", e)
                sides[key].add("handled")
        else:
            draw(key, code(e, e.src_symbol_id), "handles", e)
            sides[key].add("handled")
    for key, n in nodes.items():
        if key[:2] == "e:":
            n["detail"] = {frozenset(("sent",)): "It is sent here. Nothing in this repository was found that handles it.", frozenset(("handled",)): "It is handled here. Nothing in this repository was found that sends it."}.get(frozenset(sides[key]), "Sent and handled in this repository. The sender does not wait for the handler.")
    return {"nodes": list(nodes.values())[:MAX_NODES * 2], "edges": list(edges.values())}


# ---- what it runs on ----------------------------------------------------------------------------------------------
_SORT = {"service": "Container", "image": "Image", "workload": "Kubernetes", "resource": "Terraform", "module": "Terraform module", "job": "Pipeline job", "route": "Way in"}
_LAYER = {"service": "Logic", "image": "Shared", "workload": "Logic", "resource": "Infrastructure", "module": "Infrastructure", "job": "Tests", "route": "Interface", "code": "API"}
_STORES = re.compile(r"(?i)postgres|mysql|mariadb|mongo|redis|valkey|elasticsearch|opensearch|cassandra|minio|memcached|clickhouse|sqlite|db_instance|dynamodb|s3_bucket|storage|rds")


def infrastructure(g: RepoGraph) -> dict:
    """Containers, workloads, cloud resources and pipelines, with what starts, builds or needs what."""
    files = {f.path: f for f in g.db.execute(select(*_COLUMNS).where(File.version_id == g.v.id, File.language.in_(("yaml", "dockerfile", "terraform", "hcl")), File.is_test.is_(False)).order_by(File.path).limit(4000))}
    files = {p: f for p, f in files.items() if not is_secondary(p)}
    if len(files) > MAX_FILES:
        files = {p: files[p] for p in sorted(files, key=lambda p: (p.count("/"), p))[:MAX_FILES]}
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    named: dict[str, str] = {}  # folder of a Dockerfile, image or service name -> node
    waiting: list[tuple[str, str, str, int, str, str]] = []

    def node(key: str, sort: str, label: str, detail: str, path: str, line: int, meta: str = "") -> str:
        nodes.setdefault(key, {"id": key, "label": clean(label, 90), "type": sort, "layer": "Data" if _STORES.search(f"{label} {detail}") and sort in ("service", "workload", "resource") else _LAYER[sort], "detail": clean(detail, 300), "meta": meta or _SORT.get(sort, ""), "path": path, "line": line, "end": line, "symbol_id": None})
        return key

    def text(path: str) -> str:
        try:
            return g.source(files[path]).decode("utf-8", "replace")
        except (StorageError, zlib.error):
            return ""

    for path, pf in _stored(files):
        folder = posixpath.dirname(path)
        if pf.language == "dockerfile":
            starts = next((w["command"] for w in reversed(pf.wires) if w["kind"] == "starts"), "")
            base = next((ln.split()[1] for ln in reversed(text(path).splitlines()) if re.match(r"(?i)FROM\s+\S", ln)), "")
            key = node(f"image:{path}", "image", f"{posixpath.basename(folder) or g.repo.name} image" if posixpath.basename(path) == "Dockerfile" else posixpath.basename(path), "Built" + (f" on {base}" if base and "$" not in base else "") + (f". It starts with: {starts}" if starts else "."), path, 1)
            named.setdefault(f"build:{folder or '.'}:{posixpath.basename(path)}", key)
            named.setdefault(f"build:{folder or '.'}", key)
        for w in pf.wires if pf.language == "yaml" else ():
            if w["kind"] == "service":
                about = f"Runs the image {w['image']}" if w.get("image") else f"Built from {w['build']}" if w.get("build") else ""
                key = node(f"service:{path}:{w['name']}", "service", w["name"], ". ".join(x for x in (about, f"Reachable on {', '.join(map(str, w['ports'][:4]))}" if w.get("ports") else "") if x), path, w["line"], f"Container in {posixpath.basename(path)}")
                named[f"service:{path}:{w['name']}"] = key
                named.setdefault(f"host:{w['name']}", key)
                waiting += [(key, f"service:{path}:{n}", "starts after", w["line"], path, "references") for n in w.get("needs", ())]
                if w.get("build"):
                    home = posixpath.normpath(posixpath.join(folder, w["build"]))
                    waiting.append((key, f"build:{home}:{w['dockerfile']}" if w.get("dockerfile") else f"build:{home}", "is built from", w["line"], path, "configures"))
        if pf.language == "yaml" and (".github/workflows/" in path or path.endswith(".gitlab-ci.yml")):
            top = next((i for i, s in enumerate(pf.symbols) if s.name == "jobs" and s.parent is None), None)
            for i, s in enumerate(pf.symbols):
                if top is not None and s.parent == top:
                    does = [w["command"] for w in pf.wires if w["kind"] == "starts" and w["of"] == f"job {s.name}"]
                    named[f"job:{path}:{s.name}"] = node(f"job:{path}:{s.name}", "job", s.name, "Runs: " + "; ".join(does[:4]) if does else "", path, s.start_line, f"Pipeline {posixpath.basename(path)}")
                    del i
            for w in pf.wires:
                for row in w["rows"] if w["kind"] == "mentions" else ():
                    if row[0] == "job" and row[3] >= 0:
                        waiting.append((f"job:{path}:{pf.symbols[row[3]].name}", f"job:{path}:{row[1]}", "waits for", row[2], path, "references"))
        elif pf.language == "yaml" and any(s.name == "apiVersion" for s in pf.symbols):
            _kubernetes(text(path), path, node, named, waiting)
        if pf.language in ("terraform", "hcl"):
            blocks = {i: s for i, s in enumerate(pf.symbols) if s.kind == "block" and s.name.split(".")[0] in ("resource", "module", "data")}
            for s in blocks.values():
                sort, _, rest = s.name.partition(".")
                label, _, own = rest.partition(".")
                key = node(f"tf:{folder}:{s.name}", "module" if sort == "module" else "resource", label if sort == "module" else f"{label}.{own}", "Another folder of definitions that is used here" if sort == "module" else ("Looked up, not created" if sort == "data" else "Created and kept by Terraform"), path, s.start_line)
                named[key] = key
            for w in pf.wires:
                for row in w["rows"] if w["kind"] == "mentions" else ():
                    if row[0] == "tf" and row[3] in blocks:
                        waiting.append((f"tf:{folder}:{blocks[row[3]].name}", f"tf:{folder}:{row[1]}", "uses", row[2], path, "references"))
    images = {T.image_name(m): k for k, n in nodes.items() if n["type"] == "image" and (m := posixpath.basename(posixpath.dirname(n["path"])))}
    for a, b, how, line, path, kind in waiting:
        sure = True
        if b.startswith("image:") and b not in nodes:  # an image name against the folder of a Dockerfile
            b, sure = images.get(b[6:].rsplit("/", 1)[-1], ""), False
        to = named.get(b, b if b in nodes else "")
        if a in nodes and to and to != a and not any(x["source"] == a and x["target"] == to for x in edges):
            edges.append({"source": a, "target": to, "label": how, "kind": kind, "certainty": "verified" if sure else "inferred", "provenance": f"{posixpath.basename(path)}, line {line}"})
    _programs(g, nodes, edges)
    keep = dict(list(nodes.items())[:MAX_NODES])
    return {"nodes": list(keep.values()), "edges": [e for e in edges if e["source"] in keep and e["target"] in keep]}


def _kubernetes(raw: str, path: str, node, named: dict, waiting: list) -> None:  # noqa: ANN001
    docs, start = [], 1
    for part in re.split(r"(?m)^---.*$", raw):
        docs.append((start, part))
        start += part.count("\n")
    for start, part in docs:
        rows = [(tuple(p), str(v or ""), line) for p, v, line in yaml_items(part)]
        first = lambda *want, rows=rows: next(((v, line) for p, v, line in rows if tuple(x for x in p if x != "-") == want and v), ("", 1))  # noqa: E731
        kind, line = first("kind")
        name = first("metadata", "name")[0]
        if not kind or not name:
            continue
        at = start + line - 1
        if kind in ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod", "ReplicaSet"):
            images = [v for p, v, _ in rows if p[-1] == "image" and v]
            key = node(f"k8s:{kind}:{name}", "workload", name, f"{kind}" + (f" that runs {', '.join(images[:3])}" if images else ""), path, at, f"Kubernetes {kind}")
            named[key] = key
            labels = {f"{p[-1]}={v}" for p, v, _ in rows if len(p) > 2 and "template" in p and p[-2] == "labels"} or {f"app={name}"}
            for x in labels:
                named.setdefault(f"k8s-label:{x}", key)
            waiting += [(key, f"image:{T.image_name(i)}", "runs", at, path, "configures") for i in images]
            for what in {(p[-2], v) for p, v, _ in rows if len(p) > 1 and p[-1] == "name" and p[-2] in ("configMapRef", "secretRef", "configMapKeyRef", "secretKeyRef")}:
                waiting.append((key, f"k8s:{'ConfigMap' if 'config' in what[0] else 'Secret'}:{what[1]}", "reads", at, path, "configures"))
        elif kind == "Service":
            key = named[f"k8s-service:{name}"] = node(f"k8s:Service:{name}", "route", name, "Gives the pods behind it one address inside the cluster", path, at, "Kubernetes Service")
            waiting += [(key, f"k8s-label:{p[-1]}={v}", "leads to", at, path, "requests") for p, v, _ in rows if len(p) > 1 and p[-2] == "selector" and v][:1]
        elif kind == "Ingress":
            hosts = [v for p, v, _ in rows if p[-1] == "host" and v]
            key = node(f"k8s:Ingress:{name}", "route", name, f"Lets requests in{' for ' + ', '.join(hosts[:3]) if hosts else ''}", path, at, "Kubernetes Ingress")
            waiting += [(key, f"k8s-service:{v}", "leads to", at, path, "requests") for p, v, _ in rows if p[-1] == "name" and "service" in p or p[-1] == "serviceName"]
        elif kind in ("ConfigMap", "Secret", "PersistentVolumeClaim"):
            named[f"k8s:{kind}:{name}"] = node(f"k8s:{kind}:{name}", "resource", name, {"ConfigMap": "Settings for the workloads", "Secret": "Secret values for the workloads", "PersistentVolumeClaim": "Storage that stays when a pod ends"}[kind], path, at, f"Kubernetes {kind}")


def _programs(g: RepoGraph, nodes: dict[str, dict], edges: list[dict]) -> None:
    """The code that a container or a job starts."""
    paths = {n["path"] for n in nodes.values()}
    ids = dict(g.db.execute(select(File.id, File.path).where(File.version_id == g.v.id, File.path.in_(sorted(paths)[:900]))).all())
    for e in g.edges(Relationship.kind == "configures", Relationship.src_file_id.in_(ids), Relationship.provenance.like("started by%"), limit=200):
        if not e.dst_file_id:
            continue
        f, path = g.file_by_id(e.dst_file_id), ids[e.src_file_id]
        near = [n for n in nodes.values() if n["path"] == path and (n["type"] == "image" or n["line"] <= e.line)]
        if not near:
            continue
        a = max(near, key=lambda n: n["line"])["id"]
        key = f"code:{f.path}"
        nodes.setdefault(key, {"id": key, "label": posixpath.basename(f.path), "type": "code", "layer": "API", "detail": plain(f.summary)[:240], "meta": f.path, "path": f.path, "line": 1, "end": 1, "symbol_id": None})
        edges.append({"source": a, "target": key, "label": "starts", "kind": "calls", "certainty": how_sure(e.confidence), "provenance": e.provenance})


__all__ = ["access", "events", "infrastructure", "kind_of_check"]
