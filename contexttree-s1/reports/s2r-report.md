# S2R report: task decomposition refinement

ContextTree task S2R, on the working copy `~/contexttree-lab/contexttree-s1`, branch `implementation`. Every result below
comes from a run made in this task; raw logs are in the ignored `evidence/s2r/raw/`, and the summaries and records named
here are committed under `evidence/s2r/`.

## 1. Model, date, and the state of what must not change

- **Model and effort:** the handoff asks for Opus 5.5 at reasoning effort xhigh. I could not verify the model from inside
  the session. The user confirmed before the work began that this is the right model ("implement, this is the right
  model"). **The session's reasoning-effort setting is max, not xhigh.**
- **Date:** 2 December 2026 (PST).
- **Running instance:** none from the working copy, checked with `ps` before any change (no `flock`, `bwrap`,
  `python3 -m contexttree`, `llama-server` or `codex` process). Every native run in this task was my own, from an
  exported commit or the disposable states named below.
- **The user's `.lab-state`:** not read, listed, copied or changed. No hook was installed or trusted there, no goal was
  touched there. Every run used disposable `.smoke-*` state.
- **The original prototype** (`~/contexttree-lab/contexttree-prototype`) and **the runtime bundle**
  (`~/contexttree-lab/agent-integration-poc/sandbox/runtime`), with `tests/s1/state_snapshot.sh`:
  - Before (`evidence/s2r/state-before/`): byte-identical to the S2 state after (`evidence/s2/state-after/`). The
    prototype is on `experiment/native-composable-workspace` at `a4e0a57` with the 7 modified and 4 untracked files S2
    recorded. The runtime listing has 6,982 entries, digest `abe6f7bc…`; key files `codex` `ad83b94c…`, `llama-server`
    `c2a111b9…`, `model.gguf` `da2572f1…`.
  - After (`evidence/s2r/state-after/`, taken after the final gates and the launch check): byte-identical to before,
    file by file (`COMPARISON.md`).

## 2. Commits

- **Starting commit:** `df46f17358685d0a851860201a66767b3238f9c4` (`df46f17`), as the handoff states; branch, clean tree
  and no remote confirmed with read-only Git commands.
- **Final commit:** the last commit on `implementation`, which adds this report and the final evidence. The code
  is final at its parent `ed590ff`, where the final gates ran.

| Work package | Commits |
|---|---|
| WP0 preconditions and baseline | `efc1f8a` |
| WP1 goal diagnosis | `6ae5b80` |
| WP2–WP6 guidance, consent, in-effect and delivery, task sections, Read tasks, task cards | `c4911e1` |
| WP7 native checks, README, walkthrough (priority 1) | `d12ffae`, `2b042e2` (priority-1 gates ran here) |
| WP8–WP10 (priority 2) | `ab23372` (code and unit tests), `14983d3` (native checks, README, walkthrough) |
| Outcome probe fix | `f46dcf6` |
| Wrapped text on turns and task cards shown in full (the final code) | `ed590ff` |
| Report, outcome record, final gates and state after | the final commit |

## 3. The goal diagnosis (WP1)

Full record: `evidence/s2r/wp1/RESULTS.md`.

- **How:** `tests/s2r/goal_probe.py` in a run.sh-like namespace, on the build at the starting commit, hooks absent.
  Each conversation was a fresh terminal started exactly as ContextTree starts a node's terminal, with the product's own
  tool configuration (shell tool on). The probe typed one prompt, then only watched and read, all read-only: the
  provider's turn listing, its goal read (`thread/goal/get`), the session file of this disposable profile, every request
  the bridge received and sent (without headers), and the model server's log. Prompts: the prompt of test 1, an online
  bookstore, and a CI/CD pipeline; five fresh conversations each.
- **1. Does the model call the goal-creation tool by itself?** No. In fifteen fresh conversations it called no goal tool,
  and the provider's goal read showed no goal afterwards. The goal tools were declared in every request.
- **2. What starts the following turns?** None started in those fifteen conversations. To answer the question, the test
  set a goal itself with `/goal <the prompt of test 1>` in its own terminal, which the handoff allows for the
  diagnosis. The provider then started eight turns on its own, back to back, with no user message.
  - The session file marks each one deterministically: `turn_attribution.turn_trigger: "goal"` on the turn's start
    event, and an internal message "Continue working toward the active thread goal…".
  - The provider's turn listing, through which ContextTree reads history, carries no such field.
  - No turn started after the terminal was closed: ContextTree's own readers never continue a goal.
- **3. What does the bridge send?** In every request of all sixteen conversations it changed nothing but its two
  documented adaptations; roles and order were otherwise preserved. With an active goal, each request carried the
  provider's goal item, which the bridge sent as an assistant message beginning "Codex goal context:".
- **4. Is there an agent answer the Timeline does not show?** Yes. Seven of the eight continuation turns ended with an
  answer, and the S2 Timeline showed them only as "Other activity". Every one restated goal bookkeeping ("The goal is
  active with no progress reported…"), the pattern of test 1.
- **Verdict: not confirmed within the budget.** The first link, the model's own goal call after a broad request, never
  appeared. **Nothing about goals was changed:** the goal feature stays on for native terminals and the bridge keeps its
  adaptation. The three checks of a shipped adjustment therefore do not apply, and `/goal` was not typed in an adjusted
  runtime. Goal activity is a confound that every later native test records (turns that started by themselves).
- **Counts recorded afterwards, on the prompts of Section 10.3:** see Section 10 below (turns that started by
  themselves, tool calls the agent refused, tool calls the server could not parse).

## 4. What was built, and what was deferred

### Priority 1 (all built)

- **WP2, task guidance and consent.**
  - `contexttree/guidance.py` holds the one text (Appendix A.1, unchanged) and its version `guidance-1`. It has no
    template or placeholder, names nothing of ContextTree, and reads correctly inside a prompt and as a separate
    message.
  - Consent is for a version: `Project.consent_state()` is given, changed (given for another text) or none. The S2
    consent becomes consent for `discovery-1`, which no longer counts.
  - The panel shows the exact text and the Appendix B wording. The node's control uses the Appendix B lines.
- **WP3, two facts per turn, the schedule, and delivery without duplication** (`contexttree/discovery.py`,
  `contexttree/ui.py`).
  - **In effect** is recorded once per turn. With a signal it comes from the reporter's record. Without one, it is the
    node's state when ContextTree first observes the turn: a provisional record that becomes final 15 s after the turn
    began, and only right after the inbox was processed, so that a signal on its way always replaces it.
  - **Delivered:** the hook added it (the reporter's record), or it appears verbatim in the turn's persisted user
    message. Preparing a prompt is not delivery.
  - **Schedule:** a conversation needs the guidance while there is no delivery of the current version in it since its
    latest compaction. No reminder, no epochs.
  - **Delivery** is either the final part of a prepared prompt (Prompt tab, child's ready strip), decided at the moment
    of Copy, or the hook through the unchanged reporter (policy data only). Section 6 gives the boundary.
  - **Turn Details** show both facts, and why there are cards or none.
- **WP4, task sections** (`contexttree/tasks.py`). All or nothing, by the rule of the guidance version recorded for the
  turn. Turns recorded with `discovery-1` keep the S2 block parser and their S2 cards. The answer is shown in full.
- **WP5, Read tasks from this answer** (`contexttree/tasks.py`, `contexttree/tasks_view.py`). Deterministic and
  previewed. It reads the task section if there is one, otherwise the answer's top-level lists, and works whatever the
  state of hooks, consent or the node's setting.
- **WP6, task cards, Fork task, Save task and Start** (`contexttree/timeline.py`, `contexttree/ui.py`,
  `contexttree/backlog.py`).
  - Cards read "Task k of n · proposed by the agent" or "· read from this answer by you", with **Fork task**, **Save
    task**, and Dismiss in the overflow. The turn's own actions sit under "This turn:", with tooltips saying they act on
    the whole conversation.
  - The child's prepared first instruction is built from the task (`task_instruction`, `task_started_instruction`). The
    child records the task (`Origin.suggestion`), and its Session details and the saved task give the provenance.
- **WP7:** native smokes `s2r` (no hooks, then two restarts) and `s2r-hooks`; the review check and the migration
  rehearsal; the outcome-record probe; README, walkthrough, this report.

### Priority 2 (all built, after priority 1 was verified at `2b042e2`)

- **WP8, agent-initiated turns:** a turn without a user message shows its answer under "Agent · in a turn without a
  message from you". Consecutive turns with nothing to read are one line that expands, each turn keeping its Details.
  No cause is inferred: the listing carries no evidence of one (WP1, question 2).
- **WP9, parent updates:** two facts per update, delivery evidence (published only, included in a prepared prompt,
  observed unchanged, observed with its text changed) and currency (current, superseded). Inclusion is recorded when a
  prompt holding the update's text is copied.
- **WP10, hook changes:** `codex.REPORTER_RELEASES` ties the reporter's content to its version and command, with a test.
  The panel shows the reporter version and the three kinds of change, and explains why the agent asks again after a
  review that was not accepted.

### Found in the final review, and fixed

- **The defect:** the screenshots of the first final gate run (`f46dcf6`) showed task-card descriptions cut off: half
  a line, or a last word missing. Long prompts in the Timeline were also cut just above "Show more".
- **The cause:** the Timeline's column, unchanged since S1, kept its cards at the top through a layout alignment. Such
  a layout is sized to its size hint, so wrapped text that needs more lines at the real width is squeezed. Task cards,
  with several wrapped descriptions, showed it most.
- **The fix** (`ed590ff`): a stretch below the cards keeps them at the top instead. The Read tasks preview, arranged
  the same way, was changed too, although no squeeze could be produced there.
- **Tests:** two unit tests check that no wrapped label on a turn, its task cards or the preview is shorter than its
  text needs. The Timeline test fails on `f46dcf6` and passes on `ed590ff`.
- **Also fixed:** the evidence picture of the consent panel showed the window behind it. The `s2r` smoke now renders
  the panel directly.
- All gates then ran again at `ed590ff` (Section 5.2).

### Deferred

Nothing.

## 5. Results by layer (Section 10)

### 5.1 Priority 1, deterministic correctness (Section 10.1)

**287 unit tests pass at the final code commit `ed590ff`**, run as the `unit` gate. Priority 1 passed with 274 at
`2b042e2`. Priority 2 added 11 (`tests/test_p2_s2r.py`, and two in `tests/test_hooks.py`) and the wrapped-text fix
two (`tests/test_s2r_ui.py`).

| Item of Section 10.1 | Tests |
|---|---|
| Runtime adjustment | Not shipped (Section 3), so nothing to test |
| Guidance and consent | `tests/test_guidance.py` `GuidanceTextTest`, `ConsentTest`: one text and version; no placeholder, internal label, first person or version tag; the S1.5 output contract; never in a drafting job's request; consent tied to the version, a changed version needs consent and adds nothing before it. `tests/test_migration.py` `SchemaFourMigrationTest`: a migrated `discovery-1` consent needs consent again |
| In effect | `test_guidance.EffectAndScheduleTest`, `RecordsTest`; `test_s2r_ui.ObservedTest`: each condition; the signal is authoritative and replaces a provisional observation; the fallback without a signal; it cannot pre-empt a signal for the same turn; recorded once and never reinterpreted (a late signal only adds the hook's delivery); earlier turns get nothing; a child follows its own setting; a mismatch at first observation means not in effect |
| Schedule | `test_guidance.EffectAndScheduleTest.test_every_row_of_the_schedule`, `test_only_actual_delivery_counts`; `test_signals_ui.PolicyFileTest` |
| Prepared prompts | `test_s2r_ui.PreparedPromptTest`: the final part when the rule calls for it and absent otherwise, each reason line, Leave it out, preview equals copy, the receipt holds what was copied, a child's prepared first instruction; `test_guidance`: never in a drafting job, the output contract for the rest |
| Never both | `test_guidance.PolicyThroughTheReporterTest` (the unchanged reporter applying S2R policies, the hold after a copy, for bound and new nodes); `test_s2r_ui.PreparedPromptTest`: a change between showing and copying is shown first and nothing is copied; uncertainty adds nothing; a constructed double delivery is recorded and shown |
| The reporter | `test_guidance.PolicyThroughTheReporterTest.test_the_reporter_is_unchanged` (sha256 of `reporter.py` at the starting commit, version, commands); `tests/test_hooks.py` `ReporterReleaseTest` (WP10) |
| Task sections | `tests/test_tasks.py` `SectionTest`: every valid form of Appendix A.2 and every case of A.3, no partial set, the agent's words, text before and after kept; `test_guidance.RecordsTest.test_cards_follow_the_rule_of_the_recorded_version` |
| No false positives | `test_tasks`: numbered explanations, code blocks, quotes, the words inside a sentence, the guidance text itself |
| Policy at the card layer | `test_guidance.RecordsTest`, `test_s2r_ui.ObservedTest.test_not_in_effect_and_earlier_turns`, `.test_a_signal_on_its_way_is_not_pre_empted` |
| Read tasks | `test_tasks.ReadTest` (A.4 and its layout variations, a task section, several lists, no list, more than seven, long first lines, shortened answers); `test_s2r_ui.ReadTasksTest` (A.4 gives three cards, preview first, Cancel, items left out, a choice among several lists, at most seven, no list, not offered twice, with discovery off, without consent and without signals) |
| Records | `test_s2r_ui.ObservedTest.test_records_survive_a_restart_and_a_re_read_without_duplicates`; `test_guidance.RecordsTest.test_creation_is_idempotent_and_a_turn_has_one_set_of_cards`; `test_signals_ui.CardsTest` (S2 cards unchanged, inherited turns, the state machine); `test_migration.SchemaFourMigrationTest.test_s2_cards_keep_working` |
| Fork task | `test_s2r_ui.TaskCardsTest.test_fork_task_prefills_that_task_and_prepares_the_child_for_it` (saved before the provider call, so pending-operation recovery applies as for S2 card forks, `test_signals_ui.CardsTest`) |
| Save task and Start | `test_s2r_ui.TaskCardsTest.test_save_task_then_start_after_a_restart` |
| Whole-turn actions | `test_s2r_ui.TaskCardsTest.test_cards_show_place_source_and_their_own_actions`; the S1 and S2 Fork and Save tests, unchanged |
| Text shown in full | `test_s2r_ui.TaskCardsTest.test_no_text_on_the_turn_or_its_cards_is_cut_off`, `ReadTasksTest.test_the_preview_shows_every_description_in_full` |
| Neutrality | `tests/test_neutrality.py`, extended to `guidance.py`, `tasks.py`, `tasks_view.py`, the new instructions and the guidance text |
| Migration | `test_migration.SchemaFourMigrationTest` on four state files written at `df46f17` (and `c2f149a`, the same code): backup first, refusal with the file untouched, additions only |
| Regression | every earlier test passes; intentional changes in Section 12 |

### 5.2 Priority 1, native integration (Section 10.2)

Real Codex CLI 0.172.0, App Server, hooks and the lab model, in disposable state, on a private Xvfb display or under
tmux in a namespace without network. **All priority-1 gates passed at `2b042e2`, each on its first run**
(`evidence/s2r/gates-p1/`): unit, launch, model-pin, s1, full, composer, s15, wp6, s2-nav, s2, s2-update, s2r and
s2r-hooks. The review check and two migration rehearsals passed at the same commit.

**The final gates.** They ran twice:

- **At `f46dcf6`** (`evidence/s2r/gates-f46dcf6/`): everything passed, but `s1` only on its second run. In its first
  run the agent's own state database was locked, the App Server it uses could not start, and the kill test's terminal
  stalled (`S1-FIRST-RUN.md`). Reviewing that run's screenshots showed the squeezed text of Section 4.
- **At the final code commit `ed590ff`**, after the fix (`evidence/s2r/gates-final/`): **all 13 gates passed, each on
  its first run.** The review check and both migration rehearsals passed too, with results equal to those at
  `2b042e2` apart from the backup names.

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Goals | Diagnosis as in Section 3; nothing shipped, so no adjusted-runtime checks | `evidence/s2r/wp1/` |
| 2 | Delivery in a prepared prompt, hooks not installed | **Pass.** The session file holds the guidance once, inside the user's message, as its final part; nothing beside it; the turn is recorded in effect (from observation) and delivered (in the prompt); the receipt was observed. The next prepared prompt in that conversation carried nothing ("This conversation already has the task guidance.") | `s2r-events-*.txt` (`s2r-prepared-delivery`, `s2r-prepared-second`) |
| 3 | Delivery through the hook | **Pass.** A typed first prompt got it as a separate message after the unchanged user message; a later prompt got nothing (in effect, nothing to add); the prompt after `/compact` got it again; a node with discovery off got nothing | `s2r-hooks-events-*.txt` (`s2r-hook-delivery`); also the adapted `s2` smoke (`s2-bound-from-signal`, `s2-schedule`, `s2-compaction`) |
| 4 | Never both | **Pass.** With hooks active, the prepared prompt carried nothing and the hook delivered once. With hook availability changing between preparing and sending (removed while the prompt was prepared and copied with the guidance, installed again before it was sent), the guidance was there once, in the prompt, and the hook added nothing | `s2r-hooks-events-*.txt` (`s2r-never-both` ×2) |
| 5 | No new review | **Pass.** A copy of a state whose hooks were trusted at the starting commit's commands: status active, no review screen, the reporter ran, trust records and hook file unchanged. Its consent (for `discovery-1`) no longer counts, so nothing was added | `evidence/s2r/gates-p1/review-*.txt`, `evidence/s2r/gates-final/review-*.txt` |
| 6 | An automatic task section from a real answer | **Pass** within ten attempts in every run: at attempt 4 at `2b042e2` (and at `d12ffae`), 3 at `f46dcf6`, and 2 at `ed590ff` (four cards), with discovery in effect and no hooks (the guidance in a prepared prompt). In the earlier attempts the model wrote the heading but with one-line items without a description, which gives no card (A.3). Also through the hook in the adapted `s2` smoke, which stops at two valid sections: in five attempts at `2b042e2` and `ed590ff`, and nine at `f46dcf6`, with Fork task and Save task from them | `s2r-events-*.txt` (`s2r-section-attempt`, `s2r-real-task-section`), `evidence/s2r/wp7/screens/` |
| 7 | Read tasks on a real answer | **Pass**, at attempt 1 in every run, with the prompt of test 2, discovery off, no hooks: the preview, then one card per task with that task's own title and description | `s2r-events-*.txt` (`s2r-read-attempt`, `s2r-read-tasks`) |
| 8 | Fork task and Save task from real cards | **Pass.** Fork of the second task: child bound, that task's title and description, boundary the source turn, the parent's history unchanged, nothing sent. Save of the third; after a restart, Start prepared the child for that task at the saved boundary; a further restart and repeated reconciliation created nothing | `s2r-events-*.txt` (`s2r-real-task-actions`, `s2r-restart` ×2) |
| 9 | Manual actions without discovery | **Pass.** No hooks, discovery off: whole-turn Fork and Save for later, and Read tasks | `s2r-events-*.txt` (`s2r-manual-actions`) |
| 10 | Existing gates | **Pass** (all of them, listed above); intentional changes in Section 12 | `evidence/s2r/gates-p1/`, `evidence/s2r/gates-f46dcf6/`, `evidence/s2r/gates-final/` |

### 5.3 Intelligence quality (Section 10.3)

See Section 10.

### 5.4 Human workflow validation (Section 10.4)

The walkthrough is `reports/s2r-walkthrough.md`. No human has performed it, and this report makes no usability claim.

### 5.5 Priority 2 (Section 10.5)

Each item is accepted separately.

| Item | Deterministic tests | Native check | Result |
|---|---|---|---|
| **Agent-initiated turns (WP8)** | `tests/test_p2_s2r.py` `AgentInitiatedTurnsTest`: the answer under a neutral caption, no cause, grouping and expanding, every record in the model and reachable in Details, selection opens a group, conversation turns keep their actions | `tests/s2r/agent_turns_probe.py` on the real conversation the diagnosis left (eight turns the provider started by itself), read through ContextTree's own reconciliation: seven answers shown under the caption, the empty interrupted turn grouped; no "Other activity" | **Accepted** (`evidence/s2r/p2/`, probe run on `14983d3`; since then only the Timeline's column layout changed, in `ed590ff`, and the unit tests pass there) |
| **Parent updates (WP9)** | `test_p2_s2r.UpdateDeliveryTest`: each delivery fact with each currency, never "sent" from inclusion or from Mark sent, a changed text never stated as delivered, persistence across a restart | `s2-update` smoke: "included" after Copy, "observed" once the sent message was in history, "superseded" after a replacement, the same after a restart | **Accepted** (the `s2-update` smoke with these checks passed at `f46dcf6` and `ed590ff`; `evidence/s2r/gates-final/s2-update-events-*.txt`) |
| **Hook changes and wording (WP10)** | `tests/test_hooks.py` `ReporterReleaseTest`; `test_p2_s2r.PanelWordingTest` | Not needed: no runtime interaction | **Accepted** |

## 6. The delivery boundary: how "never both" is ensured

- **Where the decision is taken:**
  - for a prepared prompt, in `Workspace.guidance_choice` at the moment of Copy (Prompt tab and ready strip), from the
    state at that moment;
  - for a typed prompt, in the policy each terminal's reporter applies (`discovery.policy`), which ContextTree rewrites
    whenever the state changes.
- **The rules:**
  1. A prepared prompt carries the guidance only when task discovery is in effect, the conversation needs it, and the
     hook is not going to add it: signals not active, and their state not being checked. While the hooks' state is
     uncertain, nothing is added.
  2. The preview shows exactly what Copy puts on the clipboard. If the decision at Copy differs from what was shown, the
     preview is refreshed and nothing is copied.
  3. After a copy that carries the guidance, the node's policy says "add nothing" (`next` "none", or an empty text for
     a node whose conversation does not exist yet). This lasts until the next prompt submitted in that node's terminal,
     known from its signal, or, without signals, from the next own turn observed.
  4. The schedule counts actual delivery only: the reporter's record, or the text verbatim in the persisted prompt.
  5. A mismatch, missing consent, or consent for another text adds nothing anywhere.
  6. A double delivery that still happens is recorded (both kinds of evidence on the turn) and Turn Details say so.
- **Cases not covered:**
  - A copied prompt carrying the guidance, pasted into another node's terminal while that node's hook would add it:
    the hold is per node, so that conversation gets it twice (recorded and shown).
  - An older copy carrying the guidance, pasted after the hold already ended (another prompt was sent first), while
    the hooks are active and the conversation still needs it: twice (recorded and shown).
  - A prompt copied without the guidance because the hook would add it, then sent after the hooks stopped working: a
    missed delivery, recovered at the next eligible prompt (prepared prompts carry it again; typed prompts wait for
    active signals).
  - Two prompts submitted within about 0.6 s of each other after a copy: both get nothing from the hook, a missed
    delivery recovered later.
  - A guidance text edited by hand inside a prompt is not delivery evidence; the conversation may get the guidance once
    more.
  - The fork-based drafting path, which is kept but unused, would inherit a conversation in which the guidance was
    delivered. Drafting jobs by default never see it.

## 7. The reporter and the hook commands

**Byte-identical to the starting commit.** `contexttree/reporter.py` has sha256 `e1222a82…` at `df46f17` and at the final
commit; the three hook commands are unchanged. The new schedule is policy data only: in effect but nothing to add is
expressed by a `next` entry of "none" (or an empty text), which the reporter records as `no_text`. No new review by the
provider was needed, shown natively by check 5.

## 8. The guidance text and its version

Version `guidance-1`. **Unchanged from Appendix A.1:** I found no defect that would affect any model.

```text
Keep your response natural and directly focused on the request.

If the task is clear and manageable, answer or proceed normally.

If it is broad, or has parts that would benefit from separate work, propose a manageable plan before implementing the whole task. Under a heading that reads exactly "Proposed tasks:", give a short numbered list. Give each task a concise title and a brief description, and mention important dependencies when useful. Then recommend where to start, and ask how to proceed.

If a plan has already been agreed, or you are clearly asked to proceed, continue without unnecessary confirmation.

Use the same format for genuinely useful independent follow-up work. Do not invent requirements, and do not turn routine steps into separate tasks.
```

## 9. Rules chosen where the handoff left them open

- **Task section grammar** (`contexttree/tasks.py`):
  - **The heading:** a line reading "Proposed tasks", in any case, with an optional colon, as a Markdown heading or in
    bold; indented at most three spaces; outside fenced code and quotes.
  - **The list:** only blank lines may come between the heading and a top-level list, numbered (`1.` or `1)`) or
    bulleted. Its items continue on indented lines; an unindented line that is not an item ends the list; nested-list
    markers on continuation lines are dropped.
  - **Title and description:** the title is a bold span at the item's start; otherwise the part before the first of ": ",
    " — ", " – ", " -- ", " - "; otherwise the first line, with the description on the following lines. Parentheses are
    not separators. Emphasis markers and one trailing period or colon of the title are removed; nothing else is changed.
- **Length limits:** 1 to 7 items; a title of 1–100 characters (the node-title limit); a description of 1–1,500
  characters; no control characters.
- **Templates:** an item is an unfilled template if it has text in angle brackets outside a code span, is a bare field
  label ("Title", "Description", …), or has six consecutive words of the guidance text.
- **A first line too long for a title** (Read tasks): the title keeps its leading words up to 100 characters, cut at a
  word boundary, and the description becomes the whole item, so no text is lost.
- **Read tasks after dismissal:** a turn has at most one set of task cards. Once a turn has any task record, in any
  state including all dismissed, Read tasks is not offered again for it.
- **Shortened answers:** an automatic section in a shortened answer gives no card. Read tasks does not offer an item
  that reaches the end of the stored copy, and the preview says why.
- **Several lists:** none is preselected; the person chooses. **More than seven items:** the first seven are ticked and
  Create is disabled above seven.
- **The fallback's grace period:** 15 s after the turn began. That covers the hooks' 3 s limit, the 0.6 s inbox
  interval, and a margin.

## 10. Outcome record (Section 10.3)

**Intelligence quality validation deferred — capable model unavailable.**

Full record: `evidence/s2r/wp7/OUTCOMES.md`, with the method and my reading of each of the 30 answers. Next to it,
`outcomes-table.md` has the counts per cell and `outcomes.json` every answer in full.

- **How:** `tests/s2r/outcome_probe.py` collected the record and `tests/s2r/outcome_summary.py` summarized it. Five
  arms, six prompts (two simple questions, two small implementation requests, two broad objectives, one of them the
  prompt of test 1), one fresh conversation per cell, on the lab model, no tuning.
- **Builds:** A, B, D and E ran on `2b042e2`; the later code (priority 2 and the layout fix) changes nothing that
  reaches the model. C ran on `df46f17`.

| Arm | "Proposed tasks" written | Valid task section | Turns started by themselves | Tool calls (refused / unparsed) | Latency, median s |
|---|---|---|---|---|---|
| A: the prompt alone, no hooks | 0 of 6 | 0 | 0 | 0 (0 / 0) | 7.6 |
| B: hooks active, discovery off | 0 of 6 | 0 | 0 | 0 (0 / 0) | 10.6 |
| C: `discovery-1` through the hook, at `df46f17` | 0 of 6 | 0, and no S2 block | 0 | 0 (0 / 0) | 10.8 |
| D: the guidance as the final part of the prompt | 6 of 6 | 4 | 0 | 0 (0 / 0) | 13.8 |
| E: the guidance through the hook | 6 of 6 | 2 | 0 | 0 (0 / 0) | 14.5 |

- **The counts asked for after the goals were handled (Section 3):**
  - no turn started by itself in 30 cells;
  - the model made no tool call, so none was refused or left unparsed, and it created no goal;
  - I attribute the difference from S2's 89 rejected calls in 93 neither to the output budget nor to goals.
- **The large difference between the arms is the presence of the guidance, not how it is delivered.** With the
  guidance this model planned in 12 of 12 answers:
  - it planned for all four simple questions and all four small requests, and in six of those eight the plan replaced
    the answer or the work;
  - five of the six valid sections came from requests that needed no plan;
  - for broad objectives it always divided the work (4 of 4), where arms A and B refused three of four.
    The divisions mostly restate the request, and none recommends where to start.
- **The S2 instruction (C)** displaced three of six answers, and no answer held an S2 block.
- **No implementation defect was found:**
  - every prompt reached the agent as intended, after the rerun below;
  - the guidance arrived where the arm put it;
  - the reporter added exactly what the policy said;
  - the parser followed Appendices A.2 and A.3.
- **A harness defect, fixed:** in the first run of arm A the probe typed too early, and the terminal dropped a final "?"
  in two cells. The probe was fixed (`f46dcf6`) and only those two cells ran again; the earlier answers are kept.
- **On this model,** the guidance is read as a request to plan. That says nothing about a capable model, and the
  wording was not changed for this one.

## 11. Fixture keystrokes on provider screens

All were sent by test harnesses, never by ContextTree's product code, to terminals the tests started, in disposable
state with its own provider home and synthetic data, offline.

| Screen | Where | Choice | Conditions shown to hold |
|---|---|---|---|
| The agent's hook review ("Hooks need review") | `s2r-hooks` (trust, once in each run); adapted `s2` (decline once, trust once, in each run); outcome arms B, C and E (trust, once each, in the arm's first terminal) | "Trust all and continue" (Down, Enter); "Continue without trusting" (Down, Down, Enter) | Before each decision the agent's complete hook listing (every source) showed exactly ContextTree's three hooks, by count, command and source file, untrusted. The decision was made on the agent's own screen. No personal profile was involved. Any other screen stops the test. After the hooks were removed and installed again in `s2r-hooks`, no review appeared (the trust records had stayed) |
| "Where should the new conversation run?" after `/new` | `s2-nav` (unchanged from S2) | As in S2 | As in S2 |
| TUI commands | `/compact` (`s2`, `s2r-hooks`); `/goal <objective>` (WP1 diagnosis only, once) | — | Allowed items 4 and 8 |
| Prompts typed or pasted | Every smoke and probe | — | Synthetic text in the tests' own terminals |

No approval, permission or other security request was answered. The goal probe and the outcome probe ran with the
product's tool configuration (shell tool on) and met no approval screen; the smokes ran with the shell tool off.

## 12. Intentional changes to existing tests and smokes, and migration

**Changes to tests that existed at `df46f17`:**

- `tests/test_migration.py`:
  - schema numbers: a state now migrates to 5, the unknown future schema is 6, and the refusal names schema 5;
  - the schema-3 test also expects the S2R additions; because S2R adds fields inside nested records (origins, receipts,
    applied states, updates), "earlier content unchanged" is checked recursively;
  - new `SchemaFourMigrationTest`.
- `tests/test_discovery.py`:
  - the S2 schedule test (full text, then a reminder) is removed: superseded, with the new rows in `test_guidance.py`;
  - the S2 instruction-text test becomes a check of the S2 version's name: that text is superseded, and its turns keep
    their rule;
  - consent is given with `give_consent` (consent is for a version);
  - S2-format records use `discovery.BLOCK_VERSION`, and the condition "consent_changed" is added.
- `tests/test_signals_ui.py`: S2-format records use `BLOCK_VERSION`; the policy-file test follows the S2R schedule
  (`next` "none" after delivery, and still "none" when switched on again in a conversation that has the text).
- `tests/test_neutrality.py`: stricter, now also covering `guidance.py`, `tasks.py`, `tasks_view.py`, the task
  instructions and the guidance text.
- `tests/smoke_s2.py`:
  - the guidance text instead of `discovery-1`;
  - no reminder: a later prompt is in effect with nothing added;
  - switched on again adds nothing in a conversation that has the text;
  - real task sections instead of S2 blocks, shown in full;
  - a card's save has origin "task";
  - the `s2-update` phase also checks the WP9 facts. The event name `s2-block-attempt` was kept for the task-section
    attempts.
- `tests/run-smoke.sh`, `tests/smoke.py`, `contexttree/__main__.py`: the new modes `s2r` and `s2r-hooks`, and
  `--smoke-s2r-review`.

No assertion was removed to make a test pass.

**Migration (schema 4 to 5):**

- **Backup first:** loading a schema-4 `project.json` first writes `project.json.schema4-backup-<UTC time>` (mode 0600)
  beside it.
- **Additions only:**
  - project: `consent_version` (`"discovery-1"` where S2 consent was given, which no longer counts) and
    `guidance_since`;
  - nodes: `guidance_copied` and `guidance_left_out`; origins: `suggestion`;
  - receipts: `copied`, `guidance` and `updates`;
  - applied states: `in_effect` (equal to S2's `applied`), `source`, `hook_delivered`, `prompt_delivered` and
    `provisional`;
  - updates: `included_in`.
- **On failure:** ContextTree refuses to start and leaves the file untouched (unit tests).
- **Rehearsal with the real launcher** (`tests/s2r/migration-check.sh`, `bash run.sh` through
  `tests/s1/launch-check.sh`): copies of two states written at `df46f17`, the `s1` one (12 nodes, 6 saved tasks, 7
  operations) and the `s2` one (consent, 21 applied states).
  - Each backup was byte-identical, mode 0600.
  - Schema 4 became 5 with additions only; the S2 consent became `"discovery-1"`.
  - One line of the provider configuration changed: the local server's port.
  - The window appeared (`evidence/s2r/wp7/migration-check-*.json`, `migration-config.diff`).

## 13. Known limits, unresolved failures, and checks only a human can perform

**The lab model** (Section 10):

- With the guidance it plans even for simple questions and small requests, often instead of answering. Five of the six
  valid sections in the outcome record came from requests that needed no plan, so automatic cards would mostly appear
  where none were wanted.
- It often writes the agreed heading with one-line items that have no description. By Section 3.6 that gives no
  automatic card; Read tasks still works on such answers.
- It sometimes copies a sentence of the guidance into its answer, and sometimes mentions the goal tools it is offered.

**Goals:**

- If a conversation holds an active goal, the provider continues on its own and this model restates goal bookkeeping
  (Section 3).
- ContextTree now shows those answers, but cannot label them as goal continuations, because the provider's turn
  listing does not say.
- Nothing prevents the model from creating a goal by itself; it did not in fifteen tries.

**Product behaviour:**

- **Without signals,** a turn's state is the node's state when ContextTree first observes the turn, within one
  reconciliation interval (about 3.5 s) of its start. A setting changed in that window applies to that turn.
- **The "never both" boundary** has the uncovered cases of Section 6.
- **The compaction window** is unchanged from S2: a prompt sent within about 3.5 s after a compaction ends gets
  nothing, and the next one gets the guidance.
- **`/new` into a new Git worktree** is unsupported, as in S2.

**Tests and runs:**

- The lab model decides whether checks 6 and 7 find a usable answer; the attempts are reported.
- **Displays:** the smokes ran on a private Xvfb display. Behaviour on the user's own display is for the walkthrough.

**Checks only a human can perform:**

- the walkthrough;
- installing and trusting the hooks in the user's own state;
- any judgment of usefulness or benefit, of which this report makes none.

**Unresolved failures:** none at the final code commit. One was recorded on the way: the `s1` gate failed once at
`f46dcf6`, because the agent's own state database was locked (`evidence/s2r/gates-f46dcf6/S1-FIRST-RUN.md`). It
passed when repeated, and on its first run at `ed590ff`. That lock race is inside the agent and is not resolved here.

## 14. Deviations from the handoff

1. **Reasoning effort:** max instead of xhigh (Section 1).
2. **Order of work in priority 1:** the WP2–WP6 code was written while the baseline gates held the single inference
   slot, before the WP1 diagnosis ran. No model-using work overlapped, and nothing in that code depended on the
   diagnosis. It was committed after WP1 (`c4911e1` after `6ae5b80`). Priority-2 code was written only after priority 1
   passed its gates.
3. **An extra diagnosis conversation:** one conversation with a goal set by the test (`/goal`), as the handoff allows
   for the diagnosis, to answer questions 2–4. It does not count toward the verdict.
4. **Appendix B wording refined:** the sentence after a review that was not accepted avoids the provider's status word
   "declined", which the neutrality test forbids in user-facing text.
5. **Commit grouping:** WP2–WP6 share one commit and WP8–WP10 share one code commit, because the workspace changes meet
   in the same files. Each item is still accepted on its own.
6. **The S2 status "superseded after it was sent" is no longer shown:** under Section 3.10, a person's "Mark sent" is not
   observation. The stored S2 field stays, and the Timeline shows the two facts instead.
7. **The outcome record's namespace:** arms C to E ran with an additional read-only `/etc/fonts` mount, added for the
   WP8 probe while the record was running. A terminal program does not use it.
8. **Two outcome cells ran twice:** A1 and A2, because of a harness defect (Section 10). The summary refuses to
   replace a cell whose prompt arrived as intended, and the earlier answers are kept.
9. **The final gates ran twice.** They passed at `f46dcf6`, with `s1` on its second run. Reviewing their screenshots
   then showed the squeezed text of Section 4, fixed in `ed590ff`, a change to S1's Timeline layout, so every gate,
   the review check and both migration rehearsals ran again there.

## 15. Product decisions needed from the user

1. **Task sections without descriptions.** The lab model often writes "Proposed tasks:" with one-line items. Section 3.6
   and Appendix A.3 make that "no card". Keep that rule, or accept title-only items in an automatic section, as Read
   tasks already does?
2. **Goals in the lab runtime.** The diagnosis did not confirm that the model creates goals, so nothing changed. Yet an
   active goal makes the provider loop with bookkeeping answers on this model, and the conversation of test 1 may hold
   one. Revisit switching goals off for this runtime, under a different rule?
3. **Labelling goal continuations.** The provider's session file marks them; its turn listing does not. Should the
   integration read that marker, a new read path, or stay with the neutral caption?
4. **The hold after a copy is per node.** Pasting a copied prompt into another node's terminal can deliver the
   guidance twice there (recorded and shown). Accept, or make the hold global?
5. **Read tasks after all cards were dismissed.** Not offered again. Keep, or allow reading again?

## 16. Launch and walkthrough

- **Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.
  - **Verified** from the working copy at the final code (`ed590ff`), with a disposable state:
    `CT_LAUNCH_STATE=.smoke-launch-s2r bash tests/s1/launch-check.sh` ran `bash run.sh`.
  - The window "ContextTree | Native Codex workspace" appeared with "Local runtime ready."
    (`evidence/s2r/wp7/screens/launch-final-working-copy.png`).
- **What the user's first launch does to their state:**
  - it migrates `.lab-state/project.json` once, after writing the backup (Section 12);
  - the S2 consent no longer counts, so task discovery adds nothing anywhere until the new text is allowed in
    **Signals and discovery**;
  - no hook is installed and no goal is touched, and no runtime adjustment shipped. If the conversation of test 1 holds
    an active goal, the agent will continue it when its terminal is open, as before; the agent's own `/goal pause` or
    `/goal clear` is the user's to use.
- **Walkthrough:** `reports/s2r-walkthrough.md`, about fifteen minutes, in the eleven steps of Section 11.
