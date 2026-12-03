"""Deterministic Timeline rendering test (S1 WP2). Offscreen Qt; synthetic provider-shaped data."""
from __future__ import annotations

import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5 import QtCore, QtWidgets  # noqa: E402

from contexttree import codex  # noqa: E402
from contexttree.ledger import TEXT_CAP_BYTES, HistoryRead, Ledger  # noqa: E402
from contexttree.timeline import COMMAND_NOTE, Row, TimelineModel, TimelineView, details_text  # noqa: E402
from tests.test_ledger import agent, command, conversation, turn, uid, user  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def build():
    parent, child = uid(), uid()
    long_answer = "\n".join(f"line {i}" for i in range(30))
    p_turns = conversation(3) + [
        turn([user("first message"), agent("partial"), user("second while working", 1_000_400), agent(long_answer)]),
        turn([command("ls -a")]),
        turn([{"type": "contextCompaction", "id": uid()}]),
        turn([user("x" * (TEXT_CAP_BYTES + 5)), agent("ok")]),
        turn([user("still running")], status="interrupted", completed=None)]
    ledger = Ledger()
    ledger.apply(HistoryRead(codex.ref(parent), True, [codex.observe_turn(t) for t in p_turns]), owner_live=True,
                 now="t")
    ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, p_turns[1]["id"], codex.LINEAGE_BASIS)
    c_turns = p_turns[:2] + conversation(1, "child")
    ledger.apply(HistoryRead(codex.ref(child), True, [codex.observe_turn(t) for t in c_turns]), owner_live=False,
                 now="t")
    return ledger, parent, child, p_turns


class TimelineViewTest(unittest.TestCase):
    def test_cards_outline_markers_and_selection(self):
        ledger, parent, _, p_turns = build()
        rows = [Row(r, o, markers=[("node", "Forked here → Alternative", "n1")] if o.ordinal == 2 else [],
                    can_act=r.kind == "conversation" and r.closed) for o, r in ledger.timeline(codex.ref(parent).key)]
        view = TimelineView()
        view.show_model(TimelineModel("node-1", "History could not be fully read.", None, rows))
        self.assertEqual(len(view.cards), 8)
        self.assertTrue(view.banner.isVisibleTo(view))
        cards = [view.card(row.record.id) for row in rows]
        texts = [[w.text() for w in card.findChildren(QtWidgets.QLabel)] for card in cards]
        self.assertIn("You · sent while the agent was working", texts[3])
        self.assertTrue(any(b.text().startswith("Show more") for b in cards[3].findChildren(QtWidgets.QPushButton)))
        self.assertIn("You ran `ls -a` · exit 0", texts[4])
        self.assertIn("Conversation compacted", texts[5])
        self.assertTrue(any(t.startswith("Shortened in ContextTree storage") for t in texts[6]))
        self.assertIn("Working…", texts[7])
        self.assertIsNone(cards[7].fork_button, "Fork and Save are offered only on closed conversation turns")
        self.assertTrue(cards[0].fork_button.isEnabled())
        self.assertIsNone(cards[4].fork_button)
        self.assertIn("Forked here → Alternative", cards[1].marker_texts())
        clicked = []
        view.marker_clicked.connect(lambda kind, target: clicked.append((kind, target)))
        cards[1].marker_labels[0][1].linkActivated.emit("marker")
        self.assertEqual(clicked, [("node", "n1")], "a marker opens its target")
        view.select(rows[2].record.id)
        view.set_mode("outline")
        self.assertEqual(view.outline.currentItem().data(0, 0x0100), rows[2].record.id)
        view.set_mode("cards")
        self.assertEqual(view.selected, rows[2].record.id)
        before = dict(view.cards)
        view.show_model(TimelineModel("node-1", "History could not be fully read.", None, rows))
        self.assertEqual(view.cards, before, "an unchanged model is not rebuilt")

    def test_rerendering_replaces_unreferenced_widgets(self):
        ledger, parent, _, _ = build()
        rows = [Row(r, o) for o, r in ledger.timeline(codex.ref(parent).key)]
        view = TimelineView()
        view.show_model(TimelineModel("node-3", None, None, [], "No turns recorded yet."))
        view.show_model(TimelineModel("node-3", None, None, rows[:2]))
        view.show_model(TimelineModel("node-3", "Reading…", None, rows))
        self.assertEqual(len(view.cards), len(rows))

    def test_inherited_turns_are_grouped_and_read_only(self):
        ledger, parent, child, _ = build()
        rows = [Row(r, o, o.inherited, "Parent" if o.inherited else None, "p" if o.inherited else None,
                    can_act=not o.inherited) for o, r in ledger.timeline(codex.ref(child).key)]
        view = TimelineView()
        view.show_model(TimelineModel("node-2", None, "Inherited from “Parent” · turns 1–2", rows))
        self.assertEqual(len(view.cards), 1, "inherited turns get no cards")
        self.assertIn("Inherited from", view.inherited_toggle.text())
        view.inherited_toggle.click()
        widgets = [view.column.itemAt(i).widget() for i in range(view.column.count())]
        inherited_rows = [w for w in widgets if not isinstance(w, (QtWidgets.QToolButton,)) and w not in view.cards.values()]
        self.assertEqual(len(inherited_rows), 2)
        for row in inherited_rows:
            self.assertEqual([b.text() for b in row.findChildren(QtWidgets.QPushButton)], ["Details", "Go to origin"])

    def test_outline_collapses_turns_under_checkpoints(self):
        ledger, parent, _, _ = build()
        marks = {1: [("node", "Forked here → Alternative", "n1")], 2: [("checkpoint", "Checkpoint · Parser", "n:c1")],
                 5: [("checkpoint", "Checkpoint · Shell", "n:c2")]}
        rows = [Row(r, o, markers=list(marks.get(o.ordinal, [])), can_act=r.kind == "conversation" and r.closed)
                for o, r in ledger.timeline(codex.ref(parent).key)]
        view = TimelineView(allow_checkpoint=True)
        view.show_model(TimelineModel("node-4", None, None, rows))
        tops = [view.outline.topLevelItem(i) for i in range(view.outline.topLevelItemCount())]
        self.assertEqual([t.text(0) for t in tops[:2]], ["Checkpoint · Parser · turns 1–2",
                                                         "Checkpoint · Shell · turns 3–5"])
        self.assertEqual([t.isExpanded() for t in tops], [False, False, True], "only turns after the last show")
        children = [tops[0].child(i).text(0) for i in range(tops[0].childCount())]
        self.assertEqual(len(children), 3)
        self.assertTrue(children[0].startswith("#1") and children[1].strip() == "Forked here → Alternative")
        self.assertEqual([tops[2].child(i).text(0)[:2] for i in range(tops[2].childCount())], ["#6", "#7", "#8"])
        tops[0].setExpanded(True)
        changed = [Row(r.record, r.occurrence, markers=list(r.markers), can_act=r.can_act) for r in rows]
        changed[6].markers.append(("saved", "Saved here → Later (saved)", "i1"))
        view.show_model(TimelineModel("node-4", None, None, changed))
        tops = [view.outline.topLevelItem(i) for i in range(view.outline.topLevelItemCount())]
        self.assertIn("Saved here → Later (saved)", [tops[2].child(i).text(0).strip()
                                                     for i in range(tops[2].childCount())], "the model re-rendered")
        self.assertEqual([t.isExpanded() for t in tops[:2]], [True, False], "a re-render keeps opened groups open")
        view.select(rows[3].record.id)
        view.set_mode("outline")
        self.assertEqual(view.outline.currentItem().data(0, 0x0100), rows[3].record.id)
        self.assertTrue(view.outline.currentItem().parent().isExpanded(), "the selected turn stays visible")
        self.assertEqual(len(view.cards), 8, "Cards do not collapse")
        self.assertIn("Checkpoint · Parser", view.card(rows[1].record.id).marker_texts())
        self.assertTrue(view.card(rows[0].record.id).checkpoint_button.isEnabled())
        self.assertIsNone(view.card(rows[7].record.id).checkpoint_button, "only finished turns can be marked")
        plain = TimelineView()
        plain.show_model(TimelineModel("node-5", None, None, rows))
        self.assertIsNone(plain.card(rows[0].record.id).checkpoint_button, "the action is offered only when enabled")
        # S1.5: actions show on the selected card only, so widths are compared with them shown, as S1 always did.
        for shown in (view.card(rows[0].record.id), plain.card(rows[0].record.id)):
            shown.set_selected(True)
        self.assertLessEqual(view.card(rows[0].record.id).minimumSizeHint().width(),
                             plain.card(rows[0].record.id).minimumSizeHint().width(), "the action widened the card")
        long_title = "Captured near here (approximate) → " + "A long saved task title <b>&</b> " * 3 + "(saved)"
        longer = [Row(r.record, r.occurrence, markers=list(r.markers), can_act=r.can_act) for r in rows]
        longer[2].markers.append(("saved", long_title, "i2"))
        plain.show_model(TimelineModel("node-5", None, None, longer))
        card = plain.card(rows[2].record.id)
        for shown in (card, plain.card(rows[0].record.id)):
            shown.set_selected(True)
        self.assertLessEqual(card.minimumSizeHint().width(), plain.card(rows[0].record.id).minimumSizeHint().width(),
                             "a long marker widened the card")
        self.assertIn(long_title, card.marker_texts())
        self.assertIn("&lt;b&gt;&amp;&lt;/b&gt;", card.marker_labels[-1][1].text(), "titles are shown as plain text")

    def test_card_actions_show_on_the_selected_or_hovered_card_and_markers_always(self):
        ledger, parent, _, _ = build()
        rows = [Row(r, o, markers=[("checkpoint", "Checkpoint · First", "c1")] if o.ordinal == 1 else [],
                    can_act=r.kind == "conversation" and r.closed) for o, r in ledger.timeline(codex.ref(parent).key)]
        view = TimelineView(allow_checkpoint=True)
        view.show_model(TimelineModel("node-1", None, None, rows))
        view.show()
        first, second = view.card(rows[0].record.id), view.card(rows[1].record.id)
        self.assertTrue(first.action_box.isHidden() and second.action_box.isHidden())
        self.assertFalse(first.marker_labels[0][1].isHidden(), "markers stay visible")
        view.select(rows[1].record.id)
        self.assertFalse(second.action_box.isHidden())
        self.assertTrue(first.action_box.isHidden())
        QtWidgets.QApplication.sendEvent(first, QtCore.QEvent(QtCore.QEvent.Enter))
        self.assertFalse(first.action_box.isHidden(), "a hovered card shows its actions")
        QtWidgets.QApplication.sendEvent(first, QtCore.QEvent(QtCore.QEvent.Leave))
        self.assertTrue(first.action_box.isHidden())
        view.deleteLater()

    def test_turn_details_label_commands_as_recorded_by_the_provider(self):
        ledger, parent, _, p_turns = build()
        key = codex.ref(parent).key
        shell = ledger.record_at(key, p_turns[4]["id"])
        text = details_text(shell, ledger.occurrence(key, shell.anchor), parent, origin_title=None, fetched=None)
        self.assertIn("Commands recorded by the provider (1):", text)
        self.assertIn(COMMAND_NOTE, text)
        self.assertIn("output: not fetched", text)
        self.assertIn("ContextTree does not scroll or type in the terminal.", text)
        fetched = {"texts": {}, "outputs": {shell.commands[0].anchor: (".\n..", False)}}
        self.assertIn("output (fetched from the provider, not stored):", details_text(
            shell, None, parent, origin_title=None, fetched=fetched))
        long = ledger.record_at(key, p_turns[6]["id"])
        self.assertIn("Shortened in ContextTree storage", details_text(long, None, parent, origin_title=None,
                                                                       fetched=None))
        plain = ledger.record_at(key, p_turns[0]["id"])
        self.assertIn("No commands were recorded by the provider", details_text(plain, None, parent,
                                                                                  origin_title=None, fetched=None))


if __name__ == "__main__":
    unittest.main()
