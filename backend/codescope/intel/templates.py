"""Template tags (Jinja, Liquid, Django, ERB, EJS, Handlebars, Go, Blade) inside other languages.

The host grammar does not know them, so they are replaced before parsing by filler of the
same length. Every byte offset and line number stays valid, and explanations read the
original text.
"""

from __future__ import annotations

import re

from . import styles

HOSTS = {"html", "xml", "css", "yaml", "sql"}
SUFFIXES = (".erb", ".ejs", ".jinja", ".jinja2", ".j2", ".liquid", ".hbs", ".handlebars", ".mustache", ".twig", ".njk", ".tmpl", ".gohtml", ".tpl")

_FRONT = re.compile(rb"---[ \t]*\r?\n")
_FRONT_END = re.compile(rb"^---[ \t]*\r?$", re.M)
_ERB_CONTROL = re.compile(rb"\s*(?:if|for|end|else|elsif|do|unless|while|include|each|case|when)\b")
_OWN_LINE = re.compile(rb"^[ \t]*\{\{[^\n]*\}\}[ \t]*\r?$", re.M)
_NOT_NEWLINE = re.compile(rb"[^\r\n]")
_OPEN = re.compile(rb"\{%|\{#|\{\{|\{!!|<%|<\?(?:php|=)")
_CLOSE = {b"{%": b"%}", b"{#": b"#}", b"{{": b"}}", b"{!!": b"!!}", b"<%": b"%>", b"<?php": b"?>", b"<?=": b"?>"}


_MACRO_NAME = rb"[A-Z][A-Z0-9_]*(?:_API|_EXPORT|_EXPORTS|_DLL|_PUBLIC|_DECL|_IMPORT|_VISIBLE|_INLINE|_EXTERN|_CALL|_DEPRECATED)[A-Z0-9_]*"
_CLASS_MACRO = re.compile(rb"\b(class|struct|union)([ \t]+(?:[A-Z][A-Z0-9_]{2,}(?:\([^()\n]*\))?|__declspec\([^()\n]*\)|__attribute__\(\([^\n]*?\)\))(?:[ \t]+[A-Z][A-Z0-9_]{2,}(?:\([^()\n]*\))?)*)(?=[ \t]+[A-Za-z_]\w*(?:<[^{;]*>)?\s*(?:final\s*)?(?::(?!:)|\{))")
_LINE_MACRO = re.compile(rb"^([ \t]*(?:(?:extern|static|inline|virtual)[ \t]+)*)(" + _MACRO_NAME + rb"(?:\([^()\n]*\))?|__declspec\([^()\n]*\))(?=[ \t]+[\w:])", re.M)


# "Keeper* keeper_ GUARDED_BY(mutex_);" and "void feed() REQUIRES(mutex_);": notes for a checker after a field or a function.
_NOTE = re.compile(rb"([\w>*&\]][ \t]*[ \t*&][a-z_]\w*)([ \t\n]+[A-Z][A-Z0-9_]{3,}[ \t]*\([^()\n;]*\))(?=\s*[;={])")
_LOCK_NOTE = re.compile(rb"(\)(?:[ \t]*(?:const|noexcept|override|final))*)([ \t\n]+(?:ABSL_)?(?:REQUIRES|EXCLUDES|ACQUIRE|RELEASE|TRY_ACQUIRE|ASSERT|LOCKS|EXCLUSIVE|SHARED|NO_THREAD_SAFETY|LIFETIME)\w*(?:[ \t]*\([^()\n;]*\))?)(?=\s*[;{])")
_NOTE_HINT = re.compile(rb"\b[A-Z]{3,}_?[A-Z_]*\s*\(")
_NOT_A_NAME = re.compile(rb"(?:\b(?:int|char|void|bool|long|short|float|double|unsigned|signed|auto|const|static|inline|extern|struct|class|enum|else|return|case|throw|new|delete|goto|typedef|using|co_\w+|operator|namespace|do)|_t)$")


# "PET_PUBLIC(const char *) name(void)" at the start of a line: the type stands inside the macro.
_TYPE_IN_MACRO = re.compile(rb"^((?:(?:static|extern|inline)[ \t]+)*)([A-Z][A-Z0-9_]{2,}[ \t]*\()([ \t]*(?:(?:const|unsigned|signed|struct|enum|long)[ \t]+)*[A-Za-z_]\w*(?:[ \t]+(?:const|int|long|char))*[ \t*]*)(\))(?=[ \t\n]+\**\w+[ \t]*\([^;{}]*\)\s*[;{])", re.M)


def _without_export_macros(source: bytes) -> bytes:
    """``class ZOO_EXPORT Pet {`` and ``ZOO_API int feed();``: the grammar takes such a word for the name or the type."""
    if b"class" in source or b"struct" in source or b"union" in source:
        source = _CLASS_MACRO.sub(lambda m: m[1] + b" " * len(m[2]), source)
    if b"(" in source:
        source = _TYPE_IN_MACRO.sub(lambda m: m[1] + b" " * len(m[2]) + m[3] + b" ", source)
    if b" " in source and _NOTE_HINT.search(source):
        blank = lambda m: m[1] + _NOT_NEWLINE.sub(b" ", m[2])  # noqa: E731
        source = _LOCK_NOTE.sub(blank, _NOTE.sub(lambda m: m[0] if _NOT_A_NAME.search(m[1]) else blank(m), source))
    return _LINE_MACRO.sub(lambda m: m[1] + b" " * len(m[2]), source) if b"_" in source else source


def neutralise(language: str, source: bytes) -> bytes:
    """Same length, same lines, no template tags. Returns the same object when there are none.

    Tags that print a value become ``x`` so that they can stand where a word is needed; the others become spaces.
    """
    if language in ("c", "cpp"):
        return _without_export_macros(source)
    if language == "scss":
        return styles.neutralise(source)
    if language not in HOSTS:
        return source
    start = 0
    if language != "yaml" and (m := _FRONT.match(source)) and (end := _FRONT_END.search(source, m.end())):
        start = end.end()
    if not start and not _OPEN.search(source):
        return source
    out = [_NOT_NEWLINE.sub(b" ", source[:start])]
    if language in ("yaml", "sql"):
        source = _OWN_LINE.sub(lambda m: _NOT_NEWLINE.sub(b" ", m[0]), source)
    at, closed = start, set()  # tags whose closing mark is known not to occur again
    while m := _OPEN.search(source, at):
        tag = m[0]
        end = -1 if tag in closed else source.find(_CLOSE[tag], m.end())
        if end < 0 or tag == b"{{" and source[m.start() - 1: m.start()] == b"$":  # "${{ }}" belongs to GitHub Actions
            if end < 0:
                closed.add(tag)
            out.append(source[at: m.end()])
            at = m.end()
            continue
        end += len(_CLOSE[tag])
        if tag == b"{{" and source[end: end + 1] == b"}":
            end += 1
        shown = tag in (b"{{", b"{!!", b"<?=") or tag == b"<%" and source[m.end(): m.end() + 1] in (b"=", b"-") and not _ERB_CONTROL.match(source, m.end() + 1)
        out += [source[at: m.start()], _NOT_NEWLINE.sub(b"x" if shown else b" ", source[m.start(): end])]
        at = end
    out.append(source[at:])
    return b"".join(out)
