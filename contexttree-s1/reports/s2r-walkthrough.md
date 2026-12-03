# S2R walkthrough: from a broad objective to tasks you choose

About fifteen minutes. You need no hooks for steps 1–10. Use your own state (`bash run.sh`); nothing here changes a
conversation you did not send to. Everything the agent writes comes from the small local model, Qwen3-0.6B. With the
task guidance it plans even for simple questions, often instead of answering, and its task items often lack a
description (`evidence/s2r/wp7/OUTCOMES.md`). Where that makes a step look odd, the step says so. This walkthrough
makes no claim about usefulness; that is for you to judge.

## 1. Launch

```bash
cd ~/contexttree-lab/contexttree-s1 && bash run.sh
```

- The first launch migrates your state once (a backup `project.json.schema4-backup-<time>` is written first). If it
  cannot, ContextTree refuses to start, says why, and changes nothing.
- The line under the window title still reads "Native agent: Codex · offline local runtime · model Qwen3-0.6B". The
  agent's goals were examined and left as they are (no note about goals is shown, because nothing about them
  changed). If an old conversation keeps continuing on its own, it may hold an active goal; see the README.
- In every node that had task discovery on, the control now reads "The guidance text changed. Review it in Signals
  and discovery." Your S2 consent was for the S2 instruction and does not carry over.

## 2. Allow task discovery

1. Click **Signals and discovery** (left column). Do not click Install.
2. Under **Task discovery (optional)**, read the text in the box. It is exactly what the agent will receive.
3. Read the paragraph under it: where the text is added, and that tasks the agent proposes become cards and nothing
   is forked, saved, or started unless you choose it.
4. Tick **Allow task discovery with this text**, then close the panel.

What you should see: new nodes now start with task discovery on. Existing nodes keep their setting.

## 3. A broad objective through a prepared prompt

1. Create a new root node, "Rental car site". Its control reads "On: added to prompts you prepare here. Prompts typed
   in the terminal get it once signals are active."
2. Open its terminal (**Open / resume**), then the **Prompt** tab.
3. In **1 · Description**, write: "Create a modular web application for a rental car platform that includes user
   authentication, backend service integration, and frontend layout setup."
4. Click **Assemble without AI**.
5. Under the preview you see "Final part, copied after the prompt above and one blank line:", the guidance text, and
   the line "Task guidance is the last part of this prompt." with **Leave it out** next to it.
6. Click **Copy**, paste into the terminal with Shift+Insert, and press Enter yourself.

What you should see:

- The agent's answer in the terminal, and the turn in the Timeline a few seconds later.
- If the answer has a heading "Proposed tasks:" followed by a list with a title and a description per item, task
  cards appear under the turn, labelled "Task 1 of 3 · proposed by the agent". In the native checks the lab model
  often wrote the heading with one-line items that have no description. Such a section gives no card at all, and
  **Details** says "A task in the section has a title but no description". **Read tasks from this answer** (step 4)
  still turns those items into cards, each with its title and an empty description. Sometimes the model answers that it
  cannot build the application instead.
- **Details** on that turn says "Task discovery: in effect …", "Task guidance: delivered as the final part of your
  prompt", and why there are cards or none.
- Prepare another prompt in the same node: the line now reads "This conversation already has the task guidance.", and
  Copy copies the prompt alone.

## 4. Ask for the division directly, and read the tasks

1. Create another node, "Rental car plan", open its terminal, and paste this prompt into the terminal yourself (it
   has several paragraphs, so paste it rather than typing):

   ```text
   I want to create a modular rental car website with user authentication, backend service integration, and a frontend layout.

   Before implementation, help me understand how to divide this project into a few manageable tasks.

   Briefly explain each task and any important dependencies. Recommend which task to start with, then ask me how I would like to proceed.

   Do not implement anything yet. Keep your answer natural, concise, and directly related to the website.
   ```

2. When the turn appears in the Timeline, hover over it: under "This turn:" are the turn's own actions, and below them
   **Read tasks from this answer**.
3. Click it. A preview lists each task as its card would show it: a title and a description, in the agent's words. If
   the answer has several lists, choose the one that holds the tasks. Untick any you do not want, then **Create 3 task
   cards** (the number follows your choice). **Cancel** creates nothing.

What you should see: one card per task, "Task 2 of 3 · read from this answer by you". If the lab model wrote no list,
ContextTree says "This answer has no list to read tasks from." Send the prompt again in a new node; in the native
checks a list came within the attempts reported in the S2R report.

## 5. Fork the second task

On the second card, click **Fork task**. The form shows that task's title and description (not your prompt); edit them
if you like, then **Fork task**.

What you should see:

- A child node with that title, selected, with a green strip "Forked child · prepared first instruction · not sent".
- The instruction starts with the task's title and description, and says that the conversation continues from
  "Rental car plan" at the turn where this task was proposed, asks the agent to keep the work on this task, and to point
  out results or open questions for the parent.
- Nothing was sent: copy it and send it yourself when you want. The parent's conversation is unchanged.
- **Session details** (terminal header) says "For task 2 of 3 read from turn 1 of “Rental car plan”".

## 6. Save the third task, and start it after a restart

1. Back in "Rental car plan", on the third card, click **Save task**, then **Save task** in the form.
2. Quit ContextTree and launch it again.
3. Open **Saved for Later**. The task says "Saved from task 3 of 3 read from turn 1 of “Rental car plan”".
4. Click **Start**.

What you should see: a child prepared for that task at the same turn as in step 5, with the note "This task was saved
for later on <date>…". Cards and saved tasks are not duplicated by the restart.

## 7. Continue the first task in place

In "Rental car plan", tell the agent in its own terminal, for example: "Let's start with the first task." No card needs
to be used; the first card simply stays as it is. Ignoring a card has no consequence.

## 8. A simple question

In a node with task discovery on, prepare and send a simple question, such as "What does HTTP status code 404 mean?".
No plan and no cards are expected. The lab model will probably answer with "Proposed tasks:" instead: in the outcome
record it did so for all four simple questions that carried the guidance, without answering them, and three of those
answers would have given cards. You can dismiss such cards from each card's ⋯ menu.

## 9. Switch task discovery off for a node

Untick **Task discovery in this node**. The control reads "Off: nothing is added to prompts here. You can still read
tasks from an answer." Prepare a prompt: the line under the preview reads "Task discovery is off in this node, so
nothing is added." **Read tasks from this answer** still works on that node's turns.

## 10. The Timeline

A turn the agent started without your message (for example, when a conversation holds an active goal) shows the agent's
answer under "Agent · in a turn without a message from you". Consecutive turns with nothing to read are one line, such
as "3 more provider activities"; click it to see each one with its **Details**. To see this in your own state, open a
conversation that kept continuing on its own (your first test's conversation may be one); ContextTree reads it, and
opening its terminal lets the agent continue, as before. With a parent and a child: in the child, **Update parent…**,
then in the parent **Use in next prompt**, Copy and send. The update then reads "Included in a prepared prompt · Current"
after Copy, and "Observed unchanged · Current" once the agent's history shows your message.

## 11. Optional, with hooks

1. In **Signals and discovery**, click **Install**. The next terminal that starts shows the agent's own "Hooks need
   review" screen a few seconds after its prompt appears. Review the three hooks there and choose "Trust all and
   continue".
2. Create a new node and type a broad objective directly in its terminal.

What you should see: the control reads "On: added to your first prompt in this conversation, and again after a
compaction." **Details** on that turn says "Task guidance: added by the hook, as a separate message after your
prompt." The next prompt gets nothing. In the Prompt tab, the line reads "Task guidance will be added by the hook when
you send this prompt." Prepared prompts then carry no guidance themselves.
