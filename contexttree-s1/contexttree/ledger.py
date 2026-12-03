"""Provider-neutral observation ledger.

Turn Records are created and updated only from reads of persisted provider history. Timers,
user actions and later lifecycle hooks are signals that ask for a read; they never supply
record content. Provider-specific fragments live only in each record's opaque ``native``
mapping, and every lookup is keyed by (session key, anchor), never by an anchor alone.
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

LEDGER_SCHEMA = 1
KINDS = ("conversation", "user_command", "compaction", "other")
LIFECYCLES = ("open", "completed", "interrupted", "failed", "did_not_finish", "unknown")
PRESENCES = ("present", "absent", "unverified")
PRECISIONS = ("exact", "approximate")
OBSERVED_STATES = ("completed", "interrupted", "failed", "running", "unknown")
COMMAND_STATES = ("running", "completed", "failed", "not_run", "unknown")
COMMAND_ORIGINS = ("agent", "user", "agent_session_start", "agent_session_input", "other")
READ_STATES = ("never", "complete", "incomplete", "failed")
CLOSED = ("completed", "interrupted")
TEXT_CAP_BYTES = 32 * 1024


@dataclass(frozen=True)
class SessionRef:
    provider: str
    profile: str
    id: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.profile}:{self.id}"

    @classmethod
    def parse(cls, key: str) -> SessionRef:
        provider, profile, ident = key.split(":", 2)
        return cls(provider, profile, ident)


@dataclass(frozen=True)
class Boundary:
    """The position after one turn of one session."""
    session: str
    anchor: str
    ordinal: int | None
    precision: str = "exact"


@dataclass
class Message:
    anchor: str
    text: str
    truncated: bool = False
    original_bytes: int | None = None
    started_ms: int | None = None


@dataclass
class Command:
    anchor: str
    command: str
    short: str
    cwd: str
    exit_code: int | None
    state: str
    origin: str
    duration_ms: int | None


@dataclass
class TurnRecord:
    id: str
    session: str
    anchor: str
    ordinal: int
    kind: str
    lifecycle: str
    presence: str = "present"
    started: int | None = None
    completed: int | None = None
    duration_ms: int | None = None
    started_ms: int | None = None
    user_messages: list[Message] = field(default_factory=list)
    agent_result: Message | None = None
    commands: list[Command] = field(default_factory=list)
    first_seen: str = ""
    last_reconciled: str = ""
    limitations: list[str] = field(default_factory=list)
    native: dict = field(default_factory=dict)
    revision: int = 1

    @property
    def closed(self) -> bool:
        return self.lifecycle in CLOSED

    @property
    def truncated(self) -> bool:
        return any(m.truncated for m in self.messages())

    def messages(self) -> list[Message]:
        return [*self.user_messages, *([self.agent_result] if self.agent_result else [])]


@dataclass
class Occurrence:
    ordinal: int
    anchor: str
    record: str
    inherited: bool = False
    presence: str = "present"


@dataclass
class Lineage:
    """How this session's leading turns map to its parent's records."""
    parent: str
    boundary_anchor: str | None
    basis: str
    inherited: int | None = None


@dataclass
class SessionHistory:
    session: str
    occurrences: list[Occurrence] = field(default_factory=list)
    lineage: Lineage | None = None
    read_state: str = "never"
    last_complete: str | None = None
    last_attempt: str | None = None
    problem: str | None = None
    detail: str | None = None


@dataclass
class TurnObservation:
    """One turn as returned by one read, already translated by a provider integration."""
    anchor: str
    state: str
    kind: str
    started: int | None = None
    completed: int | None = None
    duration_ms: int | None = None
    started_ms: int | None = None
    user_messages: list[tuple[str, str, int | None]] = field(default_factory=list)
    agent_result: tuple[str, str] | None = None
    commands: list[Command] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    native: dict = field(default_factory=dict)


@dataclass
class HistoryRead:
    """The result of reading one session's persisted history from its beginning."""
    session: SessionRef
    complete: bool
    turns: list[TurnObservation] = field(default_factory=list)
    problem: str | None = None
    detail: str | None = None


@dataclass
class ApplyResult:
    changed: bool = False
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)


def cap_text(text: str) -> tuple[str, bool, int | None]:
    """Keep at most TEXT_CAP_BYTES of a message. A shortened copy is flagged, never presented as complete."""
    data = text.encode("utf-8")
    if len(data) <= TEXT_CAP_BYTES:
        return text, False, None
    return data[:TEXT_CAP_BYTES].decode("utf-8", errors="ignore"), True, len(data)


def capture(anchor: str, text: str, started_ms: int | None = None) -> Message:
    stored, truncated, size = cap_text(text)
    return Message(anchor, stored, truncated, size, started_ms)


def lifecycle_for(state: str, later_turn: bool, owner_live: bool) -> str:
    """Map one observed execution state to a lifecycle.

    A turn without a completion time is open only while a known owner is running; a later turn in
    the same session is provider-side evidence that it can no longer finish. Otherwise the state
    cannot be established.
    """
    if state in ("completed", "interrupted", "failed"):
        return state
    if state == "running":
        if later_turn:
            return "did_not_finish"
        return "open" if owner_live else "unknown"
    return "unknown"


def _record_content(record: TurnRecord) -> tuple:
    return (record.kind, record.lifecycle, record.started, record.completed, record.duration_ms,
            record.started_ms, [asdict(m) for m in record.user_messages],
            asdict(record.agent_result) if record.agent_result else None,
            [asdict(c) for c in record.commands], list(record.limitations), dict(record.native))


class Ledger:
    """Turn Records and per-session occurrence lists, with an index on (session key, anchor)."""

    def __init__(self) -> None:
        self.records: dict[str, TurnRecord] = {}
        self.sessions: dict[str, SessionHistory] = {}
        self._index: dict[tuple[str, str], str] = {}

    # Lookups ---------------------------------------------------------------------------------
    def record_at(self, session: str, anchor: str) -> TurnRecord | None:
        identifier = self._index.get((session, anchor))
        return self.records.get(identifier) if identifier else None

    def history(self, session: str) -> SessionHistory | None:
        return self.sessions.get(session)

    def timeline(self, session: str) -> list[tuple[Occurrence, TurnRecord]]:
        history = self.sessions.get(session)
        if not history:
            return []
        return [(occ, self.records[occ.record]) for occ in history.occurrences]

    def occurrence(self, session: str, anchor: str) -> Occurrence | None:
        history = self.sessions.get(session)
        return next((o for o in history.occurrences if o.anchor == anchor), None) if history else None

    def turns_after(self, session: str, ordinal: int) -> int | None:
        history = self.sessions.get(session)
        if not history or history.read_state == "never":
            return None
        return sum(1 for o in history.occurrences if o.ordinal > ordinal and o.presence == "present")

    def verified(self, session: str, anchor: str) -> bool:
        """True when the latest read of the session was complete and returned this turn."""
        history = self.sessions.get(session)
        occurrence = self.occurrence(session, anchor)
        return bool(history and history.read_state == "complete" and occurrence
                    and occurrence.presence == "present")

    def has_own_turn(self, session: str) -> bool:
        """Whether the conversation has a turn of its own: one not inherited from the conversation it was forked from,
        other than a compaction."""
        return any(not occurrence.inherited and record.kind != "compaction"
                   for occurrence, record in self.timeline(session))

    # Lineage ---------------------------------------------------------------------------------
    def set_lineage(self, session: str, parent: str, boundary_anchor: str | None, basis: str) -> bool:
        history = self.sessions.setdefault(session, SessionHistory(session))
        if history.lineage is not None:
            if (history.lineage.parent, history.lineage.boundary_anchor) != (parent, boundary_anchor):
                raise ValueError("A different lineage is already recorded for this session.")
            return False
        if session == parent:
            raise ValueError("A session cannot inherit from itself.")
        history.lineage = Lineage(parent, boundary_anchor, basis)
        return True

    def _inherited_count(self, history: SessionHistory, anchors: list[str]) -> int | None:
        """Number of leading turns that reference the parent's records, or None while unmatched."""
        lineage = history.lineage
        if lineage is None:
            return 0
        if lineage.inherited is not None:
            return min(lineage.inherited, len(anchors))
        parent = self.sessions.get(lineage.parent)
        parent_known = bool(parent and parent.read_state != "never")
        if lineage.boundary_anchor is not None:
            if lineage.boundary_anchor not in anchors:
                return None
            end = anchors.index(lineage.boundary_anchor) + 1
            if parent_known and any((lineage.parent, a) not in self._index for a in anchors[:end]):
                return None
            return end
        if not parent_known:
            return None
        count = 0
        for anchor in anchors:
            if (lineage.parent, anchor) not in self._index:
                break
            count += 1
        return count

    def _owners(self, key: str, anchors: list[str], position: int) -> list[str]:
        """The sessions an inherited turn passes through, nearest first; the last one owns it. A fork keeps its
        source's anchors up to its boundary, so the turn belongs further up while it lies at or before the boundary
        of the session above (or that boundary is not in this history at all). This depends only on lineage, not
        on which session was read first."""
        chain = [self.sessions[key].lineage.parent]
        while True:
            above = self.sessions.get(chain[-1])
            lineage = above.lineage if above is not None else None
            if lineage is None or lineage.boundary_anchor is None or lineage.parent in chain or lineage.parent == key:
                return chain
            if lineage.boundary_anchor in anchors and anchors.index(lineage.boundary_anchor) < position:
                return chain
            chain.append(lineage.parent)

    # Reconciliation --------------------------------------------------------------------------
    def apply(self, read: HistoryRead, *, owner_live: bool, now: str) -> ApplyResult:
        """Reconcile one read into the ledger. Idempotent; never deletes; never marks absent on partial reads."""
        key = read.session.key
        history = self.sessions.setdefault(key, SessionHistory(key))
        result = ApplyResult()
        state_before = (history.read_state, history.last_complete, history.problem, history.detail)
        history.last_attempt = now
        anchors = [turn.anchor for turn in read.turns]
        if len(set(anchors)) != len(anchors):
            history.read_state, history.problem = "failed", "inconsistent_read"
            history.detail = "The provider returned the same turn twice; nothing was changed."
            result.changed = state_before != (history.read_state, history.last_complete,
                                              history.problem, history.detail)
            return result
        inherited = self._inherited_count(history, anchors)
        if inherited is None:
            history.read_state = "incomplete"
            history.problem, history.detail = "lineage_pending", "Inherited history is not matched to its origin yet."
            self._mark_unseen(history, key, set(), complete=False, result=result)
            result.changed = result.changed or state_before != (
                history.read_state, history.last_complete, history.problem, history.detail)
            return result
        by_anchor = {occ.anchor: occ for occ in history.occurrences}
        for position, turn in enumerate(read.turns):
            ordinal = position + 1
            later = position < len(read.turns) - 1
            is_inherited = position < inherited
            if is_inherited:
                chain = self._owners(key, anchors, position)
                identifier = self._index.get((key, turn.anchor)) or next(
                    (self._index[(session, turn.anchor)] for session in chain if (session, turn.anchor) in self._index),
                    None)
                if identifier is None:
                    identifier = self._create(chain[-1], turn, ordinal, later, False, now, result)
            else:
                identifier = self._index.get((key, turn.anchor))
                if identifier is None:
                    identifier = self._create(key, turn, ordinal, later, owner_live, now, result)
                elif self.records[identifier].session == key:
                    self._update(self.records[identifier], turn, ordinal, later, owner_live, now, result)
            self._index[(key, turn.anchor)] = identifier
            record = self.records[identifier]
            record.last_reconciled = now
            if record.session == key and record.presence != "present":
                record.presence = "present"
                record.revision += 1
                result.changed = True
            occurrence = by_anchor.get(turn.anchor)
            if occurrence is None:
                occurrence = Occurrence(ordinal, turn.anchor, identifier, is_inherited)
                history.occurrences.append(occurrence)
                by_anchor[turn.anchor] = occurrence
                result.changed = True
            elif (occurrence.ordinal, occurrence.inherited, occurrence.presence, occurrence.record) != (
                    ordinal, is_inherited, "present", identifier):
                occurrence.ordinal, occurrence.inherited = ordinal, is_inherited
                occurrence.presence, occurrence.record = "present", identifier
                result.changed = True
        self._mark_unseen(history, key, set(anchors), complete=read.complete, result=result)
        history.occurrences.sort(key=lambda occ: (occ.ordinal, occ.presence != "present"))
        if read.complete:
            history.read_state, history.last_complete = "complete", now
            history.problem = history.detail = None
            if history.lineage is not None and history.lineage.inherited is None:
                history.lineage.inherited = inherited
                result.changed = True
        else:
            history.read_state = "incomplete" if read.turns else "failed"
            history.problem = read.problem or "incomplete_read"
            history.detail = read.detail
        if state_before != (history.read_state, history.last_complete, history.problem, history.detail):
            result.changed = True
        return result

    def _mark_unseen(self, history: SessionHistory, key: str, seen: set[str], *, complete: bool,
                     result: ApplyResult) -> None:
        for occurrence in history.occurrences:
            if occurrence.anchor in seen:
                continue
            if complete:
                presence = "absent"
            else:
                presence = "unverified" if occurrence.presence == "present" else occurrence.presence
            if occurrence.presence != presence:
                occurrence.presence = presence
                result.changed = True
            record = self.records[occurrence.record]
            if record.session == key and record.presence != presence and (
                    complete or record.presence == "present"):
                record.presence = presence
                record.revision += 1
                result.updated.append(record.id)
                result.changed = True

    def _fill(self, record: TurnRecord, turn: TurnObservation, later: bool, owner_live: bool) -> None:
        record.kind = turn.kind if turn.kind in KINDS else "other"
        record.lifecycle = lifecycle_for(turn.state, later, owner_live)
        record.started, record.completed, record.duration_ms = turn.started, turn.completed, turn.duration_ms
        record.started_ms = turn.started_ms
        record.user_messages = [capture(anchor, text, started) for anchor, text, started in turn.user_messages]
        record.agent_result = capture(*turn.agent_result) if turn.agent_result else None
        record.commands = [Command(**asdict(command)) for command in turn.commands]
        limitations = list(turn.limitations)
        for message in record.messages():
            if message.truncated:
                limitations.append(f"A message of {message.original_bytes} bytes is stored shortened to "
                                   f"{TEXT_CAP_BYTES} bytes; the full text is available only from the provider.")
        record.limitations = limitations
        record.native = dict(turn.native)

    def _create(self, session: str, turn: TurnObservation, ordinal: int, later: bool, owner_live: bool,
                now: str, result: ApplyResult) -> str:
        record = TurnRecord(str(uuid.uuid4()), session, turn.anchor, ordinal, "other", "unknown",
                            first_seen=now, last_reconciled=now)
        self._fill(record, turn, later, owner_live)
        self.records[record.id] = record
        self._index[(session, turn.anchor)] = record.id
        result.created.append(record.id)
        result.changed = True
        return record.id

    def _update(self, record: TurnRecord, turn: TurnObservation, ordinal: int, later: bool, owner_live: bool,
                now: str, result: ApplyResult) -> None:
        before = _record_content(record)
        self._fill(record, turn, later, owner_live)
        if record.ordinal != ordinal:
            record.ordinal = ordinal
            before = None
        if before != _record_content(record):
            record.revision += 1
            result.updated.append(record.id)
            result.changed = True

    # Receipts and legacy views ---------------------------------------------------------------
    def observed_message(self, session: str, text: str, since_ms: int, *,
                         own: bool = False) -> tuple[TurnRecord, Message] | None:
        """Find the exact text in a user message of a turn that began at or after ``since_ms``; with ``own``, only in
        the session's own turns, never in turns it inherited from the conversation it was forked from.

        Only trailing whitespace may differ. Shortened messages, unverified turns and sessions
        without a complete latest read never match.
        """
        history = self.sessions.get(session)
        if not history or history.read_state != "complete" or not text.strip():
            return None
        wanted = text.rstrip()
        for occurrence in history.occurrences:
            if occurrence.presence != "present" or (own and occurrence.inherited):
                continue
            record = self.records[occurrence.record]
            began = record.started_ms if record.started_ms is not None else (
                record.started * 1000 if record.started is not None else None)
            if began is None or began < since_ms:
                continue
            for message in record.user_messages:
                if not message.truncated and message.text.rstrip() == wanted:
                    return record, message
        return None

    def completed_messages(self, session: str) -> list[tuple[str, str, str, str]]:
        """(turn anchor, item anchor, role, text) for completed turns, as the earlier Sources view listed them."""
        rows = []
        for occurrence, record in self.timeline(session):
            if occurrence.presence != "present" or record.lifecycle != "completed":
                continue
            rows.extend((occurrence.anchor, m.anchor, "User", m.text) for m in record.user_messages
                        if m.text and not m.truncated)
            if record.agent_result and record.agent_result.text and not record.agent_result.truncated:
                rows.append((occurrence.anchor, record.agent_result.anchor, "Assistant", record.agent_result.text))
        return rows

    # Persistence -----------------------------------------------------------------------------
    def to_json(self) -> dict:
        return {"schema": LEDGER_SCHEMA, "records": [asdict(r) for r in self.records.values()],
                "sessions": [asdict(s) for s in self.sessions.values()]}

    @classmethod
    def from_json(cls, data: dict) -> Ledger:
        if data.get("schema") != LEDGER_SCHEMA:
            raise ValueError("Unsupported ContextTree ledger version; the file was not changed.")
        ledger = cls()
        for row in data["records"]:
            row = dict(row)
            row["user_messages"] = [Message(**m) for m in row["user_messages"]]
            row["agent_result"] = Message(**row["agent_result"]) if row["agent_result"] else None
            row["commands"] = [Command(**c) for c in row["commands"]]
            record = TurnRecord(**row)
            if record.id in ledger.records or (record.session, record.anchor) in ledger._index:
                raise ValueError("The ledger contains a duplicate Turn Record; it was not opened.")
            ledger.records[record.id] = record
            ledger._index[(record.session, record.anchor)] = record.id
        for row in data["sessions"]:
            row = dict(row)
            row["occurrences"] = [Occurrence(**o) for o in row["occurrences"]]
            row["lineage"] = Lineage(**row["lineage"]) if row["lineage"] else None
            history = SessionHistory(**row)
            for occurrence in history.occurrences:
                if occurrence.record not in ledger.records:
                    raise ValueError("The ledger references a missing Turn Record; it was not opened.")
                known = ledger._index.setdefault((history.session, occurrence.anchor), occurrence.record)
                if known != occurrence.record:
                    raise ValueError("The ledger maps one turn to two records; it was not opened.")
            ledger.sessions[history.session] = history
        return ledger


def load_ledger(path: Path) -> Ledger:
    if not path.exists():
        return Ledger()
    return Ledger.from_json(json.loads(path.read_text(encoding="utf-8")))


def save_ledger(path: Path, ledger: Ledger) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(ledger.to_json(), ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)
