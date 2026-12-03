# S1 implementation report

Task S1 adds an observation ledger, a Timeline, manual Fork, Save for Later and, as priority 2, Quick Capture and a checkpoint marker. It was built on a copy of the ContextTree prototype in `~/contexttree-lab/contexttree-s1`. This report follows Section 10 of the handoff `opus-handoff-s1.md`. Paths are relative to the working copy unless they start with `~`.

## 1. Model, date, and the state of the original before and after

- **Model and effort:** Opus 5.5, reasoning effort xhigh (as targeted). The user confirmed this header. The work was done by an AI assistant using Copilot SDK in VS Code, in one session, without delegation.
- **Date:** 2026-12-01, PST (UTC−08:00). Planning took place first; the state-before snapshot was taken at 00:34.
- **Original repository** `~/contexttree-lab/contexttree-prototype`, before (`evidence/s1/state-before/repo-state.txt`):
  - branch `experiment/native-composable-workspace` at `a4e0a57`;
  - 7 modified and 4 untracked files of pre-existing work not authored by S1;
  - `git diff HEAD` SHA-256 `70e51617…`.

  This is byte-identical to INV-1's state-after record.
- **Runtime bundle** `~/contexttree-lab/agent-integration-poc/sandbox/runtime`, before:
  - `codex` `ad83b94c…`, `llama-server` `c2a111b9…`, `model.gguf` `da2572f1…`;
  - a listing of 6,982 entries under `codex-cli` and `product-inference`, SHA-256 `abe6f7bc…`.
- **After** (`evidence/s1/state-after/`, taken 02:42 after all runs): repository state, every file hash, top-level entries, runtime key hashes and the full runtime listing (sizes and mtimes) are **IDENTICAL** to before (`evidence/s1/state-after/COMPARISON.txt`).
- **Access to the original:** read-only. S1 never wrote to the original or its `.lab-state`. Every S1 test used its own private Xvfb display and a disposable `.smoke-*` state inside the working copy.
- **The user's instance** ran on the original's state (PID 1505340, display `:3`) when the task began, and S1 never interacted with it. By the end of the task it was no longer running. This task did not stop it: every stop issued here targeted only process trees the task had started.

## 2. Commits

- **Repository:** `~/contexttree-lab/contexttree-s1`, a `git clone --no-local` of the original with the remote removed, mode 0700.
- **Branch:** `implementation`.
- **Snapshot commit:** `f2b66caf7f1adcf62a3357a69e953726b79a41c8` ("Snapshot uncommitted pre-existing work (not authored by task S1)"), parent `a4e0a57`. Fidelity check: all 27 files have equal SHA-256, and the copy's `git diff HEAD` hash equals the original's (`evidence/s1/fidelity/`).
- **Final S1 code commit:** `7797d8ddcb23b8338f8c5d05e216f5d35ba14f27` (`7797d8d`). The final commit on top of it adds only this report and evidence summaries; its hash is given in the hand-back message (`git -C ~/contexttree-lab/contexttree-s1 log -1`).

| Work package | Commits |
|---|---|
| Snapshot | `f2b66ca` |
| WP0 Original state, fidelity, baseline; Composer repair | `ff0125b`, `477f4c1` |
| WP1 Observation ledger and reconciliation | `302068c` |
| WP2 Timeline (Cards, Outline, Turn Details) | `556bce3` |
| WP3 Exact identity and possible mismatch | `620f1ab` |
| WP4 + WP5 Fork, ready strip, Save for Later, backlog (one combined commit; see Section 11) | `97a9637` |
| WP8 S1 smoke, launch check, integration rehearsal, README, walkthrough | `4ab7bb4`, `c6ddeca`, `8b96fbb`, `03a313d` |
| WP6 checks and priority-1 gates (evidence) | `6409156` |
| S1 smoke robustness for model-failed turns | `e8110b8` |
| WP7 Quick Capture and checkpoint marker (priority 2), and two card-width fixes that its smoke screenshots exposed | `b02fcf4`, `02f36f0`, `7797d8d` |
| Report | final commit |

## 3. What was built, and what was deferred

**Built (priority 1, all of it):**

- **Observation ledger:**
  - provider-neutral Turn Records and per-session occurrences;
  - incremental, paginated reconciliation of the selected node and of every node with a live terminal;
  - lifecycle (`open`, `completed`, `interrupted`, `failed`, `did_not_finish`, `unknown`) and presence (`present`, `absent`, `unverified`);
  - lineage for forks, including forks of forks;
  - restart recovery.
- **Timeline tab:** Cards (default), Outline, inherited history grouped in one collapsed row, markers, and a read-only Turn Details drawer with command output fetched on demand.
- **Exact identity:** bind at creation or first complete read; candidates in the node folder; the possible-mismatch notice; Adopt, Reopen, and Use for this node. Nothing is rebound on its own.
- **Fork:** on a closed turn, through a pending operation persisted before the provider call. An unknown outcome is reconciled or exposed for recovery, never retried. Includes a fresh-child fallback and the ready-to-send strip with receipts.
- **Save for Later:** the "Saved for Later" page with Start, Start fresh, Archive and restore, Open source moment, and staleness. Start works after a restart and is idempotent.
- **Schema 2 state** with a backup-first migration from schema 1.
- **S1 smoke mode, launch check, integration rehearsal, README section and walkthrough.**

**Built (priority 2):**

- **Quick Capture** (`b02fcf4`), a node-level title field above the tabs:
  - It creates a `node_level` saved task at the last finished conversation turn, with precision `approximate`, also while the agent is working.
  - It says so in four places: the field note, the status bar, its marker ("Captured near here (approximate) → …"), and the saved task's page.
  - Started and fresh instructions state that the point is approximate.
- **Checkpoint marker:** "Mark checkpoint here" on a finished turn stores a Draft checkpoint (origin "Timeline marker") with a title and the boundary only: no brief, no inference.
  - In the Outline, the turns up to each checkpoint collapse under it, and turns after the last checkpoint show normally by date.
  - Existing checkpoints appear at their source turn.
  - The Checkpoints tab and its AI drafting are unchanged.

  Priority 2 was started only after two things:

  - the priority-1 gates had passed (the S1 smoke at `8b96fbb`; the full, Composer and WP6 smokes and the launch check at `03a313d`);
  - the failed confirming S1 run at `03a313d` had been traced to a model-failed turn (Section 10).

**Not built, by design or by the handoff:**

- lifecycle signals (`lifecycle_signals: False`);
- a sandbox fix (WP6 check 3 forbids it);
- unarchiving a session;
- automatic retry of an unknown fork outcome;
- detection of `/resume` switches (Section 8);
- automatic answers to any native dialog.

## 4. Changed files and the behavior each carries

Diff since the snapshot: 34 files, +6,321/−176 lines, excluding evidence.

| File | Behavior |
|---|---|
| `contexttree/ledger.py` (new) | Provider-neutral domain records: Turn Record, occurrence, Boundary, lineage, presence, lifecycle. Records are keyed by (session key, anchor), never by native turn ID alone. A record is never deleted; `absent` only after a complete read. Text is capped at 32 KiB per message with a truncation flag. Receipts: exact text (trailing whitespace only), in a turn that started after the revision was prepared, never on truncated text or an incomplete read. Persistence in `ledger.json`. |
| `contexttree/codex.py` (new) | The only module that knows the pinned Codex runtime. Maps turns, items and status strings to ledger records. Paginated history reads (page size 10). Session listing, status disambiguation, fork, on-demand details, plain-language error reasons with method names scrubbed. Capabilities as plain flags. |
| `contexttree/reconcile.py` (new) | Coordinator: coalesces signals per node (`start`, `select`, `refresh`, `tick`, `operation`, `terminal`; `hook` is reserved for a later lifecycle source). Runs one short-lived App Server per round on a reader thread, and discards stale results by sequence number and binding check. |
| `contexttree/identity.py` (new) | Candidate merging, possible-mismatch and ambiguity rules, "keep new" after Reopen, placement of an adopted node. |
| `contexttree/backlog.py` (new) | Backlog item and pending operation, state machine, Start action, resolution of unknown outcomes, the three instruction texts (with approximate wording for Quick Capture), staleness. |
| `contexttree/timeline.py` (new) | Timeline view: Cards, Outline (date headers; checkpoint groups), inherited block, inline Fork, Save and checkpoint forms, Turn Details text with the command-items note. Markers are word-wrapped links, so a long title never widens a card. |
| `contexttree/backlog_view.py` (new) | The "Saved for Later" page. |
| `contexttree/project.py` | State schema 2: `Binding(provider, profile, id, cwd)`, `Origin`, `Candidate`, `Ready`, receipts bound to session and revision, backlog and operations. Migration from schema 1 with the backup written first. A session is never bound twice. |
| `contexttree/ui.py` | Wiring: ledger observation replaces the old per-node turn read. Timeline, identity panel, Fork and operations, ready strip, Save, backlog, Quick Capture, checkpoint marker. Confirmations go through `Workspace.ask()`. |
| `contexttree/runtime.py` | `ProviderError`, response size limits, a paginated turn reader, read-only `workspace_state()`, and a clear message for truncated model JSON. |
| `contexttree/composer.py` | `apply_composer_outcome` lifted out of the UI with identical messages (WP0 repair); a source working-directory parameter. |
| `contexttree/__main__.py` | Loads the ledger; prints the traceback of an unhandled event-handler error before aborting; new smoke modes. |
| `tests/test_*.py` | 55 new unit tests (Section 5). |
| `tests/smoke.py`, `tests/smoke_s1.py`, `tests/run-smoke.sh` | Full smoke adapted as agreed: it waits for the fork child and selects tabs by name, and no assertion was removed. Fixture Composer for later phases. New `s1` and `wp6` modes. |
| `tests/s1/*` | `smoke-at.sh` (test an exported commit), `launch-check.sh`, `state_snapshot.sh` (INV-1 copy), `probe_ns.sh`/`probe_rpc.py` (read-only probes), `verify-snapshot.sh`, `rehearse-integration.sh`. |
| `README.md`, `reports/s1-walkthrough.md` | S1 launch, state, clean start, migration, features; the human walkthrough. |
| `.gitignore` | Ignores `evidence/s1/raw/`. |

## 5. Commands and results, by evidence class

Every result below comes from a run in this task. Raw logs live in the ignored `evidence/s1/raw/`; summaries are committed.

- **Baseline and WP0–WP2:** smokes ran with `bash tests/run-smoke.sh <mode>` on the working tree. For the baseline that tree was the snapshot commit; for WP0–WP2 it was committed after the run.
- **From WP3 on:** every smoke ran on an exported commit (`tests/s1/smoke-at.sh <commit> <mode>`), so each result names the exact commit it tested.

### Deterministic correctness (unit tests, synthetic or recorded data)

| Command | Commit | Result | Evidence |
|---|---|---|---|
| `python3 -B -m unittest discover -s tests` (snapshot baseline) | `f2b66ca` | 17 tests OK | `evidence/s1/baseline/unittest.log` |
| same | `03a313d` | 68 tests OK | `evidence/s1/gates-p1-03a313dc49.txt` |
| same | `7797d8d` (final code) | **72 tests OK** | `evidence/s1/final/gates-7797d8ddcb.txt` |

The tests cover every item of Section 9.1:

- **Reconciliation** (`test_reconcile`, `test_ledger`): incremental and idempotent, pagination, re-read of open and unknown turns, stale results discarded, the right node after a switch.
- **Record shapes and storage** (`test_ledger`): several messages, none, compaction, interrupted without a result, truncation flags.
- **Lifecycle and presence** (`test_ledger`).
- **Identity and lineage** (`test_ledger`, `test_identity`): fork and fork of a fork, no duplicated records.
- **Backlog and operations** (`test_backlog`, `test_workspace`): state machine, idempotent Start, an unknown outcome reconciled and never retried.
- **Receipts** (`test_backlog`).
- **Possible mismatch** (`test_identity`, `test_workspace`).
- **Migration** (`test_migration`).
- **Provider neutrality** (`test_neutrality`).
- **Timeline rendering** (`test_timeline`).
- **Quick Capture and checkpoint marker** (`test_workspace`, `test_timeline`, `test_backlog`).
- **Composer outcome contract** (`test_composer`).

### Native integration correctness (pinned runtime, disposable state, real sessions)

| Command | Commit | Result | Evidence |
|---|---|---|---|
| `bash tests/run-smoke.sh full` (baseline) | `f2b66ca` | PASS, 2m11s | `evidence/s1/baseline/` |
| `bash tests/run-smoke.sh composer` (baseline, unrepaired) | `f2b66ca` | PASS once, 2m26s | `evidence/s1/baseline/` |
| `bash tests/run-smoke.sh composer`, runs 1–2 (repaired) | working tree, committed as `477f4c1` | PASS, PASS | `evidence/s1/wp0/` |
| `bash tests/run-smoke.sh full` (WP1, WP2) | working trees, committed as `302068c`, `556bce3` | PASS; the first WP2 run aborted (134), was fixed, then passed (`evidence/s1/wp2/NOTES.md`) | `evidence/s1/wp1/`, `evidence/s1/wp2/` |
| `bash tests/run-smoke.sh full` (WP3) | working tree | `--smoke-full` PASS; `--smoke-restart` aborted (134) because source files were edited while the run used the live tree (Section 10) | raw `wp3-smoke-full-run1.log` |
| `smoke-at.sh … full` | `620f1ab` (×2) | PASS, PASS | `evidence/s1/wp3/` |
| `smoke-at.sh … s1` | `8b96fbb` | PASS, all three phases | raw `s1-smoke-8b96fbb162-run3.log` |
| `smoke-at.sh … full`, `… composer` (run 3), `… wp6`; `tests/s1/launch-check.sh` | `03a313d` | PASS, PASS, PASS, PASS | `evidence/s1/gates-p1-03a313dc49.txt` |
| `smoke-at.sh … s1` | `03a313d` | **FAIL**: a model-failed turn (Section 10); product behavior was correct | raw `gate-s1-03a313dc49.log` and `gate-s1-03a313dc49-failed-turn/` |
| `smoke-at.sh … s1` | `b02fcf4` | PASS, all three phases (first run with WP7 steps) | raw `final-s1-b02fcf41c7.log` |
| `smoke-at.sh … s1` | `02f36f0` | PASS, all three phases; its screenshot showed the remaining card-width issue (Section 10) | raw `final-s1-02f36f087a.log` |
| `smoke-at.sh … s1` | `7797d8d` (final code) | **PASS**, all three phases, 3m35s | `evidence/s1/final/` (events, screenshots) |
| `smoke-at.sh … full` | `7797d8d` | **PASS**, 2m15s | `evidence/s1/final/full-events-7797d8ddcb.txt` |
| `smoke-at.sh … composer` (run 4) | `7797d8d` | **PASS**, 2m34s | `evidence/s1/final/composer-events-7797d8ddcb.txt` |
| `tests/s1/launch-check.sh` (plain `bash run.sh`, disposable `.smoke-launch-check`) | `7797d8d` | **PASS**: window "ContextTree \| Native Codex workspace", exit 0 after SIGTERM, 9.9s | `evidence/s1/final/screenshots/launch-check.png` |
| `tests/s1/rehearse-integration.sh` + migration launch in the clone | `7797d8d` | **PASS** (Section 7) | `evidence/s1/rehearsal/` |

Runs that were stopped because a newer commit superseded them are not counted: the full smokes at `b02fcf4` and `02f36f0`.

What the S1 smoke covers (Section 9.2, items 1–13), each once:

1. A root with seven turns: multi-line text with special characters pasted with Shift+Insert, a user shell command, an interrupted turn (Esc), and a running turn shown as "Working…".
2. A second node used while Root stays live and unselected.
3. **Content across pages:** a 42-turn session read with page size 10 by following cursors. All 42 texts were read, two complete reads were identical, and 42 cards were shown.
4. Fork at turn 3: three inherited turns grouped; the parent is unchanged; the strip appears; Observed after the test submitted the instruction.
5. Fork while busy (WP6 check 1).
6. Save at turn 2, a full restart, then Start with exactly two inherited turns; a second Start opens the same node.
7. Partial failure:
   - the provider created the fork;
   - the application exited (70) before saving;
   - after the restart, the operation was reconciled to the one existing session;
   - no second session was created.
8. Start refusals for a missing source, an unknown boundary and an archived source, each with an explicit reason and a fresh child offered; nothing was substituted.
9. The possible mismatch (stand-in for `/new`; Section 11), Reopen and Adopt.
10. The owning TUI killed mid-turn: the turn is recorded as `unknown`, not completed or interrupted.
11. Every node, binding, record, marker and backlog item is identical across two restarts.
12. The existing unit tests and full smoke pass.
13. Intelligence stays off; one question and answer gives exactly one card.

WP7 steps on the real runtime:

- Quick Capture while the essay turn was running: approximate, at turn 3, `node_level`, no node, operation or inference.
- A checkpoint marker at turn 3: no brief or inference; Outline group "turns 1–3" collapsed, and later turns shown.

### Fixture-based evidence (labelled; not human validation)

- **Keystrokes:** typed prompts, `!ls -a`, Esc, and Shift+Insert, all sent with xdotool on private Xvfb displays.
- **Confirmations:** answered "yes" by the harness through `Workspace.ask()`.
- **`/new` stand-in:** an unbound test session created in the node folder through the App Server while the node's terminal was live.
- **Archived source:** one unbound, unreferenced test session archived by the harness (user-approved).
- **Refusal cases:** synthetic backlog items for the missing-source and unknown-boundary cases.
- **Crash:** injected after the provider fork returned.
- **Composer later phases:** fixture model output.
- **Quick Capture and checkpoint marker:** titles entered through the controls by the harness.

### Human interaction validation, intelligence quality, product usability

- **Human interaction:** not performed. The walkthrough is in Section 13.
- **Intelligence quality:** no claim. The lab model (Qwen3-0.6B) cannot support one.
- **Product usability:** not claimed.

## 6. Composer results (WP0) and WP6 checks

**Composer (WP0).** The unrepaired Composer smoke passed once at the snapshot. INV-1 had seen it fail on truncated model JSON. The repair:

- lifted the outcome logic into a tested function with identical messages;
- added 7 deterministic tests driven by a scripted server;
- made the smoke classify real outcomes;
- moved later phases to fixtures.

| Result | Observed in this task |
|---|---|
| 1. Deterministic tests | 7 new tests pass (`tests/test_composer.py`): valid output returned; truncated output an explicit error; invalid output an explicit error; a tool attempt refused and the turn interrupted; failed, cancelled or stale drafts change no state; all-duplicate suggestions a graceful no-op; new suggestions added without overwriting. The 4 pre-existing Composer tests also pass. |
| 2. Real valid output | Runs 1–2 (`477f4c1`): additions of 2 and 4 fields, and a prepared prompt each time. Run 3 (`03a313d`): a graceful all-duplicates no-op, and a prepared prompt. Run 4 (`7797d8d`): an addition of 4 fields, and a prepared prompt. |
| 3. Real invalid or truncated output | Not observed in this task's four runs. The handling is covered only by the deterministic tests: a clear "truncated" message, nothing applied. That handling is not a successful drafting operation. |
| 4. Fixture-based later phases | Pass in every Composer run; they say nothing about real inference quality. |

**WP6 check 1, fork while the source is busy.**

- **Run:** natively in every S1 smoke run from `8b96fbb` to the final code commit `7797d8d`. The fork targeted turn 1 while turn 6 was `running` at the provider call.
- **Result:** the provider forked successfully.
- **Mapping to Section 2.5:** Fork stays offered on closed turns while a later turn runs. A refusal would be shown with its plain reason, which is covered by the deterministic tests.

**WP6 check 2, persisted command items.** Run in the `run.sh` namespace at `03a313d` (`evidence/s1/wp6/check2-check3-runsh-namespace.txt`):

- In six turns, the model issued five non-escalated `exec_command ls -a` calls.
- All five failed in the sandbox launcher with exit 101 ("bubblewrap is unavailable").
- **One** left a command item (`source unifiedExecStartup`, status failed, exit 101). It was live and is also in persisted turn items, read by a fresh App Server after the writer closed.
- **Four** left no command item anywhere.
- No model-initiated command ran successfully, so a successful agent command item was not observed.
- The Turn Details note already says this accurately: commands may be missing when an approval was not given or the sandbox could not start them, and an exit code can come from the launcher. It was kept.

**WP6 check 3, provider sandbox inside the prototype's launcher.** The failure also occurs in the namespace `run.sh` creates, not only in INV-1's wrapper:

- In the `run.sh` layout, `codex sandbox -- ls -a` exits 101.
- All five model calls above failed the same way.
- In the read-only probe namespace (`evidence/s1/wp6/check3-probe-namespace.txt`), with the bundled `codex-resources/` mounted beside the binary, `ls -a` exits 0 and writes are denied. This was investigation only; `run.sh` was not changed.

It is a blocker for agent-run commands in this launcher:

- **Minimum change:** bind the runtime's bundled `codex-resources` directory read-only beside the Codex binary in `run.sh`'s namespace.
- **Authorization needed later:**
  - approval of that launcher change;
  - for a write-enabled validation: a disposable repository and a workspace-write session, plus a decision on who answers approvals in it.

## 7. Migration and integration

**Migration.** On the first launch of the S1 build, a schema 1 `project.json` is handled as follows:

1. It is copied to `project.json.schema1-backup-<UTC>` (mode 0600) before anything is written.
2. Each `thread` becomes an exact `Binding` with the node's folder as cwd. A historical fork keeps its recorded source and boundary as an exact fork origin.
3. Old receipts keep their state but get `prepared_at = None`, so they can never newly become Observed.
4. On any failure the app refuses to start with an explanation, and the original file is left byte-identical.

`ledger.json` starts empty and fills from the first reads. `tests/test_migration.py` covers:

- the backup written first, then the migration;
- a failed migration refused, with the file untouched;
- no migration without a backup;
- refusal of an unknown future schema.

**Proposed integration into the original** (`~/contexttree-lab/contexttree-prototype`), to be run by the user when the original's instance is closed:

```bash
cd ~/contexttree-lab/contexttree-prototype
git fetch ~/contexttree-lab/contexttree-s1 implementation:s1/implementation
bash ~/contexttree-lab/contexttree-s1/tests/s1/verify-snapshot.sh . f2b66caf7f1adcf62a3357a69e953726b79a41c8
git add -A          # only after verify-snapshot printed IDENTICAL
git switch --discard-changes s1/implementation
bash run.sh         # the first launch migrates .lab-state/project.json to schema 2, backup first
```

`verify-snapshot.sh` is read-only. It proves that the working tree holds exactly the snapshot's content, so switching loses nothing; the pre-existing work stays in history as `f2b66ca`. Ignored state (`.lab-state`, `.smoke-*`) is not touched by the switch.

**Rehearsal** (`tests/s1/rehearse-integration.sh`):

- **Setup:** a disposable `--no-local` clone that reproduces the original's uncommitted work.
- **Check:** the clone's `diff HEAD` hash equals the original's.
- **State:** a genuine schema 1 state, written by the clone's pre-S1 code.
- **Run:** steps 1–4 above, then the migration launch with `launch-check.sh`.

Result at the final code commit `7797d8d` (`evidence/s1/rehearsal/rehearsal.txt`, `migration-check.txt`): **PASS**.

- **Clone:**
  - the clone's `diff HEAD` hash equals the original's (`70e51617…`);
  - its status is identical;
  - `verify-snapshot.sh` printed "IDENTICAL: 27 files".
- **Switch:** after `git add -A` and `git switch --discard-changes s1/implementation`, HEAD equals the S1 tip, the working tree is clean, and the ignored state is byte-identical.
- **Migration launch:** the window appeared, and the app exited 0 on SIGTERM.
  - The backup `project.json.schema1-backup-20261201T104258948001Z` was written with mode 0600; its SHA-256 equals the schema 1 file.
  - `project.json` is now schema 2, with the node bound exactly (`codex:native:<id>`, cwd `/work/.sessions/<node>`).
  - `ledger.json` was created.

The rehearsal was run before the report commit. That commit adds only documentation and evidence, so the steps are unchanged.

## 8. Unsupported session-switching cases and other known limits

**Session switching:**

- **`/resume` to an existing conversation inside a terminal is not detected.** Detection looks for *unbound* sessions in the node's folder. A switch to a session that already exists, or to one bound to another node, is invisible to ContextTree.
- **`/new` is noticed only after its first prompt is persisted.** Before that, nothing exists at the provider.
- **The `/new` worktree dialog.** In a Git workspace the pinned TUI asks "Where should the new conversation run?". No one answered it in this task. "Use current Git worktree" is expected to keep the node folder, where the mismatch check looks; walkthrough step 8 asks a person to verify that. "Create new Git worktree" would run elsewhere, and detection would not see it. That option was not tested.
- **Several candidates** are listed without automatic choice.
- **After a restart**, a candidate listed as "new" becomes "kept" when the terminal reopens by exact ID.

**Other limits:**

- **No lifecycle signals in S1.** A turn running in another process reads as `interrupted` without completion time and is shown as working (`open`) only while the owning terminal is live; otherwise `unknown`.
- **A killed TUI** leaves its turn `unknown` until provider evidence arrives.
- **Unbound nodes without a terminal** are discovered only on select or Refresh history.
- **Command items are incomplete** (WP6 check 2): a failed sandbox start may or may not leave an item, and an exit code can belong to the launcher.
- **Agent-run commands fail in this lab's launcher** (WP6 check 3).
- **Stored text** is capped at 32 KiB per message, flagged, and never matched as complete. Details fetch full texts on demand.
- **Lineage** of a fork of a fork is recorded when the parent is read first. A child read before a parent that is itself a fork is not handled.
- **Quick Capture** uses the last finished *conversation* turn, so a later user shell command (`!cmd`) turn is skipped. With no finished turn yet, it refuses with a message.
- **Checkpoint grouping** applies to the node's own turns. A checkpoint whose source is an inherited turn does not group; inherited history stays one block.
- **Archived sources** are never unarchived; Start says so and offers Start fresh.

## 9. Reproduced on the real runtime, fixture-only, and read only

**Reproduced on the pinned runtime (0.172.0) in this task:**

- turn listing and pagination: 42 turns, page size 10;
- turn and item shapes: steering, user shell command, interrupt, compaction in unit data only;
- historical fork at a turn, keeping the source's anchors;
- fork while a later turn runs;
- archived-source refusal ("session … is archived");
- missing-source and unknown-boundary refusals;
- partial failure and reconciliation by folder listing;
- discovery of unbound sessions in a node folder;
- receipts Observed with exact text;
- a killed owner mid-turn;
- full restarts;
- the launcher's bubblewrap failure and persisted command items (WP6);
- on-demand output fetch in Turn Details.

**Exercised only with fixtures:**

- human keystrokes and confirmations;
- `/new` (stand-in);
- the crash point;
- Composer later phases.

**Read only in source or documentation, not reproduced:**

- a model-initiated command that runs successfully (blocked by WP6 check 3);
- `fileChange` items;
- lifecycle hooks (not used);
- "Create new Git worktree" behavior after `/new`.

INV-1 evidence stays in `~/contexttree-lab/investigations/inv1/` and is cited, not copied; S1 evidence is in `evidence/s1/`.

## 10. Unresolved failures and human-only checks

**Failures during this task:**

1. **The S1 smoke at `03a313d` failed** at "The child's own turn was not recorded".
   - Cause, with raw evidence in `gate-s1-03a313dc49-failed-turn/`: the model emitted a malformed `request_user_input` call, llama.cpp answered HTTP 500 ("Failed to parse tool call arguments as JSON"), and Codex ended the turn as `failed` after 12.7 s.
   - ContextTree recorded it as failed, which is correct.
   - The smoke's waits that only need an ended turn now accept any provider end state and log it (`e8110b8`).
2. **Earlier failures, all fixed with evidence:**
   - the first WP2 full smoke aborted (`clear_column`);
   - a WP3 full smoke on the live working tree aborted in its restart phase after source files were edited during the run. From then on every smoke ran on an exported commit (`tests/s1/smoke-at.sh`), and the WP3 code passed twice that way;
   - S1 smoke run 1 stopped at the unanswered `/new` dialog (`evidence/s1/smoke/new-dialog-not-answered.png`);
   - run 2 missed discovery of an unbound node.
3. **Card width after WP7,** found by reviewing the smoke screenshots:
   - At `b02fcf4`, the fourth card button made cards wider than the panel and clipped agent text. Fixed in `02f36f0`: the checkpoint action has its own row, and the regression assertion fails on the old layout (517 px against 318 px).
   - At `02f36f0`, a horizontal scrollbar remained. Markers were buttons that never wrap, so the long Quick Capture marker needed a 757 px card. Fixed in `7797d8d`: markers are wrapping links, and the regression assertion fails on the old code.
   - This was latent in priority-1 markers too, for any long saved-task title.

**Unresolved at the final code commit `7797d8d`:** none. Every gate in Section 5 passed. Composer result 3 (real invalid or truncated output) did not occur in this task's runs and is covered only by deterministic tests.

**Only a human can check:**

- the walkthrough on a real display;
- `/new` with its worktree dialog answered by a person;
- real clipboard paste and Enter;
- whether cards, markers and notices are understandable;
- answering native approvals;
- behaviour with a capable model.

## 11. Deviations from the handoff, and why

1. **`/new` is not driven by the S1 smoke.** The TUI opens a native worktree dialog, and Section 11 forbids answering an unexpected dialog. The test stops and stands in for the effect, as labelled fixture evidence. The real `/new` stays a human step (walkthrough step 8).
2. **Full-smoke adaptation** (user-approved): it waits for the fork child and selects tabs by name. No assertion was removed.
3. **Composer later phases use fixture output for fields and prompt** (user-approved). Real outcomes are classified, not asserted.
4. **WP4 and WP5 share commit `97a9637`.** Their hunks interleave in `ui.py`; splitting them would have left an untested intermediate state.
5. **A mislabelled log.** A full-smoke run meant for WP4+5 actually tested `620f1ab`, because the commit and the run were started in parallel. The log was renamed `wp3-smoke-full-620f1ab623-run2.log` and counted for WP3 only.
6. **Test seams in product code:** `Workspace.ask()` for confirmations and an `after_fork_hook` attribute for crash injection. Both are inert in normal use.
7. **`__main__.py` prints the traceback** of an unhandled event-handler error before the existing abort.
8. **Restoring an archived started item returns it to `started`,** not `saved` (user-confirmed). Restoring a saved item returns it to `saved`.
9. **The harness archived one unbound, unreferenced test session** for the archived-source case (user-approved). ContextTree itself never archives.
10. **The probe namespace mounted `codex-resources`** for WP6 check 3 B/C as investigation only. Neither `run.sh` nor the sandbox was changed.
11. **Smoke waits accept a model-failed turn** where only an ended turn is needed (`e8110b8`). No assertion was removed, and the observed state is logged.
12. **Interpretation:** Quick Capture uses the last finished *conversation* turn (Section 8).

## 12. Product decisions needed from the user

1. **Sandbox:** authorize mounting the bundled `codex-resources` beside the Codex binary in `run.sh`, and decide whether and how a later write-enabled validation runs (Section 6).
2. **`/new` guidance:** recommend "Use current Git worktree", or have ContextTree look for sessions in new worktrees.
3. **Composer suggestions:** a suggested field whose name matches an existing field is dropped even when that field is disabled or empty. This is pre-existing behavior, unchanged by S1. Keep it?
4. **Composer generation budget:** INV-1 saw truncated JSON. Raise the output budget, or keep the clear failure message?
5. **Fork while busy:** the provider allows it, and S1 offers it on closed turns. Keep it?
6. **Adopt** opens only the adopted conversation's terminal; the original reopens on demand. Keep it?
7. **Candidates after a restart:** "new" candidates become "kept" once the terminal reopens by exact ID. Keep it?
8. **Quick Capture boundary:** last finished conversation turn, or any finished turn including a user shell command?

## 13. Launch and walkthrough

```bash
cd ~/contexttree-lab/contexttree-s1
bash run.sh
```

- **State:** kept in `~/contexttree-lab/contexttree-s1/.lab-state/`. To start clean, delete only that folder.
- **Prerequisites:** as in the README.
- **Verification:** `tests/s1/launch-check.sh` ran the same command with a disposable state (Section 5).

The human walkthrough, about 15 minutes, is in [s1-walkthrough.md](s1-walkthrough.md). It covers:

- the eight steps of Section 10, with optional priority-2 sub-steps;
- what to expect at each step;
- notes on where the small model's answers look odd.

No human has performed it yet.

## 14. Addendum: HTTP 400 reported after hand-back (2026-12-01)

**Report.** After hand-back, the user saw this error on every prompt in their S1 conversation, also after restarting ContextTree:

```
{"error":{"code":400,"message":"Cannot determine type of 'item'","type":"invalid_request_error"}}
```

**Cause.** Found in the user's state, read only; details in [evidence/s1/fix-model-pin/user-state-analysis.md](../evidence/s1/fix-model-pin/user-state-analysis.md).

1. **The picker only offers OpenAI models.** The lab is offline and has no model catalog for its own provider, so Codex's `/model` list holds only the 14 bundled OpenAI models.
2. **Two of them were picked.** `gpt-5.6-luna` and then `gpt-6-luna` were chosen there, both with effort medium.
3. **Codex saved the choice.** It went into the profile, and the next conversation was created on `gpt-6-luna`.
4. **The request carries an item llama.cpp cannot read.** `gpt-6-luna` uses `tool_mode: code_mode_only`, so its request carries an in-band `additional_tools` item. llama.cpp's Responses converter does not know that item and answers 400.
5. **Restarting did not help, for two reasons:**
   - resume keeps a conversation's model, even though ContextTree rewrites `config.toml` with `ct-qwen3`;
   - the `additional_tools` item stays in the conversation's history and is replayed with every later request.

The same failure exists in the original prototype. S1 did not change `Runtime.native_command`, `Runtime.write_config` or `responses_bridge.py` before this fix, and the original's copies are the same.

**Fix:**

| Commit | Change |
|---|---|
| `1ff6752` | New smoke mode `bash tests/run-smoke.sh model-pin`. A test conversation is started on `gpt-6-luna` through the App Server, standing in for `/model` (fixture). It is then reopened from ContextTree, and one prompt is typed. |
| `e769396` | `Runtime.native_command` passes `--model ct-qwen3` for new and resumed conversations. `ResponsesBridge(served_model=...)` refuses a request for any other model with a 400 that explains what happened and how to continue, and never passes it on. |
| `f7f5c5b` | The bridge leaves out `additional_tools` items before a request reaches llama.cpp. The request declares the local model's own tools. |
| `99b1d4c` | The smoke's foreign-model turn uses effort medium, as the user's choice did, and takes a screenshot after the answer. |

**Verification** (`evidence/s1/fix-model-pin/`):

| Run | Commit | Result |
|---|---|---|
| `model-pin`, before the fix | `1ff6752` | **FAIL**, reproducing the report. The turn on `gpt-6-luna` got exactly the user's 400, and the reopened terminal showed `GPT-6-Luna`; the harness sent no input. |
| `model-pin`, pin and refusal only | `e769396` | **FAIL**. The reopened terminal ran `ct-qwen3`, but the prompt still got the 400 because the replayed `additional_tools` item was still in the history. This led to `f7f5c5b`. |
| `model-pin` | `99b1d4c` | **PASS**. See below. |
| Unit tests | `99b1d4c` | **75 OK**. The three new tests fail on the code before the fix. |
| S1, full and Composer smokes, launch check | `99b1d4c` | **PASS**, all four (`evidence/s1/fix-model-pin/gates-99b1d4c0de.txt`) |

What the passing `model-pin` run at `99b1d4c` showed:

- the foreign-model request was refused with the explanation;
- the reopened terminal showed `ct-qwen3 low`;
- the typed prompt completed, and the model answered "pinned";
- the saved turn context has model `ct-qwen3`;
- the bridge left out one replayed `additional_tools` item.

In the S1, full and Composer runs, the bridge refused nothing and left nothing out. The new behaviour applies only to conversations that ran on another model.

**For the user's conversation:**

1. Close the ContextTree window and run `bash run.sh` again, so that the new code is loaded.
2. Select the node. Its terminal reopens on `ct-qwen3`, and prompts work again.

The two failed turns stay in the conversation's history and show as Failed in the Timeline.

**Limits:**

- `/model` still lists OpenAI models. Picking one mid-session makes the next prompt fail with the explanation; Close terminal, then Open / resume, continues on `ct-qwen3`.
- Hiding those models needs a local catalog (`model_catalog_json`). Its schema for 0.172.0 is known here only from the bundled catalog, so this was not done.

**Decision for the user:** should ContextTree supply a local model catalog, so that `/model` lists only `ct-qwen3`?
