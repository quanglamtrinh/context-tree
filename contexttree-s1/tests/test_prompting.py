"""Assemble without AI, the output contract, revisions and the inputs of a prompt (deterministic).

S1.5 WP3, rewritten for CW Section 4: a prompt is built only from the intent (or, by the one convenience, the objective
text), the fields added to the working draft and the knowledge to include. Earlier fields, project defaults and the
fields of ancestor nodes are never used by themselves."""
from __future__ import annotations

import re
import unittest

from contexttree.backlog import fork_instruction, fresh_instruction, started_instruction, task_instruction
from contexttree.project import Field, Finding, Project, Source, new_id
from contexttree.prompting import (
    BACKGROUND_HEADING, NO_REQUEST, NO_REQUEST_STARTED, REQUIREMENTS_HEADING, PromptInputs, assemble, build_key,
    internal_text, normalize_name,
)

A1 = ("Fix API validation", "Fix incorrect support status for unsupported methods.",
      [("Compatibility", "Preserve existing public behavior."), ("Testing", "Add regression tests."),
       ("Scope", "Minimal changes."), ("Output", "Explain root cause.")])
A5 = ("Draft a concise instruction for another agent to create a clothes website, with the fields and context "
      "provided in the latest contract.")


def node_with(project: Project, example, parent=None, *, intent: str = ""):
    title, objective, fields = example
    node = project.create(title, parent, objective)
    node.intent = intent
    node.prompt_fields = [Field(name, value) for name, value in fields]
    return node


def accepted_finding(key: str, value: str) -> Finding:
    source = Source(new_id(), new_id(), "item", "Assistant", value)
    return Finding(new_id(), new_id(), new_id(), key, value, source, "Accepted")


class AssembleTest(unittest.TestCase):
    def test_the_intent_then_the_fields_then_the_knowledge(self):
        project = Project()
        node = node_with(project, A1, intent="Find why unsupported methods report the wrong status, then fix it.")
        self.assertEqual(project.compile(node, True)[1], (
            "Find why unsupported methods report the wrong status, then fix it.\n\n"
            "Requirements:\n- Compatibility: Preserve existing public behavior.\n- Testing: Add regression tests.\n"
            "- Scope: Minimal changes.\n- Output: Explain root cause."))
        node.context = [accepted_finding("Payment provider", "The shop already uses one provider.")]
        text = project.compile(node, True)[1]
        self.assertTrue(text.endswith(BACKGROUND_HEADING + "\n- Payment provider: The shop already uses one provider."))
        self.assertNotIn("Fix API validation", text, "the title is not added")
        self.assertNotIn(A1[1], text, "the objective is not added by itself")

    def test_deterministic_and_only_what_was_added(self):
        project = Project(fields=[Field("Constraints", "No network.")])
        grand = project.create("Shop", objective="Run an online shop.")
        grand.fields = [Field("Audience", "Adults")]
        node = project.create("Checkout", grand.id, "Build the checkout page.")
        node.fields = [Field("Earlier", "never sent by itself")]
        node.intent = "Add the address form to the checkout page."
        node.prompt_fields = [Field("Format", "Short steps"), Field("Budget", ""),
                              Field("Secret", "switched off", enabled=False)]
        node.suggestions = []
        first, second = project.compile(node, False), project.compile(node, False)
        self.assertEqual(first, second)
        text = first[1]
        self.assertIn("- Format: Short steps", text)
        for excluded in ("Constraints", "No network", "Adults", "Earlier", "never sent", "Budget", "Secret",
                         "switched off", "Build the checkout page."):
            self.assertNotIn(excluded, text)
        self.assertEqual(internal_text(text, project.prompt_inputs(node, False).user_text()), [])

    def test_no_sentence_is_added_beyond_fixed_headings(self):
        inputs = PromptInputs("Title words", "Objective text.", "Do the thing.", (("Name", "Value"),),
                              ("Open question",), (("Topic", "Detail"),))
        text = assemble(inputs)
        for own in ("Do the thing.", "Name: Value", "Topic: Detail"):
            text = text.replace(own, "")
        for heading in (REQUIREMENTS_HEADING, BACKGROUND_HEADING):
            text = text.replace(heading, "")
        self.assertEqual(re.sub(r"[\s\-]", "", text), "")
        self.assertNotIn("Open question", assemble(inputs), "an open point is left out")

    def test_the_objective_is_the_request_only_while_the_intent_is_empty_and_no_turn_is_its_own(self):
        project = Project()
        node = project.create("Bookstore", objective="Build the product catalogue with search.")
        self.assertEqual(project.compile(node, False)[1], "Build the product catalogue with search.")
        with self.assertRaisesRegex(ValueError, re.escape(NO_REQUEST_STARTED)):
            project.compile(node, True)
        node.intent = "Now add paging to the search results."
        self.assertEqual(project.compile(node, True)[1], "Now add paging to the search results.")
        empty = project.create("Empty")
        self.assertEqual(project.compile(empty, False)[1], "Empty")
        empty.objective = ""  # An objective can be cleared after creation.
        with self.assertRaisesRegex(ValueError, re.escape(NO_REQUEST)):
            project.compile(empty, False)


class OutputContractTest(unittest.TestCase):
    def test_every_prepared_text_is_free_of_internal_text(self):
        project = Project(fields=[Field("Constraints", "No network.")])
        root = project.create("Root", objective="Investigate expiry handling.")
        cases = {
            "assembled": "Investigate expiry handling.",
            "fork": fork_instruction("Try 30 s", "Compare with 45 s.", "Root", 3),
            "task": task_instruction("Edge cases", "", "Root", 2),
            "started": started_instruction("Edge cases", "Clock skew.", "2026-12-01", "Root", 2, "approximate"),
            "fresh": fresh_instruction("Edge cases", "", "Root", 2, ["What about skew?"], "Use 45 s.",
                                       ["No copy of the source turn was captured."]),
        }
        for case, intent in cases.items():
            with self.subTest(case=case):
                child = project.create(case.title(), root.id, "Its objective.")
                child.intent = intent
                receipt = project.prepare_receipt(child, started=False)
                self.assertEqual(receipt.text, intent, "a child's first prompt is its first instruction, unchanged")
                self.assertEqual(internal_text(receipt.text), [])
                self.assertNotIn("ContextTree", receipt.text)
                self.assertNotRegex(receipt.text, r"[0-9a-f]{12}\s*$", "no version tag")

    def test_internal_text_is_found_unless_it_is_the_users_own(self):
        self.assertIn("contract", internal_text(A5))
        self.assertTrue(internal_text("Fix it.\n\nContextTree prompt: 6dacd884363f"))
        self.assertTrue(internal_text("Follow the confirmed_requirements list."))
        self.assertTrue(internal_text("Follow the open_points and the node_objective."))
        self.assertTrue(internal_text('{"prompt": "Do it"}'))
        self.assertTrue(internal_text(f"Use node {new_id()} as the base."))
        self.assertTrue(internal_text("Use the fields provided above."))
        own = "Review the vendor contract and list its renewal terms."
        self.assertEqual(internal_text(own, own), [])
        self.assertEqual(internal_text("Validate the fields provided in the form.", "Validate signup form fields"), [])


class DraftingTextTest(unittest.TestCase):
    def test_every_listed_drafting_part_is_in_a_drafting_text(self):
        from contexttree.prompting import DRAFTING_META, DRAFTING_TEXTS
        for part in DRAFTING_META:
            self.assertTrue(any(part in text for text in DRAFTING_TEXTS), part[:60])


class RevisionTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.node = node_with(self.project, A1, intent="Fix the support status for unsupported methods.")

    def test_an_edit_is_a_revision_and_the_previous_one_is_restorable(self):
        project, node = self.project, self.node
        assembled = project.prepare_receipt(node, started=False)
        self.assertIs(project.prepared_receipt(node, False), assembled)
        edited = project.edit_revision(node, assembled.text + "\n\nKeep the diff small.")
        self.assertEqual((edited.kind, edited.inputs, edited.state), ("edited", assembled.inputs, "Prepared"))
        self.assertIs(project.prepared_receipt(node, False), edited, "an edit keeps the inputs of what it changed")
        self.assertIs(project.restore_previous(node), assembled)
        self.assertIs(project.restore_previous(node), edited, "restoring again swaps back")
        self.assertIs(project.edit_revision(node, edited.text), edited, "an unchanged text is not a new revision")
        self.assertEqual(len(node.receipts), 2)

    def test_a_revision_whose_inputs_changed_cannot_be_copied(self):
        project, node = self.project, self.node
        assembled = project.prepare_receipt(node, started=False)
        node.prompt_fields.append(Field("Risk", "Low"))
        self.assertIs(project.current(node), assembled, "it is still shown")
        self.assertIsNone(project.prepared_receipt(node, False))
        stale_edit = project.edit_revision(node, assembled.text + " Edited.")
        self.assertIsNone(project.prepared_receipt(node, False), "editing does not make stale text current")
        fresh = project.prepare_receipt(node, started=False)
        self.assertIs(project.prepared_receipt(node, False), fresh)
        self.assertIn("- Risk: Low", fresh.text)
        self.assertIsNot(fresh, stale_edit)
        node.fields.append(Field("Earlier", "x"))
        self.project.fields.append(Field("Default", "y"))
        self.assertIs(project.prepared_receipt(node, False), fresh, "earlier fields and defaults are not inputs")

    def test_an_assembled_objective_is_not_copyable_once_the_conversation_has_a_turn_of_its_own(self):
        project = Project()
        node = project.create("Bookstore", objective="Build the product catalogue.")
        receipt = project.prepare_receipt(node, started=False)
        self.assertIs(project.prepared_receipt(node, False), receipt)
        self.assertIsNone(project.prepared_receipt(node, True), "the objective is never sent again")

    def test_an_open_point_is_an_input_of_build_but_not_of_assemble(self):
        project, node = self.project, self.node
        assembled = project.prepare_receipt(node, started=False)
        built = project.add_revision(node, "Investigate the support-status calculation and fix it.", "built",
                                     build_key(project.prompt_inputs(node, False)), "AI-written draft")
        node.prompt_fields.append(Field("Rollout plan", ""))
        self.assertNotIn("Rollout plan", project.compile(node, False)[1])
        self.assertEqual(project.prompt_inputs(node, False).open_points, ("Rollout plan",))
        self.assertTrue(project.is_fresh(node, assembled, False))
        self.assertFalse(project.is_fresh(node, built, False))

    def test_a_new_revision_never_inherits_a_delivery_state_and_legacy_text_is_never_copyable(self):
        # CW Section 4.4 (this test said "the same text keeps its delivery state" before): a snapshot is never
        # matched with a message that was in the conversation before its Copy, even an identical one.
        project, node = self.project, self.node
        first = project.prepare_receipt(node, started=False)
        first.state = "Observed"
        project.edit_revision(node, first.text + " More.")
        again = project.edit_revision(node, first.text)
        self.assertIsNot(again, first)
        self.assertEqual((again.state, again.copied_at, again.snapshot), ("Prepared", None, None))
        legacy = project.add_revision(node, "Old text\n\nContextTree prompt: abc", "legacy", None, "Manual")
        self.assertIs(project.current(node), legacy)
        self.assertIsNone(project.prepared_receipt(node, False))
        with self.assertRaisesRegex(ValueError, "before editing"):
            project.edit_revision(node, "Changed old text")


class InputsTest(unittest.TestCase):
    def test_empty_and_switched_off_fields(self):
        project = Project(fields=[Field("Tone", "Formal")])
        node = project.create("Site", objective="Create a site.")
        node.fields = [Field("Earlier", "x")]
        node.prompt_fields = [Field("Payments", ""), Field("Audience", "Adults"), Field("Tone", "Casual", False)]
        inputs = project.prompt_inputs(node, False)
        self.assertEqual(inputs.fields, (("Audience", "Adults"),))
        self.assertEqual(inputs.open_points, ("Payments",))
        self.assertEqual(dict(inputs.listed), {"Payments": "open point", "Audience": "value", "Tone": "switched off"})
        self.assertNotIn("Casual", inputs.user_text())
        self.assertNotIn("Formal", inputs.user_text())

    def test_names_normalize_for_comparison_only(self):
        self.assertEqual(normalize_name("  Target_audience: "), normalize_name("target-Audience"))
        self.assertNotEqual(normalize_name("Scope"), normalize_name("Scope of work"))
        project = Project(fields=[Field("Target audience", "Adults")])
        node = project.create("Site", objective="Create a site.")
        node.fields = [Field("Earlier", "")]
        node.prompt_fields = [Field("Pages", ""), Field("Tone", "x", False)]
        self.assertEqual(project.field_names(node), {"pages", "tone"}, "only the fields added to this prompt")

    def test_defaults_and_earlier_fields_are_added_by_choice_as_copies(self):
        project = Project(fields=[Field("Constraints", "No network.")])
        node = project.create("Site", objective="Create a site.")
        node.fields = [Field("Audience", "Adults")]
        default = project.add_to_draft(node, project.fields[0], "default")
        earlier = project.add_to_draft(node, node.fields[0], "earlier")
        self.assertEqual([(f.name, f.value, f.origin) for f in node.prompt_fields],
                         [("Constraints", "No network.", "default"), ("Audience", "Adults", "earlier")])
        default.value = "Edited in this prompt only."
        self.assertEqual((project.fields[0].value, node.fields[0].value), ("No network.", "Adults"))
        self.assertIsNot(earlier, node.fields[0])
        with self.assertRaisesRegex(ValueError, "already in this prompt"):
            project.add_to_draft(node, Field("audience", "Teens"), "default")


if __name__ == "__main__":
    unittest.main()
