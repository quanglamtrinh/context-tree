"""CW Stage 2 in the Workspace (offscreen Qt, fake runtime, synthetic history; handoff CW Section 8.2): snapshots made at
Copy and observed only after it, the working draft cleared or kept, project defaults and earlier fields added by
choice, and when the knowledge to include is shown. No provider process, terminal or model is started."""
from __future__ import annotations

import copy
import unittest

from contexttree import ui, updates
from contexttree.project import Checkpoint, Field, Finding, Source, new_id
from tests.test_ledger import uid
from tests.test_s2r_ui import S2RTestCase, live_turn
from tests.test_workspace import pump


class Stage2TestCase(S2RTestCase):
    def compose(self, intent: str, fields=(), knowledge=()):
        self.node.intent = intent
        self.node.prompt_fields = [Field(name, value, origin="user") for name, value in fields]
        self.node.context = list(knowledge)
        self.window.select_node(self.node.id)
        self.window.paint()
        self.window.assemble_manually()
        return self.project.current(self.node)

    def copy(self) -> str:
        clipboard = ui.QtWidgets.QApplication.clipboard()
        clipboard.setText("")
        self.window.copy_prepared()
        return clipboard.text()


def finding(key: str, value: str) -> Finding:
    return Finding(new_id(), new_id(), new_id(), key, value, Source(new_id(), new_id(), "i", "Assistant", value),
                   "Accepted")


class NewNodeObjectiveTest(Stage2TestCase):
    def test_renaming_and_objective_editing_preserve_identity_and_intent(self):
        from unittest.mock import patch

        node = self.window.create_node("Authentication", None)
        self.window.intent.setPlainText("Inspect middleware.")
        identity = node.id
        with patch.object(ui.QtWidgets.QInputDialog, "getText", return_value=("JWT", True)):
            self.window.rename()
        self.assertEqual((node.id, node.title, node.objective, node.intent),
                         (identity, "JWT", "Authentication", "Inspect middleware."))
        self.window.edit_objective()
        self.window.objective.setPlainText("Validate expiry.")
        self.window.save_objective()
        self.assertEqual((node.id, node.title, node.objective, node.intent),
                         (identity, "JWT", "Validate expiry.", "Inspect middleware."))

    def test_new_root_uses_final_title_only_on_create(self):
        from unittest.mock import patch

        def fill(dialog):
            title = dialog.findChild(ui.QtWidgets.QLineEdit)
            objective = dialog.findChild(ui.QtWidgets.QPlainTextEdit)
            title.setText("First title")
            self.assertEqual(objective.toPlainText(), "")
            title.setText("Final title")
            self.assertEqual(objective.toPlainText(), "")
            return ui.QtWidgets.QDialog.Accepted

        with patch.object(ui.QtWidgets.QDialog, "exec_", fill):
            self.window.node_dialog(False)
        self.assertEqual(self.window.active().objective, "Final title")

    def test_prepare_uses_title_when_the_new_objective_is_blank(self):
        root = self.window.create_node("  Review checkout  ", None, " \n\t")
        self.assertEqual(root.objective, "Review checkout")
        self.assertEqual(self.window.objective.toPlainText(), root.objective)
        self.assertEqual(self.window.intent.toPlainText(), "")
        self.assertTrue(self.window.build_prompt_button.isEnabled())
        detail = "Review checkout.\nCover the refund flow."
        child = self.window.create_node("Refunds", root, detail)
        self.assertEqual(child.objective, detail)
        self.assertEqual(self.window.objective.toPlainText(), detail)


class SnapshotTest(Stage2TestCase):
    def test_never_matched_with_a_message_from_before_the_copy(self):
        self.assertIn("turn 1", [m.text for _, r in self.window.ledger.timeline(self.node.session.key)
                                 for m in r.user_messages], "the conversation already holds this exact message")
        receipt = self.compose("turn 1")
        self.assertEqual(self.copy(), "turn 1")
        self.window.observe(self.node)
        pump(lambda: not self.window.inflight)
        self.assertEqual(receipt.state, "Prepared", "the identical message from before the Copy does not count")
        [record] = self.add_turns(live_turn("turn 1", "Again.", 1000))
        self.assertEqual((receipt.state, receipt.source.turn), ("Observed", record.anchor))

    def test_made_at_copy_with_its_inputs_and_the_draft_cleared_when_observed(self):
        background = finding("Port", "The test server listens on 8443.")
        receipt = self.compose("Add the health check.", [("Format", "One paragraph"), ("Scope", "")], [background])
        self.assertEqual((receipt.copied_at, receipt.snapshot), (None, None), "preparing is not a snapshot")
        copied = self.copy()
        self.assertEqual(copied, receipt.text)
        snapshot = copy.deepcopy(receipt.snapshot)
        self.assertEqual({k: snapshot[k] for k in ("intent", "fields", "open_points", "knowledge", "produced")},
                         {"intent": "Add the health check.", "fields": [["Format", "One paragraph"]],
                          "open_points": ["Scope"], "knowledge": [["Port", "The test server listens on 8443."]],
                          "produced": "assembled"})
        self.assertEqual((receipt.copied, self.window.receipt_status.text()),
                         (copied, "Prepared, not seen in the conversation yet."))
        self.add_turns(live_turn(copied + "\nAnd a word I changed in the terminal.", "Ok.", 1000))
        self.assertEqual(receipt.state, "Prepared", "a text changed before sending is not stated as delivered")
        [record] = self.add_turns(live_turn(copied, "Done.", 2000))
        self.assertEqual((receipt.state, receipt.source.turn), ("Observed", record.anchor))
        ordinal = self.window.ledger.occurrence(self.node.session.key, record.anchor).ordinal
        self.window.refresh_prompt()
        self.assertEqual(self.window.receipt_status.text(), f"Seen in the conversation, turn {ordinal}.")
        self.assertEqual(receipt.snapshot, snapshot, "a snapshot's inputs never change afterwards")
        self.assertEqual((self.node.intent, self.node.prompt_fields, self.node.context), ("", [], []),
                         "the draft it was copied from is cleared, and the knowledge it included deselected")
        self.assertEqual((self.window.intent.toPlainText(), self.window.prompt_fields.read()), ("", []))
        self.assertFalse(self.window.copy_prompt_button.isEnabled(), "the sent prompt is not offered again")

    def test_a_draft_changed_since_the_copy_is_kept(self):
        background = finding("Port", "The test server listens on 8443.")
        receipt = self.compose("Add the health check.", [("Format", "Steps")], [background])
        copied = self.copy()
        self.window.intent.setPlainText("Next: document the health check.")
        self.assertEqual(self.node.intent, "Next: document the health check.")
        self.add_turns(live_turn(copied, "Done.", 1000))
        self.assertEqual(receipt.state, "Observed")
        self.assertEqual((self.node.intent, [f.name for f in self.node.prompt_fields]),
                         ("Next: document the health check.", ["Format"]), "a newer draft is never lost")
        self.assertEqual(self.node.context, [], "the knowledge it delivered is no longer selected")
        self.assertEqual(self.window.intent.toPlainText(), "Next: document the health check.")

    def test_an_edited_text_states_no_fields_and_each_copy_is_its_own_snapshot(self):
        assembled = self.compose("Add the health check.", [("Format", "Steps")])
        self.window.preview.setPlainText(assembled.text + "\n\nKeep it short.")
        copied = self.copy()
        edited = self.project.current(self.node)
        self.assertEqual((edited.kind, edited.copied, edited.snapshot["produced"]), ("edited", copied, "edited"))
        self.assertIn("does not say which fields", self.window.snapshot_note.text())
        self.assertIsNone(assembled.copied_at, "the revision that was not copied is no snapshot")
        before = edited.copied_at
        self.window.preview.setPlainText(edited.text)
        self.copy()
        self.assertEqual(edited.copied_at, before, "copying the same text again keeps the first Copy's time")


class FieldSourcesTest(Stage2TestCase):
    def test_defaults_and_earlier_fields_are_listed_added_by_choice_and_not_shown_in_descendants(self):
        self.project.fields = [Field("Constraints", "No network.")]
        self.node.fields = [Field("Audience", "Maintainers"), Field("Old", "switched off", enabled=False)]
        self.node.intent = "Write the release notes."
        self.window.select_node(self.node.id)
        self.window.refresh_prompt()
        self.assertFalse(self.window.earlier_box.isHidden())
        self.assertEqual([self.window.earlier_list.item(i).text() for i in range(self.window.earlier_list.count())],
                         ["Audience: Maintainers", "Old: switched off (switched off)"])
        self.assertEqual(self.window.prompt_fields.read(), [], "nothing is added by itself")
        self.assertNotIn("Maintainers", self.project.compile(self.node, True)[1])
        self.window.earlier_list.item(0).setSelected(True)
        self.window.add_from(self.window.earlier_list, "earlier")
        self.window.defaults_list.item(0).setSelected(True)
        self.window.add_from(self.window.defaults_list, "default")
        self.assertEqual([(f.name, f.value, f.origin) for f in self.window.prompt_fields.read()],
                         [("Audience", "Maintainers", "earlier"), ("Constraints", "No network.", "default")])
        self.assertEqual([f.name for f in self.node.fields], ["Audience", "Old"], "the originals stay")
        self.assertIn("- Audience: Maintainers\n- Constraints: No network.", self.project.compile(self.node, True)[1])
        child = self.window.create_node("Child", self.node)
        self.window.select_node(child.id)
        self.window.refresh_prompt()
        self.assertTrue(self.window.earlier_box.isHidden(), "a node's earlier fields are not shown in descendants")
        self.assertFalse(self.window.ancestors_note.isHidden())


class KnowledgeTest(Stage2TestCase):
    def test_shown_only_when_there_is_knowledge_to_deliver(self):
        self.window.select_node(self.node.id)
        self.window.refresh_prompt()
        self.assertTrue(self.window.knowledge_box.isHidden(), "nothing to deliver")
        child = self.window.create_node("Child", self.node)
        self.project.bind(child, uid())
        update = self.window.publish_update(child, "Use port 8443 for the test server.", [], None)
        self.window.select_node(self.node.id)
        self.window.refresh_prompt()
        self.assertFalse(self.window.knowledge_box.isHidden(), "an update not seen in this conversation")
        self.add_turns(live_turn("Use port 8443 for the test server. Continue.", "Ok.", 1000))
        self.window.refresh_prompt()
        self.assertTrue(self.window.knowledge_box.isHidden(), "the conversation holds it already")
        self.window.update_action("use", update.id)
        self.window.refresh_prompt()
        self.assertFalse(self.window.knowledge_box.isHidden(), "an existing selection stays visible")
        self.assertIn("Use port 8443", self.window.context_summary.text())
        self.node.intent = "Continue."
        inputs = self.project.prompt_inputs(self.node, True)
        self.assertEqual([detail for _, detail in inputs.knowledge], ["Use port 8443 for the test server."],
                         "nothing is included that the section does not show")
        self.assertEqual(updates.DELIVERY["observed"], "Observed unchanged")

    def test_reviewed_context_only_where_the_conversation_has_no_inherited_history(self):
        source = Source(self.node.thread, uid(), "i", "Assistant", "Expiry is 45 seconds.")
        self.node.checkpoints = [Checkpoint(new_id(), "Expiry", "Summary", source, findings="45 seconds",
                                            review="Accepted")]
        fresh = self.window.create_node("Fresh child", self.node)
        self.window.select_node(fresh.id)
        self.window.refresh_prompt()
        self.assertFalse(self.window.knowledge_box.isHidden(), "reviewed context of its parent can be chosen")
        fork = self.window.create_node("Forked child", self.node)
        fork.origin.kind = "fork"
        self.window.select_node(fork.id)
        self.window.refresh_prompt()
        self.assertTrue(self.window.knowledge_box.isHidden(), "a fork inherits its history whatever is selected")


if __name__ == "__main__":
    unittest.main()
