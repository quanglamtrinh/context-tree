"""Deterministic Workspace orchestration tests (S1 WP3–WP5). Offscreen Qt, fake runtime, synthetic history.

No provider process, terminal or model is started: history reads and provider outcomes are supplied by the test.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
import tempfile
import threading
import time
import traceback
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5 import QtCore, QtWidgets  # noqa: E402

from contexttree import codex, composer, ui  # noqa: E402
from contexttree.ledger import HistoryRead, Ledger  # noqa: E402
from contexttree.project import Project, Suggestion, load  # noqa: E402
from contexttree.prompting import internal_text  # noqa: E402
from contexttree.runtime import DESCRIPTION, Cancelled, RuntimeFailure  # noqa: E402
from tests.test_ledger import conversation, uid  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
SLOT_ERRORS: list[str] = []


def record_slot_error(kind, value, trace):
    SLOT_ERRORS.append("".join(traceback.format_exception(kind, value, trace)))


sys.excepthook = record_slot_error
REAL_RECONCILE = ui.Workspace.reconcile_operation
REAL_RUN_OPERATION = ui.Workspace.run_operation


class FakeX11:
    def child(self, parent):
        return None

    def resize(self, *args):
        pass

    def focus(self, *args):
        pass

    def close(self):
        pass


class FakeRuntime:
    description = DESCRIPTION

    def __init__(self, root: Path):
        self.root, self.closed = root, threading.Event()

    def prepare(self, node_id: str) -> str:
        (self.root / "workspace" / ".sessions" / node_id).mkdir(parents=True, exist_ok=True)
        return f"/work/.sessions/{node_id}"

    def close(self):
        pass


def pump(predicate=lambda: False, seconds: float = 3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        APP.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        root = Path(self.work.name)
        self.root = root
        (root / "workspace" / ".sessions").mkdir(parents=True)
        self.reads: dict[str, HistoryRead] = {}
        self.operations = []

        def run_round(runtime, targets):
            results = []
            for target in targets:
                read = self.reads.get(target.session) if target.session else None
                results.append(codex.RoundResult(target, read, listing_complete=True,
                                                 candidates=[] if target.discover else None))
            return results

        patches = [mock.patch.object(ui, "X11", FakeX11), mock.patch.object(ui, "STATE", root),
                   mock.patch.object(ui, "WORKSPACE", root / "workspace"),
                   mock.patch.object(codex, "run_round", run_round),
                   mock.patch.object(ui, "workspace_state", lambda: {"kind": "unborn", "revision": None,
                                                                     "dirty": True}),
                   mock.patch.object(ui.Workspace, "open_active", lambda self, explicit=False: None),
                   mock.patch.object(ui.Workspace, "run_operation", lambda self, op: self_ops.append(
                       (op, load(root / "project.json").operation(op.id)))),
                   mock.patch.object(ui.Workspace, "reconcile_operation",
                                     lambda self, op, select=True: self_reconciles.append(op))]
        self_ops, self_reconciles = self.operations, []
        self.reconciles = self_reconciles
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.project = Project()
        self.node = self.project.create("Root")
        self.session = uid()
        self.project.bind(self.node, self.session)
        self.turns = conversation(3)
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns])
        self.window = ui.Workspace(FakeRuntime(root), self.project, Ledger())
        self.addCleanup(self.close)
        self.window.asked = []
        self.window.ask = lambda title, text: (self.window.asked.append(title), True)[1]
        self.assertTrue(pump(lambda: self.node.id not in self.window.inflight and self.window.turns.get(self.node.id)))

    def close(self):
        errors, SLOT_ERRORS[:] = list(SLOT_ERRORS), []
        self.assertEqual(errors, [], "an event handler raised")
        self.window.closing = True
        self.window.timer.stop()
        self.window.reconciler.close()
        self.window.executor.shutdown(wait=True)
        self.window.reader.shutdown(wait=True)
        self.window.deleteLater()
        self.work.cleanup()

    def record(self, index):
        return self.window.ledger.record_at(self.node.session.key, self.turns[index]["id"])

    def test_save_creates_only_a_backlog_item_and_start_is_idempotent(self):
        item = self.window.save_for_later(self.node, self.record(1), "Edge cases", "Clock skew.")
        self.assertEqual((item.state, item.origin, item.boundary["ordinal"]), ("saved", "from_turn", 2))
        self.assertEqual((self.operations, len(self.project.nodes)), ([], 1), "Save creates no session or fork")
        self.assertTrue(pump(lambda: item.workspace is not None))
        self.window.show_backlog(item.id)
        self.assertEqual(self.window.backlog_button.text(), "Saved for Later (1)")
        self.assertIn("saved", self.window.backlog_page.views[item.id].staleness)
        self.window.backlog_start(item.id)
        [(op, on_disk)] = self.operations
        self.assertEqual((item.state, op.state, op.kind), ("start_pending", "pending", "start"))
        self.assertEqual((on_disk.state, on_disk.cwd), ("pending", op.cwd), "persisted before the provider call")
        self.window.backlog_start(item.id)
        self.assertEqual(len(self.operations), 1, "a second Start while pending does not call the provider")
        fork = uid()
        self.reads[fork] = HistoryRead(codex.ref(fork), True, [codex.observe_turn(t) for t in self.turns[:2]])
        self.window.complete_operation(op, fork, self.reads[self.session], self.reads[fork])
        child = self.project.nodes[op.child]
        self.assertEqual((item.state, item.node, child.thread, child.parent), ("started", child.id, fork,
                                                                                self.node.id))
        # CW: the child's objective is the task's description; its first draft's intent is the prepared first
        # instruction, unchanged.
        self.assertEqual(child.objective, "Clock skew.")
        self.assertTrue(child.intent.startswith("Edge cases"))
        self.assertIn("saved for later on", child.intent)
        self.assertEqual(self.window.ready_receipt(child).text, child.intent)
        self.assertEqual(child.ready.case, "started")
        self.assertEqual(internal_text(self.window.ready_receipt(child).text), [], "S1.5 output contract")
        rows = self.window.timeline_model(child).rows
        self.assertEqual([r.inherited for r in rows], [True, True])
        self.window.backlog_start(item.id)
        self.assertEqual((len(self.operations), self.window.active().id), (1, child.id), "Start opens the node")

    def test_refusal_returns_the_item_and_offers_a_fresh_child(self):
        item = self.window.save_for_later(self.node, self.record(1), "Edge cases")
        self.window.backlog_start(item.id)
        [(op, _)] = self.operations
        self.window.refuse_operation(op, "source_archived", "The source conversation is archived.")
        self.assertEqual((item.state, item.refusal["code"], op.state), ("saved", "source_archived", "refused"))
        self.window.select_node(self.node.id)
        self.assertTrue(self.window.op_fresh_button.isVisibleTo(self.window))
        child = self.window.start_fresh_child(self.node, self.record(1), item.boundary, item.title, item=item)
        self.assertEqual((child.origin.kind, child.session, item.state), ("fresh_child", None, "started"))
        self.assertEqual(child.objective, item.title)
        self.assertIn("No earlier conversation history is available", child.intent)
        self.assertIn("> You: turn 2", child.intent)
        self.assertEqual(child.ready.case, "fresh_child")
        self.assertEqual(internal_text(self.window.ready_receipt(child).text), [], "S1.5 output contract")

    def test_fresh_child_initializes_an_explicit_objective_without_replacing_its_intent(self):
        child = self.window.start_fresh_child(
            self.node, self.record(1), {"ordinal": 2}, "Edge cases", "  Inspect clock skew.  ")
        self.assertEqual(child.objective, "Inspect clock skew.")
        self.assertIn("No earlier conversation history is available", child.intent)
        self.assertEqual(child.ready.case, "fresh_child")
        self.assertEqual(self.project.current(child).text, child.intent)

    def test_unknown_outcome_is_reconciled_not_retried(self):
        source = self.session
        outcomes = []
        real_submit = self.window.submit

        def submit(work, callback, executor=None):
            if executor is not None or work is ui.workspace_state:
                return real_submit(work, callback, executor)
            callback(*outcomes.pop(0))

        self.window.submit = submit
        self.window.reconcile_operation = lambda op, select=True: REAL_RECONCILE(self.window, op, select=select)
        self.window.run_operation = lambda op: REAL_RUN_OPERATION(self.window, op)
        cases = []
        for listing in ((True, [(uid(), source)]), (True, []), (False, [(uid(), None)])):
            item = self.window.save_for_later(self.node, self.record(0), "First")
            outcomes += [(None, TimeoutError("synthetic: the call ended without an answer")), (listing, None)]
            op = self.window.begin_operation("start", self.node, item.boundary, item.title, "", item)
            cases.append((item, op, listing))
        (done_item, done_op, done_listing), (gone_item, gone_op, _), (open_item, open_op, open_listing) = cases
        self.assertEqual((done_op.state, done_op.session), ("completed", done_listing[1][0][0]))
        self.assertEqual(done_item.state, "started")
        self.assertEqual(self.project.nodes[done_op.child].thread, done_op.session)
        self.assertEqual((gone_op.state, gone_item.state, gone_item.refusal["code"]), ("not_created", "saved",
                                                                                      "not_created"))
        self.assertEqual((open_op.state, open_op.candidates, open_item.state),
                         ("recovery", [open_listing[1][0][0]], "start_pending"))
        self.assertEqual(len(self.project.operations), 3, "no operation was retried")
        self.window.operation_leave(open_op)
        self.assertEqual((open_op.state, open_item.state, open_item.refusal["code"]), ("left", "saved", "left"))

    def test_card_buttons_survive_the_re_render_they_cause(self):
        self.window.select_node(self.node.id)
        self.window.select_tab("Timeline")
        self.window.refresh_timeline()
        record = self.record(1)
        card = self.window.timeline.card(record.id)
        card.save_button.click()
        card.form_title.setText("From the card")
        card.form_submit.click()
        self.assertTrue(pump(lambda: any(i.title == "From the card" for i in self.project.backlog)))
        pump(seconds=0.3)
        new_card = self.window.timeline.card(record.id)
        self.assertIsNot(new_card, card)
        labels = new_card.marker_texts()
        self.assertTrue(any(text.startswith("Saved here → From the card") for text in labels), labels)

    def test_a_build_attaches_to_its_node_after_a_switch_and_is_never_retried(self):
        other = self.project.create("Other", objective="Other task.")
        self.node.intent = "Fix incorrect support status for unsupported methods."
        release, calls = threading.Event(), []
        built = json.dumps({"prompt": "Trace the support-status calculation, find the failure mechanism, then fix "
                                      "it with the smallest correction."})

        def fake_run_job(runtime, node_id, request, schema, cancel, limits, **_):
            calls.append(node_id)
            release.wait(5)
            if cancel.is_set():
                raise Cancelled("Cancelled.")
            if len(calls) == 1:
                return composer.JobOutput(built, 40, limits.output_tokens, 1.0, "fresh")
            raise RuntimeFailure("The draft attempted a tool or returned an unsupported item.")

        with mock.patch.object(ui, "run_job", fake_run_job):
            self.window.select_node(self.node.id)
            self.window.start_build()
            self.assertEqual(self.window.composer_pending, (self.node.id, "build"))
            self.window.select_node(other.id)
            release.set()
            self.assertTrue(pump(lambda: self.window.composer_pending is None))
            self.assertEqual(self.project.current(self.node).kind, "built")
            self.assertIsNone(self.project.current(other), "the result attaches to the node it was started for")
            self.assertEqual(self.window.last_outcome[self.node.id].result, "accepted")
            self.window.select_node(self.node.id)
            before = (list(self.node.receipts), self.node.revision)
            release.clear()
            self.window.start_build()
            release.set()
            self.assertTrue(pump(lambda: self.window.composer_pending is None))
            self.assertEqual(self.window.last_outcome[self.node.id].result, "failed")
            pump(seconds=0.3)
            self.assertEqual(len(calls), 2, "no automatic retry")
            self.assertEqual((list(self.node.receipts), self.node.revision), before)
            self.assertFalse(self.window.retry_button.isHidden(), "Retry is offered, not run")
            release.clear()
            self.window.start_build()
            self.window.cancel_job()
            release.set()
            self.assertTrue(pump(lambda: self.window.composer_pending is None))
            self.assertEqual(self.window.last_outcome[self.node.id].result, "cancelled")
            self.assertEqual((list(self.node.receipts), self.node.revision), before)

    def test_preview_copy_edit_and_restore_follow_the_revision(self):
        clipboard = QtWidgets.QApplication.clipboard()
        self.node.intent = "Fix incorrect support status for unsupported methods."
        self.window.select_node(self.node.id)
        self.assertEqual(self.window.intent.toPlainText(), self.node.intent)
        self.window.assemble_manually()
        assembled = self.project.current(self.node)
        self.assertEqual(self.window.preview.toPlainText(), assembled.text)
        self.assertFalse(self.window.preview.isReadOnly())
        self.assertEqual(self.window.receipt_status.text(), "Not copied yet.")
        self.window.copy_prepared()
        self.assertEqual(clipboard.text(), self.window.preview.toPlainText())
        self.assertEqual((assembled.copied, assembled.snapshot["intent"], assembled.snapshot["produced"]),
                         (clipboard.text(), self.node.intent, "assembled"), "a snapshot is made at Copy")
        self.assertEqual(self.window.receipt_status.text(), "Prepared, not seen in the conversation yet.")
        self.window.preview.setPlainText(assembled.text + "\n\nKeep the change small.")
        self.window.capture_draft()
        self.assertEqual(self.window.preview.toPlainText(), assembled.text + "\n\nKeep the change small.",
                         "a refresh does not overwrite an edit in progress")
        self.window.copy_prepared()
        edited = self.project.current(self.node)
        self.assertEqual((edited.kind, edited.text, clipboard.text()),
                         ("edited", assembled.text + "\n\nKeep the change small.", edited.text))
        self.window.mark_sent()
        self.assertEqual((edited.state, assembled.state), ("Delivered (user reported)", "Prepared"),
                         "the receipt follows the revision that was sent")
        self.window.restore_previous()
        self.assertEqual(self.window.preview.toPlainText(), assembled.text)
        self.window.copy_prepared()
        self.assertEqual(clipboard.text(), assembled.text)
        self.window.intent.setPlainText("Changed intent.")
        self.assertEqual(self.node.intent, "Changed intent.")
        self.assertFalse(self.window.copy_prompt_button.isEnabled(), "stale revisions cannot be copied")
        self.assertIn("changed since it was prepared", self.window.revision_note.text())

    def test_the_header_reads_the_runtime_description(self):
        self.assertEqual(self.window.runtime_line.text(),
                         "Native agent: Codex · offline local runtime · model Qwen3-0.6B")
        self.assertIn("limited by this small local model", self.window.runtime_note.text())
        other = ui.Workspace(type("R", (FakeRuntime,), {"description": dataclasses.replace(
            DESCRIPTION, provider="Agent X", kind="connected", model_label="Model Y")})(self.root), Project(),
                             Ledger())
        self.assertEqual(other.runtime_line.text(), "Native agent: Agent X · connected local runtime · model Model Y")
        self.assertEqual(other.windowTitle(), "ContextTree | Native Agent X workspace")
        other.closing = True
        other.timer.stop()
        other.reconciler.close()
        other.executor.shutdown(wait=True)
        other.reader.shutdown(wait=True)
        other.deleteLater()

    def test_the_prompt_tab_fits_its_panel_without_horizontal_scrolling(self):
        self.project.replace_suggestions(self.node, [Suggestion(
            "Ensure the solution does not exceed the scope of the task", "A proposed value " * 6, "proposed", None,
            "A long reason that has to wrap inside the panel rather than widen it. " * 3)])
        self.project.fields = [ui.Field("A project default with a long name", "A long default value " * 8)]
        self.node.fields = [ui.Field("An earlier field", "An earlier value that is long " * 6)]
        self.window.resize(1470, 920)
        self.window.show()
        self.window.select_node(self.node.id)
        self.window.select_tab("Prompt")
        pump(seconds=0.2)
        content = self.window.prompt_scroll.widget()
        self.assertLessEqual(content.minimumSizeHint().width(), self.window.prompt_scroll.viewport().width())

    def test_density_refinements(self):
        window = self.window
        self.assertEqual([window.tabs.tabText(i) for i in range(window.tabs.count())][:2], ["Timeline", "Prompt"])
        self.assertFalse(window.tabs.usesScrollButtons(), "every tab is reachable without scrolling the tab bar")
        self.assertEqual(window.tabs.tabText(window.tabs.count() - 1), "More")
        self.assertEqual([window.more_tabs.tabText(i) for i in range(window.more_tabs.count())], ["Sources", "Activity"])
        window.select_tab("Sources")
        self.assertIs(window.tabs.currentWidget(), window.more_tabs)
        long_title = "A node with a long title that the session tree should show before its status"
        node = self.project.create(long_title)
        window.rebuild_tree()
        item = next(window.tree.topLevelItem(i) for i in range(window.tree.topLevelItemCount())
                    if window.tree.topLevelItem(i).data(0, QtCore.Qt.UserRole) == node.id)
        self.assertEqual((item.text(0), item.data(0, ui.STATUS_ROLE)), (long_title, "Planned"))
        self.assertIn(long_title, item.toolTip(0))
        self.assertIsInstance(window.tree.itemDelegate(), ui.NodeRowDelegate)
        window.resize(1470, 920)
        window.show()
        pump(seconds=0.2)
        window.tree.viewport().grab()  # paints every row through the delegate
        window.select_node(self.node.id)
        self.assertNotIn("\n", window.native_status.text(), "one status line")
        self.assertTrue(window.native_id.isHidden(), "identifiers are behind Session details")
        window.native_ids_toggle.setChecked(True)
        self.assertFalse(window.native_id.isHidden())
        self.assertIn(self.session, window.native_id.text())
        self.assertTrue(any(b.text() == "Project name && defaults" for b in window.findChildren(QtWidgets.QPushButton)))
        window.split.setSizes([300, 450, 720])
        window.save_layout()
        self.assertEqual(ui.saved_layout(self.root), window.split.sizes())
        (self.root / "layout.json").write_text("not json")
        self.assertIsNone(ui.saved_layout(self.root))

    def test_archive_restore_and_backlog_count(self):
        item = self.window.save_for_later(self.node, self.record(2), "Later")
        self.window.backlog_archive(item.id)
        self.assertEqual((item.state, self.window.backlog_button.text()), ("archived", "Saved for Later (0)"))
        self.window.backlog_archive(item.id)
        self.assertEqual(item.state, "saved")

    def test_fork_validates_and_records_the_operation_before_the_provider_call(self):
        open_turn = conversation(1, "running")[0]
        open_turn["status"], open_turn["completedAt"] = "interrupted", None
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns + [open_turn]])
        self.window.refresh_active()
        self.assertTrue(pump(lambda: self.window.ledger.record_at(self.node.session.key, open_turn["id"])))
        running = self.window.ledger.record_at(self.node.session.key, open_turn["id"])
        self.assertIsNone(self.window.start_fork(self.node, running, "Too early"), "an open turn cannot be forked")
        op = self.window.start_fork(self.node, self.record(2), "Alternative", "Try 30 s.")
        self.assertIsNotNone(op)
        self.assertEqual([entry[0] for entry in self.operations], [op])
        self.assertEqual(self.operations[0][1].state, "pending")
        self.assertIsNone(self.window.start_fork(self.node, self.record(2), "Again"), "one pending fork per turn")
        self.assertEqual(self.project.operations, [op], "the operation is persisted before the provider is called")

    def test_possible_mismatch_pauses_copy_and_lists_candidates(self):
        self.node.intent = "Check expiry."
        receipt = self.project.prepare_receipt(self.node, started=True)
        self.window.select_node(self.node.id)
        candidate = {"session": uid(), "cwd": self.node.cwd, "first_message": "new topic", "started": 1000,
                     "turns": 1, "open_turn": False, "forked_from": None}
        ui.merge_candidates(self.node, [candidate], "t", set())
        with mock.patch.object(ui.Workspace, "live", lambda self, node_id: True):
            self.window.refresh_identity()
            self.window.refresh_prompt()
            self.assertTrue(self.window.identity.isVisibleTo(self.window))
            self.assertEqual(self.window.identity_text.text(), ui.MISMATCH_TEXT)
            self.assertFalse(self.window.copy_prompt_button.isEnabled())
            QtWidgets.QApplication.clipboard().setText("unchanged")
            self.window.copy_prepared()
            self.assertEqual(QtWidgets.QApplication.clipboard().text(), "unchanged")
            self.assertEqual(self.node.thread, self.session, "nothing is rebound")
            self.window.candidate_list.setCurrentRow(0)
            self.window.adopt_selected()
        adopted = next(n for n in self.project.nodes.values() if n.origin.kind == "adopted")
        self.assertEqual((adopted.thread, adopted.parent, adopted.cwd), (candidate["session"], None, self.node.cwd))
        self.assertEqual(self.window.asked, ["Close the terminal?"])
        self.assertEqual(receipt.state, "Prepared")

    def test_quick_capture_is_approximate_and_works_while_the_agent_works(self):
        running = conversation(1, "running")[0]
        running["status"], running["completedAt"] = "interrupted", None
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns + [running]])
        self.window.refresh_active()
        self.assertTrue(pump(lambda: self.window.ledger.record_at(self.node.session.key, running["id"])))
        self.window.select_node(self.node.id)
        self.assertTrue(self.window.capture_box.isEnabled())
        self.assertIn("approximate", self.window.capture_note.text())
        self.window.capture_title.setText("Check the clock skew")
        self.window.capture_button.click()
        [item] = self.project.backlog
        self.assertEqual((item.origin, item.boundary["precision"], item.boundary["anchor"], item.boundary["ordinal"]),
                         ("node_level", "approximate", self.turns[2]["id"], 3), "the last finished turn")
        self.assertEqual(self.window.capture_title.text(), "", "the field clears after a capture")
        self.assertIn("approximate", self.window.statusBar().currentMessage())
        self.assertEqual((self.operations, len(self.project.nodes), self.project.jobs), ([], 1, []),
                         "no session, fork or inference")
        self.assertEqual(self.window.markers_for(self.node.session.key)[self.turns[2]["id"]],
                         [("saved", "Captured near here (approximate) → Check the clock skew (saved)", item.id)])
        view = self.window.item_view(item, datetime.now().astimezone())
        self.assertTrue(view.origin.startswith("Quick capture") and "approximate" in view.origin, view.origin)
        self.assertIsNone(self.window.quick_capture(self.node, "  "), "a title is required")
        self.window.backlog_start(item.id)
        [(op, _)] = self.operations
        self.assertEqual(op.boundary["precision"], "approximate")
        self.window.complete_operation(op, uid())
        self.assertIn("an approximate point", self.project.nodes[op.child].intent)

        other = self.project.create("Busy only")
        other_session = uid()
        self.project.bind(other, other_session)
        busy = conversation(1, "busy")[0]
        busy["status"], busy["completedAt"] = "interrupted", None
        self.reads[other_session] = HistoryRead(codex.ref(other_session), True, [codex.observe_turn(busy)])
        self.window.observe(other)
        self.assertTrue(pump(lambda: self.window.ledger.record_at(other.session.key, busy["id"])))
        self.assertIsNone(self.window.quick_capture(other, "Too early"))
        self.assertIn("needs a finished turn", self.window.statusBar().currentMessage())
        self.window.select_node(self.node.id)
        self.window.archive()
        self.assertFalse(self.window.capture_box.isEnabled(), "an archived node offers no capture")
        self.assertIsNone(self.window.quick_capture(self.node, "Archived"))
        self.window.archive()
        self.assertTrue(self.window.capture_box.isEnabled())
        self.assertEqual(len(self.project.backlog), 1)

    def test_checkpoint_marker_stores_a_title_and_the_boundary_only(self):
        self.window.select_node(self.node.id)
        self.window.select_tab("Timeline")
        self.window.refresh_timeline()
        record = self.record(1)
        card = self.window.timeline.card(record.id)
        card.checkpoint_button.click()
        self.assertFalse(card.form_description.isVisibleTo(card), "a checkpoint marker has no brief")
        card.form_title.setText("Parser settled")
        card.form_submit.click()
        self.assertTrue(pump(lambda: self.node.checkpoints))
        [checkpoint] = self.node.checkpoints
        self.assertEqual((checkpoint.title, checkpoint.summary, checkpoint.findings, checkpoint.review,
                          checkpoint.origin), ("Parser settled", "", "", "Draft", "Timeline marker"))
        self.assertEqual((checkpoint.source.thread, checkpoint.source.turn, checkpoint.source.role,
                          checkpoint.source.item), (self.session, record.anchor, "Assistant",
                                                    record.agent_result.anchor))
        self.assertEqual((self.project.jobs, self.operations), ([], []), "no inference and no provider call")
        self.assertEqual(self.window.checkpoint_list.item(0).text(), "Draft · Parser settled")
        self.assertIn(("checkpoint", "Checkpoint · Parser settled", f"{self.node.id}:{checkpoint.id}"),
                      self.window.markers_for(self.node.session.key)[record.anchor])
        pump(seconds=0.3)
        outline = self.window.timeline.outline
        first = outline.topLevelItem(0)
        self.assertEqual((first.text(0), first.isExpanded(), first.childCount()),
                         ("Checkpoint · Parser settled · turns 1–2", False, 2))
        self.assertEqual(outline.topLevelItem(1).child(0).text(0)[:2], "#3", "turns after it show normally")
        item = self.window.save_for_later(self.node, self.record(2), "Later")
        self.assertEqual(item.checkpoints, [checkpoint.id], "a saved task links the checkpoint before it")
        running = conversation(1, "running")[0]
        running["status"], running["completedAt"] = "interrupted", None
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns + [running]])
        self.window.refresh_active()
        self.assertTrue(pump(lambda: self.window.ledger.record_at(self.node.session.key, running["id"])))
        open_record = self.window.ledger.record_at(self.node.session.key, running["id"])
        self.assertIsNone(self.window.mark_checkpoint(self.node, open_record, "Too early"))
        self.assertIsNone(self.window.mark_checkpoint(self.node, self.record(2), " "), "a title is required")
        self.assertEqual(len(self.node.checkpoints), 1)


if __name__ == "__main__":
    unittest.main()
