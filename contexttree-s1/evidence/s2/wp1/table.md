| Measure | 144 tokens | 2048 tokens |
|---|---|---|
| Turns measured | 36 (36 completed) | 36 (34 completed) |
| Model requests | 49 | 121 |
| Output tokens per request: mean / max | 83 / 144 | 56 / 438 |
| Output tokens per turn: median / max | 96 / 496 | 104 / 2034 |
| Latency per turn, s: median / mean / max | 10.1 / 11.6 / 58.9 | 9.3 / 28.6 / 330.1 |
| Answers cut off at the budget | 11 of 36 turns (code, discovery, fit, steps, turn-1, turn-3) | 0 of 36 turns |
| Copy test (A.3 text, about 160 tokens): block complete | 0 of 3 (cut_off, cut_off, cut_off) | 0 of 3 (cut_off, cut_off, none) |
| Discovery stand-in: block complete / cut or unfinished / none | 2 / 0 / 1 of 3 | 1 / 2 / 0 of 3 |
| Malformed tool calls (server-reported) | 0 | 0 |
| Failed turns | 0 | 2 |
| Approval requests (left unanswered) | 0 | 0 |
| 6-turn conversation: input tokens of the last request, first → last turn | 3191 → 4181 | 3193 → 11018 |
| Compaction during the conversation | 0 | 0 |
| Server context errors | 0 | 0 |
