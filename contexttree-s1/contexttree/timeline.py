"""Timeline tab: Cards (default) and Outline presentations of one node's Turn Records.

The view renders a model built from the observation ledger. It never runs inference, never
types into the native terminal, and offers Fork and Save only where the workspace allows them.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import datetime

from PyQt5 import QtCore, QtWidgets, sip

from .updates import CURRENCY, DELIVERY, DELIVERY_MEANING

COLLAPSE_LINES = 12
GROUP_ROLE = QtCore.Qt.UserRole + 1
STATE_LABELS = {"open": "Working…", "interrupted": "Interrupted", "failed": "Failed",
                "did_not_finish": "Did not finish", "unknown": "State unknown"}
PRESENCE_NOTES = {"absent": "No longer returned by the provider; kept as captured.",
                  "unverified": "Not confirmed by the latest read."}
ORIGIN_LABELS = {"agent": "agent", "user": "you", "agent_session_start": "agent (session start)",
                 "agent_session_input": "agent (session input)", "other": "other"}
STYLE = """
QFrame#card { border: 1px solid #c9d1dc; border-radius: 6px; background: #ffffff; }
QFrame#card[selected="true"] { border: 2px solid #3d7bd9; }
QLabel#chip { border-radius: 8px; padding: 1px 8px; background: #fbe9c9; color: #6b4200; }
QLabel#muted { color: #5b6573; }
QLabel#marker { color: #2f5f9e; }
QFrame#banner { border-radius: 4px; background: #fdf3dc; }
QFrame#suggestion { border: 1px dashed #8fb3e0; border-radius: 5px; background: #f6f9fe; }
QFrame#task { border: 1px dashed #6f9fd8; border-radius: 5px; background: #f3f8ff; }
QFrame#updates { border: 1px solid #c8d9c0; border-radius: 6px; background: #f5faf2; }
"""
TASK_ORIGINS = ("proposed", "read")
TASK_SOURCE = {"proposed": "proposed by the agent", "read": "read from this answer by you"}
# S2R priority 2: the two facts shown for an update from a child.
DELIVERY_LABELS, DELIVERY_MEANINGS, CURRENCY_LABELS = DELIVERY, DELIVERY_MEANING, CURRENCY


@dataclass
class SuggestionView:
    """What a card shows of one open task record. Identifiers and versions stay off the card. ``origin`` is
    "suggested" (an S2 suggestion block), "proposed" (the agent's task section) or "read" (read by the person)."""
    id: str
    title: str
    description: str
    why: str = ""
    context: str = ""
    pending: bool = False
    origin: str = "suggested"
    position: int = 0
    count: int = 0


@dataclass
class Row:
    record: object
    occurrence: object
    inherited: bool = False
    origin_title: str | None = None
    origin_node: str | None = None
    markers: list = field(default_factory=list)
    can_act: bool = False
    suggestions: list = field(default_factory=list)
    suggestion_count: int = 0
    full_cards: bool = True
    body: str | None = None
    # S2R: whether "Read tasks from this answer" is offered, and whether this turn's records are task cards.
    can_read: bool = False
    tasks: bool = False
    # CW: why the answer gave no task cards, when its task sections differ.
    note: str | None = None


@dataclass
class UpdateView:
    """One update a child published to this node (S2 priority 2). S2R shows two facts: what is known about its
    delivery (``delivery``) and whether a later update replaced it (``currency``)."""
    id: str
    text: str
    created: str
    status: str
    sources: list = field(default_factory=list)
    in_prompt: bool = False
    delivery: str = "published"
    currency: str = "current"


@dataclass
class UpdateGroup:
    child: str
    title: str
    updates: list = field(default_factory=list)


@dataclass
class TimelineModel:
    node: str
    banner: str | None = None
    inherited_label: str | None = None
    rows: list[Row] = field(default_factory=list)
    empty: str = "No turns recorded yet."
    updates: list = field(default_factory=list)
    can_update_parent: bool = False

    def fingerprint(self) -> tuple:
        return (self.node, self.banner, self.inherited_label, self.empty, self.can_update_parent, tuple(
            (g.child, g.title, tuple((u.id, u.status, u.in_prompt, len(u.sources), u.delivery, u.currency)
                                     for u in g.updates))
            for g in self.updates), tuple(
            (r.record.id, r.record.revision, r.occurrence.presence, r.occurrence.ordinal, r.inherited,
             tuple(r.markers), r.can_act, r.origin_title, tuple((s.id, s.pending) for s in r.suggestions),
             r.suggestion_count, r.full_cards, r.body, r.can_read, r.tasks, r.note) for r in self.rows))


def later(objects, action) -> None:
    """Run ``action`` after pending events, unless one of ``objects`` was deleted meanwhile."""
    def run():
        if not any(sip.isdeleted(o) for o in objects):
            action()
    QtCore.QTimer.singleShot(0, run)


def clock(seconds: int | None, pattern: str = "%H:%M") -> str:
    return datetime.fromtimestamp(seconds).strftime(pattern) if seconds else "time unknown"


def first_line(text: str, limit: int = 90) -> str:
    line = next((part.strip() for part in text.splitlines() if part.strip()), "")
    return line if len(line) <= limit else line[:limit - 1] + "…"


def plain_label(text: str, name: str | None = None) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    widget.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    if name:
        widget.setObjectName(name)
    return widget


def facts(record) -> str:
    if not record.commands:
        return ""
    failed = sum(1 for c in record.commands if c.state in ("failed", "not_run") or (c.exit_code not in (None, 0)))
    noun = "command" if len(record.commands) == 1 else "commands"
    return f"{len(record.commands)} {noun} recorded by the provider · {failed} failed"


def turn_summary(row: Row) -> str:
    record = row.record
    if record.kind == "user_command" and record.commands:
        command = record.commands[0]
        exit_text = f"exit {command.exit_code}" if command.exit_code is not None else command.state
        return f"You ran `{command.short}` · {exit_text}"
    if record.kind == "compaction":
        return "Conversation compacted"
    if record.user_messages:
        return first_line(record.user_messages[0].text)
    if record.agent_result is not None:
        # S2R: an agent-initiated turn shows its answer. No cause is inferred.
        return f"Agent, without a message from you: {first_line(record.agent_result.text, 70)}"
    return "Provider activity"


# S2R (priority 2): a turn without a user message is captioned neutrally. Turns that carry nothing to read (no user
# message, no agent answer, no command) are grouped into one line that expands; nothing is discarded.
AGENT_INITIATED = "Agent · in a turn without a message from you"


def quiet(row: Row) -> bool:
    record = row.record
    return (record.kind == "other" and not record.user_messages and record.agent_result is None
            and not record.commands)


class Collapsible(QtWidgets.QWidget):
    """Plain text collapsed after about a dozen lines. Collapsing for display is not truncation."""

    def __init__(self, text: str, note: str | None = None):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        lines = text.splitlines()
        self.full, self.short = text, "\n".join(lines[:COLLAPSE_LINES])
        self.label = plain_label(self.short if len(lines) > COLLAPSE_LINES else text)
        layout.addWidget(self.label)
        if note:
            layout.addWidget(plain_label(note, "muted"))
        self.toggle = None
        if len(lines) > COLLAPSE_LINES:
            self.toggle = QtWidgets.QPushButton(f"Show more ({len(lines) - COLLAPSE_LINES} more lines)")
            self.toggle.setFlat(True)
            self.toggle.clicked.connect(self.flip)
            layout.addWidget(self.toggle, 0, QtCore.Qt.AlignLeft)

    def flip(self) -> None:
        expanded = self.label.text() == self.full
        self.label.setText(self.short if expanded else self.full)
        self.toggle.setText("Show more" if expanded else "Show less")


class TurnCard(QtWidgets.QFrame):
    def __init__(self, view: TimelineView, row: Row):
        super().__init__()
        self.view, self.row = view, row
        self.setObjectName("card")
        record = row.record
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(plain_label(f"#{row.occurrence.ordinal} · {clock(record.started)}", "muted"))
        if record.lifecycle != "completed":
            chip = plain_label(STATE_LABELS.get(record.lifecycle, record.lifecycle), "chip")
            chip.setWordWrap(False)
            header.addWidget(chip)
        header.addStretch(1)
        layout.addLayout(header)
        note = PRESENCE_NOTES.get(row.occurrence.presence)
        if note:
            layout.addWidget(plain_label(note, "muted"))
        self.fork_button = self.save_button = self.details_button = self.checkpoint_button = None
        if record.kind == "conversation":
            for index, message in enumerate(record.user_messages):
                caption = "You" if index == 0 else "You · sent while the agent was working"
                layout.addWidget(plain_label(caption, "muted"))
                layout.addWidget(Collapsible(message.text, self.shortened(message)))
            if record.agent_result:
                layout.addWidget(plain_label("Agent", "muted"))
                original = Collapsible(record.agent_result.text, self.shortened(record.agent_result))
                self.original_toggle = None
                if row.body is not None:
                    # The suggestion block was parsed, so it is shown as cards below; the original is one click away.
                    answer = Collapsible(row.body, self.shortened(record.agent_result))
                    original.setVisible(False)
                    layout.addWidget(answer)
                    layout.addWidget(original)
                    self.original_toggle = QtWidgets.QPushButton("Show the original answer")
                    self.original_toggle.setFlat(True)
                    self.original_toggle.clicked.connect(lambda: self.flip_original(answer, original))
                    layout.addWidget(self.original_toggle, 0, QtCore.Qt.AlignLeft)
                else:
                    layout.addWidget(original)
            elif record.lifecycle == "open":
                layout.addWidget(plain_label("The agent is working. The card updates when the provider records the result.",
                                             "muted"))
            line = facts(record)
            if line:
                layout.addWidget(plain_label(line, "muted"))
        elif record.kind == "other" and record.agent_result is not None:
            layout.addWidget(plain_label(AGENT_INITIATED, "muted"))
            layout.addWidget(Collapsible(record.agent_result.text, self.shortened(record.agent_result)))
            line = facts(record)
            if line:
                layout.addWidget(plain_label(line, "muted"))
        else:
            layout.addWidget(plain_label(turn_summary(row)))
        self.suggestion_cards: dict[str, SuggestionCard] = {}
        if row.suggestions:
            layout.addWidget(self.suggestions_section(view, row))
        if row.note:
            layout.addWidget(plain_label(row.note, "muted"))
        # Actions show on the selected or hovered card only; markers always stay visible.
        self.action_box = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(self.action_box)
        box.setContentsMargins(0, 0, 0, 0)
        self.hovered = False
        actions = QtWidgets.QHBoxLayout()
        self.read_button = None
        if record.kind == "conversation" and record.closed:
            # The turn's own actions branch or save the whole conversation; a task card's actions take one task.
            actions.addWidget(plain_label("This turn:", "muted"))
            self.fork_button = QtWidgets.QPushButton("Fork")
            self.save_button = QtWidgets.QPushButton("Save for later")
            self.fork_button.setToolTip("Fork the whole conversation at this turn into a new node.")
            self.save_button.setToolTip("Save the whole conversation at this turn as a task for later.")
            self.fork_button.clicked.connect(lambda: self.open_form("fork"))
            self.save_button.clicked.connect(lambda: self.open_form("save"))
            self.fork_button.setEnabled(row.can_act)
            self.save_button.setEnabled(row.can_act)
            actions.addWidget(self.fork_button)
            actions.addWidget(self.save_button)
        self.details_button = QtWidgets.QPushButton("Details")
        self.details_button.clicked.connect(lambda: view.details_requested.emit(view.node, record.id))
        actions.addWidget(self.details_button)
        self.update_button = None
        if view.model is not None and view.model.can_update_parent and record.kind == "conversation" \
                and record.closed and not row.inherited:
            self.update_button = QtWidgets.QPushButton("Update parent")
            self.update_button.setToolTip("Write an update for the parent node that refers to this turn.")
            self.update_button.clicked.connect(
                lambda: view.action_requested.emit("update", view.node, record.id, "", ""))
            actions.addWidget(self.update_button)
        actions.addStretch(1)
        box.addLayout(actions)
        extra = QtWidgets.QHBoxLayout()
        if row.can_read:
            again = bool(row.suggestion_count)
            self.read_button = QtWidgets.QPushButton("Read tasks again" if again else "Read tasks from this answer")
            self.read_button.setToolTip(
                "Every task card of this answer was dismissed. Reading again replaces them; you see the tasks first."
                if again else "Turn the tasks listed in this answer into task cards. You see them first; nothing is "
                              "created until you confirm.")
            self.read_button.clicked.connect(lambda: view.action_requested.emit("read", view.node, record.id, "", ""))
            extra.addWidget(self.read_button)
        if record.kind == "conversation" and record.closed and view.allow_checkpoint:
            # Its own row, so the card stays as narrow as the panel.
            self.checkpoint_button = QtWidgets.QPushButton("Mark checkpoint here")
            self.checkpoint_button.clicked.connect(lambda: self.open_form("checkpoint"))
            self.checkpoint_button.setEnabled(row.can_act)
            extra.addWidget(self.checkpoint_button)
        if extra.count():
            extra.addStretch(1)
            box.addLayout(extra)
        self.action_box.setVisible(False)
        layout.addWidget(self.action_box)
        self.form = QtWidgets.QFrame()
        form = QtWidgets.QFormLayout(self.form)
        self.form_title = QtWidgets.QLineEdit()
        self.form_title.setMaxLength(100)
        self.form_description = QtWidgets.QPlainTextEdit()
        self.form_description.setMaximumHeight(70)
        self.form_description.setPlaceholderText("Optional description")
        self.form_submit = QtWidgets.QPushButton("")
        self.form_cancel = QtWidgets.QPushButton("Cancel")
        self.form_submit.clicked.connect(self.submit_form)
        self.form_cancel.clicked.connect(lambda: self.form.setVisible(False))
        form.addRow("Title", self.form_title)
        form.addRow("Description", self.form_description)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.form_submit)
        buttons.addWidget(self.form_cancel)
        form.addRow(buttons)
        self.form.setVisible(False)
        self.form_kind = ""
        self.form_suggestion: str | None = None
        layout.addWidget(self.form)
        self.marker_labels: list[tuple[str, QtWidgets.QLabel]] = []
        for kind, text, target in row.markers:
            # A wrapping link, not a button: a long title must never make the card wider than the panel.
            marker = QtWidgets.QLabel(f'<a href="marker" style="color: #2f5f9e; text-decoration: none;">'
                                      f"{html.escape(text)}</a>")
            marker.setObjectName("marker")
            marker.setTextFormat(QtCore.Qt.RichText)
            marker.setWordWrap(True)
            marker.setTextInteractionFlags(QtCore.Qt.LinksAccessibleByMouse | QtCore.Qt.LinksAccessibleByKeyboard)
            marker.linkActivated.connect(lambda _link, k=kind, t=target: view.marker_clicked.emit(k, t))
            self.marker_labels.append((text, marker))
            layout.addWidget(marker)

    def marker_texts(self) -> list[str]:
        return [text for text, _ in self.marker_labels]

    def suggestions_section(self, view: TimelineView, row: Row) -> QtWidgets.QWidget:
        """Open task cards of this turn. Full cards on recent turns; older turns collapse to one line that expands."""
        section = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(section)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(4)
        count = len(row.suggestions)
        noun = ("task" if count == 1 else "tasks") if row.tasks else ("suggestion" if count == 1 else "suggestions")
        cards = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(cards)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        for suggestion in row.suggestions:
            card = (TaskCard if suggestion.origin in TASK_ORIGINS else SuggestionCard)(self, suggestion)
            self.suggestion_cards[suggestion.id] = card
            column.addWidget(card)
        if not (row.full_cards or row.record.id in view.expanded_suggestions):
            self.suggestions_toggle = QtWidgets.QToolButton()
            self.suggestions_toggle.setText(f"▸ {count} {noun}")
            self.suggestions_toggle.setAutoRaise(True)
            self.suggestions_toggle.clicked.connect(lambda: view.expand_suggestions(row.record.id))
            box.addWidget(self.suggestions_toggle)
            cards.setVisible(False)
        box.addWidget(cards)
        return section

    def flip_original(self, answer: QtWidgets.QWidget, original: QtWidgets.QWidget) -> None:
        showing = original.isVisible()
        original.setVisible(not showing)
        answer.setVisible(showing)
        self.original_toggle.setText("Show the original answer" if showing else "Show the answer without the block")

    def open_suggestion_form(self, kind: str, suggestion: SuggestionView) -> None:
        """Fork or Save from a card: the existing form, prefilled with that task's own title and description (both
        editable), not with the turn's prompt."""
        self.open_form(kind)
        self.form_suggestion = suggestion.id
        if suggestion.origin in TASK_ORIGINS:
            self.form_submit.setText({"fork": "Fork task", "save": "Save task"}[kind])
        self.form_title.setText(suggestion.title[:100])
        self.form_description.setPlainText(suggestion.description)

    @staticmethod
    def shortened(message) -> str | None:
        if not message.truncated:
            return None
        return (f"Shortened in ContextTree storage: this is not the full message ({message.original_bytes} bytes). "
                "Open Details to fetch the full text from the provider.")

    def open_form(self, kind: str) -> None:
        self.form_kind = kind
        self.form_suggestion = None
        self.form_submit.setText({"fork": "Create fork", "save": "Save for later",
                                  "checkpoint": "Mark checkpoint"}[kind])
        suggestion = first_line(self.row.record.user_messages[0].text, 60) if self.row.record.user_messages else ""
        self.form_title.setText(suggestion or "Untitled task")
        self.form_description.setPlainText("")
        self.form_description.setVisible(kind != "checkpoint")
        self.form.setVisible(True)
        self.form_title.setFocus()
        self.view.select(self.row.record.id)

    def submit_form(self) -> None:
        title = self.form_title.text().strip()
        description = self.form_description.toPlainText().strip()
        self.form.setVisible(False)
        suggestion, self.form_suggestion = self.form_suggestion, None
        if suggestion is not None:
            self.view.suggestion_requested.emit(self.form_kind, self.view.node, suggestion, title, description)
            return
        self.view.action_requested.emit(self.form_kind, self.view.node, self.row.record.id, title, description)

    def mousePressEvent(self, event) -> None:
        self.view.select(self.row.record.id)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.action_box.setVisible(selected or self.hovered)

    def enterEvent(self, event) -> None:
        self.hovered = True
        self.action_box.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self.action_box.setVisible(self.property("selected") == "true" or self.form.isVisible())
        super().leaveEvent(event)


class SuggestionCard(QtWidgets.QFrame):
    """One open suggestion under its turn: the agent's title and description (plain text, never acted on), its
    continuation context behind "More", and Fork and Save for later; Dismiss is in the overflow menu."""

    def __init__(self, turn: TurnCard, suggestion: SuggestionView):
        super().__init__()
        self.turn, self.suggestion = turn, suggestion
        self.setObjectName("suggestion")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(3)
        layout.addWidget(plain_label("Suggested by the agent", "muted"))
        title = plain_label(suggestion.title)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        layout.addWidget(plain_label(suggestion.description))
        self.more = QtWidgets.QWidget()
        more = QtWidgets.QVBoxLayout(self.more)
        more.setContentsMargins(0, 0, 0, 0)
        if suggestion.context:
            more.addWidget(plain_label(f"To pick it up later: {suggestion.context}", "muted"))
        if suggestion.why:
            more.addWidget(plain_label(f"Why separately: {suggestion.why}", "muted"))
        self.more.setVisible(False)
        layout.addWidget(self.more)
        row = QtWidgets.QHBoxLayout()
        self.fork_button = QtWidgets.QPushButton("Fork")
        self.save_button = QtWidgets.QPushButton("Save for later")
        self.fork_button.clicked.connect(lambda: turn.open_suggestion_form("fork", suggestion))
        self.save_button.clicked.connect(lambda: turn.open_suggestion_form("save", suggestion))
        row.addWidget(self.fork_button)
        row.addWidget(self.save_button)
        self.more_button = None
        if suggestion.context or suggestion.why:
            self.more_button = QtWidgets.QPushButton("More")
            self.more_button.setFlat(True)
            self.more_button.clicked.connect(self.flip_more)
            row.addWidget(self.more_button)
        row.addStretch(1)
        self.overflow = QtWidgets.QToolButton()
        self.overflow.setText("⋯")
        self.overflow.setAutoRaise(True)
        self.overflow.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(self.overflow)
        self.dismiss_action = menu.addAction("Dismiss")
        self.dismiss_action.triggered.connect(self.dismiss)
        self.overflow.setMenu(menu)
        row.addWidget(self.overflow)
        layout.addLayout(row)
        if suggestion.pending:
            layout.addWidget(plain_label("A fork from this suggestion is in progress.", "muted"))
        for widget in (self.fork_button, self.save_button, self.overflow):
            widget.setEnabled(not suggestion.pending and turn.row.can_act)

    def flip_more(self) -> None:
        self.more.setVisible(not self.more.isVisible())
        self.more_button.setText("Less" if self.more.isVisible() else "More")

    def dismiss(self) -> None:
        view = self.turn.view
        view.suggestion_requested.emit("dismiss", view.node, self.suggestion.id, "", "")


class TaskCard(QtWidgets.QFrame):
    """One open task under its turn: its place ("Task 2 of 3"), who proposed it, and the agent's title and
    description (plain text, never acted on). Fork task and Save task take this one task; Dismiss is in the overflow
    menu. Ignoring a card has no consequence."""

    def __init__(self, turn: TurnCard, suggestion: SuggestionView):
        super().__init__()
        self.turn, self.suggestion = turn, suggestion
        self.setObjectName("task")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(3)
        self.caption = plain_label(f"Task {suggestion.position} of {suggestion.count} · "
                                   f"{TASK_SOURCE.get(suggestion.origin, '')}", "muted")
        layout.addWidget(self.caption)
        title = plain_label(suggestion.title)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        if suggestion.description:
            layout.addWidget(plain_label(suggestion.description))
        row = QtWidgets.QHBoxLayout()
        self.fork_button = QtWidgets.QPushButton("Fork task")
        self.save_button = QtWidgets.QPushButton("Save task")
        self.fork_button.setToolTip("Fork the conversation at this turn for this task only, in a new node.")
        self.save_button.setToolTip("Save this task for later, at this turn. Nothing is forked now.")
        self.fork_button.clicked.connect(lambda: turn.open_suggestion_form("fork", suggestion))
        self.save_button.clicked.connect(lambda: turn.open_suggestion_form("save", suggestion))
        row.addWidget(self.fork_button)
        row.addWidget(self.save_button)
        row.addStretch(1)
        self.overflow = QtWidgets.QToolButton()
        self.overflow.setText("⋯")
        self.overflow.setAutoRaise(True)
        self.overflow.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(self.overflow)
        self.dismiss_action = menu.addAction("Dismiss")
        self.dismiss_action.triggered.connect(self.dismiss)
        self.overflow.setMenu(menu)
        row.addWidget(self.overflow)
        layout.addLayout(row)
        if suggestion.pending:
            layout.addWidget(plain_label("A fork for this task is in progress.", "muted"))
        for widget in (self.fork_button, self.save_button, self.overflow):
            widget.setEnabled(not suggestion.pending and turn.row.can_act)

    def dismiss(self) -> None:
        view = self.turn.view
        view.suggestion_requested.emit("dismiss", view.node, self.suggestion.id, "", "")


class UpdatesSection(QtWidgets.QFrame):
    """Updates the node's children published to it, grouped by child. Using one in the next prompt is the person's
    choice; publishing changed nothing in this node's own conversation."""

    def __init__(self, view: TimelineView, groups: list):
        super().__init__()
        self.setObjectName("updates")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.addWidget(plain_label("Updates from child nodes", "muted"))
        self.use_buttons: dict[str, QtWidgets.QPushButton] = {}
        for group in groups:
            title = plain_label(f"From “{group.title}”")
            font = title.font()
            font.setBold(True)
            title.setFont(font)
            layout.addWidget(title)
            for update in group.updates:
                facts = plain_label(f"{update.created[:16].replace('T', ' ')} · {DELIVERY_LABELS[update.delivery]} · "
                                    f"{CURRENCY_LABELS[update.currency]}", "muted")
                facts.setObjectName("update-facts")
                facts.setToolTip(DELIVERY_MEANINGS[update.delivery])
                layout.addWidget(facts)
                layout.addWidget(Collapsible(update.text))
                for label, target in update.sources:
                    link = QtWidgets.QLabel(f'<a href="source" style="color: #2f5f9e; text-decoration: none;">'
                                            f"{html.escape(label)}</a>")
                    link.setTextFormat(QtCore.Qt.RichText)
                    link.setWordWrap(True)
                    link.linkActivated.connect(lambda _l, t=target: view.marker_clicked.emit("source", t))
                    layout.addWidget(link)
                if update.currency == "current":
                    use = QtWidgets.QPushButton("In the next prompt" if update.in_prompt else "Use in next prompt")
                    use.setEnabled(not update.in_prompt)
                    use.setToolTip("Adds it to this node's selected context, as background labelled with its source. "
                                   "Nothing is sent until you copy and send a prompt yourself.")
                    use.clicked.connect(lambda _=False, u=update.id: view.update_requested.emit("use", u))
                    self.use_buttons[update.id] = use
                    layout.addWidget(use, 0, QtCore.Qt.AlignLeft)


class TimelineView(QtWidgets.QWidget):
    action_requested = QtCore.pyqtSignal(str, str, str, str, str)
    suggestion_requested = QtCore.pyqtSignal(str, str, str, str, str)
    update_requested = QtCore.pyqtSignal(str, str)
    details_requested = QtCore.pyqtSignal(str, str)
    marker_clicked = QtCore.pyqtSignal(str, str)
    origin_requested = QtCore.pyqtSignal(str, str)
    fetch_requested = QtCore.pyqtSignal(str, str)

    def __init__(self, allow_checkpoint: bool = False):
        super().__init__()
        self.setStyleSheet(STYLE)
        self.allow_checkpoint = allow_checkpoint
        self.node = ""
        self.model: TimelineModel | None = None
        self.cards: dict[str, TurnCard] = {}
        self.selected: str | None = None
        self.inherited_open = False
        self.expanded_suggestions: set[str] = set()
        # S2R: groups of turns with nothing to read, by their first record; which ones are open.
        self.expanded_quiet: set[str] = set()
        self.quiet_members: dict[str, str] = {}
        self.quiet_toggles: dict[str, QtWidgets.QToolButton] = {}
        self.outline_node: str | None = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        switch = QtWidgets.QHBoxLayout()
        self.cards_button = QtWidgets.QPushButton("Cards")
        self.outline_button = QtWidgets.QPushButton("Outline")
        for button in (self.cards_button, self.outline_button):
            button.setCheckable(True)
            switch.addWidget(button)
        self.cards_button.setChecked(True)
        self.cards_button.clicked.connect(lambda: self.set_mode("cards"))
        self.outline_button.clicked.connect(lambda: self.set_mode("outline"))
        switch.addStretch(1)
        layout.addLayout(switch)
        self.banner = QtWidgets.QFrame()
        self.banner.setObjectName("banner")
        banner_layout = QtWidgets.QVBoxLayout(self.banner)
        self.banner_text = plain_label("")
        banner_layout.addWidget(self.banner_text)
        self.banner.setVisible(False)
        layout.addWidget(self.banner)
        self.split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        layout.addWidget(self.split, 1)
        self.stack = QtWidgets.QStackedWidget()
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QtWidgets.QWidget()
        # A stretch below the cards keeps them at the top. An alignment on the layout would size it to its size hint
        # and squeeze wrapped text that needs more lines at the actual width.
        outer = QtWidgets.QVBoxLayout(self.container)
        outer.setContentsMargins(0, 0, 0, 0)
        holder = QtWidgets.QWidget()
        self.column = QtWidgets.QVBoxLayout(holder)
        outer.addWidget(holder)
        outer.addStretch(1)
        self.scroll.setWidget(self.container)
        self.outline = QtWidgets.QTreeWidget()
        self.outline.setHeaderHidden(True)
        self.outline.currentItemChanged.connect(self.outline_selected)
        self.stack.addWidget(self.scroll)
        self.stack.addWidget(self.outline)
        self.split.addWidget(self.stack)
        self.details = QtWidgets.QFrame()
        details = QtWidgets.QVBoxLayout(self.details)
        details.setContentsMargins(0, 4, 0, 0)
        self.details_title = plain_label("Turn Details · read-only")
        self.details_text = QtWidgets.QPlainTextEdit()
        self.details_text.setReadOnly(True)
        details.addWidget(self.details_title)
        details.addWidget(self.details_text, 1)
        row = QtWidgets.QHBoxLayout()
        self.fetch_button = QtWidgets.QPushButton("Fetch full texts and command output")
        self.origin_button = QtWidgets.QPushButton("Go to origin")
        self.close_details = QtWidgets.QPushButton("Close details")
        self.fetch_button.clicked.connect(lambda: self.fetch_requested.emit(self.node, self.details_record or ""))
        self.origin_button.clicked.connect(lambda: self.origin_requested.emit(self.node, self.details_record or ""))
        self.close_details.clicked.connect(lambda: self.details.setVisible(False))
        for button in (self.fetch_button, self.origin_button, self.close_details):
            row.addWidget(button)
        details.addLayout(row)
        self.details_record: str | None = None
        self.details.setVisible(False)
        self.split.addWidget(self.details)
        self.split.setSizes([520, 260])
        self.mode = "cards"

    # Rendering ---------------------------------------------------------------------------------
    def show_model(self, model: TimelineModel) -> None:
        if self.model is not None and self.model.fingerprint() == model.fingerprint():
            return
        if self.model is None or self.model.node != model.node:
            self.selected, self.inherited_open = None, False
            self.expanded_suggestions = set()
            self.expanded_quiet = set()
            self.details.setVisible(False)
        self.model, self.node = model, model.node
        self.banner_text.setText(model.banner or "")
        self.banner.setVisible(bool(model.banner))
        bar = self.scroll.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        position = bar.value()
        self.render_cards()
        self.render_outline()
        later([bar], lambda: bar.setValue(bar.maximum() if at_end else position))

    def clear_column(self) -> None:
        while self.column.count():
            widget = self.column.takeAt(0).widget()
            if widget is not None:
                # Deferred deletion: the widget may own the button whose click caused this re-render.
                widget.hide()
                widget.deleteLater()

    def render_cards(self) -> None:
        self.clear_column()
        self.cards = {}
        self.quiet_members, self.quiet_toggles = {}, {}
        model = self.model
        self.updates_section = None
        if model.updates:
            self.updates_section = UpdatesSection(self, model.updates)
            self.column.addWidget(self.updates_section)
        inherited = [r for r in model.rows if r.inherited]
        if model.inherited_label:
            toggle = QtWidgets.QToolButton()
            toggle.setText(("▾ " if self.inherited_open else "▸ ") + model.inherited_label)
            toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
            toggle.setAutoRaise(True)
            toggle.clicked.connect(self.flip_inherited)
            self.inherited_toggle = toggle
            self.column.addWidget(toggle)
            if self.inherited_open:
                for row in inherited:
                    self.column.addWidget(self.inherited_row(row))
        own = [r for r in model.rows if not r.inherited]
        if not own:
            self.column.addWidget(plain_label(model.empty, "muted"))
        index = 0
        while index < len(own):
            row = own[index]
            if quiet(row):
                run = [row]
                while index + len(run) < len(own) and quiet(own[index + len(run)]):
                    run.append(own[index + len(run)])
                self.column.addWidget(self.quiet_group(run))
                index += len(run)
                continue
            card = TurnCard(self, row)
            card.set_selected(row.record.id == self.selected)
            self.cards[row.record.id] = card
            self.column.addWidget(card)
            index += 1

    def quiet_group(self, run: list[Row]) -> QtWidgets.QWidget:
        """Consecutive turns with nothing to read, as one line that expands to one line per turn, each with its
        Details. Nothing is discarded."""
        key = run[0].record.id
        for row in run:
            self.quiet_members[row.record.id] = key
        widget = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(widget)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        opened = key in self.expanded_quiet
        count = len(run)
        toggle = QtWidgets.QToolButton()
        toggle.setText(("▾ " if opened else "▸ ") + f"{count} more provider activit{'y' if count == 1 else 'ies'}")
        toggle.setToolTip("Turns the provider recorded without a message from you and without an answer.")
        toggle.setAutoRaise(True)
        toggle.clicked.connect(lambda: self.flip_quiet(key))
        box.addWidget(toggle)
        self.quiet_toggles[key] = toggle
        if opened:
            for row in run:
                line = QtWidgets.QWidget()
                layout = QtWidgets.QHBoxLayout(line)
                layout.setContentsMargins(14, 0, 0, 0)
                state = STATE_LABELS.get(row.record.lifecycle, "")
                text = f"#{row.occurrence.ordinal} · {clock(row.record.started)} · Provider activity" + (
                    f" · {state}" if row.record.lifecycle != "completed" and state else "")
                layout.addWidget(plain_label(text, "muted"), 1)
                details = QtWidgets.QPushButton("Details")
                details.clicked.connect(lambda _=False, r=row.record.id: self.details_requested.emit(self.node, r))
                layout.addWidget(details)
                box.addWidget(line)
        return widget

    def flip_quiet(self, key: str) -> None:
        if key in self.expanded_quiet:
            self.expanded_quiet.discard(key)
        else:
            self.expanded_quiet.add(key)
        later([self], self.render_cards)

    def inherited_row(self, row: Row) -> QtWidgets.QWidget:
        widget = QtWidgets.QWidget()
        line = QtWidgets.QHBoxLayout(widget)
        line.setContentsMargins(14, 0, 0, 0)
        line.addWidget(plain_label(f"#{row.occurrence.ordinal}  {turn_summary(row)}", "muted"), 1)
        details = QtWidgets.QPushButton("Details")
        details.clicked.connect(lambda: self.details_requested.emit(self.node, row.record.id))
        origin = QtWidgets.QPushButton("Go to origin")
        origin.clicked.connect(lambda: self.origin_requested.emit(self.node, row.record.id))
        line.addWidget(details)
        line.addWidget(origin)
        return widget

    def flip_inherited(self) -> None:
        self.inherited_open = not self.inherited_open
        self.render_cards()

    def expand_suggestions(self, record_id: str) -> None:
        self.expanded_suggestions.add(record_id)
        later([self], self.render_cards)

    def outline_open_groups(self) -> set[str]:
        """Collapsible groups the person expanded, kept across re-renders of the same node."""
        if self.outline_node != self.model.node:
            return set()
        open_groups = set()
        for index in range(self.outline.topLevelItemCount()):
            item = self.outline.topLevelItem(index)
            if item.data(0, GROUP_ROLE) and item.isExpanded():
                open_groups.add(item.data(0, GROUP_ROLE))
        return open_groups

    def render_outline(self) -> None:
        """One line per turn. Turns up to each checkpoint collapse under it; later turns group by local date."""
        open_groups = self.outline_open_groups()
        self.outline_node = self.model.node
        self.outline.blockSignals(True)
        self.outline.clear()
        model = self.model
        inherited = [r for r in model.rows if r.inherited]
        if model.inherited_label:
            block = QtWidgets.QTreeWidgetItem([model.inherited_label])
            block.setData(0, GROUP_ROLE, "inherited")
            self.outline.addTopLevelItem(block)
            for row in inherited:
                item = QtWidgets.QTreeWidgetItem([self.outline_text(row)])
                item.setData(0, QtCore.Qt.UserRole, row.record.id)
                block.addChild(item)
            block.setExpanded("inherited" in open_groups)
        own = [r for r in model.rows if not r.inherited]
        placed: list[tuple[QtWidgets.QTreeWidgetItem, Row]] = []
        start = 0
        for index, row in enumerate(own):
            checkpoints = [marker for marker in row.markers if marker[0] == "checkpoint"]
            if not checkpoints:
                continue
            members = own[start:index + 1]
            first, last = members[0].occurrence.ordinal, members[-1].occurrence.ordinal
            span = f"turn {last}" if first == last else f"turns {first}–{last}"
            group = QtWidgets.QTreeWidgetItem([" / ".join(text for _, text, _ in checkpoints) + f" · {span}"])
            key = "checkpoint:" + checkpoints[-1][2]
            group.setData(0, GROUP_ROLE, key)
            self.outline.addTopLevelItem(group)
            placed += [(group, member) for member in members]
            group.setExpanded(key in open_groups)
            start = index + 1
        headers: dict[str, QtWidgets.QTreeWidgetItem] = {}
        for row in own[start:]:
            day = clock(row.record.started, "%a %d %b %Y") if row.record.started else "Date unknown"
            header = headers.get(day)
            if header is None:
                header = headers[day] = QtWidgets.QTreeWidgetItem([day])
                self.outline.addTopLevelItem(header)
                header.setExpanded(True)
            placed.append((header, row))
        selected_item = None
        for parent, row in placed:
            item = QtWidgets.QTreeWidgetItem([self.outline_text(row)])
            item.setData(0, QtCore.Qt.UserRole, row.record.id)
            parent.addChild(item)
            for kind, text, _target in row.markers:
                if kind != "checkpoint":
                    parent.addChild(QtWidgets.QTreeWidgetItem(["    " + text]))
            if row.record.id == self.selected:
                selected_item = item
        if selected_item is not None:
            self.outline.setCurrentItem(selected_item)
        self.outline.blockSignals(False)

    @staticmethod
    def outline_text(row: Row) -> str:
        record = row.record
        parts = [f"#{row.occurrence.ordinal}", turn_summary(row)]
        if record.lifecycle != "completed":
            parts.append(STATE_LABELS.get(record.lifecycle, record.lifecycle))
        line = facts(record)
        if line:
            parts.append(line)
        if row.suggestion_count:
            noun = "task" if row.tasks else "suggestion"
            parts.append(f"{row.suggestion_count} {noun}{'s' if row.suggestion_count != 1 else ''}")
        if row.occurrence.presence != "present":
            parts.append(row.occurrence.presence)
        return "  ·  ".join(parts)

    # Selection and presentation ----------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.cards_button.setChecked(mode == "cards")
        self.outline_button.setChecked(mode == "outline")
        self.stack.setCurrentWidget(self.scroll if mode == "cards" else self.outline)
        if self.selected:
            self.select(self.selected)

    def select(self, record_id: str) -> None:
        self.selected = record_id
        group = self.quiet_members.get(record_id)
        if group is not None and group not in self.expanded_quiet:
            self.expanded_quiet.add(group)
            later([self], self.render_cards)
        for key, card in self.cards.items():
            card.set_selected(key == record_id)
        card = self.cards.get(record_id)
        if card is not None and self.mode == "cards":
            later([self.scroll, card], lambda: self.scroll.ensureWidgetVisible(card, 0, 40))
        iterator = QtWidgets.QTreeWidgetItemIterator(self.outline)
        while iterator.value():
            item = iterator.value()
            if item.data(0, QtCore.Qt.UserRole) == record_id:
                self.outline.blockSignals(True)
                self.outline.setCurrentItem(item)
                self.outline.blockSignals(False)
                if self.mode == "outline":
                    # Keeps the selected turn visible: expands a collapsed checkpoint group that holds it.
                    self.outline.scrollToItem(item)
                break
            iterator += 1

    def outline_selected(self, item, _previous) -> None:
        if item is not None and item.data(0, QtCore.Qt.UserRole):
            self.select(item.data(0, QtCore.Qt.UserRole))

    def card(self, record_id: str) -> TurnCard | None:
        return self.cards.get(record_id)

    def show_details(self, record_id: str, text: str, *, inherited: bool) -> None:
        self.details_record = record_id
        self.details_text.setPlainText(text)
        self.origin_button.setVisible(inherited)
        self.details.setVisible(True)
        self.select(record_id)


COMMAND_NOTE = ("These are the commands the provider recorded for this turn. They are not necessarily every command "
                "the agent attempted: a command can be missing when it waited for an approval that was not given or "
                "when the sandbox could not start it, and an exit code can come from the sandbox launcher rather than "
                "from the command itself.")
NO_COMMANDS = "No commands were recorded by the provider for this turn. That does not show that none were attempted."
NO_COMMAND_ITEMS = "This provider does not record commands, so none can be shown."


def stamp(seconds: int | None) -> str:
    return datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M:%S") if seconds else "unknown"


def details_text(record, occurrence, session_id: str, *, origin_title: str | None, fetched: dict | None,
                 command_items: bool = True) -> str:
    """Read-only Turn Details. Command output and full texts appear only when fetched on demand."""
    texts = (fetched or {}).get("texts", {})
    outputs = (fetched or {}).get("outputs", {})
    ordinal = occurrence.ordinal if occurrence else record.ordinal
    presence = occurrence.presence if occurrence else record.presence
    lines = [f"Turn {ordinal} · {STATE_LABELS.get(record.lifecycle, 'Completed')} · provider presence: {presence}",
             f"Conversation {session_id} · turn anchor {record.anchor}",
             f"Started {stamp(record.started)} · completed {stamp(record.completed)}"
             + (f" · {record.duration_ms / 1000:.1f} s" if record.duration_ms is not None else ""),
             f"First seen {record.first_seen or 'unknown'} · last reconciled {record.last_reconciled or 'unknown'}"]
    if origin_title:
        lines.append(f'Inherited: this turn belongs to "{origin_title}". It is shown here by reference; '
                     "use Go to origin to open it there.")
    for index, message in enumerate(record.user_messages):
        caption = "You" if index == 0 else "You (sent while the agent was working)"
        lines += ["", f"{caption} · message anchor {message.anchor}"]
        lines += message_lines(message, texts)
    if record.agent_result:
        lines += ["", f"Agent · message anchor {record.agent_result.anchor}"]
        lines += message_lines(record.agent_result, texts)
    elif record.kind == "conversation":
        lines += ["", "Agent: no final response was recorded for this turn."]
    lines.append("")
    if not command_items:
        lines.append(NO_COMMAND_ITEMS)
    elif not record.commands:
        lines.append(NO_COMMANDS)
    else:
        lines.append(f"Commands recorded by the provider ({len(record.commands)}):")
        for number, command in enumerate(record.commands, 1):
            lines.append(f"  {number}. {command.short}")
            lines.append(f"     recorded command: {command.command}")
            exit_text = command.exit_code if command.exit_code is not None else "none recorded"
            duration = f"{command.duration_ms} ms" if command.duration_ms is not None else "duration unknown"
            lines.append(f"     folder {command.cwd or 'unknown'} · exit code {exit_text} · status {command.state} · "
                         f"started by {ORIGIN_LABELS.get(command.origin, command.origin)} · {duration}")
            if command.anchor in outputs:
                output, cut = outputs[command.anchor]
                if output is None:
                    lines.append("     output: none recorded")
                else:
                    lines.append("     output (fetched from the provider, not stored"
                                 + (", display limited to 64 KiB" if cut else "") + "):")
                    lines += ["       " + line for line in output.splitlines()[:400]]
            else:
                lines.append("     output: not fetched; use Fetch to read it from the provider.")
        lines.append(COMMAND_NOTE)
    if record.limitations:
        lines += ["", "Capture limitations:"] + [f"  - {item}" for item in record.limitations]
    words = first_line(record.user_messages[0].text, 50) if record.user_messages else turn_summary_text(record)
    lines += ["", f'Find it in the native terminal: turn {ordinal}, {clock(record.started)}, starting "{words}". '
                  "ContextTree does not scroll or type in the terminal."]
    return "\n".join(lines)


def message_lines(message, texts: dict) -> list[str]:
    if message.truncated and message.anchor in texts:
        return ["(full text fetched from the provider; ContextTree stores a shortened copy)", texts[message.anchor]]
    if message.truncated:
        return [message.text, f"[Shortened in ContextTree storage: the full message has {message.original_bytes} bytes. "
                              "Use Fetch to read it from the provider while it is available.]"]
    return [message.text]


def turn_summary_text(record) -> str:
    return turn_summary(Row(record, SimpleOccurrence(record.ordinal)))


@dataclass
class SimpleOccurrence:
    ordinal: int
    presence: str = "present"
