"""Words that programmers use without noticing, in everyday words. A story explains the ones that occur in it."""

from __future__ import annotations

import re

# word -> (other forms, meaning). Only words that a person outside the trade would stumble over.
_WORDS: dict[str, tuple[str, str]] = {
    "API": ("APIs", "The agreed way for one program to ask another one for something."),
    "argument": ("arguments", "A value that is handed to a function when it is used."),
    "array": ("arrays", "A list of values in a fixed order."),
    "asynchronous": ("async asynchronously", "Work that is started now and finished later, so that other work can go on in between."),
    "attribute": ("attributes", "A piece of information that belongs to an object, such as the price of a book."),
    "authentication": ("authenticate authenticated authenticates", "Finding out who someone is, usually with a password."),
    "authorization": ("authorize authorized", "Deciding what someone is allowed to do."),
    "blueprint": ("blueprints", "A plan from which something is made; in Flask, a group of pages that belong together."),
    "boolean": ("booleans bool", "A value that is either true or false."),
    "buffer": ("buffers buffered", "A place where data waits until it can be used."),
    "byte": ("bytes", "The smallest piece of stored data; a letter takes one or a few of them."),
    "cache": ("caches cached caching", "Keeping a result so that it need not be worked out again."),
    "callback": ("callbacks", "A piece of code that is handed over so that it can be run later."),
    "class": ("classes", "A description of one kind of thing: what it knows and what it can do."),
    "command": ("commands", "An instruction that is typed into a terminal."),
    "commit": ("commits committed", "Making changes to stored data final."),
    "compiler": ("compile compiled compiles", "A program that turns source code into something the computer can run."),
    "component": ("components", "A part of a page that can be used again, such as a button."),
    "config": ("configuration configured configure", "Settings that change how a program behaves without changing its code."),
    "constructor": ("constructors", "The steps that run when a new object is made."),
    "context": ("contexts", "What a program needs to know about the situation it is in, for example which request it is answering."),
    "cookie": ("cookies", "A small note that a website leaves in the browser, to recognise it next time."),
    "database": ("databases", "The place where a program keeps its data, so that it is still there tomorrow."),
    "decorator": ("decorators decorated", "A label above a function that gives it an extra ability."),
    "default": ("defaults", "What is used when nobody chose something else."),
    "dependency": ("dependencies", "Something that is needed for this to work."),
    "dictionary": ("dictionaries dict", "A collection in which each value is found by its name."),
    "directory": ("directories", "A folder."),
    "encode": ("encoded encoding decode decoded", "Writing data in another form, for example so that it can be sent."),
    "endpoint": ("endpoints", "An address at which a program answers."),
    "entity": ("entities", "One kind of thing that is stored, such as a customer."),
    "exception": ("exceptions", "A report that something went wrong. It stops the work until some other code deals with it."),
    "field": ("fields", "One piece of information in a record or a form."),
    "flag": ("flags", "A switch that is either on or off."),
    "framework": ("frameworks", "Ready-made code that gives a program its basic structure and calls the parts you write."),
    "function": ("functions", "A named set of instructions that can be run whenever it is needed."),
    "handler": ("handlers", "The code that is responsible for one kind of event or request."),
    "hash": ("hashes hashed", "A short fingerprint of some data. The data cannot be worked out from it."),
    "header": ("headers", "Extra information that is sent along with a message, like the envelope of a letter."),
    "HTTP": ("HTTPS", "The language that browsers and websites use to talk to each other."),
    "index": ("indexes indices", "A position in a list, or a sorted overview that makes searching fast."),
    "instance": ("instances", "One particular object, made from a description."),
    "interface": ("interfaces", "The agreed outside of something: what can be asked of it."),
    "iterator": ("iterators iterate iterates", "Something that hands out its items one after another."),
    "JSON": ("", "A common way to write data as text, with names and values."),
    "library": ("libraries", "Code that other programs can use."),
    "log": ("logs logged logging logger", "Notes that a program writes about what it is doing."),
    "match": ("matches", "A place that fits what was looked for."),
    "metadata": ("", "Information about other information, such as the date of a file."),
    "method": ("methods", "A function that belongs to an object."),
    "middleware": ("middlewares", "Code that every request passes through on its way."),
    "module": ("modules", "A file or folder of code that belongs together."),
    "namespace": ("namespaces", "A group of names, so that the same name can be used twice in different groups."),
    "null": ("none nil undefined", "The sign for “nothing here”."),
    "object": ("objects", "A thing inside the program that has its own information and abilities."),
    "ORM": ("", "Code that lets a program use its database without writing the database language."),
    "parameter": ("parameters params", "A piece of information that a function needs to do its work."),
    "parse": ("parses parsed parser parsing", "Reading a text and working out its structure."),
    "payload": ("payloads", "The actual content of a message."),
    "pointer": ("pointers", "The place in memory where a value is kept, instead of the value."),
    "prefix": ("prefixes", "The beginning of a name or an address."),
    "proxy": ("proxies", "Something that passes requests on for someone else."),
    "query": ("queries", "A question to the database."),
    "queue": ("queues queued", "A waiting line for work."),
    "record": ("records", "One entry in the stored data, such as one customer."),
    "redirect": ("redirects redirected", "Sending a visitor on to another page."),
    "regex": ("regexes", "A compact description of what a text looks like, used for searching."),
    "render": ("renders rendered rendering", "Turning data into something that can be seen, such as a page."),
    "repository": ("repositories", "The part of a program that fetches and stores one kind of data. Also: the folder with all code of a project."),
    "request": ("requests", "A message to a program that asks for something, for example when a page is opened."),
    "response": ("responses", "The answer to a request."),
    "route": ("routes router routing", "The rule that says which code answers which address."),
    "runtime": ("", "The time while a program is running."),
    "schema": ("schemas", "A description of the form that data must have."),
    "serialize": ("serialized serializes serializer serialise serialised", "Turning data into text or bytes so that it can be stored or sent."),
    "server": ("servers", "The computer or program that answers requests."),
    "session": ("sessions", "One connected piece of work, such as a visit to a website or a conversation with the database."),
    "SQL": ("", "The language in which questions to databases are written."),
    "stack": ("stacks", "A pile: what was put on last is taken off first."),
    "stream": ("streams streaming", "Data that arrives or leaves bit by bit instead of all at once."),
    "string": ("strings", "A piece of text."),
    "struct": ("structs", "A group of values that belong together under one name."),
    "subclass": ("subclasses", "A more special version of a class. It has everything the class has, and can change it."),
    "template": ("templates", "A page or text with gaps that are filled in later."),
    "terminal": ("", "The window in which commands are typed."),
    "thread": ("threads", "One of several lines of work that go on at the same time."),
    "token": ("tokens", "A piece of text that proves something, like a ticket. When text is read: one word or sign of it."),
    "transaction": ("transactions", "Several changes that are kept together: either all of them happen, or none."),
    "tuple": ("tuples", "A few values in a fixed order."),
    "UI": ("", "The part of a program that people see and touch."),
    "URL": ("URLs URI URIs", "The address of a page."),
    "validate": ("validates validated validation validator", "Checking that data has the right form."),
    "variable": ("variables", "A name for a value that the program remembers."),
    "view": ("views", "The code that decides what is shown for one address, or the page itself."),
    "WSGI": ("ASGI", "The agreed way in which web servers and Python programs work together."),
    "wrapper": ("wraps wrapped wrap", "Code around other code that makes it easier or safer to use."),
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
