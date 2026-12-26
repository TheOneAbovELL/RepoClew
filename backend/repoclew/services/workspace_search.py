"""One search over all repositories of a project, with one ranked list for each kind of thing.

Names come from the index and from the stored summaries, which is quick. Text has to be read, so it gets a time limit.
"""

from __future__ import annotations

import re
import time
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import File, Project, Relationship, Symbol
from . import offers, textsearch, workspace
from .navigation import rank_of, ranked_symbols
from .workspace import Member, Places

KINDS = ("symbol", "file", "endpoint", "data", "event", "setting", "package", "text")
TEXT_SECONDS, TEXT_ALONE = 0.6, 2.5  # beside the other kinds, and when only text is asked for
WAIT = 0.5  # seconds for a summary that is not made yet
MAX_TEXT_FILES = 60_000


def _escaped(q: str) -> str:
    return re.sub(r"([%_\\])", r"\\\1", q)


def _rank(name: str, q: str) -> int | None:
    """Like the rank of a symbol. For addresses and dotted names, the last part counts as well."""
    best = rank_of(name, q)
    for part in re.split(r"[/.:]", name) if best is None or best > 1 else ():
        r = rank_of(part, q.strip("/")) if part else None
        if r is not None and (best is None or r + 1 < best):
            best = r + 1
    return best


class _Search:
    def __init__(self, db: Session, project: Project, all_: list[Member], q: str, limit: int):
        self.db, self.project, self.q, self.limit = db, project, q, limit
        self.all = [m for m in all_ if m.version is not None]
        self.places = Places(db, self.all)
        self.limits: list[str] = []
        self.links = workspace.known(project.id, all_)
        self.across: Counter = Counter()
        for x in self.links["links"] if self.links else ():
            for side, end in (("from", "source"), ("to", "target")):
                p = x[end]
                self.across[(x[side], p["id"])] += bool(p["id"])
                self.across[(x[side], p["path"], p["line"])] += 1
        if self.links is None and len(all_) > 1:
            self.limits.append("The connections between the repositories are not worked out yet, so their number is missing. Open the connections once.")

    def item(self, m: Member, title: str, note: str, path: str, line: int, sid: int | None = None, text: str | None = None, symbol: dict | None = None) -> dict:
        return {"repository": m.ref, "title": title, "note": note, "path": path, "line": line, "text": text if text is not None else self.places.text(m.repo.id, path, line) if path else "", "symbol": symbol if symbol is not None else self.places.symbol(m.repo.id, sid),
                "used_by": 0, "across": self.across[(m.repo.id, sid)] if sid else self.across[(m.repo.id, path, line)]}

    # -- names in the index ------------------------------------------------------------
    def symbols(self) -> tuple[int, list[dict]]:
        total, rows = 0, []
        for m in self.all:
            g = self.places.graphs[m.repo.id]
            n = self.db.scalar(select(func.count()).select_from(Symbol).where(Symbol.version_id == g.v.id, Symbol.kind.not_in({"key", "selector"}), Symbol.name.ilike(f"%{_escaped(self.q)}%", escape="\\")))
            found = ranked_symbols(g, self.q, self.limit)
            total += max(n, len(found))
            for i, s in enumerate(found):
                f = g.file(s["path"]) if s["path"] not in {x.path for x in g._files.values()} else next(x for x in g._files.values() if x.path == s["path"])
                rows.append(((rank_of(s["name"], self.q) or 0, s["test"], -f.importance, len(s["name"]), i), m, s))
        rows.sort(key=lambda r: (*r[0], r[1].repo.name))
        rows = rows[:self.limit]
        ids = [s["id"] for _, _, s in rows]
        used = dict(self.db.execute(select(Relationship.dst_symbol_id, func.count(func.distinct(Relationship.src_symbol_id))).where(Relationship.dst_symbol_id.in_(ids), Relationship.kind != "tests").group_by(Relationship.dst_symbol_id)).all()) if ids else {}
        return total, [self.item(m, s["name"], s["summary"] or s["kind"], s["path"], s["start"], s["id"], s["signature"], s) | {"used_by": used.get(s["id"], 0)} for _, m, s in rows]

    def files(self) -> tuple[int, list[dict]]:
        parts, total, rows = [_escaped(p) for p in self.q.split() if p], 0, []
        name = self.q.lower().rsplit("/", 1)[-1]
        for m in self.all:
            where = (File.version_id == m.version.id, *(File.path.ilike(f"%{p}%", escape="\\") for p in parts))
            total += self.db.scalar(select(func.count()).select_from(File).where(*where))
            for path, summary, test, weight in self.db.execute(select(File.path, File.summary, File.is_test, File.importance).where(*where).order_by(func.length(File.path)).limit(200)):
                base = path.lower().rsplit("/", 1)[-1]
                rows.append(((base != name and base.rsplit(".", 1)[0] != name, name not in base, test, -weight, len(path), path), m, path, summary))
        rows.sort(key=lambda r: (r[0], r[1].repo.name))
        return total, [self.item(m, path, summary, path, 1, text="") for _, m, path, summary in rows[:self.limit]]

    # -- what the summaries hold ----------------------------------------------------------
    def summaries(self, wanted: set[str]) -> dict[str, tuple[int, list[dict]]]:
        found: dict[str, list[tuple]] = {k: [] for k in KINDS if k in wanted and k not in ("symbol", "file", "text")}
        until, late = time.monotonic() + WAIT, []
        method, _, route = self.q.partition(" ")
        route = route.strip() if method.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE", "ANY") and route else ""

        def add(kind: str, m: Member, name: str, note: str, p: dict, title: str = "") -> None:
            r = _rank(name, self.q)
            if r is None and kind == "endpoint" and self.q.strip("/").lower() in name.lower():
                r = 5
            if r is not None:
                found[kind].append(((r, len(name), name.lower()), m, title or name, note, p))

        for m in self.all if found else ():
            offer = offers.of(m.repo.id, m.version.id, until)
            if offer is None:
                late.append(m.repo.name)
                continue
            if "endpoint" in found:
                for e in offer["endpoints"]:
                    if route:
                        if e["method"] in (method.upper(), "ANY", "ALL") and route.strip("/").lower() in e["route"].lower():
                            found["endpoint"].append(((e["route"].strip("/").lower() != route.strip("/").lower(), len(e["route"]), e["route"]), m, f"{e['method']} {e['route']}", e["doubt"], e))
                    else:
                        add("endpoint", m, e["route"], e["doubt"], e, f"{e['method']} {e['route']}")
            for t in offer["tables"] if "data" in found else ():
                add("data", m, t["name"], "stored data", t)
            for e in offer["events"] if "event" in found else ():
                add("event", m, e["name"], ("sent" if e["role"] == "send" else "handled") + (f" through {e['broker'][0]}" if e["broker"] else ""), e)
            for s in offer["settings"] if "setting" in found else ():
                add("setting", m, s["name"], {"default": "read here, with a default", "read": "read here", "file": "set here"}[s["how"]], s)
            if "package" in found:
                for p in offer["packages"]:
                    if p["name"]:
                        add("package", m, p["name"], "defined here", p)
                    for name, line, _ in p["needs"]:
                        add("package", m, name, "used here", {"path": p["path"], "line": line})
        if late:
            self.limits.append(f"Addresses, events, settings and packages of {', '.join(late[:10])} are still being prepared.")
        out = {}
        for kind, rows in found.items():
            rows.sort(key=lambda r: (r[0], r[3] == "used here", r[1].repo.name, r[4]["path"], r[4]["line"]))
            self.places.prepare([(m.repo.id, {"id": p.get("id"), "path": p["path"]}) for _, m, _, _, p in rows[:self.limit]])
            out[kind] = len(rows), [self.item(m, title, note, p["path"], p["line"], p.get("id")) for _, m, title, note, p in rows[:self.limit]]
        return out

    # -- text ----------------------------------------------------------------------------------
    def text(self, seconds: float) -> tuple[int, list[dict]]:
        by = {m.version.id: m for m in self.all}
        rows = self.db.execute(select(File.version_id, File.path, File.pack, File.pack_offset, File.pack_length).where(File.version_id.in_(by), File.pack != "").order_by(File.is_test, File.importance.desc(), File.path).limit(MAX_TEXT_FILES)).all() if by else []
        whole, partial, total = [], [], 0
        for found in textsearch.matches(rows, self.q, False, seconds):
            if found is None:
                self.limits.append(f"Reading the text of all files was stopped after {seconds:g} seconds, so there can be more places. Search in one repository, or for text only, to see them.")
                break
            f, lines = found
            total += len(lines)
            for x in lines:
                kept = whole if x["whole"] else partial
                if len(kept) < self.limit:
                    kept.append((by[f.version_id], f.path, x))
            if total >= max(1000, self.limit):
                self.limits.append(f"There are more than {total:,} places with this text. The first ones are listed.")
                break
        return total, [self.item(m, path, "" if x["whole"] else "part of a longer word", path, x["line"], text=workspace.masked(x["text"]), symbol={}) for m, path, x in [*whole, *partial][:self.limit]]


def search(db: Session, project: Project, q: str, kind: str, repository: str, limit: int) -> dict:
    """The answer of ``GET /projects/{id}/search``."""
    all_ = workspace.members(db, project)
    q = q.strip()
    waiting = [m.repo.name for m in all_ if m.version is None and repository in ("", m.repo.id)]
    s = _Search(db, project, all_, q, limit)
    if repository:
        s.all = [m for m in s.all if m.repo.id == repository]
    out = {"q": q, "searched": len(s.all), "waiting": waiting, "groups": [], "limits": s.limits}
    if not q:
        return out
    wanted = {kind} if kind else set(KINDS)
    groups: dict[str, tuple[int, list[dict]]] = {}
    if "symbol" in wanted:
        groups["symbol"] = s.symbols()
    if "file" in wanted:
        groups["file"] = s.files()
    groups |= s.summaries(wanted)
    if "text" in wanted:
        groups["text"] = s.text(TEXT_ALONE if kind == "text" else TEXT_SECONDS)
    out["groups"] = [{"kind": k, "total": groups[k][0], "items": groups[k][1]} for k in KINDS if k in groups and groups[k][1]]
    return out


__all__ = ["KINDS", "search"]
