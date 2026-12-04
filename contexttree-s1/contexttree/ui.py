from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from threading import Event

from PyQt5 import QtCore, QtGui, QtWidgets

from . import codex, discovery, guidance, tasks, updates
from .backlog import (
    BacklogItem, Operation, fork_instruction, fresh_instruction, resolve_unknown, session_id, staleness, start_action,
    started_instruction, task_instruction, task_started_instruction, transition,
)
from .backlog_view import BacklogPage, ItemView
from .composer import JobLimits, JobOutcome, apply_build, apply_suggest, run_job
from .identity import (
    TerminalView, active_candidates, ambiguous, keep_new, merge_candidates, placement, terminal_identity,
)
from .ledger import Boundary, Ledger, save_ledger
from .project import (
    Artifact, Checkpoint, Field, Finding, Job, Node, Origin, Project, Ready, Source,
    TASK_STATES, VERIFICATION_STATES, new_id, node_folder, now_ms, save, sha, timestamp,
)
from .prompting import (BUILD_SCHEMA, SUGGEST_SCHEMA, build_key, build_request, check_prompt_text, suggest_key,
                        suggest_request)
from .reconcile import Reconciler
from .signals import SignalStore, TerminalEntry
from .signals_view import SHORT as SIGNAL_SHORT, SignalsPanel
from .suggestions_view import SuggestionsArea
from .tasks_view import ReadTasksDialog
from .runtime import (
    AppServer, Cancelled, ProviderError, READER_RESPONSE_LIMIT, Runtime, RuntimeFailure, STATE, WORKSPACE,
    background_checkpoint, read_workspace_text, workspace_state,
)
from .terminal import TerminalPane, X11
from .timeline import (
    Row, SuggestionView, TimelineModel, TimelineView, UpdateGroup, UpdateView, clock, details_text, first_line,
)
from .updates_view import UpdateDialog

UNAVAILABLE = ("session_unreadable", "source_missing", "source_archived", "invalid_reference")
MISMATCH_TEXT = ("Possible mismatch: the terminal may be showing a different native conversation than this node's. "
                 "ContextTree is still showing this node's own conversation and cannot tell which one the terminal "
                 "shows. Copying the prepared instruction and recording delivery are paused until you choose.")
AMBIGUOUS_TEXT = ("Several native conversations were found in this node's folder. ContextTree will not pick one by "
                  "recency. Use one for this node, or adopt one as a new node.")
STRIP_NOTE = ("Copy puts the text on the clipboard only. Paste it at the native prompt (Shift+Insert) and press Enter "
              "yourself; ContextTree never types or submits.")
REVISION_NOTES = {"assembled": "Assembled without AI from your inputs.",
                  "built": "AI-written draft. Review it before sending.",
                  "edited": "Edited by you."}
DELIVERY = {"Prepared": "not sent yet", "Delivered (user reported)": "sent (you marked it)",
            "Observed": "seen in the node's conversation"}
# Full suggestion cards appear on this many of a node's most recent turns; older turns show one line that expands.
RECENT_CARDS = 3
CAPTURE_NOTE = ("Title only; works while the agent is working. It is saved at the last finished turn, so its point in "
                "the conversation is approximate.")
# S2R: the one line under a prepared prompt that says whether task guidance is its final part, and why.
GUIDANCE_LINES = {
    "included": "Task guidance is the last part of this prompt.",
    "hook": "Task guidance will be added by the hook when you send this prompt.",
    "has_it": "This conversation already has the task guidance.",
    "left_out": "You left task guidance out of this prompt. It is added to a later prompt.",
    "checking": ("ContextTree is still checking the agent's hooks, so task guidance is not added to this prompt. It "
                 "is added to a later one."),
    "no_consent": "Task discovery is not allowed, so nothing is added.",
    "consent_changed": "The task guidance text changed and is not allowed yet, so nothing is added.",
    "off": "Task discovery is off in this node, so nothing is added.",
    "archived": "This node is archived, so nothing is added.",
    "mismatch": "The terminal may be showing another conversation, so nothing is added.",
}
NOT_IN_EFFECT = {"no_consent": "task discovery was not allowed",
                 "consent_changed": "the task guidance text had changed and was not allowed yet",
                 "off": "task discovery was off in this node", "archived": "the node was archived",
                 "mismatch": "the terminal may have shown another conversation",
                 "other_session": "the terminal showed another conversation",
                 "no_terminal": "the terminal was not known"}
NO_LIST = "This answer has no list to read tasks from."
TASK_ORIGINS = ("proposed", "read")
ANCESTORS_NOTE = "Fields of parent nodes are not added to this node's prompts. They stay on those nodes."
# CW: the Prompt Builder (Appendix B wording, refined).
OBJECTIVE_NOTE = "What this node is for. Used as context when you build a prompt."
FIELDS_NOTE = ("Fields of this prompt: only these are used, and each one with a value goes into the prompt word for "
               "word. A field left empty is an open point: Assemble leaves it out and Build prompt does not settle "
               "it. A switched-off field is never used.")
DEFAULTS_NOTE = ("Reusable text for prompts, added only when you choose. They do not set the agent's permissions, "
                 "sandbox, or approvals.")
EARLIER_NOTE = "Fields this node had before. They are not added by themselves."
OBJECTIVE_AS_REQUEST = ("The intent is empty, so Assemble and Build use the objective text as the request. This "
                        "happens only until the conversation has a turn of its own.")
PRODUCED = {"assembled": "assembled without AI", "built": "built with AI", "edited": "edited by you"}


class OperationRefused(Exception):
    """The provider (or validation before calling it) refused; the operation is known not to have happened."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


STATUS_ROLE = QtCore.Qt.UserRole + 1


class NodeRowDelegate(QtWidgets.QStyledItemDelegate):
    """A session-tree row: the node's title first, then its status in whatever space is left. The status is cut
    before the title is; a title is shortened only when it alone does not fit (the full title is the tooltip)."""

    def paint(self, painter, option, index) -> None:
        view = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(view, index)
        title, status = view.text, index.data(STATUS_ROLE) or ""
        view.text = ""
        style = view.widget.style() if view.widget else QtWidgets.QApplication.style()
        style.drawControl(QtWidgets.QStyle.CE_ItemViewItem, view, painter, view.widget)
        area = style.subElementRect(QtWidgets.QStyle.SE_ItemViewItemText, view, view.widget)
        metrics = view.fontMetrics
        selected = bool(view.state & QtWidgets.QStyle.State_Selected)
        flags = int(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
        painter.save()
        painter.setPen(view.palette.color(QtGui.QPalette.HighlightedText if selected else QtGui.QPalette.Text))
        shown = metrics.elidedText(title, QtCore.Qt.ElideRight, area.width())
        painter.drawText(area, flags, shown)
        used = metrics.horizontalAdvance(shown)
        if shown == title and status and used < area.width():
            rest = QtCore.QRect(area.left() + used, area.top(), area.width() - used, area.height())
            if not selected:
                painter.setPen(QtGui.QColor("#5b6472"))
            painter.drawText(rest, flags, metrics.elidedText(f"  ·  {status}", QtCore.Qt.ElideRight, rest.width()))
        painter.restore()


def saved_layout(state: Path) -> list[int] | None:
    """The pane widths the user last chose (session tree, panel, terminal), if they are usable."""
    try:
        panes = json.loads((state / "layout.json").read_text(encoding="utf-8"))["panes"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if isinstance(panes, list) and len(panes) == 3 and all(isinstance(p, int) and 0 <= p < 10000 for p in panes):
        return panes
    return None


def plain(error: BaseException) -> str:
    """Provider errors in plain terms; never a provider method name."""
    if isinstance(error, (ProviderError, TimeoutError)):
        return codex.explain(error)[1]
    return codex.scrub(str(error))


def label(text: str, *, wrap: bool = True) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(wrap)
    return widget


def editor(placeholder: str, height: int | None = None) -> QtWidgets.QPlainTextEdit:
    widget = QtWidgets.QPlainTextEdit()
    widget.setPlaceholderText(placeholder)
    if height:
        widget.setMaximumHeight(height)
    return widget


def section(text: str) -> QtWidgets.QLabel:
    widget = label(text)
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)
    return widget


def muted_label(text: str) -> QtWidgets.QLabel:
    widget = label(text)
    widget.setStyleSheet("color: #5b6472;")
    return widget


def button(text: str, function) -> QtWidgets.QPushButton:
    widget = QtWidgets.QPushButton(text)
    widget.clicked.connect(function)
    return widget


def strip_row(*widgets) -> QtWidgets.QHBoxLayout:
    row = QtWidgets.QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    return row


def selected_payload(widget: QtWidgets.QListWidget):
    item = widget.currentItem()
    return item.data(QtCore.Qt.UserRole) if item else None


def add_item(widget: QtWidgets.QListWidget, title: str, data):
    item = QtWidgets.QListWidgetItem(title)
    item.setData(QtCore.Qt.UserRole, data)
    widget.addItem(item)


def provenance(field: Field) -> str:
    """Where a field came from, shown sparingly (as a tooltip)."""
    if field.origin in ("default", "earlier"):
        return {"default": "Added from the project defaults.", "earlier": "Added from this node's earlier fields."}[
            field.origin]
    if field.origin != "suggestion":
        return ""
    return {"example": "Added from a suggestion, with its example as the value.",
            "proposed": "Added from a suggestion, with the value the model proposed.",
            "from_input": "Added from a suggestion; the value is quoted from your own input.",
            "user": "Added from a suggestion; the value is yours."}.get(
        field.basis or "", "Added from a suggestion without a value: an open point, not settled in the prompt.")


class FieldTable(QtWidgets.QWidget):
    changed = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Use", "Field", "Value"))
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setMaximumHeight(155)
        self.table.itemChanged.connect(lambda _: self.changed.emit())
        layout.addWidget(self.table)
        layout.addLayout(strip_row(button("Add", lambda: self.add(Field("", origin="user"))),
                                   button("Remove", self.remove), button("Up", lambda: self.move(-1)),
                                   button("Down", lambda: self.move(1))))

    def add(self, field: Field, notify: bool = True) -> None:
        self.table.blockSignals(True)
        row = self.table.rowCount()
        self.table.insertRow(row)
        enabled = QtWidgets.QTableWidgetItem()
        enabled.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsSelectable)
        enabled.setCheckState(QtCore.Qt.Checked if field.enabled else QtCore.Qt.Unchecked)
        enabled.setData(QtCore.Qt.UserRole, {"origin": field.origin, "basis": field.basis, "source": field.source,
                                             "value": field.value})
        value = QtWidgets.QTableWidgetItem(field.value)
        value.setToolTip(provenance(field))
        for column, item in enumerate((enabled, QtWidgets.QTableWidgetItem(field.name), value)):
            self.table.setItem(row, column, item)
        self.table.blockSignals(False)
        if notify:
            self.table.setCurrentCell(row, 1)
            self.table.editItem(self.table.item(row, 1))
            self.changed.emit()

    def remove(self) -> None:
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
            self.changed.emit()

    def move(self, delta: int) -> None:
        index = self.table.currentRow()
        other = index + delta
        if index < 0 or not 0 <= other < self.table.rowCount():
            return
        items = self.read()
        items[index], items[other] = items[other], items[index]
        self.populate(items)
        self.table.setCurrentCell(other, 1)
        self.changed.emit()

    def read(self) -> list[Field]:
        rows = []
        for i in range(self.table.rowCount()):
            meta = self.table.item(i, 0).data(QtCore.Qt.UserRole) or {"origin": "user"}
            value = self.table.item(i, 2).text()
            basis, source = meta.get("basis"), meta.get("source")
            if meta.get("origin") == "suggestion" and value != meta.get("value"):
                # A value the user changed is theirs now.
                basis, source = ("user" if value.strip() else None), None
            rows.append(Field(self.table.item(i, 1).text(), value,
                              self.table.item(i, 0).checkState() == QtCore.Qt.Checked, meta.get("origin"), basis,
                              source))
        return rows

    def populate(self, fields: list[Field]) -> None:
        self.table.setRowCount(0)
        for entry in fields:
            self.add(entry, notify=False)


class Workspace(QtWidgets.QMainWindow):
    result = QtCore.pyqtSignal(object, object, object)

    def __init__(self, runtime: Runtime, project: Project, ledger: Ledger | None = None):
        super().__init__()
        self.runtime, self.project = runtime, project
        self.hosted = runtime.description.kind == "hosted"
        self.ledger = ledger or Ledger()
        self.current_id: str | None = None
        self.turns: dict[str, list[Source]] = {}
        self.observed_at: dict[str, str] = {}
        self.unavailable: dict[str, str] = {}
        self.opening: set[str] = set()
        self.terminals: dict[str, TerminalPane] = {}
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ct-lab")
        self.reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ct-reconcile")
        self.reconciler = Reconciler(self.build_target, lambda targets: codex.run_round(self.runtime, targets),
                                     self.apply_round, self.target_current,
                                     lambda work, done: self.submit(work, done, self.reader), self.round_failed)
        self.result.connect(self.deliver_result)
        self.job_cancel: Event | None = None
        self.composer_pending: tuple[str, str] | None = None
        self.last_outcome: dict[str, JobOutcome] = {}
        self.preview_dirty = False
        self.preview_loading = False
        self.preview_shown: tuple[str, int | None] | None = None
        self.closing = False
        self.loading = False
        # S2: signals. The store keeps the inbox, the processed log and the terminals ContextTree opened. Each live
        # terminal has an identity; ``views`` holds what its latest signal named, and whether history confirmed it.
        self.signals = SignalStore(STATE / "signals")
        self.signal_state = "unknown"
        self.signal_installed = self.installed_state()
        self.status_checking = False
        self.terminal_ids: dict[str, str] = {}
        self.views: dict[str, TerminalView] = {}
        self.policy_serial = 0
        self.policy_written: dict[str, str] = {}
        self.signals_panel: SignalsPanel | None = None
        # S2R: what the Prompt tab and the ready strip last showed about task guidance, per node: (revision,
        # included). Copy refuses when what it would copy differs from what was shown.
        self.guidance_shown: dict[str, tuple[str | None, bool]] = {}
        self.strip_shown: tuple[str, str, bool] | None = None
        self.read_dialog = None
        self.x11 = X11()
        description = runtime.description
        self.setWindowTitle(f"ContextTree | Native {description.provider} workspace")
        self.resize(1470, 920)
        self.setMinimumSize(1000, 650)

        center = QtWidgets.QWidget()
        self.setCentralWidget(center)
        outer = QtWidgets.QVBoxLayout(center)
        self.title = label("")
        font = self.title.font()
        font.setPointSize(15)
        font.setBold(True)
        self.title.setFont(font)
        outer.addWidget(self.title)
        self.runtime_line = label(description.summary)
        self.runtime_note = muted_label(description.quality_note)
        outer.addWidget(self.runtime_line)
        outer.addWidget(self.runtime_note)
        split = QtWidgets.QSplitter()
        outer.addWidget(split, 1)
        split.addWidget(self.make_navigation())
        self.center = QtWidgets.QStackedWidget()
        split.addWidget(self.center)
        self.node_panel = QtWidgets.QWidget()
        panel = QtWidgets.QVBoxLayout(self.node_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.addWidget(self.make_identity_panel())
        panel.addWidget(self.make_operation_notice())
        panel.addWidget(self.make_ready_strip())
        panel.addWidget(self.make_quick_capture())
        self.tabs = QtWidgets.QTabWidget()
        panel.addWidget(self.tabs, 1)
        self.center.addWidget(self.node_panel)
        self.backlog_page = BacklogPage()
        self.center.addWidget(self.backlog_page)
        self.backlog_page.start_requested.connect(self.backlog_start)
        self.backlog_page.fresh_requested.connect(self.backlog_fresh)
        self.backlog_page.archive_requested.connect(self.backlog_archive)
        self.backlog_page.source_requested.connect(self.open_source_moment)
        self.backlog_page.back_requested.connect(lambda: self.center.setCurrentWidget(self.node_panel))
        self.backlog_page.operation_requested.connect(self.backlog_operation)
        self.workspace_now: dict | None = None
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(QtCore.Qt.ElideRight)
        self.more_tabs = QtWidgets.QTabWidget()
        self.make_timeline()
        self.make_prompt()
        self.make_sources()
        self.make_checkpoints()
        self.make_artifacts()
        self.make_progress()
        self.make_jobs()
        self.tabs.addTab(self.more_tabs, "More")
        self.tabs.setTabToolTip(self.tabs.count() - 1, "Sources and Activity")
        split.addWidget(self.make_terminal())
        split.setSizes(saved_layout(STATE) or [245, 475, 750])
        split.setStretchFactor(2, 1)
        self.split = split
        self.layout_timer = QtCore.QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.setInterval(600)
        self.layout_timer.timeout.connect(self.save_layout)
        split.splitterMoved.connect(lambda *_: self.layout_timer.start())
        self.statusBar().showMessage("Hosted runtime ready." if self.hosted else "Local runtime ready.")
        self.register_lineage()
        self.interrupted_jobs()
        for node in self.project.nodes.values():
            self.turns[node.id] = self.legacy_sources(node)
        self.rebuild_tree()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(3500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.signal_timer = QtCore.QTimer(self)
        self.signal_timer.setInterval(600)
        self.signal_timer.timeout.connect(self.ingest_signals)
        self.signal_timer.start()
        if project.selected in project.nodes:
            self.choose(project.selected)
        else:
            self.refresh_title()
        self.reconciler.signal([n.id for n in self.project.nodes.values() if n.session and not n.archived], "start")
        for op in self.project.operations:
            if op.state == "pending":
                self.reconcile_operation(op, select=False)
        # Signals written while ContextTree was closed are processed now; then the agent is asked for the status.
        self.ingest_signals()
        self.check_signal_status()

    @property
    def inflight(self) -> set[str]:
        """Nodes whose history read is queued or running."""
        return self.reconciler.inflight

    def active(self) -> Node | None:
        return self.project.nodes.get(self.current_id)

    def notify(self, text: str) -> None:
        self.statusBar().showMessage(codex.scrub(text), 12000)

    def persist(self) -> None:
        try:
            save(STATE / "project.json", self.project)
        except OSError as error:
            self.notify(f"Not saved: {error}")
            print(f"ContextTree state could not be saved: {error}", flush=True)

    def persist_ledger(self) -> None:
        try:
            save_ledger(STATE / "ledger.json", self.ledger)
        except OSError as error:
            self.notify(f"Observation ledger not saved: {error}")
            print(f"ContextTree ledger could not be saved: {error}", flush=True)

    def submit(self, worker, callback, executor: ThreadPoolExecutor | None = None) -> None:
        future = (executor or self.executor).submit(worker)

        def finish(done):
            if done.cancelled():
                return
            error = done.exception()
            if not self.closing:
                self.result.emit(callback, done.result() if error is None else None, error)

        future.add_done_callback(finish)

    def deliver_result(self, callback, value, error) -> None:
        if not self.closing:
            callback(value, error)

    # Observation ledger and reconciliation ---------------------------------------------------
    def register_lineage(self) -> None:
        """Record, once, how each forked node's session inherits from its source (the provider's basis)."""
        changed = False
        for node in self.project.nodes.values():
            boundary = node.origin.boundary
            if node.origin.kind != "fork" or not node.session or not boundary:
                continue
            if node.origin.basis is None:
                node.origin.basis = codex.LINEAGE_BASIS
                changed = True
            try:
                self.ledger.set_lineage(node.session.key, boundary["session"], boundary["anchor"],
                                        node.origin.basis)
            except ValueError as error:
                print(f"Lineage not recorded for {node.title}: {error}", flush=True)
        if changed:
            self.persist()

    def legacy_sources(self, node: Node) -> list[Source]:
        """Completed messages of the bound conversation, as the Sources tab and receipts used them."""
        if not node.session:
            return []
        return [Source(node.thread, turn, item, role, text)
                for turn, item, role, text in self.ledger.completed_messages(node.session.key)]

    def live(self, node_id: str) -> bool:
        pane = self.terminals.get(node_id)
        return bool(pane and pane.running())

    def session_live(self, session_id: str) -> bool:
        node = self.project.node_for_session(session_id)
        return bool(node and self.live(node.id))

    def build_target(self, node_id: str, seq: int):
        node = self.project.nodes.get(node_id)
        if node is None or node.archived:
            return None
        live = self.live(node.id)
        if not node.session and not live and not (WORKSPACE / ".sessions" / node.id).is_dir():
            return None
        parent = None
        history = self.ledger.history(node.session.key) if node.session else None
        if history and history.lineage and history.lineage.inherited is None:
            parent_history = self.ledger.history(history.lineage.parent)
            if parent_history is None or parent_history.read_state != "complete":
                parent = history.lineage.parent.split(":", 2)[2]
        excluded = frozenset(n.thread for n in self.project.nodes.values() if n.thread)
        # Sessions that this node's terminals reported but history has not confirmed yet.
        confirm = tuple(sorted({view.session for _, view in self.node_views(node)
                                if view.session and not view.confirmed and view.session != node.thread}))[:4]
        return codex.Target(node.id, seq, node.thread, node.cwd, live, live or node.session is None, excluded, parent,
                            confirm)

    def target_current(self, target) -> bool:
        node = self.project.nodes.get(target.node)
        return bool(node and not node.archived and node.thread == target.session and node.cwd == target.cwd)

    def round_failed(self, target, error):
        code, detail = codex.explain(error)
        read = codex.HistoryRead(codex.ref(target.session), False, [], code, detail) if target.session else None
        return codex.RoundResult(target, read, problem=code, detail=detail)

    def apply_round(self, result) -> None:
        target = result.target
        node = self.project.nodes.get(target.node)
        if node is None:
            return
        now = timestamp()
        project_changed = ledger_changed = False
        for extra in result.extra:
            ledger_changed |= self.ledger.apply(extra, owner_live=self.session_live(extra.session.id), now=now).changed
        bound_from_signal = self.apply_confirmations(node, result)
        project_changed |= bound_from_signal
        if result.bind and node.session is None and self.project.node_for_session(result.bind) is None:
            self.project.bind(node, result.bind)
            project_changed = True
        if result.candidates is not None:
            bound = {n.thread for n in self.project.nodes.values() if n.thread and n.id != node.id}
            project_changed |= merge_candidates(node, result.candidates, now, bound)
        read = result.read
        if read is not None and node.session and read.session.id == node.thread:
            ledger_changed |= self.ledger.apply(read, owner_live=target.live, now=now).changed
            if read.complete:
                self.observed_at[node.id] = now
                self.unavailable.pop(node.id, None)
                draft = (node.intent, len(node.prompt_fields))
                if self.project.observe_receipts(node, self.ledger):
                    project_changed = True
                    if (node.intent, len(node.prompt_fields)) != draft:
                        self.reload_draft(node)
                project_changed |= updates.note_sent(self.project, node)
            elif read.problem in UNAVAILABLE:
                self.unavailable[node.id] = read.detail or "The conversation could not be read."
        elif result.problem in UNAVAILABLE and node.session:
            self.unavailable[node.id] = result.detail or "The conversation could not be read."
        if node.session and read is not None and read.complete:
            project_changed |= self.compactions_from_history(node)
            project_changed |= self.observe_turns(node)
            project_changed |= self.evaluate_discovery(node)
        previous = self.turns.get(node.id)
        self.turns[node.id] = self.legacy_sources(node)
        if project_changed:
            self.persist()
        if ledger_changed:
            self.persist_ledger()
        if bound_from_signal:
            self.reconciler.signal([node.id], "hook")
        self.write_policies()
        if project_changed or ledger_changed or previous != self.turns[node.id]:
            if self.active() is not None:
                self.refresh_observation()
        elif self.current_id == node.id:
            self.refresh_native()
            if result.confirmed or result.unconfirmed:
                self.refresh_identity()

    def compactions_from_history(self, node: Node) -> bool:
        """Compaction turns in the node's own persisted history are evidence too (next to a signal saying so)."""
        changed = False
        for occurrence, record in self.ledger.timeline(node.session.key):
            if occurrence.inherited or record.kind != "compaction":
                continue
            at = record.started_ms or (record.started or 0) * 1000
            if at:
                changed |= discovery.mark_compaction(self.project, node.session.key, at, "history")
        return changed

    def observe_turns(self, node: Node) -> bool:
        """Per own conversation turn of the node. A turn that has no recorded state when ContextTree first observes it
        (no signal came, or none came yet) gets the node's state at this moment, provisionally: a signal for the same
        turn still replaces it during the grace period. Turns that began before this state knew task guidance get
        nothing. A turn whose persisted user message holds the guidance verbatim is evidence of its delivery."""
        key, changed = node.session.key, False
        known = {a.turn for a in self.project.applied if a.session == key}
        for occurrence, record in self.ledger.timeline(key):
            if occurrence.inherited or record.kind != "conversation" or record.session != key:
                continue
            started = record.started_ms or (record.started * 1000 if record.started else None)
            if record.anchor not in known and started is not None and started >= self.project.guidance_since:
                effect, reason = discovery.in_effect(self.project, node, blocked=self.mismatch(node))
                changed |= discovery.record_observed(self.project, key, record.anchor, effect=effect, reason=reason,
                                                     node=node.id, at=started)
                if node.guidance_copied is not None and started >= node.guidance_copied:
                    # The next prompt after a copied prompt was submitted: the hook's hold ends.
                    node.guidance_copied = None
                    changed = True
            version = next((v for v in (guidance.found_in(m.text) for m in record.user_messages) if v), None)
            if version:
                changed |= discovery.note_prompt_delivery(self.project, key, record.anchor, version)
        return changed

    def evaluate_discovery(self, node: Node) -> bool:
        """Create the task cards of this node's own finished turns, once each, from the persisted final answer and
        only where the turn's recorded state (final, not provisional) says task discovery was in effect."""
        key, changed = node.session.key, False
        for applied in self.project.applied:
            if applied.session != key or applied.evaluated is not None or applied.provisional:
                continue
            record = self.ledger.record_at(key, applied.turn)
            if record is None or record.lifecycle in ("open", "unknown") or not self.ledger.verified(key, applied.turn):
                continue
            occurrence = self.ledger.occurrence(key, applied.turn)
            inherited = bool(occurrence and occurrence.inherited) or record.session != key
            discovery.evaluate(self.project, applied, record, inherited, timestamp())
            changed = True
        return changed

    def refresh_observation(self) -> None:
        """Refresh the views of the selected node that read the ledger."""
        node = self.active()
        if not node:
            return
        self.refresh_source_items()
        self.refresh_prompt()
        self.refresh_native()
        self.refresh_timeline()
        self.refresh_identity()
        self.refresh_strip()
        self.refresh_operation_notice()

    # Timeline -----------------------------------------------------------------------------------
    def make_timeline(self) -> None:
        self.timeline = TimelineView(allow_checkpoint=True)
        self.tabs.addTab(self.timeline, "Timeline")
        self.timeline.action_requested.connect(self.timeline_action)
        self.timeline.suggestion_requested.connect(self.suggestion_action)
        self.timeline.update_requested.connect(self.update_action)
        self.timeline.details_requested.connect(lambda node, record: self.show_turn_details(node, record))
        self.timeline.fetch_requested.connect(self.fetch_turn_details)
        self.timeline.origin_requested.connect(self.go_to_origin)
        self.timeline.marker_clicked.connect(self.marker_clicked)

    def select_tab(self, title: str) -> None:
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == title:
                self.tabs.setCurrentIndex(index)
                return
        for index in range(self.more_tabs.count()):
            if self.more_tabs.tabText(index) == title:
                self.tabs.setCurrentWidget(self.more_tabs)
                self.more_tabs.setCurrentIndex(index)
                return

    def save_layout(self) -> None:
        try:
            (STATE / "layout.json").write_text(json.dumps({"panes": self.split.sizes()}), encoding="utf-8")
        except OSError as error:
            print(f"The window layout could not be saved: {error}", flush=True)

    def markers_for(self, session_key: str) -> dict[str, list[tuple[str, str, str]]]:
        markers: dict[str, list[tuple[str, str, str]]] = {}
        for child in self.project.nodes.values():
            boundary = child.origin.boundary
            if boundary and boundary.get("session") == session_key and child.origin.kind in ("fork", "fresh_child"):
                text = (f"Forked here → {child.title}" if child.origin.kind == "fork"
                        else f"Fresh child started from here → {child.title}")
                markers.setdefault(boundary["anchor"], []).append(("node", text, child.id))
        for item in self.project.backlog:
            if item.source_session != session_key:
                continue
            state = item.state.replace("_", " ")
            text = (f"Saved here → {item.title} ({state})" if item.boundary.get("precision") == "exact"
                    else f"Captured near here (approximate) → {item.title} ({state})")
            markers.setdefault(item.boundary["anchor"], []).append(("saved", text, item.id))
        session_id = session_key.split(":", 2)[2]
        for update in self.project.updates:
            child = self.project.nodes.get(update.child)
            if child is not None and child.session and child.session.key == session_key and update.marker_anchor:
                note = " (superseded)" if update.superseded_by else ""
                markers.setdefault(update.marker_anchor, []).append(
                    ("update", f"Update for the parent → {first_line(update.text, 60)}{note}", update.id))
        for node in self.project.nodes.values():
            for checkpoint in node.checkpoints:
                if checkpoint.source.thread == session_id:
                    markers.setdefault(checkpoint.source.turn, []).append(
                        ("checkpoint", f"Checkpoint · {checkpoint.title}", f"{node.id}:{checkpoint.id}"))
        return markers

    def availability_banner(self, node: Node) -> str | None:
        if node.archived:
            return "Archived locally. Native history is retained; the Timeline shows captured records."
        history = self.ledger.history(node.session.key) if node.session else None
        last = f" Last complete read: {history.last_complete}." if history and history.last_complete else ""
        if node.id in self.unavailable:
            return f"Unavailable: {self.unavailable[node.id]} Showing captured records.{last}"
        if history is None or history.read_state == "never":
            return "Reading this conversation's saved history…" if node.id in self.inflight else None
        if history.read_state != "complete":
            reason = history.detail or "the read did not finish."
            return f"History could not be fully read: {reason} Showing captured records.{last}"
        return None

    def timeline_model(self, node: Node) -> TimelineModel:
        groups, can_update = self.update_groups(node), node.parent is not None and not node.archived
        if node.session is None:
            return TimelineModel(node.id, self.availability_banner(node), empty=(
                "No conversation yet. Open the terminal and send a first message; the Timeline fills in "
                "from the provider's saved history."), updates=groups, can_update_parent=can_update)
        key = node.session.key
        history = self.ledger.history(key)
        complete = bool(history and history.read_state == "complete")
        markers = self.markers_for(key)
        origin = None
        if history and history.lineage:
            origin = self.project.node_for_session(history.lineage.parent.split(":", 2)[2])
        rows = []
        own = [occ.anchor for occ, _ in self.ledger.timeline(key) if not occ.inherited]
        recent = set(own[-RECENT_CARDS:])
        pending = {o.suggestion for o in self.project.operations if o.state == "pending" and o.suggestion}
        for occurrence, record in self.ledger.timeline(key):
            can_act = (complete and not node.archived and not occurrence.inherited and occurrence.presence == "present"
                       and record.kind == "conversation" and record.closed)
            suggestions, count, body, is_task = [], 0, None, False
            made = []
            if not occurrence.inherited:
                made = discovery.for_record(self.project, record.id)
                count = len(made)
                is_task = any(s.origin in TASK_ORIGINS for s in made)
                suggestions = [SuggestionView(s.id, s.title, s.description, s.why, s.context, s.id in pending,
                                              s.origin, s.position, count)
                               for s in made if s.state == "open"]
                body = discovery.answer_body(self.project, record)
            can_read = can_act and record.agent_result is not None and (
                not made or discovery.replaceable(self.project, made))
            note = None
            if not occurrence.inherited and not made:
                applied = next((a for a in self.project.applied if a.session == key and a.turn == record.anchor), None)
                if applied is not None and applied.detail == tasks.DIFFERENT_SECTIONS:
                    note = "No task cards: " + tasks.DIFFERENT_SECTIONS[0].lower() + tasks.DIFFERENT_SECTIONS[1:]
            rows.append(Row(record, occurrence, occurrence.inherited,
                            origin.title if occurrence.inherited and origin else None,
                            origin.id if occurrence.inherited and origin else None,
                            [] if occurrence.inherited else markers.get(occurrence.anchor, []), can_act,
                            suggestions, count, occurrence.anchor in recent, body, can_read, is_task, note))
        inherited = sum(1 for row in rows if row.inherited)
        label = None
        if inherited:
            name = f"“{origin.title}”" if origin else "the source conversation"
            span = "turn 1" if inherited == 1 else f"turns 1–{inherited}"
            label = f"Inherited from {name} · {span}"
        return TimelineModel(node.id, self.availability_banner(node), label, rows,
                             "No turns recorded yet. New turns appear here after the provider saves them.",
                             groups, can_update)

    # Updates from child nodes (S2 priority 2) ---------------------------------------------------------------
    def update_groups(self, node: Node) -> list[UpdateGroup]:
        groups = []
        messages = []
        if node.session:
            for occurrence, record in self.ledger.timeline(node.session.key):
                if not occurrence.inherited:
                    messages += [(m.text, m.started_ms or record.started_ms) for m in record.user_messages]
        for child, rows in updates.for_parent(self.project, node):
            views = []
            for update in rows:
                sources = []
                for reference in update.references:
                    sources.append((f"{reference['label']} in “{child.title}”",
                                    f"{reference['kind']}:{child.id}:{reference['id']}"))
                views.append(UpdateView(update.id, update.text, update.created, updates.status(update), sources,
                                        update.id in node.update_context, updates.delivery(update, node, messages),
                                        updates.currency(update)))
            groups.append(UpdateGroup(child.id, child.title, views))
        return groups

    def update_choices(self, node: Node, turn_id: str | None) -> list:
        """What an update can refer to: this node's own finished turns, its checkpoints and its artifacts."""
        earlier = updates.previous(self.project, node)
        choices = []
        if node.session:
            for occurrence, record in self.ledger.timeline(node.session.key):
                if occurrence.inherited or record.kind != "conversation" or not record.closed:
                    continue
                label = f"Turn {occurrence.ordinal}: {first_line(record.user_messages[0].text if record.user_messages else '', 60)}"
                new = earlier is None or record.first_seen > earlier.created
                choices.append((updates.Reference("turn", record.id, label), record.id == turn_id, new))
        choices += [(updates.Reference("checkpoint", cp.id, f"Checkpoint: {cp.title}"), False, False)
                    for cp in node.checkpoints]
        choices += [(updates.Reference("artifact", a.id, f"Artifact: {a.title}"), False, False)
                    for a in node.artifacts]
        return choices

    def open_update_dialog(self, node: Node | None = None, record_id: str | None = None) -> None:
        node = node or self.active()
        if node is None or node.parent is None or node.archived:
            self.notify("Only an active node with a parent can update it.")
            return
        parent = self.project.nodes[node.parent]
        dialog = UpdateDialog(self, parent.title, self.update_choices(node, record_id),
                              [(u.id, f"{u.created[:16].replace('T', ' ')} · {first_line(u.text, 50)}")
                               for u in updates.replaceable(self.project, node)])
        self.update_dialog = dialog
        if dialog.exec_():
            self.publish_update(node, dialog.text.toPlainText(), dialog.chosen(), dialog.replaced())
        self.update_dialog = None

    def publish_update(self, node: Node, text: str, references: list, replaces: str | None):
        last = self.last_closed_turn(node) if node.session else None
        try:
            update = updates.publish(self.project, node, text, references, replaces=replaces,
                                     marker_anchor=last.anchor if last is not None else None, now=timestamp())
        except ValueError as error:
            self.notify(f"Not published: {error}")
            return None
        self.persist()
        self.refresh_timeline()
        parent = self.project.nodes[node.parent]
        self.notify(f"Published to “{parent.title}”. Nothing was sent to its agent; it appears in its Timeline, where "
                    "you can choose to use it in the next prompt.")
        return update

    def update_action(self, action: str, update_id: str) -> None:
        node = self.active()
        update = next((u for u in self.project.updates if u.id == update_id), None)
        if node is None or update is None or action != "use":
            return
        if updates.use_in_prompt(self.project, node, update):
            self.persist()
            self.refresh_prompt()
            self.refresh_timeline()
            self.notify("Added to this node's selected context for the next prompt, as background. Nothing was sent.")

    def refresh_timeline(self) -> None:
        node = self.active()
        if node:
            self.timeline.show_model(self.timeline_model(node))

    def show_turn_details(self, node_id: str, record_id: str, fetched: dict | None = None) -> None:
        node, record = self.project.nodes.get(node_id), self.ledger.records.get(record_id)
        if not node or not node.session or not record:
            return
        occurrence = self.ledger.occurrence(node.session.key, record.anchor)
        origin = None
        if occurrence and occurrence.inherited:
            owner = self.project.node_for_session(record.session.split(":", 2)[2])
            origin = owner.title if owner else "the source conversation"
        self.timeline.show_details(record_id, details_text(
            record, occurrence, node.thread, origin_title=origin, fetched=fetched,
            command_items=codex.CAPABILITIES["command_items"]) + self.discovery_details(record), inherited=bool(origin))

    def discovery_details(self, record) -> str:
        """What task discovery did for this turn (shown in Turn Details, never on the card): whether it was in effect,
        whether and by which path the task guidance was delivered, and what became of the answer's tasks."""
        applied = next((a for a in self.project.applied if a.session == record.session and a.turn == record.anchor),
                       None)
        made = [s for s in self.project.task_suggestions if s.record == record.id]
        read = [s for s in made if s.origin == "read"]
        lines = []
        if applied is None:
            lines.append("Task discovery: nothing was recorded for this prompt. It began before this state knew task "
                         "guidance, or it is not a prompt of this node's own conversation.")
        elif applied.version == discovery.BLOCK_VERSION or applied.in_effect is None:
            lines += self.block_details(applied, made)
        else:
            lines += self.guidance_details(applied, made)
        if read:
            when = read[0].created[:16].replace("T", " ")
            lines.append(f"Tasks were read from this answer at your request on {when} UTC: {len(read)} task "
                         f"card{'s' if len(read) != 1 else ''}.")
        return "\n\n" + "\n".join(lines)

    @staticmethod
    def guidance_details(applied, made) -> list[str]:
        if applied.effect:
            effect = f"Task discovery: in effect for this prompt (task guidance {applied.version})"
        else:
            effect = "Task discovery: not in effect for this prompt: " + NOT_IN_EFFECT.get(applied.reason or "",
                                                                                         "unknown reason")
        if applied.source == "observed":
            effect += (". No signal came from the hook, so this is the node's state when ContextTree first observed "
                       "the turn" + (" (still provisional)." if applied.provisional else "."))
        else:
            effect += ", as the hook reported when the prompt was submitted."
        if applied.hook_delivered and applied.prompt_delivered:
            delivery = ("Task guidance: delivered twice with this prompt, inside your prompt and again by the hook. "
                        "This should not happen; the agent received it both ways.")
        elif applied.hook_delivered:
            delivery = "Task guidance: added by the hook, as a separate message after your prompt."
        elif applied.prompt_delivered:
            delivery = "Task guidance: delivered as the final part of your prompt (found word for word in it)."
        else:
            delivery = "Task guidance: not delivered with this prompt."
        count = sum(1 for s in made if s.origin == "proposed")
        outcome = {
            "valid": f"{count} task card{'s' if count != 1 else ''} from the answer's task section.",
            "not_applied": "No automatic task cards: task discovery was not in effect for this prompt.",
            "already": "No automatic task cards: tasks were already read from this answer.",
            "not_completed": "No automatic task cards: the turn did not complete.",
            "none": f"No automatic task cards: {(applied.detail or '').rstrip('.').lower() or 'no task section'}.",
            "inherited": None}
        lines = [effect, delivery]
        if applied.evaluated in outcome:
            if outcome[applied.evaluated]:
                lines.append(outcome[applied.evaluated])
        elif applied.evaluated is not None:
            lines.append(f"The task section could not be used, so no task cards were created: {applied.detail}")
        return lines

    @staticmethod
    def block_details(applied, made) -> list[str]:
        """A turn recorded with the S2 instruction keeps its S2 wording."""
        added = {"full": "the full discovery instruction was added", "reminder": "the one-line reminder was added",
                 "none": "nothing was added"}[applied.added]
        why = f" ({NOT_IN_EFFECT[applied.reason]})" if applied.reason in NOT_IN_EFFECT else ""
        lines = [f"Task discovery: {added}{why}" + (f", instruction {applied.version}." if applied.version else ".")]
        outcome = {"valid": f"{len(made)} suggestion{'s' if len(made) != 1 else ''} from the end of the answer.",
                   "none": "No suggestion block.", "not_applied": None, "inherited": None,
                   "not_completed": "The turn did not complete, so no suggestions were read."}
        if applied.evaluated in outcome:
            text = outcome[applied.evaluated]
            if text:
                lines.append(text + (f" {applied.detail}" if applied.evaluated == "valid" and applied.detail else ""))
        elif applied.evaluated is not None:
            lines.append(f"A suggestion block could not be used, so no suggestions were created: {applied.detail}")
        return lines

    def fetch_turn_details(self, node_id: str, record_id: str) -> None:
        node, record = self.project.nodes.get(node_id), self.ledger.records.get(record_id)
        if not node or not node.thread or not record:
            return
        session = node.thread
        self.notify("Fetching this turn from the provider. Nothing is stored.")

        def work():
            with AppServer(self.runtime, response_limit=READER_RESPONSE_LIMIT) as server:
                return codex.fetch_details(server, session, record.anchor)

        def done(value, error):
            if error is not None:
                self.notify(f"Could not fetch the turn: {plain(error)}")
            elif self.timeline.details_record == record_id:
                self.show_turn_details(node_id, record_id, value)

        self.submit(work, done)

    def go_to_origin(self, node_id: str, record_id: str) -> None:
        record = self.ledger.records.get(record_id)
        owner = self.project.node_for_session(record.session.split(":", 2)[2]) if record else None
        if owner is None:
            self.notify("The origin conversation is not bound to a node in this project.")
            return
        self.select_node(owner.id)
        self.select_tab("Timeline")
        self.timeline.select(record_id)

    def select_node(self, node_id: str) -> None:
        iterator = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.data(0, QtCore.Qt.UserRole) == node_id:
                self.tree.setCurrentItem(item)
                return
            iterator += 1

    def marker_clicked(self, kind: str, target: str) -> None:
        if kind == "update":
            update = next((u for u in self.project.updates if u.id == target), None)
            if update is not None and update.parent in self.project.nodes:
                self.select_node(update.parent)
                self.select_tab("Timeline")
            return
        if kind == "source":
            what, child, item = target.split(":", 2)
            if child in self.project.nodes:
                self.select_node(child)
                if what == "turn":
                    self.select_tab("Timeline")
                    self.timeline.select(item)
                elif what == "checkpoint":
                    self.select_tab("Checkpoints")
                elif what == "artifact":
                    self.select_tab("Artifacts")
            return
        if kind == "node" and target in self.project.nodes:
            self.select_node(target)
        elif kind == "saved":
            self.show_backlog(target)
        elif kind == "checkpoint":
            node_id, checkpoint = target.split(":", 1)
            self.select_node(node_id)
            self.select_tab("Checkpoints")
            for index in range(self.checkpoint_list.count()):
                if self.checkpoint_list.item(index).data(QtCore.Qt.UserRole) == checkpoint:
                    self.checkpoint_list.setCurrentRow(index)

    def timeline_action(self, kind: str, node_id: str, record_id: str, title: str, description: str) -> None:
        node, record = self.project.nodes.get(node_id), self.ledger.records.get(record_id)
        if not node or not record or not node.session:
            return
        if kind == "fork":
            self.start_fork(node, record, title, description)
        elif kind == "save":
            self.save_for_later(node, record, title, description)
        elif kind == "checkpoint":
            self.mark_checkpoint(node, record, title)
        elif kind == "update":
            self.open_update_dialog(node, record.id)
        elif kind == "read":
            self.open_read_tasks(node, record)

    def open_read_tasks(self, node: Node, record) -> None:
        """Read tasks from this answer, on the person's request: deterministic, no model, nothing added to a prompt.
        It works whatever the state of hooks, consent or the node's setting. The preview comes first; nothing is
        created until the person confirms."""
        occurrence = self.ledger.occurrence(node.session.key, record.anchor) if node.session else None
        if (occurrence is None or occurrence.inherited or record.kind != "conversation" or not record.closed
                or node.archived):
            self.notify("Read tasks works on a finished turn of this node's own conversation.")
            return
        if discovery.for_record(self.project, record.id) and not discovery.replaceable(
                self.project, discovery.for_record(self.project, record.id)):
            self.notify("This answer already has task cards.")
            return
        if record.agent_result is None:
            self.notify("This turn has no final answer to read tasks from.")
            return
        choices = tasks.lists(record.agent_result.text, shortened=record.agent_result.truncated)
        if not choices:
            self.notify(NO_LIST)
            return
        dialog = ReadTasksDialog(self, choices)
        self.read_dialog = dialog
        dialog.accepted.connect(lambda: self.create_read_tasks(node.id, record.id, dialog.chosen()))
        dialog.finished.connect(lambda _code: setattr(self, "read_dialog", None))
        dialog.open()

    def create_read_tasks(self, node_id: str, record_id: str, items: list) -> list:
        node, record = self.project.nodes.get(node_id), self.ledger.records.get(record_id)
        if node is None or record is None:
            return []
        again = bool(discovery.for_record(self.project, record.id))
        try:
            made = discovery.read_tasks(self.project, record, items, timestamp())
        except ValueError as error:
            self.notify(f"No task cards were created: {error}")
            return []
        self.persist()
        self.refresh_timeline()
        self.notify(f"Created {len(made)} task card{'s' if len(made) != 1 else ''} from this answer"
                    + (", in place of the dismissed ones" if again else "") + ". Nothing was forked, saved or started.")
        return made

    def suggestion(self, suggestion_id: str | None):
        return next((s for s in self.project.task_suggestions if s.id == suggestion_id), None)

    def task_provenance(self, suggestion) -> str | None:
        """Where a task came from, e.g. "task 2 of 3 proposed in turn 4 of “Rental car site”"."""
        if suggestion is None:
            return None
        occurrence = self.ledger.occurrence(suggestion.session, suggestion.anchor)
        record = self.ledger.records.get(suggestion.record)
        ordinal = occurrence.ordinal if occurrence else (record.ordinal if record else None)
        owner = self.project.node_for_session(suggestion.session.split(":", 2)[2])
        count = len(discovery.for_record(self.project, suggestion.record))
        return discovery.provenance(suggestion, count, ordinal, owner.title if owner else "the source conversation")

    def suggestion_action(self, kind: str, node_id: str, suggestion_id: str, title: str, description: str) -> None:
        """Fork, Save or Dismiss one task card, on the person's choice. Nothing happens on its own."""
        node, suggestion = self.project.nodes.get(node_id), self.suggestion(suggestion_id)
        if node is None or suggestion is None:
            return
        if suggestion.state != "open":
            self.notify("This task was already used or dismissed.")
            self.refresh_timeline()
            return
        if kind == "dismiss":
            discovery.transition(suggestion, "dismiss")
            self.persist()
            self.refresh_timeline()
            self.notify("Dismissed. The agent's answer is unchanged, and nothing else happened.")
            return
        record = self.ledger.records.get(suggestion.record)
        if record is None or not node.session or record.session != node.session.key:
            self.notify("The turn of this task is not in this node's own conversation.")
            return
        if kind == "fork":
            self.start_fork(node, record, title, description, suggestion=suggestion)
        elif kind == "save":
            self.save_for_later(node, record, title, description, suggestion=suggestion)
        self.refresh_timeline()

    # Signals and discovery (S2) -----------------------------------------------------------------
    @staticmethod
    def hooks_file() -> Path:
        return STATE / "provider" / "codex" / "hooks.json"

    def installed_state(self) -> str:
        return codex.installed_hooks(self.hooks_file())

    @property
    def signals_active(self) -> bool:
        return self.signal_state == "active"

    def check_signal_status(self) -> None:
        """Ask the agent's own hook listing for the status of ContextTree's entries, in the background."""
        if self.status_checking or self.closing:
            return
        if self.installed_state() == "none":
            self.show_signal_state("not_installed")
            return
        self.status_checking = True

        def work():
            with AppServer(self.runtime, hook_listing=True) as server:
                return codex.list_hooks(server)

        def done(value, error):
            self.status_checking = False
            if error is not None:
                print(f"The agent's hook listing could not be read: {plain(error)}", flush=True)
            self.show_signal_state(codex.signal_state(None if error is not None else value, self.installed_state()))

        self.submit(work, done)

    def show_signal_state(self, state: str) -> None:
        changed = state != self.signal_state
        self.signal_state = state
        self.signal_installed = self.installed_state()
        self.signals_button.setText(f"Signals and discovery · {SIGNAL_SHORT.get(state, state)}")
        self.signals_button.setToolTip("Signals from the agent, and optional task discovery")
        if self.signals_panel is not None:
            self.signals_panel.show_state(state, self.signal_installed, self.project.consent_state())
        if changed:
            self.refresh_discovery_control()
            self.refresh_native()
            # Whether a prepared prompt ends with the task guidance depends on whether the hook will add it.
            self.refresh_prompt()
            self.refresh_strip()

    def open_signals_panel(self) -> None:
        if self.signals_panel is None:
            panel = SignalsPanel(self, self.runtime.description.provider, codex.HOOK_COMMANDS, codex.HOOK_TIMEOUT,
                                 guidance.TEXT, codex.REPORTER_VERSION)
            panel.install_requested.connect(self.install_signals)
            panel.remove_requested.connect(self.remove_signals)
            panel.consent_changed.connect(self.set_discovery_consent)
            self.signals_panel = panel
        self.signals_panel.show_state(self.signal_state, self.installed_state(), self.project.consent_state())
        self.signals_panel.show()
        self.signals_panel.raise_()
        self.check_signal_status()

    def install_signals(self) -> None:
        try:
            codex.install_hooks(self.hooks_file())
        except (OSError, ValueError) as error:
            self.notify(f"Not installed: {error}")
            return
        self.notify("Installed ContextTree's three hooks in its own profile only. The next terminal that starts shows "
                    "the agent's own review screen: decide there.")
        self.check_signal_status()

    def remove_signals(self) -> None:
        try:
            codex.remove_hooks(self.hooks_file())
        except (OSError, ValueError) as error:
            self.notify(f"Not removed: {error}")
            return
        self.notify("Removed ContextTree's hooks. Nothing else in the agent's hook file changed.")
        self.check_signal_status()

    def set_discovery_consent(self, given: bool) -> None:
        self.project.give_consent(given)
        self.persist()
        self.write_policies()
        self.refresh_discovery_control()
        self.refresh_prompt()
        self.refresh_strip()
        self.notify("Task discovery is allowed with this text. It is on for new nodes; switch it per node." if given
                    else "Task discovery is not allowed: nothing is added to any prompt. Existing task cards stay, and "
                         "you can still read tasks from an answer.")

    def ingest_signals(self) -> None:
        """Process the signals in the inbox, oldest first. Effects are saved before a signal is recorded as processed,
        so a crash at any point can only repeat a signal, and repeating one changes nothing. Right after the inbox,
        observed records whose grace period has passed become final, so a signal on its way always comes first."""
        if self.closing:
            return
        touched: set[str] = set()
        for path in self.signals.pending():
            signal = self.signals.load(path)
            if signal is None:
                continue
            if not self.signals.seen(signal.id):
                node_id, changed = self.process_signal(signal)
                if changed:
                    self.persist()
                if node_id:
                    touched.add(node_id)
            self.signals.finish(signal, path)
        self.finalize_observed()
        if not touched:
            return
        if self.signal_state != "active":
            self.check_signal_status()
        self.reconciler.signal(sorted(touched), "hook")
        self.write_policies()
        if self.current_id in touched:
            self.refresh_identity()
            self.refresh_native()
            # A delivery the hook just made changes whether a prepared prompt needs the guidance.
            self.refresh_prompt()
            self.refresh_strip()

    def finalize_observed(self) -> None:
        """Make observed records final after their grace period, then create their cards (no new read is needed)."""
        sessions = {a.session for a in self.project.applied if a.provisional}
        if not sessions or not discovery.finalize(self.project, now_ms()):
            return
        for node in self.project.nodes.values():
            if node.session and node.session.key in sessions:
                self.evaluate_discovery(node)
        self.persist()
        if self.active() is not None:
            self.refresh_timeline()

    def process_signal(self, signal) -> tuple[str | None, bool]:
        """Apply one signal: its applied discovery state (set once), compaction evidence, and what its terminal now
        shows. A signal never supplies record content; it only asks for a read of persisted history."""
        entry = self.signals.terminal(signal.terminal)
        node = self.project.nodes.get(entry.node) if entry else None
        if entry is None or node is None:
            self.signals.diagnostic("unknown_terminal", "A signal from a terminal ContextTree did not open was not "
                                    "used for identity.", signal=signal)
            owner = self.project.node_for_session(signal.session)
            return (owner.id if owner and not owner.archived else None), False
        changed = False
        session_key = codex.ref(signal.session).key
        if signal.kind == "prompt_submitted" and signal.turn and signal.applied:
            applied = signal.applied
            # In effect with nothing to add is recorded by the reporter as "no_text"; the version in effect is the
            # one this terminal's policies carried.
            version = applied.version if applied.applied else (entry.guidance if applied.reason == "no_text" else None)
            effect = applied.applied or (applied.reason == "no_text" and version is not None)
            changed |= discovery.record_signal(self.project, session_key, signal.turn, applied=applied.applied,
                                               added=applied.added, version=version, epoch=applied.epoch,
                                               effect=effect, node=node.id, at=signal.at, reason=applied.reason,
                                               signal=signal.id)
        if signal.kind == "prompt_submitted" and node.guidance_copied is not None and signal.at >= node.guidance_copied:
            # The next prompt in this node's terminal after a copied prompt carrying the guidance: the hold ends.
            node.guidance_copied = None
            changed = True
        if signal.kind == "session_started" and signal.start == "compacted":
            changed |= discovery.mark_compaction(self.project, session_key, signal.at, "signal")
        view = self.views.setdefault(entry.id, TerminalView())
        if signal.at >= view.at:
            if view.session != signal.session:
                view.confirmed, view.facts, view.problem = False, None, None
            view.session, view.at, view.cwd = signal.session, signal.at, signal.cwd
        return node.id, changed

    def write_policy(self, node_id: str) -> None:
        """The policy of the node's live terminal, rewritten only when its content changes."""
        terminal, node = self.terminal_ids.get(node_id), self.project.nodes.get(node_id)
        if terminal is None or node is None:
            return
        data = discovery.policy(self.project, node, terminal, 0, session_key=lambda s: codex.ref(s).key,
                                blocked=self.mismatch(node))
        fingerprint = json.dumps(data, sort_keys=True)
        if self.policy_written.get(terminal) == fingerprint:
            return
        self.policy_serial += 1
        data["serial"] = self.policy_serial
        try:
            self.signals.write_policy(terminal, data)
            self.policy_written[terminal] = fingerprint
        except (OSError, ValueError) as error:
            print(f"A terminal policy could not be written: {error}", flush=True)

    def write_policies(self) -> None:
        for node_id in list(self.terminal_ids):
            self.write_policy(node_id)

    def node_views(self, node: Node) -> list[tuple[str, TerminalView]]:
        return [(tid, view) for tid, view in self.views.items()
                if (entry := self.signals.terminal(tid)) is not None and entry.node == node.id]

    def terminal_view(self, node: Node | None) -> TerminalView | None:
        terminal = self.terminal_ids.get(node.id) if node else None
        return self.views.get(terminal) if terminal else None

    def apply_confirmations(self, node: Node, result) -> bool:
        """Results of confirming sessions that signals named. Binding a new node needs its terminal's signal, a
        session that history confirms exists in the node's own folder, and that no node holds it already."""
        for tid, view in self.node_views(node):
            if view.session in result.confirmed:
                view.confirmed, view.facts, view.problem = True, result.confirmed[view.session], None
            elif view.session in result.unconfirmed:
                view.problem = result.unconfirmed[view.session]
        if node.session is not None or node.archived:
            return False
        latest = max((view for _, view in self.node_views(node) if view.confirmed and view.facts),
                     key=lambda v: v.at, default=None)
        if latest is None or latest.facts.get("cwd") != node_folder(node.id) or \
                self.project.node_for_session(latest.session) is not None:
            return False
        try:
            self.project.bind(node, latest.session, latest.facts["cwd"])
        except ValueError as error:
            print(f"Not bound from a signal: {error}", flush=True)
            return False
        self.notify(f"“{node.title}” is now tied to the conversation its terminal started (confirmed by the "
                    "agent's saved history).")
        return True

    # Identity and possible mismatch -------------------------------------------------------------
    def ask(self, title: str, text: str) -> bool:
        """Every confirmation goes through here (the smoke harness records and answers it)."""
        return QtWidgets.QMessageBox.question(self, title, text) == QtWidgets.QMessageBox.Yes

    def make_identity_panel(self) -> QtWidgets.QWidget:
        self.identity = QtWidgets.QFrame()
        self.identity.setObjectName("identity")
        self.identity.setStyleSheet("QFrame#identity { background: #fdf3dc; border: 1px solid #e0c27a; "
                                    "border-radius: 4px; }")
        layout = QtWidgets.QVBoxLayout(self.identity)
        self.identity_text = label("")
        layout.addWidget(self.identity_text)
        self.candidate_list = QtWidgets.QListWidget()
        self.candidate_list.setWordWrap(True)
        self.candidate_list.setMaximumHeight(96)
        layout.addWidget(self.candidate_list)
        self.adopt_button = button("Adopt selected as a new node", self.adopt_selected)
        self.reopen_button = button("Reopen this node's conversation", self.reopen_original)
        self.bind_button = button("Use selected for this node", self.bind_selected)
        self.review_button = button("Review", self.review_candidates)
        layout.addLayout(strip_row(self.adopt_button, self.reopen_button, self.bind_button, self.review_button))
        # A confirmed mismatch (S2): the terminal's own signal named another conversation and history confirmed it.
        self.adopt_shown_button = button("Adopt it as a new node", self.adopt_shown)
        self.keep_terminal = QtWidgets.QCheckBox("Keep this terminal with the new node")
        self.keep_terminal.setToolTip("The terminal stays open and belongs to the adopted node. This node's own "
                                      "conversation is kept and reopens by exact ID when you select it.")
        self.goto_button = button("Go to that node", self.goto_shown)
        layout.addLayout(strip_row(self.adopt_shown_button, self.keep_terminal, self.goto_button))
        for widget in (self.adopt_shown_button, self.keep_terminal, self.goto_button):
            widget.setVisible(False)
        self.identity.setVisible(False)
        self.identity_expanded = False
        return self.identity

    def terminal_state(self, node: Node | None) -> str | None:
        """established, assumed, possible_mismatch or confirmed_mismatch for the node's live terminal."""
        if node is None:
            return None
        history = self.ledger.history(node.session.key) if node.session else None
        bound_confirmed = bool(history and history.read_state == "complete")
        return terminal_identity(node, self.live(node.id), self.terminal_view(node), bound_confirmed)

    def identity_state(self, node: Node | None) -> str | None:
        if node is None or node.archived:
            return None
        state = self.terminal_state(node)
        if state == "confirmed_mismatch":
            return "confirmed"
        if state == "possible_mismatch":
            return "mismatch"
        if ambiguous(node):
            return "ambiguous"
        if active_candidates(node):
            return "kept"
        return None

    def mismatch(self, node: Node | None) -> bool:
        """A possible or confirmed mismatch: actions that need the terminal to show the bound conversation pause."""
        return bool(node and self.terminal_state(node) in ("possible_mismatch", "confirmed_mismatch"))

    def refresh_identity(self) -> None:
        node = self.active()
        state = self.identity_state(node)
        self.identity.setVisible(state is not None)
        for widget in (self.adopt_shown_button, self.keep_terminal, self.goto_button):
            widget.setVisible(state == "confirmed")
        self.write_policies()
        if state is None:
            return
        if state == "confirmed":
            self.show_confirmed_mismatch(node)
            return
        candidates = active_candidates(node)
        if state == "mismatch":
            text = MISMATCH_TEXT
        elif state == "ambiguous":
            text = AMBIGUOUS_TEXT
        else:
            count = len(candidates)
            text = (f"{count} other conversation{'s were' if count != 1 else ' was'} seen in this node's folder "
                    "and kept. You can adopt one as a new node.")
        self.identity_text.setText(text)
        expanded = state != "kept" or self.identity_expanded
        previous = selected_payload(self.candidate_list)
        self.candidate_list.clear()
        for candidate in candidates:
            facts = [f"“{first_line(candidate.first_message, 70) or 'no message recorded'}”",
                     f"started {clock(candidate.started, '%Y-%m-%d %H:%M')}",
                     f"{candidate.turns if candidate.turns is not None else '?'} turn(s)"]
            if node.thread and candidate.forked_from == node.thread:
                facts.append("forked from this node's conversation")
            if candidate.open_turn:
                facts.append("a turn is in progress")
            add_item(self.candidate_list, " · ".join(facts), candidate.session)
            if candidate.session == previous:
                self.candidate_list.setCurrentRow(self.candidate_list.count() - 1)
        self.candidate_list.setVisible(expanded)
        self.adopt_button.setVisible(expanded)
        self.reopen_button.setText("Reopen this node's conversation")
        self.reopen_button.setVisible(state == "mismatch")
        self.bind_button.setVisible(state == "ambiguous")
        self.review_button.setVisible(state == "kept")
        self.review_button.setText("Hide" if self.identity_expanded else "Review")

    def show_confirmed_mismatch(self, node: Node) -> None:
        view = self.terminal_view(node)
        facts = view.facts or {}
        other = self.project.node_for_session(view.session)
        what = (f"“{first_line(facts.get('first_message') or '', 70) or 'no message recorded yet'}”, started "
                f"{clock(facts.get('started'), '%Y-%m-%d %H:%M')}, {facts.get('turns', '?')} turn(s)")
        if other is not None:
            text = f"This terminal now shows the conversation of “{other.title}” ({what}), not this node's own."
        else:
            text = f"This terminal now shows another conversation, which belongs to no node: {what}."
        text += (" The agent confirmed it. ContextTree changed nothing: copying the prepared instruction, recording "
                 "delivery and adding the discovery instruction are paused here until you choose.")
        self.identity_text.setText(text)
        for widget in (self.candidate_list, self.adopt_button, self.bind_button, self.review_button):
            widget.setVisible(False)
        self.adopt_shown_button.setVisible(other is None)
        self.keep_terminal.setVisible(other is None)
        self.goto_button.setVisible(other is not None)
        if other is not None:
            self.goto_button.setText(f"Go to “{first_line(other.title, 40)}”")
        self.reopen_button.setVisible(True)
        self.reopen_button.setText("Reopen this node's conversation here" if node.thread else
                                   "Start this node's own conversation here")

    def goto_shown(self) -> None:
        node = self.active()
        view = self.terminal_view(node)
        other = self.project.node_for_session(view.session) if view and view.session else None
        if other is not None:
            self.select_node(other.id)

    def adopt_shown(self) -> None:
        """Adopt the conversation the terminal shows as a new node, on the person's explicit choice. With "keep",
        the live terminal goes with it; this node and its history stay, and it reopens by exact ID on demand."""
        node = self.active()
        view = self.terminal_view(node)
        if node is None or view is None or not view.confirmed or not view.session:
            self.notify("There is no confirmed conversation to adopt.")
            return
        if self.project.node_for_session(view.session) is not None:
            self.notify("That conversation is already bound to a node. Nothing was changed.")
            return
        keep = self.keep_terminal.isChecked()
        if not keep and not self.confirm_close(node, "Adopting it"):
            return
        facts = view.facts or {}
        child = node.thread is not None and facts.get("forked_from") == node.thread
        title = f"Adopted · {first_line(facts.get('first_message') or '', 60) or 'conversation'}"[:100]
        try:
            adopted = self.project.create(title, node.id if child else node.parent, origin=Origin(
                "adopted", node.id, None, codex.LINEAGE_BASIS if child else None))
            self.project.bind(adopted, view.session, facts.get("cwd") or node.cwd)
        except ValueError as error:
            self.notify(f"Not adopted: {error}")
            return
        for candidate in node.candidates:
            if candidate.session == view.session:
                candidate.state = "adopted"
        keep_new(node)
        if child:
            self.ledger.set_lineage(adopted.session.key, node.session.key, None, codex.LINEAGE_BASIS)
            self.persist_ledger()
        if keep:
            self.move_terminal(node.id, adopted.id)
        else:
            self.remove_terminal(node.id)
        self.persist()
        self.rebuild_tree()
        self.select_node(adopted.id)
        self.reconciler.signal([adopted.id], "operation")
        self.notify(f"Adopted as “{adopted.title}”" + (" with its live terminal" if keep else "") +
                    f". “{node.title}” keeps its own conversation; select it to reopen that by exact ID.")

    def move_terminal(self, source: str, target: str) -> None:
        pane, terminal = self.terminals.pop(source, None), self.terminal_ids.pop(source, None)
        if pane is None or terminal is None:
            return
        self.terminals[target], self.terminal_ids[target] = pane, terminal
        entry = self.signals.terminal(terminal)
        if entry is not None:
            entry.node = target
            self.signals.save_terminals()
        self.policy_written.pop(terminal, None)
        self.write_policy(target)

    def review_candidates(self) -> None:
        self.identity_expanded = not self.identity_expanded
        self.refresh_identity()

    def selected_candidate(self, node: Node):
        session = selected_payload(self.candidate_list)
        return next((c for c in node.candidates if c.session == session), None)

    def confirm_close(self, node: Node, action: str) -> bool:
        if not self.live(node.id):
            return True
        text = (f"{action} closes this node's terminal, because it may be showing another conversation. "
                "Each node's terminal is then reopened on its own conversation by exact ID.")
        if any(c.open_turn for c in active_candidates(node)):
            text += "\n\nA listed conversation has a turn in progress. Closing the terminal ends that turn."
        return self.ask("Close the terminal?", text)

    def adopt_selected(self) -> None:
        node = self.active()
        candidate = self.selected_candidate(node) if node else None
        if not node or not candidate:
            self.notify("Select a listed conversation first.")
            return
        if self.project.node_for_session(candidate.session):
            candidate.state = "adopted"
            self.persist()
            self.refresh_identity()
            self.notify("That conversation is already bound to another node. Nothing was changed.")
            return
        if not self.confirm_close(node, "Adopting it"):
            return
        where = placement(candidate, node)
        parent = node.id if where == "child" else node.parent
        title = f"Adopted · {first_line(candidate.first_message, 60) or 'conversation'}"[:100]
        try:
            adopted = self.project.create(title, parent, origin=Origin(
                "adopted", node.id, None, codex.LINEAGE_BASIS if where == "child" else None))
            self.project.bind(adopted, candidate.session, candidate.cwd)
        except ValueError as error:
            self.notify(f"Not adopted: {error}")
            return
        candidate.state = "adopted"
        keep_new(node)
        if where == "child":
            self.ledger.set_lineage(adopted.session.key, node.session.key, None, codex.LINEAGE_BASIS)
            self.persist_ledger()
        self.persist()
        self.remove_terminal(node.id)
        self.rebuild_tree()
        self.select_node(adopted.id)
        self.notify(f"Adopted as “{adopted.title}” ({where}). Select “{node.title}” to reopen its own conversation "
                    "by exact ID.")

    def reopen_original(self) -> None:
        node = self.active()
        if not node:
            return
        if not self.confirm_close(node, "Reopening this node's conversation"):
            return
        self.remove_terminal(node.id)
        keep_new(node)
        self.persist()
        self.refresh_identity()
        self.open_active(explicit=True)
        self.notify("Reopening this node's own conversation by exact ID. The other conversations stay listed and "
                    "can be adopted later." if node.session else
                    "Opening a new conversation for this node in its own folder.")

    def bind_selected(self) -> None:
        node = self.active()
        candidate = self.selected_candidate(node) if node else None
        if not node or not candidate or node.session:
            self.notify("Select a listed conversation first.")
            return
        if not self.confirm_close(node, "Using this conversation for the node"):
            return
        try:
            self.project.bind(node, candidate.session, candidate.cwd)
        except ValueError as error:
            self.notify(f"Not bound: {error}")
            return
        keep_new(node)
        self.persist()
        self.remove_terminal(node.id)
        self.refresh_identity()
        self.open_active(explicit=True)

    # Fork, pending operations and the fresh-child fallback --------------------------------------
    def make_operation_notice(self) -> QtWidgets.QWidget:
        self.op_notice = QtWidgets.QFrame()
        self.op_notice.setObjectName("operation")
        self.op_notice.setStyleSheet("QFrame#operation { background: #eef3fb; border: 1px solid #a9bfe0; "
                                     "border-radius: 4px; }")
        layout = QtWidgets.QVBoxLayout(self.op_notice)
        self.op_text = label("")
        layout.addWidget(self.op_text)
        self.op_candidates = QtWidgets.QListWidget()
        self.op_candidates.setWordWrap(True)
        self.op_candidates.setMaximumHeight(70)
        layout.addWidget(self.op_candidates)
        self.op_fresh_button = button("Start a fresh child", lambda: self.operation_fresh(self.noticed_op))
        self.op_adopt_button = button("Use selected as the child", lambda: self.operation_adopt(self.noticed_op))
        self.op_retry_button = button("Retry knowingly", lambda: self.operation_retry(self.noticed_op))
        self.op_leave_button = button("Leave it", lambda: self.operation_leave(self.noticed_op))
        layout.addLayout(strip_row(self.op_fresh_button, self.op_adopt_button, self.op_retry_button,
                                   self.op_leave_button))
        self.op_notice.setVisible(False)
        self.noticed_op: Operation | None = None
        self.after_fork_hook = None
        return self.op_notice

    def operation_text(self, op: Operation) -> str:
        what = "Start of the saved task" if op.kind == "start" else "Fork"
        turn = f"turn {op.boundary.get('ordinal')}" if op.boundary.get("ordinal") else "the saved turn"
        if op.state == "pending":
            return f"{what} “{op.title}” from {turn} is in progress. The provider call is running."
        if op.state == "refused":
            return (f"{what} “{op.title}” was refused: {op.detail} Nothing was substituted. You can start a fresh "
                    "child instead; it has no inherited history.")
        if op.state == "not_created":
            return (f"{what} “{op.title}” did not happen: a complete check found no conversation for it. "
                    "You may try again.")
        return (f"{what} “{op.title}” could not be confirmed. {op.detail or ''} ContextTree did not retry and did "
                "not create a second conversation. Choose: use a listed conversation as the child, retry knowingly, "
                "or leave it.")

    def refresh_operation_notice(self) -> None:
        node = self.active()
        op = None
        if node:
            op = next((o for o in reversed(self.project.operations) if o.source_node == node.id
                       and o.state in ("pending", "refused", "not_created", "recovery")), None)
        self.noticed_op = op
        self.op_notice.setVisible(op is not None)
        if op is None:
            return
        self.op_text.setText(self.operation_text(op))
        self.op_candidates.clear()
        for session in op.candidates:
            add_item(self.op_candidates, f"Conversation {session} in the fork's folder", session)
        self.op_candidates.setVisible(op.state == "recovery" and bool(op.candidates))
        self.op_fresh_button.setVisible(op.state == "refused")
        self.op_adopt_button.setVisible(op.state == "recovery" and bool(op.candidates))
        self.op_retry_button.setVisible(op.state in ("recovery", "not_created"))
        self.op_leave_button.setVisible(op.state != "pending")
        self.op_leave_button.setText("Leave it" if op.state == "recovery" else "Dismiss")

    def start_fork(self, node: Node, record, title: str, description: str = "", *, item=None,
                   suggestion=None) -> Operation | None:
        """Fork the node's conversation through ``record`` (inclusive). One click creates at most one child."""
        title = title.strip()
        if not title or len(title) > 100:
            self.notify("Enter a title of 1–100 characters.")
            return None
        if node.archived or not node.session:
            self.notify("Fork needs an active node bound to a conversation.")
            return None
        occurrence = self.ledger.occurrence(node.session.key, record.anchor)
        if (occurrence is None or occurrence.inherited or record.kind != "conversation" or not record.closed
                or not self.ledger.verified(node.session.key, record.anchor)):
            self.notify("Fork needs a finished turn of this conversation confirmed by a complete read. "
                        "Refresh history and try again.")
            return None
        if any(o.state == "pending" and o.source_node == node.id and o.boundary.get("anchor") == record.anchor
               for o in self.project.operations):
            self.notify("A fork from this turn is already in progress.")
            return None
        boundary = asdict(Boundary(node.session.key, record.anchor, occurrence.ordinal, "exact"))
        return self.begin_operation("start" if item else "fork", node, boundary, title, description, item,
                                    suggestion=suggestion)

    @staticmethod
    def mark_started(item: BacklogItem, child_id: str) -> None:
        if item.state == "saved":
            transition(item, "start")
        if item.state == "start_pending":
            transition(item, "started")
        item.node, item.refusal = child_id, None

    def begin_operation(self, kind: str, node: Node, boundary: dict, title: str, description: str,
                        item=None, *, suggestion=None) -> Operation | None:
        if item is not None and item.state != "saved":
            self.notify("This saved task cannot be started in its current state.")
            return None
        child = new_id()
        op = Operation(new_id(), kind, node.id, boundary["session"], boundary, child, node_folder(child), title,
                       description, item.id if item else None, timestamp(),
                       suggestion=suggestion.id if suggestion is not None else None)
        self.project.operations.append(op)
        if item is not None:
            transition(item, "start")
            item.operation, item.refusal = op.id, None
        if suggestion is not None:
            suggestion.operation = op.id
        self.persist()
        self.refresh_operation_notice()
        self.run_operation(op)
        return op

    def run_operation(self, op: Operation) -> None:
        source, anchor, cwd = session_id(op.source_session), op.boundary["anchor"], op.cwd
        try:
            self.runtime.prepare(op.child)
        except (ValueError, RuntimeError, OSError) as error:
            self.refuse_operation(op, "folder_unavailable", f"The child folder could not be prepared ({error}).")
            return

        def work():
            with AppServer(self.runtime, response_limit=READER_RESPONSE_LIMIT) as server:
                history = codex.read_history(server, source)
                if not history.complete:
                    status = codex.session_status(server, source) if history.problem == "session_unreadable" else None
                    if status == "missing":
                        raise OperationRefused("source_missing", codex.explain(RuntimeFailure("no rollout found"))[1])
                    raise OperationRefused(history.problem or "source_unreadable",
                                           history.detail or "The source conversation could not be read.")
                turn = next((t for t in history.turns if t.anchor == anchor), None)
                if turn is None:
                    raise OperationRefused("boundary_not_found", "The saved turn is not in the source conversation.")
                if turn.state not in ("completed", "interrupted"):
                    raise OperationRefused("boundary_not_closed", "The saved turn has not finished.")
                try:
                    fork = codex.fork_at(server, source, anchor, cwd)
                except ProviderError as error:
                    raise OperationRefused(*codex.explain(error)) from error
                hook = self.after_fork_hook
                if hook is not None:
                    hook(op, fork)
                child_history = codex.read_history(server, fork)
            return fork, history, child_history

        def done(value, error):
            if error is None:
                self.complete_operation(op, *value)
            elif isinstance(error, OperationRefused):
                self.refuse_operation(op, error.code, error.detail)
            else:
                op.detail = f"The provider call ended without a clear result ({plain(error)})."
                self.reconcile_operation(op)

        self.submit(work, done)

    def complete_operation(self, op: Operation, fork: str, source_history=None, child_history=None, *,
                           select: bool = True) -> None:
        if op.state not in ("pending", "recovery") or self.project.node_for_session(fork):
            return
        source = self.project.nodes.get(op.source_node)
        item = self.project.item(op.item)
        parent = op.source_node if source and not source.archived else None
        suggestion = self.suggestion(op.suggestion)
        # The task this child is for: the card it was forked from, or the task a saved item was saved from.
        task = suggestion if suggestion is not None else self.suggestion(item.suggestion if item else None)
        origin = Origin("fork", op.source_node, op.boundary, codex.LINEAGE_BASIS, op.item,
                        task.id if task is not None and task.origin in TASK_ORIGINS else None)
        # CW: the child's objective is its title and the description it was created with (for a task, the task's
        # own); its first draft starts with the existing prepared first instruction as the intent.
        child = self.project.create(title=op.title, parent=parent, objective=op.description,
                                    origin=origin, node_id=op.child)
        source_title = source.title if source else "the source"
        ordinal = op.boundary.get("ordinal")
        precision = op.boundary.get("precision", "exact")
        if item is not None:
            saved_on = item.created[:10]
            if origin.suggestion is not None:
                child.intent = task_started_instruction(op.title, op.description, saved_on, source_title, ordinal,
                                                        precision)
            else:
                child.intent = started_instruction(op.title, op.description, saved_on, source_title, ordinal,
                                                   precision, item.context)
        elif origin.suggestion is not None:
            child.intent = task_instruction(op.title, op.description, source_title, ordinal)
        else:
            child.intent = fork_instruction(op.title, op.description, source_title, ordinal,
                                            suggestion.context if suggestion is not None else "")
        self.project.bind(child, fork, op.cwd)
        op.state, op.session = "completed", fork
        if item is not None:
            self.mark_started(item, child.id)
        if suggestion is not None and suggestion.state == "open":
            discovery.transition(suggestion, "fork")
            suggestion.node, suggestion.operation = child.id, None
        receipt = self.project.prepare_receipt(child, started=False)
        child.ready = Ready("started" if item else "fork", receipt.version)
        self.ledger.set_lineage(child.session.key, op.source_session, op.boundary["anchor"], codex.LINEAGE_BASIS)
        now = timestamp()
        if source_history is not None:
            self.ledger.apply(source_history, owner_live=self.session_live(source_history.session.id), now=now)
        if child_history is not None:
            self.ledger.apply(child_history, owner_live=False, now=now)
        self.turns[child.id] = self.legacy_sources(child)
        self.persist()
        self.persist_ledger()
        self.rebuild_tree()
        if select:
            self.select_node(child.id)
        else:
            self.refresh_observation()
        self.notify(f"Created “{child.title}” from {source_title}. The prepared first instruction is ready to copy; "
                    "nothing was sent.")

    def refuse_operation(self, op: Operation, code: str, detail: str) -> None:
        op.state, op.reason, op.detail = "refused", code, detail
        item = self.project.item(op.item)
        if item is not None and item.state == "start_pending":
            transition(item, "not_started")
            item.operation = None
            item.refusal = {"code": code, "detail": detail, "at": timestamp()}
        suggestion = self.suggestion(op.suggestion)
        if suggestion is not None and suggestion.operation == op.id:
            suggestion.operation = None
        folder = WORKSPACE / ".sessions" / op.child
        try:
            folder.rmdir()
        except OSError:
            pass
        self.persist()
        self.refresh_operation_notice()
        self.refresh_backlog()
        self.notify(f"Not created: {detail}")

    def reconcile_operation(self, op: Operation, *, select: bool = True) -> None:
        """Decide an operation whose outcome is unknown from what exists in its unique folder. Never retries."""
        source = session_id(op.source_session)

        def work():
            with AppServer(self.runtime) as server:
                found = []
                complete = True
                for archived in (False, True):
                    done_listing, rows = codex.list_sessions(server, op.cwd, archived=archived)
                    complete = complete and done_listing
                    found += [(row["id"], codex.fork_provenance(server, row["id"])) for row in rows]
                return complete, found

        def done(value, error):
            if op.state not in ("pending", "recovery"):
                return
            if error is not None:
                op.state, op.candidates = "recovery", []
                op.detail = f"The check of the fork's folder failed ({plain(error)})."
            else:
                complete, found = value
                decision, session = resolve_unknown(op, complete, found)
                if decision == "complete":
                    self.complete_operation(op, session, select=select)
                    return
                if decision == "not_created":
                    op.state = "not_created"
                    item = self.project.item(op.item)
                    if item is not None and item.state == "start_pending":
                        transition(item, "not_started")
                        item.operation = None
                        item.refusal = {"code": "not_created", "detail": "The start did not happen.",
                                        "at": timestamp()}
                    suggestion = self.suggestion(op.suggestion)
                    if suggestion is not None and suggestion.operation == op.id:
                        suggestion.operation = None
                else:
                    op.state, op.candidates = "recovery", [sid for sid, _ in found]
            self.persist()
            self.refresh_operation_notice()
            self.refresh_backlog()

        self.submit(work, done)

    def operation_fresh(self, op: Operation | None) -> None:
        if op is None:
            return
        node = self.project.nodes.get(op.source_node)
        if node is None:
            return
        record = self.ledger.record_at(op.source_session, op.boundary["anchor"])
        op.state = "left"
        child = self.start_fresh_child(node, record, op.boundary, op.title, op.description,
                                       item=self.project.item(op.item))
        suggestion = self.suggestion(op.suggestion)
        if suggestion is not None and suggestion.state == "open":
            suggestion.operation = None
            if child is not None:
                discovery.transition(suggestion, "fork")
                suggestion.node = child.id
            self.persist()

    def operation_adopt(self, op: Operation | None) -> None:
        session = selected_payload(self.op_candidates)
        if op is None or not session:
            self.notify("Select a listed conversation first.")
            return
        if not self.ask("Use this conversation as the child?",
                        "ContextTree found this conversation in the fork's own folder. Use it as the child node?"):
            return
        self.complete_operation(op, session)

    def operation_retry(self, op: Operation | None) -> None:
        if op is None:
            return
        text = ("Retrying calls the provider again. If the first fork exists but could not be confirmed, this "
                "creates a second conversation. Retry?") if op.state == "recovery" else "Try the fork again?"
        if not self.ask("Retry knowingly?", text):
            return
        node = self.project.nodes.get(op.source_node)
        item = self.project.item(op.item)
        op.state = "left"
        if item is not None and item.state == "start_pending":
            transition(item, "not_started")
        if node is not None:
            suggestion = self.suggestion(op.suggestion)
            self.begin_operation(op.kind, node, op.boundary, op.title, op.description, item,
                                 suggestion=suggestion if suggestion is not None and suggestion.state == "open"
                                 else None)

    def operation_leave(self, op: Operation | None) -> None:
        if op is None:
            return
        item = self.project.item(op.item)
        if op.state == "recovery" and item is not None and item.state == "start_pending":
            transition(item, "not_started")
            item.operation = None
            item.refusal = {"code": "left", "detail": f"Left unresolved; a fork may exist in {op.cwd}.",
                            "at": timestamp()}
        op.state = "left"
        self.persist()
        self.refresh_operation_notice()
        self.refresh_backlog()

    def start_fresh_child(self, node: Node, record, boundary: dict, title: str, description: str = "", *,
                          item=None) -> Node | None:
        """A new session with no inherited history; quoted source text is marked as context to verify."""
        you, agent, gaps = [], None, []
        if record is None:
            gaps.append("No copy of the source turn was captured.")
        else:
            for message in record.user_messages:
                you.append(message.text)
                if message.truncated:
                    gaps.append("A quoted user message is incomplete: only a shortened copy was kept.")
            if record.agent_result:
                agent = record.agent_result.text
                if record.agent_result.truncated:
                    gaps.append("The quoted agent response is incomplete: only a shortened copy was kept.")
            if record.presence != "present":
                gaps.append("The source turn is no longer in the conversation's saved history; the quote is the copy "
                            "kept earlier.")
        text = fresh_instruction(title, description, node.title, boundary.get("ordinal"), you, agent, gaps,
                                 boundary.get("precision", "exact"))
        try:
            child = self.project.create(
                title=title, parent=node.id if not node.archived else None, objective=description,
                origin=Origin(kind="fresh_child", source_node=node.id, boundary=boundary,
                              item=item.id if item else None))
        except ValueError as error:
            self.notify(str(error))
            return None
        child.intent = text
        receipt = self.project.prepare_receipt(child, started=False)
        child.ready = Ready("fresh_child", receipt.version)
        if item is not None:
            self.mark_started(item, child.id)
        self.persist()
        self.rebuild_tree()
        self.select_node(child.id)
        self.notify(f"Fresh child “{child.title}” created with no inherited history. Open its terminal and paste "
                    "the prepared instruction yourself.")
        return child

    # Ready-to-send strip ------------------------------------------------------------------------
    def make_ready_strip(self) -> QtWidgets.QWidget:
        self.strip = QtWidgets.QFrame()
        self.strip.setObjectName("strip")
        self.strip.setStyleSheet("QFrame#strip { background: #e9f6ee; border: 1px solid #93c9a6; border-radius: 4px; }")
        layout = QtWidgets.QVBoxLayout(self.strip)
        self.strip_title = label("")
        self.strip_preview = label("")
        layout.addWidget(self.strip_title)
        layout.addWidget(self.strip_preview)
        # S2R: whether the task guidance is copied as the instruction's final part, and why.
        self.strip_guidance = muted_label("")
        layout.addWidget(self.strip_guidance)
        self.strip_copy = button("Copy", self.strip_copy_clicked)
        self.strip_edit = button("Edit in Prompt tab", self.edit_in_prompt_tab)
        self.strip_dismiss = button("Dismiss", self.strip_dismiss_clicked)
        layout.addLayout(strip_row(self.strip_copy, self.strip_edit, self.strip_dismiss))
        self.strip_note = label(STRIP_NOTE)
        layout.addWidget(self.strip_note)
        self.strip.setVisible(False)
        return self.strip

    def ready_receipt(self, node: Node | None):
        if node is None or node.ready is None or node.ready.dismissed or node.archived:
            return None
        try:
            receipt = self.prepared(node)
        except ValueError:
            return None
        return receipt if receipt is not None and receipt.state == "Prepared" else None

    def refresh_strip(self) -> None:
        node = self.active()
        receipt = self.ready_receipt(node)
        current = self.project.current(node) if node else None
        sent = node is not None and node.ready is not None and (
            any(r.version == node.ready.version and r.state != "Prepared" for r in node.receipts)
            or (current is not None and current.state != "Prepared"))
        visible = node is not None and node.ready is not None and not node.ready.dismissed and not sent
        self.strip.setVisible(bool(visible))
        if not visible:
            return
        kind = {"fork": "Forked child", "started": "Started saved task", "fresh_child": "Fresh child"}.get(
            node.ready.case, "Prepared")
        if receipt is None:
            why = ("it was prepared by an earlier version" if current is not None and current.kind == "legacy"
                   else "its inputs changed in the Prompt tab")
            self.strip_title.setText(f"{kind} · the first instruction cannot be copied as it is: {why}")
            self.strip_preview.setText("Prepare it again there (Assemble without AI, or Build prompt) to copy it.")
            self.strip_guidance.setText("")
            self.strip_copy.setEnabled(False)
            return
        lines = receipt.text.splitlines()
        preview = "\n".join(lines[:3]) + ("\n…" if len(lines) > 3 else "")
        self.strip_title.setText(f"{kind} · prepared first instruction · not sent")
        self.strip_preview.setText(preview)
        include, line = self.guidance_choice(node, receipt)
        self.strip_guidance.setText("Copy adds the task guidance as the final part; the Prompt tab shows the whole "
                                    "text." if include else line)
        self.strip_shown = (node.id, receipt.version, include)
        paused = self.mismatch(node)
        self.strip_copy.setEnabled(not paused)
        self.strip_note.setText("Paused: the terminal may be showing a different conversation." if paused
                                else STRIP_NOTE)

    def strip_copy_clicked(self) -> None:
        node = self.active()
        receipt = self.ready_receipt(node)
        if receipt is None or self.mismatch(node):
            return
        include, line = self.guidance_choice(node, receipt)
        if self.strip_shown != (node.id, receipt.version, include):
            self.refresh_strip()
            self.notify(f"What Copy would put on the clipboard changed since it was shown: {line} Review it, then "
                        "Copy again.")
            return
        QtWidgets.QApplication.clipboard().setText(self.record_copy(node, receipt, include))
        self.refresh_prompt()
        self.notify("Copied, not sent. Paste it at the native prompt with Shift+Insert and press Enter yourself.")

    def strip_dismiss_clicked(self) -> None:
        node = self.active()
        if node is not None and node.ready is not None:
            node.ready.dismissed = True
            self.persist()
            self.refresh_strip()

    # Save for Later and the backlog --------------------------------------------------------------
    def covering_checkpoints(self, node: Node, session_key: str, ordinal: int | None) -> list[str]:
        """Existing checkpoints of this conversation at or before the boundary."""
        found = []
        for checkpoint in node.checkpoints:
            occurrence = self.ledger.occurrence(session_key, checkpoint.source.turn)
            if (checkpoint.source.thread == node.thread and occurrence is not None and ordinal is not None
                    and occurrence.ordinal <= ordinal):
                found.append(checkpoint.id)
        return found

    def save_for_later(self, node: Node, record, title: str, description: str = "", *,
                       precision: str = "exact", suggestion=None) -> BacklogItem | None:
        """Store a saved task. No session, fork, checkpoint or inference is created. A task saved from an agent's
        suggestion has the origin "suggested" and keeps the suggestion's own text."""
        title = title.strip()
        if not title or len(title) > 100:
            self.notify("Enter a title of 1–100 characters.")
            return None
        if node.archived or not node.session or record is None:
            self.notify("Save for later needs an active node with a recorded turn.")
            return None
        occurrence = self.ledger.occurrence(node.session.key, record.anchor)
        if precision == "exact" and (occurrence is None or occurrence.inherited or record.kind != "conversation"
                                     or not record.closed or not self.ledger.verified(node.session.key, record.anchor)):
            self.notify("Save for later needs a finished turn of this conversation confirmed by a complete read.")
            return None
        ordinal = occurrence.ordinal if occurrence else record.ordinal
        boundary = asdict(Boundary(node.session.key, record.anchor, ordinal, precision))
        if suggestion is not None:
            origin = "task" if suggestion.origin in TASK_ORIGINS else "suggested"
        else:
            origin = "from_turn" if precision == "exact" else "node_level"
        item = BacklogItem(new_id(), title, description.strip(), origin,
                           node.id, node.session.key, boundary, record.id,
                           self.covering_checkpoints(node, node.session.key, ordinal), timestamp())
        if suggestion is not None:
            item.suggestion, item.context, item.why = suggestion.id, suggestion.context, suggestion.why
            discovery.transition(suggestion, "save")
            suggestion.item = item.id
        self.project.backlog.append(item)
        self.persist()

        def done(value, error):
            if error is None and value is not None:
                item.workspace = value
                self.workspace_now = value
                self.persist()
                self.refresh_backlog()

        self.submit(workspace_state, done)
        self.refresh_backlog()
        self.refresh_timeline()
        if precision == "exact":
            self.notify(f"Saved “{item.title}” for later. Nothing else happened: no fork, no conversation, no inference.")
        else:
            self.notify(f"Captured “{item.title}” for later at turn {ordinal}, the last finished turn. That point is "
                        "approximate. Nothing else happened: no fork, no conversation, no inference.")
        return item

    def last_closed_turn(self, node: Node):
        """The newest finished conversation turn the provider still returns: Quick Capture's approximate point."""
        if not node.session:
            return None
        for occurrence, record in reversed(self.ledger.timeline(node.session.key)):
            if occurrence.presence == "present" and record.kind == "conversation" and record.closed:
                return record
        return None

    def quick_capture(self, node: Node, title: str) -> BacklogItem | None:
        """A node-level backlog item from a title alone, also while the agent works. No inference."""
        if not title.strip() or len(title.strip()) > 100:
            self.notify("Enter a title of 1–100 characters.")
            return None
        if node.archived or not node.session:
            self.notify("Quick capture needs an active node with a conversation.")
            return None
        record = self.last_closed_turn(node)
        if record is None:
            self.notify("Quick capture needs a finished turn in this node's conversation. Try again after the "
                        "first turn finishes.")
            return None
        return self.save_for_later(node, record, title, precision="approximate")

    def make_quick_capture(self) -> QtWidgets.QWidget:
        self.capture_box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.capture_box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.capture_title = QtWidgets.QLineEdit()
        self.capture_title.setMaxLength(100)
        self.capture_title.setPlaceholderText("Quick capture: a task title for later")
        self.capture_title.returnPressed.connect(self.quick_capture_clicked)
        self.capture_button = button("Capture for later", self.quick_capture_clicked)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.capture_title, 1)
        row.addWidget(self.capture_button)
        layout.addLayout(row)
        self.capture_note = label(CAPTURE_NOTE)
        self.capture_note.setStyleSheet("color: #5b6573;")
        layout.addWidget(self.capture_note)
        # S2: the one discovery control a node has.
        self.discovery_check = QtWidgets.QCheckBox("Task discovery in this node")
        self.discovery_check.toggled.connect(self.toggle_discovery)
        self.discovery_note = label("")
        self.discovery_note.setStyleSheet("color: #5b6573;")
        self.update_parent_button = button("Update parent…", lambda: self.open_update_dialog())
        self.update_parent_button.setToolTip("Write an update for the parent node. It starts nothing there.")
        discovery_row = QtWidgets.QHBoxLayout()
        discovery_row.addWidget(self.discovery_check)
        discovery_row.addWidget(self.discovery_note, 1)
        discovery_row.addWidget(self.update_parent_button)
        layout.addLayout(discovery_row)
        self.capture_box.setEnabled(False)
        return self.capture_box

    def toggle_discovery(self, on: bool) -> None:
        node = self.active()
        if node is None or self.loading or on == node.discovery:
            return
        node.discovery = on
        if on:
            node.discovery_epoch += 1
        self.persist()
        self.write_policy(node.id)
        self.refresh_discovery_control()
        self.refresh_prompt()
        self.refresh_strip()
        if not on:
            self.notify("Task discovery is off in this node: nothing more is added, and no automatic task cards are "
                        "created for new turns. Existing cards stay, and you can still read tasks from an answer.")
        elif node.session and not discovery.needs_guidance(self.project, node.session.key):
            self.notify("Task discovery is on in this node. This conversation already has the task guidance.")
        else:
            self.notify("Task discovery is on in this node: the next eligible prompt gets the task guidance.")

    def refresh_discovery_control(self) -> None:
        node = self.active()
        consent = self.project.consent_state()
        self.discovery_check.blockSignals(True)
        self.discovery_check.setChecked(bool(node and node.discovery))
        self.discovery_check.blockSignals(False)
        self.discovery_check.setEnabled(bool(node and not node.archived and consent == "given"))
        if consent == "none":
            note = "Allow it first in Signals and discovery."
        elif consent == "changed":
            note = "The guidance text changed. Review it in Signals and discovery."
        elif node is not None and not node.discovery:
            note = "Off: nothing is added to prompts here. You can still read tasks from an answer."
        elif not self.signals_active:
            note = ("On: added to prompts you prepare here. Prompts typed in the terminal get it once signals are "
                    "active.")
        else:
            note = "On: added to your first prompt in this conversation, and again after a compaction."
        self.discovery_note.setText(note)

    def quick_capture_clicked(self) -> None:
        node = self.active()
        if node is not None and self.quick_capture(node, self.capture_title.text()) is not None:
            self.capture_title.clear()

    def refresh_capture(self) -> None:
        node = self.active()
        self.capture_box.setEnabled(node is not None and not node.archived)
        self.update_parent_button.setVisible(bool(node and node.parent))

    def show_backlog(self, item_id: str | None = None) -> None:
        self.center.setCurrentWidget(self.backlog_page)
        self.refresh_backlog(item_id)

        def done(value, error):
            if error is None and value is not None:
                self.workspace_now = value
                self.refresh_backlog()

        self.submit(workspace_state, done)

    def item_view(self, item: BacklogItem, now: datetime) -> ItemView:
        source = self.project.nodes.get(item.source_node)
        source_title = source.title if source else "a removed node"
        record = self.ledger.records.get(item.record) if item.record else None
        ordinal = item.boundary.get("ordinal")
        when = item.created[:16].replace("T", " ")
        if item.origin == "from_turn":
            origin = f"Saved from turn {ordinal} of “{source_title}” on {when} UTC."
        elif item.origin == "suggested":
            origin = f"Saved from a suggestion in turn {ordinal} of “{source_title}” on {when} UTC."
        elif item.origin == "task":
            where = self.task_provenance(self.suggestion(item.suggestion)) or f"a task in turn {ordinal}"
            origin = f"Saved from {where} on {when} UTC."
        else:
            origin = (f"Quick capture at “{source_title}” on {when} UTC. Its boundary is approximate: the last finished "
                      f"turn at that moment (turn {ordinal}).")
        turns_since = self.ledger.turns_after(item.source_session, ordinal) if ordinal is not None else None
        line_state = {"saved": "saved", "start_pending": "starting", "started": "started",
                      "archived": "archived"}[item.state]
        line = f"{item.title} · {source_title} · {staleness(item, now, None, None)[6:]} · {line_state}"
        you = [m.text for m in record.user_messages] if record else []
        agent = record.agent_result.text if record and record.agent_result else None
        note = None
        if record is None:
            note = "ContextTree has no captured copy of the source turn."
        elif record.truncated:
            note = "Part of this text is a shortened stored copy; Turn Details can fetch the full text."
        checkpoints = []
        if source:
            checkpoints = [f"{c.title} ({c.review})" for c in source.checkpoints if c.id in item.checkpoints]
        op = self.project.operation(item.operation)
        notice, operation, candidates = None, None, []
        if item.state == "start_pending" and op is not None:
            notice = self.operation_text(op)
            if op.state == "recovery":
                operation, candidates = op.id, list(op.candidates)
        elif item.refusal and item.state == "saved":
            notice = (f"The last Start was not completed: {item.refusal.get('detail')} Nothing was substituted. "
                      "Start fresh creates a child without inherited history.")
        elif item.state == "started":
            child = self.project.nodes.get(item.node)
            notice = f"Started as “{child.title}”." if child else "Started."
        action = start_action(item, op)
        label = {"open": "Open started node", "start": "Start", "wait": "Starting…", "recover": "Start",
                 "restore_first": "Start"}[action]
        current = (self.workspace_now or {}).get("revision")
        return ItemView(item.id, line, item.title, item.description, origin,
                        staleness(item, now, turns_since, current), item.state.replace("_", " "), you, agent, note,
                        checkpoints, notice, operation, candidates, action in ("open", "start"),
                        item.state == "saved" and source is not None, item.state == "archived", label)

    def refresh_backlog(self, selected: str | None = None) -> None:
        count = sum(1 for item in self.project.backlog if item.state != "archived")
        self.backlog_button.setText(f"Saved for Later ({count})")
        if self.center.currentWidget() is not self.backlog_page:
            return
        now = datetime.now().astimezone()
        items = sorted(self.project.backlog, key=lambda i: i.created, reverse=True)
        self.backlog_page.show_items([self.item_view(item, now) for item in items], selected)

    def backlog_start(self, item_id: str) -> None:
        item = self.project.item(item_id)
        if item is None:
            return
        action = start_action(item, self.project.operation(item.operation))
        if action == "open":
            if item.node in self.project.nodes:
                self.select_node(item.node)
            return
        if action == "wait":
            self.notify("This saved task is already starting.")
            return
        if action == "restore_first":
            self.notify("Restore the saved task before starting it.")
            return
        if action == "recover":
            self.notify("Choose how to resolve the earlier start first.")
            return
        source = self.project.nodes.get(item.source_node)
        if source is None:
            self.notify("The source node no longer exists. Use Start fresh.")
            return
        self.begin_operation("start", source, item.boundary, item.title, item.description, item)
        self.refresh_backlog(item.id)

    def backlog_fresh(self, item_id: str) -> None:
        item = self.project.item(item_id)
        source = self.project.nodes.get(item.source_node) if item else None
        if item is None or source is None or item.state != "saved":
            return
        record = self.ledger.records.get(item.record) if item.record else None
        self.start_fresh_child(source, record, item.boundary, item.title, item.description, item=item)
        self.refresh_backlog(item.id)

    def backlog_archive(self, item_id: str) -> None:
        item = self.project.item(item_id)
        if item is None:
            return
        try:
            transition(item, "restore" if item.state == "archived" else "archive")
        except ValueError as error:
            self.notify(str(error))
            return
        self.persist()
        self.refresh_backlog(item.id)
        self.refresh_timeline()

    def open_source_moment(self, item_id: str) -> None:
        item = self.project.item(item_id)
        if item is None or item.source_node not in self.project.nodes:
            return
        self.select_node(item.source_node)
        self.center.setCurrentWidget(self.node_panel)
        self.select_tab("Timeline")
        record = self.ledger.record_at(item.source_session, item.boundary["anchor"])
        if record is not None:
            self.timeline.select(record.id)

    def backlog_operation(self, op_id: str, action: str, session: str) -> None:
        op = self.project.operation(op_id)
        if op is None:
            return
        if action == "adopt":
            if not session:
                self.notify("Select a listed conversation first.")
                return
            if self.ask("Use this conversation as the child?",
                        "ContextTree found this conversation in the fork's own folder. Use it as the child node?"):
                self.complete_operation(op, session)
        elif action == "retry":
            self.operation_retry(op)
        else:
            self.operation_leave(op)
        self.refresh_backlog(op.item)

    def mark_checkpoint(self, node: Node, record, title: str) -> Checkpoint | None:
        """A checkpoint marker: a title and the boundary after a finished turn. No brief and no inference."""
        title = title.strip()
        if not title or len(title) > 100:
            self.notify("Enter a title of 1–100 characters.")
            return None
        if node.archived or not node.session:
            self.notify("Mark checkpoint needs an active node bound to a conversation.")
            return None
        occurrence = self.ledger.occurrence(node.session.key, record.anchor)
        if (occurrence is None or occurrence.inherited or record.kind != "conversation" or not record.closed
                or not self.ledger.verified(node.session.key, record.anchor)):
            self.notify("Mark checkpoint needs a finished turn of this conversation confirmed by a complete read.")
            return None
        message = record.agent_result or (record.user_messages[-1] if record.user_messages else None)
        source = Source(node.thread, record.anchor, message.anchor if message else record.anchor,
                        "Assistant" if record.agent_result else "User", message.text if message else "")
        checkpoint = Checkpoint(new_id(), title, "", source, origin="Timeline marker")
        node.checkpoints.append(checkpoint)
        self.persist()
        if self.active() is node:
            self.refresh_checkpoints()
        self.refresh_timeline()
        self.notify(f"Checkpoint “{title}” marked after turn {occurrence.ordinal}. It has a title only: no brief, "
                    "nothing inferred. The Checkpoints tab can add details.")
        return checkpoint

    def make_navigation(self) -> QtWidgets.QWidget:
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        layout.addWidget(label("SESSION TREE"))
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setItemDelegate(NodeRowDelegate(self.tree))
        self.tree.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.tree.setMinimumWidth(160)
        self.tree.currentItemChanged.connect(self.tree_selected)
        layout.addWidget(self.tree, 1)
        layout.addLayout(strip_row(button("New root", lambda: self.node_dialog(False)),
                                  button("New child", lambda: self.node_dialog(True))))
        layout.addLayout(strip_row(button("Rename", self.rename), button("Archive / restore", self.archive)))
        self.backlog_button = button("Saved for Later (0)", lambda: self.show_backlog())
        layout.addWidget(self.backlog_button)
        layout.addWidget(button("Project name && defaults", self.project_dialog))
        self.signals_button = button("Signals and discovery", self.open_signals_panel)
        layout.addWidget(self.signals_button)
        layout.addWidget(label("Nodes share project files. Use one editing session at a time; forks copy history, not files."))
        return widget

    def make_terminal(self) -> QtWidgets.QWidget:
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        self.native_status = label("Select or create a node.", wrap=False)
        self.native_ids_toggle = QtWidgets.QToolButton()
        self.native_ids_toggle.setText("Session details")
        self.native_ids_toggle.setCheckable(True)
        self.native_ids_toggle.setAutoRaise(True)
        self.native_id = label("")
        self.native_id.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.native_id.setVisible(False)
        self.native_ids_toggle.toggled.connect(self.native_id.setVisible)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(self.native_status, 1)
        header.addWidget(self.native_ids_toggle)
        layout.addLayout(header)
        layout.addWidget(self.native_id)
        layout.addLayout(strip_row(button("Open / resume", lambda: self.open_active(explicit=True)),
                                  button("Focus terminal", self.focus_active), button("Close terminal", self.close_active),
                                  button("Refresh history", self.refresh_active)))
        self.deck = QtWidgets.QStackedWidget()
        self.deck.setMinimumWidth(405)
        self.placeholder = label(f"Native {self.runtime.description.provider} appears here. Type directly in the "
                                 "terminal.\n\n"
                                 "Use Shift+Insert to paste the prepared prompt. "
                                 "ContextTree never sends keys or answers permission requests.")
        self.placeholder.setAlignment(QtCore.Qt.AlignCenter)
        self.deck.addWidget(self.placeholder)
        layout.addWidget(self.deck, 1)
        return widget

    def tab(self, title: str, tabs: QtWidgets.QTabWidget | None = None) -> QtWidgets.QVBoxLayout:
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        (self.tabs if tabs is None else tabs).addTab(widget, title)
        return layout

    def make_prompt(self) -> None:
        """One optional builder (CW Section 4.7), top to bottom: the node objective, the current intent, the fields of
        the working draft with the pending suggestions, project defaults and earlier fields, the knowledge to include
        when there is some, Build prompt and Assemble without AI, the editable preview, and Copy with the snapshot's
        state. Nothing here touches the terminal: ordinary native conversation works without it."""
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        scroll.setWidget(content)
        self.tabs.addTab(scroll, "Prompt")
        self.prompt_scroll = scroll
        layout.addWidget(section("Objective"))
        layout.addWidget(muted_label(OBJECTIVE_NOTE))
        self.objective_title = label("")
        layout.addWidget(self.objective_title)
        self.objective = editor("No objective text. Edit it to say what this node is for.", 70)
        self.objective.setReadOnly(True)
        layout.addWidget(self.objective)
        self.objective_edit_button = button("Edit objective", self.edit_objective)
        self.objective_save_button = button("Save objective", self.save_objective)
        self.objective_cancel_button = button("Cancel", self.cancel_objective)
        layout.addLayout(strip_row(self.objective_edit_button, self.objective_save_button,
                                   self.objective_cancel_button))
        layout.addWidget(section("Intent"))
        self.intent = editor("What you want now.", 86)
        self.intent.textChanged.connect(self.capture_draft)
        layout.addWidget(self.intent)
        self.intent_note = muted_label("")
        layout.addWidget(self.intent_note)
        layout.addWidget(section("Fields"))
        layout.addWidget(muted_label(FIELDS_NOTE))
        self.prompt_fields = FieldTable()
        self.prompt_fields.changed.connect(self.capture_draft)
        layout.addWidget(self.prompt_fields)
        self.ancestors_note = muted_label(ANCESTORS_NOTE)
        layout.addWidget(self.ancestors_note)
        self.suggestions_view = SuggestionsArea()
        self.suggestions_view.add_requested.connect(self.add_suggestions)
        self.suggestions_view.dismiss_requested.connect(self.dismiss_suggestions)
        layout.addWidget(self.suggestions_view)
        self.suggest_fields_button = button("Suggest fields (hosted)" if self.hosted else "Suggest fields",
                                            self.start_suggest_fields)
        if self.hosted:
            layout.addWidget(muted_label("Suggest fields and Build prompt send your draft inputs and selected "
                                         "knowledge to the hosted model. Account usage applies to each request."))
            self.suggest_fields_button.setToolTip("Suggest fields includes existing field names, their state and "
                                                  "previously dismissed field names.")
        layout.addLayout(strip_row(self.suggest_fields_button))
        self.defaults_list, self.defaults_box = self.field_source("Project defaults", DEFAULTS_NOTE, "default")
        self.defaults_box.layout().addLayout(strip_row(button("Edit project defaults", self.project_dialog)))
        layout.addWidget(self.defaults_box)
        self.earlier_list, self.earlier_box = self.field_source("Earlier fields of this node", EARLIER_NOTE, "earlier")
        layout.addWidget(self.earlier_box)
        self.knowledge_box = QtWidgets.QWidget()
        knowledge = QtWidgets.QVBoxLayout(self.knowledge_box)
        knowledge.setContentsMargins(0, 0, 0, 0)
        knowledge.addWidget(section("Knowledge to include"))
        self.context_summary = muted_label("")
        knowledge.addWidget(self.context_summary)
        knowledge.addLayout(strip_row(button("Choose knowledge", self.context_dialog)))
        layout.addWidget(self.knowledge_box)
        layout.addWidget(section("Prepare"))
        self.build_prompt_button = button("Build prompt (hosted)" if self.hosted else "Build prompt", self.start_build)
        self.manual_prompt_button = button("Assemble without AI", self.assemble_manually)
        self.cancel_job_button = button("Cancel", self.cancel_job)
        self.retry_button = button("Retry", self.retry_job)
        layout.addLayout(strip_row(self.build_prompt_button, self.manual_prompt_button, self.cancel_job_button,
                                   self.retry_button))
        self.request_note = muted_label("")
        layout.addWidget(self.request_note)
        self.composer_status = label("")
        layout.addWidget(self.composer_status)
        layout.addWidget(section("Preview"))
        self.revision_note = muted_label("")
        layout.addWidget(self.revision_note)
        self.preview = editor("Assemble without AI or Build prompt to prepare the text you will send. You can edit it "
                              "here before copying.")
        self.preview.setMinimumHeight(260)
        self.preview.textChanged.connect(self.preview_edited)
        self.preview.installEventFilter(self)
        layout.addWidget(self.preview, 1)
        # S2R: the task guidance, shown as the final part of exactly what Copy puts on the clipboard.
        self.guidance_heading = muted_label("Final part, copied after the prompt above and one blank line:")
        self.guidance_part = editor("")
        self.guidance_part.setPlainText(guidance.TEXT)
        self.guidance_part.setReadOnly(True)
        self.guidance_part.setFixedHeight(self.guidance_part.fontMetrics().lineSpacing() * 9 + 16)
        layout.addWidget(self.guidance_heading)
        layout.addWidget(self.guidance_part)
        self.guidance_line = label("")
        self.guidance_leave_out = QtWidgets.QCheckBox("Leave it out")
        self.guidance_leave_out.setToolTip("Copy this prompt without the task guidance. A later prompt gets it.")
        self.guidance_leave_out.toggled.connect(self.leave_guidance_out)
        guidance_row = QtWidgets.QHBoxLayout()
        guidance_row.addWidget(self.guidance_line, 1)
        guidance_row.addWidget(self.guidance_leave_out)
        layout.addLayout(guidance_row)
        self.restore_button = button("Restore previous", self.restore_previous)
        layout.addLayout(strip_row(self.restore_button))
        layout.addWidget(section("Copy"))
        self.copy_prompt_button = button("Copy", self.copy_prepared)
        self.mark_sent_button = button("Mark sent", self.mark_sent)
        layout.addLayout(strip_row(self.copy_prompt_button, self.mark_sent_button))
        self.receipt_status = label("No prompt prepared.")
        layout.addWidget(self.receipt_status)
        self.snapshot_note = muted_label("")
        layout.addWidget(self.snapshot_note)
        layout.addWidget(muted_label(STRIP_NOTE))
        layout.addStretch(1)

    def field_source(self, title: str, note: str, origin: str) -> tuple[QtWidgets.QListWidget, QtWidgets.QWidget]:
        """A list of fields that are never used by themselves (project defaults, or a node's earlier fields), with a
        way to add the selected ones to the working draft."""
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(label(title))
        layout.addWidget(muted_label(note))
        rows = QtWidgets.QListWidget()
        rows.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        rows.setMaximumHeight(96)
        layout.addWidget(rows)
        layout.addLayout(strip_row(button("Add to this prompt", lambda: self.add_from(rows, origin))))
        return rows, box

    def eventFilter(self, watched, event) -> bool:
        if watched is getattr(self, "preview", None) and event.type() == QtCore.QEvent.FocusOut:
            if self.commit_preview():
                self.refresh_prompt()
                self.refresh_strip()
        return super().eventFilter(watched, event)

    def make_sources(self) -> None:
        layout = self.tab("Sources", self.more_tabs)
        layout.addWidget(label("Completed turns only · read-only App Server · selected session"))
        self.history_status = label("No source captured.")
        layout.addWidget(self.history_status)
        self.history_list = QtWidgets.QListWidget()
        self.history_list.currentItemChanged.connect(self.source_preview)
        layout.addWidget(self.history_list, 1)
        self.source_text = editor("Select a user or assistant message.")
        self.source_text.setReadOnly(True)
        layout.addWidget(self.source_text, 2)
        draft_label = "Draft with hosted model" if self.hosted else "Draft with fork"
        if self.hosted:
            layout.addWidget(muted_label("Drafting sends the conversation history through the selected turn to "
                                         "the hosted model."))
        layout.addLayout(strip_row(button("Save checkpoint", self.manual_checkpoint),
                                  button(draft_label, self.draft_selected),
                                  button("Fork here", self.fork_dialog)))
        layout.addWidget(button("Capture selected output", self.capture_output))

    def make_checkpoints(self) -> None:
        layout = self.tab("Checkpoints")
        self.checkpoint_list = QtWidgets.QListWidget()
        self.checkpoint_list.currentItemChanged.connect(self.checkpoint_preview)
        layout.addWidget(self.checkpoint_list, 1)
        self.checkpoint_text = editor("The model may suggest facts; only review can accept them.")
        self.checkpoint_text.setReadOnly(True)
        layout.addWidget(self.checkpoint_text, 2)
        layout.addLayout(strip_row(button("Edit / review", self.review_checkpoint),
                                  button("Prepare handoff", self.handoff_dialog)))

    def make_artifacts(self) -> None:
        layout = self.tab("Artifacts")
        self.artifact_list = QtWidgets.QListWidget()
        self.artifact_list.currentItemChanged.connect(self.artifact_preview)
        layout.addWidget(self.artifact_list, 1)
        self.artifact_text = editor("Select a captured output or an existing workspace file.")
        self.artifact_text.setReadOnly(True)
        layout.addWidget(self.artifact_text, 2)
        layout.addLayout(strip_row(button("Add workspace file", self.add_file),
                                  button("Pin / unpin", self.pin_artifact), button("Mark reviewed", self.approve_artifact)))
        layout.addWidget(button("Open as text", self.open_artifact))

    def make_progress(self) -> None:
        layout = self.tab("Progress")
        self.progress_label = label("")
        layout.addWidget(self.progress_label)
        self.task_state = QtWidgets.QComboBox()
        self.task_state.addItems(TASK_STATES)
        self.task_state.currentTextChanged.connect(self.set_task_state)
        self.verification = QtWidgets.QComboBox()
        self.verification.addItems(VERIFICATION_STATES)
        self.verification.currentTextChanged.connect(self.set_verification)
        layout.addLayout(strip_row(label("Task"), self.task_state, label("Review"), self.verification))
        self.on_completion = QtWidgets.QCheckBox("Draft a hosted checkpoint when I mark this task Completed"
                                                 if self.hosted else "Draft checkpoint on explicit completion")
        self.on_completion.toggled.connect(self.save_node_options)
        layout.addWidget(self.on_completion)
        self.prepare_handoff = QtWidgets.QCheckBox("Prepare a handoff for review on completion")
        self.prepare_handoff.toggled.connect(self.save_node_options)
        layout.addWidget(self.prepare_handoff)
        layout.addWidget(label("Child handoffs and parent knowledge · publication never submits a model turn"))
        self.knowledge_list = QtWidgets.QListWidget()
        self.knowledge_list.currentItemChanged.connect(self.knowledge_preview)
        layout.addWidget(self.knowledge_list, 1)
        self.knowledge_text = editor("Select a handoff, accepted fact, or conflict.")
        self.knowledge_text.setReadOnly(True)
        layout.addWidget(self.knowledge_text, 1)
        layout.addLayout(strip_row(button("Publish selected", self.publish_selected),
                                  button("Resolve conflict", self.resolve_selected)))
        layout.addWidget(button("Use selected accepted fact in this prompt", self.use_knowledge))

    def make_jobs(self) -> None:
        layout = self.tab("Activity", self.more_tabs)
        self.enable_intelligence = QtWidgets.QCheckBox("Enable hosted checkpoint drafts" if self.hosted
                                                       else "Enable local background intelligence")
        self.enable_intelligence.setChecked(self.project.intelligence)
        self.enable_intelligence.toggled.connect(self.save_project_options)
        self.allow_usage = QtWidgets.QCheckBox("Allow checkpoint drafts to use my account quota" if self.hosted
                                               else "Allow an additional local inference turn")
        self.allow_usage.setChecked(self.project.additional_usage)
        self.allow_usage.toggled.connect(self.save_project_options)
        layout.addWidget(self.enable_intelligence)
        layout.addWidget(self.allow_usage)
        if self.hosted:
            layout.addWidget(label("Each checkpoint uses a separate model turn with the source conversation history "
                                   "through the selected turn. Your plan’s usage limits or API charges apply."))
        else:
            layout.addWidget(label("Opt-in only. One restricted job at a time; no automatic retries or hosted fees. "
                                   "Model output is a draft, not task or test verification."))
        self.jobs_list = QtWidgets.QListWidget()
        layout.addWidget(self.jobs_list, 1)
        layout.addWidget(button("Cancel running job", self.cancel_job))
        self.refresh_jobs()

    def refresh_title(self) -> None:
        node = self.active()
        self.title.setText(f"{self.project.name}  /  {node.title}" if node else self.project.name)

    def rebuild_tree(self) -> None:
        collapsed = set()
        iterator = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if not item.isExpanded() and item.childCount():
                collapsed.add(item.data(0, QtCore.Qt.UserRole))
            iterator += 1
        self.tree.blockSignals(True)
        self.tree.clear()
        items: dict[str, QtWidgets.QTreeWidgetItem] = {}
        pending = list(self.project.nodes.values())
        while pending:
            for node in pending[:]:
                if node.parent and node.parent not in items:
                    continue
                status = "Archived" if node.archived else node.task_state
                item = QtWidgets.QTreeWidgetItem([node.title])
                item.setData(0, QtCore.Qt.UserRole, node.id)
                item.setData(0, STATUS_ROLE, status)
                item.setToolTip(0, f"{node.title} · {status}")
                if node.parent:
                    items[node.parent].addChild(item)
                else:
                    self.tree.addTopLevelItem(item)
                items[node.id] = item
                pending.remove(node)
        for key, item in items.items():
            item.setExpanded(key not in collapsed)
        if self.current_id in items:
            item = items[self.current_id]
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)
        self.tree.blockSignals(False)

    def tree_selected(self, item, _previous) -> None:
        if item:
            self.center.setCurrentWidget(self.node_panel)
            self.choose(item.data(0, QtCore.Qt.UserRole))

    def choose(self, node_id: str) -> None:
        self.commit_preview()
        node = self.project.nodes[node_id]
        self.current_id = node_id
        self.project.selected = node_id
        self.persist()
        self.paint()
        self.deck.setCurrentWidget(self.placeholder)
        if not node.archived and node.id in self.terminals and self.terminals[node.id].running():
            self.show_pane(node.id)
        elif not node.archived and node.thread:
            self.open_active()
        if not node.archived and (node.session or (WORKSPACE / ".sessions" / node.id).is_dir()):
            self.reconciler.signal([node.id], "select")

    def paint(self) -> None:
        self.refresh_title()
        node = self.active()
        self.tabs.setEnabled(node is not None)
        if not node:
            return
        self.loading = True
        try:
            self.load_draft(node)
            self.task_state.setCurrentText(node.task_state)
            self.verification.setCurrentText(node.verification)
            self.on_completion.setChecked(node.on_completion)
            self.prepare_handoff.setChecked(node.prepare_handoff)
        finally:
            self.loading = False
        self.refresh_prompt()
        self.refresh_lists()
        self.refresh_native()
        self.refresh_timeline()
        self.identity_expanded = False
        self.refresh_identity()
        self.refresh_strip()
        self.refresh_capture()
        self.refresh_discovery_control()
        self.refresh_operation_notice()

    def node_dialog(self, is_child: bool) -> None:
        parent = self.active() if is_child else None
        if is_child and (parent is None or parent.archived):
            self.notify("Select an active parent.")
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Fresh child" if parent else "New root")
        layout = QtWidgets.QFormLayout(dialog)
        name, objective = QtWidgets.QLineEdit(), editor("", 95)
        layout.addRow("Title", name)
        layout.addRow("Objective", objective)
        choices = QtWidgets.QListWidget()
        choices.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        if parent:
            for finding in self.available_context(parent):
                add_item(choices, f"{finding.key}: {finding.value}", finding)
            layout.addRow(label("Only selected accepted findings are copied. Fields of the parent are not added to "
                                "this node's prompts; the native conversation starts empty."))
            layout.addRow("Parent findings", choices)
        layout.addRow(button("Create node", dialog.accept))
        if dialog.exec_():
            try:
                self.create_node(name.text(), parent, objective.toPlainText(),
                                 [i.data(QtCore.Qt.UserRole) for i in choices.selectedItems()])
            except ValueError as error:
                self.notify(str(error))

    def create_node(self, title: str, parent: Node | None, objective: str = "", selected=()) -> Node:
        node = self.project.create(title=title, parent=parent.id if parent else None,
                                   objective=objective, selected=selected)
        self.choose(node.id)
        self.rebuild_tree()
        return node

    def rename(self) -> None:
        node = self.active()
        if not node:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename node", "Title", text=node.title)
        if ok and name.strip() and len(name.strip()) <= 100:
            node.title = name.strip()
            self.persist()
            self.rebuild_tree()
            self.refresh_title()
            self.refresh_prompt()
        elif ok:
            self.notify("Enter a title of 1–100 characters.")

    def archive(self) -> None:
        node = self.active()
        if not node:
            return
        node.archived = not node.archived
        if node.archived:
            self.close_active()
        self.persist()
        self.rebuild_tree()
        self.refresh_native()
        self.refresh_prompt()
        self.refresh_capture()
        self.notify("Archived locally. Native history is retained." if node.archived else "Node restored.")

    def project_dialog(self) -> None:
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Project settings")
        dialog.resize(535, 340)
        layout = QtWidgets.QFormLayout(dialog)
        name = QtWidgets.QLineEdit(self.project.name)
        name.setMaxLength(100)
        table = FieldTable()
        table.populate(self.project.fields)
        layout.addRow("Project name", name)
        layout.addRow("Project defaults", table)
        layout.addRow(muted_label(DEFAULTS_NOTE))
        layout.addRow(button("Save settings", dialog.accept))
        if dialog.exec_():
            if not name.text().strip():
                self.notify("Project name cannot be empty.")
                return
            self.project.name, self.project.fields = name.text().strip(), table.read()
            self.persist()
            self.refresh_title()
            self.refresh_prompt()

    # The Prompt Builder (CW) --------------------------------------------------------------------
    def prepared(self, node: Node | None):
        """The revision that may be copied now for ``node``, by the inputs of its working draft."""
        return self.project.prepared_receipt(node, self.work_started(node)) if node is not None else None

    def load_draft(self, node: Node) -> None:
        """Show the node's objective and working draft in the Prompt tab (the caller guards with ``loading``)."""
        self.objective_title.setText(node.title)
        self.objective.setPlainText(node.objective)
        self.objective.setReadOnly(True)
        self.intent.setPlainText(node.intent)
        self.prompt_fields.populate(node.prompt_fields)

    def reload_draft(self, node: Node) -> None:
        if node is not self.active():
            return
        self.loading = True
        try:
            self.load_draft(node)
        finally:
            self.loading = False

    def edit_objective(self) -> None:
        if self.active() is not None and not self.active().archived:
            self.objective.setReadOnly(False)
            self.objective.setFocus()
            self.refresh_prompt()

    def save_objective(self) -> None:
        node = self.active()
        if node is None or self.objective.isReadOnly():
            return
        text = self.objective.toPlainText()
        try:
            check_prompt_text(text)
        except ValueError as error:
            self.notify(str(error))
            return
        node.objective = text
        self.objective.setReadOnly(True)
        self.persist()
        self.refresh_prompt()
        self.notify("Objective saved. It is context for building prompts; it is never added to a prompt by itself.")

    def cancel_objective(self) -> None:
        node = self.active()
        if node is not None:
            self.objective.setPlainText(node.objective)
        self.objective.setReadOnly(True)
        self.refresh_prompt()

    def capture_draft(self) -> None:
        node = self.active()
        if self.loading or not node:
            return
        node.intent = self.intent.toPlainText()
        node.prompt_fields = self.prompt_fields.read()
        self.persist()
        self.refresh_prompt()

    def add_from(self, rows: QtWidgets.QListWidget, origin: str) -> None:
        """Add the selected project defaults or earlier fields to the working draft, by the person's choice."""
        node = self.active()
        if node is None or node.archived:
            return
        added, problems = [], []
        for item in rows.selectedItems():
            try:
                added.append(self.project.add_to_draft(node, item.data(QtCore.Qt.UserRole), origin))
            except ValueError as error:
                problems.append(str(error))
        if not added and not problems:
            self.notify("Select a field in the list first.")
            return
        if added:
            self.persist()
            self.reload_draft(node)
        self.refresh_prompt()
        self.notify(" ".join([f"Added {len(added)} field(s) to this prompt." if added else "Nothing was added.",
                              *problems]))

    def knowledge_available(self, node: Node) -> bool:
        """The knowledge section appears only when there is knowledge to deliver (CW Section 4.6): an update from a
        child not yet seen in this node's conversation, reviewed context for a node whose conversation has no
        inherited history, or selections that already exist."""
        if node.context or node.update_context:
            return True
        if any(view.delivery != "observed" and view.currency == "current"
               for group in self.update_groups(node) for view in group.updates):
            return True
        return node.origin.kind != "fork" and bool(self.reviewed_context(node))

    def reviewed_context(self, node: Node) -> list[Finding]:
        options = {f.id: f for f in self.available_context(node)}
        if node.parent:
            options.update({f.id: f for f in self.available_context(self.project.nodes[node.parent])})
        return list(options.values())

    def snapshot_state(self, node: Node, receipt) -> str:
        """The one line under Copy: what is known about the current revision's delivery."""
        if receipt.state == "Observed" and receipt.source is not None and node.session is not None:
            occurrence = self.ledger.occurrence(node.session.key, receipt.source.turn)
            where = f", turn {occurrence.ordinal}" if occurrence else ""
            return f"Seen in the conversation{where}."
        if receipt.state == "Delivered (user reported)":
            return "You marked it sent. Not seen in the conversation yet."
        if receipt.copied_at is not None:
            return "Prepared, not seen in the conversation yet."
        if (receipt.snapshot or {}).get("earlier"):
            return f"Prepared by an earlier version: {DELIVERY.get(receipt.state, receipt.state)}."
        return "Not copied yet."

    def snapshot_text(self, receipt) -> str:
        """What a snapshot records, said without claiming more than is known."""
        snapshot = receipt.snapshot or {}
        if receipt.copied_at is None or "produced" not in snapshot:
            return ""
        when = datetime.fromtimestamp(receipt.copied_at / 1000).strftime("%H:%M")
        if snapshot["produced"] == "edited":
            return (f"Copied at {when}. You edited the text after it was composed, so ContextTree does not say which "
                    "fields it carries.")
        fields, knowledge = len(snapshot.get("fields") or []), len(snapshot.get("knowledge") or [])
        parts = [PRODUCED.get(snapshot["produced"], snapshot["produced"]),
                 "from the objective text" if snapshot.get("objective_used") else "from your intent",
                 f"{fields} field{'s' if fields != 1 else ''}",
                 f"{knowledge} knowledge item{'s' if knowledge != 1 else ''}"]
        return f"Copied at {when}: " + ", ".join(parts) + "."

    def refresh_prompt(self) -> None:
        node = self.active()
        pending = self.composer_pending
        busy = self.job_cancel is not None
        here = bool(node and not node.archived)
        mine = bool(node and pending and pending[0] == node.id)
        self.copy_prompt_button.setEnabled(False)
        self.mark_sent_button.setEnabled(False)
        self.restore_button.setEnabled(False)
        if not node:
            self.ancestors_note.setVisible(False)
            self.suggest_fields_button.setEnabled(False)
            self.build_prompt_button.setEnabled(False)
            self.manual_prompt_button.setEnabled(False)
            self.show_preview(None, None)
            self.show_guidance_part(None, None)
            return
        started = self.work_started(node)
        inputs = self.project.prompt_inputs(node, started)
        request = inputs.request()
        editing = not self.objective.isReadOnly()
        self.objective_edit_button.setVisible(here and not editing)
        self.objective_save_button.setVisible(editing)
        self.objective_cancel_button.setVisible(editing)
        self.intent.setReadOnly(not here)
        self.intent_note.setText(OBJECTIVE_AS_REQUEST if not inputs.intent and request else "")
        self.intent_note.setVisible(bool(self.intent_note.text()))
        self.suggest_fields_button.setEnabled(here and not busy)
        self.build_prompt_button.setEnabled(bool(here and request and not busy))
        self.manual_prompt_button.setEnabled(bool(here and request and not mine))
        self.request_note.setText("" if request else inputs.missing())
        self.request_note.setVisible(here and not request)
        self.cancel_job_button.setVisible(bool(pending))
        outcome = self.last_outcome.get(node.id)
        self.retry_button.setVisible(bool(here and not busy and outcome
                                          and outcome.result not in ("accepted", "no_new")))
        self.composer_status.setText(self.job_status(node))
        self.ancestors_note.setVisible(bool(self.project.ancestors_with_fields(node)))
        self.suggestions_view.show_suggestions(self.project.pending_suggestions(node) if here else [])
        for rows, fields, box in ((self.defaults_list, self.project.fields, None),
                                  (self.earlier_list, node.fields, self.earlier_box)):
            shown = [(f.name, f.value, f.enabled) for f in fields]
            if rows.property("shown") != shown:
                rows.clear()
                for entry in fields:
                    add_item(rows, f"{entry.name}: {entry.value}" + ("" if entry.enabled else " (switched off)"),
                             entry)
                rows.setProperty("shown", shown)
            rows.setVisible(bool(fields))
            if box is not None:
                box.setVisible(bool(fields))
        self.knowledge_box.setVisible(self.knowledge_available(node))
        self.context_summary.setText(self.context_text(node))
        current = self.project.current(node)
        receipt = self.prepared(node)
        self.show_preview(node, current)
        self.show_guidance_part(node, receipt)
        self.restore_button.setEnabled(here and node.previous is not None)
        if current is None:
            self.revision_note.setText("")
            self.receipt_status.setText("No prompt prepared yet.")
            self.snapshot_note.setText("")
            return
        if current.kind == "legacy":
            note = ("Prepared by an earlier version of ContextTree, in a format that is no longer used. Assemble or "
                    "build it again to copy it.")
        else:
            note = REVISION_NOTES[current.kind]
            if receipt is None and current.state == "Observed" and current.copied_at is not None:
                note += " It was sent; prepare the next prompt from a new intent."
            elif receipt is None:
                note += (" The intent, fields or knowledge changed since it was prepared, or an earlier version "
                         "prepared it: assemble or build it again to copy it.")
        self.revision_note.setText(note)
        if receipt:
            paused = self.mismatch(node)
            self.copy_prompt_button.setEnabled(here and not mine and not paused)
            self.mark_sent_button.setEnabled(receipt.state == "Prepared" and here and not mine and not paused)
        self.receipt_status.setText(self.snapshot_state(node, current))
        self.snapshot_note.setText(self.snapshot_text(current))
        self.snapshot_note.setVisible(bool(self.snapshot_note.text()))

    def context_text(self, node: Node) -> str:
        selected = [(f.key, f.value) for f in node.context if f.state == "Accepted"]
        for update_id in node.update_context:
            update = next((u for u in self.project.updates if u.id == update_id), None)
            if update is not None and update.child in self.project.nodes:
                state = "" if update.superseded_by is None else " (superseded by a newer update)"
                selected.append((f"Update from “{self.project.nodes[update.child].title}”{state}", update.text))
        if not selected:
            return ("Nothing selected. What you choose here is included in the next prompt as background from earlier "
                    "work.")
        return (f"{len(selected)} selected, included in the next prompt as background from earlier work:\n"
                + "\n".join(f"- {key}: {first_line(value, 80)}" for key, value in selected))

    def show_preview(self, node: Node | None, current) -> None:
        """Show the current revision, unless the user is editing that same revision right now."""
        shown = (node.id, node.revision) if node is not None and current is not None else None
        if self.preview_dirty and shown is not None and shown == self.preview_shown:
            return
        self.preview_loading = True
        try:
            text = current.text if current is not None else ""
            if self.preview.toPlainText() != text:
                self.preview.setPlainText(text)
        finally:
            self.preview_loading = False
        self.preview_dirty = False
        self.preview_shown = shown
        self.preview.setReadOnly(not (node is not None and current is not None and current.kind != "legacy"
                                      and not node.archived))

    def preview_edited(self) -> None:
        if not self.preview_loading:
            self.preview_dirty = True

    def commit_preview(self) -> bool:
        """An edit of the preview becomes a new revision of the node it was shown for."""
        if not self.preview_dirty or self.preview_shown is None:
            return False
        self.preview_dirty = False
        node = self.project.nodes.get(self.preview_shown[0])
        current = self.project.current(node) if node is not None else None
        text = self.preview.toPlainText()
        if node is None or node.archived or current is None or current.kind == "legacy" or text == current.text:
            return False
        try:
            self.project.edit_revision(node, text)
        except ValueError as error:
            self.notify(str(error))
            return False
        self.preview_shown = (node.id, node.revision)
        self.persist()
        return True

    def restore_previous(self) -> None:
        node = self.active()
        if not node or node.archived:
            return
        self.commit_preview()
        if self.project.restore_previous(node) is None:
            return
        self.persist()
        self.refresh_prompt()
        self.refresh_strip()
        self.notify("The previous revision is shown again. Restore previous switches back.")

    def edit_in_prompt_tab(self) -> None:
        self.select_tab("Prompt")
        self.prompt_scroll.ensureWidgetVisible(self.preview)
        self.preview.setFocus()

    def assemble_manually(self) -> None:
        node = self.active()
        if not node or node.archived or (self.composer_pending and self.composer_pending[0] == node.id):
            return
        self.commit_preview()
        try:
            self.project.prepare_receipt(node, started=self.work_started(node))
        except ValueError as error:
            self.notify(str(error))
            return
        self.persist()
        self.refresh_prompt()
        self.refresh_strip()
        self.notify("Assembled without AI from the intent, the fields and the knowledge to include. Review it, then "
                    "Copy.")

    def mark_job(self, node: Node, kind: str) -> None:
        """A Prompt-tab job is recorded as running, so that a restart can say once that it was interrupted."""
        node.job_running = kind
        self.persist()

    def interrupted_jobs(self) -> None:
        """A job that was running when ContextTree closed is not resumed or retried; the Prompt tab says so once."""
        names = {"build": "Build prompt", "suggest": "Suggest fields"}
        changed = False
        for node in self.project.nodes.values():
            kind = node.interrupted or node.job_running
            if kind:
                self.last_outcome[node.id] = JobOutcome(
                    "interrupted", f"{names.get(kind, 'A job')} was interrupted when ContextTree closed. Nothing from "
                                   "it was applied, and it was not started again.", kind=kind)
                node.job_running = node.interrupted = None
                changed = True
        if changed:
            self.persist()

    def job_limits(self) -> JobLimits:
        description = self.runtime.description
        return JobLimits(description.job_output_tokens, description.job_seconds)

    def job_status(self, node: Node) -> str:
        pending, description = self.composer_pending, self.runtime.description
        model = "hosted model" if self.hosted else "local model"
        if pending:
            title = self.project.nodes[pending[0]].title
            action = "Suggesting fields" if pending[1] == "fields" else "Building the prompt"
            return (f"{action} for {title} with the {model} (up to {description.job_seconds} s). "
                    "This draft runs in a separate session. Select Cancel to interrupt it.")
        if self.job_cancel is not None:
            return "A checkpoint job is running. Build prompt and Suggest fields wait until it finishes."
        outcome = self.last_outcome.get(node.id)
        if outcome:
            return outcome.message
        return (f"Build prompt asks the {model} to write the prompt from your intent, the fields and the knowledge to "
                "include; the fields that have a value and the knowledge follow its text word for word. Assemble "
                "without AI never uses the model.")

    def work_started(self, node: Node) -> bool:
        """Whether the node's own work has started: its conversation has a turn of its own. Turns a fork inherited
        from its parent do not count."""
        return bool(node.session and self.ledger.has_own_turn(node.session.key))

    def start_build(self) -> None:
        node = self.active()
        if not node or node.archived:
            self.notify("Select an active node before building a prompt.")
            return
        if self.job_cancel is not None:
            self.notify("A model job is already running for this project.")
            return
        self.commit_preview()
        inputs = self.project.prompt_inputs(node, self.work_started(node))
        if not inputs.request():
            self.notify(inputs.missing())
            return
        key, request, limits = build_key(inputs), build_request(inputs), self.job_limits()
        cancel = Event()
        self.job_cancel = cancel
        self.composer_pending = (node.id, "build")
        self.last_outcome.pop(node.id, None)
        self.mark_job(node, "build")
        self.refresh_prompt()

        def finish(output, error):
            self.job_cancel = None
            self.composer_pending = None
            if self.preview_shown is not None and self.preview_shown[0] == node.id:
                self.commit_preview()
            outcome = apply_build(self.project, node, key, output, error, cancel.is_set(), self.work_started(node))
            self.last_outcome[node.id] = outcome
            print(f"Build prompt: {outcome.result}" + (f" in {output.seconds} s, {output.output_tokens} output tokens"
                                                       if output is not None else ""), flush=True)
            node.job_running = None
            self.persist()
            self.refresh_prompt()
            self.refresh_strip()
            self.notify(outcome.message)

        self.submit(lambda: run_job(self.runtime, node.id, request, BUILD_SCHEMA, cancel, limits), finish)

    def retry_job(self) -> None:
        node = self.active()
        outcome = self.last_outcome.get(node.id) if node else None
        if outcome is not None:
            (self.start_suggest_fields if outcome.kind == "suggest" else self.start_build)()

    def start_suggest_fields(self) -> None:
        node = self.active()
        if not node or node.archived:
            self.notify("Select an active node before suggesting fields.")
            return
        if self.job_cancel is not None:
            self.notify("A model job is already running for this project.")
            return
        inputs = self.project.prompt_inputs(node, self.work_started(node))
        key, request, limits = suggest_key(inputs), suggest_request(inputs, node.dismissed), self.job_limits()
        cancel = Event()
        self.job_cancel = cancel
        self.composer_pending = (node.id, "fields")
        self.last_outcome.pop(node.id, None)
        self.mark_job(node, "suggest")
        self.refresh_prompt()

        def finish(output, error):
            self.job_cancel = None
            self.composer_pending = None
            outcome = apply_suggest(self.project, node, key, output, error, cancel.is_set(), self.work_started(node))
            self.last_outcome[node.id] = outcome
            print(f"Suggest fields: {outcome.result}" + (f" in {output.seconds} s, {output.output_tokens} output "
                                                         "tokens" if output is not None else ""), flush=True)
            node.job_running = None
            self.persist()
            self.refresh_prompt()
            self.notify(outcome.message)

        self.submit(lambda: run_job(self.runtime, node.id, request, SUGGEST_SCHEMA, cancel, limits), finish)

    def add_suggestions(self, choices: list) -> None:
        node = self.active()
        if not node or node.archived:
            return
        added, problems = [], []
        for suggestion, text in choices:
            try:
                added.append(self.project.add_suggestion(node, suggestion, text))
            except ValueError as error:
                problems.append(str(error))
        if added:
            self.persist()
            self.reload_draft(node)
        self.refresh_prompt()
        open_points = [f.name for f in added if not f.value]
        message = f"Added {len(added)} field(s) to this prompt." if added else "Nothing was added."
        if open_points:
            message += f" Without a value, {', '.join(open_points)} is an open point: the prompt does not settle it."
        self.notify(" ".join([message, *problems]))

    def dismiss_suggestions(self, names: list) -> None:
        node = self.active()
        if node and self.project.dismiss_suggestions(node, names):
            self.persist()
            self.refresh_prompt()
            self.notify("Dismissed. A dismissed suggestion is not proposed again for this node.")

    def guidance_choice(self, node: Node | None, receipt=None) -> tuple[bool, str]:
        """Whether a prepared prompt copied now for ``node`` ends with the task guidance, and the one line that says
        why. Decided from the state at the moment the prompt is handed over, never from when it was built: in effect
        for the node, needed by its conversation (only actual delivery counts), and the hook not about to add it.
        When the conversation, consent or the hooks' state is uncertain, nothing is added; a later prompt gets it."""
        if node is None:
            return False, ""
        effect, reason = discovery.in_effect(self.project, node, blocked=self.mismatch(node))
        if not effect:
            return False, GUIDANCE_LINES[reason]
        if node.session is not None and not discovery.needs_guidance(self.project, node.session.key):
            return False, GUIDANCE_LINES["has_it"]
        if self.signal_state == "active":
            return False, GUIDANCE_LINES["hook"]
        if self.signal_state == "unknown":
            return False, GUIDANCE_LINES["checking"]
        if receipt is not None and node.guidance_left_out == receipt.version:
            return False, GUIDANCE_LINES["left_out"]
        return True, GUIDANCE_LINES["included"]

    def show_guidance_part(self, node: Node | None, receipt) -> None:
        include, line = self.guidance_choice(node, receipt) if receipt is not None else (False, "")
        left_out = bool(node and receipt is not None and node.guidance_left_out == receipt.version
                        and line == GUIDANCE_LINES["left_out"])
        self.guidance_heading.setVisible(include)
        self.guidance_part.setVisible(include)
        self.guidance_line.setText(line)
        self.guidance_line.setVisible(bool(line))
        self.guidance_leave_out.blockSignals(True)
        self.guidance_leave_out.setChecked(left_out)
        self.guidance_leave_out.blockSignals(False)
        self.guidance_leave_out.setVisible(include or left_out)
        if node is not None:
            self.guidance_shown[node.id] = (receipt.version if receipt is not None else None, include)

    def leave_guidance_out(self, leave: bool) -> None:
        node = self.active()
        receipt = self.prepared(node)
        if node is None or receipt is None:
            return
        node.guidance_left_out = receipt.version if leave else None
        self.persist()
        self.refresh_prompt()

    def record_copy(self, node: Node, receipt, include: bool) -> str:
        """Exactly what is handed over for sending, kept with the revision, which becomes a snapshot (CW Section 4.4).
        After a prompt carrying the guidance is copied, the hook adds nothing to the next prompt submitted in this
        node's terminal."""
        text = guidance.compose(receipt.text, include)
        self.project.record_copy(node, receipt, text, self.work_started(node))
        receipt.guidance = guidance.VERSION if include else None
        if include:
            node.guidance_copied = now_ms()
        updates.note_included(self.project, node, receipt, text)
        self.persist()
        self.write_policy(node.id)
        return text

    def copy_prepared(self) -> None:
        node = self.active()
        if not node or node.archived:
            return
        shown = self.guidance_shown.get(node.id)
        if self.commit_preview():
            self.refresh_prompt()
        if self.mismatch(node):
            self.notify("Paused: the terminal may be showing a different conversation. Resolve the notice first.")
            return
        receipt = self.prepared(node)
        if not receipt:
            self.notify("Assemble or build the prompt again before copying: its inputs have changed.")
            return
        include, line = self.guidance_choice(node, receipt)
        if shown is None or shown[1] != include:
            self.refresh_prompt()
            self.notify(f"What Copy would put on the clipboard changed since it was shown: {line} Review it, then "
                        "Copy again.")
            return
        QtWidgets.QApplication.clipboard().setText(self.record_copy(node, receipt, include))
        self.refresh_prompt()
        self.notify("Copied, not sent. Use Shift+Insert in the exact native prompt only when no approval is pending.")

    def mark_sent(self) -> None:
        node = self.active()
        if not node or node.archived:
            return
        self.commit_preview()
        if self.mismatch(node):
            self.notify("Paused: the terminal may be showing a different conversation. Resolve the notice first.")
            return
        receipt = self.prepared(node)
        if not receipt:
            self.notify("Prepare the prompt first. Mark sent only after you submit it in the terminal.")
            return
        if receipt.state == "Prepared":
            receipt.state = "Delivered (user reported)"
            updates.note_sent(self.project, node)
            self.persist()
            self.refresh_prompt()

    def available_context(self, node: Node) -> list[Finding]:
        result = [f for f in node.knowledge if f.state == "Accepted"]
        for cp in node.checkpoints:
            if cp.review == "Accepted":
                for kind, value in (("Finding", cp.findings), ("Decision", cp.decisions),
                                    ("Requirement", cp.requirements)):
                    if value.strip():
                        result.append(Finding(f"{cp.id}:{kind}", node.id, cp.id, f"{cp.title} / {kind}",
                                              value, cp.source, "Accepted"))
        return result

    def context_dialog(self) -> None:
        node = self.active()
        if not node:
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Knowledge to include")
        layout = QtWidgets.QVBoxLayout(dialog)
        inherited = node.origin.kind == "fork"
        layout.addWidget(label("What you select is included in the next prompt as background from earlier work."
                               + (" This conversation already holds the history it was forked from, whatever you "
                                  "select here." if inherited else "")))
        options = {f.id: f for f in node.context if f.state == "Accepted"}
        if not inherited:
            options.update({f.id: f for f in self.reviewed_context(node)})
        choices = QtWidgets.QListWidget()
        choices.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        selected = {f.id for f in node.context}
        for entry in options.values():
            add_item(choices, f"{entry.key}: {entry.value}", entry)
            choices.item(choices.count() - 1).setSelected(entry.id in selected)
        for child, rows in updates.for_parent(self.project, node):
            for update in rows:
                if update.superseded_by is None or update.id in node.update_context:
                    add_item(choices, f"Update from “{child.title}”: {first_line(update.text, 90)}", update.id)
                    choices.item(choices.count() - 1).setSelected(update.id in node.update_context)
        layout.addWidget(choices)
        layout.addWidget(button("Include the selected knowledge", dialog.accept))
        if dialog.exec_():
            picked = [i.data(QtCore.Qt.UserRole) for i in choices.selectedItems()]
            node.context = [Finding(**vars(p)) for p in picked if isinstance(p, Finding)]
            node.update_context = [p for p in picked if isinstance(p, str)]
            self.persist()
            self.refresh_prompt()

    def show_pane(self, node_id: str) -> None:
        if node_id == self.current_id:
            pane = self.terminals[node_id]
            self.deck.setCurrentWidget(pane)
            pane.sync_size()

    def focus_active(self) -> None:
        pane = self.terminals.get(self.current_id)
        if pane:
            pane.focus_native()

    def open_active(self, explicit: bool = False) -> None:
        node = self.active()
        if not node or node.archived:
            self.notify("Select an active node before opening a terminal.")
            return
        pane = self.terminals.get(node.id)
        if pane and pane.running():
            self.show_pane(node.id)
            if explicit:
                pane.focus_native()
            return
        if node.id in self.opening:
            return
        if not node.thread and not explicit:
            return
        if node.origin.kind == "fork" and not node.thread:
            self.notify("The historical fork was not confirmed. Refresh history rather than starting an unrelated conversation here.")
            if (WORKSPACE / ".sessions" / node.id).is_dir():
                self.observe(node)
            return
        try:
            cwd = node.cwd if node.session else self.runtime.prepare(node.id)
        except (ValueError, RuntimeError, OSError) as exc:
            self.unavailable[node.id] = plain(exc)
            self.notify(plain(exc))
            self.refresh_native()
            return

        def checked(server):
            if node.thread:
                server.exact(node.thread, cwd)
                return node.thread
            return server.discover(cwd)

        self.visit(node, checked, lambda thread: self.start_terminal(node, cwd, thread))

    def start_terminal(self, node: Node, cwd: str, thread: str | None) -> None:
        if node.archived or self.current_id != node.id:
            return
        if thread:
            self.project.bind(node, thread)
        live = sum(p.running() for p in self.terminals.values())
        if live >= 4:
            self.notify("Four native processes are open. Close an inactive terminal to open another.")
            return
        self.remove_terminal(node.id)
        pane = TerminalPane(self.x11, self.deck)
        self.terminals[node.id] = pane
        self.deck.addWidget(pane)
        self.deck.setCurrentWidget(pane)
        # Every terminal gets its own identity. Its policy folder must exist before the namespace mounts it.
        terminal = new_id()
        self.signals.register(TerminalEntry(terminal, node.id, timestamp(), thread, guidance=guidance.VERSION))
        self.terminal_ids[node.id] = terminal
        self.write_policy(node.id)
        pane.start(self.runtime.native_command(cwd, thread, terminal), node.id)
        if thread and keep_new(node):
            self.notify("The terminal shows this node's own conversation again; earlier candidates stay available.")
        self.persist()
        self.refresh_native()
        self.reconciler.signal([node.id], "terminal")

    def remove_terminal(self, node_id: str) -> None:
        pane = self.terminals.pop(node_id, None)
        if pane:
            pane.stop()
            self.deck.removeWidget(pane)
            pane.deleteLater()
        terminal = self.terminal_ids.pop(node_id, None)
        if terminal is not None:
            entry = self.signals.terminal(terminal)
            if entry is not None:
                entry.closed = timestamp()
                self.signals.save_terminals()
            self.signals.remove_policy(terminal)
            self.policy_written.pop(terminal, None)

    def close_active(self) -> None:
        node = self.active()
        if node:
            self.remove_terminal(node.id)
            self.deck.setCurrentWidget(self.placeholder)
            self.refresh_native()

    def visit(self, node: Node, request, apply) -> None:
        if node.id in self.opening:
            return
        self.opening.add(node.id)
        self.refresh_native()

        def work():
            with AppServer(self.runtime) as server:
                return request(server)

        def done(value, error):
            self.opening.discard(node.id)
            if error is None:
                self.unavailable.pop(node.id, None)
                try:
                    apply(value)
                except (RuntimeError, ValueError, OSError) as exc:
                    self.unavailable[node.id] = plain(exc)
                    self.notify(plain(exc))
            else:
                self.unavailable[node.id] = plain(error)
                self.notify(plain(error))
            if self.current_id == node.id:
                self.refresh_native()

        self.submit(work, done)

    def tick(self) -> None:
        nodes = [node_id for node_id in self.terminals if self.live(node_id)]
        node = self.active()
        if node:
            self.refresh_native()
            self.refresh_identity()
            if node.id not in self.unavailable and (node.thread or node.id in self.terminals):
                nodes.append(node.id)
        if nodes:
            self.reconciler.signal(list(dict.fromkeys(nodes)), "tick")
        # The agent's own changes (trusting, switching hooks off in its hook list) are seen at the next status check.
        self.ticks = getattr(self, "ticks", 0) + 1
        if self.ticks % 9 == 0 and self.signal_installed != "none":
            self.check_signal_status()

    def refresh_active(self) -> None:
        node = self.active()
        if node:
            self.observe(node)

    def observe(self, node: Node) -> None:
        """Ask for a read of the node's persisted history. Results arrive asynchronously."""
        self.reconciler.signal([node.id], "refresh")

    def history_line(self, node: Node) -> str:
        history = self.ledger.history(node.session.key) if node.session else None
        last = f"; last complete read {history.last_complete}" if history and history.last_complete else ""
        if node.id in self.unavailable:
            return f"Unavailable: {self.unavailable[node.id]} Showing captured records{last}."
        if history is None or history.read_state == "never":
            return "Reading persisted history…" if node.id in self.inflight else "Waiting for a saved native turn"
        if history.read_state != "complete":
            reason = history.detail or "the read did not finish"
            return f"History could not be fully read: {reason} Showing captured records{last}."
        return f"Checked {history.last_complete} · completed turns only"

    def refresh_native(self) -> None:
        node = self.active()
        if not node:
            return
        pane = self.terminals.get(node.id)
        provider = self.runtime.description.provider
        if node.archived:
            status = "Archived locally · its conversation is kept"
        elif node.id in self.unavailable:
            status = "Unavailable · " + self.unavailable[node.id]
        elif pane and pane.running():
            state = self.terminal_state(node)
            if state == "established":
                status = f"Terminal open · showing this node's conversation (confirmed by {provider})"
            elif state == "confirmed_mismatch":
                status = "Terminal open · showing another conversation (see above)"
            elif state == "possible_mismatch":
                status = "Terminal open · may be showing another conversation (see above)"
            else:
                status = f"Terminal open · turns and approvals belong to {provider}"
        elif node.id in self.opening:
            status = "Checking the saved conversation…"
        elif node.thread:
            status = "Terminal closed · Open / resume reopens this node's conversation"
        else:
            status = "No conversation yet · Open / resume to start one"
        self.native_status.setText(f"{node.kind} · {status}")
        self.native_status.setToolTip(self.native_status.text())
        text = f"{node.kind} · {node.thread or 'ID pending first persisted turn'}"
        boundary = node.origin.boundary
        if node.origin.kind == "fork" and boundary:
            text += f"\nFrom {boundary['session'].split(':', 2)[2]} through {boundary['anchor']}"
        where = self.task_provenance(self.suggestion(node.origin.suggestion))
        if where:
            text += f"\nFor {where}."
        self.native_id.setText(text)
        self.history_status.setText(self.history_line(node))

    def refresh_source_items(self) -> None:
        node = self.active()
        old = selected_payload(self.history_list)
        self.history_list.clear()
        for src in self.turns.get(node.id, []):
            excerpt = " ".join(src.excerpt.split())[:85]
            add_item(self.history_list, f"{src.role} · {excerpt}", src)
            if src == old:
                self.history_list.setCurrentRow(self.history_list.count() - 1)
        if not self.history_list.currentItem() and self.history_list.count():
            self.history_list.setCurrentRow(self.history_list.count() - 1)

    def source_preview(self, *_):
        src = selected_payload(self.history_list)
        self.source_text.setPlainText(self.source_details(src) if src else "")

    @staticmethod
    def source_details(src: Source) -> str:
        return f"{src.role} · session {src.thread}\nTurn {src.turn}\nItem {src.item}\n\n{src.excerpt}"

    def fork_dialog(self) -> None:
        node, src = self.active(), selected_payload(self.history_list)
        if not node or not src:
            self.notify("Select a completed source turn first.")
            return
        title, ok = QtWidgets.QInputDialog.getText(self, "Historical Codex fork",
                                                   "New child title (workspace files remain shared)")
        if ok:
            self.fork_node(node, src, title)

    def fork_node(self, node: Node, source: Source, title: str, description: str = "") -> Operation | None:
        """Fork from a selected source item (Sources tab): the same path as Fork on a Timeline card."""
        if node.archived or not node.session or node.thread != source.thread or node.id in self.unavailable:
            self.notify("The selected source is not confirmed. Try again after Refresh history.")
            return None
        record = self.ledger.record_at(node.session.key, source.turn)
        if record is None:
            self.notify("The selected source is not confirmed. Try again after Refresh history.")
            return None
        return self.start_fork(node, record, title, description)

    def refresh_lists(self) -> None:
        self.refresh_source_items()
        self.refresh_checkpoints()
        self.refresh_artifacts()
        self.refresh_progress()

    def refresh_checkpoints(self) -> None:
        node = self.active()
        last = selected_payload(self.checkpoint_list)
        self.checkpoint_list.clear()
        for cp in node.checkpoints:
            add_item(self.checkpoint_list, f"{cp.review} · {cp.title}", cp.id)
            if cp.id == last:
                self.checkpoint_list.setCurrentRow(self.checkpoint_list.count() - 1)
        if not self.checkpoint_list.currentItem() and self.checkpoint_list.count():
            self.checkpoint_list.setCurrentRow(self.checkpoint_list.count() - 1)

    def active_checkpoint(self) -> Checkpoint | None:
        node = self.active()
        key = selected_payload(self.checkpoint_list)
        return next((cp for cp in node.checkpoints if cp.id == key), None) if node else None

    def checkpoint_preview(self, *_):
        cp = self.active_checkpoint()
        self.checkpoint_text.setPlainText(
            f"{cp.review} · {cp.origin}\n\n{cp.summary}\n\nFindings: {cp.findings}\n"
            f"Decisions: {cp.decisions}\nRequirements: {cp.requirements}\nOutstanding: {cp.outstanding}\n"
            f"Artifacts: {len(cp.artifact_ids)}\n\n{self.source_details(cp.source)}" if cp else "")

    def manual_checkpoint(self) -> None:
        node, source = self.active(), selected_payload(self.history_list)
        if not node or not source or node.id in self.unavailable:
            self.notify("Select a confirmed completed source item.")
            return
        self.checkpoint_dialog(node, Checkpoint(new_id(), "Checkpoint", "", source), fresh=True)

    def review_checkpoint(self) -> None:
        node, cp = self.active(), self.active_checkpoint()
        if node and cp:
            self.checkpoint_dialog(node, cp)

    def checkpoint_dialog(self, node: Node, cp: Checkpoint, *, fresh: bool = False) -> None:
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Edit checkpoint and review against its source")
        dialog.resize(660, 720)
        layout = QtWidgets.QFormLayout(dialog)
        source = editor("", 120)
        source.setReadOnly(True)
        source.setPlainText(self.source_details(cp.source))
        layout.addRow("Observed source", source)
        entries = {}
        for name in ("title", "summary", "findings", "decisions", "requirements", "outstanding"):
            field = QtWidgets.QLineEdit(cp.title) if name == "title" else editor("", 58)
            if name != "title":
                field.setPlainText(getattr(cp, name))
            entries[name] = field
            layout.addRow(name.capitalize(), field)
        review = QtWidgets.QComboBox()
        review.addItems(("Draft", "Accepted", "Rejected"))
        review.setCurrentText(cp.review)
        layout.addRow("Review", review)
        artifacts = QtWidgets.QListWidget()
        artifacts.setMaximumHeight(85)
        artifacts.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        for entry in node.artifacts:
            add_item(artifacts, entry.title, entry.id)
            artifacts.item(artifacts.count() - 1).setSelected(entry.id in cp.artifact_ids)
        layout.addRow("Attach artifacts", artifacts)
        layout.addRow(button("Save checkpoint", dialog.accept))
        if dialog.exec_():
            for name, field in entries.items():
                setattr(cp, name, field.text().strip() if name == "title" else field.toPlainText().strip())
            cp.title = cp.title or "Checkpoint"
            cp.review = review.currentText()
            cp.artifact_ids = [item.data(QtCore.Qt.UserRole) for item in artifacts.selectedItems()]
            if fresh:
                node.checkpoints.append(cp)
            self.persist()
            self.refresh_checkpoints()

    def draft_selected(self) -> None:
        node, source = self.active(), selected_payload(self.history_list)
        if node and source:
            self.start_checkpoint_job(node, source)
        else:
            self.notify("Select a completed source before drafting.")

    def start_checkpoint_job(self, node: Node, source: Source) -> Job | None:
        if not self.project.intelligence or not self.project.additional_usage:
            self.notify("Enable checkpoint drafting and allow account usage in Activity, or save a manual checkpoint."
                        if self.hosted else
                        "Enable both local intelligence and additional inference in Activity, or save a manual checkpoint.")
            return None
        if self.job_cancel is not None:
            self.notify("One intelligence job is already running for this project.")
            return None
        if node.archived or node.id in self.unavailable or source.thread != node.thread:
            self.notify("Cannot draft from an unavailable or archived source.")
            return None
        if any(j.node == node.id and j.source.turn == source.turn and j.status == "Completed" for j in self.project.jobs):
            self.notify("A checkpoint draft already exists for this boundary.")
            return None
        cancel = Event()
        self.job_cancel = cancel
        job = Job(new_id(), node.id, source, status="Running")
        self.project.jobs.append(job)
        self.persist()
        self.refresh_jobs()
        self.refresh_prompt()

        def finish(value, error):
            self.job_cancel = None
            if error is not None:
                job.status = "Cancelled" if cancel.is_set() and isinstance(error, Cancelled) else "Failed"
                job.error = plain(error)
                self.notify(f"Checkpoint {job.status.lower()}: {job.error}")
            elif cancel.is_set():
                job.status = "Cancelled"
                self.notify("Cancelled; no draft was kept.")
            else:
                draft, job.usage, job.duration = value
                draft["title"] = draft["title"].strip() or "Generated checkpoint"
                node.checkpoints.append(Checkpoint(id=new_id(), source=source, **draft, origin="Native fork draft"))
                job.status = "Completed"
                self.notify("Draft checkpoint available for review. No native parent turn was sent.")
            self.persist()
            self.refresh_jobs()
            self.refresh_prompt()
            if self.active() == node:
                self.refresh_checkpoints()

        self.submit(lambda: background_checkpoint(self.runtime, source, node.cwd, cancel), finish)
        return job

    def refresh_jobs(self) -> None:
        self.jobs_list.clear()
        for job in reversed(self.project.jobs):
            name = self.project.nodes[job.node].title
            usage = (f"input {job.usage.get('inputTokens', '?')}, cached {job.usage.get('cachedInputTokens', '?')}, "
                     f"output {job.usage.get('outputTokens', '?')}") if job.usage else "usage unavailable"
            duration = f" · {job.duration:.2f} s" if job.duration is not None else ""
            line = f"{job.status} · {name}{duration}\n{usage}\n{job.version} · cutoff {job.source.turn}"
            if job.error:
                line += "\n" + job.error
            add_item(self.jobs_list, line, job.id)

    def cancel_job(self) -> None:
        if self.job_cancel:
            self.job_cancel.set()
            self.notify("Cancellation requested. The owned metadata process will close if interrupt cannot be acknowledged.")
        else:
            self.notify("No job is running.")

    def save_project_options(self) -> None:
        self.project.intelligence = self.enable_intelligence.isChecked()
        self.project.additional_usage = self.allow_usage.isChecked()
        self.persist()

    def save_node_options(self) -> None:
        node = self.active()
        if node and not self.loading:
            node.on_completion = self.on_completion.isChecked()
            node.prepare_handoff = self.prepare_handoff.isChecked()
            self.persist()

    def capture_output(self) -> None:
        node, src = self.active(), selected_payload(self.history_list)
        if not node or not src or src.role != "Assistant":
            self.notify("Select an assistant output. A reference does not prove that the agent wrote a file.")
            return
        artifact = self.add_captured_output(node, src)
        self.notify(f"Captured: {artifact.title}")

    def add_captured_output(self, node: Node, source: Source) -> Artifact:
        if source.thread != node.thread or source.role != "Assistant" or source not in self.turns.get(node.id, []):
            raise ValueError("Select an observed assistant output belonging to this node.")
        item = Artifact(new_id(), "Captured Codex output", node.id, "Captured response", source.excerpt, source,
                        sha(source.excerpt), timestamp())
        node.artifacts.append(item)
        self.persist()
        self.refresh_artifacts()
        return item

    def add_file(self) -> None:
        node = self.active()
        if not node:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select a text file in the disposable Git workspace",
                                                       str(WORKSPACE), options=QtWidgets.QFileDialog.DontUseNativeDialog)
        if not path:
            return
        try:
            relative = Path(path).relative_to(WORKSPACE)
            text = read_workspace_text(WORKSPACE, relative)
        except (ValueError, OSError, UnicodeError) as error:
            self.notify(f"Cannot capture file: {error}")
            return
        node.artifacts.append(Artifact(new_id(), relative.name, node.id, "Workspace text file reference",
                                       str(relative), None, sha(text), timestamp()))
        self.persist()
        self.refresh_artifacts()

    def active_artifact(self) -> Artifact | None:
        key = selected_payload(self.artifact_list)
        return next((a for node in self.project.nodes.values() for a in node.artifacts if a.id == key), None)

    def refresh_artifacts(self) -> None:
        node = self.active()
        if not node:
            return
        selected = selected_payload(self.artifact_list)
        self.artifact_list.clear()
        child_artifacts = [a for child in self.project.nodes.values() if child.parent == node.id for a in child.artifacts]
        items = node.artifacts + child_artifacts
        for entry in sorted(items, key=lambda a: not a.pinned):
            add_item(self.artifact_list, f"{'Pinned · ' if entry.pinned else ''}{entry.title} · "
                     f"{self.project.nodes[entry.node].title} · {entry.review}", entry.id)
            if selected == entry.id:
                self.artifact_list.setCurrentRow(self.artifact_list.count() - 1)
        if not self.artifact_list.currentItem() and items:
            self.artifact_list.setCurrentRow(0)

    def artifact_preview(self, *_) -> None:
        entry = self.active_artifact()
        self.artifact_text.setPlainText(
            f"{entry.kind} · {entry.review}\nCaptured {entry.captured}\nSHA-256 (captured text): {entry.hash}\n\n"
            + (self.source_details(entry.source) if entry.source else entry.value) if entry else "")

    def pin_artifact(self) -> None:
        entry = self.active_artifact()
        if entry:
            entry.pinned = not entry.pinned
            self.persist()
            self.refresh_artifacts()

    def approve_artifact(self) -> None:
        entry = self.active_artifact()
        if entry:
            entry.review = "Reviewed"
            self.persist()
            self.refresh_artifacts()

    def open_artifact(self) -> None:
        entry = self.active_artifact()
        if not entry:
            return
        try:
            text = read_workspace_text(WORKSPACE, Path(entry.value)) if entry.source is None else entry.value
        except (OSError, ValueError, UnicodeError) as error:
            self.notify(f"Artifact unavailable: {error}")
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(entry.title)
        dialog.resize(620, 420)
        layout = QtWidgets.QVBoxLayout(dialog)
        if sha(text) != entry.hash:
            layout.addWidget(label("File changed since it was captured. This is the current copy, not a snapshot."))
        content = editor("")
        content.setReadOnly(True)
        content.setPlainText(text)
        layout.addWidget(content)
        dialog.exec_()

    def refresh_progress(self) -> None:
        node = self.active()
        if not node:
            return
        children = [n for n in self.project.nodes.values() if n.parent == node.id and not n.archived]
        self.progress_label.setText(f"{sum(n.task_state == 'Completed' for n in children)} of {len(children)} child tasks "
                                    f"complete · {sum(n.task_state == 'In progress' for n in children)} active · "
                                    f"{sum(n.task_state == 'Blocked' for n in children)} blocked\n"
                                    "Runtime completion is not task completion; no test result is inferred.")
        previous = selected_payload(self.knowledge_list)
        self.knowledge_list.clear()
        for scope, entries in (("Outgoing", node.handoffs), ("Parent knowledge", node.knowledge)):
            for finding in entries:
                add_item(self.knowledge_list, f"{scope} · {finding.state}\n{finding.key}: {finding.value}",
                         (scope, finding.id))
                if previous == (scope, finding.id):
                    self.knowledge_list.setCurrentRow(self.knowledge_list.count() - 1)
        if not self.knowledge_list.currentItem() and self.knowledge_list.count():
            self.knowledge_list.setCurrentRow(0)

    def set_task_state(self, status: str) -> None:
        node = self.active()
        if not node or self.loading:
            return
        completed_now = self.project.complete(node, status)
        self.persist()
        self.rebuild_tree()
        self.refresh_progress()
        if not completed_now:
            return
        entries = self.turns.get(node.id, [])
        if node.on_completion and entries:
            self.start_checkpoint_job(node, entries[-1])
        if node.prepare_handoff and node.parent:
            cp = next((c for c in reversed(node.checkpoints) if c.review == "Accepted"), None)
            if cp:
                self.prepare_handoff_from(node, cp)
            else:
                self.notify("Review a checkpoint before preparing a handoff. No native turn was sent.")

    def set_verification(self, status: str) -> None:
        node = self.active()
        if node and not self.loading:
            node.verification = status
            self.persist()

    def handoff_dialog(self) -> None:
        node, checkpoint = self.active(), self.active_checkpoint()
        if not node or not checkpoint:
            self.notify("Select a reviewed checkpoint.")
            return
        if node.task_state != "Completed" or not node.parent or checkpoint.review != "Accepted":
            self.notify("Mark a child task complete and accept its source checkpoint first.")
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Prepare local handoff for review")
        layout = QtWidgets.QFormLayout(dialog)
        key = QtWidgets.QLineEdit(checkpoint.title)
        value = editor("", 130)
        value.setPlainText(checkpoint.findings or checkpoint.requirements or checkpoint.decisions)
        layout.addRow("Fact key (used to detect conflicts)", key)
        layout.addRow("Reviewed value", value)
        layout.addRow(button("Prepare", dialog.accept))
        if dialog.exec_():
            try:
                self.project.handoff(node, checkpoint, key.text(), value.toPlainText())
                self.persist()
                self.refresh_progress()
            except ValueError as error:
                self.notify(str(error))

    def prepare_handoff_from(self, node: Node, cp: Checkpoint) -> None:
        try:
            self.project.handoff(node, cp, cp.title, cp.findings or cp.requirements or cp.decisions)
            self.persist()
            self.refresh_progress()
        except ValueError as error:
            self.notify(f"No handoff prepared: {error}")

    def active_finding(self) -> tuple[str | None, Finding | None]:
        node, selection = self.active(), selected_payload(self.knowledge_list)
        if not node or not selection:
            return None, None
        scope, identifier = selection
        entries = node.handoffs if scope == "Outgoing" else node.knowledge
        return scope, next((f for f in entries if f.id == identifier), None)

    def knowledge_preview(self, *_):
        _, finding = self.active_finding()
        self.knowledge_text.setPlainText(
            f"{finding.state} · {finding.key}: {finding.value}\n"
            f"Outstanding: {finding.outstanding or 'None recorded'}\nArtifacts: {len(finding.artifacts)}\n\n"
            f"{self.source_details(finding.source)}" if finding else "")

    def publish_selected(self) -> None:
        node = self.active()
        scope, finding = self.active_finding()
        if not node or scope != "Outgoing" or not finding:
            self.notify("Select a prepared outgoing handoff.")
            return
        confirm = QtWidgets.QMessageBox.question(self, "Publish reviewed fact locally",
            f"Publish to ContextTree parent knowledge only?\n\n{finding.key}: {finding.value}\n\n"
            "The native parent conversation will not be changed.")
        if confirm == QtWidgets.QMessageBox.Yes:
            try:
                published = self.project.publish(node, finding)
                self.persist()
                self.refresh_progress()
                self.notify(f"Published locally as {published.state}. No Codex turn was submitted.")
            except ValueError as error:
                self.notify(str(error))

    def resolve_selected(self) -> None:
        node = self.active()
        scope, finding = self.active_finding()
        if not node or scope != "Parent knowledge" or not finding or finding.state != "Conflict":
            self.notify("Select a conflict in this parent's knowledge.")
            return
        choice, accepted = QtWidgets.QInputDialog.getItem(self, "Resolve conflict", "Resolution",
                                                        ("Keep existing decision", "Accept selected alternative"), editable=False)
        if accepted:
            self.project.resolve(node, finding, choice == "Accept selected alternative")
            self.persist()
            self.refresh_progress()

    def use_knowledge(self) -> None:
        node = self.active()
        scope, finding = self.active_finding()
        if not node or scope != "Parent knowledge" or not finding or finding.state != "Accepted":
            self.notify("Select an accepted fact. Conflicts are not delivered.")
            return
        if not any(f.id == finding.id for f in node.context):
            node.context.append(Finding(**vars(finding)))
            self.persist()
        self.refresh_prompt()
        self.select_tab("Prompt")

    def closeEvent(self, event) -> None:
        self.commit_preview()
        self.save_layout()
        self.closing = True
        self.timer.stop()
        self.signal_timer.stop()
        if self.signals_panel is not None:
            self.signals_panel.close()
        self.reconciler.close()
        self.persist()
        self.persist_ledger()
        if self.job_cancel:
            self.job_cancel.set()
        self.runtime.closed.set()
        for node in list(self.terminals):
            self.remove_terminal(node)
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.reader.shutdown(wait=True, cancel_futures=True)
        self.runtime.close()
        self.x11.close()
        super().closeEvent(event)
