# S2 report: Signals and Discovery

ContextTree task S2, on the working copy `~/contexttree-lab/contexttree-s1`, branch `implementation`. Every result below comes from a run made in this task; raw logs are in the ignored `evidence/s2/raw/`, and the summaries and records named here are committed under `evidence/s2/`.

## 1. Model, date, and the state of what must not change

- **Model and effort:** Opus 5.5, reasoning effort xhigh, as the user confirmed at the start of the task.
- **Date:** 1 and 2 December 2026 (PST).
- **Running instance:** none from the working copy, checked before any change. An idle Konsole shell had its working directory there; it was left alone.
- **The user's `.lab-state`:** not read, copied, or changed. No hook was installed or trusted there. Every run used disposable `.smoke-*` state.
- **The original prototype** (`~/contexttree-lab/contexttree-prototype`):
  - Before (`evidence/s2/state-before/repo-state.txt`): branch `experiment/native-composable-workspace` at `a4e0a57`. It already had 7 modified and 4 untracked files when this task started; they were recorded by checksum.
  - After: unchanged: the snapshot after the final gates is byte-identical to the one before (`evidence/s2/state-after/COMPARISON.md`).
- **The runtime bundle** (`~/contexttree-lab/agent-integration-poc/sandbox/runtime`):
  - Before: 6,982 entries, listing digest `abe6f7bc…`. Key files: `codex` `ad83b94c…`, `llama-server` `c2a111b9…`, `model.gguf` `da2572f1…`.
  - After: unchanged: the listing and the three key digests are byte-identical (`evidence/s2/state-after/COMPARISON.md`).

## 2. Commits

- **Starting commit:** `b369bd490262ee11953b594d3d299594ff407be2` (`b369bd4`).
- **Final commit:** the last commit on `implementation`, which adds this report, the walkthrough, the README section, and the final evidence.
- **Final code commit:** `c2f149a82f47e8e6b45b2c7b8d26de277ce3b98a` (`c2f149a`). Every final gate ran there.

| Work package | Commits |
|---|---|
| WP0 preconditions and baseline | `ce0059e` |
| WP1 native output limit | `2601772`, `e9e1b24` |
| WP2 provider configuration | `c27339d` |
| WP3 signals | `61402b8`, `32e78f0`, `2888fd3` |
| WP3–WP6 workspace integration (signals, identity, discovery, cards) | `96a3132` |
| WP6 fix found while writing the walkthrough | `ac776a1` |
| WP7 smokes, probes, outcome record | `e7969cd`, `74e9808`, `7d09128`, `d7eb532`, `e3f9832`, `8e57a02`, `6a2d3a5`, `1b38129`, `134c1cc`, `c63f3ce`, `82759a7`, `bb624de`, `8348d33`, `620ad03`, `6b5b11e`; evidence `a06acd9` |
| WP8 Update parent (priority 2) | `d8999e5` (with WP9), `fb518c4` (native check) |
| WP9 carried-over items (priority 2) | `d8999e5` (with WP8), `c2f149a` |
| Documents and final evidence | the final commit |

## 3. What was built, and what was deferred

### Priority 1 (all built)

- **WP1, native output limit.** `RuntimeDescription.native_output_tokens` in `contexttree/runtime.py`, bounded by a ceiling of 2,048, is passed to the model server. It is now 2,048 (it was 144). Drafting jobs keep their own 1,024 through their bridge.
- **WP2, provider configuration.** `contexttree/tomledit.py` is a conservative editor. It changes only the entries ContextTree owns and keeps every other line, including the agent's trust records, byte for byte.
  - The native profile is merged at every start; the private drafting profile is still written in full, as Section 2.4 allows.
  - A file it cannot edit safely makes ContextTree refuse to start, say why, and leave the file unchanged.
- **WP3, signals.**
  - `contexttree/reporter.py` is the hook command: standalone, run as `/usr/bin/python3 -I -S -B /ct/reporter.py <event> || true`. It writes the signal file first. Its only output is additional context, on the prompt-submitted event, and only when its terminal's policy says so. Any error gives a successful exit with no output.
  - `contexttree/signals.py` is the signal store: an inbox, idempotent processing, a bounded processed log, diagnostics, and one policy file per terminal.
  - `contexttree/codex.py` installs, removes, and lists the hooks, and maps the agent's listing to a status: not installed, waiting for review, active, changed, switched off, or unknown while checking. The lifecycle-signal capability is true only when the hooks are installed and trusted.
  - Every App Server process runs with hooks switched off. The listing uses a dedicated process, described in Section 12.
  - Each native terminal gets three mounts: the reporter, its own policy folder (read-only), and the inbox.
  - The setup panel (`contexttree/signals_view.py`) uses the Appendix B wording. Its status is on the **Signals and discovery** button and is checked periodically.
- **WP4, identity with signals** (`contexttree/identity.py`, `contexttree/ui.py`).
  - The four identity states. A node binds from a signal only after history confirms the session.
  - The confirmed-mismatch panel offers **Adopt it as a new node** (with **Keep this terminal with the new node**), **Go to “…”**, and **Reopen this node's conversation here**.
  - While a mismatch is possible or confirmed, copying the prepared prompt, recording receipts, and adding the discovery instruction are paused for that terminal. With identity only assumed, S1 behavior applies.
- **WP5, discovery policy** (`contexttree/discovery.py`).
  - Consent in the setup panel. After consent, new nodes start with discovery on and earlier nodes stay off.
  - The per-node setting, and a policy per terminal that the reporter applies.
  - The schedule: the full text at the first prompt, after switching on again (a new epoch), and after a compaction mark; the reminder otherwise.
  - The applied state is recorded once per turn from the signal. Turn Details show it.
- **WP6, suggestions and cards** (`contexttree/discovery.py`, `contexttree/timeline.py`, `contexttree/ui.py`).
  - An all-or-nothing parser, and idempotent suggestion records with the state machine.
  - Cards with **Fork**, **Save for later**, **More**, and **Dismiss** in the overflow. The density rule: full cards on the three most recent own turns; older open suggestions collapse to "n suggestions".
  - The Outline count, and the answer without its block only when it was parsed, with **Show the original answer**.
  - Fork from a card goes through the S1 Fork, with its pending-operation recovery. Save from a card has origin `suggested`.
  - Schema 4 and its migration.
- **WP7:** the smokes `s2` (three phases) and `s2-nav`; probes under `tests/s2/`; the outcome record; README, walkthrough, and this report.

### Priority 2

All four priority-2 items were built, after priority 1 was verified at `a06acd9`.

- **WP8, Update parent** (`contexttree/updates.py`, `contexttree/updates_view.py`, `contexttree/timeline.py`, `contexttree/ui.py`).
  - Publishing: a person-written update, at any time, without completing the child, from **Update parent…** at node level or from a turn's **Update parent**. Optional references to the child's turns (with turns "new" since its previous update marked as a hint), checkpoints, and artifacts. Optionally it replaces an earlier update.
  - In the parent's Timeline: "Updates from child nodes", grouped by child, with links to the sources. In the child: a marker.
  - **Use in next prompt** adds the update to the parent's selected context, as background labelled with its source. From there it follows revisions and receipts; a replaced update that had been sent says "superseded after it was sent".
  - No native turn, no change in the parent's conversation, knowledge, or conflicts.
- **WP9** (Section 2.10):
  - Suggest fields accepts zero to five suggestions, and none is the graceful no-op ("The model proposed no further aspects. Nothing was added."). The instruction now says that proposing nothing is valid (version `suggest-instruction-2`).
  - A Build prompt or Suggest fields job that was running when ContextTree closed is reported once in the Prompt tab after the restart. It is neither resumed nor retried.
  - The suggestions area shows its explanatory note once, and only when a suggestion has an example.

### Deferred

Nothing was deferred.

- **Unsupported:** `/new` into a new Git worktree. The agent refuses it in this layout and nothing changes (Section 7).
- **Not verified natively, covered by unit tests:**
  - Reopen from a mismatch with a conversation that belongs to no node;
  - Dismiss on a card;
  - a zero-suggestion answer from Suggest fields, which the lab model did not produce;
  - the interrupted-job notice, which would need ContextTree to be killed during a job.

## 4. Results by layer

### 4.1 Deterministic correctness (Section 9.1)

215 unit tests pass at the final code commit `c2f149a` (`python3 -B -m unittest discover -s tests`). The S2 checks, by item:

| Item of Section 9.1 | Tests |
|---|---|
| Reporter | `tests/test_reporter.py` (11), with recorded inputs from the earlier investigation (`tests/fixtures/hook-inputs-inv1.jsonl`) |
| Signal processing | `tests/test_signals.py` (10): idempotent also after a restart, replay of signals written while closed, bounded store, unusable files. `tests/test_signals_ui.py`: an unknown terminal is not used for identity; a signal never creates or changes a Turn Record. Without signals, the S1 reconciliation tests pass unchanged |
| Configuration ownership | `tests/test_tomledit.py` (9, including the agent's own files written after trust, cross-checked with Python 3.11 `tomllib`); `tests/test_runtime.py` |
| Setup | `tests/test_hooks.py` (9): Install and Remove only their entries, idempotent; every status value; no code path that sends keys, writes a trust record, or passes a bypass flag |
| Identity | `tests/test_signals_ui.py`: binding only when confirmed, the four states, each confirmed-mismatch case and resolution, no duplicate node, results attached to the requesting node and session, S1 behaviour without signals |
| Policy and applied state | `tests/test_discovery.py` (18), `tests/test_reporter.py`, `tests/test_signals_ui.py`: each condition, the four rows of the schedule, the applied state set once (a later change of the setting affects only the next prompt, and an earlier turn is not reinterpreted), the full text again after switching on, a child follows its own setting. A private session gets nothing: every App Server and drafting process runs with hooks off and without the reporter's mounts (`tests/test_runtime.py`) |
| Parsing | `tests/test_discovery.py`: valid, none, malformed, cut off, item without title or description, more than five, over-long fields, not at the end, code block and quotation, control characters, the Appendix A.4 texts. No case yields a partial set |
| Policy at the suggestion layer | `tests/test_discovery.py`: no cards without an applied state that says discovery applied, even with a valid block |
| Suggestion records | `tests/test_discovery.py`, `tests/test_signals_ui.py`: idempotent across reconciliation, re-reads and a restart; none for inherited turns; no merging by title; the state machine |
| Cards | `tests/test_signals_ui.py`: prefilled Fork and Save, origin, markers, density, the Outline fact, the block hidden only when parsed, the original answer |
| Fork from a card | `tests/test_signals_ui.py`: the S1 pending-operation recovery for a fork started from a suggestion, and a refusal that keeps it open |
| Neutrality | `tests/test_neutrality.py` (stricter, see Section 10) |
| Migration | `tests/test_migration.py` (12): backup first, refusal with the file untouched, the real schema-3 states of the starting commit (`tests/fixtures/schema3-*.json`) |
| Regression | every earlier test passes; intentional changes in Section 10 |

### 4.2 Native integration (Section 9.2)

Real Codex CLI 0.172.0, App Server, hooks, and the lab model, in disposable state on a private Xvfb display. **Final gates, all at the final code commit `c2f149a`** (`evidence/s2/gates-final/`), run one after another: unit, launch, model-pin, s1, full, composer, s15, wp6, s2-nav, s2, and s2-update. All passed. `s2-nav` failed once: the lab model kept one turn streaming past the 240-second wait. Its rerun at the same commit passed (`evidence/s2/gates-final/rerun/`). Priority 1 had passed the same gates before priority 2 began (`evidence/s2/gates-p1/`). Every failed run and its cause is in `evidence/s2/gates-p1/FAILURES.md` and `evidence/s2/gates-final/FAILURES.md`.

**The six facts:**

| # | Fact | Result | Evidence |
|---|---|---|---|
| a | The hook was really invoked | **Yes.** In a real TUI session after trust, the reporter ran at the first prompt, and its signals triggered three reconciliation rounds. With the review declined, it never ran (no signal) | `evidence/s2/gates-final/s2-events-c2f149a82f.txt` (`s2-bound-from-signal`, `s2-declined`); `evidence/s2/wp3/RESULTS.md` |
| b | The signal was really received | **Yes.** ContextTree processed them and acted. It bound the new node 2.2 s after the prompt, and with the reconciliation timer stopped, the turn reached the Timeline by three signal-triggered rounds alone | `evidence/s2/gates-final/s2-events-c2f149a82f.txt` (`s2-bound-from-signal`: `hook_rounds` 3, `tick_rounds` 0) |
| c | The context was really added to the native request | **Yes.** The agent's own session file holds the user's message unchanged, followed by a separate developer message. Checked in that file: the full text at the first prompt, the reminder at the second, no added message with discovery off, and the full text after `/compact`. After switching on again, the recorded applied state is "full" | `evidence/s2/gates-final/s2-events-c2f149a82f.txt` (`s2-bound-from-signal`, `s2-schedule`, `s2-compaction`) |
| d | Persisted history was really read | **Yes.** Every Turn Record came from the agent's persisted history (`thread/turns/list`), the compaction turn included. A signal never creates a record | `evidence/s2/gates-final/s2-events-c2f149a82f.txt` (`s2-without-signals`, `s2-declined`, `s2-compaction`); `tests/test_signals_ui.py` |
| e | The model really produced a suggestion | **Yes, when the prompt asks for a block** for named tasks: 2 of 6 attempts at `c63f3ce`, 1 of 10 at `620ad03`, 0 of 10 and then 2 of 8 at the final commit `c2f149a`, and 3 of 9 in the copy probe. Never in ordinary prompts (0 of 10), and never by copying given text (0 of 26) | `evidence/s2/gates-p1/s2-events-*.txt`, `evidence/s2/gates-final/`, `evidence/s2/wp7/` |
| f | A card was really created from valid provider output | **Yes.** At `c63f3ce`, two real cards: **Fork** from one (form prefilled, child bound, parent unchanged, block hidden only because it was parsed) and **Save** from the other. At `620ad03`, **Fork** from a real card, then two restarts with no duplicate. **At the final commit `c2f149a`** (the repeated `s2` run): **Fork** from one real card and **Save** from another, then two restarts with no duplicate. | `evidence/s2/gates-p1/s2-events-c63f3cee75.txt`, `…-620ad03047.txt`; `evidence/s2/wp7/screens/s2-real-cards-c63f3ce.png` |

**The checks:**

Final run unless noted; events in `evidence/s2/gates-final/s2-events-c2f149a82f.txt` and `evidence/s2/gates-final/s2-*-events-c2f149a82f.txt`.

| # | Check | Result |
|---|---|---|
| 1 | Install; listing; declined review | **Pass.** The agent's complete listing showed exactly ContextTree's three hooks, untrusted; status "waiting". With the review declined: no reporter run, and turns recorded from history as in S1.5 |
| 2 | Trust, then status | **Pass.** After "Trust all and continue" on the agent's screen: status "active", three trust records written by the agent, capability `lifecycle_signals` true |
| 3 | Trust over two restarts | **Pass.** Both restarts: status "active", no review screen again, trust records unchanged, signals after the restart |
| 4 | Binding from the first prompt; Timeline from signals | **Pass.** Bound in 2.2 s. The turn reached the Timeline by signal-triggered rounds only, with the timer stopped. Identity "established" |
| 5 | Schedule; compaction | **Pass.** Full, reminder, nothing when off, full when switched on again. Compaction **verified**: the history mark came first and a signal mark followed; the prompt after `/compact` got the full text (Section 5) |
| 6 | Setting changed during a turn | **Pass.** The running turn kept its recorded state ("reminder"); the next prompt got nothing |
| 7 | Child with discovery off | **Pass.** Nothing added and no card, although the child's own answer held a block |
| 8 | Build prompt and Suggest fields | **Pass.** Both accepted; no reporter run (no new signal) |
| 9 | A failing and a timing-out reporter | **Pass.** Turns completed in 3.7 s and 12.9 s; Timeline, Fork, and Save for later worked |
| 10 | Navigation | **Pass** (Section 7). The rerun passed at `c2f149a`; the first run stopped when the lab model kept a turn streaming past 240 s |
| 11 | Real cards: Fork, Save, restart, no duplicate | **Pass at `c63f3ce`** (Fork and Save) **and `620ad03`** (Fork; two restarts, no duplicate). **Pass at the final commit `c2f149a`** in the repeated run: Fork and Save from real cards, two restarts, no duplicate (`evidence/s2/gates-final/rerun/`). The first final run had no valid block in ten attempts. Unit tests cover Save, restarts, and re-reads in full |
| 12 | Signals not installed | **Pass.** The `s2` smoke's first phase (no signals; turns from history). Also every S1 and S1.5 smoke, all of which run without signals |
| 13 | Existing smokes | **Pass:** model-pin, s1, full, composer, s15, wp6, and the launch check. Intentional test changes are in Section 10 |

### 4.3 Intelligence quality (Section 9.3)

Recorded in Section 8. Not product acceptance.

### 4.4 Human workflow validation (Section 9.4)

The walkthrough is `reports/s2-walkthrough.md`. No human has performed it, and this report makes no usability claim. The user's own installation and trust of the hooks belongs to it and was not performed here.

### 4.5 Priority 2 (Section 9.5)

Each item is accepted separately.

| Item | Deterministic tests | Native check | Result |
|---|---|---|---|
| **Update parent** | `tests/test_p2.py` (6): publish at any time, the parent's Timeline with sources, the child's marker, use in next prompt with revisions, replaces with the after-sending note, knowledge and conflicts untouched, persistence | `s2-update` smoke at `c2f149a`. Publishing left the parent's native turns and session file unchanged. **Use in next prompt**, then the test's own paste, sent the update; the receipt was observed and recorded it as sent. A replacement then said "superseded after it was sent", and a restart kept everything | **Accepted** |
| **Suggest fields, zero to five** | `tests/test_suggest.py`: one to five accepted, six refused, an empty list is the "no new" no-op | The new instruction and schema were used by every native Suggest fields run in the final gates (s15, composer, s2), each with accepted results. The lab model never returned an empty list | **Accepted** |
| **Interrupted job** | `tests/test_p2.py`: reported once after the restart, in the Prompt tab; neither resumed nor retried | Not needed: no runtime interaction beyond ContextTree's own state | **Accepted** |
| **The suggestions note once** | `tests/test_p2.py`: one note for the area, none without examples, none while empty | Not needed | **Accepted** |

## 5. The unknowns of Section 5.4

1. **Does the reporter receive an environment value set at terminal launch?** **Yes** (`evidence/s2/wp3/RESULTS.md`). ContextTree still identifies a terminal by its mounted policy folder, not by the environment.
2. **Does the agent's trust cover only the hook definition, or also the script's content?** **Only the definition:** the command and its settings (`evidence/s2/wp3/RESULTS.md`).
   - A changed `reporter.py` behind the same command was not reviewed again.
   - So an update of ContextTree that changes the script is not reviewed again; one that changes the command is (Section 13).
3. **What happens at later starts after "Continue without trusting"?** **The review screen appears again at every start,** for new and resumed conversations (`evidence/s2/wp3/RESULTS.md`; the `s2` smoke). The agent writes no decline record, and the status stays "waiting for your review".
4. **Can compaction be detected reliably?** **Yes, from the persisted history:** a compaction is a turn that holds the agent's context-compaction item.
   - **In the real workspace** (the `s2` smoke, in every run since `c63f3ce`, the final ones included): after `/compact`, the next reconciliation read the compaction turn and marked it. The terminal's policy then scheduled the full text, and the next prompt got it.
   - **A compaction signal** ("session started: compacted") also arrived, but only with the next prompt, too late for that prompt; the history mark came first. During `/compact` itself no signal arrived (quality probe).
   - **Residual window:** a prompt sent within one reconciliation interval after the compaction ends gets the reminder, and the full text comes with the following prompt. The interval is 3.5 s while the terminal is open. The interval fallback is not used (`discovery.FULL_EVERY` stays `None`).
5. **How often does the lab model produce a valid suggestion block?** **Rarely** (`evidence/s2/wp7/OUTCOMES.md`).
   - **Ordinary prompts with discovery on:** 0 of 10 answers held a block.
   - **Asked to copy a given block:** 0 of 26 attempts.
   - **Asked to write the block for named tasks** (the walkthrough's sample prompt and its variants): 3 of 9 in the copy probe. In the `s2` gate runs: 2 of 6 at `c63f3ce`, 1 of 10 at `620ad03`, and 0 of 10, then 2 of 8 in a repeated run, at the final commit `c2f149a`. Together that is 8 valid blocks in 43 requests, about one in five. Three of the eight were the instruction's own template copied back.

## 6. The native output limit

**Chosen: 2,048 tokens**, the value the handoff proposes. Measured before and after with the same synthetic prompts, 36 turns per budget (`evidence/s2/wp1/RESULTS.md`):

| Measure | 144 | 2,048 |
|---|---|---|
| Answers cut off at the limit | 11 of 36 | 0 of 36 |
| Output tokens per request, mean / max | 83 / 144 | 56 / 438 |
| Latency per turn, median | 10.1 s | 9.3 s |
| A suggestion block fits completely | never in the copy test (cut off at 144) | the limit no longer decides it; the model itself stopped before the closing line |
| Malformed tool calls the server could not parse | 0 | 0 |
| Tool calls the agent rejected | 1 of 15 | 89 of 93, 85 of them in two looping turns |
| Context window | server context 12,288 | unchanged; a full-length answer needs the input below 10,240; no context error, no compaction in six-turn conversations |

- The rejected calls are the model calling `exec_command` with a justification but without the permission field, and repeating the call. The same loop appeared once at 144. With 36 turns per budget, the difference cannot be attributed to the budget; it is not a consequence of truncation.
- **Side effect:** the checkpoint-metadata draft and the unused fork-based drafting path run without a request budget, so they also get the server default, now 2,048 instead of 144. The checkpoint draft keeps its 85-second limit.

## 7. Navigation

Verified on the real runtime by the `s2-nav` smoke (one command, `bash tests/s1/smoke-at.sh <commit> s2-nav`) and the navigation probe (`evidence/s2/wp4/nav-probe.json`). In every case, nothing was rebound until a choice was made.

| Case | What the signals and history showed | What ContextTree did | Resolution exercised |
|---|---|---|---|
| `/new` in the same folder ("Use current Git worktree") | A new session ID, start "new", same folder; history confirmed it | Confirmed mismatch naming that session as belonging to no node. Copying and receipts were paused there. That nothing is added to prompts during a mismatch is shown by the unit tests; this smoke never allowed discovery | **Adopt, keeping the live terminal:** the terminal moved to the adopted node, and the original node kept its own conversation |
| `/new` again, later | As above | As above | **Adopt without keeping the terminal:** the terminal closed after "Close the terminal?" was confirmed. A second Adopt of the same session changed nothing (no duplicate node) |
| `/resume` of another node's conversation, from the agent's own list | That node's session ID, start "resumed" | Confirmed mismatch naming that node | **Go to** selected it; **Reopen this node's conversation here** reopened the own conversation by exact ID, and identity became established again |
| `/new` into a new Git worktree ("Create new Git worktree") | The agent refused: "git command failed: fatal: Needed a single revision" while the disposable repository had no commit; "requested base does not contain a safe working directory .sessions/<node>" once it had one (probe) | Nothing: the terminal stayed on its conversation, and the next prompt was recorded there | **Unsupported in this layout.** `git worktree list` in the disposable repository showed only the workspace itself, so no worktree was created |

Screens: `evidence/s2/wp7/screens/s2-nav-*.png`.

## 8. Outcome record (Section 9.3)

**Intelligence quality validation deferred — capable model unavailable.**

The full record is `evidence/s2/wp7/OUTCOMES.md`, with the answers in `quality-discovery-on.json` and `quality-discovery-off.json`.

- **Method:** ten synthetic prompts on the lab model, with discovery on through the real mechanism. Five had independent subtasks; five were simple questions.
- **Blocks:** none of the ten answers held a block (no marker lines), so none was valid and no card was created.
- **Item-shaped text:** seven answers held unmarked item-shaped text instead. My reading:
  - subtask prompts: two artificial decompositions (restating the request), two weak items, one irrelevant item;
  - simple questions: two irrelevant items, where nothing should have been suggested.
- **Answers:** eight of ten answers to the request suffered, displaced by that text or by a comment on the instruction. In five of them, the same prompt with discovery off (the baseline) got a better answer.
- **Conclusion:** on this model the instruction tends to replace the answer instead of following it. This is recorded, not tuned away.
- **Not a defect:** the message reached the model unchanged, with the instruction as a separate message, and the parser and the policy behaved as specified.

## 9. Fixture keystrokes on provider screens

All of them were sent by the test harness, never by ContextTree's product code, which sends no keys to the native TUI. They went only to terminals the tests started, in disposable state with its own provider home and synthetic data, offline, on a private Xvfb display or under tmux in a namespace without network.

| Screen | Where | Keys and choice | Conditions shown to hold |
|---|---|---|---|
| The agent's hook review ("Hooks need review") | `s2` smoke: once declined, once trusted. `s2-nav` smoke: trusted. Hook probe: declined, then trusted. Nav, quality, and copy probes: trusted | Down and Enter for "Trust all and continue"; Down, Down, Enter for "Continue without trusting" | Before every decision, the code asserted the agent's own listing (`hooks/list`): exactly ContextTree's three hooks, by count and command, untrusted or modified. Since `bb624de` it reads the complete listing, every source included, so it also proves that no other hook was present (the `s2` and `s2-nav` gates at `620ad03` and `c2f149a`, and the baseline of the outcome record). Earlier runs (the hook, nav, quality, and copy probes, and earlier smokes) checked the hooks listed from ContextTree's own file, in fresh disposable profiles that held no other hook file. The decision was made on the agent's normal screen. No personal profile was involved. Any other screen stops the test |
| "Where should the new conversation run?" after `/new` | `s2-nav` smoke: "Use current Git worktree" twice, "Create new Git worktree" once. Nav probe: once each | Enter for the first option; Down, Enter for the second | Section 8, allowed item 4. No worktree was created: `git worktree list` in the disposable repository showed only the workspace itself (Section 7) |
| The agent's `/resume` list ("Resume a previous session") | `s2-nav` smoke and nav probe: once each | The search text, then Enter | Allowed by the user for the tests' own terminals |
| TUI commands typed in the tests' own terminals | `/new`, `/resume`, `/compact` | — | Section 8, allowed item 8 |

No approval, permission, or other security request was answered. Test terminals ran with the shell tool off, as in S1.5, so none was raised in them; the one approval request seen (in an App Server test session of the hook probe) was left unanswered. One run of the `s2` gate stopped without sending input when the model's answer contained a word of the approval-screen list (Section 11).

## 10. Intentional changes to existing tests, and migration

**Changes to tests that existed at `b369bd4`:**

- `tests/test_migration.py`: the expected schema after migration is 4 (it was 3); the unknown future schema in the refusal test is 5 (it was 4); the refusal message names schema 4. **Reason:** the schema is now 4. The S1.5 assertions are otherwise unchanged, and new tests cover 3 to 4.
- `tests/test_neutrality.py`: **stricter.** It forbids the agent's hook vocabulary in neutral modules, adds `signals.py`, `tomledit.py`, `discovery.py`, and `signals_view.py` to the neutral modules, and adds a test that a signal record holds no provider names.
- `tests/test_runtime.py`: an import line, for the new tests. Nothing removed.
- `tests/test_suggest.py` (priority 2): in the table of results that change nothing, the row with a single suggestion (previously "invalid", under the minimum of two) became an empty list with the result `no_new`. **Reason:** zero to five suggestions are now allowed (Section 2.10). A single suggestion is now accepted, in a new test.

No assertion was removed to make a test pass.

**Migration (schema 3 to 4).** Loading a schema-3 `project.json` first writes `project.json.schema3-backup-<UTC time>` (mode 0600) beside it, then migrates. The migration only adds:

- the consent (off) and, per node, discovery (off), its epoch (0), and the update context (empty);
- empty lists of applied states, suggestions, compaction marks, and parent updates.

If anything fails, ContextTree refuses to start, explains, and leaves the file untouched (unit tests). **Rehearsal with the real launcher** (`tests/s2/migration-check.sh`, `evidence/s2/wp7/migration-check.json`): a copy of a complete state written by the build at `b369bd4`, with 12 nodes, 6 saved tasks, and 7 operations, was launched with `bash run.sh` (via `tests/s1/launch-check.sh`) at `620ad03`.

- The backup was byte-identical to the original file, with mode 0600.
- `project.json` became schema 4 with only the additions above. Every node's earlier fields, the saved tasks, and the operations were unchanged.
- In the provider configuration only one line changed: the local server's port in `base_url` (`evidence/s2/wp7/migration-config.diff`).
- The window appeared.

## 11. Known limits, unresolved failures, and checks only a human can perform

**The lab model** (Section 8):

- It seldom writes a valid block, and it lets the instruction displace its answer.
- It sometimes copies the instruction's own template back ("<short name for the task>"), and the parser accepts that as valid.
- In long conversations it repeats earlier answers.
- It sometimes loops on a tool call the agent rejects (Section 6).

**Tests and runs:**

- **Smoke readiness check:** the conservative shared check stops a smoke without sending input when the model's text contains an approval-screen word ("escalated" in one run). Such a run must be repeated (`evidence/s2/gates-p1/FAILURES.md`).
- **Real cards depend on the model** writing valid blocks: about one requested block in five was valid. One final `s2` run had none in ten attempts; its repeat had two in eight, and exercised Fork and Save. The unit tests cover cards in full.
- **A lab-model turn can outlast a smoke's wait:** it streamed past 240 s in the first final `s2-nav` run (`evidence/s2/gates-final/FAILURES.md`).
- **Event order** was not tested beyond a few dozen turns per conversation.
- **Displays:** the smokes ran on a private Xvfb display. Behavior on the user's own display is for the walkthrough.

**Product behavior:**

- **Compaction:** a prompt sent within about 3.5 s after a compaction gets the reminder (Section 5).
- **Interrupted turns:** an interrupted turn fires no stop event (earlier investigation). The reconciliation timer still records it.
- **A hook that times out** delays a turn by up to its 3-second limit per event: in the final run a turn took 12.9 s, against 3.7 s with a failing reporter.
- **Trust** covers the command, not the reporter's content (Section 13).
- **`/new` into a new Git worktree** is unsupported (Section 7).
- **Not verified natively** (unit tests only): Reopen from a mismatch with a conversation that belongs to no node; Dismiss; a zero-suggestion answer from Suggest fields; the interrupted-job notice.
- **WP1 side effect:** the checkpoint-metadata draft and the unused fork-based drafting path now get the server default of 2,048 output tokens (Section 6).

**Checks only a human can perform:**

- the walkthrough;
- installing the hooks in the user's own state, and trusting them on the agent's screen;
- any judgment of usability or benefit, of which this report makes none.

## 12. Deviations from the handoff

1. **The hook listing uses a dedicated process.** The agent lists no hooks when hooks are switched off in the process (0 hooks), and ContextTree switches them off in every App Server it runs.
   - So the listing comes from one more App Server, started with hooks on. Its client sends only `initialize`, `initialized`, and `hooks/list`, and refuses anything else, so it can never start, resume, or fork a session. It also gets no terminal identity and no reporter mount.
   - This keeps "hooks off in App Server sessions", and the status reflects the agent's own listing (Section 7 of the handoff).
2. **Priority-2 code was written before priority 1 was verified.** Contrary to the order in Section 6, I wrote it early. Then I backed it up outside the repository and restored the working tree, verified priority 1 (gates and evidence, `a06acd9`), and only then restored and committed it (`d8999e5`). The one product change made in between (`ac776a1`) was merged in, not overwritten.
3. **Commit grouping:** WP3 to WP6 share one workspace-integration commit (`96a3132`), because the identity, policy, and card code meet in the same workspace paths. WP8 and WP9 share one code commit (`d8999e5`), because their tests share a file. Each item is still accepted on its own (Section 4).
4. **The sample prompt for real cards** asks the model to write the block for one named task, instead of copying given text. Copying never worked in 26 attempts; this form gave about one valid block in five (8 of 43). The block's fields are the model's own words.
5. **Gates for priority 1 ran at two commits with the same product code** (`c63f3ce` and `620ad03`; only `tests/` differs), because smoke fixes followed the first run (`evidence/s2/gates-p1/FAILURES.md`). The final gates all ran at one commit (Section 4.2).
6. **A pre-existing S1.5 layout bug was fixed, because the WP9 note depended on it.** An empty suggestions area kept its heading and buttons visible (`c2f149a`).
7. **Commit message correction:** the message of `c2f149a` also describes two test changes (the parent-ledger comparison and the knowledge test). Those were already committed in `d8999e5`. History was not rewritten.
8. **The navigation smoke reads the agent's red error line from the red channel.** It does this with its own helper; the shared OCR helper and its readiness check are unchanged.

## 13. Product decisions needed from the user

1. **Hook trust covers the command, not the script.** An update of ContextTree that changes `reporter.py` behind the same command is not reviewed again by the agent.
   - Keep this?
   - Or make the command change with each reporter version (for example, a versioned path), so that every update asks for a new review?
2. **`/new` into a new Git worktree is unsupported.** The agent refuses it because the commit a new worktree would start from does not contain the node's folder under `.sessions/`, or, with no commit yet, because there is no base at all.
   - Keep the guidance "Use current Git worktree"?
   - Or change the node-folder layout so the agent can create worktrees?
3. **The discovery instruction on a weak model displaces answers** (Section 8). Its wording is model-agnostic, as agreed. Revisit it with a capable model before deciding on any change. Until then, discovery stays off unless the user allows it.
4. **Compaction:** the full text follows a compaction unless the next prompt is sent within about 3.5 s of it; then it comes one prompt later. Accept this, or add an interval fallback?
5. **After "Continue without trusting"** the agent asks again at every terminal start. ContextTree shows "waiting for your review", and **Remove** stops the questions. Is that enough, or should the panel suggest Remove when the user keeps declining?
6. **"Superseded after it was sent"** is detected when the sent prompt holds the update's text verbatim. If the user edits that text in the preview before sending, the later note says "superseded" without "after it was sent". Accept, or record the inclusion when the prompt is prepared instead?

## 14. Launch and walkthrough

- **Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.
  - Verified from the working copy itself, with the disposable state `.smoke-launch-final` (`CT_LAUNCH_STATE=.smoke-launch-final bash tests/s1/launch-check.sh`): the main window appeared (`evidence/s2/wp7/screens/launch-final-working-copy.png`).
  - The launch gate also passed at `c2f149a`.
- **What the user's first launch does to their state:** it migrates `.lab-state/project.json` once, as Section 10 describes, after writing the backup. In `.lab-state/provider/codex/config.toml` it updates only ContextTree's own entries and keeps everything else. It installs no hook: the user does that in **Signals and discovery**, and trusts them on the agent's own screen.
- **Walkthrough:** `reports/s2-walkthrough.md`, about 20 minutes, in the ten steps of Section 10.
