"""Read-side queries over one repository version: files, symbols, relationships, flows and impact."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from collections.abc import Iterable
from functools import lru_cache
from itertools import islice

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import ASIDE, is_secondary
from ..models import Endpoint, File, Relationship, Repository, RepositoryVersion, Symbol
from ..storage import get_storage, read_chunk
from . import analysis_jobs, owners, textsearch, unresolved

BLIND = "Calls through dynamic code, a framework or reflection may be missing from the index."
# Without declared types, a call on a value often cannot be tied to one definition.
WEAK_RESOLUTION = {"python", "javascript", "jsx", "typescript", "tsx", "ruby", "php", "lua", "r", "bash", "powershell", "dart", "elixir", "perl", "julia"}
JS_FAMILY = {"javascript", "jsx", "typescript", "tsx", "vue", "svelte", "html"}
CONTAINER_KINDS = {"key", "heading", "selector", "element", "section", "stage", "variable"}


class NotFound(LookupError):
    pass


@lru_cache(maxsize=512)
def _blob(pack: str, offset: int, length: int) -> bytes:
    return read_chunk(get_storage(), pack, offset, length)


def plain(t: str) -> str:
    """Documentation markup as plain words: :meth:`~a.b.c` becomes b.c and ``x`` becomes x."""
    t = re.sub(r"\{@\w+\s+([^}]*)\}", r"\1", t)
    t = re.sub(r"</?(?:code|i|b|p|em|strong|tt|pre|br|see|c)\s*/?>", "", t)
    t = re.sub(r"^@author\b[^.]*\.?\s*", "", t)
    if "`" not in t:
        return t
    t = re.sub(r":[a-z:]+:`([^`<]*?)\s*<[^`>]*>`", r"\1", t)
    t = re.sub(r":[a-z:]+:`~(?:[\w.]*\.)?(\w+)`", r"\1", t)
    return re.sub(r"``([^`]*)``", r"`\1`", re.sub(r":[a-z:]+:`[.!]?([^`]*)`", r"`\1`", t))


MAX_FILE_SYMBOLS = 5000  # one file, one request: enough for any file that people read
MAX_FOLLOWED = 5000  # calls read for a hundred functions at a time
MAX_NODES = 120
WHOLE_SECONDS = 0.7  # how much longer a text search looks for whole words once it has enough matches
SEARCH_SECONDS = 3.0  # reading a whole repository for one request stops here and says that it is incomplete


STEPS = ("calls", "requests", "queries", "renders", "publishes")  # what a walk along execution follows
REVERSED = ("guards", "configures")  # the source of these rows influences the target, so a change travels forwards
_OLD_LATER = {"queued to run later in a worker", "same event or queue name"}


def kind_of(e: Relationship) -> str:
    """The kind of a row under its present name. Versions indexed earlier have two kinds under other names."""
    if e.kind == "calls" and e.provenance in _OLD_LATER:
        return "publishes"
    return "handles" if e.kind == "references" and e.provenance == "signal handler" else e.kind


def once(edges: list[Relationship]) -> list[Relationship]:
    """Without ``tests`` rows that repeat what another row between the same two symbols already says."""
    said = {(e.src_symbol_id, e.dst_symbol_id) for e in edges if e.kind != "tests"}
    return [e for e in edges if e.kind != "tests" or (e.src_symbol_id, e.dst_symbol_id) not in said]


def how_sure(conf: float) -> str:
    return "verified" if conf >= 0.95 else "inferred"


class RepoGraph:
    def __init__(self, db: Session, repo: Repository, version: RepositoryVersion):
        self.db, self.repo, self.v = db, repo, version
        self._files: dict[int, File] = {}
        self._symbols: dict[int, Symbol] = {}
        self._after: dict[int, list[Relationship]] = {}
        self._models: list[Symbol] | None = None
        self._asking: set[int] | None = None
        self._purposes: dict[int, dict[str, str]] = {}
        self._handlers: frozenset[int] | None = None

    @classmethod
    def current(cls, db: Session, repo: Repository) -> RepoGraph:
        v = db.get(RepositoryVersion, repo.current_version_id) if repo.current_version_id else None
        if v is None:
            raise NotFound("This repository has not finished indexing yet.")
        return cls(db, repo, v)

    @classmethod
    def readable(cls, db: Session, repo: Repository) -> RepoGraph:
        """The newest version whose files can be read, even while its links are still being worked out."""
        if repo.current_version_id is None:
            v = db.scalar(select(RepositoryVersion).where(RepositoryVersion.repository_id == repo.id, RepositoryVersion.status == "readable").order_by(RepositoryVersion.number.desc()).limit(1))
            if v is not None:
                return cls(db, repo, v)
        return cls.current(db, repo)

    def versions(self) -> list[int]:
        """Numbers of the versions that can be read, oldest first."""
        return sorted(self.db.scalars(select(RepositoryVersion.number).where(RepositoryVersion.repository_id == self.repo.id, RepositoryVersion.status == "ready")))

    def at_version(self, number: int) -> RepoGraph:
        """The same repository at another version."""
        if number == self.v.number:
            return self
        v = self.db.scalar(select(RepositoryVersion).where(RepositoryVersion.repository_id == self.repo.id, RepositoryVersion.number == number, RepositoryVersion.status == "ready"))
        if v is None:
            raise NotFound(f"Version {number} is not stored.")
        return RepoGraph(self.db, self.repo, v)

    def file_table(self) -> dict[str, tuple]:
        """path -> (id, digest, language, whether it is a test) for all files, without loading them."""
        return {p: (i, sha, lang, test) for i, p, sha, lang, test in self.db.execute(select(File.id, File.path, File.sha, File.language, File.is_test).where(File.version_id == self.v.id))}

    def shapes(self, file_ids: list[int], limit: int) -> list:
        """The columns of functions and types that are needed to recognise them in another version."""
        self.load_files(file_ids)
        cols = (Symbol.id, Symbol.file_id, Symbol.parent_id, Symbol.name, Symbol.kind, Symbol.start_line, Symbol.end_line, Symbol.signature, Symbol.params)
        return list(self.db.execute(select(*cols).where(Symbol.file_id.in_(file_ids), Symbol.kind.not_in(CONTAINER_KINDS)).order_by(Symbol.file_id, Symbol.start_line, Symbol.id).limit(limit)))

    # -- basics ---------------------------------------------------------------
    def file(self, path: str) -> File:
        f = self.db.scalar(select(File).where(File.version_id == self.v.id, File.path == path))
        if f is None:
            raise NotFound(f"There is no file “{path}” in this version.")
        self._files[f.id] = f
        return f

    def file_by_id(self, fid: int) -> File:
        if fid not in self._files:
            self.load_files([fid])
        return self._files[fid]

    def load_files(self, ids: Iterable[int | None]) -> None:
        need = sorted({i for i in ids if i} - self._files.keys())
        for i in range(0, len(need), 500):
            self._files.update({f.id: f for f in self.db.scalars(select(File).where(File.id.in_(need[i:i + 500])))})

    def load(self, ids: Iterable[int | None]) -> dict[int, Symbol]:
        """Fetch symbols, and the files they are in, with few queries. Later lookups are answered from memory."""
        want = {i for i in ids if i}
        need = sorted(want - self._symbols.keys())
        for i in range(0, len(need), 500):
            self._symbols.update({s.id: s for s in self.db.scalars(select(Symbol).where(Symbol.id.in_(need[i:i + 500]), Symbol.version_id == self.v.id))})
        out = {i: self._symbols[i] for i in want if i in self._symbols}
        self.load_files(s.file_id for s in out.values())
        return out

    def source(self, f: File) -> bytes:
        return _blob(f.pack, f.pack_offset, f.pack_length) if f.pack else b""

    def lines(self, f: File, start: int, end: int) -> str:
        return "\n".join(self.source(f).decode("utf-8", "replace").splitlines()[max(0, start - 1): end])

    def symbol(self, sid: int) -> Symbol:
        s = self._symbols.get(sid) or self.load([sid]).get(sid)
        if s is None:
            raise NotFound("That symbol is not in this version.")
        return s

    def symbols_in(self, f: File, *where, limit: int = MAX_FILE_SYMBOLS) -> list[Symbol]:  # noqa: ANN002
        """Symbols of a file in reading order. Narrow it with conditions: a generated file can hold tens of thousands."""
        return list(self.db.scalars(select(Symbol).where(Symbol.file_id == f.id, *where).order_by(Symbol.start_line, Symbol.id).limit(limit)))

    def outline(self, f: File) -> tuple[list[Symbol], bool]:
        """(symbols in reading order, whether some were left out). The largest scopes are kept."""
        rows = list(self.db.scalars(select(Symbol).where(Symbol.file_id == f.id).order_by((Symbol.end_line - Symbol.start_line).desc(), Symbol.id).limit(MAX_FILE_SYMBOLS + 1)))
        return sorted(rows[:MAX_FILE_SYMBOLS], key=lambda s: (s.start_line, s.id)), len(rows) > MAX_FILE_SYMBOLS

    def ref(self, s: Symbol) -> dict:
        return {"id": s.id, "name": s.name, "kind": s.kind, "path": self.file_by_id(s.file_id).path, "start": s.start_line, "end": s.end_line, "summary": plain(s.summary),
                "summary_source": s.summary_source, "signature": s.signature, "test": self.in_test(s)} | ({"callback": s.meta["callback"]} if s.meta and s.meta.get("callback") else {})  # its name is a title: test, event or middleware

    def enclosing(self, f: File, start: int, end: int) -> list[Symbol]:
        """Symbols around a range, innermost first."""
        rows = self.db.scalars(select(Symbol).where(Symbol.file_id == f.id, Symbol.start_line <= start, Symbol.end_line >= end, Symbol.kind.not_in({"key", "variable"})).order_by(Symbol.end_line - Symbol.start_line, Symbol.id.desc()).limit(100))
        return sorted(rows, key=lambda s: (s.end_line - s.start_line, -s.id))

    def find(self, name: str, limit: int = 8) -> list[Symbol]:
        q = select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == self.v.id, func.lower(Symbol.name) == name.lower(), Symbol.kind.not_in(CONTAINER_KINDS))
        return list(self.db.scalars(q.order_by(File.is_test, File.importance.desc()).limit(limit)))

    # -- edges ----------------------------------------------------------------
    def edges(self, *where, limit: int = 400) -> list[Relationship]:  # noqa: ANN002
        return list(self.db.scalars(select(Relationship).where(Relationship.version_id == self.v.id, *where).order_by(Relationship.confidence.desc(), Relationship.line).limit(limit)))

    def handlers(self) -> frozenset[int]:
        """Functions that answer a web request, asked once."""
        if self._handlers is None:
            rows = self.db.execute(select(Endpoint.symbol_id, Endpoint.line, Endpoint.file_id, Symbol.file_id, Symbol.name_line, Symbol.end_line).join(Symbol, Symbol.id == Endpoint.symbol_id).where(Endpoint.version_id == self.v.id).limit(20_000))
            # a function that registers a route in its body, such as create_app, is not the one that answers
            self._handlers = frozenset(sid for sid, line, at, home, first, last in rows if at != home or not first < line <= last)
        return self._handlers

    def request_parameters(self, s: Symbol) -> set[str]:
        """Parameters of a handler that the framework fills from the request."""
        if s.id not in self.handlers():
            return set()
        out: set[str] = set()
        for e in self.endpoints_of([s.id]):
            named = set(re.findall(r"\{(\w+)\}", e.path))
            if re.search(r"(?i)fastapi|spring|jax|asp\.?net|nest|micronaut|quarkus|ktor", e.framework):
                service = re.compile(r"(?i)^(req|request|res|resp|response|w|r|ctx|context|next|model|session|db|result|bindingresult|redirectattributes|pageable|locale|principal|background_tasks|cancellationtoken|logger)$")
                own = (s.meta or {}).get("types") or {}
                named |= {p for p in s.params if not service.match(p) and own.get(p) not in ("Depends", "Session", "AsyncSession", "Model", "BindingResult", "RedirectAttributes", "HttpServletRequest", "HttpServletResponse", "Request", "Response")}
            out |= {p for p in s.params if re.sub(r"^[$@*]+", "", p) in named}
        return out

    def named(self, names: Iterable[str], limit: int = 2000) -> dict[str, list[Symbol]]:
        """Functions and types with exactly these names. Unlike ``find`` it uses the index on the name, so it is quick for many."""
        out: dict[str, list[Symbol]] = defaultdict(list)
        want = sorted(set(names))
        for i in range(0, len(want), 500):
            for s in self.db.scalars(select(Symbol).where(Symbol.version_id == self.v.id, Symbol.name.in_(want[i:i + 500]), Symbol.kind.not_in(CONTAINER_KINDS)).order_by(Symbol.id).limit(limit)):
                self._symbols.setdefault(s.id, s)
                out[s.name].append(s)
        return out

    def notes(self, paths: Iterable[str], most: int = 3) -> list[str]:
        """What is known about the analysis of these files: generated, copied from elsewhere, stopped. For ``limits``."""
        want = sorted(set(paths))[:1000]
        rows = [r for i in range(0, len(want), 500) for r in self.db.execute(select(File.path, File.note).where(File.version_id == self.v.id, File.path.in_(want[i:i + 500]), File.note != "").limit(50))]
        out = [f"{p}: {note}" for p, note in rows[:most]]
        return [*out, f"{len(rows) - most} more files here were not analysed completely."] if len(rows) > most else out

    def members(self, type_ids: Iterable[int], limit: int) -> list[Symbol]:
        """What these types contain directly."""
        types = self.load(type_ids)  # a member is always in the file of its type, which the index can use
        rows = list(self.db.scalars(select(Symbol).where(Symbol.file_id.in_({s.file_id for s in types.values()}), Symbol.parent_id.in_(types)).order_by(Symbol.id).limit(limit)))
        self._symbols.update({s.id: s for s in rows})
        return rows

    def arriving(self, file_ids: Iterable[int], limit: int) -> tuple[list[Relationship], bool]:
        """(rows that lead from other files into these, whether some were left out)."""
        ids, out = sorted(file_ids), []
        inside = set(ids)
        for i in range(0, len(ids), 500):
            rows = self.edges(Relationship.dst_file_id.in_(ids[i:i + 500]), limit=limit * 4)
            out += [e for e in rows if e.src_file_id not in inside]
            if len(rows) >= limit * 4 or len(out) >= limit:
                return out[:limit], True
        return out, False

    def leaving(self, file_ids: Iterable[int], kinds: tuple[str, ...], limit: int) -> list[Relationship]:
        """Rows of these kinds that lead from these files to others."""
        ids = sorted(file_ids)
        inside = set(ids)
        rows = [e for i in range(0, len(ids), 500) for e in self.edges(Relationship.src_file_id.in_(ids[i:i + 500]), Relationship.kind.in_(kinds), limit=limit)]
        return [e for e in rows if e.dst_file_id not in inside][:limit]

    def settings_of(self, symbol_ids: Iterable[int], file_ids: Iterable[int] = (), limit: int = 200) -> list[dict]:
        """Settings and environment variables that these functions, or the top level of these files, read. With the place that sets them, when there is one."""
        ids, files = sorted(set(symbol_ids))[:900], sorted(set(file_ids))[:900]
        rows = self.edges(or_(Relationship.dst_symbol_id.in_(ids), and_(Relationship.dst_symbol_id.is_(None), Relationship.dst_file_id.in_(files))), Relationship.kind == "configures", limit=limit)
        self.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
        self.load_files(i for e in rows for i in (e.src_file_id, e.dst_file_id))
        out = []
        for e in rows:
            src = self._symbols.get(e.src_symbol_id) if e.src_symbol_id else None
            own = src is None and e.src_file_id == e.dst_file_id  # nothing describes it: the row stands at the reader
            out.append({"name": src.name if src is not None else e.label, "path": self.file_by_id(e.src_file_id).path, "line": e.line, "described": not own, "read_by": self.ref(self.symbol(e.dst_symbol_id)) if e.dst_symbol_id else {}, "read_in": self.file_by_id(e.dst_file_id).path, "how": e.provenance, "certainty": how_sure(e.confidence)})
        return out

    def files_under(self, path: str, limit: int) -> list[File]:
        """The file with this path, or the files below this folder."""
        exact = self.db.scalar(select(File).where(File.version_id == self.v.id, File.path == path))
        if exact is not None:
            rows = [exact]
        else:  # "0" is the character after "/", so this is a range that the index on the path can answer
            below = (File.path >= path + "/", File.path < path + "0") if path else ()
            rows = list(self.db.scalars(select(File).where(File.version_id == self.v.id, *below).order_by(File.path).limit(limit)))
        self._files.update({f.id: f for f in rows})
        return rows

    def symbols_of(self, file_ids: Iterable[int], limit: int) -> list[int]:
        """Functions and types in these files, by id."""
        ids, out = sorted(file_ids), []
        for i in range(0, len(ids), 500):
            out += self.db.scalars(select(Symbol.id).where(Symbol.file_id.in_(ids[i:i + 500]), Symbol.kind.not_in(CONTAINER_KINDS)).limit(limit - len(out)))
            if len(out) >= limit:
                break
        return out

    def link(self, e: Relationship, outgoing: bool) -> dict:
        sid, fid = (e.dst_symbol_id, e.dst_file_id) if outgoing else (e.src_symbol_id, e.src_file_id)
        f = self.file_by_id(fid)
        out = {"kind": kind_of(e), "line": e.line, "at": self.file_by_id(e.src_file_id).path, "confidence": e.confidence, "certainty": how_sure(e.confidence), "provenance": e.provenance, "label": e.label}
        if sid:
            out |= {"symbol": self.ref(self.symbol(sid))}
        else:
            out |= {"symbol": None, "file": f.path, "summary": f.summary, "test": f.is_test}
        return out

    def links(self, edges: list[Relationship], outgoing: bool) -> list[dict]:
        self.load(e.dst_symbol_id if outgoing else e.src_symbol_id for e in edges)
        self.load_files(i for e in edges for i in (e.src_file_id, e.dst_file_id))
        return [self.link(e, outgoing) for e in edges]

    def _with_members(self, s: Symbol) -> list[int]:
        if s.kind in FUNCTION_KINDS:
            return [s.id]
        ids, frontier = [s.id], [s.id]
        while frontier and len(ids) < 1000:
            frontier = list(self.db.scalars(select(Symbol.id).where(Symbol.file_id == s.file_id, Symbol.parent_id.in_(frontier)).limit(1000)))
            ids += frontier
        return ids

    def callers(self, s: Symbol) -> list[Relationship]:
        ids = self._with_members(s)
        return once([e for e in self.edges(Relationship.dst_symbol_id.in_(ids)) if e.src_symbol_id not in ids or e.src_symbol_id is None])

    def callees(self, s: Symbol) -> list[Relationship]:
        ids = self._with_members(s)
        return once([e for e in self.edges(Relationship.src_symbol_id.in_(ids)) if e.dst_symbol_id not in ids])

    def mentions(self, s: Symbol, limit: int = 12) -> dict:
        """Places that contain a symbol's name as a word, tests first. A mention is a hint, not a relationship."""
        owner = self.load([s.parent_id]).get(s.parent_id) if s.kind == "constructor" and s.parent_id else None
        name = (owner or s).name
        if len(name) < 3 or not re.fullmatch(r"[\w$?!]+", name):
            return {"places": [], "complete": False}
        home = self.file_by_id(s.file_id)
        family = JS_FAMILY if home.language in JS_FAMILY else {"c", "cpp"} if home.language in ("c", "cpp") else {home.language}
        rx = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
        rows = self.db.execute(select(File.id, File.path, File.is_test, File.pack, File.pack_offset, File.pack_length).where(File.version_id == self.v.id, File.pack != "", File.language.in_(family)).order_by(File.is_test.desc(), File.importance.desc(), File.path))
        places: list[dict] = []
        for found in textsearch.matches(rows, name, True, SEARCH_SECONDS):
            if found is None or len(places) >= limit:
                return {"places": places, "complete": False}
            f, lines = found
            hit = next((x["line"] for x in lines if rx.search(x["text"]) and not (f.id == home.id and s.start_line <= x["line"] <= s.end_line)), None)
            if hit is not None:  # the first place in each file is enough to look at it
                places.append({"path": f.path, "line": hit, "test": f.is_test, "certainty": "inferred"})
        return {"places": places, "complete": True}

    def weakly_resolved(self, f: File) -> bool:
        return f.language in WEAK_RESOLUTION or f.has_errors or not f.parsed

    def endpoints_of(self, symbol_ids: list[int] | None = None, file_id: int | None = None) -> list[Endpoint]:
        """Endpoints of the program itself first, then those in examples. Without a filter, endpoints that tests define are left out."""
        q = select(Endpoint).where(Endpoint.version_id == self.v.id)
        if symbol_ids is not None:
            q = q.where(Endpoint.symbol_id.in_(symbol_ids))
        if file_id is not None:
            q = q.where(Endpoint.file_id == file_id)
        if symbol_ids is None and file_id is None:
            q = q.join(File, File.id == Endpoint.file_id).where(File.is_test.is_(False))
        rows = list(self.db.scalars(q.order_by(Endpoint.path, Endpoint.method).limit(2000)))
        self.load_files(e.file_id for e in rows)
        return sorted(rows, key=lambda e: is_secondary(self.file_by_id(e.file_id).path))

    def endpoint_ref(self, e: Endpoint) -> dict:
        return {"id": e.id, "method": e.method, "path": e.path, "file": self.file_by_id(e.file_id).path, "line": e.line, "framework": e.framework, "handler": e.handler, "symbol_id": e.symbol_id, "certainty": how_sure(e.confidence), "note": e.doubt}

    def blind(self, s: Symbol) -> str:
        """What a list of callers of ``s`` cannot contain: counted where the linker knows it, otherwise the general remark."""
        return unresolved.of_symbol(self.repo.id, self.v.id, s)["text"] or BLIND

    def purposes(self, f: File) -> dict[str, str]:
        """Documented purpose of the functions a file calls and defines, by name, where the name is not ambiguous."""
        if f.id not in self._purposes:
            called = select(Symbol.name, Symbol.summary).join(Relationship, Relationship.dst_symbol_id == Symbol.id).where(Relationship.src_file_id == f.id, Relationship.confidence >= 0.95, Symbol.summary_source == "documentation").distinct().limit(500)
            own = select(Symbol.name, Symbol.summary).where(Symbol.file_id == f.id, Symbol.summary_source == "documentation").limit(500)
            texts: dict[str, set[str]] = defaultdict(set)
            for name, text in [*self.db.execute(called), *self.db.execute(own)]:
                texts[name].add(plain(text))
            self._purposes[f.id] = {name: next(iter(x)) for name, x in texts.items() if len(x) == 1}
        return self._purposes[f.id]

    # -- context for a selection ---------------------------------------------
    def context(self, path: str, start: int, end: int) -> dict:
        f = self.file(path)
        around = self.enclosing(f, start, end)
        inside = self.symbols_in(f, Symbol.start_line >= start, Symbol.end_line <= end, Symbol.kind.not_in(("key", "variable")), limit=300)
        focus = around[0] if around else inside[0] if len(inside) == 1 else None
        used = self.links(once(self.edges(Relationship.src_file_id == f.id, Relationship.line >= start, Relationship.line <= end, Relationship.kind != "imports")), True)
        if focus is not None and not used and (focus.start_line, focus.end_line) == (start, end):
            used = self.links(self.callees(focus), True)
        used_by = self.links(self.callers(focus), False) if focus is not None else []
        imports = self.links(self.edges(Relationship.src_file_id == f.id, Relationship.kind == "imports"), True)
        imported_by = self.links(self.edges(Relationship.dst_file_id == f.id, Relationship.kind == "imports"), False)
        folder = path.rpartition("/")[0]
        module = max((m for m in self.v.overview.get("modules", []) if folder == m["path"] or folder.startswith(m["path"] + "/") or not m["path"]), key=lambda m: len(m["path"]), default=None)
        ids = [s.id for s in around] or [s.id for s in inside]
        return {"file": {"path": f.path, "summary": f.summary, "language": f.language, "test": f.is_test, "lines": f.lines, "owner": owners.owner_of(self, f.path)}, "module": module and {k: module[k] for k in ("path", "name", "summary", "layer", "files")},
                "enclosing": [self.ref(s) for s in around], "inside": [self.ref(s) for s in inside[:30]], "focus": self.ref(focus) if focus is not None else None,
                "uses": used[:60], "used_by": used_by[:60], "imports": imports[:60], "imported_by": imported_by[:60], "endpoints": [self.endpoint_ref(e) for e in self.endpoints_of(ids)] if ids else []}

    # -- impact ---------------------------------------------------------------
    def impact(self, s: Symbol, depth: int = 7, limit: int = 250) -> dict:
        """What a change to a symbol can reach, and why."""
        from . import impact

        return impact.of_symbol(self, s, depth, limit)

    def impact_of_path(self, path: str) -> dict:
        """The same for a file or a folder."""
        from . import impact

        return impact.of_path(self, path)

    # -- inside one function ------------------------------------------------------
    def _function(self, f: File, about: dict | None) -> dict:
        """The indexed symbol for a function found in the syntax tree, or the closest one around it."""
        if about is None:
            return {}
        rows = self.symbols_in(f, Symbol.start_line <= about["start"], Symbol.end_line >= about["end"], Symbol.kind.not_in(CONTAINER_KINDS))
        exact = [s for s in rows if s.kind in FUNCTION_KINDS and (s.name == about["name"] or (s.start_line, s.end_line) == (about["start"], about["end"]))]
        s = min(exact or rows, key=lambda s: (s.end_line - s.start_line, s.kind not in FUNCTION_KINDS), default=None)
        if s is None:
            return {"id": None, "name": about["name"] or "unnamed function", "kind": "function", "path": f.path, "start": about["start"], "end": about["end"], "summary": "", "summary_source": "none", "signature": "", "test": f.is_test}
        return self.ref(s)

    def control_flow(self, path: str, line: int) -> dict:
        f = self.file(path)
        r = analysis_jobs.control_flow(self, f, line)
        return {"supported": r["supported"], "reason": r["reason"], "symbol": self._function(f, r.pop("function")), **{k: r[k] for k in ("complexity", "truncated", "notes", "nodes", "edges")}}

    def data_flow(self, path: str, line: int, name: str) -> dict:
        f = self.file(path)
        r = analysis_jobs.data_flow(self, f, line, name)
        symbol = self._function(f, r["function"])
        crossings = self._leaving(f, r) + (self._arriving(symbol["id"], r) if symbol.get("id") and r["parameter"] is not None and symbol["name"] == r["function"]["name"] else [])
        return {"supported": r["supported"], "reason": r["reason"], "symbol": symbol, "name": r["name"], "notes": r["notes"], "definitions": r["definitions"], "uses": r["uses"], "links": r["links"], "crossings": crossings, "names": r["names"]}

    def in_test(self, s: Symbol) -> bool:
        """In a test file, or in the module for tests that Rust keeps beside the code."""
        f = self.file_by_id(s.file_id)
        if f.is_test or f.language != "rust":
            return f.is_test
        while s.parent_id and (s := self.load([s.parent_id]).get(s.parent_id)):
            if s.kind == "module" and s.name in ("tests", "test"):
                return True
        return False

    def _constructor(self, s: Symbol) -> Symbol:
        if s.kind in FUNCTION_KINDS:
            return s
        return self.db.scalar(select(Symbol).where(Symbol.file_id == s.file_id, Symbol.parent_id == s.id, Symbol.kind == "constructor").limit(1)) or s

    def _leaving(self, f: File, r: dict) -> list[dict]:
        """Calls that receive the variable, with the parameter it becomes there."""
        args = r["arguments"]
        if not args:
            return []
        edges = self.edges(Relationship.src_file_id == f.id, Relationship.line.in_({a["line"] for a in args}), Relationship.kind.in_(("calls", "renders", "queries")), Relationship.dst_symbol_id.is_not(None))
        self.load(e.dst_symbol_id for e in edges)
        out: dict[tuple, dict] = {}
        for a in args:
            for e in edges:
                d = self.symbol(e.dst_symbol_id)
                if e.line != a["line"] or d.name != a["callee"] or e.provenance == "passed as a value":
                    continue
                target = self._constructor(d)
                named = a["keyword"] if a["keyword"] in target.params else target.params[a["index"]] if not a["keyword"] and not a["spread"] and a["index"] < len(target.params) else ""
                out.setdefault((a["use"], d.id, named), {"line": a["use"], "direction": "out", "symbol": self.ref(target), "parameter": named, "certainty": how_sure(e.confidence) if named else "inferred"})
        return list(out.values())

    def _arriving(self, sid: int, r: dict, limit: int = 20) -> list[dict]:
        """What callers hand to the parameter. ``line`` is the line of the call in the caller's file."""
        s = self.symbol(sid)
        ids, names = [s.id], {s.name}
        if s.kind == "constructor" and s.parent_id:
            ids.append(s.parent_id)
            names.add(self.symbol(s.parent_id).name)
        edges = [e for e in self.edges(Relationship.dst_symbol_id.in_(ids), Relationship.kind.in_(("calls", "renders")), limit=120) if e.provenance != "passed as a value" and e.src_symbol_id]
        self.load(e.src_symbol_id for e in edges)
        self.load_files(e.src_file_id for e in edges)
        edges.sort(key=lambda e: (self.file_by_id(e.src_file_id).is_test, -e.confidence, e.line))
        out, files, calls = [], set(), []
        for e in edges[:limit]:
            src = self.file_by_id(e.src_file_id)
            files.add(src.id)
            if len(files) > 10:
                break
            calls.append((src, e.line, names, r["parameter"], r["name"].lstrip("$")))
        given, _ = analysis_jobs.arguments(self, calls)
        for e, texts in zip(edges, given, strict=False):
            for text in texts[:2]:
                out.append({"line": e.line, "direction": "in", "symbol": self.ref(self.symbol(e.src_symbol_id)), "parameter": r["name"], "certainty": how_sure(e.confidence), "text": text})
        return out

    def trace(self, path: str, line: int, name: str, direction: str) -> dict:
        """A value followed between functions."""
        from . import trace

        return trace.trace(self, path, line, name, direction)

    # -- execution flow ---------------------------------------------------------
    def flow(self, s: Symbol, depth: int = 7, limit: int = 60, detail: bool = True) -> dict:
        """What can happen when ``s`` runs, inferred from source. Nothing is executed. ``detail`` adds conditions, guards and answers."""
        count = 0
        self._follow([s.id], False)

        def visit(sym: Symbol, edge: Relationship | None, level: int, path: frozenset[int]) -> dict:
            nonlocal count
            count += 1
            f = self.file_by_id(sym.file_id)
            eps = [e for e in self.endpoints_of([sym.id])] if edge is not None and edge.kind == "requests" or level == 0 else []
            node = {"symbol": self.ref(sym), "via": kind_of(edge) if edge is not None else "start", "line": edge.line if edge is not None else sym.start_line, "at": self.file_by_id(edge.src_file_id).path if edge is not None else f.path,
                    "confidence": edge.confidence if edge is not None else 1.0, "certainty": how_sure(edge.confidence) if edge is not None else "verified", "provenance": edge.provenance if edge is not None else "",
                    "label": edge.label if edge is not None else "", "endpoint": self.endpoint_ref(eps[0]) if eps else None, "stage": self._stage(sym, f, edge, bool(eps)), "children": [], "cut": ""}
            if sym.meta.get("model") or edge is not None and edge.kind == "queries":
                return node
            if sym.id in path:
                node["cut"] = "Calls itself again (recursion)"
                return node
            if level >= depth or count > limit:
                node["cut"] = "Continues further; open it to keep following"
                return node
            ids = self._with_members(sym) if sym.kind in {"class", "struct"} and level == 0 else [sym.id]
            self._follow(ids, False)
            out = [e for i in ids for e in self._after[i]]
            out = sorted(out, key=lambda e: (kind_of(e) == "publishes", e.line))[:2 * limit]  # what runs later comes last
            self.load(e.dst_symbol_id for e in out)
            if level + 1 < depth:
                self._follow([e.dst_symbol_id for e in out][:12], False)  # one query for the next children instead of one each
            done = set()
            for e in out:
                if e.dst_symbol_id and e.dst_symbol_id not in done and count <= limit:
                    done.add(e.dst_symbol_id)
                    node["children"].append(visit(self.symbol(e.dst_symbol_id), e, level + 1, path | {sym.id}))
            return node

        tree = visit(s, None, 0, frozenset())
        upstream = []
        cur, seen = s, {s.id}
        for _ in range(6):  # walk back to whatever starts this, preferring the surest single caller
            back = [e for e in self.edges(Relationship.dst_symbol_id == cur.id, Relationship.kind.in_(("calls", "requests", "renders", "publishes"))) if e.src_symbol_id and e.src_symbol_id not in seen]
            self.load_files(e.src_file_id for e in back)
            self.load(e.src_symbol_id for e in back)
            back = [e for e in back if not self.in_test(self.symbol(e.src_symbol_id)) and (is_secondary(self.file_by_id(e.src_file_id).path) <= is_secondary(self.file_by_id(cur.file_id).path))]
            if not back:
                break
            e = back[0]
            prev = self.symbol(e.src_symbol_id)
            upstream.insert(0, self.link(e, False) | {"alternatives": len(back) - 1, "stage": self._stage(prev, self.file_by_id(prev.file_id), None, bool(self.endpoints_of([prev.id])))})
            seen.add(prev.id)
            cur = prev
        out = {"root": tree, "upstream": upstream, "truncated": count > limit, "basis": "static analysis"}
        if not detail:
            return out
        from . import execution

        return execution.enrich(self, s, out)

    def lifecycle(self) -> dict:
        """What happens when the application starts."""
        from . import execution

        return execution.lifecycle(self)

    def _follow(self, ids: Iterable[int | None], targets: bool = True) -> None:
        """Load what these symbols call, and the symbols that are called. Of a symbol with very many calls, the surest are kept."""
        need = sorted({i for i in ids if i} - self._after.keys())
        for i in range(0, len(need), 100):
            part = need[i:i + 100]
            self._after.update({x: [] for x in part})
            q = select(Relationship).where(Relationship.version_id == self.v.id, Relationship.src_symbol_id.in_(part), Relationship.kind.in_(STEPS))
            for e in self.db.scalars(q.order_by(Relationship.confidence.desc(), Relationship.line).limit(MAX_FOLLOWED)):
                if len(self._after[e.src_symbol_id]) < 100:
                    self._after[e.src_symbol_id].append(e)
            if targets:
                self.load(e.dst_symbol_id for x in part for e in self._after[x])

    def _senders(self) -> set[int]:
        """Symbols that send a web request, asked once instead of for each step."""
        if self._asking is None:
            q = select(Relationship.src_symbol_id).where(Relationship.version_id == self.v.id, Relationship.kind == "requests", Relationship.src_symbol_id.is_not(None)).distinct().limit(20_000)
            self._asking = set(self.db.scalars(q))
        return self._asking

    def _stage(self, s: Symbol, f: File, e: Relationship | None, endpoint: bool) -> str:
        if s.meta.get("model") or e is not None and e.kind == "queries":
            return "Database"
        if endpoint or e is not None and e.kind == "requests":
            return "API endpoint"
        if e is not None and (told := {"publishes": "Runs later", "handles": "Event handler", "guards": "Check before", "configures": "Configuration", "tests": "Test"}.get(kind_of(e))):
            return told
        if f.language in ("tsx", "jsx") or e is not None and e.kind == "renders":
            return "Interface"
        if s.id in self._senders():
            return "API request"
        svc = next((x["name"] for x in self.v.overview.get("external", []) if f.path in x["files"]), None)
        return f"Service ({svc})" if svc else "Code"

    def flow_starts(self) -> list[dict]:
        """Good places to start following execution: user actions, endpoints, entry points."""
        found: list[tuple[str, str, int]] = []
        actions = list(self.db.scalars(select(Relationship).join(File, File.id == Relationship.src_file_id).where(Relationship.version_id == self.v.id, Relationship.provenance.like("event handler%"), Relationship.dst_symbol_id.is_not(None), File.is_test.is_(False)).limit(40)))
        eps = [e for e in self.endpoints_of() if e.symbol_id][:120]
        self.load([*(e.dst_symbol_id for e in actions), *(e.symbol_id for e in eps)])
        found += [("User actions", f"{e.label} → {self.symbol(e.dst_symbol_id).name}", e.dst_symbol_id) for e in actions]
        found += [("API endpoints", f"{e.method} {e.path}", e.symbol_id) for e in eps]
        doubts = {(f"{e.method} {e.path}", e.symbol_id): e.doubt for e in eps if e.doubt}
        for en in self.v.overview.get("entry_points", []):
            if en["symbol"]:
                hit = self.db.scalar(select(Symbol).join(File, File.id == Symbol.file_id).where(Symbol.version_id == self.v.id, File.path == en["file"], Symbol.name == en["symbol"]).limit(1))
                if hit is not None:
                    found.append(("Program start", f"{en['symbol']}() in {en['file']}", hit.id))
        out = [{"group": group, "title": title, "symbol": self.ref(self.symbol(sid)), "certainty": "inferred" if (title, sid) in doubts else "verified", "note": doubts.get((title, sid), "")} for group, title, sid in found]
        return sorted(out, key=lambda x: is_secondary(x["symbol"]["path"]))  # stable: examples come after the program itself

    # -- search -------------------------------------------------------------------
    def search_symbols(self, q: str, limit: int = 30) -> list[dict]:
        """Symbols by name: the exact name, its start, the start of a word in it, initials of its words, and any part of it."""
        from .navigation import ranked_symbols

        return ranked_symbols(self, q, limit)

    def search_files(self, q: str, limit: int = 30) -> list[dict]:
        parts = [re.sub(r"([%_\\])", r"\\\1", p) for p in q.split() if p]
        rows = self.db.scalars(select(File).where(File.version_id == self.v.id, *(File.path.ilike(f"%{p}%", escape="\\") for p in parts)).order_by(func.length(File.path)).limit(max(limit, 200)))
        name = q.strip().lower().rsplit("/", 1)[-1]
        rows = sorted(rows, key=lambda f: (f.path.lower().rsplit("/", 1)[-1] != name, name not in f.path.lower().rsplit("/", 1)[-1]))[:limit]  # exact names first
        return [{"path": f.path, "language": f.language, "summary": f.summary} for f in rows]

    def search_text(self, q: str, limit: int = 200, regex: bool = False, case: bool = False) -> dict:
        """Literal search through stored source. Regular expressions are not offered: they can be made to hang."""
        rows = self.db.execute(select(File.path, File.language, File.pack, File.pack_offset, File.pack_length).where(File.version_id == self.v.id, File.pack != "").order_by(File.is_test, File.importance.desc(), File.path))
        whole, partial, count, exact, truncated, stop = [], [], 0, 0, False, None
        for found in textsearch.matches(rows, q, case, SEARCH_SECONDS):
            if found is None:
                truncated = True
                break
            f, lines = found
            alone = sum(x["whole"] for x in lines)
            if alone or count < limit:
                (whole if alone else partial).append({"path": f.path, "language": f.language, "matches": lines})
                count += len(lines)
                exact += alone
            if count >= limit:  # enough, but a whole word further on would be worth more than a part of one here
                stop = stop or time.monotonic() + WHOLE_SECONDS
                truncated = True
                if exact >= limit or time.monotonic() > stop:
                    break
        hits, shown = [], 0
        for h in [*whole, *partial]:
            if shown >= limit:
                break
            hits.append(h)
            shown += len(h["matches"])
        return {"files": hits, "file_count": len(hits), "truncated": truncated}

    # -- architecture views -----------------------------------------------------
    def architecture(self, view: str, focus: int | None = None) -> dict:
        ov = self.v.overview
        if view == "system":
            return self._system(ov)
        if view == "modules":
            nodes = [{"id": m["path"] or ".", "label": m["name"], "type": "module", "layer": m["layer"], "detail": m["summary"], "path": (m["key_files"] or [""])[0], "size": m["files"], "meta": f"{m['files']} files · {m['lines']:,} lines"} for m in ov["modules"]]
            links = [{"source": x["source"] or ".", "target": x["target"] or ".", "label": f"{x['count']} {'requests' if x['kind'] == 'requests' else 'imports'}" if x["count"] > 1 else x["kind"].rstrip("s"), "kind": x["kind"], "certainty": "inferred" if x["kind"] == "requests" else "verified"} for x in ov["module_links"]]
            return {"nodes": nodes, "edges": links}
        if view == "calls":
            return self._calls(focus)
        if view == "api":
            return self._api()
        if view == "data":
            return self._data()
        raise NotFound("Unknown view.")

    def _system(self, ov: dict) -> dict:
        layers: dict[str, dict] = {}
        for m in ov["modules"]:
            if m["layer"] in ASIDE:
                continue
            x = layers.setdefault(m["layer"], {"files": 0, "lines": 0, "modules": [], "key": []})
            x["files"] += m["files"]
            x["lines"] += m["lines"]
            x["modules"].append(m["path"] or "(top level)")
            x["key"] += m["key_files"][:1]
        texts = {"Interface": "What people see and click", "API": "Receives requests and sends replies", "Logic": "The rules and calculations", "Data": "What is stored, and how", "Infrastructure": "Building and running it", "Other": "Everything else"}
        nodes = [{"id": f"layer:{k}", "label": k, "type": "layer", "layer": k, "detail": texts.get(k, ""), "meta": f"{x['files']} files · {x['lines']:,} lines", "path": x["key"][0] if x["key"] else "", "items": x["modules"][:6]} for k, x in layers.items()]
        of = {m["path"]: m["layer"] for m in ov["modules"]}
        agg: dict[tuple[str, str, str], int] = defaultdict(int)
        for x in ov["module_links"]:
            a, b = of.get(x["source"]), of.get(x["target"])
            if a in layers and b in layers and a != b:
                agg[(a, b, x["kind"])] += x["count"]
        edges = [{"source": f"layer:{a}", "target": f"layer:{b}", "label": f"{n} {'request' if k == 'requests' else 'import'}{'s' if n > 1 else ''}", "kind": k, "certainty": "inferred" if k == "requests" else "verified"} for (a, b, k), n in agg.items()]
        file_layer = {}
        for m in ov["modules"]:
            for f in m["key_files"]:
                file_layer[f] = m["layer"]
        for svc in ov["external"]:
            nodes.append({"id": f"ext:{svc['name']}", "label": svc["name"], "type": "external", "layer": "External", "detail": f"Outside service: {svc['category']}", "meta": f"Used in {len(svc['files'])} file{'s' if len(svc['files']) > 1 else ''}", "path": svc["files"][0]})
            for lay in {next((of[p] for p in sorted(of, key=len, reverse=True) if f == p or f.startswith(p + "/") or not p), None) for f in svc["files"]}:
                if lay in layers:
                    edges.append({"source": f"layer:{lay}", "target": f"ext:{svc['name']}", "label": "library import", "kind": "external", "certainty": "verified"})
        return {"nodes": nodes, "edges": edges}

    def _calls(self, focus: int | None) -> dict:
        if focus is None:
            counts = self.db.execute(select(Relationship.dst_symbol_id, func.count()).join(File, File.id == Relationship.src_file_id).join(Symbol, Symbol.id == Relationship.dst_symbol_id)
                                     .where(Relationship.version_id == self.v.id, Relationship.kind == "calls", File.is_test.is_(False), Symbol.kind.in_(FUNCTION_KINDS)).group_by(Relationship.dst_symbol_id).order_by(func.count().desc()).limit(14)).all()
            ids = {i for i, _ in counts}
            ids |= {e.src_symbol_id for e in self.edges(Relationship.dst_symbol_id.in_(ids), Relationship.kind == "calls", limit=60) if e.src_symbol_id and not self.file_by_id(e.src_file_id).is_test}
        else:
            ids = {focus}
            for _ in range(2):
                near = self.edges(or_(Relationship.src_symbol_id.in_(ids), Relationship.dst_symbol_id.in_(ids)), Relationship.kind.in_(STEPS), limit=90)
                ids |= {i for e in near for i in (e.src_symbol_id, e.dst_symbol_id) if i}
                if len(ids) > 40:
                    break
        ids = set(sorted(ids, key=lambda i: i != focus)[:60])
        syms = {s.id: s for s in self.db.scalars(select(Symbol).where(Symbol.id.in_(ids), Symbol.version_id == self.v.id))}
        self.load_files(s.file_id for s in syms.values())
        nodes = [{"id": str(s.id), "label": s.name, "type": "model" if s.meta.get("model") else "function" if s.kind in FUNCTION_KINDS else "type", "layer": "", "detail": s.summary, "meta": self.file_by_id(s.file_id).path, "path": self.file_by_id(s.file_id).path,
                  "line": s.start_line, "end": s.end_line, "symbol_id": s.id, "focus": s.id == focus} for s in syms.values()]
        edges = [{"source": str(e.src_symbol_id), "target": str(e.dst_symbol_id), "label": e.label if e.kind == "requests" else "later" if kind_of(e) == "publishes" else "", "kind": kind_of(e), "certainty": how_sure(e.confidence), "provenance": e.provenance}
                 for e in self.edges(and_(Relationship.src_symbol_id.in_(syms), Relationship.dst_symbol_id.in_(syms)), Relationship.kind.in_(STEPS))]
        return {"nodes": nodes, "edges": edges}

    def _api(self) -> dict:
        nodes, edges, have = [], [], set()

        def add(node: dict) -> None:
            if node["id"] not in have:
                have.add(node["id"])
                nodes.append(node)

        eps = self.endpoints_of()[:60]
        handlers = [e.symbol_id for e in eps if e.symbol_id]
        senders: dict[int, list[Relationship]] = defaultdict(list)
        for e in self.edges(Relationship.dst_symbol_id.in_(handlers), Relationship.kind == "requests", limit=1000):
            senders[e.dst_symbol_id].append(e)
        self.load(e.src_symbol_id for x in senders.values() for e in x)
        level = handlers
        for _ in range(3):  # everything the walk below will ask for
            self._follow(level)
            level = list(dict.fromkeys(e.dst_symbol_id for i in level for e in self._after[i] if e.kind in ("calls", "queries", "publishes") and e.dst_symbol_id))[:2 * MAX_NODES]
        joined = set()
        for ep in eps:
            if len(nodes) >= MAX_NODES:  # more would not be shown
                break
            path = self.file_by_id(ep.file_id).path
            eid = f"ep:{ep.method} {ep.path}"
            add({"id": eid, "label": f"{ep.method} {ep.path}", "type": "endpoint", "layer": "API", "certainty": how_sure(ep.confidence), "note": ep.doubt, "detail": f"{ep.framework} route, handled by {ep.handler}" + (f". The address is not certain: {ep.doubt}." if ep.doubt else ""), "meta": path, "path": path, "line": ep.line, "symbol_id": ep.symbol_id})
            if not ep.symbol_id:
                continue
            for e in senders[ep.symbol_id]:
                if e.label != f"{ep.method} {ep.path}" or not e.src_symbol_id:
                    continue
                s = self.symbol(e.src_symbol_id)
                add({"id": f"s:{s.id}", "label": s.name, "type": "client", "layer": "Interface", "detail": s.summary, "meta": self.file_by_id(s.file_id).path, "path": self.file_by_id(s.file_id).path, "line": s.start_line, "symbol_id": s.id})
                edges.append({"source": f"s:{s.id}", "target": eid, "label": "", "kind": "requests", "certainty": how_sure(e.confidence), "provenance": e.provenance})
            frontier, seen = [(ep.symbol_id, eid)], {ep.symbol_id}
            for _ in range(3):
                nxt = []
                self._follow(i for i, _ in frontier)
                for sid, origin in frontier:
                    for e in self._after[sid]:
                        d = self.symbol(e.dst_symbol_id) if e.dst_symbol_id and e.kind in ("calls", "queries", "publishes") else None
                        if d is None or d.kind not in FUNCTION_KINDS and not d.meta.get("model") or e.provenance == "passed as a value":
                            continue
                        nid = f"s:{d.id}"
                        if nid not in have and len(nodes) >= MAX_NODES:
                            continue
                        add({"id": nid, "label": d.name, "type": "model" if d.meta.get("model") else "function", "layer": "Data" if d.meta.get("model") else "Logic", "detail": d.summary, "meta": self.file_by_id(d.file_id).path, "path": self.file_by_id(d.file_id).path, "line": d.start_line, "symbol_id": d.id})
                        if (origin, nid) not in joined:
                            joined.add((origin, nid))
                            edges.append({"source": origin, "target": nid, "label": "later" if kind_of(e) == "publishes" else "", "kind": kind_of(e), "certainty": how_sure(e.confidence), "provenance": e.provenance})
                        if d.id not in seen and not d.meta.get("model"):
                            seen.add(d.id)
                            nxt.append((d.id, nid))
                frontier = nxt
        shown = {n["id"] for n in nodes[:MAX_NODES]}
        return {"nodes": nodes[:MAX_NODES], "edges": [e for e in edges if e["source"] in shown and e["target"] in shown]}

    def models(self) -> list[Symbol]:
        """Stored data types, those of the program before those in examples. Test models are left out."""
        if self._models is None:
            q = select(Symbol.id, Symbol.meta).join(File, File.id == Symbol.file_id).where(Symbol.version_id == self.v.id, File.is_test.is_(False), Symbol.kind.in_(("class", "struct", "table", "model", "variable", "record", "interface"))).limit(60_000)
            found = self.load(i for i, meta in islice(((i, m) for i, m in self.db.execute(q) if m.get("model")), 400))
            self._models = sorted(found.values(), key=lambda s: (is_secondary(self.file_by_id(s.file_id).path), s.id))
        return self._models

    def _data(self) -> dict:
        models = self.models()
        names = {str(m.meta.get("table")).lower() for m in models if m.kind != "table"}
        shown = [m for m in models if m.kind != "table" or m.name.lower() not in names]  # code models win over the SQL that mirrors them
        ids = {m.id for m in shown}
        nodes = [{"id": str(m.id), "label": m.name, "type": "entity", "layer": "Data", "detail": m.summary, "meta": m.meta.get("table", ""), "path": self.file_by_id(m.file_id).path, "line": m.start_line, "end": m.end_line, "symbol_id": m.id, "fields": m.meta.get("fields", [])[:14]} for m in shown]
        seen, edges = set(), []
        related = self.edges(Relationship.kind == "relates", limit=2000)
        named = {(e.src_symbol_id, e.dst_symbol_id): e for e in reversed(related) if "." in e.label}
        for e in related:
            pair = frozenset((e.src_symbol_id, e.dst_symbol_id))
            if pair <= ids and pair not in seen:
                seen.add(pair)
                fk = e if "." in e.label else named.get((e.dst_symbol_id, e.src_symbol_id), e)
                edges.append({"source": str(fk.src_symbol_id), "target": str(fk.dst_symbol_id), "label": fk.label, "kind": "relates", "certainty": how_sure(e.confidence), "provenance": e.provenance})
        return {"nodes": nodes, "edges": edges}
