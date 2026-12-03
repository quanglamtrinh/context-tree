# The first run of the s1 gate at f46dcf6 failed: the cause

The gate run at `f46dcf6` (`gates-f46dcf6954.txt`), then the final code commit, passed every gate except `s1`, which
failed after 286 s. As the handoff allows, it was repeated at the same commit and passed (`rerun/gates-f46dcf6954.txt`,
185 s, both `smoke-pass` lines). The wrapped-text fix `ed590ff` came afterwards, and every gate ran again there
(`evidence/s2r/gates-final/`). Raw logs and the disposable states are kept, not committed:
`evidence/s2r/raw/gates-final/s1-f46dcf6954.log`, `.smoke-src-f46dcf6954/.smoke-validation-iir5qoOa` (failed run) and
`-hGDZ08LN` (the repeat).

## What failed

The smoke's kill test (`tests/smoke_s1.py`, `s1_kill`) typed "CT_S1_KILL_ONE Reply with exactly: ready. No tools." in
a new node and waited for that turn to complete. It never did:
`AssertionError: No completed turn recorded for Kill test: CT_S1_KILL_ONE Reply with exactly: ready`. Every earlier step
of the smoke had passed.

## Cause: the agent's own state database was locked

- **The App Server could not start.** ContextTree reads conversations through the agent's App Server, and that process
  failed to start four times. Its log: "failed to initialize sqlite state runtime under /profile/codex: … database is
  locked" (twice while migrating `state_5.sqlite`).
- **The agent's terminal stalled.** Its session file for that conversation shows every step about 15.6 s after the
  last (times PST):

  | Time | Step |
  |---|---|
  | 13:44:29.970 | turn started |
  | 13:44:45.723 | initial context |
  | 13:45:01.351 | `world_state` |
  | 13:45:17.012 | turn context |
  | 13:46:03.509 | the typed prompt |
  | 13:46:18.934 | an item completed |
  | 13:46:51.768 | another item completed |

  The smoke gave up at about 13:47:00.
- **The model was not the cause.** The model server's log shows no request for 2 min 18 s in that window (relative
  times 2:03.5 to 4:21.8). Each of the 17 requests it handled in this run completed in 0.5–23.3 s.
- **A transaction was left open.** Only this state has a leftover rollback journal, `state_5.sqlite-journal` (last
  written 13:46:54): some provider process left a write transaction unfinished. Neither the passing repeat nor the
  earlier passing states have one.

## Why this is not an S2R defect

- **The error is new and rare.** "database is locked" appears in no other App Server log: 0 of 63 earlier disposable
  states, among them 14 at `2b042e2`, where priority 1 passed, 9 at the starting commit and 11 at S2's final commit. It
  appears in 1 of the 6 states of this run.
- **The new code adds no process or read.** The code after `2b042e2` (priority 2) starts no provider process and makes
  no provider read. Its workspace change reads ContextTree's in-memory ledger (`update_groups`), and the rest is
  display and data.
- **The smoke is unchanged.** `tests/smoke_s1.py` is the same as at the starting commit. The harness only gained the new
  modes.
- **The repeat was clean.** It passed at the same commit, with no lock error and no leftover journal.

This is recorded as a lock race between the agent's own processes, which share one profile database. It is not
resolved here, because it is outside ContextTree.
