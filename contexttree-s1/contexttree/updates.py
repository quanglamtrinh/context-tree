"""Updates from a child node to its parent (S2 priority 2). Deterministic and provider-neutral; no model is involved.

Three operations stay distinct: publishing an update locally (this module), accepting a finding into project
knowledge (the existing review and handoff flow, untouched), and delivering context to the parent's native agent
(only by the person, in a prompt they send). Publishing is neither of the other two: it starts no native turn and
changes nothing in the parent's native conversation or knowledge.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from .project import ParentUpdate, Project, Node

TEXT_LIMIT = 4000
REFERENCE_KINDS = ("turn", "checkpoint", "artifact")


@dataclass(frozen=True)
class Reference:
    kind: str
    id: str
    label: str


def previous(project: Project, child: Node) -> ParentUpdate | None:
    mine = [u for u in project.updates if u.child == child.id]
    return mine[-1] if mine else None


def replaceable(project: Project, child: Node) -> list[ParentUpdate]:
    return [u for u in project.updates if u.child == child.id and u.superseded_by is None]


def publish(project: Project, child: Node, text: str, references: list[Reference], *, replaces: str | None,
            marker_anchor: str | None, now: str) -> ParentUpdate:
    """Publish a person-written update from ``child`` to its parent, at any time; the child keeps working."""
    if child.parent is None or child.parent not in project.nodes:
        raise ValueError("Only a node with a parent can update it.")
    text = text.strip()
    if not text:
        raise ValueError("Write the update first.")
    if len(text) > TEXT_LIMIT:
        raise ValueError(f"An update can hold at most {TEXT_LIMIT} characters.")
    if any(ord(c) < 32 and c not in "\n\t" for c in text):
        raise ValueError("The update contains control characters.")
    if any(r.kind not in REFERENCE_KINDS for r in references):
        raise ValueError("An update can refer to turns, checkpoints and artifacts of this node.")
    earlier = None
    if replaces is not None:
        earlier = next((u for u in replaceable(project, child) if u.id == replaces), None)
        if earlier is None:
            raise ValueError("Only an earlier, current update of this node can be replaced.")
    update = ParentUpdate(str(uuid.uuid4()), child.id, child.parent, text,
                          [{"kind": r.kind, "id": r.id, "label": r.label} for r in references], now,
                          replaces, marker_anchor=marker_anchor)
    project.updates.append(update)
    if earlier is not None:
        earlier.superseded_by, earlier.superseded_at = update.id, now
        earlier.sent_before_superseded = bool(earlier.sent_in)
    return update


def for_parent(project: Project, parent: Node) -> list[tuple[Node, list[ParentUpdate]]]:
    """The parent's updates, grouped by child, oldest first in each group."""
    groups: dict[str, list[ParentUpdate]] = {}
    for update in project.updates:
        if update.parent == parent.id and update.child in project.nodes:
            groups.setdefault(update.child, []).append(update)
    return [(project.nodes[child], rows) for child, rows in groups.items()]


def use_in_prompt(project: Project, parent: Node, update: ParentUpdate) -> bool:
    """Add the update to the parent's selected context, as background labelled with its source. Nothing more."""
    if update.parent != parent.id:
        raise ValueError("This update was published to another node.")
    if update.id in parent.update_context:
        return False
    parent.update_context.append(update.id)
    return True


def note_sent(project: Project, parent: Node) -> bool:
    """Record that an update went out in a prompt the person sent (a delivered or observed revision that holds its
    text), so that superseding it later can say it happened after it was sent."""
    changed = False
    sent = [r for r in parent.receipts if r.state != "Prepared"]
    for update in project.updates:
        if update.parent != parent.id:
            continue
        for receipt in sent:
            if update.text in receipt.text and receipt.version not in update.sent_in:
                update.sent_in.append(receipt.version)
                changed = True
    return changed


def status(update: ParentUpdate) -> str:
    if update.superseded_by is None:
        return "current"
    return "superseded after it was sent" if update.sent_before_superseded else "superseded"


# S2R (priority 2): what is known about an update's delivery, and its currency, as two separate facts. Only exact
# evidence counts; nothing is matched by meaning. An update included in a prepared prompt was not sent by that alone.
DELIVERY = {"published": "Published only", "included": "Included in a prepared prompt",
            "observed": "Observed unchanged", "observed_changed": "Observed, text changed"}
DELIVERY_MEANING = {
    "published": "Published here only; it has not been part of a prompt prepared for this node.",
    "included": "It was part of a prompt prepared for this node. That is not evidence that anything was sent.",
    "observed": "Its text appears word for word in a message of this node's conversation.",
    "observed_changed": "A prompt prepared with it was seen as sent, but its text in that prompt is not word for word "
                        "the same. What the agent received is uncertain.",
}
CURRENCY = {"current": "Current", "superseded": "Superseded"}


def note_included(project: Project, parent: Node, receipt, text: str) -> bool:
    """When a prompt prepared for ``parent`` is copied: each of its updates whose text the copy holds verbatim was
    included in a prepared prompt (not evidence of sending)."""
    changed = False
    for update in project.updates:
        if update.parent == parent.id and update.text in text and receipt.version not in update.included_in:
            update.included_in.append(receipt.version)
            changed = True
    return changed


def delivery(update: ParentUpdate, parent: Node, messages) -> str:
    """The delivery evidence for ``update``. ``messages`` are (text, started_ms) of the user messages of the parent's
    own conversation, from persisted history."""
    from datetime import datetime
    try:
        published = int(datetime.fromisoformat(update.created).timestamp() * 1000) - 1000
    except ValueError:
        published = 0
    if any(update.text in text and (started is None or started >= published) for text, started in messages):
        return "observed"
    for receipt in parent.receipts:
        observed = receipt.source.excerpt if receipt.state == "Observed" and receipt.source else None
        if observed is not None and update.id in receipt.updates and update.text not in observed:
            return "observed_changed"
    return "included" if update.included_in else "published"


def currency(update: ParentUpdate) -> str:
    return "superseded" if update.superseded_by else "current"
