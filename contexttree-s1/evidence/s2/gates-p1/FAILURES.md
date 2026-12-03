# Priority-1 gates: which runs failed, and why

The product code is the same at `c63f3ce`, `620ad03`, and every commit between them: only files under `tests/` changed (`git diff --stat c63f3ce 620ad03 -- contexttree run.sh` is empty).

- **Passed at `c63f3ce`:** unit (206 tests), launch, model-pin, s1, full, composer, s15, wp6.
- **Passed at `620ad03`:** s2-nav, and s2 with its two restart phases.

Every failed run is listed here with its cause. None was a product defect; each was fixed in the test and the gate was run again.

| Gate, commit | Where it stopped | Cause | Change |
|---|---|---|---|
| s2-nav, `7d09128` (an earlier, non-gate run) | Case 2, typing `/new` | The previous turn was still running, and the agent refused: "'/new' is disabled while a task is in progress." | `d7eb532`: wait for the turn's end in the agent's own session file before each TUI command, adoption, or reopening |
| s2, `1b38129` | Before the second prompt | The terminal was ready, but the model's answer said "…without escalated privileges". "escalated" is one of the approval-screen words of the shared readiness check, so the check sent no input and stopped. | None. The conservative shared check was left as it is |
| s2-nav, `c63f3ce` | Case 2, the worktree refusal | The agent did refuse ("git command failed: fatal: Needed a single revision") and created no worktree. But it draws the refusal in red, which the shared OCR's grey conversion loses on the dark background. | `8348d33`: the navigation smoke reads the red channel for this line |
| s2, `c63f3ce` | First restart phase, after phase 1 passed | With real cards present, their IDs overwrote the saved count of suggestions in the smoke's own verification file, so a count was compared with a list. The counts matched: 15 applied states, 2 suggestions, 3 saved tasks, 10 nodes. | `620ad03`: separate keys |
