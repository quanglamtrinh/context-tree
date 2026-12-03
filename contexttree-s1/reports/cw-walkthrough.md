# CW walkthrough: task cards you can use, and one Prompt Builder

About fifteen minutes, no hooks. Use your own state. Everything the agent and the drafting jobs write comes from the
small local model, Qwen3-0.6B: where that makes a step look odd, the step says so. This walkthrough makes no claim about
usefulness; that is for you to judge.

## 1. Launch on your state

```bash
cd ~/contexttree-lab/contexttree-s1 && bash run.sh
```

- The first launch migrates your state once. A backup `project.json.schema5-backup-<time>` appears in `.lab-state/`
  first. If migration fails, ContextTree refuses to start, says why, and changes nothing.
- Open a node you used before and go to the **Prompt** tab. What is no longer added to prompts by itself:
  - the former Description is now the **Objective**;
  - the former "This prompt" fields are the **Fields** of the next prompt;
  - the former "Node overrides" are listed under **Earlier fields of this node**;
  - project fields are listed under **Project defaults**.
  Only the Fields are used; the others wait until you add them.
- The prompt prepared before is still in the preview, but **Copy** is off until you assemble or build again. That way
  nothing stored before reaches a prompt unseen.
- The line under the title still names the offline runtime and the model; the runtime is unchanged.

## 2. A root node and an ordinary conversation

- Create a root node with a title and an objective. Open its terminal, ask something, and watch the Timeline fill.
- The Prompt tab is optional: nothing in it reaches the terminal unless you paste it there.

## 3. Task discovery

- If task discovery is not allowed yet, allow the text in **Signals and discovery** (no hooks needed). Your consent
  from S2R still counts: the text is the same.
- In a node with task discovery on, write a broad objective in **Intent**, for example "Build an online bookstore with a
  product catalogue, a shopping cart, customer accounts, and an admin dashboard for managing the inventory." Click
  **Assemble without AI**, then **Copy**. The task guidance is the final part, shown under the preview. Paste it in the
  terminal with Shift+Insert and press Enter.
- What you should see:
  - **Cards for one-line tasks.** The lab model usually writes "Proposed tasks:" with one line per task. Each becomes
    a card with a title and no description.
  - **One set for a repeated section.** In our test the model wrote the same section twice in one answer, and that
    gave one set of cards.
  - **Sections that differ give no card.** The turn then says why, and **Read tasks from this answer** offers each
    list.
- **Read tasks** works on any answer with a list and no cards: a preview first, then the cards. After you dismiss every
  card of an answer, **Read tasks again** replaces them.
- Odd but expected: with the guidance, this model plans even for simple questions, and its tasks are often vague.

## 4. Fork a task, and save another

- First give the parent a field: in its Prompt tab, **Add** a row under Fields, for example `Format` and
  `Numbered steps`. It belongs to the parent's next prompt only.
- **Fork task** on one card. In the child's Prompt tab:
  - the **Objective** is the task, its title and its description (empty for a one-line task);
  - the **Intent** is the prepared first instruction for that task;
  - the **Fields** are empty, and a line says fields of parent nodes are not added;
  - the ready strip above the terminal offers **Copy**.
- **Save task** on another card. It appears under **Saved for Later**.

## 5. Continue in the child

- Copy the first instruction from the ready strip, paste it in the child's terminal, and press Enter.
- What may look odd: in our one test the model answered the child with the parent's whole plan again. That happened
  when the task guidance was added to the child's first prompt (task discovery on). Task focus for children is
  deferred.

## 6. Suggest fields twice

- In any node, write an **Intent** and click **Suggest fields**. Each suggestion shows a value you can edit, and says
  "from your input" or "proposed: not confirmed until you add it".
- Click **Suggest fields** again. The message reads "N new suggestions replaced the earlier ones. Fields you added are
  unchanged." If the model's output was unusable, it reads "Nothing was changed. The earlier suggestions are still
  here."
- Odd but expected: the names may be generic or miss the point, and the values may be guesses.

## 7. Edit values, add fields, defaults and earlier fields

- Edit a suggested value and click **Add**: it appears under Fields as yours. **Add** a row of your own in the Fields
  table. A field without a value is an open point: it is left out of an assembled prompt.
- **Project name & defaults** (left column): add a default. It appears under **Project defaults** with a note that it
  is text for prompts, not security policy. Select it and click **Add to this prompt**.
- On a node from before this build, select an earlier field and click **Add to this prompt**. A child does not show its
  parent's earlier fields.

## 8. Build prompt, and Assemble without AI

- **Assemble without AI** gives your intent, then "Requirements:" with the fields that have a value, then any knowledge
  as background. It gives the same text every time.
- **Build prompt** asks the local model to write the prompt from the same inputs only. Its text is followed by the
  same "Requirements:" and background lists as Assemble, word for word, so every field with a value is in the prompt.
  Expect the model's part to be weak, or refused with a reason such as "The model's text was not used"; use **Retry**
  or **Assemble without AI**. Edit the preview freely before copying.

## 9. Copy and send

- **Copy**: under it, "Prepared, not seen in the conversation yet." and what the snapshot holds ("Copied at …").
- Paste in the node's terminal and press Enter. When the turn is in the Timeline, the line reads "Seen in the
  conversation, turn N.", and the intent and fields are cleared for the next prompt.
- If you change the intent after Copy, it is kept. If you change the text in the terminal before sending, it stays
  "Prepared": ContextTree does not claim it was delivered.

## 10. Quit, launch again, and start the saved task

- Close ContextTree and launch it again. Everything is as it was: cards, snapshots, drafts, suggestions, the saved
  task.
- Open **Saved for Later** and **Start** the saved task. The child is created at the turn the task came from,
  prepared for that task, without the parent's fields.
