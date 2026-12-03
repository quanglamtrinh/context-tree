import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from contexttree.cli_check import protocol_gaps


class ProtocolCheckTest(unittest.TestCase):
    def test_existing_fork_method_still_needs_a_historical_cutoff(self):
        schema = {
            "oneOf": [{"properties": {"method": {"enum": ["thread/fork"]},
                                      "params": {"$ref": "#/definitions/Fork"}}}],
            "definitions": {"Fork": {"properties": {"cwd": {}, "excludeTurns": {}, "ephemeral": {}}}},
        }
        missing, hooks = protocol_gaps(schema)
        self.assertIn("thread/fork.lastTurnId", missing)
        self.assertNotIn("thread/fork.cwd", missing)
        self.assertFalse(hooks)


@unittest.skipUnless(sys.platform.startswith("linux"), "the launcher targets Linux")
class HostedLoginTest(unittest.TestCase):
    def test_headless_login_uses_only_its_dedicated_profile(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            # Capture the outer sandbox argv at flock without invoking Codex or reading any credentials.
            capture = folder / "flock"
            capture.write_text("#!/usr/bin/python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
            capture.chmod(0o700)
            (folder / "bwrap").symlink_to(shutil.which("true"))
            env = {"HOME": temp, "PATH": f"{temp}:/usr/bin:/bin", "CT_RUNTIME_MODE": "hosted",
                   "CT_HOSTED_STATE_PARENT": str(folder / "state"), "CT_CODEX_BIN": shutil.which("true"),
                   "CT_CODEX_RESOURCES": temp}
            for command, suffix in ((["--login"], ["login", "--device-auth"]),
                                    (["--login", "--with-api-key"], ["login", "--with-api-key"]),
                                    (["--login-status"], ["login", "status"])):
                with self.subTest(command=command):
                    proc = subprocess.run(["bash", str(root / "run.sh"), *command], env=env, capture_output=True,
                                          text=True, check=True)
                    argv = json.loads(proc.stdout)
                    state = folder / "state" / ".hosted-state"
                    self.assertEqual(argv[argv.index("--bind"):][:3], ["--bind", str(state / "provider"), "/profile"])
                    self.assertEqual(argv[argv.index("CODEX_HOME") + 1], "/profile/codex")
                    self.assertEqual(argv[-2:], suffix)
                    self.assertEqual((state / "provider" / "codex").stat().st_mode & 0o777, 0o700)
                    self.assertNotIn("--unshare-net", argv)
                    self.assertNotIn("DISPLAY", argv)
                    self.assertNotIn("/runtime/model.gguf", argv)
                    self.assertIn("SSL_CERT_FILE", argv)
            for override in ({"CT_STATE_NAME": ".lab-state"}, {"CT_RUNTIME_MODE": "offline"}):
                proc = subprocess.run(["bash", str(root / "run.sh"), "--login-status"], env={**env, **override},
                                      capture_output=True, text=True)
                self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
