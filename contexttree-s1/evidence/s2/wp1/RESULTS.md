# S2 WP1: the native output budget, before and after

**Decision:** the native output budget is **2,048 tokens** (`RuntimeDescription.native_output_tokens` in
`contexttree/runtime.py`, passed to the model server as `-n`). It was 144. Drafting jobs keep their own budget of
1,024, which their bridge applies to every job request.

## Method

- **Probe and namespace:** `tests/s2/output_probe.py`, run with `tests/s2/ns-run.sh` in a run.sh-like namespace. Each budget had its own disposable state.
- **Code under test:** commit `2601772`. The probe passed the budget as its only variable.
- **Sessions:** App Server test sessions in the native profile, configured as the native terminal uses it:
  - read-only sandbox;
  - on-request approvals;
  - the provider's command sandbox available.
- **Approvals:** none was answered (none was requested).
- **Prompts:** the same synthetic prompts at each budget, in two runs per budget (four runs, 72 turns in total):
  - eight single-turn prompts per round;
  - a six-turn conversation per run.
- **Block-fit prompts:**
  - **"fit"** asks the model to reply with the Appendix A.3 text (an answer and a valid two-item block);
  - **"discovery"** appends the Appendix A.1 instruction to a task prompt. This is a stand-in, because the hook that adds it as separate context does not exist yet in WP1.
- **Sources of the figures:**
  - the provider's own token usage;
  - the local server's per-request counts (`eval time … / N tokens`);
  - the server log, for malformed tool calls and context errors;
  - the persisted session files of these disposable profiles, for the tool calls.
- **Evidence:** `output-*.json` (per turn) and `table.md`; raw logs in the ignored `evidence/s2/raw/wp1/`.

## Measurements (36 turns per budget)

| Measure | 144 tokens | 2048 tokens |
|---|---|---|
| Turns measured | 36 (36 completed) | 36 (34 completed; 2 stopped by the probe after 330 s, see below) |
| Model requests | 49 | 121 |
| Output tokens per request: mean / max | 83 / 144 | 56 / 438 |
| Output tokens per turn: median / max | 96 / 496 | 104 / 2,034 (a looping turn, see below) |
| Latency per turn, s: median / mean / max | 10.1 / 11.6 / 58.9 | 9.3 / 28.6 / 330.1 (the looping turns) |
| Answers cut off at the budget | **11 of 36** (code, steps, fit, discovery, conversation turns 1 and 3) | **0 of 36** |
| Copy test (A.3 text, about 160 tokens): block complete | 0 of 3, all cut off at 144 | 0 of 3; the model stopped by itself before the closing line (152 tokens) |
| Discovery stand-in: block complete / unfinished / none | 2 / 0 / 1 of 3 | 1 / 2 / 0 of 3 |
| Malformed tool calls the server could not parse (HTTP 500) | 0 | 0 |
| Tool calls the provider rejected as invalid | 1 of 15 calls | 89 of 93 calls, 85 of them in two looping turns |
| Approval requests | 0 | 0 |
| Six-turn conversation: input tokens of the last request, by run | 3,191 → 5,069 and 3,195 → 4,181 | 3,193 → 4,261 and 3,191 → 11,018 (looping run) |
| Compaction during the conversations | 0 | 0 |
| Server context errors | 0 | 0 |

## What the measurements show

1. **Cut-offs.** At 144, almost a third of the turns ended mid-answer. At 2,048, none did, and the longest single answer used 438 tokens.
2. **Suggestion blocks.**
   - **At 144:** a block fits only when the answer before it is very short. The A.3 copy test never fit.
   - **At 2,048:** the budget is no longer the limit. In three of four unfinished blocks, the model stopped by itself before writing the closing `[/suggested-tasks]` line. The fourth copy answer had no block.
   - **Directly against the local server** (`tests/s2/block_probe.py`, `blocks-direct.json`), without the provider's system prompt, the same copy request mostly stopped after the first sentence. This held for all three closing forms tried. So this test cannot tell the closing forms apart, and the block syntax was not changed on its evidence.
   - **Status:** whether the lab model completes blocks is part of the outcome record (WP7), measured with the real mechanism.
3. **Latency.** The median per turn is unchanged (about 10 s). The mean and maximum at 2,048 are dominated by the two looping turns. A full 2,048-token answer would take about one minute at the observed 30–35 tokens per second.
4. **Malformed tool calls. These are not a consequence of truncation.**
   - The server-side JSON parse failure that S1.5 recorded did not occur in 72 turns.
   - **The kind seen here:** the model calls `exec_command` with a `justification` but without `sandbox_permissions`. The provider rejects the call, and the model repeats the identical call until the turn ends or is stopped (58 and 27 times in two 2,048 turns). The same loop appeared once at 144 (10 requests).
   - With 36 turns per budget, the difference in counts cannot be attributed to the budget.
5. **Context window.**
   - **What does not change:** the server context stays 12,288 tokens. Codex's own context-window setting is unchanged.
   - **Headroom:** a full-length answer now needs the request's input to stay below 10,240 tokens (12,144 at 144).
   - **Observed:** inputs ranged from 3,191 to 11,018 tokens. The 11,018 came from a run inflated by the repeated rejected tool calls, and that request produced 35 tokens without an error. No compaction occurred in six-turn conversations at either budget.

## Stability

2,048 ran without server errors, context errors or failed requests. The only turns that did not complete were the model's own tool-call loops, which also occur at 144. 2,048 is therefore used as the handoff proposes. No further tuning for the lab model was done.

**What changed besides native answers:** the checkpoint-metadata draft and the kept, unused fork-based drafting path run in the native profile without a request budget. They also get the server default, now 2,048 instead of 144. The checkpoint draft keeps its 85-second limit.
