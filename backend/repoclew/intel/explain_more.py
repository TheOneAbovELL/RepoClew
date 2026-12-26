"""Line by line explanations for Elixir and Solidity.

The general explainer reads the statements of a syntax tree. In these two languages the tree says too little about what a
line means (in Elixir everything is a call of a macro), so their lines are read by their form. A line that no form fits is
shown as it is, without a guess.
"""

from __future__ import annotations

import re

from .concepts import CONCEPTS
from .parsing import parse_source

LANGUAGES = ("elixir", "solidity")
MOST = 400


def _c(text: str, limit: int = 70) -> str:
    text = re.sub(r"\s+", " ", text).strip().rstrip(";").strip()
    return f"`{text if len(text) <= limit else text[: limit - 1] + '…'}`".replace("``", "`")


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def _split(text: str) -> list[str]:
    """Arguments at the first level."""
    out, depth, last = [], 0, 0
    quote = ""
    for i, ch in enumerate(text):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "([{<" and not (ch == "<" and text[i + 1: i + 2] in "-= "):
            depth += 1
        elif ch in ")]}" or ch == ">" and depth and text[i - 1: i] not in ("-", "|", "="):
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(text[last:i].strip())
            last = i + 1
    out.append(text[last:].strip())
    return [x for x in out if x]


def _logical(lines: list[str], start: int, end: int, language: str) -> list[tuple[int, int, str]]:
    """Lines joined where a bracket or an operator says that the statement goes on."""
    out: list[tuple[int, int, str]] = []
    first, text, depth, doc = 0, "", 0, False
    for i in range(start, end + 1):
        raw = lines[i - 1]
        bare = raw.strip()
        if language == "elixir" and bare.count('"""') % 2:
            doc = not doc
            if not doc:
                out.append((first, i, text))
                text, first = "", 0
                continue
            first, text = i, bare
            continue
        if doc:
            text += " " + bare
            continue
        note = language == "solidity" and (bare.startswith(("/*", "//")) or first and text.startswith("/*") and "*/" not in text) or language == "elixir" and bare.startswith("#")
        if note and not depth:  # several lines of one note
            if text:
                text += " " + re.sub(r"^\*+(?!/)\s*", "", bare)
            elif out and bare[:2] == out[-1][2][:2] and not bare.startswith("/*") and out[-1][1] == i - 1 and "SPDX" not in out[-1][2]:
                a, _, before = out.pop()
                first, text = a, f"{before} {bare.lstrip('/# ')}"
            else:
                first, text = i, bare
            if not text.startswith("/*") or "*/" in text:
                out.append((first, i, text))
                first, text = 0, ""
            continue
        if not bare:
            continue
        plain = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|//.*$|#(?!\{).*$" if language == "elixir" else r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|//.*$", "", bare)
        goes_on = language == "elixir" and bare.startswith(("|>", "|| ", "&& ", "++ ", "<> ", "and ", "or ")) and out and not text
        if goes_on:
            a, _, before = out.pop()
            first, text = a, before
        first = first or i
        text = f"{text} {bare}".strip()
        depth += sum(plain.count(x) for x in "([") - sum(plain.count(x) for x in ")]")
        if language == "elixir":
            depth += plain.count("{") - plain.count("}")
        ends = depth <= 0 and not (language == "elixir" and plain.rstrip().endswith((",", "=", "|>", "->", "<-", "++", "<>", "||", "&&", " and", " or", "\\")) and not plain.rstrip().endswith("->"))
        if ends or i - first > 60:
            out.append((first, i, text))
            first, text, depth = 0, "", 0
    if text:
        out.append((first, end, text))
    return out[:MOST]


# ---- Elixir ------------------------------------------------------------------------------------------
_ENUM = {"map": "Make a new list by changing each item of {0}", "filter": "Keep only the items of {0} that pass a test", "reject": "Leave out the items of {0} that pass a test", "each": "Do something with each item of {0}", "reduce": "Go through {0} and build up one result, starting with {1}",
         "sum": "Add up the items of {0}", "count": "Count the items of {0}", "sort": "Put {0} in order", "sort_by": "Put {0} in order by something about each item", "find": "Look for the first item of {0} that passes a test", "join": "Put the items of {0} together as one text",
         "group_by": "Sort the items of {0} into groups", "into": "Put the items of {0} into another collection", "at": "Take one item of {0} by its place", "member?": "Check whether {0} contains a value", "any?": "Check whether at least one item of {0} passes a test", "all?": "Check whether every item of {0} passes a test",
         "uniq": "Leave out repeated items of {0}", "reverse": "Turn the order of {0} around", "zip": "Pair up the items of two lists", "take": "Take the first items of {0}", "flat_map": "Change each item of {0} into several and put them in one list"}
_REPO = {"all": "Read all records that fit {0} from the database", "get": "Read one record of {0} from the database by its key; the result is `nil` when there is none", "get!": "Read one record of {0} from the database by its key; stop with an error when there is none", "get_by": "Read the record of {0} that fits, or `nil`", "get_by!": "Read the record of {0} that fits; stop with an error when there is none",
         "one": "Read the one record that fits {0}", "insert": "Store {0} in the database as a new record", "insert!": "Store {0} as a new record; stop with an error when that fails", "update": "Store the changes in {0}", "update!": "Store the changes in {0}; stop with an error when that fails", "delete": "Remove {0} from the database",
         "delete!": "Remove {0} from the database; stop with an error when that fails", "preload": "Also load the related records of {0}", "aggregate": "Work out one number over the records of {0}", "exists?": "Check whether a record fits {0}", "transaction": "Do several changes together, so that either all or none of them are kept"}


def _call_ex(text: str, piped: str = "") -> str:
    """What one call does, in words. ``piped`` stands for the value that arrives through |>."""
    t = text.strip()
    if m := re.fullmatch(r"(?:([A-Z][\w.]*)\.)?([a-z_]\w*[?!]?)\s*(?:\((.*)\)|(.*))", t, re.S):
        module, name, args = m[1], m[2], [*([piped] if piped else []), *_split(m[3] if m[3] is not None else m[4] or "")]
        shown = [a if a.startswith(("the ", "that")) else _c(a, 40) for a in args]
        table = _ENUM if module in ("Enum", "Stream") else _REPO if module and module.rsplit(".", 1)[-1] == "Repo" else {}
        if name in table and shown:
            return table[name].format(*shown, "", "")
        if module == "IO" and name in ("puts", "inspect"):
            return f"Print {shown[0] if shown else 'an empty line'}"
        if m[3] is None and not m[4]:
            return "" if not module else f"Run {_c(f'{module}.{name}')}"
        return f"Run {_c(f'{module}.{name}' if module else name)}" + (f" with {_and(shown)}" if shown else "")
    return ""


def _value_ex(text: str) -> str:
    steps = [x.strip() for x in re.split(r"\|>", text)]
    if len(steps) > 1:
        said = [f"take {_c(steps[0], 50)}"] if not (first := _call_ex(steps[0])) else [first[:1].lower() + first[1:]]
        for s in steps[1:]:
            done = _call_ex(s, "that") or f"hand it to {_c(s)}"
            said.append(done[:1].lower() + done[1:])
        whole = ", then ".join(said)
        return whole[:1].upper() + whole[1:]
    return _call_ex(text)


def _elixir(text: str, depth_last: bool) -> tuple[str, list[str]]:  # noqa: PLR0911, PLR0912
    t = re.sub(r"\s+#(?!\{)[^\"]*$", "", text).strip()
    if t.startswith("#"):
        return f"A note for people: {t.lstrip('# ')}", []
    if m := re.match(r"defmodule\s+([\w.]+)", t):
        return f"Start the module {_c(m[1])}. A module is a named group of functions.", []
    if m := re.match(r"@(moduledoc|doc)\s+(.*)", t, re.S):
        if m[2].startswith("false"):
            return "Say that this is not meant for others, so the documentation leaves it out.", []
        return f"The documentation of {'this module' if m[1] == 'moduledoc' else 'the function below'}: {re.sub(r'~[sS]?', '', m[2]).strip(' \"')[:200]}", []
    if m := re.match(r"@(\w+)\s+(.+)", t, re.S):
        kinds = {"spec": f"State which kinds of values the function takes and gives back: {_c(m[2])}.", "type": f"Give a name to a kind of value: {_c(m[2])}.", "impl": "Say that the function below does what a shared agreement (a behaviour) asks for.", "behaviour": f"Promise to have the functions that {_c(m[2])} asks for."}
        return kinds.get(m[1], f"Keep the value {_c(m[2], 50)} under the name {_c('@' + m[1])}, for use in this module."), []
    if m := re.match(r"(use|import|alias|require)\s+(.+)", t, re.S):
        what = _c(m[2].split(",")[0] if "{" not in m[2] else m[2])
        if m[1] == "alias" and (many := re.fullmatch(r"([\w.]+)\.\{([^}]*)\}", m[2].strip(), re.S)):
            return f"Let {_and([_c(x) for x in _split(many[2])])} of {_c(many[1])} be called by these short names.", ["import"]
        return {"use": f"Bring in what {what} prepares for modules like this one.", "import": f"Make the functions of {what} usable here without writing its name.", "require": f"Make the macros of {what} usable here.",
                "alias": f"Let {what} be called by its last word" + (f", {_c(m[2].split('{')[0].rstrip('.').rsplit('.', 1)[-1] if '{' not in m[2] else 'the names in the braces')}" if "{" not in m[2] and "as:" not in m[2] else f", here {_c(a[1])}" if (a := re.search(r"as:\s*(\w+)", m[2])) else "") + "."}[m[1]], ["import"]
    if m := re.match(r"(defp?|defmacrop?|defguardp?|defdelegate)\s+([\w?!]+)\s*(?:\((.*?)\))?(\s+when\s+(.*?))?\s*(?:\bdo$|,\s*do:\s*(.*)|,\s*to:\s*(.*)|$)", t, re.S):
        args = _split(m[3] or "")
        shown = [f"{_c(a.split(chr(92) * 2)[0], 50)} ({_c(a.split(chr(92) * 2)[1])} when it is left out)" if chr(92) * 2 in a else _c(a, 50) for a in args]
        kind = {"defp": "a function that only this module can use", "defmacro": "a macro, which writes code while the program is built", "defmacrop": "a macro for this module only", "defdelegate": "a function that another module carries out"}.get(m[1], "a function")
        said = f"Define {kind}, called {_c(m[2])}." + (f" It takes {_and(shown)}." if args else " It takes nothing.")
        if any(re.search(r"[%{\[\"]|^:|^\d|^nil$|^true$|^false$", a) for a in args):
            said += " It only runs when what is given has this form."
        if m[5]:
            said += f" This version is only used when {_c(m[5])}."
        if m[6]:
            inner = _value_ex(m[6])
            said += f" Its result: {inner[:1].lower() + inner[1:] if inner else _c(m[6])}."
        if m[7]:
            said += f" The work is done by {_c(m[7].split(',')[0])}."
        return said, ["function", *(["parameter"] if args else [])]
    if t in ("end", "end)", "do", ")", "}", "]", "end,", "})"):
        return "", []
    if t == "else":
        return "Otherwise, do the following.", ["condition"]
    if m := re.match(r"(if|unless)\s+(.+?)(?:\s+do$|,\s*do:\s*(.+?)(?:,\s*else:\s*(.+))?$)", t, re.S):
        head = f"{'If' if m[1] == 'if' else 'Unless'} {_c(m[2])}"
        if m[3]:
            a, b = _value_ex(m[3]) or f"the result is {_c(m[3])}", (_value_ex(m[4]) or f"it is {_c(m[4])}") if m[4] else ""
            return f"{head}: {a[:1].lower() + a[1:]}." + (f" Otherwise: {b[:1].lower() + b[1:]}." if b else ""), ["condition"]
        return f"{head}, do the steps below.", ["condition"]
    if m := re.match(r"(?:(\w+)\s*=\s*)?case\s+(.+?)\s+do$", t, re.S):
        return f"Look at {_c(m[2])} and take the first branch below that fits." + (f" The result is called {_c(m[1])}." if m[1] else ""), ["condition"]
    if re.match(r"cond\s+do$", t):
        return "Go through the conditions below and take the first one that is true.", ["condition"]
    if m := re.match(r"with\s+(.+)", t, re.S):
        steps = [x for x in _split(re.sub(r"\s+do$", "", m[1])) if "<-" in x]
        return ("Do one step, and go on only if it gives the form that is expected" if len(steps) == 1 else "Do some steps one after the other, and go on only while each gives the form that is expected") + (f": {_and([_c(s, 60) for s in steps[:4]])}" if steps else "") + ".", ["condition"]
    if m := re.match(r"for\s+(.+?)\s*(?:do$|,\s*do:\s*(.+))", t, re.S):
        return f"Go through {_c(m[1])} and collect one result for each round" + (f": {_c(m[2])}" if m[2] else "") + ".", ["loop"]
    if m := re.match(r"(.+?)\s*->\s*(.*)$", t, re.S):
        if not re.search(r"\bfn\b", m[1]):
            what = "In every other case" if m[1].strip() == "_" else "When none of them was true" if m[1].strip() == "true" else f"When it is {_c(m[1])}"
            said = _value_ex(m[2]) if m[2] else ""
            return what + (f": {said[:1].lower() + said[1:]}." if said else f", the result is {_c(m[2])}." if m[2] else ", do the following."), ["condition"]
    if m := re.match(r"schema\s+\"(\w+)\"", t):
        return f"Describe the table {_c(m[1])} of the database: each line below is a column or a relation.", ["model"]
    if m := re.match(r"field\(?\s*:(\w+)(?:,\s*([^,)]+))?", t):
        return f"The column {_c(m[1])}" + (f" holds {_c(m[2])}" if m[2] else "") + ".", []
    if m := re.match(r"(belongs_to|has_many|has_one|many_to_many)\(?\s*:(\w+),\s*([\w.]+)", t):
        return {"belongs_to": f"Each record belongs to one {_c(m[3])}, called {_c(m[2])}.", "has_many": f"Each record has many {_c(m[3])}, called {_c(m[2])}.", "has_one": f"Each record has one {_c(m[3])}, called {_c(m[2])}.", "many_to_many": f"Records and {_c(m[3])} are connected in both directions, as {_c(m[2])}."}[m[1]], []
    if re.match(r"timestamps\b", t):
        return "Keep when a record was made and when it was last changed.", []
    if m := re.match(r"plug\(?\s*([:\w.]+)(.*)", t, re.S):
        only = re.search(r"when\s+action\s+(not\s+)?in\s+\[([^\]]*)\]", m[2])
        return f"Send every request through the step {_c(m[1])} first" + (f", {'except' if only[1] else 'only'} for {_c(only[2])}" if only else "") + ".", []
    if m := re.match(r"(get|post|put|patch|delete|live)\(?\s*\"([^\"]*)\",\s*([\w.]+)(?:,\s*:(\w+))?", t):
        return f"The address {_c(m[2] if m[1] == 'live' else m[1].upper() + ' ' + m[2])} is answered by {_c(m[3] + ('.' + m[4] if m[4] else ''))}.", []
    if m := re.match(r"resources\(?\s*\"([^\"]*)\",\s*([\w.]+)(.*)", t, re.S):
        only = re.search(r"(only|except):\s*\[([^\]]*)\]", m[3])
        return f"Make the usual addresses for {_c(m[1])} (list, show, create, change, delete), answered by {_c(m[2])}" + (f"; {'only' if only[1] == 'only' else 'but not'} {_c(only[2])}" if only else "") + ".", []
    if m := re.match(r"scope\(?\s*\"([^\"]*)\"", t):
        return f"All addresses below begin with {_c(m[1])}.", []
    if m := re.match(r"pipeline\(?\s*:(\w+)", t):
        return f"Define a chain of steps called {_c(m[1])} that requests can go through.", []
    if m := re.match(r"pipe_through\(?\s*(.+?)\)?$", t):
        return f"Requests to the addresses here go through the steps of {_c(m[1])} first.", []
    if m := re.match(r"(test|describe)\s+\"([^\"]*)\"", t):
        return (f"Test that {m[2]}." if m[1] == "test" else f"Tests about {_c(m[2])}."), []
    if m := re.match(r"(assert|refute)\s+(.+)", t, re.S):
        return f"The test fails unless {_c(m[2])} is {'true' if m[1] == 'assert' else 'false'}.", []
    if m := re.match(r"raise\s+(.+)", t, re.S):
        return f"Stop with an error: {_c(m[1])}.", ["error"]
    if m := re.match(r"([^=!<>|]+?)\s=\s(?!=)(.+)$", t, re.S):
        name, said = m[1].strip(), _value_ex(m[2])
        if re.fullmatch(r"[a-z_]\w*", name):
            return f"{said}, and call the result {_c(name)}." if said else f"Give the name {_c(name)} to {_c(m[2])}.", ["variable"]
        return (f"{said}. " if said else "") + f"The result{'' if said else f', {_c(m[2])},'} must have the form {_c(name)}; its parts get the names written there.", ["variable"]
    if said := _value_ex(t):
        return f"{said}." + (" This is the result of the function." if depth_last else ""), []
    return (f"{_c(t)}: this is the result of the function." if depth_last else ""), []


# ---- Solidity ----------------------------------------------------------------------------------------
_SEEN = {"public": "anybody can call it, also other functions here", "external": "it is called from outside the contract", "internal": "only this contract and those built on it can call it", "private": "only this contract can call it"}
_KINDS = {"view": "It reads stored data and changes nothing.", "pure": "It neither reads nor changes stored data.", "payable": "It can receive ether."}


def _params_sol(raw: str) -> list[str]:
    out = []
    for p in _split(raw):
        words = p.replace("memory ", "").replace("calldata ", "").replace("storage ", "").split()
        out.append(f"{_c(words[-1])} ({' '.join(words[:-1])})" if len(words) > 1 else f"a {_c(p)}")
    return out


def _solidity(text: str, _last: bool) -> tuple[str, list[str]]:  # noqa: PLR0911, PLR0912
    t = re.sub(r"\s*//(?!/).*$", "", text).strip() if not text.startswith("//") else text
    if t.startswith(("//", "/*", "*")):
        said = re.sub(r"^\s*(?:///?|/?\*+/?)\s*|\s*\*/$", "", t).strip()
        if m := re.match(r"SPDX-License-Identifier:\s*(.+)", said):
            return f"The licence of this file: {_c(m[1])}.", []
        return (f"A note for people: {re.sub(r'@(dev|notice|title)\s*', '', said)}" if said else ""), []
    if m := re.match(r"pragma\s+solidity\s+(.+);", t):
        return f"This file is written for version {_c(m[1])} of Solidity.", []
    if m := re.match(r"import\s+(?:\{([^}]*)\}\s+from\s+)?(?:.*?)[\"']([^\"']+)[\"']", t):
        return f"Use {_and([_c(x) for x in _split(m[1])]) if m[1] else 'what is defined'} from {_c(m[2])}.", ["import"]
    if m := re.match(r"(abstract\s+)?(contract|interface|library)\s+(\w+)(?:\s+is\s+([^{]+))?", t):
        kind = {"contract": "a contract: a program with its own stored data on the blockchain", "interface": "an interface: a list of functions that a contract promises to have", "library": "a library: functions that contracts can share"}[m[2]]
        return f"Define {_c(m[3])}, {kind}." + (" It is unfinished on purpose; other contracts complete it." if m[1] else "") + (f" It builds on {_and([_c(x) for x in _split(m[4])])} and has everything they have." if m[4] else ""), ["class"]
    if m := re.match(r"mapping\s*\((.+)\)\s*((?:(?:public|private|internal|constant|immutable)\s+)*)(\w+)\s*;", t):
        keys = re.sub(r"mapping\s*\(", "", m[1]).replace(")", "")
        parts = [x.strip() for x in keys.split("=>")]
        return f"Keep a table called {_c(m[3])} on the blockchain: for each {' and '.join(_c(x) for x in parts[:-1])} it holds {_c(parts[-1])}. An entry that was never set counts as zero or empty.", ["variable"]
    if m := re.match(r"event\s+(\w+)\s*\((.*)\)", t, re.S):
        return f"Announce that this contract can report {_c(m[1])}" + (f" with {_and(_params_sol(m[2].replace('indexed ', '')))}" if m[2].strip() else "") + ". Programs outside the blockchain can listen for it.", []
    if m := re.match(r"error\s+(\w+)\s*\((.*)\)", t, re.S):
        return f"Define an error called {_c(m[1])}" + (f" that carries {_and(_params_sol(m[2]))}" if m[2].strip() else "") + ".", ["error"]
    if m := re.match(r"(struct|enum)\s+(\w+)", t):
        return (f"Define {_c(m[2])}, a group of values that belong together." if m[1] == "struct" else f"Define {_c(m[2])}, a value that is one of the choices listed."), []
    if m := re.match(r"modifier\s+(\w+)\s*(?:\((.*?)\))?", t):
        return f"Define a check called {_c(m[1])} that can be put around functions.", ["function"]
    if t == "_;":
        return "Here the function that this check stands around does its work.", []
    if m := re.match(r"(?:function\s+(\w+)|(constructor|receive|fallback))\s*\(((?:[^()]|\([^()]*\))*)\)\s*([^{;]*)", t, re.S):
        rest = re.sub(r"returns\s*\(([^)]*)\)", "", m[4])
        gives = re.search(r"returns\s*\(([^)]*)\)", m[4])
        words = re.findall(r"\w+(?:\([^)]*\))?", rest)
        who = next((_SEEN[w] for w in words if w in _SEEN), "")
        checks = [w for w in words if w not in {*_SEEN, *_KINDS, "virtual", "override", "returns"} and not w.startswith("override(")]
        args = _params_sol(m[3])
        if m[2]:
            said = {"constructor": "This runs once, when the contract is put on the blockchain.", "receive": "This runs when somebody sends ether without saying which function they want.", "fallback": "This runs when a call fits no other function."}[m[2]]
        else:
            said = f"Define a function called {_c(m[1])}" + (f"; {who}" if who else "") + "."
        said += f" It takes {_and(args)}." if args else ""
        said += f" It gives back {_and([_c(x) for x in _split(gives[1])])}." if gives else ""
        said += "".join(f" {_KINDS[w]}" for w in words if w in _KINDS)
        said += (f" First {_and([_c(x) for x in checks])} {'has' if len(checks) == 1 else 'have'} to allow it." if checks and not m[2] else f" It first sets up {_and([_c(x) for x in checks])}." if checks else "")
        said += " A contract built on this one may replace it." if "virtual" in words else ""
        return said, ["function", *(["parameter"] if args else [])]
    if m := re.match(r"require\s*\((.+)\)\s*;", t, re.S):
        args = _split(m[1])
        return f"Go on only if {_c(args[0])}. Otherwise everything done so far in this call is undone" + (f", with the message {_c(args[1])}" if len(args) > 1 else "") + ".", ["condition", "error"]
    if m := re.match(r"emit\s+([\w.]+)\s*\((.*)\)\s*;", t, re.S):
        return f"Report {_c(m[1])}" + (f" with {_and([_c(x) for x in _split(m[2])])}" if m[2].strip() else "") + ", for programs that are listening.", []
    if m := re.match(r"revert\s*([\w.]*)\s*\((.*)\)\s*;", t, re.S):
        return "Stop and undo everything done so far in this call" + (f", with the error {_c(m[1])}" if m[1] else "") + ".", ["error"]
    if m := re.match(r"return\b\s*(.*?);", t, re.S):
        return (f"Finish, and hand back {_c(m[1])}." if m[1] else "Finish here."), ["return"]
    if m := re.match(r"(?:\}\s*)?else\s+if\s*\((.+)\)", t, re.S):
        return f"Otherwise, if {_c(m[1])}, do the steps below.", ["condition"]
    if m := re.match(r"if\s*\((.+?)\)\s*(revert|return)\b\s*([^{]*)", t, re.S) or re.match(r"if\s*\((.+)\)\s*()([^{]*)", t, re.S):
        return f"If {_c(m[1])}, " + (f"stop and undo everything, with the error {_c(m[3].split('(')[0])}." if m[2] == "revert" else "finish here." if m[2] else "do the steps below."), ["condition"]
    if re.match(r"(?:\}\s*)?else\b", t):
        return "Otherwise, do the following.", ["condition"]
    if m := re.match(r"for\s*\((.*?);(.*?);(.*)\)", t, re.S):
        return f"Count with a loop: start with {_c(m[1])}, go on while {_c(m[2])}, and after each round do {_c(m[3])}.", ["loop"]
    if m := re.match(r"while\s*\((.+)\)", t, re.S):
        return f"Repeat the steps below as long as {_c(m[1])}.", ["loop"]
    if re.match(r"unchecked\s*\{", t):
        return "The sums below are done without the usual check for numbers that become too large or too small.", []
    if re.match(r"assembly\b", t):
        return "The lines below are written for the machine itself and are not explained here.", []
    if m := re.match(r"using\s+([\w.]+)\s+for\s+([^;]+);", t):
        return f"Let the functions of {_c(m[1])} be used on every {_c(m[2])}.", []
    if m := re.match(r"delete\s+(.+);", t):
        return f"Set {_c(m[1])} back to its empty value.", []
    if m := re.match(r"([\w.\[\]()]+?)\s*(\+|-|\*|/)=\s*(.+);", t, re.S):
        word = {"+": "Add {1} to {0}", "-": "Take {1} away from {0}", "*": "Multiply {0} by {1}", "/": "Divide {0} by {1}"}[m[2]].format(_c(m[1]), _c(m[3]))
        return f"{word}, and keep the new amount in {_c(m[1])}.", ["accumulator"]
    if m := re.match(r"([\w.\[\]]+)(\+\+|--)\s*;", t):
        return f"{'Add one to' if m[2] == '++' else 'Take one away from'} {_c(m[1])}.", []
    if m := re.match(r"((?:\w+\.)*\w+(?:\[[^\]]*\])*)\s+((?:(?:public|private|internal|constant|immutable|memory|storage|calldata|override|payable)\s+)*)(\w+)\s*(?:=\s*(.+))?;", t, re.S):
        if m[1] not in ("return", "delete", "emit"):
            kept = re.search(r"constant|immutable", m[2])
            stored = re.search(r"public|private|internal", m[2]) is not None or m[4] is None and "memory" not in m[2]
            where = " on the blockchain" if stored and not kept else ""
            said = f"{'Keep a fixed value' if kept else 'Keep a value'}{where} called {_c(m[3])}, of the kind {_c(m[1])}" if stored or kept else f"Make a variable called {_c(m[3])}, of the kind {_c(m[1])}"
            return said + (f", and start it at {_c(m[4])}" if m[4] else "") + "." + (" Anybody can read it." if "public" in m[2] else ""), ["variable"]
    if m := re.match(r"([\w.\[\]()]+)\s*=\s*(.+);", t, re.S):
        return f"Set {_c(m[1])} to {_c(m[2])}.", ["variable"]
    if m := re.match(r"((?:[\w\[\]]+(?:\([^()]*\))?\.)*)(\w+)\s*(?:\{([^{}]*)\}\s*)?\((.*)\)\s*;", t, re.S):
        args = _split(m[4])
        return f"Run {_c(m[1] + m[2])}" + (f" with {_and([_c(x) for x in args])}" if args else "") + (f", sending {_c(m[3].split(':', 1)[1])} along" if m[3] and "value" in m[3] else "") + ".", []
    return "", []


def _joined(top: list[dict], rows: list[dict]) -> list[str]:
    """Steps for a summary: a condition is told together with the first thing that it leads to."""
    out = []
    for r in top:
        below = next((x for x in rows if x["start"] > r["start"]), None)
        inside = below["text"][:1].lower() + below["text"][1:] if below is not None and below["depth"] > r["depth"] and not below["text"].startswith("A note") else ""
        said = re.sub(r"(?:, do the steps below|, do the following)\.$", f": {inside}" if inside else ", more steps follow.", r["text"])
        out.append(said)
    return out


def explain(language: str, source: bytes, start: int, end: int, level: str) -> dict:
    lines = source.decode("utf-8", "replace").splitlines()
    start, end = sorted((max(1, min(start, len(lines) or 1)), max(1, min(end, len(lines) or 1))))
    read = _elixir if language == "elixir" else _solidity
    symbols = parse_source(language, source).symbols
    functions = [s for s in symbols if s.kind in ("function", "method", "constructor")]
    base = {"start": start, "end": end, "level": level, "title": "", "simple": "", "purpose": "", "lines": [], "concepts": [], "inputs": [], "outputs": [],
            "effects": [], "execution": [], "edge_cases": [], "example": "", "complexity": "", "limits": []}
    if not any(ln.strip() for ln in lines[start - 1: end]):
        return base | {"title": "Empty line", "simple": "There is nothing on this line. Blank lines only separate parts of the code to make it easier to read."}
    ideas: list[str] = []
    rows = []
    low = min((len(ln) - len(ln.lstrip()) for ln in lines[start - 1: end] if ln.strip()), default=0)
    parts = _logical(lines, start, end, language)
    for a, b, text in parts:
        around = max((s for s in functions if s.start_line <= a <= s.end_line), key=lambda s: s.start_line, default=None)
        last = around is not None and a > around.start_line and all(ln.strip() in ("end", "") for ln in lines[b: around.end_line])
        said, found = read(text, last)
        if not said:
            if re.fullmatch(r"[\s)\]}>;,]*(?:end)?[\s)\]}>;,]*(?:do)?", text):
                continue
            said = f"{_c(text)}."
        ideas += [x for x in found if x in CONCEPTS and x not in ideas]
        rows.append({"start": a, "end": b, "text": said, "depth": min(6, max(0, (len(lines[a - 1]) - len(lines[a - 1].lstrip()) - low) // (2 if language == "elixir" else 4)))})
    if not rows:
        return base | {"title": "Closing line", "simple": "This closes the block that was opened above.", "lines": [{"start": start, "end": end, "text": "Closes the block that started above.", "depth": 0}]}
    whole = next((s for s in sorted(symbols, key=lambda s: s.end_line - s.start_line) if s.start_line <= rows[0]["start"] <= s.start_line + 1 and s.end_line >= end - 1 and end >= s.end_line), None)
    title = f"{'Function' if whole in functions else 'Module' if language == 'elixir' else 'Contract'} {whole.name}" if whole else f"Lines {start}–{end}" if end > start else f"Line {start}"
    top = [r for r in rows if r["depth"] <= (1 if whole else 0)] or rows
    steps = [r["text"] for r in (top[1:] if whole and len(top) > 1 else top)]
    doc = whole.doc if whole else ""
    head = re.split(r"(?<=[.!?])\s|\n\s*\n|\n\s*[*#@-]", doc.strip())[0] if doc else ""
    told = _joined(top[1:] if whole and len(top) > 1 else top, rows)
    simple = (f"The source says: “{re.sub(r'\s+', ' ', head)[:300]}” " if head else f"The source does not describe `{whole.name}`, so this is read from its lines. " if whole else "") + (("" if head and whole else " ".join(told[:5])) if whole in functions or not whole else f"It has {len([s for s in functions if whole.start_line <= s.start_line <= whole.end_line])} functions.")
    if level in ("beginner", "learner"):
        for idea in ideas[:3]:
            row = next((r for r in rows if idea in read(next(t for a, _, t in parts if a == r["start"]), False)[1]), None)
            if row is not None and "(" + CONCEPTS[idea].name not in row["text"]:
                row["text"] += f" ({CONCEPTS[idea].name}: {CONCEPTS[idea].at(level)})"
    return base | {"title": title, "simple": simple.strip(), "purpose": doc or "The source does not say why this exists.", "lines": rows, "execution": steps[:14],
                   "concepts": [{"id": c, "name": CONCEPTS[c].name, "text": CONCEPTS[c].at(level)} for c in ideas[:8] if CONCEPTS[c].shown(level)],
                   "inputs": [{"name": p, "text": "Passed in by the caller"} for p in whole.params if p] if whole in functions and whole else [],
                   "limits": ["These lines are read by their form. What a macro adds is not shown."] if language == "elixir" else ["Assembly is not explained."] if any("assembly" in r["text"] for r in rows) else []}
