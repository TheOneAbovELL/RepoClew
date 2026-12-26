"""Summaries of a repository, a folder, a file or a function, each built from the level below it.

The static summary uses what the author wrote where there is something, and the
structure of the code otherwise. A provider may improve the wording. What it says
is kept only where it points at a fact that was already established, and the result
is stored for the version it describes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..intel import ENGINE_VERSION
from ..intel.explain import code, join, sentence
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import ASIDE, plural
from ..models import Explanation, File, Relationship, Symbol, User
from ..services import analysis_jobs
from ..services.graph import CONTAINER_KINDS, NotFound, RepoGraph
from . import prompts
from .addresses import plain_address
from .comprehension import STATIC_ENGINE, check_budget, record
from .kinds import wording
from .providers import AIUnavailable
from .routing import Route, route

LEVELS = ("repository", "module", "file", "symbol")
MAX_CHILDREN = 60


def _fact(text: str, path: str = "", line: int = 1) -> dict:
    return {"text": text, "path": path, "line": max(1, line)}


def _node(level: str, key: str, title: str, summary: str) -> dict:
    return {"level": level, "key": key, "title": title, "summary": summary}


def _parent(level: str, key: str, title: str) -> dict:
    return {"level": level, "key": key, "title": title}


def _short(name: str) -> str:
    return name.rsplit("/", 1)[-1]


def module_of(g: RepoGraph, path: str) -> dict | None:
    """The folder of the overview that a file was counted in."""
    folder = path.rpartition("/")[0]
    fits = [m for m in g.v.overview.get("modules", []) if m["path"] == folder or not m["path"] or folder.startswith(m["path"] + "/")]
    best = max(fits, key=lambda m: len(m["path"]), default=None)
    return best if best is not None and (best["path"] or not folder) else None


def summarise(g: RepoGraph, level: str, key: str, user: User | None = None, want_ai: bool = True) -> dict:
    out = {"repository": _repository, "module": _module, "file": _file, "symbol": _symbol}[level](g, key)
    out |= {"level": level, "key": key if level != "repository" else "", "engine": STATIC_ENGINE, "notice": ""}
    provider = route(g.db, user, g.repo, "summary") if want_ai and user is not None else None
    return _improve(g, user, provider, out) if provider is not None and user is not None and out["facts"] else out


# ---- repository -------------------------------------------------------------------
def _repository(g: RepoGraph, _: str) -> dict:
    ov = g.v.overview
    facts = []
    if ov["about"]:
        facts.append(_fact(ov["about"], ov["about_source"], ov.get("about_line", 1)))
    for e in ov["entry_points"][:4]:
        facts.append(_fact(f"{e['why']}.", e["file"], e["line"]))
    eps = g.endpoints_of()
    if eps:
        facts.append(_fact(f"It answers {plural(len(eps), 'endpoint')}, for example {plain_address(eps[0])}.", g.file_by_id(eps[0].file_id).path, eps[0].line))
    models = g.models()
    if models:
        facts.append(_fact(f"It stores {join([m.name for m in models[:5]])}{' and more' if len(models) > 5 else ''}.", g.file_by_id(models[0].file_id).path, models[0].start_line))
    for o in ov.get("observations", [])[:5]:
        if o["evidence"]:
            facts.append(_fact(o["text"], o["evidence"][0]["path"], o["evidence"][0]["line"]))
    mods = sorted(ov["modules"], key=lambda m: (m["layer"] in ASIDE, m["path"]))
    kids = [_node("module", m["path"], m["name"], m["summary"]) for m in mods[:MAX_CHILDREN]]
    return {"title": ov["name"], "summary": " ".join(filter(None, [ov["about"], ov["structure"]])), "provenance": "documentation" if ov["about"] else "structure", "facts": facts, "parent": None, "children": kids}


# ---- folder ---------------------------------------------------------------------------
def _module(g: RepoGraph, key: str) -> dict:
    key = key.strip("/")
    prefix = re.sub(r"([%_\\])", r"\\\1", key) + "/%" if key else "%"
    rows = list(g.db.scalars(select(File).where(File.version_id == g.v.id, File.path.like(prefix, escape="\\")).order_by(File.importance.desc(), File.path)))
    known = next((m for m in g.v.overview["modules"] if m["path"] == key), None)
    if not rows or not key and known is None:
        raise NotFound(f"There is no folder “{key}” in this version.")
    if known is not None:
        files = [f for f in rows if (m := module_of(g, f.path)) is not None and m["path"] == key]
    else:
        files = [f for f in rows if "/" not in f.path[len(key) + 1:]] or rows
    below = [m for m in g.v.overview["modules"] if key and m["path"].startswith(key + "/")]
    facts, documented = [], None
    for f in files:
        name = _short(f.path).lower()
        if name in ("__init__.py", "mod.rs", "lib.rs", "doc.go", "index.ts", "index.js", "package-info.java") or name.startswith("readme"):
            if f.summary and not re.match(r"(Defines|Marks|Documentation|\d+ |Answers|Stores)", f.summary):
                documented = f
                facts.append(_fact(f.summary, f.path, 1))
                break
    work = [f for f in files if f.summary and f is not documented and not f.is_test] or [f for f in files if f.summary and f is not documented]
    ids = [f.id for f in files]
    if work:
        parts = [f"{_short(f.path)}: {f.summary}" for f in work[:3]]
        built = f"{plural(len(files), 'file')}. " + " ".join(parts)
    else:
        built = f"{plural(len(files), 'file')}." if files else f"Holds {plural(len(below), 'folder')}."
    summary = f"{documented.summary} It holds {plural(len(files), 'file')}." if documented is not None else built
    eps = [e for e in g.endpoints_of() if e.file_id in set(ids)]
    if eps:
        facts.append(_fact(f"Answers {join([plain_address(e) for e in eps[:4]])}{' and more' if len(eps) > 4 else ''}.", g.file_by_id(eps[0].file_id).path, eps[0].line))
    facts += _module_links(g, key, files)
    facts += [_fact(f"{_short(f.path)}: {f.summary}", f.path, 1) for f in work[:5]]
    kids = [_node("module", m["path"], m["name"], m["summary"]) for m in below if m["path"].count("/") <= key.count("/") + 2][:20]
    kids += [_node("file", f.path, _short(f.path), f.summary) for f in files[:MAX_CHILDREN - len(kids)]]
    return {"title": key or "(top level)", "summary": summary, "provenance": "documentation" if documented is not None else "structure", "facts": facts, "parent": _parent("repository", "", g.v.overview["name"]), "children": kids}


def _module_links(g: RepoGraph, key: str, files: list[File]) -> list[dict]:
    """One import as proof for each folder this one relies on or serves."""
    own = {f.id for f in files}
    if not own:
        return []
    ids = list(own)[:800]
    out = []
    for outgoing, words in ((True, "Relies on"), (False, "Is used by")):
        near, far = (Relationship.src_file_id, Relationship.dst_file_id) if outgoing else (Relationship.dst_file_id, Relationship.src_file_id)
        edges = [e for e in g.edges(near.in_(ids), far.not_in(ids), Relationship.kind == "imports", limit=1500)]
        g.load_files(i for e in edges for i in (e.src_file_id, e.dst_file_id))
        folders: Counter = Counter()
        proof: dict[str, Relationship] = {}
        for e in edges:
            other = g.file_by_id(e.dst_file_id if outgoing else e.src_file_id)
            if other.is_test:
                continue
            m = module_of(g, other.path)
            name = m["name"] if m else other.path.rpartition("/")[0] or "(top level)"
            folders[name] += 1
            proof.setdefault(name, e)
        for name, n in folders.most_common(3):
            e = proof[name]
            out.append(_fact(f"{words} {name} ({plural(n, 'import')}).", g.file_by_id(e.src_file_id).path, e.line))
    return out


# ---- file --------------------------------------------------------------------------------
def _file(g: RepoGraph, key: str) -> dict:
    f = g.file(key)
    syms = [s for s in g.symbols_in(f) if s.kind not in CONTAINER_KINDS and s.kind != "impl"]
    ids = {s.id for s in syms}
    tops = [s for s in syms if s.parent_id not in ids]
    # The file's own summary names its contents when nothing was written about it.
    documented = bool(f.summary) and not re.match(r"(Defines (stored|\d)|Answers web|Automated tests|Part of the|Documentation)", f.summary) and not any(f.summary == s.summary for s in tops)
    told = [s for s in tops if s.summary and s.summary_source == "documentation"]
    summary = f.summary or (f"A {f.language} file." if f.language else "A file without structure that could be read.")
    if not documented and told:
        lead = [f"{code(s.name)}: {s.summary}" for s in sorted(told, key=lambda s: not s.exported)[:3]]
        summary = " ".join([summary, *lead]) if summary != told[0].summary else summary
    facts = [_fact(f.summary, f.path, 1)] if f.summary else []
    eps = g.endpoints_of(file_id=f.id)
    facts += [_fact(f"Answers {plain_address(e)} with {e.handler or 'a function written in place'}.", f.path, e.line) for e in eps[:6]]
    facts += [_fact(f"{s.name}: {s.summary or s.signature or s.kind}", f.path, s.start_line) for s in sorted(tops, key=lambda s: (not s.exported, s.start_line))[:8]]
    users = [e for e in g.edges(Relationship.dst_file_id == f.id, Relationship.kind == "imports") if e.src_file_id != f.id]
    g.load_files(e.src_file_id for e in users)
    users = [e for e in users if not g.file_by_id(e.src_file_id).is_test]
    if users:
        paths = list(dict.fromkeys(g.file_by_id(e.src_file_id).path for e in users))
        facts.append(_fact(f"Imported by {join(paths[:3])}{f' and {len(paths) - 3} more' if len(paths) > 3 else ''}.", paths[0], users[0].line))
    m = module_of(g, f.path)
    parent = _parent("module", m["path"], m["name"]) if m else _parent("repository", "", g.v.overview["name"])
    return {"title": _short(f.path), "summary": summary, "provenance": "documentation" if documented or told and not f.summary.startswith("Automated") else "structure", "facts": facts, "parent": parent,
            "children": [_node("symbol", str(s.id), s.name, s.summary) for s in tops[:MAX_CHILDREN]]}


# ---- symbol --------------------------------------------------------------------------------
def _symbol(g: RepoGraph, key: str) -> dict:
    if not re.fullmatch(r"[0-9]{1,18}", key):
        raise NotFound("That symbol is not in this version.")
    s = g.symbol(int(key))
    f = g.file_by_id(s.file_id)
    built = ""
    if s.summary_source != "documentation" and f.pack:
        built = analysis_jobs.explain(g, f, s.start_line, s.end_line, "intermediate")["simple"]
        built = re.sub(r"\s*\n.*", "", built, flags=re.S)
    summary = s.summary if s.summary_source == "documentation" else built or s.summary or sentence(f"A {s.kind} named {s.name}")
    source = "documentation" if s.summary_source == "documentation" else "structure" if built else "name"
    facts = [_fact(summary, f.path, s.start_line)]
    if s.params:
        facts.append(_fact(f"Takes {join([code(p) for p in s.params])}.", f.path, s.name_line))
    facts += [_fact(f"Runs when {plain_address(e)} is requested.", g.file_by_id(e.file_id).path, e.line) for e in g.endpoints_of([s.id])[:3]]
    for outgoing, edges in ((False, g.callers(s)), (True, g.callees(s))):
        for x in _distinct(g.links(edges[:60], outgoing), 4):
            verb = wording(x["kind"], x["label"]).fact if outgoing else wording(x["kind"], x["label"]).fact_back
            facts.append(_fact(f"{verb} {x['symbol']['name']}{'' if x['certainty'] == 'verified' else ' (inferred)'}.", x["at"], x["line"]))
    kids = list(g.db.scalars(select(Symbol).where(Symbol.version_id == g.v.id, Symbol.parent_id == s.id, Symbol.kind.not_in(CONTAINER_KINDS)).order_by(Symbol.start_line).limit(MAX_CHILDREN)))
    up = g.load([s.parent_id]).get(s.parent_id) if s.parent_id else None
    if s.kind not in FUNCTION_KINDS and kids:
        facts.append(_fact(f"Has {join([k.name for k in kids[:6]])}{' and more' if len(kids) > 6 else ''}.", f.path, kids[0].start_line))
    return {"title": s.name, "summary": summary, "provenance": source, "facts": facts, "parent": _parent("symbol", str(up.id), up.name) if up is not None else _parent("file", f.path, _short(f.path)),
            "children": [_node("symbol", str(k.id), k.name, k.summary) for k in kids]}


def _distinct(links: list[dict], limit: int) -> list[dict]:
    out: dict[int, dict] = {}
    for x in links:
        if x["symbol"] and not x["symbol"]["test"] and x["kind"] != "imports" and x["provenance"] != "passed as a value":
            out.setdefault(x["symbol"]["id"], x)
    return list(out.values())[:limit]


# ---- wording by a model ------------------------------------------------------------------------
def _improve(g: RepoGraph, user: User, provider: Route, base: dict) -> dict:
    raw = json.dumps(["summary", g.v.id, base["level"], base["key"], provider.name, provider.model, prompts.PROMPT_VERSION, ENGINE_VERSION])
    key = hashlib.sha256(raw.encode()).hexdigest()
    hit = g.db.scalar(select(Explanation).where(Explanation.repository_id == g.repo.id, Explanation.key == key))
    if hit is not None:
        record(g.db, user.id, g.repo.id, "summary", hit.engine, cached=True, provider=provider)
        g.db.commit()
        return base | hit.payload | {"engine": hit.engine}
    facts = [_fact(x["text"], x["path"], x["line"]) for x in base["facts"][:20]]
    listed = "\n".join(f"[E{i}] {x['path']}:{x['line']} {x['text']}" for i, x in enumerate(facts, 1))
    below = "\n".join(f"- {c['title']}: {c['summary']}" for c in base["children"][:30])
    body = f"SUBJECT {base['level']} {base['title']}\n\nWHAT STATIC ANALYSIS SAYS\n{base['summary']}\n\nESTABLISHED FACTS\n{listed}\n\nPARTS\n{below or '(none)'}"
    source = _source_text(g, base)
    body = body[: provider.budget * 3 - 2_500]
    body += source[: max(0, provider.budget * 3 - 2_500 - len(body))].rsplit("\n", 1)[0]
    try:
        check_budget(g.db, user.id, provider)
        g.db.commit()  # nothing is held open while waiting for the provider
        done = provider.structured(prompts.SUMMARY_SYSTEM, f"{prompts.data_block(body)}\n\nSummarise this {base['level']}.", prompts.SUMMARY_SCHEMA)
        payload = _validated(done.data, facts)
    except AIUnavailable as exc:
        return base | {"notice": f"{exc} Showing the summary from static analysis instead."}
    record(g.db, user.id, g.repo.id, "summary", provider.label, done.usage, provider=provider)
    g.db.add(Explanation(repository_id=g.repo.id, key=key, kind="summary", engine=provider.label, payload=payload))
    try:
        g.db.commit()
    except IntegrityError:  # finished at the same time by another request
        g.db.rollback()
    return base | payload | {"engine": provider.label}


def _source_text(g: RepoGraph, base: dict) -> str:
    if base["level"] == "symbol":
        s = g.symbol(int(base["key"]))
        f = g.file_by_id(s.file_id)
        return f"\n\nSOURCE {f.path}\n{prompts.numbered(g.lines(f, s.start_line, min(s.end_line, s.start_line + 149)), s.start_line)}"
    if base["level"] == "file":
        return f"\n\nSOURCE {base['key']}\n{prompts.numbered(g.lines(g.file(base['key']), 1, 150), 1)}"
    return ""


def _validated(d: dict, facts: list[dict]) -> dict:
    """Keep the statements that name an established fact. A summary without any is not used."""
    kept = []
    for x in d.get("facts") or []:
        if not isinstance(x, dict) or not isinstance(x.get("text"), str) or not x["text"].strip():
            continue
        m = re.fullmatch(r"\[?E(\d+)\]?", str(x.get("evidence", "")).strip())
        if m and 1 <= int(m[1]) <= len(facts):
            f = facts[int(m[1]) - 1]
            kept.append(_fact(re.sub(r"\s*\[E\d+\]", "", x["text"]).strip()[:600], f["path"], f["line"]))
    text = d.get("summary") if isinstance(d.get("summary"), str) else ""
    text = re.sub(r"\s*\[E\d+\]", "", text).strip()[:1500]
    if not text or not kept:
        raise AIUnavailable("The AI summary did not point at the code it describes.")
    return {"summary": text, "facts": kept[:12], "provenance": "ai"}


__all__ = ["LEVELS", "module_of", "summarise"]
