"""Provider-neutrality check (S1 WP1): domain records and user-facing strings name no provider method, field or status."""
from __future__ import annotations

import ast
import json
import re
import unittest
import uuid
from dataclasses import asdict
from pathlib import Path

from contexttree import codex
from contexttree import guidance
from contexttree.backlog import (
    BacklogItem, Operation, fork_instruction, fresh_instruction, started_instruction, task_instruction,
    task_started_instruction,
)
from contexttree.ledger import Boundary, HistoryRead, Ledger
from contexttree.project import Project, new_id
from contexttree.runtime import ProviderError
from tests.test_ledger import agent, command, conversation, turn, user

PACKAGE = Path(__file__).resolve().parents[1] / "contexttree"
METHOD = re.compile(r"\b(?:thread|turn|item|review)/[A-Za-z]")
TOKENS = ("threadId", "turnId", "lastTurnId", "beforeTurnId", "forkedFromId", "completedAt", "startedAt",
          "durationMs", "userMessage", "agentMessage", "commandExecution", "contextCompaction", "aggregatedOutput",
          "exitCode", "commandActions", "itemsView", "nextCursor", "sortDirection", "rootTurnId", "excludeTurns",
          "includeTurns", "sourceKinds", "rolloutOrdinal", "inProgress", "userShell", "unifiedExecStartup",
          "unifiedExecInteraction", "notLoaded", "declined",
          # S2: the provider's hook vocabulary stays in the integration (codex.py, reporter.py).
          "SessionStart", "UserPromptSubmit", "hookSpecificOutput", "additionalContext", "hook_event_name",
          "trustStatus", "hooks/list", "turn_id", "session_id")
# Modules that hold domain records or user-facing text. codex.py, runtime.py and composer.py talk to the provider;
# reporter.py is the provider's hook command (S2) and maps its events, so it is part of the integration too.
NEUTRAL_MODULES = ("ledger.py", "backlog.py", "identity.py", "reconcile.py", "project.py", "timeline.py",
                   "backlog_view.py", "ui.py", "prompting.py", "suggestions_view.py", "signals.py", "tomledit.py",
                   "discovery.py", "signals_view.py",
                   # S2R: the task guidance, the task reader and its preview.
                   "guidance.py", "tasks.py", "tasks_view.py")
# Product code (S1.5): everything except the runtime layer (runtime.py, codex.py, responses_bridge.py, terminal.py)
# and the drafting-job runner, which talks to the provider but holds no lab specifics either.
PRODUCT_MODULES = NEUTRAL_MODULES + ("composer.py",)


def offending(text: str) -> list[str]:
    found = [token for token in TOKENS if token in text]
    return found + METHOD.findall(text)


def without_native(value):
    if isinstance(value, dict):
        return {k: without_native(v) for k, v in value.items() if k != "native"}
    if isinstance(value, list):
        return [without_native(v) for v in value]
    return value


class NeutralityTest(unittest.TestCase):
    def test_domain_records_contain_no_provider_names(self):
        parent, child = str(uuid.uuid4()), str(uuid.uuid4())
        turns = conversation(2) + [turn([command("ls -a")]),
                                   turn([user("run"), command("x", "unifiedExecStartup", "failed", 101),
                                         command("y", "agent", "declined", None), agent("done")]),
                                   turn([user("still going")], status="inProgress", completed=None)]
        ledger = Ledger()
        ledger.apply(HistoryRead(codex.ref(parent), True, [codex.observe_turn(t) for t in turns]), owner_live=True,
                     now="t")
        ledger.set_lineage(codex.ref(child).key, codex.ref(parent).key, turns[1]["id"], codex.LINEAGE_BASIS)
        ledger.apply(HistoryRead(codex.ref(child), True, [codex.observe_turn(t) for t in turns[:2]]),
                     owner_live=False, now="t")
        project = Project()
        node = project.create("Root")
        project.bind(node, parent)
        boundary = asdict(Boundary(codex.ref(parent).key, turns[1]["id"], 2))
        project.backlog.append(BacklogItem(new_id(), "Saved", "", "from_turn", node.id, codex.ref(parent).key,
                                           boundary))
        project.operations.append(Operation(new_id(), "fork", node.id, codex.ref(parent).key, boundary, new_id(),
                                            "/work/.sessions/x", "Child"))
        serialized = json.dumps([without_native(ledger.to_json()), asdict(node.session), asdict(node.origin),
                                 [asdict(i) for i in project.backlog], [asdict(o) for o in project.operations]])
        self.assertEqual(offending(serialized), [])
        self.assertIn("native", json.dumps(ledger.to_json()), "provider fragments stay in the opaque sub-object")

    def test_signal_records_contain_no_provider_names(self):
        from contexttree.signals import parse
        signal = parse({"signal": 1, "id": new_id(), "kind": "prompt_submitted", "terminal": new_id(),
                        "session": new_id(), "turn": new_id(), "cwd": "/work/.sessions/x", "start": None,
                        "at": 1796100000000, "reporter": "reporter-1",
                        "applied": {"applied": True, "added": "full", "version": "discovery-1", "epoch": 1,
                                    "policy": 2, "reason": None}})
        self.assertEqual(offending(json.dumps(asdict(signal))), [])

    def test_user_facing_strings_contain_no_provider_names(self):
        texts = [fork_instruction("T", "D", "P", 3), started_instruction("T", "", "2026-12-01", "P", 2),
                 fresh_instruction("T", "", "P", 2, ["q"], "a", []), task_instruction("T", "D", "P", 3),
                 task_started_instruction("T", "D", "2026-12-01", "P", 3), guidance.TEXT]
        for message in ("turn not found: 01a2", "no rollout found for thread id x", "session x is archived",
                        "invalid session id: x", "thread not loaded: x", "unexpected thread/fork failure"):
            texts.append(codex.explain(ProviderError("thread/fork", -32600, message))[1])
        for name in NEUTRAL_MODULES:
            path = PACKAGE / name
            if not path.exists():
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    texts.append(node.value)
        problems = [(text[:80], offending(text)) for text in texts if offending(text)]
        self.assertEqual(problems, [])

    def test_product_modules_hold_no_lab_or_model_specifics(self):
        """S1.5 (handoff 2.10): the model, the bridge and lab constants live in the runtime layer only."""
        lab = re.compile(r"qwen|ct-qwen3|llama|gguf|ct_local|127\.0\.0\.1|/runtime/|codex-resources|max_output_tokens",
                         re.IGNORECASE)
        for name in PRODUCT_MODULES:
            with self.subTest(module=name):
                self.assertEqual(lab.findall((PACKAGE / name).read_text(encoding="utf-8")), [])

    def test_capabilities_are_plain_flags(self):
        self.assertEqual(codex.CAPABILITIES, {"turn_listing": True, "historical_fork": True,
                                              "command_items": True, "lifecycle_signals": False})


if __name__ == "__main__":
    unittest.main()
