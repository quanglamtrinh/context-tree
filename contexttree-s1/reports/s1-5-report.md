# S1.5 implementation report: post-S1 stabilization and Prompt Intelligence correction

This report follows Section 10 of the handoff `opus-handoff-s1-5.md`. Paths are relative to the working copy `~/contexttree-lab/contexttree-s1` unless they start with `~`.

## 1. Model, date, and the state of the original and the runtime bundle

- **Model and effort:** Opus 5.5, reasoning effort xhigh, as targeted. The user confirmed this header. The work was done by an AI assistant using Copilot SDK in VS Code, in one session, without delegation.
- **Date:** 2026-12-01, PST (UTC−08:00).
- **Preflight:**
  - **Tools:** a shell and file tools were available, and the working copy was writable.
  - **Running instance:** at the first check, an instance launched from the working copy at 15:05 held the lock on `.lab-state`, so I stopped and asked. The user closed it, and the recheck at 18:03 found no ContextTree process. This task never touched, signalled or read that instance, its `.lab-state`, or any process it did not start.
- **State before** (`evidence/s15/state-before/`, taken with `tests/s1/state_snapshot.sh` before any change):
  - **Original prototype** `~/contexttree-lab/contexttree-prototype`: branch `experiment/native-composable-workspace` at `a4e0a57`, with the same 7 modified and 4 untracked files as at S1. Its `git diff HEAD` SHA-256 is `70e51617…`, identical to S1's record.
  - **Runtime bundle:**
    - `codex` `ad83b94c…`, `llama-server` `c2a111b9…`, `model.gguf` `da2572f1…`;
    - a listing of 6,982 entries (sizes and modification times), SHA-256 `abe6f7bc…`, identical to S1's.
- **State after:** see Section 13 (taken after every run of this task).

## 2. Commits

- **Repository:** `~/contexttree-lab/contexttree-s1`, branch `implementation`, no remote. There was no push, rewrite, stash, reset or clean.
- **Starting commit:** `08730d4ac0b35b572288bdbda8af126697653a1b`. Verified first: branch `implementation`, clean tree, no stash.
- **Final code commit:** `da19f2c`.
- **Final commit:** the report commit on top of it, which adds only this report and evidence summaries. Its hash is given in the hand-back message (`git -C ~/contexttree-lab/contexttree-s1 log -1`).

| Work package | Commits |
|---|---|
| WP0 Preconditions, state before, baseline gates | `59fde49` |
| WP2 Trace of today's behaviour (run before any prompt code changed) | `30103a9` |
| WP1 Sandbox launcher repair, and the evidence for its five results | `c5576ee`, `ae95aa9` |
| WP3 Output contract, Assemble without AI, revisions, schema 3 | `876af2c` |
| WP4 Build prompt as a private, clean, bounded job | `ab5b55e`, and `7b0a941` (a check defect found in WP7) |
| WP5 Suggest fields and requirement ownership | `018a193` |
| WP6 Prompt tab flow, runtime description and header | `a11fb1e`, and `a3f8292` (a width defect found in WP7) |
| WP7 S1.5 smokes, migration and outcome-record runners, priority-1 gates and evidence | `f0a5f8d`, `799e1eb`, `12e8d35`, `adbedc5`, `1124acf` |
| WP8 Density refinements (priority 2) | `c5e90a6`, `81d6928` |
| WP9 Lineage independent of reading order (priority 2, small) | `7638ebd` |
| README and walkthrough | `da19f2c` (final code commit) |
| Report | final commit |

**Size:** 38 files changed since the starting commit, +4,694/−653 lines, excluding evidence.

## 3. What was built, and what was deferred

**Priority 1, all of it:**

- **Sandbox launcher repair (Section 2.9):** see Section 6.
- **Output contract and Assemble without AI (Sections 2.3, 2.4)**, in `contexttree/prompting.py`, provider-neutral:
  - **Content and order:** Assemble compiles the description (the title only when it adds words), the requirements in resolved order under "Requirements:", and the selected context under "Background from earlier work:". It adds no other sentence.
  - **What is left out:** disabled fields and empty values.
  - **Determinism:** the same inputs give the same text.
  - **Labels and tags:** the `ContextTree prompt: <id>` tag and the "Draft instruction" label are gone everywhere. Fresh-child notes no longer name ContextTree. Nothing depended on the tag: receipts match the exact text.
- **Revisions:**
  - **What a revision is:** each prepared text is a revision (`Receipt`) with its kind (assembled, built, edited, legacy) and the key of its inputs. The preview shows the current revision.
  - **Edits and restore:** an edit is a new revision from the same inputs, and **Restore previous** swaps back and forth.
  - **Stale rule:** a revision whose inputs changed cannot be copied. Assemble's inputs exclude undecided aspects; Build's include them.
  - **Receipts:** they follow their revision, as in S1 (same session, prepared-at time, exact text).
- **Build prompt (Section 2.5):**
  - **Drafting text:** one versioned, model-agnostic drafting text (`BUILD_INSTRUCTION`, `build-instruction-1`) refined from Appendix B.1. It is sent in the job's own request, so it takes effect on every mechanism.
  - **Inputs sent:** only the allowed ones, namely title, description, requirements with their scope, the names of undecided aspects, the selected context, and whether the work has started.
  - **Output:** one instruction and up to five suggestions.
  - **Results:** classified deterministically into the seven results. Only `accepted` changes anything: a new current revision marked as an AI-written draft (with the previous one restorable), and pending suggestions deduplicated against every field, pending and dismissed name. Every other result applies nothing and offers Retry and Assemble without AI. Nothing is retried automatically, and Build never modifies a field.
- **Intelligence jobs (Section 2.7):** in `contexttree/composer.py`.
  - **Session:** each job is a fresh, ephemeral, restricted session (`thread/start`, `ephemeral: true`, read-only, approvals `never`) in the private profile, in its own folder `/meta/<node>/<job>`.
  - **Tools and skills:** drafting sessions declare no tools and no skills block (`-c features.goals=false`, `features.view_image=false`, `tools.experimental_request_user_input.enabled=false`, `skills.include_instructions=false`). Every recorded job request had an empty tool list.
  - **What the job leaves behind:** nothing is persisted, and no earlier drafting exchange is visible to a later job.
  - **Limits:** a second local bridge gives job requests their output budget; limits are in Section 8.
  - **Scheduling:** a job runs only on a click, one at a time, and can be cancelled. Its result attaches to the node and the input key it was started for.
  - **The fork-based mechanism** stays callable (`run_job(…, fork_from=…)`) with its smoke coverage. It is not used by default and has no interface.
- **Suggest fields and requirement ownership (Sections 2.2, 2.6):**
  - **Request and output:** a versioned drafting text (`suggest-instruction-1`) with the allowed inputs. Values of disabled fields are never sent; their names are, marked "switched off". The output is two to five suggestions, each with a name, a value, a basis, a source and a reason.
  - **Grounded check:** a value is grounded only if its words are found verbatim (case and spacing aside) in the named source. The prefilled value is then the source's own words; anything else is an example.
  - **Results:** accepted, no_new, invalid, truncated, failed, cancelled, stale.
  - **Interaction:** the suggestions area implements every row of the interaction table, including Add selected and Dismiss all.
  - **Name collisions:** matches in any scope and state are never shown and never touch a field.
  - **Persistence and provenance:** pending and dismissed suggestions survive a restart. Fields record their origin and the basis of their value; they are shown sparingly, as a tooltip and in the resolved-fields disclosure.
  - **Existing fields** are not demoted.
- **Prompt tab flow and runtime transparency (Sections 2.8, 2.10):**
  - **Layout:** the tab reads in the order of Section 2.8, inside a scroll area that never scrolls sideways. "Resolved fields and sources" sits behind a closed disclosure.
  - **Copy:** it puts exactly the preview's text on the clipboard.
  - **Ready strip:** "Edit in Prompt tab" opens this preview.
  - **Runtime description:** one description in `runtime.py` (`RuntimeDescription`) holds the provider, the runtime kind, the model label and served model, and the job limits.
  - **Header:** "Native agent: Codex · offline local runtime · model Qwen3-0.6B", and the note "Answer quality is limited by this small local model. ContextTree's own features do not depend on it." The model label was confirmed from the GGUF metadata (`general.name` "Qwen3 0.6B").
  - **Lab coupling:** a test checks that product modules contain no model, bridge or lab identifier. The model pin, the refusal and the compatibility filter stay in the runtime layer.
- **Schema 3 migration:** see Section 9.
- **Outcome record, launchable build, walkthrough and this report.**

**Priority 2, all of it:**

- **WP8 density refinements:**
  - **Tabs:** Timeline and Prompt come first, and every tab fits without scrolling. Sources and Activity are behind **More**.
  - **Cards:** actions show on the selected or hovered card; markers stay visible.
  - **Terminal header:** one status line, with session identifiers behind **Session details**.
  - **Session tree:** each row draws the title first and the status after it, and the status is cut first. The full title is on hover, and the pane widths are remembered in `.lab-state/layout.json`. The terminal keeps its default share.
  - **Label:** "Project name & governance" (a single `&` is a Qt keyboard mnemonic).
  - **`/new` guidance** is in the README and the walkthrough.
- **WP9 lineage:** an inherited turn's owner is now found by following each fork's stored boundary anchor up the lineage, so reading a child before a parent that is itself a fork no longer duplicates records.

**Deferred or not built:**

- **No demonstration path:** all recorded real Build runs except one ended as `accepted`, so the condition in Section 6 was not met.
- **The fork-based drafting path was not reworked:**
  - it still reuses its retained fork, which predates the clean-context rule;
  - it runs in the native profile, so it gets the server's default 144 output tokens, not the job budget.

  Both matter only if it is re-enabled (Section 12).
- **Out of scope:** everything Section 3 of the handoff lists.

## 4. WP2: today's behaviour, traced before any change

**Method:** `tests/s15/trace_wp2.py` ran the starting commit's own Composer in the `run.sh`-like namespace, with the pinned model and a disposable state. It recorded the request, what reached the model, the raw output, the parse and the final prepared text. The full write-up is `evidence/s15/wp2/TRACE.md`.

**Inputs and results:** Appendix A.1, A.2 (fresh path and fork path) and A.3 (Suggest).

- All parsed and all were applied.
- The prepared text was `Title:` / `Task:` / every field as `Name: value` / "Draft instruction (follow the task and contract above):" / the model's paragraph / `ContextTree prompt: <id>`.
- The A.3 Suggest added four enabled fields whose values describe what a value would be ("A city or country in which the clothing store operates").

**Section 5.2 of the handoff:**

- **Confirmed:** the label is in `PromptContract.render`; the "under 60 words" request and the `{"prompt":"draft instruction"}` example; "illustrative editable values"; `Field.enabled` true by default; suggestions appended to the node's fields.
- **Correction:** the version tag was appended by `Project.compile`, not by `render`.

**Causes found:**

1. **The superseded output format**, in the code.
2. **A request that cannot produce a complete instruction:** meta framing ("instruction for another agent", "contract"), a 60-word cap, and no output limit sent, so the server's 144 tokens applied.
3. **No content check on acceptance:** the baseline Composer smoke at `08730d4` accepted a "draft" that was literally the example value, `draft instruction`.
4. **Suggestions decide for the user:** invented values became enabled fields.
5. **Drafting sessions are not clean:**
   - the fresh path reuses one durable session per node;
   - the fork path inherits the conversation;
   - five tools and a skills block are declared in every drafting request.

**New fact on the pinned runtime:** a non-ephemeral fork applies `baseInstructions` but ignores `developerInstructions`. This refines INV-1.

**The user's failing case:** its raw output and session path are not recoverable without reading the user's state, which this task does not do. The text restates the request's own framing, and today's code accepts such output on either path. The trace's four runs did not reproduce it: it is stochastic.

## 5. Results by the four layers of Section 9

Every result below comes from a run in this task. Raw logs are in the ignored `evidence/s15/raw/`; summaries are committed.

### 5.1 Deterministic correctness (unit tests; fixture and recorded data)

| Command | Commit | Result | Evidence |
|---|---|---|---|
| `python3 -B -m unittest discover -s tests` | `08730d4` (baseline) | 75 tests OK | `evidence/s15/baseline/gates-08730d4ac0.txt` |
| same | `12e8d35` (priority 1) | 113 tests OK | `evidence/s15/p1/gates-p1.txt` |
| same | `da19f2c` (final code) | see Section 13 | `evidence/s15/final/gates-final.txt` |

**Coverage of Section 9.1, item by item:**

- **Assemble** (`tests/test_prompting.py`): deterministic; reference outputs for A.1 and A.2; the title rule; every requirement in resolved order; disabled fields and empty values excluded; context as background; no added sentence; a description required.
- **Output contract** (`test_prompting`, `test_workspace`): no internal text in Assemble's text, or in the fork, started and fresh-child instructions (including those the UI produces). Internal text is detected unless it is the user's own.
- **Build results** (`tests/test_build.py`):
  - all seven results from fixture output;
  - the user's meta-instruction (Appendix A.5) is `rejected`;
  - internal text, copied drafting text and the recorded paraphrase case are `rejected`;
  - writing a prompt is allowed when it is the user's own task.
- **Build application** (`test_build`, `test_workspace`):
  - only `accepted` changes anything; every other result leaves fields, suggestions, preview and revisions identical;
  - no automatic retry;
  - stale and archived results are discarded;
  - the previous revision is restorable, and Build never modifies a field.
- **No verbatim gating** (`test_build`): the A.1 reference, which says "the smallest necessary correction" for "Minimal changes", is accepted.
- **Suggestions** (`tests/test_suggest.py`):
  - every row of the interaction table, including Add selected and Dismiss all in the widget;
  - an example never becomes a value without a user action;
  - the grounded check against the description and the context;
  - collisions in every scope and state never touch a field;
  - persistence across save and load; dismissed names not proposed again;
  - Build and Suggest deduplicated into one area;
  - the request holds only the allowed inputs.
- **Requirement ownership** (`test_prompting`, `test_suggest`): an enabled empty field is never a requirement, and disabled values are never sent. The migration keeps every field's value and on/off state.
- **Job rules** (`test_build`, `test_workspace`):
  - each job is a fresh private restricted ephemeral session, with its own folder and only its inputs;
  - a result attaches to its node after a node switch;
  - cancelled and failed results apply nothing;
  - the bridge sets the job budget, and only on the job bridge.
- **Preview and clipboard** (`test_workspace`):
  - the clipboard text equals the preview;
  - an edit becomes a revision, and a refresh never overwrites an edit in progress;
  - receipts follow the revision; Restore previous works; stale text cannot be copied;
  - the tab fits its panel.
- **Runtime description** (`test_workspace`, `test_neutrality`): the header reads provider, runtime and model from it, also for a different description; product modules hold no lab identifiers.
- **Migration** (`tests/test_migration.py`): see Section 9.
- **Sandbox wiring** (`test_runtime`): native terminals and readers get the sandbox helper; restricted and private processes never do.
- **Priority 2** (`test_workspace`, `test_timeline`, `test_ledger`): tabs, the tree, the header, the label, remembered widths, card actions, and lineage in four reading orders. The new lineage tests fail on the previous code.
- **Regression:** every S1 test passes, or its intentional change is listed in Section 9.

### 5.2 Native integration correctness (pinned runtime, App Server, lab model; disposable state; no mock provider)

| Command | Commit | Result | Evidence |
|---|---|---|---|
| `tests/s15/gates.sh 08730d4 … model-pin s1 full composer launch` (baseline) | `08730d4` | all PASS | `evidence/s15/baseline/` |
| `wp6` smoke | `c5576ee` | PASS, all five sandbox results (Section 6) | `evidence/s15/wp1/` |
| `s15` smoke | `799e1eb` | PASS | raw `evidence/s15/raw/wp7/` |
| `wp6`, `model-pin`, `full`, `composer`, launch check, migration rehearsal, outcome record | `12e8d35` (priority 1) | all PASS or completed | `evidence/s15/p1/gates-p1.txt` |
| `s15` | `12e8d35` | **FAIL (134):** a harness defect, fixed in `adbedc5` (Section 10) | `evidence/s15/p1/s15-events-12e8d35ba8-harness-failure.txt` |
| `s1` | `12e8d35` | **FAIL:** a model-failed native turn (Section 10) | `evidence/s15/p1/s1-events-12e8d35ba8-model-failed-turn.txt` |
| `s15`, `s1` | `adbedc5` (product code identical to `12e8d35`) | PASS, PASS | `evidence/s15/p1/` |
| Final gates | `da19f2c` | see Section 13 | `evidence/s15/final/` |

What the `s15` smoke shows (Section 9.2), each once. The events are in `evidence/s15/p1/s15-events-adbedc51d1.txt`.

1. **End to end:** Suggest fields and Build prompt run through the real runtime from the Prompt tab, each in its own fresh private session. The session IDs differ.
2. **Isolation:**
   - the node's native conversation has the same turns and anchors before and after the jobs;
   - the native profile's session list, the private profile's (empty) list and the session tree are unchanged;
   - all four job requests declared no tools;
   - no approval was answered; the observer refuses any request by design.
3. **Cancel and limits:** a Build cancelled after 1.5 s stopped within 0.1 s and applied nothing. Every job request carried `max_output_tokens = 1024`, and every job ended within its 180 s.
4. **Clean context:** the second Build sent the same request as the first (same hash), in a different session, with input tokens 918 and then 914, not inflated by the first.
5. **Classification:** every real result was one of the defined results and was handled accordingly, including one `rejected` at `12e8d35` for internal text.
6. **Restart while pending:** the app quit while a Suggest job was running. After the restart, inputs, 9 pending suggestions and 4 revisions were identical, the preview showed the current revision, and no job was running.
7. **Copy and submit:** the built prompt was copied with **Copy**, pasted with Shift+Insert, and submitted by the test on a dedicated "Send check" node. It was observed as a receipt on that node and that revision.
8. **Sandbox:** the five results are in Section 6.
9. **Existing smokes:** pass, with the intentional changes listed in Section 9.
10. **S1 with intelligence off:** the S1 smoke never clicks Build or Suggest. It passed at `adbedc5`, and its last step checks that one question and answer gives exactly one card with zero jobs.

The rewritten `composer` smoke (`evidence/s15/p1/composer-events-12e8d35ba8.txt`):

- Build and Suggest from the Prompt tab leave no session in either profile and add no field.
- The kept fork mechanism creates one retained, archived fork, hidden from the ordinary list, reuses it (also after a restart), and leaves the native conversation unchanged. Its output was `truncated` at 144 tokens (Section 3).

The migration rehearsal is in Section 9.

### 5.3 Intelligence quality (recorded, not accepted)

See Section 7.

### 5.4 Human workflow validation

Not performed by me. The walkthrough is `reports/s1-5-walkthrough.md`. I make no usability claim.

## 6. The five sandbox results (Section 2.9)

Run in the namespace `run.sh` creates, with nothing answered. The first run is at `c5576ee` (`evidence/s15/wp1/RESULTS.md`), repeated at `12e8d35` (`evidence/s15/p1/wp6-events-12e8d35ba8.txt`) and at the final code commit (Section 13).

| # | Result | Outcome |
|---|---|---|
| 1 | The sandbox launcher starts in the `run.sh` namespace | **PASS.** `codex sandbox -- true` exits 0; "bubblewrap is unavailable" is gone. At `08730d4` it exited 101. |
| 2 | A harmless read-only command runs in the sandbox | **PASS.** `codex sandbox -- ls -a` exits 0. |
| 3 | A write the read-only policy forbids is still denied | **PASS.** Exit 1, "Read-only file system", no file created. A control without the provider's sandbox can write in the same nested namespace, so the denial comes from the policy. |
| 4 | A command issued by the model runs successfully | **PASS (model-dependent; verified).** At `c5576ee`, the first prompt raised an approval request, which was left unanswered and the turn interrupted. On the second prompt the provider ran `/usr/bin/bash -lc 'ls -a'`, exit 0. |
| 5 | The provider records that command, and Turn Details shows it | **PASS.** One command recorded (completed, exit 0). The card reads "1 command recorded by the provider · 0 failed", Turn Details lists it, and its output was fetched on demand. |

**The change:**

- `run.sh` binds the bundle's own `codex-resources/` read-only at `/runtime/codex-resources`, beside `/runtime/codex`, and refuses to start without `codex-resources/bwrap`.
- Native terminals and non-restricted App Server processes get the same read-only bind. Restricted or private drafting processes never do (chosen by the user).
- **Unchanged:** the bundle, the sandbox mode, the approval policy and network access.
- **Turn Details note:** the note on provider-recorded commands was kept, because it is still accurate.

## 7. Outcome record (Section 9.3)

**Intelligence quality validation deferred — capable model unavailable.**

The full record, with my classification of every accepted output and raw examples, is `evidence/s15/quality/OUTCOMES.md`. The data is in `evidence/s15/quality/runs-12e8d35ba8.json`. The job and prompt code is unchanged from `12e8d35` to the final code commit.

**Runs:** five Build prompt and five Suggest fields runs per reference input (A.1, A.2), all **accepted** structurally.

**My reading:**

- **Build A.1:** all five are thin restatements of the requirements. Two drop the objective's substance, and one invents behaviour (incorrect). None adds the derived implications or execution guidance that are Build's main value.
- **Build A.2:** all five pack the four field values into one sentence. They are weak, but none decided a stack or added a feature.
- **Suggest:** every run returned exactly the schema's minimum of two items. The proposals are generic (validation, error handling, design, UI), sometimes with a literal "example" as the value. None was grounded, which is correct here, and none repeated an existing field.

**Other real runs, from the smokes and probes:**

- **Build:** 10 accepted and 1 rejected (internal text), plus 3 cancelled by the test.
- **Suggest:** all accepted, except one `no_new` that was really a classification defect.
- **Fixed defects:** that `no_new` now reads `invalid` when no proposal is usable (`018a193`). An accepted Build that paraphrased the drafting rules is now rejected (`7b0a941`).

These were implementation defects, fixed; no failure was attributed to the model when it was ours. The drafting texts were not revised in response to the lab model: both are version 1.

**Demonstration path:** not added; the condition was not met.

## 8. Limits and budget values

| Limit | Chosen | Where | Measured |
|---|---|---|---|
| Output tokens per drafting job | 1,024 (the ceiling) | `RuntimeDescription.job_output_tokens`, applied by the job bridge as `max_output_tokens` | Build 96–301 tokens, Suggest 128–152. None truncated. |
| Time per drafting job | 180 s (the ceiling) | `RuntimeDescription.job_seconds`, the job deadline | Build 7.4–14.5 s, Suggest 7.8–11.6 s. Cancel takes effect within 0.1 s. |
| Input per job | (not a limit) | (not applicable) | About 790–920 tokens, against about 2,000–3,200 for the S1 drafting requests (tools, skills and base prompt removed) |
| Native terminal output | unchanged: the server default of 144 | `llama-server -n 144` | not changed by S1.5 (Section 12) |
| Prompt size bound for `accepted` | 20–8,000 characters and at least 4 words | `prompting.PROMPT_LIMIT` | not reached |
| Suggestion name, value, reason | 60, 300, 300 characters | `prompting` | names longer than 60 characters are dropped as unusable |
| Drafting-text reproduction | 10 consecutive words of any drafting text, or 5 of its drafting-only sentences | `prompting.COPY_WINDOW`, `META_WINDOW` | the recorded paraphrase case is caught; earlier accepted outputs are not affected |

**Why the ceilings:** a complete instruction plus five suggestions from a capable model can need several hundred tokens. Measured use stayed under 30% of the budget, and the time budget is not a constraint on this hardware.

## 9. Intentional changes to existing tests, and migration behaviour

**Intentional test changes (no assertion was removed merely to pass):**

| Test | Change | Reason |
|---|---|---|
| `test_project.test_inheritance_override_disable_and_scope_isolation` | `prompt.endswith(version)` became "no `ContextTree prompt` tag; the version is the text's hash" | Section 2.3 removes the tag |
| `test_migration`: backup-first test | The expected schema after migrating a schema 1 file is now 3, not 2 | Schema 3 |
| `test_migration`: unknown-future-schema test | Uses schema 4 instead of 3 | 3 is now current |
| `test_composer.test_prepared_prompt_preserves_the_contract_and_survives_reload` | Checks Assemble's text instead of "Title:/Task:" plus a model paragraph under the internal label; the inheritance and reload assertions are unchanged | Superseded format (Section 3 of the handoff) |
| `test_composer`: five Suggest-path tests removed (`…do_not_overwrite_existing_or_disabled_values`, `…terminal_control_output_is_not_accepted`, `…failed_cancelled_or_stale_drafts_change_no_state`, `…all_duplicate_suggestions_are_a_graceful_no_op`, `…new_suggestions_are_added_without_overwriting`), and the decoder sub-cases of `test_invalid_model_output_is_an_explicit_error` | They tested the S1 path that appended suggestions as enabled fields, now superseded, and its removed decoder | Each invariant is asserted again for the new path in `test_suggest` and `test_build`: never overwrite or re-enable an existing field, a graceful no-op when everything is a duplicate, failed/cancelled/stale changes nothing, control characters refused |
| `test_timeline.test_outline_collapses_turns_under_checkpoints` | The two card-width comparisons select the cards first | Actions now show on the selected card only (WP8); compared as S1 always did, with actions shown |
| Smokes: `composer` rewritten | Real Suggest and Build from the Prompt tab, then the kept fork mechanism directly | Its S1 assertions covered Prepare prompt, fixture fields and a reused durable fresh session, all superseded. The fork-path assertions (retained, archived, hidden, reused, native unchanged) are kept. |
| Smokes: `wp6` | Reports the five results; asserts the launcher starts, where S1 recorded exit 101 | The sandbox repair |
| Smokes: `s15` | New | Section 9.2 |

**Migration** (`contexttree/project.py`, `tests/test_migration.py`):

1. On loading an older `project.json` (schema 1 or 2), an identical backup `project.json.schema<N>-backup-<UTC>` (mode 0600) is written first, with `open(…, "xb")` and fsync.
2. The file is then migrated in memory, 1 → 2 → 3, and saved.
3. **Schema 2 → 3:**
   - fields gain origin, basis and source (all empty), keeping their values and on/off state: nothing is demoted;
   - earlier receipts become `legacy` revisions with no inputs key;
   - nodes gain pending suggestions, dismissed names, and a current revision (the last receipt).
4. A legacy prompt is shown in the preview, marked "Prepared by an earlier version", and cannot be copied until it is assembled or built again (chosen by the user). It stays restorable after that.
5. On any failure, ContextTree refuses to start with an explanation. The original file is left byte-identical; only the identical backup exists.
6. A schema it does not know (4 or later) is refused without writing anything.

**Tested on state files written by the application at `08730d4`:**

- **Unit tests:** `tests/fixtures/schema2-*-08730d4.json`, the baseline `s1` and `composer` smoke states.
- **Rehearsal:** with the real launcher (`tests/s15/migration-check.sh`) on a copy of the complete baseline `s1` smoke state: 12 nodes, 6 earlier receipts, 6 saved tasks, 7 operations, the provider profile and the ledger. The backup was identical, the schema went from 2 to 3, fields and receipts were unchanged (receipts now legacy), and the window appeared.

**What the user's first launch of this build does:** exactly that, to `~/contexttree-lab/contexttree-s1/.lab-state/project.json`, once. `ledger.json` is unchanged; its schema did not change. A `layout.json` is added when pane widths are first remembered.

## 10. Known limits, unresolved failures, and checks only a human can perform

**Failures during this task, all explained:**

1. **`s15` at `f0a5f8d`:** my smoke assumed a revision existed before the first Build; it now assembles first (`799e1eb`). The rerun meant to test the fix actually re-tested `f0a5f8d`, because I started it in parallel with the commit. Its log replaced the first run's log; the figures it held are in `OUTCOMES.md`.
2. **`s15` at `12e8d35`, exit 134:** after offering fixture suggestions to the already selected node, the Prompt tab was not refreshed, so the step depended on an unrelated refresh; and a `KeyError` aborted the app instead of failing the smoke. Fixed in the harness only (`adbedc5`); it then passed.
3. **`s1` at `12e8d35`:** the Kill-test native turn failed. The local model emitted a malformed tool call, llama.cpp answered HTTP 500 ("Failed to parse tool call arguments as JSON"), and Codex ended the turn with its generic "high demand" message. ContextTree recorded it as failed, which is correct. This is the class of failure S1 reported at `03a313d`; that step requires a completed turn. `s1` passed at `adbedc5`, which has the same product code.
4. **Found by reviewing screenshots and outputs, and fixed:**
   - the Prompt tab wider than its panel (`a3f8292`);
   - a paraphrase of the drafting rules accepted (`7b0a941`);
   - "no new suggestion" reported when no suggestion was usable (`018a193`);
   - session-tree statuses pushed out of view (`81d6928`).

**Known limits:**

- **The lab model** writes weak instructions and generic suggestions (Section 7). Model-dependent smoke steps can fail when it emits malformed tool calls.
- **The kept fork mechanism** gets the native 144-token budget and reuses its retained fork (Section 3).
- **Suggestion names** longer than 60 characters are dropped as unusable; when none is usable, the result is `invalid`.
- **The reproduction check** uses phrase runs. A legitimate instruction that repeats five words of a drafting-only sentence would be rejected, but those sentences are about the drafting request itself, so this is unlikely.
- **Quitting during a job:** a job running at quit is discarded, by design: nothing from it is applied. Its result message does not survive a restart.
- **Native agent output:** answers in the terminal are still capped by the server's 144-token default (unchanged).
- **Unchanged from S1:** `/new` in a new Git worktree, `/resume` to an existing conversation, and the other S1 limits.

**Only a human can check:**

- the walkthrough on a real display;
- real clipboard paste and Enter;
- answering the native approval the agent may request for a command (walkthrough step 6);
- the `/new` worktree dialog;
- whether the Prompt tab, the suggestions, the messages and the header are understandable;
- behaviour with a capable model.

## 11. Deviations from the handoff, and why

1. **The sandbox helper is mounted only for native and non-restricted processes,** not for restricted or private drafting processes. This is the user's choice: a drafting job can never start a command.
2. **The job output budget** is applied by a second local bridge used only by the private drafting profile. This is the user's choice: native terminals keep the server default.
3. **Legacy prompts** are shown but blocked until prepared again. This is the user's choice.
4. **Drafting sessions declare no tools and no skills,** through four configuration switches in the restricted drafting App Server only. This was not named in the handoff; it implements "never run tools" and removes 1,700–5,200 characters of unrelated text from every drafting request.
5. **The `s15` copy-and-submit step uses a dedicated "Send check" node,** whose description asks for a one-word reply without tools, instead of the A.1 node. Submitting an instruction to fix code risks a native approval dialog that the test must not answer. The step waits for the submitted turn to end and stops and reports if it does not.
6. **Sandbox results 4–5 use an App Server test session,** as S1 did. Test terminals run with the shell tool switched off, a measure S1 already used. A person checks the terminal path in walkthrough step 6.
7. **The reproduction check was refined once** (`7b0a941`): 10 words of any drafting text, or 5 of its drafting-only sentences. The trigger was a recorded output that the first version missed. The drafting texts themselves were not changed.
8. **The outcome record ran at `12e8d35`,** the priority-1 code, not at the final commit. The job and prompt code is identical (`git diff 12e8d35 da19f2c` on `prompting.py`, `composer.py`, `runtime.py`, `responses_bridge.py`, `project.py` is empty).
9. **The handoff's WP order** put WP1 before WP2. I ran the WP2 trace first, on the starting commit's export, so it recorded today's behaviour before any change; WP1 followed immediately.

## 12. Product decisions needed from the user

1. **The fork-based drafting path:** keep it unused, remove it, or rework it? If re-enabled, it needs a clean context (no reuse of the retained fork) and the job budget, and it inherits the conversation.
2. **Native terminal output budget:** keep the server default of 144 tokens for the agent's own answers, or raise it? Raising it is a runtime change outside S1.5.
3. **Suggest fields minimum of two:** the schema's minimum makes a weak model pad. Keep "two to five", or allow zero or one?
4. **Job result after a restart:** a job running at quit leaves nothing, by design. Should the Prompt tab say so after the restart?
5. **The drafting-only phrase check:** accept rejecting outputs that repeat five words of the drafting rules, or make it stricter or looser?
6. **Still open from S1:** a local model catalog for `/model`, and a write-enabled validation with a person answering approvals.

## 13. Final gates, state after, launch, and walkthrough

**Final gates at the final code commit `da19f2c`** (`evidence/s15/final/gates-final.txt`), run one after another:

| Gate | Result |
|---|---|
| Unit tests | **117 tests OK** (75 at the start) |
| `s15` smoke, both phases | **PASS** (114 s) |
| `wp6` smoke: the five sandbox results | **PASS.** 1–3 as before. 4: the model's third prompt ran `ls -a` (exit 0); the first two raised approval requests, left unanswered. 5: recorded and shown in Turn Details, with its output fetched. |
| `model-pin` smoke | **PASS** |
| `s1` smoke, all three phases (intelligence never used) | **PASS** (214 s) |
| `full` smoke, both phases | **PASS** |
| `composer` smoke, both phases (rewritten) | **PASS** |
| Launch check on an export of the commit | **PASS** |
| Migration rehearsal on the complete 12-node state written by `08730d4` | **PASS:** identical backup, schema 2 → 3, nothing changed but the schema additions |
| Launch check from the working copy itself, the user's command with a disposable state | **PASS:** window "ContextTree \| Native Codex workspace", exit 0 after SIGTERM. All tracked files equal `da19f2c`; the only untracked file was this report's draft, which `run.sh` does not mount. |

**Screenshots:** `evidence/s15/final/screenshots/` shows:

- the header's runtime line;
- the Prompt tab in its new order, with the suggestions area;
- the six tabs ending in **More**;
- the session tree's "Title · Status" rows;
- the one-line terminal header;
- "Project name & governance";
- Turn Details listing the model's `ls -a`.

**State after** (`evidence/s15/state-after/`, taken at 22:27 after every run of this task; comparison in `evidence/s15/state-after/COMPARISON.txt`):

| Item | Before and after |
|---|---|
| Original prototype: repository state and file hashes (`repo-state.txt`) | **IDENTICAL** |
| Runtime bundle: listing of 6,982 entries with sizes and modification times | **IDENTICAL** (`abe6f7bc…`) |
| Runtime bundle: `codex`, `llama-server`, `model.gguf` hashes | **IDENTICAL** |

This task never read or wrote the user's `.lab-state`.

**Launch:**

```bash
cd ~/contexttree-lab/contexttree-s1 && bash run.sh
```

- **Prerequisites:** as in the README. The runtime bundle must contain `codex-resources/bwrap` beside the pinned binary; it does.
- **The user's first launch of this build** migrates `.lab-state/project.json` once: an identical backup `project.json.schema2-backup-<UTC>` is written first, then the file is migrated to schema 3 (Section 9). If migration ever failed, ContextTree would refuse to start and leave the file untouched.
- **Walkthrough:** about 15 minutes, in [s1-5-walkthrough.md](s1-5-walkthrough.md). It covers the eight steps of Section 10 of the handoff, what to expect at each, and where the lab model's weak answers make a step look odd. No human has performed it yet.
