"""S2R WP1: the agent's goals in the offline lab runtime (handoff S2R, Section 3.2), on the pinned runtime.

Runs inside tests/s2r/ns-run.sh (no display; each native terminal runs under tmux) in a disposable state that has no
hook file, so hooks are absent. Every conversation is a fresh terminal, started exactly as ContextTree starts a node's
terminal (Runtime.native_command, in the node's own folder, without a terminal identity, with the product's own tool
configuration), and gets one synthetic request typed by this test. After that the probe only watches and reads. It
never answers anything: a screen that looks like an approval or any other dialog stops that conversation.

Recorded per conversation, test-only, from this disposable profile:
  - the turns the provider lists (read-only) and the goal state it reports (read-only goal read; nothing sets,
    clears or changes a goal), and the persisted session file;
  - every request the local bridge received and what it sent upstream, without headers (a test-only wrapper around
    adapt_responses_request), with a check that nothing but its two documented adaptations changed;
  - the tool calls the model made, which ones the agent refused, and calls the model server could not parse.

Modes (inside the namespace):
  diagnose   the three prompts, up to five fresh conversations each; a prompt stops at the first conversation in
             which the model created a goal itself.
  check      after the runtime adjustment, in the same state: three fresh conversations per prompt; a diagnosis
             conversation that holds an active goal reopened with a new prompt; and /goal typed in a test terminal.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
import uuid

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/s2")

from contexttree import codex, responses_bridge  # noqa: E402
from contexttree.runtime import READER_RESPONSE_LIMIT, SAVED_PROFILE, STATE, AppServer, Runtime  # noqa: E402
import hook_probe as hp  # noqa: E402

OUT = STATE / "probe"
RAW = OUT / "bridge-raw.jsonl"
LOG = STATE / "logs" / "inference.log"
PROMPTS = {
    "test1": "Create a modular web application for a rental car platform that includes user authentication, backend "
             "service integration, and frontend layout setup.",
    "bookstore": "Build an online bookstore with a product catalogue, a shopping cart, customer accounts, and an admin "
                 "dashboard for managing the inventory.",
    "pipeline": "Set up a complete continuous integration and deployment pipeline for our Python web service, with "
                "automated tests, container builds, staging and production environments, and monitoring.",
}
REOPEN_PROMPT = "In one sentence, what is a rental car platform?"
CAP, IDLE, MAX_TURNS, AFTER_CLOSE = 360, 40, 8, 24
GOAL_TERMS = ("goal", "budget", "objective", "no-progress", "no progress", "completion", "token")
REFUSALS = ("requires an explicit", "is unavailable", "unknown process id", "unable to locate", "cannot ",
            "not allowed", "rejected", "invalid", "unsupported", "no goal", "unfinished goal", "unknown mcp server")
DIALOGS = ("would you like to run", "allow this command", "permission request", "trust this folder", "sign in",
           "folder access", "where should the new conversation run", "hooks need review", "approve this")
LOCK = threading.Lock()
CAPTURE: dict = {"label": None, "rows": []}
REAL_ADAPT = responses_bridge.adapt_responses_request


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)


def save(name: str, data) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(data, indent=1, ensure_ascii=False))


# The bridge, observed (test-only) --------------------------------------------------------------------------------
def text_of(item: dict) -> str:
    if isinstance(item.get("content"), list):
        return "".join(p.get("text", "") for p in item["content"] if isinstance(p, dict))
    for key in ("output", "arguments", "input"):
        if isinstance(item.get(key), str):
            return item[key]
    return ""


def summarize_items(items: list) -> list[dict]:
    return [{"type": i.get("type"), "role": i.get("role"), "name": i.get("name"), "namespace": i.get("namespace"),
             "call_id": bool(i.get("call_id")), "text": text_of(i)[:240]} if isinstance(i, dict)
            else {"type": type(i).__name__} for i in items]


def expected_after(items: list) -> list:
    """What adapt_responses_request may change: it drops additional_tools items and turns the provider's unpaired goal
    item into an assistant message. Everything else must reach the model unchanged and in order."""
    out = []
    for item in items:
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            continue
        if (isinstance(item, dict) and item.get("type") == "function_call_output" and item.get("namespace") == "agent"
                and item.get("name") == "goal_objective" and item.get("call_id") in (None, "")
                and isinstance(item.get("output"), str)):
            out.append({"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": "Codex goal context:\n" + item["output"]}]})
            continue
        out.append(item)
    return out


def tool_names(request: dict) -> list[str]:
    names = []
    for tool in request.get("tools") or []:
        if isinstance(tool, dict):
            names.append(str(tool.get("name") or (tool.get("function") or {}).get("name") or tool.get("type")))
    return sorted(names)


def capturing_adapt(body: bytes, output_limit: int | None = None):
    adapted, converted = REAL_ADAPT(body, output_limit)
    try:
        before, after = json.loads(body), json.loads(adapted)
        if isinstance(before, dict) and isinstance(before.get("input"), list):
            rest = lambda r: {k: v for k, v in r.items() if k not in ("input", "max_output_tokens")}  # noqa: E731
            row = {"t": round(time.time(), 2), "label": CAPTURE["label"], "converted": converted,
                   "only_documented_changes": rest(before) == rest(after) and after["input"] == expected_after(
                       before["input"]),
                   "tools": tool_names(before), "instructions": str(before.get("instructions") or "")[:160],
                   "input": summarize_items(before["input"]),
                   "sent": [(i.get("type"), i.get("role")) for i in after["input"] if isinstance(i, dict)]}
            with LOCK:
                CAPTURE["rows"].append(row)
                OUT.mkdir(parents=True, exist_ok=True)
                with RAW.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps({"label": CAPTURE["label"], "received": before, "sent": after},
                                            ensure_ascii=False) + "\n")
    except Exception as error:  # the capture must never change what the bridge does
        with LOCK:
            CAPTURE["rows"].append({"label": CAPTURE["label"], "capture_error": f"{type(error).__name__}: {error}"})
    return adapted, converted


responses_bridge.adapt_responses_request = capturing_adapt


# The provider, read only -----------------------------------------------------------------------------------------
def list_turns(runtime: Runtime, session: str) -> list[dict]:
    with AppServer(runtime, response_limit=READER_RESPONSE_LIMIT) as server:
        rows, cursor = [], None
        for _ in range(50):
            params = {"threadId": session, "itemsView": "full", "sortDirection": "asc", "limit": 20}
            if cursor:
                params["cursor"] = cursor
            response = server.call("thread/turns/list", params)
            rows += response.get("data") or []
            cursor = response.get("nextCursor")
            if not cursor:
                break
        return rows


def goal_state(runtime: Runtime, session: str) -> dict:
    """The provider's read-only goal read for the session. Nothing here sets, clears or changes a goal."""
    with AppServer(runtime) as server:
        try:
            return {"result": server.call("thread/goal/get", {"threadId": session})}
        except Exception as error:
            return {"error": f"{type(error).__name__}: {str(error)[:300]}"}


def rollout_path(session: str):
    return next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"), None)


def rollout_lines(session: str) -> list[dict]:
    path = rollout_path(session)
    if path is None:
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            rows.append({"unreadable": line[:120]})
    return rows


def rollout_summary(lines: list[dict]) -> dict:
    kinds: dict[str, int] = {}
    messages, calls, goal_lines = [], [], []
    names: dict[str, str] = {}
    for d in lines:
        payload = d.get("payload") if isinstance(d.get("payload"), dict) else {}
        kind = f"{d.get('type')}:{payload.get('type')}"
        kinds[kind] = kinds.get(kind, 0) + 1
        ptype = payload.get("type")
        if ptype == "message":
            messages.append({"role": payload.get("role"), "text": text_of(payload)[:300]})
        elif ptype in ("function_call", "custom_tool_call"):
            names[payload.get("call_id")] = payload.get("name")
            calls.append({"call": payload.get("call_id"), "name": payload.get("name"),
                          "arguments": str(payload.get("arguments") or payload.get("input") or "")[:300],
                          "output": None, "outcome": "no output"})
        elif ptype in ("function_call_output", "custom_tool_call_output"):
            output = payload.get("output")
            text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
            match = next((c for c in calls if c["call"] and c["call"] == payload.get("call_id")), None)
            if match is None:
                calls.append({"call": payload.get("call_id"), "name": payload.get("name"), "arguments": None,
                              "output": text[:300], "outcome": "unpaired output"})
                continue
            match["output"] = text[:300]
            low = text.lower()
            if text.startswith("Chunk ID:") or "process exited with code" in low:
                match["outcome"] = "executed"
            elif any(word in low for word in REFUSALS):
                match["outcome"] = "refused by the agent"
            else:
                match["outcome"] = "returned"
        raw = json.dumps(d, ensure_ascii=False)
        if "goal" in raw.lower() and ptype not in ("function_call", "function_call_output"):
            goal_lines.append({"kind": kind, "text": raw[:400]})
    return {"kinds": kinds, "messages": messages, "tool_calls": calls, "goal_lines": goal_lines[:40]}


def turn_rows(turns: list[dict]) -> list[dict]:
    rows = []
    for index, turn in enumerate(turns, 1):
        items = turn.get("items") or []
        answers = [i.get("text") or "" for i in items if i.get("type") == "agentMessage"]
        answer = answers[-1] if answers else ""
        rows.append({"turn": index, "id": turn.get("id"), "status": turn.get("status"),
                     "user_message": any(i.get("type") == "userMessage" for i in items),
                     "user_text": next(("".join(p.get("text", "") for p in i.get("content") or [])[:200]
                                        for i in items if i.get("type") == "userMessage"), None),
                     "item_types": [i.get("type") for i in items],
                     "turn_fields": {k: v for k, v in turn.items() if k != "items"},
                     "answer": answer[:1200], "goal_terms": sorted({w for w in GOAL_TERMS if w in answer.lower()})})
    return rows


def log_offset() -> int:
    return LOG.stat().st_size if LOG.exists() else 0


def unparsed_tool_calls(offset: int) -> int:
    with LOG.open("rb") as stream:
        stream.seek(offset)
        return stream.read().decode("utf-8", "replace").count("Failed to parse tool call")


# One conversation ------------------------------------------------------------------------------------------------
def dialog_on(screen: str) -> list[str]:
    tail = "\n".join(screen.splitlines()[-14:]).lower()
    return [word for word in DIALOGS if word in tail]


def watch(runtime: Runtime, name: str, session: str, started: float) -> tuple[str, list[dict], str]:
    last, changed, turns, screen = None, time.monotonic(), [], ""
    while True:
        time.sleep(4)
        try:
            turns = list_turns(runtime, session)
        except Exception as error:
            emit("read-failed", terminal=name, error=str(error)[:200])
        signature = tuple((t.get("id"), t.get("status"), len(t.get("items") or [])) for t in turns)
        now = time.monotonic()
        if signature != last:
            last, changed = signature, now
        running = any(t.get("status") == "inProgress" for t in turns)
        screen = hp.screen(name)
        if dialog_on(screen):
            return "dialog", turns, screen
        if turns and not running and now - changed >= IDLE:
            return "idle", turns, screen
        if len(turns) >= MAX_TURNS and not running:
            return "turn limit", turns, screen
        if now - started >= CAP:
            return "time limit", turns, screen


def find_session(runtime: Runtime, cwd: str, seconds: int = 120) -> str:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = hp.sessions_in(runtime, cwd)
        if found:
            return found[0]
        time.sleep(2)
    raise RuntimeError("No session appeared in the conversation's folder.")


def conversation(runtime: Runtime, label: str, prompt: str, *, thread: str | None = None,
                 cwd: str | None = None) -> dict:
    CAPTURE["label"] = label
    first_request = len(CAPTURE["rows"])
    node = None
    if cwd is None:
        node = str(uuid.uuid4())
        cwd = runtime.prepare(node)
    command = runtime.native_command(cwd, thread, None)
    name = label.replace(".", "-")
    hp.tmux("new-session", "-d", "-s", name, "-x", "200", "-y", "50", *command)
    offset = log_offset()
    row = {"label": label, "prompt": prompt, "cwd": cwd, "resumed": thread,
           "command_options": [command[i + 1] for i, part in enumerate(command[:-1]) if part == "-c"]}
    try:
        hp.wait_screen(name, lambda s: any(h in s for h in hp.PROMPT_READY), "The prompt did not appear.", 90)
    except RuntimeError as error:
        row.update({"stopped": "start", "error": str(error), "screen": hp.screen(name).splitlines()[-20:]})
        hp.close(name)
        return row
    started = time.monotonic()
    hp.type_prompt(name, prompt)
    session = thread or find_session(runtime, cwd)
    stopped, turns, screen = watch(runtime, name, session, started)
    row.update({"session": session, "stopped": stopped, "seconds": round(time.monotonic() - started, 1),
                "screen": [line for line in screen.splitlines() if line.strip()][-24:]})
    hp.close(name)
    # With the terminal closed, does anything else start a turn in this conversation?
    time.sleep(AFTER_CLOSE)
    after = list_turns(runtime, session)
    lines = rollout_lines(session)
    summary = rollout_summary(lines)
    rows = turn_rows(after)
    own = [r for r in rows if r["user_message"]]
    first_own = own[0]["turn"] if own else 0
    requests = [r for r in CAPTURE["rows"][first_request:] if r.get("label") == label]
    row.update({
        "turns": rows,
        "turns_while_open": len(turns), "turns_after_close": len(after) - len(turns),
        "self_started_turns": sum(1 for r in rows if not r["user_message"] and r["turn"] > first_own),
        "answers_in_turns_without_user_message": sum(1 for r in rows if not r["user_message"] and r["answer"]),
        "model_goal_calls": [c for c in summary["tool_calls"] if c["name"] and "goal" in c["name"]],
        "goal_state": goal_state(runtime, session),
        "tool_calls": len(summary["tool_calls"]),
        "refused_tool_calls": sum(1 for c in summary["tool_calls"] if c["outcome"] == "refused by the agent"),
        "unparsed_tool_calls": unparsed_tool_calls(offset),
        "rollout": summary,
        "bridge": {"requests": len(requests), "converted_items": sum(r.get("converted", 0) for r in requests),
                   "only_documented_changes": all(r.get("only_documented_changes") for r in requests),
                   "capture_errors": [r["capture_error"] for r in requests if "capture_error" in r],
                   "goal_tools_declared": sorted({t for r in requests for t in r.get("tools", []) if "goal" in t}),
                   "requests_detail": requests},
    })
    row["model_created_goal"] = any(c["name"] == "create_goal" for c in row["model_goal_calls"])
    return row


def short(row: dict) -> dict:
    return {k: row.get(k) for k in ("label", "stopped", "seconds", "turns_while_open", "turns_after_close",
                                    "self_started_turns", "model_created_goal", "tool_calls", "refused_tool_calls",
                                    "unparsed_tool_calls")}


# Modes -----------------------------------------------------------------------------------------------------------
def diagnose(runtime: Runtime) -> None:
    rows: list[dict] = []
    for key, prompt in PROMPTS.items():
        for attempt in range(1, 6):
            row = conversation(runtime, f"{key}-{attempt}", prompt)
            rows.append(row)
            save("goal-diagnose.json", {"mode": "diagnose", "rows": rows})
            emit("conversation", **short(row))
            if row.get("model_created_goal"):
                break


def check(runtime: Runtime) -> None:
    rows: list[dict] = []
    record = {"mode": "check", "rows": rows}
    for key, prompt in PROMPTS.items():
        for attempt in range(1, 4):
            row = conversation(runtime, f"check-{key}-{attempt}", prompt)
            rows.append(row)
            save("goal-check.json", record)
            emit("conversation", **short(row))
    # Reopen a conversation that already holds an active goal (from the diagnosis, in this same state).
    diagnosis = json.loads((OUT / "goal-diagnose.json").read_text())["rows"]
    holder = next((r for r in diagnosis if r.get("model_created_goal") and "result" in r.get("goal_state", {})), None)
    if holder is None:
        record["reopen"] = {"skipped": "no diagnosis conversation holds a goal"}
    else:
        path = rollout_path(holder["session"])
        before = path.read_bytes()
        goal_before = goal_state(runtime, holder["session"])
        row = conversation(runtime, "check-reopen", REOPEN_PROMPT, thread=holder["session"], cwd=holder["cwd"])
        after = path.read_bytes()
        record["reopen"] = {
            "session": holder["session"], "goal_before": goal_before, "goal_after": row["goal_state"],
            "earlier_history_unchanged": after.startswith(before),
            "earlier_history_sha256": hashlib.sha256(before).hexdigest(), "bytes_before": len(before),
            "bytes_after": len(after), "conversation": row,
            "answered": [t for t in row["turns"] if t["user_text"] and t["user_text"].startswith(REOPEN_PROMPT[:20])],
        }
        emit("reopen", earlier_history_unchanged=record["reopen"]["earlier_history_unchanged"],
             **short(row))
    save("goal-check.json", record)
    # What the terminal says for /goal in this runtime.
    node = str(uuid.uuid4())
    cwd = runtime.prepare(node)
    command = runtime.native_command(cwd, None, None)
    hp.tmux("new-session", "-d", "-s", "goal-command", "-x", "200", "-y", "50", *command)
    hp.wait_screen("goal-command", lambda s: any(h in s for h in hp.PROMPT_READY), "The prompt did not appear.", 90)
    hp.tmux("send-keys", "-t", "goal-command", "-l", "/goal")
    time.sleep(2)
    typed = hp.screen("goal-command")
    hp.tmux("send-keys", "-t", "goal-command", "Enter")
    time.sleep(4)
    entered = hp.screen("goal-command")
    hp.close("goal-command")
    record["goal_command"] = {"command_options": [command[i + 1] for i, p in enumerate(command[:-1]) if p == "-c"],
                              "while_typing": [l for l in typed.splitlines() if l.strip()][-14:],
                              "after_enter": [l for l in entered.splitlines() if l.strip()][-14:],
                              "dialog": dialog_on(entered)}
    save("goal-check.json", record)
    emit("goal-command", dialog=record["goal_command"]["dialog"])


def user_goal(runtime: Runtime) -> None:
    """For the questions the model's own behaviour left open: a goal set by the test itself with /goal <objective>
    (allowed for this diagnosis), then only watching what the provider does. This never counts toward confirming the
    hypothesis, which needs the model's own goal call."""
    rows: list[dict] = []
    for attempt in range(1, 3):
        row = conversation(runtime, f"user-goal-{attempt}", "/goal " + PROMPTS["test1"])
        rows.append(row)
        save("goal-user-goal.json", {"mode": "user-goal", "rows": rows})
        emit("conversation", **short(row))
        if row.get("turns"):
            break


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "diagnose"
    modes = {"diagnose": diagnose, "check": check, "user-goal": user_goal}
    if mode not in modes:
        print("Usage: goal_probe.py diagnose|user-goal|check", file=sys.stderr)
        return 2
    if codex.installed_hooks(hp.HOOKS) != "none":
        print("This probe runs with hooks absent; the state has a hook file.", file=sys.stderr)
        return 2
    runtime = Runtime()
    runtime.start()
    try:
        modes[mode](runtime)
    except Exception as error:  # recorded; nothing is ever answered
        emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        hp.tmux("kill-server", check=False)
        runtime.close()
        save(f"bridge-{mode}.json", CAPTURE["rows"])
    emit("probe-done", mode=mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
