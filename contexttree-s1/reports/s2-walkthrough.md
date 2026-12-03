# S2 human walkthrough (about 20 minutes)

This walkthrough is for a person at a real X11 display; no test harness is involved. It uses the working copy `~/contexttree-lab/contexttree-s1` and its own state. No human has performed it yet. It makes no usability claim: what you find here is the validation.

**Before you start.**

- Close any ContextTree window that runs from this working copy.
- Launch:

  ```bash
  cd ~/contexttree-lab/contexttree-s1
  bash run.sh
  ```

  Startup takes up to about 25 seconds.
- **Your first launch of this build migrates your state, once.** `.lab-state/project.json` is first copied beside itself as `project.json.schema3-backup-<UTC time>` (mode 0600), then migrated to schema 4.
  - Only additions: task discovery is not allowed yet, and it is off in every existing node; the new lists (what discovery did for each prompt, suggestions, compaction marks, parent updates) start empty. Nodes, conversations, fields, prompts, receipts, saved tasks and pending operations stay as they were.
  - If migration failed, ContextTree would refuse to start, say why, and leave `project.json` untouched.
  - To go back to the S1.5 build's state, close ContextTree and copy the backup over `project.json`.
- **The agent's configuration is now merged, not rewritten.** In `.lab-state/provider/codex/config.toml`, ContextTree keeps its own entries current and leaves everything else as it is, including the trust records the agent writes when you trust hooks. If the file could not be edited safely, ContextTree would refuse to start, say why, and leave it unchanged.
- **Native answers can be longer.** The model server's output limit for the agent's own answers is now 2,048 tokens (it was 144). Drafting jobs keep their own budget.
- **About the lab model.** The model is Qwen3-0.6B, which is very small. It often ignores the discovery instruction, repeats an earlier answer in a long conversation, stops before the end of a block, or loops on a tool call the agent rejects. Judge the steps by what ContextTree shows and does, not by the quality of the text. **Intelligence quality validation deferred — capable model unavailable.**

## 1. Ordinary chat (2 min)

1. Select a node you already have (or click **New root**, enter a title, and click **Create node**). Click **Open / resume** if its terminal is not open.
2. Chat for two or three turns in the terminal, as in S1.5.

**You should see:**

- The left column ends with a button **Signals and discovery · not installed**.
- The Timeline fills in as before: on the reconciliation timer, a few seconds after each turn.
- Turn Details (select a turn) end with "Task discovery: nothing was recorded for this prompt (signals were not active)."

## 2. Hook setup and trust (4 min)

1. Click **Signals and discovery**. Read the panel: what the three hooks report (a conversation starting, a prompt being sent, a turn ending), the exact command each one runs, what they never record, and that the agent will ask you to review them.
2. Optionally tick the task-discovery box ("In nodes where discovery is on, add a short instruction to my prompts…"). You need it for steps 4 to 6.
3. Click **Install**.
4. Open a terminal: select a node and click **Open / resume** (close and reopen it if it is already open).
5. A few seconds after the agent's prompt appears, the agent shows its own screen "Hooks need review": "3 hooks are new or changed", "Hooks can run outside the sandbox after you trust them", with **1. Review hooks**, **2. Trust all and continue**, **3. Continue without trusting**. Read it, and decide there. ContextTree never answers this screen for you.

**You should see:**

- After Install, the button reads **Signals and discovery · waiting for your review**.
- If you choose **Continue without trusting**, the agent asks again at every terminal start, nothing runs, and ContextTree works as before.
- After **Trust all and continue**, within about half a minute, the button reads **Signals and discovery · active**.

## 3. Exact identity (2 min)

1. Click **New root**, enter a title, and click **Create node**. Click **Open / resume**.
2. Send a short prompt in its terminal.

**You should see:**

- The node binds to its conversation at your first prompt, without the timer.
- The Timeline shows the turn as soon as you send it and updates as soon as it ends.

## 4. Discovery on (3 min)

Requires the box from step 2. New nodes created after you allowed discovery have **Task discovery in this node** ticked (on the node's page); earlier nodes have it off.

1. Create a new node (**New root**), and click **Open / resume**.
2. Type or paste this sample prompt into its terminal, on one line, and press Enter. It asks the lab model to end its answer with a suggestion block:

   ```text
   What is 2 + 2? Answer in one line. Then end your answer with the suggested-tasks block, listing exactly one task: "Check the log format" (use one log format in all modules).
   ```

3. For a second card (step 5 needs two), create another new node and send the same prompt with `"Flaky timeout test" (make the timeout test deterministic)` as the task.

**You should see:**

- Under the turn in the Timeline, a card: "Suggested by the agent", the title, the description, **Fork**, **Save for later**, **More** (how to pick it up later, and why separately), and **Dismiss** in the "⋯" menu. The block itself is hidden from the answer; **Show the original answer** shows it.
- Turn Details: "Task discovery: the full discovery instruction was added, instruction discovery-1." and the number of suggestions read from the end of the answer.
- In the terminal, the agent's own answer includes the block: that is expected.
- **Where the lab model looks odd:** in the tests, only about one answer in five ended with a valid block, and some of those copied the instruction's template ("<short name for the task>"). Otherwise the model leaves out a marker line, stops before the closing line `[/suggested-tasks]`, or writes text after it. Then no card appears, the answer is shown unchanged, and Turn Details say why (for example, "The block has no closing line"). Send the prompt again in another new node: in a long conversation the model tends to repeat earlier answers. The item's description, reason and context are the model's own words, and are often weak. ContextTree creates cards only from a complete block at the very end of a completed answer.
- Your second prompt in the same node gets only a one-line reminder instead of the full instruction (Turn Details say so).

## 5. Fork or save from suggestions (2 min)

1. On one card, click **Fork**. The fork form is prefilled with the suggestion's title and description. Create the child.
2. On the other card, click **Save for later**, then save.

**You should see:**

- The child appears under its node, with its own conversation. The parent's conversation is unchanged.
- **Saved for Later** counts one more task. Its details say "Saved from a suggestion in turn … of …".
- Each card is replaced by the usual one-line marker on its turn: "Forked here → …" and "Saved here → … (saved)".

## 6. Discovery off (2 min)

1. Untick **Task discovery in this node** for the node of step 4.
2. Send another prompt there.

**You should see:**

- The earlier cards remain. No new card appears.
- Turn Details: "Task discovery: nothing was added (discovery was off in this node)."
- Ticking it again sends the full instruction once more at the next prompt.

## 7. Native `/new` and resume (3 min)

1. In a node's terminal, type `/new`. When the agent asks "Where should the new conversation run?", choose **Use current Git worktree**, then send a prompt.
2. Read the notice above the terminal: "This terminal now shows another conversation, which belongs to no node: …". It says that copying, recording delivery and adding the discovery instruction are paused here until you choose. Choose **Adopt it as a new node** (optionally with **Keep this terminal with the new node**), or **Reopen this node's conversation here**.
3. In a terminal, type `/resume`, pick another node's conversation from the agent's list, and send a prompt.

**You should see:**

- After `/resume`: "This terminal now shows the conversation of “<that node>” …", with **Go to “<that node>”** and **Reopen this node's conversation here**.
- Nothing is rebound until you choose.
- **Create new Git worktree** is refused by the agent in this layout, and nothing changes. Depending on the repository, it reports "git command failed: fatal: Needed a single revision" or that the requested base does not contain a safe working directory.

## 8. Parent update (3 min)

Use the child you forked in step 5: it has a parent.

1. Select the child. At the top of its page, click **Update parent…**. (A finished turn's **Update parent** button opens the same form, with that turn already ticked.)
2. Write a short update, for example `The log format is settled: JSON lines.` Optionally tick turns, checkpoints or artifacts of the child to refer to; turns marked "new" came after your previous update. Leave **Replaces** at "Nothing (a new update)". Click **Publish update**.
3. Select the parent and open its Timeline. Under "Updates from child nodes", click **Use in next prompt** on the update.
4. Open the parent's **Prompt** tab. Under **Selected context**, the update is listed as "Update from “<child>”". Click **Assemble without AI** (or **Build prompt**), then **Copy**. Paste it into the parent's terminal with **Shift+Insert**, and press **Enter** yourself.
5. Back in the child, publish another update, and this time choose the first one under **Replaces**.

**You should see:**

- After publishing: "Published to “<parent>”. Nothing was sent to its agent…". The child's Timeline gets the marker "Update for the parent → …" on its last finished turn, and the child is not marked complete.
- Nothing happens in the parent's terminal when you publish. The update appears only in the parent's Timeline, grouped under the child, with links to its sources.
- The prompt you send carries the update under "Background from earlier work". Its receipt is recorded as for any prompt.
- After step 5, the parent's Timeline says the first update was "superseded after it was sent". Both updates are kept. Neither is accepted knowledge, and no conflict is created.

## 9. Restart and recovery (1 min)

1. Quit ContextTree and launch it again.

**You should see:**

- **Signals and discovery · active** again, and no new review in the terminals.
- Cards, saved tasks, children and parent updates as before (with "superseded after it was sent"), and no duplicate card.

## 10. Remove (optional, 1 min)

1. Open **Signals and discovery** and click **Remove**.

**You should see:**

- The button reads **Signals and discovery · not installed**; only ContextTree's three entries were removed from the agent's hook file.
- ContextTree works as in step 1. Earlier cards and records stay.
