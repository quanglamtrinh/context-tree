import tempfile
import unittest
from pathlib import Path

from contexttree.project import Checkpoint, Field, Finding, Job, Project, Receipt, Source, load, new_id, save, sha


class ProjectTest(unittest.TestCase):
    def test_objective_initialization_and_independence(self):
        project = Project()
        for text, expected in (("", "Authentication"), ("  ", "Authentication"),
                               ("  Implement JWT.  ", "Implement JWT.")):
            node = project.create("  Authentication  ", objective=text)
            self.assertEqual((node.title, node.objective, node.intent), ("Authentication", expected, ""))
            node.title = "JWT"
            self.assertEqual(node.objective, expected)
            node.intent = "Inspect middleware."
            node.objective = "Validate expiry."
            self.assertEqual(node.intent, "Inspect middleware.")
        self.assertEqual(len(project.nodes), 3)

    def setUp(self):
        self.project = Project(fields=[Field("Tone", "Concise"), Field("Output", "Two bullets")])
        self.parent = self.project.create("Root")
        self.child = self.project.create("Research", self.parent.id, "Explain expiry")
        self.project.bind(self.parent, new_id())
        self.project.bind(self.child, new_id())
        self.source = Source(self.child.thread, new_id(), "item-1", "Assistant", "Expiry should be 45 seconds.")

    def checkpoint(self, node, source, value):
        checkpoint = Checkpoint(new_id(), "Expiry", "Evidence summary", source, findings=value, review="Accepted")
        node.checkpoints.append(checkpoint)
        self.project.complete(node, "Completed")
        return checkpoint

    def test_only_the_drafts_fields_and_no_ancestor_fields(self):
        # CW Sections 3.5 and 4.5: fields of ancestor nodes are never added to a node's prompts (this test checked
        # inheritance from the parent until then); project defaults and the node's earlier fields are added only by
        # choice; only the enabled fields of the working draft are used.
        self.parent.fields = [Field("tone", "Technical")]
        self.child.fields = [Field("Output", "Unused", False), Field("Earlier", "Not by itself")]
        self.child.prompt_fields = [Field("Audience", "Maintainers"), Field("Off", "Switched off", False)]
        before = [Field(**vars(f)) for f in self.parent.fields]
        version, prompt = self.project.compile(self.child, False)
        self.assertEqual(prompt, "Explain expiry\n\nRequirements:\n- Audience: Maintainers")
        for excluded in ("Technical", "Concise", "Two bullets", "Unused", "Not by itself", "Switched off"):
            self.assertNotIn(excluded, prompt)
        self.assertEqual(self.parent.fields, before)
        # S1.5 (handoff 2.3): no version tag is appended; the version is derived from the text itself.
        self.assertNotIn("ContextTree prompt", prompt)
        self.assertEqual(version, sha(prompt)[:12])

    def test_binding_does_not_replace_or_alias_an_exact_session(self):
        with self.assertRaises(ValueError):
            self.project.bind(self.child, self.parent.thread)
        with self.assertRaises(ValueError):
            self.project.bind(self.child, new_id())
        self.project.bind(self.child, self.child.thread)

    def test_compiler_rejects_terminal_controls(self):
        self.child.objective = "Proposed value\033[2J"
        with self.assertRaisesRegex(ValueError, "control characters"):
            self.project.compile(self.child)

    def test_duplicate_completion_publish_and_conflict_resolution(self):
        first = self.checkpoint(self.child, self.source, "45 seconds")
        self.assertFalse(self.project.complete(self.child, "Completed"))
        draft = self.project.handoff(self.child, first, "Expiry", "45 seconds")
        self.assertIs(draft, self.project.handoff(self.child, first, "Expiry", "45 seconds"))
        accepted = self.project.publish(self.child, draft)
        self.assertEqual(accepted.state, "Accepted")
        self.assertIs(accepted, self.project.publish(self.child, draft))
        other = self.project.create("Alternative", self.parent.id)
        self.project.bind(other, new_id())
        cp = self.checkpoint(other, Source(other.thread, new_id(), "item-2", "User", "30 seconds"), "30 seconds")
        conflict = self.project.publish(other, self.project.handoff(other, cp, "expiry", "30 seconds"))
        self.assertEqual([f.state for f in self.parent.knowledge], ["Accepted", "Conflict"])
        self.project.resolve(self.parent, conflict, replace=True)
        self.assertEqual([f.state for f in self.parent.knowledge], ["Superseded", "Accepted"])

    def test_reopening_makes_unpublished_handoff_stale(self):
        cp = self.checkpoint(self.child, self.source, "45 seconds")
        draft = self.project.handoff(self.child, cp, "Expiry", "45 seconds")
        self.project.complete(self.child, "In progress")
        self.project.complete(self.child, "Completed")
        with self.assertRaises(ValueError):
            self.project.publish(self.child, draft)
        self.assertNotEqual(draft.id, self.project.handoff(self.child, cp, "Expiry", "45 seconds").id)

    def test_fresh_child_copies_only_explicit_accepted_context(self):
        selected = Finding(new_id(), self.child.id, new_id(), "Expiry", "45 seconds", self.source, "Accepted")
        not_selected = Finding(new_id(), self.child.id, new_id(), "Unrelated", "Do not copy", self.source, "Accepted")
        self.parent.knowledge.extend([selected, not_selected])
        target = self.project.create("Implementation", self.parent.id, "Draft a note", [selected])
        self.assertEqual(target.context, [selected])
        self.assertIsNone(target.thread)
        self.assertNotIn("Do not copy", self.project.compile(target)[1])

    def test_state_roundtrip_and_interrupted_job_no_retry(self):
        self.child.receipts = [Receipt("abc", "original prompt", "Observed", self.source)]
        self.child.checkpoints = [Checkpoint(new_id(), "Title", "Summary", self.source)]
        self.project.jobs = [Job(new_id(), self.child.id, self.source, status="Running")]
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "project.json"
            save(path, self.project)
            restored = load(path)
        self.assertEqual(restored.nodes[self.child.id], self.child)
        self.assertEqual(restored.jobs[0].status, "Failed")
        self.assertIn("No automatic retry", restored.jobs[0].error)


if __name__ == "__main__":
    unittest.main()
