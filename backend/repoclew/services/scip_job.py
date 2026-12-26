"""Reads one document of a SCIP index in a parsing process. Import nothing heavy here: every new process pays for it."""

from __future__ import annotations

from ..intel import scip


def read_document(data: bytes, source: bytes, known: set, aliases: dict) -> bytes:
    return scip.read_document(data, source, known, aliases)
