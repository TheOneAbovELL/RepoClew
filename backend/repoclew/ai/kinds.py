"""How each kind of relationship is put into words, in both directions. One table for everything that writes about the graph."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Wording:
    out: str  # source <out> target
    back: str  # target is <back> source: said about the source, when the target is the subject
    fact: str  # a heading-like form for the outgoing side
    fact_back: str  # and for the incoming side


KINDS: dict[str, Wording] = {
    "calls": Wording("calls", "calls it", "Calls", "Used by"),
    "references": Wording("mentions", "mentions it", "Uses", "Used by"),
    "imports": Wording("imports", "imports it", "Imports", "Imported by"),
    "inherits": Wording("builds on", "builds on it", "Builds on", "Extended by"),
    "implements": Wording("implements", "implements it", "Implements", "Implemented by"),
    "overrides": Wording("replaces", "replaces it in a derived type", "Replaces", "Replaced by"),
    "renders": Wording("shows", "shows it on screen", "Shows", "Shown by"),
    "requests": Wording("sends a request to", "reaches it with a web request", "Sends a request to", "Requested by"),
    "queries": Wording("reads or writes", "reads or writes it", "Reads or writes", "Read or written by"),
    "relates": Wording("is linked to", "is linked to it", "Is linked to", "Is linked to"),
    "publishes": Wording("hands work to", "hands work to it, to run later", "Hands work to", "Started later by"),
    "handles": Wording("reacts to", "reacts to it", "Reacts to", "Handled by"),
    "guards": Wording("runs before", "runs before it", "Runs before", "Checked first by"),
    "configures": Wording("configures", "configures it", "Configures", "Configured by"),
    "tests": Wording("tests", "tests it", "Tests", "Tested by"),
}
_OTHER = Wording("is connected to", "is connected to it", "Uses", "Used by")
ACCESS = {"reads": ("reads", "reads it", "Reads", "Read by"), "writes": ("writes", "writes it", "Writes", "Written by")}


def wording(kind: str, label: str = "") -> Wording:
    """The words for a row. A query says whether it reads or writes, when that is known."""
    if kind == "queries" and label in ACCESS:
        return Wording(*ACCESS[label])
    if kind == "calls" and label == "creates":
        return Wording("creates", "creates it", "Creates", "Created by")
    if kind == "references" and label == "decorated by":
        return Wording("is wrapped by", "is wrapped by it", "Is wrapped by", "Wraps")
    return KINDS.get(kind, _OTHER)


__all__ = ["ACCESS", "KINDS", "Wording", "wording"]
