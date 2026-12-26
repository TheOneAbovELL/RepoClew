"""Optional semantic index.

Embeddings are computed on this machine with a small static model, so source text
is not sent anywhere. The index is one compressed array per version, searched by
brute force: at the supported repository sizes that takes milliseconds and needs
no separate vector database.
"""

from __future__ import annotations

import io
import logging
import time
from functools import lru_cache
from typing import TYPE_CHECKING

from ..config import get_settings
from ..storage import Missing, Storage, get_storage

if TYPE_CHECKING:
    import numpy as np  # loaded on first use: most installations never need it

log = logging.getLogger("codescope.semantic")
MAX_VECTORS = 60_000
RETRY_SECONDS = 600.0
_unavailable_until = 0.0  # after a failed load, searches must not each wait for another download attempt


def symbol_text(path: str, s) -> str:  # noqa: ANN001
    from ..intel.explain import words

    return f"{words(s.name)}. {s.doc[:400]} {s.signature[:160]} in {path.replace('/', ' ')}"


@lru_cache
def _load_model():
    from model2vec import StaticModel  # optional dependency: "semantic" extra

    return StaticModel.from_pretrained(get_settings().embedding_model)


def _model():
    global _unavailable_until
    try:
        return _load_model()
    except Exception:
        _unavailable_until = time.monotonic() + RETRY_SECONDS
        log.exception("The embedding model could not be loaded; continuing without search by meaning")
        raise


def enabled() -> bool:
    return get_settings().embeddings == "model2vec" and time.monotonic() >= _unavailable_until


def embed(texts: list[str]) -> np.ndarray:
    import numpy as np

    v = np.asarray(_model().encode(texts), dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def build(storage: Storage, repo_id: str, version_id: str, chunks: list[tuple[int, str]]) -> int:
    if not enabled() or not chunks:
        return 0
    import numpy as np

    try:
        if len(chunks) > MAX_VECTORS:
            log.warning("Only the first %s of %s symbols are searchable by meaning", MAX_VECTORS, len(chunks))
        chunks = chunks[:MAX_VECTORS]
        vectors = embed([t for _, t in chunks])
        buf = io.BytesIO()
        np.savez_compressed(buf, ids=np.array([i for i, _ in chunks], dtype=np.int64), vectors=vectors.astype(np.float16))
        storage.put(f"{repo_id}/{version_id}/vectors.npz", buf.getvalue())
        return len(chunks)
    except Exception:  # semantic search is an addition: indexing succeeds without it
        log.exception("Semantic index could not be built")
        return 0


@lru_cache(maxsize=4)
def _load(repo_id: str, version_id: str) -> tuple[np.ndarray, np.ndarray] | None:
    """None when this version has no index. Other failures are raised, so that they are not remembered."""
    import numpy as np

    try:
        data = get_storage().get(f"{repo_id}/{version_id}/vectors.npz")
    except Missing:
        return None
    with np.load(io.BytesIO(data), allow_pickle=False) as z:
        return z["ids"], z["vectors"].astype(np.float32)


def search(repo_id: str, version_id: str, query: str, k: int = 12) -> list[tuple[int, float]]:
    if not enabled():
        return []
    import numpy as np

    try:
        loaded = _load(repo_id, version_id)
        if loaded is None:
            return []
        ids, vectors = loaded
        scores = vectors @ embed([query])[0]
    except Exception:
        log.exception("Semantic query failed")
        return []
    top = np.argsort(-scores)[:k]
    return [(int(ids[i]), float(scores[i])) for i in top if scores[i] > 0.25]
