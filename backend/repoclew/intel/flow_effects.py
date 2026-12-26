"""What well-known library calls do: the outside effect of a call, where outside values come in, and what makes a value safe.

The tables here go by names. ``sure`` is true only when the name says which library it is (``subprocess.run``), and
false when it rests on the name of a variable (``db.execute``). Where ``library`` knows the type of the object, that is
asked first: ``lib`` is what it says about a call.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .library import words as words_of

JS = "javascript jsx typescript tsx"
C = "c cpp"
_STORE = r"(?:\w*(?:[cC]ursor|[cC]onn|[cC]onnection|[dD]b|DB|[dD]atabase|[sS]ession|[tT]x|[tT]ransaction|[sS]tmt|[kK]nex|[pP]risma|[sS]equelize|[eE]ntityManager|[jJ]dbcTemplate|[rR]epo|[rR]epository|[rR]epositories|[dD]ao|DAO|[cC]ollection|[pP]do)|cur|em|pool)"
_STORE_ACTIONS = (r"(?:execute\w*|exec|query\w*|raw|prepare|run|all|scalars?|get_or_create|bulk_\w+|insert\w*|update\w*|delete\w*|upsert\w*|save\w*|persist|merge|remove\w*|find\w*|select\w*|create|add|add_all|commit|rollback|flush|fetch\w*|aggregate|count\w*|first|get"
                  r"|Exec\w*|Query\w*|Select|Get|Create|Save|Delete|First|Find|Update\w*|Where|Begin\w*|Commit|Rollback)")


@dataclass(frozen=True)
class Effect:
    kind: str  # database | network | file | process | output | time | random | response | page
    text: str
    sure: bool


# (languages, pattern over the whole callee, kind, words, sure). The first that fits counts.
_TABLE: list[tuple[str, str, str, str, bool]] = [
    ("python", r"(open|io\.open|codecs\.open|os\.(remove|unlink|rename|replace|mkdir|makedirs|rmdir|removedirs|listdir|scandir|walk|stat|chmod|chown|symlink|link|truncate|fdopen|open|utime)|shutil\.\w+|tempfile\.\w+|zipfile\.\w+|tarfile\.\w+|glob\.i?glob|os\.path\.(exists|isfile|isdir|getmtime|getsize))", "file", "Uses files", True),
    ("", rf"(?:.*(?:\.|->))?[$@_]*{_STORE}(?:\(\))?(?:\.|->){_STORE_ACTIONS}", "database", "Uses the database", False),
    ("python", r".*\.objects\.\w+", "database", "Uses the database", False),
    ("python", r".*\.(executemany|executescript|execute|fetchone|fetchall|fetchmany|scalar_one\w*)", "database", "Runs a database statement", False),
    ("ruby", r"[A-Z]\w*\.(where|find|find_by\w*|create!?|all|first|last|update_all|delete_all|destroy_all|exists\?|pluck)", "database", "Uses the database", False),
    ("ruby", r".*\.(save!?|update!?|destroy!?|update_attributes?)", "database", "Changes stored data", False),
    ("ruby", r"Arel(\.sql|::Nodes::SqlLiteral\.new)|.*\.(exec_params|async_exec\w*|exec_query|exec_prepared|select_(all|one|rows|values?))", "database", "Uses the database", False),
    ("php", r"([A-Z]\w*::(where|find\w*|create|all|first\w*|query|updateOrCreate|insert)|DB::\w+)", "database", "Uses the database", False),
    ("php", r"(mysqli_\w+|pg_\w+)", "database", "Uses the database", True),
    ("python", r"(subprocess\.(run|call|check_call|check_output|Popen|getoutput|getstatusoutput)|os\.(system|popen|exec\w+|spawn\w+|fork|kill|startfile)|asyncio\.create_subprocess_\w+)", "process", "Starts or controls another program", True),
    ("python", r"(eval|exec)", "process", "Runs text as code", True),
    (JS, r"(child_process\.\w+|(cp|childProcess)\.(exec|spawn|fork)\w*|exec(Sync|File|FileSync)|spawn(Sync)?|fork)", "process", "Starts another program", False),
    (JS, r"(eval|Function)", "process", "Runs text as code", True),
    ("go", r"(exec\.Command(Context)?|syscall\.Exec|os\.StartProcess)", "process", "Starts another program", True),
    ("java kotlin scala", r"(Runtime\.getRuntime\(\)\.exec|ProcessBuilder|.*[pP]rocessBuilder\.start)", "process", "Starts another program", True),
    ("csharp", r"(System\.Diagnostics\.)?Process\.Start", "process", "Starts another program", True),
    ("php", r"(exec|shell_exec|system|passthru|proc_open|popen|pcntl_exec)", "process", "Starts another program", True),
    ("php", r"eval", "process", "Runs text as code", True),
    ("ruby", r"(system|exec|spawn|Open3\.\w+|IO\.popen|Process\.spawn)", "process", "Starts another program", True),
    ("ruby", r"(eval|instance_eval|class_eval)", "process", "Runs text as code", True),
    ("rust", r"((std::)?process::)?Command::new", "process", "Starts another program", False),
    (C, r"(system|popen|_popen|exec[lv]p?e?|fork|CreateProcess[AW]?|ShellExecute\w*)", "process", "Starts another program", True),
    ("lua", r"(os\.execute|io\.popen)", "process", "Starts another program", True),
    ("python", r"((requests|httpx)\.(get|post|put|patch|delete|head|options|request|stream)|urllib\.request\.\w+|urlopen|urllib2\.urlopen|smtplib\.\w+|socket\.create_connection|websockets\.connect)", "network", "Uses the network", True),
    ("python", r"(.*[._])?(client|http|sock|socket|smtp|http_client|http_session)\.(get|post|put|patch|delete|request|send|sendall|sendto|sendmail|send_message|connect)", "network", "Uses the network", False),
    (JS, r"(fetch|(window|globalThis)\.fetch|axios(\.\w+)?|https?\.(request|get)|navigator\.sendBeacon|got(\.\w+)?|WebSocket|XMLHttpRequest|EventSource|\$\.(ajax|get|post|getJSON)|ky(\.\w+)?)", "network", "Uses the network", True),
    ("go", r"(http\.(Get|Post|PostForm|Head|NewRequest|NewRequestWithContext|ListenAndServe\w*|Serve)|net\.(Dial\w*|Listen\w*)|smtp\.SendMail)", "network", "Uses the network", True),
    ("go", r".*[cC]lient\.(Do|Get|Post)", "network", "Uses the network", False),
    ("java kotlin scala", r".*([rR]estTemplate|[wW]ebClient|[hH]ttpClient)\.\w+", "network", "Uses the network", False),
    ("csharp", r".*([hH]ttpClient|_http|_client)\.(Get|Post|Put|Delete|Send|Patch)\w*", "network", "Uses the network", False),
    ("php", r"(curl_exec|curl_init|fsockopen|mail|Http::\w+|stream_socket_client)", "network", "Uses the network", True),
    ("ruby", r"(Net::HTTP\.\w+|Faraday\.\w+|HTTParty\.\w+|RestClient\.\w+|Excon\.\w+|Typhoeus\.\w+|Faraday::Connection\.new|TCPSocket\.new)", "network", "Uses the network", True),
    ("rust", r"(reqwest::\w+|TcpStream::connect|TcpListener::bind)", "network", "Uses the network", True),
    (C, r"(connect|send|sendto|recv|recvfrom|curl_easy_perform|accept|listen)", "network", "Uses the network", False),
    ("python", r".*\.(write_text|write_bytes|read_text|read_bytes|unlink|rmdir|iterdir|rglob|touch|mkdir)", "file", "Uses files", False),
    (JS, r"(fs|fsp|fse|fsPromises|fs\.promises)\.\w+|Deno\.(read|write|open)\w*|Bun\.(file|write)", "file", "Uses files", True),
    (JS, r"((window\.)?(localStorage|sessionStorage))\.(setItem|removeItem|clear|getItem)", "file", "Uses the storage of the browser", True),
    ("go", r"(os\.(Open|OpenFile|Create|CreateTemp|ReadFile|WriteFile|Remove|RemoveAll|Rename|Mkdir|MkdirAll|MkdirTemp|Stat|Lstat|ReadDir|Chmod)|ioutil\.(ReadFile|WriteFile|ReadDir|Temp\w+)|filepath\.(Walk|WalkDir|Glob))", "file", "Uses files", True),
    ("java kotlin scala", r"((File(Input|Output)Stream|FileReader|FileWriter|RandomAccessFile)|Files\.\w+)", "file", "Uses files", True),
    ("csharp", r"((System\.IO\.)?(File|Directory)\.\w+|(FileStream|StreamWriter|StreamReader))", "file", "Uses files", True),
    ("php", r"(fopen|fwrite|fputs|file_put_contents|file_get_contents|file|unlink|rename|mkdir|rmdir|copy|move_uploaded_file|readfile|scandir)|Storage::\w+", "file", "Uses files", True),
    ("ruby", r"(File\.(open|read|write|delete|rename|binread|binwrite|new|readlines|foreach|exist\?)|FileUtils\.\w+|Dir\.\w+|IO\.\w+)", "file", "Uses files", True),
    ("rust", r"((std::)?fs::\w+|File::(open|create)|OpenOptions::new)", "file", "Uses files", True),
    (C, r"(fopen|freopen|fwrite|fputs|fputc|fread|fgets|fclose|remove|rename|unlink|open|creat|mkdir|rmdir)", "file", "Uses files", True),
    ("lua", r"(io\.(open|lines|read)|os\.(remove|rename))", "file", "Uses files", True),
    ("python", r"((flask\.)?(jsonify|make_response|render_template(_string)?|redirect|send_file|send_from_directory|stream_template)|HttpResponse\w*|JsonResponse|(JSON|HTML|PlainText|Redirect|File|Streaming)Response)", "response", "Makes the answer to a web request", False),
    (JS, r"(res|response|reply|ctx\.res|rep)(\.(status|type|set|header|code)\(.*\))*\.(send|json|jsonp|render|end|write|redirect|sendFile|sendStatus|download|cookie)", "response", "Answers a web request", False),
    ("go", r"(c|ctx|context)\.(JSON|IndentedJSON|SecureJSON|JSONP|PureJSON|AsciiJSON|String|HTML|XML|YAML|ProtoBuf|Data|File|Redirect|Render|AbortWithStatusJSON|SendString|Send|SendFile)", "response", "Answers a web request", False),
    ("go", r"(w|rw|c\.Writer)\.(Write|WriteString|WriteHeader)|http\.(Error|Redirect|ServeFile|ServeContent)", "response", "Answers a web request", False),
    ("java kotlin", r"(ResponseEntity(\.\w+)?|(res|resp|response)\.(getWriter\(\)\.\w+|sendRedirect|sendError))", "response", "Makes the answer to a web request", False),
    ("csharp", r"(Ok|Json|View|Redirect\w*|NotFound|BadRequest|Content|Created\w*|Results\.\w+)", "response", "Makes the answer to a web request", False),
    ("php", r"(response|view|redirect|header|response\(.*\)(->|\.)\w+)", "response", "Makes the answer to a web request", False),
    ("ruby", r"(render|redirect_to|send_file|send_data)", "response", "Makes the answer to a web request", False),
    (JS, r"document\.write(ln)?|.*\.(insertAdjacentHTML|appendChild|replaceChildren|insertBefore)", "page", "Changes the page", False),
    ("java kotlin", r"(model|modelMap|mav|modelAndView)\.(addAttribute|addObject|put|addAllAttributes)", "page", "Hands a value to the page template", False),
    ("python", r"(print|sys\.(stdout|stderr)\.write|click\.(echo|secho)|(logging|logger|log|LOG|_log|_logger|self\.logger|app\.logger|current_app\.logger)\.(debug|info|warning|warn|error|exception|critical|log)|warnings\.warn)", "output", "Writes to the output or a log", True),
    (JS, r"(console\.\w+|process\.(stdout|stderr)\.write|(logger|log)\.(debug|info|warn|error|trace|fatal))", "output", "Writes to the output or a log", True),
    ("go", r"(fmt\.(Print|Printf|Println|Fprint|Fprintf|Fprintln)|log\.(Print|Fatal|Panic)\w*|slog\.\w+|(logger|log)\.\w+)", "output", "Writes to the output or a log", True),
    ("java kotlin scala", r"(System\.(out|err)\.\w+|(log|logger|LOG|LOGGER)\.(trace|debug|info|warn|error)|println|print)", "output", "Writes to the output or a log", True),
    ("csharp", r"(Console\.\w+|_?(logger|log)\.Log\w*)", "output", "Writes to the output or a log", True),
    ("php", r"(printf|print_r|var_dump|error_log|Log::\w+)", "output", "Writes to the output or a log", True),
    ("ruby", r"(puts|p|print|warn|pp|(Rails\.)?logger\.\w+|\$std(out|err)\.\w+)", "output", "Writes to the output or a log", True),
    ("rust", r"(e?println|e?print|dbg|(log::)?(info|warn|error|debug|trace))", "output", "Writes to the output or a log", True),
    (C, r"(printf|fprintf|puts|putchar|perror|syslog|vprintf|vfprintf)", "output", "Writes to the output or a log", True),
    ("lua swift dart", r"(print|io\.write|NSLog|debugPrint|stdout\.write\w*)", "output", "Writes to the output or a log", True),
    ("python", r"(time\.\w+|datetime\.(datetime\.)?(now|utcnow|today)|(datetime\.)?date\.today|asyncio\.sleep|timezone\.now)", "time", "Depends on the time", True),
    (JS, r"(Date\.now|Date|performance\.now|setTimeout|setInterval|setImmediate|requestAnimationFrame)", "time", "Depends on the time", True),
    ("go", r"time\.(Now|Sleep|After|AfterFunc|Since|Until|NewTimer|NewTicker|Tick)", "time", "Depends on the time", True),
    ("java kotlin scala", r"(System\.(currentTimeMillis|nanoTime)|(Instant|LocalDate|LocalDateTime|LocalTime|ZonedDateTime|OffsetDateTime)\.now|Thread\.sleep)", "time", "Depends on the time", True),
    ("csharp", r"(Task\.Delay|Thread\.Sleep)", "time", "Depends on the time", True),
    ("php", r"(time|microtime|date|now|sleep|usleep|hrtime)", "time", "Depends on the time", True),
    ("ruby", r"(Time\.(now|current)|Date\.(today|current)|DateTime\.now|sleep)", "time", "Depends on the time", True),
    ("rust", r"((.*::)?(Instant|SystemTime|Utc|Local)::now|(std::)?thread::sleep)", "time", "Depends on the time", True),
    (C, r"(time|gettimeofday|clock|clock_gettime|sleep|usleep|nanosleep)", "time", "Depends on the time", True),
    ("python", r"(random\.\w+|secrets\.\w+|uuid\.uuid[14]|os\.urandom|uuid4)", "random", "Uses chance", True),
    (JS, r"(Math\.random|crypto\.(randomBytes|randomUUID|getRandomValues|randomInt)|uuidv?4|nanoid)", "random", "Uses chance", True),
    ("go", r"(rand\.\w+|uuid\.New\w*)", "random", "Uses chance", True),
    ("java kotlin scala", r"((Secure)?Random|Math\.random|UUID\.randomUUID)", "random", "Uses chance", True),
    ("csharp", r"(Random|Guid\.NewGuid|RandomNumberGenerator\.\w+)", "random", "Uses chance", True),
    ("php", r"(rand|mt_rand|random_int|random_bytes|uniqid)", "random", "Uses chance", True),
    ("ruby", r"(rand|SecureRandom\.\w+)", "random", "Uses chance", True),
    ("rust", r"(rand::\w+|thread_rng|Uuid::new_v4)", "random", "Uses chance", True),
    (C, r"(rand|random|srand|arc4random\w*)", "random", "Uses chance", True),
]
_COMPILED = [(set(langs.split()), re.compile(rf"(?:{rx})\Z", re.S), kind, words, sure) for langs, rx, kind, words, sure in _TABLE]

SINKS = frozenset({"database", "network", "response", "file", "process", "page"})
EFFECTS = SINKS | {"output"}
OF_EFFECT = {"written": "file"}

# Where a value comes in from outside: (languages, pattern over an expression or a callee, kind)
_SOURCES = [
    ("python", r"(flask\.|self\.)?request\.(args|form|values|json|data|files|cookies|headers|query_params|path_params|GET|POST|FILES|COOKIES|META|body|stream|get_json|get_data)\b.*", "request"),
    ("python", r"(input|sys\.stdin\.\w+|sys\.argv\b.*)", "input"), ("python", r"os\.(environ|getenv)\b.*", "environment"), ("python", r"(open|.*\.read_text|.*\.read_bytes|json\.load)", "file"),
    (JS, r"(req|request|ctx|ctx\.request|c\.req)\.(body|query|params|headers|cookies|files?|param|get|header)\b.*", "request"),
    (JS, r"(event|e|evt|ev)\.(target|currentTarget)\.(value|checked|files)\b.*|FormData|(window\.)?location\.(search|hash|href)\b.*|document\.cookie", "form"),
    (JS, r"process\.(env|argv)\b.*|import\.meta\.env\b.*", "environment"), (JS, r"(fs|fsp|fsPromises)\.read\w+", "file"),
    ("go", r"(c|ctx|context)\.(Param|Query|DefaultQuery|QueryArray|QueryMap|PostForm|DefaultPostForm|GetHeader|Cookie|FormFile|GetRawData|FormValue|QueryParam)", "request"),
    ("go", r"(r|req|request|c\.Request)\.(FormValue|PostFormValue|URL\b.*|Header\b.*|Body|Form\b.*|PostForm\b.*|Cookie)", "request"),
    ("go", r"os\.(Getenv|LookupEnv|Environ)", "environment"), ("go", r"os\.Args\b.*", "input"), ("go", r"(os|ioutil)\.ReadFile", "file"),
    ("java kotlin", r"(request|req|httpRequest|servletRequest)\.(getParameter\w*|getHeader\w*|getCookies|getInputStream|getReader|getQueryString|getPart)", "request"),
    ("java kotlin", r"System\.getenv", "environment"), ("java kotlin", r"Files\.read\w+", "file"),
    ("csharp", r"(HttpContext\.)?Request\.(Query|Form|Headers|Cookies|Body)\b.*", "request"), ("csharp", r"Environment\.GetEnvironmentVariable", "environment"), ("csharp", r"File\.Read\w+", "file"),
    ("php", r"\$_(GET|POST|REQUEST|COOKIE|FILES|SERVER)\b.*", "request"), ("php", r"(\$request|request\(\))->(input|get|query|post|all|validated|header|cookie|file)", "request"),
    ("php", r"(getenv|env|\$_ENV\b.*)", "environment"), ("php", r"(file_get_contents|fgets|fread)", "file"),
    ("ruby", r"(params|cookies|request\.\w+)\b.*", "request"), ("ruby", r"ENV\b.*", "environment"), ("ruby", r"(gets|STDIN\.\w+|ARGV\b.*)", "input"), ("ruby", r"File\.read\w*", "file"),
    ("rust", r"(std::)?env::(var|vars|args)", "environment"), ("rust", r"(std::)?fs::read\w*", "file"),
    (C, r"getenv", "environment"), (C, r"(gets|fgets|scanf|fscanf|getline|std::getline|recv)", "input"),
]
_IN = [(set(langs.split()), re.compile(rf"(?:{rx})\Z", re.S), kind) for langs, rx, kind in _SOURCES]

# Steps after which a value cannot carry text of the sender's choice to these sinks. Only what the name settles is listed.
_SAFE = [
    ("python", r"(int|float|bool|len|uuid\.UUID|ord|Decimal|decimal\.Decimal)", SINKS, "becomes a number or a fixed kind of value"),
    ("python", r"shlex\.quote", {"process"}, "is quoted for the shell"), ("python", r"((markupsafe|html|flask)\.)?escape|bleach\.clean", {"page", "response"}, "is escaped for a page"),
    ("python", r"(werkzeug\.utils\.)?secure_filename|os\.path\.basename", {"file"}, "loses its folders"), ("python", r"(urllib\.parse\.)?(quote|quote_plus|urlencode)", {"network"}, "is encoded for an address"),
    (JS, r"(Number|parseInt|parseFloat|Boolean|Number\.parse\w+)", SINKS, "becomes a number or a yes/no value"), (JS, r"encodeURIComponent", {"network"}, "is encoded for an address"),
    (JS, r"(DOMPurify\.sanitize|escapeHtml|_\.escape)", {"page", "response"}, "is cleaned for a page"), (JS, r"path\.basename", {"file"}, "loses its folders"),
    ("go", r"(strconv\.(Atoi|Parse(Int|Uint|Float|Bool))|len|uuid\.Parse)", SINKS, "becomes a number or a fixed kind of value"), ("go", r"(html\.EscapeString|template\.HTMLEscapeString)", {"page", "response"}, "is escaped for a page"),
    ("go", r"url\.(QueryEscape|PathEscape)", {"network"}, "is encoded for an address"), ("go", r"filepath\.Base", {"file"}, "loses its folders"),
    ("java kotlin", r"((Integer|Long|Double|Float|Boolean)\.(parse\w+|valueOf)|UUID\.fromString)", SINKS, "becomes a number or a fixed kind of value"), ("java", r"(HtmlUtils\.htmlEscape|StringEscapeUtils\.escapeHtml\d?)", {"page", "response"}, "is escaped for a page"),
    ("csharp", r"((int|long|double|decimal|bool|Guid)\.Parse|Guid|Convert\.To(Int|Double|Boolean|Decimal)\w*)", SINKS, "becomes a number or a fixed kind of value"), ("csharp", r"(HttpUtility|WebUtility)\.HtmlEncode", {"page", "response"}, "is escaped for a page"),
    ("php", r"(intval|floatval|boolval|count|strlen)", SINKS, "becomes a number"), ("php", r"(htmlspecialchars|htmlentities)", {"page", "response"}, "is escaped for a page"), ("php", r"escapeshellarg", {"process"}, "is quoted for the shell"), ("php", r"basename", {"file"}, "loses its folders"),
    ("ruby", r"(.*\.(to_i|to_f|length|size|count)|Integer|Float)", SINKS, "becomes a number"), ("ruby", r"(ERB::Util\.html_escape|CGI\.escapeHTML)", {"page", "response"}, "is escaped for a page"), ("ruby", r"(Shellwords\.escape|.*\.shellescape)", {"process"}, "is quoted for the shell"),
    ("ruby", r"File\.basename", {"file"}, "loses its folders"),
]
_CLEAN = [(set(langs.split()), re.compile(rf"(?:{rx})\Z", re.S), frozenset(kinds), words) for langs, rx, kinds, words in _SAFE]

# Library calls whose result is made from what goes in, and calls whose result only says something about it.
KEEPS = re.compile(r"^(str|int|float|bool|bytes|list|tuple|dict|set|frozenset|sorted|reversed|round|abs|sum|repr|strip|lstrip|rstrip|lower|upper|title|capitalize|casefold|replace|split|rsplit|splitlines|partition|join|format|encode|decode|zfill|ljust|rjust|removeprefix|removesuffix|copy|deepcopy|loads|dumps"
                   r"|trim|trimStart|trimEnd|toLowerCase|toUpperCase|toString|slice|substring|substr|concat|padStart|padEnd|parse|stringify|parseInt|parseFloat|Number|String|Boolean|toFixed|flat|from|keys|values|entries"
                   r"|TrimSpace|Trim|ToLower|ToUpper|Split|Join|Replace|ReplaceAll|Sprintf|Sprint|Itoa|Atoi|Marshal|append|string|int64|byte|valueOf|toLower|toUpper|ToString|Parse|to_s|to_i|to_f|to_sym|downcase|upcase|chomp|gsub|to_owned|to_string|clone|unwrap|expect|as_str|as_ref"
                   r"|strtolower|strtoupper|str_replace|implode|explode|sprintf|intval|strval|json_encode|json_decode|escape|quote|encodeURIComponent|decodeURIComponent|htmlspecialchars)$")
ABOUT = re.compile(r"^(len|isinstance|issubclass|hasattr|callable|type|id|hash|startswith|endswith|startsWith|endsWith|includes|contains|Contains|HasPrefix|HasSuffix|isEmpty|is_empty|is_none|is_some|is_ok|is_err|isdigit|isalpha|isNaN|isArray|isInteger|has|hasOwnProperty|containsKey|equals|equalsIgnoreCase"
                   r"|any|all|count|indexOf|index|strlen|empty|isset|is_null|is_array|nil\?|empty\?|include\?|cap|exists|isfile|isdir|strcmp|sizeof)$")
ASSERTS = re.compile(r"^(?:.*[.:])?(assert|requireNonNull|checkNotNull|checkArgument|checkState|require|requireNotNull|check|invariant|assertNotNull|ThrowIfNull|ThrowIfNullOrEmpty|debug_assert|assert_eq|assert_ne)$")


def effect_of(language: str, callee: str, given: bool = True, lib: dict | None = None) -> Effect | None:
    """The outside effect that a callee such as ``cursor.execute`` has. ``given``: it receives arguments.

    A library that is known for certain corrects a guess from the name of a variable. It never takes an effect away.
    """
    named = _by_name(language, callee, given)
    kinds = [OF_EFFECT.get(k, k) for k in (*lib["sinks"].values(), lib["source"]) if OF_EFFECT.get(k, k) in EFFECTS] if lib else []
    if not kinds or named is not None and (named.sure or not lib["sure"] and named.kind not in kinds):
        return named
    if named is not None and named.kind in kinds:
        return Effect(named.kind, named.text, lib["sure"])
    return Effect(kinds[0], words_of(kinds[0]), lib["sure"])


@lru_cache(maxsize=4096)
def _by_name(language: str, callee: str, given: bool) -> Effect | None:
    if not given and callee.endswith((".json", ".text")):
        return None  # response.json() reads an answer, res.json(data) sends one
    callee = callee[:200]
    for langs, rx, kind, words, sure in _COMPILED:
        if (not langs or language in langs) and rx.match(callee):
            return Effect(kind, words, sure)
    return None


def source_of(language: str, expression: str, lib: dict | None = None) -> str:
    """request | form | input | environment | file | database | network, or an empty string. The last two only from ``lib``."""
    return lib["source"] if lib and lib["source"] else _source_by_name(language, expression)


@lru_cache(maxsize=4096)
def _source_by_name(language: str, expression: str) -> str:
    expression = expression[:200]
    return next((kind for langs, rx, kind in _IN if language in langs and rx.match(expression)), "")


@lru_cache(maxsize=4096)
def cleaned_by(language: str, callee: str) -> tuple[frozenset[str], str]:
    """(kinds of sink that this call makes a value safe for, words that say how)."""
    callee = callee[:200]
    return next(((kinds, words) for langs, rx, kinds, words in _CLEAN if language in langs and rx.match(callee)), (frozenset(), ""))


__all__ = ["ABOUT", "ASSERTS", "KEEPS", "SINKS", "Effect", "cleaned_by", "effect_of", "source_of"]
