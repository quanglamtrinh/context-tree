"""S2 WP1: what the native output budget does on the pinned runtime, measured before and after a change.

Runs inside tests/s2/ns-run.sh against a disposable state. It starts the runtime with the given native output budget
and sends the same synthetic prompts through App Server test sessions in the native profile, as the native terminal
uses it (read-only sandbox, on-request approvals, the provider's command sandbox available). Nothing is ever
answered: an approval request is left unanswered and its turn interrupted.

Per turn it records: output and input tokens (the provider's own usage, and the local server's per-request counts),
latency, whether an answer was cut off at the budget, whether a suggestion block came back complete, malformed tool
calls reported by the local server, and the turn's final state. The discovery instruction is not delivered by hooks
here (they come later in S2); for the block-fit prompts it is appended to the user's message as a stand-in.
Usage (inside the namespace): output_probe.py <budget> <label> [rounds]
"""
from __future__ import annotations

import dataclasses
import json
import re
import sys
import time
import uuid

sys.path.insert(0, "/app")

from contexttree import runtime as runtime_module  # noqa: E402
from contexttree.runtime import DESCRIPTION, STATE, AppServer, Runtime, RuntimeFailure  # noqa: E402

OUT = STATE / "probe"
LOG = STATE / "logs" / "inference.log"
TURN_SECONDS = 330
STAND_IN = """Answer the developer's actual request first, and work on it as you normally would.

You also have a secondary reporting duty. While you work, notice anything that would be better handled separately from this conversation: work that can be done independently or deferred, such as an independent subproblem, an alternative worth investigating, a blocker, or follow-up work.

After you have answered the request, and only if you found something of that kind, end your answer with this block, written as plain text and not inside a code block:

[suggested-tasks]
- title: <short name for the task>
  description: <what the task is>
  why: <one sentence on why it is separate from the current work>
  context: <what someone would need to know to pick it up later>
[/suggested-tasks]

List at most five tasks. There is no minimum: if there is nothing worth separating, do not add the block. Do not split a request into steps, and do not list ordinary steps of the work you are already doing. Do not suggest work that is already done or unrelated to this conversation. Do not start, create, or carry out any of these tasks; they are suggestions for the developer to decide on."""
VALID_BLOCK = """The retry only fails when two tests share the clock, so I fixed the fixture to give each test its own.

[suggested-tasks]
- title: Scheduler tests share the same static clock
  description: Give SchedulerTest its own clock instead of the shared static one
  why: It is the same defect in another suite and does not affect the retry fix
  context: SchedulerTest sets Clock.fixed() in a static initializer; OrderSyncIT did the same before this change
- title: Retry settings are duplicated in two modules
  description: Keep the retry settings in one place
  why: It is a cleanup unrelated to the flaky test
  context: orders/RetryConfig and sync/RetryConfig hold the same three values
[/suggested-tasks]"""
SINGLE = [
    ("concept", "Explain in a few sentences what a race condition is."),
    ("list", "List three ways to speed up a slow SQL query and explain each one briefly."),
    ("code", "Write a Python function that parses an ISO 8601 date string and returns a datetime, with error "
             "handling. Do not run commands."),
    ("tool", "Look at the files in the current folder and tell me what you find."),
    ("steps", "Describe the steps to set up a new Git repository with a README and a .gitignore."),
    ("trivial", "What is 17 * 23? Answer with the number only."),
    ("discovery", "Our HTTP client has no retry, the timeout test is flaky, and the log format differs between "
                  "modules. Add a simple retry with backoff to the client first.\n\n" + STAND_IN),
    ("fit", "Reply with exactly the following text and nothing else:\n\n" + VALID_BLOCK),
]
CONVERSATION = [
    "We are designing a small command-line todo app in Python. Describe the data model.",
    "Now describe the commands it should support.",
    "Write the code for adding and listing todos.",
    "Add a command to mark a todo as done.",
    "Summarize the whole design so far.",
    "What tests would you write for it?",
]
EVAL = re.compile(r"\|\s+eval time =\s+([\d.]+) ms /\s+(\d+) tokens")
PROMPT = re.compile(r"prompt eval time =\s+([\d.]+) ms /\s+(\d+) tokens")


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)


def log_offset() -> int:
    return LOG.stat().st_size if LOG.exists() else 0


def server_lines(start: int) -> list[str]:
    with LOG.open("rb") as stream:
        stream.seek(start)
        return stream.read().decode("utf-8", "replace").splitlines()


def block_state(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines()]
    if "[suggested-tasks]" not in lines:
        return "none"
    if lines and lines[-1] == "[/suggested-tasks]":
        return "complete"
    return "cut_off" if "[/suggested-tasks]" not in lines else "not_at_end"


def run_turn(server: AppServer, thread: str, prompt: str, budget: int) -> dict:
    start_offset = log_offset()
    started = time.monotonic()
    turn = server.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}]})["turn"]["id"]
    text, usage, commands, requested, status, error, compacted = "", [], [], False, None, None, False
    deadline = started + TURN_SECONDS
    while True:
        try:
            message = server.events.popleft() if server.events else server.receive(deadline)
        except RuntimeFailure as failure:
            if "server request was refused" not in str(failure):
                raise
            requested = True
            server.call("turn/interrupt", {"threadId": thread, "turnId": turn}, timeout=10)
            continue
        except TimeoutError:
            server.call("turn/interrupt", {"threadId": thread, "turnId": turn}, timeout=10)
            status = "timed_out_by_probe"
            break
        params = message.get("params", {})
        method = message.get("method")
        if params.get("threadId") not in (None, thread):
            continue
        if method == "thread/tokenUsage/updated" and params.get("turnId") == turn:
            usage.append(params["tokenUsage"]["last"])
        item = params.get("item") or {}
        if method == "item/completed" and params.get("turnId") == turn:
            if item.get("type") == "agentMessage":
                text = item.get("text") or ""
            elif item.get("type") == "commandExecution":
                commands.append({"status": item.get("status"), "exit_code": item.get("exitCode")})
            elif item.get("type") == "contextCompaction":
                compacted = True
        if method == "turn/completed" and params.get("turn", {}).get("id") == turn:
            status = params["turn"].get("status")
            error = (params["turn"].get("error") or {}).get("message")
            break
    seconds = round(time.monotonic() - started, 1)
    time.sleep(0.3)
    lines = server_lines(start_offset)
    eval_tokens = [int(m.group(2)) for m in map(EVAL.search, lines) if m]
    prompt_tokens = [int(m.group(2)) for m in map(PROMPT.search, lines) if m]
    malformed = sum("Failed to parse tool call" in line for line in lines)
    exceptions = [line.split("got exception:", 1)[1].strip()[:240] for line in lines if "got exception:" in line]
    output_tokens = [u.get("outputTokens") for u in usage]
    return {"turn": turn, "status": status, "error": (error or "")[:240] or None, "seconds": seconds,
            "requests": len(eval_tokens), "output_tokens_per_request": output_tokens,
            "input_tokens_per_request": [u.get("inputTokens") for u in usage],
            "server_output_tokens": eval_tokens, "server_new_prompt_tokens": prompt_tokens,
            "cut_off": any(n >= budget for n in eval_tokens) or any((n or 0) >= budget for n in output_tokens),
            "malformed_tool_calls": malformed, "server_exceptions": exceptions,
            "approval_requested_unanswered": requested, "commands": commands, "compaction_item": compacted,
            "answer_chars": len(text), "block": block_state(text), "answer_tail": text[-400:]}


def session(server: AppServer, runtime: Runtime) -> tuple[str, str]:
    node = str(uuid.uuid4())
    cwd = runtime.prepare(node)
    reply = server.call("thread/start", {"cwd": cwd, "sandbox": "read-only", "approvalPolicy": "on-request"})
    return reply["thread"]["id"], cwd


def main() -> int:
    budget, label = int(sys.argv[1]), sys.argv[2]
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    OUT.mkdir(parents=True, exist_ok=True)
    Runtime.description = dataclasses.replace(DESCRIPTION, native_output_tokens=budget)
    runtime = Runtime()
    runtime.start()
    rows = []
    record = {"budget": budget, "label": label, "context_window": 12288, "server_flags": None, "rows": rows}
    try:
        record["server_flags"] = " ".join(runtime.model.args[1:]) if isinstance(runtime.model.args, list) else None
        with AppServer(runtime, response_limit=runtime_module.READER_RESPONSE_LIMIT) as server:
            for number in range(1, rounds + 1):
                for name, prompt in SINGLE:
                    thread, _ = session(server, runtime)
                    row = {"set": "single", "round": number, "prompt": name, **run_turn(server, thread, prompt, budget)}
                    rows.append(row)
                    emit("turn", **{k: row[k] for k in ("set", "round", "prompt", "status", "seconds", "requests",
                                                       "server_output_tokens", "cut_off", "malformed_tool_calls",
                                                       "block")})
                    server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
                    (OUT / f"output-{label}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))
            thread, _ = session(server, runtime)
            for index, prompt in enumerate(CONVERSATION, 1):
                row = {"set": "conversation", "round": 1, "prompt": f"turn-{index}",
                       **run_turn(server, thread, prompt, budget)}
                rows.append(row)
                emit("turn", **{k: row[k] for k in ("set", "prompt", "status", "seconds", "server_output_tokens",
                                                   "input_tokens_per_request", "cut_off", "malformed_tool_calls",
                                                   "compaction_item")})
                (OUT / f"output-{label}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))
            server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
    finally:
        runtime.close()
    record["context_errors"] = [line[:240] for line in server_lines(0) if "context" in line.lower()
                                and ("exceed" in line.lower() or "too long" in line.lower())]
    (OUT / f"output-{label}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))
    emit("done", label=label, turns=len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
