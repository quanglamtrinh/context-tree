"""S2 WP5/WP6: the applied discovery state, the block parser and suggestion records. S2R keeps the block parser and
S2 cards for turns recorded with the S2 instruction; the S2 schedule (full text, then a reminder) is superseded and
its tests moved to tests/test_guidance.py in their S2R form."""
from __future__ import annotations

import unittest
import uuid

from contexttree import discovery
from contexttree.discovery import CLOSE, OPEN, evaluate, parse_block, policy, record_applied
from contexttree.ledger import Message
from contexttree.project import Project, node_folder

VALID = f"""The retry only fails when two tests share the clock, so I fixed the fixture to give each test its own.

{OPEN}
- title: Scheduler tests share the same static clock
  description: Give SchedulerTest its own clock instead of the shared static one
  why: It is the same defect in another suite and does not affect the retry fix
  context: SchedulerTest sets Clock.fixed() in a static initializer; OrderSyncIT did the same before this change
- title: Retry settings are duplicated in two modules
  description: Keep the retry settings in one place
  why: It is a cleanup unrelated to the flaky test
  context: orders/RetryConfig and sync/RetryConfig hold the same three values
{CLOSE}"""
ANSWER = "The retry only fails when two tests share the clock, so I fixed the fixture to give each test its own."


def key(session: str) -> str:
    return f"codex:native:{session}"


def item(n: int) -> str:
    return f"- title: Task {n}\n  description: Do thing {n}\n"


class ParseTest(unittest.TestCase):
    def test_a_valid_block_yields_its_items_and_the_answer_without_it(self):
        parsed = parse_block(VALID)
        self.assertEqual(parsed.status, "valid")
        self.assertEqual([i.title for i in parsed.items], ["Scheduler tests share the same static clock",
                                                          "Retry settings are duplicated in two modules"])
        self.assertEqual(parsed.items[1].context, "orders/RetryConfig and sync/RetryConfig hold the same three values")
        self.assertEqual(parsed.body, ANSWER)
        self.assertEqual(parse_block(VALID + "\n\n  \n").status, "valid", "trailing whitespace is allowed")

    def test_no_block_and_an_empty_block(self):
        self.assertEqual(parse_block("Suggested tasks: look at the scheduler too.").status, "none")
        empty = parse_block(f"Done.\n\n{OPEN}\n{CLOSE}")
        self.assertEqual((empty.status, empty.items, empty.body), ("valid", (), "Done."))

    def test_appendix_a4_texts_yield_nothing(self):
        cut = f"{OPEN}\n- title: Scheduler tests share the same static clock\n  description: Give SchedulerTest its own clock instead of the sha"
        missing = f"{OPEN}\n{item(1)}- title: Retry settings are duplicated in two modules\n{CLOSE}"
        example = f"Here is what the format looks like:\n\n{OPEN}\n- title: Example task\n  description: An example\n{CLOSE}\n\nTell me if you want me to use it."
        self.assertEqual(parse_block(cut).status, "incomplete")
        self.assertEqual(parse_block(missing).status, "malformed")
        self.assertEqual(parse_block(example).status, "not_at_end")

    def test_every_malformed_case_yields_no_items_at_all(self):
        cases = {
            "an item without a title": f"{OPEN}\n{item(1)}- title:\n  description: d\n{CLOSE}",
            "an item without a description": f"{OPEN}\n{item(1)}- title: t\n  why: w\n{CLOSE}",
            "an over-long title": f"{OPEN}\n- title: {'x' * 101}\n  description: d\n{CLOSE}",
            "an over-long description": f"{OPEN}\n- title: t\n  description: {'x' * 601}\n{CLOSE}",
            "an over-long context": f"{OPEN}\n- title: t\n  description: d\n  context: {'x' * 1501}\n{CLOSE}",
            "control characters": f"{OPEN}\n- title: t\x1b[31m\n  description: d\n{CLOSE}",
            "a stray line": f"{OPEN}\n{item(1)}not part of anything\n{CLOSE}",
            "a field before any item": f"{OPEN}\n  description: d\n{item(1)}{CLOSE}",
            "a repeated field": f"{OPEN}\n- title: t\n  description: d\n  description: e\n{CLOSE}",
            "a closing line without an opening": f"answer\n{item(1)}{CLOSE}",
            "a nested opening": f"{OPEN}\n{item(1)}{OPEN}\n{item(2)}{CLOSE}",
        }
        for name, text in cases.items():
            with self.subTest(name):
                parsed = parse_block(text)
                self.assertNotEqual(parsed.status, "valid")
                self.assertEqual((parsed.items, parsed.body), ((), None))

    def test_blocks_in_code_or_quotes_and_shortened_answers_are_never_read(self):
        fenced = f"Example:\n```\n{OPEN}\n{item(1)}{CLOSE}"
        indented = "Example:\n\n    " + f"\n    ".join([OPEN, "- title: t", "  description: d", CLOSE])
        quoted = "> " + "\n> ".join([OPEN, "- title: t", "  description: d", CLOSE])
        self.assertEqual(parse_block(fenced).status, "in_code")
        self.assertEqual(parse_block(indented).status, "in_code")
        self.assertEqual(parse_block(quoted).status, "quoted")
        self.assertEqual(parse_block(VALID, shortened=True).status, "shortened")

    def test_more_than_five_items_yield_the_first_five(self):
        parsed = parse_block(f"answer\n{OPEN}\n" + "".join(item(n) for n in range(1, 8)) + CLOSE)
        self.assertEqual(parsed.status, "valid")
        self.assertEqual([i.title for i in parsed.items], [f"Task {n}" for n in range(1, 6)])

    def test_the_last_block_counts_and_wrapped_lines_continue_a_field(self):
        text = (f"Format:\n{OPEN}\n{item(9)}{CLOSE}\nNow my own:\n{OPEN}\n- title: Real\n  description: first part\n"
                f"    second part\n{CLOSE}")
        parsed = parse_block(text)
        self.assertEqual([i.title for i in parsed.items], ["Real"])
        self.assertEqual(parsed.items[0].description, "first part second part")

    def test_the_s2_instruction_version_keeps_its_name(self):
        # S2R: the S2 instruction text itself is superseded by the task guidance (tests/test_guidance.py); turns
        # recorded with it keep its version and its block rule.
        self.assertEqual(discovery.BLOCK_VERSION, "discovery-1")


class Record:
    def __init__(self, session, anchor, text, lifecycle="completed", truncated=False):
        self.id, self.session, self.anchor, self.lifecycle = str(uuid.uuid4()), session, anchor, lifecycle
        self.agent_result = Message("a", text, truncated) if text is not None else None


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.project.give_consent(True)  # S2R: consent is for a version
        self.node = self.project.create("Root")
        self.session = str(uuid.uuid4())
        self.project.bind(self.node, self.session)

    def applied(self, added="full", epoch=None, at=1, turn=None):
        epoch = self.node.discovery_epoch if epoch is None else epoch
        record_applied(self.project, key(self.session), turn or str(uuid.uuid4()), added != "none", added,
                       discovery.BLOCK_VERSION, epoch, self.node.id, at, None, str(uuid.uuid4()))

    def test_new_nodes_follow_the_consent_and_earlier_nodes_stay_off(self):
        self.assertTrue(self.node.discovery)
        self.assertEqual(self.node.discovery_epoch, 1)
        bare = Project()
        self.assertFalse(bare.create("Without consent").discovery)

    def test_each_condition_for_adding(self):
        terminal = str(uuid.uuid4())
        self.assertTrue(policy(self.project, self.node, terminal, 1, session_key=key, blocked=False)["add"])
        cases = {"no_consent": lambda: setattr(self.project, "discovery_consent", False),
                 "consent_changed": lambda: setattr(self.project, "consent_version", "discovery-1"),
                 "off": lambda: setattr(self.node, "discovery", False),
                 "archived": lambda: setattr(self.node, "archived", True)}
        for reason, change in cases.items():
            with self.subTest(reason):
                self.setUp()
                change()
                result = policy(self.project, self.node, terminal, 1, session_key=key, blocked=False)
                self.assertEqual((result["add"], result["reason"]), (False, reason))
        self.setUp()
        blocked = policy(self.project, self.node, terminal, 1, session_key=key, blocked=True)
        self.assertEqual((blocked["add"], blocked["reason"]), (False, "mismatch"))

    def test_the_policy_names_the_bound_session_or_the_folder_and_excludes_sessions_of_other_nodes(self):
        result = policy(self.project, self.node, "t", 1, session_key=key, blocked=False)
        self.assertEqual((result["bound"], result["next"]), (self.session, {self.session: "full"}))
        fresh = self.project.create("New")
        adopted = self.project.create("Adopted")
        other = str(uuid.uuid4())
        self.project.bind(adopted, other, node_folder(fresh.id))
        result = policy(self.project, fresh, "t", 1, session_key=key, blocked=False)
        self.assertEqual((result["bound"], result["folder"], result["excluded"]), (None, node_folder(fresh.id), [other]))

    def test_an_applied_state_is_set_once(self):
        turn = str(uuid.uuid4())
        self.assertTrue(record_applied(self.project, key(self.session), turn, True, "full", "v", 1, None, 1, None, "s"))
        self.assertFalse(record_applied(self.project, key(self.session), turn, False, "none", None, None, None, 2,
                                        "off", "t"))
        self.assertEqual([(a.applied, a.added) for a in self.project.applied], [(True, "full")])


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.session = key(str(uuid.uuid4()))

    def applied(self, applied=True, turn="t"):
        record_applied(self.project, self.session, turn, applied, "full" if applied else "none",
                       discovery.BLOCK_VERSION if applied else None, 1, None, 1, None, str(uuid.uuid4()))
        return self.project.applied[-1]

    def test_cards_need_an_applied_state_that_says_discovery_applied(self):
        record = Record(self.session, "t", VALID)
        state = self.applied(applied=False)
        self.assertEqual(evaluate(self.project, state, record, False, "now"), [])
        self.assertEqual(state.evaluated, "not_applied")
        self.assertEqual(self.project.task_suggestions, [])

    def test_creation_is_idempotent_and_never_merges_by_title(self):
        first, second = Record(self.session, "t1", VALID), Record(self.session, "t2", VALID)
        made = evaluate(self.project, self.applied(turn="t1"), first, False, "now")
        self.assertEqual([(s.position, s.origin, s.state, s.version) for s in made],
                         [(1, "suggested", "open", discovery.BLOCK_VERSION),
                          (2, "suggested", "open", discovery.BLOCK_VERSION)])
        self.assertEqual(evaluate(self.project, self.project.applied[0], first, False, "later"), [], "evaluated once")
        self.project.applied[0].evaluated = None
        self.assertEqual(evaluate(self.project, self.project.applied[0], first, False, "again"), [], "no duplicate")
        evaluate(self.project, self.applied(turn="t2"), second, False, "now")
        self.assertEqual(len(self.project.task_suggestions), 4, "same titles in two turns are two suggestions each")

    def test_inherited_unfinished_and_unusable_turns_give_nothing(self):
        cases = [(Record(self.session, "a", VALID), True, "inherited"),
                 (Record(self.session, "b", VALID, lifecycle="interrupted"), False, "not_completed"),
                 (Record(self.session, "c", VALID, truncated=True), False, "shortened"),
                 (Record(self.session, "d", VALID.replace("  description: Keep", "  why: Keep")), False, "malformed"),
                 (Record(self.session, "e", None), False, "none")]
        for record, inherited, status in cases:
            with self.subTest(status):
                state = self.applied(turn=record.anchor)
                self.assertEqual(evaluate(self.project, state, record, inherited, "now"), [])
                self.assertEqual(state.evaluated, status)
        self.assertEqual(self.project.task_suggestions, [])

    def test_the_state_machine(self):
        evaluate(self.project, self.applied(), Record(self.session, "t", VALID), False, "now")
        first, second = self.project.task_suggestions
        self.assertEqual(discovery.transition(first, "fork"), "forked")
        self.assertEqual(discovery.transition(second, "dismiss"), "dismissed")
        for event in ("fork", "save", "dismiss"):
            with self.subTest(event), self.assertRaises(ValueError):
                discovery.transition(first, event)

    def test_the_answer_without_the_block_only_when_parsed(self):
        record = Record(self.session, "t", VALID)
        self.assertIsNone(discovery.answer_body(self.project, record), "no recorded state")
        evaluate(self.project, self.applied(), record, False, "now")
        self.assertEqual(discovery.answer_body(self.project, record), ANSWER)
        broken = Record(self.session, "u", VALID[:-3])
        evaluate(self.project, self.applied(turn="u"), broken, False, "now")
        self.assertIsNone(discovery.answer_body(self.project, broken))


if __name__ == "__main__":
    unittest.main()
