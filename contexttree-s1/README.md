# ContextTree - native workspace prototype

ContextTree is a Linux desktop workspace for organizing real Codex sessions. Select a node, type in the embedded Codex terminal, then use observed completed turns to prepare checkpoints, capture artifacts, or publish a reviewed handoff. This prototype does not implement a chat renderer or send keystrokes to Codex.

## Run Codex with a hosted OpenAI model

CW-F1 is implemented and pending user acceptance. New nodes initialize Objective from the trimmed supplied text, or
from Title when it is blank. Title, Objective and Intent can then be edited independently.
The persisted node field is now `objective`. On first opening schema 1–6 state, the existing migration mechanism
writes a mode-0600 backup before updating to schema 7. Old Objective values, including empty text and whitespace,
are preserved exactly. See [CW-F1 implementation and acceptance](reports/cw-f1-report.md).

ContextTree can start the native Codex terminal and App Server with the built-in OpenAI provider. Codex handles model selection, sign-in, tool approvals and streaming. The hosted launcher uses a dedicated profile. The offline Qwen launcher remains the default.

On this Windows workspace, open Ubuntu with `wsl -d Ubuntu-24.04`, then run these commands in the Linux shell:

```bash
cd /mnt/c/context-tree/contexttree-s1
export CT_RUNTIME_MODE=hosted
bash run.sh --check-cli
bash run.sh --login
bash run.sh
```

`--login` prints a device sign-in URL and code. Complete that flow in your browser, then run the last command. If using an OpenAI API key, use `printenv OPENAI_API_KEY | bash run.sh --login --with-api-key` in place of device sign-in. `bash run.sh --login-status` reports the signed-in state. Close the GUI before managing the login because the launcher holds a lock on its state directory.

Create a **New root**. Leaving **Objective** blank copies the node title into it, so **Build prompt** can use the title for the first request. Select **Open / resume** to enter a message in Codex. Use its `/model` command to switch models. To set a starting model for new terminals, pass a model ID available to your account:

```bash
CT_HOSTED_MODEL="<model-id>" bash run.sh
```

**Open / resume** opens a bound node by its exact thread ID. The starting model override only applies to new terminals. Codex chooses the model on resume and for private drafting jobs. The ContextTree header shows the new-terminal default. The embedded terminal shows its active model.

### Runtime and state

- The hosted GUI requires Linux, PyQt5, xterm, X11 and bubblewrap. Ubuntu WSL2 with WSLg is supported. On Ubuntu, install the GUI dependencies with `sudo apt-get install python3-pyqt5 xterm bubblewrap xauth ca-certificates git`. Xvfb is needed for the GUI smoke test. The hosted path runs without llama.cpp or a GGUF model.
- Use a native Linux Codex CLI with the supported App Server protocol. The tested baseline is `0.172.0`. The launcher checks support for exact-turn forks, history and drafting before opening the GUI. It looks for the lab binary, the Linux bundle installed under `~/.local/share/contexttree/codex-0.172.0`, and Codex on the Linux PATH. To select another installation, export `CT_CODEX_BIN` as the path to its **Linux executable**. Set `CT_CODEX_RESOURCES` if the bundle's `codex-resources` directory is in a custom location.
- Hosted projects, conversations, login and hook trust are stored in a separate `.hosted-state/`. With the repo on a Windows drive under WSL, the default is `${XDG_STATE_HOME:-$HOME/.local/state}/contexttree/.hosted-state/`. On a native Linux filesystem it is under the project. To choose a separate location, set `CT_HOSTED_STATE_PARENT` to an absolute Linux directory for **both** login and launch. The interactive CLI, history reader and ephemeral drafts share this managed login. Existing Qwen nodes continue to open with `CT_RUNTIME_MODE=offline bash run.sh` from their original lab.
- Hosted nodes use the prototype's managed Git worktree at `.hosted-state/workspace/`, mounted as `/work` inside Codex. Each node gets its own session directory within that worktree.
- **Build prompt** and **Suggest fields** each submit an explicitly requested hosted job with the selected inputs. A checkpoint draft can send inherited conversation history through the selected turn. Enable hosted checkpoints and account usage in **Activity** to use them. The provider controls generation limits and charges or quota according to your sign-in method. The existing tools-disabled restriction applies to drafting.

### Verify a hosted installation

```bash
python3 -B -m unittest discover -s tests
bash tests/run-smoke.sh hosted
```

The hosted smoke test uses a fresh signed-out state on Xvfb. It opens the embedded xterm and checks the effective provider, model and restrictions of a real ephemeral App Server thread. It sends no inference turn.

After sign-in and with the GUI closed, `CT_RUNTIME_MODE=hosted bash run.sh --check-model` makes **one hosted inference turn using your account**, checks the answer, and prints the resolved provider, model and available token usage. It works without a display and runs in a new ephemeral conversation. Set `CT_HOSTED_MODEL` to check a particular model.

To check the interactive workflow, submit distinct messages in two nodes, switch model in one, restart the application and reopen that node. Check its model and the two histories. Fork from an earlier completed turn and verify the child includes history only through that turn. Run Build or Suggest and check that the source conversation's turn count stays the same.

## Offline CW build

CW corrects the core workflow of the S2R build below, in two stages. Nothing is created, started, sent, or carried out on its own.

**Tasks in an answer:**

- **A task may have only a title.** In a "Proposed tasks" section an item needs a title; a description is optional and never invented. Fork task and Save task then carry an empty description.
- **Repeated sections count once.** The same section written twice in one answer (case and spacing aside) gives one set of cards, and identical items in one section give one card. Sections that differ are never merged: they give no automatic card, the turn says why, and **Read tasks** offers each list for you to choose.
- **Read tasks again** is offered when every task card of an answer was dismissed and none was used; reading again replaces them.

**Prompts:** fields of parent nodes are no longer added to a node's prompts, nor to its Build prompt and Suggest fields requests. They stay on their own nodes, and the Prompt tab says so where it applies. A child's prepared first instruction holds its own task and nothing of its parent's fields.

**The Prompt tab is one optional builder**, top to bottom:

1. **Objective:** what the node is for, its title and objective text (the former Description), edited deliberately. Build prompt and Suggest fields use it as context. It is never added to a prompt by itself, with one exception: while the intent is empty and the conversation has no turn of its own, the objective text is the request.
2. **Intent:** what you want with the next prompt.
3. **Fields** of this prompt, one list: only these are used. A field left empty is an open point. **Suggest fields** proposes fields with a value filled in, marked "from your input" or "proposed: not confirmed until you add it"; edit, add, or dismiss them. A second run replaces the pending suggestions; a failed run leaves them. **Project defaults** (reusable text, not security policy: they do not set the agent's permissions, sandbox, or approvals) and the node's **earlier fields** (its former "Node overrides") are listed and added only by your choice.
4. **Knowledge to include**, only when there is some: an update from a child not yet seen in this conversation, reviewed findings for a node without inherited history, or what is already selected.
5. **Build prompt** (the local model writes the prompt from these inputs only; the fields with a value and the knowledge then follow its text word for word, as in Assemble) and **Assemble without AI** (the intent, the fields with a value, the knowledge; always the same text for the same inputs).
6. The editable **preview**, with the task guidance part of S2R where it applies.
7. **Copy** makes a snapshot: what the prompt was made from and the exact text copied. It reads "Prepared, not seen in the conversation yet" until that exact text appears in a message you send in this node's conversation after the Copy, then "Seen in the conversation, turn N". The draft is then cleared, unless you changed it since the Copy.

**The lab runtime is unchanged.** A switch-off of the agent's skills block and goals was tested and not shipped: it removed about a fifth of each request but did not make this model's answers clearly better. The report has the figures.

**Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.

**Your first launch of this build migrates your state, once:**

1. `.lab-state/project.json` is copied beside itself as `project.json.schema5-backup-<UTC time>` (mode 0600).
2. It is then migrated to schema 6, with additions only: an empty intent on each node, and the snapshot fields on each receipt. Nothing is removed. Your Description becomes the objective text, "This prompt" fields become the draft's fields, "Node overrides" become earlier fields, and project fields become project defaults; pending suggestions and selections stay.
3. After migration nothing that was stored is added to a prompt by itself. Earlier prepared prompts are kept and shown, but must be assembled or built again before Copy.
4. If migration fails, ContextTree refuses to start, says why, and leaves the file untouched. To go back to the S2R build's state, close ContextTree and copy the backup over `project.json`.

**About the lab model:** Qwen3-0.6B still answers broad requests poorly inside the agent's context, and with the task guidance it plans even for simple questions. **Intelligence quality validation deferred — capable model unavailable.**

**Further reading:** the walkthrough is [reports/cw-walkthrough.md](reports/cw-walkthrough.md), and the verified results are in [reports/cw-report.md](reports/cw-report.md).

## S2R build

S2R refines the S2 build below so that a broad objective can turn into a few named tasks that you fork, save, or ignore. Nothing is created, started, or carried out on its own. Its changes:

- **Task guidance replaces the discovery instruction.** It is one short text with a version. It asks the agent to answer normally when a request is clear and manageable. When a request is broad, it asks for a few tasks under the heading "Proposed tasks:", then a recommendation of where to start and a question about how to proceed.
  - You allow it in **Signals and discovery**, which shows the exact text. Consent is for that version: if the text ever changes, nothing is added until you allow the new one. The S2 consent does not carry over. You do not need the hooks for this.
  - After consent, new nodes start with task discovery on; earlier nodes keep their setting. **Task discovery in this node** switches it, and the line next to it says what happens in that node.
- **It is sent once per conversation, and again after a compaction**, never with every prompt. It reaches the agent in one of two ways, never both:
  - **As the final part of a prompt you prepare** in the Prompt tab. You see it under the preview, exactly as it will be copied, and **Leave it out** removes it from that prompt. One line says why it is or is not included.
  - **Through the hook**, for prompts you type in the terminal, once signals are active. Without active signals a typed prompt gets nothing, and the node's control says so.
  - Whether a prepared prompt carries it is decided when you click Copy, from the state at that moment. If that differs from what the preview showed, Copy shows the change first and copies nothing. After you copy a prompt that carries it, the hook adds nothing to the next prompt in that node's terminal.
  - Only actual delivery counts: the hook added it, or it appears word for word in a prompt the agent's history shows. A prepared prompt that was never sent does not count.
- **Tasks the agent proposes become task cards.** A list under the heading "Proposed tasks", with a title and a description for each item, becomes one card per task under that turn. This happens only where task discovery was in effect for the turn, and only for a complete section: a section that breaks a rule gives no card at all, and Turn Details say why. The answer is shown in full.
- **Read tasks from this answer.** On any finished turn of a node's own conversation that has an answer and no task cards yet, this action reads the answer's task section, or otherwise its lists, without a model. A preview comes first: you choose the list, leave out items, and confirm. It works with the hooks absent, task discovery off, and no consent.
- **Task cards** say "Task 2 of 3 · proposed by the agent" or "· read from this answer by you", and offer **Fork task** and **Save task**; **Dismiss** is in the ⋯ menu. The turn's own **Fork** and **Save for later** stay unchanged under "This turn:", for the whole conversation.
  - **Fork task** forks at that turn. The form holds the task's own title and description, and the child gets a prepared first instruction for that task. Nothing is sent.
  - **Save task** saves it for later without a fork; **Start**, also after a restart, forks at the same turn and prepares the child the same way.
  - The child's **Session details** and the saved task say where the task came from, for example "task 2 of 3 proposed in turn 4 of “Rental car site”".
- **Turn Details** say, for each prompt, whether task discovery was in effect and whether and how the guidance was delivered (by the hook, in your prompt, or both, which should not happen), what became of the answer's task section, and whether you read tasks from it.
- **The agent's goals were examined, and nothing changed.** With an active goal, the agent continues on its own, turn after turn, and on this small model each answer restates the goal's status. A goal can come from `/goal` in its terminal, or from the agent itself, though the lab model never created one in fifteen broad requests. ContextTree never sets, clears, or changes a goal. Details are in the S2R report.
- **Turns the agent started without your message** (priority 2) show the agent's answer under the caption "Agent · in a turn without a message from you". They no longer read only "Other activity". ContextTree does not say why such a turn started, because the agent's turn listing does not say. Consecutive turns with nothing to read (no message, no answer, no command) become one line, "3 more provider activities", that expands; each keeps its **Details**.
- **Updates from child nodes** (priority 2) show two facts. The first is what is known about delivery: *Published only*; *Included in a prepared prompt* (not evidence that anything was sent); *Observed unchanged* (its text is word for word in a message of the parent's conversation); or *Observed, text changed* (a prompt prepared with it was seen as sent, but with different words). The second is whether it is *Current* or *Superseded*. Marking a prompt sent yourself does not count as observed.
- **Changes to the hooks** (priority 2). **Signals and discovery** shows the reporter's version and explains three kinds of change:
  - if an update changes what the hooks can do, their command changes too, and the agent asks you to review them again before anything new runs;
  - if the task guidance text changes, ContextTree asks for your consent again, without a review;
  - anything else asks nothing.

  While the hooks wait for your review, the panel also says that the agent keeps no record of a review you did not accept, so it asks again at each start, and that **Remove** stops the question.

**Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.

**Your first launch of this build migrates your state, once:**

1. `.lab-state/project.json` is copied beside itself as `project.json.schema4-backup-<UTC time>` (mode 0600).
2. It is then migrated to schema 5, with additions only. Your S2 consent is kept as consent for the S2 instruction, which is no longer used. Task discovery is therefore not in effect anywhere until you allow the new text in **Signals and discovery**. Each node keeps its setting; existing suggestion cards, saved tasks, receipts, and conversations stay as they were.
3. If migration fails, ContextTree refuses to start, says why, and leaves the file untouched. To go back to the S2 build's state, close ContextTree and copy the backup over `project.json`.
4. Nothing about your conversations changes. If the conversation of your first test keeps continuing by itself, it may hold an active goal. ContextTree does not touch goals; the agent's own `/goal` command (for example `/goal pause` or `/goal clear`, typed in that terminal) is yours to use.

**About the lab model:** with the task guidance, Qwen3-0.6B plans even for simple questions, often instead of answering, and its task items often lack a description, which gives no card. **Read tasks from this answer** does not depend on it. The figures are in the report. **Intelligence quality validation deferred — capable model unavailable.**

**Further reading:** the walkthrough is [reports/s2r-walkthrough.md](reports/s2r-walkthrough.md), and the verified results are in [reports/s2r-report.md](reports/s2r-report.md).

## S2 build

S2 builds on the S1.5 build below. Its changes:

- **Signals from the agent, optional.** **Signals and discovery** (left column) installs three hooks in ContextTree's own Codex profile. They report when a conversation starts, when you send a prompt, and when a turn ends.
  - The agent asks you to review them in a terminal ("Hooks need review"), a few seconds after its prompt appears. Decide there; ContextTree never answers that screen. Until you trust them, nothing runs and ContextTree works as before.
  - The button shows the status: not installed, waiting for your review, active, review needed again, or switched off in the agent.
  - With signals active, a new node binds to its conversation at its first prompt, and the Timeline follows each turn when it is sent and when it ends.
  - Signals hold identifiers, times, the folder, and what discovery added. They never hold your prompts or the agent's answers. The agent's saved history remains the source of truth, and without signals the timer reads it as before.
- **Exact identity.** A terminal can show another conversation, after `/new` or `/resume` inside it. When the agent's history confirms it, ContextTree says so and changes nothing.
  - You choose: **Adopt it as a new node** (optionally keeping the terminal), **Go to** the node it belongs to, or **Reopen this node's conversation here** by exact ID.
  - Until you choose, copying the prepared instruction, recording delivery, and adding the discovery instruction are paused in that terminal.
- **Task discovery, optional and per node.** With your consent (in the same panel), ContextTree adds a short instruction next to your prompt, not inside it, in nodes where discovery is on.
  - The full text goes with the first prompt, after you switch discovery on again, and after a compaction. A one-line reminder goes with the other prompts.
  - After consent, new nodes start with discovery on; earlier nodes stay off. **Task discovery in this node** switches it.
  - If the agent ends its answer with a `[suggested-tasks]` block, each item becomes a card under the turn, with **Fork** and **Save for later** prefilled. Cards are only proposals: nothing is forked, saved, or started unless you choose it.
  - Cards come only from a complete block at the very end of a completed answer, and only for turns where discovery applied. The block is hidden from the answer only when it was read; **Show the original answer** shows it. Turn Details say what was added and what was read.
- **The agent's configuration is merged.** ContextTree keeps its own entries current in `provider/codex/config.toml` and leaves everything else as it is, including the trust records the agent writes. If the file cannot be edited safely, ContextTree refuses to start, says why, and changes nothing.
- **Native answers can be longer.** The model server's output limit for the agent's own answers is 2,048 tokens (it was 144). Drafting jobs keep their budget.
- **Update parent.** In a child, **Update parent…** publishes a short update you write, at any time, without completing the child. No model is involved. The update can refer to the child's turns, checkpoints, or artifacts, and can replace an earlier one.
  - It appears in the parent's Timeline, grouped by child, and starts nothing in the parent's conversation.
  - **Use in next prompt** adds it to the parent's selected context as background; you send it yourself.
  - A replacement keeps the earlier update and says whether it was superseded after it was sent. Updates are never accepted knowledge.
- **Smaller changes:**
  - **Suggest fields** may propose nothing: zero to five suggestions.
  - A Build prompt or Suggest fields job that was running when ContextTree closed is reported once in the Prompt tab after the restart. It is not run again.
  - The suggestions area explains examples once.

**Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.

**Your first launch of this build migrates your state, once:**

1. `.lab-state/project.json` is copied beside itself as `project.json.schema3-backup-<UTC time>` (mode 0600).
2. It is then migrated to schema 4, with additions only. Discovery is not allowed and is off in every existing node; the new lists start empty. Nodes, conversations, fields, prompts, receipts, saved tasks, and pending operations stay as they were.
3. If migration fails, ContextTree refuses to start, says why, and leaves the file untouched. To go back to the S1.5 build's state, close ContextTree and copy the backup over `project.json`.
4. ContextTree does not install hooks in your state. You do that yourself, in **Signals and discovery**, and you trust them on the agent's own screen.

**About the lab model:** Qwen3-0.6B seldom ends an answer with a valid block, and the discovery instruction often displaces its answer. The figures are in the report. **Intelligence quality validation deferred — capable model unavailable.**

**About `/new` with signals active:** choose **Use current Git worktree**. ContextTree then knows exactly which conversation the terminal shows. **Create new Git worktree** is refused by the agent in this layout, and nothing changes.

**Further reading:** the walkthrough is [reports/s2-walkthrough.md](reports/s2-walkthrough.md), and the verified results are in [reports/s2-report.md](reports/s2-report.md).

## S1.5 build

S1.5 builds on the S1 slice below. Its changes:

- **Prompt Intelligence prepares one complete instruction for the agent.**
  - **Build prompt** asks the local model for one complete instruction, and up to five suggestions for anything it should not decide.
  - **Assemble without AI** compiles the description, the requirements and the selected context deterministically.
  - No prepared text carries ContextTree's own labels, tags or identifiers.
- **Suggest fields proposes; you decide.**
  - Suggestions are only proposals. An example value is a placeholder until you choose it.
  - A suggestion you add without a value is an undecided aspect, not a requirement.
  - A dismissed name is not proposed again.
- **The Prompt tab reads top to bottom:** description, requirements and suggestions, selected context, prepare, an editable preview with **Restore previous**, then **Copy**. Copy puts exactly the preview's text on the clipboard.
- **Model calls only on request.** Each Build or Suggest runs only when you click. It runs in a fresh, private, restricted session that never touches the node's conversation, never runs tools, and is bounded (1,024 output tokens, 180 seconds) and cancellable.
- **The provider's command sandbox now starts in this launcher.** `run.sh` mounts the runtime bundle's own `codex-resources` read-only beside the Codex executable, so the agent's read-only commands run, while writes are still denied.
- **The header states the runtime:** "Native agent: Codex · offline local runtime · model Qwen3-0.6B", with a note that answer quality is limited by this small model while ContextTree's own features do not depend on it.
- **Interface density:**
  - Sources and Activity are under **More**.
  - Card actions show on the selected or hovered card.
  - The terminal header has one status line, with session identifiers behind **Session details**.
  - The session tree shows titles first, and remembers its width.

**Launch:** unchanged, `cd ~/contexttree-lab/contexttree-s1 && bash run.sh`.

**Your first launch of this build migrates your state, once:**

1. `.lab-state/project.json` is copied beside itself as `project.json.schema2-backup-<UTC time>` (mode 0600).
2. It is then migrated to schema 3. Fields keep their values and on/off state, and nothing else changes.
3. A prompt prepared by the earlier build is still shown, marked as such. It cannot be copied until you assemble or build it again.
4. If migration fails, ContextTree refuses to start, says why, and leaves the file untouched.

**Further reading:** the walkthrough is [reports/s1-5-walkthrough.md](reports/s1-5-walkthrough.md), and the verified results are in [reports/s1-5-report.md](reports/s1-5-report.md).

**About `/new`:** if you start a new conversation inside a terminal with `/new`, choose **Use current Git worktree** when Codex asks where it should run. The conversation then stays in the node's folder, where ContextTree notices it. A new Git worktree runs elsewhere and is not detected.

## S1 build

This is the S1 slice: an observation ledger, the Timeline, manual Fork, and Save for Later. It lives in its own working copy, on branch `implementation`, with its own state. The original prototype checkout and its running instance are not used.

**Launch:**

```bash
cd ~/contexttree-lab/contexttree-s1
bash run.sh
```

- **Prerequisites:** the same as the prototype (see Setup below). You need a local X11 display, the pinned offline runtime at `../agent-integration-poc/sandbox/runtime` (or `CT_LAB_RUNTIME`), bubblewrap with unprivileged namespaces, xterm, Git and `flock`. No network or account is used.
- **Where state is kept:** in `~/contexttree-lab/contexttree-s1/.lab-state/` (mode 0700), created on the first launch:
  - `project.json` (state schema 3 since S1.5);
  - `ledger.json` (Turn Records);
  - the provider profiles, the disposable Git workspace, and logs.

  The original prototype keeps its own `.lab-state/` in its own folder, so the two builds can run side by side. Each starts its own local model, about 2.5 GiB of memory.
- **Start again from a clean state:** close the window, then delete only `~/contexttree-lab/contexttree-s1/.lab-state/`.
- **Disposable state:** use `CT_STATE_NAME=.smoke-NAME bash run.sh` with your own name. The S1 tests create `.smoke-validation-*` and `.smoke-src-*` folders here, and print their names.
- **Older state files:** a schema 1 `project.json` is first copied beside itself as `project.json.schema1-backup-<UTC time>`, then migrated. If migration fails, ContextTree refuses to start, explains why, and leaves the file untouched.

**What S1 adds:**

- **Timeline** (first tab):
  - Shows your messages and the agent's final answer for every turn, read from the provider's saved history. Nodes you are not looking at are read too, as long as their terminal is open.
  - **Cards** is the default view; **Outline** shows one line per turn by date; **Details** gives a read-only view of one turn. In Outline, the turns up to a checkpoint collapse under it.
  - Turns inherited by a fork are one collapsed row.
- **Fork** on a finished turn creates a child bound to a native fork of the conversation through that turn. The parent is unchanged. A prepared first instruction appears in a strip that you copy and paste yourself; nothing is sent for you.
- **Save for later** on a finished turn stores a saved task, and nothing else. **Saved for Later** in the left column lists saved tasks:
  - **Start** forks the source conversation at the saved turn, also after a restart, into a child of the source node.
  - **Start fresh** creates a child without inherited history.
  - **Archive** hides a saved task until you restore it.
- **Quick capture** (the field above the tabs) stores a saved task from a title alone, also while the agent is working. It is placed at the last finished turn, so that point is approximate, and ContextTree says so.
- **Mark checkpoint here** on a finished turn stores a checkpoint with a title only: no brief and no inference. It appears as a Draft in the **Checkpoints** tab, which is otherwise unchanged.
- **Possible mismatch:** if you start another conversation inside a terminal with `/new` and send a prompt, ContextTree says the terminal may be showing a different conversation. It keeps showing the node's own conversation and lets you **Adopt** the new one as a node or **Reopen** the original by exact ID. It never rebinds on its own. Switching to another *existing* conversation inside the terminal (`/resume`) is not detected.
- **Without intelligence:** with optional intelligence off (the default), all of the above works without any model call by ContextTree.
- **One model:** the lab runs only the local model `ct-qwen3`, and ContextTree opens every terminal on it, also when it resumes a conversation. Codex's `/model` lists OpenAI models that need the online service. If you pick one, the next prompt is refused with an explanation instead of being sent; click **Close terminal**, then **Open / resume**, to continue on `ct-qwen3`.

The 15-minute walkthrough is in [reports/s1-walkthrough.md](reports/s1-walkthrough.md); the verified results are in [reports/s1-implementation-report.md](reports/s1-implementation-report.md).

**Run the prototype:**

```bash
cd ~/contexttree-lab/contexttree-prototype
bash run.sh
```

### Setup

- **Supported and tested:** Linux x86-64 on RHEL 9.6, Python 3.9, PyQt5 with the `xcb` platform plugin, X11, xterm, Git, bubblewrap with unprivileged user/network namespaces, and `flock`. The launcher needs a local X11 display with `DISPLAY` and readable display authorization (`XAUTHORITY`, or `~/.Xauthority`). A Wayland-only or SSH-forwarded display is not supported. XWayland must expose an authorized local filesystem X socket; this was not separately tested.
- **Local model:** Reuses the Round 2/3 local runtime, not the old conversations. By default the sibling lab supplies `agent-integration-poc/sandbox/runtime`. To install the pinned Codex 0.172.0 and the llama.cpp/Qwen3-0.6B Q4_0 bundle, follow the [existing offline setup and model checksum instructions](../agent-integration-poc/README.md#product-validation-follow-up). For the same bundle at a different location, set `CT_LAB_RUNTIME` to its absolute runtime directory before running. The app expects the Codex npm Linux x64 package layout and `product-inference/build/bin/llama-server` plus `product-inference/model.gguf`. No Python packages outside Qt or external service are needed at launch.
- **Authentication in the offline lab:** The offline launcher omits host credentials and external networking. For OpenAI sign-in, follow the hosted instructions at the top of this README.

The first launch initializes one empty ContextTree project and a disposable Git worktree with a synthetic `expiry.py`. **Project name and governance** sets its name and shared defaults. The single project is persisted on this prototype; there is no project import, multi-project switcher, or provider picker.

### Walkthrough

1. **New root** creates a ContextTree node. Select it, choose **Open / resume**, and click **Focus terminal** or click in the terminal. Type directly in Codex. After the first completed turn, the app binds the exact persisted ID; **Sources** shows the completed turn and the last check time.
2. Use **New child** under a selected parent. Select only the accepted findings the child should receive. The new native conversation is empty; it does not inherit the parent's transcript. **Fork here** instead uses Codex's historical fork through a selected completed turn, preserving the fork's separate ID and displayed lineage. Every node has its own discovery directory inside the same Git worktree, so forks do **not** isolate files.
3. Use **Prompt** to describe the task. Edit, disable, reorder, add, or remove fields; overrides resolve project → ancestors → current node → current prompt. A field with a value is a requirement; an enabled empty field is an undecided aspect; a disabled field is never used or sent. **Suggest fields** shows proposals below the fields; nothing is added until you add it. **Build prompt** asks the local model for one complete instruction from the title, description, requirements, undecided aspect names and selected context; **Assemble without AI** compiles the same inputs deterministically. Edit the preview if you like (an edit is a new revision; **Restore previous** switches back), click **Copy**, and paste at the ready native prompt with **Shift+Insert**. Nothing is submitted until you press Enter in Codex. **Mark sent** is self-reported; **Observed** means the exact text was later read in a native user turn.
4. In **Sources**, select a completed item and save a manual checkpoint or capture an assistant response as an artifact. **Checkpoints** lets you edit, accept, reject, and attach existing artifact references. **Artifacts** accepts plain-text workspace files (up to 64 KiB, no symlinks) or captured responses. A file reference can change; a displayed SHA-256 is for the captured text, not proof that the agent created the file or ran tests. Direct child artifacts are visible from the parent.
5. In **Activity**, explicitly enable both background intelligence and additional local inference. Back in **Sources**, choose **Draft with fork**. The job starts at the selected completed turn in a restricted ephemeral thread. It produces a draft, records available usage, and does not add a tree node. Use **Cancel running job** to stop it. A node can separately opt in to a draft on explicit task completion. If a draft fails or is inaccurate, use a manual checkpoint.
6. In **Progress**, mark the child **Completed** only when its task is done. Prepare a handoff from an accepted checkpoint, then **Publish selected**. Publication affects only the parent's local knowledge. Another value under the same key is held as a conflict until the parent explicitly resolves it. To deliver a fact, select it at the parent, add it to the prompt, and copy/paste the compiled prompt as a separate action.
7. Switch by selecting a tree item. Up to four owned terminals can remain open; use **Close terminal** to free a slot. Closing ContextTree stops its processes, not the saved sessions. Restart and select a node to reopen the exact ID. If retrieval fails or an unsaved node directory contains multiple candidates, the app reports that it cannot safely choose and lists them for you to pick. Prefer ContextTree's node controls: `/new` inside an embedded TUI is noticed only after its first prompt (possible mismatch), and switching to another existing conversation with `/resume` is not detected.

### Manual interaction and approval checks

Use the disposable project only. Do not copy production data into this workspace, your clipboard, or the test logs.

1. Start two nodes. Type distinct short marker prompts in each, switch between the nodes, continue each, and confirm the exact IDs and separated message histories in **Sources**. Close/restart and verify both again.
2. In a fresh node with native `read-only` / `on-request` settings, ask Codex to request permission for **one** harmless write, such as creating an empty `/work/ct-allow.txt`. If the native prompt identifies that exact operation, respond once in the TUI and check `.lab-state/workspace/ct-allow.txt`. Repeat with `/work/ct-reject.txt` and reject the native prompt; the reject marker must not exist. Stop if the model never asks, proposes a different operation, or the host denies escalation despite approval; record the check as inconclusive. Do not enable blanket approvals or lower sandbox settings. Clean up only the exact disposable marker files after the check.
3. With the same native process still open, prepare a prompt with one format requirement, submit consciously, then change only that field and prepare and submit again. Confirm distinct `Observed` versions on the same session ID. This is the supported clipboard path. Codex's [`UserPromptSubmit` hook](https://learn.chatgpt.com/docs/hooks) can add context, but no live hook is enabled or certified here; reviewing and trusting a hook is a separate manual experiment, not part of this launcher.
4. Try one complete feature task twice: once with this workspace and once with native Codex, Markdown notes and Git. Compare time to resume the correct conversation, recover the accepted decision, check its source, and hand it off. This is a proposed user test, not a result.

No human-only check has been marked passed. The [native approval screen](evidence/native-approval-rendered.png) appeared in a separate exploratory run and was left unanswered. The [restart screenshot](evidence/after-restart.png) and [validation report](reports/prototype-validation.md) describe what the lab actually verified.

### Private prompt drafting

**Suggest fields** and **Prepare prompt** each make one explicitly requested local draft. For an existing Codex session with completed turns, both reuse the same separate fork at its latest completed turn. The fork stays outside the ContextTree hierarchy and is archived after each draft, so it remains reusable but does not appear in ordinary Codex session lists between jobs. A new completed turn provides a new fork boundary; older forks are retained. Before any completed turn is available, drafting uses a separate private profile with the title, fields and selected context but no inherited native history.

Drafting keeps the workspace read-only, does not execute tools or send to the original Codex session, and shares the local model slot with checkpoint generation. A failed or cancelled draft does not change fields or prepare a prompt. Changing preparation inputs makes the old version unavailable to copy until you prepare again.

### Isolation, limits and cleanup

- Runtime files are under the mode-0700 `.lab-state/`: project JSON, disposable Git files, provider state and local logs. The launcher binds only those files and the pinned offline binaries plus OS dependencies; it does not bind the user's home or profile. Qt and xterm use the local display. Nested Codex processes do not see its X socket or authority file. The model listener is private loopback inside a network namespace. The native sandbox remains enabled. All model calls are offline.
- The offline model adapter converts Codex's standalone `agent.goal_objective` history item into assistant context because the pinned llama.cpp server requires a `call_id` for tool results. It does not change saved sessions, normal paired tool results, or the native approval flow. If an app instance reported `Cannot determine type of 'item'`, close it and run `bash run.sh` again before resuming the same node.
- The reader requests only the precise directory and ID of each node. It reads the whole saved history page by page (S1 removed the earlier 36-turn window), for the selected node and every node with an open terminal, about every 3.5 seconds. It is not a live status stream: a running turn appears when the provider has saved it. Task state and review are set by the user; native approval state is not guessed.
- Background jobs share the single local model slot and can delay foreground work. They use a separate App Server, read-only worktree mount, restricted shell/agent settings and `never` escalation policy; no server approval request gets a reply. One job and one turn at a time; the runner uses a 144-token generation setting and the job has an 85-second inference deadline. This is not a guarantee of total tokens over all runtime messages or hosted quota. Empty or malformed metadata is rejected. A valid draft still needs factual review.
- Close the window or interrupt the launcher to stop the owned processes. To remove this project's conversations and metadata, **after closing** delete only the named `.lab-state/` inside this prototype. Tests create distinct `.smoke-validation-*` directories and print the exact names; clean up only the test directories you recognize. Keep the adjacent feasibility lab untouched.

```bash
python3 -B -m unittest discover -s tests -v
# Xvfb, xdotool, xwininfo and tesseract are required only for this test.
bash tests/run-smoke.sh full
# Verify retained private drafts, actual native source preservation and restart reuse.
bash tests/run-smoke.sh composer
```

See [prototype-validation.md](reports/prototype-validation.md), [product-experience-review.md](reports/product-experience-review.md), and [decision-memo.md](reports/decision-memo.md).
