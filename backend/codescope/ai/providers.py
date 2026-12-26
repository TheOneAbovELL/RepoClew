"""Model providers behind one small interface.

Application code asks for structured JSON or a text stream and never sees a
provider SDK. Adding a provider means adding one class here.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Protocol

from ..config import get_settings
from .vendors import VENDORS, is_near

if TYPE_CHECKING:
    import httpx  # loaded when a provider is used: it takes a noticeable part of the start

log = logging.getLogger("codescope.ai")


class AIUnavailable(Exception):
    """The provider could not answer. The message is safe to show.

    ``kind`` is one of key, model, limit, size, credit, refused, format, down. ``wait`` is how many seconds the provider asks for.
    ``again`` is false where a second try could be charged twice or cannot help. ``usage`` is what an unusable answer cost.
    """

    def __init__(self, message: str, kind: str = "down", wait: float = 0, again: bool = True, usage: Usage | None = None):
        super().__init__(message)
        self.kind, self.wait, self.again, self.usage = kind, wait, again, usage


def waiting(raw: str | None) -> float:
    """The seconds of a ``retry-after`` header, at most a day."""
    try:
        return min(86_400.0, max(0.0, float(raw or 0)))
    except ValueError:
        return 0.0


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Completion:
    data: dict[str, Any] = field(default_factory=dict)
    usage: Usage = field(default_factory=Usage)


class Provider(Protocol):
    name: str
    model: str
    label: str
    budget: int  # tokens that one request may carry

    def structured(self, system: str, prompt: str, schema: dict[str, Any]) -> Completion: ...

    def stream(self, system: str, messages: list[dict[str, str]], usage: Usage) -> Iterator[str]:
        """Yield text; fill ``usage`` before finishing."""
        ...


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, key: str, base_url: str, effort: str, timeout: float, label: str = "", budget: int = 60_000):
        import anthropic

        self.sdk, self.model, self.effort, self.budget = anthropic, model, effort, budget
        self.plain = False  # set for a model that does not know effort or fallbacks
        self.label = label or f"Anthropic ({model})"
        # The base URL is always explicit so that ANTHROPIC_BASE_URL on the host cannot redirect source code elsewhere.
        self.client = anthropic.Anthropic(api_key=key, base_url=base_url or "https://api.anthropic.com", timeout=timeout, max_retries=0)  # ``Route`` decides about a second try

    def _args(self, system: str, messages: list[dict[str, str]], schema: dict | None = None) -> dict[str, Any]:
        output: dict[str, Any] = {} if self.plain else {"effort": self.effort}
        if schema:
            output["format"] = {"type": "json_schema", "schema": schema}
        if self.plain:
            return {"model": self.model, "max_tokens": 8_000, "messages": messages, "system": system} | ({"output_config": output} if output else {})
        # On a policy decline the API retries on a fallback model inside the same call.
        return {"model": self.model, "max_tokens": 32_000, "messages": messages, "output_config": output, "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default",
                "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]}

    def _explain(self, exc: Exception) -> AIUnavailable:
        a = self.sdk
        log.warning("Anthropic request failed: %s", type(exc).__name__)
        if isinstance(exc, a.AuthenticationError | a.PermissionDeniedError):
            return AIUnavailable("The AI provider rejected the configured key.", "key")
        if isinstance(exc, a.NotFoundError):
            return AIUnavailable(f"The AI provider does not offer the model “{self.model}”.", "model")
        if isinstance(exc, a.RateLimitError):
            return AIUnavailable("The AI provider is limiting requests. Try again shortly.", "limit", waiting(exc.response.headers.get("retry-after")))
        if isinstance(exc, a.APIStatusError):
            return AIUnavailable("The AI provider returned an error.")
        return AIUnavailable("The AI provider could not be reached.", again=not isinstance(exc, a.APITimeoutError))

    def structured(self, system: str, prompt: str, schema: dict[str, Any]) -> Completion:
        try:
            with self.client.beta.messages.stream(**self._args(system, [{"role": "user", "content": prompt}], schema)) as s:
                msg = s.get_final_message()
        except self.sdk.BadRequestError as exc:
            if self.plain:
                raise self._explain(exc) from exc
            self.plain = True
            return self.structured(system, prompt, schema)
        except self.sdk.APIError as exc:
            raise self._explain(exc) from exc
        except ValueError as exc:
            raise AIUnavailable("The AI provider returned an unreadable answer.", "format") from exc
        used = Usage(msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0) + (msg.usage.cache_creation_input_tokens or 0), msg.usage.output_tokens)
        if msg.stop_reason != "end_turn":
            raise AIUnavailable("The AI provider declined this request.", "refused", usage=used) if msg.stop_reason == "refusal" else AIUnavailable("The AI answer was incomplete.", "format", usage=used)
        text = next((b.text for b in reversed(msg.content) if b.type == "text"), "")
        return Completion(_json(text, used), used)

    def stream(self, system: str, messages: list[dict[str, str]], usage: Usage) -> Iterator[str]:
        try:
            with self.client.beta.messages.stream(**self._args(system, messages)) as s:
                yield from s.text_stream
                msg = s.get_final_message()
        except self.sdk.BadRequestError as exc:
            if self.plain:
                raise self._explain(exc) from exc
            self.plain = True  # refused before anything was written
            yield from self.stream(system, messages, usage)
            return
        except self.sdk.APIError as exc:
            raise self._explain(exc) from exc
        usage.input_tokens = msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0) + (msg.usage.cache_creation_input_tokens or 0)
        usage.output_tokens = msg.usage.output_tokens
        if msg.stop_reason == "refusal":
            raise AIUnavailable("The AI provider declined this request.", "refused")

    def models(self) -> list[str]:
        try:
            return [m.id for m in self.client.models.list(limit=100)]
        except self.sdk.APIError as exc:
            raise self._explain(exc) from exc


class OpenAICompatibleProvider:
    """Any server that speaks the chat-completions protocol: OpenAI, OpenRouter, vLLM, Ollama, LM Studio."""

    name = "openai"

    def __init__(self, model: str, key: str, base_url: str, timeout: float, label: str = "", transport: httpx.BaseTransport | None = None, budget: int = 60_000,
                 output: int = 0, output_field: str = "max_tokens", check: str = "/models"):
        import httpx

        self.model, self.failed, self.budget, self.check = model, httpx.HTTPError, budget, check
        self.limits = {output_field: output} if output else {}
        base = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.label = label or f"{httpx.URL(base).host} ({model})"
        # A proxy named in the environment must not see what is meant for this computer or its network.
        direct = {"http://": None, "https://": None} if is_near(httpx.URL(base).host) else None
        self.late = httpx.TimeoutException
        self.client = httpx.Client(base_url=base, timeout=timeout, transport=transport, mounts=direct, headers={"Authorization": f"Bearer {key}"} if key else {})

    def _fail(self, r: httpx.Response) -> AIUnavailable:
        log.warning("Chat-completions request failed with status %s", r.status_code)
        wait = waiting(r.headers.get("retry-after"))
        said, kind = {401: ("The AI provider rejected the configured key.", "key"), 403: ("The AI provider does not allow this key to do that.", "key"),
                      404: (f"The AI provider does not offer the model “{self.model}”.", "model"), 402: ("The AI provider account has no credit left.", "credit"),
                      413: ("This was too much text for the AI provider's limit.", "size"), 429: ("The AI provider is limiting requests. Try again shortly.", "limit")}.get(r.status_code, ("The AI provider returned an error.", "down"))
        return AIUnavailable(said, kind, wait, again=r.status_code >= 500 or kind == "limit")

    def models(self) -> list[str]:
        """What the key gives access to. Asking costs nothing."""
        try:
            if self.check != "/models" and (r := self.client.get(self.check)).status_code >= 400:
                raise self._fail(r)
            r = self.client.get("/models")
        except self.failed as exc:
            raise AIUnavailable("The AI provider could not be reached.") from exc
        if r.status_code >= 400:
            raise self._fail(r)
        try:
            names = [str(m["id"]) for m in r.json()["data"]]
        except (ValueError, KeyError, TypeError) as exc:
            raise AIUnavailable("This server does not answer like an AI provider.", "format") from exc
        return sorted(dict.fromkeys(n for n in names if not _NOT_FOR_TEXT.search(n)))[:500]

    def structured(self, system: str, prompt: str, schema: dict[str, Any]) -> Completion:
        body = {"model": self.model, **self.limits, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        try:
            r = self.client.post("/chat/completions", json=body)
            if r.status_code == 400:  # servers without schema support still understand plain JSON mode
                body["response_format"] = {"type": "json_object"}
                body["messages"][0]["content"] += "\n\nReply with one JSON object that follows this schema:\n" + json.dumps(schema)
                r = self.client.post("/chat/completions", json=body)
        except self.failed as exc:
            raise AIUnavailable("The AI provider could not be reached.", again=not isinstance(exc, self.late)) from exc
        if r.status_code >= 400:
            raise self._fail(r)
        try:
            d = r.json()
            text = d["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIUnavailable("The AI provider returned an unreadable answer.", "format") from exc
        used = _used(d)
        if d["choices"][0].get("finish_reason") == "length":
            raise AIUnavailable("The AI answer was incomplete.", "format", usage=used)
        return Completion(_json(text, used), used)

    def stream(self, system: str, messages: list[dict[str, str]], usage: Usage) -> Iterator[str]:
        body = {"model": self.model, **self.limits, "messages": [{"role": "system", "content": system}, *messages], "stream": True, "stream_options": {"include_usage": True}}
        try:
            with self.client.stream("POST", "/chat/completions", json=body) as r:
                if r.status_code >= 400:
                    raise self._fail(r)
                for line in r.iter_lines():
                    if not line.startswith("data:") or line.strip() == "data: [DONE]":
                        continue
                    try:
                        d = json.loads(line[5:])
                    except ValueError:
                        continue
                    if not isinstance(d, dict):
                        continue
                    if d.get("error"):  # a failure after the start arrives inside the stream
                        raise AIUnavailable("The AI provider stopped in the middle of the answer.")
                    if d.get("usage"):
                        u = _used(d)
                        usage.input_tokens, usage.output_tokens = u.input_tokens, u.output_tokens
                    for c in d.get("choices") or []:
                        if t := (c.get("delta") or {}).get("content"):
                            yield t
                        if c.get("finish_reason") == "length":
                            yield "\n\n*The answer ends here because the provider's limit for one answer was reached.*"
        except self.failed as exc:
            raise AIUnavailable("The connection to the AI provider was lost.", again=not isinstance(exc, self.late)) from exc


_NOT_FOR_TEXT = re.compile(r"whisper|tts|embed|moderation|guard|dall-e|image|audio|realtime|transcri|orpheus|rerank|veo|imagen|sora", re.I)


def _used(d: dict[str, Any]) -> Usage:
    u = d.get("usage") or {}
    return Usage(u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0)


def _json(text: str, used: Usage | None = None) -> dict[str, Any]:
    text = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip())
    try:
        val = json.loads(text)
    except ValueError as exc:
        raise AIUnavailable("The AI answer was not in the expected format.", "format", usage=used) from exc
    if not isinstance(val, dict):
        raise AIUnavailable("The AI answer was not in the expected format.", "format", usage=used)
    return val


@lru_cache
def get_provider() -> Provider | None:
    """The provider that the operator of this server set up for everyone, if there is one."""
    s = get_settings()
    if not s.ai_configured:
        return None
    if s.ai_provider == "anthropic":
        return AnthropicProvider(s.ai_model, s.ai_api_key, s.ai_base_url, s.ai_effort, s.ai_timeout_seconds, s.ai_provider_label, budget=s.ai_input_tokens or VENDORS["anthropic"].input_tokens)
    vendor = VENDORS.get(s.ai_provider, VENDORS["openai"])
    return OpenAICompatibleProvider(s.ai_model, s.ai_api_key, s.ai_base_url or vendor.base_url, s.ai_timeout_seconds, s.ai_provider_label, budget=s.ai_input_tokens or vendor.input_tokens,
                                    output=vendor.output_tokens, output_field=vendor.output_field, check=vendor.check)
