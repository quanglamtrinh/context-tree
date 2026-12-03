"""Signal-driven reconciliation coordinator (provider-neutral, Qt-free).

Signals only ask for a read; content always comes from the provider history that a round reads.
Requests are coalesced per node, at most one bounded round runs at a time, and a result is applied
only to the node and binding it was requested for. A later slice can add lifecycle hooks as one more
signal source by calling ``signal(nodes, "hook")``; the ledger does not change.
"""
from __future__ import annotations

from typing import Callable

SIGNALS = ("start", "select", "refresh", "tick", "operation", "terminal", "hook")


class Reconciler:
    def __init__(self, build_target: Callable, run_round: Callable, apply: Callable, current: Callable,
                 submit: Callable, failed: Callable) -> None:
        """
        build_target(node, seq) -> target or None   (caller's thread; snapshot of binding and folder)
        run_round(targets) -> list of results         (worker thread; must not touch shared state)
        apply(result) -> None                         (caller's thread)
        current(target) -> bool                       (is the node still bound as when requested?)
        submit(work, callback(value, error)) -> None  (runs work off the caller's thread)
        failed(target, error) -> result               (result to apply when a whole round failed)
        """
        self.build_target, self.run_round, self.apply = build_target, run_round, apply
        self.current, self.submit, self.failed = current, submit, failed
        self.pending: dict[str, str] = {}
        self.inflight: set[str] = set()
        self.running: list | None = None
        self.sequence = 0
        self.latest: dict[str, int] = {}
        self.rounds = 0
        self.discarded = 0
        self.closed = False

    def signal(self, nodes, reason: str) -> None:
        if reason not in SIGNALS:
            raise ValueError(f"Unknown reconciliation signal: {reason}")
        for node in nodes:
            if node:
                self.pending[node] = reason
                self.inflight.add(node)
        self._next()

    def close(self) -> None:
        self.closed = True
        self.pending.clear()

    def _next(self) -> None:
        if self.closed or self.running is not None or not self.pending:
            return
        batch, self.pending = list(self.pending), {}
        targets = []
        for node in batch:
            self.sequence += 1
            target = self.build_target(node, self.sequence)
            if target is None:
                self.inflight.discard(node)
                continue
            self.latest[node] = self.sequence
            targets.append(target)
        if not targets:
            return
        self.running = targets
        self.rounds += 1
        self.submit(lambda: self.run_round(targets), self._finished)

    def _finished(self, results, error) -> None:
        targets, self.running = self.running or [], None
        if self.closed:
            return
        by_node = {result.target.node: result for result in results or []}
        for target in targets:
            result = by_node.get(target.node)
            if result is None:
                result = self.failed(target, error or RuntimeError("The reconciliation round returned no result."))
            if self.latest.get(target.node) != target.seq or not self.current(target):
                self.discarded += 1
            else:
                self.apply(result)
            if target.node not in self.pending:
                self.inflight.discard(target.node)
        self._next()
