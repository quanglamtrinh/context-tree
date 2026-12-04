"""WP2 trace (task S1.5): today's Prepare prompt and Suggest fields, on the pinned runtime, at the starting commit.

Runs inside tests/s15/ns-run.sh with the starting commit's contexttree package and a disposable state. It observes
and changes no logic: the App Server client and the local bridge are wrapped only to record the request, what the
local model received, its raw text, the parse and the final prepared text. Inputs are Appendix A of the handoff.
Usage (inside the namespace): trace_wp2.py [case ...]
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from threading import Event, Lock

sys.path.insert(0, "/app")

from contexttree import composer, responses_bridge  # noqa: E402
from contexttree.project import Field, Project  # noqa: E402
from contexttree.runtime import AppServer, RuntimeFailure, Runtime, STATE  # noqa: E402

OUT = STATE / "trace"
RAW = OUT / "raw"
A1 = ("Fix API validation", "Fix incorrect support status for unsupported methods.",
      [("Compatibility", "Preserve existing public behavior."), ("Testing", "Add regression tests."),
       ("Scope", "Minimal changes."), ("Output", "Explain root cause.")])
A2 = ("Create clothes website", "Create clothes website",
      [("Location", "New York, USA"), ("Target audience", "25–45 age group"), ("Pricing model", "Subscription model"),
       ("Marketing strategy", "Social media campaign")])
A3 = ("Create clothes website", "Create clothes website", [])
CASES = {"a1-fresh-prompt": (A1, "prompt", False), "a2-fresh-prompt": (A2, "prompt", False),
         "a3-fresh-fields": (A3, "fields", False), "a2-fork-prompt": (A2, "prompt", True)}
NATIVE_PROMPTS = ("CT_TRACE Reply with exactly: ok. No tools.", "CT_TRACE Say ok.")

lock = Lock()
current: dict | None = None


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, ensure_ascii=False, sort_keys=True), flush=True)


def text_of(item: dict) -> str:
    content = item.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""


def summarize_request(body: bytes) -> dict:
    request = json.loads(body)
    items = []
    for item in request.get("input") or []:
        text = text_of(item) if isinstance(item, dict) else ""
        items.append({"type": item.get("type"), "role": item.get("role"), "chars": len(text), "text": text})
    tools = [t.get("name") or (t.get("function") or {}).get("name") or t.get("type") for t in request.get("tools") or []]
    fmt = (request.get("text") or {}).get("format") or {}
    return {"model": request.get("model"), "instructions": request.get("instructions") or "",
            "tools": tools, "tool_choice": request.get("tool_choice"), "text_format": fmt.get("type"),
            "schema_name": fmt.get("name"), "max_output_tokens": request.get("max_output_tokens"),
            "reasoning": request.get("reasoning"), "input": items}


def install_taps() -> None:
    real_adapt = responses_bridge.adapt_responses_request
    real_call, real_receive = AppServer.call, AppServer.receive

    def adapt(body: bytes):
        with lock:
            if current is not None:
                index = len(current["model_requests"])
                (RAW / f"{current['case']}-model-request-{index}.json").write_bytes(body)
                current["model_requests"].append(summarize_request(body))
        return real_adapt(body)

    def call(self, method, params, timeout=12):
        if current is not None and method in ("thread/start", "thread/fork", "thread/resume", "turn/start"):
            row = {"method": method, "params": {k: (v if k not in ("baseInstructions", "developerInstructions")
                                                    else v) for k, v in params.items() if k != "outputSchema"},
                   "output_schema": params.get("outputSchema")}
            current["calls"].append(row)
        result = real_call(self, method, params, timeout)
        if current is not None and method in ("thread/start", "thread/fork", "thread/resume"):
            thread = result.get("thread") or {}
            current["calls"][-1]["reply"] = {"id": thread.get("id"), "ephemeral": thread.get("ephemeral"),
                                             "forkedFromId": thread.get("forkedFromId"), "model": result.get("model"),
                                             "sandbox": result.get("sandbox"),
                                             "approvalPolicy": result.get("approvalPolicy")}
        return result

    def receive(self, deadline, cancel=None):
        message = real_receive(self, deadline, cancel)
        if current is not None:
            method, params = message.get("method"), message.get("params") or {}
            item = params.get("item") or {}
            if method == "item/completed" and item.get("type") == "agentMessage":
                current["raw_output"].append(item.get("text"))
            elif method in ("item/started", "item/completed") and item.get("type") not in (
                    None, "userMessage", "agentMessage", "reasoning"):
                current["other_items"].append({"method": method, "type": item.get("type")})
            elif method == "turn/completed":
                turn = params.get("turn") or {}
                current["turn_status"] = turn.get("status")
                current["turn_error"] = (turn.get("error") or {}).get("message")
            elif method == "thread/tokenUsage/updated":
                current["usage"] = (params.get("tokenUsage") or {}).get("last")
        return message

    responses_bridge.adapt_responses_request = adapt
    AppServer.call, AppServer.receive = call, receive


def native_turn(runtime: Runtime, cwd: str) -> tuple[str, list[dict]]:
    """A native conversation with one completed turn in the node folder, created through the App Server."""
    attempts = []
    with AppServer(runtime) as server:
        thread = server.call("thread/start", {"cwd": cwd, "sandbox": "read-only",
                                              "approvalPolicy": "on-request"})["thread"]["id"]
        for prompt in NATIVE_PROMPTS:
            turn = server.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}]})[
                "turn"]["id"]
            status, deadline = None, time.monotonic() + 150
            while status is None:
                try:
                    message = server.events.popleft() if server.events else server.receive(deadline)
                except RuntimeFailure:
                    attempts.append({"turn": turn, "note": "a native request arrived and was not answered"})
                    server.call("turn/interrupt", {"threadId": thread, "turnId": turn}, timeout=10)
                    continue
                except TimeoutError:
                    server.call("turn/interrupt", {"threadId": thread, "turnId": turn}, timeout=10)
                    status = "timeout"
                    break
                params = message.get("params") or {}
                if message.get("method") == "turn/completed" and (params.get("turn") or {}).get("id") == turn:
                    status = params["turn"].get("status")
            attempts.append({"turn": turn, "prompt": prompt, "status": status})
            if status == "completed":
                break
        server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
    return thread, attempts


def run_case(runtime: Runtime, name: str) -> dict:
    global current
    (title, task, fields), mode, fork = CASES[name]
    project = Project()
    node = project.create(title, objective=task)
    node.fields = [Field(n, v) for n, v in fields]
    cwd = runtime.prepare(node.id)
    source, native = None, None
    if fork:
        source, attempts = native_turn(runtime, cwd)
        project.bind(node, source, cwd)
        native = {"session": source, "attempts": attempts}
    contract = project.prompt_contract(node)
    record = {"case": name, "mode": mode, "inputs": {"title": title, "task": task, "fields": fields},
              "native": native, "calls": [], "model_requests": [], "raw_output": [], "other_items": [],
              "turn_status": None, "turn_error": None, "usage": None}
    with lock:
        current = record
    started = time.monotonic()
    result, error = None, None
    try:
        result = composer.run_composer(runtime, node.id, source, contract, mode, Event(), cwd)
    except Exception as exc:  # recorded, not handled: this is a trace of today's behavior
        error = exc
        record["traceback"] = traceback.format_exc(limit=4)
    finally:
        with lock:
            current = None
    record["seconds"] = round(time.monotonic() - started, 1)
    record["session_path"] = next((c["method"] for c in record["calls"] if c["method"] != "turn/start"), None)
    if result is not None:
        output = result.output
        record["parse"] = {"ok": True, "output": [vars(f) for f in output] if isinstance(output, list) else output,
                           "reused": result.reused, "cutoff": result.cutoff}
    else:
        record["parse"] = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    outcome = composer.apply_composer_outcome(project, node, mode, result, error, False, source, contract)
    record["outcome_message"] = outcome.message
    receipt = project.prepared_receipt(node) if mode == "prompt" else None
    record["final_text"] = receipt.text if receipt else None
    record["fields_after"] = [vars(f) for f in node.fields]
    (OUT / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("wp2-case", case=name, session_path=record["session_path"], seconds=record["seconds"],
         turn_status=record["turn_status"], parse_ok=record["parse"]["ok"], outcome=outcome.message[:160])
    return record


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    install_taps()
    runtime = Runtime()
    runtime.start()
    try:
        for name in sys.argv[1:] or list(CASES):
            run_case(runtime, name)
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
