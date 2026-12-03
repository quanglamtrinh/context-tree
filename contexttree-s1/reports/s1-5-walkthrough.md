# S1.5 human walkthrough (about 15 minutes)

This walkthrough is for a person at a real X11 display; no test harness is involved. It uses the working copy `~/contexttree-lab/contexttree-s1` and its own state. No human has performed it yet.

**Before you start.**

- Close any ContextTree window that runs from this working copy.
- Launch:

  ```bash
  cd ~/contexttree-lab/contexttree-s1
  bash run.sh
  ```

  Startup takes up to about 25 seconds.
- **Your first launch of this build migrates your state, once.** `.lab-state/project.json` is first copied beside itself as `project.json.schema2-backup-<UTC time>` (mode 0600), then migrated to schema 3.
  - Nodes, fields (with their values and on/off state), conversations, receipts and saved tasks stay as they were.
  - A prompt that the earlier build prepared is still shown in the Prompt tab, marked "Prepared by an earlier version of ContextTree". It cannot be copied until you use **Assemble without AI** or **Build prompt** again: its format (a field listing plus "Draft instruction" and a version tag) is no longer used.
  - If migration failed, ContextTree would refuse to start, say why, and leave `project.json` untouched.
  - To go back to the earlier build's state, close ContextTree and copy the backup over `project.json`.
- **About the lab model.** The model is Qwen3-0.6B, which is very small. Its prompts and suggestions are often weak: they repeat your words, propose sentences instead of short names, or restate requirements as suggestions. Judge the steps by what ContextTree shows and does, not by the quality of the text. **Intelligence quality validation is deferred: a capable model is unavailable.**

## 1. Read the runtime line (1 min)

Look at the top of the window, under the project and node title.

**You should see:**

- "Native agent: Codex · offline local runtime · model Qwen3-0.6B".
- Below it, in grey: "Answer quality is limited by this small local model. ContextTree's own features do not depend on it."

## 2. Describe a task and work with suggestions (3 min)

1. Click **New root**, enter the title `Clothes site` and the objective `Create a website for a clothing business based in New York.`, then click **Create node**.
2. Open the **Prompt** tab. It reads top to bottom:
   1. Description;
   2. Requirements (fields), with Suggestions and **Suggest fields** below them;
   3. Selected context;
   4. Prepare;
   5. Preview;
   6. Send.
3. Click **Suggest fields** and wait (about 10 seconds).

**You should see:**

- A message under **Prepare**, and on the status bar, saying how many suggestions are shown, or plainly what happened instead.
- The suggestions appear under "Suggestions · proposals only: nothing is used until you add it". No field is added, and the field table is unchanged.
- Each suggestion shows its name, a reason and a value box:
  - an **example** is only a grey placeholder ("Example: …") with a **Use example** button;
  - a value quoted from your own description would be filled in, with "Value quoted from your description".

4. With at least four suggestions shown:
   - click **Add** on one without touching its value;
   - click **Use example** on a second, then **Add**;
   - type your own value into a third, then **Add**;
   - click **Dismiss** on a fourth.

   If the model returned fewer, click **Suggest fields** again: new proposals join the list, and none that you already have or dismissed is repeated.

**You should see:**

- Three fields under **Node overrides**, all switched on:
  - the first with an empty value;
  - the second with the example as its value;
  - the third with your value.
- The empty one is an **undecided aspect**, not a requirement: it is not listed in the prompt Assemble prepares.
- Hovering over a value shows where it came from.
- The dismissed suggestion is gone, and later suggestions never propose that name again.

**Where the small model looks odd:** names may be whole sentences, a value may literally read "from_input", or the result may be "not usable" or "proposed nothing new". This is model output, classified and shown as such; nothing is applied in those cases.

## 3. Build a prompt (2 min)

1. Click **Build prompt** and wait (10 to 20 seconds).

**You should see:**

- In **Preview**: one instruction addressed to the agent, with the note "AI-written draft from the local model: review it before you send it."
- No field listing, no "Draft instruction" label and no "ContextTree prompt: …" tag.
- Any suggestions the Build returned are added to the same Suggestions area as proposals.

**Where the small model looks odd:** the instruction is often a thin restatement of your inputs, and its suggestions may repeat existing requirements (those are dropped, because a field with that name exists).

## 4. See a Build that is not used, then Retry and Assemble without AI (2 min)

The lab model sometimes produces text that ContextTree refuses. For example, it may mention "confirmed requirements" or tell the agent to write a prompt for another agent. To see the handling for certain, do one of these:

- click **Build prompt**, then **Cancel** while it runs; or
- click **Build prompt** and, while it runs, change one word of the description.

**You should see:**

- A plain message such as "Build cancelled. Nothing was changed." or "The description, requirements or context changed while the prompt was being built, so the result was discarded."
- A refused text reads "The model's text was not used: …".
- The preview, the fields and the suggestions are exactly as before.
- A **Retry** button. Nothing is retried for you.

2. Click **Retry** and let it finish. Then click **Assemble without AI**.

**You should see:** the preview shows your description, then "Requirements:" with each field that has a value. If you selected context, it shows "Background from earlier work:". It adds nothing else, and the same inputs always give the same text.

## 5. Edit, restore, copy, paste and submit (2 min)

1. Click in the preview and add a sentence at the end, for example `Keep the first version small.` Then click anywhere outside the preview.
2. Click **Restore previous**, then click it again.
3. Click **Copy**. Click in the terminal on the right (if it is not open: **Open / resume**), paste with **Shift+Insert**, and press **Enter** yourself.

**You should see:**

- After step 1, the note reads "Edited by you.".
- **Restore previous** switches to the text before your edit, and back again.
- What you paste is exactly the text in the preview.
- After Codex answers, a few seconds later, "Delivery: seen in the node's conversation" under **Copy**.
- If you change the description or a field after preparing, **Copy** is disabled, and the note says to assemble or build again.

## 6. Ask the agent to list the files (2 min)

In the terminal, type `Use exec_command to run: ls -a` and press **Enter**.

- If Codex asks for permission, that decision is yours. ContextTree never answers it.
- The small model may need a second or third try before it runs the command.

**You should see:**

- In **Timeline**, the card for that turn says "1 command recorded by the provider · 0 failed".
- Click the card, then **Details**: "Commands recorded by the provider (1)" lists the command with exit code 0. **Fetch full texts and command output** shows what it printed, without storing it.

Commands now run inside the provider's own read-only sandbox in this lab; writes are still denied.

## 7. Look at the tabs, cards, terminal header and session tree (2 min)

**You should see:**

- **Tabs:** Timeline and Prompt come first, and every tab is visible without scrolling the tab bar. Sources and Activity are under **More**.
- **Cards:** Fork, Save for later, Details and Mark checkpoint here appear on the card you select or point at, not on every card. Markers ("Forked here → …", "Saved here → …", checkpoints) are always visible.
- **Terminal header:** one status line, such as "Fresh · Terminal open · turns and approvals belong to Codex". Session identifiers are behind **Session details**.
- **Session tree:**
  - each row shows the node's title first and its status after it; when space is short, the status is cut, not the title;
  - pointing at a row shows the full title;
  - drag the divider between the tree and the tabs: the width is remembered after a restart.
- The button in the left column reads "Project name & governance".

**About `/new`:** if you start a new conversation inside a terminal with `/new`, Codex asks "Where should the new conversation run?". Choose **Use current Git worktree**. The conversation then stays in the node's folder, where ContextTree can notice it and show the possible-mismatch notice. **Create new Git worktree** runs elsewhere, and ContextTree does not see it. This guidance is not checked by an automated test.

## 8. Quit and restart (1 min)

1. Leave at least one suggestion pending, and keep an edited prompt in the preview.
2. Close the window, then run `bash run.sh` again and select the node.

**You should see:**

- The pending suggestions are still there.
- The preview shows the same revision, and **Restore previous** still works.
- Your fields are unchanged.

A Build or Suggest that was still running when you quit is simply gone: nothing from it was applied.

## What to report back

- Any step where what you saw differed from "You should see".
- Whether the Prompt tab's order made sense, and whether the suggestions were easy to add, leave undecided, or dismiss.
- Whether the messages for results that were not used were clear.
- Whether the runtime line and the note were clear.

Please separate what looked wrong because of the small model's text from what looked wrong in ContextTree.
