"""Deterministic tests for the observation ledger and the Codex mapping (S1 WP1).

Provider data here is synthetic, in the shape recorded on the pinned runtime by INV-1.
"""
from __future__ import annotations

import json
import unittest
import uuid

from contexttree import codex
from contexttree.ledger import TEXT_CAP_BYTES, HistoryRead, Ledger, lifecycle_for

NOW = "2026-12-01T09:00:00+00:00"


def uid() -> str:
    return str(uuid.uuid4())


def user(text: str, ms: int = 1_000_000) -> dict:
    return {"type": "userMessage", "id": uid(), "clientId": uid(), "startedAtMs": ms, "completedAtMs": ms,
            "content": [{"type": "text", "text": text, "text_elements": []}]}


def agent(text: str, ms: int = 1_000_500) -> dict:
    return {"type": "agentMessage", "id": "msg_" + uid()[:8], "text": text, "phase": None,
            "startedAtMs": ms, "completedAtMs": ms}


def command(cmd: str, source: str = "userShell", status: str = "completed", exit_code: int = 0) -> dict:
    return {"type": "commandExecution", "id": uid(), "command": f"/usr/bin/bash -lc '{cmd}'", "cwd": "/work/x",
            "source": source, "status": status, "exitCode": exit_code, "durationMs": 10,
            "commandActions": [{"type": "listFiles", "command": cmd, "path": None}],
            "aggregatedOutput": "OUTPUT-MUST-NOT-BE-STORED", "startedAtMs": 1, "completedAtMs": 2}


def turn(items, status: str = "completed", started: int = 1000, completed: int | None = 1005,
         anchor: str | None = None) -> dict:
    anchor = anchor or uid()
    return {"id": anchor, "rootTurnId": anchor, "items": list(items), "itemsView": "full", "status": status,
            "error": None, "startedAt": started, "completedAt": completed,
            "durationMs": None if completed is None else 5000}


def read(session: str, turns, complete: bool = True, problem: str | None = None) -> HistoryRead:
    return HistoryRead(codex.ref(session), complete, [codex.observe_turn(t) for t in turns], problem,
                       None if complete else "synthetic failure")


def conversation(n: int, prefix: str = "turn") -> list[dict]:
    return [turn([user(f"{prefix} {i}", 1_000_000 + i * 10_000), agent(f"answer {i}")], started=1000 + i * 10,
                 completed=1005 + i * 10) for i in range(1, n + 1)]


class RecordShapeTest(unittest.TestCase):
    def test_several_messages_none_compaction_and_interrupted_shapes(self):
        session = uid()
        steering = turn([user("first"), agent("partial"), user("sent while working", 1_000_300), agent("final")])
        shell = turn([command("ls -a")])
        compact = turn([{"type": "contextCompaction", "id": uid(), "startedAtMs": 5, "completedAtMs": 6}])
        interrupted = turn([user("write an essay")], status="interrupted")
        empty = turn([])
        launcher = turn([user("run it"), command("echo hi", source="unifiedExecStartup", status="failed",
                                                 exit_code=101), agent("it failed")])
        ledger = Ledger()
        ledger.apply(read(session, [steering, shell, compact, interrupted, empty, launcher]), owner_live=False,
                     now=NOW)
        records = [record for _, record in ledger.timeline(codex.ref(session).key)]
        self.assertEqual([r.kind for r in records],
                         ["conversation", "user_command", "compaction", "conversation", "other", "conversation"])
        self.assertEqual([m.text for m in records[0].user_messages], ["first", "sent while working"])
        self.assertEqual(records[0].agent_result.text, "final")
        self.assertEqual((records[1].user_messages, records[1].commands[0].short), ([], "ls -a"))
        self.assertEqual((records[1].commands[0].origin, records[1].commands[0].exit_code), ("user", 0))
        self.assertEqual((records[3].lifecycle, records[3].agent_result), ("interrupted", None))
        failed = records[5].commands[0]
        self.assertEqual((failed.origin, failed.state, failed.exit_code), ("agent_session_start", "failed", 101))
        self.assertNotIn("OUTPUT-MUST-NOT-BE-STORED", json.dumps(ledger.to_json()))


class LifecycleAndPresenceTest(unittest.TestCase):
    def test_running_turn_is_open_only_with_a_live_owner(self):
        self.assertEqual(lifecycle_for("running", False, True), "open")
        self.assertEqual(lifecycle_for("running", False, False), "unknown")
        self.assertEqual(lifecycle_for("running", True, True), "did_not_finish")
        session = uid()
        running = turn([user("still working")], status="interrupted", completed=None)
        ledger = Ledger()
        ledger.apply(read(session, [running]), owner_live=True, now=NOW)
        record = ledger.record_at(codex.ref(session).key, running["id"])
        self.assertEqual(record.lifecycle, "open")
        ledger.apply(read(session, [running]), owner_live=False, now=NOW)
        self.assertEqual(record.lifecycle, "unknown")
        ledger.apply(read(session, [running, *conversation(1)]), owner_live=False, now=NOW)
        self.assertEqual(record.lifecycle, "did_not_finish")
        done = dict(running, status="completed", completedAt=1009, items=[*running["items"], agent("done")])
        ledger.apply(read(session, [done]), owner_live=False, now=NOW)
        self.assertEqual((record.lifecycle, record.agent_result.text), ("completed", "done"))

    def test_partial_or_failed_reads_never_mark_absent_and_presence_never_changes_lifecycle(self):
        session = uid()
        key = codex.ref(session).key
        first, second = conversation(2)
        ledger = Ledger()
        ledger.apply(read(session, [first, second]), owner_live=False, now=NOW)
        records = [ledger.record_at(key, t["id"]) for t in (first, second)]
        ledger.apply(read(session, [], complete=False, problem="timeout"), owner_live=False, now=NOW)
        self.assertEqual([r.presence for r in records], ["unverified", "unverified"])
        self.assertEqual(ledger.history(key).read_state, "failed")
        ledger.apply(read(session, [first], complete=False, problem="timeout"), owner_live=False, now=NOW)
        self.assertEqual([r.presence for r in records], ["present", "unverified"])
        ledger.apply(read(session, [first]), owner_live=False, now=NOW)
        self.assertEqual([r.presence for r in records], ["present", "absent"])
        self.assertEqual([r.lifecycle for r in records], ["completed", "completed"])
        self.assertIn(records[1].id, ledger.records)
        self.assertFalse(ledger.verified(key, second["id"]))

    def test_reconciling_twice_is_idempotent_and_incremental(self):
        session = uid()
        turns = conversation(3)
        ledger = Ledger()
        first = ledger.apply(read(session, turns), owner_live=False, now=NOW)
        self.assertEqual(len(first.created), 3)
        revisions = {r.id: r.revision for r in ledger.records.values()}
        again = ledger.apply(read(session, turns), owner_live=False, now=NOW)
        self.assertFalse(again.changed)
        self.assertEqual({r.id: r.revision for r in ledger.records.values()}, revisions)
        more = ledger.apply(read(session, turns + conversation(1, "later")), owner_live=False, now=NOW)
        self.assertEqual(len(more.created), 1)
        self.assertEqual(len(ledger.records), 4)


class FakeServer:
    """Answers history pages from a synthetic session; optionally fails on one page."""

    def __init__(self, turns, fail_on_page=None):
        self.turns, self.fail_on_page, self.calls = turns, fail_on_page, []

    def call(self, method, params, timeout=12):
        self.calls.append((method, dict(params)))
        start = int(params.get("cursor") or 0)
        if self.fail_on_page is not None and len(self.calls) == self.fail_on_page:
            raise TimeoutError("synthetic")
        end = start + params["limit"]
        return {"data": self.turns[start:end], "nextCursor": str(end) if end < len(self.turns) else None}


class PaginationTest(unittest.TestCase):
    def test_reads_every_page_with_content_and_stops_cleanly_on_failure(self):
        session = uid()
        turns = conversation(43)
        server = FakeServer(turns)
        history = codex.read_history(server, session, page=10)
        self.assertTrue(history.complete)
        self.assertEqual([t.user_messages[0][1] for t in history.turns], [f"turn {i}" for i in range(1, 44)])
        self.assertEqual(len(server.calls), 5)
        self.assertTrue(all(p["limit"] == 10 and p["itemsView"] == "full" for _, p in server.calls))
        partial = codex.read_history(FakeServer(turns, fail_on_page=3), session, page=10)
        self.assertFalse(partial.complete)
        self.assertEqual((len(partial.turns), partial.problem), (20, "timeout"))
        ledger = Ledger()
        ledger.apply(history, owner_live=False, now=NOW)
        ledger.apply(partial, owner_live=False, now=NOW)
        presences = {occ.presence for occ, _ in ledger.timeline(codex.ref(session).key)}
        self.assertEqual(presences, {"present", "unverified"})


class LineageTest(unittest.TestCase):
    def test_fork_and_fork_of_fork_reference_origin_records_without_duplicates(self):
        parent, child, grandchild = uid(), uid(), uid()
        p_turns = conversation(5, "parent")
        c_new = conversation(1, "child")
        g_new = conversation(1, "grandchild")
        ledger = Ledger()
        ledger.apply(read(parent, p_turns), owner_live=False, now=NOW)
        ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[2]["id"], codex.LINEAGE_BASIS)
        ledger.apply(read(child, p_turns[:3] + c_new), owner_live=False, now=NOW)
        ledger.set_lineage(codex.ref(grandchild).key, codex.ref(child).key, c_new[0]["id"], codex.LINEAGE_BASIS)
        ledger.apply(read(grandchild, p_turns[:3] + c_new + g_new), owner_live=False, now=NOW)
        for _ in range(2):
            for session, turns in ((parent, p_turns), (child, p_turns[:3] + c_new),
                                   (grandchild, p_turns[:3] + c_new + g_new)):
                ledger.apply(read(session, turns), owner_live=False, now=NOW)
        self.assertEqual(len(ledger.records), 7)
        child_rows = ledger.timeline(codex.ref(child).key)
        self.assertEqual([occ.inherited for occ, _ in child_rows], [True, True, True, False])
        self.assertEqual([r.session for _, r in child_rows], [codex.ref(parent).key] * 3 + [codex.ref(child).key])
        grand_rows = ledger.timeline(codex.ref(grandchild).key)
        self.assertEqual([r.id for _, r in grand_rows[:4]], [r.id for _, r in child_rows])
        self.assertEqual(ledger.history(codex.ref(grandchild).key).lineage.inherited, 4)
        stranger = uid()
        self.assertIsNone(ledger.record_at(codex.ref(stranger).key, p_turns[0]["id"]))

    def test_child_read_before_parent_does_not_duplicate_records(self):
        parent, child = uid(), uid()
        p_turns = conversation(5)
        ledger = Ledger()
        ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[2]["id"], codex.LINEAGE_BASIS)
        ledger.apply(read(child, p_turns[:3] + conversation(1, "new")), owner_live=False, now=NOW)
        ledger.apply(read(parent, p_turns), owner_live=False, now=NOW)
        self.assertEqual(len(ledger.records), 6)
        self.assertEqual([r.id for _, r in ledger.timeline(codex.ref(child).key)][:3],
                         [r.id for _, r in ledger.timeline(codex.ref(parent).key)][:3])


    def test_lineage_does_not_depend_on_reading_order(self):
        """S1.5 WP9: a grandchild read before its parent (itself a fork) and before the original."""
        parent, child, grandchild = uid(), uid(), uid()
        p_turns, c_new, g_new = conversation(5, "parent"), conversation(1, "child"), conversation(1, "grandchild")
        reads = {parent: p_turns, child: p_turns[:3] + c_new, grandchild: p_turns[:3] + c_new + g_new}
        for order in ((grandchild, child, parent), (grandchild, parent, child), (child, grandchild, parent),
                      (parent, child, grandchild)):
            with self.subTest(order=order):
                ledger = Ledger()
                ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[2]["id"], codex.LINEAGE_BASIS)
                ledger.set_lineage(codex.ref(grandchild).key, codex.ref(child).key, c_new[0]["id"],
                                   codex.LINEAGE_BASIS)
                for session in order + order:
                    ledger.apply(read(session, reads[session]), owner_live=False, now=NOW)
                self.assertEqual(len(ledger.records), 7, "no duplicated records")
                owners = [r.session for _, r in ledger.timeline(codex.ref(grandchild).key)]
                self.assertEqual(owners, [codex.ref(parent).key] * 3 + [codex.ref(child).key, codex.ref(grandchild).key])
                self.assertEqual([r.id for _, r in ledger.timeline(codex.ref(grandchild).key)][:3],
                                 [r.id for _, r in ledger.timeline(codex.ref(parent).key)][:3])

    def test_a_fork_inside_the_parents_inherited_turns_belongs_to_the_original(self):
        parent, child, grandchild = uid(), uid(), uid()
        p_turns, c_new = conversation(4, "parent"), conversation(1, "child")
        ledger = Ledger()
        ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[2]["id"], codex.LINEAGE_BASIS)
        ledger.set_lineage(codex.ref(grandchild).key, codex.ref(child).key, p_turns[1]["id"], codex.LINEAGE_BASIS)
        ledger.apply(read(grandchild, p_turns[:2] + conversation(1, "grandchild")), owner_live=False, now=NOW)
        ledger.apply(read(child, p_turns[:3] + c_new), owner_live=False, now=NOW)
        ledger.apply(read(parent, p_turns), owner_live=False, now=NOW)
        self.assertEqual(len(ledger.records), 6)
        self.assertEqual([r.session for _, r in ledger.timeline(codex.ref(grandchild).key)][:2],
                         [codex.ref(parent).key] * 2)


class StorageAndReceiptTest(unittest.TestCase):
    def test_long_message_is_flagged_and_never_matched(self):
        session = uid()
        long_text = "x" * (TEXT_CAP_BYTES + 10)
        ledger = Ledger()
        ledger.apply(read(session, [turn([user(long_text, 2_000_000), agent("ok")])]), owner_live=False, now=NOW)
        record = next(iter(ledger.records.values()))
        message = record.user_messages[0]
        self.assertTrue(message.truncated)
        self.assertEqual((len(message.text), message.original_bytes), (TEXT_CAP_BYTES, TEXT_CAP_BYTES + 10))
        self.assertTrue(record.limitations)
        key = codex.ref(session).key
        self.assertIsNone(ledger.observed_message(key, long_text, 0))
        self.assertIsNone(ledger.observed_message(key, message.text, 0))
        self.assertEqual(ledger.completed_messages(key), [(record.anchor, record.agent_result.anchor,
                                                           "Assistant", "ok")])

    def test_observed_needs_a_later_turn_exact_text_and_a_complete_read(self):
        session = uid()
        key = codex.ref(session).key
        prepared = "Task: check expiry\n\nContextTree prompt: abc123"
        older = turn([user(prepared, 1_000_000), agent("a", 1_000_500)])
        later = turn([user(prepared + "  ", 3_000_000), agent("b", 3_000_500)])
        ledger = Ledger()
        ledger.apply(read(session, [older]), owner_live=False, now=NOW)
        self.assertIsNone(ledger.observed_message(key, prepared, 2_000_000))
        ledger.apply(read(session, [older, later]), owner_live=False, now=NOW)
        record, message = ledger.observed_message(key, prepared, 2_000_000)
        self.assertEqual(record.anchor, later["id"])
        self.assertIsNone(ledger.observed_message(key, prepared.replace("\n\n", "\n"), 2_000_000))
        ledger.apply(read(session, [older], complete=False, problem="timeout"), owner_live=False, now=NOW)
        self.assertIsNone(ledger.observed_message(key, prepared, 2_000_000))

    def test_persistence_round_trip_and_duplicate_detection(self):
        parent, child = uid(), uid()
        p_turns = conversation(3)
        ledger = Ledger()
        ledger.apply(read(parent, p_turns), owner_live=False, now=NOW)
        ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[1]["id"], codex.LINEAGE_BASIS)
        ledger.apply(read(child, p_turns[:2]), owner_live=False, now=NOW)
        data = json.loads(json.dumps(ledger.to_json()))
        restored = Ledger.from_json(data)
        self.assertEqual(restored.to_json(), ledger.to_json())
        self.assertEqual(restored.record_at(codex.ref(child).key, p_turns[0]["id"]).session, codex.ref(parent).key)
        data["records"].append(dict(data["records"][0], id=uid()))
        with self.assertRaises(ValueError):
            Ledger.from_json(data)


if __name__ == "__main__":
    unittest.main()
