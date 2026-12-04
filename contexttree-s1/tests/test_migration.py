"""Deterministic tests for the schema 1 to 2 state migration (S1 WP1)."""
from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from contexttree.project import MigrationError, load, new_id
from contexttree.prompting import internal_text

PARENT, CHILD, THREAD, FORK, CUTOFF = (new_id() for _ in range(5))
FIXTURES = Path(__file__).resolve().parent / "fixtures"
# S2R (schema 5) adds keys to the project and to nodes, and fields inside nested records (origins, receipts, applied
# states, updates).
S2R_PROJECT = {"consent_version", "guidance_since"}
S2R_NODE = {"guidance_copied", "guidance_left_out"}
# CW (schema 6) adds the working draft's intent to nodes, and the snapshot fields inside receipts.
CW_NODE = {"intent"}


def expected_objectives(data):
    """Express legacy node fields using their current name for preservation comparisons."""
    for row in data["nodes"].values():
        row["objective"] = row.pop("task")
    return data


def contains(new, old) -> bool:
    """``new`` holds everything ``old`` holds, unchanged; dictionaries, also nested ones, may only have gained keys."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and contains(new[k], v) for k, v in old.items())
    if isinstance(old, list):
        return isinstance(new, list) and len(new) == len(old) and all(contains(n, o) for n, o in zip(new, old))
    return new == old


def node(key, title, parent=None, thread=None, kind="Fresh", source=None, cutoff=None, receipts=()):
    return {"id": key, "title": title, "parent": parent, "thread": thread, "kind": kind, "fork_source": source,
            "fork_cutoff": cutoff, "archived": False, "task": "", "task_state": "Planned",
            "verification": "Unverified", "fields": [], "prompt_fields": [], "context": [], "knowledge": [],
            "handoffs": [], "checkpoints": [], "artifacts": [], "receipts": list(receipts),
            "completion_revision": 0, "on_completion": False, "prepare_handoff": False}


def schema1(kind="Historical fork") -> dict:
    observed = {"version": "abc", "text": "t", "state": "Observed", "composer_input": None, "method": "Manual",
                "source": {"thread": THREAD, "turn": new_id(), "item": new_id(), "role": "User", "excerpt": "t"}}
    prepared = {"version": "def", "text": "u", "state": "Prepared", "source": None, "composer_input": None,
                "method": "Manual"}
    return {"schema": 1, "name": "Lab", "fields": [], "selected": PARENT, "intelligence": False,
            "additional_usage": False, "jobs": [],
            "nodes": {PARENT: node(PARENT, "Parent", thread=THREAD, receipts=[observed, prepared]),
                      CHILD: node(CHILD, "Fork", PARENT, FORK, kind, THREAD, CUTOFF)}}


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.path = Path(self.work.name) / "project.json"

    def tearDown(self):
        os.chmod(self.work.name, stat.S_IRWXU)
        self.work.cleanup()

    def write(self, data) -> bytes:
        raw = (json.dumps(data, indent=2) + "\n").encode()
        self.path.write_bytes(raw)
        return raw

    def backups(self):
        return sorted(Path(self.work.name).glob("project.json.schema1-backup-*"))

    def test_backup_is_written_first_then_the_file_is_migrated(self):
        raw = self.write(schema1())
        project = load(self.path)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), raw)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.path.read_text())["schema"], 7)  # Supported schemas now migrate to 7
        parent, child = project.nodes[PARENT], project.nodes[CHILD]
        self.assertEqual((parent.thread, parent.cwd), (THREAD, f"/work/.sessions/{PARENT}"))
        self.assertEqual((child.origin.kind, child.kind), ("fork", "Historical fork"))
        self.assertEqual(child.origin.boundary["anchor"], CUTOFF)
        self.assertEqual(child.origin.boundary["session"], f"codex:native:{THREAD}")
        observed, prepared = parent.receipts
        self.assertEqual((observed.state, observed.session, observed.prepared_at), ("Observed", THREAD, None))
        self.assertEqual((prepared.session, prepared.prepared_at), (None, None))
        again = load(self.path)
        self.assertEqual(again, project)
        self.assertEqual(len(self.backups()), 1, "an already migrated file needs no second backup")

    def test_failed_migration_refuses_and_leaves_the_file_untouched(self):
        raw = self.write(schema1(kind="Imported"))
        with self.assertRaisesRegex(MigrationError, "could not be migrated"):
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(len(self.backups()), 1)

    def test_no_backup_means_no_migration(self):
        raw = self.write(schema1())
        os.chmod(self.work.name, stat.S_IRUSR | stat.S_IXUSR)
        with self.assertRaisesRegex(MigrationError, "Could not write a backup"):
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_unknown_future_schema_is_refused(self):
        raw = self.write({**schema1(), "schema": 8})  # The next schema is unsupported.
        with self.assertRaisesRegex(ValueError, "Unsupported ContextTree state version"):
            load(self.path)
        self.assertEqual((self.path.read_bytes(), self.backups()), (raw, []))



class SchemaTwoMigrationTest(unittest.TestCase):
    """S1.5: state files written by the application at the starting commit 08730d4 (tests/fixtures)."""

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "project.json"

    def backups(self):
        return sorted(Path(self.work.name).glob("project.json.schema2-backup-*"))

    def test_backup_first_then_migrate_without_demoting_anything(self):
        for name in ("schema2-s1-smoke-08730d4.json", "schema2-composer-smoke-08730d4.json"):
            with self.subTest(fixture=name):
                for old in Path(self.work.name).iterdir():
                    old.unlink()
                raw = (FIXTURES / name).read_bytes()
                self.path.write_bytes(raw)
                before = expected_objectives(json.loads(raw))
                project = load(self.path)
                [backup] = self.backups()
                self.assertEqual(backup.read_bytes(), raw)
                self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
                self.assertEqual(json.loads(self.path.read_text())["schema"], 7)  # Supported schemas now migrate to 7
                self.assertEqual([(f.name, f.value, f.enabled, f.origin) for f in project.fields],
                                 [(f["name"], f["value"], f["enabled"], None) for f in before["fields"]])
                self.assertEqual(set(project.nodes), set(before["nodes"]))
                for key, row in before["nodes"].items():
                    node = project.nodes[key]
                    self.assertEqual([(f.name, f.value, f.enabled) for f in node.fields],
                                     [(f["name"], f["value"], f["enabled"]) for f in row["fields"]])
                    self.assertEqual([r.text for r in node.receipts], [r["text"] for r in row["receipts"]])
                    self.assertEqual((node.suggestions, node.dismissed), ([], []))
                    if row["receipts"]:
                        self.assertEqual(node.revision, len(row["receipts"]) - 1, "the last prompt is shown")
                        self.assertIsNone(project.prepared_receipt(node, False),
                                          "an earlier-format prompt is not copyable")
                    self.assertEqual(node.ready is None, row["ready"] is None)
                self.assertEqual(len(project.backlog), len(before["backlog"]))
                self.assertEqual(len(project.operations), len(before["operations"]))
                self.assertEqual(load(self.path), project)
                self.assertEqual(len(self.backups()), 1, "a migrated file needs no second backup")

    def test_a_migrated_node_prepares_a_clean_copyable_prompt_again(self):
        self.path.write_bytes((FIXTURES / "schema2-composer-smoke-08730d4.json").read_bytes())
        project = load(self.path)
        [node] = project.nodes.values()
        self.assertIn("ContextTree prompt:", project.current(node).text)
        receipt = project.prepare_receipt(node, started=False)
        self.assertIs(project.prepared_receipt(node, False), receipt)
        self.assertEqual(internal_text(receipt.text), [])
        self.assertEqual(project.restore_previous(node).kind, "legacy", "the earlier prompt stays restorable")
        self.assertIsNone(project.prepared_receipt(node, False))

    def test_failed_migration_refuses_and_leaves_the_file_untouched(self):
        data = json.loads((FIXTURES / "schema2-composer-smoke-08730d4.json").read_text())
        for node in data["nodes"].values():
            node["receipts"][0].pop("text")
        raw = (json.dumps(data, indent=2) + "\n").encode()
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(MigrationError, "could not be migrated to schema 7"):  # Current schema is 7
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), raw)


class SchemaThreeMigrationTest(unittest.TestCase):
    """S2: state files written by the application at the starting commit b369bd4 (tests/fixtures)."""

    FILES = ("schema3-s1-smoke-b369bd4.json", "schema3-s15-smoke-b369bd4.json")

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "project.json"

    def backups(self):
        return sorted(Path(self.work.name).glob("project.json.schema3-backup-*"))

    def test_backup_first_then_only_additions(self):
        for name in self.FILES:
            with self.subTest(fixture=name):
                for old in Path(self.work.name).iterdir():
                    old.unlink()
                raw = (FIXTURES / name).read_bytes()
                self.path.write_bytes(raw)
                before = expected_objectives(json.loads(raw))
                project = load(self.path)
                [backup] = self.backups()
                self.assertEqual(backup.read_bytes(), raw)
                self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
                after = json.loads(self.path.read_text())
                self.assertEqual(after["schema"], 7)  # Supported schemas now migrate to 7
                added_project = {"discovery_consent", "applied", "task_suggestions", "compactions", "updates"}
                added_node = {"discovery", "discovery_epoch", "update_context", "job_running", "interrupted"}
                self.assertEqual(set(after) - set(before), added_project | S2R_PROJECT)
                for key in set(before) - {"schema", "nodes", "backlog", "operations", "jobs"}:
                    self.assertEqual(after[key], before[key], key)
                self.assertEqual(set(after["nodes"]), set(before["nodes"]))
                for key, row in before["nodes"].items():
                    new = after["nodes"][key]
                    self.assertEqual(set(new) - set(row), added_node | S2R_NODE | CW_NODE)
                    self.assertTrue(contains(new, row), key)  # S2R adds fields inside origins and receipts
                    self.assertEqual((new["discovery"], new["discovery_epoch"]), (False, 0), "discovery stays off")
                for old_rows, new_rows, extra in ((before["backlog"], after["backlog"], {"suggestion", "context", "why"}),
                                                  (before["operations"], after["operations"], {"suggestion"})):
                    self.assertEqual(len(old_rows), len(new_rows))
                    for old, new in zip(old_rows, new_rows):
                        self.assertEqual(set(new) - set(old), extra)
                        self.assertEqual({k: new[k] for k in old}, old)
                self.assertFalse(project.discovery_consent)
                self.assertEqual(load(self.path), project)
                self.assertEqual(len(self.backups()), 1, "a migrated file needs no second backup")

    def test_failed_migration_refuses_and_leaves_the_file_untouched(self):
        data = json.loads((FIXTURES / "schema3-s1-smoke-b369bd4.json").read_text())
        data["backlog"][0]["source_node"] = new_id()
        raw = (json.dumps(data, indent=2) + "\n").encode()
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(MigrationError, "could not be migrated to schema 7"):  # Current schema is 7
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), raw)

    def test_no_backup_means_no_migration(self):
        raw = (FIXTURES / "schema3-s15-smoke-b369bd4.json").read_bytes()
        self.path.write_bytes(raw)
        os.chmod(self.work.name, 0o500)
        try:
            with self.assertRaisesRegex(MigrationError, "backup"):
                load(self.path)
        finally:
            os.chmod(self.work.name, 0o700)
        self.assertEqual(self.path.read_bytes(), raw)


class SchemaFourMigrationTest(unittest.TestCase):
    """S2R: state files written by the application at the starting commit df46f17, and by c2f149a, whose code is the
    same (tests/fixtures). Backup first, then additions only; consent for the S2 instruction does not carry over."""

    FILES = ("schema4-s1-smoke-df46f17.json", "schema4-s2-smoke-df46f17.json",
             "schema4-s2-update-smoke-df46f17.json", "schema4-s2-cards-c2f149a.json")

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "project.json"

    def backups(self):
        return sorted(Path(self.work.name).glob("project.json.schema4-backup-*"))

    def test_backup_first_then_only_additions(self):
        for name in self.FILES:
            with self.subTest(fixture=name):
                for old in Path(self.work.name).iterdir():
                    old.unlink()
                raw = (FIXTURES / name).read_bytes()
                self.path.write_bytes(raw)
                before = expected_objectives(json.loads(raw))
                project = load(self.path)
                [backup] = self.backups()
                self.assertEqual(backup.read_bytes(), raw)
                self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
                after = json.loads(self.path.read_text())
                self.assertEqual((before["schema"], after["schema"]), (4, 7))
                self.assertEqual(set(after) - set(before), S2R_PROJECT)
                for key in set(before) - {"schema"}:
                    self.assertTrue(contains(after[key], before[key]), key)
                for key, row in before["nodes"].items():
                    self.assertEqual(set(after["nodes"][key]) - set(row), S2R_NODE | CW_NODE)
                    self.assertIsNone(after["nodes"][key]["origin"]["suggestion"])
                for row in after["applied"]:
                    self.assertEqual((row["in_effect"], row["source"], row["provisional"], row["prompt_delivered"]),
                                     (row["applied"], "signal", False, None))
                    self.assertEqual(row["hook_delivered"], row["version"] if row["added"] != "none" else None)
                self.assertEqual(after["consent_version"], "discovery-1" if before["discovery_consent"] else None)
                self.assertEqual(project.consent_state(), "changed" if before["discovery_consent"] else "none")
                self.assertEqual([s.origin for s in project.task_suggestions], ["suggested"] * len(
                    before["task_suggestions"]))
                self.assertEqual(load(self.path), project)
                self.assertEqual(len(self.backups()), 1, "a migrated file needs no second backup")

    def test_consent_for_the_s2_instruction_does_not_carry_over(self):
        from contexttree import discovery, guidance
        self.path.write_bytes((FIXTURES / "schema4-s2-smoke-df46f17.json").read_bytes())
        project = load(self.path)
        on = [n for n in project.nodes.values() if n.discovery and not n.archived]
        self.assertTrue(on, "the fixture has nodes with discovery on")
        for node in on:
            self.assertEqual(discovery.in_effect(project, node, blocked=False), (False, "consent_changed"))
            self.assertTrue(node.discovery, "the per-node setting stays")
        self.assertFalse(project.create("New").discovery, "new nodes start off until consent is given again")
        project.give_consent(True)
        self.assertEqual((project.consent_state(), project.consent_version), ("given", guidance.VERSION))
        self.assertEqual(discovery.in_effect(project, on[0], blocked=False), (True, None))

    def test_s2_cards_keep_working(self):
        from contexttree import discovery
        self.path.write_bytes((FIXTURES / "schema4-s2-cards-c2f149a.json").read_bytes())
        project = load(self.path)
        made = project.task_suggestions
        self.assertEqual(sorted(s.state for s in made), ["forked", "saved"])
        for suggestion in made:
            self.assertEqual((suggestion.origin, suggestion.version), ("suggested", discovery.BLOCK_VERSION))
            applied = next(a for a in project.applied if a.session == suggestion.session and
                           a.turn == suggestion.anchor)
            self.assertEqual((applied.evaluated, applied.effect), ("valid", True))
        forked = next(s for s in made if s.state == "forked")
        self.assertIn(forked.node, project.nodes)
        saved = next(s for s in made if s.state == "saved")
        self.assertEqual((project.item(saved.item).origin, project.item(saved.item).suggestion), ("suggested", saved.id))

    def test_failed_migration_refuses_and_leaves_the_file_untouched(self):
        data = json.loads((FIXTURES / "schema4-s2-smoke-df46f17.json").read_text())
        data["applied"][0].pop("added")
        raw = (json.dumps(data, indent=2) + "\n").encode()
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(MigrationError, "could not be migrated to schema 7"):
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), raw)

    def test_no_backup_means_no_migration(self):
        raw = (FIXTURES / "schema4-s2-smoke-df46f17.json").read_bytes()
        self.path.write_bytes(raw)
        os.chmod(self.work.name, 0o500)
        try:
            with self.assertRaisesRegex(MigrationError, "backup"):
                load(self.path)
        finally:
            os.chmod(self.work.name, 0o700)
        self.assertEqual(self.path.read_bytes(), raw)


class SchemaFiveMigrationTest(unittest.TestCase):
    """CW: a state file written by the code of the starting commit 4092576 (tests/fixtures). Backup first, then additions
    only: every field, description, suggestion, selection and receipt is kept, and nothing that was stored is added to
    a prompt by itself."""

    FILE = "schema5-cw-4092576.json"

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "project.json"
        self.raw = (FIXTURES / self.FILE).read_bytes()
        self.path.write_bytes(self.raw)

    def backups(self):
        return sorted(Path(self.work.name).glob("project.json.schema5-backup-*"))

    def test_backup_first_then_only_additions(self):
        before = expected_objectives(json.loads(self.raw))
        project = load(self.path)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), self.raw)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        after = json.loads(self.path.read_text())
        self.assertEqual((before["schema"], after["schema"]), (5, 7))
        self.assertEqual(set(after) - set(before), set())
        for key in set(before) - {"schema"}:
            self.assertTrue(contains(after[key], before[key]), key)
        for key, row in before["nodes"].items():
            new = after["nodes"][key]
            self.assertEqual((set(new) - set(row), new["intent"]), (CW_NODE, ""))
            for old, receipt in zip(row["receipts"], new["receipts"]):
                self.assertEqual(set(receipt) - set(old), {"copied_at", "snapshot"})
                self.assertEqual((receipt["copied_at"], receipt["snapshot"]), (None, {"earlier": True}),
                                 "kept as a snapshot without inputs")
        self.assertEqual(load(self.path), project)
        self.assertEqual(len(self.backups()), 1, "a migrated file needs no second backup")

    def test_nothing_stored_is_added_to_a_prompt_by_itself(self):
        project = load(self.path)
        root = next(n for n in project.nodes.values() if n.title == "Bookstore")
        child = next(n for n in project.nodes.values() if n.title == "Catalogue")
        self.assertEqual(root.objective, "Build an online bookstore with a catalogue and a cart.", "the objective text")
        self.assertIn("Book lovers", child.receipts[0].text, "the fixture's child prompt carried the parent's field")
        for node in (root, child):
            for started in (True, False):
                self.assertIsNone(project.prepared_receipt(node, started), "an earlier prompt is never copied as is")
            self.assertTrue(node.receipts, "and it is kept")
        inputs = project.prompt_inputs(root, True)
        self.assertEqual((inputs.fields, inputs.open_points),
                         ((("Format", "Numbered steps"), ("Testing", "Unit tests for the cart.")), ("Deadline",)),
                         "the fields of This prompt are the working draft's")
        self.assertEqual([topic for topic, _ in inputs.knowledge], ["Database", "Update from “Catalogue”"],
                         "existing selections are kept")
        for stored in ("No network access", "Formal", "Book lovers", "Budget", "Search"):
            self.assertNotIn(stored, inputs.user_text(), "project defaults and earlier fields are not used")
        self.assertEqual([(f.name, f.value) for f in root.fields], [("Audience", "Book lovers"), ("Budget", "")])
        self.assertEqual([(s.name, s.value, s.basis) for s in project.pending_suggestions(root)],
                         [("Payments", "Card payments", "example"), ("Hosting", "", "example")])
        self.assertEqual(root.dismissed, ["colour scheme"])
        with self.assertRaisesRegex(ValueError, "not sent again"):
            project.compile(root, True)
        root.intent = "Add a wish list."
        text = project.compile(root, True)[1]
        self.assertTrue(text.startswith("Add a wish list.\n\nRequirements:\n- Format: Numbered steps"))
        self.assertNotIn("Build an online bookstore", text)

    def test_failed_migration_refuses_and_leaves_the_file_untouched(self):
        data = json.loads(self.raw)
        next(iter(data["nodes"].values()))["receipts"][0].pop("text")
        raw = (json.dumps(data, indent=2) + "\n").encode()
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(MigrationError, "could not be migrated to schema 7"):
            load(self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        [backup] = self.backups()
        self.assertEqual(backup.read_bytes(), raw)


class SchemaSixMigrationTest(unittest.TestCase):
    def test_rename_preserves_all_values_and_backup_and_roundtrips(self):
        raw = (FIXTURES / "schema6-cw-f1.json").read_bytes()
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "project.json"
            path.write_bytes(raw)
            project = load(path)
            expected = expected_objectives(json.loads(raw))
            expected["schema"] = 7
            self.assertEqual(json.loads(path.read_text()), expected)
            [backup] = path.parent.glob("project.json.schema6-backup-*")
            self.assertEqual(backup.read_bytes(), raw)
            self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
            self.assertEqual(load(path), project)
            self.assertEqual(len(list(path.parent.glob("*backup-*"))), 1)
            self.assertTrue(any(n.objective == "" for n in project.nodes.values()))

    def test_missing_invalid_and_conflicting_objectives_refuse_without_replacing_state(self):
        for issue in ("missing", "invalid", "conflict"):
            with self.subTest(issue=issue), tempfile.TemporaryDirectory() as work:
                data = json.loads((FIXTURES / "schema6-cw-f1.json").read_bytes())
                row = next(iter(data["nodes"].values()))
                if issue == "missing":
                    row.pop("task")
                elif issue == "invalid":
                    row["task"] = None
                else:
                    row["objective"] = row["task"]
                raw = json.dumps(data).encode()
                path = Path(work) / "project.json"
                path.write_bytes(raw)
                with self.assertRaises(MigrationError):
                    load(path)
                self.assertEqual(path.read_bytes(), raw)
                [backup] = path.parent.glob("*backup-*")
                self.assertEqual(backup.read_bytes(), raw)


class SchemaFourRecordsTest(unittest.TestCase):
    """S2: the new records round-trip, and a state that breaks their rules is refused without being changed."""

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / "project.json"
        self.path.write_bytes((FIXTURES / "schema3-s15-smoke-b369bd4.json").read_bytes())
        self.project = load(self.path)

    def test_records_round_trip(self):
        from contexttree.project import AppliedDiscovery, CompactionMark, ParentUpdate, TaskSuggestion, save
        node = next(iter(self.project.nodes.values()))
        self.project.discovery_consent = True
        self.project.applied.append(AppliedDiscovery("codex:native:s", "t", True, "full", "discovery-1", 1, node.id,
                                                     5, None, new_id()))
        self.project.task_suggestions.append(TaskSuggestion(new_id(), new_id(), "codex:native:s", "t", 1, "A", "B"))
        self.project.compactions.append(CompactionMark("codex:native:s", 6, "signal"))
        self.project.updates.append(ParentUpdate(new_id(), node.id, node.id, "note"))
        save(self.path, self.project)
        self.assertEqual(load(self.path), self.project)

    def test_broken_rules_are_refused(self):
        from contexttree.project import save
        node = next(iter(self.project.nodes.values()))
        applied = {"session": "codex:native:s", "turn": "t", "applied": True, "added": "full", "version": "v",
                   "epoch": 1, "node": node.id, "at": 5, "reason": None, "signal": None, "evaluated": None,
                   "detail": None}
        suggestion = {"id": new_id(), "record": "r", "session": "s", "anchor": "t", "position": 1, "title": "A",
                      "description": "B", "why": "", "context": "", "origin": "suggested", "version": None,
                      "state": "open", "node": None, "item": None, "operation": None, "created": ""}
        cases = {"two applied states for one turn": {"applied": [applied, applied]},
                 "applied without anything added": {"applied": [{**applied, "added": "none"}]},
                 "a suggestion recorded twice": {"task_suggestions": [suggestion, {**suggestion, "id": new_id()}]},
                 "an unknown suggestion state": {"task_suggestions": [{**suggestion, "state": "started"}]},
                 "a suggestion linked to a missing node": {"task_suggestions": [{**suggestion, "node": new_id()}]}}
        save(self.path, self.project)
        for name, change in cases.items():
            with self.subTest(name):
                data = json.loads(self.path.read_text())
                data.update(change)
                raw = (json.dumps(data) + "\n").encode()
                broken = Path(self.work.name) / "broken.json"
                broken.write_bytes(raw)
                with self.assertRaises(ValueError):
                    load(broken)
                self.assertEqual(broken.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
