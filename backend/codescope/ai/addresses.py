"""The one way in which an answer writes a web address: with its method, and with the doubt when the source does not settle it."""

from __future__ import annotations

from ..models import Endpoint
from ..services.graph import RepoGraph
from .markdown import prose

UNSURE = "address not certain"


def _parts(e: Endpoint | dict) -> tuple[str, str, str]:
    return (e.method, e.path, e.doubt) if isinstance(e, Endpoint) else (e["method"], e["path"], e.get("note") or "")


def plain_address(e: Endpoint | dict) -> str:
    """For text without markup, such as a fact of a summary."""
    method, path, doubt = _parts(e)
    return f"{method} {path}" + (f" ({UNSURE})" if doubt else "")


def address(e: Endpoint | dict) -> str:
    """For answers: an entry of a list, or a part of a sentence."""
    method, path, doubt = _parts(e)
    return f"**{method} {prose(path)}**" + (f" ({UNSURE})" if doubt else "")


def reason(e: Endpoint | dict) -> str:
    """A sentence that says why an address is not certain, or nothing."""
    method, path, doubt = _parts(e)
    return f" The address {prose(path)} is not certain: {prose(doubt)}." if doubt else ""


def reasons(items: list[Endpoint] | list[dict]) -> str:
    """One sentence for a list, with each reason once."""
    said = list(dict.fromkeys(_parts(e)[2] for e in items if _parts(e)[2]))
    return f"Addresses marked “{UNSURE}” can be different when the program runs: {prose('; '.join(said[:3]))}." if said else ""


def requested(g: RepoGraph, label: str, handler: int | None) -> str:
    """The address of a request that one part of the repository sends to another."""
    match = next((e for e in g.endpoints_of([handler]) if f"{e.method} {e.path}" == label), None) if handler else None
    return address(match) if match is not None else f"**{prose(label)}**"


__all__ = ["UNSURE", "address", "plain_address", "reason", "reasons", "requested"]
