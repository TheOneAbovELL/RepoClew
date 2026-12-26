"""The words of lessons, stories and technologies, apart from the code that chooses them.

``en/*.json`` holds the English texts. Another language has a folder of its own with the same names; what is missing there is
shown in English. "{0}" is the first value, "{{" a brace; a language may put the values in another order. The language is one for
the whole installation (``REPOCLEW_LANGUAGE``) and has to be set before the modules with the texts are loaded.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
_GAP = re.compile(r"\{\{|\}\}|\{(\d+)\}")
_language = os.environ.get("REPOCLEW_LANGUAGE", "en")


def use(language: str) -> None:
    global _language
    if language == _language:
        return
    if not re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", language):
        raise ValueError("A language is a code such as de or pt-BR.")
    _language = language
    table.cache_clear()


@lru_cache
def table(name: str) -> dict:
    """One file of texts in the language of this installation."""
    words = json.loads((HERE / "en" / f"{name}.json").read_text("utf-8"))
    own = HERE / _language / f"{name}.json"
    if _language != "en" and own.is_file():
        for k, v in json.loads(own.read_text("utf-8")).items():
            if v and k in words:
                words[k] = words[k] | {a: b for a, b in v.items() if b} if isinstance(v, dict) else v
    return words


def say(key: str, *values: object) -> str:
    """A text by its name in ``lessons.json`` with values in its gaps."""
    return _GAP.sub(lambda m: str(values[int(m[1])]) if m[1] else m[0][0], table("lessons")[key])


def language() -> str:
    return _language


__all__ = ["HERE", "language", "say", "table", "use"]
