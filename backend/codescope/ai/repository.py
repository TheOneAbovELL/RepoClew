"""Answers about a repository as a whole, and about what its source cannot tell."""

from __future__ import annotations

import re

from sqlalchemy import func, or_, select

from ..intel.overview import ASIDE, is_secondary
from ..models import File
from ..services.graph import RepoGraph
from .compose import Answer, code, count, join, path_code, prose
from .retrieval import request_links, terms, tokenize


def find_files(g: RepoGraph, pattern: str, limit: int = 6) -> list[File]:
    paths = g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.pack != "").order_by(func.length(File.path)).limit(50_000))
    return [g.file(p) for p in [p for p in paths if re.search(pattern, p, re.I)][:limit]]


def pages(g: RepoGraph, q: str) -> list[str]:
    """Documentation whose file name is about the question."""
    want = set(terms(q))
    rows = g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(False), or_(*(File.path.like(f"%{x}") for x in (".md", ".rst", ".txt", ".adoc", ".markdown")))).limit(3000))
    rows = [p for p in rows if not p.startswith(".") and not re.search(r"(?i)release|changelog|history|licen", p)]
    scored = [(len(want & set(tokenize(re.sub(r"(?<=error)(?=handl)", " ", p.rsplit("/", 1)[-1].rsplit(".", 1)[0])))), p) for p in rows]
    return [p for n, p in sorted(scored, key=lambda x: (-x[0], len(x[1]))) if n and n * 2 >= len(want)][:2]


def _is(q: str, *patterns: str) -> bool:
    return any(re.search(p, q, re.I) for p in patterns)


def main_modules(g: RepoGraph, limit: int) -> list[dict]:
    """The folders that matter most, by how much the rest relies on their files."""
    ov = g.v.overview
    mods = [m for m in ov["modules"] if m["layer"] not in ASIDE and m["key_files"]]
    mods = [m for m in mods if m["layer"] != "Infrastructure"] or mods
    mods.sort(key=lambda m: (-sum(k["score"] for k in ov["key_files"] if k["path"] in m["key_files"]), -m["lines"]))
    return mods[:limit]


def overview(a: Answer, q: str) -> None:
    ov = a.g.v.overview
    if ov["about"]:
        a.say(f"{prose(ov['about'])} {a.cite(ov['about_source'], ov.get('about_line', 1), ov.get('about_line', 1) + 4, ov['about_source'], 'README')}")
    a.say(ov["structure"])
    mods = main_modules(a.g, 7)
    if mods:
        a.say("**The main parts**")
        a.rows([f"{path_code(m['name'])}: {prose(m['summary'])} {a.cite(m['key_files'][0], 1, 20, m['key_files'][0])}" for m in mods])
    if ov["entry_points"]:
        e = ov["entry_points"][0]
        a.say(f"To follow it from the beginning, open {path_code(e['file'])} {a.cite(e['file'], e['line'], e['line'] + 10, e['file'])}. {prose(e['why'])}.")


def architecture(a: Answer, q: str) -> None:
    ov = a.g.v.overview
    a.say(ov["structure"])
    mods = main_modules(a.g, 8)
    if mods:
        a.say("**Folders**")
        a.rows([f"{path_code(m['name'])} ({m['layer']}): {prose(m['summary'])} {a.cite(m['key_files'][0], 1, 20, m['key_files'][0])}" for m in mods])
    by = {m["path"]: m["name"] for m in mods}
    links = sorted((x for x in ov["module_links"] if x["source"] in by and x["target"] in by and x["source"] != x["target"]), key=lambda x: -x["count"])
    if links:
        a.say("**How they depend on each other**")
        a.rows([f"{path_code(by[x['source']])} {'sends requests to' if x['kind'] == 'requests' else 'uses'} {path_code(by[x['target']])} ({count(x['count'], 'request' if x['kind'] == 'requests' else 'import')})" for x in links[:8]])
    rows = [f"{prose(o['title'])}: {prose(o['text'])} {''.join(a.at(e['path'], e['line']) for e in o['evidence'][:3])}" + ("" if o["certainty"] == "verified" else " (inferred)") for o in ov.get("observations", [])]
    if rows:
        a.say("**What the structure shows**")
        a.rows(rows)
    if _is(q, "circular", r"cycl") and not any(o["kind"] == "cycle" for o in ov.get("observations", [])):
        a.say("No circle between folders was found in the imports that could be resolved.")
    a.say("Which layer a folder belongs to is inferred from names and imports.")


def connect(a: Answer, q: str) -> None:
    links = request_links(a.g)
    if not links:
        a.say("No request from one part of this repository to an endpoint in another was found.")
        miss = a.g.v.overview["unresolved_requests"]
        if miss:
            a.say("These requests go to addresses that are not defined here:")
            a.rows([f"{m['method']} {path_code(m['path'])} {a.at(m['file'], m['line'])}" for m in miss[:8]])
        return
    a.say(f"They communicate over HTTP. {count(len(links), 'request')} in the interface could be matched to an endpoint in the backend:")
    a.rows([f"{a.link(a.g.link(e, False))} sends **{prose(e.label)}**, answered by {a.link(a.g.link(e, True))}" for e in links[:14]])
    a.say("Each match was made by comparing the HTTP method and the address in the code, so treat it as inferred.")


def history(a: Answer, q: str) -> None:
    a.say("The index holds the source of one version, without its history, so who changed something and when is not recorded in it.")
    people = find_files(a.g, r"(^|/)(AUTHORS|CONTRIBUTORS|MAINTAINERS|CODEOWNERS|CHANGELOG|CHANGES|HISTORY)(\.\w+)?$", 3)
    if people:
        a.say(f"These files may say more: {join([path_code(f.path) + ' ' + a.cite(f.path, 1, 20, f.path) for f in people])}.")


def judgement(a: Answer, q: str) -> None:
    a.say("That cannot be read from source code. It would take measurements, records or a review outside this repository.")


def license_(a: Answer, q: str) -> None:
    found = find_files(a.g, r"^(LICEN[CS]E|COPYING|UNLICENSE)[\w.\-]*$", 3)
    if not found:
        a.say("No license file was found at the top of this repository.")
    for f in found:
        first = next((ln.strip() for ln in a.g.source(f).decode("utf-8", "replace").splitlines() if len(ln.strip()) > 8), "")
        a.say(f"{path_code(f.path)} {a.cite(f.path, 1, 5, f.path)} begins with “{prose(first[:140])}”.")


def dependencies(a: Answer, q: str) -> None:
    ov = a.g.v.overview
    manifests = find_files(a.g, r"(^|/)(package\.json|composer\.json|requirements[\w.\-]*\.txt|pyproject\.toml|Cargo\.toml|go\.mod|Gemfile|pom\.xml|build\.gradle(\.kts)?|[\w.]+\.csproj)$", 12)
    manifests = [f for f in manifests if not f.is_test]
    manifests = [f for f in manifests if not is_secondary(f.path)] or manifests
    if ov["frameworks"]:
        a.say(f"It builds on {join(ov['frameworks'][:10])}.")
    if ov["packages"]:
        a.say(f"The outside packages imported most are {join([code(p['name']) for p in ov['packages'][:12]])}.")
    if manifests:
        a.say(f"They are declared in {join([path_code(f.path) + ' ' + a.cite(f.path, 1, max(1, f.lines), f.path) for f in manifests[:5]])}.")
    if not a.parts:
        a.say("No dependency manifest and no import of an outside package was recognised.")


def languages(a: Answer, q: str) -> None:
    ov = a.g.v.overview
    a.say("By lines of code: " + join([f"{x['name']} {x['share']:.0%}" if x["share"] >= 0.01 else f"{x['name']} under 1%" for x in ov["languages"][:6]]) + "." if ov["languages"] else "No programming language was recognised.")
    if ov["key_files"]:
        k = ov["key_files"][0]["path"]
        a.say(f"The most connected file is {path_code(k)} {a.cite(k, 1, 20, k)}.")


def tests(a: Answer, q: str) -> None:
    g = a.g
    rows = list(g.db.scalars(select(File).where(File.version_id == g.v.id, File.is_test.is_(True), File.parsed.is_(True)).order_by(File.lines.desc())))
    if not rows:
        a.say("No test files were recognised by their names or folders.")
        return
    folders: dict[str, int] = {}
    for f in rows:
        top = f.path.rpartition("/")[0] or "(top level)"
        folders[top] = folders.get(top, 0) + 1
    a.say(f"{count(len(rows), 'test file was', 'test files were')} recognised by their names and folders, mostly in {join([path_code(k) for k in sorted(folders, key=lambda k: -folders[k])[:3]])}.")
    a.say("The largest are:")
    a.rows([f"{path_code(f.path)} {a.cite(f.path, 1, min(f.lines, 30) or 1, f.path)}: {prose(f.summary)}" for f in rows[:6]])
    a.say("How much of the code they cover is only known by running them.")


def instructions(a: Answer, q: str) -> None:
    """Point at the headings of the README that deal with installing and running."""
    g = a.g
    rows = []
    for f in find_files(g, r"^(readme|install|contributing|development|getting.?started|building)[\w.\-]*\.(md|rst|txt|markdown|adoc)$", 5):
        lines = g.source(f).decode("utf-8", "replace").splitlines()
        heads = [i for i, ln in enumerate(lines) if re.match(r"#{1,5}\s+\S", ln) or i + 1 < len(lines) and ln.strip() and re.fullmatch(r"[=\-~]{3,}\s*", lines[i + 1])]
        for k, i in enumerate(heads):
            title = lines[i].strip("# ").strip()
            if re.search(r"\b(install\w*|set ?up|quick ?start|getting started|usage|run\w*|build\w*|develop\w*|deploy\w*)\b", title, re.I) and len(title) < 90:
                end = heads[k + 1] if k + 1 < len(heads) else min(len(lines), i + 40)
                steps = [ln.strip().lstrip("$ ").strip() for ln in lines[i:end] if re.match(r"\s*(\$ |(?:npm|npx|yarn|pnpm|pip|uv|cargo|go|docker|make|mvn|gradle|\./\w+|bundle|composer|php|python\d?|brew|git clone)\b[ \w])", ln)]
                rows.append(f"**{prose(title)}** in {path_code(f.path)} {a.cite(f.path, i + 1, end, title)}" + (f": {join([code(s, 80) for s in steps[:3]])}" if steps else ""))
    if rows:
        a.say("The documentation covers this here:")
        a.rows(rows[:7])
    entries = [e for e in g.v.overview["entry_points"] if not is_secondary(e["file"])][:3]
    if entries:
        a.say("When it runs, it starts in " + join([f"{path_code(e['file'])} {a.cite(e['file'], e['line'], e['line'] + 10, e['file'])}" for e in entries]) + ".")
    if not a.parts:
        a.say("No instructions for installing or running it were found in the README, and no program entry point was recognised.")


HANDLERS = {"overview": overview, "architecture": architecture, "connect": connect, "history": history, "judgement": judgement, "license": license_, "dependencies": dependencies, "languages": languages, "tests": tests, "instructions": instructions}

__all__ = ["HANDLERS", "find_files", "main_modules", "pages"]
