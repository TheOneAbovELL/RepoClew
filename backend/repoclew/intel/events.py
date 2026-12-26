"""Queues, events and signals: the sender and the receiver share a name or a type and nothing else.

Fills ``ParsedFile.channels`` while a file is parsed; ``connecting.link_events`` pairs the two sides. An entry has a
``role`` (send, receive or queue), ``line``, ``caller``, what identifies the event, and for receivers the ``handler``:

- ``name``: a literal name of an event, a topic or a queue.
- ``type``: the class of the event, for Spring, Laravel and MediatR.
- ``signal``: an expression that stands for a signal object, for Django.
- ``target``: the function or class to be run by a worker.
- ``on``: the variable of the queue that is used; a ``queue`` entry says what that variable is called outside.
"""

from __future__ import annotations

import re

from .model import FUNCTION_KINDS, CallRef, ParsedFile

_JS = {"javascript", "jsx", "typescript", "tsx"}
QUIET = {"error", "data", "end", "close", "open", "message", "connect", "connection", "disconnect", "finish", "exit", "change", "click", "input", "submit", "load", "ready", "listening",
         "request", "response", "timeout", "drain", "pipe", "abort", "resize", "scroll", "keydown", "keyup", "keypress", "focus", "blur", "SIGINT", "SIGTERM", "uncaughtException", "start", "stop",
         "mousedown", "mouseup", "mousemove", "mouseenter", "mouseleave", "mouseover", "mouseout", "touchstart", "touchend", "touchmove", "dblclick", "contextmenu", "wheel", "unload", "beforeunload", "popstate"}
_SENDERS = re.compile(r"^(emit|publish|publishEvent|produce|sendToQueue|convertAndSend|trigger|broadcast|emitAsync|Publish)$")
_RECEIVERS = re.compile(r"^(on|once|addListener|subscribe|consume|Subscribe|QueueSubscribe)$")
_QUEUE = re.compile(r"(queue|kafka|kafkatemplate|producer|client|broker|channel|bus|events?|emitter|redis|pubsub|socket|io)$", re.I)
_LISTENER = re.compile(r"@(?:KafkaListener|RabbitListener|JmsListener|SqsListener|OnEvent|MessagePattern|EventPattern|Process|Processor|SubscribeMessage)\(")
_STR = re.compile(r"[\"'`]([^\"'`]*)[\"'`]")
_BROKER = re.compile(r"(?i)kafka|amqp|rabbit|jms|sqs|pulsar|nats")
_BUILT_IN = re.compile(r"(^|\.)(pre|post)_(save|delete|init|migrate)$|(^|\.)(m2m_changed|class_prepared|request_started|request_finished|setting_changed|got_request_exception|user_logged_in|user_logged_out|user_login_failed|connection_created)$")


def _short(n, text, limit: int = 600) -> str:  # noqa: ANN001
    return text(n)[:limit] if n.end_byte - n.start_byte < 20_000 else ""


def on_call(out: ParsedFile, ref: CallRef, args, items: list, text, lang: str, handler: str) -> None:  # noqa: ANN001
    name, recv = ref.name, ref.receiver.rsplit(".", 1)[-1]

    def note(role: str, **what: object) -> None:
        out.channels.append({"role": role, "name": "", "line": ref.line, "caller": ref.caller, "handler": ""} | what)

    if lang == "python" and _python(ref, args, items, text, note):
        return
    if lang in _JS and _javascript(ref, args, items, text, note, handler, out):
        return
    if items and name in ("publishEvent", "Publish", "dispatch", "event", "dispatchSync", "Send") and lang in ("java", "kotlin", "php", "csharp"):
        first = _short(items[0], text, 200)
        made = re.match(r"^(?:new\s+)?\\?(?:\w+[.\\])*([A-Z]\w+)\s*\(", first)
        if made or re.match(r"^\$?\w+$", first) and name in ("publishEvent", "Publish"):
            return note("send", type=made[1] if made else "", value="" if made else first.lstrip("$"))
    if lang == "php" and name in ("dispatch", "dispatchSync", "dispatchIf") and (m := re.match(r"^\\?(?:\w+\\)*([A-Z]\w+)$", ref.receiver)):  # SendMail::dispatch($order)
        return note("send", type=m[1])
    if lang == "go" and _go(out, ref, args, items, text, note):
        return
    topic = ref.arg0
    if lang in ("java", "kotlin") and name in ("stream", "table", "globalTable", "to", "through") and _is_topic(topic) and any("kafka.streams" in i.module for i in out.imports):
        return note("send" if name == "to" else "receive", name=topic)
    if lang in ("java", "kotlin") and name in ("send", "convertAndSend", "basicPublish", "basicConsume") and not topic and items and any(_BROKER.search(i.module) for i in out.imports):
        at = 1 if name == "basicPublish" and len(items) > 1 else 0
        said = _short(items[at], text, 200)
        made = re.match(r"^new\s+ProducerRecord\s*<[^>]*>\s*\(\s*([\w.]+|\"[^\"]+\")", said)
        said = made[1] if made else said
        if re.fullmatch(r"\"[^\"]+\"", said):
            return note("receive" if name == "basicConsume" else "send", name=said.strip('"'))
        if re.fullmatch(r"[\w.]+", said):
            return note("receive" if name == "basicConsume" else "send", expr=said)
    if not _is_topic(topic):
        return
    if name == "trigger" and not _QUEUE.search(recv) and "$" not in ref.receiver:  # editor.trigger("test", "type"): a command, not an event
        return
    if (_SENDERS.match(name) and recv or name in ("add", "send") and (_QUEUE.search(recv) or name == "send" and lang in ("java", "kotlin") and any(_BROKER.search(i.module) for i in out.imports))) and lang != "ruby":
        note("send", name=topic, on=ref.receiver if name == "add" else "")
    elif name in ("asyncIterator", "asyncIterableIterator") and recv:  # GraphQL subscriptions: the function that asks for the events gives them on
        note("receive", name=topic)
    elif _RECEIVERS.match(name) and recv and recv not in ("process", "$", "document", "window", "body") and not re.match(r"^\$\(|^jQuery\b", ref.receiver):
        note("receive", name=topic, handler=handler, inline=not handler)


def _go(out: ParsedFile, ref: CallRef, args, items: list, text, note) -> bool:  # noqa: ANN001
    """RabbitMQ: ``ch.PublishWithContext(ctx, "", q.Name, ...)`` and ``ch.Consume(q.Name, ...)``."""
    if ref.name not in ("Publish", "PublishWithContext", "Consume", "ConsumeWithContext") or not any("amqp" in i.module for i in out.imports):
        return False
    shift = ref.name.endswith("WithContext")
    at = (1 if "Publish" in ref.name else 0) + shift
    if len(items) <= at:
        return False
    said = _short(items[at], text, 200)
    role = "send" if "Publish" in ref.name else "receive"
    if m := re.fullmatch(r"\"([^\"]+)\"", said):
        note(role, name=m[1])
    elif re.fullmatch(r"[\w.]+", said):
        note(role, expr=said)
    return True


def _known_here(expr: str, decoded: str) -> str:
    """The text behind a name in the same file: ``const queue = "jobs"``, ``QUEUE = "jobs"``, and in Go a queue that was declared."""
    head, _, last = expr.partition(".")
    if last == "Name" and (m := re.search(rf"\b{re.escape(head)}\s*(?:,\s*\w+)?\s*:?=\s*\w+\.QueueDeclare\(\s*\"([^\"]+)\"", decoded)):
        return m[1]
    if m := re.search(rf"(?<![\w.]){re.escape(expr.rsplit('.', 1)[-1] if '.' not in expr or expr.startswith('this.') else expr)}\s*(?::\s*[\w<>]+\s*)?:?=\s*[\"'`]([^\"'`$\n]+)[\"'`]", decoded):
        return m[1]
    return ""


def _is_topic(topic: str) -> bool:
    return 3 <= len(topic) <= 120 and topic not in QUIET and not topic.startswith(("/", "http")) and re.search(r"[\s{}$<>]", topic) is None


def _python(ref: CallRef, args, items: list, text, note) -> bool:  # noqa: ANN001
    name, recv = ref.name, ref.receiver
    whole = _short(args, text) if name in ("basic_publish", "basic_consume", "KafkaConsumer", "subscribe", "connect", "send_task") else ""
    if name == "basic_publish" and (m := re.search(r"\brouting_key\s*=\s*[\"']([^\"']+)", whole)):
        note("send", name=m[1])
    elif name == "basic_consume" and (m := re.search(r"\bqueue\s*=\s*[\"']([^\"']+)", whole)):
        by = re.search(r"\bon_message_callback\s*=\s*([\w.]+)", whole)
        note("receive", name=m[1], handler=by[1] if by else "", inline=not by)
    elif name == "KafkaConsumer" or name == "subscribe" and re.match(r"^\(\s*(?:topics\s*=\s*)?\[", whole):
        head = whole.split("[", 1)[-1].split("]")[0] if name == "subscribe" else re.split(r"\w+\s*=", whole)[0]
        for topic in _STR.findall(head)[:5]:
            note("receive", name=topic)
    elif name == "send_task" and ref.arg0:
        note("send", target=ref.arg0.rsplit(".", 1)[-1], name=ref.arg0)
    elif name in ("enqueue", "enqueue_in", "enqueue_at") and recv and items:
        target = next((x for x in (_short(i, text, 120) for i in items) if re.match(r"^[A-Za-z_][\w.]*$", x)), "") if name != "enqueue" else _short(items[0], text, 120)
        if re.match(r"^[A-Za-z_][\w.]*$", target):
            note("send", target=target)
    elif name in ("send", "send_robust") and recv and re.search(r"\bsender\s*=", _short(args, text)) or name == "send_robust" and recv:
        note("send", signal=recv)
    elif name == "connect" and recv and items and items[0].type in ("identifier", "attribute"):
        sender = re.search(r"\bsender\s*=\s*([\w.]+)", whole)
        note("receive", signal=recv, handler=_short(items[0], text, 100), sender=sender[1] if sender else "")
    else:
        return False
    return True


def _javascript(ref: CallRef, args, items: list, text, note, handler: str, calls_of: ParsedFile) -> bool:  # noqa: ANN001
    from .frameworks import _assigned_to
    name, recv = ref.name, ref.receiver
    bridge = recv.rsplit(".", 1)[-1]
    if name in ("callMain", "callRenderer", "answerMain", "answerRenderer", "callFocusedRenderer") and any("electron-better-ipc" in i.module for i in calls_of.imports):
        said = next((m[1] for i in items[:2] if (m := re.fullmatch(r"[\"'`]([^\"'`$]+)[\"'`]", _short(i, text, 200)))), "")
        if said:
            note("send", command=said) if name.startswith("call") else note("receive", command=said, handler=handler, inline=not handler)
    elif name in ("emit", "on", "once") and ref.arg0 in ("message", "error", "data", "connect") and ref.arg0 == "message" and any(i.module.split("/")[0] in ("socket.io", "socket.io-client") for i in calls_of.imports):
        note("send" if name == "emit" else "receive", name=ref.arg0, **({} if name == "emit" else {"handler": handler, "inline": not handler}))
    elif name in ("sendToQueue", "consume", "publish", "assertQueue") and items and re.fullmatch(r"[\w$.]+", said := _short(items[0], text, 100)) and any(i.module.startswith("amqp") for i in calls_of.imports):
        if name == "consume":
            note("receive", expr=said, handler=handler, inline=not handler)
        elif name == "sendToQueue":
            note("send", expr=said)
        return name != "publish"
    elif ref.arg0 and (bridge in ("ipcRenderer", "ipcMain") or name in ("send", "postMessage") and recv.endswith("webContents")):  # Electron: the window and the main process
        if name in ("handle", "handleOnce", "on", "once", "addListener"):
            note("receive", command=ref.arg0, handler=handler, inline=not handler)
        elif name in ("invoke", "send", "sendSync", "sendToHost"):
            note("send", command=ref.arg0)
        else:
            return False
    elif name == "invoke" and re.fullmatch(r"\w+", ref.arg0) and recv in ("", "core", "tauri") and items:  # Tauri: a function of the Rust side
        note("send", command=ref.arg0, tauri=True)
    elif name in ("listen", "once") and ref.arg0 and len(items) > 1 and any("@tauri-apps" in i.module for i in calls_of.imports):
        note("receive", name=ref.arg0, handler=handler, inline=not handler)
    elif ref.kind == "new" and name in ("Queue", "Worker") and not ref.arg0 and items and re.fullmatch(r"[\w$.]+", said := _short(items[0], text, 100)) and any("bull" in i.module for i in calls_of.imports):
        if name == "Queue":
            note("queue", expr=said, on=_assigned_to(args, text))
        else:
            note("receive", expr=said, handler=_name(items[1], text) if len(items) > 1 else "", inline=len(items) < 2 or not _name(items[1], text))
    elif ref.kind == "new" and name in ("Queue", "Bull") and ref.arg0:
        note("queue", name=ref.arg0, on=_assigned_to(args, text))
    elif ref.kind == "new" and name == "Worker" and ref.arg0 and len(items) > 1 and not re.search(r"\.[jt]s$", ref.arg0):
        note("receive", name=ref.arg0, handler=handler if len(items) == 2 else _name(items[1], text), inline=items[1].type in ("arrow_function", "function_expression"))
    elif name == "process" and recv and recv != "process" and items and re.search(r"queue$", recv, re.I):
        note("receive", name=ref.arg0, on=recv, handler=handler, inline=not handler)
    elif name == "add" and recv and not ref.arg0 and len(items) >= 2 and re.search(r"queue$", recv, re.I) and re.fullmatch(r"[\w$.]+", _short(items[0], text, 100)):
        note("send", on=recv, only_queue=True)  # mails.add(JOBS.welcome, {...}): the name of the job is a constant
    elif name == "add" and recv and ref.arg0 and len(items) >= 2 and not _QUEUE.search(recv.rsplit(".", 1)[-1]):
        note("send", name=ref.arg0, on=recv, only_queue=True)  # what the variable holds may be known in another file
    elif name in ("send", "sendBatch", "subscribe") and items and items[0].type == "object" and (found := re.findall(r"\btopics?\s*:\s*(\[[^\]]*\]|[\"'`][^\"'`]+[\"'`])", _short(items[0], text, 2000))):
        for topic in _STR.findall(" ".join(found))[:5]:
            note("receive" if name == "subscribe" else "send", name=topic)
    else:
        return False
    return True


def _name(n, text) -> str:  # noqa: ANN001
    raw = _short(n, text, 120)
    return raw if re.match(r"^[\w$.]+$", raw) else ""


def on_decorator(out: ParsedFile, s, d: str, i: int) -> None:  # noqa: ANN001
    """Functions and classes that a queue, an event or a signal starts."""
    base = {"role": "receive", "name": "", "line": s.start_line, "caller": i, "handler": "", "stated": True}
    if _LISTENER.match(d):
        for name in _STR.findall(d)[:3]:
            if len(name) > 2:
                out.channels.append(base | {"name": name})
    elif re.match(r"@(?:Transactional)?EventListener\b", d) and s.kind in FUNCTION_KINDS:
        named = re.search(r"([A-Z]\w+)(?:\.class|::class)", d)
        param = re.search(r"\(\s*(?:final\s+)?(?:@\w+\s+)*(?:([A-Z]\w+)(?:<[^>]*>)?\s+\w+|\w+\s*:\s*([A-Z]\w+))", s.signature)
        if named or param:
            out.channels.append(base | {"type": named[1] if named else param[1] or param[2]})
    elif out.language == "python" and (m := re.match(r"@receiver\(\s*(\[[^\]]*\]|\([^)]*\)|[\w.]+)", d)):
        sender = re.search(r"\bsender\s*=\s*([\w.]+)", d)
        for signal in re.findall(r"[\w.]+", m[1])[:5]:
            out.channels.append(base | {"signal": signal, "sender": sender[1] if sender else ""})
    elif out.language == "python" and re.match(r"@(?:\w+\.)*(?:shared_task|task|actor|job)\b", d):
        s.meta["task"] = True


def finish(out: ParsedFile, decoded: str) -> None:
    """Receivers that a base class or the type of a parameter gives away."""
    lang = out.language
    for ch in out.channels:
        if ch.get("expr") and (said := _known_here(ch["expr"], decoded)):
            ch["name"] = said
            del ch["expr"]
    if lang == "rust" and "command" in decoded:
        by_line = {s.name_line: i for i, s in enumerate(out.symbols) if s.kind == "function"}
        for m in re.finditer(r"#\[\s*(?:tauri::)?command\b[^\]]*\]\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)", decoded):
            if (i := by_line.get(decoded.count("\n", 0, m.start(1)) + 1)) is not None:
                out.channels.append({"role": "receive", "name": "", "command": m[1], "line": out.symbols[i].name_line, "caller": i, "handler": "", "stated": True})
    placed = [(s.start_line, i) for i, s in enumerate(out.symbols) if s.meta.get("callback") == "event"] if lang in _JS else []
    for ch in out.channels if placed else ():
        if ch.get("inline") and (at := next((i for line, i in placed if 0 <= line - ch["line"] <= 3 and (ch["name"] in out.symbols[i].signature)), None)) is not None:
            ch["caller"], ch["inline"], ch["placed"] = at, False, True  # bus.on("paid", () => ...): the function has a place of its own
    if lang == "typescript" and "InjectQueue" in decoded:
        for name, var in re.findall(r"@InjectQueue\(\s*[\"'`]([^\"'`]+)[\"'`]\s*\)\s*(?:(?:private|public|protected|readonly)\s+)*(\w+)", decoded):
            out.channels.append({"role": "queue", "name": name, "line": 1, "caller": None, "handler": "", "on": f"this.{var}"})
    for i, s in enumerate(out.symbols):
        if s.kind not in FUNCTION_KINDS or s.parent is None or lang not in ("java", "kotlin", "php", "csharp"):
            continue
        owner = out.symbols[s.parent]
        event = None
        if lang == "php" and s.name in ("handle", "__invoke"):
            event = re.search(r"\(\s*\\?(?:\w+\\)*([A-Z]\w+)\s+\$\w+", s.signature) if not owner.name.endswith("Middleware") else None
        elif lang == "csharp" and s.name == "Handle":
            event = re.search(r"\b(?:INotificationHandler|IRequestHandler)<\s*(\w+)", owner.signature)
        elif lang in ("java", "kotlin") and s.name == "onApplicationEvent":
            event = re.search(r"\bApplicationListener<\s*(\w+)", owner.signature)
        if event and event[1] not in ("Request", "Closure"):
            out.channels.append({"role": "receive", "name": "", "type": event[1], "line": s.start_line, "caller": i, "handler": "", "stated": True})
