"""Build prompt on the job rules (S1.5 WP4, rewritten for CW Section 4.3). Deterministic; every model output here is
fixture data. Build returns the prompt only; its request holds the node objective, the intent, the fields added to the
working draft, the open points and the knowledge to include, and nothing else of the node, its ancestors or siblings.
The accepted prompt is the model's text followed by the fields that have a value and the knowledge, word for word."""
from __future__ import annotations

import copy
import json
import re
import unittest
from threading import Event
from unittest import mock

from contexttree import composer
from contexttree.composer import JobLimits, JobOutput, apply_build, run_job
from contexttree.project import Field, Project, Suggestion
from contexttree.prompting import (
    BUILD_INSTRUCTION, BUILD_SCHEMA, DATA_HEADING, ROLE, assemble, build_key, build_request, classify_build,
    meta_instruction,
)
from contexttree.responses_bridge import adapt_responses_request
from contexttree.runtime import Cancelled, RuntimeFailure
from tests.test_prompting import A1, A5, accepted_finding, node_with

A2 = ("Create clothes website", "Create clothes website",
      [("Location", "New York, USA"), ("Target audience", "25–45 age group"), ("Pricing model", "Subscription model"),
       ("Marketing strategy", "Social media campaign")])
A1_GOOD = ("Investigate and fix the incorrect support-status classification for unsupported methods.\n\n"
           "First, trace the existing support-status calculation and identify the failure mechanism.\n\n"
           "Implement the smallest necessary correction while preserving existing public API behavior and avoiding "
           "unrelated refactoring.\n\n"
           "Add targeted regression tests, explain the root cause, summarize the changes, and report the "
           "verification results.")
A2_GOOD = ("Create a website for a clothing business based in New York, USA.\n\nThe audience is customers aged 25–45, "
           "and the business sells through a subscription model, so the site needs to present the subscription offer "
           "clearly. Marketing will run as a social media campaign; keep the site consistent with that.\n\nBefore "
           "building, outline the pages and structure you plan to create. Then implement them, keeping to what is "
           "stated here, and finish with a short summary of what you built and the decisions you made.")


def raw(prompt):
    return json.dumps({"prompt": prompt})


def output(text, tokens=200, limit=1024):
    return JobOutput(text, tokens, limit, 3.0, "fresh")


def snapshot(project, node):
    return copy.deepcopy((project.fields, node.fields, node.prompt_fields, node.suggestions, node.dismissed,
                          node.receipts, node.revision, node.previous, node.objective, node.intent))


def payload(request: str) -> dict:
    return json.loads(request.split(DATA_HEADING + "\n", 1)[1])


class ClassifyTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.fix = node_with(self.project, A1, intent="Fix the support status for unsupported methods.")
        self.site = node_with(self.project, A2)

    def classify(self, node, text, tokens=200, limit=1024):
        return classify_build(text, tokens, limit, self.project.prompt_inputs(node, False))

    def test_reference_outputs_are_accepted_and_the_fields_follow_word_for_word(self):
        verdict = self.classify(self.fix, raw(A1_GOOD))
        inputs = self.project.prompt_inputs(self.fix, False)
        self.assertEqual((verdict.result, verdict.suggestions), ("accepted", ()))
        self.assertEqual(verdict.prompt, A1_GOOD + assemble(inputs)[len(inputs.request()):], "Assemble's fixed form")
        self.assertNotIn("Minimal changes", A1_GOOD, "a paraphrased field is not rejected")
        self.assertIn("\n- Scope: Minimal changes.", verdict.prompt)
        self.assertEqual(self.classify(self.site, raw(A2_GOOD)).result, "accepted")

    def test_the_fields_and_knowledge_follow_the_models_text_even_when_it_leaves_them_out(self):
        """The user's first test of CW: the lab model left the added fields out of its text. The fields that have a
        value and the knowledge to include follow it; open points, switched-off fields, pending suggestions, project
        defaults and earlier fields do not."""
        project = Project(fields=[Field("Default rule", "CT_DEFAULT_NOT_ADDED")])
        node = project.create("Addresses", objective="Validate shipping addresses.")
        node.intent = "Add a postcode check."
        node.fields = [Field("Earlier rule", "CT_EARLIER_NOT_ADDED")]
        node.prompt_fields = [Field("Postcode", "Exactly five digits."), Field("Countries", ""),
                              Field("Off", "CT_SWITCHED_OFF", enabled=False)]
        node.suggestions = [Suggestion("Pending", "CT_PENDING_SUGGESTION")]
        node.context = [accepted_finding("Postcodes", "Five digits in this market.")]
        text = "Add a function that checks a postcode, with unit tests for valid and invalid ones."
        verdict = classify_build(raw(text), 50, 1024, project.prompt_inputs(node, False))
        self.assertEqual((verdict.result, verdict.prompt), ("accepted", text + "\n\nRequirements:\n- Postcode: Exactly "
                         "five digits.\n\nBackground from earlier work:\n- Postcodes: Five digits in this market."))
        self.assertNotRegex(verdict.prompt, r"CT_[A-Z_]+|Countries")
        node.prompt_fields, node.context = [], []
        self.assertEqual(classify_build(raw(text), 50, 1024, project.prompt_inputs(node, False)).prompt, text,
                         "nothing is attached when there is nothing to attach")
        node.prompt_fields = [Field("Postcode", "Five\x1b[2J digits.")]
        self.assertEqual(classify_build(raw(text), 50, 1024, project.prompt_inputs(node, False)).result, "invalid")

    def test_it_returns_the_prompt_only(self):
        with_suggestions = json.dumps({"prompt": A1_GOOD, "suggestions": []})
        self.assertEqual(self.classify(self.fix, with_suggestions).result, "invalid")
        self.assertEqual(BUILD_SCHEMA["required"], ["prompt"])
        self.assertEqual(set(BUILD_SCHEMA["properties"]), {"prompt"})

    def test_the_users_meta_instruction_is_rejected(self):
        verdict = self.classify(self.site, raw(A5))
        self.assertEqual(verdict.result, "rejected")
        self.assertIn("another agent", verdict.detail)
        self.assertTrue(meta_instruction(A5, self.project.prompt_inputs(self.site, False)))

    def test_internal_text_and_copied_drafting_text_are_rejected(self):
        drafting = " ".join(BUILD_INSTRUCTION.split()[:14])
        for text in (A1_GOOD + "\n\nContextTree prompt: 6dacd884363f",
                     "Fix the classification using the confirmed_requirements and the open_points.",
                     A1_GOOD + f" Then {drafting}",
                     "Fix it as the contract above says, and keep the change small.",
                     "Fix it. Open points are undecided: do not settle them in the prompt."):
            with self.subTest(text=text[-60:]):
                self.assertEqual(self.classify(self.fix, raw(text)).result, "rejected")
        guidance = ("Fix the support-status classification. Find the cause before fixing it, follow the conventions "
                    "already in the project, and treat the background as information about earlier work.")
        self.assertEqual(self.classify(self.fix, raw(guidance)).result, "accepted", "guidance on the work may recur")
        own = Project()
        task = own.create("Support bot", objective="Write a system prompt for the support chatbot.")
        verdict = classify_build(raw("Write a system prompt for the support chatbot that answers billing questions."),
                                 50, 1024, own.prompt_inputs(task, False))
        self.assertEqual(verdict.result, "accepted", "writing a prompt is allowed when it is the user's own task")

    def test_structure_size_and_truncation(self):
        cut = raw(A1_GOOD)[:120]
        self.assertEqual(self.classify(self.fix, cut, tokens=1024).result, "truncated")
        self.assertEqual(self.classify(self.fix, cut, tokens=None).result, "truncated")
        for text in ("Here is the instruction: fix it.", '{"prompt": "Fix it."}', "[]", "",
                     json.dumps({"prompt": A1_GOOD, "notes": "x"}), raw("Fix."), raw(A1_GOOD + "\x1b[2J"),
                     '{"prompt": 1}'):
            with self.subTest(text=text[:40]):
                self.assertEqual(self.classify(self.fix, text).result, "invalid")


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(fields=[Field("Constraints", "No network.")])
        self.node = node_with(self.project, A2)
        self.node.prompt_fields.append(Field("Payments", ""))
        self.node.suggestions = [Suggestion("Pages in scope", "Home, catalogue", "proposed", None, "r")]
        self.node.dismissed = ["technology stack"]
        self.project.prepare_receipt(self.node, started=False)
        self.key = build_key(self.project.prompt_inputs(self.node, False))

    def test_only_accepted_changes_anything(self):
        project, node = self.project, self.node
        before = snapshot(project, node)
        for out, error, cancelled, result in (
                (output(raw(A5)), None, False, "rejected"),
                (output('{"prompt": 1}'), None, False, "invalid"),
                (output(raw(A2_GOOD)[:90], tokens=1024), None, False, "truncated"),
                (None, RuntimeFailure("The draft attempted a tool or returned an unsupported item."), False, "failed"),
                (None, TimeoutError("Draft generation exceeded its time limit."), False, "failed"),
                (output(raw(A2_GOOD)), None, True, "cancelled"),
                (None, Cancelled("Cancelled."), False, "cancelled")):
            with self.subTest(result=result):
                outcome = apply_build(project, node, self.key, out, error, cancelled, False)
                self.assertEqual(outcome.result, result)
                self.assertFalse(outcome.persist)
                self.assertEqual(snapshot(project, node), before, "fields, suggestions, preview and revisions")
                if result not in ("cancelled",):
                    self.assertIn("Retry, or use Assemble without AI", outcome.message)

    def test_a_result_for_changed_inputs_is_stale(self):
        project, node = self.project, self.node
        node.prompt_fields.append(Field("Launch date", ""))
        before = snapshot(project, node)
        outcome = apply_build(project, node, self.key, output(raw(A2_GOOD)), None, False, False)
        self.assertEqual(outcome.result, "stale")
        self.assertEqual(snapshot(project, node), before)
        node.prompt_fields.pop()
        self.assertEqual(apply_build(project, node, self.key, output(raw(A2_GOOD)), None, False, True).result, "stale",
                         "built from the objective, then the conversation got a turn of its own")
        node.archived = True
        self.assertEqual(apply_build(project, node, build_key(project.prompt_inputs(node, False)),
                                     output(raw(A2_GOOD)), None, False, False).result, "stale")

    def test_accepted_becomes_the_current_revision_and_touches_no_field_or_suggestion(self):
        project, node = self.project, self.node
        assembled = project.current(node)
        kept = copy.deepcopy((project.fields, node.fields, node.prompt_fields, node.suggestions))
        outcome = apply_build(project, node, self.key, output(raw(A2_GOOD)), None, False, False)
        self.assertEqual((outcome.result, outcome.persist), ("accepted", True))
        built = project.current(node)
        fields = "\n".join(f"- {name}: {value}" for name, value in A2[2])
        self.assertEqual((built.text, built.kind, built.method),
                         (f"{A2_GOOD}\n\nRequirements:\n{fields}", "built", "AI-written draft"))
        self.assertIs(project.prepared_receipt(node, False), built)
        self.assertEqual(copy.deepcopy((project.fields, node.fields, node.prompt_fields, node.suggestions)), kept)
        self.assertIs(project.restore_previous(node), assembled)


class RequestTest(unittest.TestCase):
    """CW Section 8.2: the request holds the intent, the objective, the added fields and the included knowledge, and
    nothing else of the node, its ancestors or its siblings."""

    def test_only_the_allowed_inputs_and_nothing_else(self):
        project = Project(fields=[Field("Default rule", "CT_DEFAULT_NOT_ADDED")])
        grand = project.create("Shop", objective="CT_GRANDPARENT_OBJECTIVE")
        grand.fields = [Field("Grandparent rule", "CT_GRANDPARENT_VALUE")]
        parent = project.create("Checkout", grand.id, "CT_PARENT_OBJECTIVE")
        parent.fields = [Field("Parent rule", "CT_PARENT_VALUE")]
        parent.prompt_fields = [Field("Parent draft", "CT_PARENT_DRAFT")]
        parent.intent = "CT_PARENT_INTENT"
        sibling = project.create("Sibling task", parent.id, "CT_SIBLING_OBJECTIVE")
        sibling.prompt_fields = [Field("Sibling field", "CT_SIBLING_FIELD")]
        node = project.create("Address form", parent.id, "Collect the delivery address at checkout.")
        node.fields = [Field("Earlier rule", "CT_EARLIER_NOT_ADDED")]
        node.intent = "Add validation to the address form."
        node.prompt_fields = [Field("Testing", "Unit tests for each rule."), Field("Countries", ""),
                              Field("Off", "CT_SWITCHED_OFF", enabled=False)]
        node.suggestions = [Suggestion("Pending", "CT_PENDING_SUGGESTION")]
        node.context = [accepted_finding("Postcodes", "Five digits in this market.")]
        node.receipts = []
        request = build_request(project.prompt_inputs(node, True))
        self.assertTrue(request.startswith(BUILD_INSTRUCTION + "\n\n" + DATA_HEADING + "\n"))
        self.assertEqual(payload(request), {
            "node_objective": {"title": "Address form", "text": "Collect the delivery address at checkout."},
            "request": "Add validation to the address form.",
            "fields": [{"name": "Testing", "value": "Unit tests for each rule."}],
            "open_points": ["Countries"],
            "background_from_earlier_work": [{"topic": "Postcodes", "detail": "Five digits in this market."}],
            "work_already_started": True})
        self.assertNotRegex(request, r"CT_[A-Z_]+")
        before = build_request(project.prompt_inputs(node, False))
        self.assertIn('"work_already_started": false', before)
        node.intent = ""
        self.assertEqual(payload(build_request(project.prompt_inputs(node, False)))["request"],
                         "Collect the delivery address at checkout.", "the one convenience, before a turn of its own")


class JobTest(unittest.TestCase):
    """The fresh mechanism, against a stand-in App Server: the request holds only the allowed inputs."""

    def run_jobs(self, requests):
        servers = []

        class Server:
            def __init__(self, runtime, restricted=False, **options):
                self.options = {"restricted": restricted, **options}
                self.calls = []
                servers.append(self)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def call(self, method, params, timeout=12):
                self.calls.append((method, params))
                return {"thread": {"id": "01a2353d-2f3c-7e30-8b52-2a2d5d0d1a10", "cwd": params["cwd"],
                                   "ephemeral": True}, "approvalPolicy": "never", "model": "ct-qwen3",
                        "modelProvider": "ct_local", "sandbox": {"type": "readOnly", "networkAccess": False}}

            def draft_text(self, thread, request, schema, deadline, cancel):
                self.request, self.schema = request, schema
                return raw(A1_GOOD), {"outputTokens": 120}

        runtime = mock.Mock(closed=Event())
        with mock.patch.object(composer, "AppServer", Server):
            outputs = [run_job(runtime, node, request, BUILD_SCHEMA, Event(), JobLimits(1024, 180))
                       for node, request in requests]
        return servers, outputs

    def test_each_job_is_a_fresh_private_restricted_session_with_only_its_inputs(self):
        project = Project(fields=[Field("Secret tone", "never sent")])
        node = node_with(project, A1, intent="Fix the support status.")
        first = build_request(project.prompt_inputs(node, False))
        project.add_revision(node, "An earlier built draft that must not be sent again.", "built", None, "AI")
        second = build_request(project.prompt_inputs(node, True))
        servers, outputs = self.run_jobs([(node.id, first), (node.id, second)])
        for server, request in zip(servers, (first, second)):
            self.assertEqual({k: server.options[k] for k in ("restricted", "private_profile", "drafting")},
                             {"restricted": True, "private_profile": True, "drafting": True})
            self.assertRegex(server.options["meta_dir"], rf"^/meta/{node.id}/[0-9a-f-]{{36}}$")
            [(method, params)] = server.calls
            self.assertEqual((method, params["ephemeral"], params["sandbox"], params["approvalPolicy"],
                              params["baseInstructions"]), ("thread/start", True, "read-only", "never", ROLE))
            self.assertEqual((server.request, server.schema), (request, BUILD_SCHEMA))
        self.assertNotEqual(servers[0].options["meta_dir"], servers[1].options["meta_dir"], "clean context")
        self.assertIn(BUILD_INSTRUCTION, second)
        self.assertNotIn("never sent", second, "a project default that was not added is not sent")
        self.assertNotIn("earlier built draft", second, "no earlier draft is sent")
        self.assertIn('"work_already_started": true', second)
        self.assertEqual([(o.mechanism, o.output_tokens, o.limit) for o in outputs], [("fresh", 120, 1024)] * 2)

    def test_the_drafting_text_has_no_lab_or_model_specifics(self):
        lowered = (BUILD_INSTRUCTION + ROLE).casefold()
        for term in ("qwen", "llama", "codex", "contexttree", "ct-", "lab"):
            self.assertNotRegex(lowered, rf"\b{re.escape(term)}")


class BridgeBudgetTest(unittest.TestCase):
    def test_a_job_bridge_gives_every_request_the_job_budget(self):
        body = json.dumps({"model": "m", "input": [{"type": "message", "role": "user", "content": "x"}]}).encode()
        adapted, _ = adapt_responses_request(body, 1024)
        self.assertEqual(json.loads(adapted)["max_output_tokens"], 1024)
        smaller = json.dumps({"model": "m", "input": [], "max_output_tokens": 50}).encode()
        self.assertEqual(adapt_responses_request(smaller, 1024), (smaller, 0))
        larger = json.dumps({"model": "m", "input": [], "max_output_tokens": 4096}).encode()
        self.assertEqual(json.loads(adapt_responses_request(larger, 1024)[0])["max_output_tokens"], 1024)
        self.assertEqual(adapt_responses_request(body), (body, 0), "the native bridge sets no budget")


if __name__ == "__main__":
    unittest.main()
