# S1 human walkthrough (about 15 minutes)

This is for a person at a real X11 display; no test harness is involved. It uses the S1 working copy and its own state. Nothing in it was validated by a human yet.

**Before you start.**

- Close any S1 window you have open. Your prototype instance can keep running: it uses another folder and state.
- To start from a clean state, delete only `~/contexttree-lab/contexttree-s1/.lab-state/`.
- Launch:

  ```bash
  cd ~/contexttree-lab/contexttree-s1
  bash run.sh
  ```

  The first launch creates a disposable Git workspace and the local model. Startup takes up to about 25 seconds.

**About the lab model.** The local model is very small (Qwen3-0.6B). Its answers are often odd: it may repeat your words, mention tools it cannot use, or ignore "Reply with exactly". This is model quality, not an interaction problem. Judge the steps by what ContextTree shows and does, not by the content of the answers.

Do not switch models with `/model`. Its list holds OpenAI models that need the online service, and this lab is offline. If you pick one anyway, the next prompt is refused with a message that says so. Click **Close terminal**, then **Open / resume**, to continue on the local model.

## 1. Chat normally for a few turns (3 min)

1. Click **New root**, enter the title `Walkthrough`, and click **Create node**.
2. Click **Open / resume**, then click in the terminal on the right.
3. Type three short prompts in the native Codex prompt, pressing Enter after each and waiting for the reply. For example:
   - `Name three fruits.`
   - `Reply with one word: blue.`
   - `Explain in two sentences what a fork is.`

**You should see:**

- Codex answers in the terminal as usual. ContextTree never types there.
- A few seconds after each answer, the **Timeline** tab (the first tab) shows a card for that turn.
- While a turn is still running, its card shows **Working…**, which goes away when the provider saves the result.

## 2. Read the Timeline as Cards and as Outline (2 min)

1. In **Timeline**, look at the cards. Each card shows:
   - **You**, with every message you sent in that turn;
   - **Agent**, with the final answer. Long answers are collapsed after about 12 lines with **Show more**.
2. Click **Outline**.

**You should see:** one line per turn under a date header, with the turn number and the first line of your message. Selecting a line and switching back to **Cards** keeps that turn selected.

3. Optional (priority 2): in **Cards**, click **Mark checkpoint here** on your second turn's card, enter a title such as `Basics done`, and click **Mark checkpoint**.

**You should see:**

- A marker "Checkpoint · Basics done" on that card, and a **Draft** checkpoint in the **Checkpoints** tab with an empty summary: nothing was inferred.
- In **Outline**, turns 1–2 collapse under "Checkpoint · Basics done · turns 1–2". Later turns show normally under their date.

Optional: type `!ls -a` in the terminal and press Enter. The Timeline shows a one-line card, "You ran `ls -a` · exit 0".

## 3. Open Turn Details on a turn (1 min)

1. Click **Details** on any card. A read-only panel opens below the cards. It shows:
   - all messages;
   - the conversation and turn anchors;
   - start and end times;
   - a hint for finding the turn in the terminal.
2. For a `!ls -a` turn, click **Fetch full texts and command output**.

**You should see:** the command, its folder, its exit code, and the output, marked as fetched from the provider and not stored. The commands are labelled as **recorded by the provider**, with a note that they may not be every command the agent attempted.

## 4. Fork from a completed turn and look at the child (3 min)

1. On the card of your second turn, click **Fork**. Keep or change the title, add a description if you like, and click **Create fork**.

**You should see:**

- A new child node appears under `Walkthrough` and is selected, and its terminal opens on the forked conversation. Codex shows "Thread forked from …".
- The Timeline shows one collapsed row, "Inherited from “Walkthrough” · turns 1–2". It has no cards, because those turns belong to the parent.
- A green strip, **prepared first instruction · not sent**, appears above the tabs.

2. Click **Copy**. Click in the child's terminal, press **Shift+Insert**, and press Enter yourself.

**You should see:**

- After a few seconds, a card for your new turn appears in the child, and the strip disappears. In the **Prompt** tab the instruction is marked **Observed**.
- Back in `Walkthrough`, the second turn shows the marker "Forked here → ‹child›". The parent's turns are unchanged.

## 5. Save a task for later and continue the conversation (2 min)

1. Select `Walkthrough`. On the card of your first turn, click **Save for later**, enter a title such as `Check fruit list later`, and click **Save for later**.

**You should see:**

- The status bar says nothing else happened: no fork, no conversation, no inference.
- A marker "Saved here → …" appears on that card.
- **Saved for Later (1)** appears in the left column.

2. Type one or two more prompts in the `Walkthrough` terminal.
3. Optional (priority 2): send a prompt that takes a while, such as `Write 300 words about the history of maps.` While its card shows **Working…**, type a title such as `Ask about map projections` in **Quick capture** above the tabs and press Enter.

**You should see:**

- The saved-task count in the left column goes up by one.
- A marker "Captured near here (approximate) → …" appears on the last *finished* turn, not on the running one. The status bar and the task's page in **Saved for Later** say that the point is approximate.
- The terminal keeps working; nothing was typed there.

If the small model answers too quickly to catch it working, the capture still works. It then lands on that newest finished turn.

## 6. Quit and restart (2 min)

1. Close the ContextTree window, then run `bash run.sh` again.

**You should see:** the same tree, the same Timelines (cards and markers), and the same saved tasks. Selecting a node reopens its terminal on its own conversation by exact ID.

## 7. Start the saved task from its original boundary (1 min)

1. Click **Saved for Later** in the left column and select `Check fruit list later`. The page shows:
   - the description and where it was saved;
   - a staleness line, such as "saved 4 minutes ago · 2 turns since in the source conversation";
   - **Source turn text**, collapsed.
2. Click **Open source moment**. ContextTree jumps back to the turn where you saved the task.
3. Open **Saved for Later** again and click **Start**.

**You should see:**

- A new child node, bound to a fork of `Walkthrough` at the saved turn. Its Timeline shows "Inherited from “Walkthrough” · turn 1" and none of your later turns.
- A strip with an instruction saying the task was saved for later on that date and that workspace files may have changed.

Clicking **Start** again opens the same node.

## 8. Run `/new` in a terminal, send a prompt, and resolve the notice both ways (3 min)

1. Select `Walkthrough` (its terminal must be open). In the terminal, type `/new` and press Enter.
   - In this lab the workspace is a Git repository, so Codex asks **"Where should the new conversation run?"**. Choose **1. Use current Git worktree** yourself. The automated tests never answer this dialog.
2. Send a short prompt in the new conversation.

**You should see:**

- Within a few seconds, a yellow notice: "Possible mismatch: the terminal may be showing a different native conversation…". It lists the new conversation by its first message, start time and turn count.
- **Copy** and **Mark sent** are paused while the notice is shown.
- The Timeline still shows `Walkthrough`'s own conversation.

3. Click **Reopen this node's conversation** and confirm. The terminal is closed and reopened on `Walkthrough`'s own conversation by exact ID, and the notice goes away. The other conversation stays listed under "Review".
4. Repeat step 1 (`/new`, choose option 1, send a prompt). When the notice appears, select the new entry, click **Adopt selected as a new node**, and confirm.

**You should see:**

- A new node "Adopted · …" next to `Walkthrough`, with its terminal open on the adopted conversation.
- `Walkthrough` is still bound to its own conversation.

## What to report back

- Any step where what you saw differed from "You should see".
- Whether the Timeline helped you find a turn faster than scrolling the terminal.
- Whether the Fork and Save for Later forms were clear.
- Whether the possible-mismatch notice was understandable.

Please separate what looked wrong because of the small model's answers from what looked wrong in ContextTree.
