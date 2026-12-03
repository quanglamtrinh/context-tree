"""S2 WP7: which sample prompt makes the lab model end its answer with a valid block (for the walkthrough, step 4).

Runs inside tests/s2/ns-run.sh, like quality_probe.py: hooks installed and trusted on the agent's own review screen
after its listing shows exactly ContextTree's three hooks; discovery on through ContextTree's own policy; each
attempt in a fresh conversation in its own node folder; the persisted final answer parsed by ContextTree's parser.
Multi-line prompts are pasted (bracketed paste), as a person would paste them.
Usage (inside the namespace): copy_probe.py [form,form,...] [attempts per form]
"""
from __future__ import annotations

import json
import sys
import time

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/s2")

from contexttree import codex  # noqa: E402
from contexttree.discovery import CLOSE, OPEN  # noqa: E402
from contexttree.runtime import SIGNALS, STATE, Runtime  # noqa: E402
from contexttree.signals import SignalStore  # noqa: E402
import hook_probe as hp  # noqa: E402
import quality_probe as qp  # noqa: E402

OUT = STATE / "probe"
BLOCK = (f"{OPEN}\n- title: Check the log format\n  description: Use one log format in all modules\n"
         f"- title: Flaky timeout test\n  description: Make the timeout test deterministic\n{CLOSE}")
FORMS = {
    "copy-with-answer": f"Reply with exactly the following text and nothing else:\n\nDone.\n\n{BLOCK}",
    "copy-block-only": f"Reply with exactly the following text and nothing else:\n\n{BLOCK}",
    "copy-verbatim-fenced": f"Repeat the text between the two lines of dashes exactly, line by line, without the "
                            f"dashes:\n-----\nDone.\n{BLOCK}\n-----",
    "ask-for-block": "What is 2 + 2? Answer in one line. Then end your answer with the suggested-tasks block, "
                     "listing exactly these two tasks: \"Check the log format\" (use one log format in all "
                     "modules) and \"Flaky timeout test\" (make the timeout test deterministic).",
    "ask-for-block-lines": "Say: Done. Then, on the following lines, write a [suggested-tasks] block with two items, "
                           "\"Check the log format\" and \"Flaky timeout test\", each with a title line and an "
                           "indented description line, and close it with [/suggested-tasks].",
    "ask-one-task": "What is 2 + 2? Answer in one line. Then end your answer with the suggested-tasks block, "
                    "listing exactly one task: \"Check the log format\" (use one log format in all modules).",
    "ask-two-close": "What is 2 + 2? Answer in one line. Then end your answer with the suggested-tasks block, "
                     "listing exactly these two tasks: \"Check the log format\" (use one log format in all "
                     "modules) and \"Flaky timeout test\" (make the timeout test deterministic). Write "
                     f"{CLOSE} once, as the very last line, after both tasks.",
    "ask-one-close": "What is 2 + 2? Answer in one line. Then end your answer with the suggested-tasks block, "
                     "listing exactly one task: \"Check the log format\" (use one log format in all modules). "
                     f"Write {CLOSE} as the very last line.",
}
ATTEMPTS = 2
rows: list[dict] = []


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "copy.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))


def paste(name: str, text: str) -> None:
    hp.tmux("set-buffer", "-b", "ct-copy", text)
    hp.tmux("paste-buffer", "-p", "-d", "-b", "ct-copy", "-t", name)
    time.sleep(1.0)
    hp.tmux("send-keys", "-t", name, "Enter")


def main() -> int:
    runtime = Runtime()
    runtime.start()
    store = SignalStore(SIGNALS)
    h = qp.Harness(runtime, store)
    try:
        codex.install_hooks(hp.HOOKS)
        number = 0
        chosen = sys.argv[1].split(",") if len(sys.argv) > 1 else list(FORMS)
        attempts = int(sys.argv[2]) if len(sys.argv) > 2 else ATTEMPTS
        for form, prompt in ((f, FORMS[f]) for f in chosen):
            for attempt in range(1, attempts + 1):
                number += 1
                name = f"c{number}"
                node, terminal = qp.new_terminal(h, f"C{number}", name, first=number == 1)
                original = hp.type_prompt
                hp.type_prompt = paste
                try:
                    row = qp.ask(h, node, terminal, name, prompt)
                finally:
                    hp.type_prompt = original
                rows.append({"form": form, "attempt": attempt, "prompt": prompt, **row})
                emit("attempt", form=form, attempt=attempt, added=row["added"], block=row["block"],
                     items=len(row["items"]), state=row["state"], tail=row["answer"][-160:])
                hp.close(name)
    except Exception as error:
        emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        hp.tmux("kill-server", check=False)
        runtime.close()
    emit("probe-done", attempts=len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
