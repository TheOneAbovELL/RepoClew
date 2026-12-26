"""How a value arrives at a sink: as part of a text that is interpreted there, kept apart from it, or not known.

A wrong alarm costs trust, and so does a wrong all-clear. Both of the first two answers need something in the
source that settles it. Everything else is "not known", with the reason.
"""

from __future__ import annotations

import re

from ..intel.flow import JS
from ..intel.flow_effects import cleaned_by
from ..intel.library import argument

TEXT, APART, UNKNOWN = "part of the text", "kept apart", "not known"
STATEMENT = re.compile(r"^(execute|executemany|executescript|exec|query|raw|prepare|run|queryForObject|queryForList|createQuery|createNativeQuery|Query|QueryRow|QueryContext|QueryRowContext|Exec|ExecContext|Raw|execute_sql|find_by_sql|whereRaw|mysqli_query|pg_query)$")
_BUILT = re.compile(r"put into text|[+%.]\s*[\"'`]|[\"'`]\)?\s*[+%.]|\b(format|sprintf|Sprintf|concat)\(\)|\|\|")
_AS_DATA = re.compile(r"(^|\.)(jsonify|JsonResponse|JSONResponse|json|jsonp|JSON|IndentedJSON|SecureJSON|JSONP|PureJSON|AsciiJSON|XML|YAML|ProtoBuf|Json)$")
NORMALISED = re.compile(r"\b(normpath|realpath|abspath|resolve|normalize|Clean|Abs|EvalSymlinks|getCanonicalPath|getCanonicalFile|toRealPath|GetFullPath|expand_path)\(\)")
_FIXED = r"""(?:\w+[.:]+)*(?:[A-Z][A-Z0-9_]+|\w*(?:[aA]llow|[pP]ermitted|[wW]hitelist)\w*)|[\[({](?:\s*(?:"[^"]*"|'[^']*'|-?\d+)\s*,?)+[\])}]"""
_LITERAL = r"""(?:"[^"]*"|'[^']*')"""
_HOST = re.compile(r"""["'`]https?://[^/"'`\s${}%<]+/""")
_FIRST_IS_CONTEXT = re.compile(r"Context$")


def _atoms(cond: str, yes: bool = True) -> list[tuple[str, bool]]:
    """What must hold for a condition to come out as ``yes``: (test, whether it is true). Only what follows for certain."""
    cond = cond.strip()
    while cond.startswith("(") and _closing(cond, 0) == len(cond) - 1:
        cond = cond[1:-1].strip()
    if m := re.match(r"(?:not\b|!(?!=))\s*", cond):
        rest = cond[m.end():]
        if rest.startswith("(") and _closing(rest, 0) == len(rest) - 1 or not re.search(r"\b(?:and|or)\b|&&|\|\|", rest):
            return _atoms(rest, not yes)
    parts, depth, start = [], 0, 0
    joins = r"\s(?:and)\s|&&" if yes else r"\s(?:or)\s|\|\|"
    for m in re.finditer(rf"""[(\[{{]|[)\]}}]|"[^"]*"|'[^']*'|{joins}""", cond):
        if m[0] in ("(", "[", "{"):
            depth += 1
        elif m[0] in (")", "]", "}"):
            depth -= 1
        elif depth == 0 and m[0][0] not in "\"'":
            parts.append(cond[start:m.start()])
            start = m.end()
    if parts:
        return [x for p in [*parts, cond[start:]] for x in _atoms(p, yes)]
    mixed = re.search(r"\s(?:and|or)\s|&&|\|\|", re.sub(r"""\([^()]*\)|"[^"]*"|'[^']*'""", "", cond))
    return [] if mixed or "…" in cond else [(cond, yes)]


def _closing(said: str, at: int) -> int:
    depth = 0
    for i in range(at, len(said)):
        depth += (said[i] in "([{") - (said[i] in ")]}")
        if depth == 0:
            return i
    return -1


def compared(cond: str, name: str) -> bool:
    """Whether a condition that holds leaves only fixed values for a variable: ``name in ALLOWED``, ``name == "a"``."""
    v = re.escape(name)
    for test, yes in _atoms(cond):
        same = [rf"{v}\s*={{2,3}}\s*{_LITERAL}", rf"{_LITERAL}\s*={{2,3}}\s*{v}", rf"{v}\.equals\({_LITERAL}\)", rf"{_LITERAL}\.equals\({v}\)", rf"{v}\s+in\s+(?:{_FIXED})", rf"(?:{_FIXED})\.(?:includes|has|contains|Contains|include\?)\({v}\)", rf"slices\.Contains\((?:{_FIXED}),\s*{v}\)", rf"in_array\({v},\s*(?:{_FIXED})(?:,\s*true)?\)"]
        other = [rf"{v}\s*!={{1,2}}\s*{_LITERAL}", rf"{v}\s+not\s+in\s+(?:{_FIXED})"]
        if any(re.fullmatch(x, test, re.S) for x in (same if yes else other)):
            return True
    return False


def inside(cond: str, name: str) -> bool:
    """Whether a condition that holds says that a path begins with a folder."""
    v = re.escape(name)
    return any(yes and re.fullmatch(rf"{v}(?:\.(?:startswith|startsWith|StartsWith|start_with\?|is_relative_to)\((?!\s*[\"']{{2}}).+\))|strings\.HasPrefix\({v},.+\)", test, re.S) for test, yes in _atoms(cond))


def built(steps: list[dict]) -> bool:
    """Whether the value was put into a longer text on its way."""
    return any(_BUILT.search(s["change"]) for s in steps)


_MAPPED = re.compile(r"^(create|create!|save|save!|saveAll|saveAndFlush|add|add_all|persist|get|get_or_create|update_or_create|find|findById|find_by|find_by!|filter|exclude|update|update!|insert|values|findUnique|findFirst|findMany|upsert|bulk_create)$")


def _database(call: dict, arg: dict, steps: list[dict], mapped: bool) -> tuple[str, str]:
    if mapped and _MAPPED.match(call["name"]) and (arg["kw"] or not built(steps)):
        return APART, "The object mapper sends it as a value, separately from the statement."
    if known := _dangerous(call, "database"):
        if (at := argument(call["lib"], arg)) in call["lib"]["weak"]:
            return UNKNOWN, f"{call['name']}() has several forms, and which one is used here is not known."
        if at not in known:
            return (APART, "It is handed over separately from the statement.") if arg["index"] > 0 or arg["kw"] else (UNKNOWN, "What the database library does with it is not known.")
        return _statement(steps)
    if not STATEMENT.match(call["name"]):
        return UNKNOWN, f"Whether {call['name']}() keeps values apart from its statement cannot be read from this call."
    first = 1 if _FIRST_IS_CONTEXT.search(call["name"]) else 0
    if arg["kw"] in ("params", "parameters", "vars", "args", "values") or not arg["kw"] and arg["index"] > first:
        return APART, "It is handed over separately from the statement."
    return _statement(steps)


def _dangerous(call: dict | None, kind: str) -> set[str]:
    """The arguments that a library is known to read as a statement, a command, a path or an address."""
    lib = call["lib"] if call else None
    return {at for at, to in lib["sinks"].items() if to == kind and at not in lib["weak"]} if lib and lib["sure"] else set()


def _statement(steps: list[dict]) -> tuple[str, str]:
    if built(steps):
        return TEXT, "It becomes part of the text of the statement."
    if len([s for s in steps if s["change"]]) == 0:
        return TEXT, "It is used as the statement itself."
    return UNKNOWN, "How it is put into the statement cannot be read from the source."


def _process(call: dict, arg: dict, said: str, steps: list[dict]) -> tuple[str, str]:
    whole = call["text"]
    if call["callee"] in ("os.system", "os.popen", "eval", "exec", "system", "popen", "shell_exec", "passthru", "Function") or "shell=True" in whole.replace(" ", ""):
        return TEXT, "It becomes part of a command or of code that is run."
    if re.search(r"[\"'](-c|/c)[\"']", whole):
        return UNKNOWN, "The command starts another shell, and which part the value takes there is not worked out."
    if call["callee"].startswith("subprocess.") and arg["index"] == 0 and said.startswith("[") or call["callee"] == "exec.Command" and arg["index"] > 0:
        return APART, "It is one argument of the program and does not pass through a shell."
    if (known := _dangerous(call, "process")) and argument(call["lib"], arg) in known:
        if call["name"] in ("arg", "args"):
            return APART, "It is one argument of the program and does not pass through a shell."
        if not any(re.search(r"[\[{]", s["text"]) for s in steps[-3:]):
            return TEXT, "It decides what is run."
    return UNKNOWN, "Whether a shell reads it cannot be told from this call."


def _answer(language: str, call: dict | None, steps: list[dict], said: str) -> tuple[str, str]:
    if call is not None and re.search(r"(?i)redirect", call["callee"]) or re.search(r"[\"']redirect:", said):
        return UNKNOWN, "It takes part in choosing the address that the browser is sent to. Whether other addresses are refused cannot be read from the source."
    if call is not None:
        if _AS_DATA.search(call["callee"]):
            return APART, "It is sent as data, not as a page."
        if language == "go" and re.search(r"\.(String|SendString)$", call["callee"]):
            return APART, "It is sent as plain text."
        if re.search(r"render_template_string$", call["callee"]) and built(steps):
            return TEXT, "It becomes part of a template, which is code."
    elif language == "python" and re.match(r"return\s*[{\[]", said):
        return APART, "It is sent as data, not as a page."
    if built(steps) and any(re.search(r"<\s*/?[a-zA-Z]", s["text"]) for s in steps):
        return TEXT, "It becomes part of the text of a page."
    return UNKNOWN, "Whether it is escaped before it is shown cannot be read from the source."


def judge(language: str, node: dict, call: dict | None, arg: dict | None, steps: list[dict], passed: list[tuple[str, dict]], mapped: bool = False, label: str = "") -> dict:
    """``mapped``: the index ties the call to a model, with certainty. ``call`` and ``arg`` describe the sink when it is a call. ``passed`` lists (language, call) for each call on the way."""
    kind = node["sink"]
    for lang, c in reversed(passed):
        kinds, words = cleaned_by(lang, c["callee"])
        if kind in kinds:
            return {"verdict": APART, "safe": True, "cleaned": f"On the way it {words}, by {c['callee']} in line {c['line']}.", "note": ""}
    if label == "compared":
        return {"verdict": APART, "safe": True, "cleaned": "It is compared with fixed values first, and only those get here.", "note": ""}
    if label == "path checked" and kind == "file":
        return {"verdict": APART, "safe": True, "cleaned": "The path is made plain first, and then only accepted inside a certain folder.", "note": ""}
    verdict, why = UNKNOWN, "What happens to it there cannot be read from the source."
    if kind == "database" and call is not None and arg is not None:
        verdict, why = _database(call, arg, steps, mapped)
    elif call is None and kind in ("database", "process") and node["role"] == "sink":
        verdict, why = _statement(steps) if kind == "database" else (TEXT, "It decides what is run.")
    elif kind == "process" and call is not None and arg is not None:
        verdict, why = _process(call, arg, node["text"], steps)
    elif kind == "response":
        call = call or next((c for _, c in passed if re.search(r"(^|\.)(jsonify|JsonResponse|JSONResponse)$", c["callee"])), None)
        verdict, why = _answer(language, call, steps, node["text"])
    elif kind == "page":
        if re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", node["text"] + (call["callee"] if call else "") + node["name"]):
            verdict, why = TEXT, "It becomes part of the page as HTML."
        elif call is not None and arg is not None and argument(call["lib"], arg) in _dangerous(call, "page"):
            verdict, why = TEXT, "It becomes part of the page as HTML."
        elif call is None and language in JS and re.match(r"\{", node["text"]) and "=" not in node["change"] and not node["change"].startswith("attribute"):
            verdict, why = APART, "The page library shows it as text."
        else:
            why = "Whether it is escaped before it is shown cannot be read from the source."
    elif kind == "network" and call is not None and arg is not None:
        if argument(call["lib"], arg) in _dangerous(call, "network") or arg["index"] == 0 and not arg["kw"] or arg["kw"] == "url":
            verdict, why = TEXT, "It becomes part of the address that is contacted."
            if any(_HOST.search(s["text"]) for s in steps):
                verdict, why = UNKNOWN, "The host is written in the source, so the value only takes part in what follows it."
        elif arg["kw"] in ("json", "data", "body", "params", "files") or language in JS and arg["index"] == 1:
            verdict, why = APART, "It is sent as content and does not change the address."
    elif kind == "file" and call is not None and arg is not None and (argument(call["lib"], arg) in _dangerous(call, "file") or arg["index"] == 0 and re.search(r"(^|\.)(open|remove|unlink|rename|replace|mkdir|makedirs|rmdir|readFile\w*|writeFile\w*|createReadStream|createWriteStream|Open|OpenFile|Create|ReadFile|WriteFile|Remove|RemoveAll|fopen|file_get_contents|file_put_contents)$", call["callee"])):
        verdict, why = TEXT, "It becomes part of the path, so it takes part in choosing the file."
    safe = verdict == APART
    return {"verdict": verdict, "safe": safe, "cleaned": why if safe else "", "note": "" if safe else why}


__all__ = ["APART", "NORMALISED", "TEXT", "UNKNOWN", "built", "compared", "inside", "judge"]
