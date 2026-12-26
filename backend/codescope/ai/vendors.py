"""The model providers that RepoWeave knows, and what is special about each.

Model names are not listed here: they change every few weeks, so they are asked from the
provider. Prices and free allowances belong to the providers and are never promised.
"""

from __future__ import annotations

import ipaddress
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Vendor:
    id: str
    name: str
    base_url: str  # empty when the person enters it
    needs_key: bool = True
    protocol: str = "chat"  # chat (the chat-completions protocol) | anthropic
    keys_at: str = ""  # page where a key is made
    note: str = ""
    input_tokens: int = 24_000  # what one request may carry unless the person chooses otherwise
    output_tokens: int = 0  # 0: the provider's own limit
    output_field: str = "max_tokens"
    check: str = "/models"  # answers only when the key is right, and costs nothing
    local: bool = False


VENDORS = {v.id: v for v in (
    Vendor("groq", "Groq", "https://api.groq.com/openai/v1", keys_at="https://console.groq.com/keys", input_tokens=4_500, output_tokens=3_000, output_field="max_completion_tokens",
           note="Offers a free plan with small limits per minute and day. Over the limit it refuses until the time is up. Requests are kept small to fit."),
    Vendor("openai", "OpenAI", "https://api.openai.com/v1", keys_at="https://platform.openai.com/api-keys", output_field="max_completion_tokens", note="Charges by use."),
    Vendor("anthropic", "Anthropic", "https://api.anthropic.com", protocol="anthropic", keys_at="https://console.anthropic.com/settings/keys", check="/v1/models", note="Charges by use."),
    Vendor("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", keys_at="https://aistudio.google.com/apikey",
           note="Limits and prices depend on the account and the model. Read Google's terms on how free requests are used before you send private code."),
    Vendor("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", keys_at="https://openrouter.ai/settings/keys", check="/key", note="Passes requests on to other companies. Prices differ by model."),
    Vendor("ollama", "Ollama", "http://localhost:11434/v1", needs_key=False, local=True, input_tokens=6_000, note="Runs on a computer of yours. Nothing leaves it."),
    Vendor("custom", "Another server", "", needs_key=False, note="Any server that speaks the chat-completions protocol, such as vLLM or LM Studio."),
)}


def public(v: Vendor) -> dict:
    return {k: x for k, x in asdict(v).items() if k in ("id", "name", "base_url", "needs_key", "keys_at", "note", "input_tokens", "local")} | {"own_address": v.id in ("ollama", "custom")}


def is_near(host: str) -> bool:
    """This computer or a private network, as far as the address itself says. No name is looked up."""
    if host in ("localhost", "host.docker.internal") or host.endswith((".localhost", ".local", ".internal")) or "." not in host and ":" not in host:
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _usable(url: str) -> bool:
    """Whether the HTTP client accepts it too: it is stricter than ``urlsplit``."""
    import httpx  # loaded when it is needed: it takes a noticeable part of the start

    try:
        return bool(httpx.URL(url).host)
    except (httpx.InvalidURL, ValueError):  # ValueError: a name that is not valid internationally
        return False


def address_problem(url: str) -> str:
    """Why an address cannot be used, or nothing."""
    try:
        u = urlsplit(url)
        host, _ = u.hostname or "", u.port
    except ValueError:
        return "This is not a valid address."
    if u.scheme not in ("http", "https") or not host:
        return "Enter an address that starts with https:// or, on this computer, http://."
    if u.username or u.password or u.query or u.fragment:
        return "Enter the address without a password, a question mark or a hash sign."
    if not _usable(url):
        return "This is not a valid address."
    if u.scheme == "http" and not is_near(host):
        return "An address outside your own network must start with https://, because the key and your code would travel unprotected."
    return ""


__all__ = ["VENDORS", "Vendor", "address_problem", "is_near", "public"]
