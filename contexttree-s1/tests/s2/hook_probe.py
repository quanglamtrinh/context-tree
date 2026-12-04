"""S2 WP3: native hook probe on the pinned runtime, in a disposable state (no display; the TUI runs under tmux).

It installs ContextTree's three hooks into the disposable profile and answers, with evidence, the questions of the
handoff's Section 5.4 that concern hooks:
  - what the provider lists after Install (expected: exactly ContextTree's three hooks, untrusted);
  - whether the provider's listing works in an App Server started with hooks switched off;
  - what happens when the review is declined, and whether the review screen appears again at the next start;
  - that after trusting through the provider's own review screen the reporter runs and its signals arrive;
  - whether the hook's turn identifier is the one persisted history uses;
  - whether trust covers only the hook definition or also the script's content;
  - whether the reporter receives an environment value set when the terminal was launched;
  - that App Server sessions (hooks switched off) and a reporter that is missing run nothing and block nothing.

Fixture keystrokes go only to TUIs this probe started, in this disposable profile, and only on the provider's
hook review screen (after the provider's own listing shows exactly ContextTree's three hooks, by count and command).
Any other dialog stops the probe. Approvals are never answered: the TUIs run with the shell tool switched off.
Usage (inside tests/s2/ns-run.sh): hook_probe.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, "/app")

from contexttree import codex, runtime as runtime_module  # noqa: E402
from contexttree.runtime import (  # noqa: E402
    CODEX, SAVED_PROFILE, SIGNALS, STATE, AppServer, Runtime,
)
from contexttree.signals import SignalStore  # noqa: E402

OUT = STATE / "probe"
SOCKET = "/tmp/ct-hook-probe.sock"
HOOKS = SAVED_PROFILE / "codex" / "hooks.json"
PROMPT_READY = ("ask codex", "for shortcuts")
REVIEW = "hooks need review"
UNEXPECTED = ("allow this command", "approve", "permission request", "would you like to run", "sign in",
              "trust this folder", "folder access", "where should the new conversation run")
transcript: list[dict] = []
results: dict = {}


def emit(event: str, **fields) -> None:
    row = {"event": event, **fields}
    transcript.append(row)
    print(json.dumps(row, ensure_ascii=False), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "hook-probe.json").write_text(json.dumps({"results": results, "transcript": transcript}, indent=1,
                                                    ensure_ascii=False))


def tmux(*args: str, check: bool = True) -> str:
    done = subprocess.run(["tmux", "-S", SOCKET, *args], capture_output=True, text=True, timeout=20)
    if check and done.returncode != 0:
        raise RuntimeError(f"tmux {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def screen(name: str) -> str:
    return tmux("capture-pane", "-p", "-t", name)


def wait_screen(name: str, predicate, reason: str, seconds: float = 60) -> str:
    end = time.monotonic() + seconds
    text = ""
    while time.monotonic() < end:
        text = screen(name)
        low = text.lower()
        bad = [word for word in UNEXPECTED if word in low]
        if bad:
            emit("unexpected-screen", terminal=name, words=bad, screen=text)
            raise RuntimeError(f"An unexpected screen appeared ({bad}); the probe stopped and answered nothing.")
        if predicate(low):
            return text
        time.sleep(0.5)
    emit("screen-timeout", terminal=name, reason=reason, screen=text)
    raise RuntimeError(reason)


def review_appears(name: str, seconds: float = 12) -> bool:
    """Wait for the TUI to start, then watch for the provider's review screen, which can come after the prompt."""
    wait_screen(name, lambda s: REVIEW in s or any(h in s for h in PROMPT_READY),
                "Neither the review screen nor the prompt appeared.")
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if REVIEW in screen(name).lower():
            return True
        time.sleep(0.5)
    return False


def launch(runtime: Runtime, name: str, cwd: str, terminal: str | None, *, thread: str | None = None,
           env_mark: bool = False, reporter: Path | None = None) -> None:
    command = runtime.native_command(cwd, thread, terminal)
    at = command.index(CODEX, command.index("--chdir"))
    command[at + 1:at + 1] = ["-c", "features.shell_tool=false"]
    if env_mark:
        command.insert(command.index("/usr/bin/bwrap"), "CT_PROBE_MARK=launch-value")
    if reporter is not None:
        at = command.index("/ct/reporter.py")
        command[at - 1] = str(reporter)
    tmux("new-session", "-d", "-s", name, "-x", "200", "-y", "50", *command)


def close(name: str) -> None:
    tmux("kill-session", "-t", name, check=False)
    time.sleep(1.0)


def type_prompt(name: str, text: str) -> None:
    tmux("send-keys", "-t", name, "-l", text)
    time.sleep(0.6)
    tmux("send-keys", "-t", name, "Enter")


def inbox(store: SignalStore) -> list[dict]:
    return [json.loads(p.read_text()) for p in store.pending()]


def own_listing(server: AppServer) -> list[dict]:
    """The provider's complete listing, every source included: "Trust all and continue" would trust anything in it."""
    return codex.list_hooks(server)


def listing(runtime: Runtime) -> list[dict]:
    """The provider's listing from the process ContextTree uses for it (hooks enabled, nothing else allowed)."""
    with AppServer(runtime, hook_listing=True) as server:
        return own_listing(server)


def listing_summary(rows: list[dict]) -> list[dict]:
    return [{"event": h.get("eventName"), "command": h.get("command"), "trust": h.get("trustStatus"),
             "enabled": h.get("enabled"), "hash": (h.get("currentHash") or "")[:19]} for h in rows]


def exactly_ours(rows: list[dict]) -> bool:
    return len(rows) == 3 and sorted(h.get("command") for h in rows) == sorted(codex.HOOK_COMMANDS) and \
        all(h.get("sourcePath") == codex.HOOK_SOURCE for h in rows)


def wait_turns(runtime: Runtime, session: str, count: int, seconds: float = 180) -> list[dict]:
    end = time.monotonic() + seconds
    rows: list[dict] = []
    while time.monotonic() < end:
        with AppServer(runtime) as server:
            try:
                rows = server.call("thread/turns/list", {"threadId": session, "itemsView": "notLoaded",
                                                         "sortDirection": "asc", "limit": 50})["data"]
            except Exception:  # not persisted yet
                rows = []
        if len([t for t in rows if t.get("status") == "completed"]) >= count:
            return rows
        time.sleep(2)
    raise RuntimeError(f"The session did not reach {count} completed turns.")


def sessions_in(runtime: Runtime, cwd: str) -> list[str]:
    with AppServer(runtime) as server:
        return [row["id"] for row in codex.list_sessions(server, cwd)[1]]


def policy_for(store: SignalStore, terminal: str, node: str, *, add: bool, bound: str | None, cwd: str) -> None:
    store.write_policy(terminal, {"policy": 1, "terminal": terminal, "serial": 1, "node": node, "add": add,
                                  "reason": None if add else "off", "bound": bound, "folder": cwd, "excluded": [],
                                  "next": {}, "texts": {"full": "CT-PROBE full discovery text.",
                                                         "reminder": "CT-PROBE reminder."},
                                  "version": "probe-1", "epoch": 1})


def rollout_messages(session: str) -> list[tuple[str, str]]:
    """(role, first 120 characters) of each message in the persisted session file, in order."""
    path = next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"))
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        payload = json.loads(line).get("payload", {})
        if payload.get("type") == "message":
            text = "".join(part.get("text", "") for part in payload.get("content") or [])
            rows.append((payload.get("role"), text[:120]))
    return rows


def main() -> int:
    runtime = Runtime()
    runtime.start()
    store = SignalStore(SIGNALS)
    try:
        run(runtime, store)
    except Exception as error:  # recorded; the probe answers nothing it does not expect
        emit("probe-stopped", error=f"{type(error).__name__}: {error}")
        return 1
    finally:
        tmux("kill-server", check=False)
        runtime.close()
    emit("probe-done", results=sorted(results))
    return 0


def run(runtime: Runtime, store: SignalStore) -> None:
    # Install ------------------------------------------------------------------------------------------------------
    results["install_changed"] = [codex.install_hooks(HOOKS), codex.install_hooks(HOOKS)]
    with AppServer(runtime) as server:
        off = own_listing(server)
    on = listing(runtime)
    results["listing_with_hooks_off"] = listing_summary(off)
    results["listing_in_hook_listing_process"] = listing_summary(on)
    results["status_after_install"] = codex.signal_state(on, codex.installed_hooks(HOOKS))
    emit("installed", exactly_ours=exactly_ours(on), hooks_off_process=len(off), listing_process=len(on),
         status=results["status_after_install"])
    if not exactly_ours(on) or any(h.get("trustStatus") != "untrusted" for h in on):
        raise RuntimeError("The provider does not list exactly ContextTree's three hooks as untrusted.")

    # Decline ------------------------------------------------------------------------------------------------------
    node = str(uuid.uuid4())
    cwd = runtime.prepare(node)
    first = str(uuid.uuid4())
    policy_for(store, first, node, add=False, bound=None, cwd=cwd)
    launch(runtime, "decline", cwd, first)
    review = wait_screen("decline", lambda s: REVIEW in s, "The hook review screen did not appear.")
    results["review_screen"] = [line.strip() for line in review.splitlines() if line.strip()][:8]
    emit("review-screen", screen=results["review_screen"])
    if "3 hooks are new or changed" not in review.lower():
        raise RuntimeError("The review screen does not count exactly ContextTree's three hooks.")
    tmux("send-keys", "-t", "decline", "Down")
    time.sleep(0.4)
    tmux("send-keys", "-t", "decline", "Down")
    time.sleep(0.4)
    if "› 3. continue without trusting" not in screen("decline").lower():
        raise RuntimeError("The decline option was not selected as expected.")
    tmux("send-keys", "-t", "decline", "Enter")
    wait_screen("decline", lambda s: any(h in s for h in PROMPT_READY), "The prompt did not appear after declining.")
    type_prompt("decline", "Reply with exactly: declined-one")
    session = None
    for _ in range(90):
        found = sessions_in(runtime, cwd)
        if found:
            session = found[0]
            break
        time.sleep(2)
    wait_turns(runtime, session, 1)
    time.sleep(3)
    results["declined"] = {"signals": len(inbox(store)), "session": session,
                           "listing": listing_summary(listing(runtime))}
    emit("declined", signals=len(inbox(store)))
    close("decline")
    # What the provider shows at later starts after "Continue without trusting": a resumed and a new conversation.
    # The TUI draws its prompt first; the review screen, when it comes, appears a few seconds later.
    seen = {}
    for name, thread in (("resume-after-decline", session), ("new-after-decline", None)):
        launch(runtime, name, cwd, first, thread=thread)
        wait_screen(name, lambda s: REVIEW in s or any(h in s for h in PROMPT_READY),
                    "Neither the review screen nor the prompt appeared.")
        end = time.monotonic() + 12
        seen[name] = False
        while time.monotonic() < end and not seen[name]:
            seen[name] = REVIEW in screen(name).lower()
            time.sleep(0.5)
        if name == "resume-after-decline":
            close(name)
    results["review_again_after_decline"] = seen
    emit("restart-after-decline", review_again=seen)

    # Trust through the provider's own screen, after its listing shows exactly ContextTree's three hooks -----------
    if not exactly_ours(listing(runtime)):
        raise RuntimeError("Before trusting, the provider does not list exactly ContextTree's three hooks.")
    trusting = "new-after-decline"
    if seen[trusting]:
        tmux("send-keys", "-t", trusting, "Down")
        time.sleep(0.4)
        if "› 2. trust all and continue" not in screen(trusting).lower():
            raise RuntimeError("The trust option was not selected as expected.")
        tmux("send-keys", "-t", trusting, "Enter")
        results["trusted_through"] = "the review screen at the start of a new conversation"
    else:
        # The provider's own hook browser, the other place its review happens.
        wait_screen(trusting, lambda s: any(h in s for h in PROMPT_READY), "No prompt for /hooks.")
        type_prompt(trusting, "/hooks")
        wait_screen(trusting, lambda s: "need review before they can run" in s, "The hook browser did not open.")
        tmux("send-keys", "-t", trusting, "t")
        time.sleep(1.5)
        tmux("send-keys", "-t", trusting, "Escape")
        results["trusted_through"] = "the hook browser (/hooks, t)"
    wait_screen(trusting, lambda s: any(h in s for h in PROMPT_READY), "The prompt did not appear after trust.")
    close(trusting)
    after = listing(runtime)
    results["listing_after_trust"] = listing_summary(after)
    results["status_after_trust"] = codex.signal_state(after, codex.installed_hooks(HOOKS))
    config = (SAVED_PROFILE / "codex" / "config.toml").read_text(encoding="utf-8")
    results["trust_records_written_by_provider"] = [line for line in config.splitlines() if "hooks.state" in line]
    emit("trusted", status=results["status_after_trust"], records=len(results["trust_records_written_by_provider"]),
         through=results["trusted_through"])
    launch(runtime, "decline-again", cwd, first, thread=session)
    results["review_after_trust"] = review_appears("decline-again")
    if results["review_after_trust"]:
        raise RuntimeError("The review screen appeared again after trust; the probe stops without answering it.")

    # Signals arrive; turn identifiers; nothing added while the policy says no -------------------------------------
    type_prompt("decline-again", "Reply with exactly: trusted-one")
    wait_turns(runtime, session, 2)
    time.sleep(3)
    signals = inbox(store)
    results["signals_after_trust"] = [{k: s[k] for k in ("kind", "terminal", "session", "turn", "start", "applied")}
                                      for s in signals]
    history = wait_turns(runtime, session, 2)
    hook_turns = [s["turn"] for s in signals if s["kind"] == "prompt_submitted"]
    results["hook_turn_equals_history_turn"] = bool(hook_turns) and hook_turns[-1] == history[-1]["id"]
    results["prompt_text_in_signals"] = any("trusted-one" in p.read_text() for p in store.pending())
    emit("signals", kinds=[s["kind"] for s in signals], turn_match=results["hook_turn_equals_history_turn"],
         prompt_text_in_signals=results["prompt_text_in_signals"])
    for path in store.pending():
        path.unlink()

    # The full text is added as a separate message after the user's, which is unchanged -----------------------
    policy_for(store, first, node, add=True, bound=session, cwd=cwd)
    type_prompt("decline-again", "Reply with exactly: with-context")
    wait_turns(runtime, session, 3)
    time.sleep(2)
    messages = rollout_messages(session)
    user = max(i for i, (role, text) in enumerate(messages) if role == "user" and "with-context" in text)
    results["context_after_user_message"] = messages[user:user + 3]
    results["applied_signal"] = [s["applied"] for s in inbox(store) if s["kind"] == "prompt_submitted"]
    emit("context-added", following=results["context_after_user_message"], applied=results["applied_signal"])
    for path in store.pending():
        path.unlink()
    close("decline-again")

    # Trust survives ContextTree's own configuration update at the next start ----------------------------------
    config_file = SAVED_PROFILE / "codex" / "config.toml"
    trusted_lines = [line for line in config_file.read_text().splitlines() if "hooks.state" in line or "trusted_hash" in line]
    runtime.write_config(runtime.bridge.port + 1, runtime.job_bridge.port)
    moved = config_file.read_text()
    runtime.write_config(runtime.bridge.port, runtime.job_bridge.port)
    results["trust_records_kept_by_config_updates"] = trusted_lines == [
        line for line in moved.splitlines() if "hooks.state" in line or "trusted_hash" in line] == [
        line for line in config_file.read_text().splitlines() if "hooks.state" in line or "trusted_hash" in line]
    launch(runtime, "after-restart", cwd, first, thread=session)
    results["review_after_config_update"] = review_appears("after-restart")
    emit("after-config-update", review=results["review_after_config_update"],
         trust_records_kept=results["trust_records_kept_by_config_updates"])
    close("after-restart")

    # Script content and the launch environment ------------------------------------------------------------------
    variant = SIGNALS / "probe-variant.py"
    variant.write_text("import json, os, sys, time\n"
                       "line = {'kind': sys.argv[1], 'mark': os.environ.get('CT_PROBE_MARK'),\n"
                       "        'names': sorted(os.environ)}\n"
                       "open('/ct/signals/.env-probe.jsonl', 'a').write(json.dumps(line) + '\\n')\n")
    launch(runtime, "variant", cwd, first, thread=session, env_mark=True, reporter=variant)
    results["review_after_script_content_change"] = review_appears("variant")
    if not results["review_after_script_content_change"]:
        type_prompt("variant", "Reply with exactly: variant-one")
        wait_turns(runtime, session, 4)
        time.sleep(2)
        probe_lines = (SIGNALS / "inbox" / ".env-probe.jsonl")
        rows = [json.loads(line) for line in probe_lines.read_text().splitlines()] if probe_lines.exists() else []
        results["env_probe"] = [{"kind": r["kind"], "launch_value_seen": r["mark"] is not None,
                                 "variable_names": r["names"]} for r in rows]
    emit("content-and-environment", review=results["review_after_script_content_change"],
         env=results.get("env_probe"))
    close("variant")
    for path in store.pending():
        path.unlink()

    # A reporter that times out does not block a turn; neither does one that fails --------------------------------
    if results["review_after_script_content_change"]:
        results["reporter_failure_and_timeout"] = "not run: a changed script needs a new review first"
        emit("failure-and-timeout", skipped=True)
        return app_server_checks(runtime, store, cwd, first)
    sleeper = SIGNALS / "probe-sleep.py"
    sleeper.write_text("import time\ntime.sleep(10)\n")
    failer = SIGNALS / "probe-fail.py"
    failer.write_text("import sys\nsys.stderr.write('failing on purpose')\nsys.exit(2)\n")
    timings = {}
    for label, script in (("normal", None), ("times_out", sleeper), ("fails", failer)):
        launch(runtime, label, cwd, first, thread=session, reporter=script)
        if review_appears(label, 6):
            raise RuntimeError("A review screen appeared; the probe stops without answering it.")
        count = len([t for t in wait_turns(runtime, session, 1) if t.get("status") == "completed"])
        started = time.monotonic()
        type_prompt(label, f"Reply with exactly: {label.replace('_', '-')}")
        rows = wait_turns(runtime, session, count + 1, 240)
        timings[label] = {"seconds": round(time.monotonic() - started, 1), "status": rows[-1].get("status")}
        close(label)
    results["reporter_failure_and_timeout"] = timings
    emit("failure-and-timeout", timings=timings)
    for path in store.pending():
        path.unlink()

    app_server_checks(runtime, store, cwd, first)


def app_server_checks(runtime: Runtime, store: SignalStore, cwd: str, first: str) -> None:
    # App Server sessions: hooks off (no signal); hooks on but no terminal mounts (nothing runs, nothing blocks) ----
    app_results = {}
    for label, options in (("hooks_off", None), ("hooks_on_without_mounts", [])):
        before = len(store.pending())
        if options is not None:
            runtime_module.NO_HOOKS, saved = options, runtime_module.NO_HOOKS
        status, requested = None, False
        try:
            with AppServer(runtime) as server:
                thread = server.call("thread/start", {"cwd": cwd, "sandbox": "read-only",
                                                      "approvalPolicy": "on-request"})["thread"]["id"]
                turn = server.call("turn/start", {"threadId": thread, "input": [
                    {"type": "text", "text": "Reply with exactly: app-server"}]})["turn"]["id"]
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    try:
                        message = server.events.popleft() if server.events else server.receive(deadline)
                    except runtime_module.RuntimeFailure:
                        requested = True  # an approval request: never answered; the turn is interrupted
                        server.call("turn/interrupt", {"threadId": thread, "turnId": turn}, timeout=10)
                        continue
                    params = message.get("params", {})
                    if message.get("method") == "turn/completed" and params.get("turn", {}).get("id") == turn:
                        status = params["turn"].get("status")
                        break
                server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
        finally:
            if options is not None:
                runtime_module.NO_HOOKS = saved
        time.sleep(2)
        app_results[label] = {"turn_status": status, "approval_requested_unanswered": requested,
                              "new_signals": len(store.pending()) - before}
    results["app_server_sessions"] = app_results
    emit("app-server", **app_results)

    # A drafting job (Suggest fields) runs no reporter ---------------------------------------------------------------
    from threading import Event
    from contexttree.composer import JobLimits, run_job
    from contexttree.project import Project
    from contexttree.prompting import SUGGEST_SCHEMA, suggest_request
    project = Project()
    job_node = project.create("Probe job", objective="Write a short greeting function.")
    before = len(store.pending())
    description = runtime.description
    output = run_job(runtime, job_node.id, suggest_request(project.prompt_inputs(job_node, False), []), SUGGEST_SCHEMA,
                     Event(), JobLimits(description.job_output_tokens, description.job_seconds))
    time.sleep(2)
    results["drafting_job"] = {"output_tokens": output.output_tokens, "new_signals": len(store.pending()) - before}
    emit("drafting-job", **results["drafting_job"])
    shutil.rmtree(SIGNALS / "terminals" / first, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
