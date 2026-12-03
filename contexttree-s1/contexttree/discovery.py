"""Task discovery (provider-neutral, Qt-free).

Automatic discovery, not automatic orchestration. Where a person allows it, the agent receives the task guidance once
per conversation, and again after a compaction: it asks for a natural answer, and for a few named tasks under an
agreed heading when a request is broad. ContextTree shows proposed tasks as cards the person may fork, save or
ignore. Nothing is created, started or carried out on its own.

This module decides whether task discovery is in effect for a node, when a conversation needs the guidance (only actual
delivery counts), and the policy each terminal's reporter applies (data only: the reporter executable stays as it
is). It records per turn, once, whether discovery was in effect, and whether the guidance was delivered, by the hook
or verbatim in the prompt. It creates task records from a valid task section, from a list a person chose to read,
or, for turns recorded with the S2 instruction, from a suggestion block.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from . import guidance, tasks
from .project import AppliedDiscovery, CompactionMark, Node, Project, TaskSuggestion, node_folder

# The S2 instruction's version. Turns recorded with it keep its rules: a suggestion block that ends the answer.
BLOCK_VERSION = "discovery-1"
OPEN, CLOSE = "[suggested-tasks]", "[/suggested-tasks]"
MAX_SUGGESTIONS = 5
LIMITS = {"title": 100, "description": 600, "why": 400, "context": 1500}
FIELDS = tuple(LIMITS)
# A turn without a signal is recorded from the node's state when ContextTree first observes it, provisionally. It
# becomes final this long after the turn began, and only after the inbox was processed: a reporter writes its signal
# at submission and the agent stops waiting for it after three seconds, so a signal on its way always comes first.
OBSERVED_GRACE_MS = 15_000
REASONS = ("no_consent", "consent_changed", "archived", "off", "mismatch")


# Whether task discovery is in effect, and the schedule -------------------------------------------------------------
def in_effect(project: Project, node: Node, *, blocked: bool) -> tuple[bool, str | None]:
    """In effect for the node's own conversation now: consent for the current guidance, discovery on for the node, the
    node active, and no possible or confirmed mismatch in its terminal (``blocked``). Otherwise the first reason."""
    consent = project.consent_state()
    if consent == "none":
        return False, "no_consent"
    if consent == "changed":
        return False, "consent_changed"
    if node.archived:
        return False, "archived"
    if not node.discovery:
        return False, "off"
    if blocked:
        return False, "mismatch"
    return True, None


def needs_guidance(project: Project, session: str, version: str = guidance.VERSION) -> bool:
    """A conversation needs the guidance while there is no evidence that ``version`` was delivered in it since its
    latest compaction. Only actual delivery counts (the hook added it, or it is verbatim in a persisted prompt); a
    prepared prompt that was never sent does not. A child's conversation has its own records: it gets it once."""
    delivered = [a.at for a in project.applied if a.session == session and a.delivered(version)]
    if not delivered:
        return True
    latest = max((mark.at for mark in project.compactions if mark.session == session), default=None)
    return latest is not None and max(delivered) <= latest


def policy(project: Project, node: Node, terminal: str, serial: int, *, session_key, blocked: bool) -> dict:
    """The policy a terminal's reporter applies to each submitted prompt. ContextTree decides the conditions it knows
    and the schedule; the reporter checks that the prompt's session is the node's own and records what it did.

    In effect but nothing to add (the conversation has the guidance, or a prepared prompt carrying it was just
    copied) is expressed as data: the session's next entry is "none", or, for a node whose first conversation does
    not exist yet, an empty text. The reporter then adds nothing and records that it had nothing to add."""
    effect, reason = in_effect(project, node, blocked=blocked)
    folder = node_folder(node.id)
    excluded = sorted(n.thread for n in project.nodes.values()
                      if n.id != node.id and n.thread and n.cwd in (folder, node.cwd))
    hold = node.guidance_copied is not None
    upcoming, text = {}, guidance.TEXT
    if node.thread:
        upcoming[node.thread] = "full" if needs_guidance(project, session_key(node.thread)) and not hold else "none"
    elif hold:
        text = ""
    return {"policy": 1, "terminal": terminal, "serial": serial, "node": node.id, "add": effect, "reason": reason,
            "bound": node.thread, "folder": node.cwd if node.thread else folder, "excluded": excluded,
            "next": upcoming, "texts": {"full": text}, "version": guidance.VERSION, "epoch": None}


# What is recorded per turn --------------------------------------------------------------------------------------
def record_signal(project: Project, session: str, turn: str, *, applied: bool, added: str, version: str | None,
                  epoch: int | None, effect: bool, node: str | None, at: int, reason: str | None,
                  signal: str) -> bool:
    """The reporter's record from submission, authoritative for the turn. It replaces a provisional observed record of
    the same turn. A final record is never reinterpreted; only the hook's delivery is still noted on it."""
    existing = next((a for a in project.applied if a.session == session and a.turn == turn), None)
    hook = version if applied else None
    if existing is not None:
        if not (existing.source == "observed" and existing.provisional):
            if hook and existing.hook_delivered is None:
                existing.hook_delivered = hook
                return True
            return False
        project.applied.remove(existing)
    project.applied.append(AppliedDiscovery(
        session, turn, applied, added, version, epoch, node, at, reason, signal, in_effect=effect, source="signal",
        hook_delivered=hook, prompt_delivered=existing.prompt_delivered if existing else None))
    return True


def record_applied(project: Project, session: str, turn: str, applied: bool, added: str, version: str | None,
                   epoch: int | None, node: str | None, at: int, reason: str | None, signal: str) -> bool:
    """An S2-form record from a signal (what was added decides whether discovery applied)."""
    return record_signal(project, session, turn, applied=applied, added=added, version=version, epoch=epoch,
                         effect=applied, node=node, at=at, reason=reason, signal=signal)


def record_observed(project: Project, session: str, turn: str, *, effect: bool, reason: str | None, node: str,
                    at: int) -> bool:
    """A turn with no signal: the node's state when ContextTree first observed it, provisional for a grace period."""
    if any(a.session == session and a.turn == turn for a in project.applied):
        return False
    project.applied.append(AppliedDiscovery(
        session, turn, False, "none", guidance.VERSION if effect else None, None, node, at, reason, None,
        in_effect=effect, source="observed", provisional=True))
    return True


def finalize(project: Project, now: int, grace: int = OBSERVED_GRACE_MS) -> bool:
    """Observed records become final once the grace period after their turn began has passed. Call it right after the
    inbox was processed, so that a signal written at submission has replaced the observed record first."""
    changed = False
    for row in project.applied:
        if row.provisional and now - row.at >= grace:
            row.provisional = False
            changed = True
    return changed


def note_prompt_delivery(project: Project, session: str, turn: str, version: str) -> bool:
    """The guidance was found verbatim in the turn's persisted user message: it reached the model with that prompt."""
    row = next((a for a in project.applied if a.session == session and a.turn == turn), None)
    if row is None or row.prompt_delivered is not None:
        return False
    row.prompt_delivered = version
    return True


def mark_compaction(project: Project, session: str, at: int, source: str) -> bool:
    if any(m.session == session and m.at == at for m in project.compactions):
        return False
    project.compactions.append(CompactionMark(session, at, source))
    return True


# The block at the end of a final answer ----------------------------------------------------------
@dataclass(frozen=True)
class Item:
    title: str
    description: str
    why: str = ""
    context: str = ""


@dataclass(frozen=True)
class Parsed:
    """``status`` is one of: valid, none, incomplete, not_at_end, in_code, quoted, malformed, shortened. Only a valid
    block gives suggestions, and only then is ``body`` (the answer without the block) set."""
    status: str
    items: tuple[Item, ...] = ()
    body: str | None = None
    detail: str = ""


_ITEM = re.compile(r"[ ]{0,3}[-*][ \t]+title[ \t]*:(.*)\Z", re.IGNORECASE)
_FIELD = re.compile(r"[ \t]*(title|description|why|context)[ \t]*:(.*)\Z", re.IGNORECASE)
_FENCE = re.compile(r"[ ]{0,3}(```|~~~)")


def _marker(line: str, marker: str) -> bool:
    return line.strip() == marker and not line.startswith(("    ", "\t"))


def _control(text: str) -> bool:
    return any((ord(c) < 32 and c != "\t") or 127 <= ord(c) <= 159 for c in text)


def parse_block(text: str, *, shortened: bool = False) -> Parsed:
    """All or nothing: a missing, malformed, incomplete or cut-off block yields no items at all."""
    if shortened:
        return Parsed("shortened", detail="Only a shortened copy of the answer was kept, so its end is unknown.")
    lines = text.replace("\r\n", "\n").split("\n")
    opens = [i for i, line in enumerate(lines) if _marker(line, OPEN)]
    closes = [i for i, line in enumerate(lines) if _marker(line, CLOSE)]
    if not opens and not closes:
        if OPEN in text or CLOSE in text:
            if any(line.lstrip().startswith(">") and (OPEN in line or CLOSE in line) for line in lines):
                return Parsed("quoted", detail="The block markers appear only in quoted text.")
            if any(line.startswith(("    ", "\t")) and (OPEN in line or CLOSE in line) for line in lines):
                return Parsed("in_code", detail="The block markers appear only in an indented code block.")
            return Parsed("none", detail="The block markers appear only inside other text.")
        return Parsed("none", detail="The answer has no suggestion block.")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    if opens and (not closes or closes[-1] < opens[-1]):
        return Parsed("incomplete", detail="The block has no closing line: it is cut off or unfinished.")
    end = closes[-1]
    if filled[-1] != end:
        return Parsed("not_at_end", detail="Text follows the block, so it is not read as suggestions.")
    depth = 0
    for index in sorted(opens + closes):
        opening = index in opens
        if opening == bool(depth):
            return Parsed("malformed", detail="The block markers do not pair up (an opening line is not closed, "
                                              "or a closing line has no opening).")
        depth = 1 if opening else 0
    start = max(i for i in opens if i < end)
    fences = [i for i, line in enumerate(lines) if _FENCE.match(line)]
    if sum(1 for i in fences if i < start) % 2 or any(start < i < end for i in fences):
        return Parsed("in_code", detail="The block is inside a code block.")
    body_lines = lines[start + 1:end]
    if _control("".join(body_lines)):
        return Parsed("malformed", detail="The block contains control characters.")
    items: list[dict] = []
    last_field = None
    for line in body_lines:
        if not line.strip():
            continue
        item = _ITEM.match(line)
        field = _FIELD.match(line)
        if item:
            items.append({"title": item.group(1).strip()})
            last_field = "title"
        elif field and items:
            key = field.group(1).lower()
            if key in items[-1]:
                return Parsed("malformed", detail=f"An item has two {key} lines.")
            items[-1][key] = field.group(2).strip()
            last_field = key
        elif line[:1] in (" ", "\t") and items and last_field:
            items[-1][last_field] = (items[-1][last_field] + " " + line.strip()).strip()
        else:
            return Parsed("malformed", detail="A line in the block is not part of a suggestion.")
    for entry in items:
        if not entry.get("title") or not entry.get("description"):
            return Parsed("malformed", detail="A suggestion has no title or no description.")
        for key, value in entry.items():
            if len(value) > LIMITS[key]:
                return Parsed("malformed", detail=f"A suggestion's {key} is longer than {LIMITS[key]} characters.")
    parsed = tuple(Item(e["title"], e["description"], e.get("why", ""), e.get("context", ""))
                   for e in items[:MAX_SUGGESTIONS])
    detail = (f"{len(items)} suggestions were listed; the first {MAX_SUGGESTIONS} are used."
              if len(items) > MAX_SUGGESTIONS else "")
    return Parsed("valid", parsed, "\n".join(lines[:start]).rstrip(), detail)


# Task records ----------------------------------------------------------------------------------------------------
def _create(project: Project, record, items, origin: str, version: str | None, now: str) -> list[TaskSuggestion]:
    taken = {(s.record, s.position) for s in project.task_suggestions}
    created = []
    for position, item in enumerate(items, 1):
        if (record.id, position) in taken:
            continue
        suggestion = TaskSuggestion(str(uuid.uuid4()), record.id, record.session, record.anchor, position,
                                    item.title, item.description, getattr(item, "why", ""),
                                    getattr(item, "context", ""), origin, version, "open", created=now)
        project.task_suggestions.append(suggestion)
        created.append(suggestion)
    return created


def evaluate(project: Project, applied: AppliedDiscovery, record, inherited: bool, now: str) -> list[TaskSuggestion]:
    """Create the task records of one turn, once, by the rule of the version recorded for it. The policy is enforced
    again here: only a turn for which task discovery was in effect can have automatic cards, whatever its answer
    contains. A turn has at most one set of task cards."""
    if applied.evaluated is not None or applied.provisional:
        return []
    if not applied.effect:
        applied.evaluated, applied.detail = "not_applied", "Task discovery was not in effect for this prompt."
        return []
    if inherited:
        applied.evaluated, applied.detail = "inherited", "The turn belongs to the conversation it was inherited from."
        return []
    if record.lifecycle != "completed":
        applied.evaluated, applied.detail = "not_completed", "The turn did not complete."
        return []
    answer = record.agent_result
    if answer is None:
        applied.evaluated, applied.detail = "none", "The turn has no final answer."
        return []
    if for_record(project, record.id):
        applied.evaluated, applied.detail = "already", "Tasks were already read from this answer."
        return []
    if applied.version in guidance.TEXTS:
        found = tasks.section(answer.text, shortened=answer.truncated)
        applied.evaluated, applied.detail = found.status, found.detail
        return _create(project, record, found.items, "proposed", applied.version, now) if found.status == "valid" \
            else []
    parsed = parse_block(answer.text, shortened=answer.truncated)
    applied.evaluated, applied.detail = parsed.status, parsed.detail
    return _create(project, record, parsed.items, "suggested", applied.version, now) if parsed.status == "valid" \
        else []


def read_tasks(project: Project, record, items, now: str) -> list[TaskSuggestion]:
    """Task records for the items a person chose in the preview of one answer: one to seven, never a second set for a
    turn. When every earlier record of the turn was dismissed and none was used, reading again replaces them. Their
    text is the agent's, as the reader found it."""
    items = list(items)
    if not items:
        raise ValueError("Choose at least one task.")
    if len(items) > tasks.MAX_TASKS:
        raise ValueError(f"Choose at most {tasks.MAX_TASKS} tasks.")
    earlier = for_record(project, record.id)
    if earlier and not replaceable(project, earlier):
        raise ValueError("This answer already has task cards.")
    for item in items:
        if not item.title or len(item.title) > tasks.TITLE_LIMIT or any(
                (ord(c) < 32 and c not in "\n\t") or 127 <= ord(c) <= 159 for c in item.title + item.description):
            raise ValueError("A chosen task has no usable title.")
    project.task_suggestions = [s for s in project.task_suggestions if s.record != record.id]
    return _create(project, record, items, "read", None, now)


def replaceable(project: Project, made: list[TaskSuggestion]) -> bool:
    """Whether Read tasks may be offered again for a turn with these records: every one was dismissed, and none was
    ever used for a child, a saved task or an operation, so replacing them cannot duplicate anything."""
    used = ({n.origin.suggestion for n in project.nodes.values()} | {i.suggestion for i in project.backlog}
            | {o.suggestion for o in project.operations})
    return bool(made) and all(s.state == "dismissed" and not (s.node or s.item or s.operation) and s.id not in used
                              for s in made)


def transition(suggestion: TaskSuggestion, event: str) -> str:
    """open -> forked, saved or dismissed. Nothing else."""
    from .project import SUGGESTION_TRANSITIONS
    target = SUGGESTION_TRANSITIONS.get((suggestion.state, event))
    if target is None:
        raise ValueError(f"This task is {suggestion.state} and cannot be {event}ed.")
    suggestion.state = target
    return target


def for_record(project: Project, record_id: str) -> list[TaskSuggestion]:
    return sorted((s for s in project.task_suggestions if s.record == record_id), key=lambda s: s.position)


def provenance(suggestion: TaskSuggestion, count: int, ordinal: int | None, source_title: str) -> str:
    """Where a task came from, for the details of a child or a saved task, e.g. "task 2 of 3 proposed in turn 4 of
    “Rental car site”"."""
    where = f"turn {ordinal}" if ordinal else "a turn"
    if suggestion.origin == "suggested":
        return f"a suggestion in {where} of “{source_title}”"
    how = "read from" if suggestion.origin == "read" else "proposed in"
    return f"task {suggestion.position} of {count} {how} {where} of “{source_title}”"


def answer_body(project: Project, record) -> str | None:
    """The answer without its block: only for a turn of the S2 format whose block was parsed successfully. A task
    section is never removed: the answer is shown in full, with the cards under it."""
    if record is None or record.agent_result is None:
        return None
    applied = next((a for a in project.applied if a.session == record.session and a.turn == record.anchor), None)
    if applied is None or applied.evaluated != "valid" or applied.version in guidance.TEXTS:
        return None
    parsed = parse_block(record.agent_result.text, shortened=record.agent_result.truncated)
    return parsed.body if parsed.status == "valid" else None
