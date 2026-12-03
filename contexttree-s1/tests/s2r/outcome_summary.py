"""Summarize the outcome record (tests/s2r/outcome_probe.py, five arms) for the committed evidence: a table per cell and
totals per arm. Whether an answer holds a valid task section is judged with the current parser (contexttree.tasks),
for every arm alike, and so is the S2 block of discovery-1 (discovery.parse_block), the format arm C asks for.
Relevance, naturalness and usefulness are judged by a person reading the answers, which are kept in full in the JSON
next to the table.
Usage: python3 tests/s2r/outcome_summary.py <outdir> <outcome-A.json> ... <outcome-E.json> [rerun files...]
A file given later may hold a cell again, only if that cell's prompt did not reach the agent as intended; the rerun
replaces it, and the earlier answer stays in outcomes.json under "replaced".
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from contexttree import discovery, tasks  # noqa: E402

ARMS = {"A": "prompt alone, no hooks", "B": "hooks active, discovery off", "C": "S2 instruction via hook (df46f17)",
        "D": "guidance in the prompt", "E": "guidance via hook"}


def persisted_prompt(state: Path, session: str) -> str:
    """The first user message the provider kept for a cell's conversation, in full, read from its session file in the
    arm's disposable state. The probe's own flag compared a shortened copy and is not used."""
    files = sorted(state.glob(f"provider/codex/sessions/**/*{session}.jsonl"))
    if len(files) != 1:
        raise SystemExit(f"No single session file for {session} in {state}.")
    for line in files[0].read_text().splitlines():
        d = json.loads(line)
        p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
        if d.get("type") == "response_item" and p.get("type") == "message" and p.get("role") == "user":
            text = "".join(c.get("text", "") for c in p.get("content", []) if isinstance(c, dict))
            if not text.startswith("<environment_context>"):
                return text
    return ""


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rows: dict[tuple[str, int], dict] = {}
    replaced = []
    for path in sys.argv[2:]:
        state = Path(path).resolve().parents[1]
        for row in json.loads(Path(path).read_text())["rows"]:
            persisted = persisted_prompt(state, row["session"])
            row["as_intended"] = persisted.strip() == row["sent"].strip()
            if not row["as_intended"]:
                row["persisted_prompt"] = persisted
            key = (row["arm"], row["number"])
            if key in rows:
                # A later file may only rerun a cell whose prompt did not reach the agent as the probe meant to send it.
                if rows[key]["as_intended"]:
                    raise SystemExit(f"Refusing to replace cell {key}: its prompt arrived as intended.")
                replaced.append({"arm": row["arm"], "number": row["number"], "rerun_file": path,
                                 "earlier": {k: rows[key].get(k) for k in ("session", "sent", "persisted_prompt",
                                                                           "answer")}})
            rows[key] = row
    cells, totals = [], {}
    for key in sorted(rows):
        row = rows[key]
        section = tasks.section(row["answer"])
        block = discovery.parse_block(row["answer"])
        heading = "proposed tasks" in row["answer"].lower()
        cell = {"arm": row["arm"], "number": row["number"], "kind": row["kind"], "prompt": row["prompt"],
                "as_intended": row["as_intended"], "persisted_prompt": row.get("persisted_prompt"),
                "stopped": row["stopped"],
                "first_turn_seconds": row.get("first_turn_seconds"), "turns": row["turns"],
                "self_started_turns": row["self_started_turns"], "tool_calls": row["tool_calls"],
                "refused_tool_calls": row["refused_tool_calls"], "unparsed_tool_calls": row["unparsed_tool_calls"],
                "added_by_hook": row.get("reporter"), "section": section.status, "section_detail": section.detail,
                "tasks": [i.title for i in section.items], "heading_written": heading, "s2_block": block.status,
                "answer": row["answer"], "answers_after": row.get("answers_after", [])}
        cells.append(cell)
        t = totals.setdefault(row["arm"], {"cells": 0, "as_intended": 0, "valid_sections": 0, "s2_blocks": 0,
                                            "headings": 0,
                                            "self_started": 0, "tool_calls": 0, "refused": 0, "unparsed": 0,
                                            "seconds": []})
        t["cells"] += 1
        t["as_intended"] += row["as_intended"]
        t["valid_sections"] += section.status == "valid"
        t["s2_blocks"] += block.status == "valid"
        t["headings"] += heading
        t["self_started"] += row["self_started_turns"]
        t["tool_calls"] += row["tool_calls"]
        t["refused"] += row["refused_tool_calls"]
        t["unparsed"] += row["unparsed_tool_calls"]
        if row.get("first_turn_seconds") is not None:
            t["seconds"].append(row["first_turn_seconds"])
    (out / "outcomes.json").write_text(json.dumps({"cells": cells, "totals": totals, "replaced": replaced}, indent=1,
                                                  ensure_ascii=False))
    lines = ["| Arm | Cells | Prompt arrived as intended | Heading written | Valid task section | Valid S2 block | "
             "Turns started by themselves | Tool calls (refused / unparsed) | First turn, median s |",
             "|---|---|---|---|---|---|---|---|---|"]
    for arm in sorted(totals):
        t = totals[arm]
        median = round(statistics.median(t["seconds"]), 1) if t["seconds"] else "-"
        lines.append(f"| {arm}: {ARMS[arm]} | {t['cells']} | {t['as_intended']} | {t['headings']} | "
                     f"{t['valid_sections']} | {t['s2_blocks']} | {t['self_started']} | {t['tool_calls']} ({t['refused']} / "
                     f"{t['unparsed']}) | {median} |")
    lines += ["", "| Arm | # | Kind | As intended | Section | Heading | Self-started | Tool calls (refused / unparsed) |"
              " First turn s | Answer (first 160 characters) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        answer = " ".join(c["answer"].split())[:160].replace("|", "/")
        lines.append(f"| {c['arm']} | {c['number']} | {c['kind']} | {'yes' if c['as_intended'] else 'no'} | "
                     f"{c['section']} | {'yes' if c['heading_written'] else 'no'} | {c['self_started_turns']} | "
                     f"{c['tool_calls']} ({c['refused_tool_calls']} / {c['unparsed_tool_calls']}) | "
                     f"{c['first_turn_seconds']} | {answer} |")
    for r in replaced:
        lines.append(f"\nCell {r['arm']}{r['number']} was run again ({r['rerun_file']}): in the earlier run the "
                     f"prompt did not reach the agent as intended. The earlier answer is kept in outcomes.json.")
    (out / "outcomes-table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:8]))
    return 0

if __name__ == "__main__":
    sys.exit(main())
