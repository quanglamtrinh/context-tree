import dataclasses
import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest import mock

from contexttree import runtime as runtime_module
from contexttree.runtime import (
    ARTIFACT_LIMIT, CODEX_RESOURCES, DESCRIPTION, MODEL, SCHEMA, AppServer, Runtime, RuntimeFailure,
    decode_checkpoint, read_workspace_text,
)


class ArtifactScopeTest(unittest.TestCase):
    def test_reads_text_in_its_exact_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "notes").mkdir()
            (root / "notes/result.txt").write_text("Draft only.\n", encoding="utf-8")
            self.assertEqual(read_workspace_text(root, Path("notes/result.txt")), "Draft only.\n")

    def test_rejects_escape_symlinks_nonregular_and_large_files(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            root = parent / "workspace"
            root.mkdir()
            (parent / "outside.txt").write_text("not in the workspace", encoding="utf-8")
            (root / "link.txt").symlink_to(parent / "outside.txt")
            (root / "directory-link").symlink_to(parent)
            (root / "large.txt").write_bytes(b"a" * (ARTIFACT_LIMIT + 1))
            os.mkfifo(root / "pipe")
            for name in ("../outside.txt", str(parent / "outside.txt"), ".git/config", ".",
                         "link.txt", "directory-link/outside.txt", "large.txt", "pipe"):
                with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                    read_workspace_text(root, Path(name))


class CheckpointDecodeTest(unittest.TestCase):
    def test_requires_content_not_just_the_right_keys(self):
        blank = {key: "" for key in SCHEMA["required"]}
        with self.assertRaisesRegex(RuntimeFailure, "substantive summary"):
            decode_checkpoint(json.dumps(blank))
        record = {**blank, "summary": "Research identified a proposed 45-second expiry."}
        self.assertEqual(decode_checkpoint(json.dumps(record)), record)
        with self.assertRaisesRegex(RuntimeFailure, "schema"):
            decode_checkpoint(json.dumps({**record, "extra": "not supported"}))


class NativeCommandTest(unittest.TestCase):
    def test_the_terminal_always_runs_the_local_model_also_on_resume(self):
        runtime = Runtime.__new__(Runtime)
        cwd = "/work/.sessions/0ceb0a9e-d3fe-4c50-acf9-7c99c354d716"
        session = "01a232c3-6ad5-78e3-94cc-4781b53f4f77"
        for thread, expected in ((None, []), (session, ["resume", session])):
            command = runtime.native_command(cwd, thread)
            args = command[command.index("/runtime/codex", command.index("--chdir")) + 1:]
            args = [a for a in args if a not in ("-c", "features.shell_tool=false")]
            self.assertEqual(args[:len(expected)], expected)
            self.assertEqual(args[len(expected):len(expected) + 2], ["--model", MODEL])
            self.assertEqual(MODEL, "ct-qwen3")


class NativeOutputBudgetTest(unittest.TestCase):
    """S2 WP1: the native output budget is part of the runtime description, bounded, and only for native turns."""

    def test_it_is_bounded(self):
        self.assertTrue(1 <= DESCRIPTION.native_output_tokens <= 2048)
        for wrong in (0, 2049):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                dataclasses.replace(DESCRIPTION, native_output_tokens=wrong)

    def test_the_model_server_gets_it_and_drafting_jobs_keep_their_own_budget(self):
        seen = []

        class Captured(Exception):
            pass

        def popen(args, **_):
            seen.append(args)
            raise Captured()

        runtime = Runtime.__new__(Runtime)
        runtime.description = dataclasses.replace(DESCRIPTION, native_output_tokens=777)
        runtime.model = runtime.bridge = runtime.job_bridge = None
        runtime.closed = Event()
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "logs").mkdir()
            with mock.patch.object(runtime_module, "STATE", Path(temp)), \
                    mock.patch.object(runtime_module.subprocess, "Popen", popen), self.assertRaises(Captured):
                runtime.start()
        self.assertEqual(seen[0][seen[0].index("-n") + 1], "777")
        self.assertEqual(DESCRIPTION.job_output_tokens, 1024)


class SignalMountTest(unittest.TestCase):
    """S2 WP3: only a native terminal gets the reporter, its own policy folder and the inbox; every App Server process
    runs with hooks switched off."""

    CWD = "/work/.sessions/0ceb0a9e-d3fe-4c50-acf9-7c99c354d716"
    TERMINAL = "5b0b3d1c-9f0a-4c1e-8f43-2f6f4d0f7a10"

    def test_a_terminal_mounts_exactly_its_own_policy_the_inbox_and_the_reporter(self):
        runtime = Runtime.__new__(Runtime)
        command = runtime.native_command(self.CWD, None, self.TERMINAL)
        binds = [command[i:i + 3] for i in range(len(command)) if command[i] in ("--bind", "--ro-bind")]
        targets = {b[2]: (b[0], b[1]) for b in binds if b[2].startswith("/ct/")}
        self.assertEqual(targets, {
            "/ct/reporter.py": ("--ro-bind", str(runtime_module.REPORTER_SOURCE)),
            "/ct/terminal": ("--ro-bind", str(runtime_module.SIGNALS / "terminals" / self.TERMINAL)),
            "/ct/signals": ("--bind", str(runtime_module.SIGNALS / "inbox"))})
        self.assertTrue(Path(runtime_module.REPORTER_SOURCE).is_file())
        self.assertFalse(any("/ct/" in part for part in runtime.native_command(self.CWD, None)))
        with self.assertRaises(ValueError):
            runtime.native_command(self.CWD, None, "../escape")
        with self.assertRaises(ValueError):
            runtime.sandboxed("/meta", ["app-server"], terminal=self.TERMINAL)

    def test_every_app_server_process_runs_with_hooks_switched_off(self):
        for options in ({}, {"restricted": True}, {"restricted": True, "drafting": True, "private_profile": True},
                        {"private_profile": True}, {"meta_dir": f"/meta/{self.CWD[-36:]}/fresh"}):
            with self.subTest(options=options):
                command = SandboxHelperTest.app_server_command(SandboxHelperTest(), **options)
                at = command.index("/runtime/codex", command.index("--chdir"))
                self.assertEqual(command[at + 1:at + 3], ["-c", "features.hooks=false"])
                self.assertFalse(any("/ct/" in part for part in command))


class HookListingTest(unittest.TestCase):
    """S2 WP3: the provider lists hooks only where they are enabled, so its listing runs in a process that can never
    hold a session: it sends nothing but the listing."""

    def test_the_listing_process_keeps_hooks_on_and_refuses_everything_else(self):
        command = SandboxHelperTest.app_server_command(SandboxHelperTest(), hook_listing=True)
        self.assertNotIn("features.hooks=false", command)
        self.assertFalse(SandboxHelperTest().has_helper(command))
        self.assertFalse(any("/ct/" in part for part in command))
        server = AppServer.__new__(AppServer)
        server.allowed = AppServer.LISTING_METHODS
        for method in ("thread/start", "turn/start", "thread/resume", "thread/fork", "thread/list"):
            with self.subTest(method=method), self.assertRaises(RuntimeFailure):
                server.send(method, {})
        for options in ({"restricted": True}, {"drafting": True, "restricted": True}, {"private_profile": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                AppServer(Runtime.__new__(Runtime), hook_listing=True, **options)


class SandboxHelperTest(unittest.TestCase):
    """S1.5 WP1: the provider's command sandbox can start where native work runs, never in a drafting process."""

    CWD = "/work/.sessions/0ceb0a9e-d3fe-4c50-acf9-7c99c354d716"
    HELPER = ["--ro-bind", CODEX_RESOURCES, CODEX_RESOURCES]

    def has_helper(self, command):
        return any(command[i:i + 3] == self.HELPER for i in range(len(command)))

    def app_server_command(self, **options):
        seen = []

        class Captured(Exception):
            pass

        def popen(args, **_):
            seen.append(args)
            raise Captured()

        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "logs").mkdir()
            with mock.patch.object(runtime_module, "STATE", Path(temp)), \
                    mock.patch.object(runtime_module.subprocess, "Popen", popen), self.assertRaises(Captured):
                AppServer(Runtime.__new__(Runtime), **options)
        return seen[0]

    def test_native_terminals_and_readers_get_the_helper(self):
        runtime = Runtime.__new__(Runtime)
        self.assertTrue(self.has_helper(runtime.native_command(self.CWD, None)))
        self.assertTrue(self.has_helper(self.app_server_command()))

    def test_restricted_and_private_processes_never_get_it(self):
        node = "0ceb0a9e-d3fe-4c50-acf9-7c99c354d716"
        for options in ({"restricted": True}, {"restricted": True, "private_profile": True},
                        {"private_profile": True}, {"meta_dir": f"/meta/{node}/fresh"}):
            with self.subTest(options=options):
                self.assertFalse(self.has_helper(self.app_server_command(**options)))
        runtime = Runtime.__new__(Runtime)
        with self.assertRaises(ValueError):
            runtime.sandboxed("/meta", ["app-server"], private_profile=True, resources=True)
