"""Exact session identity and possible mismatch (provider-neutral, Qt-free).

Without lifecycle signals ContextTree cannot know which conversation a live terminal shows. An
unbound session that appears in the folder of a node with a live terminal only means the terminal
*may* show something else. Nothing here rebinds, adopts or merges anything; a person decides.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .project import Candidate, Node

ACTIVE = ("new", "kept")


def merge_candidates(node: Node, described: list[dict], now: str, bound_elsewhere: set[str]) -> bool:
    """Record unbound sessions seen in the node's folder. Returns True when anything changed."""
    changed = False
    known = {candidate.session: candidate for candidate in node.candidates}
    for candidate in node.candidates:
        if candidate.session in bound_elsewhere and candidate.state in ACTIVE:
            candidate.state = "adopted"
            changed = True
    for facts in described:
        session = facts["session"]
        if session in bound_elsewhere or session == node.thread:
            continue
        candidate = known.get(session)
        values = (facts.get("cwd") or node.cwd, facts.get("first_message") or "", facts.get("started"),
                  facts.get("turns"), bool(facts.get("open_turn")), facts.get("forked_from"))
        if candidate is None:
            node.candidates.append(Candidate(session, *values, state="new", seen=now))
            changed = True
        elif (candidate.cwd, candidate.first_message, candidate.started, candidate.turns, candidate.open_turn,
              candidate.forked_from) != values:
            (candidate.cwd, candidate.first_message, candidate.started, candidate.turns, candidate.open_turn,
             candidate.forked_from) = values
            changed = True
    return changed


def mismatch_suspected(node: Node, live: bool) -> bool:
    """A bound node with a live terminal and a newly seen unbound session in its folder."""
    return bool(live and node.session is not None and any(c.state == "new" for c in node.candidates))


def ambiguous(node: Node) -> bool:
    """An unbound node whose folder holds more than one unbound session: never chosen automatically."""
    return node.session is None and sum(c.state in ACTIVE for c in node.candidates) > 1


def active_candidates(node: Node) -> list[Candidate]:
    return [c for c in node.candidates if c.state in ACTIVE]


def keep_new(node: Node) -> bool:
    """After the terminal is reopened on the bound session by exact ID, earlier candidates stay adoptable."""
    changed = False
    for candidate in node.candidates:
        if candidate.state == "new":
            candidate.state = "kept"
            changed = True
    return changed


def placement(candidate: Candidate, node: Node) -> str:
    """A candidate forked from the node's bound session becomes a child; any other becomes a sibling."""
    return "child" if node.thread and candidate.forked_from == node.thread else "sibling"


# Identity with signals (S2) -----------------------------------------------------------------------------------------
# A terminal's identity is one of these. Only "established" lets ContextTree say what the terminal shows.
IDENTITY_STATES = ("established", "assumed", "possible_mismatch", "confirmed_mismatch")


@dataclass
class TerminalView:
    """What the latest signal from one terminal named, and whether persisted history confirmed that session."""
    session: str | None = None
    at: int = 0
    cwd: str | None = None
    confirmed: bool = False
    facts: dict | None = None
    problem: str | None = None


def seen_ms(candidate: Candidate) -> int:
    try:
        return int(datetime.fromisoformat(candidate.seen).timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def terminal_identity(node: Node, live: bool, view: TerminalView | None, bound_confirmed: bool) -> str | None:
    """The identity of a node's live terminal.

    - established: a signal from this terminal names the node's bound session, history confirms it, and no newer
      unbound session appeared in the folder since;
    - confirmed mismatch: a signal from this terminal names another session, and history confirms it exists;
    - possible mismatch: a signal names another session that history has not confirmed yet, or (without a signal
      that says otherwise) the S1 notice: a new unbound session appeared in the folder while the terminal was open;
    - assumed: no signal yet, or signals are not active. ContextTree then does not claim to know what it shows.
    A new node's own first conversation (a signal naming a session in its folder) stays assumed until it is bound.
    """
    if node.archived or not live:
        return None
    if view is not None and view.session is not None:
        if node.thread is not None and view.session == node.thread:
            newest = max((seen_ms(c) for c in node.candidates if c.state == "new"), default=0)
            if bound_confirmed and view.at >= newest:
                return "established"
        elif view.confirmed:
            return "confirmed_mismatch"
        elif node.thread is None and view.cwd == node.cwd:
            return "assumed"
        else:
            return "possible_mismatch"
    if mismatch_suspected(node, live):
        return "possible_mismatch"
    return "assumed"
