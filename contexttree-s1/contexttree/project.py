from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from . import guidance
from .backlog import BacklogItem, Operation
from .ledger import Ledger
from .prompting import (
    PromptInputs, assemble, assemble_key, check_prompt_text, inputs_key, normalize_name,
)


SCHEMA_VERSION = 7
TASK_STATES = ("Planned", "In progress", "Blocked", "Completed")
VERIFICATION_STATES = ("Unverified", "Reviewed", "Accepted")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
NODE_FOLDERS = "/work/.sessions"
DEFAULT_PROVIDER, DEFAULT_PROFILE = "codex", "native"
ORIGIN_LABELS = {"fresh": "Fresh", "fork": "Historical fork", "fresh_child": "Fresh child · no inherited history",
                 "adopted": "Adopted conversation"}
ADDED_KINDS = ("full", "reminder", "none")
SUGGESTION_STATES = ("open", "forked", "saved", "dismissed")
SUGGESTION_TRANSITIONS = {("open", "fork"): "forked", ("open", "save"): "saved", ("open", "dismiss"): "dismissed"}
# Where a task record came from: an S2 suggestion block ("suggested"), the agent's task section ("proposed"), or a
# list the person read from an answer ("read").
SUGGESTION_ORIGINS = ("suggested", "proposed", "read")
EFFECT_SOURCES = ("signal", "observed")


def new_id() -> str:
    return str(uuid.uuid4())


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def require_id(value: str) -> str:
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError("Expected an exact Codex or ContextTree UUID.")
    return value


def node_folder(node_id: str) -> str:
    return f"{NODE_FOLDERS}/{require_id(node_id)}"


@dataclass
class Field:
    """A name and a value. Where it came from is stored: ``origin`` is "user", "suggestion", "earlier" (copied from the
    node's earlier fields) or "default" (copied from a project default); None for fields that existed before this was
    recorded. For an added suggestion, ``basis`` says whose value it is."""
    name: str
    value: str = ""
    enabled: bool = True
    origin: str | None = None
    basis: str | None = None
    source: str | None = None


@dataclass
class Suggestion:
    """A proposal from the model: never a field and never part of a prompt until the user adds it.

    ``basis`` is "proposed" (a value the model proposes, not confirmed by anyone) or "from_input" (the value is the
    user's own words, found verbatim in ``source``). Suggestions from before CW may have "example" and an empty
    value."""
    name: str
    value: str = ""
    basis: str = "proposed"
    source: str | None = None
    reason: str = ""
    origin: str = "suggest"


REVISION_KINDS = ("assembled", "built", "edited", "legacy")


@dataclass(frozen=True)
class Source:
    thread: str
    turn: str
    item: str
    role: str
    excerpt: str


@dataclass
class Receipt:
    """One revision of the prepared prompt and its delivery state. ``inputs`` is the key of the inputs it was prepared
    from; while that key still matches, the revision may be copied. Revisions from before schema 3 are "legacy".

    CW: a revision becomes a snapshot when it is copied: ``copied_at`` is when exactly ``copied`` was handed over, and
    ``snapshot`` freezes what it was composed from (the intent, the fields used, the knowledge included, how the text
    was produced, and the working draft at that moment). A snapshot is observed only from a user message of the node's
    own turns that began after ``copied_at``. Receipts from before CW have no snapshot."""
    version: str
    text: str
    state: str = "Prepared"
    source: Source | None = None
    composer_input: str | None = None
    method: str = "Manual"
    session: str | None = None
    prepared_at: int | None = None
    kind: str = "legacy"
    inputs: str | None = None
    # S2R: exactly what was last copied for sending (this text, with the task guidance as its final part when it was
    # included), and the guidance version it carried. Updates of children in the context when it was prepared.
    copied: str | None = None
    guidance: str | None = None
    updates: list[str] = field(default_factory=list)
    copied_at: int | None = None
    snapshot: dict | None = None


@dataclass(frozen=True)
class Binding:
    """A node's exact native session: provider, profile, session ID, and the session's working directory."""
    provider: str
    profile: str
    id: str
    cwd: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.profile}:{self.id}"


@dataclass
class Origin:
    kind: str = "fresh"
    source_node: str | None = None
    boundary: dict | None = None
    basis: str | None = None
    item: str | None = None
    # S2R: the task this child was forked or started for (a task record of the source turn).
    suggestion: str | None = None


@dataclass
class Candidate:
    """An unbound session seen in a node's folder. Kept until a person adopts or binds it."""
    session: str
    cwd: str
    first_message: str = ""
    started: int | None = None
    turns: int | None = None
    open_turn: bool = False
    forked_from: str | None = None
    state: str = "new"
    seen: str = ""


@dataclass
class Ready:
    """A prepared instruction offered in the ready-to-send strip."""
    case: str
    version: str
    dismissed: bool = False


@dataclass
class Checkpoint:
    id: str
    title: str
    summary: str
    source: Source
    findings: str = ""
    decisions: str = ""
    requirements: str = ""
    outstanding: str = ""
    artifact_ids: list[str] = field(default_factory=list)
    review: str = "Draft"
    origin: str = "Manual"


@dataclass
class Artifact:
    id: str
    title: str
    node: str
    kind: str
    value: str
    source: Source | None
    hash: str
    captured: str
    review: str = "Draft"
    pinned: bool = False


@dataclass
class Finding:
    id: str
    child: str
    checkpoint: str
    key: str
    value: str
    source: Source
    state: str = "Draft"
    completion_revision: int = 0
    artifacts: list[str] = field(default_factory=list)
    outstanding: str = ""


@dataclass
class AppliedDiscovery:
    """What is known about task discovery for one submitted prompt. Set once; never reinterpreted later.

    S2 recorded one fact, from the hook's signal: what was added to the prompt (``applied``, ``added``, ``version``).
    S2R records two facts. Whether task discovery was in effect for the turn (``in_effect``, with the guidance
    ``version`` in effect), taken from the hook's signal when there is one, otherwise (``source`` "observed") from the
    node's state when ContextTree first observed the turn; such a record stays ``provisional`` for a short grace period
    during which a signal for the same turn still replaces it. And whether the guidance reached the model with this
    prompt: added by the hook (``added`` "full" with ``version``) and/or found verbatim in the persisted user message
    (``prompt_delivered``). ``evaluated`` records, once, what the card layer found in the turn's final answer."""
    session: str
    turn: str
    applied: bool
    added: str
    version: str | None
    epoch: int | None
    node: str | None
    at: int
    reason: str | None = None
    signal: str | None = None
    evaluated: str | None = None
    detail: str | None = None
    in_effect: bool | None = None
    source: str = "signal"
    hook_delivered: str | None = None
    prompt_delivered: str | None = None
    provisional: bool = False

    @property
    def effect(self) -> bool:
        """In effect for this turn. An S2 record says so through what was added to the prompt."""
        return self.applied if self.in_effect is None else self.in_effect

    def delivered(self, version: str) -> bool:
        return version in (self.hook_delivered, self.prompt_delivered)


@dataclass
class TaskSuggestion:
    """A task taken from one turn's answer: an S2 suggestion block ("suggested"), the agent's task section
    ("proposed"), or a list the person read from the answer ("read"). Its identity is the Turn Record and its position.
    Its text is the agent's, untrusted: shown as text, never executed, never an instruction to ContextTree."""
    id: str
    record: str
    session: str
    anchor: str
    position: int
    title: str
    description: str
    why: str = ""
    context: str = ""
    origin: str = "suggested"
    version: str | None = None
    state: str = "open"
    node: str | None = None
    item: str | None = None
    operation: str | None = None
    created: str = ""


@dataclass
class CompactionMark:
    """Evidence that a session's context was compacted: a signal saying so, or a compaction turn in its history."""
    session: str
    at: int
    source: str


@dataclass
class ParentUpdate:
    """A note a person wrote in a child node for its parent. Publishing it is neither accepted knowledge nor delivery:
    it reaches the parent's native agent only in a prompt the person sends."""
    id: str
    child: str
    parent: str
    text: str
    references: list[dict] = field(default_factory=list)
    created: str = ""
    replaces: str | None = None
    superseded_by: str | None = None
    superseded_at: str | None = None
    sent_in: list[str] = field(default_factory=list)
    marker_anchor: str | None = None
    sent_before_superseded: bool = False
    # S2R: revisions of the parent's prepared prompt that held this update's text when they were copied.
    included_in: list[str] = field(default_factory=list)


@dataclass
class Node:
    id: str
    title: str
    parent: str | None = None
    session: Binding | None = None
    origin: Origin = field(default_factory=Origin)
    archived: bool = False
    objective: str = ""
    task_state: str = "Planned"
    verification: str = "Unverified"
    fields: list[Field] = field(default_factory=list)
    prompt_fields: list[Field] = field(default_factory=list)
    context: list[Finding] = field(default_factory=list)
    knowledge: list[Finding] = field(default_factory=list)
    handoffs: list[Finding] = field(default_factory=list)
    checkpoints: list[Checkpoint] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    receipts: list[Receipt] = field(default_factory=list)
    completion_revision: int = 0
    on_completion: bool = False
    prepare_handoff: bool = False
    candidates: list[Candidate] = field(default_factory=list)
    ready: Ready | None = None
    suggestions: list[Suggestion] = field(default_factory=list)
    dismissed: list[str] = field(default_factory=list)
    revision: int | None = None
    previous: int | None = None
    # S2: task discovery for this node, and the number of times it was switched on (a new epoch asks for the full
    # instruction again). Updates of children chosen as context for this node's next prompt. A Prompt-tab job that
    # was running when ContextTree closed, and the one notice about it after the restart.
    discovery: bool = False
    discovery_epoch: int = 0
    update_context: list[str] = field(default_factory=list)
    job_running: str | None = None
    interrupted: str | None = None
    # S2R: when a prepared prompt carrying the task guidance was copied (the hook then adds nothing to the next prompt
    # submitted in this node's terminal), and the revision the person left the guidance out of.
    guidance_copied: int | None = None
    guidance_left_out: str | None = None
    # CW: the node's objective is ``title`` and ``task`` (the objective text, the "Description" before CW). The working
    # draft of the next prompt is ``intent``, its fields ``prompt_fields`` and the knowledge selected in ``context`` and
    # ``update_context``. ``fields`` are the node's earlier fields: listed and addable, never used by themselves.
    intent: str = ""

    @property
    def thread(self) -> str | None:
        """The bound native session ID (kept for the existing features that read it)."""
        return self.session.id if self.session else None

    @property
    def kind(self) -> str:
        return ORIGIN_LABELS.get(self.origin.kind, self.origin.kind)

    @property
    def cwd(self) -> str:
        return self.session.cwd if self.session else node_folder(self.id)


@dataclass
class Job:
    id: str
    node: str
    source: Source
    version: str = "checkpoint-v1"
    status: str = "Queued"
    usage: dict = field(default_factory=dict)
    duration: float | None = None
    error: str = ""


@dataclass
class Project:
    name: str = "Disposable expiry lab"
    fields: list[Field] = field(default_factory=list)
    nodes: dict[str, Node] = field(default_factory=dict)
    selected: str | None = None
    intelligence: bool = False
    additional_usage: bool = False
    jobs: list[Job] = field(default_factory=list)
    backlog: list[BacklogItem] = field(default_factory=list)
    operations: list[Operation] = field(default_factory=list)
    # S2: the user's consent to add the discovery instruction (the project default for new nodes), the applied
    # discovery state of each submitted prompt, the agent's task suggestions, compaction evidence, parent updates.
    discovery_consent: bool = False
    applied: list[AppliedDiscovery] = field(default_factory=list)
    task_suggestions: list[TaskSuggestion] = field(default_factory=list)
    compactions: list[CompactionMark] = field(default_factory=list)
    updates: list[ParentUpdate] = field(default_factory=list)
    # S2R: consent is given for one version of the task guidance (the S2 consent was for "discovery-1"). Turns that
    # began before ``guidance_since`` (when this state was first opened by a build with task guidance) are never
    # given a recorded state they did not have.
    consent_version: str | None = None
    guidance_since: int = field(default_factory=lambda: now_ms())

    def consent_state(self) -> str:
        """"given" for the current guidance text, "changed" when it was given for another text, otherwise "none"."""
        if not self.discovery_consent:
            return "none"
        return "given" if self.consent_version == guidance.VERSION else "changed"

    @property
    def consented(self) -> bool:
        return self.consent_state() == "given"

    def give_consent(self, given: bool) -> None:
        """Consent for the current guidance text, or none at all. Per-node settings and earlier cards stay."""
        self.discovery_consent = given
        self.consent_version = guidance.VERSION if given else None

    def create(self, title: str, parent: str | None = None, objective: str = "",
               selected: Iterable[Finding] = (), *, node_id: str | None = None,
               origin: Origin | None = None) -> Node:
        title = title.strip()
        if not title or len(title) > 100:
            raise ValueError("Enter a node title of 1–100 characters.")
        if parent is not None and (parent not in self.nodes or self.nodes[parent].archived):
            raise ValueError("Choose an existing active parent.")
        if node_id is not None and (require_id(node_id) in self.nodes):
            raise ValueError("A node with this identity already exists.")
        chosen = list(selected)
        if any(f.state != "Accepted" for f in chosen):
            raise ValueError("Only explicitly selected accepted findings can initialize a fresh child.")
        copies = [Finding(**{**vars(f), "artifacts": list(f.artifacts)}) for f in chosen]
        objective = objective.strip() or title
        node = Node(id=node_id or new_id(), title=title, parent=parent, objective=objective,
                    context=copies, origin=origin or Origin())
        if self.consented:
            node.discovery, node.discovery_epoch = True, 1
        self.nodes[node.id] = node
        self.selected = node.id
        return node

    def node_for_session(self, session_id: str | None) -> Node | None:
        return next((n for n in self.nodes.values() if session_id and n.thread == session_id), None)

    def item(self, item_id: str | None) -> BacklogItem | None:
        return next((i for i in self.backlog if i.id == item_id), None)

    def operation(self, operation_id: str | None) -> Operation | None:
        return next((o for o in self.operations if o.id == operation_id), None)

    def lineage(self, node: Node) -> list[Node]:
        chain = [node]
        visited = {node.id}
        while chain[-1].parent is not None:
            upstream = chain[-1].parent
            if upstream not in self.nodes or upstream in visited:
                raise ValueError("The session hierarchy has a missing or circular parent.")
            chain.append(self.nodes[upstream])
            visited.add(upstream)
        return list(reversed(chain))

    def ancestors_with_fields(self, node: Node) -> list[Node]:
        """Ancestor nodes that hold fields of their own (none of which reach this node's prompts)."""
        return [n for n in self.lineage(node)[:-1] if n.fields]

    # The working draft and prompt inputs (CW Section 4) -----------------------------------------
    def knowledge(self, node: Node) -> list[tuple[str, str, str]]:
        """The knowledge to include in the next prompt, as (selection id, topic, detail): the reviewed findings and the
        updates of children selected for it. Nothing else is ever included."""
        rows = [(f.id, f.key, f.value) for f in node.context if f.state == "Accepted"]
        for update_id in node.update_context:
            update = next((u for u in self.updates if u.id == update_id), None)
            if update is not None and update.child in self.nodes:
                rows.append((update.id, f"Update from “{self.nodes[update.child].title}”", update.text))
        return rows

    def prompt_inputs(self, node: Node, started: bool) -> PromptInputs:
        """What a prompt for ``node`` may be built from: the node objective (title and objective text), the current
        intent, the fields of the working draft, and the knowledge to include. ``started`` says whether the node's
        conversation has a turn of its own. Earlier fields, project defaults, ancestors' fields and pending
        suggestions are never among the inputs. A switched-off draft field contributes its name to ``listed`` only;
        an enabled field without a value is an open point."""
        draft = [f for f in node.prompt_fields if f.name.strip()]
        fields = tuple((f.name.strip(), f.value.strip()) for f in draft if f.enabled and f.value.strip())
        open_points = tuple(f.name.strip() for f in draft if f.enabled and not f.value.strip())
        listed = tuple((f.name.strip(), ("value" if f.value.strip() else "open point") if f.enabled
                        else "switched off") for f in draft)
        knowledge = tuple((topic, detail) for _, topic, detail in self.knowledge(node))
        return PromptInputs(node.title.strip(), node.objective.strip(), node.intent.strip(), fields, open_points, knowledge,
                            listed, started)

    def draft_key(self, node: Node) -> str:
        """What the working draft holds now; a snapshot keeps it to know whether the draft changed since its Copy."""
        payload = [node.intent, [[f.name, f.value, f.enabled] for f in node.prompt_fields],
                   [f.id for f in node.context], list(node.update_context)]
        return sha(json.dumps(payload, ensure_ascii=False))

    def field_names(self, node: Node) -> set[str]:
        """Normalized names of the fields added to the working draft, in any state."""
        return {normalize_name(f.name) for f in node.prompt_fields if normalize_name(f.name)}

    def add_to_draft(self, node: Node, source: Field, origin: str) -> Field:
        """Copy a project default ("default") or one of the node's earlier fields ("earlier") into the working draft,
        by the user's choice. The original stays as it is."""
        if normalize_name(source.name) in self.field_names(node):
            raise ValueError(f'A field named "{source.name.strip()}" is already in this prompt. It was not changed.')
        check_prompt_text(source.value)
        added = Field(source.name.strip(), source.value.strip(), True, origin)
        node.prompt_fields.append(added)
        return added

    def compile(self, node: Node, started: bool = False) -> tuple[str, str]:
        """The text Assemble without AI gives for the node's current inputs, and its version."""
        text = assemble(self.prompt_inputs(node, started))
        return sha(text)[:12], text

    def current(self, node: Node) -> Receipt | None:
        """The revision shown in the preview."""
        if node.revision is None or not 0 <= node.revision < len(node.receipts):
            return None
        return node.receipts[node.revision]

    def is_fresh(self, node: Node, receipt: Receipt, started: bool) -> bool:
        """A revision may be copied while the inputs it was prepared from are unchanged. Legacy text never may."""
        return receipt.kind != "legacy" and receipt.inputs is not None and (
            receipt.inputs == inputs_key(receipt.inputs, self.prompt_inputs(node, started)))

    def prepared_receipt(self, node: Node, started: bool) -> Receipt | None:
        """The current revision if it may be copied; None when there is none or its inputs have since changed."""
        receipt = self.current(node)
        return receipt if receipt is not None and self.is_fresh(node, receipt, started) else None

    def add_revision(self, node: Node, text: str, kind: str, inputs: str | None, method: str) -> Receipt:
        """Make ``text`` the current revision; the one it replaces stays restorable. A new revision is always prepared
        and not sent: an identical text sent earlier says nothing about this one (CW Section 4.4)."""
        if kind not in REVISION_KINDS:
            raise ValueError("Unknown revision kind.")
        check_prompt_text(text)
        if not text.strip():
            raise ValueError("A prepared prompt cannot be empty.")
        current = self.current(node)
        if current is not None and (current.text, current.kind, current.inputs) == (text, kind, inputs):
            return current
        receipt = Receipt(sha(text)[:12], text, "Prepared", None, None, method, node.thread, now_ms(), kind, inputs,
                          updates=list(node.update_context))
        node.receipts.append(receipt)
        node.previous, node.revision = node.revision, len(node.receipts) - 1
        return receipt

    def prepare_receipt(self, node: Node, *, started: bool) -> Receipt:
        """Assemble without AI as a new revision."""
        inputs = self.prompt_inputs(node, started)
        return self.add_revision(node, assemble(inputs), "assembled", assemble_key(inputs), "Assembled without AI")

    def edit_revision(self, node: Node, text: str) -> Receipt:
        """An edit of the preview becomes a new revision, prepared from the same inputs as the one it changes."""
        current = self.current(node)
        if current is None or current.kind == "legacy":
            raise ValueError("Assemble or build a prompt before editing it.")
        if text == current.text:
            return current
        return self.add_revision(node, text, "edited", current.inputs, "Edited")

    def restore_previous(self, node: Node) -> Receipt | None:
        """Swap the current revision with the one it replaced; doing it again swaps back."""
        if node.previous is None or not 0 <= node.previous < len(node.receipts):
            return None
        node.revision, node.previous = node.previous, node.revision
        return self.current(node)

    def record_copy(self, node: Node, receipt: Receipt, text: str, started: bool) -> None:
        """Copy makes the revision a snapshot: exactly ``text`` was handed over now. What it was composed from is
        frozen at its first Copy and never changes afterwards; only the working draft it was copied from is noted
        again at each Copy (to know later whether the draft changed since)."""
        if receipt.copied_at is None or receipt.copied != text:
            receipt.copied_at = now_ms()
        receipt.copied = text
        if receipt.snapshot is None:
            inputs = self.prompt_inputs(node, started)
            receipt.snapshot = {
                "intent": inputs.intent, "objective_used": not inputs.intent,
                "fields": [list(f) for f in inputs.fields], "open_points": list(inputs.open_points),
                "knowledge": [list(k) for k in inputs.knowledge],
                "knowledge_ids": [identifier for identifier, _, _ in self.knowledge(node)],
                "produced": receipt.kind}
        receipt.snapshot["draft"] = self.draft_key(node)

    def observe_receipts(self, node: Node, ledger: Ledger) -> bool:
        """Mark receipts Observed from the node's own persisted history.

        A snapshot is observed only when exactly the text that was copied appears in a user message of the node's own
        turns that began after its Copy; a message from before the Copy never counts, even an identical one. The
        working draft it was copied from is then cleared, unless it changed since that Copy, and the knowledge it
        included is no longer selected. A revision never copied is never observed. Receipts from before CW keep their
        earlier rule: the prepared or copied text in a later turn of their own session."""
        if node.session is None:
            return False
        changed = False
        for receipt in node.receipts:
            if receipt.state == "Observed" or receipt.session != node.thread:
                continue
            if receipt.copied_at is not None and receipt.copied:
                texts, since, own = [receipt.copied], receipt.copied_at, True
            elif (receipt.snapshot or {}).get("earlier") and receipt.prepared_at is not None:
                texts, since, own = [t for t in dict.fromkeys((receipt.copied, receipt.text)) if t], \
                    receipt.prepared_at, False
            else:
                continue
            found = next((hit for hit in (ledger.observed_message(node.session.key, text, since, own=own)
                                          for text in texts) if hit), None)
            if found:
                record, message = found
                receipt.state = "Observed"
                receipt.source = Source(node.thread, record.anchor, message.anchor, "User", message.text)
                changed = True
                if receipt.copied_at is not None:
                    self.clear_sent_draft(node, receipt)
        return changed

    def clear_sent_draft(self, node: Node, receipt: Receipt) -> None:
        snapshot = receipt.snapshot or {}
        if snapshot.get("draft") == self.draft_key(node):
            node.intent, node.prompt_fields = "", []
        included = set(snapshot.get("knowledge_ids") or [])
        node.context = [f for f in node.context if f.id not in included]
        node.update_context = [u for u in node.update_context if u not in included]

    def replace_suggestions(self, node: Node, suggestions: Iterable[Suggestion]) -> list[Suggestion]:
        """A Suggest fields run with a valid result replaces every pending suggestion with its own batch (an empty
        batch clears them). A proposal whose name matches a field added to the draft, in any state, or a name the
        user dismissed, is left out. Added fields are never touched."""
        taken = self.field_names(node) | set(node.dismissed)
        kept = []
        for suggestion in suggestions:
            key = normalize_name(suggestion.name)
            if key and key not in taken:
                taken.add(key)
                kept.append(suggestion)
        node.suggestions = kept
        return kept

    def pending_suggestions(self, node: Node) -> list[Suggestion]:
        """Suggestions to show: never one whose name matches a field added to the draft, or a dismissed name."""
        taken = self.field_names(node) | set(node.dismissed)
        return [s for s in node.suggestions if normalize_name(s.name) not in taken]

    def add_suggestion(self, node: Node, suggestion: Suggestion, text: str) -> Field:
        """The user adds a suggestion to the working draft, enabled. ``text`` is the value as the user left it: the
        proposed value, the user's edit of it, or nothing (an open point). It never becomes a field of the node."""
        key = normalize_name(suggestion.name)
        if suggestion not in node.suggestions:
            raise ValueError("This suggestion is no longer pending.")
        if key in self.field_names(node):
            raise ValueError(f'A field named "{suggestion.name}" is already in this prompt. It was not changed.')
        value = text.strip()
        check_prompt_text(value)
        if not value:
            basis, source = None, None
        elif value == suggestion.value.strip():
            basis, source = suggestion.basis, suggestion.source if suggestion.basis == "from_input" else None
        else:
            basis, source = "user", None
        field = Field(suggestion.name.strip(), value, True, "suggestion", basis, source)
        node.prompt_fields.append(field)
        node.suggestions = [s for s in node.suggestions if normalize_name(s.name) != key]
        return field

    def dismiss_suggestions(self, node: Node, names: Iterable[str]) -> int:
        """Remove suggestions; a dismissed name is not proposed again for this node."""
        keys = [normalize_name(name) for name in names if normalize_name(name)]
        before = len(node.suggestions)
        node.suggestions = [s for s in node.suggestions if normalize_name(s.name) not in keys]
        node.dismissed.extend(key for key in dict.fromkeys(keys) if key not in node.dismissed)
        return before - len(node.suggestions)

    def bind(self, node: Node, thread: str, cwd: str | None = None, *, provider: str = DEFAULT_PROVIDER,
             profile: str = DEFAULT_PROFILE) -> None:
        """Bind a node to one exact session. A binding never changes, and a session is never bound twice."""
        require_id(thread)
        if (node.session is not None and (node.session.id, node.session.provider, node.session.profile)
                != (thread, provider, profile)) or any(
                item.id != node.id and item.thread == thread for item in self.nodes.values()):
            raise ValueError("Session identity conflict; no mapping was changed.")
        if node.session is None:
            node.session = Binding(provider, profile, thread, cwd or node_folder(node.id))
            for receipt in node.receipts:
                if receipt.session is None:
                    receipt.session = thread
            for candidate in node.candidates:
                if candidate.session == thread:
                    candidate.state = "bound"

    def complete(self, node: Node, status: str) -> bool:
        if status not in TASK_STATES:
            raise ValueError("Unknown task state.")
        completed_now = status == "Completed" and node.task_state != "Completed"
        node.task_state = status
        if completed_now:
            node.completion_revision += 1
        return completed_now

    def handoff(self, node: Node, cp: Checkpoint, key: str, value: str) -> Finding:
        if not node.parent or node.task_state != "Completed":
            raise ValueError("Handoffs require a completed child task.")
        if cp.review != "Accepted" or cp not in node.checkpoints or cp.source.thread != node.thread:
            raise ValueError("Use a reviewed checkpoint belonging to this child.")
        key, value = key.strip(), value.strip()
        if not key or not value:
            raise ValueError("Enter the reviewed fact key and value.")
        match = next((f for f in node.handoffs if f.checkpoint == cp.id and f.key == key and
                      f.value == value and f.completion_revision == node.completion_revision), None)
        if match:
            return match
        finding = Finding(new_id(), node.id, cp.id, key, value, cp.source,
                          completion_revision=node.completion_revision,
                          artifacts=list(cp.artifact_ids), outstanding=cp.outstanding)
        node.handoffs.append(finding)
        return finding

    def publish(self, child: Node, finding: Finding) -> Finding:
        if not child.parent or finding not in child.handoffs:
            raise ValueError("Choose a reviewed child handoff.")
        parent = self.nodes[child.parent]
        prior = next((f for f in parent.knowledge if f.id == finding.id), None)
        if prior:
            return prior
        checkpoint = next((c for c in child.checkpoints if c.id == finding.checkpoint), None)
        if (child.task_state != "Completed" or finding.completion_revision != child.completion_revision
                or not checkpoint or checkpoint.review != "Accepted" or finding.state != "Draft"):
            raise ValueError("This handoff is stale or no longer accepted by the child.")
        conflict = any(f.key.casefold() == finding.key.casefold() and f.value != finding.value
                       and f.state == "Accepted" for f in parent.knowledge)
        published = Finding(**{**vars(finding), "state": "Conflict" if conflict else "Accepted",
                               "artifacts": list(finding.artifacts)})
        parent.knowledge.append(published)
        return published

    def resolve(self, node: Node, finding: Finding, replace: bool) -> None:
        if finding not in node.knowledge or finding.state != "Conflict":
            raise ValueError("Select a conflicting finding.")
        if replace:
            for item in node.knowledge:
                if item.state == "Accepted" and item.key.casefold() == finding.key.casefold():
                    item.state = "Superseded"
            finding.state = "Accepted"
        else:
            finding.state = "Rejected"


def source_dict(row: dict) -> dict:
    return {**row, "source": Source(**row["source"]) if row.get("source") else None}


class MigrationError(ValueError):
    pass


def migrate_v1(data: dict) -> dict:
    """Translate schema 1 to schema 2 without touching any file. Raises ValueError if it cannot be done safely."""
    data = json.loads(json.dumps(data))
    if data.pop("schema", None) != 1:
        raise ValueError("Not a schema 1 state file.")
    for key, row in data["nodes"].items():
        thread = row.pop("thread")
        kind = row.pop("kind", "Fresh")
        source, cutoff = row.pop("fork_source", None), row.pop("fork_cutoff", None)
        row["session"] = None if thread is None else {
            "provider": DEFAULT_PROVIDER, "profile": DEFAULT_PROFILE, "id": require_id(thread), "cwd": node_folder(key)}
        if kind == "Historical fork":
            if not (source and cutoff):
                raise ValueError(f"The historical fork {key} has no recorded source and boundary.")
            row["origin"] = {"kind": "fork", "source_node": row.get("parent"), "basis": None, "item": None,
                             "boundary": {"session": f"{DEFAULT_PROVIDER}:{DEFAULT_PROFILE}:{require_id(source)}",
                                          "anchor": require_id(cutoff), "ordinal": None, "precision": "exact"}}
        elif kind == "Fresh":
            row["origin"] = {"kind": "fresh", "source_node": None, "boundary": None, "basis": None, "item": None}
        else:
            raise ValueError(f"Unknown node kind {kind!r}.")
        row["candidates"] = []
        row["ready"] = None
        for receipt in row["receipts"]:
            # Older receipts have no preparation time, so they can never newly become Observed.
            observed = receipt["state"] == "Observed" and receipt.get("source")
            receipt["session"] = receipt["source"]["thread"] if observed else None
            receipt["prepared_at"] = None
    data["backlog"] = []
    data["operations"] = []
    data["schema"] = 2
    return data


def migrate_v2(data: dict) -> dict:
    """Translate schema 2 to schema 3 without touching any file. Fields keep their values and enabled state: nothing
    is demoted. Earlier prepared prompts become "legacy" revisions: shown, but never copyable as they are."""
    data = json.loads(json.dumps(data))
    if data.pop("schema", None) != 2:
        raise ValueError("Not a schema 2 state file.")

    def fields(rows: list) -> list:
        return [{**row, "origin": None, "basis": None, "source": None} for row in rows]

    data["fields"] = fields(data["fields"])
    for row in data["nodes"].values():
        row["fields"], row["prompt_fields"] = fields(row["fields"]), fields(row["prompt_fields"])
        for receipt in row["receipts"]:
            receipt["kind"], receipt["inputs"] = "legacy", None
        row["suggestions"], row["dismissed"] = [], []
        row["revision"] = len(row["receipts"]) - 1 if row["receipts"] else None
        row["previous"] = None
    data["schema"] = 3
    return data


def migrate_v3(data: dict) -> dict:
    """Translate schema 3 to schema 4 without touching any file. Nothing existing changes: discovery is off and
    without consent, as before S2; there are no applied states, task suggestions or updates yet."""
    data = json.loads(json.dumps(data))
    if data.pop("schema", None) != 3:
        raise ValueError("Not a schema 3 state file.")
    for row in data["nodes"].values():
        row.update({"discovery": False, "discovery_epoch": 0, "update_context": [], "job_running": None,
                    "interrupted": None})
    for item in data["backlog"]:
        item.update({"suggestion": None, "context": "", "why": ""})
    for operation in data["operations"]:
        operation["suggestion"] = None
    data.update({"discovery_consent": False, "applied": [], "task_suggestions": [], "compactions": [],
                 "updates": []})
    data["schema"] = 4
    return data


def migrate_v4(data: dict) -> dict:
    """Translate schema 4 to schema 5 without touching any file. Only additions: the S2 consent is recorded as consent
    for the S2 instruction ("discovery-1"), which does not cover the task guidance, so it must be given again; each
    recorded S2 state says whether discovery was in effect (it was when something was added); nothing was copied with
    the guidance yet; and turns before this migration never get a state they did not have."""
    data = json.loads(json.dumps(data))
    if data.pop("schema", None) != 4:
        raise ValueError("Not a schema 4 state file.")
    for row in data["nodes"].values():
        row.update({"guidance_copied": None, "guidance_left_out": None})
        row["origin"]["suggestion"] = None
        for receipt in row["receipts"]:
            receipt.update({"copied": None, "guidance": None, "updates": []})
    for row in data["applied"]:
        row.update({"in_effect": bool(row["applied"]), "source": "signal",
                    "hook_delivered": row["version"] if row["added"] != "none" else None, "prompt_delivered": None,
                    "provisional": False})
    for update in data["updates"]:
        update["included_in"] = []
    data.update({"consent_version": "discovery-1" if data["discovery_consent"] else None,
                 "guidance_since": now_ms()})
    data["schema"] = 5
    return data


def migrate_v5(data: dict) -> dict:
    """Translate schema 5 to schema 6 without touching any file (CW). Only additions: every node gets an empty
    working-draft intent, and every receipt is kept as a snapshot from before CW, without inputs, observed by its
    earlier rule. Nothing changes its meaning by itself: the Description is the node's objective text, the fields of
    "This prompt" are the working draft's fields, the node's own fields are its earlier fields (never used by
    themselves), project fields are defaults added by choice, and pending suggestions and selections stay."""
    data = json.loads(json.dumps(data))
    if data.pop("schema", None) != 5:
        raise ValueError("Not a schema 5 state file.")
    for row in data["nodes"].values():
        row["intent"] = ""
        for receipt in row["receipts"]:
            receipt.update({"copied_at": None, "snapshot": {"earlier": True}})
    data["schema"] = 6
    return data


def migrate_v6(data: dict) -> dict:
    """Rename the stored node objective, preserving its exact value and every unrelated record."""
    data = json.loads(json.dumps(data))
    if data.get("schema") != 6:
        raise ValueError("Not a schema 6 state file.")
    for row in data["nodes"].values():
        if "objective" in row or not isinstance(row.get("task"), str):
            raise ValueError("A schema 6 node has a missing, invalid or conflicting objective.")
        row["objective"] = row.pop("task")
    data["schema"] = 7
    return data


MIGRATIONS = {1: migrate_v1, 2: migrate_v2, 3: migrate_v3, 4: migrate_v4, 5: migrate_v5, 6: migrate_v6}


def load(path: Path) -> Project:
    """Open the state file. An older schema is backed up beside the file before it is migrated; if migration fails,
    nothing is written except that identical backup, and the application refuses to start."""
    if not path.exists():
        return Project()
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    schema = data.get("schema")
    if schema in MIGRATIONS:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = path.with_name(f"{path.name}.schema{schema}-backup-{stamp}")
        try:
            with open(backup, "xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(backup, 0o600)
        except OSError as error:
            raise MigrationError(f"Could not write a backup before migrating the state file ({error}). "
                                 "Nothing was changed.") from error
        try:
            while data.get("schema") in MIGRATIONS:
                data = MIGRATIONS[data["schema"]](data)
            project = _from_current(data)
        except (KeyError, TypeError, ValueError) as error:
            raise MigrationError(f"The state file could not be migrated to schema {SCHEMA_VERSION} ({error}). It was "
                                 f"not changed; an identical backup is at {backup.name}.") from error
        save(path, project)
        return project
    if schema != SCHEMA_VERSION:
        raise ValueError("Unsupported ContextTree state version; the original file was not changed.")
    return _from_current(data)


def _from_current(data: dict) -> Project:
    data = dict(data)
    data.pop("schema", None)
    data["fields"] = [Field(**f) for f in data["fields"]]
    data["jobs"] = [Job(**source_dict(j)) for j in data["jobs"]]
    for job in data["jobs"]:
        if job.status in ("Queued", "Running"):
            job.status, job.error = "Failed", "Application closed before the job finished. No automatic retry."
    nodes = {}
    for key, row in data["nodes"].items():
        require_id(key)
        row = dict(row)
        if row["id"] != key:
            raise ValueError("A persisted ContextTree node key does not match its node.")
        if not isinstance(row.get("objective"), str):
            raise ValueError("A persisted node has a missing or invalid objective.")
        if row["session"] is not None:
            row["session"] = Binding(**row["session"])
            require_id(row["session"].id)
        row["origin"] = Origin(**row["origin"])
        for name in ("fields", "prompt_fields"):
            row[name] = [Field(**f) for f in row[name]]
        for name in ("context", "knowledge", "handoffs"):
            row[name] = [Finding(**source_dict(item)) for item in row[name]]
        row["checkpoints"] = [Checkpoint(**source_dict(c)) for c in row["checkpoints"]]
        row["artifacts"] = [Artifact(**source_dict(a)) for a in row["artifacts"]]
        row["receipts"] = [Receipt(**source_dict(r)) for r in row["receipts"]]
        row["candidates"] = [Candidate(**c) for c in row["candidates"]]
        row["ready"] = Ready(**row["ready"]) if row["ready"] else None
        row["suggestions"] = [Suggestion(**s) for s in row["suggestions"]]
        if any(r.kind not in REVISION_KINDS for r in row["receipts"]):
            raise ValueError("A prepared prompt has an unknown kind.")
        if any(r.snapshot is not None and not isinstance(r.snapshot, dict) for r in row["receipts"]):
            raise ValueError("A prepared prompt has an unreadable snapshot.")
        for name in ("revision", "previous"):
            if row[name] is not None and not 0 <= row[name] < len(row["receipts"]):
                raise ValueError("A node points at a prepared prompt that does not exist.")
        nodes[key] = Node(**row)
    data["nodes"] = nodes
    data["backlog"] = [BacklogItem(**item) for item in data["backlog"]]
    data["operations"] = [Operation(**operation) for operation in data["operations"]]
    data["applied"] = [AppliedDiscovery(**row) for row in data["applied"]]
    data["task_suggestions"] = [TaskSuggestion(**row) for row in data["task_suggestions"]]
    data["compactions"] = [CompactionMark(**row) for row in data["compactions"]]
    data["updates"] = [ParentUpdate(**row) for row in data["updates"]]
    project = Project(**data)
    links = [node.thread for node in project.nodes.values() if node.thread]
    if len(links) != len(set(links)):
        raise ValueError("Multiple nodes claim the same native session; state was not reopened.")
    for node in project.nodes.values():
        project.lineage(node)
    for item in project.backlog:
        if item.source_node not in project.nodes or (item.node and item.node not in project.nodes):
            raise ValueError("A saved task refers to a node that does not exist; state was not reopened.")
    for operation in project.operations:
        if operation.source_node not in project.nodes:
            raise ValueError("A pending operation refers to a node that does not exist; state was not reopened.")
    check_s2_records(project)
    return project


def check_s2_records(project: Project) -> None:
    """Applied states are set once per turn, suggestions are unique per turn and position, and every link points at
    something that exists."""
    turns = [(a.session, a.turn) for a in project.applied]
    if len(turns) != len(set(turns)):
        raise ValueError("A turn has two applied discovery states; state was not reopened.")
    if any(a.added not in ADDED_KINDS or a.applied != (a.added != "none") or a.source not in EFFECT_SOURCES
           for a in project.applied):
        raise ValueError("An applied discovery state is not valid; state was not reopened.")
    identities = [(s.record, s.position) for s in project.task_suggestions]
    if len(identities) != len(set(identities)) or len({s.id for s in project.task_suggestions}) != len(identities):
        raise ValueError("A task suggestion is recorded twice; state was not reopened.")
    for suggestion in project.task_suggestions:
        if suggestion.state not in SUGGESTION_STATES or suggestion.origin not in SUGGESTION_ORIGINS or (
                suggestion.node and suggestion.node not in project.nodes) or (
                suggestion.item and project.item(suggestion.item) is None):
            raise ValueError("A task suggestion is not valid; state was not reopened.")
    ids = {u.id for u in project.updates}
    for update in project.updates:
        if update.child not in project.nodes or update.parent not in project.nodes or (
                update.replaces and update.replaces not in ids) or (
                update.superseded_by and update.superseded_by not in ids):
            raise ValueError("A parent update refers to something that does not exist; state was not reopened.")
    for node in project.nodes.values():
        if any(u not in ids for u in node.update_context):
            raise ValueError("A prompt uses an update that does not exist; state was not reopened.")


def save(path: Path, project: Project) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"schema": SCHEMA_VERSION, **asdict(project)}, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(path)
