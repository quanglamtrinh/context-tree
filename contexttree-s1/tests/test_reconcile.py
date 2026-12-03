"""Deterministic tests for reconciliation scheduling (S1 WP1)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from contexttree.reconcile import Reconciler


class Harness:
    def __init__(self):
        self.bindings = {"A": "s-A", "B": "s-B", "C": None}
        self.rounds, self.applied, self.callbacks = [], [], []
        self.fail_next = False
        self.reconciler = Reconciler(self.build, self.run, self.apply, self.current, self.submit, self.failed)

    def build(self, node, seq):
        if node not in self.bindings:
            return None
        return SimpleNamespace(node=node, seq=seq, session=self.bindings[node])

    def run(self, targets):
        self.rounds.append([t.node for t in targets])
        if self.fail_next:
            raise TimeoutError("reader did not start")
        return [SimpleNamespace(target=t, data=f"history of {t.session}") for t in targets]

    def apply(self, result):
        self.applied.append((result.target.node, result.data))

    def current(self, target):
        return self.bindings.get(target.node, "gone") == target.session

    def submit(self, work, callback):
        self.callbacks.append((work, callback))

    def failed(self, target, error):
        return SimpleNamespace(target=target, data=f"failed: {error}")

    def finish(self):
        work, callback = self.callbacks.pop(0)
        try:
            value, error = work(), None
        except Exception as exc:
            value, error = None, exc
        callback(value, error)


class ReconcilerTest(unittest.TestCase):
    def test_signals_are_coalesced_and_one_round_runs_at_a_time(self):
        h = Harness()
        h.reconciler.signal(["A"], "select")
        h.reconciler.signal(["A", "B"], "tick")
        h.reconciler.signal(["A"], "refresh")
        self.assertEqual(len(h.callbacks), 1, "only one round may run")
        self.assertEqual(h.reconciler.inflight, {"A", "B"})
        h.finish()
        self.assertEqual(h.applied, [("A", "history of s-A")])
        self.assertEqual(h.reconciler.inflight, {"A", "B"}, "queued nodes stay in flight")
        h.finish()
        self.assertEqual(h.rounds, [["A"], ["A", "B"]])
        self.assertEqual(h.reconciler.inflight, set())
        with self.assertRaises(ValueError):
            h.reconciler.signal(["A"], "guess")

    def test_stale_results_are_discarded(self):
        h = Harness()
        h.reconciler.signal(["C"], "select")
        h.bindings["C"] = "s-C"
        h.finish()
        self.assertEqual((h.applied, h.reconciler.discarded), ([], 1))
        h.reconciler.signal(["B"], "tick")
        del h.bindings["B"]
        h.finish()
        self.assertEqual((h.applied, h.reconciler.discarded), ([], 2))

    def test_results_attach_to_the_requested_node_after_a_switch(self):
        h = Harness()
        timelines = {}
        h.reconciler.apply = lambda result: timelines.setdefault(result.target.node, result.data)
        selected = "A"
        h.reconciler.signal([selected], "select")
        selected = "B"
        h.reconciler.signal([selected], "select")
        h.finish()
        h.finish()
        self.assertEqual(timelines, {"A": "history of s-A", "B": "history of s-B"})

    def test_a_failed_round_applies_an_explicit_failure_to_each_node(self):
        h = Harness()
        h.fail_next = True
        h.reconciler.signal(["A", "B"], "start")
        h.finish()
        self.assertEqual(sorted(h.applied), [("A", "failed: reader did not start"),
                                             ("B", "failed: reader did not start")])
        self.assertEqual(h.reconciler.inflight, set())


if __name__ == "__main__":
    unittest.main()
