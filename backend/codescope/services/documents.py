"""Documentation written from the index. Every document names the exact version it describes."""

from __future__ import annotations

import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import prompts
from ..ai.comprehension import STATIC_ENGINE, check_budget, record
from ..ai.markdown import fence, generated, label, link, prose, span
from ..ai.providers import AIUnavailable
from ..ai.retrieval import Evidence, Retriever
from ..ai.routing import route
from ..intel.explain import join
from ..intel.model import FUNCTION_KINDS
from ..intel.overview import ASIDE
from ..models import Document, File, Relationship, Symbol, User, now
from . import compare, isolated
from .behaviour import guards_of
from .execution import answers
from .graph import NotFound, RepoGraph
from .learning import _journey_start, _module_order
from .reader import Reader

KINDS = {"overview": ("Overview", "What the repository is, its parts and how they fit together"), "onboarding": ("Onboarding guide", "What to read first, and in which order"),
         "architecture": ("Architecture", "Modules, their dependencies and outside services"), "modules": ("Folders and files", "What each folder and file is for"),
         "reference": ("Functions and types", "Signatures and purpose of the public code"), "api": ("HTTP API", "Every endpoint, its handler and its callers"),
         "data": ("Stored data", "Models, fields and relations"), "flows": ("Execution flows", "What happens during the main operations"), "changes": ("What changed", "The difference to the version before, with likely problems")}


def _cell(t: str) -> str:
    return re.sub(r"(?<!\\)\|", r"\\|", t).replace("\n", " ")


def _table(head: list[str], rows: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head), *("| " + " | ".join(_cell(c) for c in r) + " |" for r in rows)])


def stamp(g: RepoGraph) -> str:
    v = g.v
    src = f"commit `{v.commit_sha[:12]}`" if v.commit_sha else f"contents `{v.content_hash[:12]}`"
    return f"*Written by RepoWeave from version {v.number} ({src}) on {now():%d %B %Y} (UTC).*"


def generate(db: Session, user: User, g: RepoGraph, kind: str, want_ai: bool) -> tuple[Document, str]:
    title = KINDS[kind][0]
    body, engine, notice = globals()[f"_{kind}"](g), STATIC_ENGINE, ""
    provider = route(db, user, g.repo, "document") if want_ai and kind in ("overview", "onboarding") else None
    if provider is not None:
        try:
            check_budget(db, user.id, provider)
            about = prompts.overview_text(g.v.overview, provider.budget)  # a third of the room
            ev = prompts.fitting(_key_evidence(g), prompts.room(provider.budget, prompts.DOC_SYSTEM, about))
            db.commit()
            done = provider.structured(prompts.DOC_SYSTEM, prompts.data_block(f"{about}\n\nEVIDENCE\n{prompts.evidence_text(ev)}") + "\n\nWrite the introduction, how it works in one flowing explanation, and a reading order with reasons.", prompts.DOC_SCHEMA)
            record(db, user.id, g.repo.id, "document", provider.label, done.usage, provider=provider)
            links = {e.id: e for e in ev}

            def fix(t: str) -> str:
                return re.sub(r"\s*\[(E\d+)\]", lambda m: f" ({link(links[m[1]].title, links[m[1]].path, links[m[1]].start, links[m[1]].end)})" if m[1] in links else "", generated(str(t)))

            order = "\n".join(f"{i}. {fix(x)}" for i, x in enumerate(done.data.get("reading_order", []), 1))
            body = f"## Introduction\n\n{fix(done.data.get('introduction', ''))}\n\n## How it works\n\n{fix(done.data.get('how_it_works', ''))}\n\n## Suggested reading order\n\n{order}\n\n{body}"
            engine = provider.label
        except AIUnavailable as exc:
            notice = f"{exc} The document was written from static analysis instead."
    content = f"# {prose(g.repo.name)}: {title}\n\n{stamp(g)}\n\n{body}\n"
    doc = db.scalar(select(Document).where(Document.version_id == g.v.id, Document.kind == kind))
    if doc is None:
        doc = Document(repository_id=g.repo.id, version_id=g.v.id, kind=kind, title=title, content=content, engine=engine)
        db.add(doc)
    else:
        doc.content, doc.engine, doc.created_at = content, engine, now()
    db.commit()
    return doc, notice


def _key_evidence(g: RepoGraph) -> list[Evidence]:
    r, out = Retriever(g), []
    for k in g.v.overview["key_files"][:7]:
        f = g.file(k["path"])
        out.append(Evidence(f.path, 1, min(f.lines, 60), f.path, g.lines(f, 1, 60), "highly connected file", None, f"E{len(out) + 1}"))
    s = _journey_start(g)
    if s is not None:
        e = r.evidence_for(s, "start of a main operation")
        e.id = f"E{len(out) + 1}"
        out.append(e)
    return out


def _overview(g: RepoGraph) -> str:
    ov = g.v.overview
    c = ov["counts"]
    out = [prose(ov["about"]), "## At a glance", ov["structure"], _table(["Files", "Lines", "Functions", "Types", "Endpoints", "Tests"], [[f"{c[k]:,}" for k in ("files", "lines", "functions", "types", "endpoints", "tests")]]),
           "## Main parts", "\n".join(f"- **{prose(m['name'])}** ({m['layer']}): {prose(m['summary'])}" for m in ov["modules"] if m["layer"] not in ASIDE)]
    if ov["entry_points"]:
        out += ["## Where it starts", "\n".join(f"- {link(e['file'], e['file'], e['line'])}: {prose(e['why'])}." for e in ov["entry_points"])]
    out += ["## Most connected files", "\n".join(f"- {link(k['path'], k['path'])}: {prose(k['summary'])}" for k in ov["key_files"][:8])]
    if ov["external"]:
        out += ["## Outside services", "\n".join(f"- **{x['name']}** ({x['category']}), used in {join([link(f, f) for f in x['files'][:4]])}" for x in ov["external"])]
    return "\n\n".join(p for p in out if p)


def _onboarding(g: RepoGraph) -> str:
    ov = g.v.overview
    order = _module_order(ov)
    out = [prose(ov["about"]), "This guide lists what to read first. Folders that others rely on come before the folders that use them.", "## 1. See where it starts",
           "\n".join(f"- {link(e['file'], e['file'], e['line'])}: {prose(e['why'])}." for e in ov["entry_points"][:4]) or "No program entry point was recognised. That is usual for a library, which runs when other code imports it.", "## 2. Read the folders in this order"]
    for i, m in enumerate(order, 1):
        out.append(f"**{i}. {prose(m['name'])}** ({m['files']} files). {prose(m['summary'])}\n\n" + "\n".join(f"   - {link(f.rsplit('/', 1)[-1], f)}: {prose(g.file(f).summary)}" for f in m["key_files"][:3]))
    s = _journey_start(g)
    if s is not None:
        out += ["## 3. Follow one operation", _flow_md(g, s)]
    tests = list(g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(True)).order_by(File.path).limit(8)))
    out += ["## Tests", "\n".join(f"- {link(t, t)}" for t in tests) if tests else "No test files were recognised by their names or folders."]
    conf = [f for f in g.db.scalars(select(File).where(File.version_id == g.v.id, File.language.in_(("env", "dockerfile")))) if not f.is_test]
    if conf:
        out += ["## Running it", "These files describe the environment it needs:", "\n".join(f"- {link(f.path, f.path)}: {prose(f.summary)}" for f in conf[:8])]
    return "\n\n".join(p for p in out if p)


def _architecture(g: RepoGraph) -> str:
    ov = g.v.overview
    ids = {m["path"]: f"m{i}" for i, m in enumerate(ov["modules"])}
    diagram = ["```mermaid", "graph LR", *(f'  {ids[m["path"]]}["{label(m["name"])}"]' for m in ov["modules"] if m["layer"] != "Tests")]
    diagram += [f"  {ids[x['source']]} {'-.->' if x['kind'] == 'requests' else '-->'} {ids[x['target']]}" for x in ov["module_links"] if x["source"] in ids and x["target"] in ids and not any(m["layer"] == "Tests" and m["path"] in (x["source"], x["target"]) for m in ov["modules"])]
    rows = [[span(x['source'] or '(top level)'), span(x['target'] or '(top level)'), "HTTP requests (inferred)" if x["kind"] == "requests" else "imports", str(x["count"])] for x in ov["module_links"][:60]]
    out = [ov["structure"], "## Modules", "\n".join([*diagram, "```"]), "Solid arrows are imports. Dashed arrows are HTTP requests matched by address.", "## Dependencies", _table(["From", "To", "Kind", "Count"], rows) if rows else "No import between the modules was found."]
    out += [*_observed(ov), "## Outside services", "\n".join(f"- **{x['name']}** ({x['category']}): {join([link(f, f) for f in x['files'][:5]])}" for x in ov["external"]) or "None were recognised from the libraries that are imported."]
    if ov["packages"]:
        out += ["## Libraries used most", join([span(p['name']) for p in ov["packages"][:20]])]
    if ov["unresolved_requests"]:
        out += ["## Requests with no matching endpoint", "\n".join(f"- {r['method']} {span(r['path'])} in {link(r['file'], r['file'], r['line'])}" for r in ov["unresolved_requests"][:20])]
    return "\n\n".join(out)


def _observed(ov: dict) -> list[str]:
    """What the structure suggests, with the files that support it."""
    items = ov.get("observations", [])
    if not items:
        return []
    rows = [f"- **{prose(x['title'])}** *({x['certainty']})*. {prose(x['text'])} See {join([link(e['path'], e['path'], e['line']) for e in x['evidence'][:4]])}." for x in items]
    return ["## Observations", "These follow from imports, names and folders. They describe the structure, not the intentions of its authors.", "\n".join(rows)]


def _modules(g: RepoGraph) -> str:
    out = []
    files = {}
    for f in g.db.scalars(select(File).where(File.version_id == g.v.id).order_by(File.path)):
        files.setdefault(f.path.rpartition("/")[0], []).append(f)
    known = {m["path"]: m for m in g.v.overview["modules"]}
    for folder, items in list(files.items())[:200]:
        out.append(f"## {prose(folder or '(top level)')}")
        if folder in known:
            out.append(prose(known[folder]["summary"]))
        out.append(_table(["File", "Purpose", "Lines"], [[link(f.path.rsplit("/", 1)[-1], f.path), prose(f.summary or ""), str(f.lines)] for f in items[:120]]))
    return "\n\n".join(out)


def _reference(g: RepoGraph) -> str:
    out = ["Public functions and types, by file. Test code is left out."]
    rows = g.db.scalars(select(File).where(File.version_id == g.v.id, File.parsed.is_(True), File.is_test.is_(False)).order_by(File.importance.desc()).limit(80))
    for f in rows:
        syms = [s for s in g.symbols_in(f) if s.exported and (s.kind in FUNCTION_KINDS or s.kind in ("class", "interface", "struct", "trait", "type", "enum", "record", "protocol", "object")) and s.kind != "constructor"]
        if syms:
            out.append(f"## {prose(f.path)}")
            out += [f"{'####' if s.parent_id else '###'} {link(s.name, f.path, s.start_line, s.end_line)}\n\n{fence(s.signature)}\n\n{prose(s.summary) or 'Not described in the source.'}" + (" *(read from its name)*" if s.summary_source == "name" else "") for s in syms[:40]]
    return "\n\n".join(out)


def _api(g: RepoGraph) -> str:
    eps = g.endpoints_of()
    if not eps:
        return "No HTTP endpoint was recognised in this repository."
    out = [_table(["Method", "Address", "Handler", "Framework"], [[e.method, span(e.path) + (" (not certain)" if e.doubt else ""), link(e.handler, g.file_by_id(e.file_id).path, e.line), e.framework] for e in eps])]
    told = _handlers(g, eps)
    for e in eps[:120]:
        out.append(f"## {e.method} {prose(e.path)}")
        if e.doubt:
            out.append(f"This address is not certain: {prose(e.doubt)}.")
        if not e.symbol_id:
            out.append(f"Handled in {link(g.file_by_id(e.file_id).path, g.file_by_id(e.file_id).path, e.line)}.")
            continue
        s = g.symbol(e.symbol_id)
        out.append(prose(s.summary) or "Not described in the source.")
        out += told.get(s.id, [])
        if s.params:
            out.append("Parameters of the handler: " + join([span(p) for p in s.params]) + ".")
        callers = g.links([x for x in g.callers(s) if x.kind == "requests" and x.label == f"{e.method} {e.path}"], False)
        if callers:
            out.append("Called by " + join([link(c["symbol"]["name"], c["symbol"]["path"], c["symbol"]["start"], c["symbol"]["end"]) for c in callers if c["symbol"]]) + " (inferred from the address).")
        calls = g.links([x for x in g.callees(s) if x.kind in ("calls", "queries")][:10], True)
        if calls:
            out.append("Uses " + join([link(c["symbol"]["name"], c["symbol"]["path"], c["symbol"]["start"], c["symbol"]["end"]) for c in calls[:10] if c["symbol"]]) + ".")
    return "\n\n".join(out)


def _handlers(g: RepoGraph, eps: list) -> dict[int, list[str]]:
    """For each handler, what runs before it and what it can answer. Read with one call, within a time limit."""
    reader = Reader(g, 4.0, 80)
    known = g.load(e.symbol_id for e in eps[:80] if e.symbol_id in g.handlers())
    try:
        reader.want(reader.place(s) for s in known.values())
        out: dict[int, list[str]] = {}
        for s in known.values():
            said, before, fn = [], guards_of(g, s), reader.of(s)
            if before:
                said.append("Runs first: " + join([link(x["name"], x["path"], x["line"]) + ("" if x["certainty"] == "verified" else " (inferred)") for x in before[:6]]) + ".")
            if fn is not None and (rows := answers(fn)):
                path = g.file_by_id(s.file_id).path
                said.append("Possible answers:\n\n" + "\n".join(f"- {link('line ' + str(x['line']), path, x['line'])}: {span(x['text'][:120])}" + (f", status {span(x['status'])}" if x["status"] else "") + (f", if {join([span(c['text'][:80]) for c in x['when'][-2:]])}" if x["when"] else "") for x in rows[:8]))
            out[s.id] = said
        return out
    except isolated.Busy:
        return {}


def _changes(g: RepoGraph) -> str:
    try:
        r = compare.between(g, None, None)
    except NotFound as exc:
        return str(exc)
    c = r["counts"]
    out = [f"Version {r['to']} compared with version {r['from']}.", _table(["Files", "Added", "Removed", "New signature", "New code", "Moved or renamed"], [[str(c.get(k, 0)) for k in ("files", "added", "removed", "signature", "body", "moved")]])]
    if r["risks"]:
        out += ["## Likely problems", "\n".join(f"- **{x['level']}**: {prose(x['text'])} {link(x['path'], x['path'], x['line'])}{'' if x['certainty'] == 'verified' else ' *(inferred)*'}" for x in r["risks"][:40])]
    if r["endpoints"]:
        out += ["## Web interface", "\n".join(f"- {x['change'].capitalize()}: {span(x['method'] + ' ' + x['path'])}. {prose(x['text'])}" for x in r["endpoints"][:60])]
    titles = {"signature": "Takes or gives back something else", "removed": "Removed", "moved": "Moved or renamed", "body": "Different code", "added": "Added"}
    for how, title in titles.items():
        rows = [s for s in r["symbols"] if s["change"] == how]
        if rows:
            name = (lambda s: span(s["symbol"]["name"])) if how == "removed" else (lambda s: link(s["symbol"]["name"], s["symbol"]["path"], s["symbol"]["start"], s["symbol"]["end"]))
            detail = lambda s: f": {span(s['before'])} became {span(s['after'])}{'' if s['certainty'] == 'verified' else ' *(inferred)*'}" if s["change"] in ("signature", "moved") else f" in {span(s['symbol']['path'])}"  # noqa: E731
            out += [f"## {title}", "\n".join(f"- {name(s)}{detail(s)}" for s in rows[:60])]
    if r["tests"]:
        out += ["## Tests worth running", "\n".join(f"- {link(t['path'], t['path'])}, which uses {join([span(u) for u in t['uses'][:5]])}" for t in r["tests"][:40])]
    return "\n\n".join([*out, "## What this cannot show", *(prose(x) for x in r["limits"])])


def _data(g: RepoGraph) -> str:
    models = g.models()
    if not models:
        return "No data model or table definition was recognised in this repository."
    out = []
    for m in models:
        p = g.file_by_id(m.file_id).path
        out += [f"## {prose(m.name)}", f"{prose(m.summary)} Defined in {link(p, p, m.start_line, m.end_line)}, stored as {span(m.meta.get('table') or m.name)}."]
        if m.meta.get("fields"):
            out.append(_table(["Field", "Type"], [[span(x['name']), span(x['type'])] for x in m.meta["fields"]]))
        rel = [g.link(e, True) for e in g.edges(Relationship.kind == "relates", Relationship.src_symbol_id == m.id)]
        if rel:
            out.append("Linked to " + join([link(r["symbol"]["name"], r["symbol"]["path"], r["symbol"]["start"], r["symbol"]["end"]) for r in rel if r["symbol"]]) + ".")
    return "\n\n".join(out)


def _flow_md(g: RepoGraph, s: Symbol) -> str:
    flow = g.flow(s, depth=6, limit=30, detail=False)
    rows = [f"- {u['stage']}: {link(u['symbol']['name'], u['symbol']['path'], u['symbol']['start'], u['symbol']['end'])}" for u in flow["upstream"] if u["symbol"]]

    def walk(n: dict, d: int) -> None:
        x = n["symbol"]
        sure = "" if n["certainty"] == "verified" else " *(inferred)*"
        rows.append(f"{'  ' * d}- {n['stage']}: {link(x['name'], x['path'], x['start'], x['end'])}{'. ' + prose(x['summary']) if x['summary'] else ''}{sure}")
        for c in n["children"]:
            walk(c, d + 1)

    walk(flow["root"], 0)
    return "\n".join(rows)


def _flows(g: RepoGraph) -> str:
    starts = g.flow_starts()
    if not starts:
        return "No user action, endpoint or program entry point was recognised, so there is no starting point to follow."
    out = ["These paths were read from the source. Nothing was executed, and conditions can make a program skip steps."]
    begin = g.lifecycle()["starts"][:3]
    if begin:
        out.append("## When the program starts")
        out += [f"**{prose(x['title'])}**\n\n" + "\n".join(f"{i}. {link(prose(y['text']), y['path'], y['line'])}{'' if y['certainty'] == 'verified' else ' *(inferred)*'}" for i, y in enumerate(x["steps"][:15], 1)) for x in begin]
    stop = time.monotonic() + 5
    for n, s in enumerate(starts[:24]):
        if time.monotonic() > stop:
            out.append(f"{len(starts) - n} more starting points are not written out here, because this repository is very connected. Open them one at a time instead.")
            break
        out += [f"## {prose(s['title'])}", _flow_md(g, g.symbol(s["symbol"]["id"]))]
    return "\n\n".join(out)


__all__ = ["KINDS", "Symbol", "generate"]
