#!/usr/bin/env python3
"""ContextTree's reporter for the native agent's lifecycle hooks (integration layer, pinned runtime).

The provider runs this file for three events in a terminal that ContextTree opened. It reads the event from its
input and one small policy file, appends one signal file, and prints at most one thing: additional context on the
prompt-submitted event, when the policy says the discovery instruction applies. It does nothing else: no network,
no other file. It never keeps the prompt or the answer: they are read with the event and discarded.

It fails open. On any error it exits successfully with no output, so a turn is never blocked. The hook command adds
"|| true", because an interpreter that cannot open this file exits with the code the provider treats as blocking.
Standard library only: it runs inside the terminal's namespace, where ContextTree's package is not available.
"""
import json
import os
import re
import sys
import time
import uuid

VERSION = "reporter-1"
INBOX = "/ct/signals"
POLICY = "/ct/terminal/policy.json"
# The provider's event for each command-line kind, and the neutral kind recorded in the signal.
KINDS = {"session-started": ("SessionStart", "session_started"),
         "prompt-submitted": ("UserPromptSubmit", "prompt_submitted"),
         "turn-stopped": ("Stop", "turn_stopped")}
STARTS = {"startup": "new", "clear": "new", "resume": "resumed", "compact": "compacted", "fork": "forked"}
ADDED = ("full", "reminder")
INPUT_LIMIT = 16 * 1024 * 1024
POLICY_LIMIT = 256 * 1024
IDENTIFIER = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


def identifier(value):
    return value if isinstance(value, str) and IDENTIFIER.match(value) else None


def read_policy():
    """The terminal's policy, or None when this process has no terminal identity or the file is unusable."""
    try:
        with open(POLICY, "rb") as stream:
            raw = stream.read(POLICY_LIMIT + 1)
        if len(raw) > POLICY_LIMIT:
            return None
        policy = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(policy, dict) or policy.get("policy") != 1 or not identifier(policy.get("terminal")):
        return None
    return policy


def decide(policy, session, cwd):
    """What to add to this prompt: ("full" | "reminder" | None, reason). Every condition must hold; otherwise
    nothing is added. ContextTree decides the conditions it knows (consent, the node's setting, identity) and the
    schedule; this checks that the session is the node's own."""
    if policy is None:
        return None, "no_terminal"
    if policy.get("add") is not True:
        return None, str(policy.get("reason") or "off")[:40]
    bound = policy.get("bound")
    if bound is not None:
        if session != bound:
            return None, "other_session"
    elif cwd != policy.get("folder") or session in (policy.get("excluded") or []):
        return None, "other_session"
    texts = policy.get("texts") or {}
    added = (policy.get("next") or {}).get(session, "full")
    if added not in ADDED or not isinstance(texts.get(added), str) or not texts[added].strip():
        return None, "no_text"
    return added, None


def write_signal(record):
    name = "%013d-%s.json" % (record["at"], record["id"])
    temporary = os.path.join(INBOX, "." + name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=True)
    os.rename(temporary, os.path.join(INBOX, name))


def run(argv, stdin):
    """Returns the text to print, or None. Raises on any error (the caller turns that into no output)."""
    event, kind = KINDS[argv[1]]
    raw = stdin.read(INPUT_LIMIT + 1)
    if len(raw) > INPUT_LIMIT:
        raise ValueError("input too large")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("hook_event_name") != event:
        raise ValueError("unexpected event")
    session = identifier(data.get("session_id"))
    if session is None:
        raise ValueError("no session")
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) and len(data.get("cwd")) <= 4096 else None
    policy = read_policy()
    record = {"signal": 1, "id": str(uuid.uuid4()), "kind": kind,
              "terminal": policy["terminal"] if policy else None, "session": session,
              "turn": identifier(data.get("turn_id")), "cwd": cwd,
              "start": STARTS.get(data.get("source")) if kind == "session_started" else None,
              "at": int(time.time() * 1000), "reporter": VERSION, "applied": None}
    output = None
    if kind == "prompt_submitted":
        added, reason = decide(policy, session, cwd)
        record["applied"] = {"applied": added is not None, "added": added or "none",
                             "version": str(policy.get("version"))[:40] if policy and added else None,
                             "epoch": policy.get("epoch") if policy and added else None,
                             "policy": policy.get("serial") if policy else None, "reason": reason}
        if added is not None:
            output = json.dumps({"hookSpecificOutput": {"hookEventName": event,
                                                        "additionalContext": policy["texts"][added]}})
    # The signal is written first: nothing is ever added to a prompt without a record of it.
    write_signal(record)
    return output


def main():
    try:
        output = run(sys.argv, sys.stdin.buffer)
    except BaseException:
        output = None
    if output:
        try:
            sys.stdout.write(output)
            sys.stdout.flush()
        except BaseException:
            pass
    os._exit(0)


if __name__ == "__main__":
    main()
