"""What a question asks for, read from its words alone. Nothing here looks at a repository.

A question becomes one or more clauses. Each clause has an intent (what kind of answer fits), the names and
phrases that it is about, filters, and the level of its reader. Which code is meant is decided later.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

NAME = r"[A-Za-z_$@][\w$]*(?:(?:\.|::|#|->|\\)[A-Za-z_]\w*)*"
_ASKS = r"(?:who|what|where|why|how|which|when|is|are|does|do|can|could|list|show|explain|describe|tell|find|give|trace|compare)"


@dataclass(frozen=True)
class Clause:
    text: str
    intent: str
    about: tuple[str, ...] = ()  # phrases that the intent needs, as they were written: the two ends of a path, a setting, a thing to list
    relation: str = ""  # for lists: inherits, implements or empty
    refers: bool = False  # "it", "this": the subject is the one of the clause or question before


@dataclass(frozen=True)
class Question:
    text: str
    clauses: tuple[Clause, ...]
    level: str = "intermediate"
    filters: dict[str, str] = field(default_factory=dict)

    @property
    def beginner(self) -> bool:
        return self.level == "beginner"


FILTERS = ("lang", "language", "path", "kind", "calls", "calledby", "name", "test")
_FILTER = re.compile(rf"(?<!\S)({'|'.join(FILTERS)}):(\"[^\"]+\"|[^\s\"]+)", re.I)


def take_filters(text: str) -> tuple[str, dict[str, str]]:
    """``lang:python path:src/ kind:class calls:save`` anywhere in a question narrows what is searched."""
    found = {}
    for m in _FILTER.finditer(text):
        key = {"language": "lang"}.get(m[1].lower(), m[1].lower())
        found[key] = m[2].strip('"')
    return re.sub(r"\s+", " ", _FILTER.sub(" ", text)).strip(), found


# ---- one intent for each clause ----------------------------------------------------------
# In this order: the first that fits is taken, so a narrow form stands before a broad one.
_X = _Y = r"(.+?)"
_REPO = r"(?:repo(?:sitory)?|project|app(?:lication)?|codebase|program|system|library|framework|package|software|tool|code)"
_RULES: tuple[tuple[str, str], ...] = (
    ("versions", r"\b(?:what|which|how)\b.*\b(?:changed|changes|difference|differences|different|new|added|removed)\b.*\b(?:version|versions|update|release|import)\b|\bcompare\b.*\bversions?\b|\bwhat(?: has|'s| is)? (?:changed|new)\W*$"),
    ("history", r"^\W*who (?:wrote|created|made|maintains|owns|is the (?:author|maintainer))|\b(?:when|what year) (?:was|were|did)\b.*\b(?:written|created|released|added|changed|start)|\b(?:last|latest) (?:commit|release|change)\b|\bgit (?:history|blame|log)\b"),
    ("judgement", r"\b(?:is|are) there (?:a |any |some )?(?:bugs?|mistakes?|problems?|vulnerabilit\w+|security (?:holes?|issues?))\b|\b(?:any|find) (?:bugs?|vulnerabilit\w+)\b|\b(?:how (?:fast|slow)|performance|throughput|latency|benchmark results?)\b.*\b(?:production|compared|than|per second)\b|\bhow many (?:users|customers|people|downloads|stars)\b|\bhow much (?:does|did) .* cost\b|\bis (?:it|this|the code)(?: \w+)? (?:safe|secure|good|bug.?free|production.ready)\b"),
    ("compare", rf"\b(?:differences?|distinction)\s+between\s+{_X}\s+and\s+{_Y}\W*$|^\W*compare\s+{_X}\s+(?:and|with|to)\s+{_Y}\W*$|\bhow\s+(?:does|do|is|are)\s+{_X}\s+(?:differ(?:ent)?|vary)\s+from\s+{_Y}\W*$|^\W*{_X}\s+(?:vs\.?|versus)\s+{_Y}\W*$"),
    ("path", rf"\b(?:connections?|path|link|relationship|relation|chain|way)\s+(?:is there\s+)?(?:between|from)\s+{_X}\s+(?:and|to)\s+{_Y}\W*$|\bwhat\s+(?:connects|links|relates)\s+{_X}\s+(?:with|to|and)\s+{_Y}\W*$|\bhow\s+(?:does|do|can|is|are|did)\s+{_X}\s+(?:reach(?:es)?|get\s+to|lead\s+to|end\s+up\s+(?:in|at|calling)|arrive\s+at|connected\s+(?:to|with)|related\s+to|linked\s+to)\s+{_Y}\W*$|\b(?:does|can|could)\s+{_X}\s+(?:ever\s+)?(?:reach|end\s+up\s+(?:in|at|calling)|lead\s+to)\s+{_Y}\W*$|\btrace\s+(?:the\s+\w+\s+)?from\s+{_X}\s+to\s+{_Y}\W*$"),
    ("connect", r"front.?end.*back.?end|back.?end.*front.?end|\b(?:client|browser|interface|ui)\b.*\b(?:talk|communicat\w*|connect\w*|speak)\b.*\b(?:server|api|backend)\b"),
    ("overview", rf"\b(?:read|look at|open|understand) first\b|\bwhere (?:do|should|can) (?:i|we|one) (?:start|begin)\b|\bgood (?:place|point) to start\b|\bstart reading\b|\bwhat (?:does|is|'s)\s+(?:this|the|your)\s+(?:\w+\s+)?{_REPO}\s*(?:do|for|about|used for)?\W*$|\b(?:explain|describe|summari[sz]e|overview of)\s+(?:this|the|me the)?\s*(?:\w+\s+)?{_REPO}\W*$|^\W*overview\b|\bhow (?:does|is) (?:the |this )?(?:complete|whole|entire|this)\s+{_REPO}\s+(?:work|built|function)\b|\bwhat (?:is|does)\s+(?:this|the)\s+{_REPO}\s*(?:do|does|for|about|used for|\W*$)"),
    ("start", rf"\b(?:what|which\s+\w+)\s+(?:starts?|runs?|comes? up)\s+first\b|\b(?:which|what) (?:services|containers)\b|\b(?:docker|compose)\b.*\b(?:start|run|up|build)s?\b|\bwhere\b.*\b(?:start|begin|entry)s?\b|\bentry ?points?\b|\b(?:start|begin)s? (?:execut|run)|\bwhat happens (?:when|if|as|once|after)\s+(?:the |this |my |our |an? )?(?:{_REPO}|server|service|process|site|website)\s+(?:starts?|boots?|launch(?:es)?|loads?|begins?|is started|comes up|runs?)\b|\b(?:start-?up|boot|initiali[sz]ation) (?:sequence|order|process|steps)\b|\bhow does (?:it|the \w+|this \w+) (?:start|boot)(?: up)?\W*$|\bwhat (?:runs|happens) (?:first|at start-?up|on start-?up)\b"),
    ("architecture", rf"\b(?:architecture|design patterns?|circular|cycl(?:e|es|ic)|monorepo)\b|\b(?:which|what)\b.*\blayers\b|\bhow (?:is|are) (?:the |this )?(?:code|{_REPO}|files|folders|source)\s*(?:base)?\s+(?:structured|organi[sz]ed|laid out|split|arranged|divided)\b|\bmain (?:parts|components|modules|building blocks|pieces)\b|\b(?:folder|directory|project|code) structure\b"),
    ("license", r"\blicen[cs]e[ds]?\b"),
    ("dependencies", r"\b(?:which|what)\b.*\b(?:dependenc\w*|librar\w*|packages?|frameworks?|third.party)\b.*\b(?:use[sd]?|using|need\w*|depend\w*|have|has|there|rel(?:y|ies)|require\w*|import\w*|built)\b|\bdependencies\b\W*$|\bwhat does (?:it|this \w+|the \w+) depend on\W*$"),
    ("languages", r"\b(?:which|what)\b.*\b(?:programming )?languages?\b.*\b(?:written|used|use|repo|project|in)\b|\bwhat (?:is|was) (?:it|this)[\w ]* written in\b"),
    ("tested", r"\b(?:is|are)\s+(?!(?:it|this|the code|the project|the app)\W*tested\b\W*$).*\btested\b|\b(?:which|what)\s+tests?\b.*\b(?:cover|check|test|run|for|call|exercise|break|fail|should|touch)\w*\b|\bwhat tests\b|\btests? (?:for|of|that cover)\b|\bwhat (?:covers|tests)\s+`?\w+|\bhas .* tests?\b"),
    ("tests", r"\bwhere\b.*\btests?\b(?:\s+(?:files?|code|suite|live|located|kept|stored))*\W*$|\bwhich tests\b(?!.*\b(?:cover|check|test|call|for)\b)|\bhow (?:do|can|to|are) (?:i |we |the )?(?:run )?(?:the )?tests?\b|\b(?:is|are) (?:it|this|the code)[\w ]*\btested\b|\btest (?:suite|coverage|setup)\b"),
    ("instructions", rf"\bhow (?:do|can|should|to)\b.*\b(?:install|set ?up|build|start|run|launch|deploy)\b(?: it| this| (?:the|this) (?:{_REPO}|server))?\W*(?:locally)?\W*$|\b(?:installation|getting started|setup) (?:steps|instructions|guide)\b"),
    ("protected", r"\b(?:which|what)\b.*\b(?:endpoints?|routes?|pages?|urls?|requests?|apis?)\b.*\b(?:need|require|protected|guarded|secured|signed.?in|log(?:ged)?.?in|auth\w*|public|open)\b|\bwhat (?:runs|happens) before\s+(?:the )?(?:handlers?|endpoints?|routes?|every request)\b"),
    ("before", r"\b(?:what|who|which\s+\w+)\s+(?:runs?|happens?|executes?|is (?:run|called|executed|checked)|checks?\s+(?:run|happen)|comes?|must (?:run|pass))\s+(?:right |just )?(?:before|ahead of)\b|\bwho (?:is|are|can|may)\s+(?:allowed|permitted|able|call|access|use|reach|open|see)\b|\b(?:is|are)\b.*\b(?:protected|guarded|secured|public|open to|behind a (?:login|check))\b|\b(?:does|do)\b.*\b(?:need|require)\b.*\b(?:login|log.?in|sign.?in|token|auth\w*|permission|role)\b|\b(?:which|what) (?:checks?|guards?|middlewares?|filters?|permissions?|interceptors?)\b.*\b(?:protect|guard|run|apply|applies|before|for|on|needed|required)\b"),
    ("listing", rf"\b(?:which|what|list|show)\b(?:\s+(?:all|me|the|of|other))*\s+(?:\w+\s+)?(?:class(?:es)?|types?|interfaces?|structs?|models?|enums?|things?|exceptions?|errors?|components?)?\s*(?:that\s+)?(?P<relation>extends?|inherits?(?:\s+from)?|derives?(?:\s+from)?|subclass(?:es)?(?:\s+of)?|implements?|implementing|extending|inheriting(?:\s+from)?)\s+(?:the\s+)?{_X}\W*$|\b(?P<relation2>subclasses|implementations|implementers|implementors)\s+of\s+(?:the\s+)?(.+?)\W*$"),
    ("endpoints", r"(?<!\w)(?!what happens)(?:which|what|list|show|are there(?: any)?|how many)\b(?!\s+(?:function|method|class|code|file|module))(?:\s+[\w/\-]+){0,4}?\s+(?:endpoints?|routes?|urls?|rest api|api (?:methods|addresses))\b|^\W*(?:endpoints?|routes?|api)\W*$|\bwhere (?:is|are) the (?:rest )?(?:api|endpoints?|routes?)\b"),
    ("settings", r"\b(?:which|what|list|show)\b.*\b(?:environment variables?|env vars?|settings|config(?:uration)? (?:options|keys|values)|options can)\b|\bwhat can (?:be|i) configured?\b"),
    # "When an order is deleted" is an event in the program. "If I delete this function" is a change to the code.
    ("flow", r"^(?!.*(?:\b(?:function|method|class|file|module|parameter|argument|column|field|import|line|code|code ?base|dependency|interface|type|constant|variable)\b|`|\w\(\)|[a-z]_[a-z]|(?-i:[a-z][A-Z])|\.\w{1,4}\b|\b(?:i|we|you)\s+(?:\w+\s+)?(?:chang|modif|edit|refactor|delet|remov|renam|drop)))(?:.*\b(?:when|if|after|once|as soon as|whenever)\b.*\b(?:is|are|gets?|was|were|has been|have been)\s+(?:being\s+)?(?:delet|remov|chang|updat|edit|modif|renam)\w*|.*\b(?:when|if|after|once|whenever)\s+(?:a|an|the|some|any)?\s*\w+\s+(?:deletes|removes|changes|updates|edits|modifies|renames)\b)"),
    ("impact", r"\b(?:before|when|if|by)\b.*\b(?:chang\w*|modif\w*|edit\w*|refactor\w*|delet\w*|remov\w*|renam\w*)\b|\b(?:impact|breaks?|affect(?:s|ed)?)\b|\bsafe to\b|\bcan (?:i|we) (?:safely )?(?:change|remove|delete|rename|modify|drop)\b|\bwhat (?:depends|relies) on\b"),
    ("why", r"\bwhy\b|\bwhat(?:'s| is| was) the (?:reason|purpose|point|idea)\b|\bhow come\b|\bwhat for\b"),
    ("callers", r"\b(?:who|what|which\s+\w+)\s+(?:calls?|uses?|invokes?|triggers?|raises?|throws?|references?|reads?|imports?|creates?|depends? on)\b(?!\s+(?:is|are|does)\b)|\bwhere\b.*\b(?:called|used|invoked|referenced|read|imported|needed)\b|\b(?:callers?|usages?|uses) of\b|\bused by\b|\bwhere (?:do|does) .* (?:use|call|read)\b"),
    ("callees", r"\bwhat (?:does|do|else does)\s+(.+?)\s+(?:call|use|depend on|rely on|invoke|need)\W*$|\bwhich (?:functions|methods) does\s+(.+?)\s+call\W*$"),
    ("stored", r"^\W*(?:which|what)\s+(?:kind of |type of )?database\b|\b(?:database|data|persistence|storage) layer\b|\b(?:connect\w*|talks?|speaks?)\b.*\b(?:database|db)\b|^\W*(?:which|what|list|show)\s+(?:me\s+)?(?:all\s+)?(?:the\s+)?(?:\w+\s+)?(?:tables?|entities|data ?models?|models|data|information)\b(?!.*\b(?:code|function)\b)|\b(?:database|db) (?:schema|tables?|structure|layout)\b|\bdata ?models?\b|^\W*what (?:is|are|gets?|does it|do they)\b.*\b(?:stored?|saved?|kept|persisted)\b"),
    ("flow", r"^\W*(?:so\s+|and\s+)?what happens\b"),
    ("changes", r"\b(?:where|which|what|who)\b.*\b(?:chang(?:e|es|ed|ing)|modif(?:y|ies|ied)|writ(?:e|es|ten)|updat(?:e|es|ed)|sets?|sav(?:e|es|ed)|stor(?:e|es|ed)|insert(?:s|ed)?|delet(?:e|es|ed)|increas(?:e|es|ed)|decreas(?:e|es|ed)|creat(?:e|es|ed)|mutat(?:e|es|ed)|assigned)\b"),
    ("flow", r"\bwhat happens\b|\b(?:flow|sequence|journey|lifecycle|life cycle)\b|\bstep by step\b|\btrace\b|\bwalk me through\b|\b(?:path|way|route|steps?|journey) (?:of|that|does|do)\b.*\b(?:takes?|goes|go|follows?)\b|\bhow (?:does|do)\b.*\bget (?:from|all the way)\b|\bfrom start to (?:end|finish)\b|\bend[- ]to[- ]end\b"),
    ("list", r"^\W*(?:which|list|show me (?:all|the)|show all|what (?:are|kinds? of|types? of|sorts? of))\b"),
    ("where", r"^\W*(?:where|in which (?:file|folder|module)|locate|find)\b"),
    ("how", r"\bhow\b|\bwhen (?:does|is|are|do)\b|\bin what way\b"),
    ("what", r"\bwhat\b|\b(?:explain|describe|tell me|show)\b|\bmeaning of\b|\bwho\b|\b(?:is|are|does|can)\b"),
)
_COMPILED = tuple((name, re.compile(p, re.I)) for name, p in _RULES)
_SUBTYPE = re.compile(r"implement", re.I)
_BACK = re.compile(r"\b(?:it|its|this|that|these|those|they|them|he|she)\b(?!\s+(?:repo\w*|project|app\w*|codebase|program|system|library|framework|package|folder|file|function|class|method)\b)", re.I)
_LEVEL = (("beginner", r"\bbeginners?\b|\bsimpl(?:e|y|er)\b|\bnew to\b|\bnon-?technical\b|\blike i(?:'m| am) (?:five|5)\b|\bplain (?:words|english)\b|\bnovice\b|\bjust starting\b"), ("deep", r"\b(?:in (?:great )?(?:detail|depth)|deeply|thorough(?:ly)?|exactly|internals)\b"))


_FOR_WHOM = re.compile(r"\b(?:in|with|using)\s+(?:very\s+)?(?:simple|plain|easy|great|more)\s+(?:words|terms|english|language|detail)\b|\b(?:to|for)\s+(?:a\s+|an?\s+absolute\s+)?(?:beginners?|newcomers?|novices?)\b|\blike i(?:'m| am) (?:five|5)\b|\bas if i(?:'m| am| was| were)\s+(?:a\s+|an\s+)?(?:\w+\s+)?(?:beginner|novice|newcomer|child|student)\b", re.I)


def _phrase(t: str | None) -> str:
    """A phrase without the words that only lead to it."""
    t = re.sub(r"\s+", " ", (t or "").strip(" ?.!,;:"))
    return re.sub(r"^(?:the|a|an|our|my|this|that)\s+", "", t, flags=re.I)


def read_clause(text: str) -> Clause:
    for name, rx in _COMPILED:
        m = rx.search(text)
        if m is None:
            continue
        got = m.groupdict()
        named = {rx.groupindex[k] for k in got}
        about = tuple(_phrase(x) for i, x in enumerate(m.groups(), 1) if x and i not in named)
        relation = got.get("relation") or got.get("relation2") or ""
        relation = "implements" if _SUBTYPE.search(relation) else "inherits" if relation else ""
        return Clause(text, name, about, relation, bool(_BACK.search(text)))
    return Clause(text, "topic", (), "", bool(_BACK.search(text)))


def split(text: str) -> list[str]:
    """The questions in one message. "What does it do and who calls it?" is two."""
    out = []
    for part in re.split(r"(?<=[?!])\s+|(?<=[a-z\d)`])[.;]\s+(?=[A-Z`])|\n+", text):
        out += re.split(rf",?\s+and\s+(?:also\s+)?(?={_ASKS}\b)|;\s+", part, flags=re.I)
    return [p.strip() for p in out if p and p.strip()]


def understand(text: str) -> Question:
    said, filters = take_filters(text.strip())
    level = next((name for name, p in _LEVEL if re.search(p, said, re.I)), "intermediate")
    said = _FOR_WHOM.sub(" ", said).strip() or said
    parts = split(said) or [said or text.strip()]
    asking = [p for p in parts if re.search(rf"\?|^\W*(?:and\s+)?{_ASKS}\b", p, re.I)]
    if asking and len(parts) > 1:  # "I am new to programming." says who asks, and "It fails." is no question either
        parts = asking
    clauses = []
    for i, p in enumerate(parts[:4]):
        c = read_clause(p)
        if i and not c.about and not re.search(NAME.replace("*", "+", 1), re.sub(rf"\b{_ASKS}\b", "", p, flags=re.I)):
            c = replace(c, refers=True)
        clauses.append(c)
    return Question(text.strip(), tuple(clauses), level, filters)


# ---- names written in a phrase -------------------------------------------------------------
HEADER = re.compile(r"(?<![\w-])[A-Z][A-Za-z]*(?:-[A-Z][A-Za-z]*)+(?![\w-])")  # X-Powered-By, Content-Type
SETTING = re.compile(r"(?<![\w/.])(?:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)(?![\w(])")
_QUOTED = re.compile(r"[`'\"“‘]([^`'\"”’\n]{2,80})[`'\"”’]")
ROUTE = re.compile(r"(?:\b(GET|POST|PUT|PATCH|DELETE)\s+)?(?<![\w.])(/[\w/{}\-:.<>]+)")
_DOTTED = re.compile(r"\b[a-z][\w-]*(?:\.[a-z][\w-]*){1,6}\b")


def routes_in(text: str) -> list[tuple[str, str]]:
    """(method or empty, address) for each address in a text, with its variable parts written {like_this}, as the index has them."""
    found = [(m[1] or "", m[2].rstrip("/.?") or "/") for m in ROUTE.finditer(text)]
    return [(method, re.sub(r"(?<=/):(\w+)|<(?:\w+:)?(\w+)>", lambda m: "{" + (m[1] or m[2]) + "}", p)) for method, p in found]


def settings_in(text: str) -> list[str]:
    """Names in the form of a setting: UPPER_CASE anywhere, or something in quotes next to the word setting."""
    out = SETTING.findall(text)
    if re.search(r"\b(?:settings?|options?|config\w*|propert(?:y|ies)|variables?|flags?|keys?|env\w*)\b", text, re.I):
        out += [q for q in _QUOTED.findall(text) if q not in out]
        out += [q for q in _DOTTED.findall(text) if q not in out]
    return list(dict.fromkeys(out))


def quoted(text: str) -> list[str]:
    return _QUOTED.findall(text)


__all__ = ["FILTERS", "HEADER", "NAME", "ROUTE", "Clause", "Question", "quoted", "read_clause", "routes_in", "settings_in", "split", "take_filters", "understand"]
