"""Summarize tests/s2/output_probe.py runs into the before-and-after measurements of handoff S2, Section 2.10.
Usage: python3 tests/s2/output_summary.py <output-*.json>...   (prints Markdown)"""
from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict


def main() -> int:
    by_budget: dict[int, list[dict]] = defaultdict(list)
    errors: dict[int, list[str]] = defaultdict(list)
    for name in sys.argv[1:]:
        record = json.load(open(name))
        by_budget[record["budget"]].extend(record["rows"])
        errors[record["budget"]].extend(record.get("context_errors") or [])
    print("| Measure | " + " | ".join(f"{b} tokens" for b in sorted(by_budget)) + " |")
    print("|---|" + "---|" * len(by_budget))
    rows = defaultdict(list)
    for budget in sorted(by_budget):
        turns = by_budget[budget]
        per_request = [n for t in turns for n in t["server_output_tokens"]]
        per_turn = [sum(t["server_output_tokens"]) for t in turns]
        seconds = [t["seconds"] for t in turns]
        cut = [t for t in turns if t["cut_off"]]
        fit = [t for t in turns if t["prompt"] == "fit"]
        disc = [t for t in turns if t["prompt"] == "discovery"]
        conv = [t for t in turns if t["set"] == "conversation"]
        inputs = [max(t["input_tokens_per_request"] or [0]) for t in conv]
        rows["Turns measured"].append(f"{len(turns)} ({sum(t['status'] == 'completed' for t in turns)} completed)")
        rows["Model requests"].append(str(len(per_request)))
        rows["Output tokens per request: mean / max"].append(
            f"{statistics.mean(per_request):.0f} / {max(per_request)}")
        rows["Output tokens per turn: median / max"].append(f"{statistics.median(per_turn):.0f} / {max(per_turn)}")
        rows["Latency per turn, s: median / mean / max"].append(
            f"{statistics.median(seconds):.1f} / {statistics.mean(seconds):.1f} / {max(seconds):.1f}")
        rows["Answers cut off at the budget"].append(f"{len(cut)} of {len(turns)} turns ("
                                                     + ", ".join(sorted({t['prompt'] for t in cut})) + ")"
                                                     if cut else f"0 of {len(turns)} turns")
        rows["Copy test (A.3 text, about 160 tokens): block complete"].append(
            f"{sum(t['block'] == 'complete' for t in fit)} of {len(fit)} (" +
            ", ".join(t["block"] for t in fit) + ")")
        rows["Discovery stand-in: block complete / cut or unfinished / none"].append(
            f"{sum(t['block'] == 'complete' for t in disc)} / {sum(t['block'] == 'cut_off' for t in disc)} / "
            f"{sum(t['block'] == 'none' for t in disc)} of {len(disc)}")
        rows["Malformed tool calls (server-reported)"].append(str(sum(t["malformed_tool_calls"] for t in turns)))
        rows["Failed turns"].append(str(sum(t["status"] not in ("completed",) for t in turns)))
        rows["Approval requests (left unanswered)"].append(str(sum(t["approval_requested_unanswered"] for t in turns)))
        rows["6-turn conversation: input tokens of the last request, first → last turn"].append(
            f"{inputs[0]} → {inputs[-1]}" if inputs else "-")
        rows["Compaction during the conversation"].append(str(sum(t["compaction_item"] for t in conv)))
        rows["Server context errors"].append(str(len(errors[budget])))
    for name, values in rows.items():
        print(f"| {name} | " + " | ".join(values) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
