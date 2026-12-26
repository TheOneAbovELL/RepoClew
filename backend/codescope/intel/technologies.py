"""General knowledge about widely used technologies, in plain words, and how each one is recognised.

Nothing here is read from a repository. An entry is shown only when the files of a repository prove that it is used, and a
technology that has no entry is named as unknown instead of being explained from its name.

``keys`` holds the names of packages and imports by ecosystem (py, js, jvm, go, rs, rb, php, net, dart), ``images`` the names of
container images, and ``files`` a pattern for files that only this tool reads. ``terms`` is written as "Term: explanation | Term: explanation".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property, lru_cache

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")


@dataclass(frozen=True)
class Technology:
    id: str
    name: str
    kind: str  # language | framework | library | database | service | tool | platform
    group: str  # what it does in a system: server, interface, orm, database, cache, queue, test, build, ...
    plain: str  # what it is, for someone who has never programmed
    exact: str  # what it is, for someone who programs
    why: str
    without: str
    terms: str
    limits: str  # what it does and does not guarantee
    fails: str  # how it usually goes wrong
    analogy: str = ""
    keys: str = ""
    images: str = ""
    files: str = ""

    @cached_property
    def names(self) -> list[tuple[str, str]]:
        """(ecosystem, package name) in lower case."""
        return [(eco, name) for part in self.keys.split() for eco, _, rest in [part.partition(":")] for name in rest.split(",") if name]

    @cached_property
    def concepts(self) -> list[tuple[str, str]]:
        return [(a.strip(), b.strip()) for x in self.terms.split(" | ") for a, _, b in [x.partition(": ")] if b]


def _t(*args: str, **more: str) -> Technology:
    return Technology(*args, **more)


_LANGUAGES = [
    _t("python", "Python", "language", "language", "A programming language that reads almost like English. People use it for websites, data work and small helper programs.",
       "A dynamically typed, interpreted language with optional type hints and a large standard library.",
       "Programs are short and quick to write, and there are ready-made libraries for nearly everything.",
       "The same program would be written in another language, usually with more lines and other libraries.",
       "Module: one file of Python code that other files can use. | Indentation: spaces at the start of a line show what belongs together, so they are part of the program. | Type hint: a note that says which kind of value is expected. Python itself does not check it.",
       "Type hints are not enforced when the program runs. In the usual build one thread runs Python code at a time, so threads help with waiting and not with calculating.",
       "Mistakes in types show only when the line runs. A default value such as an empty list is shared between calls."),
    _t("javascript", "JavaScript", "language", "language", "The programming language that every web browser understands. It makes pages react to clicks and typing, and it also runs on servers.",
       "A dynamically typed language with first-class functions and an event loop, run by browsers and by Node.js.",
       "It is the only general language that browsers run without extra steps, and the same language can be used on the server.",
       "A web page could still show text and links, but it could hardly react without loading a new page.",
       "Event: something that happens, such as a click, to which code can react. | Promise: a stand-in for a result that arrives later. | Node.js: a program that runs JavaScript outside a browser.",
       "One thread runs all code of a page or process, so a long calculation stops everything else. Types are converted silently.",
       "A rejected promise that nobody handles, and work that changes shared state between two awaits."),
    _t("typescript", "TypeScript", "language", "language", "JavaScript with notes about which kind of value goes where. A tool reads the notes and points out mistakes before the program runs.",
       "A statically checked superset of JavaScript that is compiled, or stripped, to plain JavaScript.",
       "Many mistakes are found while writing, and editors can suggest what fits.",
       "The code would be plain JavaScript, and wrong kinds of values would show only while someone uses the program.",
       "Type: the kind of a value, such as a number or a text. | Interface: a description of the parts an object must have. | Compiler: the tool that checks the notes and removes them.",
       "Types are gone when the program runs, so data from outside is not checked by them. The type system is deliberately not fully sound.",
       "Answers of a server that are declared as a type but never checked, and any, which switches checking off for everything it touches.", keys="js:typescript", files=r"(^|/)tsconfig(\.\w+)?\.json$"),
    _t("java", "Java", "language", "language", "A programming language that large organisations have used for decades, above all for programs that run on servers.",
       "A statically typed, class-based language compiled to bytecode for the Java virtual machine.",
       "Strict rules, stable behaviour over many years and mature tools suit big programs that many people work on.",
       "Teams would choose a similar language, often Kotlin or C#, for the same kind of server program.",
       "Class: a blueprint for objects, and the unit in which Java code is written. | Virtual machine: the program that runs compiled Java on any computer. | Annotation: a mark that starts with @ and tells a framework what to do with the code below it.",
       "Memory is managed by a garbage collector, so pauses depend on its settings. Generic types are erased when compiled.",
       "A null value where an object was expected, and shared objects that several threads change without a lock."),
    _t("go", "Go", "language", "language", "A small programming language made at Google for programs on servers and in the command line.",
       "A statically typed, compiled language with garbage collection, structural interfaces and goroutines.",
       "It compiles to one file that runs without anything else, and it makes doing many things at once simple.",
       "The same services would often be written in Java, Rust or Python, with more to install.",
       "Goroutine: a function that runs beside others and costs very little. | Channel: a pipe through which goroutines hand each other values. | Package: a folder of Go files that belong together.",
       "Errors are ordinary return values: the compiler does not insist that they are handled. Maps are not safe for writing from several goroutines.",
       "A goroutine that waits for ever, an ignored error, and a data race on a map."),
    _t("php", "PHP", "language", "language", "A programming language made for websites. The server runs it for each visit and sends the finished page to the browser.",
       "A dynamically typed language with gradual typing, traditionally run once for every request.",
       "It is available at nearly every web host, and every request starts clean, which keeps programs simple.",
       "The pages would be produced by another server language, such as Python, Ruby or JavaScript.",
       "Request: one visit to an address, for which the program runs once. | Namespace: a prefix that keeps equal names apart. | Autoloading: files are loaded when a class in them is first used.",
       "Nothing stays in memory between requests in the usual set-up, so shared state has to live in a database or cache.",
       "Values compared with == that convert types, and output that is not escaped before it reaches a page."),
    _t("ruby", "Ruby", "language", "language", "A programming language that aims to be pleasant to read. It became known through websites built with Ruby on Rails.",
       "A dynamically typed, object-oriented language with blocks and open classes.",
       "Code stays short, and Rails gives a complete way to build websites.",
       "The same site would usually be built with Python, PHP or JavaScript.",
       "Gem: a packaged library. | Block: a piece of code handed to a method. | Symbol: a fixed name written with a colon, used as a key.",
       "Classes can be changed by any code at run time, so what a method does cannot always be seen where it is called.",
       "A nil value on which a method is called, and names that are created while the program runs and cannot be searched for."),
    _t("csharp", "C#", "language", "language", "A programming language from Microsoft for programs on servers, desktops and in games.",
       "A statically typed, object-oriented language that runs on .NET.",
       "It has strong tools, fast programs and one platform for web, desktop and mobile.",
       "Java or Kotlin are the closest replacements for the same kind of work.",
       "Namespace: a prefix that groups classes. | Attribute: a mark in square brackets that tells a framework something about the code below. | LINQ: a way to filter and sort collections with one expression.",
       "Nullable reference types are warnings and not a guarantee while the program runs.",
       "Blocking on asynchronous work, which can stop a program completely, and a query that runs again each time it is read."),
    _t("c", "C", "language", "language", "An old and very fast programming language that works close to the machine. Operating systems are written in it.",
       "A statically typed, compiled language with manual memory management.",
       "Nothing stands between the program and the hardware, and nearly every system can use code written in C.",
       "Another compiled language, such as C++ or Rust, would take its place.",
       "Pointer: a value that says where in memory something is. | Header file: a list of what a C file offers to others. | Compiler: turns the text into instructions for the processor.",
       "The language does not check bounds or lifetimes. Undefined behaviour gives the compiler freedom to do anything.",
       "Reading or writing past the end of memory, using memory after it was given back, and overflowing numbers."),
    _t("cpp", "C++", "language", "language", "A fast programming language used for games, browsers and other programs where speed matters.",
       "A statically typed, compiled, multi-paradigm language with deterministic destruction and templates.",
       "It offers high-level building blocks without giving up control over speed and memory.",
       "C or Rust would be the usual choice for the same work.",
       "Class: a blueprint that groups data with functions. | Template: code written once for many types. | RAII: an object gives back what it holds when it goes out of scope.",
       "Memory safety rests on discipline: the compiler does not prove it.",
       "References to things that are gone, and data races, both without an error message at the place where they happen."),
    _t("rust", "Rust", "language", "language", "A fast programming language whose compiler refuses many programs that could crash or damage memory.",
       "A statically typed, compiled language with ownership and borrowing, without a garbage collector.",
       "Programs are as fast as in C, and whole kinds of mistakes are found before the program runs.",
       "C or C++ would be used, with more care needed for memory.",
       "Ownership: every value has exactly one owner, and it is removed when the owner is done. | Trait: a set of abilities a type can have. | Crate: a package of Rust code.",
       "Memory safety and freedom from data races hold for safe code. Blocks marked unsafe are exempt, and deadlocks and leaks stay possible.",
       "unwrap on a missing value, which ends the thread, and a lock held across an await."),
    _t("kotlin", "Kotlin", "language", "language", "A modern programming language used for Android apps and servers. It works together with Java.",
       "A statically typed language with null safety and coroutines, compiled mostly for the Java virtual machine.",
       "It needs less text than Java, can use every Java library, and makes missing values visible.",
       "The program would be written in Java.",
       "Null safety: the type says whether a value may be missing. | Coroutine: work that can pause and continue without blocking. | Data class: a class that only holds values.",
       "Values that come from Java are not checked for null by the compiler.",
       "Cancelled coroutines whose cancellation is swallowed, and !! on a missing value."),
    _t("swift", "Swift", "language", "language", "The programming language that Apple makes for apps on its devices.",
       "A statically typed, compiled language with value types, optionals and reference counting.",
       "It is the main language for iPhone and Mac apps and catches many mistakes early.",
       "Apps for Apple devices would be written in the older Objective-C or with a cross-platform tool.",
       "Optional: a value that may be missing, which has to be checked. | Protocol: a list of abilities that a type promises. | Struct: a type whose values are copied.",
       "Memory is freed by counting references, so objects that point at each other are never freed.",
       "Reference cycles in closures, and ! on a missing value, which ends the app."),
    _t("dart", "Dart", "language", "language", "A programming language from Google, used mainly to build apps with Flutter.",
       "A statically typed language with sound null safety, compiled to machine code or JavaScript.",
       "Changes show up in a running app within moments, and one program serves several devices.",
       "Flutter apps cannot be written in anything else.",
       "Future: a value that arrives later. | Isolate: a separate worker with its own memory. | Null safety: a type says whether a value may be missing.",
       "Isolates share no memory, so data is copied between them.",
       "Heavy work on the main isolate, which freezes the screen."),
    _t("sql", "SQL", "language", "language", "The language for asking a database questions, such as: which orders did this customer place?",
       "A declarative language for defining and querying relational data.",
       "One sentence can find, sort and add up data that would need many lines of ordinary code.",
       "Code would have to read all records and pick the right ones itself.",
       "Table: rows of the same kind, like a sheet in a spreadsheet. | Query: a question to the database. | Join: combining rows from two tables that belong together.",
       "It says what is wanted and not how. The database chooses the way, and that choice can change as data grows.",
       "Text from outside joined into a query, which lets a stranger change it, and a missing index on a large table."),
    _t("html", "HTML", "language", "language", "The language that describes what is on a web page: headings, text, pictures, forms.",
       "A markup language that a browser parses into a tree of elements.",
       "Every web page consists of it.",
       "There would be no page for a browser to show.",
       "Element: one part of a page, such as a heading or a button. | Tag: the name in angle brackets that starts or ends an element. | Form: fields a visitor can fill in and send.",
       "Browsers repair faulty markup silently, so a page can look right and still have another structure than written.",
       "Text from visitors that is put into a page without escaping, which lets it run as code."),
    _t("css", "CSS", "language", "language", "The language that says how a web page looks: colours, sizes, distances.",
       "A declarative style language with cascading rules and inheritance.",
       "Looks are kept apart from content, so one file can change every page.",
       "Pages would show in the plain look that browsers use on their own.",
       "Selector: says which parts of a page a rule is for. | Class: a name given to elements so that rules can find them. | Cascade: the order that decides which rule wins.",
       "All rules share one space unless they are scoped, so a rule can reach further than intended.",
       "Rules that override each other, and layouts that break with longer text."),
    _t("scss", "Sass", "language", "language", "A more comfortable way to write CSS, the language for the look of web pages. A tool turns it into CSS.",
       "A preprocessor language for CSS with variables, nesting and mixins; Less is a close relative.",
       "Repeated values and rules are written once.",
       "The same rules would be written as longer, plain CSS.",
       "Variable: a name for a value such as a colour. | Mixin: a group of rules that can be reused. | Nesting: rules written inside others.",
       "Everything is settled when it is built; the browser never sees Sass.",
       "Deep nesting that makes rules hard to override.", keys="js:sass,node-sass"),
    _t("r", "R", "language", "language", "A programming language for statistics and charts, common in research.",
       "A dynamically typed language with vectors and data frames at its centre.",
       "Statistical methods are often published for R first.",
       "Python with its data libraries is the usual alternative.",
       "Vector: a row of values of one kind. | Data frame: a table held in memory. | Package: a published set of functions.",
       "Most work happens in memory and on one thread.",
       "Values recycled silently when two vectors have different lengths."),
    _t("scala", "Scala", "language", "language", "A programming language that runs where Java runs, popular for processing large amounts of data.",
       "A statically typed language that joins object-oriented and functional programming on the Java virtual machine.",
       "It can express complicated data processing in little code and is the language Spark is written in.",
       "Java or Kotlin would be used.",
       "Case class: a class that only holds values. | Pattern matching: choosing what to do by the shape of a value. | Implicit: something the compiler fills in.",
       "Implicit values can make it hard to see where something comes from.",
       "Slow builds, and libraries that only fit one version of the language."),
    _t("bash", "Shell scripts", "language", "language", "Lists of commands that are typed into a terminal, saved in a file so that they can be run again.",
       "Scripts for sh, Bash or a similar shell, which combine other programs.",
       "They automate steps such as building or starting a program, and nearly every server can run them.",
       "People would type the commands by hand, or another tool would run them.",
       "Pipe: gives the output of one program to the next. | Exit code: a number that says whether a program worked. | Environment variable: a named setting that programs can read.",
       "By default a script goes on after a command has failed.",
       "Names with spaces that fall apart without quotes."),
    _t("powershell", "PowerShell", "language", "language", "Microsoft's language for automating a computer from the command line.",
       "A shell and scripting language whose pipelines carry .NET objects instead of text.",
       "It can reach nearly everything in Windows.",
       "Older batch files or clicking through settings would remain.",
       "Cmdlet: a built-in command named with a verb and a noun. | Pipeline: hands results from one command to the next. | Execution policy: decides which scripts may run.",
       "Many errors do not stop a script unless it asks for that.",
       "Differences between Windows PowerShell and the newer PowerShell 7."),
    _t("lua", "Lua", "language", "language", "A small programming language that is often built into other programs, such as games, so that they can be extended.",
       "A lightweight, dynamically typed language designed to be embedded.",
       "It is tiny, fast and easy to put into a larger program.",
       "Extensions would need the language of the main program.",
       "Table: the one structure Lua has, used for lists and objects. | Coroutine: a function that can pause. | Embedding: running a language inside another program.",
       "Names are global unless marked local.",
       "A mistyped name, which quietly gives nil."),
]

_SERVER = [
    _t("fastapi", "FastAPI", "framework", "server", "A set of ready-made parts for programs that answer requests over the web. You write a function, and FastAPI connects it to a web address.",
       "An asynchronous Python web framework that derives validation, conversion and OpenAPI documentation from type hints.",
       "Incoming data is checked automatically, and the documentation of the addresses writes itself.",
       "The program would have to read addresses, check data and write answers itself, or use another framework such as Flask or Django.",
       "Endpoint: one address together with the function that answers it. | Dependency: something a function asks for, such as a signed-in user, which FastAPI provides before it runs. | Validation: checking that data has the expected shape.",
       "Data is checked at the edge only. Plain functions run in a limited pool of threads, async functions on one event loop.",
       "A slow, blocking call inside an async function, which stops every other request.",
       "Like the reception of an office: it looks at what a visitor wants, checks the form, and sends them to the right person.", "py:fastapi"),
    _t("flask", "Flask", "framework", "server", "A small set of ready-made parts for websites written in Python. It connects a web address to a function.",
       "A minimal WSGI web framework built on Werkzeug and Jinja.",
       "It is quick to learn and leaves the choice of database and structure to the project.",
       "The program would use another framework, such as Django or FastAPI, or handle web traffic itself.",
       "Route: the link between an address and a function. | Template: a page with gaps that are filled in. | Blueprint: a group of routes that can be added to an app together.",
       "It has no database layer, no forms and no sign-in of its own. The current request is found through a context, which exists only while one is handled.",
       "Work outside a request that needs the context, and the built-in server used in production.",
       "Like a telephone switchboard: each number is connected to one person.", "py:flask"),
    _t("django", "Django", "framework", "server", "A complete kit for building websites in Python. It brings sign-in, a database layer and an admin area.",
       "A batteries-included Python web framework with an ORM, migrations, templates, forms and authentication.",
       "Most of what a website needs is included and fits together.",
       "Each of these parts would have to be chosen and connected separately.",
       "Model: a class that describes one kind of stored data. | View: a function or class that answers a request. | Migration: a recorded change to the database.",
       "Queries are lazy and run when the result is read. Without ATOMIC_REQUESTS or an atomic block, each query is saved on its own.",
       "One query for every row of a list, instead of select_related or prefetch_related.", keys="py:django"),
    _t("express", "Express", "framework", "server", "A small set of ready-made parts for programs that answer web requests in JavaScript.",
       "A minimal web framework for Node.js built around a chain of middleware functions.",
       "It is well known, small, and has an extension for almost everything.",
       "The program would use Node's own, more basic web functions or another framework.",
       "Middleware: a function that sees each request on its way, and can change or stop it. | Route: the link between an address and a function. | Request and response: what was asked, and what is sent back.",
       "Middleware runs in the order in which it was added. Version 4 does not catch errors of async functions; version 5 does.",
       "A handler that never answers, and an error handler that is added before the routes.", keys="js:express"),
    _t("fastify", "Fastify", "framework", "server", "A set of ready-made parts for fast programs that answer web requests in JavaScript.",
       "A Node.js web framework with plugins and JSON Schema based validation and serialisation.",
       "Data is checked by a schema, and answers are written quickly.",
       "Express or another framework would take its place.",
       "Plugin: a unit of code with its own scope. | Hook: a function that runs at a fixed point of each request. | Schema: a description of the data that is accepted.",
       "What a plugin adds is visible only inside it unless it is marked otherwise.",
       "A plugin that is used before it has finished loading.", keys="js:fastify,@fastify"),
    _t("koa", "Koa", "framework", "server", "A very small kit for programs that answer web requests in JavaScript.",
       "A minimal Node.js framework in which middleware wraps the rest of the chain with async functions.",
       "It leaves nearly every decision to the project.",
       "Express or Fastify would be used.",
       "Middleware: a function that runs before and after the ones behind it. | Context: one object that holds request and answer.",
       "It has no router of its own.", "A forgotten await next(), after which the answer is sent too early.", keys="js:koa,@koa"),
    _t("nestjs", "NestJS", "framework", "server", "A kit for larger server programs in TypeScript that gives every part a fixed place.",
       "A Node.js framework with modules, dependency injection and decorators, on top of Express or Fastify.",
       "Large teams get one clear structure.",
       "The project would need to invent its own structure around Express.",
       "Module: a group of parts that belong together. | Controller: a class that receives requests. | Provider: a class that Nest creates and hands to those that need it.",
       "Providers are single instances unless another scope is chosen.",
       "Modules that need each other, and a provider that was not exported.", keys="js:@nestjs"),
    _t("nextjs", "Next.js", "framework", "server", "A kit for websites built with React. It can prepare pages on the server, so they appear quickly.",
       "A React framework with file-based routing, server rendering, static generation and server functions.",
       "Pages load fast, and one project holds both what people see and the code on the server.",
       "React would run only in the browser, and routing and server code would need other tools.",
       "Server rendering: the server prepares the page before it is sent. | Route: an address, given here by the name of a folder or file. | Server component: a part of the page that runs only on the server.",
       "Which code runs in the browser is decided by file and directive. Caching rules differ between versions.",
       "Code or secrets for the server that end up in the browser, and pages that stay old in a cache.", keys="js:next", files=r"(^|/)next\.config\.\w+$"),
    _t("nuxt", "Nuxt", "framework", "server", "A kit for websites built with Vue. It can prepare pages on the server.",
       "A Vue framework with file-based routing, server rendering and auto-imports.",
       "Common decisions are already made, and pages appear quickly.",
       "Vue would be combined with separate tools for routing and server rendering.",
       "Server rendering: the server prepares the page before it is sent. | Composable: a function that holds reusable state.",
       "Names can come from auto-imports, so a file does not show where they are from.",
       "State shared between visitors when it is kept in a module on the server.", keys="js:nuxt", files=r"(^|/)nuxt\.config\.\w+$"),
    _t("spring-boot", "Spring Boot", "framework", "server", "A large kit for server programs in Java. It finds the parts of a program by their marks and connects them.",
       "An opinionated layer over the Spring Framework that configures an application from its class path and settings.",
       "A complete server starts with very little set-up.",
       "Every part of Spring would have to be configured by hand.",
       "Bean: an object that Spring creates and hands to others. | Annotation: a mark such as @RestController that tells Spring what a class is for. | Auto-configuration: settings that Spring chooses because a library is present.",
       "Beans are shared by all requests unless another scope is set. Marks such as @Transactional work through a wrapper around the object.",
       "A method that calls a transactional method of its own class: the wrapper is skipped, and so is the transaction.",
       "Like a theatre that finds its actors by their name badges and puts each one in place before the play.", "jvm:org.springframework.boot"),
    _t("spring", "Spring", "framework", "server", "A large toolbox for Java programs. Its core creates the parts of a program and hands them to each other.",
       "The Spring Framework: dependency injection, web, transactions and data access for the Java virtual machine.",
       "Parts depend on descriptions and not on each other, which makes them easy to test and replace.",
       "Objects would create what they need themselves and be harder to separate.",
       "Dependency injection: a part is given what it needs instead of making it. | Bean: an object that Spring manages. | Controller: a class that answers requests.",
       "Beans are single instances by default, so fields in them are shared between threads.",
       "State kept in a shared bean, and marks that have no effect on private methods.", keys="jvm:org.springframework"),
    _t("aspnet", "ASP.NET Core", "framework", "server", "Microsoft's kit for websites and programs that answer web requests.",
       "A web framework for .NET with a middleware pipeline, dependency injection and minimal or controller-based endpoints.",
       "Speed, sign-in, settings and logging come from one place.",
       "Another .NET web framework or another platform would be needed.",
       "Middleware: a step that each request passes. | Controller: a class that answers requests. | Service: an object that is created and handed over by the framework.",
       "The order of middleware decides what is protected.",
       "A service for one request that is kept by an object that lives for the whole program.", keys="net:microsoft.aspnetcore,microsoft.net.sdk.web"),
    _t("laravel", "Laravel", "framework", "server", "A complete kit for websites in PHP, with a database layer, page templates and background jobs.",
       "A full-stack PHP framework with the Eloquent ORM, Blade templates, queues and a service container.",
       "Common tasks take a few lines, and the parts are made for each other.",
       "The project would combine separate PHP libraries itself.",
       "Eloquent: the part that turns database rows into objects. | Artisan: Laravel's command line helper. | Middleware: a check that a request passes first.",
       "Facades look like static calls but fetch objects from a container. Mass assignment is limited only by what the model allows.",
       "One query for every row of a list, and settings that stay old because they were cached.", keys="php:laravel,illuminate", files=r"(^|/)artisan$"),
    _t("symfony", "Symfony", "framework", "server", "A kit for larger websites in PHP, made of parts that can also be used one by one.",
       "A PHP framework of decoupled components around an HTTP kernel and a compiled service container.",
       "It suits long-lived projects, and its parts are used by many other PHP projects.",
       "Laravel or single libraries would be used.",
       "Bundle: a package of features. | Service: an object that the container creates. | Event: a point at which other code can join in.",
       "The container is compiled, so changed configuration needs a fresh cache in production.",
       "Listeners whose order is not what one expects.", keys="php:symfony"),
    _t("rails", "Ruby on Rails", "framework", "server", "A complete kit for websites in Ruby. If you follow its naming rules, most things connect by themselves.",
       "A full-stack web framework built on convention over configuration, with Active Record.",
       "Small teams build working products quickly.",
       "Smaller Ruby libraries would have to be combined by hand.",
       "Convention: a name in the right form is enough to connect two things. | Active Record: turns database rows into objects. | Migration: a recorded change to the database.",
       "Much is connected by names while the program runs and cannot be seen as a call in the code.",
       "One query for every row of a list, and callbacks that run where nobody expects them.", keys="rb:rails,railties,activerecord,actionpack"),
    _t("sinatra", "Sinatra", "framework", "server", "A very small kit for websites in Ruby.", "A minimal Ruby web framework that maps routes to blocks.",
       "A complete service fits into one file.", "Rails or Rack alone would be used.",
       "Route: the link between an address and a block of code. | Rack: the common connection between Ruby web servers and programs.",
       "It has no database layer or structure of its own.", "Routes that are tried in order, so that an early one hides a later one.", keys="rb:sinatra"),
    _t("gin", "Gin", "framework", "server", "A set of ready-made parts for programs in Go that answer web requests.",
       "A Go web framework with a radix-tree router and a middleware chain around a context.",
       "It is fast, and it reads and checks JSON with little code.",
       "Go's own net/http package would do the same with more code.",
       "Handler: the function that answers an address. | Middleware: a function that runs before or after handlers. | Context: the object that carries one request.",
       "The context is reused, so it must be copied before it is used in another goroutine.",
       "Calling Abort without returning: the function itself still goes on.", keys="go:github.com/gin-gonic/gin"),
    _t("echo", "Echo", "framework", "server", "A set of ready-made parts for programs in Go that answer web requests.",
       "A Go web framework whose handlers return errors to one central error handler.", "Routing, checks and errors have one clear place.",
       "Go's own net/http package or Gin would be used.", "Handler: the function that answers an address. | Middleware: a function around handlers.",
       "The context belongs to one request and is reused afterwards.", "An error that is written as an answer and returned as well.", keys="go:github.com/labstack/echo"),
    _t("fiber", "Fiber", "framework", "server", "A set of ready-made parts for fast web programs in Go, modelled on Express.",
       "A Go web framework on top of fasthttp instead of net/http.", "It feels familiar to people who know Express.",
       "Gin, Echo or Go's own package would be used.", "Handler: the function that answers an address. | Middleware: a function that each request passes.",
       "Values from the context are reused after the handler has ended.", "Keeping such a value for later, when it already belongs to another request.", keys="go:github.com/gofiber/fiber"),
    _t("actix", "Actix Web", "framework", "server", "A kit for very fast web programs in Rust.", "An asynchronous Rust web framework with typed extractors.",
       "It answers many requests at once with little memory.", "Axum or Rocket would be the usual alternatives.",
       "Extractor: takes a typed value out of a request. | Handler: the async function that answers an address.",
       "Each worker thread has its own copy of the app, so shared state has to be handed in explicitly.", "Blocking work inside a handler, which stops a whole worker.", keys="rs:actix-web,actix_web"),
    _t("axum", "Axum", "framework", "server", "A kit for web programs in Rust.", "A Rust web framework from the Tokio project, built on Tower services and extractors.",
       "It uses the same building blocks as many other Rust network programs.", "Actix Web would be the usual alternative.",
       "Extractor: takes a typed value out of a request. | Layer: a wrapper around handlers, such as a time limit. | State: what all handlers share.",
       "The extractor that reads the body has to come last.", "Long compiler messages when a handler does not fit.", keys="rs:axum"),
    _t("starlette", "Starlette", "framework", "server", "The foundation on which FastAPI stands: it receives web requests and sends answers.", "A lightweight ASGI toolkit for Python.",
       "It gives routing, middleware and WebSockets without prescribing more.", "The ASGI interface would have to be used directly.",
       "ASGI: the agreed way in which Python web servers and async programs talk. | Middleware: a layer around the application.",
       "It does not check data by itself.", "Middleware that reads the body of a request before the handler does.", keys="py:starlette"),
    _t("aiohttp", "aiohttp", "framework", "server", "A Python library for sending and answering many web requests at the same time.", "An asyncio HTTP client and server for Python.",
       "Waiting for one answer does not hold up the others.", "HTTPX as a client or FastAPI as a server would do.",
       "Session: keeps connections open for the next request. | Event loop: switches between tasks while they wait.",
       "A session belongs to one event loop.", "A new session for each request, and sessions that are never closed.", keys="py:aiohttp"),
    _t("werkzeug", "Werkzeug", "library", "server", "The toolbox under Flask. It turns raw web traffic into objects that a program can use.", "A comprehensive WSGI utility library for Python: requests, responses, routing.",
       "Flask builds on it, and it can be used alone.", "Reading and writing web traffic would have to be written by hand.",
       "WSGI: the agreed way in which Python web servers and programs talk. | Routing: finding the function for an address.",
       "Its server is for development only.", "The interactive debugger left on where strangers can reach it.", keys="py:werkzeug"),
    _t("uvicorn", "Uvicorn", "tool", "runner", "The program that listens for web requests and hands them to a Python application.", "An ASGI server for Python.",
       "Frameworks such as FastAPI describe what to answer, but something has to receive the traffic.", "Another ASGI server, such as Hypercorn, would be needed, or the application could not be reached.",
       "Server: a program that waits for requests. | Port: a number that tells programs on one computer apart. | ASGI: the agreed way in which Python web servers and async programs talk.",
       "One process uses one processor core; more need more workers, and workers share no memory.", "State kept in memory that differs between workers.", keys="py:uvicorn"),
    _t("gunicorn", "Gunicorn", "tool", "runner", "The program that listens for web requests and hands them to several copies of a Python application.", "A pre-fork WSGI server that supervises worker processes.",
       "It keeps several copies running and replaces one that stops.", "Another server, such as uWSGI, would be needed.",
       "Worker: one running copy of the application. | WSGI: the agreed way in which Python web servers and programs talk.",
       "A worker that is silent for longer than the time limit is stopped.", "Slow requests that end with a worker being killed.", keys="py:gunicorn"),
]

_INTERFACE = [
    _t("react", "React", "library", "interface", "A library for building what people see in a browser from small parts, such as a button or a list.",
       "A JavaScript library that renders a tree of components from state and updates the page when the state changes.",
       "The page always follows the data: change the data, and the page changes itself.",
       "Code would have to find and change each part of the page by hand.",
       "Component: a function that describes one part of the page. | State: values that a component remembers; when they change, it is drawn again. | Props: values handed to a component from outside. | Hook: a function such as useState that gives a component an ability.",
       "Drawing a component must have no side effects, because it can happen more than once. State changes are gathered and applied later.",
       "An effect with missing dependencies, which works with old values, and lists without stable keys.",
       "Like a spreadsheet: change one number, and every cell that depends on it shows the new result.", "js:react,react-dom"),
    _t("react-router", "React Router", "library", "interface", "It decides which part of a React page is shown for which address.", "Client-side routing for React.",
       "People can use links and the back button without the page loading again.", "Every view would share one address.",
       "Route: links an address to a component. | Navigation: changing the address without loading a new page.",
       "Checks in the browser protect nothing: the server has to check as well.", "Addresses that work by clicking and fail when they are opened directly.", keys="js:react-router,react-router-dom"),
    _t("vue", "Vue", "framework", "interface", "A kit for building what people see in a browser from small parts.", "A component framework with fine-grained reactivity and templates.",
       "The page follows the data, and one file holds the structure, behaviour and look of a part.", "Code would have to change the page by hand, or React or Svelte would be used.",
       "Component: one part of the page in its own file. | Reactivity: a changed value updates everything that shows it. | Template: the HTML of a component with gaps for values.",
       "Reactivity rests on wrapped objects: a value taken out of one no longer updates the page.", "Destructured state that stops updating.", keys="js:vue,@vue"),
    _t("angular", "Angular", "framework", "interface", "A complete kit for large applications in the browser, written in TypeScript.", "A TypeScript framework with dependency injection, templates, routing and forms.",
       "Large teams get one agreed way for everything.", "React or Vue with several separate libraries would be used.",
       "Component: a class with a template. | Service: an object that components share. | Observable: a stream of values over time.",
       "By default it checks many components after each event.", "Subscriptions that are never ended.", keys="js:@angular/core,@angular", files=r"(^|/)angular\.json$"),
    _t("svelte", "Svelte", "framework", "interface", "A kit for pages in the browser that turns its parts into plain JavaScript beforehand.", "A compiler that turns components into JavaScript which updates the page directly.",
       "Little code is sent to the browser.", "React or Vue would be used.",
       "Component: one part of the page in its own file. | Compiler: translates components before the page is used.",
       "What is reactive is decided when it is compiled.", "Differences between the rules of version 4 and 5.", keys="js:svelte,@sveltejs"),
    _t("jquery", "jQuery", "library", "interface", "An older library that makes it easier to find and change parts of a web page.", "A JavaScript library for DOM queries, events and requests.",
       "It hid the differences between old browsers with short commands.", "Browsers can now do most of it themselves.",
       "Selector: says which parts of the page are meant. | Plugin: an extension, such as a date picker.",
       "It changes the page directly and keeps no picture of the state.", "Text from visitors inserted with html(), which can run as code.", keys="js:jquery"),
    _t("react-native", "React Native", "framework", "interface", "A kit for building phone apps with React and JavaScript.", "A framework that renders native views on iOS and Android from React components.",
       "One program serves both kinds of phones.", "Two apps would be written, one in Swift and one in Kotlin.",
       "Native view: a button or list that belongs to the phone itself. | Component: one part of the screen.",
       "What the phone can do is reached through native modules, which differ between systems.", "Versions of native modules that do not fit together.", keys="js:react-native"),
    _t("flutter", "Flutter", "framework", "interface", "Google's kit for apps on phones, desktops and the web from one program.", "A UI toolkit that draws its own widgets, written in Dart.",
       "The app looks the same everywhere and is written once.", "Separate apps for each system, or React Native, would be needed.",
       "Widget: one part of the screen. | State: values that a widget remembers.",
       "It draws everything itself and does not use the buttons of the system.", "Heavy work while building widgets, which makes scrolling stutter.", keys="dart:flutter"),
    _t("electron", "Electron", "framework", "interface", "A kit that turns a web page into a program for the desktop.", "A runtime that combines Chromium and Node.js for desktop applications.",
       "People who build websites can build desktop programs.", "Separate programs for Windows, macOS and Linux would be needed.",
       "Main process: the part that can use files and windows. | Renderer: the part that shows the page.",
       "Each program brings its own browser, so it needs much memory.", "A page from outside that is given access to Node.js.", keys="js:electron"),
    _t("tailwind", "Tailwind CSS", "framework", "interface", "Many small, ready-made style names that are written directly into the page.", "A utility-first CSS framework that generates only the classes that are used.",
       "Looks are changed where the page is written, with one shared set of sizes and colours.", "Style rules would be written in separate files.",
       "Utility class: a name for one small rule, such as a distance. | Theme: the shared sizes and colours.",
       "It finds class names by reading the text, so names put together while the program runs are not found.", "A style that is missing only in the finished build.", keys="js:tailwindcss,@tailwindcss", files=r"(^|/)tailwind\.config\.\w+$"),
    _t("bootstrap", "Bootstrap", "framework", "interface", "Ready-made looks for web pages: buttons, menus, columns.", "A CSS and JavaScript component library with a grid.",
       "A page looks tidy without a designer.", "The look would be written from nothing.",
       "Grid: columns that arrange themselves by the width of the screen. | Component: a ready-made part, such as a menu.",
       "Pages look alike unless it is changed.", "Own rules that fight with those of Bootstrap.", keys="js:bootstrap rb:bootstrap jvm:org.webjars.npm:bootstrap,org.webjars:bootstrap"),
    _t("redux", "Redux", "library", "interface", "One central place where a page keeps what it knows.", "A predictable state container in which pure reducers handle actions.",
       "Every change goes one way and can be followed.", "State would be spread over many components.",
       "Store: the one place that holds the state. | Action: a description of what happened. | Reducer: a function that makes the next state.",
       "Reducers must not have side effects.", "State changed in place, so that the page does not notice.", keys="js:redux,react-redux,@reduxjs/toolkit"),
    _t("zustand", "Zustand", "library", "interface", "A small shared memory for the parts of a page.", "A minimal hook-based state store for React.",
       "Parts share values with very little code.", "Values would be handed down through many components.",
       "Store: holds shared values. | Selector: picks the part of the store that a component needs.",
       "The store lives outside React and is shared by everything that imports it.", "A selector that makes a new object each time and draws the page too often.", keys="js:zustand"),
    _t("tanstack-query", "TanStack Query", "library", "interface", "It fetches data from a server, remembers it and refreshes it when needed.", "An asynchronous state library that caches server data by key.",
       "Loading, errors and refreshing are handled in one way.", "Each component would track loading and errors itself.",
       "Query key: the name under which an answer is remembered. | Stale: remembered, but due to be refreshed.",
       "What is shown can be older than what the server has.", "Keys that leave out a value on which the answer depends.", keys="js:@tanstack/react-query,react-query"),
    _t("jinja", "Jinja", "library", "template", "It fills gaps in prepared pages, such as the name of a visitor.", "A Python template engine with inheritance and optional autoescaping.",
       "The look of a page is kept apart from the code.", "Pages would be put together from pieces of text in the code.",
       "Template: a page with gaps. | Escaping: making text harmless before it is put into a page.",
       "Used alone it does not escape by default; Flask switches it on for HTML files.", "Marking text from outside as safe.", "Like a form letter: the text is fixed, and names and dates are filled in.", "py:jinja2"),
    _t("thymeleaf", "Thymeleaf", "library", "template", "It fills gaps in prepared web pages on a Java server.", "A Java template engine whose templates are valid HTML.",
       "Designers can open a page in a browser even without the server.", "Another template engine or a separate interface in JavaScript would be used.",
       "Template: a page with gaps. | Model: the values a controller hands to the page.",
       "th:text escapes text; th:utext does not.", "A wrong name in a template, which shows only when the page is opened.", keys="jvm:org.thymeleaf,org.springframework.boot:spring-boot-starter-thymeleaf"),
    _t("jekyll", "Jekyll", "tool", "template", "It turns text files into a finished website.", "A static site generator written in Ruby, with Liquid templates.",
       "The site needs no program on the server.", "Pages would be written as HTML by hand.",
       "Static site: finished files that are only sent. | Front matter: settings at the top of a text file.",
       "Everything is fixed until the next build.", "A page that differs because another version of Jekyll built it.", keys="rb:jekyll,jekyll-theme"),
]

_DATA = [
    _t("postgresql", "PostgreSQL", "database", "database", "A program that stores information in tables and finds it again quickly, even among millions of rows.",
       "An open-source relational database with transactions, constraints and many index types.",
       "Data survives a restart, several programs can use it at once, and rules keep it consistent.",
       "Data would be lost when the program stops, or be kept in files that two people cannot safely change at once.",
       "Table: rows of the same kind, like a sheet in a spreadsheet. | Transaction: several changes that count together or not at all. | Index: a sorted list that makes finding rows quick.",
       "The usual isolation level is read committed: two queries in one transaction can see different data. Each connection costs a process.",
       "Too many open connections, and transactions left open, which keep old rows from being cleaned up.",
       "Like a filing cabinet with a strict clerk: everything has its drawer, and nothing incomplete is filed.",
       "py:psycopg,psycopg2,psycopg2-binary,asyncpg js:pg,postgres,pg-promise go:github.com/lib/pq,github.com/jackc/pgx jvm:org.postgresql rs:tokio-postgres,postgres rb:pg net:npgsql", "postgres postgis pgvector timescaledb"),
    _t("mysql", "MySQL", "database", "database", "A program that stores information in tables. Very many websites use it.", "A relational database; with the InnoDB engine it supports transactions and foreign keys.",
       "It is available nearly everywhere and well understood.", "Data would be lost when the program stops, or another database would be used.",
       "Table: rows of the same kind. | Transaction: several changes that count together or not at all. | Index: a sorted list that makes finding rows quick.",
       "The usual isolation level is repeatable read. Most changes to the structure of a table end the running transaction.", "Text stored with the older utf8, which cannot hold every character, and deadlocks between transactions.",
       keys="py:mysqlclient,mysqldb,pymysql,mysql,mysql-connector-python,aiomysql js:mysql,mysql2 go:github.com/go-sql-driver/mysql jvm:com.mysql,mysql rb:mysql2 net:mysql.data,mysqlconnector", images="mysql"),
    _t("mariadb", "MariaDB", "database", "database", "A program that stores information in tables. It began as a copy of MySQL and works almost the same way.", "A relational database that was forked from MySQL.",
       "It is free in every respect and fits most programs written for MySQL.", "MySQL or another database would be used.",
       "Table: rows of the same kind. | Fork: a project that continues from a copy of another.", "It has drifted from MySQL, so newer features differ.", "Assuming that something written for a recent MySQL works unchanged.", keys="js:mariadb jvm:org.mariadb.jdbc py:mariadb", images="mariadb"),
    _t("sqlite", "SQLite", "database", "database", "A small database that lives in a single file. No separate program has to run.", "An embedded relational database that runs inside the application and stores everything in one file.",
       "It needs no set-up, which suits small programs, phones and trying things out.", "A database server such as PostgreSQL would have to be installed, or data kept in plain files.",
       "Table: rows of the same kind, like a sheet in a spreadsheet. | Transaction: several changes that count together or not at all. | Database file: the one file that holds everything.",
       "One writer at a time for the whole file. Foreign keys are checked only when that is switched on for the connection.", "The message that the database is locked when several programs write, and a file that disappears with its container.",
       "Like a notebook you carry with you, where PostgreSQL would be a filing room with a clerk.", "py:sqlite3,aiosqlite,pysqlite3 js:sqlite3,better-sqlite3 go:github.com/mattn/go-sqlite3,modernc.org/sqlite jvm:org.xerial rs:rusqlite rb:sqlite3 net:microsoft.data.sqlite dart:sqflite"),
    _t("h2", "H2", "database", "database", "A small database that can live in the memory of a Java program.", "An embeddable relational database written in Java.",
       "A program can be tried or tested without installing a database.", "Tests would need a real database.", "In-memory: data exists only while the program runs. | Compatibility mode: imitates the language of another database.",
       "Held in memory, everything is gone after a stop. It only imitates other databases.", "Tests that pass on H2 and fail on the real database.", keys="jvm:com.h2database"),
    _t("sqlserver", "SQL Server", "database", "database", "Microsoft's program for storing information in tables.", "A relational database with its own SQL dialect, T-SQL.", "It fits well with other Microsoft products.", "Another database, such as PostgreSQL, would be used.",
       "Table: rows of the same kind. | Stored procedure: code that is kept and run inside the database.", "By default readers wait for writers.", "Queries that block each other for a long time.", keys="net:microsoft.data.sqlclient,system.data.sqlclient,microsoft.entityframeworkcore.sqlserver jvm:com.microsoft.sqlserver js:mssql py:pyodbc,pymssql", images="mssql"),
    _t("mongodb", "MongoDB", "database", "database", "A database that stores information as documents, which can have different fields, instead of rows in tables.", "A document database that stores BSON documents in collections.",
       "Data that belongs together is stored together, and its shape can change without a fixed plan.", "A relational database with tables would be used.",
       "Document: one record with named fields, much like JSON. | Collection: a group of documents. | Replica set: several copies of the same database.",
       "Changing one document is all or nothing. Changes to several need a transaction on a replica set.", "Documents of different shape that code does not expect, and missing indexes.",
       keys="py:pymongo,motor,mongoengine js:mongodb go:go.mongodb.org/mongo-driver jvm:org.mongodb net:mongodb.driver rb:mongo", images="mongo"),
    _t("redis", "Redis", "database", "cache", "A very fast store that keeps its data in memory. It is often used to remember results for a short time.", "An in-memory data structure server, used as a cache, queue, lock or counter; Valkey is a compatible fork.",
       "Reading from it is much quicker than asking a database again, and several programs can share it.", "The same results would be worked out or fetched again each time, or each copy of a program would have its own.",
       "Cache: a place for results that are likely to be needed again. | Key: the name under which a value is stored. | Expiry: the time after which a value is removed.",
       "Commands run one after the other. Depending on its settings, the last seconds before a crash can be lost, and values can be removed when memory is full.", "Using it as the only place for data that must not be lost, and old results that are not removed after a change.",
       "Like notes on your desk: quick to reach, but not the archive.", "py:redis,aioredis,django-redis js:redis,ioredis go:github.com/redis/go-redis,github.com/go-redis/redis jvm:org.springframework.data.redis,redis.clients.jedis,io.lettuce rs:redis rb:redis php:predis net:stackexchange.redis", "redis valkey"),
    _t("memcached", "Memcached", "database", "cache", "A fast store in memory for results that may be needed again.", "A distributed in-memory key-value cache.", "It spares the database repeated questions.", "Results would be fetched again each time, or Redis would be used.",
       "Cache: a place for results that are likely to be needed again. | Key: the name under which a value is stored.", "Nothing is ever written to disk, and old values are dropped when memory is full.", "Treating it as a database.", keys="py:pymemcache,python-memcached,pylibmc js:memcached,memjs go:github.com/bradfitz/gomemcache rb:dalli", images="memcached"),
    _t("elasticsearch", "Elasticsearch", "database", "search", "A search engine for your own data. It finds text quickly and puts the best matches first.", "A distributed search and analytics engine on Apache Lucene; OpenSearch is a fork of it.",
       "It finds words in large amounts of text, also with small mistakes.", "The database would search text slowly and without a useful order.",
       "Index: a collection of documents prepared for searching. | Relevance: how well a document fits the question. | Shard: a part of an index on one machine.",
       "New documents can be found only after a short delay. It is no replacement for a database with transactions.", "An index that has drifted from the database it was filled from.", keys="py:elasticsearch,opensearch-py js:@elastic/elasticsearch go:github.com/elastic/go-elasticsearch jvm:org.elasticsearch,co.elastic.clients", images="elasticsearch opensearch"),
    _t("sqlalchemy", "SQLAlchemy", "library", "orm", "A translator between Python and a database. Your code works with objects, and SQLAlchemy turns that into questions the database understands.", "A Python SQL toolkit and object-relational mapper with an explicit unit of work, the session.",
       "Code can say order.items instead of writing a query, and it works with several databases.", "Every read and write would be a hand-written SQL query, with code to turn rows into objects.",
       "Model: a class that describes one table. | Session: keeps track of what was read and changed, and saves it together. | Commit: makes the changes permanent.",
       "A session is not safe for several threads. By default objects are read again after a commit.", "One query for each row when related objects are loaded late, and sessions that are not closed.",
       "Like an interpreter in a conversation: each side speaks its own language.", "py:sqlalchemy,flask-sqlalchemy,sqlmodel"),
    _t("alembic", "Alembic", "tool", "migration", "It records every change to the structure of a database and can repeat it elsewhere.", "A migration tool for SQLAlchemy.", "Every copy of the database can be brought to the same state.", "People would change tables by hand and could forget one.",
       "Migration: one recorded change to the database. | Revision: the number of such a change.", "Suggested migrations do not notice everything, for example a renamed column.", "Two migrations that both follow the same one, and a rename that is written as delete and add.", keys="py:alembic", files=r"(^|/)alembic\.ini$"),
    _t("prisma", "Prisma", "library", "orm", "A translator between TypeScript and a database. One file describes the data, and matching code is generated.", "A schema-first ORM that generates a typed client.", "The editor knows every table and field.", "Queries and their types would be written by hand.",
       "Schema: the file that describes the data. | Migration: a recorded change to the database. | Client: the generated code that sends queries.", "The client has to be generated again after each change of the schema.", "Too many connections when many short-lived processes each make a client.", keys="js:prisma,@prisma/client", files=r"\.prisma$"),
    _t("typeorm", "TypeORM", "library", "orm", "A translator between TypeScript classes and the tables of a database.", "A decorator-based ORM for TypeScript and JavaScript.", "Tables are described once, as classes.", "Queries would be written in SQL by hand.",
       "Entity: a class that describes a table. | Repository: the object that reads and saves entities.", "Relations are not loaded unless they are asked for.", "synchronize switched on in production, which changes tables by itself.", keys="js:typeorm"),
    _t("sequelize", "Sequelize", "library", "orm", "A translator between JavaScript objects and the tables of a database.", "A promise-based ORM for Node.js.", "Code works with objects and not with SQL.", "Queries would be written by hand.",
       "Model: describes one table. | Migration: a recorded change to the database.", "A query belongs to a transaction only when it is told so.", "A query that runs outside its transaction because the option was forgotten.", keys="js:sequelize"),
    _t("mongoose", "Mongoose", "library", "orm", "It gives the documents in MongoDB a fixed shape and checks them.", "An object document mapper for MongoDB and Node.js.", "Documents are checked before they are saved.", "Every part of the code would have to check documents itself.",
       "Schema: the description of the fields. | Model: the object that reads and saves documents. | Populate: fetches documents that are referred to.", "Checks run on save and not on every kind of update by default.", "Updates that go past the checks.", keys="js:mongoose"),
    _t("drizzle", "Drizzle", "library", "orm", "A way to write database questions in TypeScript that are checked while writing.", "A typed SQL query builder and lightweight ORM for TypeScript.", "Queries stay close to SQL and mistakes show early.", "Queries would be plain text without checks.",
       "Schema: tables described in TypeScript. | Query builder: puts a query together from function calls.", "Types follow the description in code and not the real database.", "A description that no longer fits the tables.", keys="js:drizzle-orm,drizzle-kit"),
    _t("hibernate", "Hibernate and JPA", "library", "orm", "A translator between Java objects and the tables of a database.", "The Jakarta Persistence API, usually implemented by Hibernate.", "Code works with objects, and changes are saved by themselves.", "Queries and the conversion of rows would be written by hand.",
       "Entity: a class that describes a table. | Persistence context: remembers what was loaded and changed. | Lazy loading: related objects are fetched when they are first used.", "Changes are written when the context is flushed, which is not where the line stands that made them.", "Related objects that are fetched after the session has closed, and one query for each row.", keys="jvm:org.hibernate,jakarta.persistence,javax.persistence"),
    _t("spring-data", "Spring Data", "library", "orm", "It writes the code that reads and saves data for you. You only name the method.", "Repository abstractions that derive queries from the names of methods.", "Reading and saving needs almost no code.", "The queries would be written by hand.",
       "Repository: an interface for reading and saving one kind of data. | Derived query: a query made from the name of a method. | Page: one part of a long list.", "Without a transaction around them, several calls are saved one by one.", "A long method name that means something slightly different from what was intended.", keys="jvm:org.springframework.data,org.springframework.boot:spring-boot-starter-data-jpa"),
    _t("entity-framework", "Entity Framework Core", "library", "orm", "A translator between C# objects and the tables of a database.", "An ORM for .NET with change tracking, LINQ queries and migrations.", "Queries are written in C# and checked by the compiler.", "SQL and the conversion of rows would be written by hand.",
       "DbContext: a session with the database. | Change tracking: remembers which objects were changed. | Migration: a recorded change to the database.", "A context is not safe for several threads.", "Queries that load far more than needed.", keys="net:microsoft.entityframeworkcore"),
    _t("gorm", "GORM", "library", "orm", "A translator between Go structs and the tables of a database.", "An ORM for Go that maps structs with tags.", "Reading and saving needs little code.", "Queries would be written with Go's database/sql.",
       "Model: a struct that describes a table. | Association: a link between two models.", "Updates with a struct leave out fields that are zero or empty.", "An error field that nobody looks at, and a value of zero that is not saved.", keys="go:gorm.io,github.com/jinzhu/gorm"),
    _t("sqlx", "sqlx", "library", "orm", "A helper for sending questions to a database and reading the answers.", "A library that runs SQL and maps rows to types; the Rust and the Go library of this name are different projects.", "Queries stay plain SQL, and reading the results is short.", "Rows would be read field by field.",
       "Query: a question to the database. | Mapping: putting the columns of a row into the fields of a type.", "What the database accepts is known only from the database itself.", "A renamed column that no longer fits a field.", keys="go:github.com/jmoiron/sqlx rs:sqlx"),
    _t("diesel", "Diesel", "library", "orm", "A helper for database questions in Rust that are checked before the program runs.", "A typed query builder and ORM for Rust.", "Many wrong queries do not even compile.", "Queries would be plain text.",
       "Schema: the tables as the compiler knows them. | Migration: a recorded change to the database.", "The basic library is synchronous.", "Long compiler messages.", keys="rs:diesel", files=r"(^|/)diesel\.toml$"),
    _t("flyway", "Flyway", "tool", "migration", "It applies recorded changes to a database in the right order.", "A migration tool based on numbered SQL files.", "Every copy of the database gets the same structure.", "People would change tables by hand.",
       "Migration: one recorded change to the database. | Checksum: a number that shows whether a file was changed.", "Applied files must not be changed any more.", "A changed old file, which stops the start.", keys="jvm:org.flywaydb"),
    _t("doctrine", "Doctrine", "library", "orm", "A translator between PHP objects and the tables of a database.", "A data-mapper ORM for PHP with a unit of work.", "Classes stay free of database code.", "Queries would be written by hand.",
       "Entity: a class that describes a table. | Entity manager: loads and saves entities.", "Changes are written at flush and not where they are made.", "A missing flush, after which nothing is saved.", keys="php:doctrine"),
    _t("celery", "Celery", "framework", "queue", "It lets a Python program put work aside and have it done by another process.", "A distributed task queue for Python that needs a message broker.", "A visitor does not have to wait for slow work such as sending mail.", "Slow work would be done while the visitor waits.",
       "Task: a function that can be run later. | Worker: a process that takes tasks and does them. | Broker: the program that keeps the waiting tasks, often Redis or RabbitMQ.",
       "By default a task counts as done when it is taken, so a crash loses it. With late acknowledgement it can run twice instead.", "Tasks that must not run twice but do, and a broker that is not running.",
       "Like orders pinned up in a kitchen: the waiter goes on, and a cook takes the next slip.", "py:celery,django-celery-beat"),
    _t("rabbitmq", "RabbitMQ", "service", "queue", "A post office for programs: one leaves a message, another collects it later.", "A message broker with exchanges, queues and acknowledgements.", "Programs can work together without being ready at the same moment.", "They would call each other directly, and one that is down would stop the other.",
       "Queue: messages that wait in order. | Producer and consumer: who sends and who receives. | Acknowledgement: the receiver says that a message is dealt with.",
       "Messages arrive at least once at best, so a receiver has to cope with repeats.", "Queues that grow without limit because nobody collects.", keys="py:pika,aio-pika,kombu js:amqplib go:github.com/rabbitmq/amqp091-go,github.com/streadway/amqp jvm:org.springframework.amqp,com.rabbitmq net:rabbitmq.client", images="rabbitmq"),
    _t("kafka", "Apache Kafka", "service", "queue", "A log of events that many programs can write to and read from at their own pace.", "A distributed, partitioned, append-only event log.", "Many receivers can read the same events, also later and more than once.", "Programs would have to tell each other everything directly.",
       "Topic: a named stream of events. | Partition: a part of a topic that keeps its order. | Offset: how far a reader has got.",
       "Order holds only inside one partition. Events are usually delivered at least once.", "Readers that fall behind, and an offset saved before the work was done.", keys="py:kafka-python,kafka,confluent-kafka,confluent_kafka,aiokafka js:kafkajs go:github.com/segmentio/kafka-go,github.com/ibm/sarama jvm:org.apache.kafka,org.springframework.kafka net:confluent.kafka rs:rdkafka", images="kafka redpanda"),
    _t("nats", "NATS", "service", "queue", "A light and fast messenger between programs.", "A publish-subscribe messaging system; JetStream adds storage.", "Programs find each other by the name of a subject and not by an address.", "Programs would call each other directly.",
       "Subject: the name under which messages are sent. | Subscriber: a program that listens to a subject.", "Without JetStream a message is lost when nobody listens.", "Expecting that a message waits for a receiver.", keys="py:nats-py,nats js:nats go:github.com/nats-io/nats.go", images="nats"),
    _t("bullmq", "Bull and BullMQ", "library", "queue", "It keeps work for later in Redis, for programs in JavaScript.", "Redis-based job queues for Node.js.", "Slow work does not hold up an answer.", "Slow work would be done while someone waits.",
       "Job: one piece of work that waits. | Worker: a process that does jobs.", "A job can run twice when its worker seems to have stopped.", "A worker so busy that its lock runs out.", keys="js:bull,bullmq,@nestjs/bull,@nestjs/bullmq"),
    _t("sidekiq", "Sidekiq", "framework", "queue", "It does work in the background for programs in Ruby.", "A threaded background job processor that uses Redis.", "Visitors do not wait for slow work.", "Slow work would be done while someone waits.",
       "Job: one piece of work that waits. | Worker: the process that does jobs.", "Jobs run at least once, so they must cope with a repeat.", "Whole objects handed to a job instead of their number.", keys="rb:sidekiq"),
    _t("rq", "RQ", "library", "queue", "A simple way to do work later in Python, kept in Redis.", "A small Redis-backed job queue for Python.", "It is easier to understand than Celery.", "Celery would be used, or the work done at once.",
       "Job: a function call that waits. | Worker: the process that does jobs.", "It needs Redis, and its workers rely on processes as Unix has them.", "Jobs that are lost when Redis is emptied.", keys="py:rq,django-rq"),
]

_TOOLS = [
    _t("pytest", "pytest", "tool", "test", "It runs small checks that show whether Python code still does what it should.", "A Python test runner with plain asserts and fixtures.", "Mistakes show up within moments after a change.", "Someone would have to try everything by hand after each change.",
       "Test: a small program that checks another. | Fixture: something prepared for a test, such as an empty database. | Assertion: a statement that must be true.", "Tests show faults and not their absence. Fixtures with a wide scope are shared.", "Tests that only pass in a certain order.", "Like the checks before a flight: short, always the same, and done every time.", "py:pytest"),
    _t("jest", "Jest", "tool", "test", "It runs small checks for JavaScript code.", "A JavaScript test runner with mocks, snapshots and coverage.", "Mistakes show up right after a change.", "Someone would have to try everything by hand.",
       "Test: a small program that checks another. | Mock: a stand-in for a real part. | Snapshot: a saved result to compare with.", "Each test file gets its own modules.", "Snapshots that are updated without being read.", keys="js:jest,@jest/globals,ts-jest", files=r"(^|/)jest\.config\.\w+$"),
    _t("vitest", "Vitest", "tool", "test", "It runs small checks for JavaScript and TypeScript code, using the settings of Vite.", "A test runner built on Vite with an interface like Jest's.", "Tests use the same set-up as the application.", "Jest or another tool would be used.",
       "Test: a small program that checks another. | Mock: a stand-in for a real part.", "Types are not checked while tests run.", "Mocks that stay in place for the next test.", keys="js:vitest"),
    _t("mocha", "Mocha", "tool", "test", "It runs small checks for JavaScript code.", "A flexible JavaScript test runner without its own assertions.", "It is simple and can be combined with any library for assertions.", "Another tool, such as Jest, would be used.",
       "Test: a small program that checks another. | Hook: code that runs before or after tests.", "All test files share one process by default.", "Asynchronous tests that forget to say when they are done.", keys="js:mocha", files=r"(^|/)\.mocharc(\.\w+)?$"),
    _t("supertest", "SuperTest", "library", "test", "It sends trial requests to a web program inside a test.", "An HTTP assertion library for Node.js servers.", "Addresses are tested without starting a real server.", "Tests would need a running server.",
       "Request: what is sent to an address. | Assertion: a statement that must be true.", "It tests from the outside and not single functions.", "A request that is never awaited.", keys="js:supertest"),
    _t("junit", "JUnit", "tool", "test", "It runs small checks for Java code.", "The standard test framework for the Java virtual machine.", "Every Java tool can run its tests.", "Someone would have to try everything by hand.",
       "Test: a method that checks other code. | Assertion: a statement that must be true. | Annotation: a mark such as @Test.", "A new object is made for each test method by default.", "Tests that depend on their order.", keys="jvm:org.junit,junit"),
    _t("mockito", "Mockito", "library", "test", "It makes stand-ins for parts that a test does not want to use for real.", "A mocking library for Java.", "One part can be tested without a database or network.", "Stand-ins would be written by hand.",
       "Mock: a stand-in that does as it is told. | Verify: checks that something was called.", "It shows that code talks to the stand-in as expected, not that the real part agrees.", "Tests that only repeat how the code is written.", keys="jvm:org.mockito"),
    _t("phpunit", "PHPUnit", "tool", "test", "It runs small checks for PHP code.", "The standard test framework for PHP.", "Mistakes show up after a change.", "Someone would have to try everything by hand.",
       "Test: a method that checks other code. | Assertion: a statement that must be true.", "Settings and the starting file decide what is loaded.", "Tests that leave data behind for the next one.", keys="php:phpunit", files=r"(^|/)phpunit\.xml(\.dist)?$"),
    _t("rspec", "RSpec", "tool", "test", "It runs small checks for Ruby code that read almost like sentences.", "A behaviour-driven test framework for Ruby.", "Tests describe what a program should do.", "Minitest or trying by hand would remain.",
       "Example: one check. | Matcher: a way to say what is expected.", "Values prepared with let are made when they are first used.", "Shared set-up that hides what a test needs.", keys="rb:rspec,rspec-rails"),
    _t("testify", "Testify", "library", "test", "Helpers for writing checks in Go.", "Assertions, mocks and suites for Go's testing package.", "Checks are shorter and say what went wrong.", "Checks would be written as plain conditions.",
       "Assertion: a statement that must be true. | Suite: tests that share their preparation.", "assert goes on after a failure; require stops the test.", "Using assert where the next line needs the value.", keys="go:github.com/stretchr/testify"),
    _t("playwright", "Playwright", "tool", "test", "It operates a real browser by itself to test a website.", "Browser automation and end-to-end testing for Chromium, Firefox and WebKit.", "It tests what a visitor really sees.", "Someone would have to click through the pages.",
       "End-to-end test: a test that uses the whole system. | Locator: a way to find something on the page.", "It waits for elements by itself, but not for everything a page loads.", "Tests that sometimes fail because of timing.", keys="js:playwright,@playwright/test py:playwright,pytest-playwright", files=r"(^|/)playwright\.config\.\w+$"),
    _t("cypress", "Cypress", "tool", "test", "It clicks through a website in a browser to test it.", "An end-to-end test runner that works inside the browser.", "Each step can be watched and repeated.", "Someone would have to click through the pages.",
       "End-to-end test: a test that uses the whole system. | Command: one step, such as a click.", "Commands are queued and do not return values directly.", "Mixing its commands with ordinary await.", keys="js:cypress", files=r"(^|/)cypress\.config\.\w+$"),
    _t("selenium", "Selenium", "tool", "test", "It operates a real browser from a program, usually for tests.", "Browser automation through the WebDriver standard.", "It works with many browsers and languages.", "Someone would have to click through the pages.",
       "Driver: the program that operates the browser. | Element: a part of the page.", "It does not wait by itself for a page to be ready.", "Tests that sometimes fail because of timing.", keys="py:selenium jvm:org.seleniumhq.selenium,org.openqa.selenium js:selenium-webdriver", images="selenium"),
    _t("testcontainers", "Testcontainers", "library", "test", "It starts a real database just for a test and removes it afterwards.", "Disposable containers controlled from tests.", "Tests use the same kind of database as the real program.", "Tests would use a stand-in or a shared database.",
       "Container: a packed program with everything it needs.", "It needs Docker on the computer that runs the tests.", "Slow starts when each test makes its own container.", keys="jvm:org.testcontainers py:testcontainers js:testcontainers,@testcontainers go:github.com/testcontainers/testcontainers-go"),
    _t("npm", "npm", "tool", "build", "It fetches ready-made JavaScript libraries and runs the commands of a project.", "The package registry and the package.json format of Node.js, which npm, pnpm and Yarn share.", "One command installs everything a project needs.", "Libraries would be downloaded and updated by hand.",
       "Package: a published library. | package.json: the file that names the project, its libraries and commands. | Lock file: the exact versions that were installed.", "A version such as ^1.2.0 allows newer ones; only the lock file fixes them.", "An install that differs because the lock file is missing.", files=r"(^|/)package\.json$"),
    _t("vite", "Vite", "tool", "build", "It shows a website while you work on it and later packs it for visitors.", "A development server with native modules and a production bundler.", "Changes appear in the browser at once.", "The files would need another tool, such as webpack, or be sent one by one.",
       "Bundling: packing many files into a few. | Development server: shows the site on your own computer. | Build: making the finished files.", "It removes types but does not check them. Variables that start with VITE_ are visible to everyone.", "Something that works while developing and not in the finished build.", keys="js:vite", files=r"(^|/)vite\.config\.\w+$"),
    _t("webpack", "webpack", "tool", "build", "It packs the many files of a website into a few that load quickly.", "A configurable module bundler for JavaScript.", "It can handle every kind of file through extensions.", "The browser would load every file separately, or a newer tool such as Vite would be used.",
       "Bundling: packing many files into a few. | Loader: teaches webpack a kind of file.", "What ends up in the result depends entirely on its settings.", "Very large bundles that nobody has looked at.", keys="js:webpack", files=r"(^|/)webpack\.[\w.]*\.?js$|(^|/)webpack\.config\.\w+$"),
    _t("esbuild", "esbuild", "tool", "build", "A very fast tool that packs JavaScript files.", "A bundler and minifier written in Go.", "Building takes moments.", "A slower tool would be used.", "Bundling: packing many files into a few. | Minify: making files smaller.", "It removes types without checking them.", "Relying on it to find mistakes in types.", keys="js:esbuild"),
    _t("rollup", "Rollup", "tool", "build", "It packs JavaScript files, mainly for libraries.", "A module bundler built around ES modules and tree shaking.", "The result holds only what is used.", "Another bundler would be used.", "Bundling: packing many files into a few. | Tree shaking: leaving out code that nobody uses.", "It needs plugins for older kinds of modules.", "Libraries packed in twice.", keys="js:rollup,@rollup", files=r"(^|/)rollup\.config\.\w+$"),
    _t("babel", "Babel", "tool", "build", "It translates new JavaScript into older JavaScript that more browsers understand.", "A JavaScript compiler made of plugins.", "New ways of writing can be used at once.", "Code would have to be written for the oldest browser.", "Compiler: translates one language into another. | Preset: a ready-made set of rules.", "It changes the way of writing and does not add missing functions by itself.", "Missing functions in old browsers.", keys="js:@babel/core,@babel,babel-core", files=r"(^|/)(babel\.config\.\w+|\.babelrc(\.\w+)?)$"),
    _t("eslint", "ESLint", "tool", "quality", "It reads JavaScript code and points out likely mistakes and untidy places.", "A pluggable linter for JavaScript and TypeScript.", "The same rules hold for everybody, without discussion.", "Reviewers would have to notice such things themselves.", "Linter: a tool that looks for suspicious code. | Rule: one thing it looks for.", "It reads text and does not run the program.", "Rules that are switched off in so many places that they say nothing.", keys="js:eslint", files=r"(^|/)(\.eslintrc(\.\w+)?|eslint\.config\.\w+)$"),
    _t("prettier", "Prettier", "tool", "quality", "It gives all code the same layout by itself.", "An opinionated code formatter.", "Nobody has to discuss spaces and line breaks.", "Everyone would format in their own way.", "Formatter: a tool that changes only the layout of code.", "It does not look for mistakes.", "Large changes that contain nothing but layout.", keys="js:prettier", files=r"(^|/)(\.prettierrc(\.\w+)?|prettier\.config\.\w+)$"),
    _t("ruff", "Ruff", "tool", "quality", "It reads Python code and points out likely mistakes, very quickly.", "A Python linter and formatter written in Rust.", "One fast tool replaces several.", "Flake8, isort and Black would be used together.", "Linter: a tool that looks for suspicious code. | Formatter: gives code the same layout.", "It does not check types.", "Rules that are switched off and forgotten.", keys="py:ruff", files=r"(^|/)\.?ruff\.toml$"),
    _t("mypy", "mypy", "tool", "quality", "It checks the notes about kinds of values in Python code.", "A static type checker for Python.", "Mistakes in types show before the program runs.", "They would show when the line runs.", "Type hint: a note that says which kind of value is expected.", "Code without hints is hardly checked by default.", "Any, which switches checking off for all it touches.", keys="py:mypy", files=r"(^|/)\.?mypy\.ini$"),
    _t("tox", "tox", "tool", "build", "It runs the checks of a Python project under several versions of Python.", "An environment manager and test automation tool for Python.", "It shows that a library works for all its users.", "Each version would be tried by hand.", "Environment: a separate place with its own libraries.", "Each environment is separate, so the first run is slow.", "Environments that are out of date after a change of libraries.", keys="py:tox", files=r"(^|/)tox\.ini$"),
    _t("setuptools", "setuptools", "tool", "build", "It packs a Python project so that others can install it.", "The traditional build backend for Python packages.", "Nearly every Python tool understands it.", "Another build tool, such as Hatchling or Flit, would be used.", "Package: a project in a form that can be installed. | Wheel: the usual file format for that.", "Files that are not code are packed only when it is told so.", "A package that works in its folder and lacks files once installed.", keys="py:setuptools", files=r"(^|/)setup\.(py|cfg)$"),
    _t("poetry", "Poetry", "tool", "build", "It manages the libraries of a Python project and packs it.", "A dependency manager and build tool for Python with a lock file.", "Everyone gets the same versions.", "pip or uv would be used.", "Lock file: the exact versions that were installed. | Virtual environment: a separate place for the libraries of one project.", "The lock file is for this project and not for those who install the library.", "A lock file that does not fit pyproject.toml any more.", files=r"(^|/)poetry\.lock$"),
    _t("uv", "uv", "tool", "build", "A fast tool that installs the libraries of a Python project.", "A Python package and project manager written in Rust.", "Installing takes moments, and everyone gets the same versions.", "pip or Poetry would be used.", "Lock file: the exact versions that were installed. | Virtual environment: a separate place for the libraries of one project.", "The lock file holds only when it is used for installing.", "Running plain python instead of the one that belongs to the project.", files=r"(^|/)uv\.lock$"),
    _t("maven", "Maven", "tool", "build", "It fetches the libraries of a Java project, builds it and runs its tests.", "A declarative build tool with fixed phases, set up in pom.xml.", "Every Maven project is built in the same way.", "Gradle would be used, or everything would be compiled by hand.", "pom.xml: the file that describes the project. | Dependency: a library the project needs. | Plugin: adds a step to the build.", "When two libraries want different versions of a third, the nearest one wins, not the newest.", "A method that is missing because an older version won.", files=r"(^|/)pom\.xml$"),
    _t("gradle", "Gradle", "tool", "build", "It fetches the libraries of a project, builds it and runs its tests. Android projects use it.", "A programmable build tool with an incremental task graph.", "Builds can be shaped freely, and unchanged work is skipped.", "Maven would be used.", "Task: one step of the build. | Dependency: a library the project needs. | Wrapper: a script that fetches the right version of Gradle.", "When libraries want different versions, the newest wins by default.", "Build scripts that have become programs of their own.", files=r"(^|/)(build|settings)\.gradle(\.kts)?$"),
    _t("cargo", "Cargo", "tool", "build", "It fetches libraries for Rust, builds the program and runs its tests.", "Rust's build tool and package manager.", "Building, testing and publishing work the same in every Rust project.", "The compiler would be called by hand for each file.", "Crate: a package of Rust code. | Feature: a part that can be switched on. | Workspace: several crates in one repository.", "Features are added up over the whole build.", "A feature that is on only because another crate asked for it.", files=r"(^|/)Cargo\.toml$"),
    _t("go-modules", "Go modules", "tool", "build", "The list of libraries a Go program needs, with exact versions.", "Go's dependency system: go.mod and go.sum.", "Everyone builds with the same versions.", "Libraries would be copied into the project.", "Module: a set of Go packages with one version. | go.sum: numbers that show whether a library was changed.", "The lowest version that satisfies everyone is chosen.", "A major version that has to be part of the import path.", files=r"(^|/)go\.mod$"),
    _t("composer", "Composer", "tool", "build", "It fetches ready-made libraries for PHP.", "The dependency manager for PHP.", "One command installs what a project needs.", "Libraries would be copied by hand.", "Package: a published library. | Autoloading: files are loaded when a class in them is first used.", "Only composer.lock fixes the exact versions.", "Running update where install was meant.", files=r"(^|/)composer\.json$"),
    _t("bundler", "Bundler", "tool", "build", "It fetches ready-made libraries for Ruby.", "The dependency manager for Ruby gems.", "Everyone gets the same versions.", "Gems would be installed one by one.", "Gem: a packaged Ruby library. | Gemfile: the list of what a project needs.", "Only Gemfile.lock fixes the exact versions.", "Running a program without bundle exec and getting another version.", files=r"(^|/)Gemfile$"),
    _t("make", "Make", "tool", "build", "It gives short names to longer commands, such as make test.", "A build tool that runs recipes when their inputs are newer than their targets.", "Nobody has to remember the long commands.", "The commands would be typed by hand or kept in scripts.", "Target: the name of something to make. | Recipe: the commands that make it.", "It decides by the dates of files.", "A file with the same name as a target, and spaces where a tab is needed.", files=r"(^|/)(GNU)?[Mm]akefile$"),
    _t("github-actions", "GitHub Actions", "platform", "ci", "It runs checks by itself each time somebody uploads a change to GitHub.", "A CI/CD service driven by workflow files in .github/workflows.", "Mistakes are found before a change is accepted.", "Someone would have to run the checks on their own computer and remember to do so.", "Workflow: a list of steps that runs on an event. | Job: steps that run on one machine. | Continuous integration: every change is checked automatically.", "Each job starts on an empty machine.", "Secrets that a workflow gives to code from strangers.", files=r"(^|/)\.github/workflows/[^/]+\.ya?ml$"),
    _t("gitlab-ci", "GitLab CI", "platform", "ci", "It runs checks by itself each time somebody uploads a change to GitLab.", "A CI/CD service driven by .gitlab-ci.yml.", "Mistakes are found before a change is accepted.", "Someone would have to run the checks by hand.", "Pipeline: all steps that run for a change. | Stage: steps that may run together.", "Results are handed on only when they are declared.", "Jobs that depend on what an earlier one left behind.", files=r"(^|/)\.gitlab-ci\.ya?ml$"),
]

_PLATFORMS = [
    _t("docker", "Docker", "tool", "container", "It packs a program together with everything it needs, so that it runs the same on every computer.", "A tool for building images and running containers from them.", "“It works on my computer” stops being a problem.", "Everyone would install the right versions of everything by hand.",
       "Image: the packed program, ready to start. | Container: a running copy of an image. | Dockerfile: the recipe for an image.", "A container shares the core of the operating system with its host, so it separates less than a virtual machine. What is written inside is gone with the container.", "Data kept in a container, programs that run as administrator, and secrets left in a layer of the image.",
       "Like a shipping container: the crane does not need to know what is inside.", "", files=r"(^|/)(Dockerfile|Containerfile)(\.[\w-]+)?$|\.dockerfile$"),
    _t("docker-compose", "Docker Compose", "tool", "container", "It starts several packed programs together, such as a website and its database.", "A tool that runs a set of containers from one YAML file.", "One command starts the whole system on one computer.", "Each program would be started by hand, in the right order.",
       "Service: one of the programs that are started. | Volume: a place where data survives. | Network: lets services reach each other by name.", "depends_on waits for a start and not for readiness, unless a health check is used. It runs on one machine.", "A program that starts before its database can answer.", files=r"(^|/)(docker-)?compose(\.[\w-]+)?\.ya?ml$"),
    _t("kubernetes", "Kubernetes", "platform", "container", "It keeps many packed programs running on many computers and replaces those that stop.", "A container orchestrator that moves a cluster towards a declared state.", "A program stays available when a computer fails, and more copies can be started.", "People would start and move programs by hand.",
       "Pod: one or more containers that run together. | Deployment: says how many copies should run. | Service: one address for all copies.", "It keeps the declared state in the end and not at every moment. Pods can be stopped at any time.", "Missing limits for memory, and readiness checks that say yes too early.", keys="go:k8s.io py:kubernetes js:@kubernetes/client-node"),
    _t("helm", "Helm", "tool", "container", "It fills in and installs ready-made descriptions for Kubernetes.", "A package manager and template engine for Kubernetes.", "The same set-up can be used in several places with different values.", "The descriptions would be copied and changed by hand.", "Chart: a package of descriptions. | Values: the settings that are filled in.", "Templates are text, so a result can be invalid.", "Wrong indentation in the finished text.", files=r"(^|/)Chart\.yaml$"),
    _t("terraform", "Terraform", "tool", "infrastructure", "It sets up servers and other cloud services from a written description.", "A declarative infrastructure tool that compares configuration with a stored state.", "The set-up can be read, checked and repeated.", "People would click it together and forget how.", "Resource: one thing that is set up, such as a server. | Plan: a preview of what would change. | State: the file that remembers what exists.", "It knows only what is in its state. A run that fails half way leaves what was made so far.", "Changes made by hand beside it, and secrets that stand in the state file.", files=r"\.tf$"),
    _t("nginx", "nginx", "service", "web server", "A program that receives visitors of a website and passes them to the right place.", "A web server and reverse proxy.", "It sends files quickly and shields the program behind it.", "The program itself would have to receive all traffic.", "Reverse proxy: receives requests and passes them on. | Upstream: the program behind it.", "The way an address is matched follows its own order of rules.", "Limits for size and time that cut off uploads or slow answers.", images="nginx", files=r"(^|/)nginx[\w.-]*\.conf$"),
    _t("prometheus", "Prometheus", "service", "monitoring", "It asks programs regularly for numbers, such as how many requests they had, and remembers them.", "A monitoring system that pulls metrics into a time series database.", "Problems can be seen before people complain.", "Nobody would know how a program is doing.", "Metric: a number that is measured over time. | Label: splits a metric, for example by address.", "It sees samples and not every event.", "Labels with very many values, which use up its memory.", keys="py:prometheus-client,prometheus_client js:prom-client go:github.com/prometheus/client_golang jvm:io.micrometer rs:prometheus", images="prometheus"),
    _t("grafana", "Grafana", "service", "monitoring", "It draws charts from the numbers that other programs collect.", "A dashboard and alerting tool for many data sources.", "One look shows how a system is doing.", "People would have to read raw numbers.", "Dashboard: a page of charts. | Data source: where the numbers come from.", "It shows what is measured and nothing else.", "Charts whose averages hide the slow cases.", images="grafana"),
    _t("opentelemetry", "OpenTelemetry", "library", "monitoring", "It records the way of a request through several programs.", "A vendor-neutral standard for traces, metrics and logs.", "It shows where time is lost.", "Each program would only know its own part.", "Trace: the whole way of one request. | Span: one step on that way.", "Often only a part of all requests is recorded.", "A way that breaks off because the identifier was not passed on.", keys="py:opentelemetry-api,opentelemetry-sdk,opentelemetry js:@opentelemetry go:go.opentelemetry.io jvm:io.opentelemetry"),
    _t("sentry", "Sentry", "service", "monitoring", "It collects the errors that happen to real users and tells the developers.", "An error tracking service.", "Developers learn of errors without anyone writing to them.", "Errors would be hidden in log files.", "Event: one error with the details around it. | Release: the version in which it happened.", "It sends details to another company unless it is run by oneself.", "Personal data that is sent along with an error.", keys="py:sentry-sdk,sentry_sdk js:@sentry go:github.com/getsentry/sentry-go jvm:io.sentry rb:sentry-ruby,sentry-rails php:sentry"),
    _t("aws", "Amazon Web Services", "platform", "cloud", "Computers, storage and other services that Amazon rents out over the internet.", "A cloud platform, used here through one of its libraries.", "Nobody has to buy and look after their own machines.", "The project would run its own servers or use another cloud.", "Bucket: a place for files in the cloud. | Region: where the machines stand. | Role: says what a program may do.", "Calls go over the network and can fail or be limited, so they are repeated.", "Permissions that are far too wide, and keys written into code.", keys="py:boto3,botocore,aioboto3 js:aws-sdk,@aws-sdk go:github.com/aws/aws-sdk-go,github.com/aws/aws-sdk-go-v2 jvm:software.amazon.awssdk,com.amazonaws rb:aws-sdk,aws-sdk-s3 php:aws net:awssdk rs:aws-sdk-s3,aws-config"),
    _t("google-cloud", "Google Cloud", "platform", "cloud", "Computers, storage and other services that Google rents out over the internet.", "A cloud platform, used here through one of its libraries.", "Nobody has to look after their own machines.", "The project would run its own servers or use another cloud.", "Project: the account that services belong to. | Service account: the identity of a program.", "Calls go over the network and can fail.", "Key files that end up in the repository.", keys="py:google.cloud,google-cloud-storage,google-cloud-bigquery,google-cloud-pubsub js:@google-cloud go:cloud.google.com/go jvm:com.google.cloud"),
    _t("azure", "Microsoft Azure", "platform", "cloud", "Computers, storage and other services that Microsoft rents out over the internet.", "A cloud platform, used here through one of its libraries.", "Nobody has to look after their own machines.", "The project would run its own servers or use another cloud.", "Resource group: services that belong together. | Managed identity: a sign-in for programs without a password.", "Calls go over the network and can fail.", "Connection strings that are kept in code.", keys="py:azure,azure-identity,azure-storage-blob js:@azure go:github.com/azure/azure-sdk-for-go jvm:com.azure net:azure"),
    _t("firebase", "Firebase", "platform", "cloud", "Ready-made services from Google for apps, such as sign-in and a database.", "A backend platform with authentication, Firestore, hosting and messaging.", "An app needs no server of its own.", "The project would write and run a server.", "Firestore: its database. | Security rules: say who may read or write what.", "Data is protected by rules, because apps talk to it directly.", "Rules that let everybody read and write.", keys="py:firebase-admin,firebase_admin js:firebase,firebase-admin jvm:com.google.firebase dart:firebase_core"),
    _t("supabase", "Supabase", "platform", "cloud", "A ready-made database with sign-in and storage for apps.", "A backend platform around PostgreSQL with row-level security.", "An app can use a real database without its own server.", "The project would write and run a server.", "Row-level security: rules in the database that say who may see which row.", "Whoever has the public key can reach every table without such rules.", "A table on which the rules were not switched on.", keys="js:@supabase py:supabase dart:supabase_flutter"),
    _t("stripe", "Stripe", "service", "payment", "A company that takes payments. The program tells it how much to charge, and Stripe deals with the card.", "A payment API with tokens, webhooks and idempotency keys.", "Card numbers never have to pass through one's own program.", "The project would need a contract with a bank and strict security checks.", "Token: a stand-in for a card. | Charge: one payment. | Webhook: a message from Stripe when something has happened.", "The final result can arrive later through a webhook. A repeated request charges again unless it carries an idempotency key.", "A payment that succeeds while saving the order fails, and webhooks that are not checked.", "Like the card terminal in a shop: the shop learns that you have paid and not your card number.", "py:stripe js:stripe,@stripe go:github.com/stripe/stripe-go jvm:com.stripe rb:stripe php:stripe net:stripe.net"),
    _t("sendgrid", "SendGrid", "service", "mail", "A company that sends e-mail for programs.", "An e-mail delivery API.", "Mail arrives more reliably than from one's own server.", "The project would run a mail server.", "Template: a prepared mail with gaps. | Bounce: a mail that could not be delivered.", "Accepted does not mean delivered.", "Assuming that a mail has arrived.", keys="py:sendgrid js:@sendgrid go:github.com/sendgrid/sendgrid-go jvm:com.sendgrid"),
    _t("twilio", "Twilio", "service", "message", "A company that sends text messages and makes calls for programs.", "A communications API for SMS, voice and more.", "A program can reach people by phone.", "A contract with a phone company would be needed.", "Webhook: a message to your program when something has happened.", "Accepted does not mean delivered.", "Costs caused by strangers who trigger messages.", keys="py:twilio js:twilio jvm:com.twilio.sdk"),
    _t("openai", "OpenAI API", "service", "language model", "A service that writes and understands text. The program sends a text and receives an answer.", "A hosted API for language models.", "A program can work with ordinary language.", "The project would run a model of its own or do without.", "Prompt: the text that is sent. | Token: a piece of a word, by which use is counted.", "Answers can differ each time and can be wrong.", "Trusting an answer without a check, and text from strangers that is taken as an instruction.", keys="py:openai js:openai"),
    _t("nodemailer", "Nodemailer", "library", "mail", "It sends e-mail from a JavaScript program.", "An SMTP client library for Node.js.", "Sending mail takes a few lines.", "The mail protocol would have to be spoken directly.", "SMTP: the way in which mail servers talk. | Transport: the way by which mail leaves.", "Accepted by the server does not mean delivered.", "Sending while a visitor waits.", keys="js:nodemailer"),
]

_LIBRARIES = [
    _t("requests", "Requests", "library", "client", "It lets a Python program fetch something from a web address.", "A synchronous HTTP client for Python.", "A request takes one readable line.", "Python's own, more cumbersome functions or HTTPX would be used.", "Request: asking an address for something. | Status code: a number that says how it went, such as 200 or 404.", "There is no time limit unless one is given. A status such as 500 is not an error by itself.", "A program that hangs because a time limit is missing.", keys="py:requests"),
    _t("httpx", "HTTPX", "library", "client", "It lets a Python program fetch something from web addresses, also several at once.", "A Python HTTP client with synchronous and asynchronous interfaces.", "It fits programs that wait for many things.", "Requests or aiohttp would be used.", "Request: asking an address for something. | Client: keeps connections open for the next request.", "It has a time limit of five seconds by default and does not follow redirects by itself.", "A new client for every request.", keys="py:httpx"),
    _t("axios", "axios", "library", "client", "It fetches data from web addresses for a JavaScript program.", "A promise-based HTTP client for browsers and Node.js.", "Errors, time limits and shared settings are simple.", "The built-in fetch would be used.", "Request: asking an address for something. | Interceptor: code that sees every request or answer.", "An answer such as 404 counts as an error, unlike with fetch.", "No time limit unless one is set.", keys="js:axios"),
    _t("graphql", "GraphQL", "library", "api", "A way to ask a server for exactly the fields you need, in one question.", "A typed query language and runtime for APIs.", "A page gets all it needs with one request and nothing more.", "Several fixed addresses would each return their own set of fields.", "Schema: says what can be asked. | Query: a question. | Resolver: the function that provides one field.", "Every field can cause work of its own. Errors usually arrive with status 200.", "One database query for each item of a list, and questions that are far too deep.", keys="js:graphql,@apollo/server,@apollo/client,apollo-server py:graphene,strawberry-graphql,graphql-core go:github.com/99designs/gqlgen,github.com/graphql-go/graphql jvm:com.graphql-java rb:graphql", files=r"\.(graphql|gql)$"),
    _t("grpc", "gRPC", "library", "api", "A way for programs to call functions in other programs over the network.", "A remote procedure call framework on HTTP/2 with Protocol Buffers.", "Both sides share one exact description of what can be called.", "Web addresses with JSON would be used.", "Service: a group of functions that can be called. | Stub: the generated code on the calling side. | Deadline: how long a caller waits.", "There is no deadline by default. Browsers need a proxy in between.", "Calls without a deadline that pile up.", keys="py:grpcio js:@grpc/grpc-js go:google.golang.org/grpc jvm:io.grpc rs:tonic net:grpc"),
    _t("protobuf", "Protocol Buffers", "library", "format", "A compact form for data that programs send each other, described in one file.", "A binary serialisation format with a schema and generated code.", "Messages are small and have a fixed description.", "JSON would be used.", "Message: a record with numbered fields. | Field number: identifies a field, instead of its name.", "Old and new versions understand each other only while field numbers are never reused.", "A number that is used again for another field.", keys="py:protobuf js:protobufjs,google-protobuf go:google.golang.org/protobuf,github.com/golang/protobuf jvm:com.google.protobuf rs:prost", files=r"\.proto$"),
    _t("socketio", "Socket.IO", "library", "api", "It keeps a line open between a page and the server, so that both can send at any time.", "A library for bidirectional events over WebSocket with fallbacks.", "New messages appear without asking for them again and again.", "The page would have to ask the server every few seconds.", "WebSocket: a connection that stays open. | Event: a named message.", "By default a message arrives at most once. Several servers need something that connects them.", "Messages missed while the connection was down.", keys="js:socket.io,socket.io-client py:python-socketio,flask-socketio"),
    _t("jwt", "JSON Web Tokens", "library", "auth", "A signed note that says who someone is. The server can check it without looking anything up.", "Signed, self-contained tokens as defined in RFC 7519.", "Several servers can check a sign-in without a shared list.", "The server would keep a list of everyone who is signed in.", "Token: a text that proves a sign-in. | Signature: shows that nobody changed it. | Expiry: when it stops being valid.", "It is signed and not hidden: anybody can read it. It stays valid until it expires.", "Accepting a token without checking its signature or method, and having no way to withdraw one.", "Like a festival wristband: the guard looks at the band and does not call the office.", "py:pyjwt,python-jose,jose,jwt js:jsonwebtoken,jose go:github.com/golang-jwt/jwt,github.com/dgrijalva/jwt-go jvm:io.jsonwebtoken,com.auth0 rb:jwt php:firebase/php-jwt,tymon/jwt-auth rs:jsonwebtoken net:system.identitymodel.tokens.jwt"),
    _t("passport", "Passport", "library", "auth", "It checks who someone is, for websites in JavaScript, with a password or an account elsewhere.", "Authentication middleware for Node.js with interchangeable strategies.", "One way to sign in can be exchanged for another.", "Every way to sign in would be written by hand.", "Strategy: one way to sign in. | Session: remembers who is signed in.", "It says who someone is and not what they may do.", "Addresses that were forgotten when checks were added.", keys="js:passport,@nestjs/passport"),
    _t("spring-security", "Spring Security", "framework", "auth", "It decides who may use which part of a Java program.", "Authentication and authorisation for Spring through a chain of filters.", "Sign-in and permissions are checked in one place, before any other code.", "Every controller would have to check by itself.", "Filter: a step that each request passes. | Authentication: finding out who someone is. | Authorisation: deciding what they may do.", "The first rule that fits an address decides.", "A wide rule that stands before a strict one.", keys="jvm:org.springframework.security,org.springframework.boot:spring-boot-starter-security"),
    _t("bcrypt", "bcrypt", "library", "auth", "It turns a password into a form that cannot be turned back, so it can be stored.", "A deliberately slow password hashing function with a built-in salt.", "Stolen data does not reveal the passwords.", "Another slow method, such as Argon2, would be needed. Storing passwords as they are would be dangerous.", "Hash: a result that cannot be turned back. | Salt: a random addition, so that equal passwords look different.", "Only the first 72 bytes of a password count.", "A cost that was set years ago and is now too low.", keys="py:bcrypt js:bcrypt,bcryptjs go:golang.org/x/crypto/bcrypt rb:bcrypt rs:bcrypt"),
    _t("cryptography", "cryptography", "library", "auth", "It locks and unlocks data with keys, for Python programs.", "A Python library with safe recipes and low-level cryptographic primitives.", "Well-tested code does what nobody should write alone.", "Nothing should be written by hand in its place; another tested library would be used.", "Encryption: making data unreadable without a key. | Key: the secret that unlocks it.", "The low-level part, named hazmat, does not protect against wrong use.", "A key that is stored beside what it protects.", keys="py:cryptography"),
    _t("pydantic", "Pydantic", "library", "validation", "It checks that data has the expected shape, for example that an age is a number.", "Data validation and settings for Python based on type hints.", "Wrong data is refused at the door with a clear message.", "Every function would have to check its data itself.", "Model: a class that describes the expected fields. | Validation: checking and converting data.", "By default it converts what it can, so the text 5 becomes the number 5. Changes after creation are not checked.", "Differences between versions 1 and 2.", "Like a form with fixed fields that is handed back when something is missing.", "py:pydantic,pydantic-settings"),
    _t("zod", "Zod", "library", "validation", "It checks that data has the expected shape, for TypeScript programs.", "A schema validation library that infers static types.", "Data from outside is really checked, and its type comes for free.", "Types would be claimed and never checked.", "Schema: a description of the expected data. | Parse: check the data and give it back, or raise an error.", "Unknown fields are removed by default.", "Declaring a type beside the schema that then differs from it.", keys="js:zod"),
    _t("numpy", "NumPy", "library", "numbers", "It calculates with very many numbers at once in Python.", "N-dimensional arrays and vectorised operations for Python.", "One line does for a million numbers what a loop would do slowly.", "Plain Python would take far longer.", "Array: a block of numbers of one kind. | Vectorised: working on all numbers at once.", "Whole numbers overflow silently. Slices share memory with the original.", "Changing a slice and with it the original.", keys="py:numpy"),
    _t("pandas", "pandas", "library", "numbers", "It works with tables in Python, much like a spreadsheet.", "Labelled data frames for Python.", "Sorting, filtering and adding up tables takes few lines.", "Loops over rows would be written by hand.", "Data frame: a table with named columns. | Index: the labels of the rows.", "Everything is held in memory.", "Assigning to a part of a table that turns out to be a copy.", keys="py:pandas"),
    _t("pytorch", "PyTorch", "library", "machine learning", "A toolbox for programs that learn from examples.", "A tensor library with automatic differentiation and GPU support.", "New kinds of learning programs can be tried quickly.", "TensorFlow or JAX would be used.", "Tensor: a block of numbers. | Model: the part that learns. | Training: adjusting a model with examples.", "Results differ slightly between machines unless that is prevented.", "Forgetting to switch from training to use, and running out of memory.", keys="py:torch"),
    _t("tensorflow", "TensorFlow", "library", "machine learning", "A toolbox from Google for programs that learn from examples.", "A machine learning framework, mostly used through Keras.", "Models can run on servers, phones and in browsers.", "PyTorch or JAX would be used.", "Tensor: a block of numbers. | Model: the part that learns. | Training: adjusting a model with examples.", "Functions that are turned into graphs run their Python parts only once.", "Data of a shape the model does not expect.", keys="py:tensorflow,keras"),
    _t("scikit-learn", "scikit-learn", "library", "machine learning", "Ready-made methods that find patterns in tables.", "Classical machine learning for Python with one common interface.", "Methods can be exchanged by changing one line.", "The methods would be written by hand.", "Model: the part that learns. | Fit and predict: learn from examples, then judge new ones.", "It assumes that data fits into memory.", "Preparing data with knowledge of the test part, which makes results look too good.", keys="py:scikit-learn,sklearn"),
    _t("click", "Click", "library", "cli", "It helps to write programs that are used by typing commands.", "A Python library for command line interfaces built from decorators.", "Options, help texts and error messages come almost for free.", "Python's own argparse would be used.", "Command: something a person can type. | Option: a setting that starts with two dashes. | Argument: a value a command needs.", "It ends the program itself after a command, unless told not to.", "Calling a command like an ordinary function.", keys="py:click"),
    _t("typer", "Typer", "library", "cli", "It turns Python functions into commands that people can type.", "A command line library based on Click and type hints.", "A function with type hints is already a command.", "Click or argparse would be used.", "Command: something a person can type. | Option: a setting that starts with two dashes.", "It follows the rules of Click underneath.", "A default value that turns an argument into an option.", keys="py:typer"),
    _t("clap", "clap", "library", "cli", "It reads what a person typed after the name of a Rust program.", "A command line argument parser for Rust.", "Options, help and error messages fit together.", "The text would be taken apart by hand.", "Flag: a switch such as --verbose. | Argument: a value a command needs.", "It makes the program larger and slower to build.", "Two options with the same short letter, which shows when it runs.", keys="rs:clap"),
    _t("cobra", "Cobra", "library", "cli", "It helps to write programs in Go that are used by typing commands.", "A Go library for command line programs with subcommands.", "Commands, help and completion have one structure.", "Go's own flag package would be used.", "Command: something a person can type. | Flag: a switch such as --verbose.", "Commands are usually kept in package variables.", "State in those variables that stays between tests.", keys="go:github.com/spf13/cobra"),
    _t("serde", "Serde", "library", "format", "It turns values in Rust into text such as JSON, and back.", "A serialisation framework for Rust with derived implementations.", "One mark on a type is enough.", "Reading and writing would be written by hand.", "Serialise: turn a value into text or bytes. | Derive: let the compiler write the code.", "Unknown fields are ignored by default.", "A field renamed in code, which changes the format as well.", keys="rs:serde,serde_json,serde_derive"),
    _t("tokio", "Tokio", "library", "runtime", "It lets a Rust program wait for many things at once.", "An asynchronous runtime for Rust with tasks, timers and I/O.", "Thousands of connections need only a few threads.", "Each connection would need its own thread.", "Task: a piece of work that can pause. | Runtime: the part that runs tasks while others wait.", "A task gives way only at an await.", "Blocking work inside a task, which holds up others.", keys="rs:tokio"),
    _t("lodash", "Lodash", "library", "helper", "Many small helpers for lists and objects in JavaScript.", "A utility library for JavaScript.", "Common steps have a tested name.", "Newer JavaScript can do much of it by itself.", "Debounce: wait until something has stopped happening. | Deep copy: a copy that shares nothing.", "Many functions treat missing values as empty, silently.", "The whole library in a page that needs one function.", keys="js:lodash,lodash-es"),
    _t("lombok", "Lombok", "library", "helper", "It writes repetitive parts of Java classes by itself.", "A Java annotation processor that generates accessors, constructors and more.", "Classes become much shorter.", "The code would be written by hand, or records would be used.", "Annotation: a mark that starts with @. | Getter and setter: methods that read or change one field.", "The generated code cannot be seen in the source.", "Generated comparison methods on database entities.", keys="jvm:org.projectlombok,lombok"),
    _t("jackson", "Jackson", "library", "format", "It turns Java objects into JSON text, and back.", "A JSON processor for Java.", "Data can be sent and read without extra code.", "Reading and writing would be written by hand.", "JSON: a common text form for data. | Mapper: turns objects into text and back.", "Used alone it refuses unknown fields; Spring Boot switches that off.", "Two objects that refer to each other, which never ends.", keys="jvm:com.fasterxml.jackson,tools.jackson"),
    _t("react-hook-form", "React Hook Form", "library", "interface", "It looks after the fields of a form on a React page.", "A form library for React based on uncontrolled inputs.", "Large forms stay quick, and checks are simple.", "Each field would be tracked by hand.", "Field: one place for input. | Validation: checking what was typed.", "Checks in the browser do not protect the server.", "Fields that lose their value when they are hidden.", keys="js:react-hook-form"),
]

TECHNOLOGIES: dict[str, Technology] = {t.id: t for part in (_LANGUAGES, _SERVER, _INTERFACE, _DATA, _TOOLS, _PLATFORMS, _LIBRARIES) for t in part}
OF_LANGUAGE = {x: x for x in TECHNOLOGIES} | {"jsx": "javascript", "tsx": "typescript"}  # language of a file -> entry
# The first part of a connection string -> entry
SCHEMES = {"postgres": "postgresql", "postgresql": "postgresql", "mysql": "mysql", "mariadb": "mariadb", "sqlite": "sqlite", "mongodb": "mongodb", "mongodb+srv": "mongodb", "redis": "redis", "rediss": "redis", "amqp": "rabbitmq", "amqps": "rabbitmq",
           "h2": "h2", "sqlserver": "sqlserver", "mssql": "sqlserver", "kafka": "kafka", "nats": "nats"}
ECOSYSTEM = {"python": "py", "javascript": "js", "jsx": "js", "typescript": "js", "tsx": "js", "vue": "js", "svelte": "js", "java": "jvm", "kotlin": "jvm", "scala": "jvm", "go": "go", "rust": "rs", "ruby": "rb", "php": "php", "csharp": "net", "dart": "dart"}


def _index() -> dict[tuple[str, str], str]:
    return {name: t.id for t in TECHNOLOGIES.values() for name in t.names}


_BY_NAME = _index()


_FORMAT_ONLY = re.compile(r"mongo-driver(/v\d+)?/bson")  # the format of MongoDB without its database


def _normal(eco: str, name: str) -> str:
    name = name.strip().lower()
    if eco == "php":
        name = name.replace("\\", "/")
    if eco == "rs":
        name = name.replace("::", ".")
    return name


@lru_cache(maxsize=50_000)
def by_package(eco: str, name: str) -> Technology | None:
    """The technology that a package or an import belongs to. The longest known name that it starts with decides."""
    name = _normal(eco, name)
    if _FORMAT_ONLY.search(name):
        return None
    for end in range(len(name), 0, -1):
        if end == len(name) or name[end] in "/.:":
            hit = _BY_NAME.get((eco, name[:end])) or (_BY_NAME.get((eco, name[:end].replace("_", "-"))) if eco in ("py", "rs") else None)
            if hit:
                return TECHNOLOGIES[hit]
    return None


@lru_cache(maxsize=2000)
def by_image(image: str) -> Technology | None:
    """The technology in a container image: ``docker.io/library/postgres:16-alpine`` is PostgreSQL."""
    name = image.strip().lower().split("@")[0]
    name = name.rsplit("/", 1)[-1].split(":")[0]
    return next((t for t in TECHNOLOGIES.values() if name in t.images.split()), None)


_FILES = [(t.id, re.compile(t.files)) for t in TECHNOLOGIES.values() if t.files]


def by_file(path: str) -> list[Technology]:
    """Technologies that a file belongs to by its name, such as a Dockerfile."""
    return [TECHNOLOGIES[i] for i, rx in _FILES if rx.search(path)]


_SCHEME = re.compile(r"(?<![\w.])(?:jdbc:)?(postgres(?:ql)?|mysql|mariadb|sqlite|mongodb(?:\+srv)?|rediss?|amqps?|h2|sqlserver|mssql|nats)(?:\+\w+)?:(?=//|mem:|file:|tcp:)", re.I)


def in_address(line: str) -> str:
    """The id of the database that a connection string on a line names. Empty when there is none."""
    m = _SCHEME.search(line)
    return SCHEMES[m[1].lower()] if m else ""


def told(t: Technology, level: str) -> dict:
    """What is generally known about a technology, for one level. Each level answers other questions."""
    terms = [{"term": a, "text": b} for a, b in t.concepts]
    if level == "beginner":
        return {"what": t.plain, "analogy": t.analogy, "why": t.why, "without": t.without, "concepts": terms}
    if level == "learner":
        return {"what": f"{t.plain} In technical words: {t.exact[:1].lower() + t.exact[1:] if t.exact[1:2].islower() or t.exact[1:2] == ' ' else t.exact}", "analogy": t.analogy, "why": t.why, "without": t.without, "concepts": terms}
    if level == "intermediate":
        return {"what": t.exact, "analogy": "", "why": t.why, "without": t.without, "concepts": [*terms[:2], {"term": "Worth knowing", "text": t.limits}]}
    rows = [{"term": "Guarantees and limits", "text": t.limits}, {"term": "How it usually fails", "text": t.fails}]
    if level == "advanced":
        return {"what": t.exact, "analogy": "", "why": t.why, "without": "", "concepts": rows}
    return {"what": t.exact, "analogy": "", "why": "", "without": "", "concepts": rows[::-1]}


__all__ = ["ECOSYSTEM", "LEVELS", "OF_LANGUAGE", "SCHEMES", "TECHNOLOGIES", "Technology", "by_file", "by_image", "by_package", "in_address", "told"]
