# CW report: core workflow, in two stages

ContextTree task CW on the working copy `~/contexttree-lab/contexttree-s1`, branch `implementation`. Every result below
comes from a run made in this task. Raw logs are in the ignored `evidence/cw/raw/`; summaries and records are committed
under `evidence/cw/`.

## 1. What I ran as, and the commits

- **Model and effort:** Opus 5.5 at reasoning effort **max**, as the user stated before the work began. The handoff asks
  for xhigh: a deviation, not a silent substitution (Section 8). I could not read either from inside the session.
- **Date:** 2 December 2026 (PST).
- **Running instance:** one was running from the working copy at the first check. I stopped and asked; the user closed
  it. Afterwards `ps` showed none. I never read, listed or changed the user's `.lab-state`, and every run used
  disposable `.smoke-*` state.
- **Starting commit:** `40925769939e3c5db0caa4382c4f79b558d0f081` (`4092576`). Branch, clean tree, no remote and no
  stash were confirmed with read-only Git.
- **Stage 1 commit:** `3143775`, which marks the end of Stage 1. Its code is that of `d82b529`, where the Stage 1
  checks ran.
- **Final commit:** the last commit on `implementation`, which adds the evidence of the correction of Section 12 and
  this report's update. The code is final at its parent `a5f06cd`, where the correction's gates ran. The Stage 2
  gates ran at `db14563`.

| Commit | What |
|---|---|
| `d82b529` | Stage 1 code and tests: titles alone, duplicate sections, Read tasks again, no field inheritance, work started |
| `3143775` | End of Stage 1: the runtime look, the lean decision, Stage 1 checks (evidence only) |
| `db14563` | Stage 2: the Prompt Builder, schema 6, snapshots, tests and smokes |
| `f26b402` | Report, walkthrough, README, Stage 2 evidence, state after |
| `a5f06cd` | Correction after the user's first test: Build prompt keeps the added fields (Section 12) |
| the final commit | The correction's evidence and this report's update |

## 2. What changed

### Stage 1

- **Task sections** (`contexttree/tasks.py`):
  - In an automatic section, an item needs a title; its description is optional and never invented.
  - Identical sections (the same items in order, ignoring case and runs of whitespace) count as one, and identical
    items in a section as one.
  - Sections that differ give no card, and a line on the turn says why.
  - Read tasks offers each distinct list once.
- **Read tasks again** (`discovery.py`, `ui.py`, `timeline.py`): offered when every record of a turn was dismissed and
  none was used. Reading again replaces them, so a turn keeps one set and no second child or saved task can come from
  a used task.
- **No inheritance** (`project.py`): ancestors' fields are no longer merged into a node's prompts or drafting requests.
  The Prompt tab says so in one line where ancestors hold fields.
- **Work started** (`ledger.py`, `ui.py`): only a turn of the node's own counts, not inherited turns and not a
  compaction.
- **The lean profile was not shipped** (Section 4).

### Stage 2

- **Data, schema 6** (`project.py`):
  - The Description is the objective text.
  - The working draft is the new `intent`, the fields of "This prompt", and the selected knowledge.
  - "Node overrides" are a node's earlier fields, and project fields are project defaults. Both are listed and copied
    into the draft only by choice.
  - Receipts gain `copied_at` and `snapshot`.
- **Composition** (`prompting.py`):
  - The request is the intent. While the intent is empty and the node has no turn of its own, the request is the
    objective text.
  - Assemble gives the request, then the fields that have a value under "Requirements:", then the knowledge under
    "Background from earlier work:".
  - `build-instruction-3` returns `{"prompt"}` only, and the fields that have a value and the knowledge follow the
    model's text word for word (Section 12; `build-instruction-2` before it).
  - `suggest-instruction-3` proposes up to five fields, each with a value and a basis ("from_input", checked word for
    word against the intent, objective and background, or "proposed").
- **Suggest fields** (`composer.py`): a valid run replaces the pending suggestions, an empty one clears them, a
  failed, cancelled or malformed run leaves them, and a stale one is ignored. Added fields are never touched. An added
  suggestion goes to the draft.
- **Snapshots** (`project.py`, `ui.py`):
  - Copy (Prompt tab or ready strip) freezes the inputs, how the text was produced, and the exact copied text.
  - A snapshot is observed only from a user message of the node's own turns that began after the Copy.
  - On observation, the draft is cleared unless it changed since the Copy, and the knowledge it included is
    deselected.
  - A new revision never inherits an earlier delivery state.
- **The Prompt tab** (`ui.py`, `suggestions_view.py`) follows the order of Section 4.7. "Node overrides", "This
  prompt" and "Resolved fields and sources" are gone. Knowledge to include appears only under its conditions. The
  S2R task-guidance part, Mark sent and Restore previous stay.
- **Children:** the objective is the task's description (the title is the node's). The first draft's intent is the
  existing first instruction, unchanged.

## 3. Root causes, and the short verdicts of Section 3.1

**Confirmed in the source and corrected:** the three design defects of handoff Section 2.3:
- ancestors' fields in a child's prompts and drafting requests;
- an accepted suggestion becoming an inheritable node field;
- "work started" counting inherited turns.

Unit tests and the native `s2r` smoke show each one corrected. **Confirmed natively:** the lab model writes two task
sections in one final message. In the Stage 1 `s2r` gate, attempt 1's answer held the same section twice, with
title-only items. Under S2R that gave no card, under CW one set.

The runtime look is in `evidence/cw/arms/RESULTS.md`:
- **Model capability:** a factor. Alone, the model answers all three prompts. Inside the agent's context it writes
  working code in only 2 of 6 small-request answers.
- **Native context complexity:** the main factor for refusals and restated internal material. The broad request was
  refused in 5 of 6 native conversations (the direct call answered it), and the model once listed its tool names. Which part of
  the ~20–25 KB context matters is **undetermined**.
- **Bridge transformation:** not a cause. Only the documented adaptations occurred, in all 42 requests.
- **Developer-role rendering:** developer messages are rendered as system blocks; the effect is **undetermined**.
- **Chat-template compatibility:** no fault seen for messages and function tools; the TUI's tool namespace is
  **undetermined**.
- **Task-specific prompt composition:** the task guidance turns every answer into a plan on this model. In the one
  look at a forked child, its prepared prompt held no parent field but ended with the guidance (discovery in effect),
  and the model repeated the parent's whole plan.

**Measured, against the handoff's figures:** the developer message that begins `<skills_instructions>` (6,918 bytes
in INV-1, 6,583 here) has three parts:
- skills, 1,372 bytes;
- permissions, 3,882;
- collaboration mode, 1,329.

## 4. The lean profile: not shipped

Section 3.2 asks for a clear gain over matched pairs. After the nine pairs the rule allows:
- **Answering the request:** the lean answers addressed it in 6 pairs (7 if a restated request counts), against 6
  for the present runtime. Three more are needed.
- **Restating internal material:** the present runtime did so in 2 pairs and the lean profile in none. Three are
  needed.

The other conditions therefore did not apply, and `/goal` was never typed. Recorded but not part of the rule:
- the lean first answers were about twice as fast on the short prompts;
- the two switches remove only the skills part and the three goal tools, not the MCP resource tools the model named.

## 5. Implementation decisions (where the handoff left the choice)

- **Identical sections:** compared in order, after removing identical items inside each. A reordered copy counts as
  different, so it is never merged. The seven-task limit counts distinct tasks. The S2R rule that a title over 100
  characters gives no automatic card stays; Read tasks still shortens such a title.
- **Read tasks again:** replaces the turn's dismissed records only when none was used for a child, a saved task or an
  operation.
- **The reason for differing sections** is a line on the turn, as well as in Turn Details.
- **Data model:** the existing fields are reinterpreted rather than copied: `task` is the objective text,
  `prompt_fields` the draft's fields, `fields` the earlier fields. Defaults and earlier fields are copied into the
  draft, with origin "default" or "earlier"; a name already in the draft is refused.
- **Snapshots:**
  - `copied_at` is the first Copy of that exact text. A re-copy with different text (for example with or without the
    task guidance) moves it.
  - The draft is compared with a key of the intent, the draft fields, and the selected knowledge.
  - Receipts from before CW are marked `{"earlier": true}` and keep their earlier observation rule.
  - A revision never copied is never observed.
- **Observation clears what was delivered:** on observation, the knowledge a snapshot included is deselected, also
  when the draft is kept. This is the user's choice.
- **Build prompt with an empty intent** uses the objective as the request until the node's first own turn, like
  Assemble. This is the user's choice. A built or assembled prompt made that way can no longer be copied once that
  turn exists.
- **Assemble's fixed form:** the request; "Requirements:" with `- Name: value` for each enabled field that has a
  value; "Background from earlier work:". No title, and no other sentence.
- **Suggest fields:**
  - Up to five suggestions; one without a value is not usable.
  - "from_input" is kept only when the value is found word for word.
  - A proposed name that matches an added field, or a dismissed name, is left out.
- **Knowledge for a fork:** reviewed findings are not offered, since the conversation inherited its history. Existing
  selections and updates from children still are.
- **Kept as they were:** Mark sent, Restore previous, Cancel and Retry, interrupted-job notices, and the field table's
  switch.

## 6. Checks

### Run, with results

| Check | Where | Result | Evidence |
|---|---|---|---|
| Unit suite | `d82b529` (Stage 1) | **303 tests pass** (287 before: +16) | `evidence/cw/stage1/gates-d82b529.txt` |
| Unit suite | `db14563` (Stage 2, final code) | **315 tests pass** (+12 more) | `evidence/cw/stage2/gates-db14563.txt` |
| Runtime look, 4 arms × 3 prompts + 2 extra runs for arms 2–3 | export of `4092576` | Recorded (Section 3); bridge unchanged in 42 requests; no self-started turn, no tool call | `evidence/cw/arms/` |
| Rendering, one look (server's template endpoint) | the same | Developer → system blocks; tools in the first system block | `evidence/cw/arms/render.json` |
| Native 8.1-2 and 8.1-3: `s2r` smoke with fields on the parent, two restarts | `d82b529` | **Pass, first run.** Titles alone and a repeated section gave cards at attempt 1; Fork task and Start prepared children without the parent's fields; no duplicates | `evidence/cw/stage1/` |
| One look in a forked child (Section 3.1) | `d82b529` | Recorded: the answer repeated the parent's plan | `evidence/cw/stage1/child-look.json` |
| Native 8.2-1, 8.2-2, 8.2-3: new `cw` smoke and its restart | `db14563` | **Pass, first run.** Suggest replaced 4 pending suggestions with 3 and left the added fields as they were; the Build request held exactly the allowed inputs (work started: true); the snapshot went from prepared to observed (turn 2) and the draft was cleared; cancel took 0.2 s and changed nothing; jobs added no turn and left no session; the pending job at quit was reported, not resumed | `evidence/cw/stage2/gates-db14563.txt`, `screens/` |
| Native 8.2-4: migration rehearsal with the real launcher | `db14563` on a state of `4092576` | **Pass.** Identical backup (0600); schema 5 → 6 with additions only; 2 nodes, 2 defaults, 3 earlier fields, 3 draft fields, 2 pending suggestions, 1 selected finding, 1 selected update, 3 receipts kept; one configuration line changed (the port); the window appeared | `evidence/cw/stage2/migration-check.json` |
| `s1` (identity, fork boundary, Save, Start, restart) | `db14563` | **Pass, first run** | `gates-db14563.txt` |
| `s2r` (task cards, Fork task, Save task, two restarts) | `db14563` | **Pass, first run**; a second child look, by-product of the smoke: the same pattern | `gates-db14563.txt`, `stage2/child-look.json` |
| `full`, `composer`, `s2-update`, `s2r-hooks`, `s2` (their subjects touch what changed) | `db14563` | **Pass, each on its first run**; `s2` got valid task sections through the hook at attempts 1 and 2 (S2R: 5–9) | `gates-db14563.txt` |
| Launch check, `bash run.sh` from the working copy, state `.smoke-launch-cw` | final code | **Pass**: window "ContextTree \| Native Codex workspace", "Local runtime ready." | `stage2/screens/launch-final-working-copy.png` |
| Prototype and runtime bundle, before and after | — | Byte-identical | `evidence/cw/state-after/COMPARISON.md` |

Tests and smokes changed on purpose (no assertion was removed merely to pass):

- **Rewritten for their changed subject, with their critical assertions kept:**
  - `test_prompting` (Assemble, the output contract, revisions). One assertion is reversed: "the same text keeps its
    delivery state" now reads "a new revision never inherits a delivery state" (Section 4.4).
  - `test_build`: the output is the prompt only; the job rules are kept; a new exact-request test.
  - `test_suggest`: the replacement table; values and sources; the request's inputs.
- **Retired for their changed subject:**
  - The S1.5 suggestion interaction table, with examples as placeholders.
  - "Build suggestions join the area", because Build no longer suggests.
  - `test_p2`'s example-note test, replaced by a test of values and sources.
- **Adapted to the new rules:**
  - `test_tasks`: a title-only item is now valid, by the user's decision.
  - `test_project` and `test_composer`: they asserted inheritance from the parent and now assert its absence.
  - `test_suggest`: a parent's field name is no longer a collision.
  - `test_backlog` `ReceiptTest`: a receipt must be copied before it can be observed.
  - `test_migration`: schema 6, with a new schema-5 state written by the starting commit's code.
  - Workspace tests: the intent and the objective in place of the description.
- **Smokes:**
  - `s15` is **retired**: its subject, the S1.5 Prompt tab, is replaced. Its job checks (isolation, cancel, quit while
    pending, restart) moved into `cw`; clean context and cancelled or interrupted jobs remain in the unit tests.
  - `s2r`: three attempts per model-dependent check (Section 7), fields on the parent, and the child look.
  - `s2-update`'s restart: the delivered update is no longer selected, by the user's decision.
  - The rest follow the new draft.

### Not run, or deferred

- `model-pin`, `wp6` and `s2-nav`: their subjects (the model pin on resume, the command sandbox, `/new` and adoption)
  did not change.
- The goal compatibility check of Section 3.2 (item 3): only for a shipped lean profile.

### Only the user can test

- The walkthrough (`reports/cw-walkthrough.md`), including the first launch on their own state and its migration.
- Any judgment of usefulness or readability. This report makes none.

## 7. Known limitations

**Intelligence quality validation deferred — capable model unavailable.**

**The lab model**:
- **Native context:** inside the agent's native context it refuses broad requests (5 of 6), writes working code in
  only 2 of 6 small-request answers, and once listed its own tool names.
- **Task guidance:** with the guidance it plans for everything, including a simple question.
- **Forked children:** in both looks a child forked for one task answered with the parent's whole plan.
- **Drafting jobs:** Suggest fields gave names that fit a postcode task but numbered generic names elsewhere, values
  that range from useful to empty, and once the instruction's own examples. Build prompt was coherent in one case and
  repeated its request in two (`evidence/cw/stage2/drafting-outputs.md`).

**Product limits accepted for this MVP**:
- **Children and the guidance:** with task discovery in effect, a child's first prompt still ends with the task
  guidance (the S2R rule: a child's conversation gets it once). On this model that likely drives the repeated parent
  plan. Task focus is deferred; whether children should get the guidance is a decision for the user.
- **Task sections:**
  - Identical sections are compared in order, so a reordered copy gives no automatic card; Read tasks offers both.
  - A task title over 100 characters in an automatic section gives no card (unchanged from S2R).
- **Snapshots:**
  - A snapshot is observed only from the exact copied text, the task guidance part included. A prompt changed in the
    terminal, or sent with its guidance part removed, stays "Prepared". This is deliberate: no delivery is claimed.
  - Copying the same revision again with a different guidance decision moves the Copy time.
- **Knowledge and the draft:** knowledge a sent snapshot included is deselected even when a newer draft is kept.
- **Earlier prompts:** prompts prepared before this build stay visible but cannot be copied until assembled or built
  again.
- **Kept from earlier builds:** "Mark sent" stays. A person's mark is not observation and does not clear the draft.
- **Not covered by automated tests:** the Prompt tab's layout is checked only by eye (an offscreen render and the
  smokes' screenshots) and by its width test.

## 8. Deviations from the handoff

1. **Reasoning effort:** max, not xhigh (Section 1).
2. **Retired smoke:** the `s15` smoke is retired, not adapted (Section 6), and its job checks moved into `cw`.
3. **Two child looks instead of one:** the second is a by-product of the `s2r` smoke at the final code.
4. **More gates than the minimum:** at the end of Stage 2, `full`, `composer`, `s2-update`, `s2r-hooks` and `s2` ran
   as well as the required ones, because the behaviour they cover changed.
5. **The runtime look ran from an export of the starting commit.** The runtime and the terminal command are the same
   at the Stage 1 code.
6. **Two Stage 1 commits:** the Stage 1 commit `3143775` holds evidence only, on top of the Stage 1 code commit
   `d82b529`, so that the checks ran on committed code.
7. **Wording:** the Appendix B texts are used almost as given; the knowledge section reads "Knowledge to include" and
   its button "Choose knowledge".

## 9. Migration notes

- **Schema 5 → 6** (`migrate_v5`): additions only.
  - Each node gets `intent: ""`.
  - Each receipt gets `copied_at: null` and `snapshot: {"earlier": true}`: a snapshot without inputs that keeps its
    earlier observation rule.
  - Nothing is removed or rewritten. The meaning changes as Section 4.5 describes: Description → objective text;
    "This prompt" → the draft's fields; "Node overrides" → earlier fields; project fields → defaults. Pending
    suggestions, dismissed names, selections and receipts stay.
- **The user's first launch:**
  1. It writes `.lab-state/project.json.schema5-backup-<UTC time>` (0600) beside the file.
  2. It migrates the file once.
  3. On failure it refuses to start and leaves the file untouched; the unit tests cover this.
- **What the user sees after migration:**
  - Nothing stored is added to a prompt by itself.
  - Earlier prompts must be assembled or built again before Copy.
  - Consent for the task guidance (`guidance-1`) still counts, since the text did not change.
  - No hook or goal is touched, and the runtime is unchanged.

## 10. The original prototype and the runtime bundle

Byte-identical before and after (`evidence/cw/state-after/COMPARISON.md`), and the state before equals the S2R state
after:
- **The original prototype:** `experiment/native-composable-workspace`, with the files S2 recorded.
- **The runtime bundle:** 6,982 entries, listing digest `abe6f7bc…`; `codex` `ad83b94c…`, `llama-server` `c2a111b9…`,
  `model.gguf` `da2572f1…`.

## 11. Launch and walkthrough

- **Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`. Verified once at the end from the
  working copy with the disposable state `.smoke-launch-cw`.
- **Walkthrough:** `reports/cw-walkthrough.md`, about fifteen minutes, no hooks, ten steps.
- **What the user should test by hand:**
  - the first launch on their state, with its migration and backup;
  - an ordinary conversation;
  - cards for one-line tasks, one set for a repeated section, and Read tasks (also "again");
  - Fork task and Save task with fields on the parent;
  - continuing in the child;
  - Suggest fields twice;
  - editing a suggested value, own fields, a project default, an earlier field;
  - Build prompt (its text followed by your fields that have a value, word for word) and Assemble without AI;
  - Copy and send, until the line reads "Seen in the conversation" and the draft clears;
  - quitting, launching again, and starting the saved task.

## 12. Correction after the user's first test: Build prompt keeps the added fields

- **Found by the user:** a built prompt did not contain the fields and values they had added.
- **Cause:**
  - The fields reached the Build request (the `cw` gate checks it), but the accepted prompt was the model's text
    alone.
  - The checks did not require the fields to appear, and the lab model leaves them out (the Stage 2 record:
    "implied, not stated").
  - Once such a prompt was sent, the draft was cleared and the knowledge deselected, as if they had been delivered.
- **Change (`a5f06cd`):**
  - An accepted Build is the model's text, then the fields that have a value, then the knowledge to include, word
    for word, in Assemble's fixed form. One function (`attached`) serves both, so the form cannot drift apart.
  - `build-instruction-3` tells the model that they are attached, and not to repeat them.
  - The checks on the model's text are unchanged. The whole text is also checked for terminal control characters.
  - Open points, switched-off fields, pending suggestions, defaults and earlier fields are still never attached.
  - The Fields note and the Build status line say so, as do the README and the walkthrough.
- **Checks run at `a5f06cd`** (`evidence/cw/correction/gates-a5f06cd.txt`), each passing on its first run:
  - unit: **316 tests pass**. The new test covers a model text that leaves the fields and the knowledge out.
  - `cw`: attempt 1 was rejected by an existing check (the model wrote "node objective"). Attempt 2 was accepted
    and ended with "Requirements:" and both added fields, word for word. It was pasted, seen at turn 2, and the draft
    was cleared.
  - `composer` and `full`: pass.
- **Not run again:** the other gates. Their subjects do not include a built prompt's text.
- **Limitation:** a model that restates a field anyway gives it twice. The lab model did so in the `cw` gate. Edit
  the preview if it matters.
