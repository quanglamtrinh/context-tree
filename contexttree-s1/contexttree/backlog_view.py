"""The "Saved for Later" page: saved tasks with their source boundary, staleness and actions.

It renders view models built by the workspace. Start forks the source at the saved boundary;
nothing here runs inference or sends anything to a native session.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PyQt5 import QtCore, QtWidgets

from .timeline import Collapsible, plain_label


@dataclass
class ItemView:
    id: str
    line: str
    title: str
    description: str
    origin: str
    staleness: str
    state: str
    you: list[str] = field(default_factory=list)
    agent: str | None = None
    source_note: str | None = None
    checkpoints: list[str] = field(default_factory=list)
    notice: str | None = None
    operation: str | None = None
    op_candidates: list[str] = field(default_factory=list)
    can_start: bool = False
    can_fresh: bool = False
    archived: bool = False
    start_label: str = "Start"


class BacklogPage(QtWidgets.QWidget):
    start_requested = QtCore.pyqtSignal(str)
    fresh_requested = QtCore.pyqtSignal(str)
    archive_requested = QtCore.pyqtSignal(str)
    source_requested = QtCore.pyqtSignal(str)
    back_requested = QtCore.pyqtSignal()
    operation_requested = QtCore.pyqtSignal(str, str, str)

    def __init__(self):
        super().__init__()
        self.views: dict[str, ItemView] = {}
        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QHBoxLayout()
        title = plain_label("Saved for Later")
        font = title.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 2)
        title.setFont(font)
        header.addWidget(title, 1)
        back = QtWidgets.QPushButton("Back to node")
        back.clicked.connect(self.back_requested.emit)
        header.addWidget(back)
        layout.addLayout(header)
        layout.addWidget(plain_label("Saving creates no conversation, fork, checkpoint or inference. Start forks the "
                                     "source conversation at the saved turn when you choose.", "muted"))
        self.list = QtWidgets.QListWidget()
        self.list.setMaximumHeight(170)
        self.list.currentItemChanged.connect(lambda *_: self.render_detail())
        layout.addWidget(self.list)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.detail = QtWidgets.QWidget()
        self.detail_layout = QtWidgets.QVBoxLayout(self.detail)
        self.detail_layout.setAlignment(QtCore.Qt.AlignTop)
        self.scroll.setWidget(self.detail)
        layout.addWidget(self.scroll, 1)
        actions = QtWidgets.QHBoxLayout()
        self.start_button = QtWidgets.QPushButton("Start")
        self.fresh_button = QtWidgets.QPushButton("Start fresh")
        self.archive_button = QtWidgets.QPushButton("Archive")
        self.start_button.clicked.connect(lambda: self.emit_for(self.start_requested))
        self.fresh_button.clicked.connect(lambda: self.emit_for(self.fresh_requested))
        self.archive_button.clicked.connect(lambda: self.emit_for(self.archive_requested))
        for widget in (self.start_button, self.fresh_button, self.archive_button):
            actions.addWidget(widget)
        actions.addStretch(1)
        layout.addLayout(actions)

    def selected(self) -> str | None:
        item = self.list.currentItem()
        return item.data(QtCore.Qt.UserRole) if item else None

    def emit_for(self, signal) -> None:
        if self.selected():
            signal.emit(self.selected())

    def show_items(self, views: list[ItemView], selected: str | None = None) -> None:
        keep = selected or self.selected()
        self.views = {view.id: view for view in views}
        self.list.blockSignals(True)
        self.list.clear()
        for view in views:
            item = QtWidgets.QListWidgetItem(view.line)
            item.setData(QtCore.Qt.UserRole, view.id)
            self.list.addItem(item)
            if view.id == keep:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.render_detail()

    def render_detail(self) -> None:
        while self.detail_layout.count():
            widget = self.detail_layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        view = self.views.get(self.selected() or "")
        for button in (self.start_button, self.fresh_button, self.archive_button):
            button.setEnabled(view is not None)
        if view is None:
            self.detail_layout.addWidget(plain_label("Nothing saved yet. Use Save for later on a finished turn in the "
                                                     "Timeline.", "muted"))
            return
        add = self.detail_layout.addWidget
        add(plain_label(view.title))
        if view.description:
            add(plain_label(view.description))
        add(plain_label(view.origin, "muted"))
        add(plain_label(f"State: {view.state}"))
        add(plain_label(view.staleness, "muted"))
        source = QtWidgets.QPushButton("Open source moment")
        source.clicked.connect(lambda: self.source_requested.emit(view.id))
        add(source)
        toggle = QtWidgets.QToolButton()
        toggle.setText("▸ Source turn text")
        toggle.setAutoRaise(True)
        box = QtWidgets.QWidget()
        inner = QtWidgets.QVBoxLayout(box)
        inner.setContentsMargins(14, 0, 0, 0)
        for text in view.you:
            inner.addWidget(plain_label("You", "muted"))
            inner.addWidget(Collapsible(text))
        if view.agent is not None:
            inner.addWidget(plain_label("Agent", "muted"))
            inner.addWidget(Collapsible(view.agent))
        if view.source_note:
            inner.addWidget(plain_label(view.source_note, "muted"))
        box.setVisible(False)
        toggle.clicked.connect(lambda: (box.setVisible(not box.isVisible()),
                                        toggle.setText(("▾ " if box.isVisible() else "▸ ") + "Source turn text")))
        add(toggle)
        add(box)
        add(plain_label("Linked checkpoints: " + ("; ".join(view.checkpoints) if view.checkpoints else "none"),
                        "muted"))
        if view.notice:
            add(plain_label(view.notice))
        if view.operation:
            candidates = QtWidgets.QListWidget()
            candidates.setMaximumHeight(70)
            for session in view.op_candidates:
                item = QtWidgets.QListWidgetItem(f"Conversation {session} in the fork's folder")
                item.setData(QtCore.Qt.UserRole, session)
                candidates.addItem(item)
            if view.op_candidates:
                add(candidates)
            row = QtWidgets.QWidget()
            line = QtWidgets.QHBoxLayout(row)
            for action, text in (("adopt", "Use selected as the child"), ("retry", "Retry knowingly"),
                                 ("leave", "Leave it")):
                if action == "adopt" and not view.op_candidates:
                    continue
                widget = QtWidgets.QPushButton(text)
                widget.clicked.connect(lambda _=False, a=action: self.operation_requested.emit(
                    view.operation, a, (candidates.currentItem().data(QtCore.Qt.UserRole)
                                        if candidates.currentItem() else "")))
                line.addWidget(widget)
            add(row)
        self.start_button.setText(view.start_label)
        self.start_button.setEnabled(view.can_start)
        self.fresh_button.setEnabled(view.can_fresh)
        self.archive_button.setText("Restore" if view.archived else "Archive")
