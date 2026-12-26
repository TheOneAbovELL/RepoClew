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
_BUILT_IN = re.compile(r"(^|\.)(pre|post)_(save|delete|init|migrate)$|(^|\.)(m2m_changed|class_prepared|request_started|request_finished|setting_changed|got_request_exception|user_logged_in|user_logged_out|user_login_failed|connection_created)$")


def _short(n, text, limit: int = 600) -> str:  # noqa: ANN001
    return text(n)[:limit] if n.end_byte - n.start_byte < 20_000 else ""


def on_call(out: ParsedFile, ref: CallRef, args, items: list, text, lang: str, handler: str) -> None:  # noqa: ANN001
    name, recv = ref.name, ref.receiver.rsplit(".", 1)[-1]

    def note(role: str, **what: object) -> None:
        out.channels.append({"role": role, "name": "", "line": ref.line, "caller": ref.caller, "handler": ""} | what)

    if lang == "python" and _python(ref, args, items, text, note):
        return
    if lang in _JS and _javascript(ref, args, items, text, note, handler):
        return
    if items and name in ("publishEvent", "Publish", "dispatch", "event", "dispatchSync", "Send") and lang in ("java", "kotlin", "php", "csharp"):
        first = _short(items[0], text, 200)
        made = re.match(r"^(?:new\s+)?\\?(?:\w+[.\\])*([A-Z]\w+)\s*\(", first)
        if made or re.match(r"^\$?\w+$", first) and name in ("publishEvent", "Publish"):
            return note("send", type=made[1] if made else "", value="" if made else first.lstrip("$"))
    if lang == "php" and name in ("dispatch", "dispatchSync", "dispatchIf") and (m := re.match(r"^\\?(?:\w+\\)*([A-Z]\w+)$", ref.receiver)):  # SendMail::dispatch($order)
        return note("send", type=m[1])
    topic = ref.arg0
    if not _is_topic(topic):
        return
    if name == "trigger" and not _QUEUE.search(recv) and "$" not in ref.receiver:  # editor.trigger("test", "type"): a command, not an event
        return
    if (_SENDERS.match(name) and recv or name in ("add", "send") and _QUEUE.search(recv)) and lang != "ruby":
        note("send", name=topic, on=ref.receiver if name == "add" else "")
    elif _RECEIVERS.match(name) and recv and recv not in ("process", "$", "document", "window", "body") and not re.match(r"^\$\(|^jQuery\b", ref.receiver):
        note("receive", name=topic, handler=handler, inline=not handler)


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


def _javascript(ref: CallRef, args, items: list, text, note, handler: str) -> bool:  # noqa: ANN001
    from .frameworks import _assigned_to
    name, recv = ref.name, ref.receiver
    if ref.kind == "new" and name in ("Queue", "Bull") and ref.arg0:
        note("queue", name=ref.arg0, on=_assigned_to(args, text))
    elif ref.kind == "new" and name == "Worker" and ref.arg0 and len(items) > 1 and not re.search(r"\.[jt]s$", ref.arg0):
        note("receive", name=ref.arg0, handler=handler if len(items) == 2 else _name(items[1], text), inline=items[1].type in ("arrow_function", "function_expression"))
    elif name == "process" and recv and recv != "process" and items and re.search(r"queue$", recv, re.I):
        note("receive", name=ref.arg0, on=recv, handler=handler, inline=not handler)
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
