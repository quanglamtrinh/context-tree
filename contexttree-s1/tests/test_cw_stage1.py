"""CW Stage 1 in the Workspace (offscreen Qt, fake runtime, synthetic history; handoff CW Section 8.1): tasks with a
title alone, identical and differing task sections, no duplicates over time, Read tasks again, no fields of ancestor
nodes in a child's prompts or drafting requests, and work started by the node's own turns only. No provider process,
terminal or model is started."""
from __future__ import annotations

import copy
import json
import unittest
from unittest import mock

from contexttree import codex, composer, discovery, tasks, timeline, ui
from contexttree.ledger import HistoryRead, Ledger
from contexttree.project import Field, load, now_ms
from tests.test_ledger import uid
from tests.test_s2r_ui import GRACE, S2RTestCase, live_turn
from tests.test_tasks import A2, A4, CW_A1, CW_FIVE, CW_FOUR
from tests.test_workspace import FakeRuntime, pump

REPEATED = CW_A1 + ("\n\nTo repeat the plan:\n\n**PROPOSED TASKS**\n1.  create a customer review system for the book "
                    "store   website.\n2. Add a product catalogue with SEARCH.\n3. Integrate a payment gateway.\n")
DIFFERING = ("Proposed tasks:\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(CW_FIVE, 1)) +
             "\n\nOr, more simply:\n\nProposed tasks:\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(CW_FOUR, 1)))
ANCESTOR_TEXT = ("Grandparent rule", "CT_GRANDPARENT_VALUE", "Parent rule", "CT_PARENT_VALUE", "Parent prompt rule",
                 "CT_PARENT_PROMPT_VALUE")


class Stage1TestCase(S2RTestCase):
    def cards(self, record):
        owner = self.project.node_for_session(record.session.split(":", 2)[2])
        self.window.select_node(owner.id)
        self.window.refresh_timeline()
        return self.window.timeline.card(record.id)

    def settle(self, extra_ms: int = 10_000):
        """As if the grace period had passed for every turn, including turns that began a little later."""
        later = now_ms() + GRACE + extra_ms
        with mock.patch.object(ui, "now_ms", lambda: later):
            self.window.ingest_signals()
        pump(lambda: not self.window.inflight)

    def task(self, record, position):
        return next(s for s in discovery.for_record(self.project, record.id) if s.position == position)

    def fork_card(self, record, position):
        """Fork task from the card at ``position``; returns the child once the (fake) provider call completed, with
        the source conversation up to that turn as its inherited history."""
        card = self.cards(record)
        next(c for c in card.suggestion_cards.values() if c.suggestion.position == position).fork_button.click()
        form = (card.form_title.text(), card.form_description.toPlainText())
        card.form_submit.click()
        pump(lambda: self.operations)
        op, _ = self.operations[-1]
        fork = uid()
        index = next(i for i, t in enumerate(self.turns) if t["id"] == record.anchor)
        self.inherited = self.turns[:index + 1]
        self.reads[fork] = HistoryRead(codex.ref(fork), True, [codex.observe_turn(t) for t in self.inherited])
        self.window.complete_operation(op, fork, None, self.reads[fork])
        return self.project.nodes[op.child], op, form

    def restart(self):
        self.window.signal_timer.stop()
        restarted = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        pump(lambda: not restarted.inflight)
        return restarted

    def jobs(self, node):
        """The whole request of a Build prompt and of a Suggest fields job for ``node``, as the Workspace sends them."""
        requests = []

        def fake_run_job(runtime, node_id, request, schema, cancel, limits, **_):
            requests.append(request)
            text = json.dumps({"prompt": "Add the registration form and its checks."}
                              if len(requests) == 1 else {"suggestions": []})
            return composer.JobOutput(text, 20, limits.output_tokens, 0.1, "fresh")

        with mock.patch.object(ui, "run_job", fake_run_job):
            self.window.select_node(node.id)
            for start in (self.window.start_build, self.window.start_suggest_fields):
                start()
                self.assertTrue(pump(lambda: self.window.composer_pending is None))
        return requests


class TitlesAndDuplicatesTest(Stage1TestCase):
    def test_titles_alone_give_cards_and_fork_task_carries_the_title_and_an_empty_description(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the book store site.", CW_A1))
        self.after_grace()
        made = discovery.for_record(self.project, record.id)
        self.assertEqual([(s.title, s.description, s.origin) for s in made],
                         [(i.title, "", "proposed") for i in tasks.section(CW_A1).items])
        child, op, form = self.fork_card(record, 1)
        self.assertEqual(form, ("Create a customer review system for the book store website", ""))
        self.assertEqual((op.description, child.title), ("", "Create a customer review system for the book store "
                                                             "website"))
        self.assertTrue(child.intent.startswith("Create a customer review system for the book store website\n\nThis "
                                                "conversation continues"), "no description is invented")
        self.assertEqual(child.task, "", "the objective text is the task's (empty) description")
        card = self.cards(record)
        next(c for c in card.suggestion_cards.values() if c.suggestion.position == 2).save_button.click()
        card.form_submit.click()
        item = self.project.item(self.task(record, 2).item)
        self.assertEqual((item.title, item.description), ("Add a product catalogue with search", ""))

    def test_identical_sections_give_one_set_of_cards_and_one_list(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the book store site.", REPEATED))
        self.after_grace()
        self.assertEqual([s.title for s in discovery.for_record(self.project, record.id)],
                         [i.title for i in tasks.section(CW_A1).items])
        self.assertEqual(len(tasks.lists(REPEATED)), 1)

    def test_sections_that_differ_give_no_card_show_why_and_read_tasks_offers_each(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the book store site.", DIFFERING))
        self.after_grace()
        self.assertEqual(discovery.for_record(self.project, record.id), [])
        self.assertEqual(self.applied_for(record).detail, tasks.DIFFERENT_SECTIONS)
        card = self.cards(record)
        labels = [w.text() for w in card.findChildren(ui.QtWidgets.QLabel)]
        self.assertIn("No task cards: the answer has task sections that differ, so none was used; Read tasks offers "
                      "each of them.", labels)
        self.assertIn(DIFFERING, [w.full for w in card.findChildren(timeline.Collapsible)],
                      "the answer is kept in full (shown collapsed) and never altered")
        card.read_button.click()
        pump()
        dialog = self.window.read_dialog
        self.assertEqual([c.items for c in dialog.choices], [tuple(tasks.Item(t, "") for t in CW_FIVE),
                                                              tuple(tasks.Item(t, "") for t in CW_FOUR)])
        self.assertEqual(dialog.chosen(), [], "the person chooses: nothing is preselected")
        dialog.list_choice.setCurrentIndex(2)
        dialog.create_button.click()
        pump()
        self.assertEqual([s.title for s in discovery.for_record(self.project, record.id)], list(CW_FOUR))

    def test_the_same_title_in_two_turns_gives_two_proposals(self):
        self.allow()
        first, second = self.add_turns(live_turn("Plan it.", CW_A1), live_turn("Plan it again.", CW_A1, 2000))
        self.settle()
        self.assertEqual([len(discovery.for_record(self.project, r.id)) for r in (first, second)], [3, 3])


class OverTimeTest(Stage1TestCase):
    def test_no_second_record_after_reconciliation_a_restart_or_in_a_child(self):
        self.allow()
        [record] = self.add_turns(live_turn("Plan the book store site.", REPEATED))
        self.after_grace()
        for _ in range(3):
            self.window.observe(self.node)
            pump(lambda: not self.window.inflight)
            self.after_grace()
        self.assertEqual(len(self.project.task_suggestions), 3)
        child, _, _ = self.fork_card(record, 1)
        self.window.observe(child)
        pump(lambda: not self.window.inflight)
        self.after_grace()
        self.assertEqual([s.session for s in self.project.task_suggestions], [self.node.session.key] * 3,
                         "a child gets no proposals from the turns it inherited")
        restarted = self.restart()
        for node in restarted.project.nodes.values():
            if node.session:
                restarted.observe(node)
                pump(lambda: not restarted.inflight)
        later = now_ms() + GRACE + 1000
        with mock.patch.object(ui, "now_ms", lambda: later):
            restarted.ingest_signals()
        self.assertEqual(len(restarted.project.task_suggestions), 3)

    def read(self, record, leave_out=()):
        card = self.cards(record)
        card.read_button.click()
        pump()
        dialog = self.window.read_dialog
        for position in leave_out:
            dialog.checks[position - 1][0].setChecked(False)
        dialog.create_button.click()
        pump()
        return discovery.for_record(self.project, record.id)

    def test_read_tasks_again_only_when_every_card_was_dismissed_and_it_replaces_them(self):
        [record] = self.add_turns(live_turn("Divide the project into tasks.", A4))
        first = self.read(record)
        self.assertEqual(len(first), 3)
        for position in (1, 2):
            self.window.suggestion_action("dismiss", self.node.id, self.task(record, position).id, "", "")
            self.assertIsNone(self.cards(record).read_button, "not while a card is still open")
        self.window.suggestion_action("dismiss", self.node.id, self.task(record, 3).id, "", "")
        self.assertEqual(self.cards(record).read_button.text(), "Read tasks again")
        again = self.read(record, leave_out=(3,))
        self.assertEqual([(s.position, s.state, s.origin) for s in again], [(1, "open", "read"), (2, "open", "read")])
        self.assertFalse({s.id for s in first} & {s.id for s in self.project.task_suggestions},
                         "the dismissed records were replaced: the turn still has one set")
        self.assertEqual(len(load(self.root / "project.json").task_suggestions), 2)

    def test_read_tasks_again_never_for_a_task_already_used(self):
        [record] = self.add_turns(live_turn("Divide the project into tasks.", A4))
        self.read(record)
        card = self.cards(record)
        next(c for c in card.suggestion_cards.values() if c.suggestion.position == 1).save_button.click()
        card.form_submit.click()
        for position in (2, 3):
            self.window.suggestion_action("dismiss", self.node.id, self.task(record, position).id, "", "")
        self.assertIsNone(self.cards(record).read_button)
        with self.assertRaisesRegex(ValueError, "already has task cards"):
            discovery.read_tasks(self.project, record, [tasks.Item("Another", "")], "now")
        self.assertEqual(len(self.project.backlog), 1)


class NoInheritanceTest(Stage1TestCase):
    def setUp(self):
        super().setUp()
        self.allow()
        self.grand = self.project.create("Grandparent")
        self.grand.fields = [Field("Grandparent rule", "CT_GRANDPARENT_VALUE")]
        self.node.parent = self.grand.id
        self.node.fields = [Field("Parent rule", "CT_PARENT_VALUE")]
        self.node.prompt_fields = [Field("Parent prompt rule", "CT_PARENT_PROMPT_VALUE")]
        self.before = copy.deepcopy((self.grand.fields, self.node.fields, self.node.prompt_fields))
        [self.source] = self.add_turns(live_turn("Plan the rental site.", A2))
        self.after_grace()

    def test_a_childs_prompts_hold_no_field_of_its_ancestors_and_no_sibling_task(self):
        child, _, _ = self.fork_card(self.source, 2)
        prepared = self.project.current(child).text
        build, suggest = self.jobs(child)
        siblings = [self.task(self.source, p).title for p in (1, 3)]
        for text in (prepared, build, suggest):
            for word in (*ANCESTOR_TEXT, *siblings):
                self.assertNotIn(word, text)
        self.assertTrue(prepared.startswith("Accounts and sign-in\n\nAdd registration"))
        self.assertEqual(copy.deepcopy((self.grand.fields, self.node.fields, self.node.prompt_fields)), self.before,
                         "the ancestors' fields stay on their own nodes, unchanged")
        self.window.select_node(child.id)
        self.assertFalse(self.window.ancestors_note.isHidden())
        self.assertEqual(self.window.ancestors_note.text(), ui.ANCESTORS_NOTE)
        self.window.select_node(self.grand.id)
        self.assertTrue(self.window.ancestors_note.isHidden(), "shown only where ancestors hold fields")

    def test_save_task_then_start_prepares_the_child_without_the_ancestors_fields(self):
        card = self.cards(self.source)
        next(c for c in card.suggestion_cards.values() if c.suggestion.position == 3).save_button.click()
        card.form_submit.click()
        item = self.project.item(self.task(self.source, 3).item)
        restarted = self.restart()
        restarted.backlog_start(item.id)
        pump(lambda: len(self.operations) == 1)
        op, _ = self.operations[-1]
        restarted.complete_operation(op, uid())
        child = restarted.project.nodes[op.child]
        self.assertEqual((child.title, child.origin.boundary["anchor"]), ("Frontend layout", self.source.anchor))
        for word in ANCESTOR_TEXT:
            self.assertNotIn(word, restarted.project.current(child).text)

    def test_work_starts_with_the_first_turn_of_its_own(self):
        child, _, _ = self.fork_card(self.source, 2)
        pump(lambda: not self.window.inflight)
        self.assertFalse(self.window.work_started(child), "inherited turns do not count")
        build, _ = self.jobs(child)
        self.assertIn('"work_already_started": false', build)
        fork = child.session.id
        own = live_turn("Add the sign-in form.", "Done.", 4000)
        self.reads[fork] = HistoryRead(codex.ref(fork), True,
                                       [codex.observe_turn(t) for t in [*self.inherited, own]])
        self.window.observe(child)
        pump(lambda: not self.window.inflight)
        self.assertTrue(self.window.work_started(child))
        build, _ = self.jobs(child)
        self.assertIn('"work_already_started": true', build)


if __name__ == "__main__":
    unittest.main()
