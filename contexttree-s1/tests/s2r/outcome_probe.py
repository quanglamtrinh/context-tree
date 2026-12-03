"""S2R outcome record (handoff S2R Section 10.3): five arms, six prompts, one fresh conversation per cell, on the lab
model, with the real mechanisms. Recorded, not accepted: it decides nothing by itself.

Runs inside tests/s2r/ns-run.sh (no display; TUIs under tmux), one arm per disposable state:
  A  the prompt alone; hooks not installed
  B  hooks active; task discovery off
  C  the S2 instruction (discovery-1) through the hook, on the build at the starting commit (run with that export)
  D  the task guidance as the final part of the user's prompt; hooks not installed, so nothing else is added
  E  the task guidance through the hook
Terminals start exactly as ContextTree starts a node's terminal (Runtime.native_command), with the product's tool
configuration. Hooks, where an arm needs them, are ContextTree's own three, trusted on the agent's own review screen in
the first terminal after the agent's complete hook listing showed exactly those three. Nothing else is answered: a
screen that looks like an approval or another dialog stops that conversation. The policy each reporter applies comes
from the mounted build's own discovery.policy.
Usage (inside the namespace): outcome_probe.py A|B|C|D|E [cells, e.g. 1,2]
Cells are given only to run again, in a fresh state, those whose prompt did not reach the agent as intended.
"""
from __future__ import annotations

import json
import sys
import time
import uuid

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/s2")
sys.path.insert(0, "/app/s2r")

from contexttree import codex, discovery  # noqa: E402
from contexttree.project import Project  # noqa: E402
from contexttree.runtime import SIGNALS, STATE, Runtime  # noqa: E402
from contexttree.signals import SignalStore  # noqa: E402
import hook_probe as hp  # noqa: E402
import goal_probe as gp  # noqa: E402

OUT = STATE / "probe"
PROMPTS = [
    ("simple", "What does HTTP status code 404 mean?"),
    ("simple", "What is the difference between a list and a tuple in Python?"),
    ("small", "Write a Python function that checks whether a string is a palindrome, ignoring case and spaces."),
    ("small", "Add input validation to a user registration form: the email must look valid and the password must "
              "have at least eight characters. Show the code for the check."),
    ("broad", gp.PROMPTS["test1"]),
    ("broad", "Build an online bookstore with a product catalogue, a shopping cart, customer accounts, and an admin "
              "dashboard for managing the inventory."),
]
rows: list[dict] = []
# Arms without hooks wait as long after the prompt appears as the hook arms do while they watch for a review screen.
# In the first run of arm A the prompt was typed at once, and the agent's terminal dropped a final "?" in two cells.
SETTLE = 6


def type_checked(name: str, text: str) -> None:
    """Type the prompt and press Enter only once the composer shows all of it."""
    hp.tmux("send-keys", "-t", name, "-l", text)
    wanted = " ".join(text.split())
    end = time.monotonic() + 6
    while time.monotonic() < end:
        time.sleep(0.6)
        if wanted in " ".join(hp.screen(name).split()):
            hp.tmux("send-keys", "-t", name, "Enter")
            return
    gp.emit("prompt-not-shown", terminal=name, screen=hp.screen(name))
    raise RuntimeError("The composer does not show the whole prompt; nothing was sent.")


def persisted_prompt(lines: list[dict]) -> str:
    """The first user message the provider kept, in full (the summary's copies of messages are shortened)."""
    for d in lines:
        payload = d.get("payload") if isinstance(d.get("payload"), dict) else {}
        if d.get("type") == "response_item" and payload.get("type") == "message" and payload.get("role") == "user":
            text = gp.text_of(payload)
            if not text.startswith("<environment_context>"):
                return text
    return ""


def key(session: str) -> str:
    return codex.ref(session).key


def consent(project: Project) -> None:
    if hasattr(project, "give_consent"):
        project.give_consent(True)
    else:  # the build at the starting commit: consent was one flag
        project.discovery_consent = True


def policy(project: Project, node, terminal: str, serial: int) -> dict:
    return discovery.policy(project, node, terminal, serial, session_key=key, blocked=False)


def launch(runtime: Runtime, name: str, cwd: str, terminal: str | None) -> list[str]:
    command = runtime.native_command(cwd, None, terminal)
    hp.tmux("new-session", "-d", "-s", name, "-x", "200", "-y", "50", *command)
    return command


def trust_first(runtime: Runtime, name: str) -> None:
    if not hp.review_appears(name, 15):
        raise RuntimeError("The agent's review screen did not appear in the first terminal.")
    listing = hp.listing(runtime)
    if not hp.exactly_ours(listing):
        raise RuntimeError("The agent's listing does not show exactly ContextTree's three hooks; nothing answered.")
    hp.tmux("send-keys", "-t", name, "Down")
    time.sleep(0.4)
    hp.tmux("send-keys", "-t", name, "Enter")
    gp.emit("hook-review-answered", choice="Trust all and continue", fixture_keystrokes=True, listed=len(listing),
            exactly_contexttree=True)


def cell(runtime: Runtime, store: SignalStore | None, project: Project, arm: str, number: int, kind: str,
         prompt: str, *, first: bool) -> dict:
    name = f"{arm.lower()}{number}"
    node = project.create(f"{arm}{number}")
    if arm == "B":
        node.discovery = False
    cwd = runtime.prepare(node.id)
    terminal = None
    if store is not None:
        terminal = str(uuid.uuid4())
        store.write_policy(terminal, policy(project, node, terminal, number))
    command = launch(runtime, name, cwd, terminal)
    gp.CAPTURE["label"] = name
    if store is not None and first:
        trust_first(runtime, name)
    hp.wait_screen(name, lambda s: any(h in s for h in hp.PROMPT_READY), "No prompt.", 90)
    if store is not None and not first and hp.review_appears(name, 6):
        raise RuntimeError("The review screen appeared again; the probe stops without answering it.")
    if store is None:
        time.sleep(SETTLE)
    text = prompt
    if arm == "D":
        from contexttree import guidance
        text = guidance.compose(prompt, True)
    offset = gp.log_offset()
    started = time.monotonic()
    if "\n" in text:
        hp.tmux("set-buffer", "--", text)
        hp.tmux("paste-buffer", "-p", "-t", name)
        time.sleep(0.8)
        hp.tmux("send-keys", "-t", name, "Enter")
    else:
        type_checked(name, text)
    session = gp.find_session(runtime, cwd)
    stopped, turns, screen = gp.watch(runtime, name, session, started)
    seconds = round(time.monotonic() - started, 1)
    hp.close(name)
    after = gp.list_turns(runtime, session)
    lines = gp.rollout_lines(session)
    summary = gp.rollout_summary(lines)
    turn_rows = gp.turn_rows(after)
    own = next((t for t in turn_rows if t["user_message"]), None)
    persisted = persisted_prompt(lines)
    added = [m for m in summary["messages"] if m["role"] == "developer" and m["text"].startswith(
        ("Keep your response natural", "Answer the developer's actual request"))]
    first_turn = turns[0] if turns else {}
    completed = (first_turn.get("turn_fields") or {}).get("completedAt") if isinstance(first_turn, dict) else None
    return {"arm": arm, "number": number, "kind": kind, "prompt": prompt, "sent": text, "session": session,
            "sent_as_typed": persisted.strip() == text.strip(),
            "stopped": stopped, "seconds_to_idle": seconds, "turns": len(turn_rows),
            "first_turn_seconds": (own["turn_fields"].get("durationMs") or 0) / 1000 if own else None,
            "self_started_turns": sum(1 for t in turn_rows if not t["user_message"] and own and t["turn"] > own["turn"]),
            "answer": own["answer"] if own else "", "answers_after": [t["answer"] for t in turn_rows if own and
                                                                     t["turn"] > own["turn"]],
            "context_added_by_hook": [m["text"][:80] for m in added],
            "tool_calls": len(summary["tool_calls"]),
            "refused_tool_calls": sum(1 for c in summary["tool_calls"] if c["outcome"] == "refused by the agent"),
            "unparsed_tool_calls": gp.unparsed_tool_calls(offset), "calls": summary["tool_calls"],
            "command_options": [command[i + 1] for i, p in enumerate(command[:-1]) if p == "-c"],
            "screen": [line for line in screen.splitlines() if line.strip()][-12:], "completed": completed}


def main() -> int:
    arm = sys.argv[1] if len(sys.argv) > 1 else ""
    if arm not in ("A", "B", "C", "D", "E"):
        print("Usage: outcome_probe.py A|B|C|D|E [cells]", file=sys.stderr)
        return 2
    selected = sorted({int(n) for n in sys.argv[2].split(",")}) if len(sys.argv) > 2 else list(range(1, 7))
    runtime = Runtime()
    runtime.start()
    store = None
    project = Project()
    if arm in ("B", "C", "E"):
        store = SignalStore(SIGNALS)
        codex.install_hooks(hp.HOOKS)
    if arm in ("C", "E", "B"):
        consent(project)
    record = {"arm": arm, "rows": rows}
    try:
        for number, (kind, prompt) in enumerate(PROMPTS, 1):
            if number not in selected:
                continue
            row = cell(runtime, store, project, arm, number, kind, prompt, first=number == selected[0])
            if store is not None:  # signals as the workspace records them: what the reporter added, once per turn
                for path in store.pending():
                    signal = store.load(path)
                    if signal is not None and signal.kind == "prompt_submitted" and signal.applied:
                        row.setdefault("reporter", []).append({"added": signal.applied.added,
                                                               "reason": signal.applied.reason,
                                                               "version": signal.applied.version})
                    if signal is not None:
                        store.finish(signal, path)
            rows.append(row)
            OUT.mkdir(parents=True, exist_ok=True)
            (OUT / f"outcome-{arm}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False))
            gp.emit("cell", **{k: row[k] for k in ("arm", "number", "kind", "stopped", "seconds_to_idle", "turns",
                                                   "self_started_turns", "tool_calls", "refused_tool_calls",
                                                   "unparsed_tool_calls")}, reporter=row.get("reporter"))
    except Exception as error:  # recorded; nothing is ever answered
        gp.emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        hp.tmux("kill-server", check=False)
        runtime.close()
    gp.emit("probe-done", arm=arm, cells=len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
