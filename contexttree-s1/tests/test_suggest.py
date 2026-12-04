"""Suggest fields (S1.5 WP5, rewritten for CW Section 4.2). Deterministic; model output here is fixture data.

Each suggestion carries a proposed value, filled in and editable, and says whether it is quoted from the user's input or
proposed by the model. Only added fields enter a prompt. A second run replaces the pending suggestions; a failed run
leaves them; a stale one is ignored. Added fields, edits to them and snapshots are never touched by a run."""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtWidgets  # noqa: E402

from contexttree.composer import JobOutput, apply_suggest  # noqa: E402
from contexttree.project import Field, Finding, Project, Source, Suggestion, load, new_id, save  # noqa: E402
from contexttree.prompting import (  # noqa: E402
    DATA_HEADING, SUGGEST_INSTRUCTION, SUGGEST_SCHEMA, classify_suggest, ground, suggest_key, suggest_request,
)
from contexttree.runtime import RuntimeFailure  # noqa: E402
from contexttree.suggestions_view import FROM_INPUT, PROPOSED, SuggestionsArea  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
A3 = {"suggestions": [
    {"name": "Target audience", "value": "Adults aged 25–45", "basis": "proposed",
     "reason": "It shapes design and content."},
    {"name": "Business model", "value": "One-off purchases", "basis": "proposed",
     "reason": "It decides which pages and flows are needed."},
    {"name": "Pages in scope", "value": "Home, catalogue, product page", "basis": "proposed",
     "reason": "It bounds the first version."}]}
A4_OBJECTIVE = ("Fix incorrect support status for unsupported methods in the API validation layer; keep the public "
                "API unchanged.")
A4 = {"suggestions": [
    {"name": "Compatibility", "value": "Keep the public API unchanged.", "basis": "from_input",
     "reason": "The objective already states it."},
    {"name": "Testing", "value": "Add regression tests", "basis": "proposed",
     "reason": "A fix usually needs a test that would have caught it."}]}
SECOND = {"suggestions": [
    {"name": "Payments", "value": "Card payments only", "basis": "proposed", "reason": "A shop needs to take money."},
    {"name": "Hosting", "value": "A managed host", "basis": "proposed", "reason": "It decides the deployment."},
    {"name": "Target audience", "value": "Teenagers", "basis": "proposed", "reason": "Already added: left out."}]}


def output(data, tokens=150):
    return JobOutput(json.dumps(data) if not isinstance(data, str) else data, tokens, 1024, 2.0, "fresh")


def kept(project, node):
    """What no Suggest fields run may touch."""
    return copy.deepcopy((project.fields, node.fields, node.prompt_fields, node.dismissed, node.receipts,
                          node.revision, node.intent, node.objective))


class SuggestTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.site = self.project.create("Clothes website", objective="Create a clothes website.")
        self.fix = self.project.create("Fix API validation", objective=A4_OBJECTIVE)

    def suggest(self, node, data, tokens=150, *, cancelled=False, error=None):
        key = suggest_key(self.project.prompt_inputs(node, False))
        return apply_suggest(self.project, node, key, output(data, tokens) if error is None else None, error,
                             cancelled, False)

    def test_each_suggestion_has_a_proposed_value_and_its_source_and_is_never_a_field(self):
        outcome = self.suggest(self.site, A3)
        self.assertEqual((outcome.result, outcome.added, outcome.persist, outcome.kind),
                         ("accepted", 3, True, "suggest"))
        self.assertEqual([(s.name, s.value, s.basis) for s in self.project.pending_suggestions(self.site)],
                         [("Target audience", "Adults aged 25–45", "proposed"),
                          ("Business model", "One-off purchases", "proposed"),
                          ("Pages in scope", "Home, catalogue, product page", "proposed")])
        self.assertEqual((self.site.fields, self.site.prompt_fields), ([], []), "nothing is added without the user")
        self.assertNotIn("Adults", self.project.compile(self.site, False)[1], "a suggested value is never used")
        self.suggest(self.fix, A4)
        self.assertEqual([(s.name, s.value, s.basis, s.source) for s in self.fix.suggestions],
                         [("Compatibility", "keep the public API unchanged", "from_input", "objective"),
                          ("Testing", "Add regression tests", "proposed", None)])

    def test_the_four_rows_of_the_replacement_table(self):
        node = self.site
        self.suggest(node, A3)
        added = self.project.add_suggestion(node, node.suggestions[0], "Adults aged 30–40")
        before = kept(self.project, node)
        replaced = self.suggest(node, SECOND)
        self.assertEqual((replaced.result, [s.name for s in node.suggestions]), ("accepted", ["Payments", "Hosting"]),
                         "valid with suggestions: replaced; a name already added is left out")
        self.assertEqual(replaced.message, "2 new suggestions replaced the earlier ones. Fields you added are "
                                           "unchanged.")
        self.assertEqual(kept(self.project, node), before)
        self.assertEqual(node.prompt_fields, [added])
        pending = copy.deepcopy(node.suggestions)
        for out, error, cancelled, result in (
                (output("{\"suggestions\": [", 1024), None, False, "truncated"),
                (output({"fields": []}), None, False, "invalid"),
                (output({"suggestions": [{"name": "Only a name", "value": "", "basis": "proposed",
                                          "reason": "r"}]}), None, False, "invalid"),
                (None, RuntimeFailure("The draft attempted a tool or returned an unsupported item."), False, "failed"),
                (output(A3), None, True, "cancelled")):
            with self.subTest(result=result):
                outcome = apply_suggest(self.project, node, suggest_key(self.project.prompt_inputs(node, False)),
                                        out, error, cancelled, False)
                self.assertEqual((outcome.result, outcome.persist), (result, False))
                self.assertTrue(outcome.message.endswith("Nothing was changed. The earlier suggestions are still "
                                                         "here."))
                self.assertEqual((node.suggestions, kept(self.project, node)), (pending, before), "unchanged")
        key = suggest_key(self.project.prompt_inputs(node, False))
        node.intent = "Only the catalogue page for now."
        stale = apply_suggest(self.project, node, key, output(A3), None, False, False)
        self.assertEqual((stale.result, node.suggestions), ("stale", pending), "stale: ignored")
        node.intent = ""
        cleared = self.suggest(node, {"suggestions": []})
        self.assertEqual((cleared.result, node.suggestions, cleared.persist), ("no_new", [], True),
                         "valid and empty: cleared")
        self.assertEqual(kept(self.project, node), before)

    def test_add_edit_open_points_dismiss_and_names_left_out(self):
        self.suggest(self.site, A3)
        audience, model, pages = self.site.suggestions
        proposed = self.project.add_suggestion(self.site, audience, audience.value)
        self.assertEqual((proposed.value, proposed.enabled, proposed.origin, proposed.basis),
                         ("Adults aged 25–45", True, "suggestion", "proposed"))
        edited = self.project.add_suggestion(self.site, model, "Subscriptions")
        self.assertEqual((edited.value, edited.basis), ("Subscriptions", "user"))
        open_point = self.project.add_suggestion(self.site, pages, "")
        self.assertEqual((open_point.value, open_point.basis), ("", None))
        self.assertEqual(self.site.prompt_fields, [proposed, edited, open_point], "added to the draft, in order")
        self.assertEqual(self.site.fields, [], "never a field of the node")
        text = self.project.compile(self.site, False)[1]
        self.assertIn("- Target audience: Adults aged 25–45\n- Business model: Subscriptions", text)
        self.assertNotIn("Pages in scope", text, "an open point is left out")
        self.suggest(self.fix, A4)
        compatibility, testing = self.fix.suggestions
        grounded = self.project.add_suggestion(self.fix, compatibility, compatibility.value)
        self.assertEqual((grounded.basis, grounded.source), ("from_input", "objective"))
        self.assertEqual(self.project.dismiss_suggestions(self.fix, [testing.name]), 1)
        self.assertEqual(self.fix.dismissed, ["testing"])
        again = self.suggest(self.fix, A4)
        self.assertEqual((again.result, self.fix.suggestions), ("no_new", []),
                         "an added name and a dismissed name are left out")
        with self.assertRaisesRegex(ValueError, "already in this prompt"):
            self.fix.suggestions = [Suggestion("compatibility", "x")]
            self.project.add_suggestion(self.fix, self.fix.suggestions[0], "x")

    def test_add_several_and_dismiss_all_in_the_area(self):
        self.suggest(self.site, A3)
        area = SuggestionsArea()
        added, dismissed = [], []
        area.add_requested.connect(added.extend)
        area.dismiss_requested.connect(dismissed.extend)
        area.show_suggestions(self.project.pending_suggestions(self.site))
        rows = area.rows
        self.assertEqual([r.value.text() for r in rows], [s["value"] for s in A3["suggestions"]],
                         "each value is filled in")
        self.assertEqual({r.source.text() for r in rows}, {PROPOSED})
        rows[2].value.setText("Home only")
        rows[0].value.clear()
        for row in rows[:3]:
            row.pick.setChecked(True)
        area.show_suggestions(self.project.pending_suggestions(self.site))
        self.assertEqual(area.rows[2].value.text(), "Home only", "a refresh keeps what the user typed")
        area.add_selected_button.click()
        fields = [self.project.add_suggestion(self.site, s, text) for s, text in added]
        self.assertEqual([(f.name, f.value, f.basis) for f in fields],
                         [("Target audience", "", None), ("Business model", "One-off purchases", "proposed"),
                          ("Pages in scope", "Home only", "user")])
        self.suggest(self.fix, A4)
        area.show_suggestions(self.project.pending_suggestions(self.fix))
        self.assertEqual((area.rows[0].value.text(), area.rows[0].source.text()),
                         ("keep the public API unchanged", FROM_INPUT))
        area.dismiss_all_button.click()
        self.assertEqual(dismissed, ["Compatibility", "Testing"])
        area.deleteLater()

    def test_the_grounded_check(self):
        self.assertEqual(ground("Keep the public API unchanged.", A4_OBJECTIVE), "keep the public API unchanged")
        self.assertIsNone(ground("keep the API stable", A4_OBJECTIVE))
        self.assertIsNone(ground("...", A4_OBJECTIVE))
        node = self.project.create("Payments", objective="Add a checkout.")
        node.intent = "Take card payments in euros."
        node.context = [Finding(new_id(), node.id, new_id(), "Provider", "The shop uses Stripe for cards.",
                                Source(new_id(), new_id(), "i", "Assistant", "x"), "Accepted")]
        verdict = classify_suggest(json.dumps({"suggestions": [
            {"name": "Payment provider", "value": "stripe", "basis": "from_input", "reason": "Stated earlier."},
            {"name": "Currency", "value": "Euros", "basis": "from_input", "reason": "Stated now."},
            {"name": "Refunds", "value": "Full refunds", "basis": "from_input", "reason": "Not stated anywhere."}]}),
            80, 1024, self.project.prompt_inputs(node, False))
        self.assertEqual([s[:4] for s in verdict.suggestions],
                         [("Payment provider", "Stripe", "from_input", "background"),
                          ("Currency", "euros", "from_input", "intent"),
                          ("Refunds", "Full refunds", "proposed", None)], "a claim that is not found is proposed")

    def test_zero_to_five_suggestions_each_with_a_value(self):
        node = self.site
        outcome = self.suggest(node, {"suggestions": [A3["suggestions"][0]]})
        self.assertEqual((outcome.result, outcome.added), ("accepted", 1))
        six = {"suggestions": [dict(A3["suggestions"][0], name=f"Aspect {i}") for i in range(6)]}
        self.assertEqual(self.suggest(node, six).result, "invalid")
        self.assertEqual(SUGGEST_SCHEMA["properties"]["suggestions"]["minItems"], 0)
        mixed = {"suggestions": [dict(A3["suggestions"][1], value=""), A3["suggestions"][2]]}
        self.suggest(node, mixed)
        self.assertEqual([s.name for s in node.suggestions], ["Pages in scope"], "a suggestion without a value is "
                                                                                 "not usable")
        for old in ({"name": "X", "value": "y", "basis": "example", "source": "none", "reason": "r"},
                    {"name": "X", "value": "y", "basis": "proposed", "reason": "r", "source": "intent"}):
            self.assertEqual(self.suggest(node, {"suggestions": [old]}).result, "invalid", "the earlier structure")

    def test_pending_and_dismissed_survive_a_restart(self):
        self.suggest(self.site, A3)
        self.project.dismiss_suggestions(self.site, ["Business model"])
        field = self.project.add_suggestion(self.site, self.site.suggestions[0], "Adults aged 25–45")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "project.json"
            save(path, self.project)
            restored = load(path)
        node = restored.nodes[self.site.id]
        self.assertEqual(node.suggestions, self.site.suggestions)
        self.assertEqual(node.dismissed, ["business model"])
        self.assertEqual(node.prompt_fields, [field])
        self.assertEqual((field.origin, field.basis), ("suggestion", "proposed"))

    def test_the_request_holds_only_the_allowed_inputs(self):
        project = Project(fields=[Field("Default", "CT_DEFAULT")])
        parent = project.create("Shop", objective="CT_PARENT_OBJECTIVE")
        parent.fields = [Field("Parent rule", "CT_PARENT_VALUE")]
        node = project.create("Site", parent.id, "Create a site.")
        node.intent = "Add the product page."
        node.fields = [Field("Earlier", "CT_EARLIER")]
        node.prompt_fields = [Field("Tone", "CT_SWITCHED_OFF", enabled=False), Field("Audience", "Adults"),
                              Field("Payments", "")]
        node.suggestions = [Suggestion("Pending", "CT_PENDING")]
        node.dismissed = ["business model"]
        request = suggest_request(project.prompt_inputs(node, True), node.dismissed)
        self.assertTrue(request.startswith(SUGGEST_INSTRUCTION + "\n\n" + DATA_HEADING + "\n"))
        data = json.loads(request.split(DATA_HEADING + "\n", 1)[1])
        self.assertEqual(data, {
            "node_objective": {"title": "Site", "text": "Create a site."},
            "request": "Add the product page.",
            "fields_already_added": [{"name": "Tone", "state": "switched off"}, {"name": "Audience", "state": "value"},
                                     {"name": "Payments", "state": "open point"}],
            "background_from_earlier_work": [],
            "dismissed_field_names": ["business model"]})
        self.assertNotIn("CT_", request)


class FieldProvenanceTest(unittest.TestCase):
    def test_the_table_keeps_where_a_field_came_from(self):
        from contexttree.ui import FieldTable
        table = FieldTable()
        table.populate([Field("Older", "kept as it was"), Field("Model", "One-off", True, "suggestion", "proposed"),
                        Field("Pages", "", True, "suggestion", None)])
        table.table.item(1, 2).setText("Subscription")
        read = table.read()
        self.assertEqual([(f.name, f.origin, f.basis) for f in read],
                         [("Older", None, None), ("Model", "suggestion", "user"), ("Pages", "suggestion", None)])
        table.deleteLater()


if __name__ == "__main__":
    unittest.main()
