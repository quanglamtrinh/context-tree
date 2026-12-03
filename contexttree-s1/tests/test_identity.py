"""Deterministic tests for exact identity and possible mismatch (S1 WP3)."""
from __future__ import annotations

import unittest

from contexttree.identity import active_candidates, ambiguous, keep_new, merge_candidates, mismatch_suspected, placement
from contexttree.project import Project, new_id


def facts(session, first="Hello", turns=1, open_turn=False, forked_from=None):
    return {"session": session, "cwd": "/work/.sessions/n", "first_message": first, "started": 1000 + turns,
            "turns": turns, "open_turn": open_turn, "forked_from": forked_from}


class MismatchTest(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.node = self.project.create("Root")
        self.bound = new_id()
        self.project.bind(self.node, self.bound)

    def test_new_sessions_in_a_live_folder_raise_a_mismatch_without_any_choice(self):
        first, second = new_id(), new_id()
        self.assertTrue(merge_candidates(self.node, [facts(first), facts(second, "Other", 3)], "t", set()))
        self.assertTrue(mismatch_suspected(self.node, live=True))
        self.assertFalse(mismatch_suspected(self.node, live=False), "only a live terminal can show another one")
        self.assertEqual(self.node.thread, self.bound, "nothing is rebound")
        self.assertEqual([c.session for c in active_candidates(self.node)], [first, second])
        self.assertFalse(merge_candidates(self.node, [facts(first), facts(second, "Other", 3)], "t", set()))
        self.assertTrue(keep_new(self.node))
        self.assertFalse(mismatch_suspected(self.node, live=True))
        self.assertEqual([c.state for c in self.node.candidates], ["kept", "kept"], "kept, still adoptable")
        merge_candidates(self.node, [facts(first), facts(second)], "t", {second})
        self.assertEqual([c.state for c in self.node.candidates], ["kept", "adopted"])

    def test_unbound_node_with_several_sessions_is_never_bound_automatically(self):
        fresh = self.project.create("Fresh")
        merge_candidates(fresh, [facts(new_id()), facts(new_id())], "t", set())
        self.assertTrue(ambiguous(fresh))
        self.assertIsNone(fresh.session)

    def test_a_session_bound_elsewhere_is_refused(self):
        other = self.project.create("Other")
        with self.assertRaisesRegex(ValueError, "identity conflict"):
            self.project.bind(other, self.bound)
        self.assertIsNone(other.session)
        with self.assertRaisesRegex(ValueError, "identity conflict"):
            self.project.bind(self.node, new_id())
        self.assertEqual(self.node.thread, self.bound)
        merge_candidates(self.node, [facts(self.bound)], "t", set())
        self.assertEqual(self.node.candidates, [], "the bound session is never a candidate")

    def test_adoption_placement_follows_provider_provenance(self):
        merge_candidates(self.node, [facts(new_id(), forked_from=self.bound), facts(new_id())], "t", set())
        child, sibling = self.node.candidates
        self.assertEqual((placement(child, self.node), placement(sibling, self.node)), ("child", "sibling"))


if __name__ == "__main__":
    unittest.main()
