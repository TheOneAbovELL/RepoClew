"""Explanation service: static explanation, repository context, and optional model-written explanation with validation and caching."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..intel import ENGINE_VERSION
from ..intel.explain import code, join, sentence
from ..intel.model import FUNCTION_KINDS
from ..models import AiProvider, Explanation, File, UsageRecord, User, now
from ..services import analysis_jobs
from ..services.graph import BLIND, RepoGraph
from . import prompts
from .addresses import plain_address, reason
from .providers import AIUnavailable, Usage
from .retrieval import Evidence, Retriever
from .routing import Route, route

STATIC_ENGINE = "RepoWeave static analysis"
NO_PURPOSE = "The source does not say why this exists."
REMOVED = " (removed)"  # ends the engine of a use whose provider is gone, so that it does not count as a use of the operator's


def tokens_today(db: Session, user_id: str) -> int:
    """Used of the operator's provider."""
    q = select(func.coalesce(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens), 0)).where(UsageRecord.user_id == user_id, UsageRecord.provider_id.is_(None), ~UsageRecord.engine.endswith(REMOVED, autoescape=True), UsageRecord.created_at > now() - timedelta(days=1))
    return int(db.scalar(q))


def check_budget(db: Session, user_id: str, provider: Route) -> None:
    """The allowance is for the operator's provider. With a key of their own, people set their own limit."""
    if not provider.own and tokens_today(db, user_id) >= get_settings().ai_daily_tokens_per_user:
        raise AIUnavailable("You have used today's AI allowance. Static explanations keep working.")


def record(db: Session, user_id: str, repo_id: str, feature: str, engine: str, usage: Usage | None = None, cached: bool = False, provider: Route | None = None) -> None:
    usage = usage or Usage()
    pid = provider.provider_id if provider is not None else None
    if pid and db.scalar(select(AiProvider.id).where(AiProvider.id == pid)) is None:  # removed while it was answering
        pid, engine = None, engine[:70] + REMOVED
    db.add(UsageRecord(user_id=user_id, repository_id=repo_id, feature=feature, engine=engine[:80], provider_id=pid, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, cached=cached))


# ---- context sentences ------------------------------------------------------
def _names(links: list[dict], limit: int = 3) -> str:
    out = []
    for x in links:
        n = f"{code(x['symbol']['name'])}" if x["symbol"] else code(x["file"])
        if n not in out:
            out.append(n)
    return join(out[:limit]) + (f" and {len(out) - limit} more" if len(out) > limit else "")


def role_text(ctx: dict, level: str) -> str:
    """Explain, from relationships alone, where the selection sits in the repository."""
    f, focus = ctx["file"], ctx["focus"]
    easy = level in ("beginner", "learner")
    parts = []
    if focus:
        where = f"This is part of {code(focus['name'])} in {code(f['path'])}."
        parts.append(where)
    else:
        parts.append(f"This is in {code(f['path'])}. {f['summary']}")
    for ep in ctx["endpoints"][:2]:
        parts.append(f"It runs when a {ep['method']} request arrives at {code(ep['path'])}.{reason(ep)}")
    callers = [x for x in ctx["used_by"] if x["kind"] in ("calls", "renders", "requests") and not (x["symbol"] or x)["test"]]
    for kind, words in (("guards", "runs before it"), ("publishes", "starts it later, through a queue or an event"), ("handles", "is connected to it by an event"), ("configures", "configures it")):
        near = [x for x in ctx["used_by"] if x["kind"] == kind and not (x["symbol"] or x)["test"]]
        if near:
            parts.append(f"{_names(near)} {words}.")
    tests = [x for x in ctx["used_by"] if (x["symbol"] or x)["test"]]
    asks = [x for x in callers if x["kind"] == "requests"]
    if asks:
        parts.append(f"{_names(asks)} sends that request from the interface.")
    direct = [x for x in callers if x["kind"] != "requests"]
    if direct:
        parts.append(f"{'It is used by' if easy else 'Called from'} {_names(direct)}.")
    if not callers and focus and focus["kind"] in FUNCTION_KINDS and not ctx["endpoints"] and not any(x["kind"] in ("publishes", "handles") for x in ctx["used_by"]):
        parts.append(f"No caller was found. {BLIND}")
    uses = [x for x in ctx["uses"] if x["kind"] in ("calls", "renders", "requests") and x["symbol"]]
    if uses:
        parts.append(f"{'To do its work it relies on' if easy else 'Depends on'} {_names(uses)}.")
    data = [x for x in ctx["uses"] if x["kind"] == "queries"]
    if data:
        parts.append(f"It works with the stored data {_names(data)}.")
    if level != "beginner" and tests:
        parts.append(f"Covered by {_names(tests)}.")
    if level == "deep" and ctx["module"]:
        m = ctx["module"]
        parts.append(f"Module {code(m['name'])} ({m['layer']} layer, {m['files']} files): {m['summary']}")
    return " ".join(parts)


def purpose_from_use(ctx: dict) -> str:
    """When nothing says why code exists, the code that uses it is the best hint there is."""
    if ctx["endpoints"]:
        e = ctx["endpoints"][0]
        return f"It answers {e['method']} requests to {code(e['path'])}, so it is there for whoever sends them.{reason(e)}"
    users = [x for x in ctx["used_by"] if x["symbol"] and not x["symbol"]["test"] and x["kind"] in ("calls", "renders", "requests", "publishes")]
    if not users:
        return ""
    told = next((x["symbol"] for x in users if x["symbol"]["summary_source"] == "documentation"), None)
    return f"{_names(users)} use{'s' if len({x['symbol']['id'] for x in users}) == 1 else ''} it." + (f" About {code(told['name'])} the source says: “{told['summary'].rstrip('.')}”." if told else "")


def related(ctx: dict) -> list[dict]:
    seen, out = set(), []
    for x, rel in [(x, "uses") for x in ctx["uses"]] + [(x, "used by") for x in ctx["used_by"]]:
        s = x["symbol"]
        key = s["id"] if s else x["file"]
        if key in seen:
            continue
        seen.add(key)
        out.append({"relation": rel, "kind": x["kind"], "certainty": x["certainty"], "provenance": x["provenance"], "name": s["name"] if s else x["file"].rsplit("/", 1)[-1], "path": s["path"] if s else x["file"],
                    "start": s["start"] if s else x["line"], "end": s["end"] if s else x["line"], "summary": (s or x)["summary"], "symbol_id": s["id"] if s else None})
    return out[:24]


# ---- whole files --------------------------------------------------------------
def explain_file(g: RepoGraph, f: File, level: str) -> dict:
    syms = [s for s in g.symbols_in(f) if s.kind not in ("key", "selector", "element")]
    tops = [s for s in syms if s.parent_id is None and s.kind != "variable"]
    ctx = g.context(f.path, 1, max(1, f.lines))
    imports, imported_by = ctx["imports"], [x for x in ctx["imported_by"] if not x["test"]]
    eps = [g.endpoint_ref(e) for e in g.endpoints_of(file_id=f.id)]
    easy = level == "beginner"
    simple = f.summary or f"A {f.language or 'text'} file."
    if tops:
        fn, ty = sum(s.kind in FUNCTION_KINDS for s in tops), sum(s.kind not in FUNCTION_KINDS for s in tops)
        counts = join([f"{fn} function{'s' if fn != 1 else ''}" if fn else "", f"{ty} type{'s' if ty != 1 else ''}" if ty else ""])
        simple += f" It contains {counts}." if easy else f" {counts.capitalize()} at the top level, {f.lines} lines."
    if imported_by:
        simple += f" {'Other files that use it:' if easy else 'Imported by'} {_names(imported_by)}."
    steps = []
    if imports:
        steps.append(f"It first brings in code from {_names(imports, 5)}.")
    steps += [sentence(f"{code(s.name)}: {s.summary or s.kind}") for s in tops[:18]]
    rows = [{"start": s.start_line, "end": s.end_line, "depth": 0 if s.parent_id is None else 1, "text": f"{code(s.name)} ({s.kind}). {s.summary}".strip()} for s in syms if s.kind != "variable"][:60]
    limits = [] if f.parsed else [f.note or "This file type is shown as text only, without structural analysis."]
    if f.has_errors:
        limits.append("The parser found syntax it does not recognise in this file, so some details may be missing.")
    return {"start": 1, "end": f.lines, "level": level, "title": f.path.rsplit("/", 1)[-1], "simple": simple, "purpose": f.summary or "Not stated in the source.", "lines": rows, "concepts": [],
            "inputs": [{"name": x["file"], "text": x["summary"] or "Imported here"} for x in imports[:12]], "outputs": [{"name": plain_address(e), "text": f"Handled by {e['handler']}"} for e in eps[:12]],
            "effects": [], "execution": steps, "edge_cases": [], "example": "", "complexity": "", "limits": limits}


# ---- entry point ----------------------------------------------------------------
def explain(db: Session, user: User, g: RepoGraph, path: str, start: int, end: int, level: str, whole_file: bool, want_ai: bool) -> dict:
    f = g.file(path)
    whole = whole_file or start <= 1 and end >= f.lines > 60
    if whole:
        start, end = 1, max(1, f.lines)
        base = explain_file(g, f, level)
    else:
        base = analysis_jobs.explain(g, f, start, end, level)
        start, end = base["start"], base["end"]
    ctx = g.context(path, start, end)
    if base["purpose"] == NO_PURPOSE and (known := purpose_from_use(ctx)):
        base["purpose"] = f"{NO_PURPOSE} {known}"
    base |= {"path": path, "whole_file": whole, "repository_role": role_text(ctx, level), "related": related(ctx), "engine": STATIC_ENGINE, "ai": False, "cached": False, "notice": "", "citations": [],
             "version": g.v.number, "uncertain": []}
    provider = route(db, user, g.repo, "quick" if level in ("beginner", "learner", "intermediate") and end - start < 40 else "explain") if want_ai else None
    if provider is None or f.pack == "":
        return base
    evidence = _explain_evidence(g, ctx, f, start, end)
    key = _cache_key(f, start, end, level, whole, provider, evidence, ctx)
    hit = db.scalar(select(Explanation).where(Explanation.repository_id == g.repo.id, Explanation.key == key))
    if hit is not None:
        record(db, user.id, g.repo.id, "explain", hit.engine, cached=True, provider=provider)
        db.commit()
        return base | hit.payload | {"ai": True, "cached": True, "engine": hit.engine}
    try:
        check_budget(db, user.id, provider)
        db.commit()  # do not hold a transaction open while waiting for the provider
        done = provider.structured(prompts.EXPLAIN_SYSTEM, _explain_prompt(g, f, start, end, level, base, evidence, provider.budget), prompts.EXPLAIN_SCHEMA)
        payload = _validate(done.data, base, evidence, start, end)
    except AIUnavailable as exc:
        return base | {"notice": f"{exc} Showing the explanation from static analysis instead."}
    engine = provider.label  # the one that answered, which need not be the first
    record(db, user.id, g.repo.id, "explain", engine, done.usage, provider=provider)
    db.add(Explanation(repository_id=g.repo.id, key=key, kind="file" if whole else "selection", engine=engine, payload=payload))
    try:
        db.commit()
    except IntegrityError:  # the same explanation was finished by a parallel request
        db.rollback()
    return base | payload | {"ai": True, "engine": engine}


def _explain_evidence(g: RepoGraph, ctx: dict, f: File, start: int, end: int) -> list[Evidence]:
    r, out, used = Retriever(g), [], 0
    picks: list[tuple[int, str]] = []
    for s in ctx["enclosing"][:1]:
        if (s["start"], s["end"]) != (start, end):
            picks.append((s["id"], "contains the selection"))
    picks += [(x["symbol"]["id"], f"used by the selection ({x['provenance']})") for x in ctx["uses"] if x["symbol"]]
    picks += [(x["symbol"]["id"], f"uses the selection ({x['provenance']})") for x in ctx["used_by"] if x["symbol"]]
    seen = set()
    g.load(sid for sid, _ in picks)
    for sid, why in picks:
        if sid in seen or len(out) >= 9:
            continue
        seen.add(sid)
        e = r.evidence_for(g.symbol(sid), why, 40)
        if used + len(e.text) > 14_000:
            continue
        used += len(e.text)
        e.id = f"E{len(out) + 1}"
        out.append(e)
    return out


def _cache_key(f: File, start: int, end: int, level: str, whole: bool, p: Route, evidence: list[Evidence], ctx: dict) -> str:
    context = [(e.path, e.start, hashlib.sha256(e.text.encode()).hexdigest()) for e in evidence] + [(x["label"], x["kind"]) for x in ctx["used_by"]]
    raw = json.dumps([f.path, f.sha, start, end, level, whole, p.name, p.model, prompts.PROMPT_VERSION, ENGINE_VERSION, context], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _explain_prompt(g: RepoGraph, f: File, start: int, end: int, level: str, base: dict, evidence: list[Evidence], budget: int) -> str:
    stop, chars = min(end, start + 399), prompts.room(budget, prompts.EXPLAIN_SYSTEM, str(prompts.EXPLAIN_SCHEMA))
    shown = prompts.numbered(g.lines(f, start, stop), start)
    while len(shown) > chars * 0.6 and stop > start:  # the selection matters most, but not alone
        stop = start + (stop - start) * 3 // 4
        shown = prompts.numbered(g.lines(f, start, stop), start)
    about = prompts.overview_text(g.v.overview, min(4_000, chars // 8))
    facts = {"summary": base["simple"], "risks": [e["text"] for e in base["edge_cases"]], "role": base["repository_role"]}
    body = (f"FILE {f.path} ({f.language}), version {g.v.number}\n\nSELECTED LINES {start}-{end}\n{shown}"
            + (f"\n(Only the first {stop - start + 1} of {end - start + 1} selected lines are shown.)" if stop < end else "")
            + f"\n\nFACTS FROM STATIC ANALYSIS\n{json.dumps(facts, ensure_ascii=False)}\n\nRELATED CODE\n{prompts.evidence_text(prompts.fitting(evidence, chars - len(shown) - len(about) - len(str(facts)))) or '(none found)'}\n\nABOUT THE REPOSITORY\n{about}")
    return f"{prompts.data_block(body)}\n\nExplain lines {start}-{end} of the file named at the top of the block.\nReader: {prompts.LEVEL_GUIDE[level]}"


def _validate(d: dict[str, Any], base: dict, evidence: list[Evidence], start: int, end: int) -> dict:
    """Keep only well-formed content that points at real lines and real evidence."""
    known = {e.id for e in evidence}
    dropped = 0

    def s(v: Any, limit: int = 4000) -> str:
        nonlocal dropped
        t = v if isinstance(v, str) else ""
        bad = [m for m in re.findall(r"\[(E\d+)\]", t) if m not in known]
        dropped += len(bad)
        for b in bad:
            t = t.replace(f"[{b}]", "")
        return t.strip()[:limit]

    def named(v: Any) -> list[dict]:
        return [{"name": s(x.get("name"), 120), "text": s(x.get("text"), 1200)} for x in v if isinstance(x, dict) and s(x.get("name"))][:12] if isinstance(v, list) else []

    def ln(v: Any) -> int:
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    out = {"simple": s(d.get("simple")), "purpose": s(d.get("purpose")), "repository_role": s(d.get("repository_role")) or base["repository_role"], "example": s(d.get("example")), "complexity": s(d.get("complexity")),
           "concepts": named(d.get("concepts")), "inputs": named(d.get("inputs")), "outputs": named(d.get("outputs")), "execution": [s(x) for x in d.get("execution") or [] if s(x)][:24], "uncertain": [s(x) for x in d.get("uncertain") or [] if s(x)][:8]}
    if not out["simple"]:
        raise AIUnavailable("The AI answer was empty.")
    lines = [{"start": max(start, ln(x.get("start"))), "end": min(end, max(ln(x.get("start")), ln(x.get("end")))), "text": s(x.get("text")), "depth": 0} for x in d.get("lines") or []
             if isinstance(x, dict) and start <= ln(x.get("start")) <= end and s(x.get("text"))]
    out["lines"] = sorted(lines, key=lambda x: x["start"]) or base["lines"]
    out["edge_cases"] = [{"line": ln(x.get("line")) if start <= ln(x.get("line")) <= end else start, "text": s(x.get("text"))} for x in d.get("edge_cases") or [] if isinstance(x, dict) and s(x.get("text"))][:10]
    out["citations"] = [e.cite() for e in evidence]
    if dropped:
        out["uncertain"].append(f"{dropped} reference{'s' if dropped > 1 else ''} to code that was not provided {'were' if dropped > 1 else 'was'} removed.")
    return out
