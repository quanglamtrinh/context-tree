"""S2 WP4: navigation inside a native terminal on the pinned runtime (disposable state, no display, TUI under tmux).

With ContextTree's hooks installed and trusted (on the agent's own review screen, after its listing shows exactly
the three hooks), it records the screens and the signals of: `/new` answered "Use current Git worktree", `/new`
answered "Create new Git worktree", and `/resume` of another conversation from the agent's own list. Keystrokes go
only to TUIs this probe started: prompts, these TUI commands, the agent's question where a new conversation should
run, its resume list and its hook review screen. Any other dialog stops the probe. The TUIs run with the shell tool
switched off.
Usage (inside tests/s2/ns-run.sh): nav_probe.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import uuid

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/s2")

from contexttree import codex  # noqa: E402
from contexttree.runtime import SAVED_PROFILE, SIGNALS, STATE, WORKSPACE, AppServer, Runtime  # noqa: E402
from contexttree.signals import SignalStore  # noqa: E402
import hook_probe as hp  # noqa: E402

OUT = STATE / "probe"
results: dict = {}
screens: dict = {}
NEW_DIALOG = "where should the new conversation run"
# This probe may answer that one dialog (handoff Section 8.4); every other unexpected screen still stops it.
hp.UNEXPECTED = tuple(word for word in hp.UNEXPECTED if word != NEW_DIALOG)


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "nav-probe.json").write_text(json.dumps({"results": results, "screens": screens}, indent=1,
                                                   ensure_ascii=False))


def snap(name: str, label: str) -> str:
    text = hp.screen(name)
    screens[label] = [line.rstrip() for line in text.splitlines() if line.strip()]
    return text.lower()


def signals_since(store: SignalStore, seen: set) -> list[dict]:
    rows = []
    for path in store.pending():
        if path.name not in seen:
            seen.add(path.name)
            data = json.loads(path.read_text())
            rows.append({k: data[k] for k in ("kind", "session", "turn", "cwd", "start")})
    return rows


def wait_signal(store, seen, kind, seconds=180) -> dict:
    end = time.monotonic() + seconds
    found = []
    while time.monotonic() < end:
        found += signals_since(store, seen)
        match = next((s for s in found if s["kind"] == kind), None)
        if match:
            return {"match": match, "all": found}
        time.sleep(1)
    raise RuntimeError(f"No {kind} signal.")


def wait_text(name: str, needle: str, seconds: float = 60) -> str:
    return hp.wait_screen(name, lambda s: needle in s, f"'{needle}' did not appear", seconds)


def main() -> int:
    runtime = Runtime()
    runtime.start()
    store = SignalStore(SIGNALS)
    try:
        run(runtime, store)
    except Exception as error:
        emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        hp.tmux("kill-server", check=False)
        runtime.close()
    emit("probe-done")
    return 0


def run(runtime: Runtime, store: SignalStore) -> None:
    env = {"HOME": str(STATE / "ui-home"), "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1"}
    git = ["git", "-C", str(WORKSPACE), "-c", "user.name=ContextTree test", "-c", "user.email=test@invalid"]
    subprocess.run([*git, "add", "expiry.py"], env=env, check=True, timeout=20)
    subprocess.run([*git, "commit", "-q", "-m", "Synthetic first commit"], env=env, check=True, timeout=20)
    results["workspace_commit"] = True
    codex.install_hooks(hp.HOOKS)
    node = str(uuid.uuid4())
    cwd = runtime.prepare(node)
    terminal = str(uuid.uuid4())
    hp.policy_for(store, terminal, node, add=False, bound=None, cwd=cwd)
    seen: set = set()
    hp.launch(runtime, "nav", cwd, terminal)
    if not hp.review_appears("nav", 15):
        raise RuntimeError("The review screen did not appear.")
    if not hp.exactly_ours(hp.listing(runtime)):
        raise RuntimeError("The agent does not list exactly ContextTree's three hooks.")
    hp.tmux("send-keys", "-t", "nav", "Down")
    time.sleep(0.4)
    hp.tmux("send-keys", "-t", "nav", "Enter")
    hp.wait_screen("nav", lambda s: any(h in s for h in hp.PROMPT_READY), "No prompt after trust.")
    hp.type_prompt("nav", "CT_NAV_A Reply with exactly: alpha. No tools.")
    first = wait_signal(store, seen, "turn_stopped")
    session_a = first["match"]["session"]
    results["first"] = first["all"]
    emit("first", session=session_a)

    # /new, "Use current Git worktree" -----------------------------------------------------------------------
    hp.type_prompt("nav", "/new")
    low = snap("nav", "new-dialog")
    if NEW_DIALOG not in low:
        wait_text("nav", NEW_DIALOG, 20)
        low = snap("nav", "new-dialog")
    hp.tmux("send-keys", "-t", "nav", "Enter")
    time.sleep(2)
    snap("nav", "after-new-current")
    hp.wait_screen("nav", lambda s: any(h in s for h in hp.PROMPT_READY), "No prompt after /new.")
    hp.type_prompt("nav", "CT_NAV_NEW Reply with exactly: new. No tools.")
    new = wait_signal(store, seen, "turn_stopped")
    results["new_current"] = new["all"]
    emit("new-current", signals=new["all"])

    # /new, "Create new Git worktree" --------------------------------------------------------------------------
    hp.type_prompt("nav", "/new")
    wait_text("nav", NEW_DIALOG, 20)
    hp.tmux("send-keys", "-t", "nav", "Down")
    time.sleep(0.5)
    snap("nav", "new-dialog-worktree-selected")
    hp.tmux("send-keys", "-t", "nav", "Enter")
    time.sleep(4)
    low = snap("nav", "after-new-worktree")
    bad = [w for w in hp.UNEXPECTED if w in low and w != "where should the new conversation run"]
    if bad:
        raise RuntimeError(f"Unexpected screen after choosing a new worktree: {bad}")
    hp.wait_screen("nav", lambda s: any(h in s for h in hp.PROMPT_READY), "No prompt after the worktree choice.", 120)
    snap("nav", "worktree-prompt")
    hp.type_prompt("nav", "CT_NAV_TREE Reply with exactly: tree. No tools.")
    tree = wait_signal(store, seen, "turn_stopped")
    results["new_worktree"] = tree["all"]
    tree_cwd = next((s["cwd"] for s in tree["all"] if s["cwd"]), None)
    found = subprocess.run(["git", "-C", str(WORKSPACE), "worktree", "list", "--porcelain"], env=env,
                           capture_output=True, text=True, timeout=20).stdout
    results["worktrees"] = [line for line in found.splitlines() if line.startswith("worktree ")]
    emit("new-worktree", cwd=tree_cwd, worktrees=results["worktrees"])

    # /resume of the first conversation from the agent's own list -----------------------------------------------
    hp.type_prompt("nav", "/resume")
    time.sleep(3)
    snap("nav", "resume-list")
    hp.tmux("send-keys", "-t", "nav", "-l", "CT_NAV_A")
    time.sleep(2)
    snap("nav", "resume-filtered")
    hp.tmux("send-keys", "-t", "nav", "Enter")
    time.sleep(4)
    snap("nav", "after-resume")
    hp.wait_screen("nav", lambda s: any(h in s for h in hp.PROMPT_READY), "No prompt after resume.", 60)
    hp.type_prompt("nav", "CT_NAV_BACK Reply with exactly: back. No tools.")
    back = wait_signal(store, seen, "turn_stopped")
    results["resume"] = back["all"]
    results["resumed_the_first_conversation"] = any(s["session"] == session_a for s in back["all"])
    emit("resume", signals=back["all"], same_as_first=results["resumed_the_first_conversation"])
    with AppServer(runtime) as server:
        listed = server.call("thread/list", {"limit": 50, "sourceKinds": codex.SOURCE_KINDS})["data"]
    results["sessions"] = [{"id": t["id"], "cwd": t.get("cwd"), "preview": (t.get("preview") or "")[:40]}
                           for t in listed]
    emit("sessions", sessions=results["sessions"])


if __name__ == "__main__":
    sys.exit(main())
