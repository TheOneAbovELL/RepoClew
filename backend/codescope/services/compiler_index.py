"""SCIP indexes of an import: read in processes that can be killed, checked against the source, and described for the overview.

An index that is damaged or does not fit never stops an import. The overview says what happened to it.
"""

from __future__ import annotations

import hashlib
import logging
import posixpath
from collections.abc import Callable, Iterator

from ..intel.model import FUNCTION_KINDS, TYPE_KINDS
from ..intel.scip import Facts, ScipError, Tool, parts, path_of
from ..intel.scip_merge import Index, IndexedFile
from ..storage import Missing, Storage
from .isolated import Task, get_pool
from .scip_job import read_document

log = logging.getLogger("codescope.indexer")
MOST = 10  # indexes in one import
LIMIT = 256 << 20  # bytes of one index inside an archive
SAMPLES = 20
NOTICE = ("Relationships marked “compiler index” come from an index that this project's own tools made. The index does not say which commit it was made from, "
          "so a file counts only when the names stand where the index says.")


def _path(root: str, raw: str) -> str:
    """The path in our repository, or "" when it leads out of it. Indexers on Windows write backslashes."""
    raw = raw.replace("\\", "/")
    path = posixpath.normpath(posixpath.join(root, raw))
    return "" if not raw or raw.startswith("/") or path.startswith(("..", "/")) or "\x00" in path else path


def read(storage: Storage, items: list[dict], files: dict, parsed: dict, source: Callable[[object], bytes], seconds: float, workers: int = 1) -> tuple[Index | None, list[dict]]:
    """(what all indexes say about our files, one description for each index)."""
    index, about = Index(), []
    digest = hashlib.sha256()
    for item in items[:MOST]:
        row = {"tool": "", "version": "", "from": item["from"], "root": item["root"], "documents": 0, "used": 0, "unknown": 0, "rejected": 0, "failed": 0, "occurrences": 0, "problem": ""}
        about.append(row)
        found: dict[str, bytes] = {}
        tool = Tool()

        def tasks(fh, item: dict = item, row: dict = row) -> Iterator[Task]:  # noqa: ANN001
            nonlocal tool
            seen = set()
            for part in parts(fh):
                if isinstance(part, Tool):
                    tool = part
                    continue
                row["documents"] += 1
                path = _path(item["root"], path_of(part))
                f = files.get(path)
                if f is None or not f.pack or path in index.files or path in seen:
                    row["unknown"] += 1
                    continue
                seen.add(path)
                pf = parsed[path]
                known = {(s.name_line or s.start_line, s.name) for s in pf.symbols if s.kind in FUNCTION_KINDS | TYPE_KINDS}
                yield Task(path, (part, source(f), known, {k: v for i in pf.imports for k, v in i.aliases.items()}))

        try:
            with storage.open(item["key"]) as fh:
                for path, out in get_pool().map(read_document, tasks(fh), lambda: seconds, workers):
                    if not isinstance(out, bytes):
                        row["failed"] += 1
                    elif (facts := Facts.unpack(out)).trusted:
                        row["used"] += 1
                        row["occurrences"] += facts.occurrences
                        found[path] = out
                    else:
                        row["rejected"] += 1
        except ScipError as exc:
            row["problem"] = str(exc)
        except Missing:
            row["problem"] = "The index is no longer stored."
        row["tool"], row["version"] = tool.name, tool.version
        if row["problem"]:
            log.warning("An index was not used: %s", row["problem"])
            row["used"] = 0
            continue
        if not row["used"]:
            row["problem"] = "No file of the index is in this repository under the same path." if row["unknown"] == row["documents"] else "The index does not fit these files. It was probably made from another version."
        for path in sorted(found):
            index.files[path] = IndexedFile(tool.label, found[path])
            digest.update(f"{path}\0{tool.label}\0".encode() + hashlib.sha256(found[path]).digest())
    index.digest = digest.hexdigest() if index.files else ""
    return (index if index.files else None), about


def about(rows: list[dict], index: Index | None, languages: dict[str, str]) -> dict:
    """For the overview: the tools, how much they cover, and how often they disagreed with our own linker."""
    used = set(index.files) if index is not None else set()
    spoken = {languages[p] for p in used}
    result = index.result if index is not None else {}
    examples = [x for x in result.get("samples", []) if x["what"] in ("corrected", "removed")]
    return {"indexes": rows, "files": len(used), "of": sum(lang in spoken for lang in languages.values()), "comparison": result.get("comparison", {}), "unclear": result.get("unclear", 0), "examples": examples[:SAMPLES], "notice": NOTICE}


__all__ = ["LIMIT", "MOST", "about", "read"]
