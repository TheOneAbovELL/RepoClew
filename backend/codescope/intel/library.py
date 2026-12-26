"""Which library a call belongs to, and what that library does with the values it is given.

The table for Java, Go, C#, Swift, C, C++ and Rust is ``library_models.json.gz``, made from the library models of CodeQL
(MIT licence, see ``THIRD_PARTY_NOTICES.md``) by ``scripts/build_library_models.py``, which also explains the marks. The
entries below for Python and JavaScript, and what calls give back, were written for RepoWeave after the same models.

``Names`` works out the library type of an expression from the imports, declared types and constructed objects of one
file. An import together with a type is ``sure``. A type whose import is not there is not. The name of a method alone
says nothing.
"""

from __future__ import annotations

import gzip
import json
import re
from collections import defaultdict
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from tree_sitter import Node

from .imports import IMPORTERS

JS = {"javascript", "jsx", "typescript", "tsx", "vue", "svelte"}
FAMILY = dict.fromkeys(JS, "javascript") | {"python": "python", "java": "java", "go": "go", "csharp": "csharp", "rust": "rust", "c": "cpp", "cpp": "cpp", "swift": "swift"}
FILE = Path(__file__).with_name("library_models.json.gz")

# Marks beyond those of the data file: ``:Type`` (what a call gives back, or the type of a field), ``(0:Type`` (the type
# of the first parameter of a function that is handed over). "()" is a call of the thing itself, "*" any other method.
_DBAPI = "sqlite3 psycopg2 psycopg MySQLdb pymysql mysql.connector cx_Oracle oracledb pyodbc pymssql aiosqlite aiomysql aiopg phoenixdb hdbcli.dbapi clickhouse_driver.dbapi".split()
_SQL_WORDS = "0!database sql!database statement!database operation!database query!database query_string!database sql_script!database"
_HTTP_VERBS = ("get", "post", "put", "patch", "delete", "head", "options")
_FETCH = "0!network url!network <network"
_ORM_CHAIN = "filter exclude all annotate order_by distinct select_related prefetch_related values values_list defer only using reverse"


def _each(names: str | tuple | list, marks: str) -> dict[str, str]:
    return dict.fromkeys(names.split() if isinstance(names, str) else names, marks)


PYTHON: dict[str, dict[str, str]] = {
    **{m: {"connect": ":dbapi.Connection", "create_pool": ":dbapi.Pool"} for m in _DBAPI},
    "dbapi.Pool": _each("acquire connection", ":dbapi.Connection"),
    "dbapi.Connection": {"cursor": ":dbapi.Cursor"} | _each("execute executemany executescript execute_insert execute_fetchall", f"{_SQL_WORDS} :dbapi.Cursor"),
    "dbapi.Cursor": _each("execute executemany executescript", f"{_SQL_WORDS} :dbapi.Cursor") | _each("fetchone fetchmany fetchall", "<database"),
    "asyncpg": {"connect": ":asyncpg.Connection", "create_pool": ":asyncpg.Connection"},
    "asyncpg.Connection": {"acquire": ":asyncpg.Connection", "execute": "0!database query!database", "executemany": "0!database command!database", "copy_from_query": "0!database query!database", "cursor": "0!database query!database", "prepare": "0!database query!database"}
    | _each("fetch fetchrow fetchval", "0!database query!database <database"),
    "django.db": {"connection": ":dbapi.Connection", "connections": ":django.db.Connections"},
    "django.db.Connections": {"[]": ":dbapi.Connection"},
    "django.db.models": {"RawSQL": "0!database sql!database"},
    "django.db.models.expressions": {"RawSQL": "0!database sql!database"},
    "django.Manager": _each(_ORM_CHAIN, ":django.Manager") | {"raw": "0!database raw_query!database", "extra": "0!database 1!database 3!database 4!database select!database where!database tables!database order_by!database :django.Manager"},
    "django.http": {"HttpResponse": "0!response content!response"} | _each("HttpResponseRedirect HttpResponsePermanentRedirect", "0!response redirect_to!response"),
    "django.shortcuts": {"redirect": "0!response"},
    "django.utils.safestring": {"mark_safe": "0>"},
    "sqlalchemy": {"create_engine": ":sqlalchemy.Engine"} | _each("text", "0!database text!database 0>"),
    "sqlalchemy.sql": {"text": "0!database text!database 0>"},
    "sqlalchemy.sql.expression": {"text": "0!database text!database 0>", "TextClause": "0!database text!database"},
    "sqlalchemy.ext.asyncio": {"create_async_engine": ":sqlalchemy.Engine", "async_sessionmaker": ":sqlalchemy.orm.Maker"},
    "sqlalchemy.Engine": _each("connect begin raw_connection", ":sqlalchemy.Connection") | _each("execute scalar", "0!database statement!database"),
    "sqlalchemy.Connection": _each("execute scalar scalars exec_driver_sql", "0!database statement!database") | {"begin": ":sqlalchemy.Connection"},
    "sqlalchemy.orm": {"sessionmaker": ":sqlalchemy.orm.Maker", "scoped_session": ":sqlalchemy.orm.Session"},
    "sqlalchemy.orm.Maker": {"()": ":sqlalchemy.orm.Session", "begin": ":sqlalchemy.orm.Session"},
    "sqlalchemy.orm.Session": _each("execute scalar scalars", "0!database statement!database") | {"connection": ":sqlalchemy.Connection"},
    "flask_sqlalchemy.SQLAlchemy": {"session": ":sqlalchemy.orm.Session", "engine": ":sqlalchemy.Engine", "text": "0!database text!database 0>"},
    "flask": {"request": ":flask.Request", "make_response": "0!response", "Response": "0!response response!response", "redirect": "0!response location!response", "send_file": "0!file path_or_file!file filename_or_fp!file",
              "send_from_directory": "0!file directory!file", "render_template_string": "0!response source!response", "Markup": "0>"},
    "flask.Request": _each("args form values json data files cookies headers view_args path full_path url base_url url_root host query_string stream environ authorization mimetype content_type referrer user_agent remote_addr", ".<request") | _each("get_json get_data", "<request"),
    "starlette.Request": _each("query_params path_params headers cookies url", ".<request") | _each("json body form stream", "<request"),
    **{m: {"HTMLResponse": "0!response content!response", "Response": "0!response content!response", "PlainTextResponse": "0!response content!response", "RedirectResponse": "0!response url!response", "FileResponse": "0!file path!file"} for m in ("fastapi.responses", "starlette.responses")},
    "fastapi": {"Response": "0!response content!response"},
    "jinja2": {"Template": "0!process source!process"},
    "jinja2.Environment": {"from_string": "0!process source!process"},
    "builtins": {"open": "0!file file!file"},
    "io": {"open": "0!file file!file"},
    "os": _each("system popen startfile", "0!process command!process cmd!process") | _each("remove unlink rmdir removedirs mkdir makedirs listdir scandir walk stat lstat chmod chown truncate readlink utime", "0!file path!file") | _each("rename renames replace link symlink", "0!file 1!file") | {"open": "0!file"},
    "os.path": {"join": "0> 1> 2> 3> 4> 5>"} | _each("normpath realpath abspath expanduser expandvars", "0>") | _each("exists isfile isdir getsize getmtime", "0!file"),
    "shutil": _each("copy copy2 copyfile copytree move", "0!file 1!file src!file dst!file") | {"rmtree": "0!file path!file"},
    "subprocess": _each("run call check_call check_output Popen getoutput getstatusoutput", "0!process args!process cmd!process"),
    "asyncio": {"create_subprocess_shell": "0!process cmd!process", "create_subprocess_exec": "0!process program!process"},
    "pathlib": _each("Path PurePath PosixPath", "0> 1> 2>"),
    "pathlib.Path": _each("open read_text read_bytes write_text write_bytes unlink rmdir mkdir touch iterdir glob rglob rename replace stat exists is_file is_dir", "this!file") | _each("resolve absolute expanduser", "this> :pathlib.Path") | {"joinpath": "this> 0> 1> 2> :pathlib.Path"},
    "requests": _each(_HTTP_VERBS, _FETCH) | {"request": "1!network url!network <network", "session": ":requests.Session"},
    "requests.Session": _each(_HTTP_VERBS, _FETCH) | {"request": "1!network url!network <network"},
    "httpx": _each(_HTTP_VERBS, _FETCH) | _each("request stream", "1!network url!network <network"),
    **{t: _each(_HTTP_VERBS, _FETCH) | _each("request stream", "1!network url!network <network") for t in ("httpx.Client", "httpx.AsyncClient", "aiohttp.ClientSession")},
    "urllib.request": {"urlopen": _FETCH, "Request": "0!network url!network", "urlretrieve": "0!network url!network"},
    "urllib3": _each("PoolManager HTTPConnectionPool HTTPSConnectionPool", ":urllib3.Pool"),
    "urllib3.Pool": _each("request urlopen request_encode_url request_encode_body", "1!network url!network <network"),
    "http.client.HTTPConnection": {"request": "1!network url!network"},
    "http.client.HTTPSConnection": {"request": "1!network url!network"},
    "http.client": _each("HTTPConnection HTTPSConnection", "0!network host!network"),
}
_EXPRESS = "(0:express.Request (1:express.Response"
_KNEX_RAW = "raw whereRaw orWhereRaw havingRaw orHavingRaw orderByRaw groupByRaw joinRaw fromRaw selectRaw"
_SQL_CLIENT = _each("query execute", "0!database sql!database text!database <database")
_MONGO = "find findOne findOneAndDelete findOneAndRemove findOneAndUpdate findOneAndReplace count countDocuments deleteOne deleteMany remove update updateOne updateMany replaceOne where distinct aggregate"
JAVASCRIPT: dict[str, dict[str, str]] = {
    "express": {"()": ":express.App", "Router": ":express.App"},
    "express.App": _each((*_HTTP_VERBS, "all", "use", "route"), f"{_EXPRESS} :express.App") | {"param": _EXPRESS},
    "express.Request": _each("body query params headers cookies signedCookies url originalUrl path hostname files file", ".<request") | _each("param get header", "<request"),
    "express.Response": _each("send end write jsonp json", "0!response") | _each("status set type header contentType cookie append vary", ":express.Response") | {"redirect": "0!response 1!response", "sendFile": "0!file", "sendfile": "0!file", "download": "0!file", "render": "1!response"},
    "koa": {"()": ":koa.App", "default": ":koa.App"},
    "koa.App": {"use": "(0:koa.Context"},
    **{m: {"()": ":koa.Router"} for m in ("koa-router", "@koa/router")},
    "koa.Router": _each((*_HTTP_VERBS, "all", "use"), "(0:koa.Context :koa.Router"),
    "koa.Context": _each("query params headers header url originalUrl path host querystring", ".<request") | {"request": ":koa.Request", "get": "<request", "body": "=!response", "redirect": "0!response"},
    "koa.Request": _each("body query params headers header url rawBody querystring", ".<request"),
    "fastify": {"()": ":fastify.App", "fastify": ":fastify.App"},
    "fastify.App": _each((*_HTTP_VERBS, "all", "addHook"), "(0:fastify.Request (1:fastify.Reply :fastify.App"),
    "fastify.Request": _each("body query params headers cookies url hostname", ".<request"),
    "fastify.Reply": {"send": "0!response", "redirect": "0!response 1!response"} | _each("code status type header headers", ":fastify.Reply"),
    "@nestjs/common.HttpService": _each(_HTTP_VERBS, _FETCH),
    "child_process": _each("exec execSync execFile execFileSync spawn spawnSync fork", "0!process"),
    "cross-spawn": {"()": "0!process", "sync": "0!process"},
    "execa": _each("() execa execaSync sync command commandSync execaCommand execaCommandSync shell", "0!process"),
    "shelljs": {"exec": "0!process"} | _each("cat cd chmod cp ls mkdir mv rm touch", "0!file 1!file"),
    "knex": _each("() knex default", ":knex.Knex"),
    "knex.Knex": _each(_KNEX_RAW, "0!database :knex.Knex") | {"schema": ":knex.Knex", "()": ":knex.Knex", "*": ":knex.Knex"},
    **{m: _each("createConnection createPool createPoolCluster", ":mysql.Connection") for m in ("mysql", "mysql2", "mysql2/promise")},
    "mysql.Connection": _SQL_CLIENT | _each("promise getConnection", ":mysql.Connection (1:mysql.Connection"),
    "pg.Client": _SQL_CLIENT,
    "pg.Pool": _SQL_CLIENT | {"connect": ":pg.Client (1:pg.Client"},
    "sqlite3": {"verbose": ":sqlite3"},
    "sqlite3.Database": _each("all get run each exec prepare", "0!database"),
    "better-sqlite3": {"()": ":sqlite3.Database"},
    **{f"{m}.Sequelize": {"query": "0!database", "literal": "0!database"} for m in ("sequelize", "sequelize-typescript")},
    "sequelize": {"()": ":sequelize.Sequelize", "literal": "0!database"},
    "mongoose": {"model": ":mongoose.Model", "connection": ":mongoose.Connection", "createConnection": ":mongoose.Connection"},
    "mongoose.Connection": {"model": ":mongoose.Model", "collection": ":mongodb.Collection"},
    "mongodb.Collection": _each(_MONGO, "0!database?"),
    "mongoose.Model": _each(_MONGO, "0!database? :mongoose.Model"),
    "mssql": {"query": "0!database"},
    "mssql.Request": _each("query batch", "0!database <database"),
    "fs": {"*": "0!file"} | _each("rename renameSync copyFile copyFileSync cp cpSync link linkSync symlink symlinkSync", "0!file 1!file") | _each("readFileSync", "0!file <file") | {"promises": ":fs"}
    | _each("write writeSync close closeSync fsync ftruncate fstat fstatSync read readSync", ""),
    "path": _each("join resolve", "0> 1> 2> 3> 4> 5>") | _each("normalize relative dirname", "0>"),
    "http": _each("get request", _FETCH) | {"createServer": "(0:http.IncomingMessage (1:http.ServerResponse", "Server": "(0:http.IncomingMessage (1:http.ServerResponse"},
    "https": _each("get request", _FETCH) | {"createServer": "(0:http.IncomingMessage (1:http.ServerResponse"},
    "http.IncomingMessage": _each("url headers", ".<request"),
    "http.ServerResponse": _each("write end", "0!response"),
    "url": _each("parse", "0>") | {"URL": "0>"},
    "querystring": _each("parse unescape", "0>"),
    "vm": _each("runInContext runInNewContext runInThisContext Script compileFunction", "0!process"),
    "axios": _each(("()", *_HTTP_VERBS, "request"), "0!network url!network <network") | {"create": ":axios"},
    **{m: _each(("()", *_HTTP_VERBS), "0!network url!network uri!network <network") for m in ("got", "node-fetch", "request", "request-promise", "superagent", "needle", "undici", "ky", "cross-fetch")},
}
_GO_ANY_DB = {"*": ":gorm.io/gorm.DB"}
EXTRA: dict[str, dict[str, dict[str, str]]] = {
    "python": PYTHON,
    "javascript": JAVASCRIPT,
    "go": {
        "database/sql": _each("Open OpenDB", ":database/sql.DB"),
        "database/sql.DB": _each("Begin BeginTx", ":database/sql.Tx") | {"Conn": ":database/sql.Conn"} | _each("Query QueryContext", ":database/sql.Rows") | _each("QueryRow QueryRowContext", ":database/sql.Row"),
        "github.com/jmoiron/sqlx": _each("Open Connect MustOpen MustConnect NewDb", ":github.com/jmoiron/sqlx.DB"),
        "gorm.io/gorm": {"Open": ":gorm.io/gorm.DB"},
        "github.com/jinzhu/gorm": {"Open": ":gorm.io/gorm.DB"},
        "gorm.io/gorm.DB": _GO_ANY_DB,
        "os/exec": _each("Command CommandContext", ":os/exec.Cmd"),
        "github.com/gin-gonic/gin": _each("Default New", ":github.com/gin-gonic/gin.Engine"),
        "net/http": {"NewRequest": "1!network :net/http.OutRequest", "NewRequestWithContext": "2!network :net/http.OutRequest"} | _each("Get Head Post PostForm", "0!network <network"),
        "net/http.Client": _each("Get Head Post PostForm", "0!network <network"),
        "net/http.Request": {"URL": ".<request"},
    },
    "java": {
        "java.sql.DriverManager": {"getConnection": ":java.sql.Connection"},
        "javax.sql.DataSource": {"getConnection": ":java.sql.Connection"},
        "java.sql.Connection": {"createStatement": ":java.sql.Statement", "prepareStatement": ":java.sql.PreparedStatement", "prepareCall": ":java.sql.CallableStatement"},
        "java.lang.Runtime": {"getRuntime": ":java.lang.Runtime"},
        **{f"{p}.servlet.http.HttpServletResponse": _each("getWriter getOutputStream", ":servlet.Writer") for p in ("javax", "jakarta")},
        "servlet.Writer": _each("print println write append printf format", "0!response"),
        "java.net.http.HttpClient": {"newHttpClient": ":java.net.http.HttpClient"},
    },
    "csharp": {
        **{f"{n}.{t}Connection": {"CreateCommand": f":{n}.{t}Command"} for n, t in (("System.Data.SqlClient", "Sql"), ("Microsoft.Data.SqlClient", "Sql"), ("Microsoft.Data.Sqlite", "Sqlite"), ("MySql.Data.MySqlClient", "MySql"), ("Npgsql", "Npgsql"))},
        **{f"{n}.{t}Command": {"CommandText": "=!database", f"{t}Command": "0!database"} for n, t in (("System.Data.SqlClient", "Sql"), ("Microsoft.Data.SqlClient", "Sql"), ("Microsoft.Data.Sqlite", "Sqlite"), ("MySql.Data.MySqlClient", "MySql"), ("Npgsql", "Npgsql"), ("System.Data.OracleClient", "Oracle"), ("System.Data.OleDb", "OleDb"), ("System.Data.Odbc", "Odbc"), ("System.Data.SQLite", "SQLite"))},
        "Dapper.SqlMapper": _each([f"{n}{a}" for n in ("Query", "QueryFirst", "QueryFirstOrDefault", "QuerySingle", "QuerySingleOrDefault") for a in ("", "Async")], "1!database"),
        "System.Data.IDbConnection": {"CreateCommand": ":System.Data.IDbCommand"},
        "System.Data.IDbCommand": {"CommandText": "=!database"},
        "System.Data.Common.DbCommand": {"CommandText": "=!database"},
        "System.Diagnostics.Process": {"Start": "0!process 1!process"},
        "System.Diagnostics.ProcessStartInfo": {"ProcessStartInfo": "0!process 1!process", "FileName": "=!process", "Arguments": "=!process"},
        "System.IO.File": _each("ReadAllText ReadAllLines ReadAllBytes ReadLines OpenRead OpenText Open OpenWrite WriteAllText WriteAllLines WriteAllBytes AppendAllText AppendText Create CreateText Delete Exists ReadAllTextAsync WriteAllTextAsync ReadAllBytesAsync WriteAllBytesAsync", "0!file")
        | _each("Copy Move Replace", "0!file 1!file"),
        "System.IO.Directory": _each("CreateDirectory Delete Exists GetFiles GetDirectories EnumerateFiles", "0!file"),
        **{f"System.IO.{t}": {t: "0!file"} for t in ("FileStream", "StreamReader", "StreamWriter")},
        "System.IO.Path": _each("Combine Join", "0> 1> 2> 3>") | {"GetFullPath": "0>"},
        "System.Net.Http.HttpClient": _each("GetAsync GetStringAsync GetStreamAsync GetByteArrayAsync PostAsync PutAsync DeleteAsync PatchAsync", "0!network <network"),
        "System.Net.WebRequest": _each("Create CreateHttp", "0!network"),
        "System.Net.WebClient": _each("DownloadString DownloadData OpenRead UploadString", "0!network <network"),
        "System.Web.HttpRequest": _each("QueryString Form Params Cookies Headers RawUrl Url UserAgent", ".<request"),
        "System.Web.HttpResponse": {"Write": "0!response", "Redirect": "0!response"},
        "System.Web.UI.WebControls.TextBox": {"Text": ".<request"},
        "System.Web.HttpContext": {"Request": ":System.Web.HttpRequest", "Response": ":System.Web.HttpResponse"},
        "Microsoft.AspNetCore.Http.HttpRequest": _each("Query Form Cookies Headers Body Path QueryString", ".<request"),
        "Microsoft.AspNetCore.Http.HttpContext": {"Request": ":Microsoft.AspNetCore.Http.HttpRequest"},
    },
    "rust": {
        "std::process::Command": _each("new arg args env current_dir", ":std::process::Command"),
        "tokio::process::Command": _each("new arg args env current_dir", ":tokio::process::Command"),
        "rusqlite::Connection": _each("open open_in_memory", ":rusqlite::Connection"),
        "postgres::Client": {"connect": ":postgres::Client"},
    },
}
_GO_WRITES = {("fmt", "Fprintf"), ("fmt", "Fprint"), ("fmt", "Fprintln"), ("io", "WriteString")}  # an answer only when they write to one
SAME = {  # names under which the same thing is imported, and types that build on another
    "python": {"fastapi.Request": "starlette.Request", "starlette.requests.Request": "starlette.Request", "sqlalchemy.ext.asyncio.AsyncSession": "sqlalchemy.orm.Session", "sqlalchemy.orm.session.Session": "sqlalchemy.orm.Session", "sqlalchemy.engine.Engine": "sqlalchemy.Engine",
               "sqlalchemy.engine.Connection": "sqlalchemy.Connection", "django.db.backends.utils.CursorWrapper": "dbapi.Cursor", "sqlite3.Connection": "dbapi.Connection", "sqlite3.Cursor": "dbapi.Cursor", "posixpath": "os.path", "ntpath": "os.path", "pathlib.PurePath": "pathlib.Path", "pathlib.PosixPath": "pathlib.Path",
               "aiofiles": "builtins", "codecs": "io"},
    "javascript": {"express.Router": "express.App", "express.Application": "express.App", "express.Express": "express.App", "koa.default": "koa.App", "fs/promises": "fs", "fs-extra": "fs", "graceful-fs": "fs", "path/posix": "path", "knex.default": "knex.Knex", "knex.Knex.Transaction": "knex.Knex", "http2": "http",
                   "fastify.FastifyInstance": "fastify.App", "fastify.FastifyRequest": "fastify.Request", "fastify.FastifyReply": "fastify.Reply", "mysql2.Pool": "mysql.Connection", "mysql2.Connection": "mysql.Connection", "mysql2/promise.Pool": "mysql.Connection", "mysql2/promise.Connection": "mysql.Connection", "pg.PoolClient": "pg.Client"},
    "go": {"github.com/jmoiron/sqlx.Tx": "database/sql.Tx", "github.com/jinzhu/gorm.DB": "gorm.io/gorm.DB", "github.com/gin-gonic/gin.Engine": "github.com/gin-gonic/gin.RouterGroup"},
    "java": {f"{p}.servlet.http.HttpServletRe{x}": f"{p}.servlet.ServletRe{x}" for p in ("javax", "jakarta") for x in ("quest", "sponse")} | {"java.sql.PreparedStatement": "java.sql.Statement", "java.sql.CallableStatement": "java.sql.PreparedStatement"},
    "csharp": {},
    "rust": {},
}
_WORDS = {"database": "Uses the database", "network": "Uses the network", "file": "Uses files", "process": "Starts another program or runs text as code", "page": "Changes the page", "response": "Makes the answer to a web request", "output": "Writes to the output or a log"}


@lru_cache(maxsize=1)
def _stored() -> dict:
    return json.loads(gzip.decompress(FILE.read_bytes()))


@lru_cache(maxsize=8)
def _table(family: str) -> tuple[dict[str, dict[str, str]], dict[str, list[str]]]:
    """(owner -> method -> marks, short name of a type -> its owners)."""
    table = {k: dict(v) for k, v in _stored().get(family, {}).items()}
    for owner, names in EXTRA.get(family, {}).items():
        mine = table.setdefault(owner, {})
        for name, marks in names.items():
            mine[name] = " ".join(dict.fromkeys(f"{mine.get(name, '')} {marks}".split()))
    short: dict[str, list[str]] = defaultdict(list)
    for owner in table:
        if re.search(r"(?:\.|::)[A-Z]\w*$", owner):
            short[re.split(r"\.|::", owner)[-1]].append(owner)
    return table, dict(short)


def entry(family: str, owner: str, name: str) -> str | None:
    """The marks of a method, looked for in the type itself and then in what it builds on."""
    table, _ = _table(family)
    for _ in range(4):
        names = table.get(owner, {})
        if name in names:
            return names[name]
        if owner not in SAME.get(family, {}):
            return names.get("*") if name != "()" else None
        owner = SAME[family][owner]
    return None


def gives(family: str, owner: str, name: str) -> str:
    """The type of what a method gives back or a field holds, or an empty string."""
    for marks in (entry(family, owner, name), _table(family)[0].get(owner, {}).get("*") if name != "()" else None):
        if marks and (m := re.search(r"(?:^| ):(\S+)", marks)):
            return m[1]
    return ""


def _known(family: str, owner: str) -> bool:
    return owner in _table(family)[0] or owner in SAME.get(family, {})


Split = Callable[[Node], tuple[Node | None, Node | None, str, str]]
_FUNCTIONS = {"function_definition", "function_declaration", "method_declaration", "method_definition", "function_item", "constructor_declaration", "arrow_function", "function_expression", "function", "lambda", "lambda_expression", "func_literal", "closure_expression", "local_function_statement", "generator_function",
              "generator_function_declaration", "anonymous_method_expression"}
_CLASSES = {"class_definition", "class_declaration", "class", "struct_type", "impl_item", "struct_declaration", "record_declaration", "interface_declaration", "enum_declaration", "abstract_class_declaration"}
_CALLS = {"call", "call_expression", "method_invocation", "invocation_expression", "object_creation_expression", "new_expression", "implicit_object_creation_expression"}
_MEMBERS = {"attribute", "member_expression", "field_access", "member_access_expression", "selector_expression", "field_expression"}
_WRAPPED = {"await", "await_expression", "parenthesized_expression", "non_null_expression", "as_expression", "satisfies_expression", "try_expression", "reference_expression", "unary_expression", "expression_list", "as_pattern", "using_declaration"}
_INDEXED = {"subscript", "subscript_expression", "index_expression", "element_access_expression", "array_access"}
_NAMES = {"identifier", "type_identifier", "field_identifier", "property_identifier", "simple_identifier", "shorthand_property_identifier_pattern"}
_IMPORT_LIKE = {"import_statement", "import_from_statement", "import_declaration", "import_spec", "using_directive", "use_declaration", "namespace_use_clause", "extern_crate_declaration"}
_DECLARING = {"local_variable_declaration", "field_declaration", "variable_declaration", "variable_declarator", "property_declaration", "public_field_definition", "field_definition", "formal_parameter", "parameter", "typed_parameter", "typed_default_parameter", "default_parameter", "required_parameter",
              "optional_parameter", "parameter_declaration", "assignment", "assignment_expression", "assignment_statement", "short_var_declaration", "var_spec", "let_declaration", "named_expression", "as_pattern", "resource", "enhanced_for_statement", "foreach_statement"}
Found = tuple[str, bool]


def _t(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text is not None else ""


def _f(n: Node | None, *names: str) -> Node | None:
    for x in names if n is not None else ():
        if (c := n.child_by_field_name(x)) is not None:
            return c
    return None


class Names:
    """Library types of the expressions in one file."""

    def __init__(self, language: str, root: Node, split: Split):
        self.lang, self.family, self.root, self.split = language, FAMILY.get(language, ""), root, split
        self.usable = bool(self.family) and (self.family in EXTRA or self.family in _stored())
        self.direct: dict[str, str] = {}  # local name -> what it stands for
        self.wide: list[str] = []  # packages of which every name is known
        self.own: set[str] = set()  # types and functions that this file defines
        self._scopes: dict[int, dict[str, list[tuple[str, Node]]]] = {}
        self._types: dict[tuple[int, int], Found | None] = {}
        self.sep = "::" if self.family == "rust" else "."
        if self.usable:
            self._imports()

    def _imports(self) -> None:
        importer, seen = IMPORTERS.get(self.lang), 0
        stack = list(reversed(self.root.named_children))
        while stack and seen < 20_000 and importer:
            n = stack.pop()
            seen += 1
            if n.type in _CLASSES | _FUNCTIONS:
                if name := _t(_f(n, "name")):
                    self.own.add(name)
                if not (self.family in ("python", "javascript") and n.end_byte - n.start_byte < 60_000):
                    continue
            if n.type == "type_spec":
                self.own.add(_t(_f(n, "name")))
            if n.type in _IMPORT_LIKE or n.type == "call_expression" and self.family == "javascript":
                for r in importer(n):
                    self._take(r)
                if n.type == "import_declaration" and self.family == "go":
                    stack.extend(n.named_children)
                if n.type in _IMPORT_LIKE:
                    continue
            stack.extend(reversed(n.named_children))

    def _take(self, r) -> None:  # noqa: ANN001
        module = re.sub(r"^node:", "", r.module)
        if self.family in ("java", "csharp"):
            if r.names == ["*"]:
                self.wide.append(module)
            else:
                for local in r.aliases:
                    self.direct[local] = module
        elif self.family == "go":
            plain = re.sub(r"/v\d+(?=/|$)|\.v\d+$", "", module)
            for local in r.aliases:
                self.direct[plain.rsplit("/", 1)[-1] if re.fullmatch(r"v\d+|.*\.v\d+", local) else local] = plain
        elif self.family == "rust":
            for local, original in r.aliases.items():
                self.direct[local] = module if original == "*" else f"{module}::{original}"
        else:
            for local, original in r.aliases.items():
                self.direct[local] = module if original == "*" or original == "default" else f"{module}.{original}"

    # -- declarations ----------------------------------------------------------
    def _declared(self, scope: Node) -> dict[str, list[tuple[str, Node]]]:
        """name -> [("type" | "value" | "parameter", node)] for what is declared right inside a scope. Fields of the object have a leading dot."""
        if scope.id in self._scopes:
            return self._scopes[scope.id]
        out: dict[str, list[tuple[str, Node]]] = defaultdict(list)
        self._scopes[scope.id] = out
        holder = scope.type in _CLASSES or scope.type == "source_file"
        stack, seen = list(reversed(scope.children)), 0
        while stack and seen < 30_000:
            n = stack.pop()
            seen += 1
            inner = n.type in _FUNCTIONS or n.type in _CLASSES and n.type != "struct_type"
            if inner and not (holder and n.type in _FUNCTIONS and self.family in ("python", "javascript")):
                continue
            if n.type in _DECLARING:
                self._one(n, out, holder)
            stack.extend(reversed(n.named_children))
        return out

    def _one(self, n: Node, out: dict[str, list[tuple[str, Node]]], holder: bool) -> None:
        t = n.type
        if n.parent is None or t in ("call", "call_expression", "keyword_argument"):
            return
        if t in ("local_variable_declaration", "field_declaration", "variable_declaration") and (typ := _f(n, "type")) is not None:
            for d in n.named_children:
                if d.type == "variable_declarator":
                    name, value = _f(d, "name"), _f(d, "value") or (d.named_children[-1] if self.family == "csharp" and d.named_child_count > 1 else None)
                    self._add(out, _t(name), typ, value, holder)
            if t == "field_declaration" and self.family in ("go", "rust"):
                self._add(out, _t(_f(n, "name")), typ, None, True)
            return
        if t == "variable_declarator" and self.family in ("java", "csharp"):
            return
        left = _f(n, "left", "pattern") or _f(n, "name")
        typ, value = _f(n, "type"), _f(n, "right", "value")
        if t == "as_pattern" and n.named_child_count == 2:
            left, value = n.named_children[1].named_children[0] if n.named_children[1].named_children else n.named_children[1], n.named_children[0]
        if t == "typed_parameter" and n.named_children:
            left = n.named_children[0]
        if left is None or t in ("with_item", "named_imports", "import_specifier", "pair", "jsx_attribute"):
            return
        if t in ("typed_parameter", "typed_default_parameter", "default_parameter", "required_parameter", "optional_parameter"):
            value = None
        if typ is None and value is None or t in _MEMBERS | _CALLS | _FUNCTIONS | _CLASSES:
            return
        lefts = left.named_children if left.type == "expression_list" else [left]
        rights = value.named_children if value is not None and value.type == "expression_list" else [value]
        for i, one in enumerate(lefts[:4]):
            if value is not None and typ is None and (i >= len(rights)):
                break
            raw = _t(one)
            if m := re.fullmatch(r"(?:self|this)\.#?(\w+)", raw):
                self._add(out, "." + m[1], typ, rights[i] if i < len(rights) else None, False)
            elif re.fullmatch(r"[\w$]+", raw):
                self._add(out, raw, typ, rights[i] if i < len(rights) else None, holder and t not in ("parameter_declaration", "parameter", "formal_parameter"))

    @staticmethod
    def _add(out: dict, name: str, typ: Node | None, value: Node | None, field: bool) -> None:
        if not name:
            return
        found = ("type", typ) if typ is not None and _t(typ) not in ("var", "let", "auto") and typ.type != "implicit_type" else ("value", value) if value is not None else None
        for key in (name, "." + name) if field and name[0] != "." else (name,):
            if found is not None:
                out[key].append(found)

    # -- types --------------------------------------------------------------------
    def qualify(self, raw: str) -> Found | None:
        """The library type that a type stands for as it is written: ``Statement``, ``*sql.DB``, ``Optional[Session]``."""
        raw = raw.strip().lstrip(":").strip()
        if self.family == "python":
            raw = re.sub(r"^[\"']|[\"']$", "", raw)
            if m := re.match(r"(?:typing\.)?(?:Optional|Annotated)\[\s*([\w.]+)", raw):
                raw = m[1]
            raw = raw.split("|")[0].strip()
        raw = re.sub(r"^(?:&|\*|mut\s|dyn\s|impl\s|'\w+\s|\s)+", "", raw)
        raw = re.sub(r"[<\[(].*$", "", raw, flags=re.S).rstrip("?! ").strip()
        if not re.fullmatch(r"[\w$]+(?:(?:\.|::)[\w$]+)*", raw):
            return None
        first, _, rest = raw.partition(self.sep)
        if first in self.own:
            return None
        if first in self.direct:
            return self.direct[first] + (self.sep + rest if rest else ""), True
        if self.family in ("java", "csharp"):
            if rest and _known(self.family, raw):
                return raw, True
            hits = [f"{p}.{raw}" for p in [*self.wide, *(["java.lang"] if self.family == "java" else [])] if _known(self.family, f"{p}.{raw}")]
            if hits:
                return hits[0], len(hits) == 1
        elif self.family == "rust" and _known(self.family, raw):
            return raw, True
        elif self.family in ("python", "javascript") and not rest and raw in self.own:
            return None
        if rest or self.family in ("go", "cpp", "python", "javascript"):  # there an unqualified name is defined in the package itself
            return None
        owners = _table(self.family)[1].get(raw, [])
        owners = [o for o in owners if o.startswith(("java.", "System."))] or owners  # the platform before other libraries
        return (owners[0], False) if owners and len({json.dumps(_table(self.family)[0][o], sort_keys=True) for o in owners}) == 1 else None

    def type_of(self, n: Node | None, depth: int = 0) -> Found | None:
        """The library type or module that an expression stands for."""
        if n is None or depth > 8 or n.end_byte - n.start_byte > 4000:
            return None
        key = (n.start_byte, n.end_byte)
        if key not in self._types:
            self._types[key] = None  # a value that is defined by itself has no type
            self._types[key] = self._type(n, depth)
        return self._types[key]

    def object(self, n: Node | None, depth: int = 0) -> Found | None:
        """The same for something whose parts are used. A name that a module exports is the object that it holds: ``from flask import request``."""
        found = self.type_of(n, depth)
        if found is not None and n is not None and n.type in _NAMES:
            owner, _, name = found[0].rpartition(self.sep)
            if owner and (held := gives(self.family, owner, name)):
                return held, found[1]
        return found

    def _type(self, n: Node, depth: int) -> Found | None:
        t = n.type
        if t in _NAMES:
            return self._name(n, _t(n), depth)
        if t in _WRAPPED:
            return self.type_of(n.named_children[-1 if t == "unary_expression" else 0], depth + 1) if n.named_children else None
        if t == "composite_literal":
            return self.qualify(_t(_f(n, "type")))
        if t == "call_expression" and self.family == "javascript" and (m := re.match(r"(?:require|import)\(\s*[\"'`](?:node:)?([^\"'`$\n]+)[\"'`]\s*\)$", _t(n) if n.end_byte - n.start_byte < 200 else "")):
            return m[1], True
        if t in _CALLS:
            c = self.called(n, depth + 1)
            if c is None:
                return None
            owner, name, sure = c
            if made := gives(self.family, owner, name):
                return made, sure
            if name in ("unwrap", "expect", "as_ref", "as_mut", "clone") and self.family == "rust":
                return owner, sure
            built = owner if t in ("object_creation_expression", "new_expression") and self.family in ("java", "csharp") else f"{owner}{self.sep}{name}"
            if name == "()":
                built = owner
            return (built, sure) if _known(self.family, built) else None
        if t in _MEMBERS or t in ("scoped_identifier", "qualified_name", "scoped_type_identifier"):
            whole = _t(n)
            if m := re.fullmatch(r"(?:self|this)\.#?(\w+)", whole):
                return self._field(n, m[1], depth)
            base, last = _f(n, "object", "expression", "operand", "value", "path", "scope", "qualifier"), _t(_f(n, "attribute", "property", "field", "name"))
            if self.family == "python" and last == "objects":
                return "django.Manager", False
            found = self.object(base, depth + 1)
            if found is None:
                if self.family == "go" and base is not None and base.type == "identifier":
                    return self._field(n, last, depth) if self._receiver(n) == _t(base) else None
                return self.qualify(whole) if self.family in ("java", "csharp", "rust") else None
            if held := gives(self.family, found[0], last):
                return held, found[1]
            return f"{found[0]}{self.sep}{last}", found[1]
        if t in _INDEXED and n.named_children:
            found = self.object(n.named_children[0], depth + 1)
            marks = entry(self.family, found[0], "[]") if found else None
            return (marks[1:], found[1]) if found and marks and marks[0] == ":" else None
        return None

    @staticmethod
    def _receiver(n: Node) -> str:
        p = n.parent
        while p is not None and p.type != "method_declaration":
            p = p.parent
        return next((_t(_f(c, "name")) for c in (_f(p, "receiver").named_children if p is not None and _f(p, "receiver") is not None else ())), "")

    def _field(self, n: Node, name: str, depth: int) -> Found | None:
        p = n.parent
        while p is not None:
            if p.type in _CLASSES or p.parent is None:
                if (rows := self._declared(p).get("." + name)):
                    return self._from(rows, depth)
                if p.type in _CLASSES and self.family != "rust":
                    return None
            p = p.parent
        return None

    def _name(self, n: Node, name: str, depth: int) -> Found | None:
        p = n.parent
        while p is not None:
            if p.type in _FUNCTIONS or p.type in _CLASSES or p.parent is None:
                declared = self._declared(p)
                if rows := declared.get(name):
                    return self._from(rows, depth)
                if p.type in _FUNCTIONS and (found := self._handed(p, name, depth)) is not None:
                    return found
                if p.type in _FUNCTIONS and self._is_parameter(p, name):
                    return None
            p = p.parent
        if self.family == "python" and name == "open" and name not in self.own:
            return "builtins.open", True
        return self.qualify(name)

    @staticmethod
    def _parameters(fn: Node) -> list[str]:
        holder = _f(fn, "parameters") or _f(fn, "parameter")
        if holder is None:
            return []
        if not holder.named_children:
            return [_t(holder).strip("()")]
        return [_t(_f(c, "pattern", "name") or c) for c in holder.named_children if "comment" not in c.type]

    def _is_parameter(self, fn: Node, name: str) -> bool:
        return name in self._parameters(fn)

    def _handed(self, fn: Node, name: str, depth: int) -> Found | None:
        """The type of a parameter of a function that is handed to a library: ``app.get("/", (req, res) => ...)``."""
        args = fn.parent
        call = args.parent if args is not None and args.type in ("arguments", "argument_list") else None
        if call is None or name not in (names := self._parameters(fn)):
            return None
        c = self.called(call, depth + 1)
        marks = entry(self.family, c[0], c[1]) if c else None
        at = names.index(name) - (1 if len(names) == 4 and "express" in (marks or "") else 0)  # an error comes first
        m = re.search(rf"(?:^| )\({at}:(\S+)", marks or "")
        return (m[1], c[2]) if m and c else None

    def _from(self, rows: list[tuple[str, Node]], depth: int) -> Found | None:
        kinds = [self.qualify(_t(x)) if how == "type" else self.type_of(x, depth + 1) for how, x in rows[:6]]
        found = [k for k in kinds if k is not None]
        if not found:
            return None
        same = len({k[0] for k in found}) == 1
        return found[0][0], same and len(found) == len(kinds) and all(k[1] for k in found)

    # -- calls -----------------------------------------------------------------------
    def called(self, call: Node, depth: int = 0) -> tuple[str, str, bool] | None:
        """(type or module, method, whether the source settles it) of what a call calls."""
        callee, recv, name, _ = self.split(call)
        if callee is None or depth > 8:
            return None
        if call.type in ("object_creation_expression", "new_expression", "implicit_object_creation_expression"):
            typ = _f(call, "type", "constructor")
            if self.family == "javascript":
                found = self.type_of(typ, depth + 1) if typ is not None else None
                return self._ending(found, True)
            found = self.qualify(_t(typ)) if typ is not None else self._wanted(call)
            return (found[0], found[0].rsplit(".", 1)[-1], found[1]) if found else None
        if recv is None:
            if callee.type not in _NAMES | {"scoped_identifier"} and not (self.family == "javascript" and callee.type in _CALLS):
                return None
            found = self.type_of(callee, depth + 1)
            if self.family == "cpp" and found is None and name not in self.own:
                return ("", name, False) if entry("cpp", "", name) else None
            return self._ending(found, False)
        found = self.object(recv, depth + 1)
        if found is None:
            return None
        return found[0], name, found[1]

    def _wanted(self, call: Node) -> Found | None:
        """``SqlCommand c = new(...)``."""
        p = call.parent
        while p is not None and p.type not in ("variable_declaration", "block"):
            p = p.parent
        return self.qualify(_t(_f(p, "type"))) if p is not None and p.type == "variable_declaration" else None

    def _ending(self, found: Found | None, new: bool) -> tuple[str, str, bool] | None:
        """A name that is called itself: a function of a module, a class, or the module."""
        if found is None:
            return None
        owner, _, name = found[0].rpartition(self.sep)
        if owner and entry(self.family, owner, name) is not None:
            return owner, name, found[1]
        if entry(self.family, found[0], "()") is not None:
            return found[0], "()", found[1]
        return (owner, name, found[1]) if owner else None

    def describe(self, call: Node) -> dict | None:
        """What is known about a call, as plain data. None when it is not a call of a known library."""
        c = self.called(call) if self.usable else None
        if c is None:
            return None
        owner, name, sure = c
        marks, shift = entry(self.family, owner, name), 0
        if self.family == "go" and (owner, name) in _GO_WRITES:
            args = _f(call, "arguments")
            to = self.type_of(args.named_children[0]) if args is not None and args.named_children else None
            if to is not None and to[0] == "net/http.ResponseWriter":
                marks = f"{marks or ''} 1!response 2!response 3!response 4!response"
        if marks is None and self.family == "csharp":
            marks, owner, shift = self._extension(name)
            sure = sure and marks is not None
        return _read(marks, f"{owner}{self.sep if owner else ''}{name}", sure, shift) if marks else None

    def _extension(self, name: str) -> tuple[str | None, str, int]:
        """A method that another class of an imported namespace adds to a type. Its first argument is the object."""
        for owner, names in _table("csharp")[0].items():
            space, _, typ = owner.rpartition(".")
            if name in names and space in self.wide and re.search(r"Extensions$|^SqlMapper$|^OrmLite\w+Api", typ):
                return names[name], owner, 1
        return None, "", 0

    def member(self, n: Node) -> str:
        """The marks of a field that is read or written: ``r.Body``, ``command.CommandText``."""
        if not self.usable or n.type not in _MEMBERS:
            return ""
        last = _f(n, "attribute", "property", "field", "name")
        found = self.object(_f(n, "object", "expression", "operand", "value"))
        marks = entry(self.family, found[0], _t(last)) if found else None
        return marks or ""


def _read(marks: str, name: str, sure: bool, shift: int = 0) -> dict | None:
    out: dict = {"name": name, "sure": sure, "weak": [], "strong": [], "sinks": {}, "steps": {}, "source": ""}
    for m in marks.split():
        if x := re.fullmatch(r"(\w+)!(\w+)(\?)?", m):
            out["sinks"][_place(x[1], shift)] = x[2]
            out["weak" if x[3] else "strong"].append(_place(x[1], shift))
        elif x := re.fullmatch(r"(\w+)([>=])(this)?", m):
            out["steps"].setdefault(_place(x[1], shift), []).append(("this" if x[3] else "result") + ("" if x[2] == ">" else "="))
        elif m[0] == "<":
            out["source"] = m[1:]
        elif m == "+":
            out["more"] = True
    out["weak"] = [at for at in out["weak"] if at not in out["strong"]]
    del out["strong"]
    return out if out["sinks"] or out["steps"] or out["source"] else None


def _place(at: str, shift: int) -> str:
    if at == "this":
        return "-1"
    return str(int(at) - shift) if at.isdigit() else at


def field_kind(marks: str, written: bool) -> str:
    """What a field is, from its marks: the sink that writing to it reaches, or the source that reading it is."""
    m = re.search(r"(?:^| )=!(\w+)" if written else r"(?:^| )\.<(\w+)", marks)
    return m[1] if m else ""


def argument(lib: dict | None, arg: dict) -> str:
    """The key of an argument in ``sinks`` and ``steps``: its name, or its position."""
    return arg["kw"] or str(arg["index"]) if lib is not None else ""


def words(kind: str) -> str:
    return _WORDS.get(kind, "")


def names_for(language: str, root: Node, split: Split) -> Names:
    return Names(language, root, split)


__all__ = ["Names", "argument", "entry", "field_kind", "names_for", "words"]
