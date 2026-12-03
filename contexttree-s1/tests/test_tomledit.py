"""S2 WP2: ContextTree updates only its own entries in the provider configuration and keeps everything else."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from contexttree import runtime as runtime_module
from contexttree import tomledit
from contexttree.runtime import Runtime, RuntimeFailure, config_entries

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TRUSTED = (FIXTURES / "provider-config-after-trust-inv1.toml").read_text(encoding="utf-8")
SWITCHED_OFF = (FIXTURES / "provider-config-final-inv1.toml").read_text(encoding="utf-8")
PYTHON311 = shutil.which("python3.11")


def parse(text: str) -> dict:
    """An independent TOML parser (Python 3.11's tomllib) as a cross-check, when it is installed."""
    result = subprocess.run([PYTHON311, "-c", "import json, sys, tomllib; print(json.dumps(tomllib.loads("
                                              "sys.stdin.read())))"], input=text, capture_output=True, text=True,
                            timeout=20, check=True)
    return json.loads(result.stdout)


def owned_values(port: int) -> dict:
    tree: dict = {}
    for path, value in config_entries(port):
        node = tree
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = value
    return tree


def merge(base: dict, extra: dict) -> dict:
    out = json.loads(json.dumps(base))
    for key, value in extra.items():
        out[key] = merge(out.get(key, {}), value) if isinstance(value, dict) else value
    return out


def trust_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("[hooks.state") or line.startswith("trusted_hash")
            or line.startswith("enabled = false")]


class OwnedUpdateTest(unittest.TestCase):
    def test_a_new_file_holds_exactly_the_owned_entries(self):
        text = tomledit.update("", config_entries(41234))
        self.assertEqual(tomledit.update(text, config_entries(41234)), text, "idempotent")
        if PYTHON311:
            self.assertEqual(parse(text), owned_values(41234))

    def test_trust_records_and_provider_settings_survive_byte_for_byte(self):
        for original in (TRUSTED, SWITCHED_OFF):
            updated = tomledit.update(original, config_entries(50123))
            before, after = original.splitlines(keepends=True), updated.splitlines(keepends=True)
            changed = [(a, b) for a, b in zip(before, after) if a != b]
            self.assertEqual(after[len(before):], ['[projects."/meta"]\n', 'trust_level = "trusted"\n'],
                             "only the missing /meta project entry is added, at the end")
            self.assertEqual(changed, [('base_url = "http://127.0.0.1:38643/v1"\n',
                                        'base_url = "http://127.0.0.1:50123/v1"\n')])
            self.assertEqual(trust_lines(updated), trust_lines(original))
            self.assertIn("[tui]\nscreen_reader_detection_done = true\n", updated)
            if PYTHON311:
                self.assertEqual(parse(updated), merge(parse(original), owned_values(50123)))
            self.assertEqual(tomledit.update(updated, config_entries(50123)), updated, "idempotent")

    def test_owned_entries_are_kept_current_and_others_untouched(self):
        original = ('# kept comment\nmodel = "gpt-6-luna"  # chosen with /model\nmodel_reasoning_effort = "high"\n'
                    'personality = "pragmatic"\n\n[features]\nshell_snapshot = true\nother_feature = true\n'
                    '[projects."/work/.sessions/x"]\ntrust_level = "untrusted"\n'
                    '[notice]\nmulti = """\n[not.a.table]\nmodel = "inside a string"\n"""\nlist = [\n  "a", # c\n  "b",\n]\n')
        updated = tomledit.update(original, config_entries(7))
        self.assertIn('model = "ct-qwen3"\n', updated)
        self.assertIn('model_reasoning_effort = "low"\n', updated)
        self.assertIn("shell_snapshot = false\nother_feature = true\n", updated)
        for kept in ("# kept comment\n", 'personality = "pragmatic"\n', '[projects."/work/.sessions/x"]\n'
                     'trust_level = "untrusted"\n', 'multi = """\n[not.a.table]\nmodel = "inside a string"\n"""\n',
                     'list = [\n  "a", # c\n  "b",\n]\n'):
            self.assertIn(kept, updated)
        self.assertEqual(updated.count('model = "'), 2, "the string content is not mistaken for a key")
        if PYTHON311:
            parsed = parse(updated)
            self.assertEqual(parsed["model"], "ct-qwen3")
            self.assertEqual(parsed["notice"]["multi"], '[not.a.table]\nmodel = "inside a string"\n')
            self.assertEqual(parsed["projects"]["/work/.sessions/x"], {"trust_level": "untrusted"})
            self.assertEqual(parsed["features"], {"shell_snapshot": False, "other_feature": True})

    def test_keys_are_matched_by_their_meaning_not_their_spelling(self):
        original = ("[projects.'/work']\ntrust_level = 'trusted'\n[model_providers]\nct_local.name = \"old\"\n"
                    "ct_local.base_url = \"http://127.0.0.1:1/v1\"\nct_local.wire_api = \"responses\"\n"
                    "ct_local.requires_openai_auth = false\nct_local.request_max_retries = 0\n"
                    "ct_local.stream_max_retries = 0\n")
        updated = tomledit.update(original, config_entries(9))
        self.assertIn('ct_local.name = "ContextTree local model"\n', updated)
        self.assertIn('ct_local.base_url = "http://127.0.0.1:9/v1"\n', updated)
        self.assertNotIn("[model_providers.ct_local]", updated)
        if PYTHON311:
            self.assertEqual(parse(updated)["projects"]["/work"], {"trust_level": "trusted"})
            self.assertEqual(parse(updated)["model_providers"]["ct_local"]["base_url"], "http://127.0.0.1:9/v1")

    def test_what_cannot_be_edited_safely_is_refused(self):
        cases = {
            "duplicate owned key": 'model = "a"\nmodel = "b"\n',
            "owned table defined inline": 'model_providers = { ct_local = { name = "x" } }\n',
            "owned table defined by dotted keys elsewhere": '[model_providers]\nct_local.name = "x"\n',
            "unterminated string": 'personality = "open\n',
            "unbalanced brackets": "list = ]\n",
            "unreadable key": "= 1\n",
            "array of owned tables": '[[projects."/work"]]\nx = 1\n',
            "lone carriage return": 'a = 1\rb = 2\n',
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(tomledit.UnsafeDocument):
                tomledit.update(text, config_entries(1))

    def test_rendering_escapes_strings(self):
        self.assertEqual(tomledit.render_value('a "b" \\ c\n'), '"a \\"b\\" \\\\ c\\n"')
        self.assertEqual(tomledit.render_key("/work"), '"/work"')
        self.assertEqual(tomledit.render_key("ct_local"), "ct_local")


class WriteConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.native, self.private = root / "provider", root / "composer-provider"
        for profile in (self.native, self.private):
            (profile / "codex").mkdir(parents=True)
        self.patches = [mock.patch.object(runtime_module, "SAVED_PROFILE", self.native),
                        mock.patch.object(runtime_module, "COMPOSER_PROFILE", self.private)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.temp.cleanup()

    def test_trust_and_settings_survive_restarts_and_owned_entries_follow_the_port(self):
        config = self.native / "codex" / "config.toml"
        config.write_text(TRUSTED, encoding="utf-8")
        runtime = Runtime.__new__(Runtime)
        for port in (40001, 40002, 40002):
            runtime.write_config(port, port + 1)
            text = config.read_text(encoding="utf-8")
            self.assertEqual(trust_lines(text), trust_lines(TRUSTED))
            self.assertIn(f'base_url = "http://127.0.0.1:{port}/v1"\n', text)
            private = (self.private / "codex" / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(private, Runtime.config_text(port + 1), "the drafting profile is written in full")
            self.assertNotIn("hooks", private)

    def test_a_document_that_cannot_be_edited_is_left_untouched_and_start_is_refused(self):
        config = self.native / "codex" / "config.toml"
        config.write_text('model = "a"\nmodel = "b"\n', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeFailure, "did not change the file"):
            Runtime.__new__(Runtime).write_config(1, 2)
        self.assertEqual(config.read_text(encoding="utf-8"), 'model = "a"\nmodel = "b"\n')

    def test_contexttree_never_writes_a_trust_record(self):
        runtime = Runtime.__new__(Runtime)
        runtime.write_config(40001, 40002)
        for profile in (self.native, self.private):
            self.assertNotIn("hooks.state", (profile / "codex" / "config.toml").read_text(encoding="utf-8"))
        self.assertNotIn("trusted_hash", Runtime.config_text(1))


if __name__ == "__main__":
    unittest.main()
