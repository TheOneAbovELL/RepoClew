"""Put names and text from a repository into Markdown without letting them become markup.

A file may be called ``<img src=x onerror=...>.py`` and a description may contain a link. Our own interface
ignores HTML, but a downloaded document may be opened in a viewer that does not.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from urllib.parse import quote

_SPAN = re.compile(r"(`[^`\n]+`)")


def _outside_code(t: str, fix: Callable[[str], str]) -> str:
    """Change only the text between code spans: inside them nothing is markup."""
    return "".join(p if i % 2 else fix(p) for i, p in enumerate(_SPAN.split(t)))


def _plain(t: str) -> str:
    t = re.sub(r"([\\`*\[\]|~])", r"\\\1", t)
    t = re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", r"\\_", t)  # an underscore inside a word is not emphasis
    return html.escape(t, quote=False)


def prose(t: str) -> str:
    """Text from a repository on one line. Code spans are kept, everything else is shown as it is written."""
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(#|[+\-](?=\s|[\s\-+]*$)|=(?==*$)|\d+(?=[.)]))", lambda m: f"{m[1][:-1]}\\{m[1][-1]}" if not m[1].isdigit() else f"{m[1]}\\", _outside_code(t, _plain))


def span(t: str) -> str:
    """A name as code."""
    t = re.sub(r"\s+", " ", t).strip().replace("`", "'")
    return f"`{t}`" if t else ""


def link(title: str, path: str, start: int = 0, end: int = 0) -> str:
    """A relative link to lines of a file."""
    return f"[{_plain(re.sub(r'\s+', ' ', title))}]({quote(path, safe='/')}{f'#L{start}-L{end or start}' if start else ''})"


def fence(t: str) -> str:
    """A code block that its content cannot close."""
    ticks = "`" * max(3, 1 + max((len(x) for x in re.findall(r"`+", t)), default=0))
    return f"{ticks}\n{t}\n{ticks}"


def label(t: str) -> str:
    """Text inside a quoted Mermaid label, where only entities written with # are understood."""
    return re.sub(r"[^\w ./,:()+-]", lambda m: f"#{ord(m[0])};", re.sub(r"\s+", " ", t))


def generated(t: str) -> str:
    """Markdown from a model, which has read the repository: formatting stays, HTML, images and links do not."""
    return _outside_code(t, lambda p: re.sub(r"\]\s*(?=[(\[:])", "\\\\]", p.replace("![", "!\\[")).replace("<", "&lt;"))


__all__ = ["fence", "generated", "label", "link", "prose", "span"]
