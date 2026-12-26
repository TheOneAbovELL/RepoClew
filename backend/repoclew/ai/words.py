"""Text as words: which words of a question tell something, and how names are cut into them."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache

from ..intel.explain import words
from .vocabulary import stem

STOP = set("""a an and are as at be by can do does for from has have how i if in into is it its not no nor me my of on or our should so that the their them then there these they this to
 us was we what when where which who why will with work works worked would you your explain describe tell show please happens happen code
 repository repo project app beginner am understand modifying implement implements feature about""".split())
PLAIN = STOP | set("file files function functions class classes call called calls use uses used application before after user web list name line".split())  # never a name of their own in a question


# Words that say nothing about the subject. When only these are found, the subject itself was not.
GENERIC = {"frontend", "backend", "layer", "five", "hook", "see", "seen", "answer", "plain", "possibl", "deal", "avoid", "extra", "try", "tri", "sai", "ask", "care", "tak", "goe", "went", "leav", "still", "also", "just", "actual", "exactl", "through", "two", "peopl", "person", "time", "same", "ever", "alway", "never", "way", "alive", "custom", "own", "decid", "protect", "protection", "mechan", "hold", "contain", "becom", "becam", "affect", "break", "impact", "disk", "fil", "function", "class", "call", "us", "use", "used", "application", "before", "given", "giv", "kept", "keep", "out", "found", "foun", "sent", "shown", "done", "chosen", "choos", "taken", "held", "put", "allow", "turn", "web", "produc", "exist", "let", "list", "wrong", "else", "again", "once", "befor", "after", "someon", "user", "lin", "say", "nam", "handl", "mak", "get", "set", "ad", "run", "process", "manag", "support", "creat", "need", "want", "thing", "place", "part", "kind", "system", "library", "framework", "packag", "modul", "world", "new", "good", "best", "written", "take", "going", "go", "someone", "something", "between", "inside", "each", "every", "any", "all", "most", "right", "current", "chang", "find", "look", "read", "know", "about", "like", "arriv", "receiv", "send", "return", "stor", "sav", "start", "stop", "show", "display", "print", "open", "clos", "com", "determin", "match", "load", "check", "connect", "appear", "occur",
           "finish", "end", "don", "work", "enabl", "configur", "creation", "implementation", "logic", "main", "mean", "real", "exact", "first", "last", "next", "different", "wher", "without", "with"}
GENERIC |= {stem(w) for w in GENERIC}
# Words that describe what kind of answer is wanted, or the way from A to B. That a program does not contain them says nothing.
FRAME = {stem(w) for w in """step steps path route routes way ways stage stages phase journey flow sequence order chain trace until till end start begin beginning finally happen happens take takes reach reaches
 arrive arrives travel travels go goes pass passes move moves follow follows get gets request action moment result effect click clicked press button behind scenes exactly overall whole complete
 behaviour behavior thing things case someone somebody people""".split()}


@lru_cache(maxsize=100_000)
def _cut(word: str) -> tuple[tuple[str, str], ...]:
    """(stem, part) for each meaningful part of one word. The same words come back all the time."""
    return tuple((stem(p), p) for p in words(word).split() if len(p) > 1 and p not in STOP)


_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_\-]*")


def _pairs(text: str) -> Iterator[tuple[str, str]]:
    for w in _WORD.findall(text):
        yield from _cut(w) if len(w) <= 100 else ((stem(p), p) for p in words(w[:2000]).split() if len(p) > 1 and p not in STOP)


def terms(text: str) -> dict[str, str]:
    """Meaningful words of a text: stem -> the word as it was written."""
    out: dict[str, str] = {}
    for t, p in _pairs(text):
        out.setdefault(t, p)
    return out


def tokenize(text: str) -> list[str]:
    return [t for t, _ in _pairs(text)]

# Of those, words that add nothing at all next to a subject: "error handling" is about errors.
EMPTY = {"handl", "protection", "protect", "mechan", "system", "manag", "support", "logic", "process", "implementation", "featur", "part"}

# "What does show do?" asks for a function called show. These words are no names even there.
NEVER_NAMES = set("""a an the it its this that these those they them he she you we i me us one all any each every something anything everything nothing someone anyone here there code project repo repository app application program system
 library framework package software tool user users file files function functions class classes method methods page server service thing things what which who where when why how and or not do does is are can in on at to of for from with by""".split())


__all__ = ["FRAME", "NEVER_NAMES", "EMPTY", "GENERIC", "PLAIN", "STOP", "terms", "tokenize"]
