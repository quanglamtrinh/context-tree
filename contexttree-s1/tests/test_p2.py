"""S2 priority 2: update parent (WP8) and the remaining carried-over items (WP9). Offscreen Qt, synthetic data."""
from __future__ import annotations

import json
import unittest
from dataclasses import asdict

from contexttree import ui, updates
from contexttree.ledger import Ledger
from contexttree.project import Finding, Source, Suggestion, load
from contexttree.suggestions_view import FROM_INPUT, PROPOSED, SuggestionsArea
from tests import test_workspace as base
from tests.test_workspace import FakeRuntime, pump


class Fixture(unittest.TestCase):
    """The S1 Workspace fixture (one bound node "Root" with three completed turns), without its tests."""
    setUp = base.WorkspaceTest.setUp
    close = base.WorkspaceTest.close
    record = base.WorkspaceTest.record

    def restart(self):
        self.window.signal_timer.stop()
        window = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (window.timer.stop(), window.signal_timer.stop(), window.reconciler.close(),
                                 window.executor.shutdown(wait=True), window.reader.shutdown(wait=True)))
        return window


class InterruptedJobTest(Fixture):
    def test_a_job_running_at_close_is_reported_once_and_never_resumed(self):
        self.node.job_running = "build"
        self.window.persist()
        restarted = self.restart()
        outcome = restarted.last_outcome[self.node.id]
        self.assertEqual(outcome.result, "interrupted")
        self.assertIn("Build prompt was interrupted when ContextTree closed. Nothing from it was applied",
                      outcome.message)
        self.assertIsNone(restarted.job_cancel, "the job is not started again")
        state = load(self.root / "project.json")
        self.assertEqual((state.nodes[self.node.id].job_running, state.nodes[self.node.id].interrupted), (None, None))
        restarted.choose(self.node.id)
        self.assertEqual(restarted.composer_status.text(), outcome.message, "said in the Prompt tab")
        again = self.restart()
        self.assertNotIn(self.node.id, again.last_outcome, "said once")


class UpdateParentTest(Fixture):
    def setUp(self):
        super().setUp()
        from tests.test_ledger import uid
        from contexttree.ledger import HistoryRead
        from contexttree import codex
        self.child = self.window.create_node("Child", self.node)
        self.child_session = uid()
        self.project.bind(self.child, self.child_session)
        self.child_turns = base.conversation(2, "child")
        self.reads[self.child_session] = HistoryRead(codex.ref(self.child_session), True,
                                                     [codex.observe_turn(t) for t in self.child_turns])
        self.window.observe(self.child)
        self.assertTrue(pump(lambda: self.window.ledger.history(self.child.session.key) is not None and
                             self.window.ledger.history(self.child.session.key).read_state == "complete"))
        self.parent_before = (list(self.node.knowledge), self.window.ledger.to_json(), len(self.project.operations))

    def publish(self, text, record=None, replaces=None):
        refs = [updates.Reference("turn", record.id, "Turn 2")] if record else []
        return self.window.publish_update(self.child, text, refs, replaces)

    def test_publish_at_any_time_shows_in_the_parent_grouped_by_child_with_sources_and_a_marker_in_the_child(self):
        record = self.window.ledger.record_at(self.child.session.key, self.child_turns[1]["id"])
        self.assertEqual(self.child.task_state, "Planned", "the child is not completed")
        update = self.publish("The retry works; the flaky test is a separate problem.", record)
        self.assertEqual(self.child.task_state, "Planned")
        self.assertEqual(update.marker_anchor, self.child_turns[1]["id"])
        self.window.select_node(self.node.id)
        model = self.window.timeline_model(self.node)
        [group] = model.updates
        self.assertEqual((group.title, group.updates[0].status), ("Child", "current"))
        self.assertEqual(group.updates[0].sources, [("Turn 2 in “Child”", f"turn:{self.child.id}:{record.id}")])
        self.assertIsNotNone(self.window.timeline.updates_section)
        child_model = self.window.timeline_model(self.child)
        markers = [m for row in child_model.rows for m in row.markers if m[0] == "update"]
        self.assertEqual(len(markers), 1)
        self.assertTrue(child_model.can_update_parent and not model.can_update_parent)
        knowledge, ledger, operations = self.parent_before
        self.assertEqual((self.node.knowledge, len(self.project.operations)), (knowledge, operations),
                         "publishing is not knowledge and starts nothing")
        self.assertEqual(self.window.ledger.to_json()["records"], ledger["records"], "no turn in any conversation")
        self.assertEqual(self.node.thread, self.session)
        self.window.timeline.marker_clicked.emit("source", f"turn:{self.child.id}:{record.id}")
        self.assertEqual((self.window.current_id, self.window.timeline.selected), (self.child.id, record.id))

    def test_use_in_next_prompt_follows_revisions_and_nothing_is_sent(self):
        update = self.publish("Use port 8443 for the test server.")
        self.node.intent = "Finish the integration."
        self.window.select_node(self.node.id)
        self.window.assemble_manually()
        before = self.project.current(self.node)
        self.window.update_action("use", update.id)
        self.assertEqual(self.node.update_context, [update.id])
        self.assertIsNone(self.window.prepared(self.node), "the earlier revision is now stale")
        receipt = self.project.prepare_receipt(self.node, started=self.window.work_started(self.node))
        self.assertIn("Background from earlier work:\n- Update from “Child”: Use port 8443 for the test server.",
                      receipt.text)
        self.assertNotEqual(receipt.text, before.text)
        self.assertEqual(receipt.state, "Prepared", "nothing is submitted")
        self.assertIn("Update from “Child”", self.window.context_text(self.node))

    def test_replaces_keeps_the_earlier_one_and_says_when_it_had_been_sent(self):
        first = self.publish("First finding.")
        self.window.select_node(self.node.id)
        self.window.update_action("use", first.id)
        self.node.intent = "Continue."
        receipt = self.project.prepare_receipt(self.node, started=True)
        receipt.state = "Delivered (user reported)"
        self.assertTrue(updates.note_sent(self.project, self.node))
        second = self.publish("Corrected finding.", replaces=first.id)
        self.assertEqual((first.superseded_by, updates.status(first)), (second.id, "superseded after it was sent"))
        third = self.publish("Another correction.", replaces=second.id)
        self.assertEqual(updates.status(second), "superseded")
        self.assertEqual(len(self.project.updates), 3, "earlier updates are kept")
        self.assertIsNone(self.publish("Again.", replaces=first.id), "a superseded update cannot be replaced")
        statuses = [(u.id, u.status) for g in self.window.timeline_model(self.node).updates for u in g.updates]
        self.assertEqual(statuses, [(first.id, "superseded after it was sent"), (second.id, "superseded"),
                                    (third.id, "current")])

    def test_accepted_knowledge_conflicts_and_handoffs_are_untouched(self):
        source = Source(self.child.thread, "turn-1", "item-1", "User", "45 seconds")
        self.node.knowledge = [Finding("f-1", self.child.id, "cp-1", "Expiry", "45 seconds", source, "Accepted"),
                               Finding("f-2", self.child.id, "cp-2", "expiry", "30 seconds", source, "Conflict")]

        def snapshot():
            return json.dumps([[asdict(f) for f in n.knowledge + n.context + n.handoffs]
                               for n in (self.node, self.child)], sort_keys=True)

        before = snapshot()
        first = self.publish("Expiry: 60 seconds.")
        self.window.select_node(self.node.id)
        self.window.update_action("use", first.id)
        self.node.intent = "Continue."
        self.assertIn("Expiry: 60 seconds.", self.project.prepare_receipt(self.node, started=True).text)
        self.publish("Expiry: 90 seconds.", replaces=first.id)
        self.assertEqual(snapshot(), before, "an update is neither knowledge nor a resolution of a conflict")
        self.assertEqual([f.state for f in self.node.knowledge], ["Accepted", "Conflict"])

    def test_updates_persist_across_a_restart(self):
        update = self.publish("Kept across restarts.")
        self.window.select_node(self.node.id)
        self.window.update_action("use", update.id)
        restarted = self.restart()
        node = restarted.project.nodes[self.node.id]
        self.assertEqual([u.text for u in restarted.project.updates], ["Kept across restarts."])
        self.assertEqual(node.update_context, [update.id])

    def test_only_a_node_with_a_parent_can_publish_and_text_is_required(self):
        self.assertIsNone(self.window.publish_update(self.child, "   ", [], None))
        with self.assertRaises(ValueError):
            updates.publish(self.project, self.node, "No parent.", [], replaces=None, marker_anchor=None, now="t")


class SuggestionSourceTest(unittest.TestCase):
    """CW Section 4.2 (this replaced the S1.5 note that a value was only an example, shown as a placeholder): each
    suggestion carries its proposed value, filled in and editable, and says where the value comes from."""

    def test_each_suggestion_shows_its_value_and_its_source(self):
        area = SuggestionsArea()
        self.assertTrue(all(w.isHidden() for w in (area.heading, area.add_selected_button, area.dismiss_all_button)),
                        "nothing to show while empty")
        area.show_suggestions([Suggestion("Audience", "Adults", "from_input", "intent"),
                               Suggestion("Pricing", "Monthly", "proposed")])
        rows = {row.suggestion.name: row for row in area.rows}
        self.assertEqual({name: (row.value.text(), row.source.text()) for name, row in rows.items()},
                         {"Audience": ("Adults", FROM_INPUT), "Pricing": ("Monthly", PROPOSED)})
        self.assertFalse(rows["Pricing"].value.isReadOnly(), "the value is the user's to edit")
        rows["Pricing"].value.setText("Yearly")
        area.show_suggestions([Suggestion("Audience", "Adults", "from_input", "intent"),
                               Suggestion("Pricing", "Monthly", "proposed")])
        self.assertEqual(area.row("Pricing").text(), "Yearly", "an edit survives a refresh of the same proposal")
        area.show_suggestions([Suggestion("Pricing", "Per item", "proposed")])
        self.assertEqual(area.row("Pricing").text(), "Per item", "a new proposal shows its own value")


if __name__ == "__main__":
    unittest.main()
