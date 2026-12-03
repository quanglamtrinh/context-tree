# Final gates at c2f149a: runs that failed or were repeated, and why

All gates ran at the final code commit `c2f149a`, one after another (`gates-c2f149a82f.txt`). Results:

- **Passed:** unit (215 tests), launch, model-pin, s1, full, composer, s15, wp6, s2 (all three phases), and s2-update (both phases).
- **Repeated at the same commit** (`rerun/`):

| Gate | First run | Cause | Repeated run |
|---|---|---|---|
| s2-nav | Failed after 347 s, at the prompt sent after the worktree case | Before it, the agent's refusal had been read and its `git worktree list` showed no new worktree. The lab model then kept that turn streaming past the smoke's 240-second wait. ContextTree's local bridge logged the interrupted stream when the smoke shut down. This is the model's own looping, as measured in WP1 (`evidence/s2/wp1/RESULTS.md`) | **Passed** (138 s) |
| s2 | Passed, but none of the 10 requested blocks was valid, so this run created no real card | The lab model's rate of valid blocks (`evidence/s2/wp7/OUTCOMES.md`) | **Passed** (491 s), with all three phases. Two of 8 requested blocks were valid: **Fork** from one real card and **Save** from the other, then two restarts with no duplicate |
