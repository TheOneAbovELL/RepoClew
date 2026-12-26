"""Pages, styles and settings in plain words. They describe something instead of doing something, so they need their own wording."""

from __future__ import annotations

import re

from tree_sitter import Node

LANGUAGES = {"html", "css", "scss", "json", "yaml", "toml", "markdown"}
MAX_ROWS = 160
TAGS = {
    "a": "A link", "abbr": "A short form with its meaning", "article": "A self-contained piece of content", "aside": "Side content", "audio": "A sound player", "b": "Bold text", "blockquote": "A quotation", "body": "Everything visible on the page",
    "br": "A line break", "button": "A button", "canvas": "An area that a script draws on", "caption": "The title of a table", "code": "Text shown as code", "dd": "The explanation of a term", "details": "A part that opens and closes",
    "dialog": "A pop-up window", "div": "A box that groups other parts", "dl": "A list of terms with explanations", "dt": "A term that is explained", "em": "Emphasised text", "fieldset": "A group of form fields", "figcaption": "The text under a picture",
    "figure": "A picture with its description", "footer": "The bottom part", "form": "A form that people fill in and send", "h1": "The main heading", "h2": "A section heading", "h3": "A smaller heading", "h4": "A small heading", "h5": "A small heading",
    "h6": "The smallest heading", "head": "Information about the page that is not shown on it", "header": "The top part", "hr": "A dividing line", "html": "The whole page", "i": "Text in italics", "iframe": "Another page shown inside this one",
    "img": "A picture", "input": "A field to fill in", "label": "The name of a form field", "legend": "The title of a group of fields", "li": "One item of a list", "link": "A connection to another file", "main": "The main content", "meta": "A fact about the page, for browsers and search engines",
    "nav": "The navigation: links to other places", "noscript": "Content shown only when scripts are switched off", "ol": "A numbered list", "option": "One choice in a menu", "p": "A paragraph of text", "path": "One line or shape of a drawing", "picture": "A picture with several versions", "pre": "Text shown exactly as typed",
    "script": "Program code that the browser runs", "section": "A section of the page", "select": "A menu to choose from", "small": "Small print", "span": "A stretch of text, marked so that it can be styled", "strong": "Important text", "style": "Rules for how the page looks", "summary": "The visible line of a part that opens and closes",
    "svg": "A drawing", "table": "A table", "tbody": "The rows of a table", "td": "One cell of a table", "template": "Content kept aside for a script to use", "textarea": "A field for longer text", "tfoot": "The last rows of a table", "th": "A heading cell of a table", "thead": "The heading rows of a table",
    "time": "A date or time", "title": "The title shown on the browser tab", "tr": "One row of a table", "ul": "A list with bullet points", "video": "A video player",
}
INPUTS = {"text": "a line of text", "email": "an email address", "password": "a password, hidden while typing", "number": "a number", "checkbox": "yes or no, by ticking it", "radio": "one choice out of several", "submit": "a button that sends the form", "hidden": "a value that is sent along but not shown", "search": "words to search for",
          "file": "a file to upload", "date": "a date", "tel": "a telephone number", "url": "a web address", "range": "a number, set with a slider", "color": "a colour"}
STYLES = {
    "color": "text colour {}", "background": "background {}", "background-color": "background colour {}", "margin": "space around the outside: {}", "padding": "space inside the edges: {}", "border": "border {}", "border-radius": "corners rounded by {}", "font-size": "text size {}",
    "font-family": "typeface {}", "font-weight": "text thickness {}", "font-style": "text style {}", "line-height": "space between lines of text: {}", "text-align": "text lined up {}", "text-decoration": "text decoration {}", "width": "width {}", "height": "height {}", "max-width": "never wider than {}", "min-width": "never narrower than {}",
    "max-height": "never taller than {}", "min-height": "never shorter than {}", "gap": "space between the parts inside: {}", "opacity": "see-through amount {} (1 is solid)", "z-index": "stacking order {} (higher is in front)", "cursor": "mouse pointer {}", "transition": "changes happen gradually: {}", "box-shadow": "shadow {}", "overflow": "content that does not fit: {}",
    "content": "added text {}", "list-style": "list markers {}", "top": "{} from the top", "right": "{} from the right", "bottom": "{} from the bottom", "left": "{} from the left", "transform": "shape or place changed by {}", "animation": "animation {}", "white-space": "spaces and line breaks: {}", "letter-spacing": "space between letters: {}",
}
FIXED = {("display", "none"): "not shown at all", ("display", "flex"): "the parts inside are lined up in a row or column", ("display", "grid"): "the parts inside are placed on a grid", ("display", "block"): "takes a full line of its own", ("display", "inline-block"): "flows with the text but keeps its own size",
         ("position", "absolute"): "placed at an exact spot, outside the normal flow", ("position", "fixed"): "stays in place while the page scrolls", ("position", "sticky"): "sticks to the edge once the page scrolls to it", ("position", "relative"): "can be nudged from its normal place, and is the reference point for parts inside",
         ("box-sizing", "border-box"): "width and height include the edges and inner space"}
STATES = {"hover": "while the mouse is over it", "focus": "while it is selected for typing or keyboard use", "focus-visible": "while it is selected with the keyboard", "active": "while it is being pressed", "visited": "after the link was opened", "disabled": "while it is switched off", "checked": "while it is ticked", "first-child": "when it is the first inside its parent",
          "last-child": "when it is the last inside its parent", "before": "in a spot just before its content", "after": "in a spot just after its content", "root": "for the whole page", "placeholder": "for the hint text"}
_GAP = re.compile(r"\{\{-?\s*(.*?)\s*-?\}\}|<%[=-]\s*(.*?)\s*-?%>|\{!!\s*(.*?)\s*!!\}", re.S)
_TAGGED = re.compile(r"\{%-?\s*(\w+)\s*(.*?)\s*-?%\}|<%\s*(.*?)\s*-?%>|^\s*@(\w+)\s*(\(.*\))?", re.S)


def _code(s: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", s).strip().replace("`", "'")
    return f"`{s if len(s) <= limit else s[:limit - 1] + '…'}`"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


class Markup:
    def __init__(self, language: str, source: bytes, level: str = "beginner"):
        self.expert = level in ("advanced", "deep")
        self.edges: list[dict] = []
        self.language, self.src = language, source  # the original text: template tags are blanked in the tree
        self.rows: list[dict] = []
        self.seen_gap = False

    def text(self, n: Node | None, limit: int = 2000) -> str:
        return self.src[n.start_byte: min(n.end_byte, n.start_byte + limit)].decode("utf-8", "replace") if n is not None else ""

    def add(self, n: Node, text: str, depth: int, end: int | None = None) -> None:
        start = n.start_point[0] + 1
        last = max(start, n.end_point[0] + (n.end_point[1] > 0))
        self.rows.append({"start": start, "end": min(end or last, last), "text": text, "depth": min(depth, 8)})

    def explain(self, root: Node, start: int, end: int) -> list[dict]:
        visit = {"html": self._html, "css": self._css, "scss": self._css, "markdown": self._markdown}.get(self.language, self._setting)
        stack, budget = [(c, 0, "") for c in reversed(root.children)], 40_000
        while stack and len(self.rows) < MAX_ROWS and (budget := budget - 1) > 0:
            n, depth, parent = stack.pop()
            if n.start_point[0] + 1 > end or n.end_point[0] + 1 < start or not n.is_named:
                continue
            inside = n.start_point[0] + 1 >= start
            children, deeper, label = visit(n, depth, parent, inside)
            stack.extend((c, deeper, label) for c in reversed(children))
        if self.language == "html":
            self._template_lines(start, end)
        self.rows.sort(key=lambda r: (r["start"], r["depth"]))
        merged: list[dict] = []
        for r in self.rows:
            if merged and merged[-1]["text"] == r["text"] and r["text"].startswith("A note for people") and r["start"] <= merged[-1]["end"] + 1:
                merged[-1]["end"] = min(r["end"], end)
            elif merged and merged[-1]["start"] == r["start"]:
                merged[-1]["text"] += " " + r["text"]
            else:
                merged.append(r | {"end": min(r["end"], end)})
        for a, b in zip(merged, merged[1:], strict=False):  # a row covers its own lines up to the next one
            a["end"] = max(a["start"], min(a["end"], b["start"] - 1))
        return merged

    # ---- pages ----
    def _filled(self, s: str) -> str:
        """Visible text with its gaps named."""
        gaps = [next(g for g in m if g is not None) for m in _GAP.findall(s) if any(m)]
        fixed = re.sub(r"\s+", " ", _TAGGED.sub("", _GAP.sub("", s))).strip()
        self.seen_gap |= bool(gaps)
        out = f"the text {_code(fixed)}" if re.search(r"\w", fixed) else ""
        filled = f"the value of {_join([_code(re.split(r'[|]', g)[0], 40) for g in gaps[:3]])}, filled in when the page is made" if gaps else ""
        return " and ".join(x for x in (out, filled) if x)

    def _html(self, n: Node, depth: int, parent: str, inside: bool) -> tuple[list[Node], int, str]:
        if n.type == "text":
            if inside and (said := self._filled(self.text(n))):
                self.add(n, f"{said[0].upper()}{said[1:]}.", depth)
            return [], depth, parent
        if n.type == "comment":
            if inside:
                self.add(n, "A note for people reading the source. It is not shown on the page.", depth)
            return [], depth, parent
        if n.type == "doctype":
            if inside:
                self.add(n, "Tells the browser that this is a modern web page.", depth)
            return [], depth, parent
        if n.type not in ("element", "script_element", "style_element"):
            return (n.children if n.type in ("ERROR", "document") else []), depth, parent
        tag = next((c for c in n.children if c.type in ("start_tag", "self_closing_tag")), None)
        written = self.text(next((c for c in tag.children if c.type == "tag_name"), None)) if tag is not None else ""
        name = written.lower()
        attrs = {}
        for a in tag.named_children[:40] if tag is not None else []:
            if a.type == "attribute" and a.named_children:
                attrs[self.text(a.named_children[0]).lower()] = self.text(a.named_children[-1]).strip("\"'") if a.named_child_count > 1 else ""
        body = [c for c in n.children if c.type in ("element", "script_element", "style_element", "text", "comment", "ERROR")]
        shown = [c for c in body if c.type != "text" or self.text(c).strip()]
        only = self._filled(self.text(shown[0])) if len(shown) == 1 and shown[0].type == "text" else ""
        if inside and tag is not None:
            self._warn(tag, name, attrs)
            self.add(n, self._element(name, attrs, only, written), depth, end=tag.end_point[0] + 1 if shown and not only else None)
        return ([] if only else body), depth + 1, name

    def _edge(self, line: int, text: str) -> None:
        if len(self.edges) < 8 and all(e["text"] != text for e in self.edges):
            self.edges.append({"line": line, "text": text})

    def _warn(self, tag: Node, name: str, a: dict[str, str]) -> None:
        line = tag.start_point[0] + 1
        if name == "img" and "alt" not in a and not any(k.endswith("alt") for k in a):
            self._edge(line, "This picture has no description (`alt`), so people who cannot see it do not learn what it shows.")
        if self.expert and name == "form" and not any(k.endswith("method") for k in a):
            self._edge(line, "Without `method`, the form sends a GET request and puts every value into the address.")
        if self.expert and name == "script" and a.get("src") and not {"defer", "async"} & set(a) and a.get("type") != "module":
            self._edge(line, "Reading of the page stops until this program has been loaded and run; `defer` avoids that.")
        if self.expert and a.get("target") == "_blank":
            self._edge(line, "Opens a new tab. Older browsers give the new page access to this one unless `rel=\"noopener\"` is set.")

    def _element(self, name: str, a: dict[str, str], only: str, written: str = "") -> str:
        what = f"The component {_code(written)}, defined elsewhere" if written[:1].isupper() else TAGS.get(name) or (f"A custom part called {_code(name)}, defined elsewhere" if "-" in name else f"A {_code('<' + name + '>')} part")
        more = []
        if name == "a" and "href" in a:
            what = f"A link to {_code(a['href'])}"
        elif name == "img":
            what = f"A picture, loaded from {_code(a.get('src', ''))}" if a.get("src") else what
            more += [f"described as {_code(a['alt'])} for people who cannot see it"] if a.get("alt") else []
        elif name == "link":
            what = f"Loads the style rules in {_code(a.get('href', ''))}" if "stylesheet" in a.get("rel", "") else f"Connects the page to {_code(a.get('href', ''))} as its {_code(a.get('rel', 'related file'))}"
        elif name == "script" and a.get("src"):
            what = f"Loads and runs the program {_code(a['src'])}"
        elif name == "meta":
            key = a.get("name") or a.get("property") or a.get("http-equiv")
            what = f"States that the text of the page is stored as {_code(a['charset'])}" if a.get("charset") else f"A fact about the page: {_code(key)} is {_code(a.get('content', ''))}" if key else what
        elif name == "form":
            verb = "as a POST request, so the values are not part of the address" if a.get("method", "").lower() == "post" else "" if "method" in a and not a["method"].isalpha() else "as a GET request, so the values become part of the address"
            what = f"A form. Sending it goes to {_code(a['action'])}" + (f" {verb}" if verb else "") if a.get("action") else what
        elif name == "input":
            kind = a.get("type", "text").lower()
            what = "A button that sends the form" if kind == "submit" else f"A field for {INPUTS[kind]}" if kind in INPUTS else what
            more += [f"sent under the name {_code(a['name'])}"] if a.get("name") else []
            more += ["it must be filled in"] if "required" in a else []
        elif name == "label" and a.get("for"):
            what = f"The name of the field {_code(a['for'])}"
        for key, value in a.items():  # page languages that are written as attributes: Thymeleaf, Vue, Angular
            if key in ("th:text", "th:utext", "v-text", "v-html", "[innerhtml]"):
                more.insert(0, f"its text is replaced by the value of {_code(value)} when the page is made")
            elif key in ("th:if", "v-if", "v-show", "*ngif", "th:unless", "v-else-if"):
                more.insert(0, f"shown only {'if not' if key.endswith('unless') else 'if'} {_code(value)}")
            elif key in ("th:each", "v-for", "*ngfor"):
                more.insert(0, f"repeated once for each: {_code(value)}")
            elif re.match(r"^(@|v-on:|on:)\w+|^\(\w+\)$", key):
                event, _, rest = key.strip("@()").removeprefix("v-on:").removeprefix("on:").partition("." if key[0] in "@v" else "|")
                more.append(f"on {_code(event)} it runs {_code(value.strip('{}'))}" + (f", with {_join([_code(x) for x in re.split(r'[.|]', rest)[:3]])}" if rest else ""))
            elif key.startswith(("v-model", "bind:")) and value:
                more.append(f"what a person enters and the value {_code(value.strip('{}'))} are kept the same")
            elif key.startswith(("#", "v-slot")):
                more.append(f"fills the place {_code(re.split(r'[#:]', key, maxsplit=1)[-1] if key != 'v-slot' else 'default')} of the component around it")
            elif re.match(r"^(:|v-bind:)[\w-]+", key):
                more.append(f"{_code(key.partition(':')[2])} is the value of {_code(value)}")
            elif key.startswith("use:"):
                more.append(f"handed to {_code(key[4:])} when it appears on the page")
            elif value[:1] == "{" and value[-1:] == "}" and not key.startswith("on") and key not in ("id", "class"):
                more.append(f"{_code(key)} is the value of {_code(value[1:-1])}")
        if a.get("id"):
            more.append(f"known as {_code(a['id'])}, so links, styles and scripts can find it")
        if a.get("class"):
            more.append(f"styled by {_code(a['class'], 50)}")
        events = [k for k in a if k.startswith("on") and len(k) > 3]
        if events:
            more.append(f"runs code on {_join([_code(k[2:]) for k in events[:3]])}")
        return what + ("" if not only else f", showing {only}") + (f"; {'; '.join(more[:3])}" if more else "") + "."

    def _template_lines(self, start: int, end: int) -> None:
        """Lines that belong to the template language: loops, conditions, inclusions."""
        lines = self.src.decode("utf-8", "replace").splitlines()[start - 1:end]
        if start == 1 and lines and lines[0].strip() == "---" and "---" in (x.strip() for x in lines[1:60]):
            stop = next(i for i, x in enumerate(lines[1:60], 2) if x.strip() == "---")
            self.rows = [r for r in self.rows if r["start"] > stop]
            self.rows.append({"start": 1, "end": stop, "text": "Settings for this page, between the two lines of dashes. They are read by the tool that builds the page and are not shown.", "depth": 0})
        for at, line in enumerate(lines, start):
            if len(line) > 2000 or len(self.rows) >= MAX_ROWS:
                continue
            if re.search(r"\|\s*(safe|raw|html_safe)\b|\{!!|<%-(?!-)|\.html_safe\b|\{\{\{", line):
                self._edge(at, "This value is inserted as page code, without being made harmless first. If it comes from users, it can contain a script.")
            for m in list(_SVELTE.finditer(line))[:3]:
                if said := _svelte(m[1], m[2].strip()):
                    self.rows.append({"start": at, "end": at, "text": said, "depth": 0})
            for m in list(_TAGGED.finditer(_GAP.sub("", line)))[:3]:
                word, rest = (m[1], m[2]) if m[1] else (m[4], (m[5] or "").strip("()")) if m[4] else ((m[3] or "").split(" ", 1) + [""])[:2]
                if said := _tag(word.lower(), rest.strip(), (m[3] or "").strip(), closed=re.search(r"\bend\w*\b", line[m.end():]) is not None):
                    self.rows.append({"start": at, "end": at, "text": said, "depth": 0})

    # ---- styles ----
    def _css(self, n: Node, depth: int, parent: str, inside: bool) -> tuple[list[Node], int, str]:
        if n.type in ("rule_set", "media_statement", "keyframes_statement", "supports_statement", "at_rule"):
            block = next((c for c in n.children if c.type in ("block", "keyframe_block_list")), None)
            head = self.src[n.start_byte: block.start_byte].decode("utf-8", "replace").strip() if block is not None else self.text(n)
            if inside:
                if n.type == "rule_set":
                    said = f"These rules apply to {_selectors(head)}." + (f" Weight against other rules (ids, classes, tags): {_weight(head)}." if self.expert else "")
                elif n.type == "media_statement":
                    said = f"The rules inside apply only {_media(head)}."
                elif n.type == "keyframes_statement":
                    said = f"An animation called {_code(head.split()[-1])}, given as steps from start to end."
                else:
                    said = f"A special instruction for the browser: {_code(head)}."
                self.add(n, said, depth, end=block.start_point[0] + 1 if block is not None else None)
            return (block.children if block is not None else []), depth + 1, head
        if n.type == "declaration" and inside:
            self.add(n, _declaration(self.text(n)), depth)
        elif n.type == "import_statement" and inside:
            self.add(n, f"Also loads the style rules from {_code(self.text(n)[7:].strip(' ;'))}.", depth)
        elif n.type in ("comment", "js_comment") and inside:
            self.add(n, "A note for people. The browser ignores it.", depth)
        return (n.children if n.type in ("ERROR", "stylesheet", "block", "keyframe_block") else []), depth, parent

    # ---- settings ----
    def _setting(self, n: Node, depth: int, parent: str, inside: bool) -> tuple[list[Node], int, str]:
        t = n.type
        if t == "comment":
            if inside:
                self.add(n, "A note for people. The program that reads this file ignores it.", depth)
            return [], depth, parent
        if t in ("table", "table_array_element"):
            head = next((self.text(c) for c in n.named_children if c.type in ("dotted_key", "bare_key", "quoted_key")), "")
            if inside:
                self.add(n, f"A group of settings called {_code(head)}." if t == "table" else f"One entry in the list {_code(head)}.", depth, end=n.start_point[0] + 1)
            return [c for c in n.named_children if c.type == "pair"], depth + 1, head
        if t in ("pair", "block_mapping_pair", "flow_pair") and n.named_children:
            key = self.text(n.named_children[0], 200).strip("\"' ")
            value = n.named_children[-1] if n.named_child_count > 1 else None
            inner = _core(value)
            if inner is None or inner.type in ("object", "array", "block_mapping", "block_sequence", "flow_mapping", "flow_sequence", "inline_table"):
                listed = inner is not None and ("array" in inner.type or "sequence" in inner.type)
                items = [c for c in inner.named_children if c.type != "comment"] if inner is not None else []
                plain = [self.text(c, 80).lstrip("- ") for c in items] if listed and all(_plain(c) for c in items) else []
                if inside:
                    said = f"The setting {_code(key)} is left empty." if inner is None else f"{_code(key)} is a list {'with one entry' if len(items) == 1 else f'of {len(items)}'}: {_join([_code(p, 40) for p in plain[:6]])}{' and more' if len(plain) > 6 else ''}." if plain else \
                        f"{_code(key)} is a list with {len(items)} entr{'y' if len(items) == 1 else 'ies'}." if listed else f"A group of settings called {_code(key)}, with {len(items)} inside."
                    self.add(n, said, depth, end=None if plain or inner is None else n.start_point[0] + 1)
                return ([] if plain or inner is None else [inner]), depth + 1, key
            if inside:
                self.add(n, f"The setting {_code(key)} is {_value(self.text(value))}.", depth)
            return [], depth, parent
        if t == "block_sequence_item" and inside and (inner := _core(n.named_children[0] if n.named_children else None)) is not None:
            if _plain(inner):
                self.add(n, f"One entry of the list: {_value(self.text(inner))}.", depth)
                return [], depth, parent
            self.add(n, f"One entry of the list{' ' + _code(parent) if parent else ''}, described by the settings that follow.", depth, end=n.start_point[0] + 1)
            return [inner], depth + 1, parent
        if t in ("string", "number", "true", "false", "null") and self.language == "json":
            if inside:
                self.add(n, f"The value {_value(self.text(n))}.", depth)
            return [], depth, parent
        return n.children, depth, parent

    # ---- prose ----
    def _markdown(self, n: Node, depth: int, parent: str, inside: bool) -> tuple[list[Node], int, str]:
        t, raw = n.type, self.text(n, 400).strip()
        if t in ("section", "document"):
            return n.children, depth, parent
        said = ""
        if t in ("atx_heading", "setext_heading"):
            said = f"A heading: {_code(raw.lstrip('# ').splitlines()[0], 80)}."
        elif t == "paragraph":
            said = f"A paragraph of text that begins {_code(raw, 70)}."
        elif t == "list":
            items = [c for c in n.named_children if c.type == "list_item"]
            said = f"A list with {len(items)} point{'s' if len(items) != 1 else ''}, starting with {_code(self.text(items[0], 200).strip(' -*+').splitlines()[0], 60)}." if items else ""
        elif t == "fenced_code_block":
            lang = re.match(r"^[`~]{3,}[ \t]*(\w+)", raw)
            said = f"An example shown as {lang[1] + ' ' if lang else ''}code. It is only displayed, not run."
        elif t == "pipe_table":
            said = "A table."
        elif t == "block_quote":
            said = "A quoted or highlighted passage."
        elif t == "html_block":
            said = "A piece of page markup inside the text."
        elif t == "thematic_break":
            said = "A dividing line."
        elif t in ("minus_metadata", "plus_metadata"):
            said = "Settings for this page, read by the tool that builds it."
        if said and inside:
            self.add(n, said, depth)
        return [], depth, parent


def _tag(word: str, rest: str, whole: str, closed: bool = False) -> str:
    """A line of a template language."""
    rest = rest.rstrip("{:").strip()
    if word in ("for", "foreach", "each", "tablerow", "forelse"):
        return f"Repeats the part up to the matching end once for each item: {_code(rest)}."
    if m := re.search(r"^([\w.@$]+?)(?:\.each\b|\.forEach\b)", whole):
        return f"Repeats the part below once for each item of {_code(m[1])}."
    if word in ("if", "unless", "elif", "elsif", "elseif", "when", "case"):
        return f"Shows {'a part of this line' if closed else 'the part below'}{', except when' if word == 'unless' else ' only if'} {_code(rest.strip('( )') or whole)} holds."
    if word == "else":
        return "Otherwise shows this part."
    if word in ("extends", "layout"):
        return f"This page fills in the gaps of the shared page {_code(rest)}."
    if word in ("block", "section", "content"):
        return f"The part called {_code(rest)}, which goes into the matching place of the shared page."
    if word in ("include", "include_relative", "render", "partial"):
        return f"Puts the page part {_code(rest)} here."
    if word in ("assign", "set", "capture"):
        return f"Remembers a value for later in this page: {_code(rest)}."
    if word in ("import", "from"):
        return f"Makes helpers from another template available: {_code(rest)}."
    return ""


def _core(n: Node | None) -> Node | None:
    """The value under YAML's wrapper nodes."""
    for _ in range(4):
        if n is None or n.type not in ("block_node", "flow_node", "plain_scalar") or not n.named_children:
            break
        n = n.named_children[-1]
    return n


def _plain(n: Node | None) -> bool:
    n = _core(n.named_children[0] if n is not None and n.type == "block_sequence_item" and n.named_children else n)
    return n is not None and not n.type.endswith(("mapping", "sequence", "array", "object", "table"))


def _value(raw: str) -> str:
    v = raw.strip().rstrip(",")
    if v[:1] in ("|", ">") and "\n" in v:
        return f"a text of {len(v.splitlines()) - 1} lines"
    if v.lower() in ("true", "yes", "on"):
        return f"switched on ({_code(v)})"
    if v.lower() in ("false", "no", "off"):
        return f"switched off ({_code(v)})"
    if v.lower() in ("null", "~", ""):
        return "left empty"
    return _code(v)


_SVELTE = re.compile(r"\{([#:/@](?:if|else if|else|each|await|then|catch|key|snippet|render|html|const))\b([^{}]{0,300})\}")


def _svelte(word: str, rest: str) -> str:
    """What a block of a Svelte template does."""
    if word == "#each" and (m := re.match(r"(.+?)\s+as\s+([^()]+?)(?:\s*\((.+)\))?$", rest)):
        return f"What follows is repeated once for each entry of {_code(m[1])}, called {_code(m[2])}." + (f" Each one is told apart by {_code(m[3])}." if m[3] else "")
    said = {"#if": "What follows is shown only if {}.", ":else if": "Otherwise, if {}, this is shown.", ":else": "Shown in all other cases, or when there are no entries.", "#await": "Waits for {}. Until then this is shown.",
            ":then": "Shown when the result is there, called {}.", ":catch": "Shown when waiting failed; the error is called {}.", "#key": "What follows is made anew whenever {} changes.",
            "#snippet": "A piece of the page that can be shown in several places: {}.", "@render": "Shows the piece {} here.", "@const": "Works out {} for this part of the page.",
            "@html": "Inserts {} as page code, without making it harmless first."}.get(word, "")
    return said.format(_code(rest)) if rest or "{}" not in said else said.partition(",")[0].rstrip(".") + "."


def _selectors(head: str) -> str:
    parts = [p.strip() for p in re.split(r",(?![^(]*\))", head) if p.strip()]
    return _join([_selector(p) for p in parts[:3]]) + (f" and {len(parts) - 3} more" if len(parts) > 3 else "")


def _selector(sel: str) -> str:
    steps = [s for s in re.split(r"\s*[>~+\s]\s*(?![^(\[]*[)\]])", sel) if s]
    if not steps or not re.fullmatch(r"[\w.#:\-*&%]+", steps[-1]):
        return _code(sel)
    last = steps[-1]
    states = [STATES[s] for s in re.findall(r"::?([\w-]+)", last) if s in STATES]
    if unknown := [s for s in re.findall(r"::?([\w-]+)", last) if s not in STATES]:
        return _code(sel) + ("" if not unknown else "")
    base = re.sub(r"::?[\w-]+", "", last)
    tag, marks = re.match(r"^([\w-]*|\*|&)", base)[0], re.findall(r"([.#])([\w-]+)", base)
    what = "every part" if tag == "*" else "the part around these rules" if tag == "&" else f"every {_code('<' + tag + '>')}" if tag else "everything" if marks and marks[0][0] == "." else "the part" if marks else "it"
    if marks:
        what += " " + " and ".join(f"marked {_code('.' + n)}" if s == "." else f"with the id {_code('#' + n)}" for s, n in marks)
    where = f" inside {_code(' '.join(steps[:-1]), 40)}" if len(steps) > 1 and re.fullmatch(r"[^~+]+", sel) else ""
    if len(steps) > 1 and not where:
        return _code(sel)
    return ("the whole page" if last == ":root" else what + where) + (f", {states[0]}" if states and last != ":root" else "")


def _weight(head: str) -> str:
    """CSS specificity of the strongest selector in the list."""
    best = (0, 0, 0)
    for sel in head.split(",")[:20]:
        sel = re.sub(r":(?:is|not|where|has)\([^)]*\)", "", sel)
        ids, classes = len(re.findall(r"#[\w-]+", sel)), len(re.findall(r"\.[\w-]+|\[[^\]]*\]|(?<!:):[\w-]+", sel))
        best = max(best, (ids, classes, len(re.findall(r"(?:^|[\s>+~])[a-zA-Z][\w-]*|::[\w-]+", sel))))
    return "-".join(map(str, best))


def _media(head: str) -> str:
    cond = head[6:].strip()
    said = {"print": "when the page is printed", "(prefers-color-scheme: dark)": "for people who chose dark colours", "(prefers-reduced-motion: reduce)": "for people who asked for less movement"}.get(cond)
    m = re.fullmatch(r"(?:(?:only )?screen and )?\((max|min)-width:\s*([\d.]+\w+)\)", cond)
    return said or (f"on windows {'up to' if m[1] == 'max' else 'at least'} {_code(m[2])} wide" if m else f"when this holds: {_code(cond)}")


def _declaration(raw: str) -> str:
    name, _, value = raw.partition(":")
    name, value = name.strip(), value.strip().rstrip(";").strip()
    if name.startswith(("--", "$", "@")):
        return f"Remembers {_code(value)} under the name {_code(name)}, for use in other rules."
    said = FIXED.get((name, value)) or (STYLES[name].format(_code(value)) if name in STYLES else f"{_code(name)} set to {_code(value)}")
    return f"{said[0].upper()}{said[1:]}" + (f" (`{name}`)." if f"`{name}`" not in said else ".")


def simple(language: str, rows: list[dict], names: str) -> str:
    """The short version: what the selected part contains."""
    first = lambda s: re.split(r"(?<=\.)\s+(?=[A-Z`])", s)[0]  # noqa: E731
    kept = [r for r in rows if not r["text"].startswith("A note for people")] or rows
    top = min((r["depth"] for r in kept), default=0)
    tops = [r["text"] if len(kept) == 1 else first(r["text"]) for r in kept if r["depth"] == top]
    if len(kept) == 1:
        return tops[0]
    if len(tops) == 1:
        inner = [first(r["text"]) for r in kept if r["depth"] == top + 1]
        if not inner:
            return tops[0]
        lead = {"html": "Inside it", "css": "Together they give", "scss": "Together they give"}.get(language, "Inside it")
        listed = [t[0].lower() + t[1:].rstrip(".") if t[0] != "`" else t.rstrip(".") for t in inner[:4]]
        return f"{tops[0]} {lead}: {'; '.join(listed)}{f'; and {len(inner) - 4} more' if len(inner) > 4 else ''}."
    listed = [t[0].lower() + t[1:].rstrip(".") if t[0] != "`" else t.rstrip(".") for t in tops[:4]]
    return f"{names} with {len(tops)} parts, in this order: {'; '.join(listed)}{f'; and {len(tops) - 4} more' if len(tops) > 4 else ''}."
