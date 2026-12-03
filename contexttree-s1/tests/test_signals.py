"""S2 WP3: signals and their store (parse, inbox, idempotent restart-safe processing, bounds, terminals)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from contexttree import signals
from contexttree.signals import SignalStore, TerminalEntry, parse


def raw(kind="prompt_submitted", **overrides) -> dict:
    data = {"signal": 1, "id": str(uuid.uuid4()), "kind": kind, "terminal": str(uuid.uuid4()),
            "session": str(uuid.uuid4()), "turn": str(uuid.uuid4()), "cwd": "/work/.sessions/x",
            "start": None, "at": 1796100000000, "reporter": "reporter-1",
            "applied": {"applied": True, "added": "full", "version": "discovery-1", "epoch": 1, "policy": 3,
                        "reason": None} if kind == "prompt_submitted" else None}
    data.update(overrides)
    return data


def drop(inbox: Path, data: dict) -> Path:
    path = inbox / f"{data['at']:013d}-{data['id']}.json"
    path.write_text(json.dumps(data))
    return path


class ParseTest(unittest.TestCase):
    def test_valid_signals_of_each_kind(self):
        self.assertTrue(parse(raw()).applied.applied)
        started = parse(raw("session_started", start="compacted", turn=None))
        self.assertEqual((started.start, started.applied), ("compacted", None))
        self.assertIsNone(parse(raw("turn_stopped")).applied)
        self.assertIsNone(parse(raw(terminal=None)).terminal)

    def test_anything_beyond_identifiers_times_and_the_applied_state_is_refused(self):
        refused = [raw(prompt="the user's prompt"), raw(answer="text"), raw(kind="tool_used"), raw(signal=2),
                   raw(session="not-an-id"), raw(at="now"), raw(at=True), raw(cwd="a\nb"),
                   raw("turn_stopped", start="new"), raw("session_started", start="cleared"),
                   raw(applied={"applied": True, "added": "none"}), raw(applied={"applied": False, "added": "full"}),
                   raw(applied={"applied": True, "added": "full", "text": "x"}), raw(applied=None),
                   raw("turn_stopped", applied={"applied": False, "added": "none"}), "not a dict"]
        for data in refused:
            with self.subTest(data=str(data)[:80]), self.assertRaises(ValueError):
                parse(data)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "signals"
        self.store = SignalStore(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_directories_are_private(self):
        for path in (self.root, self.store.inbox, self.store.terminals_dir):
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o700")

    def test_pending_is_oldest_first_and_ignores_partial_files(self):
        later = drop(self.store.inbox, raw(at=1796100000500))
        earlier = drop(self.store.inbox, raw(at=1796100000100))
        (self.store.inbox / ".1796100000000-partial.json.tmp").write_text("{")
        (self.store.inbox / "notes.txt").write_text("x")
        self.assertEqual(self.store.pending(), [earlier, later])

    def test_processing_twice_changes_nothing_also_after_a_restart(self):
        data = raw()
        path = drop(self.store.inbox, data)
        signal = self.store.load(path)
        self.assertFalse(self.store.seen(signal.id))
        self.store.finish(signal, path)
        self.assertFalse(path.exists())
        drop(self.store.inbox, data)  # the same signal again, e.g. a crash before the file was removed
        restarted = SignalStore(self.root)
        self.assertTrue(restarted.seen(data["id"]))
        self.assertEqual([restarted.load(p).id for p in restarted.pending()], [data["id"]])

    def test_signals_written_while_closed_are_processed_at_the_next_start(self):
        first, second = raw(at=1796100000001), raw("turn_stopped", at=1796100000002)
        drop(self.store.inbox, first)
        drop(self.store.inbox, second)
        restarted = SignalStore(self.root)
        self.assertEqual([restarted.load(p).id for p in restarted.pending()], [first["id"], second["id"]])

    def test_an_unusable_file_is_a_diagnostic_and_is_removed(self):
        bad = self.store.inbox / f"{1796100000000:013d}-{uuid.uuid4()}.json"
        bad.write_text(json.dumps(raw(prompt="secret")))
        self.assertIsNone(self.store.load(bad))
        self.assertFalse(bad.exists())
        self.assertEqual(self.store.diagnostics[-1]["code"], "unusable_signal")
        self.assertNotIn("secret", json.dumps(list(self.store.diagnostics)))
        huge = self.store.inbox / f"{1796100000000:013d}-{uuid.uuid4()}.json"
        huge.write_text(json.dumps(raw(cwd="/" + "a" * 5000)))
        self.assertIsNone(self.store.load(huge))

    def test_the_store_is_bounded(self):
        with mock.patch.object(signals, "INBOX_LIMIT", 3), mock.patch.object(signals, "DIAGNOSTIC_LIMIT", 2):
            store = SignalStore(self.root)
            kept = [drop(store.inbox, raw(at=1796100000000 + i)) for i in range(5)]
            self.assertEqual(store.pending(), kept[2:])
            self.assertEqual(len(store.diagnostics), 2)
        with mock.patch.object(signals, "PROCESSED_LIMIT", 2):
            store = SignalStore(self.root)
            items = [parse(raw()) for _ in range(3)]
            for item in items:
                store.finish(item, None)
            self.assertFalse(store.seen(items[0].id))
            self.assertTrue(store.seen(items[2].id))
            self.assertEqual(len(json.loads((self.root / "processed.json").read_text())), 2)
        with mock.patch.object(signals, "TERMINAL_LIMIT", 2):
            store = SignalStore(self.root)
            ids = [str(uuid.uuid4()) for _ in range(3)]
            for terminal in ids:
                store.write_policy(terminal, {"policy": 1})
                store.register(TerminalEntry(terminal, str(uuid.uuid4()), "t"))
            self.assertEqual(list(store.terminals), ids[1:])
            self.assertFalse(store.policy_dir(ids[0]).exists())

    def test_terminals_and_policies_persist_privately(self):
        terminal, node = str(uuid.uuid4()), str(uuid.uuid4())
        self.store.register(TerminalEntry(terminal, node, "2026-12-02T00:00:00+00:00", None))
        self.store.write_policy(terminal, {"policy": 1, "terminal": terminal})
        policy = self.store.policy_dir(terminal) / "policy.json"
        self.assertEqual(oct(policy.stat().st_mode & 0o777), "0o600")
        self.assertEqual(oct(policy.parent.stat().st_mode & 0o777), "0o700")
        restarted = SignalStore(self.root)
        self.assertEqual(restarted.terminal(terminal).node, node)
        self.assertIsNone(restarted.terminal(str(uuid.uuid4())))
        restarted.remove_policy(terminal)
        self.assertFalse(policy.parent.exists())
        with self.assertRaises(ValueError):
            restarted.write_policy("../escape", {})

    def test_a_symlinked_store_is_refused(self):
        target = Path(self.temp.name) / "elsewhere"
        target.mkdir()
        link = Path(self.temp.name) / "linked"
        os.symlink(target, link)
        with self.assertRaises(ValueError):
            SignalStore(link)


if __name__ == "__main__":
    unittest.main()
