"""Deterministic tests for saved tasks, pending operations, instruction texts and receipts (S1 WP4/WP5)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from contexttree import codex
from contexttree.backlog import (
    BacklogItem, Operation, fork_instruction, fresh_instruction, resolve_unknown, start_action, staleness,
    started_instruction, transition,
)
from contexttree.ledger import HistoryRead, Ledger, TurnObservation
from contexttree.project import Project, check_prompt_text, load, new_id, save

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def item(**changes) -> BacklogItem:
    values = dict(id=new_id(), title="Check expiry edge cases", description="Look at clock skew.",
                  origin="from_turn", source_node=new_id(), source_session=codex.ref(new_id()).key,
                  boundary={"session": "", "anchor": new_id(), "ordinal": 2, "precision": "exact"},
                  created=(NOW - timedelta(days=9)).isoformat())
    values.update(changes)
    return BacklogItem(**values)


def operation(item_id=None) -> Operation:
    return Operation(new_id(), "start", new_id(), codex.ref("01a23000-0000-7000-8000-000000000001").key,
                     {"anchor": new_id()}, new_id(), "/work/.sessions/x", "Title", item=item_id)


class BacklogStateTest(unittest.TestCase):
    def test_state_machine(self):
        entry = item()
        self.assertEqual(transition(entry, "start"), "start_pending")
        self.assertEqual(transition(entry, "not_started"), "saved")
        transition(entry, "start")
        self.assertEqual(transition(entry, "started"), "started")
        self.assertEqual(transition(entry, "archive"), "archived")
        self.assertEqual(transition(entry, "restore"), "started", "a started item keeps its node link")
        fresh = item()
        transition(fresh, "archive")
        self.assertEqual(transition(fresh, "restore"), "saved")
        for state, event in (("archived", "start"), ("start_pending", "archive"), ("saved", "started"),
                             ("saved", "restore")):
            with self.subTest(state=state, event=event), self.assertRaises(ValueError):
                transition(item(state=state), event)

    def test_start_is_idempotent(self):
        self.assertEqual(start_action(item(), None), "start")
        self.assertEqual(start_action(item(state="started", node=new_id()), None), "open")
        pending = operation()
        self.assertEqual(start_action(item(state="start_pending"), pending), "wait")
        pending.state = "recovery"
        self.assertEqual(start_action(item(state="start_pending"), pending), "recover")
        self.assertEqual(start_action(item(state="archived"), None), "restore_first")

    def test_unknown_outcome_is_reconciled_never_retried(self):
        op = operation()
        source = "01a23000-0000-7000-8000-000000000001"
        fork = new_id()
        self.assertEqual(resolve_unknown(op, True, [(fork, source)]), ("complete", fork))
        self.assertEqual(resolve_unknown(op, True, []), ("not_created", None))
        self.assertEqual(resolve_unknown(op, False, []), ("recovery", None))
        self.assertEqual(resolve_unknown(op, False, [(fork, source)]), ("recovery", None))
        self.assertEqual(resolve_unknown(op, True, [(fork, source), (new_id(), source)]), ("recovery", None))
        self.assertEqual(resolve_unknown(op, True, [(fork, None)]), ("recovery", None))

    def test_staleness_uses_only_existing_evidence(self):
        entry = item(workspace={"kind": "unborn", "revision": None, "dirty": True})
        self.assertEqual(staleness(entry, NOW, 23, "abc"), "saved 9 days ago · 23 turns since in the source conversation")
        self.assertEqual(staleness(entry, NOW, None, None), "saved 9 days ago")
        entry.workspace = {"kind": "git", "revision": "a" * 40, "dirty": False}
        self.assertIn("workspace revision changed (aaaaaaaa to bbbbbbbb)", staleness(entry, NOW, 1, "b" * 40))
        self.assertIn("same workspace revision", staleness(entry, NOW, 1, "a" * 40))
        self.assertEqual(staleness(item(created=(NOW - timedelta(hours=3)).isoformat()), NOW, 1, None),
                         "saved 3 hours ago · 1 turn since in the source conversation")

    def test_backlog_and_operations_persist(self):
        project = Project()
        node = project.create("Root")
        entry = item(source_node=node.id)
        project.backlog.append(entry)
        project.operations.append(Operation(new_id(), "fork", node.id, entry.source_session, entry.boundary,
                                            new_id(), "/work/.sessions/y", "Child"))
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "project.json"
            save(path, project)
            restored = load(path)
        self.assertEqual(restored.backlog, project.backlog)
        self.assertEqual(restored.operations, project.operations)


class InstructionTextTest(unittest.TestCase):
    def test_three_cases_keep_their_distinctions(self):
        forked = fork_instruction("Try a 30 s expiry", "Compare with 45 s.", "Research", 3)
        for expected in ("Try a 30 s expiry", "Compare with 45 s.", 'inherited from "Research"', "turn 3",
                         "Work only on this task here."):
            self.assertIn(expected, forked)
        started = started_instruction("Edge cases", "", "2026-12-01", "Root", 2)
        for expected in ("saved for later on 2026-12-01", 'forked from "Root"', "turn 2",
                         "Workspace files may have changed", "check earlier findings"):
            self.assertIn(expected, started)
        fresh = fresh_instruction("Edge cases", "Clock skew.", "Root", 2, ["What about skew?\x1b[2J"],
                                  "Use 45 s." + "y" * 2000, ["The stored agent text is incomplete."])
        for expected in ("No earlier conversation history is available", 'quoted from "Root", turn 2',
                         "Verify it before relying on it", "> You: What about skew?", "> Agent: Use 45 s.",
                         "shortened to 1500 characters", "The stored agent text is incomplete."):
            self.assertIn(expected, fresh)
        check_prompt_text(fresh)
        missing = fresh_instruction("Edge cases", "", "Root", 2, [], None, [])
        self.assertIn("is not available, so nothing is quoted", missing)
        self.assertNotIn("inherited", missing)
        self.assertNotIn("approximate", started + fresh)

    def test_a_quick_capture_point_is_stated_as_approximate(self):
        started = started_instruction("Idea", "", "2026-12-01", "Root", 3, "approximate")
        self.assertIn("(turn 3, an approximate point: the last finished turn when the task was captured)", started)
        fresh = fresh_instruction("Idea", "", "Root", 3, ["q"], "a", [], "approximate")
        self.assertIn('quoted from "Root", turn 3, an approximate point', fresh)


class ReceiptTest(unittest.TestCase):
    def observe(self, ledger, session, anchor, text, started_ms, complete=True):
        turn = TurnObservation(anchor, "completed", "conversation", started_ms // 1000, started_ms // 1000 + 1,
                               1000, started_ms, [(new_id(), text, started_ms)], ("msg_1", "ok"))
        previous = [] if not ledger.history(codex.ref(session).key) else [
            TurnObservation(r.anchor, "completed", r.kind, r.started, r.completed, r.duration_ms, r.started_ms,
                            [(m.anchor, m.text, m.started_ms) for m in r.user_messages],
                            (r.agent_result.anchor, r.agent_result.text) if r.agent_result else None)
            for _, r in ledger.timeline(codex.ref(session).key)]
        ledger.apply(HistoryRead(codex.ref(session), complete, previous + [turn]), owner_live=True, now="t")

    def test_receipts_are_bound_to_node_session_and_revision(self):
        # CW Section 4.4: a revision is observed only once it was copied, from a message sent after its Copy.
        project, ledger = Project(), Ledger()
        node = project.create("Fork", objective="Work only on this task here.")
        receipt = project.prepare_receipt(node, started=False)
        self.assertIsNone(receipt.session, "prepared before the node is bound")
        session = new_id()
        self.observe(ledger, session, new_id(), receipt.text, receipt.prepared_at - 5000)
        project.bind(node, session)
        self.assertEqual(receipt.session, session)
        project.record_copy(node, receipt, receipt.text, False)
        self.assertFalse(project.observe_receipts(node, ledger), "a message from before the Copy never counts")
        self.observe(ledger, session, new_id(), receipt.text + "\n  ", receipt.copied_at + 5000)
        self.assertTrue(project.observe_receipts(node, ledger))
        self.assertEqual((receipt.state, receipt.source.thread), ("Observed", session))
        uncopied = project.create("Uncopied", objective="Another exact text.")
        project.bind(uncopied, new_id())
        never = project.prepare_receipt(uncopied, started=False)
        self.observe(ledger, uncopied.thread, new_id(), never.text, never.prepared_at + 5000)
        self.assertFalse(project.observe_receipts(uncopied, ledger), "a revision never copied is never observed")
        other = project.create("Other", objective="Work only on this task here.")
        project.bind(other, new_id())
        moved = project.prepare_receipt(other, started=False)
        project.record_copy(other, moved, moved.text, False)
        self.observe(ledger, session, new_id(), moved.text, moved.copied_at + 9000)
        self.assertFalse(project.observe_receipts(other, ledger), "another session's message never counts")
        node.intent = "Changed request."
        revised = project.prepare_receipt(node, started=True)
        self.assertNotEqual(revised.version, receipt.version)
        self.assertEqual(revised.state, "Prepared")

    def test_no_observed_claim_without_a_complete_read(self):
        project, ledger = Project(), Ledger()
        node = project.create("Root", objective="Exact text.")
        session = new_id()
        project.bind(node, session)
        receipt = project.prepare_receipt(node, started=False)
        project.record_copy(node, receipt, receipt.text, False)
        self.observe(ledger, session, new_id(), receipt.text, receipt.copied_at + 1000, complete=False)
        self.assertFalse(project.observe_receipts(node, ledger))
        self.assertEqual(receipt.state, "Prepared")


if __name__ == "__main__":
    unittest.main()
