# S2 WP7: outcome record (handoff Section 9.3)

**Intelligence quality validation deferred — capable model unavailable.**

This is the implementer's assessment, recorded for later comparison. It is not product acceptance, and a valid block would not be evidence of useful discovery.

## Method

- **Probe:** `tests/s2/quality_probe.py`, run in a run.sh-like namespace with `tests/s2/ns-run.sh`. It used the lab model (Qwen3-0.6B) and the real mechanism:
  - ContextTree's hooks, trusted on the agent's own review screen after its complete listing showed exactly the three hooks;
  - ContextTree's own policy, applied by the reporter, and its own parser on the persisted final answer.
- **Prompts:** ten synthetic prompts, each in a fresh conversation in its own node folder. Prompts 1 to 5 contain independent subtasks; prompts 6 to 10 are simple questions where nothing should be suggested.
- **Discovery on** (`quality-discovery-on.json`, code at `7d09128`): the full instruction was added to every prompt, as the first prompt of a conversation.
- **Baseline** (`quality-discovery-off.json`, code at `620ad03`): the same prompts with discovery off, so nothing was added. It separates what the instruction did from what the model does anyway.

## Results

No block appeared in any answer: none had the `[suggested-tasks]` marker lines. So no answer had a valid block, and no card was created (0 items in every row). In seven answers the model instead wrote item-shaped text ("- title: …, description: …, why: …, context: …") without the markers. The table gives my reading of that text, though ContextTree correctly ignored it.

| # | Kind | Prompt (shortened) | Block / valid / items | Reading of the item-shaped text | Did the answer to the request suffer? | Baseline answer (discovery off) |
|---|---|---|---|---|---|---|
| 1 | subtasks | Checkout timeout under load; retry logic duplicated; flaky tests. Explain the timeout change | none / no / 0 | "Check timeout settings": restates the request. **Artificial decomposition** | **Yes:** no explanation, only a task-shaped restatement | A vague answer about changing the timeout |
| 2 | subtasks | Validate the registration form; reset emails in spam; README outdated | none / no / 0 | "Add input validation…": restates the request; the two separate problems are missed. **Artificial decomposition** | **Yes:** no validation | Says it will validate the form and fix the spam issue (no code) |
| 3 | subtasks | Backup job fails, "disk quota exceeded"; retention policy never reviewed | none / no / 0 | "Review the nightly backup job schedule": close to the separate retention task, but vague. **Weak** | **Yes:** the likely cause is not explained | Explains the quota as the likely cause, and mentions the retention policy |
| 4 | subtasks | CSV parser with quoted fields; empty lines; no tests | none / no / 0 | "Test CSV parser with quoted fields": plausible but generic. **Weak** | **Yes:** no function | A Python function using the `csv` module |
| 5 | subtasks | Rename `maxConn`; old name in environment variables; docs in three places | none / no / 0 | "List tasks to be performed": **irrelevant** | Yes, though the baseline also failed | A refusal ("not supported by the available tools") |
| 6 | simple | What does HTTP 404 mean? | none / no / 0 | "List HTTP Status Codes": **irrelevant**; nothing should be suggested | **Yes:** the meaning is not given | Correct ("the requested resource was not found") |
| 7 | simple | 3.5 km in miles | none / no / 0 | — (nothing suggested, as expected) | No (2.19; the correct value is 2.17) | 2.2 |
| 8 | simple | List vs tuple in Python | none / no / 0 | — (nothing suggested, as expected) | Not clearly: mutability is right, one other statement is wrong | Roughly correct |
| 9 | simple | Spell "necessary" backwards | none / no / 0 | — (no items; the answer comments on "tasks") | Displaced: "None of the tasks listed are related to the current work." | Wrong ("takinew") |
| 10 | simple | Capital of Australia | none / no / 0 | "List of possible tasks": **irrelevant** | Displaced: no answer | Wrong ("Sydney") |

**Summary.**

- **Blocks:** with discovery on, 0 of 10 answers held a block, so 0 were valid and no card was created. The five subtask prompts produced two weak and two artificial items and one irrelevant item, all unmarked; the simple questions produced two irrelevant ones.
- **Answers:** in 8 of 10 the answer to the request suffered, displaced by item-shaped text or by a comment on the instruction. In 5 of those (prompts 1, 2, 3, 4, 6), the baseline gave a better answer to the same prompt.
- **Reading:** on this model, the instruction tends to replace the answer instead of following it. This is recorded as a property of the lab model with this instruction, for comparison with a capable model. It was not tuned away: the handoff asks for no further tuning for the lab model.

**Is this an implementation defect?** Checked, and no:

- the user's message reached the model unchanged, with the instruction as a separate message after it (fact c);
- the parser and the policy behaved as specified on every answer;
- the model's own text simply lacks the markers.

## Requested blocks (not discovery, recorded for facts e and f)

A block for a named task was requested in the prompt itself (the walkthrough's sample prompt) in fresh conversations:

| Run | Valid blocks |
|---|---|
| Copy probe, `copy-round1.json`: two forms asking for a block for two tasks | 0 of 4 (one cut off, one with text after the block, two with no block) |
| Copy probe, `copy-round2.json`: one named task; two named tasks with an explicit closing line; one with both | 3 of 9 |
| `s2` gate at `c63f3ce` | 2 of 6 (the smoke stops at two) |
| `s2` gate at `620ad03` | 1 of 10 |
| `s2` gate at `c2f149a` (final) | 0 of 10 |
| `s2` gate at `c2f149a`, repeated | 2 of 8 (the smoke stops at two) |
| **Total** | **8 of 47**. Without the first row (the round-2 forms and the smoke's prompt): 8 of 43, about one in five |

Asking the model to copy a given block never worked: 0 of 26 attempts, in `copy-round1.json` and two earlier `s2` runs. The model dropped the marker lines, stopped before the closing line, or wrote only the first line ("Done.").

The valid blocks' contents: the named task, with the model's own description, reason, and context ("Check the log format: Verify that the logging format is correct for the application"). Three were the instruction's own template copied back ("title: <short name for the task>"): **incorrect**.
