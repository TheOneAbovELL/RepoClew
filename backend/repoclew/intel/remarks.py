"""What each level adds to a statement. Mixed into ``Explainer``, which knows how to put a statement into words.

Beginner says what happens, in everyday words. The other levels each answer a question of their own:

- learner: which programming idea is this, what goes in and what comes out;
- intermediate: how does it fit into this function and this program;
- advanced: what happens when it fails, and what does it cost;
- deep: what does it assume, and what stops working when it changes.

A remark names something that stands in the source: a line, a name, a call. A sentence that would fit every statement of
the same kind teaches nothing by the second line, so there is no remark then.
"""

from __future__ import annotations

import re

from tree_sitter import Node

from .model import Symbol
from .naming import clause
from .parsing import children_of, text
from .shapes import (
    ASSIGN,
    AUG,
    BODY,
    CALL,
    CATCH,
    CLASS,
    COMMENT,
    COND,
    ELIF,
    ELSE,
    FINALLY,
    FUNC,
    IMPORT,
    JUMP,
    LOOP,
    NEW,
    RETURN,
    SKIP_READS,
    SWITCH,
    THROW,
    THROWS,
    TRY,
    UPDATE,
    WITH,
    code,
    first_line,
    fld,
    join,
    last_line,
    sentence,
)

LAMBDAS = {"arrow_function", "function_expression", "generator_function", "lambda", "lambda_expression", "lambda_literal", "func_literal", "closure_expression", "anonymous_function", "function"}
FOLDS = {"total": "adding to {0} on each pass", "count": "counting in {0}", "product": "multiplying into {0}", "combined": "folding each element into {0}", "remainder": "subtracting from {0} on each pass", "tally": "keeping a separate tally per entry of {0}"}
SLOW = re.compile(r"(?i)(^|[._>:])(get|find\w*|query|fetch\w*|execute|select\w*|load|save|commit|flush|request|send|post|put|read\w*|write\w*|open|sleep|scalars?|save_?and_?flush)$")
QUICK = re.compile(r"(?i)\b(append|push|push_back|print|println|log|debug|info|puts|echo|len|str|int|isinstance|issubclass|getattr|hasattr|callable|format|String|Number|make|cap|list|dict|set|tuple|sorted|join|strip|split|lower|upper|startswith|endswith)`$")
LOOSE = {"python", "javascript", "jsx", "ruby", "php", "lua", "r"}  # nothing checks before a run whether a value has what is asked of it
PLAIN_VALUE = re.compile(r"(?i)none|null|nil|undefined|true|false|self|this|-?[\d.]+")
# What an idea is, in a few words, given in brackets where a learner meets it for the first time.
GLOSS = {"Function definition": "gives a group of steps a name, so that other code can run them", "Variable": "a name that stands for a value", "Loop": "repeats its block", "Condition": "runs its block only when the answer is yes",
         "Function call": "runs another function and waits for its answer", "Return": "ends the function and hands its answer to the caller", "Exception": "stops the function and reports a problem to the code that called it", "Update": "replaces a value by a new one that is made from it",
         "Error handling": "a plan for when a step fails", "Handler": "runs only when the matching problem happened", "Import": "makes code from another file or library usable here", "Class": "describes the data and the functions that objects of one kind have",
         "Attribute": "a value that is kept inside an object", "Resource": "something that must be closed after use", "Alternative": "runs when the question above was answered with no", "Choice of cases": "compares one value with several possibilities",
         "Always at the end": "runs after success and after failure", "Implicit return": "the last value of a function is its answer"}


class Remarks:
    """The part of ``Explainer`` that differs between the levels, line by line."""

    # ---- looking around ----------------------------------------------------------
    def _once(self, key: str, said: str) -> str:
        """For remarks that hold for every statement of a kind: worth reading once."""
        if key in self._told:
            return ""
        self._told.add(key)
        return said

    def _around(self, n: Node) -> Node | None:
        """The function around a statement."""
        for _ in range(30):
            n = n.parent
            if n is None or n.type in FUNC or n.type in LAMBDAS:
                return n
        return None

    def _scope_end(self, n: Node) -> int:
        """Last line of the function around a statement: names mean something else in the next one."""
        f = self._around(n)
        return last_line(f) if f is not None else self.window[1]

    def _bare_lines(self) -> dict[int, str]:
        """The lines being explained, without texts and comments."""
        if self._plain is None:
            blank = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|(?://|#(?!\{)).*$")
            a, b = self.window
            self._plain = {i: blank.sub(lambda m: m[0] if "{" in m[0] else "", self.lines[i - 1][:2000]) for i in range(a, min(b, len(self.lines), a + 400) + 1)}
        return self._plain

    def _later(self, name: str, after: int, end: int) -> list[int]:
        """Lines further down, inside the part being explained, where a name appears outside texts and comments."""
        rx = re.compile(rf"(?<![\w$.]){re.escape(name)}(?![\w$])")
        return [i for i, line in self._bare_lines().items() if after < i <= end and rx.search(line)]

    def _filled(self, name: str, after: int, end: int) -> list[int]:
        """Lines that put something into a collection."""
        rx = re.compile(rf"(?<![\w$.]){re.escape(name)}(?:(?:\.|->)(?:append|push|add|extend|insert|push_back|put|set|update|Add|unshift)\s*\(|\[[^\]]*\]\s*=(?!=))|{re.escape(name)}\s*:?=\s*append\(\s*{re.escape(name)}\b")
        return [i for i, line in self._bare_lines().items() if after < i <= end and rx.search(line)]

    def _needs(self, name: str, lines: list[int]) -> list[str]:
        """What later lines ask of a value: attributes, entries, that a loop can go through it."""
        parts: dict[str, list[int]] = {}
        loops, entries, who = [], [], re.escape(name)
        for i in lines[:40]:
            line = self._bare_lines().get(i, "")
            for m in re.finditer(rf"(?<![\w$.]){who}(?:\?\.|\.|->)([A-Za-z_]\w*)(?!\w|\s*(?::=|=(?!=)))", line):
                parts.setdefault(m[1], []).append(i)
            if re.search(rf"\b(?:in|of|range)\s+{who}\b(?!\s*[.(\[])", line):
                loops.append(i)
            if re.search(rf"(?<![\w$.]){who}\[", line):
                entries.append(i)
        on = lambda at: f"line{'s' if len(at) > 1 else ''} {join([str(i) for i in at[:3]])}"  # noqa: E731
        out = [f"it can be gone through in a loop ({on(sorted(set(loops)))})"] if loops else []
        if parts:
            at = sorted({i for v in parts.values() for i in v})
            out.append(f"it has {join([code(p) for p in list(parts)[:4]])}{' and more' if len(parts) > 4 else ''} ({on(at)})")
        if entries:
            out.append(f"it has the entries that are read with brackets ({on(sorted(set(entries)))})")
        return out

    def origin(self, name: str, before: int = 0) -> str:
        """What a name stands for at the end of a function, for a reader who sees only the name: "a list that is filled on line 20"."""
        if not re.fullmatch(r"[$@]?[A-Za-z_]\w*", name) or name in SKIP_READS:
            return ""
        rx = re.compile(rf"^\s*(?:(?:const|let|var|final|val|mut|auto|local|my)\s+)*(?:[\w<>\[\],.*&]+\s+)?{re.escape(name)}\s*(?::[^=]*)?:?=(?!=)\s*(.+)$")
        found = [(i, m[1].strip(" ;{")) for i, line in self._bare_lines().items() if (not before or i <= before) and (m := rx.match(line))]
        if name in self.given:
            return "the value that was passed in" + (f", possibly replaced on line {found[-1][0]}" if found else "")
        if not found:
            return ""
        line, first = found[0]
        if re.match(r"(\[\s*\]?$|list\(\)|new ArrayList|vec!\[|Vec::new|\[\]\w)", first) and (at := self._filled(name, line, self.window[1])):
            return f"a list that is filled on line {at[0]}"
        if re.match(r"(\{\s*\}?$|dict\(\)|new (Hash)?Map|map\[|make\(map|HashMap::new)", first) and (at := self._filled(name, line, self.window[1])):
            return f"a collection that is filled on line {at[0]}"
        grown = [i for i, x in self._bare_lines().items() if i > line and re.search(rf"(?<![\w$.]){re.escape(name)}\s*[+*\-|&]=(?!=)", x)]
        if grown:
            return f"which starts on line {line} and is built up on line {grown[0]}"
        if len(found) > 1 or re.match(r"[\[{(]", first):
            return f"put together from line {line} on"
        if m := re.match(r"(?:await\s+|try\s+)?(?:new\s+)([\w.]+)|&?([A-Z]\w+)\s*[({]", first):
            return f"the new {code(m[1] or m[2])} from line {line}"
        if m := re.match(r"(?:await\s+|try\s+)?([\w.$:]+(?:->\w+)*)\s*\(", first):
            return f"the answer of {code(m[1])} on line {line}"
        return f"worked out on line {line}"

    def _protected(self, n: Node) -> bool:
        """Whether a handler in the same function catches what goes wrong here."""
        for _ in range(12):
            p = n.parent
            if p is None or p.type in FUNC or p.type in LAMBDAS:
                return False
            if p.type in TRY and n.type not in CATCH | FINALLY and any(c.type in CATCH for c in p.named_children):
                return True
            n = p
        return False

    def _leaves(self, n: Node) -> bool:
        body = [b for b in self.body_of(n) if b.type not in COMMENT]
        last = self.unwrap(body[-1]) if body else None
        return last is not None and (last.type in RETURN | THROW | JUMP | {"break_statement", "continue_statement"} or re.match(r"(return|raise|throw|continue|break)\b", text(last)[:12]) is not None)

    def _calls_in(self, n: Node | None, most: int = 1) -> list[str]:
        """Calls inside a statement, as written before their arguments, outermost first."""
        stack, budget, out = [n] if n is not None else [], 600, []
        while stack and len(out) < most and (budget := budget - 1) > 0:
            x = stack.pop()
            if x.type in CALL | NEW:
                out.append(self._short_callee(self.call_parts(x)[0]))
            if x.type not in LAMBDAS and x.type not in FUNC:
                stack.extend(c for c in reversed(children_of(x)) if c.is_named)
        return out

    def _has_call(self, n: Node | None) -> str:
        return next(iter(self._calls_in(n)), "")

    def _asked_before(self, n: Node) -> str:
        """The nearest question that must have been answered with yes to get here."""
        for _ in range(6):
            p = n.parent
            if p is None or p.type in FUNC or p.type in LAMBDAS or p.type in LOOP | CATCH:
                return ""
            if p.type in COND | ELIF and n.type not in ELSE | ELIF and fld(p, "alternative") != n:
                c = fld(p, "condition") or next((x for x in p.named_children if x.type not in BODY), None)
                return self.cond(c, 1, yes=not p.type.startswith("unless")) if c is not None and c != n else ""
            if p.type in ELSE:
                return ""
            n = p
        return ""

    def _remember_effect(self, n: Node, name: str) -> None:
        """Steps that leave a trace outside this function. They stay done when a later step fails."""
        f = self._around(n)
        self._done.append((f.id if f is not None else 0, first_line(n), name))

    def _already_done(self, n: Node) -> str:
        f = self._around(n)
        mine = [(ln, what) for where, ln, what in self._done if where == (f.id if f is not None else 0) and ln < first_line(n)]
        if not mine:
            return ""
        named = list(dict((what, ln) for ln, what in reversed(mine)).items())[::-1][-3:]
        return join([f"{what} (line {ln})" for what, ln in named]) + (" stays" if len(named) == 1 else " stay") + " done"

    # ---- the learner's line ----------------------------------------------------------
    def _idea(self, label: str) -> str:
        """The name of the idea; with its meaning when it is new to the reader."""
        gloss = GLOSS.get(label, "")
        return f"{label} ({gloss})" if gloss and self._once(f"gloss:{label}", "new") else label

    def _receives(self, call: Node) -> str:
        raw, _, args = self.call_parts(call)
        given = join([code(text(a), 40) for a in args[:4]]) + (" and more" if len(args) > 4 else "")
        return f"{self._short_callee(raw)} receives {given}" if given else f"{self._short_callee(raw)} runs without any input"

    def teach(self, node: Node, said: str) -> str:
        """Which programming idea a statement uses, what goes in and what comes out. ``said`` is the plain description, used where there is nothing better."""
        n = self.unwrap(node)
        t, ln, whole = n.type, first_line(n), text(n)[:4000]
        label = lambda name, rest: f"{self._idea(name)}: {sentence(rest)}"  # noqa: E731
        if t in COMMENT or self.is_doc(node) or self.language == "sql":
            return said
        if t in FUNC or self._func_value(n) is not None:
            s = self.symbol_at(node)
            params = [p for p in (s.params if s else []) if p]
            gets = f"receives {'one value, called' if len(params) == 1 else f'{len(params)} values, called'} {join([code(p, 40) for p in params[:6]])}{' and more' if len(params) > 6 else ''}" if params else "receives no values"
            return label("Function definition", f"{code(s.name if s else text(fld(n, 'name', 'left')))} {gets}")
        if t in LOOP:
            style, item, coll = self._loop_parts(n)
            body = [b for b in self.body_of(n) if b.type not in COMMENT]
            span = f"lines {first_line(body[0])} to {last_line(body[-1])}" if body and last_line(body[-1]) > first_line(body[0]) else f"line {first_line(body[0])}" if body else "its block"
            if style == "each" and coll is not None and item is not None:
                name, how = self.running(n)
                grows = f", {FOLDS[how].format(code(name))}" if name else ""
                return label("Loop", f"{span} run{'s' if span.startswith('line ') else ''} once for each element of {self.phrase(coll)}, with the current one in {code(self.item_name(item))}{grows}")
            return label("Loop", said)
        if t in COND | ELIF and not (self.language == "swift" and t == "guard_statement"):
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            other = fld(n, "alternative") is not None or any(x.type in ELSE | ELIF for x in n.named_children)
            if short := self._same_line(n):
                return label("Condition", f"if {self._question(c, not t.startswith('unless'))}, {short}")
            ends = " When yes, the normal way through the function ends here: a guard clause." if self._leaves(n) and not other and t not in ELIF else " When no, the other branch runs." if other else " When no, the block is skipped."
            return label("Condition", f"{self._before(n)}asks whether {self._question(c, not t.startswith('unless'))}") + ends
        if t in ELSE or t in BODY and self._alternative(n):
            return label("Alternative", "the steps for the case that no question above was answered with yes")
        if t in SWITCH:
            return label("Choice of cases", re.sub(r"^Dispatch on (.*)\.$", r"looks at \1, and only the case that fits is run", said))
        if t in RETURN or re.match(r"return\b", whole):
            v = self._returned(n)
            known = self.origin(text(v), ln) if v is not None else ""
            return label("Return", f"{sentence(said).rstrip('.')}{f', {known}' if known else ''}")
        if self._is_tail(n):
            return label("Implicit return", said)
        if t in THROW or whole.startswith("throw "):
            kind = re.match(r"(?:raise|throw)\s+(?:new\s+)?([\w.:]+)", whole)
            return label("Exception", f"{code(kind[1])} goes to the code that called this function, and the lines below do not run" if kind else said)
        if t in CATCH:
            return label("Handler", said)
        if t in FINALLY:
            return label("Always at the end", said)
        if t in TRY and not (t == "try_expression" and self.language in ("rust", "swift")):
            rows = [c for c in n.named_children if c.type in CATCH]
            return label("Error handling", f"the steps of this block are tried; when one of them fails, line {first_line(rows[0])} takes over" if rows else "the steps of this block are tried, and the clean-up below runs in any case")
        if t in WITH:
            what = code(re.split(r":\s*(?:\n|$)|\{", re.sub(r"^\s*(async\s+)?(with|using|defer)\s*", "", whole), maxsplit=1)[0].strip("() :"))
            return label("Resource", said if whole.startswith("defer") else f"{what} can be used in the block and is closed at its end, also after an error")
        if t in IMPORT:
            return label("Import", said)
        if t in CLASS or t == "type_spec":
            return label("Class", said)
        if t in AUG | UPDATE or t in ASSIGN | {"binary_operator", "infix_expression"} and re.match(r"[^=\n(]*[+\-*/|&%^]=(?!=)", whole):
            return label("Update", said)
        if t in ASSIGN or t == "binary_operator" and "<-" in whole:
            return self._teach_assignment(n, whole, said, label)
        inner = n.named_children[0] if t.startswith("await") and n.named_children else n
        if inner.type in CALL | NEW and not (inner.type == "macro_invocation" or any(a.type in LAMBDAS for a in self.call_parts(inner)[2])):
            return label("Function call", f"{self._receives(inner)}; its answer is not kept, so it is called for what it does")
        return said

    def _teach_assignment(self, n: Node, whole: str, said: str, label) -> str:  # noqa: ANN001
        name, value = self._target(whole), None
        for c in [n, *n.named_children]:
            value = value or fld(c, "right", "value", "rhs")
        if value is None or not name or "useState" in whole:
            return label("Variable", said)
        value = self.unwrap(value)
        if value.type == "expression_list" and value.named_child_count == 1:
            value = value.named_children[0]
        waits = value.type.startswith("await")
        inner = value.named_children[0] if waits and value.named_children else value
        kept = "Attribute" if re.search(r"\.|->", name) else "Variable"
        if inner.type in CALL | NEW and inner.type != "macro_invocation" and not any(a.type in LAMBDAS for a in self.call_parts(inner)[2]):
            left = code(whole.split("=", 1)[0].strip(" :"), 50) if "," in whole.split("=", 1)[0] else code(name)
            return label("Function call", f"{self._receives(inner)}; {'when the answer arrives, it is' if waits else 'its answer is'} stored in {left}")
        at = self._filled(name, last_line(n), self._scope_end(n))
        return label(kept, re.sub(r"^(?:Bind|Initialise) (`[^`]*`) to ", r"\1 stands for ", said)) + (f" It is filled on line {at[0]}." if at else "")

    # ---- above that --------------------------------------------------------------------
    def deepen(self, node: Node) -> str:
        """What a reader above learner level still wants to know about a statement."""
        n = self.unwrap(node)
        if self.level in ("beginner", "learner") or n.type in COMMENT or self.is_doc(node) or self.language == "sql":
            return ""
        whole = text(n) if n.end_byte - n.start_byte < 4000 else text(n)[:4000]
        return {"intermediate": self._fits, "advanced": self._fails, "deep": self._assumes}[self.level](n, node, whole)

    def _fits(self, n: Node, node: Node, whole: str) -> str:
        """How a statement fits into the function and the program around it."""
        t, ln = n.type, last_line(n)
        if t in FUNC or self._func_value(n) is not None:
            s = self.symbol_at(node)
            return self._note_on(s) if s else ""
        if t in LOOP:
            name, how = self.running(n)
            if name:
                return f"{sentence(FOLDS[how].format(code(name))).rstrip('.')} is the reason for the loop."
            style, _, _ = self._loop_parts(n)
            made = list(dict.fromkeys(m for i, line in self._bare_lines().items() if first_line(n) < i <= ln for m in re.findall(r"([\w.]+)(?:\.|->)(?:append|push|add|Add|extend|push_back)\(", line)))
            return f"What it leaves behind: entries in {join([code(m) for m in made[:3]])}." if made else f"It works on the outside world and builds no value; the steps end on line {ln}." if style == "each" and self._has_call(n) and ln > first_line(n) else ""
        if t in COND | ELIF:
            other = fld(n, "alternative") is not None or any(x.type in ELSE | ELIF for x in n.named_children)
            end = self._scope_end(n)
            return "" if other or ln >= end or t in ELIF else f"When this does not hold, work goes on after line {ln}."
        if t in RETURN or re.match(r"return\b", whole):
            v = self._returned(n)
            known = self.origin(text(v), ln) if v is not None else ""
            when = self._asked_before(n)
            return f"It is {known}.".replace("It is which ", "It ") if known else f"This happens when {when}." if when and len(when) < 160 else ""
        if t in THROW or whole.startswith("throw "):
            when = self._asked_before(n)
            return f"This happens when {when}." if when and len(when) < 160 else ""
        if t in TRY and not (t == "try_expression" and self.language in ("rust", "swift")):
            rows = [c for c in n.named_children if c.type in CATCH]
            return f"The reaction to a failure starts on line {first_line(rows[0])}." if rows else ""
        if t in CATCH:
            return "It ends the function." if self._leaves(n) else f"After it, work goes on after line {last_line(n.parent) if n.parent is not None else ln}."
        if t in AUG | UPDATE:
            return self._used_again(n, whole)
        if t in ASSIGN or t == "binary_operator" and "<-" in whole:
            return " ".join(x for x in (self._purpose_in(n), self._used_again(n, whole)) if x)
        inner = n.named_children[0] if t.startswith("await") and n.named_children else n
        if inner.type not in CALL or inner.type == "macro_invocation":
            return ""
        return self._purpose_in(n) or ("" if self._protected(n) and self.language == "go" else self._once("unused", "What it gives back is not used here."))

    def _note_on(self, s: Symbol) -> str:
        types = s.meta.get("types", {}) or {}
        typed = [f"{code(p)} is {code(types[p], 40)}" for p in s.params if p in types][:4]
        return f"Declared types: {join(typed)}." if typed else ""

    def _purpose_in(self, n: Node) -> str:
        """What the author says about a function that is called inside a statement."""
        for raw in self._calls_in(n, 4):
            name = re.split(r"\.|->|::", raw.strip("`"))[-1]
            if note := self.purpose_of(name):
                told = clause(note)
                return sentence(f"{code(name)} {told}") if told else f"{code(name)}: “{note.rstrip('.')}”."
        return ""

    def _used_again(self, n: Node, whole: str) -> str:
        name = self._target(whole)
        if not name:
            return ""
        first = re.split(r"\.|->", name)[0]
        uses = self._later(first, last_line(n), self._scope_end(n))
        if first != name:
            return f"{code(first)} is needed again on line{'s' if len(uses) > 1 else ''} {join([str(i) for i in uses[:4]])}, now with this value." if uses and first not in SKIP_READS else ""
        return f"It is needed again on line{'s' if len(uses) > 1 else ''} {join([str(i) for i in uses[:4]])}{' and later' if len(uses) > 4 else ''}." if uses else ""

    @staticmethod
    def _target(whole: str) -> str:
        """The name that an assignment gives a value to."""
        if re.match(r"\s*(?:(?:const|let|var|final)\s+)?[\[{(]", whole):
            return ""
        m = re.match(r"\s*(?:(?:const|let|var|final|val|mut|auto|local|my|static|public|private|protected|readonly|export)\s+)*(?:[A-Z][\w.<>\[\], ?]*\s+|(?:int|long|double|float|bool|boolean|char|byte|short|string)\s+)?([@$\w][\w$]*(?:(?:\.|->)\w+)*)", whole)
        return m[1] if m and m[1] not in SKIP_READS else ""

    def _fails(self, n: Node, node: Node, whole: str) -> str:
        """What happens when a step goes wrong, and what it costs."""
        t, throws = n.type, self.language in THROWS
        if t in FUNC or self._func_value(n) is not None:
            s = self.symbol_at(node)
            if s is not None and s.meta.get("async"):
                return "Calling it does not run it to the end: the caller gets something to wait for."
            if self.language == "go" and s is not None and re.search(r"\berror\b\s*\)?\s*$", s.signature):
                return "A failure comes back as its last value, so a caller can overlook it."
            return "A failure comes back as a value, and the caller decides what to do with it." if self.language == "rust" and s is not None and "Result<" in s.signature.rpartition("->")[2] else ""
        if t in LOOP:
            inside = [c for b in self.body_of(n) for c in self._calls_in(b, 12) if not QUICK.search(c)]
            slow = [c for c in inside if SLOW.search(c.strip("`"))]
            cost = f"{slow[0]} runs again in every round, so its cost is multiplied by the number of rounds." if slow else f"{join(inside[:3])} run{'s' if len(inside) == 1 else ''} once per round." if inside else ""
            changes = [i for i in range(first_line(n) + 1, last_line(n) + 1) if re.search(r"[\w\])](?:\.|->)\w+\s*[+\-*/]?=(?!=)", self._bare_lines().get(i, ""))]
            stays = f"When a round fails, what earlier rounds changed on line {changes[0]} stays changed." if changes and throws and not self._protected(n) and self._calls_in(n) else ""
            return " ".join(x for x in (cost, stays) if x)
        if t in COND | ELIF:
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            raw = text(c)
            both = "and" if re.search(r"&&|\band\b", raw) else "or" if re.search(r"\|\||\bor\b", raw) else ""
            if both:
                sign = "&&" if "&&" in raw else "||" if "||" in raw else both
                head, _, rest = re.sub(r"^\(|\)$", "", raw).partition(sign)
                same = set(re.findall(r"[A-Za-z_]\w*", head)) & set(re.findall(r"([A-Za-z_]\w*)(?:\.|->|\[)", rest)) - SKIP_READS
                if same and re.search(r"(?i)none|null|nil|undefined|!\s*\w+\s*$|^\s*\w+\s*$|not ", head):
                    return f"The order matters: only the part before `{sign}` makes it safe to look inside {join([code(x) for x in sorted(same)[:2]])}."
            called = self._has_call(c)
            return f"{called} runs each time this question is asked." if called and SLOW.search(called.strip("`")) else ""
        if t in RETURN or re.match(r"return\b", whole) or self._is_tail(n):
            v = self._returned(n) if t in RETURN or whole.startswith("return") else n
            return self._if_it_fails(n, self._has_call(v), throws)
        if t in THROW or whole.startswith("throw "):
            done = self._already_done(n)
            return f"When this happens, {done}." if done else ""
        if t in CATCH:
            stops, raw = self._leaves(n), whole[:200]
            return "" if stops or re.search(r"\b(raise|throw)\b", raw) else "The failure ends here: code above does not learn of it."
        if t in TRY and not (t == "try_expression" and self.language in ("rust", "swift")):
            rows = [c for c in n.named_children if c.type in CATCH]
            risky = list(dict.fromkeys(c for b in self.body_of(n) for c in self._calls_in(b, 4) if not QUICK.search(c)))[:4]
            if not rows or not risky:
                return ""
            return f"{join(risky, 'or')} can send control to line {first_line(rows[0])}" + ("; the handler is not told which of them it was." if len(risky) > 1 else ", nothing else in the block.")
        if t == "go_statement":
            return "Nothing on this line waits for it or sees its error."
        if t == "defer_statement":
            return f"An error of {self._has_call(n)} is not seen by anyone." if self._has_call(n) else ""
        if t in WITH:
            return ""
        if t in AUG | UPDATE and re.match(r"[\s(]*([@$\w.\->\[\]'\"]+)", whole) and re.search(r"\.|->|\[", whole.split("=")[0]):
            name = code(re.split(r"\s*[+\-*/|&^%]?=|\+\+|--", whole)[0])
            self._remember_effect(n, name)
            return f"Reading and writing {name} are two steps, so two runs at the same time can lose one of the updates."
        if t in ASSIGN or t == "binary_operator" and "<-" in whole:
            name = self._target(whole)
            called = self._has_call(n) if "=" in whole and re.search(r"[(`!]", whole.split("=", 1)[1]) else ""
            said = self._if_it_fails(n, called, throws)
            if re.search(r"\.|->", name) and not self._made_here(name):
                self._remember_effect(n, code(name))
            return said
        called = self._has_call(n)
        if not called:
            return ""
        waits = t.startswith("await") or whole.startswith("await ")
        said = self._if_it_fails(n, called, throws)
        if not QUICK.search(called):
            self._remember_effect(n, called)
        return " ".join(x for x in (said, "Other work can run while it waits." if waits else "") if x)

    def _if_it_fails(self, n: Node, called: str, throws: bool) -> str:
        if not called or QUICK.search(called):
            return ""
        if not throws:
            if self.language == "go" and not re.search(r"\berr\b|:?=", text(n)[:300]) and n.type in CALL | {"expression_statement"}:
                return f"If {called} returns an error, it is ignored here."
            return f"The return value of {called} is not checked here." if self.language in ("c", "cpp") and n.type in CALL else ""
        if self._protected(n):
            return f"If {called} fails, control goes to the handler of this block."
        done = self._already_done(n)
        if done:
            return f"If {called} fails, {done}."
        return self._once("fails", f"If {called} fails, the function ends here and the caller gets the error.")

    def _made_here(self, name: str) -> bool:
        """Whether the object was created in this function, so that nobody else has seen it."""
        root = re.escape(re.split(r"\.|->", name)[0])
        rx = re.compile(rf"(?<![\w.]){root}\s*(?::[^=]*)?:?=\s*(?:new\s|&?[A-Z]\w*\s*[({{]|\{{|Object\.create|\w+::new)")
        return any(rx.search(line) for line in self._bare_lines().values())

    def _assumes(self, n: Node, node: Node, whole: str) -> str:
        """What must be true for a step to work, and what stops working when it changes."""
        t, ln = n.type, last_line(n)
        if t in FUNC or self._func_value(n) is not None:
            s = self.symbol_at(node)
            asks = [f"of {code(p, 30)} that {join(needs[:2])}" for p in (s.params if s else []) if p and (needs := self._needs(re.sub(r"^[*&$@]+", "", p), list(range(first_line(n) + 1, ln + 1))))]
            return f"It assumes {'; '.join(asks[:3])}. Nothing checks that before the first use." if asks and self.language in LOOSE else ""
        if t in LOOP:
            _, item, coll = self._loop_parts(n)
            over = code(text(coll), 40) if coll is not None else ""
            if item is None:
                return f"It ends only when something in the body changes the answer to {over}." if coll is not None else "It ends only through a statement in its body."
            needs = self._needs(self.item_name(item), list(range(first_line(n) + 1, ln + 1))) if self.language in LOOSE else []
            touched = [i for i in range(first_line(n) + 1, ln + 1) if re.search(rf"(?<![\w.]){re.escape(text(coll))}\.(append|remove|pop|push|add|insert|clear|splice|delete)\(", self._bare_lines().get(i, ""))] if coll is not None else []
            return (f"Line {touched[0]} changes {over} while the loop goes through it. " if touched else "") + (f"Assumed of every element: {join(needs[:2])}." if needs else "")
        if t in COND | ELIF:
            c = fld(n, "condition") or next((x for x in n.named_children if x.type not in BODY), None)
            other = fld(n, "alternative") is not None or any(x.type in ELSE | ELIF for x in n.named_children)
            if self._leaves(n) and not other and t not in ELIF:
                return f"Everything after line {ln} may rely on this: {self.cond(c, 2, yes=t.startswith('unless'))}. Without the check it could not."
            return "" if other else self._once("silent", f"When the answer is no, nothing reports that lines {first_line(n) + 1} to {ln} were skipped.") if ln > first_line(n) else ""
        if t in RETURN or re.match(r"return\b", whole) or self._is_tail(n):
            v = self._returned(n) if t in RETURN or whole.startswith("return") else n
            if v is None:
                return "Callers cannot tell this way out from the normal end."
            return f"Callers must be ready for {self.phrase(v, 1)} as well as for the other answers." if PLAIN_VALUE.fullmatch(text(v)) else f"Callers rely on the form of {self.phrase(v, 1)}."
        if t in THROW or whole.startswith("throw "):
            kind = re.match(r"(?:raise|throw)\s+(?:new\s+)?([\w.:]+)", whole)
            return f"Code that wants to react has to catch {code(kind[1])}; under another type the problem would get past it." if kind else "The type of the original problem is kept."
        if t in TRY and not (t == "try_expression" and self.language in ("rust", "swift")):
            return "What the block changed before a failure stays changed, unless the handler undoes it."
        if t in CATCH:
            return "Problems of any other type pass by." if re.search(r"\(\s*\w+[\s|]|except\s+\w", whole[:80]) and self.language not in ("javascript", "jsx", "typescript", "tsx") else ""
        if t == "go_statement":
            used = [a for a in dict.fromkeys(re.findall(r"[(,]\s*&?([A-Za-z_]\w*)\s*(?=[,)])", whole)) if a not in SKIP_READS]
            return f"It may still be using {join([code(a) for a in used[:3]])} after this function has ended." if used else "It can outlive this function."
        if t in WITH:
            return "Using it after the block is a mistake: by then it is closed." if not whole.startswith("defer") else "What it cleans up must still exist when the function ends."
        if t in CLASS or t == "type_spec":
            return ""
        if t in AUG | UPDATE or t in ASSIGN | {"binary_operator", "infix_expression"} and re.match(r"[^=\n(]*[+\-*/|&%^]=(?!=)", whole):
            left = re.match(r"[\s(]*([@$\w.\->\[\]'\"]+)", re.sub(r"^[+\-]{2}", "", whole))
            name = code(left[1].rstrip("+-")) if left else "it"
            return f"It is not repeatable: a second run changes {name} again, so a retry of the function has to take that into account."
        if t in ASSIGN or t == "binary_operator" and "<-" in whole:
            name = self._target(whole)
            if not name:
                return ""
            first = re.split(r"\.|->", name)[0]
            if first != name:
                return f"Every reader of {code(name)} relies on this line having run first." if first in ("self", "this", "$this") else "" if self._made_here(name) else f"Everyone who holds the same {code(first)} sees this change."
            uses = self._later(name, ln, self._scope_end(n))
            needs = self._needs(name, uses) if self.language in LOOSE else []  # elsewhere the compiler checks this
            return f"Assumed of {code(name)} further down: {join(needs[:3])}." if needs else f"Handed on without a check on line {uses[0]}." if uses and self._has_call(n) else ""
        called = self._has_call(n)
        return self._place(n, called, t.startswith("await") or whole.startswith("await ")) if called else ""

    def _place(self, n: Node, called: str, waits: bool) -> str:
        """Why the place of a step matters."""
        if waits:
            return "Anything checked before this line may have changed by the time it continues."
        args = list(dict.fromkeys(re.findall(r"(?<![\w.\"'])([A-Za-z_]\w*)(?=\s*[,)\]])", text(n)[:1500])))
        made = {a: at for a in args if a not in SKIP_READS for at in [next((i for i in range(first_line(n) - 1, max(self.window[0], first_line(n) - 40) - 1, -1) if re.match(rf"\s*(?:\w+\s+)*{re.escape(a)}\s*(?::[^=]*)?:?=(?!=)", self.lines[i - 1][:300])), 0)] if at}
        return f"It has to stay below line{'s' if len(set(made.values())) > 1 else ''} {join([str(i) for i in sorted(set(made.values()))[:3]])}, where {join([code(a) for a in list(made)[:3]])} {'is' if len(made) == 1 else 'are'} prepared." if made else ""
