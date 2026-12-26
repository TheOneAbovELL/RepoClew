"""The work done in a parsing process. Import nothing heavy here: every new process pays for it."""

from __future__ import annotations

from ..intel.parsing import parse_source
from .parsed import dump


def parse_file(language: str, data: bytes) -> bytes:
    """Parse one file into the compressed form that is stored."""
    return dump(parse_source(language, data))
