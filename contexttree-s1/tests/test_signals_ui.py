"""S2: signals, identity, policy and suggestion cards in the Workspace (offscreen Qt, fake runtime, synthetic data).

No provider process, terminal or model is started. Signals are files dropped into the store's inbox, as the
reporter writes them; history reads are supplied by the test, as in the S1 Workspace tests.
"""
from __future__ import annotations

import json
import time
import unittest
import uuid
from unittest import mock
from datetime import datetime, timezone

from contexttree import codex, discovery, guidance, ui
from contexttree.discovery import CLOSE, OPEN
from contexttree.ledger import HistoryRead, Ledger
from contexttree.project import load, node_folder
from contexttree.signals import TerminalEntry
from tests.test_ledger import agent, turn, uid, user
from tests import test_workspace as base
from tests.test_workspace import FakeRuntime, pump

BLOCK = (f"I added the retry.\n\n{OPEN}\n- title: Flaky timeout test\n  description: Make the timeout test "
         f"deterministic\n  why: It fails independently of the retry\n  context: tests/test_timeout.py sleeps 2 s\n"
         f"- title: Log format\n  description: Use one log format in all modules\n{CLOSE}")


class FakePane(ui.QtWidgets.QWidget):
    """Stands in for a live terminal pane; no process is started."""

    def running(self):
        return True

    def stop(self):
        pass

    def sync_size(self):
        pass

    def focus_native(self):
        pass


class SignalsTestCase(unittest.TestCase):
    """The S1 Workspace fixture (one bound node "Root" with three completed turns), without its tests."""
    setUp = base.WorkspaceTest.setUp
    close = base.WorkspaceTest.close
    record = base.WorkspaceTest.record

    def live_pane(self, node=None):
        node = node or self.node
        pane = FakePane(self.window.deck)
        self.window.terminals[node.id] = pane
        self.window.deck.addWidget(pane)
        return pane

    def terminal(self, node=None, *, live=True, opened_for="bound") -> str:
        node = node or self.node
        terminal = str(uuid.uuid4())
        self.window.signals.register(TerminalEntry(terminal, node.id, "t",
                                                   node.thread if opened_for == "bound" else None))
        if live:
            self.window.terminal_ids[node.id] = terminal
        return terminal

    def drop(self, kind, terminal, session, *, turn_id=None, applied=None, start=None, cwd=None, at=None,
             signal_id=None) -> dict:
        at = at or int(time.time() * 1000)
        data = {"signal": 1, "id": signal_id or str(uuid.uuid4()), "kind": kind, "terminal": terminal,
                "session": session, "turn": turn_id, "cwd": cwd, "start": start, "at": at, "reporter": "reporter-1",
                "applied": applied}
        (self.root / "signals" / "inbox" / f"{at:013d}-{data['id']}.json").write_text(json.dumps(data))
        return data

    @staticmethod
    def applied(added="full", version=discovery.BLOCK_VERSION, epoch=1):
        return {"applied": added != "none", "added": added, "version": version if added != "none" else None,
                "epoch": epoch if added != "none" else None, "policy": 1, "reason": None if added != "none" else "off"}

    def settle(self):
        self.window.ingest_signals()
        pump(lambda: not self.window.inflight)


class IngestionTest(SignalsTestCase):
    def test_a_submitted_prompt_records_its_applied_state_once_and_asks_for_a_read(self):
        terminal = self.terminal()
        rounds = self.window.reconciler.rounds
        anchor = self.turns[2]["id"]
        data = self.drop("prompt_submitted", terminal, self.session, turn_id=anchor, applied=self.applied())
        self.settle()
        self.assertGreater(self.window.reconciler.rounds, rounds, "a signal triggers reconciliation at once")
        [state] = self.project.applied
        self.assertEqual((state.session, state.turn, state.applied, state.added, state.node),
                         (self.node.session.key, anchor, True, "full", self.node.id))
        self.drop("prompt_submitted", terminal, self.session, turn_id=anchor, applied=self.applied("none"),
                  signal_id=data["id"])
        self.drop("prompt_submitted", terminal, self.session, turn_id=anchor, applied=self.applied("none"))
        self.settle()
        self.assertEqual([(a.applied, a.added) for a in self.project.applied], [(True, "full")],
                         "the same signal again, or a later one for the turn, changes nothing")
        self.assertEqual(list((self.root / "signals" / "inbox").iterdir()), [])
        self.assertEqual(load(self.root / "project.json").applied, self.project.applied)

    def test_a_signal_never_creates_or_changes_a_turn_record(self):
        terminal = self.terminal()
        before = {k: (r.revision, r.agent_result.text) for k, r in self.window.ledger.records.items()}
        self.drop("turn_stopped", terminal, self.session, turn_id=str(uuid.uuid4()))
        self.drop("prompt_submitted", terminal, self.session, turn_id=str(uuid.uuid4()), applied=self.applied())
        self.settle()
        self.assertEqual({k: (r.revision, r.agent_result.text) for k, r in self.window.ledger.records.items()}, before)

    def test_an_unknown_terminal_is_a_diagnostic_and_is_not_used_for_identity(self):
        stranger = str(uuid.uuid4())
        self.drop("prompt_submitted", stranger, self.session, turn_id=self.turns[0]["id"], applied=self.applied())
        self.drop("session_started", None, uid(), start="new")
        self.settle()
        self.assertEqual(self.project.applied, [])
        self.assertEqual([d["code"] for d in self.window.signals.diagnostics], ["unknown_terminal"] * 2)
        self.assertNotIn(stranger, self.window.views)

    def test_signals_written_while_closed_are_processed_at_the_next_start(self):
        terminal = self.terminal(live=False)
        anchor = self.turns[1]["id"]
        self.drop("prompt_submitted", terminal, self.session, turn_id=anchor, applied=self.applied("reminder"))
        self.window.signal_timer.stop()
        restarted = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        self.assertEqual([(a.turn, a.added) for a in restarted.project.applied], [(anchor, "reminder")])

    def test_compaction_evidence_comes_from_a_signal_or_from_history(self):
        terminal = self.terminal()
        self.drop("session_started", terminal, self.session, start="compacted", at=5_000)
        self.settle()
        self.assertEqual([(m.session, m.source) for m in self.project.compactions], [(self.node.session.key, "signal")])
        compacting = turn([{"type": "contextCompaction", "id": uid()}], started=2000, completed=2001)
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns + [compacting]])
        self.window.observe(self.node)
        pump(lambda: len(self.project.compactions) == 2)
        self.assertEqual(sorted(m.source for m in self.project.compactions), ["history", "signal"])


class IdentityTest(SignalsTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(ui.Workspace, "live", lambda window, node_id: node_id in window.terminal_ids)
        patch.start()
        self.addCleanup(patch.stop)

    def test_assumed_then_established_from_a_signal_confirmed_by_history(self):
        terminal = self.terminal()
        self.live_pane()
        self.assertEqual(self.window.terminal_state(self.node), "assumed")
        self.drop("prompt_submitted", terminal, self.session, turn_id=uid(), applied=self.applied("none"))
        self.settle()
        self.assertEqual(self.window.terminal_state(self.node), "established")
        self.window.choose(self.node.id)
        self.window.refresh_native()
        self.assertIn("confirmed", self.window.native_status.text())

    def test_a_new_node_is_bound_from_its_first_prompt_once_history_confirms(self):
        new = self.window.create_node("Fresh", None)
        terminal = self.terminal(new, opened_for=None)
        session = uid()
        facts = {"session": session, "cwd": node_folder(new.id), "first_message": "hello", "started": 1,
                 "turns": 1, "open_turn": True, "forked_from": None}
        self.drop("session_started", terminal, session, start="new", cwd=node_folder(new.id))
        self.drop("prompt_submitted", terminal, session, turn_id=uid(), cwd=node_folder(new.id),
                  applied=self.applied())
        self.window.signal_timer.stop()
        self.window.ingest_signals()
        self.assertIsNone(new.thread, "not bound before history confirms the session")
        self.assertEqual(self.window.terminal_state(new), "assumed")
        target = self.window.build_target(new.id, 1)
        self.assertEqual(target.confirm, (session,))
        self.window.apply_round(codex.RoundResult(target, None, listing_complete=True, candidates=[],
                                                  confirmed={session: facts}))
        self.assertEqual(new.thread, session)

    def test_no_binding_from_a_session_bound_elsewhere_or_in_another_folder(self):
        new = self.window.create_node("Fresh", None)
        terminal = self.terminal(new, opened_for=None)
        self.drop("prompt_submitted", terminal, self.session, turn_id=uid(), cwd=self.node.cwd,
                  applied=self.applied("none"))
        self.settle()
        target = self.window.build_target(new.id, 1)
        facts = {"session": self.session, "cwd": self.node.cwd, "first_message": "x", "started": 1, "turns": 3,
                 "open_turn": False, "forked_from": None}
        self.window.apply_round(codex.RoundResult(target, None, confirmed={self.session: facts}))
        self.assertIsNone(new.thread)
        self.assertEqual(self.window.terminal_state(new), "confirmed_mismatch")

    def shows_another(self, other_session, facts=None, confirm=True):
        terminal = self.terminal()
        self.drop("session_started", terminal, other_session, start="new", cwd=self.node.cwd)
        self.settle()
        self.assertEqual(self.window.terminal_state(self.node), "possible_mismatch", "unconfirmed: visible doubt")
        if confirm:
            facts = facts or {"session": other_session, "cwd": self.node.cwd, "first_message": "other work",
                              "started": 1, "turns": 1, "open_turn": False, "forked_from": None}
            self.window.apply_round(codex.RoundResult(self.window.build_target(self.node.id, 9), None,
                                                      confirmed={other_session: facts}))
        return terminal

    def test_a_confirmed_mismatch_with_an_unbound_session_offers_adopt_and_reopen(self):
        other = uid()
        terminal = self.shows_another(other)
        self.assertEqual(self.window.terminal_state(self.node), "confirmed_mismatch")
        self.window.choose(self.node.id)
        self.window.refresh_identity()
        self.assertTrue(self.window.identity.isVisibleTo(self.window))
        self.assertIn("belongs to no node", self.window.identity_text.text())
        self.assertTrue(self.window.adopt_shown_button.isVisibleTo(self.window))
        self.assertTrue(self.window.reopen_button.isVisibleTo(self.window))
        self.assertFalse(self.window.goto_button.isVisibleTo(self.window))
        self.assertTrue(self.window.mismatch(self.node))
        self.window.write_policy(self.node.id)
        policy = json.loads((self.window.signals.policy_dir(terminal) / "policy.json").read_text())
        self.assertEqual((policy["add"], policy["reason"]), (False, "mismatch" if self.project.discovery_consent
                                                              else "no_consent"))
        self.assertEqual(self.node.thread, self.session, "nothing is rebound on its own")

    def test_adopt_keeping_the_live_terminal_and_never_twice(self):
        other = uid()
        terminal = self.shows_another(other)
        self.window.choose(self.node.id)
        self.window.keep_terminal.setChecked(True)
        pane = self.live_pane()
        self.window.adopt_shown()
        adopted = self.project.node_for_session(other)
        self.assertIsNotNone(adopted)
        self.assertEqual(self.window.terminal_ids.get(adopted.id), terminal)
        self.assertIs(self.window.terminals.get(adopted.id), pane)
        self.assertNotIn(self.node.id, self.window.terminal_ids)
        self.assertEqual(self.window.signals.terminal(terminal).node, adopted.id)
        self.assertEqual(self.node.thread, self.session, "the original node keeps its own conversation")
        self.window.terminals.pop(adopted.id)
        count = len(self.project.nodes)
        self.window.terminal_ids[self.node.id] = terminal
        self.window.select_node(self.node.id)
        self.window.adopt_shown()
        self.assertEqual(len(self.project.nodes), count, "a bound session is never adopted again")

    def test_a_confirmed_mismatch_with_another_node_offers_go_to_and_reopen(self):
        other_node = self.window.create_node("Other", None)
        other = uid()
        self.project.bind(other_node, other)
        self.window.select_node(self.node.id)
        self.shows_another(other)
        self.window.choose(self.node.id)
        self.window.refresh_identity()
        self.assertIn("“Other”", self.window.identity_text.text())
        self.assertTrue(self.window.goto_button.isVisibleTo(self.window))
        self.assertFalse(self.window.adopt_shown_button.isVisibleTo(self.window))
        self.window.goto_shown()
        self.assertEqual(self.window.current_id, other_node.id)

    def test_reopen_closes_after_confirming_and_opens_by_exact_id(self):
        self.shows_another(uid())
        self.window.choose(self.node.id)
        opened = []
        with mock.patch.object(ui.Workspace, "open_active", lambda window, explicit=False: opened.append(explicit)):
            self.window.reopen_original()
        self.assertEqual(self.window.asked, ["Close the terminal?"])
        self.assertEqual(opened, [True])
        self.assertNotIn(self.node.id, self.window.terminal_ids)

    def test_results_attach_to_the_node_they_were_requested_for(self):
        other = uid()
        terminal = self.shows_another(other, confirm=False)
        target = self.window.build_target(self.node.id, 3)
        moved = self.window.create_node("Moved", None)
        self.window.signals.terminal(terminal).node = moved.id
        facts = {"session": other, "cwd": self.node.cwd, "first_message": "x", "started": 1, "turns": 1,
                 "open_turn": False, "forked_from": None}
        self.window.apply_round(codex.RoundResult(target, None, confirmed={other: facts}))
        self.assertFalse(self.window.views[terminal].confirmed, "the terminal belongs to another node now")

    def test_without_signals_the_s1_notice_still_applies(self):
        self.terminal()
        self.node.candidates.append(
            __import__("contexttree.project", fromlist=["Candidate"]).Candidate(uid(), self.node.cwd, "x", state="new",
                                                                               seen="2026-12-02T00:00:00+00:00"))
        self.assertEqual(self.window.terminal_state(self.node), "possible_mismatch")
        self.assertTrue(self.window.mismatch(self.node))


class PolicyFileTest(SignalsTestCase):
    def test_the_policy_follows_consent_the_node_setting_and_the_schedule(self):
        terminal = self.terminal()

        def policy():
            self.window.write_policy(self.node.id)
            return json.loads((self.window.signals.policy_dir(terminal) / "policy.json").read_text())

        self.assertEqual((policy()["add"], policy()["reason"]), (False, "no_consent"))
        self.window.set_discovery_consent(True)
        self.assertEqual((policy()["add"], policy()["reason"]), (False, "off"), "earlier nodes stay off")
        self.window.choose(self.node.id)
        self.window.discovery_check.setChecked(True)
        first = policy()
        self.assertTrue(first["add"])
        # S2R: the guidance once per conversation (no reminder, no epochs); switched on again, nothing when the
        # conversation already has the current text.
        self.assertEqual((first["bound"], first["next"], first["texts"], first["version"]),
                         (self.session, {self.session: "full"}, {"full": guidance.TEXT}, guidance.VERSION))
        self.drop("prompt_submitted", terminal, self.session, turn_id=uid(),
                  applied=self.applied("full", version=guidance.VERSION))
        self.settle()
        self.assertEqual(policy()["next"], {self.session: "none"})
        self.window.discovery_check.setChecked(False)
        self.assertEqual((policy()["add"], policy()["reason"]), (False, "off"))
        self.window.discovery_check.setChecked(True)
        self.assertEqual(policy()["next"], {self.session: "none"}, "switched on again: this conversation has it")
        serial = policy()["serial"]
        self.assertEqual(policy()["serial"], serial, "rewritten only when it changes")
        child = self.window.create_node("Child", self.node)
        child.discovery = False
        child_terminal = self.terminal(child)
        self.window.write_policy(child.id)
        own = json.loads((self.window.signals.policy_dir(child_terminal) / "policy.json").read_text())
        self.assertEqual((own["add"], own["reason"]), (False, "off"), "a child follows its own setting")
        self.assertEqual(oct((self.window.signals.policy_dir(terminal) / "policy.json").stat().st_mode & 0o777),
                         "0o600")


class CardsTest(SignalsTestCase):
    def setUp(self):
        super().setUp()
        self.window.select_tab("Timeline")
        anchors = [t["id"] for t in self.turns]
        extra = [turn([user(f"ask {i}"), agent(BLOCK)], started=2000 + i * 10, completed=2005 + i * 10)
                 for i in range(5)]
        self.turns = self.turns + extra
        self.reads[self.session] = HistoryRead(codex.ref(self.session), True,
                                               [codex.observe_turn(t) for t in self.turns])
        terminal = self.terminal()
        for item in extra[:4]:
            self.drop("prompt_submitted", terminal, self.session, turn_id=item["id"], applied=self.applied())
        self.drop("prompt_submitted", terminal, self.session, turn_id=extra[4]["id"], applied=self.applied("none"))
        self.window.ingest_signals()
        self.window.observe(self.node)
        pump(lambda: len(self.project.task_suggestions) == 8)
        self.extra, self.anchors = extra, anchors

    def card(self, index):
        return self.window.timeline.card(self.window.ledger.record_at(self.node.session.key, self.extra[index]["id"]).id)

    def test_suggestions_are_created_once_only_where_discovery_applied(self):
        self.assertEqual(len(self.project.task_suggestions), 8, "four turns with two items; none for the last")
        last = self.window.ledger.record_at(self.node.session.key, self.extra[4]["id"])
        self.assertEqual(discovery.for_record(self.project, last.id), [])
        self.window.observe(self.node)
        pump(lambda: not self.window.inflight)
        self.assertEqual(len(self.project.task_suggestions), 8, "repeated reconciliation creates no duplicate")
        self.assertEqual({s.origin for s in self.project.task_suggestions}, {"suggested"})

    def test_no_duplicate_suggestions_after_a_restart_and_a_re_read(self):
        self.window.signal_timer.stop()
        restarted = ui.Workspace(FakeRuntime(self.root), load(self.root / "project.json"), Ledger())
        self.addCleanup(lambda: (restarted.timer.stop(), restarted.signal_timer.stop(), restarted.reconciler.close(),
                                 restarted.executor.shutdown(wait=True), restarted.reader.shutdown(wait=True)))
        restarted.observe(restarted.project.nodes[self.node.id])
        pump(lambda: not restarted.inflight)
        restarted.ledger = Ledger()
        restarted.observe(restarted.project.nodes[self.node.id])
        pump(lambda: not restarted.inflight)
        self.assertEqual(len(restarted.project.task_suggestions), 8)
        self.assertEqual({s.id for s in restarted.project.task_suggestions},
                         {s.id for s in self.project.task_suggestions})

    def test_cards_density_body_and_outline(self):
        self.window.refresh_timeline()
        full = [bool(self.card(i).suggestion_cards) and not hasattr(self.card(i), "suggestions_toggle")
                for i in range(4)]
        self.assertEqual(full, [False, False, True, True], "the three most recent turns show full cards")
        self.assertEqual(self.card(0).suggestions_toggle.text(), "▸ 2 suggestions")
        newest = self.card(3)
        self.assertEqual(sorted(c.suggestion.title for c in newest.suggestion_cards.values()),
                         ["Flaky timeout test", "Log format"])
        texts = [w.text() for w in newest.findChildren(ui.QtWidgets.QLabel)]
        self.assertIn("I added the retry.", texts, "the block is left out of the answer")
        self.assertIn(BLOCK, texts, "the original answer is one action away")
        self.assertIn("Suggested by the agent", texts)
        self.assertFalse([t for t in texts if discovery.BLOCK_VERSION in t or "position" in t])
        outline = [self.window.timeline.outline_text(row) for row in self.window.timeline.model.rows]
        self.assertTrue(any("2 suggestions" in line for line in outline))
        no_block = self.window.timeline.card(self.window.ledger.record_at(self.node.session.key,
                                                                          self.extra[4]["id"]).id)
        self.assertIn(BLOCK, [w.text() for w in no_block.findChildren(ui.QtWidgets.QLabel)])
        self.assertEqual(no_block.suggestion_cards, {})

    def test_fork_from_a_card_is_prefilled_carries_the_context_and_marks_the_suggestion(self):
        self.window.refresh_timeline()
        card = self.card(3)
        flaky = next(c for c in card.suggestion_cards.values() if c.suggestion.title == "Flaky timeout test")
        flaky.fork_button.click()
        self.assertEqual(card.form_title.text(), "Flaky timeout test")
        self.assertEqual(card.form_description.toPlainText(), "Make the timeout test deterministic")
        card.form_submit.click()
        pump(lambda: self.operations)
        op, persisted = self.operations[-1]
        suggestion = self.window.suggestion(op.suggestion)
        self.assertEqual((persisted.suggestion, suggestion.operation, suggestion.state), (suggestion.id, op.id, "open"),
                         "the link is saved before the provider call")
        fork = uid()
        anchor = op.boundary["anchor"]
        child_turns = [t for t in self.turns if t["id"] == anchor or self.turns.index(t) < self.turns.index(
            next(x for x in self.turns if x["id"] == anchor))]
        self.window.complete_operation(op, fork, None, HistoryRead(codex.ref(fork), True,
                                                                   [codex.observe_turn(t) for t in child_turns]))
        child = self.project.nodes[op.child]
        self.assertEqual((suggestion.state, suggestion.node, child.thread), ("forked", child.id, fork))
        self.assertIn("Make the timeout test deterministic", child.objective)
        self.assertIn("tests/test_timeout.py sleeps 2 s", child.intent)
        from contexttree.prompting import internal_text
        self.assertEqual(internal_text(self.project.current(child).text), [])
        self.assertEqual(self.project.nodes[self.node.id].thread, self.session, "the parent is unchanged")
        self.window.select_node(self.node.id)
        self.window.refresh_timeline()
        self.assertIn("Forked here → Flaky timeout test", self.card(3).marker_texts())

    def test_save_and_dismiss_from_cards(self):
        self.window.refresh_timeline()
        card = self.card(2)
        log = next(c for c in card.suggestion_cards.values() if c.suggestion.title == "Log format")
        log.save_button.click()
        card.form_submit.click()
        item = self.project.backlog[-1]
        suggestion = self.window.suggestion(item.suggestion)
        self.assertEqual((item.origin, item.title, suggestion.state, suggestion.item), ("suggested", "Log format",
                                                                                         "saved", item.id))
        self.assertEqual(self.operations, [], "saving starts nothing")
        self.assertTrue(self.window.item_view(item, datetime.now(timezone.utc)).origin.startswith(
            f"Saved from a suggestion in turn {item.boundary['ordinal']} of “Root” on "), "exact, not a quick capture")
        self.window.refresh_timeline()
        self.assertIn("Saved here → Log format (saved)", self.card(2).marker_texts())
        flaky = next(c for c in self.card(2).suggestion_cards.values())
        flaky.dismiss_action.trigger()
        self.assertEqual(self.window.suggestion(flaky.suggestion.id).state, "dismissed")
        self.window.refresh_timeline()
        self.assertEqual(self.card(2).suggestion_cards, {})

    def test_a_suggested_fork_pending_at_a_crash_is_recovered_and_a_refusal_keeps_it_open(self):
        self.window.refresh_timeline()
        card = self.card(3)
        first = next(iter(card.suggestion_cards.values()))
        first.fork_button.click()
        card.form_submit.click()
        pump(lambda: self.operations)
        op, _ = self.operations[-1]
        state = load(self.root / "project.json")
        self.assertEqual(state.operation(op.id).state, "pending")
        self.assertEqual(next(s for s in state.task_suggestions if s.id == op.suggestion).operation, op.id)
        self.window.refuse_operation(op, "boundary_not_found", "The saved turn is not in the source conversation.")
        self.assertEqual((self.window.suggestion(op.suggestion).state, self.window.suggestion(op.suggestion).operation),
                         ("open", None))
        second = next(iter(self.card(3).suggestion_cards.values()))
        self.window.refresh_timeline()
        card = self.card(3)
        second = next(iter(card.suggestion_cards.values()))
        second.fork_button.click()
        card.form_submit.click()
        pump(lambda: len(self.operations) == 2)
        op, _ = self.operations[-1]
        restarted_state = load(self.root / "project.json")
        self.assertEqual(restarted_state.operation(op.id).suggestion, op.suggestion, "survives a restart")
        self.window.complete_operation(op, uid(), select=False)
        self.assertEqual(self.window.suggestion(op.suggestion).state, "forked", "the recovered fork marks it")


if __name__ == "__main__":
    unittest.main()
