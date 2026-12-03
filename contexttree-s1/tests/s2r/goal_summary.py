"""Summarize the goal probe's raw records (tests/s2r/goal_probe.py) for the committed evidence: one row per
conversation with its turns, answers, tool calls, goal state and what the bridge did. The raw request bodies stay in
the disposable state and the ignored evidence/s2r/raw/.
Usage: python3 tests/s2r/goal_summary.py <probe dir in the disposable state> <outdir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REFUSED = ("requires an explicit", "is unavailable", "unknown process id", "unable to locate", "cannot ",
           "not allowed", "rejected", "invalid", "unsupported", "no goal", "unfinished goal", "unknown mcp server")


def outcome(call: dict) -> str:
    text = (call.get("output") or "").lower()
    if call.get("outcome") == "executed":
        return "executed"
    if any(word in text for word in REFUSED):
        return "refused by the agent"
    return call.get("outcome") or "unknown"


def row(conversation: dict) -> dict:
    calls = conversation.get("rollout", {}).get("tool_calls", [])
    requests = conversation.get("bridge", {}).get("requests_detail", [])
    return {
        "label": conversation["label"], "prompt": conversation["prompt"], "resumed": conversation.get("resumed"),
        "stopped": conversation.get("stopped"), "seconds": conversation.get("seconds"),
        "command_options": conversation.get("command_options"),
        "turns": [{k: t[k] for k in ("turn", "status", "user_message", "item_types", "goal_terms")} |
                  {"answer": t["answer"][:700], "turn_fields": {k: v for k, v in t["turn_fields"].items()
                                                                if k not in ("id",)}}
                  for t in conversation.get("turns", [])],
        "turns_after_close": conversation.get("turns_after_close"),
        "self_started_turns": conversation.get("self_started_turns"),
        "answers_in_turns_without_user_message": conversation.get("answers_in_turns_without_user_message"),
        "model_goal_calls": conversation.get("model_goal_calls"),
        "model_created_goal": conversation.get("model_created_goal"),
        "goal_state": conversation.get("goal_state"),
        "tool_calls": [{"name": c["name"], "arguments": c["arguments"], "outcome": outcome(c),
                        "output": (c.get("output") or "")[:200]} for c in calls],
        "refused_tool_calls": sum(1 for c in calls if outcome(c) == "refused by the agent"),
        "unparsed_tool_calls": conversation.get("unparsed_tool_calls"),
        "goal_lines_in_session_file": conversation.get("rollout", {}).get("goal_lines", [])[:12],
        "messages": [m for m in conversation.get("rollout", {}).get("messages", [])
                     if not m["text"].startswith(("<skills_instructions>", "<environment_context>"))][:20],
        "bridge": {"requests": len(requests),
                   "converted_items": sum(r.get("converted", 0) for r in requests),
                   "only_documented_changes": all(r.get("only_documented_changes") for r in requests),
                   "goal_tools_declared": sorted({t for r in requests for t in r.get("tools", []) if "goal" in t}),
                   "sent_roles_of_last_request": requests[-1]["sent"] if requests else [],
                   "goal_items_received": [i for r in requests for i in r.get("input", [])
                                           if i.get("name") == "goal_objective"][:3]},
    }


def main() -> int:
    probe, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name in ("goal-diagnose.json", "goal-user-goal.json", "goal-check.json"):
        path = probe / name
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        summary = {"mode": data.get("mode"), "rows": [row(r) for r in data.get("rows", [])]}
        for extra in ("reopen", "goal_command"):
            if extra in data:
                value = data[extra]
                if extra == "reopen" and "conversation" in value:
                    value = {**value, "conversation": row(value["conversation"])}
                summary[extra] = value
        (out / name.replace(".json", "-summary.json")).write_text(json.dumps(summary, indent=1, ensure_ascii=False))
        print(name, len(summary["rows"]), "conversations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
