"""Answers about stored data and settings: what is kept, who changes it, and which code reads a setting."""

from __future__ import annotations

import re

from ..intel.model import FUNCTION_KINDS
from ..intel.overview import is_secondary
from ..models import Relationship, Symbol
from ..services.graph import BLIND, CONTAINER_KINDS, how_sure, plain
from . import absence, repository, subject_answers, traverse
from .compose import code, count, join, path_code, prose
from .kinds import wording
from .resolve import Found
from .retrieval import subject, terms, tokenize
from .task import TYPE_KINDS, Task, decline, look, nothing


def models_in(t: Task) -> list[Symbol]:
    """Stored data that the clause names, by its type or its table."""
    said = set(tokenize(t.c.text))
    raw = {w.lower() for w in re.findall(r"\w+", t.c.text)}
    out = []
    for m in traverse.models(t.g):
        table = str((m.meta or {}).get("table") or "").lower()
        if len(m.name) < 3 or len(m.name) > 80:
            continue
        if table and table in raw or m.name.lower() in raw or set(tokenize(m.name)) <= said and tokenize(m.name) and len(tokenize(m.name)) == len(re.findall(r"[A-Z][a-z]+|[a-z]+", m.name)):
            out.append(m)
    code_ = [m for m in out if m.kind != "table"]
    return code_ or out


LIMIT = "Changes made by bulk SQL, or through names that are only known while the program runs, can be missing from this list."


def users(t: Task, models: list[Symbol], want: str) -> None:
    g, a = t.g, t.a
    rows = traverse.users_of(g, models)
    t.did(f"Read every query on {join([code(m.name) for m in models[:4]])}")
    if want == "writes":
        exact = [(e, x) for e, x in rows if x == "writes"]
        maybe = [(e, x) for e, x in rows if x == ""]
        rows = exact or maybe
    name = join([a.sym(m) for m in models[:4]])
    t.found = t.found or [Found(models[0].name, models[0], [], True)]
    if not rows:
        a.say(f"No code that {'writes' if want else 'works with'} {name} was found outside the tests. {BLIND}")
        t.lacks(f"code that {want or 'uses'} {models[0].name}")
        return
    seen: dict[tuple, tuple] = {}
    for e, x in rows:
        seen.setdefault((e.src_symbol_id, x), (e, x))
    who = [g.symbol(e.src_symbol_id) for e, _ in seen.values()]
    lead = join([a.sym(s) for s in list({s.id: s for s in who}.values())[:3]])
    more = len({s.id for s in who}) - 3
    a.say(f"{name} {'is' if len(models) == 1 else 'are'} {'written' if want == 'writes' else 'read or written'} by {lead}{f' and {more} more' if more > 0 else ''}.")
    a.rows([f"{a.sym(s)} {wording('queries', x).out} {code(g.symbol(e.dst_symbol_id).name)} on line {e.line} of {path_code(g.file_by_id(e.src_file_id).path)} {a.at(g.file_by_id(e.src_file_id).path, e.line, s.name)}{a.which(s)}" + ("" if how_sure(e.confidence) == "verified" else " (inferred)") for (e, x), s in list(zip(seen.values(), who, strict=True))[:12]])
    if want == "writes":
        a.say(LIMIT)


def changes(t: Task) -> None:
    """All places that give something a new value: stored data, a field, a variable or what the words describe."""
    g = t.g
    if t.target is not None and t.target.kind in TYPE_KINDS and not (t.target.meta or {}).get("model") and re.search(r"\bcreat", t.c.text, re.I):
        return subject_answers.where_used(t, t.target)
    models = models_in(t)
    table = re.search(r"\b(?:table|entity|model|database)\b", t.c.text, re.I)
    words_ = [w for w in re.findall(r"[A-Za-z_]\w+", t.c.text) if w.lower() in {x.lower() for x in terms(t.c.text).values()} or "_" in w]
    fields = {str(f.get("name")): m for m in sorted(traverse.models(g), key=lambda m: m.kind != "table") for f in (m.meta or {}).get("fields", []) if f.get("name")}
    named = [w for w in words_ if w in fields and w not in {m.name for m in models}]
    saved = re.search(r"\b(?:sav|stor|insert|persist|creat|delet)\w*", t.c.text, re.I)
    if models and saved and not table and not [x for _, x in traverse.users_of(g, models) if x == "writes"]:
        return _savers(t, models)
    if named and not table and not (models and saved):
        return _field(t, named[0], fields.get(named[0]))
    if models and (table or saved or not named):
        return users(t, models, "" if re.search(r"\bread", t.c.text, re.I) and not re.search(r"writ|chang|updat|modif", t.c.text, re.I) else "writes")
    if t.target is not None and t.target.kind not in FUNCTION_KINDS | TYPE_KINDS:
        return _field(t, t.target.name, None)
    hits = look(t)
    single = [w for w in words_ if len(w) > 2 and w.lower() not in ("where", "which", "code")]
    if len(single) == 1 and (not hits or hits[0].strong < 0.7) and traverse.assignments(g, single[0]):
        return _field(t, single[0], None)
    subject_answers.topic(t, where=True)


_SAVES = re.compile(r"\.\s*(?:save|saveAll|persist|insert|create|store|add|merge|commit|update|delete|remove)\w*\s*\(")


def _savers(t: Task, models: list[Symbol]) -> None:
    """Functions that handle a stored type and call something like save(), where the library behind that call is not in the repository."""
    g, a = t.g, t.a
    found: dict[int, tuple[Symbol, int, str]] = {}
    for m in models[:3]:
        for p in traverse.places(g, m.name, rf"\b{re.escape(m.name)}\b", 200)[0]:
            s = p.symbol
            if s is None or p.test or s.kind not in FUNCTION_KINDS or s.id in found:
                continue
            for n, x in enumerate(g.lines(g.file(p.path), s.start_line, s.end_line).splitlines(), s.start_line):
                if _SAVES.search(x) and re.search(r"save|persist|insert|store|merge|commit|create|delete|update", x):
                    found[s.id] = (s, n, x.strip())
                    break
    t.did(f"Read the functions that handle {code(models[0].name)} for calls that save")
    if not found:
        return subject_answers.topic(t, where=True)
    who = list(found.values())
    a.say(f"{a.sym(models[0])} is saved in {join([a.sym(s) for s, _, _ in who[:4]])}, as far as the calls there show:")
    a.rows([f"{a.sym(s)}{a.which(s)}, line {n}: {code(x, 90)} {a.at(t.path(s), n, s.name)}" for s, n, x in who[:10]])
    a.say("What the call does lies in a library, so that it saves this data is inferred from its name.")


def _field(t: Task, name: str, owner: Symbol | None) -> None:
    g, a = t.g, t.a
    rows = traverse.assignments(g, name)
    t.did(f"Searched all source for lines that give {code(name)} a new value")
    real = [p for p in rows if not p.test]
    dotted = [p for p in real if re.search(rf"(?:\.|->){re.escape(name)}\b|set{re.escape(name[:1].upper() + name[1:])}|\bset\s+{re.escape(name)}", p.text, re.I) and p.symbol is not None and p.symbol.kind in FUNCTION_KINDS]
    real = dotted or [p for p in real if p.symbol is not None and p.symbol.kind in FUNCTION_KINDS] or real
    of = f", a field of {a.sym(owner)}," if owner is not None else ""
    if not real:
        a.say(f"No line that changes {code(name)}{of} was found outside the tests. {BLIND}")
        t.lacks(f"an assignment to {name}")
        return
    who = {p.symbol.id: p for p in real if p.symbol is not None}
    if len(who) == 1:
        p = next(iter(who.values()))
        a.say(f"{a.sym(p.symbol)}{a.which(p.symbol)}, changes {code(name)}{of} on line {p.line}: {code(p.text, 100)} {a.at(p.path, p.line, p.symbol.name, name)}.")
        callers_ = subject_answers.used_by(t, p.symbol)
        if callers_:
            a.say(f"It is used by {join([a.link(x) for x in callers_[:3] if not (x['symbol'] or x)['test']]) or 'tests only'}.")
    else:
        a.say(f"{code(name)}{of} is given a new value in {count(len(who) or len(real), 'place')}:")
        a.rows([f"{a.sym(p.symbol) if p.symbol is not None else path_code(p.path)}, line {p.line}: {code(p.text, 90)} {a.at(p.path, p.line, name, name)}" for p in (list(who.values()) or real)[:12]])
    a.say("These lines were found by the name of the field. That each one means the same object is inferred.")


def stored(t: Task) -> None:
    g, a = t.g, t.a
    if any(x.word[:1].isupper() for x in absence.gaps(g, t.c.text)[0]) and decline(t):  # a product by name, such as Postgres
        return
    models = traverse.models(g)
    ov = g.v.overview
    if not re.search(r"\b(?:data|database|db|tables?|schema|entit\w+|models?)\b", t.c.text, re.I) and (subject(g, t.c.text).keys() - set(tokenize("stored saved kept persisted store"))):
        return subject_answers.topic(t)  # "what is stored in app.locals" is about one place, not about a database
    if re.search(r"\brelat|\blinked\b|\bbelongs?\b|\bconnected to\b|\brefer", t.c.text, re.I) and (named := models_in(t)):
        return _related(t, named[0])
    how = bool(re.search(r"\bconnect|\btalk", t.c.text, re.I))
    conn = next((k for k in ov["key_files"] if re.search(r"(database|db|connection|session)\.\w+$", k["path"])), None)
    if how and conn:
        f = g.file(conn["path"])
        a.say(f"The connection is set up in {path_code(f.path)} {a.cite(f.path, 1, 30, f.path)}. {prose(plain(f.summary))}")
        tops = [s for s in g.symbols_in(f, Symbol.parent_id.is_(None), Symbol.kind.not_in(CONTAINER_KINDS), limit=40)]
        if tops:
            a.rows([f"{a.sym(s)}{a.which(s)}." for s in tops[:8]])
    if re.search(r"\bwh(?:ich|at) (?:kind of |type of )?database\b|\bdatabase is\b", t.c.text, re.I) and _connection(t):
        return
    if not models and _tables(t):
        return
    if not models:
        cap = next(c for c in absence.CAPABILITIES if c.name == "database access")
        tr = absence.traces(g, cap)
        a.say("No database model or table definition was recognised in this repository." + (" A connection made in a way that is not recognised would not show here." if tr.code else f" The source was also searched for {cap.looked}, without a result."))
        if tr.code:
            a.say(f"Something that points to a database is written in {join([path_code(p.path) + ' ' + a.at(p.path, p.line) for p in list({p.path: p for p in tr.code}.values())[:4]])}.")
        t.lacks("a database model or table definition")
        return
    tables = {m.name.lower(): m for m in models if m.kind == "table"}
    held = {m.id: tables.get(str(m.meta.get("table") or m.name).lower()) or tables.get(_plural(m.name)) for m in models if m.kind != "table"}
    shown = [m for m in models if m.kind != "table"] or models
    alone = [m for m in tables.values() if m not in held.values()] if held else []
    only = " in its examples" if all(is_secondary(t.path(m)) for m in shown) else ""
    a.say(f"The repository defines {len(shown)} kind{'s' if len(shown) != 1 else ''} of stored data{only}:")
    a.rows([f"{a.sym(m)}{a.which(m)}, stored in {a.sym(held[m.id]) if held.get(m.id) else code(m.meta.get('table') or m.name)}" + _columns(m if m.meta.get("fields") else held.get(m.id)) for m in shown[:12]])
    if len(shown) > 12:
        a.say(f"{len(shown) - 12} more are not listed here.")
    if alone:
        a.say(f"Tables without a type of their own ({len(alone)}):")
        a.rows([f"{a.sym(m)}{_columns(m)}" for m in alone[:12]])
        if len(alone) > 12:
            a.say(f"{len(alone) - 12} more tables are not listed here.")
    who = list({e.src_symbol_id: e for e, _ in traverse.users_of(g, shown)}.values())
    if who:
        a.say(f"Code that reads or writes it: {join([a.sym(g.symbol(e.src_symbol_id)) for e in who[:8]])}.")
    if conn and not how:
        a.say(f"The connection itself is set up in {path_code(conn['path'])} {a.cite(conn['path'], 1, 30, conn['path'])}.")


def _plural(name: str) -> str:
    """The table that Laravel and Rails expect for a model: ``OrderItem`` is kept in ``order_items``."""
    word = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if re.search(r"(?:s|x|z|ch|sh)$", word) else "s")


def _columns(m: Symbol | None) -> str:
    return f", with {join([code(x['name']) for x in m.meta['fields'][:6]])}" if m is not None and m.meta.get("fields") else ""


def _related(t: Task, m: Symbol) -> None:
    """Stored data that a stored type is linked to, in both directions."""
    g, a = t.g, t.a
    rows = g.edges(Relationship.kind == "relates", (Relationship.src_symbol_id == m.id) | (Relationship.dst_symbol_id == m.id), limit=200)
    t.did(f"Read the relations of {code(m.name)}")
    g.load(i for e in rows for i in (e.src_symbol_id, e.dst_symbol_id))
    seen: dict[tuple[int, bool], Relationship] = {}
    for e in rows:
        out = e.src_symbol_id == m.id
        seen.setdefault((e.dst_symbol_id if out else e.src_symbol_id, out), e)
    seen = {k: e for k, e in seen.items() if k[0]}
    if not seen:
        a.say(f"No relation between {a.sym(m)} and other stored data was found.")
        t.lacks(f"a relation of {m.name}")
        return
    a.say(f"{a.sym(m)} is related to {join([a.sym(g.symbol(i)) for i in dict.fromkeys(i for i, _ in seen)])}:")
    a.rows([f"{a.sym(m) if out else a.sym(g.symbol(i))} holds the link to {a.sym(g.symbol(i)) if out else a.sym(m)}, on line {e.line} of {path_code(g.file_by_id(e.src_file_id).path)} {a.at(g.file_by_id(e.src_file_id).path, e.line)}" for (i, out), e in seen.items()])


_CREATES = re.compile(r"(?:Schema::create|createTable|create_table)\s*\(?\s*[\"':]([\w.]+)|\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)", re.I)


def _tables(t: Task) -> bool:
    """Tables that migrations or SQL create, where no model in the code describes them."""
    g, a = t.g, t.a
    found: dict[str, traverse.Place] = {}
    for needle in ("Schema::create", "createTable", "create_table", "create table"):
        for p in traverse.places(g, needle, "", 200, case=False)[0]:
            if not p.test and not p.prose and (m := _CREATES.search(p.text)):
                found.setdefault(m[1] or m[2], p)
    if not found:
        return False
    t.did("Read the statements that create tables")
    a.say(f"{count(len(found), 'table is', 'tables are')} created by migrations or SQL in this repository:")
    a.rows([f"{code(name)}, in {path_code(p.path)}, line {p.line} {a.at(p.path, p.line, name, name)}" for name, p in list(found.items())[:25]])
    return True


def _connection(t: Task) -> bool:
    """Which database is configured, from the configuration files and connection strings."""
    g, a = t.g, t.a
    rx = r"(?i)(?:datasource|database|db)[\w.\-]*(?:url|driver|platform|engine|connection|host)?\s*[:=].*|(?:postgres(?:ql)?|mysql|sqlite|mongodb|redis|jdbc:\w+)(?:\+\w+)?:/"
    rows: list[traverse.Place] = []
    for needle in ("datasource", "database", "jdbc:", "sqlite", "postgres", "mysql", "DB_"):
        rows += [p for p in traverse.places(g, needle, rx, 60, case=False)[0] if not p.test and re.search(r"(?i)\.(properties|ya?ml|toml|ini|env[\w.]*|py|php|js|ts|json|conf|cfg)$|\.env", p.path) and len(p.text) < 200 and not re.match(r"[#/*]", p.text)]
    best = {(p.path, p.line): p for p in rows if re.search(r"[:=]", p.text)}
    if not best:
        return False
    t.did("Read the configuration files and connection strings")
    keep = sorted(best.values(), key=lambda p: (is_secondary(p.path), not re.search(r"url|driver|engine|default|^database|sqlite:|jdbc:", p.text, re.I), p.path, p.line))
    a.say("The database is chosen in the configuration:")
    a.rows([f"{path_code(p.path)}, line {p.line}: {code(re.sub(r'(?i)(password|secret)(\s*[:=]\s*)\S+', r'\1\2…', p.text), 110)} {a.at(p.path, p.line)}" for p in keep[:8]])
    if models := traverse.models(g):
        a.say(f"It holds {join([a.sym(m) for m in [m for m in models if m.kind != 'table'][:6] or models[:6]])}.")
    return True


_READS_ENV = r"(?:environ(?:\.get)?\s*[\[(]|getenv\w*\s*\(|process\.env[.\[]|import\.meta\.env\.|env\s*\(|env::var(?:_os)?\s*\(|System\.getenv\s*\(|ENV\[|LookupEnv\s*\(|Getenv\s*\(|from_env\w*\s*\(|GetEnvironmentVariable\s*\()\s*[\"']?([A-Z][A-Z0-9_]{2,})"


def setting(t: Task) -> None:
    """Where a setting is given a value, and which code reads it."""
    g, a = t.g, t.a
    key = t.settings[0]
    t.did(f"Searched configuration and source for {code(key)}")
    linked = traverse.configured(g, key)
    g.load(e.dst_symbol_id for e in linked)
    g.load_files(e.dst_file_id for e in linked)
    exact = rf"[\"'`“]{re.escape(key)}[\"'`”]" if " " in key else rf"(?<![\w\-]){re.escape(key)}(?![\w\-])"
    rows, complete = traverse.places(g, key, exact, 300)
    if not rows:
        t.lacks(key)
        a.say(f"{code(key)} does not appear anywhere in this repository." if complete else f"{code(key)} was not found, but the search did not reach every file.")
        near, _ = traverse.places(g, key.split("_")[-1] if "_" in key else key, "", 10, case=False)
        return
    program = [p for p in rows if not p.test and not p.prose]
    gives = [p for p in program if _gives(key, p)]
    comment = [p for p in program if re.match(r"(?:#|//|\*|/\*|\"\"\"|\.\. |:|>)", p.text)]
    reads = [p for p in program if p not in gives and p not in comment]
    inside = {}
    for p in reads:
        if p.symbol is not None and in_doc(t, p):
            continue
        inside.setdefault(p.symbol.id if p.symbol is not None else (p.path, p.line), p)
    use = sorted(inside.values(), key=lambda p: (is_secondary(p.path), p.symbol is None, p.symbol is not None and p.symbol.kind not in FUNCTION_KINDS))
    main = [p for p in use if not is_secondary(p.path)] or use
    main.sort(key=lambda p: (p.text.startswith(("delete ", "del ")), not re.search(rf"(?:get\w*|enabled|disabled|var\w*)\(\s*[\"']{re.escape(key)}|\[[\"']{re.escape(key)}[\"']\]|\b(?:settings|config|env)\.{re.escape(key)}", p.text, re.I), not re.search(r"environ|getenv|env\.", p.text)))
    alone = [e for e in linked if "not described" in e.provenance]
    if main:
        p = main[0]
        who = f"{a.sym(p.symbol)}, in {path_code(p.path)}" if p.symbol is not None else path_code(p.path)
        more = len(main) - 1
        a.say(f"{code(key)} is read in {who}, on line {p.line}{f', and in {count(more, 'more place')}' if more else ''}: {code(p.text, 110)} {a.at(p.path, p.line, key, key)}")
        if p.symbol is not None:
            said, source = a.about(p.symbol)
            if source == "author":
                a.say(f"{code(p.symbol.name)}: {prose(said)}")
        if more:
            a.rows([f"{a.sym(q.symbol) + ', ' if q.symbol is not None else ''}{path_code(q.path)}, line {q.line}: {code(q.text, 90)} {a.at(q.path, q.line, key, key)}" for q in main[1:8]])
        if p.symbol is not None and p.symbol.kind in FUNCTION_KINDS and not more:
            subject_answers.where_used(t, p.symbol, brief=True)
        if m := re.match(r"(?:self\.|this\.)?([a-z]\w{3,})\s*(?::[^=]+)?=(?!=)", p.text):  # kept under a name of its own, which the rest of the code uses
            uses = {q.symbol.id: q for q in traverse.places(g, m[1], rf"\.{re.escape(m[1])}\b(?!\s*=[^=])", 80)[0] if not q.test and not q.prose and q.symbol is not None and q.symbol.kind in FUNCTION_KINDS and not is_secondary(q.path) and not in_doc(t, q)}
            if uses:
                a.say(f"The rest of the code reaches it as {code(m[1])}: {join([f'in {a.sym(q.symbol)}, line {q.line}: {code(q.text, 80)}' for q in list(uses.values())[:4]])}. That these mean the same value is inferred from the name.")
    elif linked:
        a.say(f"{code(key)} is read by {join([a.sym(g.symbol(e.dst_symbol_id)) if e.dst_symbol_id else path_code(g.file_by_id(e.dst_file_id).path) for e in linked[:5]])}.")
    else:
        a.say(f"No code in this repository that reads {code(key)} was found. A framework may read it by its name.")
    if " " in key and (more_ := [p for p in traverse.places(g, key, rf"[\"']{re.escape(key)} \w[\w ]*[\"']", 60)[0] if not p.test and not p.prose and not re.match(r"(?:#|//|\*|/\*)", p.text)]):
        full = re.search(rf"[\"']({re.escape(key)} \w[\w ]*)[\"']", more_[0].text)[1]
        a.say(f"A value named after it, {code(full)}, is used on its behalf:")
        a.rows([f"{a.sym(q.symbol) + ', ' if q.symbol is not None else ''}{path_code(q.path)}, line {q.line}: {code(q.text, 90)} {a.at(q.path, q.line, full, full)}" for q in more_[:6]])
    if gives:
        a.say(f"It gets its value in {join([f'{path_code(p.path)}, line {p.line}, {code(_masked(p.text), 90)} {a.at(p.path, p.line, key, key)}' for p in gives[:4]])}.")
    elif alone:
        a.say("No file in this repository describes it or gives it a value, so whoever runs the program has to know that it exists.")
    if not complete:
        a.say("Not every file was read, because the repository is large, so it can be used in more places.")
    said = next((p for p in comment + [p for p in rows if p.prose] if len(p.text) > len(key) + 25), None)
    if said:
        a.say(f"It is described in {path_code(said.path)}, line {said.line} {a.at(said.path, said.line, key, key)}.")


def literal(t: Task, text: str) -> None:
    """Where a name that is written as text, such as an HTTP header, occurs in the program."""
    g, a = t.g, t.a
    t.did(f"Searched all source text for {code(text)}")
    rows = [p for p in traverse.places(g, text, rf"{'' if text.startswith('.') else '(?<![\\w-])'}{re.escape(text)}(?![\w\-])", 200, case=False)[0] if not re.match(r"(?:#|//|\*|/\*|\"\"\")", p.text) and not in_doc(t, p)]
    main = [p for p in rows if not p.test and not p.prose and not is_secondary(p.path)] or [p for p in rows if not p.test and not p.prose]
    if not main:
        nothing(t, f"Nothing in the program contains “{prose(text)}”.", text, "The search covered all stored source text, in upper and lower case.", rows)
        return
    main.sort(key=lambda p: (p.text.startswith(("delete ", "del ")), not re.search(r"(?i)set|header|add|append|write", p.text), p.symbol is None))
    p = main[0]
    who = f"{a.sym(p.symbol)}{a.which(p.symbol)}, in {path_code(p.path)}" if p.symbol is not None else path_code(p.path)
    a.say(f"{code(text)} is written in {who}, on line {p.line}: {code(p.text, 110)} {a.at(p.path, p.line)}.")
    if len(main) > 1:
        a.say("It also occurs here:")
        a.rows([f"{a.sym(q.symbol) + ', ' if q.symbol is not None else ''}{path_code(q.path)}, line {q.line}: {code(q.text, 90)} {a.at(q.path, q.line)}" for q in main[1:9]])


def _masked(text: str) -> str:
    """A value that looks like a secret does not have to be repeated in an answer."""
    return re.sub(r"(?i)((?:secret|password|token|api_?key)\w*[\"']?\s*[:=]\s*[\"']?)[^\s\"',)]{6,}", r"\1…", text)


def _gives(key: str, p: traverse.Place) -> bool:
    k = re.escape(key)
    if re.search(r"(?i)(?:^|/)(?:\.env[\w.]*|[\w.\-]*\.(?:properties|ya?ml|toml|ini|cfg|env|conf|xml))$", p.path) or re.search(r"(?:^|/)Dockerfile", p.path):
        return True
    return bool(re.search(rf"^(?:export\s+|const\s+|let\s+|var\s+|ENV\s+)?[\"']?{k}[\"']?\s*(?::(?!:)|=(?!=)|=>)|\.(?:set|enable|disable|setdefault|config\.update)\(\s*[\"']{k}[\"']|\[[\"']{k}[\"']\]\s*=(?!=)", p.text))


def in_doc(t: Task, p: traverse.Place) -> bool:
    """Whether a line lies in a documentation string, which describes a setting and does not read it."""
    if not p.path.endswith((".py", ".pyi")) or p.symbol is None:
        return False
    above = t.g.lines(t.g.file(p.path), p.symbol.start_line, p.line)
    return any(above.count(q) % 2 == 1 for q in ('"""', "'''")) or bool(re.match(r"[rRbBuU]?(\"{3}|'{3})", p.text))


def settings(t: Task) -> None:
    """Which environment variables or settings the program reads."""
    g, a = t.g, t.a
    t.did("Searched all source for places that read environment variables")
    found: dict[str, traverse.Place] = {}
    for needle in ("environ", "getenv", "process.env", "import.meta.env", "env(", "env::var", "ENV[", "LookupEnv", "FromEnv", "from_env"):
        for p in traverse.places(g, needle, "", 200)[0]:
            if not p.test and not p.prose:
                for name in re.findall(_READS_ENV, p.text):
                    found.setdefault(name, p)
    linked: dict[str, list[Relationship]] = {}
    for e in g.edges(Relationship.kind == "configures", Relationship.provenance.op("NOT LIKE")("service%"), limit=2000):
        if re.match(r"environment variable|setting|property", e.provenance) and not g.file_by_id(e.dst_file_id).is_test:
            linked.setdefault(e.label, []).append(e)
    if linked:
        return _linked_settings(t, linked, found)
    rows: list[tuple[str, Relationship]] = []
    main = {k: p for k, p in found.items() if not is_secondary(p.path)} or found
    if main:
        a.say(f"The source reads {count(len(main), 'environment variable')} by name:")
        a.rows([f"{code(k)} in {a.sym(p.symbol) + ', ' if p.symbol is not None else ''}{path_code(p.path)}, line {p.line} {a.at(p.path, p.line, k, k)}{_default(p.text, k)}" for k, p in sorted(main.items(), key=lambda x: (x[1].path, x[1].line))[:20]])
        if len(main) > 20:
            a.say(f"{len(main) - 20} more are not listed here.")
    elif rows:
        a.say(f"The configuration names {count(len(rows), 'setting')}: {join([code(k) for k, _ in rows[:20]])}.")
    else:
        a.say("No place that reads an environment variable by name was found.")
        t.lacks("a place that reads an environment variable")
    files = repository.find_files(g, r"(^|/)(\.env\.example|\.env\.sample|settings\.\w+|config\.\w+|application[\w\-]*\.(properties|ya?ml)|appsettings[\w.]*\.json)$|^config/[\w.]+$", 6)
    if files:
        a.say(f"Settings are also kept in {join([path_code(f.path) + ' ' + a.cite(f.path, 1, 30, f.path) for f in files if not f.is_test][:5])}.")


def _linked_settings(t: Task, linked: dict[str, list[Relationship]], found: dict[str, traverse.Place]) -> None:
    """Settings by name: which code reads each, and whether a file of the repository describes it."""
    g, a = t.g, t.a
    t.did("Read the links between configuration and the code that uses it")
    g.load(e.dst_symbol_id for x in linked.values() for e in x)
    order = sorted(linked, key=lambda k: (is_secondary(g.file_by_id(linked[k][0].dst_file_id).path), g.file_by_id(linked[k][0].dst_file_id).path, k))
    bare = [k for k in order if all("not described" in e.provenance for e in linked[k])]
    a.say(f"The code reads {count(len(order), 'setting')} by name" + (f", and {len(bare) if len(bare) < len(order) else 'none'} of them {'is' if len(bare) == 1 and len(order) > 1 else 'are'} {'not ' if len(bare) < len(order) else ''}described in this repository:" if bare else ", all of them described in this repository:"))
    rows = []
    for k in order[:25]:
        e = linked[k][0]
        read, home = g.file_by_id(e.dst_file_id), g.file_by_id(e.src_file_id)
        n = int(m[1]) if (m := re.search(r"read in line (\d+)", e.provenance)) else e.line
        who = f"{a.sym(g.symbol(e.dst_symbol_id))}, {path_code(read.path)}" if e.dst_symbol_id else path_code(read.path)
        more = len({x.dst_symbol_id or x.dst_file_id for x in linked[k]}) - 1
        where_ = "not described in the repository" if k in bare else f"set in {path_code(home.path)}, line {e.line} {a.at(home.path, e.line, k)}"
        rows.append(f"{code(k)} is read in {who}, line {n} {a.at(read.path, n, k)}{f' and {count(more, 'more place')}' if more else ''}; {where_}{_default(found[k].text, k) if k in found else ''}")
    a.rows(rows)
    if len(order) > 25:
        a.say(f"{len(order) - 25} more are not listed here.")
    a.say("A setting whose name is put together while the program runs would not show here.")


def _default(text: str, key: str) -> str:
    m = re.search(rf"{re.escape(key)}[\"']?\s*(?:,|\)?\s*(?:\?\?|\|\|))\s*([^)\s,;]+)", text)
    return "" if not m else ", empty when it is not set" if m[1] in ('""', "''") else f", with {code(m[1])} when it is not set"
