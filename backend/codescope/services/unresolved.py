"""Calls that the source does not settle.

A count such as "7 callers" is a minimum when other places call something of the same name on an object
whose type is unknown. The linker records those places, so that answers can name them instead of warning in general.
"""

from __future__ import annotations

import json
import logging
import zlib
from functools import lru_cache

from ..models import Symbol
from ..storage import Missing, StorageError, get_storage

log = logging.getLogger("codescope.unresolved")
WHY = {"receiver type unknown": "the type of the object is not known", "not defined by the known type": "the known type does not define it",
       "a function that was handed in": "the function was handed in from elsewhere"}


def key(repo_id: str, version_id: str) -> str:
    return f"{repo_id}/{version_id}/unresolved.json"


def store(repo_id: str, version_id: str, unknown: dict) -> None:
    try:
        get_storage().put(key(repo_id, version_id), zlib.compress(json.dumps(unknown, separators=(",", ":")).encode(), 6))
    except StorageError:  # answers fall back to the general remark
        log.warning("The unresolved calls of version %s could not be stored", version_id)


@lru_cache(maxsize=32)
def _of(repo_id: str, version_id: str) -> dict:
    try:
        return json.loads(zlib.decompress(get_storage().get(key(repo_id, version_id))))
    except (Missing, StorageError, zlib.error, ValueError):
        return {}


def of_symbol(repo_id: str, version_id: str, s: Symbol) -> dict:
    """{"count", "text", "examples": [{"path", "line", "why"}]} for calls of this name that could mean ``s``."""
    causes = _of(repo_id, version_id).get(s.name, {})
    count = sum(c["count"] for c in causes.values())
    if not count:
        return {"count": 0, "text": "", "examples": []}
    places = [x | {"why": WHY.get(why, why)} for why, c in sorted(causes.items(), key=lambda kv: -kv[1]["count"]) for x in c["examples"]][:5]
    first = places[0] if places else None
    text = f"{count} more {'call' if count == 1 else 'calls'} to something named {s.name} could not be tied to a definition" + (f", for example in {first['path']}, line {first['line']}: {first['why']}" if first else "") + "."
    return {"count": count, "text": text + (" So the list is a minimum." if count else ""), "examples": places}
