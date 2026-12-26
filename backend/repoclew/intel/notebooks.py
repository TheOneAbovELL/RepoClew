"""Jupyter notebooks as a script that people can read.

The file itself is JSON with results and pictures in between. When a notebook is taken into a repository it is turned
into its cells, one after the other: text as comments, code as it is, and the commands of the notebook (``%`` and ``!``)
as comments. Results are left out. Everything else then works as for any Python file.
"""

from __future__ import annotations

import json
import re

MARK = "# %%"
_HEAD = "# Notebook, shown as a script. Results of the cells are not included."


def is_notebook(path: str) -> bool:
    return path.lower().endswith(".ipynb")


def language(head: bytes) -> str:
    """What the cells are written in, from the first line of the script."""
    m = re.match(rb"# Notebook \((\w+)\)", head)
    return m[1].decode() if m else "python"


def readable(raw: bytes) -> bytes | None:
    """The script, or None when this is not a notebook that can be read."""
    try:
        data = json.loads(raw.decode("utf-8-sig", "replace"))
        cells = data.get("cells")
        if cells is None:  # version 3
            cells = [c for w in data.get("worksheets", []) for c in w.get("cells", [])]
        meta = data.get("metadata") or {}
        named = str((meta.get("language_info") or {}).get("name") or (meta.get("kernelspec") or {}).get("language") or "python").lower()
    except (ValueError, AttributeError, TypeError):
        return None
    if not isinstance(cells, list):
        return None
    known = {"python": "python", "ipython": "python", "r": "r", "scala": "scala"}.get(named)
    comment = "#" if known in ("python", "r", None) else "//"
    head = _HEAD if known == "python" else f"# Notebook ({known or 'text'}), shown as a script. Results of the cells are not included."
    out = [head if comment == "#" else head.replace("#", "//", 1), ""]
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        source = cell.get("source", cell.get("input", ""))
        text = "".join(map(str, source)) if isinstance(source, list) else str(source)
        lines = text.replace("\r\n", "\n").split("\n")
        if cell.get("cell_type") == "code":
            out += [f"{comment} %%", *_code(lines, comment)]
        else:
            out += [f"{comment} %% [markdown]", *(f"{comment} {_no_picture(ln)}".rstrip() for ln in lines)]
        out.append("")
    return ("\n".join(out).rstrip("\n") + "\n").encode()


def _no_picture(line: str) -> str:
    return re.sub(r"\(data:image/[^)]{100,}\)", "(picture)", line)[:4000]


def _code(lines: list[str], comment: str) -> list[str]:
    out, magic, more = [], bool(lines and lines[0].startswith("%%")), False
    language_cell = magic and not re.match(r"%%(?:time|timeit|capture|prun|writefile\b.*\.py)\b", lines[0])
    for ln in lines:
        bare = ln.lstrip()
        if more or magic and (ln is lines[0] or language_cell) or bare[:1] in ("!", "%") and re.match(r"!|%[\w%]", bare):
            out.append(f"{ln[: len(ln) - len(bare)]}{comment} {bare}".rstrip())
            more = (more or bare[:1] in "!%") and ln.rstrip().endswith("\\")
        elif m := re.match(r"^(\s*)(\w+)\s*=\s*([!%].*)$", ln):  # files = !ls
            out.append(f"{m[1]}{m[2]} = None  {comment} {m[3]}")
        else:
            out.append(re.sub(r"^(\s*)([\w.]+)\?{1,2}\s*$", rf"\1{comment} \2?", ln))
    return out
