"""What a name suggests. A guess, and every caller must present it as one."""

from __future__ import annotations

import re

# Verbs whose third person is regular. Verbs that are as often nouns are in _BOTH as well.
_VERBS = set("""
abort accept accumulate acquire activate add adjust advance aggregate align allocate allow analyze announce answer append apply archive arrange ask assemble assert assign attach authenticate
authorize await backup balance ban begin bind block boot bootstrap broadcast browse build bump cache calculate call cancel capitalize capture cast change charge check choose clamp classify clean cleanup clear click clone close
coalesce collapse collect combine commit compact compare compile complete compose compress compute concat configure confirm connect construct consume convert copy correct count crawl create crop cut
deactivate debounce debug decide declare decode decompress decorate decrease decrement decrypt deduplicate defer define delay delegate delete deliver deny deploy derive describe deserialize destroy detach detect determine
diff disable discard disconnect discover dismiss dispatch display dispose divide download draw drop dump duplicate edit eject emit enable encode encrypt end enforce enqueue ensure enter enumerate erase escape establish estimate evaluate
evict examine exclude execute exit expand expect expire explain export expose extend extract fail fetch fill filter finalize find finish fire fix flatten flip flush focus fold follow force forget format forward free freeze generate go
grant greet group grow guard guess handle hash hide highlight hydrate identify ignore implement import include increase increment index infer inherit init inject insert inspect install instantiate intercept interpolate invalidate invert invoke
issue iterate join jump keep kill launch leave lift limit link list listen load locate lock log lookup lower make manage map mark mask match materialize measure memoize merge migrate minimize mock modify monitor mount move multiply mutate
navigate negotiate normalize notify observe offer open optimize order override pack paginate paint parse partition patch pause peek perform permit persist pick ping pipe place play poll pop populate post prefetch prepare prepend present preserve press
prevent preview print process produce propagate protect provide prune publish pull purge push put query queue raise rank reach read rebuild recalculate receive recompute reconcile reconnect record recover redirect redo reduce refactor refresh refund register
reject release reload remove rename render reopen reorder repeat replace replay reply report request require rerun reserve reset resize resolve respond restart restore restrict resume retrieve retry return reuse reverse revert review revoke rewind rewrite
roll rotate round route run sample sanitize save scale scan schedule scroll search seed seek select send separate serialize serve share shift show shuffle shutdown sign simplify simulate skip sleep slice slugify solve sort spawn split start stop store stream
stringify strip submit subscribe subtract suggest sum summarize suspend swap switch synchronize sync tag take teardown terminate test throttle throw tick toggle tokenize touch trace track train transfer transform translate traverse trigger trim truncate try
unbind undo uninstall unlink unlock unmount unpack unregister unsubscribe unwrap update upgrade upload upsert use validate verify view visit wait walk warn watch wrap write yield zip
""".split())
# As often a thing as an action: "request_context" is not "requests context". Taken as an action only when nothing hints at a thing.
_BOTH = set("""address answer archive block cache call cast change charge click clone copy count crop cut debug delay display dump end escape exit export filter focus force format forward group guard guess hash highlight import index issue join
jump limit link list load lock log lookup map mark mask match measure mock mount move order override pack patch pause pipe place play poll pop post present press preview print process pull push query queue rank reach read record request
reserve reset result return reverse review roll rotate round route run sample scale scan schedule scroll search seed share shift show sign sleep slice sort split start stop store stream subscribe sum switch tag test tick touch trace track train transfer trigger update
upgrade upload use view visit wait walk watch wrap zip""".split())
_THING = set("""args attribute attributes body buffer button cache class client code codes config configuration content context count counter data date dir directory entry error errors event factory field fields file files flag form
format func function group handler handlers header headers helper id ids index info interval item items key keys label length level limit line list loader manager map message method mode model name names node number object option options order page param params
parameters parser path paths pattern point pool position prefix processor props provider queue range record ref registry request response result results row rule rules schema server service session set size source stack state states status stream string style suffix table tag task tasks template test tests text
time timeout token tree type types url url urls user value values view views width worker writer reader""".split())
_FIXED = {"do": "Does", "has": "Checks whether there is", "contains": "Checks whether it contains", "supports": "Checks whether it supports", "needs": "Checks whether it needs", "to": "Converts to", "as": "Presents it as",
          "from": "Creates one from", "on": "Reacts to", "handle": "Handles", "get": "Gets", "set": "Sets", "should": "Says whether it should", "can": "Checks whether it can", "equals": "Checks whether two things are equal", "exists": "Checks whether it exists"}
_PAIRS = {"set up": "Sets up", "tear down": "Cleans up", "look up": "Looks up", "clean up": "Cleans up", "shut down": "Shuts down", "log in": "Signs in", "log out": "Signs out", "sign in": "Signs in", "sign out": "Signs out", "sign up": "Signs up",
          "turn on": "Turns on", "turn off": "Turns off", "roll back": "Undoes", "find or": "Finds or", "get or": "Gets or"}
_PLAIN = {"init": "Prepares", "sync": "Brings up to date", "exec": "Runs", "login": "Signs in", "logout": "Signs out", "setup": "Sets up", "teardown": "Cleans up after", "cleanup": "Cleans up", "shutdown": "Shuts down", "calc": "Calculates", "concat": "Joins together",
          "dedupe": "Removes duplicates from", "memoize": "Remembers the results of", "stringify": "Turns into text", "backup": "Makes a safety copy of", "lookup": "Looks up"}
_DUNDER = {"str": "Says how this object looks as text", "repr": "Says how this object looks to a developer", "len": "Says how many items this object holds", "eq": "Decides when two of these count as equal", "ne": "Decides when two of these count as different",
           "hash": "Gives the number that sets and dictionaries use to find this object", "iter": "Lets a loop go through this object", "next": "Gives the next item to a loop", "enter": "Runs at the start of a `with` block", "exit": "Runs at the end of a `with` block, even after a problem",
           "aenter": "Runs at the start of an `async with` block", "aexit": "Runs at the end of an `async with` block, even after a problem", "call": "Lets this object be used like a function", "getattr": "Runs when a missing attribute is asked for",
           "getitem": "Runs when an entry is read with square brackets", "setitem": "Runs when an entry is stored with square brackets", "delitem": "Runs when an entry is deleted with `del`", "contains": "Answers the question \"is this in it?\"", "bool": "Decides whether this object counts as true",
           "lt": "Decides which of two objects comes first", "new": "Creates the object, before it is set up", "del": "Runs when the object is about to be removed from memory", "get": "Runs when the attribute is read through another object",
           "set": "Runs when the attribute is changed through another object", "add": "Says what `+` does with this object", "or": "Says what `|` does with this object", "setattr": "Runs when an attribute is set", "post_init": "Finishes setting up a new object",
           "init_subclass": "Runs when another class is based on this one", "set_name": "Tells the attribute which name it was given"}


def words(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[_\-]+", " ", name).strip().lower()


def third_person(verb: str) -> str:
    if verb.endswith("y") and verb[-2:-1] not in "aeiou":
        return verb[:-1] + "ies"
    return verb + ("es" if verb.endswith(("s", "sh", "ch", "x", "o", "z")) else "s")


def special(name: str) -> str:
    """Names whose meaning is fixed by the language, so nothing is guessed."""
    m = re.fullmatch(r"__(\w+?)__", name)
    return _DUNDER.get(m[1], "") if m else ""


def read(name: str) -> str:
    """"load_user" -> "Loads user". Empty when the name does not start with a verb."""
    w = words(name)
    verb, _, rest = w.partition(" ")
    two = " ".join(w.split()[:2])
    if two in _PAIRS:
        return f"{_PAIRS[two]} {w[len(two):].strip()}".strip()
    if verb == "is":
        return f"Checks whether it is {rest}" if rest else ""
    if verb in ("has", "have") and rest:
        return f"Checks whether it has {rest}"
    if verb in _FIXED:
        return f"{_FIXED[verb]} {rest}".strip() if rest or verb in ("equals", "exists") else "Handles one case" if verb == "handle" else ""
    if verb in _PLAIN:
        return f"{_PLAIN[verb]} {rest}".strip() if rest or verb in ("login", "logout", "init", "exec", "cleanup") else ""
    if verb == "test" and rest:
        return f"Tests {rest}"
    if verb not in _VERBS or verb in _BOTH and rest and rest.split()[-1] in _THING and not (rest.split()[-1] in ("file", "files", "data", "errors", "tests", "items", "values", "rows", "user", "table", "status") and verb not in ("request", "process", "test", "log")):
        return ""
    return f"{third_person(verb).capitalize()} {rest}".strip()


_IRREGULAR = {"be": "is", "have": "has", "do": "does", "go": "goes", "undo": "undoes", "redo": "redoes"}
_MORE = set("handle have be initialise initialize look give keep turn mean contain hold represent provide let become turn walk raise decide note bring leave accept cause act work set get put cut hit read".split())


def _is_verb(w: str) -> bool:
    return w in _VERBS or w in _MORE or w in _IRREGULAR


def clause(doc: str) -> str:
    """A documentation sentence as the rest of "this function …": "Take the copies, or stop." -> "takes the copies, or stops".

    Empty when the sentence does not start with an action, so that it cannot be joined this way.
    """
    parts = re.split(r"(\s+)", re.sub(r"^(Get|Return)s? whether\b", "Determine whether", doc.strip()).rstrip("."))
    at = 0
    while at < len(parts) and at <= 4 and re.fullmatch(r"[A-Za-z]+ly|[Aa]lso|[Tt]hen", parts[at]):
        at += 2
    if at >= len(parts):
        return ""
    w = parts[at].lower()
    third = {third_person(v) for v in _VERBS | _MORE} | set(_IRREGULAR.values()) | {"sets", "gets"}
    parts[0] = parts[0][:1].lower() + parts[0][1:]
    if w in third and not _is_verb(w):
        return "".join([*parts[:at], w, *parts[at + 1:]])
    if not _is_verb(w) or not re.fullmatch(r"[a-z]+", w):
        return ""
    if at + 2 < len(parts) and parts[at + 2].lower() == "of" and w not in ("dispose", "think", "consist", "speak", "approve"):
        return ""  # "Estimate of the size" names a thing
    parts[at] = _IRREGULAR.get(w) or third_person(w)
    for i in range(at + 2, len(parts) - 2, 2):  # "…, or stop if", "and take payment"
        link, nxt = parts[i].lower(), parts[i + 2]
        close = parts[i - 2].endswith(",") or i == at + 2
        follows = i + 4 < len(parts) and parts[i + 4].lower() in ("the", "a", "an", "it", "its", "them", "out", "all", "each", "every")  # "return the reference" is an action, "a request and return" is not
        if link in ("and", "or", "then") and _is_verb(nxt.lower().strip(",")) and nxt.islower() and (close or follows or nxt.strip(",") not in _BOTH):
            bare = nxt.strip(",")
            parts[i + 2] = (_IRREGULAR.get(bare) or third_person(bare)) + nxt[len(bare):]
    return "".join(parts)
