"""S2 WP3: ContextTree's own hook entries and the status derived from the provider's listing."""
from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from contexttree import codex

PACKAGE = Path(__file__).resolve().parents[1] / "contexttree"
USER_HOOK = {"type": "command", "command": "/usr/bin/true user-own", "timeout": 5}


def listing(status: str = "untrusted", enabled: bool = True, *, extra: list | None = None,
            commands=codex.HOOK_COMMANDS) -> list[dict]:
    rows = [{"key": f"{codex.HOOK_SOURCE}:{event}:0:0", "command": command, "sourcePath": codex.HOOK_SOURCE,
             "trustStatus": status, "enabled": enabled} for (event, _), command in zip(codex.HOOK_EVENTS, commands)]
    return rows + (extra or [])


class HookFileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "hooks.json"

    def tearDown(self):
        self.temp.cleanup()

    def own(self) -> list[tuple[str, str]]:
        data = json.loads(self.path.read_text())
        return [(event, h["command"]) for event, groups in data["hooks"].items() for g in groups for h in g["hooks"]
                if h["command"].startswith(codex.OWN_PREFIX)]

    def test_install_adds_exactly_the_three_entries_and_is_idempotent(self):
        self.assertTrue(codex.install_hooks(self.path))
        first = self.path.read_bytes()
        self.assertEqual(sorted(self.own()), sorted(zip([e for e, _ in codex.HOOK_EVENTS], codex.HOOK_COMMANDS)))
        self.assertEqual(oct(self.path.stat().st_mode & 0o777), "0o600")
        self.assertFalse(codex.install_hooks(self.path))
        self.assertEqual(self.path.read_bytes(), first)
        self.assertEqual(codex.installed_hooks(self.path), "current")
        for group in [g for groups in json.loads(first)["hooks"].values() for g in groups]:
            self.assertEqual(set(group["hooks"][0]), {"type", "command", "timeout"})
            self.assertEqual(group["hooks"][0]["timeout"], codex.HOOK_TIMEOUT)

    def test_other_hooks_and_settings_are_untouched_and_keep_their_positions(self):
        original = {"description": "user file", "hooks": {
            "SessionStart": [{"matcher": "startup", "hooks": [USER_HOOK]}],
            "PreToolUse": [{"matcher": "Bash", "hooks": [USER_HOOK]}]}}
        self.path.write_text(json.dumps(original))
        codex.install_hooks(self.path)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["description"], "user file")
        self.assertEqual(data["hooks"]["PreToolUse"], original["hooks"]["PreToolUse"])
        self.assertEqual(data["hooks"]["SessionStart"][0], original["hooks"]["SessionStart"][0], "position 0 kept")
        self.assertTrue(codex.remove_hooks(self.path))
        self.assertEqual(json.loads(self.path.read_text()), original)
        self.assertFalse(codex.remove_hooks(self.path), "idempotent")
        self.assertEqual(codex.installed_hooks(self.path), "none")

    def test_remove_deletes_only_own_handlers_even_inside_a_shared_group(self):
        own = {"type": "command", "command": codex.hook_command("turn-stopped"), "timeout": 3}
        self.path.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [USER_HOOK, own]}]}}))
        codex.remove_hooks(self.path)
        self.assertEqual(json.loads(self.path.read_text()), {"hooks": {"Stop": [{"hooks": [USER_HOOK]}]}})

    def test_an_earlier_version_of_own_entries_is_replaced_not_duplicated(self):
        old = {"type": "command", "command": codex.OWN_PREFIX + "prompt-submitted", "timeout": 10}
        self.path.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [old]}]}}))
        self.assertEqual(codex.installed_hooks(self.path), "other")
        codex.install_hooks(self.path)
        self.assertEqual(len(self.own()), 3)
        self.assertEqual(codex.installed_hooks(self.path), "current")

    def test_a_file_in_another_form_is_refused_and_left_untouched(self):
        for text in ("not json", json.dumps({"hooks": []}), json.dumps({"hooks": {"Stop": [{"hooks": "x"}]}})):
            with self.subTest(text=text):
                self.path.write_text(text)
                for change in (codex.install_hooks, codex.remove_hooks):
                    with self.assertRaises(ValueError):
                        change(self.path)
                self.assertEqual(self.path.read_text(), text)


class StatusTest(unittest.TestCase):
    def test_each_status_is_derived_from_the_provider_listing(self):
        self.assertEqual(codex.signal_state(None, "none"), "not_installed")
        self.assertEqual(codex.signal_state(listing(), "none"), "not_installed")
        self.assertEqual(codex.signal_state(listing(), "current"), "waiting")
        self.assertEqual(codex.signal_state(listing("trusted"), "current"), "active")
        self.assertEqual(codex.signal_state(listing("modified"), "current"), "changed")
        self.assertEqual(codex.signal_state(listing("trusted", enabled=False), "current"), "switched_off")
        self.assertEqual(codex.signal_state(listing("trusted"), "other"), "changed")
        self.assertEqual(codex.signal_state(None, "current"), "unknown")
        self.assertEqual(codex.signal_state(listing("trusted")[:2], "current"), "unknown")
        mixed = listing("trusted")
        mixed[1]["trustStatus"] = "untrusted"
        self.assertEqual(codex.signal_state(mixed, "current"), "waiting")
        foreign = [{**row, "sourcePath": "/elsewhere/hooks.json"} for row in listing("trusted")]
        self.assertEqual(codex.signal_state(foreign, "current"), "unknown")

    def test_other_hooks_do_not_change_the_status(self):
        others = [{"command": "/usr/bin/true", "sourcePath": codex.HOOK_SOURCE, "trustStatus": "untrusted",
                   "enabled": True}]
        self.assertEqual(codex.signal_state(listing("trusted", extra=others), "current"), "active")

    def test_the_capability_reflects_the_real_status(self):
        self.assertFalse(codex.capabilities(False)["lifecycle_signals"])
        self.assertTrue(codex.capabilities(True)["lifecycle_signals"])
        self.assertFalse(codex.CAPABILITIES["lifecycle_signals"])


class ReporterReleaseTest(unittest.TestCase):
    """S2R WP10: the reporter's content is tied to its version and to the hook command it runs under."""

    def test_the_reporter_file_matches_its_release(self):
        import hashlib
        from contexttree import reporter
        digest = hashlib.sha256(Path(reporter.__file__).read_bytes()).hexdigest()
        self.assertEqual(reporter.VERSION, codex.REPORTER_VERSION)
        released, prefix = codex.REPORTER_RELEASES[codex.REPORTER_VERSION]
        self.assertEqual(digest, released, (
            "reporter.py changed. Decide which kind of change it is and record it in codex.REPORTER_RELEASES: "
            "a change of capability (what it reads, where it writes, what it prints, which events it handles) needs "
            "a new hook command, so that the agent asks for review again before it runs; any other change keeps the "
            "command and gets a new reporter version. A change of the task guidance text is not a reporter change."))
        self.assertEqual(prefix, codex.OWN_PREFIX, "the current release runs under the current hook command")
        self.assertTrue(all(command.startswith(prefix) for command in codex.HOOK_COMMANDS))

    def test_a_new_capability_means_a_new_command(self):
        commands = [prefix for _, prefix in codex.REPORTER_RELEASES.values()]
        digests = [digest for digest, _ in codex.REPORTER_RELEASES.values()]
        self.assertEqual(len(digests), len(set(digests)), "one release per reporter content")
        self.assertIn(codex.OWN_PREFIX, commands)


class NoTrustShortcutTest(unittest.TestCase):
    """No product code path sends keys to a review screen, writes a trust record or passes a bypass flag."""

    def test_product_code_has_no_trust_shortcut(self):
        forbidden = ("trusted_hash", "hooks.state", "send-keys", "xdotool", "send_keys", "dangerously", "bypass",
                     "--trust", "trust_all", "hooks/trust", "config/write", "config/batchWrite")
        for path in sorted(PACKAGE.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    with self.subTest(module=path.name, text=node.value[:60]):
                        self.assertFalse([word for word in forbidden if word in node.value])


if __name__ == "__main__":
    unittest.main()
