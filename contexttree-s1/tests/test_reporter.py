"""S2 WP3: the reporter (recorded inputs of each event; the exact installed command in a /ct layout)."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from contexttree import codex, reporter
from contexttree.signals import parse

FIXTURES = Path(__file__).resolve().parent / "fixtures"
INPUTS = [json.loads(line) for line in (FIXTURES / "hook-inputs-inv1.jsonl").read_text().splitlines()]
EVENT_KIND = {"SessionStart": "session-started", "UserPromptSubmit": "prompt-submitted", "Stop": "turn-stopped"}
PROMPT = next(i for i in INPUTS if i["hook_event_name"] == "UserPromptSubmit")
STOP = next(i for i in INPUTS if i["hook_event_name"] == "Stop")
FORBIDDEN = ("decision", "continue", "stopReason", "systemMessage", "permissionDecision", "updatedInput", "reason",
             "suppressOutput", "updatedPermissions", "interrupt", "updatedMCPToolOutput")
TERMINAL = "4f0c2b7e-3a8d-4c55-9a51-0d6c0e7f9b21"
FULL, REMINDER = "FULL discovery text.", "Reminder line."
BWRAP = shutil.which("bwrap")


def policy(**overrides) -> dict:
    base = {"policy": 1, "terminal": TERMINAL, "serial": 7, "node": str(uuid.uuid4()), "add": True,
            "bound": PROMPT["session_id"], "folder": PROMPT["cwd"], "excluded": [], "next": {},
            "texts": {"full": FULL, "reminder": REMINDER}, "version": "discovery-1", "epoch": 2}
    base.update(overrides)
    return base


class ReporterLogicTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.inbox, self.policy_file = root / "signals", root / "terminal" / "policy.json"
        self.inbox.mkdir()
        self.policy_file.parent.mkdir()
        self.patches = [mock.patch.object(reporter, "INBOX", str(self.inbox)),
                        mock.patch.object(reporter, "POLICY", str(self.policy_file))]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.temp.cleanup()

    def run_event(self, data: dict, kind: str | None = None, raw: bytes | None = None):
        kind = kind or EVENT_KIND[data["hook_event_name"]]
        for path in self.inbox.iterdir():
            path.unlink()
        stdin = io.BytesIO(raw if raw is not None else json.dumps(data).encode())
        output = reporter.run(["reporter.py", kind], stdin)
        files = sorted(self.inbox.iterdir())
        return output, files

    def signals(self) -> list[dict]:
        return [json.loads(p.read_text()) for p in sorted(self.inbox.iterdir())]

    def write_policy(self, **overrides):
        self.policy_file.write_text(json.dumps(policy(**overrides)))

    def test_every_recorded_event_gives_one_neutral_signal_and_output_only_for_a_submitted_prompt(self):
        self.write_policy()
        starts = {"startup": "new", "resume": "resumed", "compact": "compacted", "fork": "forked"}
        for data in INPUTS:
            with self.subTest(event=data["hook_event_name"], source=data.get("source")):
                output, files = self.run_event(data)
                self.assertEqual(len(files), 1)
                text = files[0].read_text()
                signal = parse(json.loads(text))
                self.assertEqual(signal.session, data["session_id"])
                self.assertEqual(signal.terminal, TERMINAL)
                for secret in (data.get("prompt"), data.get("last_assistant_message"), data.get("transcript_path"),
                               data.get("model")):
                    if secret:
                        self.assertNotIn(secret, text)
                self.assertNotIn("prompt", json.loads(text))
                if data["hook_event_name"] == "SessionStart":
                    self.assertEqual((signal.kind, signal.start), ("session_started", starts[data["source"]]))
                    self.assertIsNone(output)
                elif data["hook_event_name"] == "Stop":
                    self.assertEqual((signal.kind, signal.turn), ("turn_stopped", data["turn_id"]))
                    self.assertIsNone(output)
                else:
                    self.assertEqual((signal.kind, signal.turn), ("prompt_submitted", data["turn_id"]))
                    payload = json.loads(output)
                    self.assertEqual(payload, {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                                      "additionalContext": FULL}})
                    self.assertTrue(signal.applied.applied)
                    self.assertEqual((signal.applied.added, signal.applied.version, signal.applied.epoch),
                                     ("full", "discovery-1", 2))

    def test_no_forbidden_output_in_any_case(self):
        cases = [policy(), policy(add=False, reason="off"), policy(bound=str(uuid.uuid4())),
                 policy(next={PROMPT["session_id"]: "reminder"}), None]
        for index, case in enumerate(cases):
            if case is None:
                self.policy_file.unlink(missing_ok=True)
            else:
                self.policy_file.write_text(json.dumps(case))
            for data in INPUTS:
                with self.subTest(case=index, event=data["hook_event_name"]):
                    output, _ = self.run_event(data)
                    if output is None:
                        continue
                    payload = json.loads(output)
                    self.assertEqual(set(payload), {"hookSpecificOutput"})
                    self.assertEqual(set(payload["hookSpecificOutput"]), {"hookEventName", "additionalContext"})
                    self.assertEqual(payload["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
                    self.assertFalse(set(FORBIDDEN) & set(json.dumps(payload).replace('"', " ").split()))

    def test_the_schedule_the_policy_gives_is_applied(self):
        self.write_policy(next={PROMPT["session_id"]: "reminder"})
        output, _ = self.run_event(PROMPT)
        self.assertEqual(json.loads(output)["hookSpecificOutput"]["additionalContext"], REMINDER)
        self.assertEqual(self.signals()[-1]["applied"]["added"], "reminder")

    def test_nothing_is_added_unless_every_condition_holds(self):
        other = str(uuid.uuid4())
        cases = {
            "discovery off": (policy(add=False, reason="off"), "off"),
            "mismatch": (policy(add=False, reason="mismatch"), "mismatch"),
            "another session": (policy(bound=other), "other_session"),
            "unbound node, another folder": (policy(bound=None, folder="/work/.sessions/" + other), "other_session"),
            "unbound node, session bound elsewhere": (policy(bound=None, excluded=[PROMPT["session_id"]]),
                                                       "other_session"),
            "no text": (policy(texts={}), "no_text"),
        }
        for name, (case, reason) in cases.items():
            with self.subTest(name):
                self.policy_file.write_text(json.dumps(case))
                output, _ = self.run_event(PROMPT)
                self.assertIsNone(output)
                applied = self.signals()[-1]["applied"]
                self.assertEqual((applied["applied"], applied["added"], applied["reason"]), (False, "none", reason))

    def test_an_unbound_new_node_gets_the_full_text_for_a_session_in_its_own_folder(self):
        self.write_policy(bound=None)
        output, _ = self.run_event(PROMPT)
        self.assertEqual(json.loads(output)["hookSpecificOutput"]["additionalContext"], FULL)

    def test_an_unknown_terminal_identity_gets_nothing_added(self):
        for content in (None, "not json", json.dumps({"policy": 1, "terminal": "x"}), json.dumps(policy(policy=2))):
            with self.subTest(content=content):
                if content is None:
                    self.policy_file.unlink(missing_ok=True)
                else:
                    self.policy_file.write_text(content)
                output, _ = self.run_event(PROMPT)
                self.assertIsNone(output)
                signal = self.signals()[-1]
                self.assertIsNone(signal["terminal"])
                self.assertEqual(signal["applied"]["reason"], "no_terminal")

    def test_errors_raise_and_never_produce_output(self):
        self.write_policy()
        broken = [(b"not json", "prompt-submitted"), (json.dumps(STOP).encode(), "prompt-submitted"),
                  (json.dumps({**PROMPT, "session_id": "x"}).encode(), "prompt-submitted"),
                  (b"{}", "unknown-kind")]
        for raw, kind in broken:
            with self.subTest(raw=raw[:20], kind=kind), self.assertRaises(Exception):
                reporter.run(["reporter.py", kind], io.BytesIO(raw))
        shutil.rmtree(self.inbox)
        with self.assertRaises(OSError):
            reporter.run(["reporter.py", "prompt-submitted"], io.BytesIO(json.dumps(PROMPT).encode()))


@unittest.skipUnless(BWRAP, "bwrap is not installed")
class InstalledCommandTest(unittest.TestCase):
    """The exact command written into the hook file, run by a shell in a namespace with ContextTree's /ct layout."""

    def namespace(self, temp: Path, *, script: Path | None, inbox: bool = True, policy_text: str | None = None):
        terminal = temp / "terminal"
        terminal.mkdir(exist_ok=True)
        if policy_text is not None:
            (terminal / "policy.json").write_text(policy_text)
        (temp / "inbox").mkdir(exist_ok=True)
        binds = ["--ro-bind", str(terminal), "/ct/terminal"]
        if script is not None:
            binds += ["--ro-bind", str(script), "/ct/reporter.py"]
        if inbox:
            binds += ["--bind", str(temp / "inbox"), "/ct/signals"]
        return [BWRAP, "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib64", "/lib64",
                "--symlink", "usr/lib", "/lib", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", *binds]

    def run_hook(self, prefix: list[str], kind: str, data: bytes) -> subprocess.CompletedProcess:
        return subprocess.run([*prefix, "/usr/bin/sh", "-c", codex.hook_command(kind)], input=data,
                              capture_output=True, timeout=30)

    def test_success_failure_and_a_missing_reporter_all_exit_zero(self):
        source = Path(reporter.__file__)
        with tempfile.TemporaryDirectory() as name:
            temp = Path(name)
            prefix = self.namespace(temp, script=source, policy_text=json.dumps(policy()))
            done = self.run_hook(prefix, "prompt-submitted", json.dumps(PROMPT).encode())
            self.assertEqual(done.returncode, 0)
            self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"], FULL)
            self.assertEqual(len([p for p in (temp / "inbox").iterdir() if not p.name.startswith(".")]), 1)
            for data, kind in ((b"garbage", "prompt-submitted"), (json.dumps(STOP).encode(), "turn-stopped")):
                done = self.run_hook(prefix, kind, data)
                self.assertEqual((done.returncode, done.stdout), (0, b""))
            failing = temp / "failing.py"
            failing.write_text("import sys\nsys.stderr.write('reason')\nsys.exit(2)\n")
            for script in (failing, None):
                with self.subTest(script=script):
                    done = self.run_hook(self.namespace(temp, script=script), "prompt-submitted",
                                         json.dumps(PROMPT).encode())
                    self.assertEqual((done.returncode, done.stdout), (0, b""), "|| true removes the blocking code")
            without_inbox = self.namespace(temp, script=source, inbox=False, policy_text=json.dumps(policy()))
            done = self.run_hook(without_inbox, "prompt-submitted", json.dumps(PROMPT).encode())
            self.assertEqual((done.returncode, done.stdout), (0, b""), "no record, so nothing is added")

    def test_the_reporter_writes_only_into_the_inbox(self):
        with tempfile.TemporaryDirectory() as name:
            temp = Path(name)
            prefix = self.namespace(temp, script=Path(reporter.__file__), policy_text=json.dumps(policy()))
            before = {p for p in temp.rglob("*")}
            for data in INPUTS:
                self.run_hook(prefix, EVENT_KIND[data["hook_event_name"]], json.dumps(data).encode())
            created = {p for p in temp.rglob("*")} - before
            self.assertTrue(created)
            self.assertTrue(all(p.parent == temp / "inbox" and not p.name.startswith(".") for p in created))
            self.assertTrue(all(oct(p.stat().st_mode & 0o777) == "0o600" for p in created))


class ReporterSourceTest(unittest.TestCase):
    def test_it_needs_nothing_but_the_standard_library_and_touches_no_network(self):
        text = Path(reporter.__file__).read_text(encoding="utf-8")
        imports = {line.split()[1] for line in text.splitlines() if line.startswith("import ")}
        self.assertEqual(imports, {"json", "os", "re", "sys", "time", "uuid"})
        self.assertNotIn("from ", "\n".join(l for l in text.splitlines() if l.startswith("from ")) or "")
        for word in ("socket", "urllib", "http", "subprocess", "environ"):
            self.assertNotIn(word, text)

    def test_hook_commands_are_exactly_three_and_carry_the_exit_guard(self):
        self.assertEqual(len(codex.HOOK_COMMANDS), 3)
        self.assertTrue(all(c.endswith(" || true") and c.startswith("/usr/bin/python3 -I -S -B /ct/reporter.py ")
                            for c in codex.HOOK_COMMANDS))
        self.assertTrue(os.access(reporter.__file__, os.R_OK))


if __name__ == "__main__":
    unittest.main()
