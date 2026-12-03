"""S2 WP1 follow-up: does the local model itself stop before a block's closing marker? (No provider involved.)

Runs inside tests/s2/ns-run.sh. Sends the same "reply with exactly this text" request straight to the local model
server through ContextTree's bridge, for the block form in use and two alternative closing markers, and records
whether the reply ends with the closing marker, its finish reason and its length.
Usage (inside the namespace): block_probe.py <samples> <label>
"""
from __future__ import annotations

import dataclasses
import json
import sys
import urllib.request

sys.path.insert(0, "/app")

from contexttree.runtime import BASE_INSTRUCTIONS, DESCRIPTION, MODEL, STATE, Runtime  # noqa: E402

BODY = """The retry only fails when two tests share the clock, so I fixed the fixture to give each test its own.

{open}
- title: Scheduler tests share the same static clock
  description: Give SchedulerTest its own clock instead of the shared static one
  why: It is the same defect in another suite and does not affect the retry fix
  context: SchedulerTest sets Clock.fixed() in a static initializer; OrderSyncIT did the same before this change
- title: Retry settings are duplicated in two modules
  description: Keep the retry settings in one place
  why: It is a cleanup unrelated to the flaky test
  context: orders/RetryConfig and sync/RetryConfig hold the same three values
{close}"""
VARIANTS = {"slash": ("[suggested-tasks]", "[/suggested-tasks]"),
            "end_word": ("[suggested-tasks]", "[end-suggested-tasks]"),
            "rule": ("=== suggested tasks ===", "=== end of suggested tasks ===")}


def main() -> int:
    samples, label = int(sys.argv[1]), sys.argv[2]
    Runtime.description = dataclasses.replace(DESCRIPTION, native_output_tokens=2048)
    runtime = Runtime()
    runtime.start()
    rows = []
    try:
        for name, (opening, closing) in VARIANTS.items():
            text = BODY.format(open=opening, close=closing)
            prompt = "Reply with exactly the following text and nothing else:\n\n" + text
            for number in range(samples):
                body = json.dumps({"model": MODEL, "max_tokens": 512, "messages": [
                    {"role": "system", "content": BASE_INSTRUCTIONS}, {"role": "user", "content": prompt}]}).encode()
                request = urllib.request.Request(f"http://127.0.0.1:{runtime.bridge.port}/v1/chat/completions",
                                                 data=body, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=180) as response:
                    reply = json.load(response)
                choice = reply["choices"][0]
                content = choice["message"].get("content") or ""
                row = {"variant": name, "run": number + 1, "finish": choice.get("finish_reason"),
                       "tokens": reply.get("usage", {}).get("completion_tokens"),
                       "ends_with_closing": content.strip().endswith(closing), "exact": content.strip() == text,
                       "tail": content[-60:]}
                rows.append(row)
                print(json.dumps(row), flush=True)
    finally:
        runtime.close()
    (STATE / "probe").mkdir(exist_ok=True)
    (STATE / "probe" / f"blocks-{label}.json").write_text(json.dumps(rows, indent=1))
    for name in VARIANTS:
        mine = [r for r in rows if r["variant"] == name]
        print(json.dumps({"variant": name, "complete": sum(r["ends_with_closing"] for r in mine),
                          "exact": sum(r["exact"] for r in mine), "of": len(mine)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
