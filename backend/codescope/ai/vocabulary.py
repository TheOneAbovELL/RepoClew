"""Forms of one word: endings of English words, and the short names that programmers use for long ones.

This is knowledge about language, not about any repository. Which of these forms a repository really uses is
looked up in its own word index, and only those are searched.
"""

from __future__ import annotations

import re
from functools import lru_cache

KEEP_ER = {"header", "number", "folder", "buffer", "filter", "layer", "member", "letter", "center", "register", "parameter", "pointer", "server", "cluster", "container", "trigger", "customer", "character", "together", "another", "whether"}


def stem(w: str) -> str:
    """Bring forms of one English word together: routes, routing, router and routed, or render and rendered."""
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    again = True
    while again and w not in KEEP_ER:
        again = False
        for end in ("ing", "ed", "er"):
            if w.endswith(end) and len(w) - len(end) >= 4 - (end != "er") and re.search("[aeiouy]", w[:-len(end)]):
                w, again = w[:-len(end)], True
                if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz":
                    w = w[:-1]
                break
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    return w[:-1] + "i" if len(w) > 3 and w.endswith("y") else w


_ENDINGS = (("ification", "ifi"), ("ization", "iz"), ("isation", "is"), ("ation", ""), ("ator", ""), ("ition", "it"), ("ion", ""), ("ment", ""), ("ance", ""), ("anc", ""), ("enc", ""), ("eri", ""), ("abl", ""), ("ibl", ""), ("ness", ""), ("iti", ""), ("ive", ""), ("iv", ""), ("ant", ""), ("or", ""), ("at", ""), ("al", ""))
_IRREGULAR = {"registr": "regist", "register": "regist", "registri": "regist", "sent": "send", "chosen": "choos", "written": "writ", "found": "find", "foun": "find", "built": "build", "taken": "tak", "bought": "buy", "kept": "keep", "ran": "run", "hidden": "hid", "bound": "bind", "binding": "bind", "drawn": "draw", "thrown": "throw", "caught": "catch"}


@lru_cache(maxsize=50_000)
def root(t: str) -> str:
    """The part that validation, validator and validate share. Rougher than ``stem``, so it only links words, never replaces them."""
    for end, put in _ENDINGS:
        if t.endswith(end) and len(t) - len(end) + len(put) >= 4:
            t = t[:len(t) - len(end)] + put
            break
    return _IRREGULAR.get(t, t)


# The long word first. Both directions are searched.
_SHORT = """configuration config conf cfg settings|authentication auth authn|authorization auth authz|parameter param|argument arg|environment env|database db|application app|request req|response res resp|message msg
 context ctx|temporary tmp temp|directory dir folder|repository repo|initialize init|initialization init|definition def|reference ref|identifier id ident|image img|button btn|administrator admin|specification spec
 document doc|documentation docs|information info|statistics stats|synchronize sync|asynchronous async|execute exec|command cmd|parallel concurrent|property prop|attribute attr|expression expr|statement stmt|function func fn|variable var
 maximum max|minimum min|previous prev|password passwd pwd|connection conn|transaction tx txn|internationalization i18n locale translation|language lang locale|dependency dep|event evt|error err exception|memory mem|column col|index idx
 utility util|manager mgr|package pkg|position pos|number num|character char|string str|object obj|value val|source src|destination dst dest|certificate cert|credential cred|session sess|address addr|queryset query|picture image img|color colour|log logger logging|ignore gitignore"""
SHORT: dict[str, set[str]] = {}
for _group in _SHORT.replace("\n", "|").split("|"):
    _forms = [stem(x) for x in _group.split()]
    for _f in _forms[1:]:
        SHORT.setdefault(_forms[0], set()).add(_f)
        SHORT.setdefault(_f, set()).add(_forms[0])

# Other words for the same thing. Weaker than a form of the word itself.
SIMILAR = {"login": ["sign", "auth", "session", "token", "password", "credential"], "sign": ["login", "auth"], "authentication": ["auth", "login", "token", "password", "session", "verify", "sign", "credential"], "auth": ["login", "token", "password", "session", "credential"],
           "payment": ["charge", "stripe", "pay", "card"], "pay": ["payment", "charge", "card"], "database": ["session", "model", "query", "db"], "delete": ["remove", "destroy"], "remove": ["delete"], "save": ["store", "commit", "create", "persist"], "store": ["save", "persist"],
           "discount": ["price"], "checkout": ["order", "cart"], "buy": ["order", "checkout", "purchase"], "cache": ["memo", "ttl", "evict"], "translate": ["locale", "i18n", "message"], "permission": ["access", "allow", "role"], "upload": ["multipart"], "dict": ["object", "data", "map"],
           "arrive": ["handle", "dispatch", "serve", "wsgi"], "incoming": ["handle", "dispatch", "serve"], "come": ["handle", "dispatch"], "receive": ["handle"], "produce": ["serialize", "send", "write", "dump", "render", "encode"], "register": ["add", "use", "install", "mount"], "convert": ["parse", "transform"], "turn": ["make", "convert"],
           "find": ["lookup", "locate", "search", "resolve", "load"], "decide": ["should", "match", "choose"], "stop": ["abort", "cancel", "halt"], "colour": ["color"], "print": ["write", "output"], "redirect": ["location"], "view": ["template"], "browser": ["client", "response"], "cost": ["price", "total"], "calculate": ["compute", "total", "sum"], "safe": ["hash", "encrypt", "salt"],
           "money": ["price", "payment", "amount", "cent", "charge", "currency"], "wrong": ["error", "fail", "exception"], "fail": ["error", "exception"], "scheduled": ["schedule", "cron"], "background": ["queue", "worker", "task", "job"], "job": ["queue", "worker", "task"], "compressed": ["decompress", "gzip", "zip"], "sql": ["compiler", "query"], "memory": ["mmap"], "panic": ["recover"]}
SIMILAR = {stem(k): [stem(x) for x in v] for k, v in SIMILAR.items()}


def forms(t: str) -> dict[str, float]:
    """Stems to look for when a question has the stem ``t``, with how much each counts. ``t`` itself is not in it."""
    out = {stem(x): 0.45 for x in SIMILAR.get(t, []) if x != t}
    r = root(t)
    out |= {x: 0.9 for x in SHORT.get(t, ())} | {x: 0.8 for x in SHORT.get(r, ())}
    out.pop(t, None)
    return out


_SPOKEN = ((r"\b(?:sign|log)(?:s|ed|ged|ing|ging)?[ -]?in\b", "login"), (r"\b(?:sign|log)(?:s|ed|ged|ing|ging)?[ -]?(?:out|off)\b", "logout"), (r"\bsign(?:s|ed|ing)?[ -]?up\b", "signup register"), (r"\b(?:check(?:s|ed|ing)?[ -]out)\b", "checkout"),
           (r"\bturn(?:s|ed)?\b(?=.*\binto\b)", "convert"), (r"\bcom(?:es?|ing) in\b", "incoming"), (r"\bworks? out\b|\bworked out\b", "calculate"), (r"\btwo[- ]factor\b", "two-factor"))


def spoken(text: str) -> str:
    """Verbs of two words as the one word that code uses for them: "signs in" is login."""
    for p, one in _SPOKEN:
        text = re.sub(p, one, text, flags=re.I)
    return text


__all__ = ["KEEP_ER", "SHORT", "SIMILAR", "forms", "root", "spoken", "stem"]
