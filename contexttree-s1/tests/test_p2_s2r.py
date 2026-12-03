"""S2R priority 2 (handoff S2R Section 10.5): agent-initiated turns in the Timeline (WP8), what is known about a parent
update's delivery and its currency (WP9), and the panel's wording about hook changes (WP10; the reporter release rule
is tested in tests/test_hooks.py). Offscreen Qt, fake runtime, synthetic history."""
from __future__ import annotations

import unittest

from contexttree import codex, updates
from contexttree.ledger import HistoryRead
from contexttree.project import now_ms
from contexttree.timeline import AGENT_INITIATED, QtWidgets
from tests import test_workspace as base
from tests.test_ledger import agent, command, turn, uid, user
from tests.test_signals_ui import SignalsTestCase
from tests.test_workspace import pump


class AgentInitiatedTurnsTest(SignalsTestCase):
    def setUp(self):
        super().setUp()
        self.window.select_tab("Timeline")
        extra = [turn([agent("The goal is active with no progress reported.")]),
                 turn([]), turn([]), turn([], status="interrupted"),
                 turn([user("Next question"), agent("An answer.")]),
                 turn([]),
                 turn([command("ls", source="agent")])]
        self.turns = self.turns + extra
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns])
        self.window.observe(self.node)
        pump(lambda: not self.window.inflight)
        self.window.refresh_timeline()
        self.extra = extra

    def record(self, index):
        return self.window.ledger.record_at(self.node.session.key, self.extra[index]["id"])

    def labels(self, widget):
        return [w.text() for w in widget.findChildren(QtWidgets.QLabel)]

    def test_an_agent_answer_without_a_user_message_is_shown_under_a_neutral_caption(self):
        card = self.window.timeline.card(self.record(0).id)
        texts = self.labels(card)
        self.assertIn(AGENT_INITIATED, texts)
        self.assertIn("The goal is active with no progress reported.", texts)
        self.assertNotIn("Other activity", texts)
        self.assertIsNone(card.fork_button, "no turn actions are added to it")
        self.assertFalse([t for t in texts if "goal" in t.lower() and t != "The goal is active with no progress "
                                                                          "reported."], "no cause is inferred")
        outline = [self.window.timeline.outline_text(row) for row in self.window.timeline.model.rows]
        self.assertIn("Agent, without a message from you: The goal is active with no progress reported.",
                      outline[3])

    def test_turns_with_nothing_to_read_are_grouped_and_nothing_is_discarded(self):
        timeline = self.window.timeline
        toggles = sorted(t.text() for t in timeline.quiet_toggles.values())
        self.assertEqual(toggles, ["▸ 1 more provider activity", "▸ 3 more provider activities"])
        for index in (1, 2, 3, 5):
            self.assertIsNone(timeline.card(self.record(index).id), "grouped, not shown as a card")
        self.assertIsNotNone(timeline.card(self.record(6).id), "a turn with a command carries information")
        self.assertIsNotNone(timeline.card(self.record(4).id))
        self.assertEqual(len(timeline.model.rows), len(self.turns), "every record stays in the model")
        group = timeline.quiet_members[self.record(1).id]
        timeline.quiet_toggles[group].click()
        pump()
        self.assertEqual(timeline.quiet_toggles[group].text(), "▾ 3 more provider activities")
        details = [b for b in timeline.container.findChildren(QtWidgets.QPushButton) if b.text() == "Details"
                   and b.isVisibleTo(timeline.container)]
        requested = []
        timeline.details_requested.connect(lambda node, record: requested.append(record))
        for button in details:
            button.click()
        self.assertTrue({self.record(i).id for i in (1, 2, 3)} <= set(requested), "each is reachable in Details")
        self.window.show_turn_details(self.node.id, self.record(3).id)
        self.assertIn("Interrupted", timeline.details_text.toPlainText())

    def test_selecting_a_grouped_turn_opens_its_group(self):
        timeline = self.window.timeline
        group = timeline.quiet_members[self.record(5).id]
        timeline.select(self.record(5).id)
        pump()
        self.assertIn(group, timeline.expanded_quiet)

    def test_conversation_turns_keep_their_actions(self):
        card = self.window.timeline.card(self.record(4).id)
        self.assertEqual((card.fork_button.text(), card.save_button.text()), ("Fork", "Save for later"))


class UpdateDeliveryTest(SignalsTestCase):
    def setUp(self):
        super().setUp()
        self.child = self.window.create_node("Child", self.node)
        self.project.bind(self.child, uid())
        self.update = self.window.publish_update(self.child, "Use port 8443 for the test server.", [], None)
        self.window.select_node(self.node.id)
        self.node.intent = "Finish the integration."

    def facts(self, update=None):
        update = update or self.update
        view = next(u for g in self.window.timeline_model(self.node).updates for u in g.updates if u.id == update.id)
        return view.delivery, view.currency

    def parent_turn(self, text: str):
        ms = now_ms()
        self.turns = self.turns + [turn([user(text, ms), agent("Ok.", ms + 500)], started=ms // 1000,
                                        completed=ms // 1000 + 1)]
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns])
        self.window.observe(self.node)
        pump(lambda: not self.window.inflight)

    def copy(self):
        self.window.paint()
        self.window.assemble_manually()
        self.window.refresh_prompt()
        self.window.copy_prepared()
        return QtWidgets.QApplication.clipboard().text()

    def test_published_then_included_is_never_shown_as_sent(self):
        self.assertEqual(self.facts(), ("published", "current"))
        self.window.update_action("use", self.update.id)
        copied = self.copy()
        self.assertIn(self.update.text, copied)
        self.assertEqual(self.facts(), ("included", "current"))
        self.window.mark_sent()
        self.assertEqual(self.facts()[0], "included", "a person's 'sent' is not observation evidence")
        self.window.refresh_timeline()
        labels = [w.text() for w in self.window.timeline.updates_section.findChildren(QtWidgets.QLabel)
                  if w.objectName() == "update-facts"]
        self.assertTrue(labels and labels[0].endswith("Included in a prepared prompt · Current"))

    def test_observed_unchanged_and_superseded(self):
        self.window.update_action("use", self.update.id)
        copied = self.copy()
        self.parent_turn(copied)
        self.assertEqual(self.facts(), ("observed", "current"))
        newer = self.window.publish_update(self.child, "Use port 9443 instead.", [], self.update.id)
        self.assertEqual(self.facts(), ("observed", "superseded"))
        self.assertEqual(self.facts(newer), ("published", "current"))

    def test_a_changed_text_is_never_stated_as_delivered(self):
        self.window.update_action("use", self.update.id)
        self.window.paint()
        self.window.assemble_manually()
        receipt = self.project.current(self.node)
        edited = receipt.text.replace("8443", "8444")
        self.project.edit_revision(self.node, edited)
        self.window.refresh_prompt()
        self.window.copy_prepared()
        self.parent_turn(QtWidgets.QApplication.clipboard().text())
        self.assertEqual(self.project.current(self.node).state, "Observed")
        self.assertEqual(self.facts(), ("observed_changed", "current"))
        self.window.publish_update(self.child, "Corrected.", [], self.update.id)
        self.assertEqual(self.facts(), ("observed_changed", "superseded"))

    def test_the_facts_persist_across_a_restart(self):
        self.window.update_action("use", self.update.id)
        self.copy()
        self.window.signal_timer.stop()
        from contexttree import ui
        from contexttree.ledger import Ledger
        from contexttree.project import load
        restarted = ui.Workspace(base.FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        node = restarted.project.nodes[self.node.id]
        [group] = restarted.update_groups(node)
        self.assertEqual((group.updates[0].delivery, group.updates[0].currency), ("included", "current"))
        self.assertEqual(updates.DELIVERY["included"], "Included in a prepared prompt")


class PanelWordingTest(SignalsTestCase):
    def test_reporter_version_kinds_of_change_and_a_declined_review(self):
        self.window.open_signals_panel()
        panel = self.window.signals_panel
        self.addCleanup(panel.close)
        texts = [w.text() for w in panel.findChildren(QtWidgets.QLabel)]
        self.assertIn(f"Reporter version: {codex.REPORTER_VERSION}.", texts)
        self.assertTrue(any("their command changes too, and the agent asks you to review them again" in t
                            for t in texts))
        self.assertTrue(any("If the task guidance text changes, you are asked here again" in t for t in texts))
        panel.show_state("waiting", "current", "none")
        self.assertIn("The agent keeps no record of a review you did not accept, so it asks again each time a "
                      "terminal starts. Remove stops the question.", panel.status.text())
        self.assertTrue(panel.remove_button.isEnabled(), "Remove stays available while waiting")


if __name__ == "__main__":
    unittest.main()
