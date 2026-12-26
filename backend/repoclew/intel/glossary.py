"""Words that programmers use without noticing, in everyday words. A story explains the ones that occur in it."""

from __future__ import annotations

import re

from .texts import say

# word -> (other forms, meaning). Only words that a person outside the trade would stumble over.
_WORDS: dict[str, tuple[str, str]] = {
    "API": ("APIs", say("glossary.the-agreed-way-for-one-program")),
    "argument": ("arguments", say("glossary.a-value-that-is-handed-to")),
    "array": ("arrays", say("glossary.a-list-of-values-in-a")),
    "asynchronous": ("async asynchronously", say("glossary.work-that-is-started-now-and")),
    "attribute": ("attributes", say("glossary.a-piece-of-information-that-belongs")),
    "authentication": (say("glossary.authenticate-authenticated-authenticates"), say("glossary.finding-out-who-someone-is-usually")),
    "authorization": ("authorize authorized", say("glossary.deciding-what-someone-is-allowed-to")),
    "blueprint": ("blueprints", say("glossary.a-plan-from-which-something-is")),
    "boolean": ("booleans bool", say("glossary.a-value-that-is-either-true")),
    "buffer": ("buffers buffered", say("glossary.a-place-where-data-waits-until")),
    "byte": ("bytes", say("glossary.the-smallest-piece-of-stored-data")),
    "cache": (say("glossary.caches-cached-caching"), say("glossary.keeping-a-result-so-that-it")),
    "callback": ("callbacks", say("glossary.a-piece-of-code-that-is")),
    "class": ("classes", say("glossary.a-description-of-one-kind-of")),
    "command": ("commands", say("glossary.an-instruction-that-is-typed-into")),
    "commit": ("commits committed", say("glossary.making-changes-to-stored-data-final")),
    "compiler": (say("glossary.compile-compiled-compiles"), say("glossary.a-program-that-turns-source-code")),
    "component": ("components", say("glossary.a-part-of-a-page-that")),
    "config": (say("glossary.configuration-configured-configure"), say("glossary.settings-that-change-how-a-program")),
    "constructor": ("constructors", say("glossary.the-steps-that-run-when-a")),
    "context": ("contexts", say("glossary.what-a-program-needs-to-know")),
    "cookie": ("cookies", say("glossary.a-small-note-that-a-website")),
    "database": ("databases", say("glossary.the-place-where-a-program-keeps")),
    "decorator": ("decorators decorated", say("glossary.a-label-above-a-function-that")),
    "default": ("defaults", say("glossary.what-is-used-when-nobody-chose")),
    "dependency": ("dependencies", say("glossary.something-that-is-needed-for-this")),
    "dictionary": ("dictionaries dict", say("glossary.a-collection-in-which-each-value")),
    "directory": ("directories", "A folder."),
    "encode": (say("glossary.encoded-encoding-decode-decoded"), say("glossary.writing-data-in-another-form-for")),
    "endpoint": ("endpoints", say("glossary.an-address-at-which-a-program")),
    "entity": ("entities", say("glossary.one-kind-of-thing-that-is")),
    "exception": ("exceptions", say("glossary.a-report-that-something-went-wrong")),
    "field": ("fields", say("glossary.one-piece-of-information-in-a")),
    "flag": ("flags", say("glossary.a-switch-that-is-either-on")),
    "framework": ("frameworks", say("glossary.ready-made-code-that-gives-a")),
    "function": ("functions", say("glossary.a-named-set-of-instructions-that")),
    "handler": ("handlers", say("glossary.the-code-that-is-responsible-for")),
    "hash": ("hashes hashed", say("glossary.a-short-fingerprint-of-some-data")),
    "header": ("headers", say("glossary.extra-information-that-is-sent-along")),
    "HTTP": ("HTTPS", say("glossary.the-language-that-browsers-and-websites")),
    "index": ("indexes indices", say("glossary.a-position-in-a-list-or")),
    "instance": ("instances", say("glossary.one-particular-object-made-from-a")),
    "interface": ("interfaces", say("glossary.the-agreed-outside-of-something-what")),
    "iterator": (say("glossary.iterators-iterate-iterates"), say("glossary.something-that-hands-out-its-items")),
    "JSON": ("", say("glossary.a-common-way-to-write-data")),
    "library": ("libraries", say("glossary.code-that-other-programs-can-use")),
    "log": (say("glossary.logs-logged-logging-logger"), say("glossary.notes-that-a-program-writes-about")),
    "match": ("matches", say("glossary.a-place-that-fits-what-was")),
    "metadata": ("", say("glossary.information-about-other-information-such-as")),
    "method": ("methods", say("glossary.a-function-that-belongs-to-an")),
    "middleware": ("middlewares", say("glossary.code-that-every-request-passes-through")),
    "module": ("modules", say("glossary.a-file-or-folder-of-code")),
    "namespace": ("namespaces", say("glossary.a-group-of-names-so-that")),
    "null": (say("glossary.none-nil-undefined"), say("glossary.the-sign-for-nothing-here")),
    "object": ("objects", say("glossary.a-thing-inside-the-program-that")),
    "ORM": ("", say("glossary.code-that-lets-a-program-use")),
    "parameter": ("parameters params", say("glossary.a-piece-of-information-that-a")),
    "parse": (say("glossary.parses-parsed-parser-parsing"), say("glossary.reading-a-text-and-working-out")),
    "payload": ("payloads", say("glossary.the-actual-content-of-a-message")),
    "pointer": ("pointers", say("glossary.the-place-in-memory-where-a")),
    "prefix": ("prefixes", say("glossary.the-beginning-of-a-name-or")),
    "proxy": ("proxies", say("glossary.something-that-passes-requests-on-for")),
    "query": ("queries", say("glossary.a-question-to-the-database")),
    "queue": ("queues queued", say("glossary.a-waiting-line-for-work")),
    "record": ("records", say("glossary.one-entry-in-the-stored-data")),
    "redirect": ("redirects redirected", say("glossary.sending-a-visitor-on-to-another")),
    "regex": ("regexes", say("glossary.a-compact-description-of-what-a")),
    "render": (say("glossary.renders-rendered-rendering"), say("glossary.turning-data-into-something-that-can")),
    "repository": ("repositories", say("glossary.the-part-of-a-program-that")),
    "request": ("requests", say("glossary.a-message-to-a-program-that")),
    "response": ("responses", say("glossary.the-answer-to-a-request")),
    "route": (say("glossary.routes-router-routing"), say("glossary.the-rule-that-says-which-code")),
    "runtime": ("", say("glossary.the-time-while-a-program-is")),
    "schema": ("schemas", say("glossary.a-description-of-the-form-that")),
    "serialize": (say("glossary.serialized-serializes-serializer-serialise-seria"), say("glossary.turning-data-into-text-or-bytes")),
    "server": ("servers", say("glossary.the-computer-or-program-that-answers")),
    "session": ("sessions", say("glossary.one-connected-piece-of-work-such")),
    "SQL": ("", say("glossary.the-language-in-which-questions-to")),
    "stack": ("stacks", say("glossary.a-pile-what-was-put-on")),
    "stream": ("streams streaming", say("glossary.data-that-arrives-or-leaves-bit")),
    "string": ("strings", say("glossary.a-piece-of-text")),
    "struct": ("structs", say("glossary.a-group-of-values-that-belong")),
    "subclass": ("subclasses", say("glossary.a-more-special-version-of-a")),
    "template": ("templates", say("glossary.a-page-or-text-with-gaps")),
    "terminal": ("", say("glossary.the-window-in-which-commands-are")),
    "thread": ("threads", say("glossary.one-of-several-lines-of-work")),
    "token": ("tokens", say("glossary.a-piece-of-text-that-proves")),
    "transaction": ("transactions", say("glossary.several-changes-that-are-kept-together")),
    "tuple": ("tuples", say("glossary.a-few-values-in-a-fixed")),
    "UI": ("", say("glossary.the-part-of-a-program-that-2")),
    "URL": (say("glossary.urls-uri-uris"), say("glossary.the-address-of-a-page")),
    "validate": (say("glossary.validates-validated-validation-validator"), say("glossary.checking-that-data-has-the-right")),
    "variable": ("variables", say("glossary.a-name-for-a-value-that")),
    "view": ("views", say("glossary.the-code-that-decides-what-is")),
    "WSGI": ("ASGI", say("glossary.the-agreed-way-in-which-web")),
    "wrapper": (say("glossary.wraps-wrapped-wrap"), say("glossary.code-around-other-code-that-makes")),
}
_FORM = {form.lower(): word for word, (forms, _) in _WORDS.items() for form in [word, *forms.split()]}
CODE_WORDS = frozenset(_FORM)


def base(word: str) -> str:
    """"requests" -> "request". Empty for a word that needs no explanation."""
    return _FORM.get(word.lower(), "")


def meaning(word: str) -> str:
    return _WORDS[word][1]


def words_in(text: str) -> list[str]:
    """Words of the trade in a text, in order, without what stands in code."""
    said = re.sub(r"`[^`]*`|“[^”]*”(?=\s*\()", " ", text)
    return list(dict.fromkeys(b for w in re.findall(r"[A-Za-z]+", said) if (b := base(w))))
