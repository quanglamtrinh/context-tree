"""S2R in the Workspace (offscreen Qt, fake runtime, synthetic history): observed records without signals, task
cards, Read tasks, Fork task, Save task and Start, the task guidance in prepared prompts, "never both", and Turn
Details. No provider process, terminal or model is started (handoff S2R Section 10.1)."""
from __future__ import annotations

import json
import time
import unittest
from unittest import mock

from contexttree import codex, discovery, guidance, ui
from contexttree.ledger import HistoryRead, Ledger
from contexttree.project import load, now_ms
from tests.test_ledger import agent, turn, uid, user
from tests.test_signals_ui import SignalsTestCase
from tests.test_tasks import A2, A4
from tests.test_workspace import FakeRuntime, pump

GRACE = discovery.OBSERVED_GRACE_MS


def live_turn(prompt: str, answer: str | None, offset_ms: int = 0, status: str = "completed") -> dict:
    ms = now_ms() + offset_ms
    items = [user(prompt, ms)] + ([agent(answer, ms + 500)] if answer is not None else [])
    return turn(items, status=status, started=ms // 1000, completed=ms // 1000 + 1 if status == "completed" else None)


def cut_off(widget) -> list[str]:
    """Visible wrapped labels shorter than their text needs at their width: they would be cut off on screen."""
    pump()
    return [label.text()[:40] for label in widget.findChildren(ui.QtWidgets.QLabel)
            if label.isVisible() and label.wordWrap() and label.height() < label.heightForWidth(label.width())]


class S2RTestCase(SignalsTestCase):
    def setUp(self):
        super().setUp()
        self.window.select_tab("Timeline")

    def add_turns(self, *turns_) -> list:
        self.turns = self.turns + list(turns_)
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns])
        self.window.observe(self.node)
        pump(lambda: not self.window.inflight)
        return [self.window.ledger.record_at(self.node.session.key, t["id"]) for t in turns_]

    def applied_for(self, record):
        return next((a for a in self.project.applied if a.session == record.session and a.turn == record.anchor), None)

    def after_grace(self):
        """Run the signal timer's step as if the grace period had passed."""
        later = now_ms() + GRACE + 1000
        with mock.patch.object(ui, "now_ms", lambda: later):
            self.window.ingest_signals()
        pump(lambda: not self.window.inflight)

    def allow(self, on: bool = True):
        self.window.set_discovery_consent(True)
        self.node.discovery = on
        self.window.refresh_discovery_control()


class ObservedTest(S2RTestCase):
    def test_without_a_signal_the_node_state_at_first_observation_is_recorded_once(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the rental site.", A2))
        state = self.applied_for(record)
        self.assertEqual((state.source, state.effect, state.provisional, state.version),
                         ("observed", True, True, guidance.VERSION))
        self.assertEqual(discovery.for_record(self.project, record.id), [], "no cards while provisional")
        self.node.discovery = False
        self.after_grace()
        self.assertEqual((state.provisional, state.effect), (False, True), "never reinterpreted under a later setting")
        made = discovery.for_record(self.project, record.id)
        self.assertEqual([(s.title, s.origin) for s in made], [("Core rental flow", "proposed"),
                                                              ("Accounts and sign-in", "proposed"),
                                                              ("Frontend layout", "proposed")])

    def test_a_signal_on_its_way_is_not_pre_empted(self):
        self.allow()
        terminal = self.terminal()
        item = live_turn("Plan the rental site.", A2)
        [record] = self.add_turns(item)
        self.assertEqual(self.applied_for(record).source, "observed")
        self.drop("prompt_submitted", terminal, self.session, turn_id=item["id"],
                  applied={"applied": False, "added": "none", "version": None, "epoch": None, "policy": 1,
                           "reason": "off"})
        self.after_grace()
        state = self.applied_for(record)
        self.assertEqual((state.source, state.effect, state.reason), ("signal", False, "off"),
                         "the reporter's record from submission is authoritative")
        self.assertEqual(discovery.for_record(self.project, record.id), [])
        self.assertEqual(state.evaluated, "not_applied")

    def test_not_in_effect_and_earlier_turns(self):
        [record] = self.add_turns(live_turn("Plan the rental site.", A2))
        state = self.applied_for(record)
        self.assertEqual((state.effect, state.reason), (False, "no_consent"))
        self.after_grace()
        self.assertEqual(discovery.for_record(self.project, record.id), [], "valid section, but not in effect")
        old = self.window.ledger.record_at(self.node.session.key, self.turns[0]["id"])
        self.assertIsNone(self.applied_for(old), "a turn from before task guidance gets no state it did not have")

    def test_a_mismatch_at_first_observation_means_not_in_effect(self):
        self.allow()
        self.live_pane()
        terminal = self.terminal()
        other = uid()
        self.drop("session_started", terminal, other, start="new", cwd=self.node.cwd)
        self.window.ingest_signals()
        self.assertTrue(self.window.mismatch(self.node))
        [record] = self.add_turns(live_turn("Plan.", A2))
        self.assertEqual((self.applied_for(record).effect, self.applied_for(record).reason), (False, "mismatch"))

    def test_the_guidance_found_verbatim_in_a_prompt_is_delivery_evidence(self):
        self.allow()
        [record] = self.add_turns(live_turn(guidance.compose("Plan the rental site.", True), "Sure."))
        self.assertEqual(self.applied_for(record).prompt_delivered, guidance.VERSION)
        self.assertFalse(discovery.needs_guidance(self.project, self.node.session.key))
        [edited] = self.add_turns(live_turn(guidance.compose("Again.", True).replace("Proposed tasks:", "Tasks:"),
                                            "Ok.", 2000))
        self.assertIsNone(self.applied_for(edited).prompt_delivered, "an edited guidance does not count")

    def test_records_survive_a_restart_and_a_re_read_without_duplicates(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the rental site.", A2))
        self.after_grace()
        self.assertEqual(len(self.project.task_suggestions), 3)
        self.window.signal_timer.stop()
        restarted = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        restarted.observe(restarted.project.nodes[self.node.id])
        pump(lambda: not restarted.inflight)
        later = now_ms() + GRACE + 1000
        with mock.patch.object(ui, "now_ms", lambda: later):
            restarted.ingest_signals()
        self.assertEqual(len(restarted.project.task_suggestions), 3)
        self.assertEqual(len([a for a in restarted.project.applied if a.turn == record.anchor]), 1)


class TaskCardsTest(S2RTestCase):
    def setUp(self):
        super().setUp()
        self.allow()
        [self.record] = self.add_turns(live_turn("Plan the rental site.", A2))
        self.after_grace()
        self.window.refresh_timeline()
        self.card = self.window.timeline.card(self.record.id)

    def task_card(self, position):
        return next(c for c in self.card.suggestion_cards.values() if c.suggestion.position == position)

    def test_cards_show_place_source_and_their_own_actions(self):
        second = self.task_card(2)
        self.assertEqual(second.caption.text(), "Task 2 of 3 · proposed by the agent")
        self.assertEqual((second.fork_button.text(), second.save_button.text()), ("Fork task", "Save task"))
        self.assertEqual((self.card.fork_button.text(), self.card.save_button.text()), ("Fork", "Save for later"))
        labels = [w.text() for w in self.card.findChildren(ui.QtWidgets.QLabel)]
        self.assertIn("This turn:", labels)
        self.assertIn(A2, labels, "the answer is shown in full, with the cards under it")
        self.assertIsNone(self.card.read_button, "a turn with task cards offers no second set")
        outline = [self.window.timeline.outline_text(row) for row in self.window.timeline.model.rows]
        self.assertTrue(any("3 tasks" in line for line in outline))

    def test_no_text_on_the_turn_or_its_cards_is_cut_off(self):
        self.window.resize(1470, 920)
        self.window.show()
        card = self.window.timeline.card(self.record.id)
        descriptions = [c.suggestion.description for c in card.suggestion_cards.values()]
        self.assertTrue(all(descriptions), "the cards have descriptions that wrap at this width")
        self.assertEqual(cut_off(card), [])

    def test_fork_task_prefills_that_task_and_prepares_the_child_for_it(self):
        self.task_card(2).fork_button.click()
        self.assertEqual((self.card.form_title.text(), self.card.form_description.toPlainText()),
                         ("Accounts and sign-in", "Add registration, sign-in, and the customer profile. Depends on "
                                                  "task 1 for the booking data model."))
        self.assertEqual(self.card.form_submit.text(), "Fork task")
        self.card.form_submit.click()
        pump(lambda: self.operations)
        op, persisted = self.operations[-1]
        task = self.window.suggestion(op.suggestion)
        self.assertEqual((persisted.suggestion, task.position, op.boundary["anchor"]),
                         (task.id, 2, self.record.anchor), "saved before the provider call, at the source turn")
        fork = uid()
        index = next(i for i, t in enumerate(self.turns) if t["id"] == self.record.anchor)
        self.window.complete_operation(op, fork, None, HistoryRead(codex.ref(fork), True,
                                                                   [codex.observe_turn(t) for t in
                                                                    self.turns[:index + 1]]))
        child = self.project.nodes[op.child]
        self.assertEqual((child.title, child.parent, child.origin.suggestion, child.origin.boundary["anchor"]),
                         ("Accounts and sign-in", self.node.id, task.id, self.record.anchor))
        self.assertEqual((task.state, task.node), ("forked", child.id))
        # CW: the objective is the task's title and description; the first draft's intent is the prepared first
        # instruction, unchanged.
        self.assertEqual(child.objective, task.description)
        self.assertTrue(child.intent.startswith("Accounts and sign-in\n\nAdd registration"))
        self.assertIn("at the turn where this task was proposed", child.intent)
        self.assertEqual(self.project.current(child).text, child.intent)
        self.assertEqual(self.project.nodes[self.node.id].thread, self.session, "the parent is unchanged")
        self.window.select_node(child.id)
        self.assertIn("For task 2 of 3 proposed in turn 4 of “Root”.", self.window.native_id.text())
        self.assertEqual(child.ready.case, "fork", "a prepared first instruction, never sent automatically")

    def test_save_task_then_start_after_a_restart(self):
        self.task_card(3).save_button.click()
        self.assertEqual(self.card.form_submit.text(), "Save task")
        self.card.form_submit.click()
        task = next(s for s in self.project.task_suggestions if s.position == 3)
        item = self.project.item(task.item)
        self.assertEqual((item.title, item.origin, item.suggestion, item.boundary["anchor"], item.state),
                         ("Frontend layout", "task", task.id, self.record.anchor, "saved"))
        self.assertEqual(self.operations, [], "no fork at Save")
        self.window.signal_timer.stop()
        restarted = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        pump(lambda: not restarted.inflight)
        view = restarted.item_view(restarted.project.item(item.id), __import__("datetime").datetime.now().astimezone())
        self.assertIn("Saved from task 3 of 3 proposed in turn 4 of “Root”", view.origin)
        restarted.backlog_start(item.id)
        pump(lambda: len(self.operations) == 1)
        op, _ = self.operations[-1]
        self.assertEqual((op.kind, op.boundary["anchor"], op.item), ("start", self.record.anchor, item.id))
        fork = uid()
        restarted.complete_operation(op, fork)
        child = restarted.project.nodes[op.child]
        self.assertEqual((child.title, child.origin.suggestion), ("Frontend layout", task.id))
        self.assertIn("at the turn where this task was proposed (turn 4)", child.intent)
        self.assertIn("This task was saved for later on", child.intent)

    def test_dismiss_is_in_the_overflow_and_changes_nothing_else(self):
        self.task_card(1).dismiss_action.trigger()
        pump()
        self.assertEqual(next(s for s in self.project.task_suggestions if s.position == 1).state, "dismissed")
        self.assertEqual(self.operations, [])


class ReadTasksTest(S2RTestCase):
    """Works with hooks absent, consent not given and discovery off: it depends on nothing automatic."""

    def setUp(self):
        super().setUp()
        [self.record] = self.add_turns(live_turn("Divide the project into tasks.", A4))
        self.window.refresh_timeline()

    def open(self, record=None):
        record = record or self.record
        card = self.window.timeline.card(record.id)
        self.assertIsNotNone(card.read_button)
        card.read_button.click()
        pump()
        return self.window.read_dialog

    def test_the_preview_shows_every_description_in_full(self):
        [record] = self.add_turns(live_turn("Plan the rental site.", A2))
        self.window.refresh_timeline()
        dialog = self.open(record)
        dialog.resize(dialog.minimumWidth(), 480)
        dialog.show()
        self.assertEqual([bool(item.description) for _, item in dialog.checks], [True, True, True])
        self.assertEqual(cut_off(dialog), [])

    def test_the_reconstruction_of_test_two_gives_three_cards(self):
        self.assertEqual(self.project.consent_state(), "none")
        self.assertEqual(self.window.signal_state, "not_installed")
        dialog = self.open()
        self.assertEqual([item.title for _, item in dialog.checks],
                         ["Define the core functionality of the rental car platform and its components",
                          "Start with the user authentication and backend service integration",
                          "Build the frontend layout and ensure the backend service is fully integrated"])
        self.assertEqual(dialog.create_button.text(), "Create 3 task cards")
        self.assertEqual(self.project.task_suggestions, [], "nothing is created before confirming")
        dialog.create_button.click()
        pump()
        made = discovery.for_record(self.project, self.record.id)
        self.assertEqual([(s.position, s.origin) for s in made], [(1, "read"), (2, "read"), (3, "read")])
        self.assertEqual(made[1].description, "Dependencies: Authorization and API integration.")
        self.window.refresh_timeline()
        card = self.window.timeline.card(self.record.id)
        caption = next(c for c in card.suggestion_cards.values() if c.suggestion.position == 2).caption.text()
        self.assertEqual(caption, "Task 2 of 3 · read from this answer by you")
        self.assertIsNone(card.read_button, "not offered a second time")
        self.window.show_turn_details(self.node.id, self.record.id)
        self.assertIn("Tasks were read from this answer at your request", self.window.timeline.details_text
                      .toPlainText())

    def test_leaving_items_out_and_cancel(self):
        dialog = self.open()
        dialog.reject()
        pump()
        self.assertEqual(self.project.task_suggestions, [], "Cancel creates nothing")
        dialog = self.open()
        dialog.checks[0][0].setChecked(False)
        self.assertEqual(dialog.create_button.text(), "Create 2 task cards")
        dialog.create_button.click()
        pump()
        self.assertEqual([s.title for s in discovery.for_record(self.project, self.record.id)],
                         ["Start with the user authentication and backend service integration",
                          "Build the frontend layout and ensure the backend service is fully integrated"])

    def test_several_lists_need_a_choice_and_more_than_seven_need_leaving_out(self):
        text = "Options:\n- React\n- Vue\n\n" + "\n".join(f"{i}. Task {i}: Part {i}." for i in range(1, 10))
        [record] = self.add_turns(live_turn("Lists.", text, 5000))
        self.window.refresh_timeline()
        dialog = self.open(record)
        self.assertEqual((dialog.checks, dialog.create_button.isEnabled()), ([], False), "no list is preselected")
        dialog.list_choice.setCurrentIndex(2)
        self.assertEqual(len(dialog.checks), 9)
        self.assertEqual([check.isChecked() for check, _ in dialog.checks], [True] * 7 + [False] * 2)
        dialog.checks[8][0].setChecked(True)
        self.assertFalse(dialog.create_button.isEnabled(), "at most seven")
        dialog.checks[0][0].setChecked(False)
        dialog.create_button.click()
        pump()
        self.assertEqual(len(discovery.for_record(self.project, record.id)), 7)

    def test_an_answer_without_a_list(self):
        [record] = self.add_turns(live_turn("Hi.", "Hello! How can I help?", 6000))
        self.window.refresh_timeline()
        self.window.timeline.card(record.id).read_button.click()
        pump()
        self.assertIsNone(self.window.read_dialog)
        self.assertEqual(self.window.statusBar().currentMessage(), ui.NO_LIST)

    def test_with_discovery_off_after_consent(self):
        self.window.set_discovery_consent(True)
        self.node.discovery = False
        dialog = self.open()
        dialog.create_button.click()
        pump()
        self.assertEqual(len(discovery.for_record(self.project, self.record.id)), 3)


class PreparedPromptTest(S2RTestCase):
    def setUp(self):
        super().setUp()
        self.allow()
        self.window.choose(self.node.id)
        self.node.intent = "Build a rental car site."
        self.window.paint()
        self.window.assemble_manually()
        self.receipt = self.window.prepared(self.node)
        self.clipboard = ui.QtWidgets.QApplication.clipboard()

    def copy(self):
        self.clipboard.setText("")
        self.window.copy_prompt_button.click()
        pump()
        return self.clipboard.text()

    def test_the_guidance_is_the_final_part_and_the_receipt_holds_what_was_copied(self):
        self.window.refresh_prompt()
        self.assertFalse(self.window.guidance_part.isHidden())
        self.assertEqual(self.window.guidance_part.toPlainText(), guidance.TEXT)
        self.assertEqual(self.window.guidance_line.text(), ui.GUIDANCE_LINES["included"])
        copied = self.copy()
        self.assertEqual(copied, self.receipt.text + "\n\n" + guidance.TEXT,
                         "the preview (prompt, then the final part) is exactly what is copied")
        self.assertEqual((self.receipt.copied, self.receipt.guidance), (copied, guidance.VERSION))
        self.assertIsNotNone(self.node.guidance_copied, "the hook adds nothing to the next prompt")
        terminal = self.terminal()
        self.window.write_policy(self.node.id)
        policy = json.loads((self.window.signals.policy_dir(terminal) / "policy.json").read_text())
        self.assertEqual(policy["next"], {self.session: "none"})
        self.assertTrue(discovery.needs_guidance(self.project, self.node.session.key), "copying is not delivery")

    def test_leave_it_out(self):
        self.window.refresh_prompt()
        self.window.guidance_leave_out.setChecked(True)
        self.assertEqual(self.window.guidance_line.text(), ui.GUIDANCE_LINES["left_out"])
        self.assertTrue(self.window.guidance_part.isHidden())
        self.assertEqual(self.copy(), self.receipt.text)
        self.assertEqual((self.receipt.copied, self.receipt.guidance), (self.receipt.text, None))
        self.assertIsNone(self.node.guidance_copied)

    def test_reasons_it_is_not_included(self):
        cases = [("active", ui.GUIDANCE_LINES["hook"]), ("unknown", ui.GUIDANCE_LINES["checking"])]
        for state, line in cases:
            with self.subTest(state):
                self.window.signal_state = state
                self.window.refresh_prompt()
                self.assertEqual(self.window.guidance_line.text(), line)
                self.assertEqual(self.copy(), self.receipt.text)
        self.window.signal_state = "not_installed"
        self.node.discovery = False
        self.window.refresh_prompt()
        self.assertEqual(self.window.guidance_line.text(), ui.GUIDANCE_LINES["off"])
        self.node.discovery = True
        self.add_turns(live_turn(guidance.compose("Earlier.", True), "Ok."))
        self.window.refresh_prompt()
        self.assertEqual(self.window.guidance_line.text(), ui.GUIDANCE_LINES["has_it"])
        self.assertEqual(self.copy(), self.receipt.text)

    def test_a_change_between_showing_and_copying_is_shown_first(self):
        self.window.refresh_prompt()
        self.window.signal_state = "active"  # the hooks became active after the preview was shown
        self.assertEqual(self.copy(), "", "nothing is copied that was not shown")
        self.assertIn("changed since it was shown", self.window.statusBar().currentMessage())
        self.assertEqual(self.window.guidance_line.text(), ui.GUIDANCE_LINES["hook"])
        self.assertEqual(self.copy(), self.receipt.text)

    def test_a_copied_prompt_observed_in_history_is_delivered_once(self):
        copied = self.copy()
        [record] = self.add_turns(live_turn(copied, "Proposed tasks:\n1. A: b.\n"))
        state = self.applied_for(record)
        self.assertEqual((state.prompt_delivered, state.hook_delivered), (guidance.VERSION, None))
        self.assertEqual(self.receipt.state, "Observed", "the receipt matches exactly what was copied")
        self.assertIsNone(self.node.guidance_copied, "the next prompt was observed: the hold ends")
        self.window.show_turn_details(self.node.id, record.id)
        details = self.window.timeline.details_text.toPlainText()
        self.assertIn("Task guidance: delivered as the final part of your prompt", details)
        self.assertIn("No signal came from the hook", details)

    def test_a_double_delivery_is_recorded_and_shown(self):
        copied = self.copy()
        terminal = self.terminal()
        item = live_turn(copied, "Done.")
        self.drop("prompt_submitted", terminal, self.session, turn_id=item["id"],
                  applied={"applied": True, "added": "full", "version": guidance.VERSION, "epoch": None,
                           "policy": 1, "reason": None})
        self.window.ingest_signals()
        [record] = self.add_turns(item)
        state = self.applied_for(record)
        self.assertEqual((state.hook_delivered, state.prompt_delivered), (guidance.VERSION, guidance.VERSION))
        self.window.show_turn_details(self.node.id, record.id)
        self.assertIn("delivered twice", self.window.timeline.details_text.toPlainText())

    def test_a_childs_prepared_first_instruction_gets_it_too(self):
        self.window.signal_state = "not_installed"
        child = self.window.create_node("Child", self.node)
        self.assertTrue(child.discovery, "a new node after consent")
        child.objective = "Do the child task."
        self.window.paint()
        self.window.assemble_manually()
        from contexttree.project import Ready
        receipt = self.window.prepared(child)
        child.ready = Ready("fork", receipt.version)
        self.window.refresh_strip()
        self.assertIn("Copy adds the task guidance", self.window.strip_guidance.text())
        self.clipboard.setText("")
        self.window.strip_copy.click()
        pump()
        self.assertEqual(self.clipboard.text(), guidance.compose(receipt.text, True))


if __name__ == "__main__":
    unittest.main()
