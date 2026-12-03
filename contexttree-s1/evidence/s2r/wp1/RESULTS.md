# S2R WP1: the agent's goals in the offline lab runtime

**Verdict: the hypothesis is not confirmed within the budget. Nothing about goals was changed.** The lab model never
created a goal itself in fifteen fresh conversations. The rest of the mechanism (the provider continuing a goal turn
after turn, the bridge presenting the goal as assistant text, and answers that restate goal bookkeeping) was observed
in full when the test itself set a goal with `/goal`, so goal activity stays a confound to watch in every later test.

## Method

- **Probe:** `tests/s2r/goal_probe.py`, run with `tests/s2r/ns-run.sh` in a run.sh-like namespace (no network) on the
  **build at the starting commit** (`.smoke-src-df46f17358`), in the disposable state `.smoke-s2r-goals`.
- **Hooks:** absent (no hook file in the profile).
- **Terminals:** each conversation is a fresh native terminal under tmux, started exactly as ContextTree starts a node's
  terminal (`Runtime.native_command`, the node's own folder, the product's tool configuration with the shell tool on),
  and receives one synthetic prompt typed by the test. After that the probe only watched and read.
- **What was read, all test-only and read-only:** the provider's turn listing; the provider's goal read for the
  conversation (`thread/goal/get`; nothing set, cleared or changed a goal); the session file in this disposable
  profile; every request the local bridge received and what it sent upstream, without headers (a test-only wrapper
  around `adapt_responses_request`, which checks that nothing but its two documented adaptations changed); the model
  server's log for tool calls it could not parse.
- **Prompts:** the prompt of test 1, and two broad requests of my own (an online bookstore; a CI/CD pipeline). Up to
  five fresh conversations each; a prompt would stop at the first conversation in which the model created a goal.
- **Stop rules per conversation:** 40 s without change after the last turn ended, eight turns, six minutes, or any
  screen that looks like a dialog (none appeared). Then 24 s more with the terminal closed, to see whether anything
  else starts a turn.
- **For the open questions only:** one conversation in which the test typed `/goal <the prompt of test 1>` in its own
  terminal (allowed for this diagnosis). It does not count toward confirming the hypothesis.

Evidence: `goal-diagnose-summary.json`, `goal-user-goal-summary.json`, `diagnose-events.txt`, `user-goal-events.txt`.
Raw records, with every request body, are in the ignored `evidence/s2r/raw/wp1/`.

## Results

| Prompt | Conversations | Model's own goal call | Goal afterwards (read-only) | Turns started by the provider | Tool calls (refused / unparsed) |
|---|---|---|---|---|---|
| Test 1 | 5 | 0 | none in all five | 0 | 1 (1 / 0): `list_mcp_resources` for an unknown server |
| Bookstore | 5 | 0 | none | 0 | 0 |
| CI/CD pipeline | 5 | 0 | none | 0 | 4 (0 / 0): `exec_command`, executed in the read-only sandbox |
| `/goal` set by the test | 1 | — | **active**, 12,230 tokens, 214 s | **8** (7 completed, the 8th interrupted when the probe closed the terminal) | 0 |

**The lab model's answers to the test-1 prompt** concern the request, though weakly: four say they cannot build the
application, three of them offering a template, a sample, or a framework instead; one asks about an MCP server after a
failed call. None mentions goals. The other prompts give similar answers (`goal-diagnose-summary.json`).

## The four questions

1. **Does the model call the goal-creation tool by itself?** Not once in fifteen fresh conversations: it called no
   goal tool at all, and the provider's goal read showed no goal afterwards. The three goal tools were declared in
   every request (`get_goal`, `create_goal`, `update_goal`). Earlier evidence shows the lab model can call goal tools
   unprompted: two `update_goal` calls appear in S2's own disposable test sessions (`.smoke-wp1-*`).
2. **What starts the following turns, and is there deterministic evidence?** With an active goal, the provider starts
   each continuation itself, immediately after the previous turn ends (every 40–60 s here), with no message from the
   user.
   - The session file marks each such turn: its `task_started` event carries `turn_attribution.turn_trigger: "goal"`, and
     the turn begins with an internal message, `<codex_internal_context source="goal">` "Continue working toward the
     active thread goal…", which the provider's turn listing does not show as a user message.
   - The provider's turn listing, which is how ContextTree reads history, carries no such field. Its turns have only `id`,
     `status`, `startedAt`, `completedAt`, `durationMs`, `rootTurnId`, `itemsView` and `error`, and the items of a
     continuation turn are just the agent's message.
   - The goal read (`thread/goal/get`) says only that the conversation has an active goal, not which turn continued it.
   - No turn started after the terminal was closed, so ContextTree's own history readers never continued a goal.
3. **What does the bridge send, and does it change anything else?** In every request of all sixteen conversations, the
   bridge changed nothing but its two documented adaptations; roles and order were otherwise preserved
   (`only_documented_changes` true for every request). In the `/goal` conversation, every request carried the
   provider's goal item (a tool result named `goal_objective` without a call ID), and the bridge sent it as an
   **assistant** message beginning "Codex goal context:" (8 conversions in 8 requests). The model server answered all
   eight requests that carried it. Reopening was not tested, because no adjustment shipped; the form was left as it
   is.
4. **In a turn without a user message, is there an agent answer the Timeline does not show?** Yes. Seven of the eight
   continuation turns ended with an agent answer, and the S2 Timeline shows such turns only as "Other activity".
   Every one restated goal bookkeeping: "The goal is active with no progress reported. The goal continues to progress
   toward the requested end state." That is the pattern of the user's test 1.

## What follows

- **Not confirmed:** the first link, the model creating a goal by itself after a broad request, was not observed. Under
  the handoff's rule nothing about goals changed: the provider's goal feature stays as it is for native terminals, and
  the bridge keeps its adaptation.
- **A confound to watch:** if a goal becomes active in a conversation, by the model or by `/goal`, the provider
  continues on its own and the lab model restates goal bookkeeping. Every later native test therefore records turns
  that started by themselves; the outcome record does so per cell (Section 10.3).
- **The Timeline (WP8, priority 2):** such turns hold agent answers worth showing. Through the provider's turn
  listing there is no deterministic evidence of the cause, so they get a neutral caption, not a goal label.
