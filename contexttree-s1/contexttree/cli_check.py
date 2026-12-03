"""Check the App Server protocol exported by a candidate Linux Codex executable."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


# Some older CLIs accept unknown JSON fields and silently fork the entire conversation.
# Check the actual request shapes, especially the historical cutoff and history pagination.
REQUIRED = {
    "thread/list": ("cwd", "includedThreadIds", "sourceKinds", "archived"),
    "thread/read": ("includeTurns",),
    "thread/turns/list": ("itemsView", "cursor", "sortDirection"),
    "thread/items/list": ("threadId", "turnId", "cursor"),
    "thread/start": ("ephemeral", "approvalPolicy", "sandbox"),
    "thread/fork": ("lastTurnId", "ephemeral", "excludeTurns", "cwd"),
    "thread/resume": ("excludeTurns",),
    "thread/archive": (), "thread/unarchive": (), "thread/unsubscribe": (),
    "turn/start": ("outputSchema",), "turn/interrupt": (),
}


def protocol_gaps(schema: dict) -> tuple[list[str], bool]:
    requests = {}
    for variant in schema["oneOf"]:
        properties = variant["properties"]
        method = properties["method"]
        names = method.get("enum") or [method.get("const")]
        params = properties.get("params", {})
        if "$ref" in params:
            target = schema
            for part in params["$ref"].removeprefix("#/").split("/"):
                target = target[part]
            params = target
        for name in names:
            requests[name] = params.get("properties", {})

    missing = []
    for method, fields in REQUIRED.items():
        if method not in requests:
            missing.append(method)
        else:
            missing.extend(f"{method}.{field}" for field in fields if field not in requests[method])
    return missing, "cwds" in requests.get("hooks/list", {})


def main(binary: str) -> int:
    try:
        with tempfile.TemporaryDirectory(prefix="contexttree-cli-") as work:
            home = Path(work)
            profile = home / "codex"
            profile.mkdir(mode=0o700)
            env = {"HOME": work, "CODEX_HOME": str(profile), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
            version = subprocess.check_output([binary, "--version"], cwd=work, env=env, text=True,
                                              stderr=subprocess.PIPE, timeout=10).strip()
            print(f"Checking {version} App Server protocol.", flush=True)
            tui = subprocess.run([binary, "--no-daemon", "--no-alt-screen", "--help"], cwd=work, env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            schema_dir = home / "schema"
            subprocess.run([binary, "app-server", "generate-json-schema", "--out", str(schema_dir)],
                           cwd=work, env=env, check=True, capture_output=True, timeout=45)
            schema = json.loads((schema_dir / "ClientRequest.json").read_text(encoding="utf-8"))
            missing, hooks = protocol_gaps(schema)
            if tui.returncode:
                missing.append("native terminal (--no-daemon --no-alt-screen)")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Could not inspect the Codex App Server schema: {error}", file=sys.stderr)
        return 2
    if missing:
        print("Incompatible Codex CLI. Missing App Server capabilities: " + ", ".join(missing)
              + ". Set CT_CODEX_BIN to a compatible Linux binary (lab baseline: 0.172.0).", file=sys.stderr)
        return 2
    print("Required history, fork, resume and drafting capabilities are available.")
    if not hooks:
        print("Optional lifecycle signals are unavailable in this CLI (hooks/list).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
