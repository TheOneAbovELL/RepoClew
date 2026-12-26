"""Calls that set a program up, by the full name they are written with, and the conditions that such calls stand under."""

from __future__ import annotations

import re

from .model import CallRef, ParsedFile

# stage -> what the full name of a call looks like -> how it is described
STAGES: list[tuple[str, re.Pattern, str]] = [(stage, re.compile(rx), text) for stage, rx, text in (
    ("settings", r"^(?:load_dotenv|dotenv\.(?:config|load)|dotenv|godotenv\.Load|viper\.\w*(?:ReadInConfig|AutomaticEnv)|dotenvy::dotenv|DotEnv\.Load|(?:\w+\.)*config\.from_\w+)$", "Loads settings"),
    ("logging", r"^(?:logging\.(?:basicConfig|config\.\w+)|log\.SetFlags|env_logger::init|tracing_subscriber::\w+)$", "Prepares logging"),
    ("application", r"^(?:FastAPI|Flask|Starlette|Sanic|Quart|Celery|express|fastify|Fastify|Koa|Hono|Elysia|new App|(?:\w+\.)?NestFactory\.create\w*|gin\.(?:Default|New)|echo\.New|fiber\.New|chi\.New(?:Router|Mux)|mux\.NewRouter|http\.NewServeMux"
                    r"|SpringApplication\.run|WebApplication\.CreateBuilder|builder\.Build|Host\.CreateDefaultBuilder|Application::(?:build|configure|new)|Application\.configure|Router::new|App::new|web\.Application|get_[aw]sgi_application)$", "Creates the application"),
    ("interface", r"^(?:(?:ReactDOM\.)?(?:createRoot|hydrateRoot)|ReactDOM\.render|createApp|new Vue|createSSRApp|platformBrowserDynamic\(\)\.bootstrapModule|bootstrapApplication|runApp)$", "Shows the interface"),
    ("database", r"^(?:(?:\w+\.)*(?:create_engine|create_async_engine|create_all|createPool|createConnection|AutoMigrate|EnsureCreated|runMigrations|connectDB|connectToDatabase)|mongoose\.connect|MongoClient(?:\.connect)?|PrismaClient|\w*prisma\.\$connect"
                 r"|sql\.Open|sqlx\.(?:Connect|Open|MustConnect)|gorm\.Open|pgx(?:pool)?\.(?:Connect|New)|(?:PgPool|SqlitePool|MySqlPool)(?:Options)?::\w+|psycopg2?\.connect|sqlite3\.connect|asyncpg\.\w+|redis\.(?:Redis|from_url|createClient|NewClient)|new Redis|\w*[dD]ataSource\.initialize|sequelize\.(?:sync|authenticate)|db\.init_app)$", "Connects to stored data"),
    ("middleware", r"^(?:\w+\.)+(?:add_middleware|before_request|Use[A-Z]\w*|Use|useGlobal\w+|addHook)$", "Adds what runs before every request"),
    ("routes", r"^(?:\w+\.)+(?:include_router|register_blueprint|mount|Mount|MapControllers|MapGet|MapPost|MapGroup|MapRazorPages|add_url_rule|setGlobalPrefix|Handle|HandleFunc)$", "Connects routes"),
    ("tasks", r"^(?:(?:\w+\.)*(?:add_job|add_periodic_task)|cron\.schedule|scheduler\.start|schedule\.every|new Worker|(?:\w+\.)*worker_main)$", "Plans work for later"),
    ("server", r"^(?:(?:\w*(?:app|server|Server|fastify|api|http|application|koa)|(?:https?\.)?createServer\(.*\))\.listen|(?:\w+\.)*(?:ListenAndServe(?:TLS)?|run_app|serve_forever|run_server|start_server)|uvicorn\.run|hypercorn\.\w+|web\.run_app|http\.Serve|serve|(?:app|server|application|api|r|router|e|engine)\.(?:run|Run|Start|start|RunAsync|RunTLS)|HttpServer::new|axum::serve|app\.handleRequest|kernel\.handle)$", "Starts to answer"),
    ("server", r"^execute_from_command_line$", "Hands over to the command line of Django, which also starts the server"),
    ("stop", r"^(?:atexit\.register|signal\.(?:signal|Notify|NotifyContext)|(?:\w+\.)*(?:Shutdown|enableShutdownHooks|addShutdownHook))$", "Prepares the end of the program"),
)]
_NEW = {"Vue", "Redis", "App", "Worker"}  # names that only say something when an object is created


def full_name(c: CallRef) -> str:
    recv = re.sub(r"^(?:await|new)\s+", "", c.receiver).lstrip("$")
    return f"{recv}{'::' if c.via == '::' else '.'}{c.name}" if recv else f"new {c.name}" if c.kind == "new" and c.name in _NEW else c.name


def stage_of(c: CallRef) -> tuple[str, str] | None:
    name = full_name(c)
    return next(((stage, text) for stage, rx, text in STAGES if rx.match(name)), None) if len(name) <= 120 else None


_IFS = {"if_statement", "if_expression", "elif_clause", "if", "unless", "elsif", "if_modifier", "unless_modifier", "conditional_expression", "ternary_expression", "when_expression", "else_if_clause"}
_ERRORS = {"except_clause", "catch_clause", "rescue"}
MAX_CONDITIONS = 200


def finish(out: ParsedFile, root) -> None:  # noqa: ANN001
    """Note which lines of a file that starts something run only under a condition: ``{"kind": "if", "line", "last", "text"}``."""
    if not out.calls or not (out.flags or any(s.name in ("main", "Main") for s in out.symbols) or any(stage_of(c) for c in out.calls if c.kind in ("call", "new"))):
        return
    say = lambda n: re.sub(r"\s+", " ", n.text[:400].decode("utf-8", "replace")).strip()  # noqa: E731
    stack, budget, found = [(root, 0)], 200_000, []

    def note(n, text: str) -> None:  # noqa: ANN001
        if n is not None and "__name__" not in text and len(found) < MAX_CONDITIONS:
            found.append({"kind": "if", "line": n.start_point[0] + 1, "last": n.end_point[0] + 1, "text": text if len(text) <= 100 else text[:99] + "…"})

    while stack and (budget := budget - 1) > 0:
        n, depth = stack.pop()
        if n.type in _ERRORS:
            note(n, "an error occurs")
        elif n.type in _IFS and (test := n.child_by_field_name("condition") or (n.named_children[0] if n.named_child_count > 1 else None)) is not None:
            text = say(test)
            text = text[1:-1].strip() if text[:1] == "(" and text[-1:] == ")" else text
            against = f"not ({text})"
            yes, no = (against, text) if n.type.startswith("unless") else (text, against)
            body = n.child_by_field_name("consequence") or n.child_by_field_name("body") or next((c for c in n.named_children if c.type in ("block", "statement_block", "compound_statement") and c != test), None)
            note(body, yes)
            other = n.child_by_field_name("alternative")
            if other is not None and other.type not in ("elif_clause", "elsif"):
                note(other, no)
        if depth < 150 and n.named_child_count:
            stack.extend((c, depth + 1) for c in (n.named_children[:1500] if n.type == "ERROR" else n.named_children))
    out.wires += sorted(found, key=lambda w: (w["line"], -w["last"]))
