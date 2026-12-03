"""Saved tasks, pending provider operations and prepared-instruction texts.

Deterministic and provider-neutral: nothing here runs inference, and no record or user-facing
string names a provider method, field or status.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

ITEM_STATES = ("saved", "start_pending", "started", "archived")
# "task": saved from a task card (a task the agent proposed, or one the person read from an answer).
ITEM_ORIGINS = ("from_turn", "node_level", "suggested", "task")
OPERATION_KINDS = ("fork", "start")
OPERATION_STATES = ("pending", "completed", "refused", "not_created", "recovery", "left")
QUOTE_LIMIT = 1500

TRANSITIONS = {
    ("saved", "start"): "start_pending",
    ("start_pending", "started"): "started",
    ("start_pending", "not_started"): "saved",
    ("saved", "archive"): "archived",
    ("started", "archive"): "archived",
}


@dataclass
class BacklogItem:
    id: str
    title: str
    description: str
    origin: str
    source_node: str
    source_session: str
    boundary: dict
    record: str | None = None
    checkpoints: list[str] = field(default_factory=list)
    created: str = ""
    workspace: dict | None = None
    state: str = "saved"
    archived_from: str | None = None
    node: str | None = None
    operation: str | None = None
    refusal: dict | None = None
    # A task saved from an agent's suggestion keeps the suggestion's own text (S2).
    suggestion: str | None = None
    context: str = ""
    why: str = ""


@dataclass
class Operation:
    """A provider call whose result must be recognizable after a crash (persisted before the call)."""
    id: str
    kind: str
    source_node: str
    source_session: str
    boundary: dict
    child: str
    cwd: str
    title: str
    description: str = ""
    item: str | None = None
    created: str = ""
    state: str = "pending"
    session: str | None = None
    reason: str | None = None
    detail: str | None = None
    candidates: list[str] = field(default_factory=list)
    suggestion: str | None = None


def transition(item: BacklogItem, event: str) -> str:
    if event == "restore":
        if item.state != "archived":
            raise ValueError("Only an archived saved task can be restored.")
        item.state, item.archived_from = item.archived_from or "saved", None
        return item.state
    target = TRANSITIONS.get((item.state, event))
    if target is None:
        raise ValueError(f"A saved task that is {item.state.replace('_', ' ')} cannot do that.")
    if event == "archive":
        item.archived_from = item.state
    item.state = target
    return target


def session_id(session_key: str) -> str:
    return session_key.split(":", 2)[2]


def start_action(item: BacklogItem, operation: Operation | None) -> str:
    """What Start does: open the existing node, start, wait for a pending call, recover, or restore first."""
    if item.state == "started":
        return "open"
    if item.state == "archived":
        return "restore_first"
    if item.state == "start_pending":
        return "recover" if operation is not None and operation.state == "recovery" else "wait"
    return "start"


def resolve_unknown(operation: Operation, listing_complete: bool,
                    sessions: list[tuple[str, str | None]]) -> tuple[str, str | None]:
    """Decide an operation whose outcome is unknown, from what exists in its unique folder.

    Exactly one session forked from the source completes it; a complete listing with nothing in
    the folder means it did not happen. Anything else needs a person's choice. Never retries.
    """
    source = session_id(operation.source_session)
    matches = [sid for sid, parent in sessions if parent == source]
    if listing_complete and len(matches) == 1:
        return "complete", matches[0]
    if listing_complete and not sessions:
        return "not_created", None
    return "recovery", None


def _sanitize(text: str) -> str:
    return "".join(c if c in "\n\t" or (32 <= ord(c) < 127 or ord(c) > 159) else " " for c in text)


def _quote(label: str, text: str) -> tuple[str, bool]:
    clean = _sanitize(text).strip()
    shortened = len(clean) > QUOTE_LIMIT
    body = clean[:QUOTE_LIMIT]
    return "\n".join("> " + line for line in f"{label}: {body}".splitlines()), shortened


def _head(title: str, description: str, context: str = "") -> list[str]:
    parts = [title.strip()]
    if description.strip():
        parts.append(description.strip())
    if context.strip():
        parts.append("Background from earlier work:\n" + context.strip())
    return parts


def _turn(ordinal: int | None, precision: str = "exact") -> str:
    where = f"turn {ordinal}" if ordinal else "the saved turn"
    if precision == "approximate":
        where += ", an approximate point: the last finished turn when the task was captured"
    return where


def fork_instruction(title: str, description: str, parent_title: str, ordinal: int | None,
                     context: str = "") -> str:
    return "\n\n".join(_head(title, description, context) + [
        f'Earlier messages in this conversation are inherited from "{parent_title}" up to the split point '
        f"({_turn(ordinal)}). Work only on this task here."])


def started_instruction(title: str, description: str, saved_on: str, source_title: str,
                        ordinal: int | None, precision: str = "exact", context: str = "") -> str:
    return "\n\n".join(_head(title, description, context) + [
        f'This task was saved for later on {saved_on}. This conversation was forked from "{source_title}" '
        f"at that point ({_turn(ordinal, precision)}). Workspace files may have changed since then; check earlier "
        "findings before relying on them."])


def _task_scope(parent_title: str, ordinal: int | None, precision: str = "exact") -> str:
    return (f'This conversation continues from "{parent_title}" at the turn where this task was proposed '
            f"({_turn(ordinal, precision)}). Keep the work here on this task. Point out results or open questions "
            f'that the work in "{parent_title}" should know about.')


def task_instruction(title: str, description: str, parent_title: str, ordinal: int | None) -> str:
    """The prepared first instruction of a child forked for one task, built from the task's own title and
    description. It is never sent on its own."""
    return "\n\n".join(_head(title, description) + [_task_scope(parent_title, ordinal)])


def task_started_instruction(title: str, description: str, saved_on: str, source_title: str, ordinal: int | None,
                             precision: str = "exact") -> str:
    """The same for a task saved for later and started now, with the note for a task started later."""
    return "\n\n".join(_head(title, description) + [
        _task_scope(source_title, ordinal, precision),
        f"This task was saved for later on {saved_on}. Workspace files may have changed since then; check earlier "
        "findings before relying on them."])


def fresh_instruction(title: str, description: str, source_title: str, ordinal: int | None,
                      you: list[str], agent: str | None, gaps: list[str], precision: str = "exact") -> str:
    """A fresh session has no inherited history; quoted source text is marked as context to verify."""
    parts = _head(title, description) + ["No earlier conversation history is available in this session."]
    quoted, notes = [], list(gaps)
    for text in you:
        block, shortened = _quote("You", text)
        quoted.append(block)
        if shortened:
            notes.append(f"A quoted user message was shortened to {QUOTE_LIMIT} characters.")
    if agent:
        block, shortened = _quote("Agent", agent)
        quoted.append(block)
        if shortened:
            notes.append(f"The quoted agent response was shortened to {QUOTE_LIMIT} characters.")
    if quoted:
        parts.append(f'Historical context quoted from "{source_title}", {_turn(ordinal, precision)}. '
                     "Verify it before relying on it:")
        parts.append("\n\n".join(quoted))
    else:
        notes.append(f'The text of the source turn in "{source_title}" is not available, so nothing is quoted.')
    parts.extend(notes)
    return "\n\n".join(parts)


def parse_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def age(created: str, now: datetime) -> str:
    seconds = max(0.0, (now - parse_time(created)).total_seconds())
    if seconds < 60:
        return "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


def staleness(item: BacklogItem, now: datetime, turns_since: int | None, current_revision: str | None) -> str:
    """Only evidence that exists: age, turns since in the source, revisions when both are known."""
    parts = [f"saved {age(item.created, now)}"]
    if turns_since is not None:
        parts.append(f"{turns_since} turn{'s' if turns_since != 1 else ''} since in the source conversation")
    saved = (item.workspace or {}).get("revision")
    if saved and current_revision:
        parts.append("same workspace revision" if saved == current_revision else
                     f"workspace revision changed ({saved[:8]} to {current_revision[:8]})")
    return " · ".join(parts)
