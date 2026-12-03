"""S2R WP2-WP6, deterministic and Qt-free: the task guidance and its consent, whether task discovery is in effect, the
schedule, the policy the unchanged reporter applies, per-turn records, and task records (handoff S2R Section 10.1)."""
from __future__ import annotations

import hashlib
import io
import json
import re
import unittest
import uuid
from pathlib import Path
from unittest import mock

from contexttree import codex, discovery, guidance, reporter, tasks
from contexttree.backlog import task_instruction, task_started_instruction
from contexttree.ledger import Message
from contexttree.project import Project
from contexttree.prompting import (
    PromptInputs, assemble, build_request, copies_drafting_text, internal_text, suggest_request,
)
from tests.test_tasks import A2, A4

# reporter.py as it was at the starting commit df46f17: S2R changes only the policy data it reads.
REPORTER_SHA256 = "e1222a82b8590bb1e2ac447ac9c5e9cb94e62777add2f35db612e497bd78b9b2"


def key(session: str) -> str:
    return f"codex:native:{session}"


class Record:
    def __init__(self, session, anchor, text, lifecycle="completed", truncated=False):
        self.id, self.session, self.anchor, self.lifecycle = str(uuid.uuid4()), session, anchor, lifecycle
        self.agent_result = Message("a", text, truncated) if text is not None else None


class GuidanceTextTest(unittest.TestCase):
    def test_one_text_one_version_and_what_it_says(self):
        self.assertEqual(guidance.TEXTS, {guidance.VERSION: guidance.TEXT})
        for phrase in ("natural and directly focused on the request", "answer or proceed normally",
                       'Under a heading that reads exactly "Proposed tasks:"', "short numbered list",
                       "concise title and a brief description", "dependencies", "recommend where to start",
                       "ask how to proceed", "continue without unnecessary confirmation",
                       "independent follow-up work", "Do not invent requirements",
                       "do not turn routine steps into separate tasks"):
            self.assertIn(phrase, guidance.TEXT)

    def test_no_template_no_internal_label_no_first_person(self):
        text = guidance.TEXT
        self.assertNotRegex(text, r"[<>{}\[\]]", "no fill-in template or placeholder")
        self.assertNotRegex(text, r"(?i)contexttree|codex|qwen|hook|guidance-\d|discovery|version")
        self.assertNotRegex(text, r"\b(?:I|my|me)\b", "it reads correctly inside a prompt and as a separate message")
        self.assertEqual(internal_text(text), [], "nothing internal to ContextTree, by the S1.5 output contract")
        self.assertFalse(copies_drafting_text(text))
        self.assertNotIn(guidance.VERSION, text)

    def test_compose_and_find(self):
        prompt = "Build the booking page."
        self.assertEqual(guidance.compose(prompt, False), prompt)
        composed = guidance.compose(prompt + "\n", True)
        self.assertEqual(composed, prompt + "\n\n" + guidance.TEXT, "the guidance is its own final part")
        self.assertEqual(guidance.found_in(composed), guidance.VERSION)
        self.assertEqual(guidance.found_in(composed.replace("\n", "\r\n")), guidance.VERSION)
        self.assertIsNone(guidance.found_in(composed.replace("Proposed tasks:", "Tasks:")), "an edited text is not it")
        self.assertIsNone(guidance.found_in(prompt))

    def test_the_rest_of_a_prepared_prompt_keeps_the_output_contract(self):
        inputs = PromptInputs("Booking", "Build the booking page.", "Add the date picker.", (("Framework", "React"),))
        composed = guidance.compose(assemble(inputs), True)
        self.assertEqual(internal_text(composed, inputs.user_text()), [])

    def test_drafting_jobs_never_see_it(self):
        inputs = PromptInputs("Booking", "Build the booking page.", "Add the date picker.")
        for request in (build_request(inputs), suggest_request(inputs, [])):
            self.assertIsNone(guidance.found_in(request))
            self.assertNotIn("Proposed tasks", request)


class ConsentTest(unittest.TestCase):
    def test_consent_is_for_a_version(self):
        project = Project()
        self.assertEqual(project.consent_state(), "none")
        project.give_consent(True)
        self.assertEqual((project.consent_state(), project.consent_version), ("given", guidance.VERSION))
        node = project.create("New")
        self.assertTrue(node.discovery, "after consent, new nodes start with task discovery on")
        with mock.patch.object(guidance, "VERSION", "guidance-2"):
            self.assertEqual(project.consent_state(), "changed", "a changed text needs consent again")
            self.assertEqual(discovery.in_effect(project, node, blocked=False), (False, "consent_changed"))
            self.assertFalse(project.create("Later").discovery)
            project.give_consent(True)
            self.assertEqual(project.consent_state(), "given")
        project.give_consent(False)
        self.assertEqual((project.consent_state(), project.consent_version), ("none", None))
        self.assertTrue(node.discovery, "per-node settings stay")


class EffectAndScheduleTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.project.give_consent(True)
        self.node = self.project.create("Root")
        self.thread = str(uuid.uuid4())
        self.project.bind(self.node, self.thread)
        self.session = key(self.thread)

    def deliver(self, at: int, *, by: str = "hook", version: str = guidance.VERSION, session: str | None = None):
        turn = str(uuid.uuid4())
        session = session or self.session
        if by == "hook":
            discovery.record_signal(self.project, session, turn, applied=True, added="full", version=version,
                                    epoch=None, effect=True, node=self.node.id, at=at, reason=None, signal="s")
        else:
            discovery.record_observed(self.project, session, turn, effect=True, reason=None, node=self.node.id, at=at)
            discovery.note_prompt_delivery(self.project, session, turn, version)
        return turn

    def test_each_condition_of_in_effect(self):
        self.assertEqual(discovery.in_effect(self.project, self.node, blocked=False), (True, None))
        self.assertEqual(discovery.in_effect(self.project, self.node, blocked=True), (False, "mismatch"))
        self.node.discovery = False
        self.assertEqual(discovery.in_effect(self.project, self.node, blocked=False), (False, "off"))
        self.node.discovery, self.node.archived = True, True
        self.assertEqual(discovery.in_effect(self.project, self.node, blocked=False), (False, "archived"))
        self.node.archived = False
        self.project.give_consent(False)
        self.assertEqual(discovery.in_effect(self.project, self.node, blocked=False), (False, "no_consent"))

    def test_every_row_of_the_schedule(self):
        self.assertTrue(discovery.needs_guidance(self.project, self.session), "the first eligible prompt")
        self.deliver(10)
        self.assertFalse(discovery.needs_guidance(self.project, self.session), "any other prompt: nothing")
        discovery.mark_compaction(self.project, self.session, 20, "history")
        self.assertTrue(discovery.needs_guidance(self.project, self.session), "the first prompt after a compaction")
        self.deliver(30, by="prompt")
        self.assertFalse(discovery.needs_guidance(self.project, self.session), "a delivery in the prompt counts too")
        self.node.discovery = False
        self.node.discovery = True
        self.assertFalse(discovery.needs_guidance(self.project, self.session),
                         "switched on again: nothing when the conversation already has the current text")
        self.assertTrue(discovery.needs_guidance(self.project, self.session, "guidance-2"),
                        "consent renewed for a changed text: sent, because the conversation has not had it")
        child = self.project.create("Child", self.node.id)
        child_thread = str(uuid.uuid4())
        self.project.bind(child, child_thread)
        self.assertTrue(discovery.needs_guidance(self.project, key(child_thread)), "a child's conversation: once")

    def test_only_actual_delivery_counts(self):
        turn = str(uuid.uuid4())
        discovery.record_signal(self.project, self.session, turn, applied=False, added="none",
                                version=guidance.VERSION, epoch=None, effect=True, node=self.node.id, at=5,
                                reason="no_text", signal="s")
        self.assertTrue(discovery.needs_guidance(self.project, self.session), "in effect without delivery")
        self.deliver(6, version=discovery.BLOCK_VERSION)
        self.assertTrue(discovery.needs_guidance(self.project, self.session), "the S2 instruction is not guidance")
        self.node.guidance_copied = 7
        self.assertTrue(discovery.needs_guidance(self.project, self.session), "a copied, unsent prompt is not")


class PolicyThroughTheReporterTest(unittest.TestCase):
    """The new schedule is policy data only: the unchanged reporter applies it."""

    def setUp(self):
        self.project = Project()
        self.project.give_consent(True)
        self.node = self.project.create("Root")
        self.thread = str(uuid.uuid4())
        self.project.bind(self.node, self.thread)
        self.terminal = str(uuid.uuid4())

    def run_reporter(self, policy: dict, session: str | None = None, cwd: str = "/x") -> tuple[str | None, dict]:
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": session or self.thread, "turn_id":
                  str(uuid.uuid4()), "cwd": cwd, "prompt": "Build a site."}
        written = []
        with mock.patch.object(reporter, "read_policy", lambda: policy), \
                mock.patch.object(reporter, "write_signal", written.append):
            output = reporter.run(["reporter.py", "prompt-submitted"], io.BytesIO(json.dumps(prompt).encode()))
        return output, written[0]["applied"]

    def policy(self, blocked=False) -> dict:
        return discovery.policy(self.project, self.node, self.terminal, 1, session_key=key, blocked=blocked)

    def test_the_reporter_is_unchanged(self):
        path = Path(reporter.__file__)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), REPORTER_SHA256)
        self.assertEqual(reporter.VERSION, "reporter-1")
        self.assertEqual(codex.HOOK_COMMANDS, tuple(f"/usr/bin/python3 -I -S -B /ct/reporter.py {kind} || true"
                                                    for kind in ("session-started", "prompt-submitted",
                                                                 "turn-stopped")))

    def test_needed_added_once_then_in_effect_with_nothing_added(self):
        output, applied = self.run_reporter(self.policy())
        self.assertEqual(json.loads(output)["hookSpecificOutput"]["additionalContext"], guidance.TEXT)
        self.assertEqual((applied["applied"], applied["added"], applied["version"]), (True, "full", guidance.VERSION))
        discovery.record_signal(self.project, key(self.thread), str(uuid.uuid4()), applied=True, added="full",
                                version=guidance.VERSION, epoch=None, effect=True, node=self.node.id, at=1,
                                reason=None, signal="s")
        output, applied = self.run_reporter(self.policy())
        self.assertIsNone(output)
        self.assertEqual((applied["applied"], applied["reason"]), (False, "no_text"), "in effect, nothing to add")

    def test_not_in_effect_and_other_conversations_get_nothing(self):
        self.node.discovery = False
        self.assertEqual(self.run_reporter(self.policy()), (None, {"applied": False, "added": "none", "version": None,
                                                                   "epoch": None, "policy": 1, "reason": "off"}))
        self.node.discovery = True
        output, applied = self.run_reporter(self.policy(blocked=True))
        self.assertEqual((output, applied["reason"]), (None, "mismatch"))
        output, applied = self.run_reporter(self.policy(), session=str(uuid.uuid4()))
        self.assertEqual((output, applied["reason"]), (None, "other_session"))

    def test_after_a_copied_prompt_the_hook_adds_nothing_to_the_next_one(self):
        self.node.guidance_copied = 5
        output, applied = self.run_reporter(self.policy())
        self.assertEqual((output, applied["reason"]), (None, "no_text"))
        fresh = self.project.create("New node")
        fresh.guidance_copied = 5
        policy = discovery.policy(self.project, fresh, self.terminal, 1, session_key=key, blocked=False)
        self.assertEqual(policy["texts"], {"full": ""}, "an unbound node: the text is withheld")
        output, applied = self.run_reporter(policy, session=str(uuid.uuid4()), cwd=policy["folder"])
        self.assertEqual((output, applied["reason"]), (None, "no_text"))
        fresh.guidance_copied = None
        policy = discovery.policy(self.project, fresh, self.terminal, 1, session_key=key, blocked=False)
        output, _ = self.run_reporter(policy, session=str(uuid.uuid4()), cwd=policy["folder"])
        self.assertEqual(json.loads(output)["hookSpecificOutput"]["additionalContext"], guidance.TEXT,
                         "a new node's first conversation gets it")


class RecordsTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.session = key(str(uuid.uuid4()))

    def test_a_signal_is_authoritative_and_replaces_a_provisional_observation(self):
        discovery.record_observed(self.project, self.session, "t", effect=False, reason="off", node="n", at=100)
        discovery.note_prompt_delivery(self.project, self.session, "t", guidance.VERSION)
        self.assertTrue(discovery.record_signal(self.project, self.session, "t", applied=True, added="full",
                                                version=guidance.VERSION, epoch=None, effect=True, node="n", at=101,
                                                reason=None, signal="s"))
        [row] = self.project.applied
        self.assertEqual((row.source, row.effect, row.provisional, row.hook_delivered, row.prompt_delivered),
                         ("signal", True, False, guidance.VERSION, guidance.VERSION),
                         "the signal wins, and the evidence from the prompt is kept: it was delivered twice")

    def test_the_fallback_becomes_final_only_after_the_grace_period_and_is_then_never_reinterpreted(self):
        discovery.record_observed(self.project, self.session, "t", effect=True, reason=None, node="n", at=1000)
        self.assertFalse(discovery.finalize(self.project, 1000 + discovery.OBSERVED_GRACE_MS - 1))
        self.assertTrue(self.project.applied[0].provisional)
        self.assertTrue(discovery.finalize(self.project, 1000 + discovery.OBSERVED_GRACE_MS))
        self.assertFalse(discovery.record_observed(self.project, self.session, "t", effect=False, reason="off",
                                                   node="n", at=2000), "recorded once")
        late = discovery.record_signal(self.project, self.session, "t", applied=True, added="full",
                                       version=guidance.VERSION, epoch=None, effect=True, node="n", at=1001,
                                       reason=None, signal="s")
        [row] = self.project.applied
        self.assertTrue(late)
        self.assertEqual((row.source, row.effect, row.hook_delivered), ("observed", True, guidance.VERSION),
                         "a late signal adds the hook's delivery and reinterprets nothing")
        self.assertFalse(discovery.record_signal(self.project, self.session, "t", applied=False, added="none",
                                                 version=None, epoch=None, effect=False, node="n", at=1002,
                                                 reason="off", signal="s2"))

    def test_cards_follow_the_rule_of_the_recorded_version(self):
        def row(turn, version, effect=True):
            discovery.record_signal(self.project, self.session, turn, applied=effect, added="full" if effect else
                                    "none", version=version, epoch=None, effect=effect, node="n", at=1,
                                    reason=None, signal=turn)
            return self.project.applied[-1]
        valid = Record(self.session, "a", A2)
        made = discovery.evaluate(self.project, row("a", guidance.VERSION), valid, False, "now")
        self.assertEqual([(s.position, s.title, s.origin, s.version) for s in made],
                         [(1, "Core rental flow", "proposed", guidance.VERSION),
                          (2, "Accounts and sign-in", "proposed", guidance.VERSION),
                          (3, "Frontend layout", "proposed", guidance.VERSION)])
        self.assertIsNone(discovery.answer_body(self.project, valid), "the answer is shown in full")
        off = row("b", guidance.VERSION, effect=False)
        self.assertEqual(discovery.evaluate(self.project, off, Record(self.session, "b", A2), False, "now"), [])
        self.assertEqual(off.evaluated, "not_applied", "no automatic card where discovery was not in effect")
        old = row("c", discovery.BLOCK_VERSION)
        self.assertEqual(discovery.evaluate(self.project, old, Record(self.session, "c", A2), False, "now"), [])
        self.assertEqual(old.evaluated, "none", "a turn recorded with the S2 instruction keeps the block rule")
        plain = row("d", guidance.VERSION)
        self.assertEqual(discovery.evaluate(self.project, plain, Record(self.session, "d", A4), False, "now"), [])
        self.assertEqual((plain.evaluated, plain.detail), ("none", tasks.NO_SECTION))
        cut = row("e", guidance.VERSION)
        self.assertEqual(discovery.evaluate(self.project, cut, Record(self.session, "e", A2, truncated=True), False,
                                            "now"), [])
        self.assertEqual(cut.evaluated, "shortened")
        pending = Record(self.session, "f", A2)
        discovery.record_observed(self.project, self.session, "f", effect=True, reason=None, node="n", at=5)
        self.assertEqual(discovery.evaluate(self.project, self.project.applied[-1], pending, False, "now"), [],
                         "a provisional record is not evaluated yet")
        self.assertIsNone(self.project.applied[-1].evaluated)

    def test_creation_is_idempotent_and_a_turn_has_one_set_of_cards(self):
        record = Record(self.session, "a", A2)
        discovery.record_signal(self.project, self.session, "a", applied=True, added="full", version=guidance.VERSION,
                                epoch=None, effect=True, node="n", at=1, reason=None, signal="s")
        applied = self.project.applied[0]
        self.assertEqual(len(discovery.evaluate(self.project, applied, record, False, "now")), 3)
        applied.evaluated = None
        self.assertEqual(discovery.evaluate(self.project, applied, record, False, "again"), [])
        self.assertEqual(len(self.project.task_suggestions), 3, "no duplicate on a re-read")
        with self.assertRaisesRegex(ValueError, "already has task cards"):
            discovery.read_tasks(self.project, record, [tasks.Item("x", "y")], "now")

    def test_read_tasks_records(self):
        record = Record(self.session, "r", A4)
        [choice] = tasks.lists(A4)
        made = discovery.read_tasks(self.project, record, choice.items, "now")
        self.assertEqual([(s.position, s.title, s.origin, s.version, s.state) for s in made],
                         [(i, item.title, "read", None, "open") for i, item in enumerate(choice.items, 1)])
        with self.assertRaisesRegex(ValueError, "already has task cards"):
            discovery.read_tasks(self.project, record, choice.items, "again")
        other = Record(self.session, "s", A4)
        with self.assertRaisesRegex(ValueError, "at most 7"):
            discovery.read_tasks(self.project, other, [tasks.Item(f"T{i}", "") for i in range(8)], "now")
        with self.assertRaisesRegex(ValueError, "at least one"):
            discovery.read_tasks(self.project, other, [], "now")
        self.assertEqual(discovery.provenance(made[1], 3, 4, "Rental car site"),
                         "task 2 of 3 read from turn 4 of “Rental car site”")
        made[1].origin = "proposed"
        self.assertEqual(discovery.provenance(made[1], 3, 4, "Rental car site"),
                         "task 2 of 3 proposed in turn 4 of “Rental car site”")


class TaskInstructionTest(unittest.TestCase):
    def test_the_prepared_first_instruction_names_the_task(self):
        title = "Start with the user authentication and backend service integration"
        text = task_instruction(title, "Dependencies: Authorization and API integration.", "Rental car site", 2)
        self.assertTrue(text.startswith(title + "\n\nDependencies: Authorization and API integration.\n\n"))
        for phrase in ('continues from "Rental car site" at the turn where this task was proposed (turn 2)',
                       "Keep the work here on this task",
                       'Point out results or open questions that the work in "Rental car site" should know about'):
            self.assertIn(phrase, text)
        later = task_started_instruction(title, "", "2026-12-02", "Rental car site", 2)
        self.assertIn("This task was saved for later on 2026-12-02.", later)
        self.assertIn("at the turn where this task was proposed (turn 2)", later)
        for value in (text, later):
            self.assertEqual(internal_text(value), [])
            self.assertIsNone(re.search(r"(?i)contexttree|codex|guidance", value))


if __name__ == "__main__":
    unittest.main()
