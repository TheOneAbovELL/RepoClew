"""Language registry: identification, grammar tables and an honest capability record.

Adding a language means adding one ``Language`` entry (and, only when its imports
need special handling, a function in ``imports.py``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import notebooks
from .templates import HOSTS, SUFFIXES

CAPABILITIES = ("identification", "syntax", "ast", "symbols", "definitions", "references",
                "dependencies", "calls", "frameworks", "explanations")

FULL, PARTIAL, NONE, NA = "full", "partial", "none", "na"  # "na": the language has no such thing, so there is nothing to support


def caps(level: str = "code", **over: str) -> dict[str, str]:
    """Capability presets. ``code`` = heuristic cross-file resolution, never claimed as full."""
    base = dict.fromkeys(CAPABILITIES, NONE)
    base["identification"] = FULL
    if level != "text":
        base |= {"syntax": FULL, "ast": FULL}
    if level == "code":
        base |= {"symbols": FULL, "definitions": PARTIAL, "references": PARTIAL, "dependencies": FULL,
                 "calls": PARTIAL, "explanations": FULL}
    elif level == "data":  # nothing in it is called, and no web framework reads it
        base |= {"symbols": FULL, "definitions": PARTIAL, "references": PARTIAL, "dependencies": NA, "calls": NA, "frameworks": NA, "explanations": PARTIAL}
    elif level == "text":
        base |= dict.fromkeys(CAPABILITIES[1:], NA) | {"explanations": PARTIAL}
    return base | over


@dataclass(frozen=True)
class Language:
    id: str
    name: str
    group: str
    extensions: tuple[str, ...] = ()
    filenames: tuple[str, ...] = ()
    grammar: str | None = None
    monaco: str = "plaintext"
    capabilities: dict[str, str] = field(default_factory=caps)
    functions: dict[str, str] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    calls: tuple[str, ...] = ()
    notes: str = ""


_JS_FUNCS = {"function_declaration": "function", "generator_function_declaration": "function",
             "method_definition": "method"}
_JS_CALLS = ("call_expression", "new_expression", "jsx_opening_element", "jsx_self_closing_element")
_TS_FUNCS = _JS_FUNCS | {"abstract_method_signature": "method", "method_signature": "method",
                         "function_signature": "function"}
_TS_TYPES = {"class_declaration": "class", "abstract_class_declaration": "class", "interface_declaration": "interface",
             "type_alias_declaration": "type", "enum_declaration": "enum"}

LANGUAGES: list[Language] = [
    # Web
    Language("html", "HTML", "Web", (".html", ".htm", ".xhtml"), grammar="html", monaco="html",
             capabilities=caps("data", dependencies=FULL, calls=NONE)),
    Language("css", "CSS", "Web", (".css",), grammar="css", monaco="css", capabilities=caps("data", dependencies=PARTIAL),
             notes="Custom properties, animations and classes are linked to the places that use them."),
    Language("scss", "SCSS", "Web", (".scss", ".sass", ".less"), grammar="scss", monaco="scss",
             capabilities=caps(syntax=PARTIAL, ast=PARTIAL, frameworks=NA, explanations=PARTIAL),
             notes="Variables, mixins, functions and placeholders through @use, @forward and @import. Less and indented Sass are read from their text."),
    Language("javascript", "JavaScript", "Web", (".js", ".mjs", ".cjs"), grammar="javascript", monaco="javascript",
             capabilities=caps(frameworks=PARTIAL), functions=_JS_FUNCS, types={"class_declaration": "class"}, calls=_JS_CALLS,
             notes="Express, Hono, Fastify and Koa style routes with mounted routers, fetch/axios calls, Mongoose and Sequelize models."),
    Language("jsx", "JSX", "Web", (".jsx",), grammar="javascript", monaco="javascript", capabilities=caps(frameworks=PARTIAL),
             functions=_JS_FUNCS, types={"class_declaration": "class"}, calls=_JS_CALLS, notes="React component rendering is tracked."),
    Language("typescript", "TypeScript", "Web", (".ts", ".mts", ".cts"), grammar="typescript", monaco="typescript",
             capabilities=caps(frameworks=PARTIAL), functions=_TS_FUNCS, types=_TS_TYPES, calls=_JS_CALLS,
             notes="Express, NestJS and Next.js routes, TypeORM entities. Declared types guide calls, but no type checker is run."),
    Language("tsx", "TSX", "Web", (".tsx",), grammar="tsx", monaco="typescript", capabilities=caps(frameworks=PARTIAL),
             functions=_TS_FUNCS, types=_TS_TYPES, calls=_JS_CALLS, notes="React component rendering is tracked."),
    Language("astro", "Astro", "Web", (".astro",), grammar="astro", monaco="html",
             capabilities=caps(frameworks=PARTIAL, explanations=PARTIAL),
             notes="The script at the top and the template, with the components it shows. Pages and endpoints have addresses."),
    Language("vue", "Vue", "Web", (".vue",), grammar="vue", monaco="html",
             capabilities=caps(frameworks=PARTIAL, explanations=PARTIAL),
             notes="Script and template, with the components it shows. Nuxt pages have addresses."),
    Language("svelte", "Svelte", "Web", (".svelte",), grammar="svelte", monaco="html",
             capabilities=caps(frameworks=PARTIAL, explanations=PARTIAL),
             notes="Script and markup, with the components it shows. SvelteKit pages and endpoints have addresses."),
    # Backend
    Language("python", "Python", "Backend", (".py", ".pyi", ".pyw"), ("SConstruct", "SConscript", "wscript"), grammar="python", monaco="python",
             capabilities=caps(frameworks=PARTIAL), functions={"function_definition": "function"},
             types={"class_definition": "class"}, calls=("call",),
             notes="FastAPI, Flask and Django routes with prefixes; SQLAlchemy and Django models. getattr and other reflection stay inferred or unresolved."),
    Language("java", "Java", "Backend", (".java",), grammar="java", monaco="java", capabilities=caps(frameworks=PARTIAL),
             functions={"method_declaration": "method", "constructor_declaration": "constructor"},
             types={"class_declaration": "class", "interface_declaration": "interface", "enum_declaration": "enum",
                    "record_declaration": "record", "annotation_type_declaration": "interface"},
             calls=("method_invocation", "object_creation_expression"), notes="Spring and JAX-RS routes, JPA entities, injected fields and constructors. Overloads are chosen by argument count."),
    Language("go", "Go", "Backend", (".go",), grammar="go", monaco="go", capabilities=caps(frameworks=PARTIAL),
             functions={"function_declaration": "function", "method_declaration": "method", "method_elem": "method"}, types={"type_spec": "type"},
             calls=("call_expression",), notes="net/http, Gin, Echo, Chi and gorilla/mux routes with groups. Interfaces are matched by their methods."),
    Language("php", "PHP", "Backend", (".php", ".phtml"), grammar="php", monaco="php", capabilities=caps(frameworks=PARTIAL),
             functions={"function_definition": "function", "method_declaration": "method"},
             types={"class_declaration": "class", "interface_declaration": "interface", "trait_declaration": "trait",
                    "enum_declaration": "enum"},
             calls=("function_call_expression", "member_call_expression", "nullsafe_member_call_expression",
                    "scoped_call_expression", "object_creation_expression"), notes="Laravel routes with groups and resources, Eloquent queries."),
    Language("ruby", "Ruby", "Backend", (".rb", ".rake", ".gemspec", ".ru"), ("Rakefile", "Gemfile", "Guardfile", "Podfile", "Vagrantfile"), grammar="ruby", monaco="ruby",
             capabilities=caps(frameworks=PARTIAL), functions={"method": "method", "singleton_method": "method"},
             types={"class": "class", "module": "module"}, calls=("call",), notes="Rails routes with resources and namespaces, Active Record models."),
    Language("csharp", "C#", "Backend", (".cs",), grammar="csharp", monaco="csharp", capabilities=caps(frameworks=PARTIAL),
             functions={"method_declaration": "method", "constructor_declaration": "constructor",
                        "local_function_statement": "function"},
             types={"class_declaration": "class", "interface_declaration": "interface", "struct_declaration": "struct",
                    "record_declaration": "record", "enum_declaration": "enum"},
             calls=("invocation_expression", "object_creation_expression"), notes="ASP.NET attribute and minimal API routes, registered services, Entity Framework sets."),
    Language("elixir", "Elixir", "Backend", (".ex", ".exs"), ("mix.lock",), grammar="elixir", monaco="elixir",
             capabilities=caps(frameworks=PARTIAL, explanations=PARTIAL),
             notes="Phoenix routes with scopes, resources and pipelines, Ecto schemas and queries, plugs. Macros are not expanded."),
    Language("solidity", "Solidity", "Backend", (".sol",), grammar="solidity", monaco="sol",
             capabilities=caps(frameworks=NA, explanations=PARTIAL),
             notes="Contracts, interfaces, libraries, modifiers and events, with inheritance. Assembly blocks are not read."),
    # Systems
    Language("c", "C", "Systems", (".c", ".h"), grammar="c", monaco="c", capabilities=caps(symbols=PARTIAL),
             functions={"function_definition": "function"},
             types={"struct_specifier": "struct", "enum_specifier": "enum", "union_specifier": "struct"},
             calls=("call_expression",), notes="The preprocessor is not run; macros are not expanded."),
    Language("cpp", "C++", "Systems", (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx", ".ipp"), grammar="cpp", monaco="cpp",
             capabilities=caps(frameworks=PARTIAL, symbols=PARTIAL), functions={"function_definition": "function"},
             types={"class_specifier": "class", "struct_specifier": "struct", "enum_specifier": "enum",
                    "namespace_definition": "namespace"},
             calls=("call_expression", "new_expression"), notes="GoogleTest and Catch2 tests, Qt signals and slots, Crow routes. Overloads are chosen by argument count; templates are not instantiated."),
    Language("rust", "Rust", "Systems", (".rs",), grammar="rust", monaco="rust", capabilities=caps(frameworks=PARTIAL),
             functions={"function_item": "function", "function_signature_item": "function"},
             types={"struct_item": "struct", "enum_item": "enum", "trait_item": "trait", "impl_item": "impl",
                    "mod_item": "module", "type_item": "type"},
             calls=("call_expression", "macro_invocation"), notes="Actix, Axum and Rocket routes, Diesel and sqlx queries. Macros are not expanded; calls written in their arguments are read from the tokens."),
    # Mobile
    Language("kotlin", "Kotlin", "Mobile", (".kt", ".kts"), grammar="kotlin", monaco="kotlin", capabilities=caps(frameworks=PARTIAL),
             functions={"function_declaration": "function"},
             types={"class_declaration": "class", "object_declaration": "object"}, calls=("call_expression",),
             notes="Spring and Ktor routes, Exposed tables."),
    Language("swift", "Swift", "Mobile", (".swift",), grammar="swift", monaco="swift",
             capabilities=caps(frameworks=PARTIAL, dependencies=PARTIAL),
             functions={"function_declaration": "function", "init_declaration": "constructor",
                        "protocol_function_declaration": "method"},
             types={"class_declaration": "class", "protocol_declaration": "protocol"}, calls=("call_expression",),
             notes="Vapor routes, Fluent models, SwiftUI views. Files in a module see each other without imports, so file dependencies come from calls."),
    Language("dart", "Dart", "Mobile", (".dart",), grammar="dart", monaco="dart", capabilities=caps(frameworks=PARTIAL),
             functions={"function_signature": "function", "constructor_signature": "constructor"},
             types={"class_definition": "class", "mixin_declaration": "class", "enum_declaration": "enum"},
             calls=("selector",),
             notes="Flutter widgets, shelf and go_router routes."),
    # Data
    Language("sql", "SQL", "Data", (".sql",), grammar="sql", monaco="sql",
             capabilities=caps("data", frameworks=PARTIAL),
             types={"create_table": "table", "create_view": "view", "create_materialized_view": "view"},
             functions={"create_function": "function"}, notes="Tables, views and foreign keys. Dialect extensions may not parse."),
    Language("r", "R", "Data", (".r", ".R"), grammar="r", monaco="r", capabilities=caps(frameworks=PARTIAL), calls=("call",),
             notes="plumber routes, Shiny inputs and outputs."),
    Language("scala", "Scala", "Data", (".scala", ".sc"), grammar="scala", monaco="scala", capabilities=caps(frameworks=PARTIAL),
             functions={"function_definition": "function", "function_declaration": "function"},
             types={"class_definition": "class", "object_definition": "object", "trait_definition": "trait",
                    "enum_definition": "enum"}, calls=("call_expression", "instance_expression"),
             notes="http4s, Akka HTTP and Pekko HTTP routes."),
    # Scripting
    Language("bash", "Bash", "Scripting", (".sh", ".bash", ".zsh"), (".bashrc", ".profile"), grammar="bash", monaco="shell",
             capabilities=caps(frameworks=NA), functions={"function_definition": "function"}, calls=("command",)),
    Language("powershell", "PowerShell", "Scripting", (".ps1", ".psm1", ".psd1"), grammar="powershell", monaco="powershell",
             capabilities=caps(frameworks=NA), functions={"function_statement": "function", "class_method_definition": "method"},
             types={"class_statement": "class"}, calls=("command",)),
    Language("lua", "Lua", "Scripting", (".lua",), grammar="lua", monaco="lua", capabilities=caps(frameworks=PARTIAL),
             functions={"function_declaration": "function"}, calls=("function_call",),
             notes="Lapis routes."),
    # Configuration and infrastructure
    Language("json", "JSON", "Configuration", (".json", ".jsonc", ".webmanifest"), (".babelrc", ".eslintrc"), grammar="json",
             monaco="json", capabilities=caps("data", dependencies=PARTIAL)),
    Language("yaml", "YAML", "Configuration", (".yaml", ".yml"), grammar="yaml", monaco="yaml", capabilities=caps("data", dependencies=PARTIAL, frameworks=PARTIAL)),
    Language("toml", "TOML", "Configuration", (".toml",), ("Pipfile",), grammar="toml", monaco="ini", capabilities=caps("data", definitions=NA, references=NA)),
    Language("xml", "XML", "Configuration", (".xml", ".xsd", ".csproj", ".props", ".plist", ".svg"), grammar="xml", monaco="xml",
             capabilities=caps("data", symbols=PARTIAL, dependencies=PARTIAL)),
    Language("dockerfile", "Dockerfile", "Configuration", (".dockerfile",), ("Dockerfile", "Containerfile"), grammar="dockerfile",
             monaco="dockerfile", capabilities=caps("data")),
    Language("terraform", "Terraform", "Configuration", (".tf", ".tfvars"), grammar="hcl", monaco="hcl",
             capabilities=caps("data", dependencies=PARTIAL)),
    Language("hcl", "HCL", "Configuration", (".hcl", ".nomad"), grammar="hcl", monaco="hcl", capabilities=caps("data")),
    Language("graphql", "GraphQL", "Configuration", (".graphql", ".gql"), grammar="graphql", monaco="graphql",
             capabilities=caps("data"),
             types={"object_type_definition": "type", "interface_type_definition": "interface", "input_object_type_definition": "type",
                    "enum_type_definition": "enum", "scalar_type_definition": "type", "union_type_definition": "type"}),
    Language("proto", "Protocol Buffers", "Configuration", (".proto",), grammar="proto", monaco="proto",
             capabilities=caps("data", dependencies=PARTIAL), types={"message": "message", "service": "service", "enum": "enum"},
             functions={"rpc": "rpc"}),
    Language("prisma", "Prisma", "Configuration", (".prisma",), grammar="prisma", capabilities=caps("data", frameworks=PARTIAL),
             types={"model_block": "model", "enum_block": "enum"}),
    Language("markdown", "Markdown", "Documentation", (".md", ".mdx", ".markdown"), grammar="markdown", monaco="markdown",
             capabilities=caps("data", dependencies=PARTIAL)),
    Language("env", "Environment template", "Configuration", (".env",),
             (".env.example", ".env.sample", ".env.template", ".env.local.example"), monaco="ini", capabilities=caps("text", symbols=FULL)),
    Language("ini", "INI", "Configuration", (".ini", ".cfg", ".conf", ".properties", ".editorconfig"), monaco="ini",
             capabilities=caps("text", symbols=FULL, definitions=PARTIAL, references=PARTIAL)),
    Language("text", "Plain text", "Documentation", (".txt", ".rst", ".log", ".csv", ".tsv"), ("LICENSE", "NOTICE", "AUTHORS", "Makefile",
             "Procfile", ".gitignore", ".dockerignore", "go.sum", "go.mod", "CODEOWNERS"), capabilities=caps("text")),
]

BY_ID = {lang.id: lang for lang in LANGUAGES}
_BY_EXT = {ext: lang for lang in LANGUAGES for ext in lang.extensions}
_BY_NAME = {n.lower(): lang for lang in LANGUAGES for n in lang.filenames}
_SHEBANG = re.compile(rb"^#!\s*\S*?(?:/env\s+(?:-S\s+)?)?(?:[\w./-]*/)?(python|node|bash|sh|zsh|ruby|php|lua|pwsh|Rscript)")
_SHEBANG_LANG = {"python": "python", "node": "javascript", "bash": "bash", "sh": "bash", "zsh": "bash", "ruby": "ruby",
                 "php": "php", "lua": "lua", "pwsh": "powershell", "Rscript": "r"}
_CPP_HINT = re.compile(rb"^\s*(class\s+\w+|namespace\s+\w+|template\s*<|public:|private:|using\s+namespace)|std::", re.M)


def detect(path: str, head: bytes = b"") -> Language | None:
    """Identify a language from the file name, falling back to the shebang line."""
    name = path.rsplit("/", 1)[-1]
    low = name.lower()
    lang = _BY_NAME.get(low)
    if not lang and low.startswith("dockerfile."):
        lang = BY_ID["dockerfile"]
    if not lang and low.startswith(".env"):
        lang = BY_ID["env"]
    if low.endswith(".ipynb"):  # turned into a script when it was taken in; as JSON it is only data
        return None if head.lstrip()[:1] == b"{" else BY_ID.get(notebooks.language(head), BY_ID["text"])
    if not lang and "." in name:
        ext = "." + name.rsplit(".", 1)[-1]
        lang = _BY_EXT.get(ext) or _BY_EXT.get(ext.lower())
        if lang and lang.id == "c" and ext.lower() == ".h":
            if re.search(rb"^\s*(?:@interface|@protocol|#import)\b", head, re.M):
                return None  # an Objective-C header
            if _CPP_HINT.search(head):
                lang = BY_ID["cpp"]
        elif lang and lang.id == "typescript" and head.lstrip().startswith((b"<?xml", b"<!DOCTYPE TS")):
            lang = BY_ID["xml"]  # Qt translation files share the extension
        elif lang is None and ext.lower() in SUFFIXES:  # page.html.erb, values.yaml.j2: the host language, or a page
            if ext.lower() == ".tpl" and re.search(rb"\{\{-?\s*define\b", head) and b"<" not in head[:200]:
                return BY_ID["yaml"]  # named templates of a Helm chart
            inner = detect(name[: -len(ext)], head) if "." in name[: -len(ext)] else None
            lang = inner if inner and inner.id in HOSTS else BY_ID["html"] if ext.lower() not in (".tpl", ".tmpl", ".j2") or b"<" in head[:400] else None
        if name.endswith(".blade.php"):
            lang = BY_ID["html"]
    if not lang and (m := _SHEBANG.match(head)):
        lang = BY_ID[_SHEBANG_LANG[m[1].decode()]]
    return lang
