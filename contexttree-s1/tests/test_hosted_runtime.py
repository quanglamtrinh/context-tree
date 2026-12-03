"""Behavior at the boundary between ContextTree and an authenticated native Codex."""
import dataclasses
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from contexttree import hosted_check, runtime
from contexttree.project import new_id
from contexttree.prompting import parse_output


class HostedRuntimeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name).resolve()
        paths = {
            "STATE": self.state,
            "WORKSPACE": self.state / "workspace",
            "SAVED_PROFILE": self.state / "provider",
            "COMPOSER_PROFILE": self.state / "composer-provider",
            "SIGNALS": self.state / "signals",
        }
        patch = mock.patch.multiple(runtime, **paths)
        patch.start()
        self.addCleanup(patch.stop)

    def make_runtime(self, model=""):
        with mock.patch.dict(os.environ, {"CT_RUNTIME_MODE": "hosted", "CT_HOSTED_MODEL": model}):
            instance = runtime.Runtime()
        self.addCleanup(instance.close)
        return instance

    def test_offline_probes_can_still_override_the_lab_generation_budget(self):
        lab = dataclasses.replace(runtime.DESCRIPTION, native_output_tokens=512)
        with mock.patch.object(runtime.Runtime, "description", lab), \
                mock.patch.dict(os.environ, {"CT_RUNTIME_MODE": "offline"}):
            instance = runtime.Runtime()
            self.addCleanup(instance.close)
            self.assertIs(instance.description, lab)

    def test_hosted_starts_without_model_server_and_preserves_managed_login_and_model(self):
        instance = self.make_runtime("new-model")
        profile = self.state / "provider" / "codex"
        config = profile / "config.toml"
        config.write_text('model = "previous-choice"\n', encoding="utf-8")
        auth = profile / "auth.json"
        auth.write_text('{"test": true}', encoding="utf-8")
        with mock.patch.object(runtime.subprocess, "Popen", side_effect=AssertionError("unexpected process")):
            instance.start()
            original = config.read_bytes()
            instance.start()
        self.assertEqual(original, config.read_bytes())
        self.assertIn(b'model_provider = "openai"', original)
        self.assertIn(b'model = "previous-choice"', original)
        for setting in (b"new-model", b"ct_local", b"base_url", b"model_context_window"):
            self.assertNotIn(setting, original)
        self.assertEqual(auth.read_text(encoding="utf-8"), '{"test": true}')
        self.assertFalse((self.state / "composer-provider").exists())

    def test_native_model_selection_is_scoped_to_new_conversations(self):
        session, node = new_id(), new_id()
        for selection in ("new-model", ""):
            with self.subTest(selection=selection):
                instance = self.make_runtime(selection)
                cwd = instance.prepare(node)
                fresh = instance.native_command(cwd, None)
                resumed = instance.native_command(cwd, session)
                self.assertIn("--sandbox", fresh)
                self.assertEqual(fresh[fresh.index("--sandbox") + 1], "read-only")
                self.assertEqual("--model" in fresh, bool(selection))
                if selection:
                    self.assertEqual(fresh[fresh.index("--model") + 1], selection)
                self.assertEqual(resumed[resumed.index("resume") + 1], session)
                self.assertNotIn("--model", resumed)
                self.assertNotIn("ct-qwen3", fresh + resumed)

    def test_restricted_draft_shares_login_with_terminal_and_read_only_workspace(self):
        instance = self.make_runtime()
        args = instance.sandboxed("/meta", ["app-server"], private_profile=True,
                                  meta_dir=f"/meta/{new_id()}/{new_id()}")
        bindings = {args[i + 2]: (args[i], args[i + 1]) for i in range(len(args) - 2)
                    if args[i] in ("--bind", "--ro-bind")}
        self.assertEqual(bindings["/profile"], ("--bind", str(self.state / "provider")))
        self.assertEqual(bindings["/work"][0], "--ro-bind")
        self.assertNotIn(runtime.CODEX_RESOURCES, bindings)
        self.assertNotIn("/display-auth", bindings)
        self.assertIn("/etc/resolv.conf", bindings)

    def test_hosted_draft_validates_actual_provider_and_tool_policy(self):
        folder, thread_id = "/meta", new_id()
        reply = {"modelProvider": "openai", "model": "provider-selected-model", "approvalPolicy": "never",
                 "sandbox": {"type": "readOnly", "networkAccess": False},
                 "thread": {"id": thread_id, "cwd": folder, "ephemeral": True}}
        self.assertEqual(runtime.check_drafting_session(reply, folder, ephemeral=True, hosted=True), thread_id)
        for field, value in (("modelProvider", "ct_local"), ("model", ""), ("approvalPolicy", "on-request"),
                             ("sandbox", {"type": "readOnly", "networkAccess": True})):
            with self.subTest(field=field), self.assertRaises(runtime.RuntimeFailure):
                runtime.check_drafting_session({**reply, field: value}, folder, ephemeral=True, hosted=True)
        data, issue = parse_output('{"text": "complete"}', 3000, None)
        self.assertIsNone(issue)
        self.assertEqual(data["text"], "complete")
        _, issue = parse_output('{"text":', 3000, None)
        self.assertEqual(issue.result, "truncated")
        self.assertNotIn("None", issue.detail)

    def test_account_check_sends_exactly_one_turn_after_checking_the_provider(self):
        instance = self.make_runtime("selected-model")
        thread_id = new_id()
        with mock.patch.object(hosted_check, "Runtime", return_value=instance), \
                mock.patch.object(hosted_check, "AppServer") as process, mock.patch("builtins.print"):
            server = process.return_value.__enter__.return_value

            def started(method, params):
                self.assertEqual(method, "thread/start")
                self.assertTrue(params["ephemeral"])
                self.assertEqual(params["model"], "selected-model")
                return {"modelProvider": "openai", "model": params["model"], "approvalPolicy": "never",
                        "sandbox": {"type": "readOnly", "networkAccess": False},
                        "thread": {"cwd": params["cwd"], "ephemeral": True, "id": thread_id}}

            server.call.side_effect = started
            server.draft_json.return_value = ({"answer": 42}, {})
            hosted_check.check_model()
            self.assertEqual(server.draft_json.call_count, 1)
            self.assertEqual(server.draft_json.call_args.args[0], thread_id)
