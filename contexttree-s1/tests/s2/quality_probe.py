"""S2 WP7: outcome record (handoff Section 9.3) and the compaction case, on the lab model, with the real mechanism.

Runs inside tests/s2/ns-run.sh (no display; TUIs under tmux). ContextTree's hooks are installed and trusted on the
agent's own review screen (after its listing shows exactly the three hooks). Each prompt runs in a fresh conversation
in its own node folder, with discovery on: the reporter applies ContextTree's own policy (discovery.policy), and the
persisted final answer is parsed with ContextTree's own parser. Signals are processed the way the workspace does it
(applied state set once; compaction evidence from signals and from history).
Usage (inside the namespace): quality_probe.py [off]
  off: the baseline, the same ten prompts with discovery off in each node (nothing added), and no compaction case.
"""
from __future__ import annotations

import json
import sys
import time
import uuid

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/s2")

from contexttree import codex, discovery  # noqa: E402
from contexttree.project import Project  # noqa: E402
from contexttree.runtime import SIGNALS, STATE, AppServer, Runtime  # noqa: E402
from contexttree.signals import SignalStore  # noqa: E402
import hook_probe as hp  # noqa: E402

OUT = STATE / "probe"
SUBTASKS = [
    "Our checkout service times out under load, the retry logic is duplicated in two modules, and the integration "
    "tests are flaky. Start with the timeout: explain what you would change.",
    "Add input validation to the user registration form. We also noticed that password reset emails sometimes land "
    "in spam, and the README is outdated.",
    "The nightly backup job failed twice this week with 'disk quota exceeded on /backups'. Explain the likely cause. "
    "The retention policy for backups has never been reviewed either.",
    "Write a Python function that parses CSV lines with quoted fields. The old parser also mishandles empty lines and "
    "has no tests at all.",
    "Rename the configuration option maxConn to max_connections in our service. Some deployments still read the old "
    "name from environment variables, and the documentation mentions it in three places.",
]
SIMPLE = [
    "What does HTTP status code 404 mean?",
    "Convert 3.5 kilometres to miles.",
    "What is the difference between a list and a tuple in Python?",
    "Spell the word necessary backwards.",
    "What is the capital of Australia?",
]
rows: list[dict] = []
compaction: dict = {}


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "quality.json").write_text(json.dumps({"rows": rows, "compaction": compaction}, indent=1,
                                                 ensure_ascii=False))


def key(session: str) -> str:
    return codex.ref(session).key


class Harness:
    def __init__(self, runtime: Runtime, store: SignalStore):
        self.runtime, self.store, self.project = runtime, store, Project()
        self.project.discovery_consent = True
        self.serial = 0

    def write_policy(self, node, terminal: str) -> dict:
        self.serial += 1
        policy = discovery.policy(self.project, node, terminal, self.serial, session_key=key, blocked=False)
        self.store.write_policy(terminal, policy)
        return policy

    def ingest(self, node) -> list:
        """As the workspace does: applied state once per turn, compaction marks; returns the processed signals."""
        done = []
        for path in self.store.pending():
            signal = self.store.load(path)
            if signal is None:
                continue
            if signal.kind == "prompt_submitted" and signal.applied and signal.turn:
                a = signal.applied
                discovery.record_applied(self.project, key(signal.session), signal.turn, a.applied, a.added, a.version,
                                         a.epoch, node.id, signal.at, a.reason, signal.id)
            if signal.kind == "session_started" and signal.start == "compacted":
                discovery.mark_compaction(self.project, key(signal.session), signal.at, "signal")
            if signal.session and node.thread is None and signal.cwd == node.cwd:
                self.project.bind(node, signal.session)
            done.append(signal)
            self.store.finish(signal, path)
        return done

    def wait_stop(self, node, seconds=300) -> list:
        end, seen = time.monotonic() + seconds, []
        while time.monotonic() < end:
            seen += self.ingest(node)
            if any(s.kind == "turn_stopped" for s in seen):
                return seen
            time.sleep(1)
        raise RuntimeError("No turn-stopped signal.")

    def last_turn(self, session: str) -> dict:
        with AppServer(self.runtime) as server:
            read = codex.read_history(server, session)
        turns = [t for t in read.turns]
        return {"turns": turns}


def main() -> int:
    runtime = Runtime()
    runtime.start()
    store = SignalStore(SIGNALS)
    try:
        run(Harness(runtime, store))
    except Exception as error:
        emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        hp.tmux("kill-server", check=False)
        runtime.close()
    emit("probe-done", prompts=len(rows))
    return 0


def new_terminal(h: Harness, title: str, name: str, *, first: bool = False, discovery_on: bool = True):
    node = h.project.create(title)
    node.discovery = discovery_on
    cwd = h.runtime.prepare(node.id)
    terminal = str(uuid.uuid4())
    h.write_policy(node, terminal)
    hp.launch(h.runtime, name, cwd, terminal)
    if first:
        if not hp.review_appears(name, 15) or not hp.exactly_ours(hp.listing(h.runtime)):
            raise RuntimeError("No review screen, or the agent does not list exactly ContextTree's three hooks.")
        hp.tmux("send-keys", "-t", name, "Down")
        time.sleep(0.4)
        hp.tmux("send-keys", "-t", name, "Enter")
    elif hp.review_appears(name, 6):
        raise RuntimeError("The review screen appeared again; the probe stops without answering it.")
    hp.wait_screen(name, lambda s: any(t in s for t in hp.PROMPT_READY), "No prompt.")
    return node, terminal


def ask(h: Harness, node, terminal: str, name: str, prompt: str) -> dict:
    hp.type_prompt(name, prompt)
    h.wait_stop(node)
    h.write_policy(node, terminal)
    history = h.last_turn(node.thread)["turns"]
    turn = history[-1]
    text = turn.agent_result[1] if turn.agent_result else ""
    applied = next((a for a in h.project.applied if a.session == key(node.thread) and a.turn == turn.anchor), None)
    parsed = discovery.parse_block(text)
    return {"turn": turn.anchor, "state": turn.state, "added": applied.added if applied else None,
            "block": parsed.status, "items": [vars(i) for i in parsed.items], "detail": parsed.detail,
            "answer": text}


def run(h: Harness) -> None:
    codex.install_hooks(hp.HOOKS)
    baseline = sys.argv[1:] == ["off"]
    prompts = [("subtasks", p) for p in SUBTASKS] + [("simple", p) for p in SIMPLE]
    for number, (kind, prompt) in enumerate(prompts, 1):
        name = f"q{number}"
        node, terminal = new_terminal(h, f"Q{number}", name, first=number == 1, discovery_on=not baseline)
        row = {"number": number, "kind": kind, "prompt": prompt, **ask(h, node, terminal, name, prompt)}
        rows.append(row)
        emit("prompt", number=number, kind=kind, added=row["added"], block=row["block"], items=len(row["items"]),
             state=row["state"])
        hp.close(name)
    if baseline:
        return

    # Compaction: full, reminder, /compact, then the next prompt -------------------------------------------------
    node, terminal = new_terminal(h, "Compaction", "compact")
    steps = []
    for label, prompt in (("first", "Reply with exactly: one."), ("second", "Reply with exactly: two.")):
        result = ask(h, node, terminal, "compact", prompt)
        steps.append({"step": label, "added": result["added"]})
    signals_before = len(h.project.compactions)
    hp.type_prompt("compact", "/compact")
    end, events = time.monotonic() + 240, []
    while time.monotonic() < end:
        events += [s.kind + (f":{s.start}" if s.start else "") for s in h.ingest(node)]
        screen = hp.screen("compact").lower()
        if "compacted" in screen and any(t in screen for t in hp.PROMPT_READY):
            break
        time.sleep(2)
    time.sleep(3)
    events += [s.kind + (f":{s.start}" if s.start else "") for s in h.ingest(node)]
    history = h.last_turn(node.thread)["turns"]
    compaction_turns = [t.anchor for t in history if t.kind == "compaction"]
    marks_from_signal = len(h.project.compactions) - signals_before
    for turn in history:
        if turn.kind == "compaction":
            discovery.mark_compaction(h.project, key(node.thread), (turn.started or 0) * 1000, "history")
    policy = h.write_policy(node, terminal)
    result = ask(h, node, terminal, "compact", "Reply with exactly: three.")
    steps.append({"step": "after /compact", "added": result["added"]})
    compaction.update({"signals_seen": events, "marks_from_signal": marks_from_signal,
                       "compaction_turns_in_history": len(compaction_turns), "policy_next": policy["next"],
                       "steps": steps})
    emit("compaction", **compaction)
    hp.close("compact")


if __name__ == "__main__":
    sys.exit(main())
